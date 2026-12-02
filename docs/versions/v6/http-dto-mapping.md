# v6 HTTP、DTO 与响应映射

2026-12-01，状态：**先行映射已提交；第9节已补真实 HTTP R，Python 限定联合回放已通过，整版门禁另计**。
固定原 v6：`95917a30f695cb8df97e1f7f0060aeba033b50ab`，原 v5 比较点：
`bb867d5e75d1c62d0d25243dd2f636492663b0fa`。Python 起点为已通过 PR10 合并的 main
`97f4d5807c079c1028277f40914a3c4738c011ca`；本版从该 main 创建 v6，关联
[Issue11](https://github.com/ZKshun/knowledge-hub-fastapi/issues/11)。

**这是移植不是重写，不许顺便优化；先产出映射再写代码；不确定先查固定原项目。**
初始映射阶段只固定关系，未导出、安装、构建或运行 v6，未创建生产代码/测试；后续采证与实施进展见第9节及[实施记录](http-implementation.md)，不把源码推导写成兼容验收。
本文覆盖 R6.6 HTTP/DTO，并标出 R6.1 状态配置、R6.2 审核动作、R6.3 查询、R6.5 文档动作的接口边界。
总范围见[规格](spec.md)、[总映射](source-mapping.md)与[契约](../../contracts/v6.md)；
持久化/并发/状态副作用分别见[审核持久化](review-persistence-mapping.md)和
[文档状态链路](document-flow-mapping.md)，执行顺序见[计划](../../superpowers/plans/2026-12-01-v6.md)。

记号：S=固定 Git 源码；D=锁定依赖源码；R=固定原版真实运行。
以下 S/D 可以指导采证，不能当作已经运行的 HTTP 结果。原 v5 与 v6 `pnpm-lock.yaml`
逐字节相同，本阶段只读已有 `.local/legacy-v5` 的同锁依赖作 D；这不是 v6 构建副本或 v6 运行证明。
正式采证必须重新绑定 v6 原源码、锁、构建及依赖 manifest。本文 12 项源 blob 与 11 项依赖 hash
已逐项重新核对；源 hash 使用 Git 原始 bytes，不归一化 CRLF。

## 1. 固定来源与变化

Controller由7项变为16项文档操作，新增9项；health根路由未变，自动HEAD不计作新增业务API。
CreateDTO仅改DocumentStatus导入，新枚举追加PendingReview=3；其余原query/update/upload
DTO和main.ts未改变。ReviewDTO新增两个类。没有controller级Guard、ParseIntPipe、显式
HttpCode或新全局ValidationPipe选项。身份字段仍由请求体传入，不能添加认证假设。

`main.ts`固定设置：`whitelist:true, transform:true, forbidNonWhitelisted:true`。
Nest11.1.28内部额外默认`forbidUnknownValues:false`；未开启隐式类型转换，只有显式`@Type`
做数字转换。class-validator0.15.1、class-transformer0.5.1、mapped-types2.1.1，
Express5.2.1/body-parser2.3.0，均与前版锁一致。

| Git原文件 | Git blob bytes SHA256（不做CRLF归一化） |
| --- | --- |
| `src/document/document.controller.ts` | `b57f4e97887337671519b62226ddd946c5492e1d871513a3dfa04024dc8ad51e` |
| `src/document/dto/review.dto.ts` | `91ebb459efc4df87347ad53765f26b02e46473be061f99fd8c3f7445c2383046` |
| `src/document/dto/create-document.dto.ts` | `47e64781565fbc7ed49b3a0458bad35d657f6e4a17a452488273fc26366f1673` |
| `src/document/dto/update-document.dto.ts` | `73c7e68bd93d4e08631a3b72fdae1977f83ee9b39126faf5457d9a9b4192380a` |
| `src/document/dto/query-document.dto.ts` | `14546db001b8cf206de43abda1b8294bcb459750186d444b78ff94ccc2e04651` |
| `src/document/dto/upload-parse.dto.ts` | `70f6aebc6afaa32caa6e33cec497239aaa27bd5be27025df1d8bb0398ee816e2` |
| `src/document/document-status.ts` | `70bf20dd6dbcf966ae84c0f21fbcb4a20157e3e4ffde6924806416c5fa0f7aac` |
| `src/document/document-review.service.ts` | `a5be36d0b939a7cc1d1f44a5ba1210910662d0671a533f68291c39fe9c58496c` |
| `src/document/document.service.ts` | `94b65b0a19509e39fe532e4ebb2b335ba9fc79429e0cac7c305424e4cc5bb07c` |
| `src/document/entities/document-review.entity.ts` | `7ef125b38c822219277c0760cf8988756058d8d00a2f2c59438f6e34f97115c0` |
| `src/main.ts` | `9b9f44fb29fc58ba0d06999d10b60705c1d807ec307100cf1aea369ad933a468` |
| `pnpm-lock.yaml` | `35f774c455a5ac96a34d58b773ade096b6ad2133ea04ce8faf82edb766d1b959` |


### 状态与审核结果字面值（S，非请求枚举自动收紧依据）

| 类型 | 原名称和值 | Python 候选领域名 | 外部规则 |
| --- | --- | --- | --- |
| DocumentStatus | Draft=0 / Published=1 / Archived=2 / PendingReview=3 | DRAFT/PUBLISHED/ARCHIVED/PENDING_REVIEW，数值同原 | JSON status为数值；Create/Update的IsEnum另接受四标签，查询status规则不同 |
| DOCUMENT_STATUS_LABEL | 0草稿 / 1已发布 / 2已归档 / 3待审核 | 仅在真正需要时映射 | 固定源仅定义，未用于controller返回；不新增statusLabel字段 |
| ReviewResult | Approved=1 / Rejected=2；SQL NULL代表待审 | APPROVED/REJECTED；pending=None | 响应reviewResult为数值或null，不变成状态字符串；query.status是独立字符串过滤规则 |

## 2. HTTP逐路：9新增与7既有

前缀均`/documents`。成功状态为S+D：Nest默认POST=201，其余=200；controller没有覆盖。
具体body字节/Content-Type/HEAD/异常wrapper仍须R。所有异常状态都覆盖成功默认状态。
普通业务BadRequest为400，NotFound为404，未捕获数据库/代码错误走原500。

### 9新增

| 方法/相对路径 | 输入与调用 | 成功S/D | 业务失败/顺序S |
| --- | --- | --- | --- |
| GET `/reviews/tasks` | QueryReviewTasksDto→listTasks | 200，`{items,total,page,pageSize}` | query校验400先于SQL；未知status字符串合法，见第3节；DB错误500 |
| GET `/reviews/tasks/pending-count` | 无Body/Query DTO→getPendingCount | 200，返回number；D推导body为数字字符串且Content-Type text/html;charset=utf-8，待R | query包括未知字段被忽略；仅reviewResult IS NULL计数，无文档已删除过滤；DB错误500 |
| PUT `/:id/archive` | 原字符串id→archive | 200，仅保存后的DocumentEntity，不含Mongo content | 先查未删除doc，不存在404；非Published400 `只有已发布文档可以归档` |
| PUT `/:id/save-draft` | id→saveAsDraft | 200，仅DocumentEntity | 不存在404；非Published400 `只有已发布文档可以保存为草稿` |
| POST `/:id/reviews/submit` | 无Body DTO，id→submitForReview | **201**，仅DocumentEntity，状态3 | 先查doc404，再状态不是Draft/Published400 `只有草稿或已发布状态的文档才能提交审核`，再已有pending400 `该文档已有待审核任务` |
| GET `/:id/reviews/current` | id→getCurrentReview | 200，ReviewEntity或null；D推导null走空body而不是JSON null，待R | 不先确认doc存在；有效不存在文档ID通常返回null而不是404；非法PG bigint仍可能500 |
| GET `/:id/reviews/history` | id→getReviewHistory | 200，ReviewEntity数组，createdAt DESC | 不先查doc；无记录数组为空，非404；DB错误500 |
| POST `/reviews/tasks/:taskId/approve` | ReviewDecisionDto→approveReview(taskId,reviewerId,reviewerName,reviewComment) | **201**，仅DocumentEntity | DTO400先于查task；task不存在404 `Review <id> not found`，已处理400 `该审核任务已处理`；再存review，后查doc可能404（review已写），不能据失败响应推断无副作用 |
| POST `/reviews/tasks/:taskId/reject` | ReviewDecisionDto；controller先`reviewComment ?? ''`→rejectReview | **201**，仅DocumentEntity | DTO400优先；服务先trim判空400 `驳回意见不能为空`，之后才查task404/已处理400；再保存review后查doc404 |

ReviewEntity字段为`id,documentId,reviewerId,reviewerName,reviewResult,reviewComment,beforeStatus,reviewedAt,createdAt`。
可空字段的null/省略、保存结果与重新查询结果差异、日期精度、错误wrapper key顺序均待R；
不从TS可选属性推断JSON必有/必无。id/documentId/reviewerId由原bigint transformer对外字符串。

D响应特别边界：Nest ExpressAdapter.reply第44–49行遇null/undefined调用`response.send()`；
第68行object调用json，number转String后send。Express response.js:134–139将字符串默认
Content-Type设为html。因此不能把pending-count直接声明FastAPI int默认JSON响应，或把
current(None)直接return None，也不能改成204。需要正式原HTTP保留status、raw bytes、Content-Type、Content-Length。

### 7既有（路由未删，语义不都等同v5）

| 方法/相对路径 | 成功状态/形状 | v6变化及HTTP失败要点S |
| --- | --- | --- |
| POST空路径 | 201，DocumentEntity+content | DTOstatus增加3和标签；业务创建仅允许严格数字0/1，其他含标签400 `创建文档仅允许草稿或已发布状态`；开审且1为400 `开启审核时请先创建草稿，再提交发布/审核`；这些检查在生成ID/写库前；免审创建Published新增管线投递 |
| POST `/upload/parse` | 201，沿原上传创建返回 | multipart DTO/50MiB/缺file错误及解析器未变，仍创建Draft；不能给上传新增status字段 |
| GET空路径 | 200，原元数据分页 | QueryDocumentDto未变；status为Number+IsInt，不是枚举，3和其他整数都能进入查询 |
| GET `/:id` | 200，DocumentEntity+content | 新状态3原样显示；不存在404；statusLabel常量不被引用，不增响应字段 |
| PATCH `/:id` | 200，DocumentEntity+最终正文 | DTO仍Partial(Omit(createBy))+updateBy；PendingReview下title/content只要不是undefined即400 `审核中的文档不可编辑`（null也算传入）；非0/1/2/3非法状态400 `当前文档状态不允许编辑`；更改status仅兼容Published→Draft，其他不同值400 `请使用 publish / archive / save-draft / 审核接口变更文档状态`；同值允许；规则在正文/元数据写入之前 |
| DELETE `/:id` | 200，`{id,deleted:true}` | 仅原Published投清理，且变为软删除写库之前；非Published不投MQ；不存在404 |
| PUT `/:id/publish` | 200，DocumentEntity+content | 非0..3状态400 `当前文档状态不允许发布`；3先400 `文档审核中，请等待审核结果`；开审0/1走submit；开审2 **仍落入directPublish**；免审0/1/2直接发，publishTime刷新。注释不能覆盖Archived开审仍直发的源码分支 |

PATCH权限函数允许Archived编辑内容，与“归档仅元数据”注释不完全一致，按实际代码。
DTO层status标签合法但业务严格比较，create标签不能沿用Python v5 create_command提前
InvalidDocumentChange/500；必须走新版业务400。PATCH status=null与不传不同：null跳过
DTO可选校验但不等于undefined，之后触发业务变更限制；model_fields_set/exclude_unset应保留。

PATCH最终正文为`newContent ?? await loadContent(doc.contentId)`。未提供正文时，loadContent的
`lean()`结果仅做nullish默认，不因TS Promise<string>声明把实际BSON/JSON非字符串转换成字符串。
现有DocumentResponse.content:str不能先行收紧这条新版返回路径；候选复用
PublishedDocumentResponse与publication_content适配，按新增v6原BSON/HTTP证据确认，不能
为metadata-only返回擅自删掉content。approve/archive等metadata-only接口则仍不包含content。

## 3. DTO字段、转换与错误次序

### QueryReviewTasksDto

| 顺序 | 字段 | 转换/校验S+D | 服务效果S |
| --- | --- | --- | --- |
| 1 | status | IsOptional + IsString；**没有IsEnum/In** | undefined/空串→pending；精确pending/approved/rejected筛选；任何其他非空字符串不加review_result条件 |
| 2 | page | 默认1；Type(Number)，IsInt，Min(1)，IsOptional | 原分页offset=(page-1)*pageSize |
| 3 | pageSize | 默认20；Type(Number)，IsInt，Min(1)，Max(100)，IsOptional | limit=pageSize |

不会把`status=0`转换数字，它是字符串"0"且合法，走全部结果；`Pending`、`false`、空白字符串
同样不是pending。原无状态筛选的全部列表仍以createdAt DESC，无额外ID次排序。

数字JS Number候选控制：`''/' '→0`，`1.0/1e1/0x10/0b10/0o10`可为整数；`abc`→NaN；
`Infinity`不是Int；`pageSize=Infinity`还有Max错误。重复query生成数组而非选最后一个，
Type(Number)递归值但数组自身不通过Min/Max/IsInt。具体数组和数值错误消息顺序留R。
Express默认query parser=simple；`page[x]=1`和`page[]=1`保留括号键，不按嵌套DTO解释。

### ReviewDecisionDto

属性顺序`reviewComment → reviewerId → reviewerName`；三者均IsOptional+IsString。
undefined与null跳过字符串验证；空串/空白串合法；数值、bool、对象、数组不能自动转字符串。
无maxLength、非空、ID数值正则或审核员权限校验，不能按TS注解补上。

- approve：reviewerId `?? null`、reviewerName `?? '审核员'`、reviewComment `?? null`；
  空name保留空串，comment原样保存，不trim。reviewerId任意字符串能过DTO，后续PG bigint
  是否可存及错误位置另由真实双库采证，不能DTO先拒绝。
- reject：controller把null/missing comment变''；服务先`!reviewComment?.trim()`报400，
  再查task；保存trim后的comment，名字/id仍上述nullish规则。trim必须沿JS空白，尤其NBSP/
  BOM可为空、NEL与零宽空格不应被Python泛化strip误删。
- 原没有驳回专用必填DTO；approve/reject使用同一DTO，但服务层结果不同。

### Create/Update/旧query/upload

Create字段次序不变：title/content必需字符串，其后summary/categoryId/teamId/authorId/
coverImage/tags/status/remark/isPublic/createBy可选；isPublic严格bool。无隐式字符串/数值转换。
DocumentStatus数字枚举对象同时包含反向名称映射：IsEnum接受0/1/2/3和字符串
Draft/Published/Archived/PendingReview，但**不接受**字符串"0"/"1"/"2"/"3"。
错误可选值文本按D为`status must be one of the following values: 0, 1, 2, 3`，精确R待取。
Update保留继承校验、去createBy、加updateBy，再Partial使title/content等全可选/null跳过。
旧query status继续Number+IsInt；upload isPublic只把true/'true'/'1'与false/'false'/'0'
映射bool，其他原值验证；review DTO不能沿用multipart的bool转换。

旧 DTO 的完整字段边界仍须保留，不能用新增审核模型替换：

| DTO | 属性声明顺序和规则 | 默认/未知字段 |
| --- | --- | --- |
| CreateDocumentDto | title、content必需IsString；summary、categoryId、teamId、authorId、coverImage、tags可选IsString；status可选IsEnum；remark可选IsString；isPublic可选IsBoolean；createBy可选IsString | 可选字段null跳过；DTO不把空title/content当空值错误；status默认由服务nullish→0，isPublic服务nullish→false |
| UpdateDocumentDto | Partial(Omit(Create,createBy))，自身updateBy可选IsString | title/content等可缺失/null；createBy未知字段400；status=null保留到服务判断，不丢失provided fields |
| QueryDocumentDto | title、categoryId、teamId、authorId可选IsString；status为Type(Number)+IsInt；page为Type(Number)+IsInt+Min1；pageSize再Max100 | page=1/pageSize=20；status没有0..3枚举约束；两种列表DTO不互换 |
| UploadParseDto | categoryId、teamId、authorId、tags、remark、createBy可选IsString；isPublic可选Transform+IsBoolean | 不含title/content/status/summary/coverImage；文件字段file由FileInterceptor处理；未知字段按既有上传契约报错 |

### 全局错误聚合与阶段

源请求阶段：body-parser解码/strictJSON → 路由参数/DTO transform+validation → controller → service。
未知方法/路径也可能先遇JSON语法错误；不把404当总是先于body-parser。
class-validator先按Object.keys枚举未知字段生成`property <key> should not exist`，再按元数据
属性顺序校验；JS数字索引键排在普通插入键之前。@IsOptional在普通验证前跳过null/undefined。
class-transformer跳过`__proto__`和`constructor`键；未知字段并非静默丢弃。

D推导候选错误顺序：ReviewDecision所有字段错误时先未知keys，再reviewComment/reviewerId/
reviewerName；ReviewQuery先未知keys，再status/page/pageSize。page多错误为Min→IsInt，
pageSize多错误为Max→Min→IsInt（装饰器由下向上登记，class-validator按metadata执行）；
Update自有updateBy与继承字段顺序沿旧契约但需v6原DTO联合无效字段R确认。这里不能直接
用Pydantic错误数组/422替代，也不把具体顺序推导标成已经运行。

## 4. root/null/未知字段与无DTO入口

- application/json严格parser只接收对象/数组；原始JSON `null,true,1,"x"`在DTO前报400。
  空body特殊为{}；只有空白的body不是同一分支。具体Node22错误文字沿旧parser边界，v6抽样确认。
- ValidationPipe层nil会变{}；这是DTO直接输入的D规则，不等于HTTP JSON null会成功。
- ReviewDecision空对象/无body应通过所有optional；approve继续查task；reject先报空意见。
  数组根[]、[{}]、[1]由class-transformer/白名单决定，非空索引键候选unknown错误，必须R；
  不把Python model_type错误当原行为。
- body字段`reviewComment:null`通过DTO；create title/content:null仍字符串错误。
  root `{unknown:1,reviewerId:4}`同时聚合白名单和字段错误，不止报告首项。
- 无Body DTO的publish/archive/save-draft/submit不会执行“未知body字段”白名单；语法合法
  object/array内容可忽略。但全局JSON parser仍会对这些路由的坏JSON/顶层primitive报错。
- 无Query DTO的pending-count/current/history/archive/submit/approve/reject等不会拒绝未知query。
  只有两个列表入口各自应用Query DTO；不要给整个review router套通用strict query模型。
- text/plain/未识别Content-Type不会按JSON解码，body-parser留下undefined；ReviewDecision
  可能按{}通过。URL编码表单按原parser展开、重复字段保留数组，不强行选一个值。待HTTP R。

## 5. 路由优先级与 Python 职责映射

Controller声明顺序：create→upload→reviews/tasks→pending-count→page→publish→archive→
save-draft→submit→current→history→approve→reject→get(:id)→patch→delete。
原注释要求tasks置于get(:id)前；实现应保留明确的static/专属路由先于通用详情入口，不能为
“简化”把review未知路径全归入某个catch-all。`:id`只匹配一个段，不能据注释推断它实际会
匹配两个或更多段。`/documents/reviews`仍可能成为id='reviews'的旧详情路由，不新增review首页。

Express默认caseSensitive=false、strict=false；新路径所有静态token的大小写/尾斜杠需保留，
但不能小写id/taskId。GET自动HEAD，状态/头同对应GET且无body；旧Python显式head方式可复用。
错误method沿旧Nest404，而非FastAPI默认405；encoded slash、percent错误、重复斜杠及静态名
作为ID的匹配次序留有限矩阵R，不能无证重写整个路由器。

| Python现有边界 | 可复用 | 候选必要变化（未实施） |
| --- | --- | --- |
| `documents/router.py` | Services注入、老七入口、显式HEAD与原响应函数 | 新增 archive/save-draft；保留旧接口，新增审核七入口由 reviews/router.py 承担并先挂载 |
| `documents/schemas.py` | object_fields/JS key顺序、LegacyValidationError、分页Number/消息、DocumentMetadataResponse | 旧 status enum/labels 增加3；create_command 保留标签交服务判定400。两新DTO与ReviewEntity/page响应由 reviews/schemas.py 承担；未知/error次序以原证据为准 |
| `documents/models.py` | Document/metadata及身份String | DocumentStatus加PendingReview；CreateDocumentCommand保留合法原DTO标签至业务判断；新元数据读取保留raw smallint至服务检查，避免enum提前500；metadata-only结果仍为Document |
| `reviews/router.py`（新） | documents 的显式 HEAD/依赖注入方式 | 七审核入口、独立 ReviewServices、显式 POST201；仅边界转换与响应，不能做 SQL/Mongo/状态决策 |
| `reviews/schemas.py`（新） | documents.schemas 的已证 object_fields、LegacyValidationError、JS Number 机制 | ReviewTasksQueryRequest、ReviewDecisionRequest 与审核/分页响应；外部camelCase，内部snake_case；不把 unknown status 限成 Literal 三值 |
| `documents/transport.py` | documents前缀、旧publish/upload大小写规范、body选择 | 扩展新静态token与review专属route识别，不改ID；approve/reject需要与create/patch一致的未识别body类型处理；无Body DTO入口保持不强制模型 |
| `app/body_reader.py`及JSON/压缩边界 | 原100KB、JSON/form/charset/错误先后、重复字段 | 原则复用，不为了新DTO放宽root JSON/错误格式；仅必要的document_requires_body路由识别变更 |
| `app/error_handlers.py` | LegacyValidationError400、默认500及404/405映射 | 新review/business异常应映原400/404 message；不能所有业务拒绝都变旧DocumentPublishNotAllowed固定文案 |
| `app/responses.py`及已有传输层 | LegacyJSONResponse/旧HEAD行为；日期继续由响应模型转换 | count/current 的窄响应放 reviews/router.py；pending-count显式字符串/html、无current显式空body均先R后选Response，不改变全局JSON默认 |
| `core/config.py` | 同类Neo4j/Rabbit的环境字符串字面比较规则 | 新DOCUMENT_REQUIRE_APPROVAL默认开启；原ConfigService每次读取，不用普通Pydantic布尔解析或strip/lower。现validator对非str原样放行，不能不经证据套到原DI false/null规则 |
| `app/factory.py`/`lifespan.py` | 既有装配和共享资源生命周期 | reviews router先于documents动态详情挂载；注入ReviewServices与元数据端口，使用既有PG/Mongo/MQ，不新建独立审核worker/事务队列 |

职责按已接受[架构](../../refactor/architecture.md)落到 `modules/reviews`，不是为了文件行数拆分。
ReviewServices 由 app 装配，仅向路由提供审核应用服务；审核领域模型/存储/服务分别在
`reviews/models.py`、`store.py`、`service.py`、`storage_models.py`。DocumentServices 仍负责
原文档入口和 archive/save-draft；publish 通过最小 `is_require_approval()` /
`submit_for_review(id) -> Document` 应用端口进入审核，不形成 ReviewService→DocumentService 循环。

共享元数据端口为 `get_metadata(id) -> Document | None`、
`save_metadata(current, target) -> Document`、`load_publication_content(content_id) -> JsonValue`；
它们不偷带旧 CRUD 的锁、pending/journal 检查。HTTP 层不直接使用这三个存储端口；具体
提交次序、失败和并发按审核持久化/文档链路专题保留，不能因 POST201 或失败400/404推断原子性。

| 固定原入口（controller 行号） | Python 路由候选函数 | 调用责任与结果边界 |
| --- | --- | --- |
| create L33；upload L39；page L68；findOne L138；update L144；remove L150；publish L74 | documents 的既有 create/page/get/patch/delete/publish；上传仍 ingestion/router.py | 保持既有路径/别名；create/update/publish/delete接入本版状态规则，上传行为不变 |
| archive L80；saveAsDraft L86 | documents/router.py: archive / save_as_draft | documents 应用用例；DocumentMetadataResponse，无content |
| listReviewTasks L56；pendingReviewCount L62 | reviews/router.py: list_tasks / pending_count | ReviewService.list_tasks(query) / count_pending()；ReviewPage与原数字文本 |
| submitReview L92 | reviews/router.py: submit | ReviewService.submit_for_review(document_id)；DocumentMetadataResponse |
| getCurrentReview L98；getReviewHistory L104 | reviews/router.py: current / history | ReviewService.current_pending_for_document(document_id) / history_for_document(document_id)；Record或空body / Record数组 |
| approveReview L110；rejectReview L124 | reviews/router.py: approve / reject | ReviewService.approve / reject；保持参数nullish默认与reject先trim顺序；DocumentMetadataResponse |

与审核专题统一的候选接口（内部snake_case，HTTP保持camelCase）：

| ReviewService 方法 | 输入 | 输出 |
| --- | --- | --- |
| submit_for_review | document_id: DocumentId | Document |
| approve | review_id: str；reviewer_id/reviewer_name/review_comment: str或None，默认None | Document |
| reject | review_id: str；review_comment: str；reviewer_id/reviewer_name: str或None，默认None | Document |
| list_tasks | query: ReviewTaskQuery（status为str或None，page/page_size为int） | ReviewPage |
| count_pending | 无 | int |
| current_pending_for_document | document_id: DocumentId | ReviewRecord或None |
| history_for_document | document_id: DocumentId | tuple[ReviewRecord, ...] |

router.reject仅把missing/null reviewComment按原controller转为`''`，判空和trim留给服务；
approve透传三项nullable值，由服务执行原`??`默认。ReviewRecord的日期/可空字段及ReviewPage
由`reviews/models.py`公开，HTTP响应模型在`reviews/schemas.py`，不把DTO的三值注解误变筛选限制。

这是公开边界映射，不在此阶段创建类或生产协议。参数/模型最终定义与审核持久化专题统一，
不能让路由使用 ORM 行、Pydantic 请求类型成为领域模型，或额外查一次文档改变原错误顺序。

## 6. 审核开关：精确原规则

`DocumentReviewService.isRequireApproval()`每次调用`config.get('DOCUMENT_REQUIRE_APPROVAL','true') !== 'false'`。
实际环境字符串仅**精确小写false**关闭；缺失→默认true，空串/'False'/'FALSE'/' false '/
'0'/'off'/'no'都开启。直接ConfigService替身给boolean false/null/0时也因!==string false而开启，
若后续控制器/配置采证涵盖这些DI值，不能把TS<string>误当运行时coerce。

开关作用不是关闭全部审核API：只影响create Published检查、publish是否提审、Published改正文
后是否立即重建；显式submit/approve/reject仍可调用。开启时Archived通过publish仍directPublish
是源实际分支；不修这个绕过。固定`.env.example`没有新key，仅源码使用它；候选Python文档可
说明默认，不能误写原env示例有声明。DocumentStatus中文label表只有定义，无响应附加使用。

## 7. 原采证矩阵（先行映射时全部未运行；后续状态见第9节）

采用固定v6导出/锁/编译manifest后，先Nest真实HTTP（含全局ValidationPipe）取原status/raw
body/headers，再PythonRED；仅直接DTO调用不能证明HTTP root/Content-Type/默认状态码。
请求统一合成ID/标题/审核员，隔离PG/Mongo与broker；保存首次失败与动态归一规则，不读真实env。

| ID | 有界场景 | 必须保存/判断 |
| --- | --- | --- |
| H01 | 16路正常：每新路至少一次，旧7按v6新状态完成 | method/path/status/rawbody/Content-Type；POST新3为201、metadata-only不多content |
| H02 | current有/无pending、history空/多条、pending-count0/正数 | 空body vs null、数字html vs json、日期/ID字段；不先查doc的行为 |
| H03 | ReviewQuery省略/3精确值/空/大小写/空白/unknown/'0' | 默认pending、未知字符串全部、总数及分页；不要只验证DTO通过 |
| H04 | page/pageSize缺省、0/-1/1.5/100/101、空/hex/指数/Infinity/NaN字符串、重复值 | 变换后的SQL分页、每项400数组次序，Max/Min/IsInt叠加 |
| H05 | query unknown keys、numeric keys、page[x]/page[]、重复status | simple query parser与白名单顺序；无DTO路由同query被忽略 |
| H06 | ReviewDecision三个字段分别missing/null/empty/space/string/number/bool/list/object | IsOptional真规则、无字符串coerce；approve空name/意见保存原样，reject trim后保存 |
| H07 | root JSON {} / [] / [{}] / [1] / null / number / bool / string / empty / whitespace；unknown+多坏字段 | parser/DTO/业务阶段区分与raw errors；null不能被当无body |
| H08 | JSON/form/text/plain/无Content-Type、合法/坏JSON投到有DTO与无DTO新路 | 全局body-parser先于controller，不为submit等加不原有的字段白名单 |
| H09 | 同请求unknown+坏类型、字段顺序重排、numericunknown、constructor/__proto__ | 错误数组精确顺序及原特殊键丢弃；不依据Pydantic排序 |
| H10 | body status0..3、四enum标签、数字字符串、null；create/patch与query分别跑 | DTO接受与业务拒绝分离；新enum错误文本，create label从旧500变源400 |
| H11 | 新状态3 PATCH title/content缺失与null/空串、metadata-only；status同值/null/变值 | DTO先失败还是状态400；null≠undefined；archived实际可改正文 |
| H12 | 缺doc/缺task/已处理task 与非法DTO/空reject意见的组合 | DTO400先于查库；reject空意见先于task404；approve保存review后doc404的部分提交 |
| H13 | 开关缺失/'false'/'False'/''/' false '/'0' + Draft/Published/Archived/PendingReview | 默认开启、精确关闭；开审Archived仍直发；显式审核接口不受开关禁用 |
| H14 | 新路径大小写/尾斜杠/HEAD/错误method/静态reviews作ID/编码ID | 路由实际匹配、HEAD raw空body、404不变405、URI解码层次 |
| H15 | 双库故障与MQ失败，限制在新接口和旧7变更分支 | 400/404/500先后、metadata-only返回与三路实际投递；PATCH无正文输入时rawBSON/JsonValue响应；不能以HTTP失败推断零写入 |
| H16 | 旧v1–v5 DTO/JSON/multipart/HTTP基线受影响回归 | 原golden不改；已变业务分支新增v6原对照，不能全局关审核掩盖新默认行为 |

需要记录的有限服务消息至少包括：创建两条新400、编辑两条权限400、status变更400、发布
PendingReview400、archive/save-draft各400、submit状态/已有待审各400、reject空意见400、
review notfound404/已处理400、document notfound404及原数据库500。此列表来自S，不冒称R。

## 8. D证据精确文件

以下文件只读自同锁legacy-v5安装；v6正式采集仍重新绑自己的构建/依赖manifest。

| 同锁依赖文件 | SHA256 |
| --- | --- |
| `@nestjs/common/pipes/validation.pipe.js` | `5be8f691616ebb89f6289783d7323208bbca2f36fdb9015f53e0caf65c42a94c` |
| `@nestjs/core/router/router-response-controller.js` | `0609b682774c49a4c0e1a7adde76f3d82ce94becf423463347444810906d0565` |
| `@nestjs/platform-express/adapters/express-adapter.js` | `5040c8c57689d3c74491661abdd58df71328af9db83d4a8582ed251ec478e58b` |
| `class-validator/cjs/validation/ValidationExecutor.js` | `8787073e5512449e187b2f3deb4ec2fdf7df89505c50909baf392abea41beee1` |
| `class-validator/cjs/decorator/typechecker/IsEnum.js` | `5e18e66ba96e29908360ef451c5b78330e1d573e42f411a70291778dbd11d021` |
| `class-transformer/cjs/TransformOperationExecutor.js` | `ee01fa05de8a5eb26e23f88095e1ccbd0d1da2c13b83e6786199f85861af9d81` |
| `express/lib/application.js` | `93933d053fb70337594e0826536acfe0e9787007e199878dbd357b99f026e5c7` |
| `express/lib/response.js` | `2be00bc1c458a975bc7526d77092db4bd5e55208f5a541c2db51536913775754` |
| `body-parser/lib/types/json.js` | `88badae0fd93e54c8ea69985cc608ed8e4ecff54d5f7c415da40c3bda0d38e90` |
| `@nestjs/mapped-types/dist/partial-type.helper.js` | `8cfa2baf80c32d082f01076818bacb9bf0e2c7e7b456cd965e821e79f435b273` |
| `@nestjs/mapped-types/dist/omit-type.helper.js` | `fb29816a6e48429b1a1c0f74332492fda81fff911b141c32fe2ca5e5b9390627` |

先行映射提交时：所有 v6 真实 HTTP/DTO/配置 R、映射独立审查、生产实现与测试均未完成。
后续运行进度以第9节和[实施记录](http-implementation.md)为准；本节保留当时的待采证清单。
优先采H01/H02/H06/H07/H10/H12/H13，以确认默认状态码、primitive/null响应与校验/业务顺序，
再展开有界矩阵。不存在因这份草稿就授权改变原缺陷、状态规则或审核权限的结论。

## 9. 原 HTTP 运行补证与窄 URI 适配（2026-12-01，先于该适配代码）

先行映射提交 `0d7de5731011666a83a9fb8db8ff0a1a6455cf40` 后，固定 v6 导出/原锁构建
52源/133编译。原 3107 默认审核开启，专属 PG/Mongo 数据库，RustFS/MQ/ES/Graph关闭；
原 3108 为精确 `false` 配置，后续补证使用。没有以禁用的索引服务冒充真实 MQ/索引验收。

`tests/fixtures/contracts/v6/http/observed.json` 保存215次真实原HTTP，108×400、52×404、
47×200、6×201、2×500；manifest绑定原build与两个recipe，输入/响应raw bytes保留。
确认count为200 `text/html; charset=utf-8`数字文本；current无记录为200空bytes且无Content-Type；
三个新POST201、metadata-only无content、错误数组次序、root[]与非空数组、标签DTO→业务400
均有原记录。上传这里只验证缺file旧入口，真实上传由全链路验收覆盖。

另以 `http_uri_capture.py` 采集18次URI/优先级补证，归档 `http/uri.json` 与独立manifest。
这是原未修改应用的真实HTTP，非依赖mock；第一份采集保留.local，正式002在recipe格式检查后归档。

| 原 R 行为 | Python 最小适配落点 |
| --- | --- |
| 参数`a%2Fb`仍为一个参数，解码成`a/b`交PG，原500 | documents.transport仅对新v6路径保留raw参数段；review路由读取一次解码后的值，不能把ASGI已解码斜杠当多段404 |
| `%2531`只解码成`%31`，不重复解码成1 | 同一raw参数仅解码一次，保存在scope；不反复unquote |
| `%ZZ`/坏UTF8返回400 `Failed to decode param '<raw>'` | `validate_document_path(scope)`校验新路由参数，沿用BodyDecodingError/Bad Request响应 |
| 把PUT投到POST approve，坏参数仍先400；正常坏method仍404 | URI匹配/参数校验按新路径形状，不因method错误跳过 |
| 同时坏JSON与坏URI，JSON错误先返回 | app.transport在prepare_request_body之后、路由/DTO之前调用validate_document_path；normalize阶段不抛URI错误 |
| 静态`%72eviews`、`%74asks`、`%63urrent`、`%61rchive`不匹配；错误保留rawURL | 新路径静态段只做原大小写/单尾斜杠兼容，不解码静态名字；scope保留原raw路径供404文案 |

仅覆盖新增审核七路及archive/save-draft；旧路由匹配、全局JSON/form算法保持原已验收实现。
审核DTO接口声明后的真实行为RED为78failed/51passed，最小校验后129passed；另4个create标签
command RED与新URI真实DB/HTTP回放RED已保存。18URI已与真实Python PG/Mongo联合回放全匹配（连同133DTO/command共134passed）；
该轮阶段完整215回放及其他配置/故障矩阵尚待模块装配完成，不能把当时这些原证据数量写成Python全通过；后续完整回放结果见[HTTP实施记录](http-implementation.md)与[验收记录](acceptance.md)。

另以精确免审配置3108保存18个原HTTP至`http/no-review.json`，覆盖免审创建Published、
重复publish、正文PATCH、显式submit仍生效、审核中publish仍400、批准/归档/草稿/删除和历史。
原reviewerId前导零由PG回读为规范字符串，空审核名与null意见保留。无真实MQ/索引验收声明。

完整回放首轮另证：原GET无current返回Content-Length:0，而HEAD同入口不发送该header；
Starlette空Response默认添加0造成一项实际RED，需在该空HEAD响应去掉此header，保持GET原样。
免审测试也必须传原字符串`'false'`，不能误把ConfigService直接boolean false输入当关闭。

### 历史输入的 v6 再观测

原3109专用回归库逐项植入旧75请求的before-state，再发送完全相同的历史请求；
`http/regression/`绑定每个旧文件hash、原v6响应bytes及完整双库状态。
已变状态/错误为009、011、012、018、019、035、036、061、063，测试依据新原证据适应；
010重复Published PATCH的publishTime实际未变，不按猜测更新。原旧75文件保持不变。
另9项手写回归补证确认status:null改为新业务400、合法enum标签转业务400、status3不再产生
enum校验错误，以及form数字字符串仍400但enum列表增加3。测试输入、传输断言及未变字段仍保留。

主215顺序回放还暴露新审核查询的移植差异：经过多次查询后，PG通用计划可跳过空partial-index
结果上的text→bigint CAST，非法`a/b`变空200；原Node把参数按bigint绑定，在Bind阶段始终500。
此行为属于仓储参数边界，由审核仓储范围修复并单独证明；不能在HTTP层特判ID或停用prepared缓存。
审核仓储窄修后，251观测完整回放全部匹配；连同133 DTO为137passed/0skip/21.58秒，
4模块branch95.71%。这是限定范围通过，不是整版验收。

### 旧发布集成回归的 v6 衔接映射（先于衔接代码）

旧 `test_publish_http` 公共测试装配需要新 `require_approval/review` 依赖。该组明确选择 v6 原支持的
精确字符串 `false`，只隔离 directPublish/原 BSON codec/TypeORM save 竞态机制；不改变生产默认，
不对全部旧测试全局关审。默认开审与显式审核路径继续由新251及完整三管线证据覆盖。

| 历史范围 | v6 判定与证据方案 |
| --- | --- |
| v3 的32 HTTP/原双库 before | 用固定v6 Nest、真实PG/Mongo、免审重新发送完全相同输入；原Archived/未知状态发布的新结果以R为准，不强套旧400 |
| v4 的55 HTTP/原双库 before | 同样重采；保留所有raw内容/响应/新publisher wire，尤其Draft删除不再投清除、PATCH status变更改400 |
| v3两次 save 交错、BSON扩展值 | 补装配后重放未变直接发布边界；原竞态/codec金样保持，不因新审核流程删除断言 |
| 手写Published创建→标题PATCH→GET→删除 | 免审下create投索引，标题-only PATCH与GET无投递，只有正文输入才contentChanged；删除Published投清除；使用已归档v6 pipeline no-review及新观测对照 |

重采 harness 使用原 AppModule 和同 main 的 ValidationPipe，临时回环HTTP监听，原服务代码不改。
只在 Rabbit channel 边界替换确认成功的受控端口，使用原 ChannelWrapper JSON 编码采消息bytes；
明确这是实际HTTP/双库与受控消息边界证据，不冒充真实broker。整版真实broker由根pipeline证据承担。
目标仅我方独占 `knowledge_hub_legacy_v6_regression`，逐项重建指定原合成ID，不清共享资源。

2026-12-02发布衔接原R已补：32+55同before/request在固定Nest真实双库重采；受控channel保留原三路编码，
Archived可发布、Draft删除不清除、两种跨状态PATCH拒绝均由raw确定。四integration共107passed；
Search失败仍消耗UUID但不发自身消息，回放按三路槽位绑定，三路已发bytes均严格比较。
格式修正后的215重新采集及旧raw完整备份见[实施记录](http-implementation.md)，未改单个hash伪造证据。
