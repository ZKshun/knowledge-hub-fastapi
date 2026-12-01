# v4 学习讲义：发布快照、两条索引管线与删除

本版对应原 NestJS `3199525bd11e7ea78de1c20217bb0b2ebab44420`，从已验收 main
`27015aee8abe612167c65cebffcf260f486ad078` 开始。**移植不是重写，不顺便优化；先映射
再代码；不确定先查原项目。** 实现已验收，本地及最终Linux完整1897项与独立审查通过，PR8已合并；
实际门禁与待完成项见[验收记录](acceptance.md)。

## 一、主要需求闭环

设有一篇 ID 为 `107` 的 Markdown 草稿，标题是“知识库使用说明”。创建草稿只写
PostgreSQL 元数据和 MongoDB 正文。调用 `PUT /documents/107/publish` 后，服务保存
发布状态和时间、读取正文，并启动两路消息投递：RAG 路只带文档 ID；Search 路带着
本次发布的元数据和正文预览。两个消费者仍在同一个 FastAPI 进程内运行。

两路的结果不同。RAG 在消费时重新读库，将内容分块、计算向量后写入 `kh_chunk`；
Search 直接把消息快照写成 `kh_document` 中的一条文档，不再读取数据库。前者为后续
语义检索准备块和向量，后者为后续关键词检索准备文档记录。本版提供的是索引写入与
删除，没有新增搜索查询接口。

后来调用 `DELETE /documents/107`，正常软删除成功后再投递两条清理消息。RAG 按
`document_id` 删除所有块；Search 按 `_id` 删除一条记录。HTTP 不等待两种索引清理
完成，也不因消息失败撤销已经完成的删除。

| 需求 | 这个例子中完成什么 |
| --- | --- |
| R4.1 发布双管线 | 保存并读取完成后，同时启动 RAG 和 Search 投递；两条消息各有 taskId |
| R4.2 发布时快照 | Search 保存当次元数据及正文前 1000 个 UTF-16 单元，按原类型与字段规则编码 |
| R4.3 删除索引 | 正常删除后以原请求 ID 投递两种清理消息，既有恢复扫描不重新投递 |
| R4.4 双队列消费 | 同一 channel 声明两组交换机/队列与四条绑定，按原返回或抛错决定 ack/nack |
| R4.5 文档级 ES | 独立 Search client 维护 `kh_document`，完整替换记录并生成 indexedAt |
| R4.6 生命周期 | 两 ES client 独立降级、并行初始化/关闭，保持既有 HTTP 和存储能力 |

只有专用 PUT publish 与正常 DELETE 入口触发这些消息。创建时直接设 `status=1`、
上传、PATCH 正文、PATCH 发布/归档状态、GET 都不自动更新索引，公开业务操作仍为七项。
这意味着修改正文后索引可能仍是旧内容，需要再次调用发布接口。这是固定源的触发规则，
不能把一般产品习惯代入实现。

## 二、文件树与阅读顺序

以下以本版起点 main 为基准；`+` 是新增，`~` 是修改。树按职责展示实际生产变更，
没有把前版保留的分块、Embedding 或存储代码算作本版重写。

```text
src/knowledge_hub/
├── app/
│   ├── factory.py ~                     # 应用版本元数据
│   ├── lifespan.py ~                    # 等待两路索引初始化后再ready
│   └── pipeline.py ~                    # 持有Search，注入编排器，管理并发与关闭
├── core/
│   └── js_values.py +                   # MQ日志与Search共用的JS字段/String语义
├── modules/documents/
│   ├── models.py ~                      # 发布协议接收Document和原始正文，增加删除hook
│   ├── service.py ~                     # 两个hook放在原业务成功边界
│   └── router.py ~                      # DELETE传入发布者依赖
├── modules/pipeline/
│   ├── models.py ~                      # SearchIndex业务端口
│   ├── orchestrator.py ~                # RAG DELETE、Search INDEX/DELETE分发
│   └── search_index.py +                # kh_document初始化、快照覆盖、单文档删除
├── integrations/
│   ├── rabbitmq/
│   │   ├── models.py ~                  # 多组拓扑，每组多个routing key
│   │   └── client.py ~                  # 同一channel按原顺序声明两组拓扑
│   └── elasticsearch/
│       ├── client.py / http_node.py ~   # 可选窄扩展点，保留原Vector默认路径
│       ├── search_values.py +           # Search专属spread、ID方法和URI编码
│       └── search_request.py +          # 原Search请求、产品头和错误message边界
└── workers/document_pipeline/
    ├── topology.py ~                    # 两个队列、两个交换机、四条绑定
    ├── publisher.py ~                   # 发布/删除时两路投递
    ├── publisher_snapshot.py +          # 原值预览→消息JSON，分开处理
    └── consumer.py ~                    # 解析与日志之后调用两种编排入口

scripts/legacy_v4/                       # 固定原版采集器，生产运行不依赖Node
tests/fixtures/contracts/v4/
├── publish/                            # 47值案例+4并发屏障、55 HTTP、18 length补证
├── mq/                                 # 58消费者值案例、13真实broker案例及来源
├── orchestrator/                       # 99分发trace、7日志转换补证
├── search/                             # 50wire、3错误/5传输/3独审补证、真实ES
├── lifecycle/                          # 4场景原Nest hook和source-build清单
└── pipeline/                           # 14步真实HTTP→双库→MQ→双ES闭环
```

夹具按观测组织：例如 Search 的 50 个 JSON 对应同一个服务的不同输入和故障，不是
50 个业务模块；其余多条观测集中在各组 JSON 内。每组 manifest 绑定原源码、构建、
采集脚本或原输出 hash，新增补证另存，旧 v1–v3 golden 保留。

阅读代码时，先沿[总映射](source-mapping.md)看公开入口，再读
[发布/MQ 映射](publish-mq-mapping.md)与[Search 映射](search-mapping.md)。
新增 `test_v4_*` 覆盖消息、编排、生命周期和 Search；发布测试还包含
`test_publish_v4_http.py`。旧 v3 E2E 仅将 DELETE 的索引结果改为原 v4 金样，保留
其余原断言，并清理本版新增的 Search 自有记录。

这里没有新增业务 DDL、环境键、任务表或外部服务。数据库元数据与正文仍分库；
`workers/` 表示消费者职责，不代表新的独立部署进程。既有解析、对象存储、恢复日志、
分块、向量编码与模型调用继续复用。

## 三、每项需求的技术链路

### R4.1：发布请求为什么可以返回，而索引还没有完成

```mermaid
flowchart TD
    A[PUT /documents/107/publish] --> B[FastAPI router与原HTTP校验]
    B --> C[documents service / store]
    C --> D{PG记录存在且状态为0或1}
    D -->|否| E[原404或400响应]
    D -->|是| F[保存发布状态和publishTime并提交PG]
    F --> G[按content_id读Mongo原正文]
    G -->|失败| H[HTTP错误，已提交PG不撤销]
    G -->|成功| I[after_publish：asyncio.gather]
    I --> J[RAG ID消息：独立UUID]
    I --> K[Search快照消息：独立UUID]
    J --> L[等待投递返回 / confirm]
    K --> L
    I -->|构造或投递调用抛错| M[service记录错误，已开始的兄弟继续]
    L --> N[返回当次Document与正文]
    M --> N
```

`router` 处理协议与依赖，`service` 表达业务顺序，`store` 负责双库读写，publisher
负责消息。这些职责使“先提交 PG，后读 Mongo，再投递”可见。发布仍使用前版独立的
保存路径，不插入 v1 的修改锁或恢复日志，不额外重读 PG 改变保存快照。

`asyncio.gather` 对应原 `Promise.all` 的关键语义：两路都启动；其中一路抛错时整体
可以提前失败，但不会自动取消已经启动的另一条任务。这里不能换成失败就取消同组
兄弟的编排方式。普通投递返回 false 也不回滚存储。`200` 因此不承诺两种索引都已
写入，甚至不能单凭这个状态码认定两条消息都已成功送达。

### R4.2：同一正文为什么要保留三个不同阶段

```mermaid
flowchart LR
    A[saved Document + raw Mongo content] --> B[publisher_snapshot：真值判断]
    B --> C[length大于1000时调用substring规则]
    C --> D[固定camelCase字段与日期快照]
    D --> E[MQ边界：BSON toJSON / JSON.stringify规则]
    E --> F[UTF8消息bytes]
    A --> G[HTTP响应的BSON JSON转换]
    C -->|原值不支持substring等| H[Search构造抛错，RAG仍可完成]
```

以含 emoji 的正文为例，Python 的字符串长度与 JavaScript UTF-16 单元数不同。
截取前 1000 单元时可能停在代理对中间；消息 JSON 需保留对应转义，不能改成前
1000 个 Python 字符。空串生成 null，只有空格的字符串仍保留，不能在生成预览前 trim。

快照字段为 `id/title/summary/content/categoryId/tags/status/isPublic/viewCount/`
`likeCount/commentCount/authorId/publishTime/createdAt/updatedAt`。它不复制整个实体，
没有额外带入 teamId 等字段；而下一步 Search 写入会浅展开收到的快照，这是两个不同
边界。日期执行原 `toISOString` 规则，缺值与错误类型不能统统转成字符串。

原 Mongo 的内容也可能是数组、对象或 BSON 值。必须先按原值决定是否预览，再在消息
编码处处理 BSON；先套 HTTP 响应转换会把原对象变成另一种值，从而改变 length 比较
或 substring 错误。18 组补证专门区分了这些转换；发布/删除整个职责范围253项通过，
具体结果见[发布实施记录](publication-implementation.md)及[验收记录](acceptance.md)。

### R4.3：正常删除在哪里结束，索引清理又从哪里开始

```mermaid
flowchart TD
    A[DELETE /documents/107] --> B[service等待原store.soft_delete]
    B -->|存储失败| C[原错误 / 既有恢复规则，尚未发新消息]
    B -->|正常完成| D[after_unpublish：沿原请求ID]
    D --> E[RAG DELETE_BY_DOC_IDS]
    D --> F[Search DELETE]
    E --> G[逐ID delete_by_query / kh_chunk]
    F --> H[单ID delete / kh_document]
    D --> I[投递结束或异常记录]
    I --> J[HTTP返回 id和deleted:true]
```

本版 hook 放在正常 `soft_delete` 成功之后，保持既有 v1 操作日志和恢复机制。
恢复扫描不会替原请求重发消息，也没有新增跨两库和两索引的事务。消息失败可能留下
旧索引，普通 ES 删除错误也可能被源服务吞掉；不能把 HTTP 成功等同于物理索引消失。

删除消息沿用请求 ID。比如允许等价数值查询的带前导零请求，消息仍保留原文本，而不是
重新取 PG 的规范化 ID。这种细节会影响 ES 删除目标，不能以“统一 ID”为由更改。
RAG 删除分支不读数据库、不分块、不调用 Embedding，因此它也能在文档已软删后执行。

### R4.4：两个队列如何决定确认或丢弃

```mermaid
flowchart TD
    A[RabbitMqClient：同一channel] --> B[rag.reindex.exchange]
    A --> C[search.index.exchange]
    B --> D[kh.rag.reindex.queue：by_ids / delete]
    C --> E[kh.search.index.queue：document / delete]
    D --> F[UTF8解码、JSON解析、日志插值]
    E --> F
    F --> G[PipelineOrchestrator分发]
    G --> H{处理函数是否向外抛错}
    H -->|正常返回| I[ack]
    H -->|抛错| J[nack：不重入队]
    F -->|解析或日志失败| J
```

两组 exchange 都是 durable topic，队列 durable；声明顺序和每组两条 routing key
在 `topology.py` 中显式表达。仍使用原 confirm、重连和手工确认，没有新增 prefetch、
DLQ 或业务重试。两个队列可以并发消费，同一个 taskId 也不构成幂等锁。

确认取决于函数是否抛错，不能简单按 ES HTTP 状态决定。Search INDEX 失败通常抛出而
nack；普通 Search DELETE 错误内部捕获后返回，因而 ack。但错误对象的 message
如果不是字符串，原 catch 自己的 `.includes` 会再次抛错并 nack。日志插值也在分发前
执行，带坏 `toString` 的值可能尚未进入业务方法就失败。没有新增 Pydantic 消息 schema
提前过滤这些值；共享 `core/js_values.py` 保留这些原转换边界。

### R4.5：Search 快照如何成为 ES 中的一条记录

```mermaid
flowchart TD
    A[Search INDEX消息] --> B{快照符合JS真值判断}
    B -->|否| C[警告并正常返回]
    B -->|是| D[index_document：String内层doc.id]
    D --> E[浅展开快照并覆盖indexedAt]
    E --> F[原URI编码 / 原JSON bytes]
    F --> G[PUT kh_document/_doc/id，refresh=true]
    G --> H[替换整条记录，不是字段合并]
    G -->|异常| I[向消费者抛出]
    J[Search DELETE消息] --> K[外层documentId.toString]
    K --> L[DELETE同路径，refresh=true]
    L --> M[按原错误message处理后返回或抛错]
```

写入使用内层 `document.id`，删除使用外层 `documentId`；两者不一致时不会自动修正。
空对象和空数组在 JavaScript 中为真，不能用 Python 的普通 `if not value` 替代。
空 ID 仍发送带尾斜杠的 PUT/DELETE，不能让 Python SDK 把它改成自动 ID 的 POST。
逗号的 `%2C` 编码也必须一直保留到实际 HTTP 请求，而不只是在调用 SDK 前看起来正确。

Search 首次初始化按 health→exists→缺失时创建 mapping。mapping 明确九个字段，其他
字段按 ES 默认动态映射处理；已存在的索引不升级，也没有失败后自动恢复。Search 和
Vector 使用独立 client，因此一方初始化失败不会改变另一方的可用状态。

这里的“存在”也由原 SDK 解释：HEAD 302 返回 true，不能使用 Python SDK 仅将 2xx
视为 true 的结果，否则会多发一次建索引请求并可能把 Search 永久禁用。写入收到带
Location 的 302 时，原 SDK 不跟随跳转；Search 适配必须保留实际请求次数。错误消息
同样会影响业务确认：`caused_by=[]` 在 JavaScript 中仍是对象，可能把原本非字符串的
message 拼成字符串，让 DELETE 的 catch 正常返回。这三处由独立真实 HTTP 探针发现，
已经正式补证、先失败再修正；没有把最终 HTTP 状态相同当作整个调用链一致。

回到例子：Search 消费发布时快照 A；RAG 可能在一次 PATCH 后才读到正文 B，所以两个
索引可能暂时甚至持续不同。删除后再收到旧 INDEX，Search 也会重新写入 A。源系统
没有版本栅栏，本版保留这种结果；真实 E2E 单独验证了晚到及重复 INDEX。

### R4.6：FastAPI 何时可以对外提供服务

```mermaid
flowchart TD
    A[FastAPI lifespan进入] --> B[构造管线与存储资源，绑定reader]
    B --> C[先注册两个consumer，再初始化Rabbit]
    C --> D[安排既有RustFS初始化]
    D --> E[并发启动Vector与Search初始化]
    E --> F[两者结束后暴露app.state并ready]
    E -->|构造错误或取消| G[等待或取消未完成初始化并释放资源]
    F --> H[lifespan退出]
    H --> I[并发关闭两个ES client]
    G --> I
    I --> J[关闭Rabbit，再关闭Embedding]
    J --> K[释放外层对象存储与数据库资源]
```

`PipelineRuntime` 聚合生命周期，具体业务对象仍只依赖所需协议。`initialize_indexes`
同时启动两路，不能先等 Vector 全部结束才开始 Search；原 Nest 实测显示它们在同一
模块并行执行。普通 health/建索引失败会让对应 client 降级，未必阻止应用 ready；
构造错误、Rabbit 初始化失败则沿原边界阻断启动。

Python 还必须等待取消完成并关闭已拥有的异步 HTTP session。`AsyncExitStack` 使某个
关闭异常不会阻止后面的资源释放；这属于已接受的资源适配，不产生索引恢复或业务重试。
原 hook 观测与三个独立故障探针见[生命周期证据](lifecycle-evidence.md)。

## 四、总结：已经证明什么，哪些门禁仍待完成

当前限定验证已证明 Search 原 wire、真实替换/删除及与 Vector 独立状态。独审发现的
三处差异另存原证据，正式3项失败后修正，原92项加新增3回放/1来源校验共**96项通过、
0跳过、15.94秒**；独立审查者仍待限定复核关闭。生命周期和原 v3/v4 E2E 经独立复跑
13项通过，另有三项取消/失败释放探针通过，生命周期独审C0/I0/M0。

发布/删除作者范围253项通过，独立原值/并发/length重采一致、Python135项通过，独审
C0/I0/M0。双队列、消费、编排和真实broker作者联合276项通过，根独立173项通过，
直接warn转换的M1已关闭，独审C0/I0/M0。详见
[发布实施记录](publication-implementation.md)、
[MQ实施报告](../../../scripts/legacy_v4/mq-implementation-report.md)与
[验收表](acceptance.md)。这些范围存在重叠，不能相加为整版测试总数。

[正式CLI002](cli-verification.md)使用Search修正后的生产实现，完成14步原链路、19次
业务HTTP、16条真实消息、3次合成Embedding及7次运维命令，stage=passed。121文件的
启动、ready和结束指纹一致，为
`05ac3a2e4f774b2492bf68e4e851945bbda49b7cc82b0e915ba1b0974196d026`；正常关闭有应用
shutdown完成记录，Windows launcher退出码为3，不能写成exit0。最终CLI002独立审计与
记录已完成。全仓Ruff350、strict mypy150、离线锁88包检查已通过。

完整首轮001为1891通过、2失败、0跳过，579.02秒。两个失败均已限定修正测试：日志
用例仅解析HTTP logger的JSON且继续检查全部日志隐私，6项通过；Embedding将诊断
期限与响应延迟等比放大5倍，原请求、错误、重试断言不改，带独立coverage的56项通过。
150ms连接前受控等待可以重现少一次server receipt，但不能追溯首轮唯一调度根因。
生产默认600秒和原golden保持不变。两项测试修正另经只读diff/AST/原字节及诊断证据
独立复核，C0/I0/M0，该复核没有重跑完整套件。完整002另行独立运行通过1897项、0跳过、92.56%；
首轮共享覆盖文件的数值也不作为整版验收依据。

原数据均为合成内容，模型请求仅使用回环受控服务。真实 PostgreSQL、MongoDB、RabbitMQ
和 Elasticsearch 的结果已参与验证，但不代表远程模型质量、所有网络故障或所有操作
系统调度均被穷尽。完整002回归、最终包与许可审计和全部独立审查已收口；
最终Linux CI46604702113为1897项、0跳过、93.23%，全部14步骤成功。

本版通过[PR8](https://github.com/ZKshun/knowledge-hub-fastapi/pull/8)关联
[Issue7](https://github.com/ZKshun/knowledge-hub-fastapi/issues/7)。最终head 4f4808e验收后已经PR
合并main da60d315；main与保留的v4远端同树，Issue7关闭。本地用户改动完整恢复，
v5已从更新main开始正式映射；具体核验与边界见[验收记录](acceptance.md)。
