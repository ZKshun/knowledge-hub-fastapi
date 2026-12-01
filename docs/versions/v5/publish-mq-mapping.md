# v5 三路发布、KG消息与读取编排映射

2026-12-01；**先行映射已随905be97提交，Task2已实施并完成范围验证，整版待验收**。Python起点为已验收v4合并后的main `da60d315e888c7ba800b0b0fda9c9bcc1d051889`，活动分支已核为v5，[Issue9](https://github.com/ZKshun/knowledge-hub-fastapi/issues/9)。固定原v5 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`，对照固定原v4 `3199525bd11e7ea78de1c20217bb0b2ebab44420`的最终树，不混用其另一个parent v4。

**这是移植不是重写，不许顺便优化；先映射再代码；不确定先查固定原项目。** 本文承接[总映射](source-mapping.md)和[规格](spec.md)，负责R5.1三路publisher、R5.2三队列六binding/raw consumer/KG分发、R5.3 BUILD_ALL reader，并保护R5.6旧入口无触发边界；抽取及建图失败细节见[图谱映射](graph-mapping.md)。

第1–8节保留先行映射的S（固定应用源码）/D（锁定依赖及既有Python基线）依据与初始采证矩阵；原映射提交时未运行v5。后续正式R证据、实际实现和边界见第9节及[实施报告](publish-mq-implementation.md)。不以局部验证或v4 CI视作v5整版验收。

## 1. 源增量与Python落点

原路径相对固定NestJS `src/`；Python路径相对`src/knowledge_hub/`。行号属于上列v5 SHA。

| 固定源入口 | v5规则/相对v4变化 | Python拟实施职责 |
| --- | --- | --- |
| `mq/document-pipeline.publisher.ts:38–53,114–137` | 原两branch后新增KG；发布/删除各三条消息，各自UUID | 既有`workers/document_pipeline/publisher.py`只追加KG两trigger及第三branch，沿用原snapshot helper |
| `mq/mq.constants.ts:13,18,25–26`、`rabbitmq.service.ts:190–193` | KG topic/durable exchange/queue及两binding，声明在Search之后 | `workers/document_pipeline/topology.py`追加第三RabbitTopology；`integrations/rabbitmq/client.py`现有tuple迭代按序处理，不新增第二channel或通用框架 |
| `mq/document-pipeline.consumer.ts:31–37,63–72` | 第三handler注册；同UTF8/JSON/日志表达式后调KG | `workers/document_pipeline/consumer.py`追加KG callback及小handler协议方法；复用core JSON/JS属性/String，不引入DTO |
| `pipeline/pipeline.orchestrator.ts:112–134` | KG DELETE / BY_IDS / ALL分发，先load后batch | `modules/pipeline/orchestrator.py`追加必需GraphBuilder依赖与handle_kg_build；原RAG/Search入口不改 |
| 同文件`:183–210,214–235` | BY_IDS按输入逐个PG/Mongo；ALL一次PG列表后逐Mongo，统一原mapper | `modules/documents/pipeline_reader.py`实现公开DocumentReader新增list方法，保留raw BSON及原字段；pipeline不访问documents私有store |
| `document/document.service.ts`最终树diff | 仅注释提及KG；发布/删除用例及HTTP无业务diff | 保留v4 Document+raw正文、原删除请求ID与正常store成功后hook；不动v1 journal/recovery |

controller、DTO、PG/Mongo实体及初始化脚本、原chunking/embedding/vector/search服务未变。公开业务HTTP仍七项；没有新KG查询、全量重建或归档路由。Graph/Extraction provider装配由总映射统一，不从provider数组推定真实异步初始化/销毁次序。

## 2. 三路publisher与旧HTTP钩子

| 操作 | 调用顺序及新增消息 | 约束 |
| --- | --- | --- |
| afterPublish(document,content) | RAG reindex→Search snapshot→KG build；新增`kg.graph.exchange`/`kg.graph.build.by_ids`，JSON插入顺序`taskId,type:'BUILD_BY_DOC_IDS',documentIds:[document.id]` | 使用同次PG saved.id；KG只有ID消息，不夹带正文快照、状态或任务版本 |
| afterUnpublish(documentId) | RAG delete→Search delete→KG delete；新增`kg.graph.exchange`/`kg.graph.delete`，`taskId,type:'DELETE_BY_DOC_IDS',documentIds:[documentId]` | 原请求文本ID，包括可命中PG的前导零等形式；不canonicalize或替换为重读实体ID |

三个trigger各自randomUUID，无共同taskId、跨消息事务、持久任务表、Outbox或补发。沿用`after_publish(document: Document, content: object = None) -> None`、`after_unpublish(document_id: DocumentId) -> None`，不改变HTTP响应或返回任务状态。

Promise.all按RAG→Search→KG依次**调用**，然后等待整体；不先等前一路confirm。trigger为async函数，Search快照构造异常表现为rejected Promise，不会阻断数组第三项KG trigger求值；已启动的兄弟也不随首次reject自动取消。Python要把构造留在对应async branch中并启动三路，不能先同步构造Search再调KG、串行await、TaskGroup首错取消兄弟，或return_exceptions=True等全部结束才报告首次错误。具体调度和关闭期未完成任务以原事件屏障补证，不能只凭选了gather就宣布等价。

低层Rabbit.publish仍把普通channel/JSON编码错误变为false；false不是publisher reject，不影响其他branch，也不回滚发布/删除。上层构造等错误可提前结束HTTP等待，但PG提交及其他已入队消息保留。三索引可成败分离；不加跨索引补偿、自动重试或版本栅栏。

v4 Search snapshot字段/UTF16预览/raw BSON→MQ toJSON→HTTP转换三个阶段保持。新KG按消费时数据库正文建图，Search仍按发布时快照，RAG也仍按消费时库读取。发布本身PG→Mongo→publisher及独立catch不变，无二次读库、v1 pending/lock门禁或新的JSON预清洗。

删除仍仅在`await store.soft_delete(id)`正常成功、原锁退出后调用publisher；storage异常/取消及recover_one/recover_pending/CLI扫描不投递。普通投递错误不撤销双库软删，未知commit后请求失败也不因恢复观察到completed而补发。保留已接受v1机制，不用本版改成源Nest的无补偿删除。

create、upload、PATCH标题/正文/status=1/status=2、GET一律无新增三路投递；注释“归档/删除”不构成归档hook。BUILD_ALL只在消息type中受支持，无专属publisher、routing-key常量或HTTP入口；不能由此新增业务API。

## 3. 拓扑、SDK沿用与raw consumer

同一confirm channel按下表顺序逐组exchange→queue→两个bind，**所有拓扑结束后**再按handler注册顺序consume：

| 顺序 | topic/durable exchange | durable queue | routing keys顺序 |
| --- | --- | --- | --- |
| 1 | rag.reindex.exchange | kh.rag.reindex.queue | rag.reindex.by_ids、rag.reindex.delete |
| 2 | search.index.exchange | kh.search.index.queue | search.index.document、search.index.delete |
| 3 | kg.graph.exchange | kh.kg.graph.queue | kg.graph.build.by_ids、kg.graph.delete |

固定RabbitService diff仅新增第三组声明及imports/log文字；amqp-connection-manager5.0.0/amqplib2.0.1的有效版本未换。沿用已映射的json=true、contentType application/json、persistent、confirm/unsent等待、5秒重连、unconfirmed与新排队的区别、不可恢复channel错误、close和初始化总期限；不换robust自动恢复策略、不加prefetch（包括额外QoS调用）、DLQ、业务重试或独立worker进程。Python现有aio-pika/aiormq锁与适配并非原SDK等价证明，新三组必须真实broker验证。

consumer构造注册RAG→Search→KG，早于Rabbit initialize；不同delivery/队列仍可并发。KG callback按原顺序执行：

1. `Buffer.toString('utf8')` replacement decode，再JSON.parse；坏JSON抛错，不加schema验证。
2. 日志模板先读取/转换body.type，再body.taskId，再JSON.stringify(body.documentIds??[])。null根在读type抛错，primitive可得到undefined；bad-toString可在业务调用前抛。即使logger关闭，表达式求值仍执行，不可换成Python惰性`%s`而消除失败。
3. 将原body.type/body.documentIds（缺字段传UNDEFINED，显式null保留null）传handle_kg_build。TS可选string[]只是声明；字符串、混合数组、含length对象等行为依原运行，不由Pydantic预拒绝。不要把日志中的`?? []`误用为handler参数默认空数组。
4. handler resolve后ack；throw后nack(multiple=false,requeue=false)。未知type/空列表正常返回仍ack；不能将“没有建图”当consumer失败，也不能将每个Graph错误统一吞掉。

日志/属性/String规则复用`core.js_values`，JSON/数值/UTF8/代理项规则复用现有core边界；若新样本超出已证范围，先补固定原证据再最小适配，不复制整个JS对象框架。

## 4. KG分发及精确失败阶段

| type/条件 | 原执行 | Python约束与确认结果 |
| --- | --- | --- |
| DELETE_BY_DOC_IDS且ids?.length为JS真 | 按输入逐id顺序await graph.deleteForDocument，再return | 不读PG/Mongo、不chunk/extract/embed；无此层逐id catch。图删/close等异常可停止剩余ID并向consumer nack；不同于Vector普通删除吞错 |
| BUILD_BY_DOC_IDS且length真 | 原loadDocumentsByIds完整加载，再buildBatch | 按ID顺序/重复逐读；不存在/已删PG跳过；**不加Published或isPublic过滤**。任一PG/Mongo加载异常在batch前外抛，不能先建前几篇后才读失败项 |
| BUILD_ALL | 原loadAllPublishedDocuments完整加载，再buildBatch；documentIds被忽略 | **仅**PG deleted=false且status=Published；不查isPublic，无ORDER BY、分页、LIMIT或额外去重。不能因无关documentIds坏shape而在分发层提前拒绝 |
| unsupported、空IDs、加载后空docs | 插值type告警后return | 保留日志String可能抛错；正常忽略则ack。ids?.length仅保护null/undefined，不等于Python`if ids`；空对象/数组的length属性值也按JS真值判断 |
| docs非空 | 先插值type/total日志，再await graph.buildBatch | orchestrator不另加catch/逐文档循环。Graph服务内部逐文档catch通常令batch resolve，但外部GraphBuilder拒绝或日志求值异常仍外抛；不能无条件承诺build一定ack |

DELETE与BUILD_BY_IDS同样需保留“length真但不可迭代”错误阶段；源两个循环位于不同方法，不能无证将其文案/发生点合并。字符串迭代、重复/混合ID和node-postgres原参数准备规则沿已有reader取证，不能先str/int/strip清洗。BUILD_ALL不访问其documentIds.length；原consumer日志对ids做JSON.stringify仍先于分发。

Graph build的“空正文保留旧图、先清后建、抽取错置空继续、写错当前文档中止但batch继续、全局孤儿清理”不由MQ层改写；图谱不是可恢复事务。详细Cypher、Neo4j错误和生命周期由[图谱映射](graph-mapping.md)冻结，不依据旧roadmap新增恢复或幂等保证。

## 5. DocumentReader.list与GraphBuilder共享签名

已与根及Graph专题作者对齐以下拟实施协议，放在`modules/pipeline/models.py`；不泄漏ORM/Mongo/Neo4j SDK类型，不引入万能仓储：

```python
class DocumentReader(Protocol):
    async def get_document(self, document_id: DocumentId) -> PipelineDocument | None: ...

    async def list_published_documents(self) -> list[PipelineDocument]: ...


class GraphBuilder(Protocol):
    async def build_batch(self, docs: Sequence[PipelineDocument]) -> None: ...

    async def delete_for_document(self, document_id: object) -> None: ...
```

orchestrator在既有reader/chunker/embedder/vector_index/search_index之后追加第六个**必需**`graph_builder: GraphBuilder`；新入口`async handle_kg_build(message_type: object, document_ids: object = UNDEFINED) -> None`。Graph具体实现另公开build_for_document(doc)→int供原trace和业务内部使用，orchestrator仅依赖上面两个方法。DocumentPipelineConsumer的小handler协议增加同签名handle_kg_build；保留原RAG/Search入口。

`modules/documents/pipeline_reader.py::PostgresMongoDocumentReader.list_published_documents`的必要边界：

- 一次PG查询实体列表，where严格deleted=false/status=Published；完整取出PG结果后才开始Mongo。不得复用带排序/分页的store.page，也不能反复get_document造成PG重读和并发快照改变。
- 退出PG查询session后，依PG返回顺序逐条Mongo findOne({_id:ObjectId(contentId),deleted:false})；无显式排序不代表任意重排后都可称顺序相等。固定原真实SQL采证需记录结果序列；不承诺数据库自然顺序跨运行稳定。
- Mongo collection派生DATETIME_AUTO，缺记录/null/缺content归空串；Code/Date/其他BSON原值保留至Graph/抽取实际读取阶段，不预先转HTTP JSON、str或强制完整ContentSnapshot。
- 同原toPipelineDoc映射id/title/content/summary/categoryId/authorId/teamId/status/tags/isPublic/三count/publishTime/createdAt/updatedAt；不添加v1文档锁、pending检查、完整正文校验或新的过滤条件。
- 必须完成全部Mongo读取，才返回给orchestrator调用build_batch；读取错误不能部分返回或吞错。BUILD_BY_IDS继续使用原get_document，不因ALL需要Published而强化它。
- app的UnconfiguredDocumentReader也显式提供list方法并保持缺显式reader的错误，测试fake按实际使用能力补齐；不静默扫描injected store、返回空列表或绕过reader边界。app/config/生命周期由根统一，不在本映射提前写fallback代码。

## 6. 既有测试的变化与回归分开

v3/v4 golden/hash保持原字节，v5证据另归档；不是把历史输出改成第三消息或过滤掉KG来掩盖新行为。

| 现有范围 | v5按源改变的断言 | 必须保留的回归 |
| --- | --- | --- |
| publisher/direct/HTTP tests | 成功发布/删除各三消息/三个独立UUID；Search构造失败仍须检查KG；KG字段与原ID | 既有RAG/Search消息子集bytes、raw BSON/UTF16/日期与HTTP saved快照不变；新v5样本全量检查，不只subset |
| v4 test_v4_mq/真实broker | 新生产拓扑为三组/六binding、三callback；增加KG branch与错误确认 | 通用transport历史测试显式注入旧拓扑，继续confirm/reconnect/close/late handler，无额外QoS；不能整体放宽注册/声明顺序 |
| orchestrator与reader | 必需第六依赖；新增list fake/真实PG-Mongo ALL测试与KG三type | 原BY_DOC_IDS/Search traces、rawID/BSON、加载顺序和错误不动；IDs路径草稿/归档仍可加载，ALL只Published |
| app生命周期 | Graph/Extractor构造、第三consumer预注册、Graph独立降级/清理及reader接口补齐 | 缺Embedding key、MQ失败阻断、原两个ES独立状态和部分启动退出保持，不能拿Neo4j disabled隐式跳过原构造 |
| E2E/正式CLI | 三队列消息及Neo4j节点/关系新预期，新资源/新golden | create/upload/PATCH/GET零投递、原S3/双库/两索引行为与v1恢复保留；旧v4测试数字仍属历史，不宣称已覆盖KG |

## 7. 初始分层采证矩阵（历史计划，实际范围见第9节）

| 编号/层 | 固定原合成样例 | 必须保留的观测 |
| --- | --- | --- |
| M01 publisher直接/受控confirm | 三路hold分别释放；一路false/抛错；Search构造错误；重复发布/删除 | 调用/UUID/编码/confirm/首次reject/HTTP等待结束事件；Search失败时KG仍开始、兄弟不取消；构造与MQ编码阶段分开 |
| M02 raw consumer/编排 | 缺字段/null/primitive、坏UTF8/JSON、bad-toString、length伪对象/字符串/重复混合IDs；BUILD_ALL带坏ids | 三注册顺序、日志前抛/入参UNDEFINED区别、KG三分支、读库/graph调用trace；未知/空正常返回和直接warn转换错误分开 |
| M03 reader真实双库 | 不存在/已删/草稿/Published/Archived/isPublic false；缺Mongo/null/Code/扩展日期；第二Mongo失败 | BY_IDS仅nondeleted，ALL仅Published+nondeleted/noorder；一次PG列表后顺序Mongo，全部完成后batch；异常前零Graph，不预JSON化 |
| M04 真实broker/代理 | 三组声明、六binding、重连setup、晚注册、不同队列并发/多个delivery；BUILD_ALL通过既有绑定投递 | 真实management拓扑、wire properties/JSONbytes、ack/nack flags、confirm/close等待、无prefetch/DLQ；不可把mock声明trace当broker验证 |
| M05 Graph错误确认 | load失败；batch成功/Graph直接拒绝；单文档抽取/写错；直接DELETE第N个失败 | 归属Graph内部catch还是consumer nack，余下ID/文档是否继续、部分图留存；普通删图错误不能照抄Vector吞错 |
| M06 HTTP/三管线端到端 | saved与requestID区别、发布/重复、空正文/构造错误、删除、PATCH/GET/create/upload、暂停KG后改库 | 原HTTP/PG/Mongo、三路bytes/副作用、Search快照与KG当前库分歧、失败成败分离；不新增状态/版本拦截 |
| M07 生命周期/回归 | MQ/Neo4j/两个ES各自失效、部分启动、close pending、缺reader/新增fake接口 | 原provider实际时序及资源归属；只在隔离服务/本地合成模型下观察，不把静态列表当运行保证 |

证据目录拟为`tests/fixtures/contracts/v5/{mq,orchestrator,publish,reader}/`及分层采集器`scripts/legacy_v5/`，该先行计划时尚无运行证据，现有记录见第9节。manifest应绑定固定Git blob、实际export/compiled、原lock/SDK文件、捕获recipe及raw输出hash；UUID/生成时刻仅在比较副本按显式规则归一化，不改golden。

真实broker新建v5专属vhost；双库新schema/库；Graph验证需独立Neo4j实例/数据库，因为源有全局孤儿清理，不能仅按自己documentId删除就假定共享图安全。禁止真实.env、个人PDF/运行卷、收费远程模型。不得用Python生成expected冒充原观测，或由v4已通过倒推出v5三路行为通过。

## 8. 固定源码指纹与冻结边界

SHA256针对Git blob原LF字节，不是未来可能CRLF导出；正式构建另记export/compiled指纹。

| 原文件 | Git blob | SHA256 |
| --- | --- | --- |
| src/mq/document-pipeline.publisher.ts | 469dda30ca20c212f711479b18a1409155353481 | b43bd194bfa6aa51460093fc8122004c4dcbd532c3233cc6a378b82ea57cce9c |
| src/mq/document-pipeline.consumer.ts | 83969c67d38e74bc3a5c9667d474a982cf0fb441 | 2d276c9966abd32fc4a5cac045d5400d0c2709af0dd0f31a4b81a6bc39d79d16 |
| src/mq/rabbitmq.service.ts | f807c3b5a23beb6ba27f6e08b1dbcc7cafd1ef29 | b1072e09b2d7d2dfe4c92492b7e801524f845686be0a86ad9c1ee4667c094a5f |
| src/mq/mq.constants.ts | e7eccaaad374185de449e50d593d77c0777fcd4b | 69f42a38d745289523af0fe49fb58db20a47903a9ea9ecd0ec281b0c866099fb |
| src/mq/messages/pipeline.messages.ts | bec245f39f83eef5f3c37b1f818a54610e1f3bfc | ef176e8d003c7d6cb59a29f052083ca5a48f5bef055d593c9c4288c11210d51a |
| src/pipeline/pipeline.orchestrator.ts | 31364acb2453cf3d94ffef6acbca2707f416a95c | 38f367c6f8566490b07fc39c585528db6a98bc7738b1301e269393d412a48137 |
| pnpm-lock.yaml | 2ff1cecececddd473b2bf8c71a459ff719a02267 | 35f774c455a5ac96a34d58b773ade096b6ad2133ea04ce8faf82edb766d1b959 |

先行阶段只冻结正式映射与待采证出口；接口经根确认及独立映射审查后随905be97提交，再获Task2实施授权。以下补充不改先行映射的历史身份。


## 9. Task2原采证与实施补充

固定原锁构建46源/121编译，Node22.23.2/pnpm12.5.1，原Git LF hash与实际export/compiled分开保存。五份原record分别是publisher65+4并发、consumer96+12声明、orchestrator68、真实broker12KG确认+6binding+4并发、真实双库3场景/10seed行。所有manifest绑定raw输出与构建清单、recipe和guard；[证据说明](../../../tests/fixtures/contracts/v5/mq/README.md)明确SDK补充盘点与真实/记录DI边界。

生产最小增量为publisher/topology/consumer/orchestrator/pipeline_reader五文件；Rabbit通用client无需改动。共享GraphBuilder和DocumentReader协议由根实现。三消息及三个UUID、Search失败不取消KG/RAG、raw consumer日志求值、DELETE不读库且顺序失败传播、ALL一次无order PG列表后逐Mongo，均有对应原trace/真实边界验证。原v3/v4golden未改，历史回归先明确断言KG增量再比较旧RAG/Search字节，不把新branch静默过滤掉。

M01/M02/M03与M04的三拓扑/确认/并发部分已在Task2覆盖；M04通用重连/确认/关闭/无prefetch沿用并实跑旧transport原契约。M05仅验证Graph端口拒绝的consumer传播，真实Graph内部catch/Bolt由Graph scope负责；M06完整HTTP/三管线和M07实际装配/生命周期由根统一，不能从本scope结果推定。全部实际命令、数字与尚待边界见[实施报告](publish-mq-implementation.md)。
