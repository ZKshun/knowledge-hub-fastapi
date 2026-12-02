# v7 文档 actor 与审核身份传递映射

2026-12-02，正式先行映射已先提交；第1–6节保留初稿S/候选身份，第7节记录后续有限原R与接口收敛，实施结果见[actor实施](actor-implementation.md)。**不是整版验收**。
固定原v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，比较原v6 `95917a30f695cb8df97e1f7f0060aeba033b50ab`。
v6已验收合并，活动v7从main `a9d9a55862e87528975fe3196a04bd644fda6c46` 创建，关联Issue #13。
这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原项目。
范围见[规格](spec.md)、[总映射](source-mapping.md)与[契约](../../contracts/v7.md)；
共享模型与签名见[接口映射](interface-mapping.md)，另参[身份存储](identity-storage-mapping.md)、[HTTP](http-mapping.md)、[密码/JWT](security-mapping.md)。
初稿提交时未导出、安装、构建、启动v7或写生产/测试代码；下列初始候选由后续第7节的原R收敛，不把整张预采矩阵泛称已通过。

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

## 6. 先行 actor R 矩阵（初稿，有限采证覆盖见第7节）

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

上述R应先固定v7源码/锁/compiled/recipe manifest，再分direct受控端口、真实专用PG/Mongo、真实HTTP+guard、最终真实三管线/CLI分层；原记录raw/JSON阶段必须区分，不以direct替代授权HTTP。初稿阶段未运行v7探针，后续实际有限R见第7节与实施记录，不能视为全部边界穷尽。此映射未发现不可调和的v1恢复冲突；actor仅改变目标元数据，仍复用既有接受的文档写入/恢复协议。


## 7. 固定原运行补证与 reviewer 保存列边界（先于 Python RED/实现）

先行映射48c65e96cc4fa5eb9b26eaab790d853156e57cf5提交后，固定原68source/181compiled构建完成。
统一静态门禁后以worker37、新PG/Mongo库knowledge_hub_legacy_v7_actor_002采得69个真实服务/双库观察与8个direct Controller参数转发；见[原actor证据](../../../tests/fixtures/contracts/v7/actor/README.md)。
原build/锁/关键源与实际TypeORM/pg/Mongoose/recipe hash、逐case原SQL/trace/log/before/after均归档。Publisher/parser/S3显式受控，不是HTTP/guard/DTO、真实MQ/对象或图证明。
001候选的7个upload因采集器parser端口形状错误无效，原raw/数据库保留.local；修正后全静态再过、用_002全量重采，未覆写期望。

实际确认：create nullish fallback与显式覆盖独立；PATCH updateBy省略/undefined才用actor，null清空、空串进入PG失败；actor数字0在create可保存0、在PATCH不触发fallback，字符串0触发。数字类型是direct-DI边界，正常AuthUser仍来源PG字符串。
Controller realName缺失/null回username、空name保留；ReviewService reviewer省参/undefined由TypeORM跳过列，null真正清空、空name保留，不再补v6审核员。
两个真实受控并发样本在service已读pending、TypeORM save自身重读前写入另一个reviewer；undefined最终保留并发新值，证明复制旧review字段不能代替跳过列。
Review先写身份/结果后，doc404/第二save错误/Mongo错误不会撤销已提交review；publisher失败仍按源safe边界返回成功。原已有v1可靠性差异单独保留。

最小目标接口收敛为ReviewService.approve/reject的reviewer参数默认复用core.json_values.UNDEFINED（object宽入口表示JS省参，不是新业务默认）；正常HTTP仍传Actor派生字符串。
ReviewStore.save_review(current,target,*,provided_fields:frozenset[str]|None=None)候选只为原undefined跳过列：None保留旧完整save；显式集合排除未定义reviewer列，UPDATE diff与缺行INSERT均不得提交这些列。
ReviewRecord读模型的nullable列不改；不得仅把undefined换成旧值后全量save，否则覆盖并发值。新增kwargs不增加查询、锁、事务、补偿或其他store行为；后续先针对原R取得有效RED再实现。

### 7.1 数值 actor ID 的绑定阶段（先于限定修复）

原69真实R中create-numeric-zero-user-id成功且三个audit列均为字符串`0`；同值PATCH不触发fallback。原pg8.22 `lib/utils.js::prepareValue`对number最后走`val.toString()`，再由PG BIGINT解析；Python现有bigint helper有意以text参数保留PG错误阶段，直接将int送asyncpg text bind会提前失败。新真实回放001已形成有效RED：该case原成功/Python `expected str, got int`；不修改原fixture。
最小适配仅create的actor fallback数值先按既有`js_string`转换为原pg文本，覆盖Number规则而非0特判；显式DTO及共享BIGINT helper不变。PATCH仍先用原actor ID作JS truthiness判断，不能把数字0先变成真值字符串0。正常AuthUser的user_id仍是PG字符串；此处只保留已采direct-DI宽值边界，不放宽HTTP DTO。

完整result后续RED进一步澄清：同一create数字0的原首次返回及publisher保持number0，只有真实PG读回是string0；上述服务层初步转换不能保留此类型，已被该RED否定。最终最小落点收敛为`documents/storage_models.py::_bigint`的PG绑定，先使用既有`js_string`处理Number再调用不变的共享`bigint_parameter`；业务Document与返回/publisher保留raw值，既有str/None行为不变。仅此窄helper获授权，不放宽通用文本字段或HTTP DTO；完整result必须逐类型比较，不能把number/string统一后冒充通过。

### 7.2 历史review回归的身份列衔接（先于测试修改）

旧`test_v6_review_service_storage.py`与interleavings联合70项首次为28失败/42通过，28处均仅原已保存review的reviewer_name从v6默认审核员变为v7显式null；其前序结果、SQL调用顺序、post-Mongo、publisher与日志断言已通过。新原69R中approve-null-name/reject-null-name明确实际保存null，省参undefined另由保存mask验证，不修改旧golden。
旧integration仅对approve/reject、输入reviewerName省略或null、且原after该review_result非null（证明实际经过review保存）的期望深拷贝映射该单列为新R值；拒绝/PG错误/未保存行不改。其他所有列、时间窗口、查询/副作用顺序、无journal与rawBSON断言保留。对应unit旧默认/假store仅接同一已证语义与provided_fields，不删除phase/cancellation断言。

### 7.3 独审 truthy Number actor 的原补证与注入落点

独审先以固定原真实PG证明actor ID=1时PATCH成功、首次result.updateBy为number1而PG读回string1；Python原把actor注入UpdateDocumentCommand后经通用_text拒绝。随后新`actor_number_capture.cjs`复用原冻结guard，在完整Ruff537/check/mypy216通过后正式新001补采两例：1保持上述行为；1.5先到PG后22P02，原元数据保旧值。见[Number补证](../../../tests/fixtures/contracts/v7/actor/number/README.md)，原69字节不改。Mongo和publisher在该补证受控，不冒充真实Mongo/HTTP/消息证明。
两条正式新测试均有效RED：1先被_text拒绝，1.5先被command的scalar检查拒绝，均早于原PG阶段。最小修复只在transform内先完成原DTO `_metadata`，再在update_by未提供且原actor ID truthy时替换目标update_by为raw值；provided_fields同时加入该audit字段。通用command/_text与其他DTO字段不放宽；PG绑定沿§7.1转换，数字0仍不触发PATCH fallback，首次response/publisher与后续DB read类型分别验证。

## 8. 五个历史HTTP/存储回归的真实身份衔接（先于测试修改）

v7所有document路由新增guard，原未带token的历史请求会先401；旧fixture保留历史v2/v3/v4及已接受v6状态适应事实，不把它们改写为v7原采证。新授权上下文只用于继续验证未改变的发布/隐私/上传/恢复；当前v7完整HTTP由HTTP专题原438矩阵承接。

| C唯一测试所有权 | 最小身份上下文与保留断言 |
| --- | --- |
| `tests/integration/test_uvicorn_privacy.py` | 保留无数据库显式store注入边界，使用已有UnitIdentityStore及真实JWT/真实guard；不覆写dependency、authenticate_request或request.actor。仍真实TCP验证500隐私与无重抛日志 |
| `tests/integration/pipeline/test_publish_http.py` | 真实PG/Mongo原seed后使用现迁移真实kh_user/kh_role/kh_user_role的reviewer，实际HTTP login；真实PostgresIdentityStore/JWT，保护原PUT/删除/PG→Mongo顺序、rawBSON及v1恢复边界 |
| `tests/integration/pipeline/test_publish_v4_http.py` | 同上，保留受控Rabbit确认的原三路消息bytes/属性/UUID（不改称broker）；4个PATCH中仅两个200且实际保存的隐式updateBy按本版已R actor fallback改response/PG期望，原两个400状态拒绝先于audit、PG审计不变；其他字段、无hook和正文version保持 |
| `tests/e2e/test_document_lifecycle.py` | 实际seed reviewer登录，原createBy显式值继续覆盖，authorId缺省新增reviewer fallback，PATCH更新身份按R；保留全部CRUD/版本/发布时间/删除/双库断言 |
| `tests/e2e/test_upload_lifecycle.py` | 同一真实三表身份/login；只对原upload/detail中nullish author/createBy/updateBy按69R的upload fallback投影，显式meta字段不改。原所有文件hash/解析正文/UTF16/对象mime/对象留存、双库计数/journal/失败恢复断言保留 |

唯一新增helper `tests/support/v7_storage_identity.py`：对已有显式迁移的专用schema核seed reviewer与角色/link，构造或复用实际IdentityServices、登录并设置client Bearer。身份查询不得被笼统忽略：旧publication SQL oracle先明确核验身份查用户→查角色两条SELECT及绑定reviewer ID，再仅投影这段已核前缀，旧完整业务SQL序列保持；login在业务trace注册前执行。
不改B契约helper、旧golden/消息bytes、生产或旧v5通用helper，不关闭guard/伪造current_user，不占图/ES。两个E2E仍分别为实际HTTP+双库与实际HTTP+三存储，不冒称完整三管线端到端。

### 8.1 共享发布app的另外两个历史调用方（先于测试修改）

完整v7 suite001运行中发现另外11个失败参数：`tests/integration/pipeline/test_publish_bson_boundaries.py`的9个BSON/Date参数，以及`test_publish_interleavings.py`的patch/delete两参数。两文件都导入本节已接真实身份的`test_publish_http.publish_app`，却仍自行构造未带Bearer的普通httpx client，因原v7 guard先401而尚未到BSON读取、reader或保存interleave hook；不是已证这些生产分支回归。

在不改实际文件、生产或旧golden的前提下，用.local诊断直接调用原code/patch/delete三个测试函数：普通client三例实际401并触发原期望200断言；仅在诊断进程把client换为既有真实三表seed reviewer HTTP登录/JWT helper后，三个函数的全部原HTTP/BSON内容、reader TypeError/零RAG调用/codec隔离、middle-state/PG/Mongo/publisher断言完成。实际**6 passed / 0skip / 6.13秒**（3基线+3带身份），四个实际测试/helper文件SHA前后相同；不是正式11参数已经修复的结论，亦不推断仍在运行的完整suite001只有这一组问题。

最小衔接仅上述两文件复用`tests.support.v7_storage_identity.authenticated_storage_client(app,storage,...)`；BSON明确保留`raise_app_exceptions=False`。原全部assert、source/provenance校验、9个原BSON观察、reader/保存竞争及已接受v6直接发布false语义不变，不修改共享app来绕guard，也不把401纳入成功期望。
上述映射先行追加时仅改文档，实际测试保持冻结；root完整001结束后才授权两处client替换。实际改动仅import及client上下文，BSON保留`raise_app_exceptions=False`，两个文件全部原assert AST（10条/3条）及provenance原样不变，生产/旧golden未改。

正式仅运行这两文件联合**12 passed / 0skip / 7.93秒（9 BSON +1 provenance +2 interleave）**，原始日志`.local/v7-linked-publish-formal-001.log`、独立basetemp001、NO_PROXY和专用PG/Mongo开关。before/after SHA与完整assert AST审计见`.local/v7-linked-publish-fix-audit.json`；Ruff format/check两文件通过，未触ES/图、未重复此前已通过的五文件111范围。原完整001失败、本次6项诊断和正式12项分别保留；这组修复不关闭root另查的D039 E2E失败，后续完整套件/CI另核最终路径。
