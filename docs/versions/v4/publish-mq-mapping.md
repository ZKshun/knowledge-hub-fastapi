# v4 发布、删除钩子与双管线 MQ 映射

日期：2026-12-01；阶段：**先行映射已冻结，后续 Task2 原运行与实现见文末补证及[实施记录](publication-implementation.md)**。原版固定SHA为`3199525bd11e7ea78de1c20217bb0b2ebab44420`，对照原v3 `96707be645ed649dbf306b2c8585016dbb4f7ebc`的最终文件树；Python起点为v3合并后的main `27015aee8abe612167c65cebffcf260f486ad078`，活动分支已核对为v4，[Issue7](https://github.com/ZKshun/knowledge-hub-fastapi/issues/7)。

**这是移植不是重写，不许顺便优化；先映射再代码；不确定先查固定原项目。** 本文承接[总映射](source-mapping.md)、[规格](spec.md)及[契约](../../contracts/v4.md)，负责R4.1双发布、R4.2快照、R4.3删除、R4.4双队列与R4.6不触发边界；R4.5 Search ES及R4.6完整生命周期见[Search映射](search-mapping.md)。

以下第1–9节保留先行映射时的状态：当时全部v4行为为**S（固定应用源码）/D（锁定依赖源码）级静态推导，R（原版运行观测）仍待采集**，尚未导出/安装/启动v4或写实现；各处“未运行”是该阶段事实。文末补证单列后续结果；v3已验收结果不代替v4证据。运行观测若推翻推导，须先更新映射再实现。

| 需求 | 源入口及目标模块 | 兼容边界 | 验证出口（待运行） |
| --- | --- | --- | --- |
| R4.1 | document service→publisher；documents/service.py、workers/document_pipeline/publisher.py | saved metadata/raw正文、不重读库；两路UUID/confirm、首次异常不取消兄弟 | P1/P5原HTTP、消息bytes、事件屏障及存储留存 |
| R4.2 | publisher buildSearchIndexData；同一worker内snapshot职责 | 精确15字段、UTF16/JS真值、BSON与JSON阶段、严格日期调用 | P3/P4原snapshot及真实MQ/HTTP观测 |
| R4.3 | document remove→afterUnpublish；正常删除用例后钩子 | 原请求id；消息失败不撤销删除；v1恢复scanner不重发 | P1原双库/MQ及P9 Python既有恢复保护 |
| R4.4 | Rabbit拓扑/consumer/orchestrator；integration、worker与pipeline各自职责 | 同channel两队列四binding、宽松JSON、顺序删除与原ack/nack | P6/P7真实broker/回调trace |
| R4.6（不触发） | create/upload/PATCH/GET及旧资源链 | 无额外投递、无新HTTP/Outbox/DLQ；旧恢复与旧RAG规则保留 | P2/P8/P9及Search专题生命周期采证 |

## 1. 固定源入口与变化

下列行号全部属于固定v4 Git对象；依赖仅静态读取已存在的固定v3安装副本（v4 package/lock未改），不能算v4已构建或执行。

| 入口 | 固定源证据 | 静态推导的v4变化/保持项 |
| --- | --- | --- |
| publish HTTP用例 | `src/document/document.service.ts:277–315` | PG查未删→status仅0/1→save→Mongo lean→取得`content ?? null`；改为`afterPublish(saved, content)`；publisher异常单独catch，最后返回saved+`content ?? ''`。PG/Mongo错误仍不在该catch内 |
| remove HTTP用例 | 同文件`:323–347` | 未删PG存在检查→PG deleted/save→Mongo updateOne→新增`afterUnpublish(id)`，只catch该投递异常；返回仍原请求id与deleted=true。Mongo filter仅_id，不检查matchedCount |
| 不触发路径 | 同文件固定v3→v4 diff；controller/DTO无diff | create、upload、PATCH标题/正文/status=1/status=2、GET均未增加publisher调用。注释“归档/删除后”不能扩大为PATCH归档投递 |
| publisher | `src/mq/document-pipeline.publisher.ts:31–43,47–132` | publish和unpublish都用Promise.all启动RAG→Search两路；两UUID独立，无共同taskId、原子提交、Outbox或失败重投 |
| consumer | `src/mq/document-pipeline.consumer.ts:22–31,35–57` | 构造时RAG→Search注册；同样UTF8 replacement→JSON.parse→直接字段访问。泛型只是TS声明，未加schema |
| 拓扑 | `src/mq/mq.constants.ts:9–21`；`rabbitmq.service.ts:167–184` | 原RAG exchange/queue保留，新加RAG delete binding；新增Search exchange/queue及index/delete两binding。共两个exchange/queue、四binding，同一个confirm channel |
| MQ传输/ack | `rabbitmq.service.ts:79–86,140–164,189–201`及固定两端diff | json=true、persistent/contentType、内存等待/confirm、初始化/重连和close逻辑不变；handler resolve ack，throw nack(false,false)；未加prefetch/DLQ |

特别保留ID来源差异：发布两消息使用PG的`saved.id`；删除两消息用remove的**原请求id参数**，不替换为查得实体canonical id。若路径`00101`能命中PG的101，删除消息仍可能是`00101`；其ES副作用需原版采证，不能提前strip/int/canonicalize来“修正”。当前Python`delete_document`也保留传入id，钩子应使用该参数。

## 2. 消息、顺序与Promise.all

| 操作 | exchange / routing key | JSON插入顺序（除UUID外不归一化） |
| --- | --- | --- |
| publish RAG | `rag.reindex.exchange` / `rag.reindex.by_ids` | taskId, type=`BY_DOC_IDS`, documentIds=[saved.id] |
| publish Search | `search.index.exchange` / `search.index.document` | taskId, type=`INDEX`, documentId=saved.id, document=snapshot |
| remove RAG | `rag.reindex.exchange` / `rag.reindex.delete` | taskId, type=`DELETE_BY_DOC_IDS`, documentIds=[request id] |
| remove Search | `search.index.exchange` / `search.index.delete` | taskId, type=`DELETE`, documentId=request id；无document属性 |

静态推导：数组元素按RAG→Search求值；JS async函数在首个await前即执行，因此RAG publish可已进入channel wrapper，Search才构造快照。两路都启动后才等待Promise.all；不是先等RAG成功再发Search。低层`rabbit.publish`把确认/序列化普通异常变为false，false不会使Promise.all reject；publisher不据此回滚或补发。快照构造异常发生在调用Search rabbit.publish之前，可reject Search branch，使整体提前reject；已开始的RAG Promise继续，不被自动取消。成功HTTP也不能解释为两索引都成功。

Python实施约束与候选策略：两路分别是async branch，按源顺序创建/调度，再以默认异常传播的gather或等价“首次异常向上传播但兄弟继续”的小适配等待。**不能**串行await、TaskGroup首错取消兄弟、`gather(return_exceptions=True)`等齐所有分支再返回、在启动RAG前同步构造Search快照，或为每一false抛业务错误。Python协程是惰性启动，与JS求值时序不同；具体任务引用、调用阶段和取消/关闭清理必须以事件屏障采证后落实。本稿未证明仅替换成某个asyncio API就已等价。

## 3. Search snapshot：原值→预览→MQ JSON→HTTP响应

固定`publisher.ts:106–132`字段顺序为：

`id, title, summary, content, categoryId, tags, status, isPublic, viewCount, likeCount, commentCount, authorId, publishTime, createdAt, updatedAt`。

- summary/categoryId/tags/authorId使用`?? null`，保留false、0、空串；不能用`or None`。id/title/status/isPublic/三count直接取属性：direct probe若属性缺失，值是undefined，最终JSON对象会省略该key；不能把所有直接字段统一填null。
- 无teamId/coverImage/favouriteCount/wordCount/contentId/deleted/remark等字段，不使用整个Document的asdict作为snapshot。
- 正文规则只有`if(content)`→若`content.length > 1000`则`substring(0,1000)`，否则保留原值→`contentPreview ?? null`。无trim/Markdown去除/summary生成。
- 字符串长度与substring均按UTF16 code units。ASCII1000恰好不切；999ASCII+emoji会把长度1001切成999ASCII+孤立high surrogate。之后JSON.stringify以`\udxxx`表达孤立代理项；不能用Python切1000字符或UTF8字节、replace去除代理项。
- 原始false/0/-0/NaN/空字符串走false分支后输出null；空白字符串保留。JS空数组/空对象为true，Python不能以`if not content`将它们变null。小数组/对象可继续作为content JSON值；length>1000但无可调用substring的数组/普通对象可在snapshot阶段抛错。`length`属性值还涉及JS `>`转换，不能直接`len(value)`模拟。
- 三日期各自`value?.toISOString() ?? null`，只保护null/undefined。非null的0/false/string没有该方法，Invalid Date的toISOString可抛错；不得复用v3 orchestrator的宽容`_iso_date`把错误吞成null。正常PG值是Date，任意坏metadata仅直接probe可达的样例必须与真实HTTP路径分列。

**BSON阶段尤其不能前移**：service先拿lean原始BSON；publisher先做truthiness/length/substring，channel wrapper的json=true随后才JSON.stringify（固定manager5.0.0 `dist/cjs/ChannelWrapper.js:157–170,419–422`），HTTP在publisher之后单独JSON输出。当前Python v3 `store.py:86–125`已经把raw正文保留在`PublishedDocumentDetail.content`；`schemas.py:336–339`才调用`publication_content()`构造HTTP响应。因此可以给publisher传`detail.document, detail.content`，不必重读Mongo或提前转换HTTP response。

待原版运行确认的具体高风险例子（以下仍仅依赖源码推导）：

| BSON/值 | 静态依据与需要区分的阶段 |
| --- | --- |
| BSON Code | 固定bson7.3.1 `src/code.ts:22–43`是对象，toJSON才变code/scope对象；Python Code继承str。先转HTTP JSON或按str处理会改变truthiness/截断。空Code也不能按空str变null |
| BSON Binary | 固定`src/binary.ts:234–241`的length是**方法**而不是数字属性，toJSON才输出base64。不能按Python bytes长度截1000，也不能先base64后按1000截。由此“所有消息正文最多1000字符”不是源保证 |
| BSON Date/DatetimeMS/ObjectId/Decimal等 | 原对象先通过preview，后在MQ序列化才toJSON；例如extended Date可能最终为null，但此前是truthy对象。复用v3 BSON到JSON规则需要在新MQ边界补证，不能改全局core codec或旧HTTP行为来猜测 |
| 数组length1000/1001、`{length:1001}`、0/false/空数组/空对象 | 分清“preview成功”“snapshot抛错”“MQ序列化返回false”“HTTP响应仍成功/失败”。消息收不到不等于publisher未被调用；RAG兄弟可能已投递 |

类型建议让publisher raw content接收`object`；snapshot成功后再按原JSON.stringify/toJSON规则缩窄为JsonValue，随后复用现有`core.json_values.encode_json`保留数字/代理项/字段顺序。若新增BSON适配，职责限定在publisher投向MQ的序列化边界：snapshot已按raw值构造成功后，才按源toJSON规则转换，并置于与原rabbit.publish一致的失败捕获范围。不得提前HTTP转换或扩大core JSON codec的旧输入规则；具体可复用helper由原fixture RED确认后落实。

## 4. Consumer、分发与确认边界

`consumer.ts:35–57`两入口仅字段读取；继续复用core UNDEFINED和Node JSON规则。null根值在读取type时抛；primitive根值与缺属性产生undefined，不能先严格Pydantic验证。Search调用`handleSearchIndex(body.type, body.documentId, body.document)`，undefined和null要保留。原有RAG日志还会读取taskId并JSON.stringify(documentIds??[])；纯解析字段访问和日志中的可能异常不能无证合并成新的schema拒绝。

| 分发 | 固定`pipeline.orchestrator.ts` | 静态推导 |
| --- | --- | --- |
| RAG DELETE | `:46–52` | 先判断type严格相等且ids?.length真，再顺序await vector.deleteByDocId；不读PG/Mongo、不chunk/embed。无单文档catch包此循环，但现有vector删除本身吞普通ES错；不能简单写成所有异常必ack |
| RAG BY_DOC_IDS | `:54–69` | 旧加载全列表→逐文档catch规则不变；未知/空IDs忽略。读取失败nack，逐文档失败已catch后ack |
| Search DELETE | `:77–84` | 只传外层documentId给Search删除，不查当前文档。Search删除服务内吞普通SDK错后resolve，故这些错ack；error.message非字符串可能在includes检查二次抛出，不能泛称所有错误均ack，见[Search错误映射](search-mapping.md) |
| Search INDEX | `:87–95` | 仅`if(!document)`则忽略；空对象/数组为true，可继续。实际写入采用内层snapshot id（search-index.service.ts:58–77），外层documentId不纠正它；写入异常未包内部catch，向外nack(false,false) |
| 未知Search type | `:98` | 忽略后ack，无额外数据库/ES操作 |

Search使用投递时snapshot，RAG继续读消费时PG/Mongo，允许两者反映不同版本。INDEX/DELETE可能跨队列、并行delivery及乱序；无版本栅栏、状态检查或反过期判断。旧INDEX晚于DELETE到达可重建已删文档的全文记录，不能擅自补查DB阻止。

## 5. 最小目标接口与职责落点（拟实施）

| 当前v3入口 | v4拟实施接口/最小扩展 | 保持的边界 |
| --- | --- | --- |
| documents/models.py::DocumentPipelinePublisher.after_publish(id) | `after_publish(document: Document, content: object = None) -> None`；新增`after_unpublish(document_id: DocumentId) -> None` | publish传现有saved metadata/raw body；remove传原请求id；不建第二套实体/事件总线 |
| service.py::publish_document | 改传`detail.document, detail.content` | PG/Mongo不变且不加v1 lock/pending；MQ仍独立catch；不重读PG、Mongo或转换HTTP输出 |
| service.py::delete_document及router.delete | delete用例注入publisher；`await store.soft_delete(id)`正常返回后调用after_unpublish，catch普通投递异常后返回原result | 不在store/repositories/recovery内挂消息，不吞存储错误；不让新增网络等待占用v1文档锁 |
| workers/document_pipeline/publisher.py | 同处四payload及snapshot helper，独立UUID、两async branch | 不新增持久任务/补偿/重试；BSON转换阶段按原采证落实 |
| integrations/rabbitmq/models.py::RabbitTopology及client._setup | 一种有限结构：`RabbitTopology(exchange, queue, routing_keys: tuple[str, ...])`，client接有序tuple[两组拓扑]；逐组exchange→queue→各binding，然后再统一bindConsumers | 按RAG组→Search组、by_ids→delete、index→delete顺序；保留单channel、handlers动态追加迭代和原重连setup。无需通用路由框架/自动prefetch |
| workers/document_pipeline/consumer.py | 扩小handler协议加入`handle_search_index(message_type: object, document_id: object = UNDEFINED, document: object = UNDEFINED)`；分别RAG/Search callbacks | 原有raw bytes入口和ack/nack归属不变；构造时两handler注册早于initialize |
| modules/pipeline/models.py/orchestrator.py | 新小SearchIndex协议：`index_document(document: object)`、`delete_document(document_id: object)`；orchestrator增加该依赖和Search入口，RAG入口前置删除分支 | object仅用于源未验证JSON边界，按源行为缩窄；不要跨模块访问私有store或为Search添reader |
| app/pipeline.py与lifespan | 新Search实例/consumer装配、init/close登记 | Search和Vector独立client/降级状态；具体生命周期先后待原版采证，不由provider数组猜并发先后 |

RabbitTopology是内部类型，可按职责统一修改调用方，不为保持旧测试的单routing_key字段引入多余生产兼容层。v3单拓扑传输基线可在测试里显式构造一组单binding输入，v4生产另断言两组四binding；这区分“通用传输规则未变”和“应用拓扑真的扩展”。

## 6. 已验收v1删除恢复：只接正常用例钩子

当前Python `service.py:125–127`→`store.py:65–66`→`writes.py:171–172`调用MutationWriter；`writes.py:101–129`在文档锁内检查pending、读取、prepare journal、执行Mongo/PG及completed，异常可recover_one但随后重新抛。`recovery.py:103–158`没有MQ依赖。

建议唯一钩子是`await store.soft_delete(id)`**正常返回之后**，此时原锁已退出，再await两路删除投递。保持已验收v1正常/失败/恢复机制，不改成原Nest的无补偿删除实现。本版新增钩子不应触发于prepare/completed写入、finally、recover_one/recover_all/CLI扫描，或存储异常后恢复恰好看到completed的情形。普通MQ失败只能日志，不能改journal为pending、撤销软删、恢复正文或重试删除；重复DELETE原404也不投递。

边界要明确：若进程在双库成功后、钩子前退出，源没有Outbox保证；既有恢复扫描也不能据此新增补发。对Python取消/未知COMMIT和恢复完成但请求抛错等情况，先保留v1已验收结果，再以限定测试证明钩子只在正常成功路径，不能宣称与无恢复Nest的所有故障持久状态完全相等。这是保留既定v1增强的兼容边界，不是新原版运行观测。

## 7. 受影响v3测试：源增量与回归分开

原v3 golden/hash均保持原样，不把v3源码版本改成v4后重采覆盖。以下是静态阅读所得的预期调整，尚未执行：

| 当前文件/断言 | v4源变化对应调整 | 必须继续保护的旧行为 |
| --- | --- | --- |
| `tests/unit/pipeline/test_pipeline_messages.py`单注册、after_publish(id)、仅一消息 | 新v4证据验证两注册/四种payload，publish传document+body、两UUID；旧原RAG消息子集字段/bytes仍应一致 | JSON解析/编码原bytes、undefined/null、UUID格式、false不抛；v3 fixture原hash不可改 |
| `tests/integration/pipeline/test_publish_http.py`RecordingPublisher单id；`test_existing_crud_does_not_deliver_pipeline_messages`把DELETE也列零投递 | fake签名随协议更新并记录metadata/body；旧“CRUD零消息”分开：create/PATCH/GET仍零，正常DELETE预期unpublish一次，失败404/存储错误零 | 原HTTP响应/错误、PG→Mongo/无pending锁、并发保存快照和BSON响应保持；只有新增副作用变化 |
| `tests/unit/documents/test_delete_document.py`与`tests/integration/documents/test_mutation_semantics.py`直接delete_document未注入publisher | 注入明确fake，正常成功一次unpublish；fake抛错返回仍原结果，重复/缺失/失败不投递 | journal、锁、补偿、双库删除与原响应完全保留；不通过生产默认no-op掩盖缺依赖 |
| `tests/unit/pipeline/test_mq_client.py`/`tests/integration/pipeline/test_mq_transport.py`使用单组TOPOLOGY | 基础传输可继续显式单组synthetic拓扑；新增真实双组声明/重连/两consumer用例 | 既有5秒重连、confirm、unconfirmed/unsent区分、channel-only失败、close、晚注册、ack/nack无prefetch不变 |
| `tests/unit/pipeline/test_pipeline_lifecycle.py`单consumer与vector/embed关闭trace | 增Search构造/注册/init/close独立trace，注入publisher fake实现两个方法 | 注入publisher不关闭同进程consumer；缺key/部分启动清理/MQ阻断与ES降级不变，独立失败状态新增验证 |
| `tests/unit/pipeline/test_orchestrator.py`原未知type集合若含DELETE_BY_DOC_IDS | 新type按源删除分支采证；原BY_DOC_IDS trace继续回放；另增Search handler trace | 原先全ID加载/逐文档catch、UTF16 chunking/Embedding与kh_chunk mapping不变；RAG delete不能调用reader/embed |
| `tests/e2e/test_v3_pipeline_e2e.py:90–116`probe只绑定by_ids，delete期待零消息且块保留 | 新v4 E2E捕获两路publish及两路delete，分别核对kh_document/kh_chunk；delete等待消费者完成后两索引清理 | create/PATCH/空内容/Embedding失败的RAG留存规则仍旧；Search可成功而Embedding失败，不改成双索引同成同败 |

v3 E2E的5消息/4模型调用、正式CLI删除后块保留等属于历史版本结果，不能改写成当时已验证v4。v4需要独立fixture/端到端归档与新的预期计数，尤其不要只把probe多绑一个routing key就继续沿用v3的message=None及hits。

## 8. 需要原采证的最小矩阵（全部未运行）

| 组 | 纯合成输入/屏障 | 必须归档的源观测 |
| --- | --- | --- |
| P1 HTTP与hooks | Draft/Published重复发布、Archived拒绝、PG/Mongo错误、无正文、删除草稿/发布/归档、Mongo无匹配、重复DELETE | 原HTTPbytes/PG/Mongo前后；publisher参数来源；成功两消息、错误零/部分消息；删除请求非canonical id的payload与ES结果 |
| P2 不触发路径 | create(status=1)、upload草稿、PATCH正文/标题/status=1/status=2、GET | 双queue raw消息计数为0，已有索引不随PATCH/归档刷新；不以注释代替实际调用 |
| P3 正常snapshot | 全部15字段、nullable/false/0/空串、日期；999/1000/1001UTF16、跨界emoji、组合字符、空白 | payload key顺序与raw UTF8bytes、截断孤立代理项；正常日期ISO，遗漏字段确实无额外值 |
| P4 BSON与坏形状 | 原v3 BSON17+Code/extended日期，短长Binary、数组1000/1001、length=字符串/对象、false/0/空容器 | preview→snapshot异常→MQ JSON.stringify→HTTP输出的独立trace；两路是否进入publish及false/reject，不能只比最终响应 |
| P5 并行/部分失败 | 两路各hold confirm；一false一pending；Search构造throw时RAGpending/已成功；两路reject顺序 | 首次调用/UUID/入队/确认/HTTP结束事件，另一branch仍存续；close与调用者取消单列，不能凭JS Promise语法宣称所有调度已验证 |
| P6 双拓扑 | 新vhost、重连、晚注册、第二组声明失败 | 两topic durable、两durable queue、四binding、声明/消费注册顺序；无额外QoS/DLQ；基础旧传输fixture再回放 |
| P7 consumer宽松值 | UTF8坏字节、非法JSON/null/primitive/缺字段；RAG DELETE字符串/数组/length伪对象；Search INDEX缺失/null/false/0/空串/空对象/数组；内外id不同 | 原回调入参、迭代错误边界、reader零调用、delete顺序、ack或nack(false,false)；Search index失败与delete吞错分开 |
| P8 快照/当前数据竞态 | 暂停消费后PATCH/DELETE；重复INDEX；INDEX/DELETE乱序；一索引失败另一成功 | Search按旧snapshot，RAG按当前DB；可能重新生成删除记录、无版本校验/补偿；按事件屏障避免拿随机时间作golden |
| P9 Python既有恢复边界 | 原版无对应journal；Python另做store成功/异常/取消、recover_one/recover_all | 仅限定保护v1机制及正常hook次数，不写成原版字节golden；扫描零publish、消息失败不改存储/日志状态 |

原采证应归档至tests/fixtures/contracts/v4/，采集器位于scripts/legacy_v4/，绑定固定源/lock/compiled/依赖及捕获harness/raw输入输出hash；v3原archive不可改。仅使用隔离库/vhost/ES文档ID、合成模型，不用真实.env/运行卷或远程收费API。目前这些v4运行步骤均未执行。

## 9. 固定源码锚点与冻结边界

以下hash针对固定Git blob的LF原字节；后续导出如发生换行转换，应另记实际导出bytes与compiled hash，不以重建文本冒充源bytes。

| 固定v4路径 | Git blob | SHA256 |
| --- | --- | --- |
| src/document/document.service.ts | 374d295b736383ca16653e66d6641e7b28bc4e1b | 3ee3d586987233903e670bb9eb630387cd3f5ab505a35c39ba1ff35d0c6f27f9 |
| src/mq/document-pipeline.publisher.ts | 54d95e6eb46de25f2a7792ce1c1fe0cf8a6b6656 | 3e628385b30c40fd68a77d94e16ce5f872896291cf70bd21c98e6247fa000f4b |
| src/mq/document-pipeline.consumer.ts | 760ced4537e0d023e40080a37bf1c996075bc1f3 | 96f821975b7c45022c8f1831a8c744d227c523e823e65213c99157ec1068c9f6 |
| src/mq/messages/pipeline.messages.ts | 7a317aab65915baee4ad15f47db3071360621961 | 606dbb8b26ac9fd6a935d4deae05b9f4c421390b7ca07f00780b9d5e5915e3c1 |
| src/mq/mq.constants.ts | a02b71428d4cf757cc322eaa087057214cb05126 | d0d2a701148705b1fbc644374cd734cc64427fc5464b9374cdb64f29358c0a2b |
| src/mq/rabbitmq.service.ts | d4f8f56a0a7d53fa91fc80aac7afcab04f713b55 | 57731f94702601799b701fe92a1c2917652ddb24529f2e005b6ac2a6bf2d8124 |

已直接核对固定publisher134行、consumer59行、消息类型19行、constants21行、service publish/remove及Rabbit新增拓扑/确认段、orchestrator两分发分支；当前Python raw正文/HTTP转换、正常删除/恢复路径、MQ拓扑及相关v3测试已只读核对。本文件冻结先行规则、目标职责与采证出口；所有R级证据仍待正式采集，不构成v4运行通过或验收结论。
# Task2 原运行补证（2026-12-01，先于发布/删除入口实现）

固定v4已由根独立构建，manifest绑定46源/112编译文件。新证据位于
`tests/fixtures/contracts/v4/publish/`，原v3记录不变：

- `direct.json`：47组原publisher值边界与4组Promise.all事件屏障。运行固定v4
  dist Publisher/RabbitMqService及锁定ChannelWrapper编码器，confirm channel是受控边界，
  不冒充真实broker。确认Code/Binary先保留对象预览后toJSON；UTF16截界保留孤立代理项；
  Search构造失败先拒绝整体，已进入等待的RAG在释放confirm后仍完成。
- `http.json`：原HTTP3105、真实PG/Mongo专用v4库和独立exclusive probequeue取得
  55次操作/88份消息bytes。probe只按本轮ID观察交换机副本，不消费应用业务队列。
  41种raw正文均HTTP200，4种length/substring错误只有RAG消息；重复删除404、status9
  发布400、两个Mongo cast故障500且不投递；Mongo缺失正常继续。删除raw前导0请求ID
  保留在两消息中；PATCH与GET没有消息。后续Python回放结果见实施记录。
- 两个manifest分别绑定原记录、recipe、构建清单及使用的输入重建helper。原数据不经修饰；
  直接采证001有记录字段name被error.name覆盖，未冻结，用修正recipe重采002；HTTP首轮
  因两个合成坏content_id重复触发唯一约束中止，未作golden，改为各自唯一坏ID重采002。

新publisher回放首次运行52项中51failed/1passed（1.04秒）：尚无Document+raw正文签名、
Search消息或unpublish，属于预期RED。实现将限定worker局部`publisher_snapshot.py`，
先原值preview，再在MQ编码失败捕获边界复用既有BSON转换；不改全局core codec或旧HTTP。

## Task2 补证：raw BSON length 的关系比较

原 `document-pipeline.publisher.ts` 的 `content.length > 1000` 先执行 JavaScript
ToPrimitive/Number，不能直接用 Python 的字符串继承关系。先独立运行固定原 publisher 的
`publish_length_capture.cjs`，冻结18组到 `length.json`/`length-manifest.json`：Code("1001")
作为对象得到 NaN；Binary、数字形 ObjectId、Decimal128、Date、Long、Timestamp 的数值
及数组转换可能超过1000；数组内 Date 使用字符串而不是直接 Date 的毫秒 valueOf；
自有非函数 `toString` 的对象会抛 `Cannot convert object to primitive value`。

这18组加进原47值/4并发回放后，实际11 failed/60 passed；随后仅在worker局部helper
补数字比较所需转换，保持预览先于toJSON，71 passed。固定原记录和原v3 golden均未修改。
