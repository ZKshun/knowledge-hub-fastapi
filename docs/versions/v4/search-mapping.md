# v4 Search ES 与生命周期映射

2026-12-01，先行映射与实施补证。v3已经PR6合并；活动v4从已验收main `27015aee8abe612167c65cebffcf260f486ad078`创建，本文已以Git核对。原v4固定 `3199525bd11e7ea78de1c20217bb0b2ebab44420`。第1–7节是实现前固定的S/D映射；第8节记录先行提交后新增原版运行证据与适配，当前实现及限定验证见[实施记录](search-implementation.md)，尚不代表整版验收。原仓库仅以显式safe.directory的`git show <固定SHA>:path`只读核对，不读取真实.env。

本文承接[总映射](source-mapping.md)和[发布/MQ映射](publish-mq-mapping.md)，负责 **R4.5 SearchES** 与 **R4.6生命周期**，并规定RAG DELETE与Search分发在pipeline中的边界。先行映射中的候选签名由后续实施保持；运行结论独立标记。

**移植不是重写，不顺便优化；先映射再实现；不确定先查固定原版。** 本文标记为S的结论来自应用源码，D来自锁定依赖实际文件；后续运行结论R见第8节及独立证据。不能把TS类型声明或SDK说明视为形状校验。

| 需求 | 入口与模块 | 存储/失败恢复/对外边界 | 必须提供的证据 |
| --- | --- | --- | --- |
| R4.5 SearchES | Search消费者→orchestrator→独立SearchIndex→ES integration | 快照写入/单ID删除`kh_document`，不读双库；不加补偿/自动修复mapping；index异常通常nack，delete异常按精确catch边界 | S01–S06原trace、请求bytes、真实ES写读/替换/删除、确认结果 |
| R4.6 生命周期 | app PipelineRuntime/lifespan、Search initialize/close | 独立Search/Vector客户端及降级状态；保留v3资源/取消边界；不增加create/PATCH/归档/GET的触发 | S01/S07原启动/失败次序、独立降级、关闭及旧入口零新增副作用 |

## 1. 来源与可复用边界

| 固定v4文件 | Git blob | SHA256（Git blob LF bytes） |
| --- | --- | --- |
| src/pipeline/search-index.service.ts | 67d27115d2a3c451b47eaaa6f744c4a9c26b54f4 | d982600569161d2b51eaea07fb0331ecf18b5967bdd4777f95f011fb9225a74c |
| src/pipeline/pipeline.orchestrator.ts | 218b1dee484c1229573943c0460974a9b7b9b2aa | 42dde77380c1f432a6ac0d0ee396862068ebd72f59d5f8486c1af54d0eea2704 |
| src/mq/document-pipeline.consumer.ts | 760ced4537e0d023e40080a37bf1c996075bc1f3 | 96f821975b7c45022c8f1831a8c744d227c523e823e65213c99157ec1068c9f6 |

实读v3/v4最终树diff确认 `package.json`、`pnpm-lock.yaml`、`vector-index.service.ts`均无变化。可只读已存在v3锁安装副本研究相同版本依赖：JS Client8.19.2 / transport8.10.2；不是另装一个“最新”SDK。以下路径相对锁定包：

| 文件 | SHA256 |
| --- | --- |
| @elastic/elasticsearch/lib/api/api/index.js | 56c46ad45afcbc1eb5092c2ffd21e0fd9f4097cd045ba95dcf84a45b488dd390 |
| 同目录 delete.js | 7084ff74c287d377aa7a8d12977bd8412efb40343564bad79412ba11502f893f |
| 同目录 indices.js | c1a94055b5bf072fe61a103bf11f9cc1fafa556c73ed5d99a360c153f3723637 |
| 同目录 cluster.js | 0203a5a246c660fa27d17ec9866479e5acfb862cc563c76b156aa8f583c81dbf |
| 同目录 delete_by_query.js | 0c65cd7c34b8b22fd574ef48df35d1c757dcd6c3fb443483953dcd3f86089a7e |
| @elastic/transport/lib/Serializer.js | 2cb24dbefb5a31f04a3690d13b530e59c563ecb0d79652e26960c9b959424bda |
| @elastic/transport/lib/errors.js | 6f0cf73de062ac60d4b742bf8f9ecf7247134daeb7a5d8f00c2f203735f6fa73 |

v3已处理的基础transport应复用：单层重试、600秒headers/body阶段、每node256连接、SDK内部重试关闭、serializer、取消/关闭。v4新增API的参数/path/body仍须真实wire采证，不以基础transport已验收替代新API验证。

已验收Python起点核对：`app/pipeline.py`目前构造一套Rabbit、Chunker、Embedder和Vector，bind_reader时创建四依赖orchestrator及一个consumer；`app/lifespan.py`在bind之后await Rabbit.initialize，再安排RustFS并await Vector.initialize，最后暴露app.state。现`PipelineRuntime.close`关闭顺序为Rabbit→Vector→Embedder，外层随后释放双库。`models.VectorIndex`仍只有delete_by_doc_id/index_chunks；没有SearchIndex或Search客户端。不能由这些v3顺序直接宣称原v4两ES provider的异步初始化/销毁顺序相同。

## 2. R4.6生命周期与R4.5索引初始化（S）

`SearchIndexService`独立持有Client，不与Vector共享实例或“不可用”状态。enabled只有精确字符串false关闭；关闭时不构造Client、不验证node。启用时`new Client({node})`在try外，因此构造失败阻断初始化。之后try内为health→读取`health.status`用于日志→ensure：HEAD exists→不存在则create。异常后es=null，不后台恢复。

- health不要求green/yellow；但不能抹掉日志表达式本身的行为：SDK若返回null，`health.status`访问会抛错并禁用；普通对象没有status仅打印undefined。此细节需受控HTTP补证。
- 与Vector不同，Search的create **没有**捕获`resource_already_exists`竞态；HEAD404后PUT创建竞态失败会进入总catch并把Search禁用。不可复制Vector的竞态吞错。
- create仅传`mappings.properties`，没有settings、IK analyzer、分片/副本/refresh_interval定制；已有索引不更新mapping。
- properties顺序与名称：`id:keyword, title:text, summary:text, content:text, tags:keyword, status:integer, categoryId:keyword, authorId:keyword, publishTime:date`。其余字段由ES默认动态处理，不能过滤或改snake_case。
- 成功后每次index不ensure索引。若索引后来被外部删除，后续行为由ES默认自动建索引/错误决定，应用不补建原mapping。
- close只关闭仍保留的Client；失败init丢弃对象的Python资源释放按v3已接受的释放原则，不变成重连或业务重试。

R4.6实施约束：在Runtime添加独立Search实例并与Vector一起注入orchestrator，两个queue handler必须在Rabbit初始化前注册；新Search资源一经拥有即纳入关闭栈，部分启动失败仍清理，不提前发布ready状态。原Nest的provider列表是Vector→Search，但两者的实际异步启动先后、是否并行及销毁次序尚未运行观察，正式采证后固定。业务查询失败后的Search禁用不得降级Vector；无API key的原Embedding构造失败、MQ初始化阻断启动、ES应用级降级三者仍保持不同。旧create/PATCH（含status=2归档）/GET不触发Search或RAG，细节由[发布/MQ映射](publish-mq-mapping.md)统一。

## 3. R4.5精确请求规划（S + D，未采R）

SDK实际生成文件不是全字段validator。`Serializer.serialize`使用JSON.stringify；query经qserialize再node:querystring.stringify。固定Client vendor JSON Content-Type是`application/vnd.elasticsearch+json; compatible-with=8`；继续按v3 transport适配，具体wire头重新比对。

| 应用调用 | 固定JS SDK method/path/query/body |
| --- | --- |
| cluster.health() | `GET /_cluster/health`，无body/应用query；cluster.js:186起 |
| indices.exists({index:'kh_document'}) | `HEAD /kh_document`，无body；indices.js:564起；Transport.js:508–549将正常HEAD转true、HEAD404转false |
| indices.create({index,mappings}) | `PUT /kh_document`，body=`{"mappings":{"properties":…}}`，无settings/应用query；indices.js:217起 |
| index({index,id:String(doc.id),document:{...doc,indexedAt:now},refresh:true}) | `PUT /kh_document/_doc/<encodeURIComponent(id)>?refresh=true`；body直接为document对象，**没有document外层包装**。index.js:24起仅判断id是否nullish；应用已String，通常永远走PUT，包含空字符串ID |
| delete({index,id:documentId,refresh:true}) | `DELETE /kh_document/_doc/<encodeURIComponent(documentId.toString())>?refresh=true`，body=undefined，不发送{}或JSON null；delete.js:24起无id预校验 |
| RAG deleteByDocId(id) | 沿原Vector：`POST /kh_chunk/_delete_by_query?refresh=true`，body含`query:{term:{document_id:id}}`；传入id值原样，**不String**、不改成ES `_id`删除 |

### Index与Delete的ID区别

Search INDEX取**内层doc.id**；外层消息documentId只用于日志，内外不一致不修正。`String(doc.id)`：缺失→`"undefined"`、null→`"null"`、bool/number按JS文本、数组按join、普通对象`"[object Object]"`；空数组或空字符串得到`""`，仍传非nullish id→PUT尾斜杠。不是自动ID的POST。

DELETE直接给SDK原始documentId。undefined/null在`.toString()`处抛错，尚无HTTP；普通数值/boolean/array/object按各自方法转换，空数组/空串仍构造尾斜杠路径。直接service的SDK抛错通常落其catch后返回；consumer此前的日志转换可以是另一个失败点，见第5节。

`encodeURIComponent`与PythonSDK `_quote`不完全相同：JS不编码`!'()*`，会编码逗号、斜杠等；Python8.19 `_quote`safe=",*"，会保留逗号，且其它符号集不同。JS遇lone surrogate抛URIError；不能UTF8 replacement后悄悄发不同ID。

**已从Python SDK读到的适配陷阱：** `SKIP_IN_PATH=(None,'',b'',[],())`。`client.index(id='')`会改成POST自动ID；`client.delete(id='')`会先ValueError。这两处不等于原SDK。最小候选是新Search integration窄函数明确构造源path并调用现有client.perform_request，复用既有transport/serializer/产品检查；正常和异常ID用同一源码规则，不按fixture分支。正式采wire后再定落点，不全局改v3 API默认。

## 4. Index文档展开和字段（S + JS语义）

`document:{...doc,indexedAt:new Date().toISOString()}`为浅展开整个输入，保留未知字段和camelCase，并覆盖输入indexedAt。字段已存在时其插入位置不会因覆盖移动；没有该字段时在其他枚举字段后追加。ES index为替换整条文档，不是_update、merge或bulk。

入口声明Record不是运行校验；orchestrator仅`if(!document)`：

| 输入快照 | JS分支 / service推导 |
| --- | --- |
| undefined/null/false/0/-0/空串/NaN | INDEX跳过且正常return；实际MQ JSON可传1e309→Infinity，字面NaN不合法 |
| `{}` / `[]` | 都是真；id缺失→`"undefined"`，body至少indexedAt。Python不能用普通bool空容器跳过 |
| 非空数组 | own index键展开为对象`"0"...`，不是数组body；id通常undefined |
| 非空字符串 | own UTF-16 code-unit index键展开，非BMP字符可拆两个lone surrogate并由JSON stringify转义；id通常undefined |
| true/非零number | own enumerable键为空，body只有indexedAt；id通常undefined |
| 普通JSON对象 | 所有own enumerable字段浅复制，数值字符串键按JS对象枚举顺序，不做DTO白名单/下划线映射 |

JSON.stringify省略对象内undefined，数组内undefined变null；非法非有限数转null，lone surrogate按JSON规则转义。实际MQ JSON已消去部分不可达值，**应用层直接probe与consumer可达shape必须分开标注**。本版不为不可达函数/Symbol写通用JS解释器。

`String`也不是对任何JSON对象都成功：`{toString:1}`等覆盖转换方法可能导致TypeError。需至少一例验证直接service、orchestrator和consumer哪个边界首先失败，不能TS标注string后跳过。

## 5. 编排、错误与确认（S + D）

| 分支 | 顺序/异常边界 |
| --- | --- |
| RAG DELETE_BY_DOC_IDS + documentIds?.length truthy | 逐ID顺序await vector.deleteByDocId；不读PG/Mongo、不chunk/embed、不去重；完成return。字符串按JS for-of迭代；有truthy length但不可迭代对象会抛错 |
| RAG DELETE空/缺IDs/未知type | 按源落忽略分支return；不用新schema拒绝 |
| Search DELETE | 直接await search.deleteDocument外层documentId，不访问快照/reader；未知/缺ID也不预校验 |
| Search INDEX | 仅JS truthiness gate；直接await search.indexDocument快照，不查PG/Mongo，不核对状态/版本/外层ID |
| Search其他type | 警告并return；case敏感严格相等 |

Search index没有应用catch，SDK retry用尽或coercion/URI/serialization失败向consumer抛，Rabbit nack(false,false)。Search delete的try包住SDK调用；常见Error.message含`404`只决定是否warn，其他常见错误同样吞下，随后仍记“已删除”并返回→通常ack。不能按HTTP statusCode替代原message子串判断（例如500 message含404也静默）。RAG删除复用Vector既有吞错，一般ES错误不使整条消息失败。

两个必须保留的细化待采证点，纠正“任何删除错误必ack”的过度推断：

1. 固定`errors.js` ResponseError在body不是对象时可直接把`meta.body`赋给message；HTTP错误JSON `false`/数字等可能让message不是string。Search catch调用`message.includes('404')`本身可再抛TypeError，从而nack；Vector对应`.includes('index_not_found')`也有同类边界。这里是D源码推导，须真实受控HTTP取证，不能直接断言测试已通过。
2. consumer进入orchestrator前先插值日志`body.type/taskId/documentId`；JSON对象带坏toString可能在此先抛。direct Search delete对SDK参数异常的catch，不能证明整条consumer同输入一定ack。null根body同样在字段访问时抛错；沿用原UTF8/JSON解析边界，不加DTO。

初始化失败边界不同：health/exists/create普通异常会被总catch禁用；Client构造在try外；并发create冲突亦禁用，不能沿Vector“已存在视成功”。Search与Vector一方禁用不影响另一方Client。

## 6. Python职责与拟实施签名

| 原职责 | 最小落点/建议接口 | 不能增加的行为 |
| --- | --- | --- |
| SearchIndexService | `modules/pipeline/search_index.py`：独立`initialize/close/index_document(document:object)/delete_document(document_id:object)`，Clock只用于indexedAt | 不复用Vector的mapping/ensure每写前/竞态catch；不合并可用状态 |
| 新API path/字符串化边界 | `integrations/elasticsearch/`的窄Search请求适配，或同职责局部typed helper；复用create_client/perform_request | 不让Python生成API把空id改POST；不全局重写已验收v3传输 |
| Source对象浅展开/JS参数转换 | Search入口附近纯helper；能复用已有core json_values/UTF16规则时复用，实际差异再先映射 | 不做Pydantic文档schema、str(doc)、统一snake_case；不新增完整JS运行时 |
| orchestrator两分支 | models新增小SearchIndex协议；orchestrator注入独立实例，添加RAG DELETE前置分支及Search dispatch | 不加入DB查询、状态过滤、去重、删后重建/失败补偿 |
| 两consumer与app | 现MQ边界增加Search handler；app提供独立Client生命周期，构造consumer注册后初始化 | 不把RAG和Search队列合并；不提前为v4启动资源 |

接口object用于真实未经schema校验的JSON边界，不等于下游永久Any。正常内容与路径生成后尽快收窄；UNDEFINED必须复用现有singleton以区别missing与null，不能以PythonNone统合后丢失`"undefined"`/_doc/null等原差异。

以下签名按已验收Python现状拟定；不声明现在已有这些类/方法，也不改变外部消息schema：

```python
# modules/pipeline/models.py：业务端口，不暴露ES SDK类型
class SearchIndex(Protocol):
    async def index_document(self, document: object) -> None: ...
    async def delete_document(self, document_id: object) -> None: ...


# modules/pipeline/search_index.py：独立Client及kh_document业务规则
class ElasticsearchSearchIndex:
    def __init__(self, *, enabled: bool, node: str, clock: Clock | None = None) -> None: ...
    async def initialize(self) -> None: ...
    async def close(self) -> None: ...
    async def index_document(self, document: object) -> None: ...
    async def delete_document(self, document_id: object) -> None: ...


# modules/pipeline/orchestrator.py：现四依赖后追加独立Search端口
class PipelineOrchestrator:
    def __init__(
        self,
        reader: DocumentReader,
        chunker: Chunker,
        embedder: Embedder,
        vector_index: VectorIndex,
        search_index: SearchIndex,
    ) -> None: ...
    async def handle_rag_reindex(
        self, message_type: object, document_ids: object = None
    ) -> None: ...
    async def handle_search_index(
        self,
        message_type: object,
        document_id: object = UNDEFINED,
        document: object = UNDEFINED,
    ) -> None: ...
```

`UNDEFINED`来自既有`core.json_values`。默认值与业务入参宽度供consumer直接映射缺失字段，不能用空dict或空字符串代替。现RAG重建实现及模型不为Search扩大或重写；DELETE分支在现重建判断前按源加入。`Clock`只在可用Search的index路径、完成原ID转换后读取一次用于indexedAt；不是每batch时间，也不影响消息taskId。可选窄HTTP helper的名字由实施时确定，但必须保留第3节的统一原规则，不能引入按输入样例切换的请求路径。

## 7. R4.5 / R4.6先行采证矩阵（执行结果另见第8节）

| 组 | 必采控制 | 证据与断言 |
| --- | --- | --- |
| S01 初始化 | disabled+坏URL、enabled坏URL；health red/object无status/null；exists true/false/error；create成功/资源已存在竞态/失败 | 原生命周期trace、请求数method/path/body、是否保留Client、后续index跳过；分别区分构造throw与禁用 |
| S02 正常单文档 | 正常快照、内外id冲突、已有indexedAt、未知camel字段 | 精确PUT path/body/query；写后GET确认整文档替换；Clock时间独立核对，不删除字段归一化 |
| S03 ID | missing/null/0/false/空串/空数组/普通数组/对象；逗号斜杠空格中文`!'()*`；lone surrogate | INDEX和DELETE分别录制；是否请求、PUT/POST、精确百分号编码、异常落点。不能只用真实ES成功ID绕过SDK形状差异 |
| S04 快照shape | false/0/空串 vs空对象/数组、非空数组、BMP/非BMP字符串、true/数字、数值字符串键乱序 | 原dispatch与SDK wire；spread结果必须来自原版，不用Python生成expected |
| S05 删除错误 | 200/deleted、404 JSON对象/无body、400/500、message含404、HTTP错误body=false/0；传参undefined/null；bad-toString | 区分SDK前抛、SDK retry、catch内部再抛、consumer日志前抛；最终ack/nack与warn边界 |
| S06 RAG删除 | 重复IDs、空/缺IDs、字符串IDs、带length不可迭代对象、数值/null/object数组元素、Vector disabled | 精确顺序/请求body、零DB/chunk/embed；常见错误吞掉后继续，异常形状的真实确认结果 |
| S07 独立性 | Search初始化失败Vector正常，反向亦然；INDEX/DELETE乱序与重复 | 两Client状态不共享；无版本栅栏/重放抑制，允许晚到INDEX恢复已删记录 |

HTTP模拟用真实loopback server与锁定Node SDK；真实ES验证只操作独立v4测试index/合成ID。涉及删除request，应先完整采`method/path/body`，不能把无请求的Python本地ValueError伪装成原服务器拒绝。时间/UUID仅按本来非确定部分比较；原字节、schema异常、请求是否发出均不放宽。本版映射先提交并固定后，才进入这些原版采证及RED→实现→GREEN步骤。

## 8. 实施前原版运行补证（R，2026-12-01）

先行映射提交 `d355729e9af9d41a923b8bb6f02193ad0e3989d6` 后，使用固定 v4 编译文件、
Node22.23.2 / JS Client8.19.2 / transport8.10.2 完成 50 组真实 loopback 请求采集。
原输入、请求原 body bytes（UTF8/base64）、method/path、步骤异常及日志保存在
`tests/fixtures/contracts/v4/search/`，`manifest.json`绑定源码、编译文件、锁、recipe和逐文件SHA。
`scripts/legacy_v4/search_capture.cjs`只冻结new Date默认值；没有替换SDK请求/错误实现。
原真实ES59200另存 `real-es.json`及独立manifest，首次创建kh_document，八阶段仅操作
`v4-search-contract-replace`，最终仅清该ID，未删除整个索引。

- 空ID/空数组原wire均为PUT或DELETE尾斜杠，逗号编码`%2C`，`!'()*`保留；lone surrogate
  的index为URIError，delete的URIError被catch后正常返回。missing/null delete无HTTP。
- 原direct service对根null/undefined index抛TypeError；空容器、数字、字符串均照原spread。
  consumer的truthy gate与direct service观测不能混为一谈。
- delete HTTP错误body=false/0/42均在catch内抛`TypeError: message.includes is not a function`；
  null/数组/普通对象错误正常吞掉。bad-toString的delete参数错误进入catch后，又在日志插值
  抛`Cannot convert object to primitive value`；禁用分支也保留该字符串转换错误。
- health=null只发一次health后禁用；{}继续；health503重试共四次；Search create竞态禁用。
- 真实ES确认整文档替换清除旧字段、重复写/删无幂等去重、DELETE之后晚到INDEX恢复记录。

Python先以有类型空实现跑实际行为断言得到50 failed/1 hash passed；真实ES无mapping得到
1 failed，均是缺失职责导致，日志在本地工作记录。下一步实现使用Search局部值转换与请求
适配；不改变既有Vector serializer/API，不将非字符串错误message提前str化。

两项实施适配边界已由原wire和共同调用确认：Search专属HTTP node使用
`URL(..., encoded=True)`保留SDK已经编码的`%2C`；公共node新增窄_request_url扩展点但
默认仍返回原字符串，client工厂默认类不变，因此v3 Vector路径不变，29项原ES回归单列。
consumer日志与Search ID都需要同一JSON可达JS String/属性访问：实现落点统一为
`core/js_values.py: js_string(value: object)->str / js_property(value: object,key: str)->object`，
只移动已采证的原语，Search局部显式兼容导出旧名。`UNDEFINED`及JSON codec仍复用原
`core/json_values.py`，不改v1 JSON规则、不让MQ反向依赖ES；SDK `.toString`/URI/spread
仍留Search适配，未扩成完整JS解释器。

额外三组 `error-shape.json`真实HTTP补证：原SDK的`error.type`可作为非字符串message
原样抛出（含`{toString:1}`），Search delete随后在`.includes`处抛错。适配异常构造器
不能提前String(message)，否则将原ResponseError换成TypeError并被delete catch吞掉。
补充断言已得到1 RED/2 GREEN，修正只将message字符串化推迟至实际展示，原50组证据不变。

`transport-edges.json`五组R补证确认：原每个2xx请求都校验产品头，初始化时缺失会禁用；
初始化成功后index缺失仍抛ProductNotSupportedError。299与无Location的302不被原视为
ResponseError，delete302也不产生失败warn。Python生成client只首次校验且将299/3xx抛错，
五组实际RED后由Search窄request适配解决：每请求取共享transport的options视图，忽略
299–399的Python状态拒绝，并保持每次产品校验；原产品错误名/message单独映射，不当作
HTTP错误body。Vector及其默认client未改变，没有应用级新重试或请求。

## 9. 独立审查I1–I3补证与修正映射

独立审查者另行运行固定原Search/SDK与Python的真实loopback，确认三个未被原92项覆盖
的移植差异，原50组及既有补证不改。本轮仅修下面三处，先固化原输出和正式RED：

| 审查项 | 原源码与真实观测 | 最小Python落点 |
| --- | --- | --- |
| I1 HEAD302 | transport8.10.2 Transport.js:519–551：HEAD状态<400返回true，404返回false；302无Location时原不创建索引，继续正常文档写删 | search_request按实际meta.status返回HEAD布尔，不复用Python仅2xx为true的HeadApiResponse.body |
| I2 Location302 | UndiciConnection.js:96–127直接pool.request；原文档PUT收到302+Location后不跟随，Python aiohttp默认新增PUT /redirect-target | 共享HTTP node新增默认True的窄redirect参数，Search子类显式False；Vector保留原Python默认行为，不在本项扩大修复 |
| I3 caused_by数组 | errors.js:138、213–214的isObject为非null object，包括数组；error.type=false、caused_by=[]会拼成字符串message，原index抛ResponseError、delete warn后返回 | Search的caused_by判断按dict或list，保留其他已证非字符串message再抛的分支，不统一str(message) |

正式新增 `review-regressions.json`及独立manifest/采集器，保留原审查3组请求、错误和日志。
根将修复期间的完整套件运行明确标为修复前证据，修正后仍需统一重跑；此前92 GREEN
不是对这三个新分支的证明。修复者只提供定向GREEN，I1/I2/I3由原独立审查者复核关闭。

执行结果：正式3组loopback断言先3 RED、1来源完整性GREEN；按表逐项修正后，原92项加
本轮3回放/1来源校验共96 passed、0 skipped、15.94秒。新原输出与独审原输出逐字节一致，
SHA256 `cbf8b07e33b9e7c0eed7a66b2705b3ad40c56f8847c65730084740067b8338dc`；来源脚本与
固定编译文件均由独立manifest绑定。Ruff10文件、strict mypy7文件、Node脚本语法检查通过。
完整证据和命令见[实施补记](search-implementation.md#独立审查i1i3修正)，独立关闭仍待复核。
