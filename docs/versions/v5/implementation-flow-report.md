# v5 学习讲义：从一次发布到实体关系图

本版移植固定 NestJS v5 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`，Python 比较起点为
已验收 v4 main `da60d315e888c7ba800b0b0fda9c9bcc1d051889`。**这是移植，不是重写；
不顺便优化，先映射再写代码，不确定先查固定原版。** 当前状态为 accepted：模块实现与
局部独立审查已完成，正式 CLI002 已通过且独立审计完成；本地与实现 Linux 全部2401项、源码/平台包均通过；
最终资料head CI与PR合并仍待完成。最新门禁见[验收记录](acceptance.md)，启动及运维实测见
[正式 CLI 记录](cli-verification.md)。

## 一、主要需求闭环：同一篇文档的三种索引

假设我们创建了 ID 为 `107` 的草稿《差旅报销办法》，正文中写着“财务部负责差旅报销”。
创建时仍只产生 PostgreSQL 元数据和 MongoDB 正文。v5 没有增加新的 HTTP 接口，也没有
让创建、上传、普通修改、归档或读取自动触发建图。变化发生在已有的发布和删除入口。

调用 `PUT /documents/107/publish`，原文档用例先保存发布状态和时间、读取正文，再调用
publisher。v4 已有 RAG 和 Search；v5 在两路之后启动 KG 投递，三条消息各有独立 taskId。
这些消息由同一 FastAPI 进程里的消费者处理，不是三个新增服务。HTTP 等待 publisher
返回或异常被用例捕获，不等待消费者完成；消息投递失败不会撤销已保存的发布状态。

| 管线 | 消息携带什么 | 消费时处理什么 | 写入结果 |
| --- | --- | --- | --- |
| Search | 当次发布的元数据和正文前1000个UTF-16单元快照 | 直接使用消息里的快照，不重新读文档 | Elasticsearch `kh_document` 文档 |
| RAG | 文档ID列表 | 重新读取PG/Mongo、分块、生成Embedding | Elasticsearch `kh_chunk` 文本块及向量 |
| KG | 文档ID列表 | 重新读取PG/Mongo、复用分块、逐块抽实体关系 | Neo4j文档、块、实体节点及关系 |

因此，如果用户在发布后、消费前修改了正文，Search 仍处理发布时快照，RAG/KG 则可能
读到后来保存的内容。这是三路输入的原始区别；本版没有添加共同版本号、事务快照或任务表。
三路也没有“Search 完成后才运行 KG”的依赖。

对于这份办法，成功的一个块可以产生“财务部”和“差旅报销”两个实体及其关系。Graph
同时保留文档与块节点，用 `HAS_CHUNK` 连接文档和块，用 `MENTIONS` 连接块与实体，用
`RELATED_TO` 保存有向实体关系。后来调用 `DELETE /documents/107`，原软删除成功后
投递三路删除消息；KG 按 ID 删除文档及其块，再执行原有的**全局孤儿实体清理**。

| 需求 | 本版形成的闭环 | 阅读入口 |
| --- | --- | --- |
| R5.1 三路发布/删除 | 原HTTP用例完成存储后，RAG→Search→KG启动投递；兄弟任务不因首个失败被取消 | [发布/MQ实施](publish-mq-implementation.md) |
| R5.2 KG消费 | 第三队列与两条binding，原JSON/日志求值、分发及ack/nack | 同上及[消息映射](publish-mq-mapping.md) |
| R5.3 文档装载 | 按ID装载或读取全部已发布文档，全部读完才批量建图 | 同上 |
| R5.4 单块抽取 | 固定配置、prompt、schema、SDK解析及归一化，产出实体/关系 | [抽取实施](extraction-implementation.md) |
| R5.5 图谱写删 | 七条Cypher、自动提交、先删再建、原错误传播和部分写入 | [图谱实施](graph-implementation.md) |
| R5.6 运行闭环 | 装配三消费者和三索引资源，原启动降级/关闭，真实服务与合成模型验证 | [生命周期依据](lifecycle-evidence.md) |

本版是图谱**构建**能力，不是图谱查询、图检索增强问答或跨块推理。`BUILD_ALL` 已是原
消费者识别的消息体类型，但源码没有对应HTTP接口、publisher方法或专用routing key；本版
同样不补造这些入口。没有新业务表、Outbox、失败任务管理、DLQ或自动恢复机制。

## 二、文件树：沿职责阅读代码

下面以 v4 main `da60d315…` 为基准，`+` 表示新增，`~` 表示修改。生产代码共有8个新增、
9个修改文件；原HTTP router、文档service/store、CRUD schema、解析器、chunking、Embedding、
Search/Vector适配及Rabbit通用传输继续复用。文件树解释当前工作树的实现，不代表已经提交或发布。

```text
src/knowledge_hub/
├─ app/
│  ├─ factory.py                         ~ 接入v5运行时与版本信息
│  └─ pipeline.py                        ~ 拥有Extractor/Graph，三索引并发初始化和释放
├─ core/config.py                        ~ KG模型与Neo4j设置，沿原字符串/JS Number规则
├─ modules/
│  ├─ documents/pipeline_reader.py        ~ 新增全部已发布文档读取，保留原按ID路径
│  └─ pipeline/
│     ├─ models.py                       ~ 实体/关系/结果模型、Extractor/GraphBuilder协议
│     ├─ orchestrator.py                 ~ KG三种消息分支；先装载文档再调用Graph
│     ├─ extraction.py                   + 单块抽取用例、配置选择、UTF16输入与结果归一
│     ├─ extraction_schema.py            + 原KG prompt、字段、类型表和Zod兼容规则
│     └─ graph_build.py                  + 七条Cypher及文档/块写删、batch错误边界
├─ integrations/
│  ├─ llm/
│  │  ├─ structured_chat.py              + 原Chat路由、HTTP、SDK解析与资源生命周期
│  │  └─ structured_chat_schema.py       + 文本/工具解析、schema title和原错误格式
│  └─ neo4j/
│     ├─ __init__.py                     + Neo4j技术适配包
│     ├─ client.py                       + run/consume、Bolt参数和限定EOF错误适配
│     └─ uri.py                          + 固定Node驱动URI解析与构造边界
└─ workers/document_pipeline/
   ├─ publisher.py                       ~ 发布和删除追加第三路KG消息
   ├─ topology.py                        ~ KG exchange/queue及两条binding
   └─ consumer.py                        ~ 第三callback，透传原消息值给编排器
```

这里的分层有具体目的。`extraction_schema.py` 知道什么是实体、关系和兜底类型，这是业务
知识；`structured_chat.py` 只知道如何按绑定的schema调用、解析模型，不能反向依赖KG。
`graph_build.py` 决定先删哪种节点、何时调用抽取；Neo4j client 只解决驱动协议差异，不能
自行加事务、重试或补偿。公共模型使编排器可以调用Graph，而不访问底层driver。

配套资料也按同一条链组织：

```text
.env.example / README.md                 ~ 新配置及已有启动流程的v5说明
pyproject.toml / uv.lock                  ~ 项目版本、锁定neo4j 6.2.0及其依赖
THIRD_PARTY_NOTICES.md / licenses/        ~ 固定源码、SDK派生规则与原许可证归档
.github/workflows/quality.yml            ~ 在Linux门禁接入真实图服务及相应测试开关
deploy/compose.graph.test.yml            + 原/Python独立Neo4j实例与卷、固定镜像digest
scripts/legacy_v5/                       + 26个采集/启动/合成provider支持文件
  publish* / mq* / orchestrator* / reader*   原消息、编排和双库观测
  extraction* / graph*                     原模型wire、Cypher、Bolt及真实图库观测
  launch.py / lifecycle_capture.cjs         固定原进程与Nest生命周期采集
  pipeline* / chat_server.py                三管线全链路与本地合成Chat服务
tests/
  unit/pipeline/test_v5_*                + 配置/发布/编排/抽取/Graph/生命周期回放
  unit/llm/test_v5_structured_chat_resources.py
                                         + 真实TCP取消、关闭与并发资源检查
  integration/pipeline/test_v5_{graph_neo4j,mq_broker,reader_db}.py
                                         + 真实图库、broker、PG/Mongo边界
  e2e/test_v5_pipeline_e2e.py             + HTTP至三路索引和抽取失败的完整回放
  support/v5_{pipeline,publish}.py        + 仅合成输入、provider与回放支持
  conftest.py / 所列旧管线测试             ~ 新服务开关及v5现行装配；旧golden保留
  fixtures/contracts/v5/                 + 分层原证据，详见下面计数
docs/versions/v5/                        + 规格、先行映射、专题实施与本讲义/验收
```

编写时，v5证据树共54个文件：extraction 6、graph 18、lifecycle 2、mq 8、orchestrator 5、
pipeline 4、publish 5、reader 5，另根目录`.gitattributes` 1。这些包括README、manifest、
字节策略和保留的失败采集诊断，**不是54个测试或54个成功样例**。例如抽取的140场原观测
放在三份数据文件里，Graph保留首次未正确拦截driver的诊断以区别采集器失败和原行为。
生产代码不在运行时读取这些fixture，也不依赖Node子进程。

## 三、逐项沿请求、消息和存储追踪

### R5.1：发布状态已保存，随后启动三路投递

先看同步HTTP边界。《差旅报销办法》的发布仍经过原路由/校验和文档用例；允许的状态
保持为Draft或Published。PG保存发布结果后，读取Mongo正文生成返回详情，再交给publisher。
这一步不构造数据库与RabbitMQ的联合事务，所以必须分开理解“发布状态已保存”和“下游已索引”。

```mermaid
flowchart TD
    A[用户 PUT 发布 或 DELETE 文档] --> B[既有router与校验]
    B --> C{文档用例和存储操作}
    C -->|发布| D[PG保存状态和时间 再读Mongo正文]
    C -->|删除| E[原软删除流程完成]
    C -->|原校验或存储异常| X[沿原HTTP错误结束 不启动publisher]
    D --> P[after_publish]
    E --> U[after_unpublish]
    P --> R[RAG ID消息]
    P --> S[Search 发布快照]
    P --> K[KG ID消息]
    U --> R2[RAG DELETE消息]
    U --> S2[Search DELETE消息]
    U --> K2[KG DELETE消息]
    R & S & K & R2 & S2 & K2 --> Q[Rabbit发布与confirm]
    Q --> F[publisher返回 或首异常由文档用例记录]
    F --> H[原HTTP成功响应 已保存状态不回滚]
    Q -.消费者另行处理.-> Z[三路索引完成时间不属于HTTP响应保证]
```

调用启动次序为RAG、Search、KG，完成次序不固定。即使Search快照在自己的异步调用中构造
失败，另外两路仍会启动；首个异常不取消已经开始的兄弟任务。Rabbit普通投递失败返回false
时，按原日志记录，不把它变成新的HTTP错误。删除消息使用原请求ID，发布消息使用保存后ID。

因此一个200响应只证明原文档用例成功返回。它不证明三条消息都被broker接受，更不证明
三套索引已完成。原65组输入、4组并发gate及消息完整字节验证见[发布证据](../../../tests/fixtures/contracts/v5/publish/README.md)。

### R5.2：KG消息如何到达编排器，何时ack

KG新增 `kg.graph.exchange`、`kh.kg.graph.queue`，绑定 `kg.graph.build.by_ids` 和
`kg.graph.delete`。加上原RAG/Search，共三队列、六binding；仍复用同一Rabbit channel和
原确认/重连机制，不加prefetch限制或独立worker。

```mermaid
flowchart TD
    A[KG exchange按已有binding投递] --> B[kh.kg.graph.queue]
    B --> C[consumer按原UTF8和JSON规则读取]
    C --> D[先求值日志中的type taskId documentIds]
    D --> E[await handle_kg_build]
    E --> F{编排器结果}
    F -->|正常返回| G[ack 结束本次delivery]
    F -->|异常外抛| H[nack requeue=false 结束本次delivery]
    C -->|坏JSON| H
    D -->|字段访问或日志转换异常| H
    E --> I[BUILD_BY_DOC_IDS 或 BUILD_ALL装载后建图]
    E --> J[DELETE_BY_DOC_IDS逐ID删除]
    E --> L[未知或空任务 原warn后返回]
```

消息没有新增DTO。消费者先做原日志表达式，再透传原值；TypeScript注解没有在原应用中
提供的类型校验，Python也不能补上。坏JSON、日志表达式失败和Graph/数据库向外抛出的
错误，都会使callback失败并走原nack；没有业务重试或重新入队。

相反，未知/空任务返回，或者Graph内部已经捕获逐篇错误，都会让callback正常结束并ack。
队列确认只表示本次处理函数返回，不能据此判断图是否完整。原96个consumer、声明trace和
真实broker确认/并发证据见[MQ说明](../../../tests/fixtures/contracts/v5/mq/README.md)。

### R5.3：消费时装载文档，装载完成后才开始图写入

对于 `BUILD_BY_DOC_IDS`，编排器依次读取每个ID；只排除已删除/不存在记录，不额外要求
Published，重复ID也不去重。对于 `BUILD_ALL`，PG一次筛选 `deleted=false AND status=1`，
不指定排序或分页，然后按返回顺序逐篇读取Mongo。这里的“全部”是原查询范围，不是新API。

```mermaid
flowchart TD
    A[handle_kg_build收到消息体] --> B{type与原length条件}
    B -->|BUILD_BY_DOC_IDS| C[依次get_document 保留重复 无Published过滤]
    B -->|BUILD_ALL| D[一次PG查询 未删除且Published 无ORDER BY]
    D --> E[按PG返回顺序逐项Mongo find_one]
    C --> L[收集所有存在文档]
    E --> L
    C -->|装载异常| X[抛给consumer nack 尚未调用Graph]
    D -->|查询异常| X
    E -->|第N篇读取异常| X
    B -->|DELETE_BY_DOC_IDS| K[不读PG或Mongo 直接逐ID删图]
    L --> F{结果非空?}
    F -->|是| G[Graph.build_batch 一次接收完整列表]
    F -->|否| H[原warn 返回并ack]
    G --> I[Graph逐篇处理后返回]
    I --> J[consumer ack]
    K -->|成功| J
    K -->|某ID失败 后续停止| X2[consumer nack]
```

“先收集完再建图”很重要：若第二篇Mongo读取失败，第一篇也尚未进入Graph；这与Graph
开始后某一篇写入失败、其他篇继续，是两个不同阶段。reader缺失/null正文按原规则给空串，
其他原BSON/JSON值保留到业务边界，不在读取层提前改成字符串。无ORDER BY不意味着每次
查询顺序被承诺相同。真实原PG/Mongo装载证据见[reader说明](../../../tests/fixtures/contracts/v5/reader/README.md)。

### R5.4：一个chunk如何变成可写入的实体关系

Graph先写入一个chunk，才调用 `ExtractionService.extract`。抽取不是Embedding的另一
批次：它有自己的key/model/base选择、固定prompt和SDK路径，也不继承Embedding的重试
或并发限制。空内容直接返回空结果；非空但没有key时抛原错误，交给Graph的逐块catch。

```mermaid
flowchart TD
    A[Graph已写chunk 调用extract] --> B{原trim后是否为空?}
    B -->|是| Z[空ExtractionResult 无模型请求]
    B -->|否| C[检查key 形成原system prompt与user内容]
    C --> D[正文取前4000个UTF16单元]
    D --> E[StructuredChat按原model选择API和schema方法]
    E --> F[HTTP请求 headers期限 无业务重试]
    F --> G{原SDK解析路径}
    G --> H[Completions首轮JSON与Zod 再文本parser]
    G --> I[function首个合法同名call及schema检查]
    G --> J[Responses parsed与内容转换 或原fallback]
    H & I & J --> L[原成功日志 然后slice和归一化]
    L --> M[实体列表与当前实体名集合]
    M --> N[筛关系端点 形成ExtractionResult]
    N --> O[交回Graph继续写入]
    C -->|缺key| X[抛给Graph 当前块用空结果继续]
    F -->|HTTP或超时失败| X
    H & I & J -->|解析失败| X
    L -->|宽松返回值方法错误| X
```

配置按原先后选择第一个真值：key为 `OPENAI_API_KEY → LLM_API_KEY → DASHSCOPE_API_KEY`；
base为 `OPENAI_BASE_URL → LLM_BASE_URL → DashScope兼容地址`；model为
`MODEL_NAME → LLM_MODEL → qwen-plus`。默认实体/关系限额为12/15；超时数值有限且大于0
才使用，否则60000ms。空白字符串、负数、NaN等保持原JS规则，不自行trim、clamp或补校验。

正文截断按UTF-16单元，不是Python字符数。实体先slice再过滤空名；名字不去重，类型未知
用CONCEPT，别名逐项String/trim；关系同样先slice，端点必须在本块归一后的实体名集合中，
未知类型用RELATED_TO，非数值weight回退0.5。重复实体、自环、同名匹配与原关系字段优先级
均保留，不能把它当作新增的数据清洗策略。

SDK解析路径也属于契约。默认qwen走Completions两轮解析；部分gpt模型走function工具，
含codex等原分支走Responses。Responses的原JSON结果可能绕过Zod，随后在内容转换或
应用归一阶段失败；不能统一强制同一个DTO。比如缺annotations的output_text，即使text
是合法JSON，原转换器仍失败。实现按原规则保持这一失败，避免原本空结果的块被错误写入实体。
HTTP/model wire、140个原观测及独立修复复核见[抽取报告](extraction-implementation.md)。

### R5.5：先删再建为何可能留下部分图

只有driver可用且正文非空才开始重建；不可用或空正文保持原旧图。对于正常正文，先用
删除session执行Q1/Q2并关闭，再创建build session。每个 `session.run` 是原自动提交查询，
不是包住整篇的事务；Python显式consume结果以对齐Node await Result等待summary的完成点。

```mermaid
flowchart TD
    A[Graph.build_batch接到全部文档] --> B[按顺序build_for_document]
    B --> C{driver可用且正文非空?}
    C -->|否| D[原日志 返回0 旧图保留]
    C -->|是| E[删除session Q1删文档及块 Q2清全局孤儿实体]
    E --> F[关闭删除session 新建build session]
    F --> G[Q3 MERGE文档 然后转换日期和复用chunker]
    G --> H[每块Q4写DocumentChunk与HAS_CHUNK]
    H --> I[逐块ExtractionService]
    I -->|抽取成功| J[当前块实体关系结果]
    I -->|抽取异常| K[记录原错误 换空结果]
    J & K --> L[Q5实体 Q6 MENTIONS Q7 RELATED_TO 顺序执行]
    L -->|还有块| H
    L -->|完成| M[完成日志 返回实体循环计数]
    G & H & L -->|分块或写入失败| N[finally关闭build session]
    M --> N
    E -->|删除失败| EC[finally关闭删除session]
    EC --> P[batch捕获当前篇错误]
    N -->|有异常| P
    P --> R[继续下一篇 不补偿已提交查询]
    D & N -->|当前篇正常结束| R
    R -->|全部篇处理完| S[build_batch返回 consumer可ack]
```

七条查询各自负责一小步，读代码时可以按下表与合成图库结果对照：

| 查询 | 存储效果 | 必须保留的细节 |
| --- | --- | --- |
| Q1 | 删除指定KnowledgeDocument及其DocumentChunk，DETACH断开相关边 | 重建之前先执行；不是只覆盖新块 |
| Q2 | 删除没有任何MENTIONS入边的KnowledgeEntity | 面向整个图，可能清掉与当前ID无关的孤儿实体 |
| Q3 | 按文档ID MERGE元数据 | createdAt首次保留，updatedAt刷新；日期/分块错误可发生在此之后 |
| Q4 | 按chunkId MERGE块，连接文档HAS_CHUNK | 保留原序号、总块数、正文和heading |
| Q5 | 仅按实体name MERGE，写type/描述/别名等 | aliases只在CREATE时设置；不将重复抽取先去重 |
| Q6 | 当前块连接MENTIONS | 相同实体可由多个块/文档共享 |
| Q7 | 按有向端点MERGE RELATED_TO | 旧relation保留，weight更新；使用Neo4j服务端datetime |

文档和实体的应用ISO时间来自Clock，Q7的关系时间来自数据库；本版没有把两个时间源统一。
Neo4j参数中的JS number按原Bolt FLOAT编码，bool仍是bool。驱动原有的有限RUN幂等重试
属于SDK行为，不是本版新增的业务重试；不使用managed transaction替换原session.run。

假如模型在第二块失败，第二块的Q4已经提交，抽取catch把结果置空，继续后续块；最终图
可能有文档和块，却没有这一块的实体关系。假如Q5写入失败，已完成的Q1–Q4不会回滚，
`build_batch`记录本篇错误并继续后篇，消息仍可能ack。普通DELETE消息则直接逐ID调用删除，
某ID抛错会停止后续ID并向consumer传播。这些状态不能被概括为“失败后自动恢复”。

真正空正文与抽取失败也不同：前者在删图前返回，旧图保留；后者已经先删并写入新文档/块，
旧图不会自动回来。独立原调用、真实图库及EOF日志补证见[图谱报告](graph-implementation.md)。

### R5.6：同一应用如何拥有和释放这些资源

FastAPI生命周期是这些连接的所有者。`PipelineRuntime`构造Embedding、chunker、Rabbit、
两ES索引、Extractor和Graph；绑定reader后注册三个consumer。Graph关闭开关不意味着
跳过整个pipeline构造，例如原Embedding缺key仍可能使应用构造失败。

```mermaid
flowchart TD
    A[正式CLI或create_app构造Settings和Runtime] --> B[构造provider 注入reader和orchestrator]
    B --> C[注册RAG Search KG三个callback]
    C --> D[Rabbit初始化 既有Storage初始化路径]
    D --> E[Vector Search Graph并发initialize]
    E --> F{每项原初始化结果}
    F -->|成功| G[该资源可用]
    F -->|原允许的连接失败| H[仅该资源降级 记录日志]
    G & H --> I[全部初始化结束 应用ready]
    I --> J[HTTP与三路消费 使用真实存储和provider]
    J --> K[关闭时三索引并发close 全部结束]
    K --> L[Rabbit关闭]
    L --> M[Extractor与Embedding HTTP资源释放]
    B & D & E -->|启动失败或取消| N[取消并等待未完成初始化 释放已拥有资源]
    N --> O[启动失败结束 不补偿业务写入]
```

Graph verify失败按原规则关闭该driver并降级，不禁用正常的Search/Vector；非空构建随后
跳过，仍没有持久化失败任务。关闭时先等三个索引资源结束，再关Rabbit，最后释放两个
模型HTTP client。Python启动取消/关闭异常时仍释放其他已拥有资源，属于资源生命周期
适配，不是新业务恢复流程。

验证环境中，PG、Mongo、RustFS、RabbitMQ、Elasticsearch和Neo4j都使用真实服务；模型
只使用本机合成Embedding/Chat provider。原/Python Neo4j使用同一固定镜像digest但独立
实例和卷。因为Q2会全局清理孤儿实体，真实图测试必须串行取得整个隔离图库的数据面，
不能把测试ID前缀误当成足够隔离。原compose的latest并不证明历史服务器版本；本轮实际
记录为Neo4j/APOC 2026.08.1，具体digest见[生命周期依据](lifecycle-evidence.md)。

## 四、总结：实现已验收，PR集成待完成

通过这个例子，可以沿四个不同边界阅读系统：HTTP保存文档状态，Rabbit投递和确认消息，
reader决定消费时读到什么，Graph在多次自动提交中逐步改变图库。`200`、publisher返回、
consumer ack、Graph完成日志分别位于不同阶段；任何一个都不能替代对最终图和索引的检查。
本版保留这些边界，也保留它们导致的部分结果，没有新增业务重试、补偿、任务表或查询API。

截至本讲义写入时，实际证据如下；不同范围和重复运行不累加成整版测试总数：

| 范围 | 已完成的实际验证 | 仍需注意 |
| --- | --- | --- |
| 发布/MQ/reader | 专题联合701通过/94.84%；后续两条KG日志修正后新旧编排201通过；独立审查已关闭 | 701发生在日志修正前，不声称修正后重复跑过同一701集合 |
| 抽取 | 原140场观测；范围143通过/0跳过/96.77%；三项独审修复后独立4场+hash共5通过 | Windows合成HTTP；不宣称付费provider或所有TLS/DNS行为已验证 |
| Graph | 原51调用、六Bolt场景及真实图库回放；初次80通过/97.73%；EOF修后84unit通过/97.44%，独立13项复核关闭 | EOF修后限定用合成TCP，未冒称再次执行全部真实图场景 |
| 配置/生命周期 | 配置97通过，装配和旧生命周期31通过；五场原Nest启动/销毁trace，独立审查关闭 | 不是整版并发交错穷尽证明 |
| 完整管线 | 原14步骤/20消息/5次Chat归档；Python E2E两项通过，15.64秒 | 此后加强body.type严格对照，本地与Linux完整2401项已覆盖新增断言 |
| 正式CLI002 | 已通过：19业务HTTP、23消息、5次Chat、3次Embedding、七项运维调用及六存储验证 | 独立审计通过，见CLI记录，不把CLI成功等同CI成功 |
| 整版门禁 | 本地2401/93.08%及实现Linux2401/93.71%，均0skip；独审无未关闭C/I/M | 001系统代理失败经测试环境直连修正，002及实现CI通过；源码/Windows/Linux包通过，最终资料CI及PR合并尚未完成 |

[Issue9](https://github.com/ZKshun/knowledge-hub-fastapi/issues/9)与
[PR10](https://github.com/ZKshun/knowledge-hub-fastapi/pull/10)关联本版；先行映射提交为
`905be97f45cdc2552dd7c2e55e8b645baf717471`。本讲义不将当前工作树内容视作已发布提交。
只有[验收记录](acceptance.md)中完整门禁通过并实际完成PR合并、核对远端main/v5后，才结束
本版并从新的main开始下一版。当前没有新增用户关键决策，也不需要改变三条移植原则。
