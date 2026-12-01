# v3 RabbitMQ 与向量索引映射

日期：2026-12-01。状态：**先行映射已提交；实现、原版采证与限定独立复审已完成，整版验证中**。Python 起点为已合并 main `4470019085ff7a713eb7d89c6b75994b6db0c7a2`，本版分支 v3、Issue5。下方候选API研究保留为先行依据，最终依赖以`uv.lock`为准；实施与审查结果见[验收记录](acceptance.md)。

**这是移植不是重写，不许顺便优化；先映射再写代码；不确定先查原项目。** 本文承接 [规格](spec.md)、[HTTP/存储映射](http-storage-mapping.md)和[处理管线映射](pipeline-mapping.md)。初始映射来自只读源码；后续运行仅使用隔离合成服务，不读取真实`.env`或改动参考仓库。静态来源与实际观测分别标明。

## 1. 固定来源与职责边界

原 NestJS v3 固定提交：`96707be645ed649dbf306b2c8585016dbb4f7ebc`。下列 `src/…:行号` 全指该提交的 Git 对象，不随参考工作区 main 漂移。原锁为 `amqp-connection-manager 5.0.0`、`amqplib 2.0.1`、`@elastic/elasticsearch 8.19.2`、`@elastic/transport 8.10.2`；原部署为 RabbitMQ 3.13-management、ES 8.17.0。临时两份 v3 source inventory 已先读并复核关键 Git 对象；它们不是提交后的运行证据归档。

| 固定原版文件 | Python 拟入口 | 必须保留的边界 |
| --- | --- | --- |
| `src/mq/rabbitmq.service.ts:22–187` | `integrations/rabbitmq/client.py` | 生命周期、handler 注册、confirm、内存等待/恢复、基础 ack/nack；不持有文档仓储或索引规则 |
| `src/mq/mq.constants.ts:9–15` | `workers/document_pipeline/` 中的拓扑配置 | 三个原名称由 app 传入 MQ adapter；不把文档专属拓扑固化为所有 MQ 客户端默认 |
| `src/mq/document-pipeline.publisher.ts:21–39` | `workers/document_pipeline/publisher.py` | UUID、三字段消息、await publish 和结果日志；不持久化 taskId |
| `src/mq/document-pipeline.consumer.ts:19–39` | `workers/document_pipeline/consumer.py` | 初始化前注册，UTF-8/JSON 和宽松字段访问，调用 orchestrator |
| `src/pipeline/vector-index.service.ts:32–58` | `integrations/elasticsearch/client.py` + app 生命周期 | 基础 AsyncElasticsearch 构造/配置/释放；VectorIndex 决定 health/index 失败后禁用 |
| `src/pipeline/vector-index.service.ts:61–206` | `modules/pipeline/vector_index.py` | `kh_chunk`、mapping、字段转换、删除与 bulk 异常；不把业务字段搬进共享 integration |

生命周期只在当前应用进程内建立一个 MQ 连接/confirm channel、一个 ES 客户端。构造 consumer 并注册 handler 先于 MQ 初始化；shutdown 先关闭 channel 后 connection，ES 关闭其保留的客户端。没有独立 worker 二进制、Outbox、任务表、DLQ、幂等存储、自动补偿或向量检索 HTTP；现有 create/PATCH/DELETE 不新增投递或 ES 清理。消息处理与发布 HTTP 共享进程，HTTP 不等待索引完成。

## 2. RabbitMQ 原行为与 SDK 适配

### 应用与拓扑

| 项目 | 原行为与来源 | Python 要求 |
| --- | --- | --- |
| 开关 | `rabbitmq.service.ts:29–32` 默认字符串 `true`，只有精确字符串 `false` 禁用 | 不 lower/trim，不套用其他集成的布尔转换；`FALSE`、空串、`0` 仍启用 |
| 连接 | `:44–51` URL 默认 `amqp://guest:guest@localhost:5672`；连接期限 `Number(...'15000')` ms | 保留 JS Number/计时语义，不增正整数或 finite 校验；异常值列入采证；日志按源正则隐藏密码 |
| 初始化 | `:56–108` 建 manager/channel，setup 后等待 channel 就绪，与总期限 race；失败 close（仅此处吞 close 错误）、置空并重抛 | 初次不可达应在期限内持续尝试，最终阻断启动；不能首次拒绝便立即失败，也不能无限启动重试 |
| 拓扑 | `:162–166` topic exchange=`rag.reindex.exchange` durable；queue=`kh.rag.reindex.queue` durable；绑定=`rag.reindex.by_ids` | exchange/queue 非 auto-delete，queue 非 exclusive；不加 TTL、长度、DLX、其他 bindings |
| handler | `:131–133,171–185` Map 按 queue 保存，setup 遍历注册 | 同 queue 后注册覆盖；晚注册只影响下次 setup，不主动热绑定 |
| 消费 | `:173–183` 无 consume options，无 prefetch 调用；null 忽略；正常 await handler 后 ack，异常 `nack(msg,false,false)` | 手工 `ack(multiple=False)` / `nack(multiple=False,requeue=False)`；不同消息可并发，不加 semaphore、任务队列或业务锁 |
| 关闭 | `:125–128` await channel.close，再 await connection.close | 关闭 pending publish 的行为按固定 ChannelWrapper；不擅自 drain 消费完成、补投或把所有关闭错误吞掉 |

原 SDK manager 的默认心跳参数为 5 秒，reconnect delay 为 5 秒；URL 已带 heartbeat 时按原覆盖规则处理。心跳协商值与实际重连计时仍需真实 broker 观测，不能把配置值直接写成实测间隔。[固定 manager 源](https://github.com/jwalton/node-amqp-connection-manager/blob/v5.0.0/src/AmqpConnectionManager.ts#L170-L187)。

Task4 `heartbeat.json` 已补原版 8 个真实握手观测：空值用 5、0 明确禁用、7→7、120 与 broker 60 协商为 60；`7.9`/`7suffix` 经 parseInt→7；`bogus`/负数使初始化超时，未发 tune-ok。固定 amqplib2.0.1 `lib/connect.js:46–62` 和 `lib/connection.js:120–169` 为依据。锁定 aiormq6.8.1 不做此协商，非法值还转为 0；真实 Python 回放 5 RED。因此 `integrations/rabbitmq/connection.py` 拟在独立连接子类的握手边界保留源 URL parseInt、0 特例和 server min/max 规则，经 aio-pika 的局部 UnderlayConnection 接入；不全局替换 SDK，不硬编码 broker 的 60。心跳存活检测的计时精度与不同 broker 配置仍不由这 8 个样本外推。

### 发布、确认与断线等待

`rabbitmq.service.ts:140–159`：禁用或 channel 为 null 返回 false；其他情况 await `publish`，contentType=`application/json`、persistent=true；resolve 后 true，reject 后只日志并 false。原调用不设置 mandatory、publish timeout、expiration、correlationId、messageId、timestamp 或 headers。原 amqplib 默认 mandatory=false，persistent 对应 deliveryMode=2；不能因候选 SDK 默认不同改变不可路由消息的处理。[固定 amqplib 参数源](https://github.com/amqp-node/amqplib/blob/v2.0.1/lib/api_args.js#L165-L216)。

固定 [ChannelWrapper](https://github.com/jwalton/node-amqp-connection-manager/blob/v5.0.0/src/ChannelWrapper.ts) 默认 confirm=true；JSON 经 `JSON.stringify` 后 UTF-8 Buffer；应用未设置 publishTimeout。待发送/未确认消息保存在进程内，异常回调根据当时 channel 状态及错误码决定是否等待重连；broker 拒绝和不可恢复协议错误不能一律无限重试。`close()` 拒绝未发/未确认 Promise。因此 publish HTTP 可能在 broker 断开后一直等待确认，进程退出又会丢失内存状态；不存在持久任务保障，也不能声称所有未确认消息必重发或 exactly-once。

Task4 真实原版补证（`tests/fixtures/contracts/v3/mq/broker-002/`）：broker 已接收、确认帧被本地代理暂存后 TCP 断开，原在途 publish 立即返回 false，队列保留该消息且本轮不重发；断线后新排队 publish 则约 5 秒后重连成功。两者必须分开。单独 channel 404 后第一条返回 false，后续 publish 等待，不能以 robust 自动新建 channel；close 清理当时 pending，但同一旧 wrapper 之后的新 publish 仍处于等待。`initial.json` 另证首次失败后约 5 秒重试成功，以及 5400ms 总期限内两次尝试后失败；close 也令未确认 publish 返回 false。所有结论针对已归档故障时序，不把静态依赖注释扩大为未测故障保证。

候选 aio-pika 具备所需 async AMQP API，但直接替换不等价。以下官方源以可定位的 **9.5.5 tag 作为 API 研究快照**，不是版本选择；若最终锁其他版本，需重核这些点：

| 候选 API/默认 | 适配结论 | 官方 primary source |
| --- | --- | --- |
| `connect_robust`：reconnect_interval=5、fail_fast=true；connect timeout 传到底层单次连接 | 原是启动总期限内重试；须管理总期限和 cleanup，不能直接传 timeout=15 便称等价。明确 heartbeat=原规则；不要依赖服务器/aiormq 默认值 | [RobustConnection](https://github.com/mosquito/aio-pika/blob/9.5.5/aio_pika/robust_connection.py#L25-L35) |
| RobustChannel 自动恢复 exchange/queue/consumer；默认会发 basic_qos(0) | 0 表示不限额，但原根本没有 prefetch 调用；不要引入正数 prefetch。若保留 robust channel，记录零 QoS 的 wire 差异并验证不限额；建议普通 channel 加受控 setup/reconnect adapter，避免额外自动恢复动作 | [RobustChannel._on_open](https://github.com/mosquito/aio-pika/blob/9.5.5/aio_pika/robust_channel.py#L123-L144) |
| `channel(publisher_confirms=True,on_return_raises=False)`；`Exchange.publish(...mandatory=True,timeout=None)` | 显式 confirm、mandatory=False、timeout=None；body 已按原 JSON 编码，Message 设置 content_type 与 PERSISTENT；SDK confirmation 是帧/None，不是原 service 的 bool | [Channel](https://github.com/mosquito/aio-pika/blob/9.5.5/aio_pika/channel.py#L59-L96)、[Exchange.publish](https://github.com/mosquito/aio-pika/blob/9.5.5/aio_pika/exchange.py#L150-L192) |
| RobustConnection 恢复连接/拓扑不等于 ChannelWrapper pending publish 生命周期 | adapter 拥有待发/待确认 Future、发送背压和恢复状态；只重试原可恢复路径，broker nack 应失败。SDK 下层异常/取消不应令尚可恢复的 publish 过早 false；也不能把所有错误都排队 | [RobustConnection](https://github.com/mosquito/aio-pika/blob/9.5.5/aio_pika/robust_connection.py)、[Exchange.publish](https://github.com/mosquito/aio-pika/blob/9.5.5/aio_pika/exchange.py) |
| Queue.consume 默认 no_ack=False，回调接收 IncomingMessage；IncomingMessage.nack 默认 requeue=True；process context 异常用 reject | 保留手工 ack/nack，显式 requeue=False；不以 `async with message.process()` 替代 source nack，不默认早 ack。channel 失效后 ack/nack 的异常和 broker redelivery 另测，不把“应用不重入队”等同于“连接丢失永不重投” | [Queue.consume](https://github.com/mosquito/aio-pika/blob/9.5.5/aio_pika/queue.py#L182-L234)、[IncomingMessage](https://github.com/mosquito/aio-pika/blob/9.5.5/aio_pika/message.py#L399-L545) |

当前推荐 aio-pika 作为 AMQP 协议层，以上兼容 adapter 留在 `integrations/rabbitmq/`；不复制完整通用 SDK。普通 channel/robust channel 的最终取舍须以断线采证决定，不能同时叠加两套互不协调的恢复循环。

### 消息与确认边界

publisher 每次生成 `{taskId:<UUID>,type:'BY_DOC_IDS',documentIds:[<字符串ID>]}`，字段顺序按源构造；taskId 只日志，重复发布不去重。consumer 使用 Node UTF-8 replacement decode 后 JSON.parse，不执行运行时 TS schema。Python 不新增严格 Pydantic DTO；UTF-8、NaN/Infinity、null/primitive、字段缺失/错误类型按原实际行为分别采证，不能用 Python 默认 json.loads 宽松接受非 JSON 常量。

Task4 的公共纯转换映射：原 `JSON.stringify`/UTF-8、`JSON.parse`/JS Number 和字段缺失 sentinel → `core/json_values.py`；`integrations/rabbitmq/json_codec.py` 只显式重导出相同函数/同一 UNDEFINED 对象，供既有 MQ 调用稳定使用。documents 的原 `pg.prepareValue` 已出现同一 JS 字符串化需求，因此公开共享此边界，不让 documents 依赖 RabbitMQ。它不修改 v1 HTTP body/JSON 语法算法。MQ 当前有 15 个原编码字节对照及 30 个原 consumer callback 观测；不能将这些样例泛称任意 JS 数字格式已穷尽验证。

锁定 aiormq 6.8.1 的 `basic_publish` 自动生成内部 message_id，aio-pika 9.5.5 Message 还默认 priority=0；真实完整属性 RED 证实普通调用会多出这两个 wire 字段。`integrations/rabbitmq/wire.py` 只对本版消息的 properties 序列化保持原三项（content_type、headers={}、delivery_mode=2），内部 confirm 跟踪照常保留，不修改 SDK/global serializer。真实 broker get 回读完整属性集合后验证；不能只检查正文和 contentType 就宣称协议相同。

orchestrator 未知 type/空 IDs 正常 return→ack；JSON 解析失败、整个 ID 列表的 PG/Mongo 加载异常→nack/requeue=false。逐文档 embedding/bulk 异常在内部被 catch，即使全部文档失败，handler 仍 resolve→ack。同消息内 ID 顺序且不去重，不同 delivery 可并发。发布 HTTP 等待 publish confirm，不等待 consumer。这些是 [处理管线映射](pipeline-mapping.md)的边界，MQ adapter 不猜测业务成功。

## 3. Elasticsearch 原行为与 SDK 适配

### 生命周期与失败

| 阶段 | 原固定 `vector-index.service.ts` | Python 要求 |
| --- | --- | --- |
| 配置 `:26–29,39–42` | enabled 仅精确 `false` 禁用；node 默认 `http://localhost:9200`；dimension=Number(default1024) | 不强化维度校验；embedding 和 mapping 共用原维度语义；禁用不构造 ES client |
| 构造 `:43` | `new Client({node})` 在 try 外 | URL/客户端构造错误不可被归为可降级 health 错误；Python async SDK 的延迟校验差异需探测 |
| 初始化 `:44–55` | await cluster.health，再 ensure index；不要求 green/yellow；任一步异常 warn、es=null，应用继续 | 用 `cluster.health()`，不能用 ping 替代；不能加 wait_for_status。失败后本进程无后台重建，不因下次 index 自动重新构造 |
| 释放 `:58–60` | 仅 await 当前 es?.close | 正常客户端关闭；初始化失败被置 null 的 client 在原版未显式 close，该行为与 Python aiohttp 资源释放要求有差异，需在实施时显式记录处理，不伪称源已清理 |
| delete `:63–89` | 无 es 返回；deleteByQuery(term document_id,refresh=true)。message 含 index_not_found 静默，其他错误日志但仍返回 | 不改成抛错，不对所有404一概忽略；错误字符串转换按两端受控响应核对 |
| index `:94–125` | 空 chunks 先 return；无 es return；每次非空写之前 ensure index；bulk refresh=true | 不因禁用跳过上游分块/Embedding，不加自动恢复、补偿或事务 |

### mapping 与写入字段

`createIndexIfNotExists:131–183` 固定索引 `kh_chunk`：exists 为真直接返回，不比较/升级旧 mapping 或维度；不存在才 create。并发创建时仅错误 message 包含 `resource_already_exists` 才忽略，其余重抛。设置 shards=1、replicas=0、refresh_interval=`5s`，不添加 IK analyzer（原镜像安装 IK 不等于索引使用 IK）。

| ES 字段 | 原映射 | `buildDocMap:186–205` 来源/缺省 |
| --- | --- | --- |
| chunk_id / document_id | keyword | chunkId / documentId（字符串）；bulk `_id=chunkId`，不是文档ID |
| document_title | text，子字段 keyword:keyword | documentTitle |
| content | text | content |
| heading | keyword | heading ?? null |
| chunk_index / total_chunks | integer | chunkIndex / totalChunks |
| category_id / author_id / team_id | keyword | 对应 camelCase ?? null |
| doc_status | integer | docStatus ?? null |
| publish_time | date | publishTime ?? null |
| indexed_at | date | **每块**调用 new Date().toISOString()，不是一次 batch 时间 |
| embedding | dense_vector：dims=配置维度、index=true、similarity=cosine | 仅 embedding?.length 为真时加入；undefined/空数组省略 |

不把 `''`、0、false 当成 null；不加入 summary/tags/is_public/counts；不修复错误维度、NaN/Infinity、空向量或响应长度。非 JSON 数值在 JS serializer 的转换与 Python serializer 默认差异需受控采证，不能只比普通有限数组。

bulk 一次传整个 operations 列表：交替 `{index:{_index:'kh_chunk',_id:chunkId}}` 与完整 docmap，保持块顺序，refresh=true。response.errors 为真时只数 `item.index?.error` 项，抛 `ES 批量索引部分失败：N 条`；成功项保留，不回滚、不单项自动重试。即使 errors=true 但无 index.error，也按源抛 N=0。调用方逐文档 catch 后继续/ack。

### AsyncElasticsearch 候选 API 与 transport 默认差异

官方 Python 8.19 支持 AsyncElasticsearch、async API 与关闭；需要 aiohttp/async extra。此处以 **elasticsearch-py v8.19.0 / elastic-transport-python v8.17.1** 为可定位研究快照，原 Node 8.19.2 不意味着 Python 也必有同号版本。root 最终锁 8.x 的确切包/传递依赖后重核；不用 9.x 默认兼容层推断行为。[官方 async 文档](https://elasticsearch-py.readthedocs.io/en/v8.19.0/async.html)。

API 可直接对应 `await client.cluster.health()`、`await client.indices.exists(index=...)`、`await client.indices.create(index=...,settings=...,mappings=...)`、`await client.delete_by_query(index=...,query=...,refresh=True)`、`await client.bulk(operations=...,refresh=True)`、`await client.close()`。Python 返回 ApiResponse 包装，exists 需取 boolean body，其余读 body；不能把包装对象存在当作 HEAD=true。[官方 indices API](https://elasticsearch-py.readthedocs.io/en/v8.19.0/api/indices.html)、[AsyncElasticsearch 源](https://github.com/elastic/elasticsearch-py/blob/v8.19.0/elasticsearch/_async/client/__init__.py)。不使用 async_bulk/helpers：它们的拆批、item retry、异常包装不能替代原一次 bulk。

| 项目 | 固定原 JS transport8.10.2 | Python 候选及要求 |
| --- | --- | --- |
| 请求期限 | 应用有效默认600000ms：固定Client8.19.2的`lib/client.js:143`覆盖transport自身30000ms默认 | NodeConfig默认10秒；显式request_timeout=600。原受控HTTP超过30秒仍等待，固定client有效配置补证归档于实现证据 |
| 最大重试 | maxRetries=3，首试外最多3次 | 显式 max_retries=3；不得再叠业务重试 |
| headers timeout | retryOnTimeout=false；Undici等待响应头的TimeoutError不重试 | 显式 retry_on_timeout=False；与下方body读取错误分开分类 |
| HTTP重试 | 502/503/504；429不重试 | Python 默认含429；显式 retry_on_status=(502,503,504) |
| 连接错误退避 | 连接故障标 dead，达到 node 数后 equal-jitter；单 node 首次 retry 即等待。ceiling=min(4,2**attempt)/2，delay=ceiling+U[0,ceiling)，单位秒 | Python async perform_request 无等价 sleep。需要最小 transport adapter，沿原错误分类/尝试次数加退避；受控 clock/random 测窗口，不能靠普通应用重试包装重复请求 |
| discovery/compression | 没有启用 sniff 或请求压缩 | 显式/核实 sniff 三项 false、http_compress=false；保留单 node，不自动发现新集群 |
| 错误与 JSON | Node Error.message、JSON/NDJSON serializer、vendor headers及 product check | ApiError/transport exception 的 str/body、HEAD404、bulk NDJSON、有限/非有限数、Unicode 待对照；只适配可观察行为，不伪造平台 User-Agent 相同 |

#### 独立审查补证：响应体与连接数（2026-12-01，修复前映射）

固定 `@elastic/transport8.10.2/lib/connection/UndiciConnection.js:45–49` 同时规定
`pipelining:1`、`connections:256`、`headersTimeout:this.timeout` 与
`bodyTimeout:this.timeout`。`bodyTimeout` 是数据之间的空闲期限，不是整个响应总时长。
`:106–129` 的逐请求超时覆盖仅等待 headers，headers到达即清除额外timer；
`:174–204` 再读完整body，`:207–211` 将body读取失败包装为ConnectionError，进入
原Transport的3次retry/equal-jitter。不能把所有叫作timeout的异常一律归为不重试。

审查真实loopback HTTP把原Client的timeout仅在诊断中缩放为80ms：每30ms传一段、
总长约210ms的body原版成功；首个body停滞、第二次正常时原版2次请求后成功。
初始Python total timeout两例均1次ConnectionTimeout。另同端点16并发请求，原版
最大同时16，初始Python最大10，实际NodeConfig.connections_per_node也是10。
审查原始记录在 `.local/v3-review-es-timeouts-original.json` 与
`.local/v3-review-es-concurrency.json`；正式重采归档为
`tests/fixtures/contracts/v3/vector/timeout-shapes.json`，对应
`scripts/legacy_v3/vector_timeout_shapes.cjs` 和独立 `timeout-shapes-manifest.json`。

最小目标：ES局部HTTP node区分header等待与body空闲，并按源分类body读取错误，
不叠加业务重试；create_client显式256连接。上层600秒常数、headers timeout不重试、
bulk部分成功保留、取消传播及既有业务顺序保持。该补证不是自然等待600秒的新运行，
原已归档600秒单次header hang仍有效；不得将本修复扩大为日期解析或其他SDK默认的优化。

限定实现现位于 `integrations/elasticsearch/http_node.py`：沿固定 Python SDK 保留
会话、TLS、headers、日志和关闭，局部将 headers deadline 与 body idle timer 分开。
body读取失败映射为ConnectionError，取消直接传播；现有transport独占retry。
`create_client` 同时固定client/node的600秒与每node256连接；每node独立connector的
总上限也设256，避免aiohttp默认100再次截断。新的6项测试与既有23项ES测试联合
29 passed/0skip、限定覆盖92.80%；这是本次范围结果，不是整版验收。

依据：[固定 JS transport](https://github.com/elastic/elastic-transport-js/blob/v8.10.2/src/Transport.ts#L550-L625)、[其默认配置和退避函数](https://github.com/elastic/elastic-transport-js/blob/v8.10.2/src/Transport.ts#L784-L787)、[Python NodeConfig](https://github.com/elastic/elastic-transport-python/blob/v8.17.1/elastic_transport/_models.py#L217-L228)、[Python transport 默认](https://github.com/elastic/elastic-transport-python/blob/v8.17.1/elastic_transport/_transport.py#L102-L108)、[Python async retry 循环](https://github.com/elastic/elastic-transport-python/blob/v8.17.1/elastic_transport/_async_transport.py#L269-L334)。这里的“无自动恢复”是应用在 init 失败后 es=null；不能误删已成功客户端正常的底层请求重试/连接恢复。

## 4. 接口与装配约束

以下内部边界由先行建议落实为当前实现；构造配置及细节以对应源码和最终uv.lock为准。业务模型遵循 [pipeline models](pipeline-mapping.md)，不向业务层泄漏 aio-pika/ES SDK 类型。

```python
# integrations/rabbitmq/client.py：基础传输，拓扑数据由 app 注入
MessageHandler = Callable[[bytes], Awaitable[None]]


class RabbitMqClient:
    @property
    def is_enabled(self) -> bool: ...
    def register_handler(self, queue: str, handler: MessageHandler) -> None: ...
    async def initialize(self) -> None: ...
    async def publish(self, exchange: str, routing_key: str, payload: JsonValue) -> bool: ...
    async def close(self) -> None: ...


# integrations/elasticsearch/client.py：仅基础 client/transport 配置工厂
# modules/pipeline/vector_index.py：实现 models.VectorIndex 协议及业务 mapping
class ElasticsearchVectorIndex:
    async def initialize(self) -> None: ...
    async def delete_by_doc_id(self, document_id: DocumentId) -> None: ...
    async def index_chunks(self, chunks: Sequence[DocumentChunk]) -> None: ...
    async def close(self) -> None: ...
```

bytes handler 足够承载本版只读 body 的 consumer；ack/nack 留在 MQ adapter，SDK delivery tag 不跨层传播。publisher 保持 `async after_publish(document_id: DocumentId) -> None`，返回值不加入 HTTP。ES client 工厂在业务 init 的 try 外调用；health/ensure 在 try 内。时钟注入时仍每块读取一次，ISO 毫秒精度保留原规则；不要把整个 batch 固定一次 now。具体 settings 数据类型与异常兼容由 root 统一，不在本文新增配置项。

## 5. 先行采证矩阵与结果入口

下表为先行映射阶段的采证计划，现有归档及限定回放/复审结果见上方补证和[验收记录](acceptance.md)；不表示所有网络故障时序或矩阵泛化输入均已穷尽。采证使用固定原Node构建、隔离 RabbitMQ3.13/ES8.17、新库/新索引与合成文档；不得挂原数据卷。归档原请求/消息 bytes、响应、broker topology/ack-redelivery 观测、ES mapping/docs 和版本/hash。精确时间用事件屏障/受控 clock 检查先后与窗口，不对随机延迟做单点耗时断言。实际服务启停/故障注入以归档的隔离采证为限。

| 组 | 输入/故障 | 应保留/观察的结果 |
| --- | --- | --- |
| MQ配置/初次连接 | 缺省；false/FALSE/空/0；可达、拒绝、错误凭证、错误URL；timeout普通/0/负/非数 | enable/Number语义、总期限内重试、原初始化错误/脱敏、清理、启动是否失败 |
| MQ拓扑/注册 | 正常/重连；重复注册；ready后晚注册；冲突拓扑 | 三名称及 durable/类型/arguments；无正数 prefetch；setup错误/ready边界；晚注册何时生效 |
| MQ正常投递 | 重复发布同文档、Unicode/字符串ID | 原 message bytes/字段/属性、UUID格式、confirm 后 HTTP 可返回；无 taskId持久化或结果字段 |
| MQ断线 | 已ready后断开；断线期间 publish；发送后confirm前断开；恢复；pending时close | publish Future 不提前成功/失败；5秒配置及恢复顺序、可能重投、不可恢复协议错误、Channel closed 处理 |
| MQ消费 | 正常、未知type、空/重复IDs；非法UTF-8/JSON/非JSON常量；null/primitive/字段类型错误 | Node decode/parse/字段访问边界；ack/nack(false,false)、无DLQ；不同消息并发不被串行化 |
| 管线确认 | PG/Mongo加载失败；每文档embedding失败、bulk失败；全失败 | load阶段nack不重入队；逐文档catch后ack；ES disabled仍调用embedding |
| ES初始化 | disabled；health红/黄；health失败；missing/exists/错误维度旧index；并发create；构造URL失败 | health→exists→可选create顺序；原settings/mapping；失败置null无后台恢复；构造异常边界 |
| ES文档 | 可选值missing/null/空串/0；多个chunk；空/有限/非有限/错维embedding | 完整snake字段、每块indexed_at、embedding省略条件、稳定_id、序列化差异；不自动修值 |
| ES删除/写入 | 空chunks；missing index；其他delete失败；bulk全成功/部分失败/errors=true但无index.error | delete吞错后继续、refresh=true、一次交替NDJSON、精确N条异常、不回滚成功项、不helper重试 |
| ES transport受控HTTP | HEAD200/404；429/500/502/503/504；socket失败；响应超时；错误body/headers | 请求数首试+3；429不重试；timeout不重试；连接equal-jitter窗口；message substring、product check和wire行为 |
| 生命周期/回归 | 启停时断线/未确认/正在消费；仅create/PATCH/DELETE | 资源关闭与异常边界按原观测；旧入口不额外投递/删除ES；不把失败降级解释成索引成功 |

## 6. 源文件核对锚点

| 固定源文件 | Git blob | 原始 bytes SHA256 |
| --- | --- | --- |
| `src/mq/rabbitmq.service.ts` | `1d7fcb17da0cdeb641cd3e2c8e912575e533674d` | `ed176ceebbea70e321a149dee565add59ab04b8fd29fe83d4c05993321b071ce` |
| `src/mq/mq.constants.ts` | `b8441a9844d985617bd2b4e08d17c2a874aa018f` | `3c192cde9b0e21e52d43a123927294c8e9118ba9eed6ae1f4f81f05ceb51b074` |
| `src/mq/document-pipeline.publisher.ts` | `f0b53ae838666d63d71e2a73ed56361f246b9b82` | `768dd85b893b927b811d907aa1d318de034e50b7a2f47ca68dfd5ad5458847d8` |
| `src/mq/document-pipeline.consumer.ts` | `6adb3eb81224458c6c05e1ca91c3c6274f614567` | `96a915289c40f76ac25ea8e4f8bb1e2df41c93726005067d637b669da0293437` |
| `src/pipeline/vector-index.service.ts` | `6bfbe15d8d5318e3769a1d916c4dd41126fc897d` | `5d9a6b4915fad186b293b46a5c101c91fee99ed8efbb41b86d2a77334dea6ab2` |

SDK 官方 tag 链接用于复核 API/默认值；最终lock、源码/许可证/hash已随实施证据固定；wire、broker/ES的实际验证范围见验收记录。本文保留先行研究依据，不能单凭API/默认值文档或采证计划标记整版验收。
