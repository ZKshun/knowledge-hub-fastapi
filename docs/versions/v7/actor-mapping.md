# v7 文档 actor 与审核身份传递映射

2026-12-02，正式先行映射阶段；所有行为结论为固定源S/当前Python对照，**没有v7 R或实现验收**。
固定原v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，比较原v6 `95917a30f695cb8df97e1f7f0060aeba033b50ab`。
v6已验收合并，活动v7从main `a9d9a55862e87528975fe3196a04bd644fda6c46` 创建，关联Issue #13。
这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原项目。
范围见[规格](spec.md)、[总映射](source-mapping.md)与[契约](../../contracts/v7.md)；
共享模型与签名见[接口映射](interface-mapping.md)，另参[身份存储](identity-storage-mapping.md)、[HTTP](http-mapping.md)、[密码/JWT](security-mapping.md)。
本阶段未导出、安装、构建、启动v7或写生产/测试代码；下列Python签名仍为候选，待原R后收敛。

## 1. 固定源与最小影响

缩写 C=`src/document/document.controller.ts`、D=`document.service.ts`、R=`document-review.service.ts`，行号属于固定v7 blob。create/update/upload DTO相对v6 **零Git diff**；ReviewDecisionDTO删除两个身份字段。MQ/pipeline/reader/Graph、解析器、S3客户端没有本版对应源增量，不将actor下沉为worker前置条件。

| 路径 | SHA256（Git原blob） |
| --- | --- |
| src/document/document.controller.ts | eff9f09f3876e83c695852c35f6e23a8a8e4aa66cad2f0cbf7a1294a794f0093 |
| src/document/document.service.ts | bb760061678e5a29da73c193a6aef26d0c4778a95874b7e20eeed4e5577a8d3e |
| src/document/document-review.service.ts | 2e7bd566589636b1b638284f31fe99d01db9e01bdaf4d1f136be97511f1c3e07 |
| src/document/dto/review.dto.ts | f855d11bb00fec12100867ae69aa95799d2925abc50d95fb26230a19b02b9b64 |
| src/auth/auth-user.interface.ts | 6bdc942bca112e6d8877dcbeba6684a98e9014ad33409c9ac58a900f61e3ca35 |
| src/auth/decorators/current-user.decorator.ts | e6c0ae7fc9414c741f1e60160cf3e9379ae42688b92846a0d8a0fa04b0078da1 |

AuthUser源六字段：userId、username、realName?、email?、avatar?、roles；CurrentUser decorator仅返回request.user（decorator L5–9）。JWT策略实时buildAuthUser的读库结果才是controller actor，不能以token内username/roles直接替代当前数据库身份；详细认证由其他专题负责。

## 2. 操作、fallback与失败位置（S）

| 操作 | 原顺序/身份规则 | 当前Python最小候选增量 |
| --- | --- | --- |
| POST create，C38–39/D67–125 | 先status/审核政策检查→生成ID/正文统计→Mongo create→PG entity/save。authorId=`dto.authorId ?? actor?.userId`；createBy、updateBy都=`dto.createBy ?? actor?.userId`。审计fallback是在PG entity构建处，不在DTO认证前写入 | documents.router取得本request actor后传create_document；service在构建Document时按nullish分别补author_id、create_by/update_by。不要修改CreateCommand对外DTO，也不要把ID合法性提前做Pythonint校验 |
| upload，C49–57/D453–522 | 认证通过之后原file检查/解码/支持格式/parse→可选S3上传→create({...meta,status:Draft},actor)。author/createBy规则由create复用；不单独再补一份不同行为 | ingestion.router→upload_and_create_document显式透传actor→create_document；parser/storage及DocumentServices不保存“当前actor”全局状态 |
| PATCH，C155–162/D220–310 | PG查未删doc→原状态检查→可选Mongo正文/摘要写→逐字段覆盖。`dto.updateBy !== undefined`用原值（含null/空串）；仅undefined且`actor?.userId`真值时补actor。最后save→rawMongo finalContent→原三路同步 | update_document仅此接口接actor；以changes键存在性判断update_by，不用get/or取代。actor fallback形成元数据目标，仍走已有MutationWriter/metadata_check/journal/CAS/postread，不改旧v1恢复协议 |
| approve，C119–129/R94–118 | Roles与DTO后，controller传taskId,user.userId,`user.realName ?? user.username`,comment。service查pending→写reviewResult/身份/comment/reviewedAt并save→查doc→保存Published/publishTime→Mongo→safePublish | reviews.router从actor生成两个reviewer参数；ReviewService.approve去掉v6身份默认值，直接赋值，既有分步仓储顺序保持 |
| reject，C135–145/R122–146 | controller comment??''；reviewer身份同approve。service先JS trim判空→查pending→review save（trim comment）→doc read/save Draft | 同上，但reject参数顺序仍review_id,review_comment,reviewer_id,reviewer_name；不移除先判空边界 |
| publish/archive/save-draft/delete/submit等 | C对这些调用没有传actor；它们不因新登录用户自动更新author/createBy/updateBy。approve/reject的新身份写review行，不顺便重写Document.updateBy | 不给其余service/store/publisher/orchestrator端口追加actor，不在通用PG save hook里自动stamp |

### 必须区分的空值

- create的 `??`：缺省/null才fallback，`''`、空白字符串、字符串`'0'`均保留；不能用Python `or`覆盖客户端显式值。显式authorId与createBy可以分别指向不同用户；没有强制与当前登录用户相等的源规则。
- PATCH的 `!== undefined`：显式updateBy:null是清空，不fallback；空串也保留到PG边界。未给updateBy才看actor.userId真值。正常HTTP AuthUser.userId来自PG canonical字符串，`'0'`依然JS真值；不能把数字转换/strip当truthiness。非法/空身份字符串如进入PG，其失败阶段沿原顺序，不提前挪到Mongo前。
- reviewer显示名 `realName ?? username`：realName缺省/null回username，空串保留空串；不能使用`real_name or username`。
- R只把两个reviewer参数从可选TS改为必需TS并直接赋值，删除v6 `?? null`/`?? '审核员'`。**TS必需参数不是JS运行时校验**：direct调用省参/显式undefined/null如何被TypeORM保存，须R补证，不能伪称编译注解已经证明Python应提前TypeError；也不能为保旧v6golden继续套旧默认“审核员”。

## 3. 候选公开端口（与共享接口映射统一，原R后冻结）

身份公开模型建议放 `modules/identity/models.py` 的 `AuthUser`（与源六字段同形），HTTP dependency返回当前request的AuthUser。documents/ingestion只依赖该公开模型或只读Actor结构协议，不依赖AuthService、JWT库、FastAPI Request；不再创建第二份同字段DTO。模型落点由共享接口映射统一，本阶段不创建生产模型。

- `create_document(command, *, ...原必需store/ids/clock/publisher/require_approval..., actor: AuthUser | None = None)`；源create actor可选，非HTTP直接调用可保源缺actor行为。正常HTTP认证必须取到actor，不能以None/匿名actor绕过guard。
- `update_document(document_id, command, *, ...原依赖..., actor: AuthUser | None = None)`；保留原command.changes及provided_fields键存在性。候选先在transform构建effective metadata changes，不把auth读库放入锁/journal/CAS，也不让注入update_by变成正文provided标记或触发新Mongo写。
- `upload_and_create_document(file, meta, *, parser, storage, documents, actor: AuthUser | None = None)`；只负责透传，不改parse/upload/create先后。
- `ReviewService.approve(review_id, reviewer_id: str, reviewer_name: str, review_comment: str | None = None)` 与 `reject(review_id, review_comment: str, reviewer_id: str, reviewer_name: str)` 是正常认证端口候选；direct undefined/null的可达合同留R门禁再定原undefined表示，不能由此映射候选擅自收紧。
- `ReviewDecisionRequest`只保留review_comment；原body reviewerId/reviewerName变unknown字段400，不是静默忽略。domain reviewer_id/name参数仍存在，来自controller actor；ReviewRecord持久化可空类型和旧已存在NULL记录不因为新的调用方TS必需而改DDL/回填。
- 原 `DocumentMetadataStore` 三端口、DocumentStore mutate/soft_delete、ReviewStore、三路publisher、worker、恢复端口保持；不额外引入actor数据库事务、journal表或audit middleware。

## 4. 状态/授权边界

所有既有document HTTP默认JWT；仅tasks、pending-count、approve、reject加ADMIN/REVIEWER角色（以及auth/reviewer-ids）。create/upload/PATCH并非只能本人或作者调用；普通用户对他人文档的源行为待HTTP R确认，不自行添加ownership过滤。前述身份fallback允许显式作者/审计ID，不能借安全最佳实践强制覆盖。

Guard与JSON/URI/DTO/multipart的真实优先级必须由固定Nest HTTP R确定。此映射不假定FastAPI dependency可以无条件复刻Nest guards的阶段；也不把缺/坏token与数据库用户缺失全部统一401（源JwtAuthGuard可原样抛出非空err）。

## 5. 受影响既有测试的最小迁移

| 现有范围 | v7应保留/另采的新变化 |
| --- | --- |
| unit/documents create/update +v6 flow187/181、storage28、gates/recovery | 先保留未改存储/状态/取消/confirm断言。direct actor=None与actor注入各由原v7采证；增加缺省/null/显式ID fallback矩阵，不改原v6golden。metadata-only空PATCH有actor时会更新update_by，要由新源观测说明，不能靠全局关actor留住旧结果 |
| unit/ingestion与真实upload | 继续保留解析/UTF16/body/title/先S3再create、失败对象留存、双库补偿。只增加actor经router/service/create贯通与meta显式覆盖；不把parse/store改成身份业务 |
| unit/reviews test_v6_schemas的身份字段用例 | v6 body三字段接受是历史事实；v7只comment，两个身份键的错误数组/先后由新原HTTP捕获。纯历史fixture不改成v7golden |
| review direct/真实PG 63与主HTTP251+旧75/发布87 | 默认reviewer的旧输出需新的v7直接/授权HTTP采证。持久化部分提交、rawBSON、caller requestID、异常吞吐、TypeORM save与v1恢复保留；不能因身份变化删掉DB失败与journal断言 |
| v6与旧生命周期/HTTP E2E | 不带token的旧请求原v7应先单独真实观测；同时增加有明确合成actor/token的授权重放，区分“原body/input”与新增Authorization上下文。不能全局bypass认证或加生产旧模式，不能因401掩盖原DTO/双库回归。旧原fixture保留，新的ID/审计字段变化单独记录 |
| historical v3/v4/v5 messages及pipeline unit/integration | 非HTTP消费未改，无需token/actor；真实消费者及旧消息bytes回放继续保留。新HTTP producer三路snapshot若出现author_id变化按已保存doc反映，不改消息schema或给actor独立消息字段 |
| 正式CLI | 未来v7 CLI应真实register/login/token→文档→审核。角色种子/测试用户与token生成由identity fixture负责，不能继续靠客户端reviewerId冒充审核员；仍用回环合成模型与独立数据 |

## 6. 必须先运行的 actor R 矩阵（当前全部未运行）

| R | 有界输入/故障 | 必须捕获与门禁 |
| --- | --- | --- |
| A01 | create actor有/无，authorId与createBy各missing/null/显式不同ID/空串/空白/'0' | 两字段独立fallback，updateBy跟createBy，完整PG/Mongo/response/三消息；状态政策拒绝仍在ID/Mongo之前 |
| A02 | create非法actor/显式ID导致PG cast失败、PGsave失败 | 已Mongo写后的阶段及源补偿；Python保持既有D011/D019接受恢复，不提前校验/新建review事务 |
| A03 | upload meta字段missing/明确字符串覆盖；multipart值'null'与真正missing区别 | HTTP通过JWT、parse→S3→create(actor) trace；parse/S3/create失败各对象与双库残留，不改parser/S3源码 |
| A04 | PATCH updateBy missing/null/空串/显式其他ID；actor不同/同旧updateBy/无actor/空userId | 原undefined与null/真值，空PATCH是否PG更新/updated_at、Mongo version/无正文写；正常HTTP actor来自DB，额外宽值作为directDI边界单独标记 |
| A05 | 状态0/1/2/3/raw9 + actor fallback，正文/标题/null/summary-only | 原metadata_check优先级、不让audit注入改变PendingReview禁编辑或正文provided_fields；postread失败仍不回滚已提交PG |
| A06 | approve/reject actor realName非空/空/null/缺省，username空/正常；comment缺/null/空白/Unicode空白 | reviewerId取actor、name仅nullishfallback；DTO原body reviewer键拒绝，原review save→doc read/save→Mongo/MQ顺序与局部失败残留 |
| A07 | direct approve/reject省略/undefined/null reviewer参数、已有reviewer字段 | TS必需与JS实际运行分开，保存忽略undefined/写null/保旧值等必须由固定TypeORM R判定，不沿v6默认值猜测 |
| A08 | 无token/坏token/USER/ADMIN/REVIEWER + body旧身份键/坏JSON/坏URI/空reject | parser、guard、roles、DTO、service的真实先后；授权通过不能被测试身份stub代替，角色覆盖只按固定五路 |
| A09 | 同actor并发、不同actor更新同文档；PATCHcancel/recover、delete重启恢复 | 保留原正常hook及D011 journal/CAS/fence取消规则，不重放新消息/actor，不缓存request actor至全局或recovery |
| A10 | publish/archive/save-draft/submit/approve/reject后Document.audit字段 | 只有create/upload/PATCH新增actor，其他正常流程不擅自盖updateBy；review行身份与文档audit字段分别对照 |

上述R应先固定v7源码/锁/compiled/recipe manifest，再分direct受控端口、真实专用PG/Mongo、真实HTTP+guard、最终真实三管线/CLI分层；原记录raw/JSON阶段必须区分，不以direct替代授权HTTP。本阶段没有运行以上任一v7探针。此映射未发现不可调和的v1恢复冲突；actor仅改变目标元数据，仍复用既有接受的文档写入/恢复协议。
