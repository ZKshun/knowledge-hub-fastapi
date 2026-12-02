# v6 文档状态、发布与CRUD副作用映射

2026-12-01正式实现前映射，**当时仅S（固定源/当前Python静态规则）与D（已接受决策）推导，v6全部R采证待运行**。此后采证和验证见[文档实施记录](document-implementation.md)与[验收记录](acceptance.md)。这是移植不是重写，不顺便优化；先映射再代码；不确定先查固定原版。

固定原v6=`95917a30f695cb8df97e1f7f0060aeba033b50ab`，对照固定原v5=`bb867d5e75d1c62d0d25243dd2f636492663b0fa`最终树。Python从已验收v5合并main `97f4d5807c079c1028277f40914a3c4738c011ca`创建v6，[Issue11](https://github.com/ZKshun/knowledge-hub-fastapi/issues/11)。本文负责旧文档入口的状态/三路投递与新归档、保存草稿、发布审核交界；审核持久化/查询/三审核动作细则见[review专题](review-persistence-mapping.md)，传输见[HTTP/DTO专题](http-dto-mapping.md)，总范围见[总映射](source-mapping.md)。

映射提交时未导出、安装、构建、启动或运行原v6/Python新行为，未创建生产模块/测试占位、迁移或服务；不以v5通过倒推v6通过。后续实际结果单独记录，保留本表的先行依据。

## 1. 当前Python与已接受规则

已读[决策记录](../../refactor/decisions.md)，不把源非原子行为当作删除既有journal的理由：

- D011/D040：已验收v1 CRUD操作日志/pending/补偿/恢复保留；新发布不套入改变源顺序的跨库mutation。D038仅移植，D039只授权PDF缺陷修复。
- D019/D020：独立lock_engine文档锁、prepared独立持久提交、操作行FOR UPDATE作为结束屏障、metadata+completed同一SQL提交；未知提交不能猜回滚。
- D021/D023/D024：creationFence空标记、CAS version+operationId、rollback新屏障、快照Base64保留NUL/null。恢复不重投管线消息。
- D025：原071/073有明确接受的可靠性差异；不从这些案例推导所有新失败位置都可任意移动。
- D041是固定v4正常删除成功后hook的版本事实，不能覆盖v6明确改成删除前发消息；v6正式映射可按固定新树澄清该版本增量，但不能顺便取消D011。

当前触点：

| Python入口 | 当前实际行为 | v6接入警戒 |
| --- | --- | --- |
| documents/service.py:create_document:30 | 构造Document→store.create，无MQ | v6状态/审批校验须先于ID/正文存储；仅免审1在保存成功后调用publisher |
| service.py:update_document:59 | store.mutate纯transform，允许原0/1/2变化；无MQ | 新状态前置检查、仅1→0、新post-save索引同步；不能沿旧“任何状态可PATCH” |
| service.py:publish_document:147 + store.py:publish:86 | PG读取0/1→TypeORM save适配→原始Mongo→service捕获publisher普通错误；无文档锁/pending/journal | v6增加外层查询/审批分支和Archived；不调用store.get或mutate替代 |
| service.py:delete_document:125 | soft_delete正常返回后无条件after_unpublish(raw请求ID) | v6只原1投递，必须前移到正常删除写入之前；recover仍不重投 |
| store.py:get:71 | 文档锁→pending门禁→metadata→完整ContentSnapshot | 不能用于新审核/归档/直接发布预检；会带入原不存在的Mongo及失败阶段 |
| writes.py:MutationWriter.run:101 | 锁/pending→metadata→完整Mongo→build→prepare→Mongo CAS→PG+completed commit | 单纯在transform加v6状态检查会晚于Mongo，错误优先级可能错；新hook需窄接点 |
| store.py:_save_publication:129 | 独立reload整entity、差分保存、SQL时间/并发旧快照回写适配 | 可提取为明确PG metadata-save适配复用，不绕过或简化原TypeORM语义 |
| recovery.py:RecoveryService:76 | 重新取锁/结束屏障→completed核对或补偿；无publisher | 保持无新消息、无审核任务恢复、无review补偿 |

## 2. 逐操作原顺序→候选Python入口

以下原行号均属固定v6 `src/document/document.service.ts`；review部分属`document-review.service.ts`。以下接口职责作为先行映射候选；根已统一三个metadata端口名称，其他最小writer接点按第7节R矩阵验证，不在此提前写代码。

### 2.1 create / upload

源create:66–136：requestedStatus=`dto.status ?? 0`→拒绝非0/1→若1且requireApproval拒绝→生成ID/wordCount/summary→Mongo.create→构造PG entity→save PG→仅status1 await safePublish(saved, dto.content)→返回saved+**原dto.content**。PG及其后续调用位于外层catch内，失败会delete刚建Mongo；普通publisher错误已在safePublish内部吞掉。

候选：继续create_document+store.create/WriteCoordinator.create原v1恢复框架，仅在入口加审批策略/状态校验，成功返回后按本次requestedStatus1调用publisher（不是store.create全局事件）。需核对原catch中极端二次日志转换抛错与已接受creation恢复边界，不默认扩大补偿范围。正文是原DTO值，不应为投递额外Mongo重读；当前plan_creation.detail保留raw输入而Mongo存Node UTF8替换，可复用这个区分。先校验后ids.next_id，否则拒绝状态也分配ID会改变原trace。

upload:505–515明确传Draft，继续ingestion.service→create_document，但即使默认需审也不自动submit，不发MQ；对象已上传后文档创建失败保留原对象的v2边界继续。

### 2.2 publish外层 / direct publish

源publish:318–348：log→SELECT nondeleted→404→canPublishFrom严格0/1/2/3→原3独立400→读审批开关→需审且原0/1则review.submitForReview(id)→其返回后读取Mongo→返回saved+content；其余进入directPublish(id)。因此需审Archived仍直发。

directPublish:355–379：**重新SELECT** nondeleted→404→允许0/1/2/3→status1/publishTime new Date→TypeORM save→loadContent→safePublish→成功日志/正文响应。外层3拒绝，但两次查询间从2变化成3，内层仍可能允许；不能把内部允许集合缩成外层已验证集合。approve并不调用directPublish，源注释不能改变调用图。

候选：service.publish_document做外层控制；独立direct_publish_document与Review应用端口。存储提供无Mongo/nojournal的metadata读取/保存与原始正文读取三窄能力，保留实际两次SELECT与save内部reload。当前store.publish把0/1校验、PG写与Mongo读捆在一起，不能只放宽枚举后就当完成；应先正式映射如何复用其已有save/raw-content实现。结果继续PublishedDocumentDetail+publication_content响应转换，不能先HTTP JSON化正文再给publisher。

### 2.3 archive / save-draft

源:383–419：SELECT nondeleted→404→仅原1（分别不同400字符串）→status2或0→save PG→safeUnpublish(**请求id**)→成功日志→返回saved元数据。没有Mongo读取/修改，也不改publishTime，不触review行。

候选：documents局部archive_document/save_document_as_draft，用独立PG metadata保存能力；不能用store.mutate（其会读完整Mongo、建立CRUD日志/锁），不能调用get_document生成详情响应。按D040同类新状态元数据动作不发明跨库恢复/审核补偿。Publisher错误只记录，PG状态不撤回。

### 2.4 PATCH

源:219–310：SELECT nondeleted→404→记oldStatus→若3且title/content字段**定义过**则400；若非3且非0/1/2则400→检查dto.status，异值只准1→0（原状态严格值，null也是定义过）→有content定义则newContent赋值/contentChanged=true，先计算summary/length，再Mongo update非deleted，matched0报400，更新wordCount；仅summary定义则Mongo update summary、不检查matched→逐字段改entity→save PG→`finalContent = newContent ?? await loadContent(doc.contentId)`→syncPipeline→返回saved+finalContent。

sync:542–561：old1/new非1先safeUnpublish(saved.id)并return；否则new1且contentChanged且免审才safePublish(saved, finalContent)。只改metadata/summary零INDEX；需审改已发布正文仍1并保留旧索引；1→0即便未改正文也先读取Mongo，读取失败阻止随后DELETE。

候选：保留原update_document/WriteCoordinator.mutate的已接受CRUD恢复；新状态前置检查需要在同一metadata读取之后、第一次Mongo读取之前的窄阶段执行，不能只塞进当前transform（当前transform在完整Mongo读取之后）。provided_fields必须保留缺失/null差别及contentChanged，不以内容值相等代替“字段定义过”。PG正常commit之后先取得实际finalContent，再由service执行本次同步；不把hook放journal.mark_completed/recovery里。

关键接入待正式采证：目前writer即使metadata-only也预读Mongo并返回预读正文，源是PG save之后读正文。这一已有框架差异现在直接决定v6下架消息是否投递；不能用当前pre-read成功代替源post-save读。候选窄调整是metadata-only mutation保留prepare/SQL+completed提交，但无需Mongo写/恢复快照的分支在commit后读raw正文；content/summary写仍保留必要CAS/快照。是否采用该接口形状，应先由原故障/并发probe确认，并保持所有原v1补偿/锁测试。不是为优化少查一次数据库而改框架。

### 2.5 DELETE

源:427–447：SELECT nondeleted→404→仅doc.status严格1时 **先await safeUnpublish(原请求id)**→doc.deleted=true→save PG→Mongo update({_id}, deleted:true)（无deleted:false匹配条件）→返回{原请求id,deleted:true}。原0/2/3/raw未知状态零消息；不删除review。Published的PG/Mongo后续失败之前已可能出现三条DELETE；MQfalse/普通异常不阻止删库。

候选：保留soft_delete/MutationWriter的journal/CAS/补偿，只把本次正常请求的清理callback移到确定metadata存在/状态之后、任何Mongo/PG删除写入之前。当前service.after_unpublish后置调用必须撤下，防双发。不能先store.get判断状态，不能直接裸PG/Mongo删除来绕过已接受v1。较小的候选是soft_delete支持显式本次before-delete回调，在现有文档锁/pending→metadata读取后、Mongo恢复快照读取/prepare之前调用；回调关闭包捕获**原请求id**，不能误用锁规范化后的doc.id。不是给所有writer/recovery添加通用事件系统。

这个窄点保留既有pending门禁（原源无该门禁的差异已属v1机制），但不增加一次公开get/重复PG预检或在写失败后补投。是否持原文档锁等待MQ、以及source旧entity并发save回写与既有v1锁的差异，须在正式映射把两种已接受边界分别列明；不默默宣称所有竞争行为和原版相同。

## 3. review服务与文档流程的交界

审核按既有架构放`modules/reviews/{models,store,service,storage_models,router,schemas}.py`，使用独立ReviewServices DI，根统一装配；PG新表/索引由Alembic实现。documents保留metadata端口与state/CRUD流程，publish借最小submit端口组合ReviewService，ReviewService不反向依赖DocumentService，避免循环。不是integrations/rabbitmq业务。

| 操作 | 原有持久化/消息顺序 | 必要接口/失败状态 |
| --- | --- | --- |
| submit:56–90 | read doc→仅0/1→find pending→分配reviewID→save review(null,beforeStatus)→save doc3→仅原1 DELETE请求id | metadata read/save与review read/save分别await/commit，不能整事务；doc save失败可能留待审行；不受免审开关禁止 |
| approve:94–118 | find pending review→写result1/reviewer/comment/reviewedAt→save review→read nondeleted doc→save doc1/new publishTime→raw Mongo→INDEX saved | review已处理而doc404/保存/Mongo失败均保留review结果；无doc3要求，不复用会先检查doc的directPublish |
| reject:122–146 | comment?.trim非空先于review查询→find pending→save result2/trim意见→find doc→save doc0 | review已驳回而doc404可残留；beforeStatus非恢复目标，无DELETE/INDEX，无Mongo |

根统一metadata端口：`get_metadata(document_id: DocumentId) -> Document | None`、`save_metadata(current: Document, target: Document) -> Document`、`load_publication_content(content_id: str) -> JsonValue`。审核用例与ReviewStore逐步组合这些端口；查询/保存语义与raw状态边界详见第6节。新metadata/Review动作不继承v1 CRUD lock/pending/journal，不合并多个save成事务。现有store.publish私有_save_publication与Mongo适配按职责窄复用，不跨模块调用私有方法。

## 4. ID、正文与异常分层

三路publisher/consumer算法及依赖沿固定v5原树，不新增第四队列或重建API。每个正常触发按既有Promise.all顺序启动RAG/Search/KG，各自独立UUID；首错误不取消已启动兄弟，服务safe只决定本次调用的容错，不能把MQ确认误称索引完成。

| 触发 | exchange / routing key / type |
| --- | --- |
| INDEX分支 | rag.reindex.exchange / rag.reindex.by_ids / BY_DOC_IDS；search.index.exchange / search.index.document / INDEX；kg.graph.exchange / kg.graph.build.by_ids / BUILD_BY_DOC_IDS |
| DELETE分支 | rag.reindex.exchange / rag.reindex.delete / DELETE_BY_DOC_IDS；search.index.exchange / search.index.delete / DELETE；kg.graph.exchange / kg.graph.delete / DELETE_BY_DOC_IDS |

三queue仍kh.rag.reindex.queue、kh.search.index.queue、kh.kg.graph.queue，六binding、durable/confirm/5秒重连/ACK与NACK不重入队/无prefetch保持[v5先行映射及已采证边界](../v5/publish-mq-mapping.md)。只改变对应文档入口何时调用publisher；没有Outbox、自动重投、幂等任务表、DLQ或“待审核消息”新schema。

审批开关源`document-review.service.ts:46–49`读取DOCUMENT_REQUIRE_APPROVAL，缺省字符串true，**仅精确字符串false免审**；False/空串/0/前后空格不能用一般bool规则改义。显式Python注入bool与环境字符串的适配由根配置映射统一，不能用.env.example未写此key推断默认免审。publish与PATCH分支按实际调用时读取策略，不在构造时擅自缓存动态fake ConfigService行为。

- 清理ID：archive/save-draft/remove/submit的safeUnpublish传原请求文本；PATCH sync传saved.doc.id；create/direct/approve INDEX传saved Document。`000101`、`+101`、合法PG radix与溢出路径均需原证据；继续D022 Text绑定后PG CAST，不用Python int先解析。
- create/正文PATCH INDEX使用本次原DTO正文；direct/approve/无正文PATCH从Mongo读取rawBSON。后者不能走ContentSnapshot全字段校验或先调用publication_content；只在HTTP序列化阶段转换BSON。缺/null归空串，false/0/Code/Date保留，String/UTF16预览仍由既有publisher决定。
- 源业务BadRequest不同字符串保持分支和顺序；不能把新3状态错误全部变成现InvalidDocumentChange的500。DTO IsEnum/whitelist先于service状态判断；新PendingReview反向枚举字符串是否通过DTO后被service拒绝须原HTTP验证。
- safePublish/Unpublish只捕获publisher普通错误；PG/Mongo读取在catch外，不能包整操作成成功。False不撤销状态，不替代等待confirm；没有业务超时/重投/版本栅栏。source复杂error String日志转换与框架500要另采，不概括所有抛值都吞。
- Python取消按既有BaseException传播/资源清理另测，不伪装为原Node客户端断连取消行为。正文、快照与凭据不输出普通日志；新reviewComment若记录到SQL是业务字段，仍不作为调试正文打印。

## 5. 原顺序与已接受v1恢复的接合表

| 新故障点 | 原静态结果 | 保留的Python恢复约束 / 正式必须采证 |
| --- | --- | --- |
| create PG失败 | 删除刚创建Mongo | v1creationFence代替物理删除继续接受，不撤掉prepared/结束屏障；零MQ |
| PATCH Mongo写后PG失败 | 原Mongo可能已改 | v1补偿正文/版本+新rollback fence继续接受；失败零新sync消息 |
| DELETE Mongo失败 | Published已投DELETE、原PG可已deleted | v1恢复保留原PG/正文与操作日志语义；**消息不能补偿/撤回**，恢复扫描不补发；新消息存在与旧071/073可靠性差异单列 |
| DELETE MQ挂起/错误 | 挂起时还未软删；普通错误后继续软删 | 本次early callback，不让recovery调用；取消前写入0或已提交状态按明确阶段核对 |
| PATCH PG成功后Mongo读失败 | 状态已提交、无DELETE/INDEX | 现metadata-only pre-read不等价，需窄分支设计/原probe；不能把失败后状态回滚归为D025已授权 |
| new archive/save-draft Mongo坏记录 | 根本不读Mongo，PG改状态+DELETE可成功 | 不用store.get/mutate；不因旧CRUD全字段要求新增500 |
| submit/approve/reject中途PG/Mongo失败 | 留下已提交review/doc子步骤 | 不加入新journal/review补偿；无自动恢复、唯一pending约束或跨save事务 |

采用“原CRUD可靠性框架保留 + 新独立metadata/review流程 + 两个窄正常请求接点”作为最小实施落点；没有删journal或扩大授权修原缺陷的依据。DELETE early callback与PATCH metadata-only post-read按下节具体职责保留既有恢复边界，原竞争与v1锁差异分别验证，不宣称完全相同。当前没有需向用户发问的无法解释源码事实；技术接点按下节固定候选和原证据验证，不放宽既有恢复保证。

## 6. 最小共享接口与metadata-only mutation落点

三个metadata端口名称已与根及review专题对齐；均放documents业务存储边界，不向service暴露SQLAlchemy/Mongo SDK类型，也不建立通用事务/事件总线。

| 端口/入口候选 | 最小语义 |
| --- | --- |
| `get_metadata(document_id: DocumentId) -> Document | None` | 一次PG nondeleted查询，原BIGINT绑定，无Mongo/CRUD锁/pending。新metadata路径保留row.status原int；业务检查在Enum转换之前。既有CRUD getter的异常行为不得为此全局默改 |
| `save_metadata(current: Document, target: Document) -> Document` | 窄复用现store._save_publication的TypeORM整entity reload/diff/commit/返回时间行为，不简化为UPDATE status，不加deleted谓词/锁以消除原旧快照回写。只提交本次PG save，不合并review的另一次save |
| `load_publication_content(content_id: str) -> JsonValue` | 对原collection派生DATETIME_AUTO，查询_id/deleted:false，返回content??空串。JsonValue为当前既有静态端口类型，实际可达BSON原值仍保留到既有codec边界；不由类型提示提前JSON化/拒绝Code、Date等 |
| `mutate(..., metadata_check=..., provided_fields=...)` | 候选增量参数为`metadata_check: Callable[[Document], None]`、`provided_fields: frozenset[str]`，service据请求实际字段提供。同一现有CRUD锁/pending门禁后，本次metadata读取后、首次Mongo前执行纯状态/字段检查；不额外store.get，检查不读取正文、不投MQ。新状态9错误须按本次raw视图先判400；正常校验通过仍走现有journal |
| `soft_delete(..., before_delete=...)` | 候选`before_delete: Callable[[Document], Awaitable[None]]`只由正常delete用例显式提供。同一现有CRUD锁/pending门禁后、本次metadata读取后，Mongo快照/prepare/删除写之前await一次callback；callback仅原1 safeUnpublish且闭包保留请求文本ID。失败/取消按原捕获层，恢复绝不调用 |
| `create_document/update_document/publish_document/archive_document/save_document_as_draft` | service拥有审批策略、review用例及publisher依赖；router只映射DTO/响应。上传继续显式Draft，不能用缺省silent no-op publisher保住旧测试 |

### 6.1 metadata-only分支保留哪些journal规则

这不是新增metadata-only写入机制。当前`writes.py:plan_update:45–70`只有定义content或summary且可更新正文时才产生Mongo changes；title/category/team/author/tags/remark/isPublic/updateBy/status及空PATCH原本就不写Mongo、不改公开version/operationId。`storage_models.py:plan_mutation:315–353`在changes为空时生成`before=None`，`ContentMutations.apply:132–135`直接返回；它们仍有操作日志与PG业务事务。

最小新落点以请求**provided_fields**在读取正文前区分，不能等到当前transform之后才发现：

1. 继续取得既有文档锁、检查pending、读取同一本次PG metadata；先执行metadata_check，保留状态/字段错误在Mongo之前的原顺序。
2. 没有content/summary字段的metadata-only路径不需要Mongo旧正文来生成恢复快照。按原已有`before=None/expected_version=None`语义生成update操作、独立prepare，业务session继续锁日志行并检查prepared。
3. 仍在同一业务事务保存metadata+mark_completed并commit。只是不执行原本就没有的Mongo CAS；不得跳过prepare/日志行锁/同事务completed，也不能把PG-only CRUD直接移到新无journal metadata端口。
4. commit成功后才load_publication_content，得到此次source要求的finalContent；读取失败让请求失败，已completed的metadata不回滚、无sync消息。之后才运行service的DELETE/INDEX条件；publisher错误不改journal状态。
5. 恢复仍先核对旧事务结束与metadata关联。`before=None`时`compensate_mutation:32–34`无Mongo补偿；completed保留已提交状态。私有applied_version只在非空before恢复分支使用，未预读正文时如何记录须在实施证据说明，不为填一个未使用字段额外提前读Mongo或伪造正文版本。恢复不执行post-read/sync/publisher。

有content字段：保留原全文ContentSnapshot、CAS/version+1及失败补偿；即便新正文等于旧值仍视为changed。只有summary字段：也不当metadata-only，因源确实先Mongo update summary；继续已有快照/CAS和version不增规则。Mongo已删/缺记录时summary分支的既有无匹配容忍与原查询selector分别采证，不加新的matchedCount错误。如此限制分支调整，不全局改ContentRepository/CRUD codec或删除恢复逻辑。

metadata-only最终正文来自PG后raw读取，不能用writer原预读内容或为了类型提示补空串掩盖。mutation内部结果不假充实际正文；service在提交后组合真实finalContent与saved metadata。当前DocumentDetail/DocumentResponse的content:str不能先拒绝原rawBSON，应由根统一loose结果视图与HTTP codec（可窄复用既有PublishedDocumentDetail/PublishedDocumentResponse机制），publisher仍接raw值；具体HTTP异常正文样例须原R补证，正常字符串响应字段保持。无正文写的空PATCH也save entity，是否真正SQL UPDATE由TypeORM save diff决定，不强制刷新updatedAt。

### 6.2 两类明确边界

- 新archive/save-draft/submit/approve/reject是metadata/review流程，使用上述PG小端口；不因CRUD保留journal而强加正文读取、pending或跨save事务。
- 既有create/PATCH/DELETE保留D011/D019–D025框架。新DELETE callback虽位于文档锁内，consumer reader仍是原无锁reader，因此消息可先看到未删行；不阻止原异步乱序。源无文档锁与现有v1并发保障的差异如实列明，不能消除该锁或声称全部竞争调度相同。新DELETE的未知raw status仍允许删除但零消息，须在该新路径保留原int，不由全局Enum转换制造500。

若R探针否定某个候选接点，先更新本映射和具体反例，再最小调整；不添加review journal、Outbox、自动恢复或撤回已发送消息。


## 7. 必要原探针矩阵（先行映射时未运行，后续结果见实施记录）

每条记录绑定固定源码Git LF/export/compiled/原锁/SDK/recipe；分别记录HTTP body/status、每次PG查询/commit、Mongo调用、publisher入参及三路raw bytes、日志/完成时间。先原观测，再Python RED，不从v5成功推导v6。

| 分组 | 最小输入/交错 | 必须记录的边界 |
| --- | --- | --- |
| F01 create | 审核true/false/未配/False/空串；status省略/null/0/1/2/3/反向枚举名；空content与坏status并存 | DTO→状态错误顺序、拒绝时ID不分配、Mongo/PG/MQ调用0；免审1三路vs草稿0路 |
| F02 create failures | Mongo.create失败、PG.save失败/commit回包丢失、publisher false/reject/hold；原UTF16 lone surrogate正文 | source补偿范围、保存后confirm等待；HTTP与MQ raw dto/Mongo替换差异；v1Fence另列 |
| F03 publish | 状态0/1/2/3/9×开关；不存在/deleted/坏BIGINT；无Mongo/正文null/false/0/Code/扩展Date | 外层错误及内层查询次数、Archived需审直发、rawBSON、PG先提交后Mongo失败无MQ |
| F04 double-read races | outer读完门闩后，改变/删除doc再放行direct或submit；save reload门闩间PATCH/DELETE | 内层允许3与外层拒3的区别，TypeORM整entity旧快照回写，不合并查询 |
| F05 archive/draft | 4状态/9/缺失/已删；Mongo不可用或缺完整字段；request id=000101；PG.save错、MQfalse/reject/hold | 无Mongo调用、元数据响应无content、publishTime不变、请求ID清理、状态提交后消息错误不回滚 |
| F06 PATCH state precedence | 原3+content/title省略/null/空；原3仅summary等；原9空PATCH；status同值/异值/null；多坏字段 | state错误先于Mongo与非法正文，Pending metadata允许，Archived正文允许；只1→0 |
| F07 PATCH sync | 原1正文同值/空值/改值×开关；metadata-only/summary-only；1→0带/不带正文；0/2正文 | content定义即changed，即便同值version+1；需审1改正文保留索引；保存与read之后才同步 |
| F08 PATCH failures | content/summary Mongo update失败或matched0、PG.save失败、PG成功后loadContent失败；两次Mongo边界分别注入 | 原实际剩余PG/Mongo、零后续消息；v1补偿允许差异单列，不能将post-read失败前移并掩盖提交 |
| F09 DELETE normal/fault | 0/1/2/3/9/缺失/已删，raw路由ID；MQhold/reject、PG.save失败、Mongo失败 | 原1消息**先**于所有软删，其他零；请求ID原样；失败前已消息保留，不重投 |
| F10 DELETE recovery | Python原v1prepared/commit回包未知/compensation_pending/取消、晚CAS、恢复两次 | 仅Python已接受恢复，不伪装原v6相同能力；每次恢复新增MQ0，public字段/rollbackFence与日志一致 |
| F11 review bridge | submit原0/1；pending重复；save review成功后doc失败；approve/reject处理review后doc404/失败；Mongo读错 | 按已提交子步骤留存、无新事务/补偿；reject trim先于查review，approve无doc3校验 |
| F12 hooks/property | publisher首错误+其余两兄弟held、普通false、bad快照；metadata变更与MQ等待中并发 | 沿v5 Promise.all兄弟不取消；新调用时点变化，不新增幂等；无真实收费模型 |
| F13 no-trigger/regression | upload Draft、GET/list/history/current/count、draft create、metadata-only PATCH；恢复扫描 | 不因新增Review/政策全局触发；旧三队列/SDK/索引算法完全复用 |
| F14 full route | 合成上传草稿→submit/reject→再submit/approve→已发布改正文/再审→archive/save-draft/delete；免审create1/PATCH重建 | PG document/review、Mongo、三路消息、两ES、Neo4j逐步记录，晚到消息乱序仍保留 |

## 8. 受影响v5测试怎样划版本边界

v6不是只加9条HTTP。旧v5 E2E的create(status1)零消息、PATCH归档/草稿任意转换和20消息预期已经被原v6改变；仅把审批开关设false仍不能保住整条旧路径（免审create1现在会投三路，PATCH到2现在拒绝）。不能改旧golden或只过滤第三路/新消息，也不能加生产v5模式。

候选做法：旧v3–v5原记录永久留存，纯publisher/consumer/transport/chunk/embedding/Graph测试继续独立回放其未变算法；文档入口按v6原新证据建立明确版本变化断言。HTTP存储回放中无关DTO/JSON/BIGINT/正文/恢复用例继续保护，已改变的输入行为另与v6记录比较，不能一概把失败叫回归或直接skip。新增审核表不用旧CRUD单一pending唯一约束，review原只普通SELECT检查。

本映射之后必须先固定原v6构建/输出、保存真实证据，再写RED与最小实现。当前不改测试、不建空模块、不写migration或代码。


## 9. 状态与精确业务错误矩阵（S，待R）

DTO/全局body解析错误先于下表。4状态为0Draft/1Published/2Archived/3PendingReview，raw未知PG状态单独测试；不把源码注释当更强状态机。

| 操作 | 允许/投递 | 拒绝及优先级 |
| --- | --- | --- |
| create | 缺/null→0；0不发；免审1三条INDEX | 非0/1先400「创建文档仅允许草稿或已发布状态」；需审1再400「开启审核时请先创建草稿，再提交发布/审核」；两者均先于分配ID/Mongo |
| publish需审 | 0/1→submit后3，原1三DELETE；2直接→1三INDEX | doc404先；raw其他400「当前文档状态不允许发布」；3另400「文档审核中，请等待审核结果」 |
| publish免审 | 0/1/2→1三INDEX | 与上相同外层拒绝3/raw未知；内部direct两次查询间仍允许3 |
| archive | 仅1→2，PG后3DELETE | doc404先，其余400「只有已发布文档可以归档」 |
| save-draft | 仅1→0，PG后3DELETE | doc404先，其余400「只有已发布文档可以保存为草稿」 |
| PATCH | 原0/1/2编辑；原3仅metadata；异状态仅1→0 | doc404先；原3定义title/content先400「审核中的文档不可编辑」；raw其他400「当前文档状态不允许编辑」；非法状态转换再400「请使用 publish / archive / save-draft / 审核接口变更文档状态」 |
| DELETE | 任意nondeleted；原1写前3DELETE，其他零 | 不存在/已删404；不增加状态合法性门禁 |
| submit | 0/1→3，原1三DELETE；与开关无关 | 先doc404，再状态400「只有草稿或已发布状态的文档才能提交审核」，后pending400「该文档已有待审核任务」 |
| approve/reject | 见review专题；approve1三INDEX，reject0零MQ | review404/已处理、comment校验顺序按review专题，不能统一改成DocumentNotFound |

原Business BadRequest为字符串message，DTO错误可为数组；POST新submit/approve/reject未显式HttpCode，Nest默认201须原HTTP确认。archive/save-draft是PUT200，publish保持PUT200，不能因“审批是更新”统一改POST200。新返回metadata的路由不额外附content/review状态label。

## 10. 固定来源、审查出口

以下hash均针对Git原LF blob；以后实际export/compiled/lock/runtime另留manifest，不用当前工作区文件或旧v5产物冒充v6。

| 原文件 | SHA256 |
| --- | --- |
| src/document/document.service.ts | 94b65b0a19509e39fe532e4ebb2b335ba9fc79429e0cac7c305424e4cc5bb07c |
| src/document/document-status.ts | 70bf20dd6dbcf966ae84c0f21fbcb4a20157e3e4ffde6924806416c5fa0f7aac |
| src/document/document-review.service.ts | a5be36d0b939a7cc1d1f44a5ba1210910662d0671a533f68291c39fe9c58496c |
| src/document/document.controller.ts | b57f4e97887337671519b62226ddd946c5492e1d871513a3dfa04024dc8ad51e |
| src/document/dto/create-document.dto.ts | 47e64781565fbc7ed49b3a0458bad35d657f6e4a17a452488273fc26366f1673 |
| src/document/dto/update-document.dto.ts | 73c7e68bd93d4e08631a3b72fdae1977f83ee9b39126faf5457d9a9b4192380a |
| src/document/entities/document.entity.ts | 8af6e99c124fee1c3642af19690bdd6702f89aeeffaad949197b5362991ae66c |

独立mapping审核重点：①publish两次读取与Archived需审直发；②metadata-only retain prepare/SQL+completed而post-read失败不回滚；③DELETE early callback只一次/raw请求ID/不在恢复；④新metadata无Mongo/noCRUD门禁、raw未知状态先判分支；⑤三审核save分别提交、旧v1恢复保证和原review不补偿分开；⑥旧v5golden不改、接口变化不靠silent no-op/全局测试开关掩盖。映射提交时尚未运行第7节探针；后续证据见文档实施与验收记录，不以本文静态签名宣称实现或验收。
