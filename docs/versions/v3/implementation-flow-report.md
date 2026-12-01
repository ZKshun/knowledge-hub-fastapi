# v3 学习讲义：从发布文档到向量索引

本版依据 NestJS `96707be645ed649dbf306b2c8585016dbb4f7ebc`，从已验收 main
`4470019085ff7a713eb7d89c6b75994b6db0c7a2` 移植。**这是移植不是重写；不顺便优化；先映射后代码；不确定先查原版。**

当前实现已通过本地及Linux验收，最终文档CI与PR合并待完成。本讲义解释已实现的调用链；实际验证及未完成门禁以
[验收记录](acceptance.md)、[状态](../../refactor/status.md)为准。

## 一、主要需求闭环

以一篇已有的 Markdown 草稿为例：客户端调用 `PUT /documents/{id}/publish`，
服务先把 PostgreSQL 的状态改为 Published，再读取 MongoDB 正文，最后向 RabbitMQ
投递该文档 ID。HTTP 返回完整文档；同一进程中的消费者收到消息后加载文档，
删除其旧分块，重新分块、调用 Embedding，写入 Elasticsearch `kh_chunk`。

HTTP 等待消息确认，不等待向量索引完成。因此 `200` 表示发布流程完成，不是
索引成功的承诺。原版没有任务状态接口，也没有持久任务表、Outbox、独立 worker
进程、DLQ 或业务重试队列。本版保留这个边界，不能从“企业级 RAG”这个名称
推导原版尚未实现的保证。

本版新增一个公开操作；v1 的五个 CRUD 操作、v2 的上传解析操作保持。
只有发布操作触发消息：创建时设置 Published、PATCH 改正文、DELETE 软删除都
不会主动重建或清理索引。向量检索、全文索引、问答及权限属于后续源版本。

## 二、文件树与阅读顺序

以下以已验收 v2 为比较基准，列出主要职责；测试夹具按证据组列出，避免把每个
原版样例误当作独立业务模块。

```text
src/knowledge_hub/
├── app/
│   ├── factory.py / lifespan.py    # 创建资源、接入文档服务、启动与关闭
│   └── pipeline.py                # 组装发布者、消费者和编排器
├── core/
│   ├── config.py / numbers.py     # 原环境变量和 JS Number 语义
│   └── json_values.py / json_errors.py # 共享 JSON 转换与语法边界
├── modules/documents/
│   ├── router.py / transport.py / schemas.py # PUT 入口和原响应
│   ├── service.py / store.py      # 发布用例与专属 PG 保存路径
│   ├── publication_content.py     # 发布响应中的原 BSON JSON 语义
│   └── pipeline_reader.py         # 原消费加载行为
├── modules/pipeline/
│   ├── models.py / chunking.py    # 文档/分块模型与 Markdown 分块
│   ├── orchestrator.py            # 加载、跳过、删除、分块、向量、写入
│   └── vector_index.py            # kh_chunk mapping、删除及 bulk
├── integrations/
│   ├── rabbitmq/                  # 连接、心跳、确认、重连、原 wire 属性
│   ├── llm/                       # 原 Embedding 请求、响应及重试分类
│   └── elasticsearch/             # 原 ES HTTP 传输规则
└── workers/document_pipeline/
    ├── topology.py / publisher.py # 三个固定拓扑名、UUID 和消息
    └── consumer.py                # JSON 消费后调用编排器；仍在应用进程内

tests/fixtures/contracts/v3/
├── publish/                       # 原 HTTP、reader、并发及 BSON 证据
├── chunking/                      # 原分块输入、输出和来源 hash
├── embedding/                     # 原受控 HTTP、编码及补证
├── mq/                            # 原真实 broker/断线/心跳/消息证据
├── vector/                        # 原真实 ES 和受控 HTTP 证据
└── pipeline/                      # 原编排 trace、完整 12 步闭环
```

先读 [HTTP/存储映射](http-storage-mapping.md)，再按
[处理管线映射](pipeline-mapping.md) 和 [MQ/ES 映射](mq-vector-mapping.md)
沿链路看代码。`workers/` 表示消费者职责，不代表增加了独立可部署进程。

## 三、每项需求的实现链路

### 1. 发布请求如何修改双库并投递消息

```mermaid
flowchart TD
    A[PUT documents/id/publish] --> B[路由与原传输语义]
    B --> C[DocumentService 发布用例]
    C --> D[PG 查找未删除文档]
    D --> E{状态是 Draft 或 Published}
    E -->|否| F[原 400 错误]
    E -->|是| G[更新状态与发布时间并提交 PG]
    G --> H[按 content_id 读 Mongo]
    H -->|读取失败| I[HTTP 500，PG 不回滚]
    H -->|读取成功| J[发布者创建 taskId 并等待 MQ confirm]
    J --> K[返回完整文档及正文]
```

路由负责 HTTP，service 负责流程，store 负责持久化。这种分工的目的，是让
“先提交 PG，再读 Mongo，再发消息”在代码中保持可见，而不是把它藏进一套
自动补偿规则。原版只允许 Draft/Published；不存在或已软删除的文档按原 404。
重复发布仍更新时刻并创建新消息。

发布不复用 v1 的跨库修改日志和锁。那些机制保持用于旧 CRUD；源 v3 的新增操作
本身没有对应日志。原 TypeORM save 在写入前重新加载并比较字段，特定并发条件下
会把先前读取的快照写回。移植通过真实并发交错保留这一行为，没有趁机改成更强的
并发控制。

正文缺失或 null 按原返回空串；其他 BSON 值使用原驱动的 JSON 语义。发布响应
适配和消费 reader 是两个边界：响应需要 JSON，reader 必须保留原始对象类型，
不能为了序列化方便把代码对象、日期等都变成可分块的字符串。

### 2. RabbitMQ 为什么不代表索引已经成功

发布者生成 `{taskId, type: "BY_DOC_IDS", documentIds: [id]}`。三个拓扑名分别是：

- topic exchange：`rag.reindex.exchange`；
- durable queue：`kh.rag.reindex.queue`；
- routing key：`rag.reindex.by_ids`。

消息持久化、JSON content type 和 publisher confirm 按原协议发送，没有额外
message_id、priority 或 QoS 配置。确认只说明 broker 已确认投递；不可路由的
消息也可能确认成功，原应用没有把 mandatory 打开。

消费成功手工 ack；JSON 解析或整批文档加载失败则 nack，`requeue=false`。
下面的逐文档处理会内部捕获索引错误，所以模型或 bulk 失败仍可能最终 ack。
taskId 用于日志关联，不是数据库中的幂等键。

初始连接有总期限，后续断线按原约五秒重连并重新声明拓扑/消费者。尚未发送的
内存消息可等待恢复；本次实测中已送达但确认被截留的消息在断线后返回失败且
不重放。详见 [MQ 原证据范围](../../../tests/fixtures/contracts/v3/mq/README.md)，
不能把这组故障时序扩写为所有网络故障下的交付保证。

### 3. 一条消息如何成为 kh_chunk 文档

```mermaid
flowchart TD
    A[收到 BY_DOC_IDS] --> B[按顺序加载整个 ID 列表]
    B -->|加载异常| N[nack，不重入队]
    B --> C[逐文档处理，不额外过滤状态或去重]
    C --> D{正文是否空白}
    D -->|是| E[跳过，保留旧索引]
    D -->|否| F[删除该文档全部旧块]
    F --> G[Markdown 分块]
    G --> H[分批 Embedding]
    H --> I[一次 bulk 写入新块，refresh=true]
    I --> J[继续下一文档]
    G -->|异常| K[记录错误，继续下一文档]
    H -->|异常| K
    I -->|异常| K
    J --> L[handler 完成后 ack]
    K --> J
```

先加载整批，意味着后面某个 ID 的数据库错误可以阻止前面已加载文档进入索引。
逐文档阶段则相反：一篇失败不会阻止其后的文档。这个区别来自原控制流，不能
改成“每个 ID 加载并立即处理”，也不能增加 Published 状态过滤。

Markdown 分块按固定 LangChain 分隔符优先级及重叠规则执行。长度使用 JavaScript
UTF-16 单元：emoji 在 Python 中通常一个字符，在原长度计算中可能是两个单元。
标题首匹配、继承和前缀、块顺序、稳定 chunkId 均需要一起保持；仅让文本看起来
相近不能保证覆盖同一条 ES 文档。

Embedding 保留原 key 优先级、URL/model、维度、最大批量 10 及并发 2。
SDK 返回 base64 float32 时按原字节转换；响应顺序直接对应块顺序，不按响应中的
index 字段排序，也不擅自修正数量或维度。重试分类来自固定 SDK：某些 400 错误
包装后会重试，而某些 429 会立即失败。这些是兼容行为，不是本项目推荐策略。

ES 只维护 `kh_chunk`。索引已存在就保留其 mapping，不自动升级维度。
不存在才创建原字段、单分片/零副本等设置。bulk 失败可能留下已经成功的块；
删除旧块后若模型失败，也不会恢复旧块。启动 health 或建索引失败后本进程禁用
ES，不自动后台恢复；禁用 ES 也不代表可以跳过分块和 Embedding。

### 4. 生命周期和已有功能如何相处

应用组装先构造 Embedding 和分块配置，再建立存储、绑定消费者、初始化 MQ/ES。
即使 MQ/ES 均关闭，原版仍要求模型 key，因此旧版测试明确关闭新资源并提供合成
key；生产默认没有为测试而改变。关闭时先释放管线资源，再关闭数据库连接。

解析、上传、旧 CRUD 和恢复命令延续 v1/v2。完整链路测试用原版同一组动作逐步
对比 HTTP、PG/Mongo、消息属性和 ES 文档，特别检查“不触发索引”的动作：
创建、修改和软删除都不能因为新管线接入而意外改变已有索引。

## 四、验证、集成和边界

已独立重放原版 12 步/5 消息完整链路；原 v1/v2 的 1006 项测试通过。
MQ 76 项及 Embedding 147 项独立限定复跑通过。ES和BSON修复已由其他审查者独立复核；正式CLI同12步通过。完整本地回归
**1516项/0跳过/覆盖92.16%**通过。Linux实现CI同样1516项/0跳过，覆盖92.91%，源码包和平台包构建通过，见
[验收记录](acceptance.md)。最终文档head仍须CI通过后才能合并。

原版证据均为合成内容；模型只调用本地受控 HTTP，不代表验证远程模型的检索
质量。启动/失败/并发用例也不是所有数据库或网络调度的穷尽证明。
当前 [PR6](https://github.com/ZKshun/knowledge-hub-fastapi/pull/6) 关联
[Issue5](https://github.com/ZKshun/knowledge-hub-fastapi/issues/5)，实现已验收，待最终文档head CI通过后合并。
