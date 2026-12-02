# v7 HTTP、认证顺序与 DTO 映射

2026-12-02，**原证据与实现已冻结，最终限定374项/438步HTTP通过，独审C0/I0/M0，旧HTTP衔接进行中**。先行映射提交 `48c65e96cc4fa5eb9b26eaab790d853156e57cf5`，随后才导出/构建/采证；[PR14](https://github.com/ZKshun/knowledge-hub-fastapi/pull/14) 关联 [Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13)。v6 已通过 [PR12](https://github.com/ZKshun/knowledge-hub-fastapi/pull/12) 合并；Python v7 从已验收 main `a9d9a55862e87528975fe3196a04bd644fda6c46` 创建。
固定原 v7：`84bc6b1054354b3b5bdff9a24e11f82fdbf07160`；比较 v6：
`95917a30f695cb8df97e1f7f0060aeba033b50ab`。遵循：**移植不是重写，不顺便优化；先映射再代码；不确定先查原项目**。

本专题覆盖 R7.1/R7.2 的 auth HTTP、守卫与 DTO，R7.5 的身份输入、R7.6 的审核员入口，以及 R7.7 的历史 HTTP 衔接。
导航：[规格](spec.md)、[总映射](source-mapping.md)、[共享接口](interface-mapping.md)、[身份存储](identity-storage-mapping.md)、[文档 actor](actor-mapping.md)、[密码/JWT](security-mapping.md)、[契约](../../contracts/v7.md)、[计划](../../superpowers/plans/2026-12-02-v7.md)。

## 1. 证据标记与边界

- **S**：用 `git show <固定 SHA>:<路径>` 只读核验的应用源码/锁。下文原行号均指固定 Git blob，不指参考仓库工作分支。
- **D**：只读已存在 `.local/legacy-v6/node_modules` 的依赖源码。已比对 v6/v7 锁定相同 Nest 11.1.28、class-validator 0.15.1、class-transformer 0.5.1、validator 13.15.35、Express 5.2.1、router 2.2.0；D 是源码推导，不是 v7 运行记录。正式 v7 导出安装后仍须重核依赖文件。
- **R**：先行映射后原锁构建 68 源/181 编译，Node22.23.2；默认审核真实 HTTP 405 项、精确 false 免审 19 项，直接 ValidationPipe 151 项及 Passport Bearer 25 项已归档。具体输入/输出/文件指纹见[HTTP 证据](../../../tests/fixtures/contracts/v7/http/README.md)。直接 SDK 不是 HTTP；下方原计划的未覆盖项仍明确待证，不能把样本数视为全部分支验收。
- 固定源盘点由[总映射](source-mapping.md)聚合；密码/JWT原语的完整选型与采证见[原语映射](security-mapping.md)，本专题不预设 Python SDK 默认等价。已独审本地 HTTP 草稿 C0/I0/M0，本次转正式保留其全部源/依赖指纹；草稿审查不能替代后续 R。
- 没有 logout、令牌撤销表、作者所有权检查或按角色过滤文档列表；不能从接口注释或路线图补出这些功能。

## 2. 路由总表：5 个 auth + 16 个 documents

`A` = `src/auth/auth.controller.ts`，`C` = `src/document/document.controller.ts`。
表内成功状态为 S 无 `@HttpCode` 覆盖 + D `RouterResponseController.getStatusByMethod` 推导（POST 201，其余 200），原先待 R 的响应头、body、HEAD 已由第 11 节逐路由观测确认。
`J` = 必须经 JWT strategy 建立数据库当前用户；`J+R` = 再要求给定角色任一命中。

| # | 方法与路径 | 原访问条件 | 输入 / 当前用户用途 | 默认成功状态 | 源行 |
| --- | --- | --- | --- | --- | --- |
| A1 | POST `/auth/register` | Public | RegisterDto；无 actor | 201 | A14–18 |
| A2 | POST `/auth/login` | Public | LoginDto；无 actor | 201 | A20–24 |
| A3 | POST `/auth/refresh` | Public | RefreshTokenDto.refreshToken | 201 | A26–30 |
| A4 | GET `/auth/me` | J | user.userId → getMe，再次读库 | 200 | A32–35 |
| A5 | GET `/auth/reviewer-ids` | J+R：ADMIN 或 REVIEWER | 无 DTO；返回 reviewer 用户 ID 数组 | 200 | A37–41 |
| D1 | POST `/documents` | J | CreateDocumentDto + actor | 201 | C37–41 |
| D2 | POST `/documents/upload/parse` | J | file + UploadParseDto + actor | 201 | C43–58 |
| D3 | GET `/documents/reviews/tasks` | J+R：REVIEWER 或 ADMIN | QueryReviewTasksDto | 200 | C61–66 |
| D4 | GET `/documents/reviews/tasks/pending-count` | J+R：REVIEWER 或 ADMIN | 无 DTO | 200 | C68–73 |
| D5 | GET `/documents` | J | QueryDocumentDto；不加入 actor 条件 | 200 | C75–79 |
| D6 | PUT `/documents/:id/publish` | J | 原始字符串 id；不向 service 传 actor | 200 | C81–85 |
| D7 | PUT `/documents/:id/archive` | J | 同上 | 200 | C87–91 |
| D8 | PUT `/documents/:id/save-draft` | J | 同上 | 200 | C93–97 |
| D9 | POST `/documents/:id/reviews/submit` | J | 同上 | 201 | C99–103 |
| D10 | GET `/documents/:id/reviews/current` | J | 同上 | 200 | C105–109 |
| D11 | GET `/documents/:id/reviews/history` | J | 同上 | 200 | C111–115 |
| D12 | POST `/documents/reviews/tasks/:taskId/approve` | J+R：REVIEWER 或 ADMIN | ReviewDecisionDto；审核人来自 user | 201 | C117–131 |
| D13 | POST `/documents/reviews/tasks/:taskId/reject` | J+R：REVIEWER 或 ADMIN | 同上，comment 缺失/null 传 `''` | 201 | C133–147 |
| D14 | GET `/documents/:id` | J | 原始字符串 id；不加入 actor 条件 | 200 | C149–153 |
| D15 | PATCH `/documents/:id` | J | UpdateDocumentDto + actor | 200 | C155–163 |
| D16 | DELETE `/documents/:id` | J | 原始字符串 id；不向 service 传 actor | 200 | C165–169 |

总共只有 **5 个操作**有 Roles metadata。不能把“审核相关接口”的源注释扩大为 D9–D11 也要求审核角色。
RolesGuard 是 `requiredRoles.some(role => user.roles.includes(role))`，没有额外 ADMIN 超级通行分支。
非受限文档操作即使登录用户 roles 为空也不因此拒绝；原 `route-empty-*` 已实测这一边界。

原 `GET /` 在 `src/app.controller.ts:9–13` 新加 Public，`AppService` 仍返回 `Hello World!`。
现 Python factory 没有该路由；`docs/versions/v1/spec.md` 的 API 范围只交付五个 `/documents`，
`decisions.md` 未找到单独写明排除 demo root 的决定。**此处仅记录源旁证，不因新增 Public 元数据默增 demo API**；
本版沿既有文档 API 范围继续排除，由[总映射](source-mapping.md)统一说明；不声称存在一个未找到的专门 D 决定。它也不是新 health API。

## 3. 守卫、异常与执行顺序

### 3.1 应用源码确定的认证语义（S）

`AuthModule` 按 JwtAuthGuard、RolesGuard 顺序注册两个 APP_GUARD。JwtAuthGuard 使用 handler/class
`getAllAndOverride('isPublic', ...)`；truthy 即放行，不解析 Authorization。公开接口即使带坏 token，也不应先做 JWT 校验（原 Public 坏 Authorization 请求已在第 11 节实测）。
RolesGuard 无 requirements/空 requirements 则放行；有 requirements 且无 user.roles/空 roles 或无任一命中，抛 ForbiddenException `权限不足`。

JwtStrategy 使用 Bearer extractor，`ignoreExpiration: false`；`payload.type !== 'access'` 抛
UnauthorizedException `无效的 access token`，否则 `buildAuthUser(payload.sub)`。AuthUser 类型注解不是 payload 运行时 schema；
不能提前把 sub 强制成非空字符串、拒绝数组/数字或补 JWT username/roles 作为可信用户快照。
尤其 **payload.sub 缺失/null 被 TypeORM 忽略 id 条件**已由 A 实库与本 HTTP 证据确认；原角色查询仍用 raw sub，不按 Python 类型猜。

`jwt-auth.guard.ts:41–44` 实际为 `if (err || !user) throw err ?? UnauthorizedException('未登录或 token 已失效')`。
源码注释“统一 401”不准确：非空 err 原样抛出。用户查不到的 404、禁用的 401、数据库错误的 500 可能跨 guard 保留，
原 `bearer-*` 已证不能 blanket catch 变成 401：缺用户 404、坏 BIGINT 500 原样到异常层。Passport 的 info 不被转发；缺/坏签名/过期 token 为 401 `未登录或 token 已失效`，refresh 当 access 为 401 `无效的 access token`。

`buildAuthUser` 每次查未软删用户、判断 `status === 1`、查询启用 role code。`GET /auth/me` 已通过 strategy 读一次，
controller 再 `getMe(user.userId)` 读一次；不能为了减少查询合并。`reviewer-ids` 的权限允许 ADMIN，但返回查询只包含 ROLE_REVIEWER
关系；不得把 ADMIN-only 用户自动加入数组。用户名/角色读取、JWT expiry 与密码原语的完整行为见根盘点。

### 3.2 框架源码可推导的阶段（D，交叉错误 R 收敛见第 11 节）

```text
请求 → Express 全局 JSON/urlencoded parser
     → 路由匹配与 captured parameter decodeURIComponent
     → JwtAuthGuard → RolesGuard
     → interceptor（upload 的 multer.single(file) 在此）
     → 参数 pipes / ValidationPipe → controller → application service
     → Nest response / exception filter
```

依据：NestApplication.init 先 registerParserMiddleware 再 registerRouter；router/layer.js matcher decodeParam；
RouterExecutionContext.create 先 await fnCanActivate，再进入 interceptors，内部 handler 才 await fnApplyPipes；
GuardsConsumer.for-of 顺序 await；FileInterceptor 先完成 multer 再 next.handle。
同一个 handler 的参数处理使用 `Promise.all(paramsOptions.map(resolveParamValue))`，不能将 TS 参数声明顺序当成多项失败的固定优先级。
CurrentUser 属于 custom decorator；当前 ValidationPipe 未开启 validateCustomDecorators，不能对 AuthUser 注解新增自动 body 型校验。

先行计划的最小交叉（本轮 R 见第 11 节）：坏 JSON + 无 token；坏 URI + 无 token；合法 JSON/坏 DTO + 无 token；
USER + 受限 route + 坏 DTO；REVIEWER + 坏 DTO；无 token + 坏 multipart/超限文件；有 token + 同坏 multipart。
未知 route/错误 method 不应凭“全局守卫”就推断 401：Nest guard 属于匹配路由的执行包装，Express 404/OPTIONS/HEAD 行为要 R。
同理 URI 匹配阶段可能在 method 不符时先报 URIError；现 v6 已有这个契约，不能挪进 JWT 之后。

## 4. DTO 精确边界与错误顺序

main.ts 保持 `ValidationPipe({whitelist:true, transform:true, forbidNonWhitelisted:true})`。
D：ValidationPipe 内部 `forbidUnknownValues:false`，没有 `enableImplicitConversion:true`；普通 `@IsString` 不代表任意数字转字符串。
IsOptional 仅 null/undefined 跳过其字段其他 validator；空字符串、false、0 不跳过。
ValidationExecutor 先 whitelist 收集未知属性，再遍历元数据字段；不能把 Pydantic 的默认错误列表直接当原输出。

| DTO | S 字段与装饰器 | 需保留 / R 焦点 |
| --- | --- | --- |
| LoginDto | username `IsString`；password `IsString` | 都必填；没有 MinLength/IsNotEmpty/trim；空字符串过 DTO 后仍可能凭据失败 |
| RegisterDto | username `IsString`；password `IsString` + `MinLength(6)`；email `IsOptional` + `IsEmail()`；realName `IsOptional` + `IsString` | username 可空；password 非字符串同时触发两个 validator 的最终顺序待 R；email 无额外 IsString，不能多加一条错误 |
| RefreshTokenDto | refreshToken `IsString` | 空字符串过 DTO 后进入 verify；缺/null/number 的 400 列表待 R |
| ReviewDecisionDto | 仅 reviewComment `IsOptional` + `IsString` | **reviewerId/reviewerName 已删除**；即使 null 也属未知属性，不静默丢弃；approve 可空，reject 的 trim 非空要求在 service |
| CreateDocumentDto | title/content 必填 IsString；summary/categoryId/teamId/authorId/coverImage/tags/remark/createBy optional string；status optional IsEnum(DocumentStatus)；isPublic optional boolean | 文件与 v6 同字节，继续原 numeric enum / enum label 接受宽度；不增加作者绑定校验 |
| UpdateDocumentDto | PartialType(OmitType(CreateDocumentDto, ['createBy'])) + optional string updateBy | 文件与 v6 同字节；保留 missing/null 区别和原错误顺序，actor 只在 service 做默认 |
| QueryDocumentDto | title/categoryId/teamId/authorId optional string；status optional Type(Number)/IsInt；page optional Type(Number)/IsInt/Min(1)=1；pageSize 再 Max(100)=20 | 文件与 v6 同字节；status 不加 IsEnum；重复/nested/query unknown 已有旧证据，新认证前置后重新确认 |
| QueryReviewTasksDto | status optional IsString；page/pageSize 同上 | TS status union 不是 enum validator；未知字符串仍可进 service；默认/查询转换规则不变 |
| UploadParseDto | categoryId/teamId/authorId/tags/remark/createBy optional string；isPublic optional Transform + IsBoolean | Transform 只 true/'true'/'1'→true，false/'false'/'0'→false，其余原值；没有 status 字段；multipart 的 field 顺序/重复值不能提前清洗 |

### 4.1 MinLength 不是简单 Python len

D 已直接读固定 validator 13.15.35 `lib/isLength.js`：

```text
presentationSequences = match /[^\uFE0F\uFE0E][\uFE0F\uFE0E]/g
surrogatePairs = match /[\uD800-\uDBFF][\uDC00-\uDFFF]/g
len = str.length - presentationSequences.length - surrogatePairs.length
```

这同时扣掉有效代理对和相邻 presentation selector 序列，既不是 UTF16 code unit 数，也不等于一般 Unicode 字符数/字素簇数。
MinLength 先检查 typeof string；错误模板为 `password must be longer than or equal to 6 characters`。
必须用 ASCII 5/6、5/6 个 emoji、FE0E/FE0F、组合重音、孤立 surrogate 做原 DTO R；不将 bcrypt UTF8/72-byte 边界混同为 DTO 长度。

### 4.2 Email 与 root/body 边界

D 的 IsEmail 仅 typeof string 后调用 validator.isEmail(value, undefined)。固定默认包括
allow_display_name=false、allow_underscores=false、allow_utf8_local_part=true、require_tld=true、ignore_max_length=false，
默认最大整体长度 254；后续 FQDN/quoted local/byte length 分支需按原源码与 R 对照，不能直接换 EmailStr 并假设同义。
无需另行联网/新装包证明这些本地固定源事实；若需派生实现再由根统一许可归档。

根 JSON `null`/字符串/数字/布尔、数组、空 body、没有或错误 Content-Type、urlencoded 重复键应分 parser、pipe 两阶段：
全局 JSON strict 可能在 DTO 前拒绝 primitive；ValidationPipe 对 nil/primitive 的直接调用行为不能直接当真实 HTTP。
unknown keys（包括 numeric key 顺序）、`__proto__`/`constructor` 去除、缺失/null 的结果必须用原 HTTP 采证。
某些 DTO 形状能过 pipe 后使原 service 500 时，不得借新 Python schema 先变 400。已捕获可过 IsEmail、但超过原 PG email VARCHAR(100) 的合成输入进入 500；源 DTO 不提前套用数据库长度。

## 5. actor 与审核人来源改变的是可观察副作用

S `document.service.ts`：

- create：`authorId = dto.authorId ?? actor?.userId`；`createBy` 和 `updateBy = dto.createBy ?? actor?.userId`。
  缺失/null 才回退；显式其他用户 ID、空字符串都不被覆盖。没有校验 actor 是否拥有被指定 authorId。
- update：`dto.updateBy !== undefined` 则保存该值（null 也保留）；否则仅 actor?.userId truthy 时填 actor。
  title/content/status 的 v6 流程限制不改；不能把每次 JWT 用户都无条件写进 updateBy。
- upload：原解析/对象上传/元数据→create 流程，新增传入同 actor；仍强制创建 Draft，没有新上传状态参数。
- approve：controller 传 `user.userId, user.realName ?? user.username, dto.reviewComment`。
  reject 传 `dto.reviewComment ?? ''` 后再 user ID/name；realName 空字符串保持空，null 才回退 username。
- 原 ReviewService 的 reviewer 参数由 optional 变 required，去掉 `?? null`/`?? '审核员'` 默认；保存/文档状态/消息顺序仍沿 v6。
  身份字段只从 auth user 传入；不能保留旧 body 参数作为隐藏覆盖入口。

DOCUMENT_REQUIRE_APPROVAL 的精确 env 字符串规则和 v6 状态流没有本版变化；不能为了适应旧测试全局关闭审核或认证。

## 6. 当前 Python 可复用边界与候选落点（未实施）

| 固定原职责 | 候选 Python 落点 | 接口/放置理由与不确定项 |
| --- | --- | --- |
| AuthController + auth DTO | `modules/identity/router.py`, `schemas.py` | 三 Public POST、两个 GET；逐字段 legacy validation；沿 camelCase 与原错误，不能默认 FastAPI 422 |
| JwtAuthGuard + RolesGuard + CurrentUser | `modules/identity/guards.py` 或等价窄 route adapter；公开 AuthUser 在 `identity/models.py` | 候选 async `authenticate_request(request)->AuthUser`、`require_any_role(user, roles)->None`；经 `AuthService.build_auth_user(raw_id:object)` 获取 actor 放 request.state，调用一次 strategy；me service 保留第二次读库；公开类型/端口见[共享接口](interface-mapping.md)，具体 wrapper 待 R |
| Passport/JWT/密码 | 已接受 `core/security.py` 或窄技术适配；identity/service 负责编排 | 不把数据库用户角色业务塞进通用 JWT 工具；不预选密码/JWT Python 库；shared interfaces 以根映射为准 |
| 新成功/401/403/409响应 | identity response schema + `app/error_handlers.py` | 原异常 label/status/header/body；现 HTTPException handler 将非404 label写为Bad Request，不能直接复用来输出401/403；是否 WWW-Authenticate 以原 R 为准 |
| 默认 actor | documents service/public输入口、ingestion service | 保持 DTO 原 fields_set；显式值与缺省分流在应用层；不要把 actor 默认塞进通用 JSON parser |
| reviewer body 删除 | `modules/reviews/schemas.py`, `router.py` | `_DECISION_FIELDS` 只留reviewComment；路由从身份取ID/name，保留缺失/null comment分流；ReviewService API同步required |
| route registration | `app/factory.py` + identity DI/lifespan | reviews 静态路由仍在 documents detail 前；root 注入候选 `IdentityServices(auth:AuthService,tokens:JwtCodec)`，复用现 PG资源，不因auth默认另起池；Swagger/OpenAPI沿现有 Python 工程入口行为，不由Nest APP_GUARD注释默推新增保护 |

当前 `app/transport.py` 是 normalize_document_path → prepare_request_body → validate_document_path → 内层 app。
body_reader 已保留 JS JSON/number/charset/compression/form 语义；v7 应复用，不另起一套 JSON decoder。
但无 Content-Type 的 body 空化目前受 `document_requires_body` 控制，新 auth 三 body 路由需要明确承接原行为，不能只挂 Pydantic Body。
现 `documents/transport.py` 的 v6 raw-route 匹配/parameter decode 已有 18 R；不能把它挪到 JWT 之后。
新增 auth case/trailing-slash/raw escaped literal 的处理应是窄扩展，不能破坏旧 `%2F` 参数与 malformed URI 400。

**建议插入点**：保留全局 parser/URI 顺序后，在匹配路由的执行入口、FastAPI body/dependency 校验之前完成 JWT→Roles。
可评估 custom APIRoute handler wrapper 或等价明确顺序的 route dispatcher；不能先假定普通 Depends 总比 Body 解析早，
也不能在全局 middleware 对所有 `/documents*`/所有请求提前401。未知路由、错误method、OPTIONS与HEAD需原R。
upload 的 `read_upload` 在 handler 内，须确保 wrapper 先鉴权，才能对应源 guard→multer，而非先消耗文件再拒绝。
所有 guard/adapter 异常仍走现日志及错误适配；不引入浏览器重定向、cookie session 或所有权筛选。

## 7. 历史测试受影响范围与原证据承接

下面是路径盘点，不是现已修改或保证所有失败已穷尽。

| 既有范围 | v7 可能变化 | 最小承接方案 |
| --- | --- | --- |
| `tests/contract/test_v1_documents.py`, `test_v1_transport.py`, `test_v1_replay.py`; `tests/support/v1_replay.py` | 文档请求需登录；create/update actor默认使元数据不同；坏body与JWT竞争 | 固定v7同before/input加明确合成已登录身份重采；有变化另存v7golden；原JSON/传输测试仍保留严格断言，不skip不改v1/v6金样 |
| `tests/contract/test_v2_upload.py`, `test_v2_multipart.py`, `test_v2_file_formats.py` | upload需JWT，先鉴权再multipart；默认author/createBy改变 | 各合成fixture沿旧bytes，增加真实身份上下文；单列无token与坏multipart优先级；解析器纯单测不改 |
| `tests/contract/test_v6_http.py`, `test_v6_http_regression.py` | 251HTTP/75回放中受限route需角色；旧decision reviewer字段现400；actor副作用 | 新v7HTTP证据作为衔接层；合法审核body只comment，actor由合成用户确定；不能把过去输入私自删字段后称原输入相同 |
| `tests/unit/reviews/test_v6_schemas.py`, `test_v6_review_service.py` 及真实review store/service tests | decision可接受字段与service必需reviewer参数变化 | 新v7原DTO/服务证据支持改期望/调用；保留旧v6fixture归档；原保存顺序/PG错误宽度仍严格 |
| `tests/integration/pipeline/test_publish_http.py`, `test_publish_v4_http.py`, `test_publish_bson_boundaries.py` | 真实ASGI publish需身份 | 保留具体false配置只隔离未变直接发布机制；合法token/用户，BSON与顺序故障仍实库；不新增生产auth bypass |
| `tests/integration/pipeline/test_publish_reader_ids.py`, `test_publish_reader.py`, `test_publish_interleavings.py` | 直接reader/store服务本身未加HTTP认证 | 先按调用点区分，不能因为同目录就全部加token或重写旧证据；service签名变化处窄衔接 |
| `tests/e2e/test_document_lifecycle.py`, `test_v6_pipeline_e2e.py`, `tests/support/v6_pipeline.py` | HTTP链需登录/审核角色及actor元数据 | 新v7完整链真实登录，状态/审核/三消息/ES图仍端到端；保持Mongo版本、失败、删除与空正文断言 |
| `tests/e2e/test_v3_pipeline_e2e.py`, `test_v4_pipeline_e2e.py`, `test_v5_pipeline_e2e.py`; `tests/support/v6_historical_pipeline.py` | 当前已是历史源AMQP消费回放，不走HTTP | 消费源本版未变，原39消息bytes/40全shape seed与不反写存储保持；不能无故改为v7 producer数据 |
| app/config/lifecycle/OpenAPI tests；根正式CLI HTTP harness | 追加身份DI/资源/路由与登录；原16文档OpenAPI仍需保留 | 根装配测试专属修改；CLI登录后访问，不能把测试专用token当默认生产身份；运维命令非HTTP，不额外强加登录 |

纯 DTO helper `object_fields`/`javascript_number`、解析器、BSON、MQ、chunk/embedding/Search/Graph 与原文档状态配置没有源改动，
应避免借认证衔接重测/修改不相关业务。共享 `tests/contract/api_support.py`、test fixtures/身份DI需根协调所有权后再实施。
若纯HTTP contract以注入identity reader隔离外部PG，必须仍执行真实guard/token验证并另有真实PG认证集成证据；不能把所有请求直接放行。

## 8. 最小新增 R 矩阵（先行计划，实际覆盖见第 11 节）

采集必须来自正式固定 v7 compiled/lock；合成专用PG用户/角色/文档数据；before/input/响应原bytes/副作用与版本hash归档。
JWT随机性只在声明的token时间/签名观测层处理，不能用宽松normalized响应掩盖权限/字段差异。

| R组 | 有界案例 | 必须记录 / 判别 |
| --- | --- | --- |
| H01 路由访问 | 21操作无token；三个Public带坏token；JWT-only选1 route分别USER/空roles；5受限route分别USER/REVIEWER/ADMIN/空roles | 状态/完整JSON/Content-Type；guard早停无业务写；不从controller注释扩大权限 |
| H02 顺序 | malformed JSON +匿名/USER；坏URI+匿名；合法JSON坏DTO+匿名；受限route USER+坏DTO；REVIEWER+坏DTO；upload匿名/登录同坏multipart与超限 | parser→URI→JWT→Roles→multer→pipe完整失败优先级；确认不会先上传对象或改DB |
| H03 路由匹配 | auth case、trailing slash、escaped static、重复slash；documents原18URI选关键复用；未知/错误method；GET的HEAD和OPTIONS | 404/400/401顺序、原rawURL错误文字、HEAD body/Content-Length、OPTIONS响应；不泛化成全站401 |
| H04 auth DTO | 三DTO最小/缺失/null/number/boolean/array/object；Register password 5/6与非string双错误；unknown+多个坏字段；numeric keys/proto | whitelist与constraint错误顺序；不得凭Python默认400/422；root body与direct validator分开记录 |
| H05 字符/邮件 | 5/6emoji、selector/组合字符/孤立surrogate；email omitted/null/''/number、正常、Unicode local、display name、无TLD、quoted、边界长度 | 原MinLength实际算法、IsEmail单错误与准确接受范围；bcrypt边界另交安全原语scope |
| H06 review DTO与身份 | approve/reject comment缺/null/空白/number；旧reviewerId/name存在（含null）+坏comment；realName null/''/正常 | unknown字段列表先后、service reject trim错误；保存审核ID/name确取当前authuser而非body |
| H07 actor默认 | create missing/null/显式otherID/'' authorId/createBy；PATCH updateBy missing/null/显式/''；upload meta对应最小子集 | PG/Mongo和响应三audit字段；显式值不被覆盖、缺省走actor；源SQL失败原样保留 |
| H08 token/user边界 | header缺/坏签名/过期/refresh作access；payload type/sub缺失/null/数字；用户删除/禁用/角色撤销；DB失败 | 区分Passport info与err、404/401/500；原TypeORM宽度；角色实时而非JWTclaim；精确token边界由根原语矩阵复用 |
| H09 真实auth链 | register→login→me→refresh→me；角色要求的reviewerIDs；me两次读间故障/变更的受控probe | 三POST默认201、LoginResult完整字段、刷新换两token、me双查；注册/登录副作用与失败残留由用户持久化scope归档 |
| H10 历史与整链 | 已登录复用旧JSON/URI/DTO代表项及全部受影响original矩阵；一份真实批准/驳回/删除三pipeline | 原golden不改；明确新增身份环境与元数据变化来源；全版本最终回归/CLI/CI归根，不以小矩阵代替 |

## 9. 共享接口与后续采证门槛

1. identity公开模型、DI及端口由[共享接口](interface-mapping.md)统一：A定义唯一AuthUser/身份服务，B负责本专题router/schema/guard，root负责共享app接线与密码原语；R后明确采用IdentityRoute包装，不能改成普通Depends并假设先后不变。
2. demo根Public仅原旁证；沿v1已接受文档API范围继续排除；OpenAPI保留现有Python工程入口，不以Nest业务guard新增限制。
3. 旧v6reviewer body输入会真实变400，必须新v7golden；不能只给旧测试补管理员token后假称结果均不变。
4. AuthUser/payload annotations不是运行时校验。sub缺省、null/root DTO等未证宽度要保留到原SDK/数据库，不提前“更安全”收紧。
5. 共享字符/JSON规则如要抽离，应单一公开能力、保留旧identity/回归；本专题不授权重构旧JSON/URI代码。

## 10. 核验指纹

以下 SHA256 为固定 Git blob bytes（非PowerShell换行后文本）。

| 源路径 | SHA256 |
| --- | --- |
| src/main.ts | 9b9f44fb29fc58ba0d06999d10b60705c1d807ec307100cf1aea369ad933a468 |
| src/app.controller.ts | 7ed987a3a95e577e15d95dea7090c9823ddc61cef1be561682fef0c353a25fa5 |
| src/app.service.ts | eaf8514ce110fa428a93a27408df4d06d133dbd9ed0a775c315ddfdd507853a9 |
| src/auth/auth.controller.ts | a5cb84f179294a0b4a2b38021f1ae6ae78e6314349b4cba9b24d268bbb0f2bcb |
| src/auth/auth.module.ts | 9fe79fd264fcf78fb6e3d1dfe7c48d1fb52a204856b458c7b0d468827c651624 |
| src/auth/auth.service.ts | 7bd6e3cd3b597735de458cef8441a08ed95efe984098388bb51a9fd4eb2f43eb |
| src/auth/auth-user.interface.ts | 6bdc942bca112e6d8877dcbeba6684a98e9014ad33409c9ac58a900f61e3ca35 |
| src/auth/dto/auth.dto.ts | a0263dc2f04f70a53e0a6d45865eb577844e16cedf1d33f35067b9f567d7aa10 |
| src/auth/jwt-auth.guard.ts | f1f842d7d6b066446b468fefbfe9c077a39fc9fb9855da03d60fbcfc5ee39648 |
| src/auth/roles.guard.ts | 890b79590bbbc761a4ac29c4f3cb56137de16aa593a2358e9d52764225d9a3be |
| src/auth/jwt.strategy.ts | cb71bb2939d8c6c0b018e843987916902a3f1af68cdb062834f0980acc5a00b4 |
| src/auth/decorators/public.decorator.ts | f1c75ba9008602a683569c51427ae529845abc273fea083f4e99159b553bb0c6 |
| src/auth/decorators/roles.decorator.ts | d5e9336d51ef7ec7c0be0f2b641101774f81952b4461776c717dd51dc6a8325d |
| src/auth/decorators/current-user.decorator.ts | e6c0ae7fc9414c741f1e60160cf3e9379ae42688b92846a0d8a0fa04b0078da1 |
| src/user/user.service.ts | bb45ebca46e835888ac7aa34bc9c1d8ecad6fcce42a86a84da7701181a1cb56e |
| src/document/document.controller.ts | eff9f09f3876e83c695852c35f6e23a8a8e4aa66cad2f0cbf7a1294a794f0093 |
| src/document/document.service.ts | bb760061678e5a29da73c193a6aef26d0c4778a95874b7e20eeed4e5577a8d3e |
| src/document/document-review.service.ts | 2e7bd566589636b1b638284f31fe99d01db9e01bdaf4d1f136be97511f1c3e07 |
| src/document/dto/create-document.dto.ts | 47e64781565fbc7ed49b3a0458bad35d657f6e4a17a452488273fc26366f1673 |
| src/document/dto/update-document.dto.ts | 73c7e68bd93d4e08631a3b72fdae1977f83ee9b39126faf5457d9a9b4192380a |
| src/document/dto/query-document.dto.ts | 14546db001b8cf206de43abda1b8294bcb459750186d444b78ff94ccc2e04651 |
| src/document/dto/upload-parse.dto.ts | 70f6aebc6afaa32caa6e33cec497239aaa27bd5be27025df1d8bb0398ee816e2 |
| src/document/dto/review.dto.ts | f855d11bb00fec12100867ae69aa95799d2925abc50d95fb26230a19b02b9b64 |
| pnpm-lock.yaml | 21eac75a9fe6f063df7938e70ae2416c67a495f50095fc3781a24eabf66cdfb5 |

以下 D 文件位于 `.local/legacy-v6/node_modules/`，本轮只读，尚非 v7 安装 manifest。

| D 路径 | SHA256 |
| --- | --- |
| @nestjs/core/router/router-execution-context.js | 5a5c8b64e2c4aaef64ebd3d8a3a98074e2a7559a57bd3cac0f96edecb49a59cf |
| @nestjs/core/guards/guards-consumer.js | 43c60da23c3671bae3599348c41028923436a1351aea05a21437dcf8d2e4d9ac |
| @nestjs/core/nest-application.js | 36eb214af4d7c0cb673b3e0a24da9cfab756bcea85dc353ef66f80bf466b5eb8 |
| @nestjs/common/pipes/validation.pipe.js | 5be8f691616ebb89f6289783d7323208bbca2f36fdb9015f53e0caf65c42a94c |
| @nestjs/platform-express/multer/interceptors/file.interceptor.js | 9f736017157f83eec48810b6e44ab8e7b7cf14783f8f9d65fcbf4686b3c111e1 |
| .pnpm/router@2.2.0/node_modules/router/lib/layer.js | 569771db2d3ade3d695ae9259063e8b685ed734e78c2e0ff7648e0a6bf436119 |
| class-validator/cjs/decorator/string/MinLength.js | 647a90b1906968d7907a587accf73a4a3350bf72dcd063f6c41098c8a608fa57 |
| class-validator/cjs/decorator/string/IsEmail.js | c33f5c3c3b59d0690dafbf49e69de53cb6302ce32ee33d5bdf7a87b6e52f146d |
| class-validator/cjs/decorator/common/IsOptional.js | a7a874e434ac78d24d9fd4fb56de54c9fa973ca2ad56a686095679f0c0249b30 |
| .pnpm/validator@13.15.35/node_modules/validator/lib/isLength.js | ba76bb8085769df3207edcdb0cefeab0d8e55d5827962426df8a8770d6af5be8 |
| .pnpm/validator@13.15.35/node_modules/validator/lib/isEmail.js | 87b76ec61c0be294d4aea38fbc77e717c8fa9b354c1c034bc6dcde0b7fadf4ab |

上述 S/D 指纹保留先行映射时的原记录；新固定 v7 依赖实际指纹另见 `sdk.json` 的 dependencies，不以旧 v6 导出替代新 R。未访问真实 .env/用户 PDF/付费模型，旧 golden 不变。

## 11. 原 HTTP/SDK 采证收敛（映射之后、对应实现之前）

所有采集器先通过统一 Ruff 格式/check、strict mypy 门禁。原 DDL 在不存在的专用 PG/Mongo 库执行，库带明确 owner marker；HTTP 使用原编译 main 与原全局守卫，没有替换应用服务。注册/登录创建五种合成身份，角色分配、禁用/恢复等测试准备以明确 SQL 记录，前后完整 PG/Mongo 视图按 SHA 去重保存。密钥、密码、正文、请求均为专用合成值。

| 已证原边界 | R 输入与观测 | Python 收敛职责 |
| --- | --- | --- |
| 21 路由×匿名/USER/REVIEWER/ADMIN-only/空 roles | `route-*`；三 Public 的坏 Authorization 不参与认证；五个 Roles 操作按任一命中，其余只需身份 | identity route wrapper 在匹配后、FastAPI 参数/正文校验前运行；未知 method/route 不额外认证 |
| 错误先后 | `precedence-*`：坏 JSON 先于坏 URI；URI 解码错误先于 JWT；USER 的受限请求先 403，再谈 DTO；REVIEWER 同输入进入 DTO 400；坏 multipart 匿名先 401 | 复用全局 body parser；URI 验证仍在 guard 外；认证 wrapper 包住 FastAPI handler，上传读取留 handler 内 |
| 路由/HEAD | `routing-*`、`method-*`：大小写/尾斜线命中；escaped static 与重复 slash 不被修正成正常路径；未知/wrong method/OPTIONS 404；HEAD 参加认证并保留无 body | identity 窄 transport 只规范原字面静态路径；保留 raw URL；显式 HEAD 路由与既有 response middleware |
| 宽 payload 与原异常 | missing/null sub 的 `/auth/me` 200：guard 查首用户但空 roles，handler 再按 canonical ID 查询得实际 roles；不存在 ID 404；object/list/false sub 500；string payload 到 type 检查 401 | `JwtCodec.verify(token)->object`；仅 verify 失败转通用 401，strategy type/user 异常不 blanket catch；不增加 sub schema |
| 角色实时性 | `live-*`：旧 token 在用户禁用时 401、软删时 404；改名字立即反映；禁用/删除角色关系立刻影响角色守卫；`reviewer-ids-disabled-role` 仍列启用未删审核用户 | 不缓存 actor 或使用 token roles；me 保留第二次调用；reviewer IDs 沿原 SQL，不加 role.status 条件 |
| DTO 精确顺序 | `sdk.json`151 direct + HTTP `dto-*`；未知 numeric keys→普通 unknown→字段错误；Register password 非字符串先 MinLength 文案再 IsString | identity.schemas 复用原 `object_fields` 与 `LegacyValidationError`，新的 password/email 规则放 identity 局部，不改旧文档规则 |
| Unicode/email | emoji 与 selector/组合序列、孤立 surrogate；nullable email；UTF8 local、quoted local、无 TLD/显示名/长度边界 | 按固定 validator 默认配置与 UTF16 算法做最小适配，不引入 EmailStr/新的长度修剪；保留 DTO→PG 的失败边界 |
| 决策输入与 actor | `decision-*`：reviewerId/name 即使 null 也 unknown；workflow 普通用户提审、另一个用户读写/删除成功、审核人姓名来自身份 | 仅 body.reviewComment；C 的 actor/reviewer 服务接口承接；不加所有权限制 |
| Bearer 解析 | 25 direct 与实际 HTTP `bearer-*`；大小写、空白及尾词沿 `/(\S+)\s+(\S+)/`；重复 Authorization 按 Node 首个头；query token 不接受 | identity.guards 使用 JavaScript 空白集合和 first header；无需改 JWT 原语选择 |

当前直接 DTO/角色/普通 multipart 范围已证；完整405默认+19免审已在 Python真实双库逐步回放通过。另14条原HTTP续采见 `http/additional`：创建actor缺省/null/显式均201，空bigint字段500；PATCH缺省/null/显式均200、空updateBy500；两真实TXT上传201并验证actor回退/显式覆盖；匿名只发送50 MiB+1 multipart声明头、未发送正文即401，已认证同一实际完整正文413。续采先核全库状态等于405末态，保留父证据hash，不覆盖原观察。me 两读间受控并发与全旧版本认证衔接仍由对应后续scope处理。C 的 direct actor、A 的真实身份存储与根密码/JWT证据只在各自报告列明覆盖，不伪装成本 HTTP 的额外观测。

回放比较沿已验收 v1 的 JSON 字段/类型/值语义，原响应 bytes 永久保留；不因中文 Unicode escape 与原 UTF8 直出差异修改全局 serializer。HEAD 仍比较空 body/status/Content-Type，并分别用原对应 GET 原 bytes、新应用对应 GET 实际 bytes 严格验证各自 Content-Length；该长度是已接受 JSON 表示差异的派生，不是删除 header 断言。非 JSON/空响应仍按原 bytes 和长度检查。动态 ID 明确绑定，时间格式及每条存储前后时间是否变化单独核对；真实签发 token 还检查 HMAC、claims完整字段/类型、相对expiry，不能用全值替换掩盖未验签 token。

真实双库首轮 Python 回放在 `setup-login-user` 得到有效差异：原 `expiresIn` JSON 为 `7200`，初版 Python 为 `7200.0`，严格字段类型比较失败。应用 `access_expires_seconds` 保留原 JS Number 的浮点计算及宽指数范围；仅 `LoginResponse` 序列化边界复用已验收 `number_text` 再转为对应 JSON 数值形状，非有限数沿 JSON.stringify 为 null。没有放宽 comparator，也没有在 core 再做一次转换；后续实际登录已越过该项。最终374项中已包含全部438步HTTP实库对照，见[实施记录](http-implementation.md)。

Mongo副作用回放复用既有 `tests/support/v1_state.py` 的已验收内部标记验证：先核 `operationId` 的 UUID、对应SQL日志、document/content关联及补偿状态，再仅排除该内部字段；空creationFence只有满足原已接受的完整空白/删除/日志条件才排除。其余所有业务字段仍严格匹配。不能把这个既有恢复差异报成新的v7生产缺陷或无条件删任意未知字段；v7不改变v1恢复行为。

启动旁证：最初3113/3114在 Windows `3113–3212` excluded TCP range 内，两原 main 均 listen EACCES、exit1；未处理 HTTP 请求。失败日志/旧 recipe 保留 `.local`，未改系统网络配置。改为实际 bind 验证可用的43113/43114（预留回归43115），库/worker27/28/29不变；重新静态检查并真实重采 SDK002，正式 manifest 绑定当前 recipe。端口权限失败不作为业务合同。

旧 v6 DTO 回归承接：`test_v6_schemas.py` 的 query/create/patch 与未变 reviewComment 断言保留。64 个审核 DTO 原输入以冻结 v6 body 字节重新交给固定 v7 `ValidationPipe`，另存 v7 direct DTO 证据；其中36个含已删除 reviewerId/name 的输入必须按新 unknown-field 结果判定，不启用 v6 body 兼容开关。此采证只证明 DTO 阶段，不替代真实 guard/HTTP。C 已归档的8个原 Controller 参数 trace另在 Python router层核对 realName 缺省/null→username、空字符串不回退，且保留 comment 原空白。

动态 ID 比较仅沿明确绑定替换完整字段值及精确 `Document <已绑定ID> not found` 消息中的 ID；未绑定ID与其余消息文字仍完整比较，不泛化替换任意数字/错误内容。

续采 `additional-patch-empty` 同时提交 summary 与空 updateBy，原Mongo先保存摘要后PG BIGINT失败，故原after留下新摘要/updatedAt。Python遵守已验收D011/v1补偿，回放必须先断言同一500、完整业务after严格等于实际before、该document唯一update journal为compensated、恢复成功的last_error为null和对应Mongo rollback标记，再只把此content后续未再写入的原摘要/updatedAt投影为已核恢复前值。原记录不改；若后续原该content任何字段变化，投影立即拒绝。未新增v7恢复行为，未忽略任何业务列。
