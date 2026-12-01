# v4 原版到 Python 总映射

日期：2026-12-01；阶段：**先行映射已于 d355729 提交，现已有实现与运行证据，整版验证进行中**。
Python v4 从已验收 v3 合并后的 main
`27015aee8abe612167c65cebffcf260f486ad078` 创建。
**这是移植不是重写；不顺便优化；先映射再代码；不确定先查原项目。**

本文首先依据固定 Git 源码和 Python v3 实现只读核对，给出本版需求、职责、接口及
证据计划，先于任何 v4 代码提交。原锁构建、HTTP、broker、ES 和生命周期已补运行
证据，分别见[发布实现](publication-implementation.md)、[MQ实现报告](../../../scripts/legacy_v4/mq-implementation-report.md)、
[Search实现](search-implementation.md)和[生命周期](lifecycle-evidence.md)。专题细节见
[发布与 MQ 映射](publish-mq-mapping.md)和[Search 索引映射](search-mapping.md)；最终结果
及仍未关闭的审查/回归项见[验收记录](acceptance.md)，不从文件存在推定版本通过。

## 1. 固定来源与变化范围

| 基线 | 固定值 / 核对方式 |
| --- | --- |
| 原 v3 | `96707be645ed649dbf306b2c8585016dbb4f7ebc` |
| 原 v4 | `3199525bd11e7ea78de1c20217bb0b2ebab44420`，本地 `origin/v4` 与 `v4` |
| 原 v4 Git parent | `128af12c0055f8037e473351f554ab60bfb4e46b`，不是上列固定 v3 分支端点 |
| 对比边界 | 比较上述两个固定提交的最终文件树，不用祖先范围 log 代替；主线历史另一个 `3d0c682` 不用于本版 |
| 实际变化 | 14 文件；11 项文本变化，另3项 `.DS_Store` 二进制元数据不属于功能移植 |

原路径以下均相对 [NestJS 参考仓库](../../refactor/source-inventory.md)，行号属于固定 v4，
不属于其当前 main 工作区。变化集中在 document service、MQ publisher/consumer/
messages/constants/Rabbit 拓扑、pipeline module/orchestrator，以及新增
`src/pipeline/search-index.service.ts`。`.env.example` 只改两行注释，`curl3.md` 补示例。

逐项比较 Git blob 已确认：controller、全部 document DTO、entity、Mongo schema、
PostgreSQL/Mongo 初始化脚本、`package.json`、`pnpm-lock.yaml`、`docker-compose.yml`、
`src/main.ts`、`src/app.module.ts`、原分块/Embedding/向量服务无变化。
本版没有新增 HTTP 路由、业务数据库字段/迁移、依赖包、环境键或部署容器。
新增持久化资源是 Search exchange/queue、三条新 binding，以及 ES `kh_document`。
ES 同名索引与 PostgreSQL `kh_document` 表仍是不同存储。

## 2. 需求 → 源 → Python → 验证出口

| 需求 | 固定原入口 / 行号 | 目标职责与位置 | 必须保持的行为 | 证据出口（均待运行） |
| --- | --- | --- | --- | --- |
| **R4.1 发布双管线** | `document/document.service.ts:277–315`；`mq/document-pipeline.publisher.ts:31–36` | `documents/service.py` 与 `models.py` 发布协议；`workers/document_pipeline/publisher.py` | PG查询/状态→save提交→Mongo读→并行启动RAG ID消息与Search快照消息；各自UUID，等待投递而非ES完成；投递异常不回滚已发布状态 | 原HTTP/PG/Mongo、两消息bytes、confirm事件屏障、部分失败后留存 |
| **R4.2 Search快照** | `mq/document-pipeline.publisher.ts:76–132` | 同一publisher内聚合快照构造；按需复用已验收core文本/JSON原语 | 固定camelCase字段顺序；正文真值判断后按UTF-16前1000单元截取；日期原toISOString；保留null/undefined/BSON边界，不先套HTTP响应转换 | 原publisher/真实MQ字节、代理对边界、空值及raw BSON、异常构造时另一消息去向 |
| **R4.3 删除索引** | `document/document.service.ts:323–347`；publisher`:39–43/63–69/96–102` | `documents/service.py` 删除成功后的publisher调用；同一worker构造两种DELETE消息 | 原PG软删除→Mongo软删除→并行投递；成功时清RAG及Search；消息异常不撤销删除。保留既有Python v1恢复，不把恢复扫描变成新投递入口 | 原双库故障顺序、无Mongo匹配、MQ失败、两索引留存与重复删除 |
| **R4.4 双队列消费** | `mq/rabbitmq.service.ts:167–204`；consumer`:25–57`；orchestrator`:46–99` | `integrations/rabbitmq/models.py/client.py` 最小拓扑扩展；`workers/document_pipeline/topology.py/consumer.py`；`pipeline/orchestrator.py` | 同一应用/同channel两队列；原JSON与日志先执行；RAG删除不读库；Search直接用快照；成功ack、抛错nack(false,false)，不新增schema/prefetch/DLQ | 真实拓扑/重连/两队列并发、原错误shape、ack/nack和无读库trace |
| **R4.5 Search ES写删** | `pipeline/search-index.service.ts:23–129` | 新 `modules/pipeline/search_index.py`；复用 `integrations/elasticsearch/` 基础client工厂；`pipeline/models.py` 小协议 | 独立client；health→exists→缺失才create；单条index覆盖与refresh=true；内层doc.id作ES ID、覆盖indexedAt；删除普通错误吞掉但保留错误处理二次抛出 | 原SDK真实HTTP、独立真实ES mapping/覆盖/删除/错误消息、缺索引及已有mapping |
| **R4.6 生命周期与不触发边界** | `pipeline/pipeline.module.ts:19–26`；consumer`:25–31`；search`:28–51`；document service`:191–261` | `app/pipeline.py/factory.py/lifespan.py` 装配Search实例/协议/关闭；旧router/CRUD保持 | 提前注册两个consumer；Search与Vector各自初始化/降级/关闭；create、upload、PATCH（含发布/归档）不新投递；无Search查询API/自动重建 | 原启动/关闭及双client独立失败、取消资源释放、旧接口零消息、整链路和v1–v3回归 |

R4.1–R4.4 的消息和HTTP详细映射以[发布与 MQ](publish-mq-mapping.md)为入口；
R4.5–R4.6 的ES与消费错误细节见[Search](search-mapping.md)。两专题共享下面的时序
与接口边界，真实采证若推翻静态推导，先修订映射并保存原观测，再写实现。

## 3. 完整调用链与失败边界

### 发布：保存后的元数据与正文只读取一次

`PUT /documents/:id/publish` 仍查未删除PG记录，只允许原状态0/1，刷新publishTime并
保存；提交后读Mongo正文，再将当次saved实体与正文传给publisher。Mongo读取失败在
publisher的try/catch之外，不能扩大catch，也不能为生成快照在提交后重读PG。
重复发布仍刷新时间并发两种消息，HTTP返回原saved快照及正文。

publisher的 `Promise.all` 先调用RAG trigger，再调用Search trigger，随后等待整体。
两者均启动，不是先等待RAG成功再发Search；各自生成taskId，没有跨消息事务。
低层publish失败false不会回滚另一消息；构造快照等上层异常可令Promise.all提前拒绝，
已启动的兄弟任务不会因该拒绝自动取消。Python不得以失败时取消兄弟任务的TaskGroup
替换此语义；具体调度和HTTP结束时未完成任务的归属须用原事件屏障补证。

Search快照按源顺序仅包含 `id/title/summary/content/categoryId/tags/status/isPublic/`
`viewCount/likeCount/commentCount/authorId/publishTime/createdAt/updatedAt`。
没有teamId、contentId、wordCount、favouriteCount等额外字段。
`if(content)` 后判断 `length > 1000` 再 `substring(0,1000)`：空字符串变null，空白
保留，不能按Python字符数切分或预trim；原实际Mongo值不受TS注解运行时校验。
快照构造、MQ JSON序列化与HTTP BSON响应转换是三个阶段，不得提前合并。

RAG消费仍按消费时数据库内容读库；Search消费只使用发布时消息快照。
因此两种索引可能看到不同内容；旧INDEX晚于DELETE可重建旧记录，源没有版本栅栏、
过时消息拒绝或自动补偿。不能为了“保持一致”新增查库或消息版本。

### 删除：存储成功后才发两条清理消息

原 `DELETE /documents/:id` 顺序为查PG→PG deleted=true提交→Mongo updateOne→
publisher.afterUnpublish→返回 `{id,deleted:true}`。Mongo filter只按_id，不校验
matchedCount；Mongo异常时不进入消息阶段，源没有跨库回滚。
Python已有v1删除/恢复协议继续保留，新增hook接在正常soft_delete完成之后，
不改写既有journal/补偿，也不让恢复scanner、PATCH归档或未知入口自动投递。

两种清理消息分别是RAG `DELETE_BY_DOC_IDS/documentIds=[id]` 与Search
`DELETE/documentId=id`，其中id沿用删除请求参数，不另取PG规范化后的ID。
RAG删除逐ID调用现有vector删除，不加载PG/Mongo；Search
单条ES delete按外层documentId，不借用RAG delete_by_query。

### 消费：返回值、异常处理和确认不能混淆

consumer先UTF8解码/JSON.parse，再插值日志，再调用orchestrator。任一前置步骤都可能
失败；例如原日志的属性访问或字符串转换异常不能因Python没有同样日志而消失。
Search INDEX仅按JS真值检查document，空对象/数组为真；写入ID来自内层doc.id，
不强制等于外层documentId。未知type或缺少真值快照会返回，不等于成功写入ES。

正常Search index异常向外传播，进入Rabbit handler的nack(false,false)。Search delete
捕获错误后取 `error instanceof Error ? error.message : String(error)`，再调用
`message.includes('404')`：**普通字符串message的异常被吞掉，随后仍可ack；
若Error.message不是字符串，includes可再次抛出，最终nack**。不能写成“删除永远ack”
或把message无条件str化后抹去此边界。RAG删除也沿用其既有错误分类，不强行统一两服务。

Search索引初始化失败置null后的跳过属于原降级行为，不是索引成功；index只在初始化
ensure一次，既有mapping不升级，没有自动重建。`indexedAt`由消费写入时生成并覆盖输入
同名字段；Search保留camelCase，RAG仍使用原snake_case索引字段。

## 4. 最小公开接口与装配候选

已核当前Python v3：`DocumentPipelinePublisher.after_publish`仅收ID；
`delete_document`仅等待store.soft_delete；RabbitTopology只表达单exchange/queue/
routing_key；PipelineOrchestrator有reader/chunker/embedder/vector四依赖。
下列为本版需要的最小扩展，**尚未落地**，不添加与本版无关的通用框架。

| 位置 | 候选公开边界 | 约束 |
| --- | --- | --- |
| `documents/models.py` 发布协议 | `after_publish(document: Document, content: object = None) -> None`；新增 `after_unpublish(document_id: DocumentId) -> None`，均async | 传现有saved与原正文；object用于保留真实BSON边界，不用HTTP schema预清洗；正式签名与专题映射统一 |
| `documents/service.py` | publish调用新协议；delete增加publisher注入 | 只在源规定的阶段投递，不将SDK/Rabbit细节写入store；router只传应用依赖 |
| `workers/document_pipeline/publisher.py` | 实现两公开hook；快照构造属于该worker | 使用原字段/UUID/UTF16/并行语义；不新增共享taskId或持久任务 |
| `integrations/rabbitmq/models.py/client.py` | 拓扑输入须表达两组exchange/queue、各两routing_key | 保持同channel、durable/topic、原声明顺序；确切数据类在专题统一，不用每个binding新建client |
| `pipeline/models.py` | `SearchIndex.index_document(document: object) -> None`、`delete_document(document_id: object) -> None`，均async | 不提前拒绝原宽松消息值；具体SDK类型留在适配层 |
| `pipeline/orchestrator.py` | 现构造追加 `search_index: SearchIndex`；新增async `handle_search_index(message_type: object, document_id: object = UNDEFINED, document: object = UNDEFINED) -> None` | undefined与null分开；现handle_rag_reindex保留签名并加删除分支；Search不借reader补字段 |
| `pipeline/search_index.py` | `ElasticsearchSearchIndex(*, enabled: bool, node: str, clock: Clock | None = None)`；async initialize/close及SearchIndex两方法 | 复用固定ES transport，但独立于Vector持有client/可用状态；新index/delete的空ID/URI/错误边界须原wire验证 |
| `app/pipeline.py/factory.py/lifespan.py` | PipelineRuntime持有Search并注入orchestrator；提前注册双consumer；纳入初始化/关闭 | 无import联网；异步初始化实际交错、关闭/取消由证据确定，不从provider列表臆测先后 |

SQL/Mongo schema和HTTP DTO不因上述内部协议扩展而变化。保留v3发布专用存储路径的
PG先提交、无v1锁/pending fence、TypeORM saved快照及reader宽松内容；不得顺便调整
已验收v1–v3错误、恢复、ES重试/期限或模型语义。

## 5. 证据计划与版本完成出口

| 需求 | 原版输入 / 故障计划 | 必须保存的观测 |
| --- | --- | --- |
| R4.1 | 正常/空正文/重复发布；分路阻塞confirm、false、构造throw；PG/Mongo异常 | HTTP原始bytes、PG/Mongo前后、两个独立UUID消息、事件顺序与未完成兄弟任务去向 |
| R4.2 | 999/1000/1001 UTF16单元、代理对切界、空/空白/null/缺失、BSON/异常length/日期 | 原payload与JSON bytes；构造/序列化/HTTP转换阶段分别标记；source/lock/recipe/input/output hash |
| R4.3 | 草稿/发布/归档记录删除；无Mongo匹配、Mongo失败、MQ失败、重复删除 | 源PG/Mongo副作用、无消息与双消息分界、两ES索引残留；Python既有恢复回归单列 |
| R4.4 | 两组拓扑/重连、两队列并发、坏JSON/null/primitive/错误字段、内外ID不同 | broker topology及raw delivery、原日志先行异常、无reader调用、ack/nack(false,false) |
| R4.5 | disabled/health颜色/URL错误/缺索引/旧mapping/create race；覆盖、delete404/500、非字符串message | 原真实SDK method/path/body/retry/异常；真实ES mapping/docs/refresh；includes二次抛出单列 |
| R4.6 | 两client独立失败、pending两发布/消费时关闭和取消；create/upload/PATCH/GET | 原生命周期trace及Python资源释放；非触发入口零消息，Search快照与RAG读库竞态，v1–v3回归 |

正式采证目录为 `scripts/legacy_v4/` 与 `tests/fixtures/contracts/v4/`，已在先行映射
完成后按计划创建。固定源/依赖、编译产物、recipe和每个原观测均绑定hash；Git blob LF
与可能的实际导出CRLF分别留hash并声明转换，不用归一化文本掩盖来源差异。
受控函数trace、真实HTTP、真实broker、真实ES和完整链路分别标清，不能互相冒充。
原SDKgolden由原运行生成，不由Python实现反推，后续先RED再最小移植。

隔离原版与Python的数据库/vhost/ES，不读实际.env，不调用收费模型、不操作参考仓库
运行卷，不重置旧版本证据。上述矩阵的实际执行范围按各专题报告区分；最终出口还
包括独立审查、静态/锁/覆盖门禁、真实旧版回归、正式CLI、源码及平台包、CI与PR验收。

## 6. 不属于本版的行为与源码锚点

源码全树grep只有document service`:306`调用afterPublish、`:339`调用afterUnpublish。
create、upload、普通PATCH、PATCH status=1、PATCH归档status=2以及GET均不新增投递。
不新增Search查询API、Outbox、DLQ、任务表、消息版本、索引权限同步或后台重建。
旧路线图“新增/更新、归档清理、失败可重建”须按固定源收敛，不能当作补功能授权。
D039仍仅对应已授权PDF缺陷修复，不扩展到本版原缺陷。

下列hash针对固定v4 Git原始blob字节，供后续采证绑定；其余源及依赖由专题映射补足。

| 原路径 | Git blob | SHA256 |
| --- | --- | --- |
| `src/document/document.service.ts` | `374d295b736383ca16653e66d6641e7b28bc4e1b` | `3ee3d586987233903e670bb9eb630387cd3f5ab505a35c39ba1ff35d0c6f27f9` |
| `src/mq/document-pipeline.publisher.ts` | `54d95e6eb46de25f2a7792ce1c1fe0cf8a6b6656` | `3e628385b30c40fd68a77d94e16ce5f872896291cf70bd21c98e6247fa000f4b` |
| `src/mq/document-pipeline.consumer.ts` | `760ced4537e0d023e40080a37bf1c996075bc1f3` | `96f821975b7c45022c8f1831a8c744d227c523e823e65213c99157ec1068c9f6` |
| `src/mq/rabbitmq.service.ts` | `d4f8f56a0a7d53fa91fc80aac7afcab04f713b55` | `57731f94702601799b701fe92a1c2917652ddb24529f2e005b6ac2a6bf2d8124` |
| `src/pipeline/pipeline.orchestrator.ts` | `218b1dee484c1229573943c0460974a9b7b9b2aa` | `42dde77380c1f432a6ac0d0ee396862068ebd72f59d5f8486c1af54d0eea2704` |
| `src/pipeline/search-index.service.ts` | `67d27115d2a3c451b47eaaa6f744c4a9c26b54f4` | `d982600569161d2b51eaea07fb0331ecf18b5967bdd4777f95f011fb9225a74c` |

先行映射提交与原固定构建已完成，实现和分模块证据已落盘；Search独审三项传输差异
已按原SDK行为修正并限定复审关闭，正式CLI独审通过。整版回归和最终CI结果详见
[验收记录](acceptance.md)。
