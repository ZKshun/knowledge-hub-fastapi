# v6 审核记录、持久化与失败顺序映射

2026-12-01映射提交时为 **mapping-only，全部R待采证**。此后实际采证、实现和审查见[审核实施记录](review-implementation.md)与[验收记录](acceptance.md)。Python v6从已验收合并的main
`97f4d5807c079c1028277f40914a3c4738c011ca`创建，关联
[Issue11](https://github.com/ZKshun/knowledge-hub-fastapi/issues/11)。本文保留实现前正式映射；
当时尚未导出、构建或运行原v6，没有v6生产/测试/采集实现。

**这是移植不是重写，不顺便优化；先映射再代码，不确定先查固定原版。**
先读[规格](spec.md)、[文档状态与入口流程](document-flow-mapping.md)、
[HTTP与DTO](http-dto-mapping.md)及[契约](../../contracts/v6.md)。本专题负责review行与查询、提交/决定的持久化顺序；
create/PATCH/publish/archive/save-draft/DELETE的完整状态与三管线边界由文档流程专题负责。

固定v5=`bb867d5e75d1c62d0d25243dd2f636492663b0fa`；固定v6=
`95917a30f695cb8df97e1f7f0060aeba033b50ab`。原仓库
`D:/lxs-projects/knowledge-hub-project/knowledge-hub/knowledge-hub-backend`，每条Git读取均明确
使用该路径的safe.directory和-C，没有checkout。应用引用行号均为v6 Git blob。

证据级别：**S**=固定应用/SQL源码；**D**=固定依赖源码；**R**=实际原运行。本文初始依据只有S/D，
R在正式映射审核提交后采集，结果见上述实施与验收记录。下方SQL是按S/D整理的查询形状，**不是实际抓取的SQL**；
别名/引号/参数序号/RETURNING及错误时点仍须原运行绑定。

## 1. v5→v6数据库与实体增量

新增`DocumentReviewService`、`DocumentReviewEntity`、review DTO及`kh_document_review`。
原`kh_document`结构没有变化，status仍smallint，只扩应用值3；Mongo schema没有新增字段。
AppModule新增ORM entity注册，仍`synchronize:false`；原只追加init.sql，没有自动给已有卷执行DDL。

| SQL字段 | 原实体字段/类型 | 默认、读取与写入 |
| --- | --- | --- |
| id | id / bigint PK（entity18） | 应用nextSnowflakeId提供；无sequence/identity；读出string |
| document_id | documentId / bigint NOT NULL（21–26） | submit传入原ID；读出string；无FK |
| reviewer_id | reviewerId / nullable bigint（28–34） | submit不赋值→SQL默认NULL；决定时`?? null`；读出null或string |
| reviewer_name | reviewerName / nullable varchar（36–37） | submit为NULL；决定时`?? '审核员'`，空串保留 |
| review_result | reviewResult / nullable smallint（39–41） | NULL待审、1通过、2驳回；无CHECK/enum约束 |
| review_comment | reviewComment / nullable varchar（43–44） | submit为NULL；approve原值或NULL；reject JS trim后非空字符串 |
| before_status | beforeStatus / smallint NOT NULL（46–48） | submit记录当前0或1；没有默认；reject不使用它恢复状态 |
| reviewed_at | reviewedAt / nullable timestamp（50–51） | submit NULL；决定时应用new Date |
| created_at | createdAt / timestamp（53–54） | SQL NOT NULL DEFAULT NOW()、CreateDateColumn；无updated_at |

DDL来源`init-scripts/postgresql/init.sql:30–44`。两个索引均**非unique**：
`idx_kh_document_review_document_id(document_id)`；
`idx_kh_document_review_pending(review_result) WHERE review_result IS NULL`。
没有外键、删除标记、结果约束或“每文档一条pending”唯一索引。entity14“同时最多一条待审”
是意图注释，实际只有service的一次普通查询检查，不能移植成新数据库约束。

bigintTransformer源`src/common/transformers/bigint.transformer.ts`明确`to:v=>v`、
`from:v==null?v:String(v)`。因此reviewerId写入不能先Python int()归一；非规范字符串的PG
接受/拒绝及回读结果应保留。reviewerName/comment是varchar不设长度，不能新增最大长度校验。

## 2. 查询目录：过滤、顺序、分页和返回

以下R代表`kh_document_review`、D代表`kh_document`。没有查询join文档、用户、团队或权限表。

| 方法/源行 | 查询形状（S；findOne的take1由D确认） | 结果与边界 |
| --- | --- | --- |
| `findDocumentOrThrow` 210–217 | `SELECT D WHERE id=:id AND deleted=false LIMIT 1` | 无排序；无status条件；无记录404 `Document ${id} not found` |
| submit内部pending检查63–65 | `SELECT R WHERE document_id=:id AND review_result IS NULL LIMIT 1` | **无排序**；命中则400 `该文档已有待审核任务` |
| `findPendingReviewOrThrow` 197–207 | `SELECT R WHERE id=:reviewId LIMIT 1` | SQL不筛review_result；不存在404 `Review ${reviewId} not found`；读取后`!= null`则400 `该审核任务已处理`，包括原始0/9等值 |
| `getPendingCount` 175–178 | `SELECT COUNT(...) FROM R WHERE review_result IS NULL` | 返回number；包括已软删/不存在文档的记录；不分页、不检查文档 |
| `getCurrentReview` 182–186 | `SELECT R WHERE document_id=:id AND review_result IS NULL ORDER BY created_at DESC LIMIT 1` | 无文档检查；没有则null；重复pending取createdAt最新，没有ID次序补充 |
| `getReviewHistory` 190–194 | `SELECT R WHERE document_id=:id ORDER BY created_at DESC` | 全部结果，含unknown result；无分页/limit；不存在文档也可返回记录，否则[] |
| `listTasks` 150–172 | 结果过滤→`ORDER BY r.created_at DESC`→offset/take→`getManyAndCount` | `{items,total,page,pageSize}`；下面单列条件与实际SDK顺序 |

listTasks过滤：`status === 'pending' || !status`→`IS NULL`；`approved`→`=1`；`rejected`→`=2`；
其余真值不加WHERE。DTO只IsString，没有IsIn，因此HTTP未知非空字符串不能被新增枚举拒绝。
服务用`page ?? 1`、`pageSize ?? 20`，offset=`(page-1)*pageSize`；DTO Number转换、整数、Min1，
pageSize Max100。null/省略/query数组等具体ValidationPipe结果仍待R，不能仅从TS类型推断。
所有排序仅created_at DESC；日期相同没有稳定ID次序保证。没有查询缓存或应用锁。

### 已确认D边界：getManyAndCount不是恒定的两条查询

v6锁与v5锁字节一致，因此只读已存在的v5固定TypeORM0.3.27安装文件；没有导出/运行v6。
`SelectQueryBuilder.js:837–921`先执行entities查询（850），再`lazyCount`（852），只有返回
undefined才执行独立COUNT（860）。对本审核查询（无join，take=pageSize，skip=offset）：

| items结果 | total来源（D，待R确认） |
| --- | --- |
| items.length == pageSize | 再查COUNT |
| offset>0且items为空 | 再查COUNT（页码可能越界） |
| 其余，包括第一页空、未满页非空 | 不查COUNT，`items.length + offset` |

COUNT分支会清order/group/offset/limit/skip/take（1749–1763），再parseInt结果。列表没有
useTransaction=true；并发写发生在items与COUNT之间时二者不保证同一快照。
当前Python `MetadataRepository.page:40`是**先COUNT后items且总COUNT**，直接复用将改变
查询顺序/次数、故障可达性和并发total，故新审核列表应独立按原证据实现，不改旧文档分页。

`EntityManager.js:611–627`给findOne追加take1；此处“无排序pending检查”与“current最新pending”
是两个不同接口，不能为了复用都排序或都无排序。

## 3. 逐方法写入、字段默认与失败顺序

### submitForReview(documentId)，service56–90

1. 查未删doc。不存在404；status不是0/1先400 `只有草稿或已发布状态的文档才能提交审核`，
   此时尚不查pending。它不调用isRequireApproval，免审配置下显式submit也可进入审核。
2. 查pending，命中400。记录beforeStatus，调用一次共享nextSnowflakeId。
3. `em.create(review,{id,documentId,beforeStatus})`，随后`em.save(review)`。其余nullable字段
   没有赋默认审核人/意见/结果；createdAt由DB/CreateDateColumn产生。
4. 原已读doc快照status设3，`em.save(doc)`。
5. 只有beforeStatus=1调用safeUnpublish原documentId；其错误catch/日志，不撤回前两次保存。
6. 记录成功日志，返回saved DocumentEntity，**不是review ID/record，也不含Mongo content**。

第二save失败留下pending review可能成立；不能用整段事务回滚第一save。原单独submit没有
Mongo读取；通过DocumentService.publish进入submit后，外层才读取Mongo并返回detail，两条
HTTP入口的后续故障面不同。原提交注释“先清索引”不能改写实际save review→save doc→MQ顺序。

### approveReview(reviewId, reviewerId?, reviewerName?, reviewComment?)，94–118

1. 按id查review；不存在404；任何非NULL result都400已处理。
2. 在原快照赋result=1，reviewerId=`value ?? null`，reviewerName=`value ?? '审核员'`，
   comment=`value ?? null`，reviewedAt=一次应用new Date；save(review)完成。
3. 再查`review.documentId`对应未删doc；**无doc.status==3检查**。设status=1，publishTime=
   第二次new Date；save(doc)完成。reviewedAt与publishTime不是同一个强制共享时间值。
4. Mongo `findOne({_id:doc.contentId,deleted:false}).lean()`；正文缺失/null→空串，其他原始值
   不因Promise<string>注解被运行时清洗。Mongo查询失败向HTTP传播，前面两个save不撤回。
5. safePublish(saved,content)，catch仅包publisher，随后日志并返回saved DocumentEntity。
   响应不含content，虽读Mongo用于快照；不重读PG、也不调用DocumentService.directPublish。

reviewerName空串保留，comment在approve中不trim，空白文本同样保留。原审核人来自请求，
不能提前从未来JWT身份替换。无文档/已删文档在**review已处理后**才404；同review再试会先400。

### rejectReview(reviewId, reviewComment, reviewerId?, reviewerName?)，122–146

1. **先**执行`reviewComment?.trim()`非空判断；失败400 `驳回意见不能为空`，尚未查review。
   HTTP controller把缺省/null comment传为`''`；直接方法坏形状需与HTTP校验区分。
2. 查pending review，赋result=2、reviewerId/Name同approve，comment存JS trim后的值，
   reviewedAt=应用时间；save(review)完成。
3. 查未删doc；无状态3要求；status总设0并save(doc)，不恢复beforeStatus、不清publishTime。
4. 日志返回doc；不读Mongo、不发布或清除索引。不能为坏状态文档“补一个DELETE”。

### isRequireApproval / loadContent / safePublish / safeUnpublish

46–49只读取ConfigService：缺省字符串true，只有精确字符串false免审。220–224的Mongo读取
在approve中位于两次PG保存之后；227–246的两个safe方法只包MQ，不把PG/Mongo异常吞掉。
普通Error日志用message，否则String(error)，无额外业务重试、补偿或持久失败任务。

### 每次save内部也有边界（D，不把ORM调用当作一条UPDATE）

固定`EntityPersistExecutor.js:93`先加载数据库现存实体，再于129–146为本次save打开/提交
写事务；无可执行变更可在120–122直接返回。应用没传共享transaction EntityManager，也没有
把两次save包起来。因而可合理推导“两个独立保存完成点”，但实际SELECT/INSERT/UPDATE/
RETURNING/BEGIN/COMMIT参数必须R采集，不能把这里的示意写成已经抓取的SQL。

源保存接收完整实体快照，且reload在写事务之前；不要改成带`review_result IS NULL`的CAS
UPDATE、SELECT FOR UPDATE、整流程串行锁或仅凭应用意图字段更新，直到真实原save并发证据
确认应写哪些字段。现有v3文档publish已为同类TypeORM行为保留旧快照覆盖并发写的语义。

## 4. 竞态与失败残留：正式采证必须包括什么

| 位置 | S/D可见边界 | R应观察的残留/顺序 |
| --- | --- | --- |
| 两submit都越过pending查询 | 无unique/锁/事务栅栏 | 是否两review pending、两个独立ID；doc保存及两路各自的三条DELETE交错 |
| 两approve或approve/reject都读到NULL | save不使用result谓词 | review最后值、doc最后值可能来自不同请求；实际消息数量与先后；不得只断言“一个成功一个400” |
| save(review)失败 | 后续doc查询/保存/MQ未调用 | reviewerId非法/超bigint、文本NUL、数据库故障时review是否保持pending |
| review保存成功、doc不存在/已删 | doc检查在后 | review已结案，HTTP404；再次决定400；pending-count下降但doc不变 |
| doc保存失败 | review已提交 | pending记录或已结案记录分别保留；无Mongo/MQ |
| approve Mongo失败 | 两PG保存已完成 | review1/doc1保留、HTTP失败、无INDEX |
| MQ失败/挂起 | safe函数catch或等待 | 数据已提交，正常异常只警告；挂起保持HTTP等待；不自动补发 |
| 列表items失败/COUNT失败 | items先、条件COUNT | 未满页没有COUNT故障；满页/越界页触发COUNT；查询数/返回/HTTP错误 |
| review对应doc软删 | 查询无join，remove不删review | count/history/current继续可见；approve/reject先结案后找doc失败 |
| raw状态/result/并列时间 | PG允许smallint广值，排序仅时间 | submit raw9应业务400；approve/reject不要求doc3；result0/9已处理；createdAt并列不新增ID排序 |

异常发生的不同阶段必须分别记录HTTP、SQL trace和真实PG行/Mongo/MQ结果。既有Pythonv1
恢复仍是已授权行为，但**不得套在新review流程上**：新review没有journal、pending fence或
恢复扫描；也不能为孤儿review或重复pending自动补偿。保持既有CRUD恢复，不据此重写它。

## 5. Python职责与已协调的接口边界

已只读基线Python文件；以下职责及三个文档端口已与根、文档流程作者协调。实现仍须先采原R，
若真实证据改变接口需求，先更新映射，不直接改已接受行为。

| 现有位置 | 已有行为 | v6候选与注意点 |
| --- | --- | --- |
| `integrations/postgres/database.py:43–54` | app拥有一个业务engine、独立lock_engine；sessions expire_on_commit=False；UTC/search_path，统一close | 复用业务sessions给review adapter，不新建连接池；新review不使用lock_engine。技术模块不放审核规则 |
| `modules/documents/storage_models.py:78` | DocumentRow；to_document:151在162强转DocumentStatus | 新review ORM映射放reviews模块，review_result/before_status保留int而非拒绝未知raw值。新metadata读取留在documents并保留raw smallint；Document.status可扩为DocumentStatus\|int或int，旧CRUD严格读取/错误路径保持 |
| `modules/documents/repositories.py:23–55` | MetadataRepository只读PG，但page先COUNT、get调用严格enum转换 | 不能直接用于review列表；可复用纯列/ID/时间转换的职责，按审核查询单独实现过滤与lazy count |
| `modules/documents/store.py:71` | get含v1锁、journal并读正文 | 审核找doc只需无锁PG元数据，不能调用这个get附加Mongo/恢复/新错误路径 |
| `modules/documents/store.py:129–164` | publication save已模拟load→diff→独立commit，无journal；返回保存后的快照 | 窄公开/提取save_metadata复用已有TypeORM整entity reload/diff/save；不能直接调用publish，因为它限0/1并读取Mongo |
| `integrations/postgres/identifiers.py:5` | 以Text literal cast BigInteger，把语法/范围交PG | reviewerId及review/document路径ID可沿该边界；null用NULL；不能int()或新增正整数/雪花长度校验 |
| `documents/storage_models.py:128/133` | Node UTF8替换及可选ID string转换 | reviewerName/comment写PG保留原UTF8/NUL边界；现纯node_utf8_string由根移到core.text并保留旧路径显式重导出，算法不变，reviews不依赖documents私有存储模块。reviewID读string；timestamp沿现有UTC/ms规则，需R确认 |
| `app/lifespan.py:45–75`、`router.py:38` | PG/Mongo/IDs/Clock/publisher由应用拥有与注入 | 新review用例复用同一个Snowflake IDs和Clock、publisher；createdAt仍由数据库时钟，不另开生成器或统一两次new Date |
| `migrations/versions/0001_documents.py:5–83` | 唯一revision0001，显式建文档/恢复表和索引，down删除它们 | 新增0002_document_reviews候选，down_revision0001，仅建新9列/2非唯一索引；不改已发布0001、不删旧业务表/恢复表 |
| `migrations/env.py:18–35` | 拒绝无版本旧业务表、target_metadata=None、在线事务迁移 | 保留显式迁移，不auto-create-all。正式映射评估新table纳入同一baseline拒绝清单；不自动接管已有表 |

### 三个文档端口（与文档流程专题一致）

| 端口 | 语义与使用位置 |
| --- | --- |
| `get_metadata(id: DocumentId) -> Document | None` | 独立PG查询`id AND deleted=false`；不读Mongo、不检查journal、不获取CRUD锁。新路径status保留raw smallint，以便submit业务400及approve/reject任意原状态的覆盖顺序正确 |
| `save_metadata(current: Document, target: Document) -> Document` | 独立一次源等价保存完成点；复用/窄提取现`_save_publication`的reload、完整entity diff及提交规则。没有共享整流程transaction；不自动查Mongo/MQ或重新GET |
| `load_publication_content(content_id: str) -> JsonValue` | Mongo按`_id,deleted:false`读取，缺失/null正文给空串；注解不是验证器，保留原raw BSON值直到publisher本来的快照转换阶段。不能先套HTTP publication_content转换 |

这三个方法由documents局部的PG/Mongo适配实现并向用例暴露；正式实现可扩现DocumentStore或
提供专门的metadata协议，根统一装配。它们不删除或重定向既有v1 `get/mutate/soft_delete`恢复
路径。`Document.status`静态类型若扩大，旧CRUD转换不能随之全局变成宽松读取；新metadata
路径独立保留raw值。新增PendingReview=3为正常模型值，但raw9等仍要按具体源分支处理。

### 审核模型与ReviewStore（仅管理review行/query）

按已接受架构，审核职责放在`modules/reviews`；文档元数据端口仍由`modules/documents`
提供。审核适配不跨模块访问documents私有表或repository。文件按职责组织，不按行数机械拆分：

| 候选位置 | 职责 |
| --- | --- |
| `modules/reviews/models.py` | immutable ReviewRecord、ReviewTaskQuery/Page及下表七方法ReviewStore Protocol；9列对应字段。id/documentId/reviewerId的对外string和null，reviewResult/beforeStatus保留int；Query.status保留未知字符串而非Literal枚举限制 |
| `modules/reviews/storage_models.py`、`store.py` | ReviewRow和具体PostgresReviewStore(postgres)，实现ReviewStore协议；仅review ORM行、查询、插入、单次save与TypeORM兼容；复用PostgresDatabase.sessions。不拥有/关闭app连接池，不依赖Mongo/publisher，不加应用锁 |
| `modules/reviews/service.py` | submit/approve/reject及四查询用例，组合ReviewStore、三个文档端口、原publisher、共享IDs/Clock；错误/日志/保存顺序由本映射约束 |
| `modules/reviews/schemas.py`、`router.py` | 七条审核路由、审核DTO、9字段camelCase响应及元数据Document响应；submit/approve/reject返回Document而不是Review或含content的详情；接口校验与空值响应按HTTP专题及后续R确定 |
| 根app依赖装配 | 在reviews.router提供独立`ReviewServices`依赖，复用同一Snowflake生成器/Clock/publisher与PG资源。documents发布用例只依赖ReviewService或最小submit端口，避免双向服务依赖；不在store内创建另一套资源 |

ReviewStore的最小调用面如下，均为async。2026-12-01根确认其为models中的Protocol，
具体实现为store.PostgresReviewStore；ReviewService依赖协议。app显式注入未配置实现时应
报未配置错误，不能因fake文档store暗中新建真实数据库或静默返回空审核结果：

| 方法 | 输入/返回与原路径 |
| --- | --- |
| `find_review(review_id: str) -> ReviewRecord | None` | 按ID查询，不在SQL加result条件；由用例区分404/已处理400 |
| `find_pending(document_id: DocumentId, *, latest: bool = False) -> ReviewRecord | None` | submit用False：无ORDER；current用True：createdAt DESC。保留这一区别 |
| `insert_pending(review_id: str, document_id: DocumentId, before_status: int) -> ReviewRecord` | 用例先生成ID；只给三个源字段，其余按NULL/DB createdAt；返回此次保存值，不做upsert/冲突合并 |
| `save_review(current: ReviewRecord, target: ReviewRecord) -> ReviewRecord` | 对齐单次完整entity save/reload/diff；一次独立提交，不加NULL结果CAS、业务重试或文档写入 |
| `page_tasks(query: ReviewTaskQuery) -> ReviewPage` | 原过滤、items先查、lazyCount分支；返回items/total/page/pageSize |
| `count_pending() -> int` | 独立NULL结果count，不join文档 |
| `history(document_id: DocumentId) -> tuple[ReviewRecord, ...]` | 全部结果，只有createdAt DESC |

ReviewService对HTTP与documents发布用例的候选调用面如下，均为async；HTTP的原始校验/
响应适配仍由[HTTP专题](http-dto-mapping.md)约束，不用这些类型注解新增运行时校验：

| 方法 | 返回与顺序 |
| --- | --- |
| `submit_for_review(document_id: DocumentId) -> Document` | 第3节submit完整顺序；供显式submit与documents发布入口复用，后者自己的Mongo读取留在外层 |
| `approve(review_id: str, reviewer_id: str \| None = None, reviewer_name: str \| None = None, review_comment: str \| None = None) -> Document` | 原四参数语义；null/default在用例处理，完成两次PG保存、Mongo、safePublish后返回元数据 |
| `reject(review_id: str, review_comment: str, reviewer_id: str \| None = None, reviewer_name: str \| None = None) -> Document` | 原trim优先于查询；HTTP先将null/省略comment变空串；完成两次PG保存返回元数据 |
| `list_tasks(query: ReviewTaskQuery) -> ReviewPage` | 保留未知status的全部结果过滤及lazy count |
| `count_pending() -> int` | 单独count，无文档检查 |
| `current_pending_for_document(document_id: DocumentId) -> ReviewRecord \| None` | 日期倒序的当前pending；无记录保留None，HTTP不擅自包装 |
| `history_for_document(document_id: DocumentId) -> tuple[ReviewRecord, ...]` | 全部历史；无记录空集合 |

用例将源`new Date()`分别映射到Clock调用：approve的reviewedAt与publishTime是两次调用；
review.createdAt仍由DB默认生成。ReviewRecord序列化不增加statusLabel、docTitle、处理人对象
或权限信息。现Document详情响应含content，新审批返回需要元数据响应映射，不能为了复用
在响应里补空content。

### 序列化与共享裁定边界

- Review的id/documentId/reviewerId读出string或null，result/beforeStatus是JSON number；
  raw unknown smallint仍可被查询返回，不能由response enum静默剔除或报新错误。
- TIMESTAMP无时区保持原DDL。原JS Date JSON使用ISO时间；Naive timestamp的解释取决于原
  PG/Node TZ，正式采证须记录环境与毫秒精度，不能擅改列为timestamptz或全用应用Clock。
- 提审insert后读取的NULL字段如何全部出现在原HTTP Review中、数据库返回的createdAt和
  ID转换细节都列入R；不以TS可选属性推断JSON省略。reviewer/comment值规则见第3节。
- 根已裁定三个metadata端口、raw status新路径与旧CRUD行为隔离；ReviewStore不含文档事务。
  映射提交时待R收敛的是单次TypeORM save的实际SQL/字段diff、pagination查询次数/并发快照和raw
  时间/ID序列化；后续原证据与验证见[审核实施记录](review-implementation.md)。若影响签名先修映射；不能以当时R未运行自行加入锁、补偿或唯一pending。

## 6. 原运行证据清单（先行映射时未运行，后续结果见第7/8节与实施记录）

1. **DDL/默认值**：新表information_schema、两个index定义、NULL字段、createdAt来源；
   submit后直查review及GET JSON；bigint string、timestamp精度/时区；无FK/unique的实际边界。
2. **查询SQL**：每方法PG query logger完整SQL/params，分页空首页、未满页、满页、尾页、越界
   空页共五种lazyCount路径；approved/rejected/pending/空/未知status；count/current/history
   对不存在/软删doc和重复pending的行为。保留SQL原bytes，不把示意当golden。
3. **保存值**：reviewerId省略/null/空/前导零/符号/PG合法扩展/非法/溢出，reviewerName空/null/
   Unicode，approve意见不trim与reject JS空白trim，NUL及孤立UTF16；HTTP DTO拒绝与直方法
   原宽松输入区分。非法值可能由PG报错，不提前统一为HTTP400。
4. **先后与故障**：两次save各自SELECT/BEGIN/RETURNING/COMMIT；review已存后doc404/错误，
   Mongo错误、MQ拒绝/挂起；原返回的doc快照是否被save改字段。cancel属于Python资源适配，
   不声称原有同一取消API；不要用新事务消除原局部结果。
5. **并发屏障**：双submit、双approve、approve/reject、审核与delete/PATCH；特别TypeORM
   reload前后和commit间的真实覆盖/消息。不能只跑顺序重复提交代替竞态证据。
6. **迁移与既有数据**：正式实现后另做Python0001→0002保留旧行/恢复记录、空隔离库可逆迁移、
   schema隔离/拒绝未版本化库；这部分是移植工程门禁，不伪装成原版已经提供的迁移能力。

原证据应使用新v6隔离库/合成ID，冻结源/锁/compiled/recipe/hash；所有raw记录先于Python
expected，动态ID/时钟仅在明确的比较层处理，不改原记录或靠放宽断言通过。

## 7. 本次只读指纹

| S：v6 Git blob | SHA256 |
| --- | --- |
| `src/document/document-review.service.ts` | `a5be36d0b939a7cc1d1f44a5ba1210910662d0671a533f68291c39fe9c58496c` |
| `src/document/entities/document-review.entity.ts` | `7ef125b38c822219277c0760cf8988756058d8d00a2f2c59438f6e34f97115c0` |
| `src/document/document-status.ts` | `70bf20dd6dbcf966ae84c0f21fbcb4a20157e3e4ffde6924806416c5fa0f7aac` |
| `src/document/dto/review.dto.ts` | `91ebb459efc4df87347ad53765f26b02e46473be061f99fd8c3f7445c2383046` |
| `src/document/document.service.ts` | `94b65b0a19509e39fe532e4ebb2b335ba9fc79429e0cac7c305424e4cc5bb07c` |
| `src/document/document.controller.ts` | `b57f4e97887337671519b62226ddd946c5492e1d871513a3dfa04024dc8ad51e` |
| `init-scripts/postgresql/init.sql` | `f57fbb524b01f515b573288bb381706872988530cecc5873b1593bb445e227cd` |
| `src/common/transformers/bigint.transformer.ts` | `4f88d8fa8351a7ce01351dab617a70ce8e8ee6dcdd342437c66f007994813408` |
| `pnpm-lock.yaml`（与v5同bytes） | `35f774c455a5ac96a34d58b773ade096b6ad2133ea04ce8faf82edb766d1b959` |

| D：既有v5固定TypeORM0.3.27包，v6同锁；未重新安装 | SHA256 |
| --- | --- |
| `query-builder/SelectQueryBuilder.js` | `0c8a311de0451f6d2b4d6b39f830a4d4d82f2fc8fecec69dae9958f4e9855391` |
| `entity-manager/EntityManager.js` | `30c87f865eac58f94f42528b52a103f2c23056e8dd659a726e8bc38e3609a53f` |
| `persistence/EntityPersistExecutor.js` | `89a75bb9a1dcaca1e0c15e808b3de234a10ce16da869c789fdc88a7160cab83b` |

本版已从v5验收合并后的main建立；本节记录映射提交时阶段，要求先完成映射审核/提交，再开始
固定原v6导出/构建、以上R采证、RED及最小移植。后续执行结果见[审核实施记录](review-implementation.md)；既有v1 CRUD恢复保留，新review没有自动恢复。

## 8. R 补证：BIGINT 参数在无匹配行时仍须校验

本节是先行映射提交后的限定补证，不改变上文历史阶段记录。固定 v6 编译源、Node
22.23.2 与实际 PostgreSQL 的 `review_bigint_capture.cjs` 已运行，原始记录归档
`tests/fixtures/contracts/v6/reviews/bigint.json`，配方/输出/build hash 见同目录
`bigint-manifest.json`。原 81 顺序、3 并发和 4 save 记录不改。

- 四条真实读路径（current、history、审核 ID findOne、无排序 pending）各先执行 7 次合法
  空查询，再测 20 种原字符串，共 80 观测。保留 PostgreSQL 的空白、正号、进制前缀、
  下划线、int64 边界、非法语法、越界、NUL 和孤立 UTF16 处理；不经 Python `int()`。
- 源 TypeORM/pg 将 BIGINT 参数在 Bind 阶段交服务器解析；即使筛选后的集合为空，
  `a/b` 仍是 `22P02`。Python 原有 `CAST(text AS bigint)` 位于 WHERE 时，预备语句
  切到 generic plan 后可能被空索引扫描短路，使原 500 变为空 200。已由真实专用 schema
  复现 custom 5 → generic；这是移植差异，不能通过关闭 prepared statements 掩盖。
- 另 7 次原 TypeORM save 在 reload 后、UPDATE 前，由独立连接删除该行。合法 reviewerId
  成功返回原 entity；非法/越界/孤立 UTF16 仍在零行 UPDATE 时失败，外部已提交的删除保留。
  因而只修读取 WHERE 不足，SET 中的 BIGINT 参数也须保持相同校验。
- 最小局部适配：reviews/store 的 ID 读取使用单行参数锚点 LEFT JOIN，并同时投影锚值，
  在没有 ReviewRow 时仍由 PostgreSQL 求值；空实体映射回 None/空历史，不新增查询。
  UPDATE 使用数据修改 CTE，外层投影同一组 BIGINT 参数，以保持零行时的 PG 校验；仍为
  一次 SQL 执行、原独立写事务，既有 SELECT→UPDATE 顺序和竞态不变。用于 ID 的文本先
  复用 `core.text.node_utf8_string`，与 Node 发送替换后的 UTF8 字节一致。
- 不改共享 bigint helper、连接 codec、预备缓存、schema 或 service；COUNT/分页没有外部
  ID 参数，沿原 SQL/lazy-count 逻辑保留。后续回归明确区分 CTE 的逻辑 UPDATE 和外层
  SELECT，不把 SQL 形状适配隐藏为原始 query bytes 一致。

以上仅确认原观测与适配设计；本节追加时修复 RED/GREEN 尚未执行，最终结果另见实施报告。
