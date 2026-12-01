# v5 单块知识抽取与结构化模型调用映射

2026-12-01，**先行映射已提交；后续原运行补证见第13节**。v4 已经 PR8 合并，活动 v5 从已验收
main `da60d315e888c7ba800b0b0fda9c9bcc1d051889` 创建；本轮已核 Git 分支和 HEAD。
固定原 v5 为 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`，跟踪
[Issue9](https://github.com/ZKshun/knowledge-hub-fastapi/issues/9)。第1–12节保留实现前映射，
第13节记录先行提交后的固定原运行证据；实际实现/限定验证见[实施报告](extraction-implementation.md)。

**这是移植不是重写，不顺便优化；先映射再写代码；不确定先查固定原项目。** S 表示
固定应用源码，D 表示锁定依赖源码，R 表示原版运行。先行映射只有S/D；后续R在正式
隔离采证后另行归档，不把 TypeScript 类型、SDK 注释或当前官方 API 文档当作原运行结果。

本文负责 ExtractionService、抽取 schema、prompt、结果归一化及调用到的 Chat SDK
边界。[图写入映射](graph-mapping.md)、三路 MQ 和应用装配各有职责；遵循
[架构约束](../../refactor/architecture.md)与[兼容策略](../../refactor/compatibility.md)。
没有新 HTTP 端点、模型升级、prompt 调优、去重、重试、Outbox 或失败恢复机制。

## 1. 固定来源与适用依赖

以下 SHA256 从参考仓库固定 Git blob bytes 计算，未导出或转换换行；后续原版构建须
另记 export/compiled bytes，不把源 LF hash 与实际构建文件混用。

| 原文件 | Git blob SHA256 |
| --- | --- |
| `src/pipeline/extraction.service.ts` | `4fb9319f6f600c979638c3d7ca90cf654586a2773ab4881ef1de8d0d4c5beacc` |
| `src/pipeline/kg-extraction.schema.ts` | `d1004cba4280d26c9b0592c3290d080b97a8ce519442d2c2c5d1a5ed4807262a` |
| `src/pipeline/types/pipeline.types.ts` | `151e15f891c615a9ca70b149677b51eedb172593269b80cd9ed0e17e565f3741` |
| `pnpm-lock.yaml` | `35f774c455a5ac96a34d58b773ade096b6ad2133ea04ce8faf82edb766d1b959` |

v4→v5 lock 的新增是 Neo4j 依赖和直接 zod 声明；Chat 调用依赖仍锁定为
`@langchain/openai 1.5.6`、`@langchain/core 1.2.5`、`openai 6.49.0`、`zod 4.4.3`。
本轮 D 读取现有 v4 同版本安装文件；正式 v5 采证必须重新核锁和实际安装文件。不能
安装“最新版”并以相同方法名推断兼容。

当前官方 Structured Outputs 文档仅用于区分 Chat `response_format.json_schema` 与
Responses `text.format` 等协议术语。固定 SDK 的路由、schema 转换、本地解析和真实原
观测优先；不根据最新文档自动迁移 Responses、补 required 字段或改原模型。

## 2. 原版→Python 职责与入口

下表路径均相对 `src/knowledge_hub/`，是本版拟实现落点，不代表文件已经存在。

| 原职责 | Python 落点/接口 | 保留的顺序与边界 |
| --- | --- | --- |
| ExtractionService constructor，原35–70行 | `modules/pipeline/extraction.py: ExtractionService`；根统一 Settings/装配 | 取 key→两上限 Number→无 key 返回→base/model/timeout→配置并绑定结构化客户端；构造异常不吞 |
| extract，原79–88行 | `ExtractionService.extract(content, heading, document_title)` | 空内容先返回；非空才检查已配置模型；不读数据库或生成chunk |
| extractByLlm，原94–122行 | 同文件的抽取用例；调用注入的结构化模型端口 | 固定 system/user→计时→invoke→成功日志→normalize；任何异常向 Graph 层传播 |
| schema/类型表/buildExtractionSystemPrompt | `modules/pipeline/extraction_schema.py` | KG 业务字段、描述、类型名和固定prompt属于领域，不放通用 integration；发送schema与本地validator分开 |
| toExtractionResult，原125–156行 | `extraction.py` 中纯归一化函数 | 实体先slice后过滤→关系先slice后端点过滤；不补数量、不去重 |
| ExtractedEntity/Relation/ExtractionResult/抽取端口 | `modules/pipeline/models.py` | 公开归一结果与 `Extractor` 协议；无网络、SDK/Pydantic类型或隐式全局设置 |
| ChatOpenAI/结构化调用/HTTP/error阶段 | `integrations/llm/structured_chat.py` 及必要窄 helper | 接受领域提供的schema/validator绑定；保留模型路由、wire、解析和错误顺序；不反向导入 KG 业务规则 |
| Graph 调用 extract 后附chunkId | 图业务服务内部传 `chunk_id` 给写入方法 | 公共抽取结果无需可变chunkId；保持原Cypher参数、顺序和写入值，此处只是内部组织 |
| SDK HTTP 资源 | 根的应用装配与关闭栈 | 原类无独立关闭hook；Python关闭已拥有HTTP资源沿既定规则，不新增业务重试或恢复 |

不复制 Embedding 的批次、并发2、base64解析或7次尝试到 Chat。只有已证明相同的
JS JSON、UTF-16、数值文本和 OpenAI 错误基础函数可以复用；改共用函数前必须核旧版回归。
不为减少一个文件而把 KG schema/prompt/normalize 放进通用模型传输层。

## 3. 共享领域接口快照

以下接口与建图专题协调，按现有不可变、关键字字段的 dataclass 约定实现。它们描述
**归一后的应用结果**，不是 provider 输入校验器。原接口中的可选字段在真实抽取成功
后已补齐；Graph 不应因此省略自身原有的空值 fallback 或改变直接方法边界。

```python
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractedEntity:
    name: str
    type: str
    description: str = ""
    aliases: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractedRelation:
    source: str
    target: str
    relation: str
    weight: float = 0.5


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractionResult:
    entities: list[ExtractedEntity]
    relations: list[ExtractedRelation]


class Extractor(Protocol):
    async def extract(
        self, content: str, heading: str | None, document_title: str
    ) -> ExtractionResult: ...
```

常规调用来自已分好的 DocumentChunk；注解不授权提前 trim/coerce/reject 输入。直接
传入 null/非字符串的源码行为由原探针确定，Python边界可按证据保留，不能仅凭TS注解
跳过。领域结果不负责序列化成 provider 的camelCase JSON或 Neo4j参数。

模型端口拟为已绑定配置与schema的 `StructuredChat.invoke(system: str, user: str) -> object`，
由根装配具体adapter；返回object必须能表达已证parser可能给出的undefined/null，而不是
强制变成合法结果。绑定输入包含原name/schema及领域提供的validator；调用时不重新创建
连接池。具体绑定数据结构、是否保留两次validator调用和错误类，在原wire/解析阶段R
采证后按最小职责确定；不先制造通用插件框架或改变公开Extractor端口。

## 4. 配置读取与转换映射（S）

源 `ConfigService.get<T>` 泛型不做运行校验。`||` 只按JS真值回退，不主动去空白；
`Number` 不等于 Python `int` 或正数配置校验。以下源键分别保存，不能合并成一个alias
丢失优先级。现有 Embedding 配置含义不变。

| 阶段/源键 | 精确规则 | Python约束与待证 |
| --- | --- | --- |
| API key | `OPENAI_API_KEY || LLM_API_KEY || DASHSCOPE_API_KEY || undefined` | 不使用EMBEDDING_API_KEY；空串回退，空白字符串保持。SDK认证/Headers后续处理另采 |
| KG_MAX_ENTITIES | `Number(get('KG_MAX_ENTITIES',12))` | 无有限/正数/整数限制；即使无key也先计算 |
| KG_MAX_RELATIONS | `Number(get('KG_MAX_RELATIONS',15))` | 同上；Number转换自身异常保留 |
| 无key | 构造器直接return | 不构造ChatOpenAI、不读取后续base/model/timeout；非空extract时才报缺key |
| baseURL | `OPENAI_BASE_URL || LLM_BASE_URL || 'https://dashscope.aliyuncs.com/compatible-mode/v1'` | 不增URL校验/trim；SDK构造还是首次调用失败待R |
| model | `MODEL_NAME || LLM_MODEL || 'qwen-plus'` | 原大小写/空白保留；影响两项SDK路由判断 |
| KG_LLM_TIMEOUT_MS | `Number(get(...,60000))`，仅有限且>0使用，其他回60000 | 正小数保留；空串/null/0/负/NaN/Infinity回默认，不能借用Embedding600000ms |
| 显式Chat参数 | temperature=0.1，maxRetries=0，useResponsesApi=false；configuration只传baseURL | 无maxTokens、maxConcurrency或streaming配置；不跟随新SDK默认改业务 |
| structured参数 | 原Zod schema，name=extract_knowledge_graph | 未传method/strict/includeRaw；以下SDK规则必须保留 |

拟新增 Settings 字段分别对应 `llm_api_key`、`llm_base_url`、`model_name`、`llm_model`、
`kg_llm_timeout_ms`、`kg_max_entities`、`kg_max_relations`；既有openai/dashscope键复用
原字段。源允许的NaN/Infinity/负数不被Settings先行拒绝；根统一具体字段与JS数值转换。

上限还原样进入prompt的JS数字插值及 `Array.slice(0,max)`：NaN/0/-Infinity取0，
+Infinity取全部，有限小数朝0截断，负有限值按数组长度从末尾计算。例如5项、max=-1
先取前4，而非回默认。缺失get默认和显式null/空串的Number行为分开采证，不新增clamp。

SDK额外环境（D）：LangChain `base.js:224–273` 显式apiKey/baseURL优先，organization取
OPENAI_ORGANIZATION；OpenAI client可能继续读取OPENAI_ORG_ID、OPENAI_PROJECT_ID、
OPENAI_CUSTOM_HEADERS等。不得声称应用三个key已穷尽最终wire；测试须清理相关env并只用
合成值。仅OPENAI_ADMIN_KEY不能绕过应用无key提前return。

## 5. 两个schema阶段与字段规则

### 5.1 应用Zod输出schema（S/D）

| 层/字段 | 原Zod声明 | 归一后的输出 |
| --- | --- | --- |
| 根 | object；entities/relations均required array | 两数组，不在parser前静默补默认 |
| entity.name | required string，无min长度 | trim；空名丢弃，大小写保留 |
| entity.type | optional string，不是enum | trim/uppercase；未知→CONCEPT |
| entity.description | optional string | 缺值空串，trim |
| entity.aliases | optional array(string) | 缺值空数组；逐String/trim，过滤空，不去重 |
| relation.source/target | required string，无min长度 | trim；空或不匹配已保留实体名则丢弃 |
| relation.relation | optional string | `relation ?? type`后归一；空串遮蔽type，未知→RELATED_TO |
| relation.type | optional string | 仅relation nullish时兼容回退 |
| relation.weight | optional number，min0/max1 | number保留，否则0.5；0不能变成0.5 |

实体类型顺序：PERSON、ORGANIZATION、CONCEPT、DOCUMENT、PROCESS、PRODUCT、LOCATION、
TIME、POLICY、RESOURCE。关系类型：HAS_PART、BELONGS_TO、RELATED_TO、DEFINES、REQUIRES、
USES、RESPONSIBLE_FOR、PARTICIPATES_IN、LOCATED_IN、OCCURS_AT、CAUSES、CONFLICTS_WITH。
类型schema使用string并非enum，中文或未知类型应交normalize fallback，而非parser拒绝。

Zod4.4.3不默认把number/bool转string或将字符串转number；number拒绝NaN/Infinity，
optional只接纳missing/undefined而非null。原 `z.object` 无catchall，默认遍历shape后
剥离未知字段。正式R需核嵌套及SDK转换后实际行为，不能用Pydantic默认coercion或
extra-forbid一概替代。

### 5.2 发给provider的JSON Schema（D）

`withStructuredOutput`将Zod对象交给 `interopZodResponseFormat`；Zod4路径明确写入
`strict:true`，并用toJsonSchema生成schema。core先clone输入schema、递归strict，再
转换输出；cycles/reused=ref和title override影响实际JSON。**发送schema与本地原Zod
不是同一校验步骤**，不能因为线上strict就让所有未知字段在Python本地都报错。

正式需归档name、description、title、$schema/$defs、required、optional与
additionalProperties等完整wire及字节顺序。禁止用Python生成schema作为自己的预期；
不得按当前官方文档建议补齐所有required而改变固定原SDK的输出。

SDK `$parseRaw` 使用 `parse(originalSchema,JSON.parse(content))`；LangChain随后可能
再次解析文本，见第8节。schema有效但normalize丢弃关系、schema失败整块抛错，是不同结果。

## 6. 输入门槛、prompt与日志（S）

1. `!content?.trim()`先返回空entities/relations；null/undefined/空串/JS空白不调用模型，
   且先于缺key错误。非null数字/布尔/数组不自动视为空，会遇到原方法调用错误。
2. 非空进入extractByLlm，structuredLlm不存在即抛普通Error，文本固定为
   `KG 抽取未配置 API Key（OPENAI_API_KEY / LLM_API_KEY / DASHSCOPE_API_KEY）`。
3. system每次由原 `buildExtractionSystemPrompt(maxEntities,maxRelations)`生成。原六条
   规则、10实体/12关系类型及描述、JSON示例全部保留；不翻译、缩短、调温度或修示例。
4. user模板如下，运行时 `\n` 为换行：

```text
文档标题: ${documentTitle}\n章节: ${heading ?? '无'}\n\n内容:\n${content.slice(0, 4000)}
```

heading只有null/undefined替换“无”，空串保留；标题/heading按JS插值。正文检测空白后仍
发送原content的前4000 **UTF-16单元**，不是先trim后的文本，也不是4000码点/token/bytes；
边界可保留孤立代理字符并由原JSON层编码。标题/heading无额外截断。

先取Date.now，依次构造SystemMessage和HumanMessage后invoke；完成才打印
`KG 抽取完成：title=..., elapsed=...ms, chars=..., entities=...`，再normalize。
chars为原完整content.length，elapsed只覆盖invoke前后，不含归一化。
`parsed.entities?.length ?? 0`没有保护parsed本身；undefined/null结果可在成功日志求值时
抛错。不能预先替换为空结果或把所有错误都改成同一条警告。

原system示例的关系target“差旅报销”不在示例entities（只有“财务部”）内。若模型原样
返回该示例，归一化会丢弃关系；保留这个源事实，不视为prompt优化授权。

## 7. 限量与归一化（S）

```mermaid
flowchart TD
    A[SDK结构化输出] --> B[实体先slice到maxEntities]
    B --> C[trim名字，丢空名，加入名称Set]
    C --> D[保留重复实体和顺序，规范类型/描述/aliases]
    D --> E[关系先slice到maxRelations]
    E --> F[trim端点并按名称Set精确匹配]
    F --> G[规范relation，保留数值weight或默认0.5]
    G --> H[返回entities与relations]
```

- 先slice再过滤，不补足数量。实体Set仅辅助关系判断，输出entity仍保留重复、同名不同
  type和aliases重复；不以Set替换输出数组。
- 实体名/端点只trim，保留大小写。只有type/relation uppercase，未知分别fallback
  CONCEPT/RELATED_TO；不以别名推断同一实体、不自动创建缺失端点。
- 关系不去重、不禁止自环；`relation ?? type`使空relation遮蔽type。weight 0/1保持原值。
- private normalize中的String(alias)及typeof weight fallback不代表真实模型输出可绕过
  Zod允许任意类型；错误大多先发生在schema层。直接私有方法探针与真实HTTP可达证据分开。
- ExtractionResult不填chunkId；图服务内部带上原chunkId再写MENTIONS，不把这个职责
  挪入抽取或通用transport。

## 8. 锁定SDK路由、解析和期限（D）

### 8.1 method与API路由独立判断

`utils/output.js:19–32`：model不以`gpt-3`/`gpt-4-`开头且不等于`gpt-4`，未指定method时
用jsonSchema；其余functionCalling。判断大小写敏感；gpt-4o/gpt-4.1不能泛归到后者。

`chat_models/index.js:570–574`为 `useResponsesApi || builtInTools || responsesOnlyKwargs
|| customTools || _modelPrefersResponsesAPI(model)`。显式false没有禁止最后一项：
`utils/misc.js:40–45`中model包含gpt-5.2-pro/gpt-5.4-pro/gpt-5.5-pro或codex即命中。
默认qwen走Chat Completions，但不能按源注释强制所有配置模型只走该接口，也不能强制
全部迁移Responses；真实路径需R确认。reasoning model（/^o\d/或非gpt-5-chat的gpt-5*）
在Completions converter中还会把system角色改developer。

### 8.2 jsonSchema路径

base.js绑定name=extract_knowledge_graph、description与Zod schema；completions.js
非stream json_schema调用OpenAI `chat.completions.parse`，POST `/chat/completions`。
OpenAI parser先检查finish_reason length/content_filter并可抛特定错误；有content且无
refusal才调用$parseRaw，否则parsed=null。

当前LangChain converter源码没有把message.parsed/refusal复制到additional_kwargs，
structured输出检测不到parsed时会走StructuredOutputParser再次解析content。故首轮
JSON/Zod与后续文本解析可能产生不同错误阶段。refusal+合法content、refusal+null、空
content/choices、fenced JSON等最终行为待R，不能凭接口文档一概返回空图或只json.loads一次。

### 8.3 functionCalling路径

base.js:587–624生成单function工具、name=extract_knowledge_graph、schema parameters，
强制同名tool_choice；未传config.strict，不照搬jsonSchema的strict:true。调用create后
JsonOutputKeyToolsParser筛同名call、returnSingle=true，只验证第一个匹配值。无匹配返回
undefined的源码路径可能进一步触发应用日志错误；多call、错名、坏arguments的结果须R。

### 8.4 重试/超时/错误

- LangChain AsyncCaller的 `params.maxRetries ?? 6`保留显式0；OpenAI client也设
  maxRetries0。不能复制Embedding7次尝试；实际HTTP次数仍需受控401/429/503/EOF证明。
- OpenAI在fetch前启动timeout，headers返回后finally清理；body读取另有Node原生边界。
  Python不能把同一期限持续包住整个body/parse。合成probe可明确等比缩时，但不冒称
  已等待默认60秒或穷尽DNS/TLS/代理/取消。
- LangChain将APIConnectionTimeoutError→TimeoutError、APIUserAbortError→AbortError；
  context overflow、400 tool_calls、401/429/404有既定包装。ExtractionService无catch。
  错误名、message、阶段和是否成功日志均应原样采证，而不是统一业务错误字符串。
- includeRaw未启用，普通llm.pipe(parser)没有parse失败转null的fallback。Chat没有源级
  并发2限制；Graph顺序处理chunk是调用者行为，不在Chat添加新semaphore。

## 9. 失败传播与副作用边界

| 失败阶段 | 原行为（S/D） | 必须观察的外部结果 |
| --- | --- | --- |
| 配置Number、模型/schema绑定构造 | 应用不catch | provider构造/启动是否失败，不能变成静默禁用 |
| 空content | 空结果早返回 | 无HTTP、无缺key错误、无抽取成功日志 |
| 非空content无key | 固定Error | Graph捕获于已写chunk之后；抽取本身不吞 |
| prompt插值/content方法 | 在invoke之前抛 | 零模型调用及错误顺序，不能提前coerce清洗 |
| HTTP/SDK/schema parse | invoke抛出 | 请求次数、精确错误、无抽取成功日志 |
| SDK给undefined/null或坏属性 | 日志/normalize可能抛 | 区分HTTP成功与应用失败，不默认空图 |
| normalize后Graph写入 | 不属于Extractor catch范围 | 图业务保留原写错/partial graph，不由Chat重试或补偿 |

Graph无driver/空文档可在调用Extractor前返回；缺KG key不等于图功能初始化失败。
Graph在已写chunk后catch extract错误→空结果继续，是其业务契约；移植时不能把该catch
提前，从而掩盖原资源、日志或部分写入顺序。

## 10. 原运行证据矩阵与实施前置（先行提交时全未运行）

采集器拟置 `scripts/legacy_v5/extraction_*`，原观测置
`tests/fixtures/contracts/v5/extraction/`，测试按抽取/Chat命名；当前均未创建。
每组绑定固定source/lock/compiled/SDK文件/recipe hash；新采集写新目录，原失败不覆盖。

| ID | 合成输入/响应 | 保存并逐项比对 |
| --- | --- | --- |
| X01 配置与构造 | 三key/base/model优先级，全缺/空/空白；max及timeout missing/null/0/负/小数/NaN/Infinity | getter/构造顺序、有效参数、抛错阶段，确定Settings不得先行拒绝的值 |
| X02 空与prompt | 空白/null/undefined/坏类型；heading缺/空；3999/4000/4001 UTF16、emoji断点、长title | HTTP0/1、完整system/user bytes、孤代理JSON、日志chars/elapsed规则 |
| X03 schema/wire | qwen、gpt-3.5/gpt-4/gpt-4-*/gpt-4o、o系列、含codex/pro模型 | path/method/role、response_format或tools、strict/required/optional/$defs、body bytes/headers |
| X04 正常归一 | 可选字段缺失、空名、重复实体/alias、未知类型、relation/type冲突、weight0/1/缺、缺端点/自环 | 先slice后过滤、无补足/去重、最终字段/顺序/类型，未自动填chunkId |
| X05 schema错误 | 根/数组缺失/null，数字name、bool/字符串/越界weight、非str aliases、根/嵌套unknown字段 | 发送schema与本地解析区别、最终error name/message、日志和HTTP次数 |
| X06 Completions解析 | 坏JSON/fenced JSON、refusal+content/null、空choices、finish length/filter、多个choices | SDK parse与LangChain再解析阶段，原最终结果，不以Pythonvalidator自证 |
| X07 functionCalling | 单/多同名、错名/缺tool_calls、坏arguments、content同时存在 | 第一匹配与schema错误、undefined后续错误，非强制空图 |
| X08 transport | 合成401/429/503、header超时/body晚到/EOF、redirect/连接失败/取消 | 无两层业务重试的实际次数、错误包装、header/body期限、连接关闭 |
| X09 Graph边界 | 缺key/抽取失败于chunk写后、disabled/空文档前置 | Graph catch与Extractor抛错分工、零额外LLM、部分写入由Graph专题联合验证 |

所有模型请求仅可发送本地合成HTTP，设置远程拒绝guard；API key为合成值，不用付费模型
或个人PDF。先默认qwen wire/schema/normalize，后分支补证，避免无边界研究未使用SDK。

实施顺序：本映射审核提交→固定原导出/锁安装/编译与hash→原probe/fixture→实际行为RED
（不能只import失败）→最小Python适配→相同原观测GREEN→范围lint/type/覆盖→独立审查。
root负责全旧版回归、CLI、Linux CI、许可/包及版本验收。未采R前不把上表写成通过。

## 11. 关键SDK文件锚点与许可

以下hash来自现有同锁v4包的实际bytes，正式v5须重新核验；路径相对node_modules。

| 文件 | SHA256 |
| --- | --- |
| `@langchain/openai/dist/chat_models/base.js` | `521f9f1f1fe1ba98c9327eda30b74133955126eeeb7751e5f5fbdc0825c35066` |
| `@langchain/openai/dist/chat_models/completions.js` | `d0da9f2f27e7539f7d604b88d352a48ecc70d4134ce0ffc0abe8d13e120cf01c` |
| `@langchain/openai/dist/chat_models/index.js` | `93c036a536424c93c734830738d2420b542c2c78f7b6d4f9c9f2c5b8b90d11d8` |
| `@langchain/openai/dist/utils/output.js` | `abc04814fdad62dcf8942474f3f78a08e11ecaea3f873d167492ede76f345a98` |
| `@langchain/openai/dist/utils/misc.js` | `cac2d04d6ca2bef4ebb516b6cc836fd228c87ff775a4c8406c277eb31cc6018d` |
| `@langchain/core/dist/utils/json_schema.js` | `f95f5ab2ed0c05e9163309daef8123aaa099e2586e0a44038a526d5baa6c5153` |
| `@langchain/core/dist/utils/types/zod.js` | `25b550801b274fe84c22fd14cfb984e6ff615ab72f9c9e3c5d7378f03b8c5a47` |
| `@langchain/core/dist/output_parsers/openai_tools/json_output_tools_parsers.js` | `8890b41b1ff2463aae4aee26abd9701ac54acda0eb1f0b57fa25eb39d818838a` |

其它已读来源：core language_models/structured_output.js、output_parsers/structured.js、
utils/async_caller.js；openai converters/completions.js与utils/client.js；OpenAI6.49.0
client.mjs、lib/parser.mjs、resources/chat/completions/completions.mjs；Zod4 core/schemas.js。
正式采证将这些调用面一并列入manifest，不将依赖目录存在等同hash已验证。

LangChain core/openai为MIT、LangChain；zod4.4.3为MIT、Colin McDonnell。直接派生代码需
在实施时按固定原LICENSE/NOTICE归档并更新THIRD_PARTY_NOTICES，OpenAI SDK沿既有许可
记录；由根统一管理。本轮不新增Python依赖，不决定升级SDK或引入LangChain Python。

## 12. 当前待核与冻结边界

先行提交时尚无任何R结论：完整provider schema/headers、原Zodunknown/optional与strict发送schema
的相互关系、双parse/refusal错误、function错名、多模型路由、SDK环境与期限/错误均待
真实原采证。以上都是具体技术待证项，先查原版，不因不确定而新增用户审批或改变功能。

本文提交前只冻结职责、业务端口和源码映射；传输细节允许按新增R纠正D推导，必须先
补证/映射再实现。源缺陷或奇怪结果也按原行为保留；D039不授权任何新的抽取或图谱优化。

## 13. 实施前原运行补证（2026-12-01）

先行映射已提交905be97，再使用根固定导出/构建的v5与原锁运行
`scripts/legacy_v5/extraction_capture.cjs`。117项仅合成loopback观测已冻结于
`tests/fixtures/contracts/v5/extraction/observed.json`及manifest；原方法/SDK未改，实例logger
仅收集原文字，动态elapsed保留原值，HTTP期限未虚拟化。前两次诊断输出留在.local，正式
采集器/输入配方/编译/锁/关键SDK的hash绑定于归档。本节R先于Python实现。

- 默认qwen Completions先JSON.parse+原Zod，随后LangChain再解析原content；unknown字段strip。
  refusal跳过第一轮：refusal+fenced JSON成功，refusal+坏schema转OutputParserException；无refusal
  的相同fenced JSON在首轮SyntaxError。多个choices先逐个SDK parse，第二choice坏JSON也使整体失败。
- **Responses路径不同**：原response.text.format不携带Zod的自动解析回调，OpenAI只JSON.parse；
  LangChain读取additional_kwargs.parsed并直接返回，跳过Zod。因此name数字在应用成功日志之后
  于trim报错；缺两数组的object可归一为空，数字/对象alias走String、越界数值weight保持。
  不能将第5节Zod规则套用到该真实路由。parsed缺失/null时回到第二轮文本parser；原null场景
  报OutputParserException，而不是默认为空。普通jsonSchema路径仍完整保留Zod检查。
- functionCalling先由converter收集可解析tool_calls；只要有合法call，坏JSON call被排除，随后
  选第一个同名并校验。全坏JSON时parser回到raw tool_calls并抛原格式错误；无匹配返回undefined，
  应用日志读取entities才抛TypeError。不得把一个坏call统一视为全请求失败。
- 429/insufficient_quota只有一次HTTP，但AsyncCaller仍执行错误分类，分别为
  RateLimitCapacityError/InsufficientQuotaError；不代表有重试。500ms期限/1500ms延迟确认headers
  超时报TimeoutError、headers及时而body晚到成功。307真实第二次POST跟随；EOF错误分阶段保留。
- 实际wire保留jsonSchema strict=true且可选字段仍非required；function schema没有title/strict，
  Responses使用text.format。模型/系统role分支及API key优先级均有具体原请求，不升级或强制路由。

实现据此使用业务schema/validator与窄StructuredChat分工；继续复用既有JS JSON/UTF16工具，
无需新增依赖或修改Embedding。上述只证明原观测，Python RED/GREEN与平台验收另记实施报告。

第二份独立supplement归档19项，保留首117项：gpt-4-codex同时选functionCalling和Responses，
工具变为Responses扁平shape、strict:null、text:{}；坏arguments在converter丢弃，没有效匹配
仍undefined。Responses解析false/0/字符串/数组直接进入应用，不把falsy当null。原日志读取
entities.length（包括object自有length）；HTTP成功error对象由converter按code/message抛出。
SDK先拼base与path，再按URL/searchParams重编码query；base内尾随空格成为路径%20而非先trim。
数值1e309首轮JSON成功但Zod报含received:Infinity的number错误。上述19项先产生9个真实
Python差分失败再修对应窄分支，不改原model/prompt或既有golden。


### 独立审查补证映射（I1/I2/M1，2026-12-01）

固定依赖源码复核确认三处遗漏，先补此映射再实施；原117+19观察不修改。

| 原路径与规则 | Python落点 | 新原运行证据 |
| --- | --- | --- |
| OpenAI6.49.0 `lib/parser.mjs:88,145–150`：Completions在正文parse前遍历`toolCalls || []`，每项type须为function；truthy非迭代对象抛TypeError。此处无params.tools时`function:null`不会被额外拒绝 | `structured_chat.py`的choice首轮，保留JS真值/迭代/type读取与顺序；不是自定义响应schema | 独审原loopback的tool_calls对象失败、function:null成功控制；正式`review.json`已独立保存 |
| LangChainOpenAI1.5.6 `converters/responses.js:208–255`：SDK JSON parse后、response.error检查后，所有message的output_text仍执行annotations.map；parsed存在不能提前跳过转换 | `structured_chat.py`在返回parsed或function parser前执行该内容转换的可观察属性读取/失败；不为缺annotations补数组 | 独审与正式`review.json`均为missing annotations失败；原JSON有效/无成功日志，不将此当模型抽取质量问题 |
| LangChainCore1.2.5 `json_output_tools_parsers.js:148–156`：schema失败Text为`JSON.stringify(result,null,2)` | `structured_chat_schema.py`复用已有JS JSON编码（数字/键顺序/转义）后仅插入2空格缩进；不改变共享codec | 原1e20显示完整整数，Python原pretty指数为诊断偏差；原错误issues与成败均保持 |

只修移植差异，不更换模型、prompt、schema、路由、超时或重试。以上SDK文件已在
`dependencies.json`锁定；新增正式采集器`extraction_review.cjs`、`review.json`及manifest已记录同源、实际请求与原错误；4项补证先产生3RED/1通过，再修复，旧golden保持。
