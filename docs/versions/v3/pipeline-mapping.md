# v3 分块、Embedding 与索引编排映射

**这是移植不是重写，不许顺便优化；先产出映射再写代码；不确定先从固定原项目找答案，仍不确定且涉及关键决策才询问用户。**

本文保留先行提交的职责与接口建议；随后追加的原版实测与SDK补证均先于对应修复。当前生产实现已落盘并处于验证阶段，结果见[验收记录](acceptance.md)。映射不代替运行验收；原版采证推翻静态推导时，先修订映射并保留证据，再改实现。

## 来源与证据等级

- 原 Nest v3 固定 SHA：`96707be645ed649dbf306b2c8585016dbb4f7ebc`。
- 已移植原 v2 SHA：`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`。
- 原 v3 的父节点是 `bb4a0625cc4011fc065ad1eb4fe0b5ebdb50dc2d`；该父节点与上述原 v2 的业务树相同，差异仅为 `.env.example` 是否存在。因此不根据分支祖先关系臆造业务变化。
- Python v3 从已合并的 main `4470019085ff7a713eb7d89c6b75994b6db0c7a2` 派生；对应 Issue #5。
- **S（源码）**：固定 Git 对象中的应用代码。**D（依赖）**：与 v3 锁版本一致、已存在的依赖文件静态阅读。**R（运行）**：原版真实执行观测。先行提交时仅有S/D；此后追加R级原版观测及回放，具体归档与结果见下文和[验收记录](acceptance.md)。不把类型声明、注释或预期输出当作R。
- 原文件行号以下均对应固定 SHA，可用 `git show 96707be645ed649dbf306b2c8585016dbb4f7ebc:<路径>` 复核。原仓库只读，不切分支、不读真实 `.env`。

## 范围与现有架构衔接

原版链路是发布后投递 `BY_DOC_IDS` 消息，由**同一 Nest 进程**中的 consumer 调用管线；管线加载当前 PostgreSQL/Mongo 数据、分块、Embedding、写 ES `kh_chunk`。没有 Outbox、持久任务表、版本事件、消费幂等、独立 worker 启动入口、知识图谱或向量检索 API。不得从路线图或“RAG / KG / ES”注释添加功能。

Python 管线放在 `src/knowledge_hub/modules/pipeline/`，Embedding适配放在`integrations/llm/`。文档HTTP/发布写入、RabbitMQ拓扑/确认、ES客户端与mapping的完整实现由各自映射负责；这里定义它们与管线的边界。文件按真实职责组织，不为行数拆分通用工具。只复用语义一致的`core.identifiers.DocumentId`、`core.text.content_length`、`javascript_trim`；不能把Python `len`/默认`strip`当成JS等价物。

现有 `documents.DocumentStore.get` 含 v1 pending 门禁与文档锁，`ContentRepository.get` 要求完整正文快照字段；原管线仅执行 PG findOne、Mongo lean 后读取 `content ?? ''`。因此不能复用带v1门禁的get。现由`documents/pipeline_reader.py::PostgresMongoDocumentReader`提供公开读取适配，不继承v1文档锁或pending检查，以原查询/缺失/错误边界为准，不让 pipeline 导入其私有仓储，也不借本版撤销 v1 已接受的恢复机制。已归档并发交错以实际采证为限，不宣称所有跨边界调度均已穷尽。

## 文件与职责映射

| 原版入口 | Python 目标 | 保持的职责与边界 |
| --- | --- | --- |
| `pipeline/types/pipeline.types.ts:11–53` | `modules/pipeline/models.py` | 纯数据类型、输入/输出与小协议；不含 Pydantic、ORM、SDK、隐式 I/O 或额外业务校验 |
| `pipeline/chunking.service.ts:41–139`、固定 TextSplitter | `modules/pipeline/chunking.py` | `ChunkingService`：配置数值语义、UTF-16 分割/合并、标题继承、稳定 chunk ID、metadata/块总数 |
| `pipeline/embedding.service.ts:21–78`、固定 LangChain/OpenAI 链 | `integrations/llm/embeddings.py`及同目录SDK兼容模块 | `EmbeddingService`：空批次、配置和分批编排；通过注入适配器保持固定 SDK 的并发/重试、请求参数、响应顺序 |
| `pipeline/pipeline.orchestrator.ts:43–145` | `modules/pipeline/orchestrator.py` | `PipelineOrchestrator`：宽松消息入口、先加载全列表、逐文档处理、日期映射及精确 catch 边界 |
| `pipeline.orchestrator.ts:109–145` 的双库读取 | documents 公开读取适配 → `DocumentReader` | 每 ID 先 PG 后 Mongo，输入顺序/重复保留，缺失 PG 跳过、缺失正文空串；新 session 不跨并发任务共享 |
| `vector-index.service.ts:61–124` | ES 业务适配 → `VectorIndex` | 删除吞错、bulk 可抛错；ES 禁用/不可用时方法返回，不改变上游 Embedding 调用 |
| `document-pipeline.consumer.ts` | worker 消息适配 → orchestrator | UTF-8/JSON 解析、原字段访问、ack/nack；不得用更严格的 DTO 把原正常返回变成拒绝 |
| `pipeline.module.ts`、`app.module.ts` | app lifespan 装配 | 生命周期内创建/释放共享客户端，缺 Embedding key 的启动失败不能被 MQ/ES disabled 掩盖 |

## 现行接口快照（由先行设计校正）

这些是内部 Python 接口，不增加 HTTP 字段、消息字段或新存储。数据类按既有代码使用 `dataclass(frozen=True, slots=True, kw_only=True)`，序列顺序可见；不可变块通过 `replace` 赋向量即可，不改变原外部行为。

| 类型 | 字段与含义 |
| --- | --- |
| `PipelineDocument` | `id: DocumentId`、`title: str`、`content: JsonValue`、`status: int`；`summary/category_id/author_id/team_id/tags: str \| None`；`is_public: bool \| None`；`view_count/like_count/comment_count: int \| None`；`publish_time/created_at/updated_at: datetime \| str \| None`。reader边界保留原BSON对象（Code/Date等），不先转换成字符串；只有原生str进入分块。可选字段保留原DTO映射，不新增业务规则 |
| `ChunkInput` | `content: str`、`document_id: DocumentId`、`document_title: str`；`category_id/author_id/team_id: str \| None`、`doc_status: int \| None`、`publish_time: str \| None`。时间已由 orchestrator 转成原毫秒 UTC ISO/null |
| `DocumentChunk` | `chunk_id: str`、`document_id: DocumentId`、`document_title/content: str`、`heading: str \| None`、`chunk_index/total_chunks: int`；其余 metadata 同 `ChunkInput`；`embedding: list[float] \| None`。None 代表尚无向量，空列表保留；ES 两者均省略 embedding |

协议及公开方法签名如下；协议放在 `models.py`，不引入万能基类：

```python
class DocumentReader(Protocol):
    async def get_document(self, document_id: DocumentId) -> PipelineDocument | None: ...


class Chunker(Protocol):
    async def chunk(self, params: ChunkInput) -> list[DocumentChunk]: ...


class Embedder(Protocol):
    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]: ...


class VectorIndex(Protocol):
    async def delete_by_doc_id(self, document_id: DocumentId) -> None: ...
    async def index_chunks(self, chunks: Sequence[DocumentChunk]) -> None: ...


class ChunkingService:
    def __init__(
        self, *, chunk_size_tokens: float = 512, chunk_overlap_tokens: float = 64
    ) -> None: ...
    async def chunk(self, params: ChunkInput) -> list[DocumentChunk]: ...


class EmbeddingService:
    async def embed(self, text: str) -> list[float]: ...
    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]: ...


class PipelineOrchestrator:
    def __init__(
        self,
        reader: DocumentReader,
        chunker: Chunker,
        embedder: Embedder,
        vector_index: VectorIndex,
    ) -> None: ...
    async def handle_rag_reindex(
        self, message_type: object, document_ids: object = None
    ) -> None: ...
```

`object` 仅用于未经验证的 MQ JSON 边界，进入正常路径后缩窄类型；不能为了 mypy 把它改成提前拒绝非法输入的 Pydantic schema。原消息 `documentIds` 为字符串、数组含非字符串/null 等异常形状的行为须由原运行确定后再落实窄化与数据库适配。正常字符串 ID 路径使用 `DocumentId`，不先 `int()`/`strip()` 改变 PG 原生转换。

固定SDK的wire/base64/错误/重试兼容及应用配置、分批编排均由`integrations/llm/embeddings.py`及同目录模块承担；未建立重复的pipeline/embedding包装层。适配器与底层HTTP的构造及错误边界已由受控HTTP采证落定：最底层 transport 只执行一次 HTTP 尝试、返回可缩窄的 JSON/HTTP 错误；每条兼容规则只在一处实现，不能叠加两套重试、拆批、排序或维度验证。key/baseURL/model/dimension/batch 配置由 app 显式传入，不能在 import 时读取环境/联网。`embed`保留取批结果首项的源行为；异常或空结果按已归档SDK行为处理，不伪造零向量。

## 分块规则（S + D）

1. 配置 `Number(config.get('RAG_CHUNK_SIZE', 512))`、`Number(config.get('RAG_CHUNK_OVERLAP', 64))` 后各 `Math.floor(value * 2.0)`；实际默认 1024/128 **UTF-16 单元**。没有应用层正整数校验。空串、NaN、Infinity、负数/小数按 JS 与固定依赖处理，不能被 Python settings 顺便收紧；显式 null 与不存在不得用 Python truthiness 或 null 合并写法混为默认值。
2. TextSplitter `lengthFunction=text.length`；构造时 `overlap >= size` 抛 `Cannot have chunkOverlap >= chunkSize`。`keepSeparator=true`，选择第一个在文本中出现的分隔符；字面量转义后的 lookahead 保留分隔符。最后空分隔符是 JS `split('')`，允许拆开代理对。
3. 有序分隔符为 `\n# `、`\n## `、`\n### `、`\n#### `、`\n##### `、`\n###### `、三反引号后双 LF、`\n\n***\n\n`、`\n\n---\n\n`、`\n\n___\n\n`、双 LF、LF、空格、空串。不能换成 Python LangChain 的语言表或默认行为。
4. 小段用 `length < chunkSize`；等长也走超长分支。递归使用剩余分隔符；合并采用原 FIFO/overlap/size 条件，join 后 JS trim。算法若由固定 MIT 源移植，保留精确版本、文件与许可归属，由公共 NOTICE 统一登记。
5. 应用先检查 `content?.trim()`，空则 `[]`。每段再次 trim，空跳过；标题正则 `/^(#{1,6})\s+(.+)$/m` 取**第一个**匹配的 group 2，再 trim；空标题不更新当前标题。
6. 继承当前标题，且本块无标题正则匹配时，在切分结束后加 `heading + '\n\n'`，没有 `#`。前缀可使最终文本大于 chunkSize，不二次切分/截断。
7. `chunk_id = sha256(NodeUTF8(documentId + ':' + 有效块index)).hexdigest()`，64 字符；不含正文、文档名、taskId 或内容版本。原 `slice(0,64)` 没有缩短 SHA256。
8. 有效块从 0 编号，最后回填 total；metadata 不清洗，embedding 尚未设置。JS trim/正则换行及 UTF-8 代理项编码需分别验证，不能用文本归一化掩盖差异。

## Embedding 规则（S + D）

| 层 | 确定规则 | 待运行边界 |
| --- | --- | --- |
| 应用配置 | key 优先 `EMBEDDING_API_KEY \|\| DASHSCOPE_API_KEY \|\| OPENAI_API_KEY`；都空抛 `未配置 EMBEDDING_API_KEY / DASHSCOPE_API_KEY / OPENAI_API_KEY`；MQ/ES 禁用仍要求 key | 空值、构造顺序、启动错误呈现 |
| 模型配置 | 默认 DashScope `https://dashscope.aliyuncs.com/compatible-mode/v1`、`text-embedding-v3`、Number dimension 1024 | 非法数值、baseURL 尾斜杠、环境默认影响 |
| 批次 | Number batch 默认 10；有限正数取 min(value,10)，否则 10；**不取整**。空 texts 直接 [] | 小数批次；0/NaN/Infinity/空值；1/10/11/21 条 |
| LangChain 分组 | chunkArray 按 floor(index/batchSize) 分组；`stripNewLines=false`；默认 maxConcurrency=2；Promise.all 按批次顺序收集 | 多次 embed_batch 共享实例的并发限额、首错时在途请求行为 |
| 请求 | LangChain `{model,input:batch}`，dimension truthy 才带 dimensions；OpenAI SDK 默认补 `encoding_format:'base64'`；POST `/embeddings`、Bearer | 精确 JSON/头、代理项、JSON 数值、错误响应 |
| 响应 | SDK Buffer base64→Float32Array→number[]；LangChain 按 response.data 数组位置取 embedding，**不按 index 排序** | 错序/缺少/多余项、非 base64、float32 特殊值；无额外长度/维度校验 |
| 重试 | SDK maxRetries=0；LangChain AsyncCaller 默认 maxRetries=6、randomize=true、并发2；SDK默认请求超时600000ms | 原错误分类/退避/Retry-After/取消；不能直接沿用 Python SDK 默认 |

AsyncCaller 静态代码对 400/401/402/403/404/405/406/407/409、Abort/Cancel/ECONNABORTED、insufficient_quota 等停止重试；429 另有 quota/Retry-After 分支。正式错误映射必须以本地受控 HTTP 原版观测补证；不为追求“更可靠”扩展重试，也不调用收费远程模型获取测试期望。

Python 不必复用同名 LangChain 包；选择薄适配器或官方客户端的条件是上述规则和原运行证据一致，而不是 API 名称相似。此映射没有锁定新 Python 包，也没有授权安装；依赖选择由总计划与 wire 采证落定。

## Orchestrator 时序与错误边界（S）

| 阶段 | 原版行为 | 外部结果/禁止变化 |
| --- | --- | --- |
| 入口 | `type !== 'BY_DOC_IDS' \|\| !documentIds?.length` 时 warn/return | 外层正常 ack；不能把未知类型/空 ID 列表改成错误 |
| 加载 | 逐输入 ID：PG `{id,deleted:false}`，不存在跳过；存在则 Mongo `{_id:contentId,deleted:false}` lean，缺正文 `''`；**先加载全部** | 保留顺序/重复；无 Published/isPublic 过滤；不要边加载边索引 |
| 加载错误 | load 在逐文档 try/catch 外 | 传播到 consumer，nack(msg,false,false)，不重入队；此前尚未进入索引循环 |
| 空正文 | `!doc.content?.trim()` 在 delete 前 return | 留下该文档旧 ES 块，不改成清空 |
| BSON Code | 真实原loader保留Code对象，`doc.content?.trim()`抛错，尚未delete；空Code同样是对象，optional chaining只保护null/undefined | PyMongo Code继承str，不能用isinstance将其当作JS字符串；正式orchestrator只把type为str的值作为正文。reader保留Code/日期等原值，不为分块转字符串 |
| 单文档 | delete_by_doc_id→chunk→无块则return→embed_batch(全部块正文)→按位置赋 embedding→index_chunks | 删除先于模型调用；后续失败不恢复旧块；不分块逐条写 ES |
| 日期 | Date/string 经 JS Date；无值或无效→null，否则 UTC ISO 毫秒字符串 | 不用本地时区或自动截去毫秒；正式双库reader的PG日期路径已有观测；不可由PG日期列到达的任意字符串日期未穷尽，不宣称Python fromisoformat与JS Date.parse普遍等价 |
| 向量赋值 | 按 chunks 长度访问 embeddings[i]；少项可能 undefined，多项不用 | 不新增等长断言；最终 ES 对 undefined/空向量省略字段，受 SDK 实际返回行为约束 |
| 单文档错误 | 每篇 reindex try/catch，记录错误后继续下一篇 | 即使所有篇失败，handle 正常 return、消息 ack；不可改为整批 nack/自动重试 |
| 跨消息 | 一个消息内顺序；其他消息可同时处理 | 不新增全局任务锁/幂等表；数据库 session 不跨协程共享 |

ES 边界须配套保留：缺客户端时 delete/index 都返回；delete 的服务错误被记录并吞掉，bulk 错误可抛到逐文档 catch；index.ensure 重复检查、bulk refresh=true、稳定 `_id=chunk_id`。因此 ES 禁用/初始化失败仍会分块并调用 Embedding。空 embedding 不写字段；失败 bulk 中已成功项目不回滚。

publish HTTP 的 PG 保存→Mongo 读取→await MQ 顺序由文档发布映射负责，本管线不把它改成跨库事务。现有 PATCH/DELETE 在原 v3 没有新增 ES 同步调用，不得因“避免陈旧索引”顺便添加。

## 固定文件和依赖哈希

源文件 SHA256 针对 Git blob 原始字节；工作区 CRLF 不参与计算。

| 固定 v3 原文件 | 行数 | Git blob | SHA256 |
| --- | ---: | --- | --- |
| `src/pipeline/types/pipeline.types.ts` | 53 | `c969ccead008a3b8d0978d322d134c57a54efb54` | `69a6ea23b68095570603184f118da8006471d3e2880495e5bbdaac0f83ee71ae` |
| `src/pipeline/chunking.service.ts` | 141 | `add8904e1777f408824ffbeee825f6867fd70be5` | `6e517ba24f07f848d65ddb6b7950c659fe1ea96add7b273d46bdecc71d0a0643` |
| `src/pipeline/embedding.service.ts` | 80 | `d18b1b6ab363b6fbced56ed16fd02122c9cf7c3f` | `b1be433b092b23d63e07debd4915d2715d8c5ae4863e9ad38614953bf3d0c0a8` |
| `src/pipeline/pipeline.orchestrator.ts` | 148 | `ce6e0e6d482de3947e90052568da44189543248c` | `22c5db35a3d3ab7b16a056a715f461769a627daa20c6a52d2153da7e93f1d273` |
| `src/pipeline/vector-index.service.ts` | 206 | `6bfbe15d8d5318e3769a1d916c4dd41126fc897d` | `5d9a6b4915fad186b293b46a5c101c91fee99ed8efbb41b86d2a77334dea6ab2` |
| `src/pipeline/pipeline.module.ts` | 26 | `2b465eb3958a73e80c05cf1c8544eda26ff48391` | `aaaf73226edd55c63cb06a3f5d7e399b7b1c7928eaea4d975226756ade49322a` |

| 依赖、锁版本、许可 | 已读文件 | SHA256 |
| --- | --- | --- |
| `@langchain/textsplitters` 1.0.1，MIT | `dist/text_splitter.js` | `f2e167c5aebee0d79e3d88ad0f39128b7585444f70566659641b42bb1f140b42` |
| `@langchain/core` 1.2.5，MIT | `dist/utils/async_caller.js` | `7bea36b597fc869845560414aa443a717980b9386992cbd5719ba83cf4b3ee2f` |
| `@langchain/core` 1.2.5，MIT | `dist/utils/chunk_array.js` | `de5ff4e34585f0d002ead1f4e28d2524624819cf3cc757d71c5f29be475cfc7d` |
| `@langchain/openai` 1.5.6，MIT | `dist/embeddings.js` | `32d2c072dacf38f05006976ffcb654025bde6a2adce59cdf19d21a6f2c9ecbc2` |
| `openai` 6.49.0，Apache-2.0 | `resources/embeddings.js` | `d635c5c84aa9c4a3dc07fcf04b304c5f1ef06cb12c9b7a66afdcced078d0fc7f` |
| `openai` 6.49.0，Apache-2.0 | `internal/utils/base64.js` | `e1cb6f5fcaa74251279e5d0e6d9ca1e011af4b9cd9410a23c8974da600fcf8d9` |
| `openai` 6.49.0，Apache-2.0 | `client.js` | `7ceed4b8b719d529d76f46c8c2860bd445ad0c76dd1c187598489292951be7e2` |

邻接依赖锁：amqp-connection-manager 5.0.0/amqplib 2.0.1（MIT）；ES client 8.19.2/transport 8.10.2（Apache-2.0）。客户端包 range 与 compose ES 8.17.0 不是实际 npm client 版本。实施时若移植第三方代码，原完整许可证和来源文件须进入统一 THIRD_PARTY_NOTICES；本文件中的许可名称不能代替原文。

## 原版运行采证与实现检查

下表保留先行映射的采证矩阵，后续已形成分块101原样本、Embedding原26及新增27受控观测、reader/编排等证据；具体执行与复审结果见[验收记录](acceptance.md)。矩阵列出的所有泛化边界并非均已穷尽。期望来自固定原版，输入纯合成；不生成Python输出后把它当golden。

| 编号 | 原版采证 | Python 实现检查 |
| --- | --- | --- |
| P01 | 空白、恰好 size/±1、overlap 0/负数/相等/小数/NaN；CJK、emoji、代理项 | 完整 chunk JSON/顺序/ID/metadata；异常及发生阶段一致 |
| P02 | H1–H6、多标题、标题仅空格、CRLF/Unicode 行终止符、fence/水平线、长段 | separator、JS trim/正则、首次标题和继承前缀逐字符一致 |
| P03 | PG缺失/软删、Mongo缺失/null正文、重复ID、输入状态/可见性、第二个ID读取失败 | 先完成全列表加载；缺失跳过；错误传播；PG/Mongo调用顺序与无提前ES副作用 |
| P04 | 空正文已有旧块；delete失败；chunk空；Embedding失败；bulk部分失败；后续文档 | 旧块留存/删除时机、继续顺序、成功项不回滚及最终ack/nack |
| P05 | 本地受控 Embedding endpoint：1/10/11/21条、小数批次、换行、乱序index、少/多数据、base64 float32 | 精确请求/结果、并发2、按位置赋值、不排序/补零/新增维度检查 |
| P06 | 401/429+Retry-After/503、连接拒绝、超时/取消；多次并行embed调用 | 实际重试/错误分类及在途请求；原有随机退避以范围/顺序而非固定时刻验收 |
| P07 | MQ/ES disabled 且无key；ES启动失败；旧index不同dims；重复发布/update/delete | 启动/降级边界、仍调用Embedding、不自动升级mapping/添加索引同步 |
| P08 | 未知type、空IDs、null/primitive JSON、字符串IDs、混合ID数组、读取期间并发文档变更 | 原消息宽松程度和错误边界；不能靠更严的模型省略这些输入 |
| P09 | Date/string/null/无效日期及字符串时区；向量缺失/空/非有限数 | 日期和JSON/ES实际边界；声明类型不能替代运行行为 |

纯算法用固定原版输入/输出差分；HTTP 用本地受控服务采真实 wire；PG/Mongo/RabbitMQ/ES 用隔离真实实例验证副作用和消息确认。Mock 只用于定位精确故障点，不代替真实协议验收。未判定差异及未完成 R 项保留在验收记录，不将源码推导写成通过。

## 冻结与后续边界

本文件已完成实现前映射。接口与 source 规则作为后续总计划的输入；只在新证据或总计划协调明确接口修订时更新。总架构历史文档如仍含 v3 Outbox/内容版本事件等设想，应按固定源码与本轮“移植、不优化”约束纠正，不能反向扩大本版范围。后续采证、实现及限定复审已完成相应范围，整版状态以验收记录为准；保留本文件先行提交作为映射先于代码的依据。

## Embedding SDK 补充映射（2026-12-01，修复前追加）

固定源仍为上述 v3 SHA、`@langchain/openai1.5.6` / core1.2.5 / openai6.49.0。独立审查的10组真实回环HTTP与缩放timeout诊断已确认以下规则；随后新增观测已单独归档，原26例未覆盖。审查者在该阶段转实现；后续独立复审结果见验收记录，不将自行修复视为独立关闭。

| 固定原 SDK 入口 | 有效源规则 | Python落点/补证范围 |
| --- | --- | --- |
| openai `internal/parse.js:21–39`、embeddings资源与LangChain embedDocuments | 204→null；JSON且Content-Length=0→undefined；仅application/json或+json解析JSON，其他返回text；严格JSON拒绝NaN。null/undefined/data空值在LangChain取结果时产生不同TypeError，不能全部归并成map校验 | llm响应解析→结果提取保持阶段；复用core纯Node语法消息helper，app保留原public reexport，既有HTTP根级JSON限制不变 |
| openai `internal/utils/base64.js:43–47` | 实际Buffer.from(value,'base64')还接受JSON `{type:'Buffer',data:[...]}` / array-like，不只str/list；浮点按原byte转换/Float32解释，无维度检查 | llm decode按有限原输入补证；不引入新SDK或通用Buffer框架 |
| LangChain `utils/client.js:5–19` 与core `async_caller.js` | ContextOverflowError.fromError保留message/cause但不保留HTTP status，因此原400 context overflow仍可能7次尝试；APIError.makeMessage对truthy message/整个error的序列化有顺序 | 错误包装先于重试分类；保留原400/tool_calls附加诊断和401/404/429已有规则 |
| core `async_caller.js:85–95` | Retry-After先Number、再Date.parse；ISO过去日期给0而不是capacity；其他HTTP日期也按源范围解析 | 源日期规则有限补证与clock窗口；不擅自放宽成任意Python日期格式 |
| openai `client.js:531–555`、`internal/parse.js` | 有效timeout默认600000ms，只包围fetch取得headers，finally清计时后另读body；不是httpx各阶段600秒。已证100ms预算/300ms delayed-body原成功、Python失败 | 使用独立请求headers期限，body读取阶段不复用该期限；真实回环HTTP验证缩放阶段、EOF、取消/释放；不把缩放实测写成默认600秒实测 |
| LangChain embeddings constructor、OpenAI Client constructor/env | OPENAI_ORGANIZATION先按LangChain原值（含显式空串），未设置时SDK读并trim OPENAI_ORG_ID；SDK读trim OPENAI_PROJECT_ID。EMBEDDING_BASE_URL非空优先；为空时删除baseURL项，回退trim OPENAI_BASE_URL，再回退https://api.openai.com/v1 | Settings仅新增SDK所需字段；所有fallback采证拦截fetch或导向本地，绝不访问收费外网 |
| openai Client `OPENAI_CUSTOM_HEADERS` | SDK按多行首冒号拆header并trim，合并defaultHeaders；后者的LangChain User-Agent优先 | 作为同一headers环境来源补证，不扩展到未调用的webhook/admin API；仅合成值、回环/拦截wire |

新fixture manifest须绑定固定源Git字节/导出换行、原lock、compiled hash、精确SDK版本/关键文件、捕获harness与原output hash。无效clock-002诊断不进入正式golden；旧26例bytes保留。

补查固定Node22.23.2原生HTTP层：默认Undici connector connect=10秒、client headers/body inactivity=300秒；这与SDK独立600秒fetch期限是不同的计时器。Python适配保留分层期限，不把body设为无限等待；只做回环阶段/EOF/取消实测，不把这些原生长时默认说成已等待对应秒数验证。[固定connect源](https://github.com/nodejs/node/blob/v22.23.2/deps/undici/src/lib/core/connect.js#L79)、[固定client源](https://github.com/nodejs/node/blob/v22.23.2/deps/undici/src/lib/dispatcher/client.js#L223-L224)。未穷举TLS/DNS/代理/多平台全部原生网络行为。
