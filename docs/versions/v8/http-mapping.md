# v8 HTTP、DTO与认证顺序映射

2026-12-02，先行mapping已于`2a982086`提交，**原HTTP/DTO第一组R已归档，Python实现尚未验收**。v7已通过PR14合并，v8严格从main `bad3e047b8635bb67f32628c6b695a2be0f2ca91`创建；[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)。固定Nest v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`，比较固定v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`。**这是移植不是重写，不顺便优化；先映射再代码；不确定先查原项目。**

导航：[总映射](source-mapping.md)、[规格](spec.md)、[契约](../../contracts/v8.md)、[身份/角色存储](identity-storage-mapping.md)、[共享接口](interface-mapping.md)、[认证编排](auth-flow-mapping.md)、[Redis/邮件](infrastructure-mapping.md)。本表不授权提前实现；须先独审并提交映射，再固定原锁构建、原采证→RED→最小移植。

## 1. 来源与当前边界

S=固定应用、DDL、锁源码；D=明确版本依赖源码及已验收Python边界；R=固定v8原运行。下列原映射保持先行S/D描述，新增R范围在第8节逐项收敛；没有执行的分支仍待R。原v7通过的认证/transport证据只作前版基线，不能冒充v8运行。

本版新增20操作（users11、roles5、auth4），旧21操作（auth5、documents16）保留，业务总数41。默认状态均未设置HttpCode：POST201、GET/PUT/PATCH/DELETE200，待R逐路由核实。J=JWT access与当前DB用户/角色；A=J且ROLE_ADMIN；JR=J且ADMIN或REVIEWER任一；P=Public绕JWT，不绕全局body parser和DTO。

需求关联：R8.1用户管理/资料/密码/分配角色；R8.2角色CRUD；R8.3统计；R8.4注册激活；R8.5邮件重置；R8.6logout与旧身份；R8.7Redis/SMTP/配置/迁移；R8.8完整兼容与交付。下面users统计行对应R8.3，其余users为R8.1；roles为R8.2；auth激活/重置/logout与旧入口分别对应R8.4/R8.5/R8.6，传输和前版回归共同覆盖R8.8。

## 2. 41个业务入口与source→Python

### auth九项（新增四、既有五）

| 方法/路径 | 新旧/权限/候选成功 | 原调用、结果与拟Python职责 |
| --- | --- | --- |
| POST /auth/register | 旧/P/201 | AuthService.register；普通返回userId/message，需验证且有email的成功分支另输出emailVerificationRequired:true；B身份router/response投影，root编排 |
| POST /auth/login | 旧/P/201 | validateCredentials→touch→签access/refresh，原LoginResult；新增邮箱检查在用户status检查之后 |
| POST /auth/refresh | 旧/P/201 | verify catch→type检查→buildAuthUser→签token；没有新增邮箱状态检查或旧token撤销 |
| GET /auth/me | 旧/J/200 | guard后按canonical userId再getMe；原六字段AuthUser |
| GET /auth/reviewer-ids | 旧/JR/200 | 原ROLE_REVIEWER关联查询，字符串ID数组；名单与guard过滤条件不同 |
| GET /auth/verify-email | 新/P/200 | 命名query token无DTO类；经原primitive pipe后verifyEmail；返回message，见第4节 |
| POST /auth/password/reset/send-code | 新/P/201 | SendResetCodeDto→sendResetCode；成功message“验证码已发送” |
| POST /auth/password/reset | 新/P/201 | ResetPasswordByEmailDto→resetPasswordByEmail；成功message“密码重置成功，请登录” |
| POST /auth/logout | 新/J/201 | controller直接返回message“已退出登录”；没有body DTO、AuthService.logout、Redis或撤销操作 |

### users十一项

| 方法/路径 | 权限/候选成功 | 原调用、结果与拟Python职责 |
| --- | --- | --- |
| PUT /users/me | J/200 | UpdateProfile→updateProfile(current.userId,dto)→UserVO；B user_router/user_schemas |
| GET /users/me/stats | J/200 | getUserStatistics(current.userId)→documentCount/viewCount/likeCount/commentCount |
| PUT /users/password/change | J/200 | ChangePassword→changePassword→message“密码修改成功” |
| GET /users/page | A/200 | QueryUser→pageUsers→items/total/page/pageSize，无pageCount |
| GET /users/:id | A/200 | getUserVO(path id)，返回UserVO |
| POST /users | A/201 | createUser(dto)只返回ID→controller再getUserVO(ID)；第二读取不可省略 |
| PUT /users/:id | A/200 | UpdateUser→updateUser→UserVO |
| DELETE /users/:id | A/200 | deleteUser软删→message“删除成功”；不清角色关系或文档 |
| PUT /users/:id/password/reset | A/200 | ResetPassword→resetPassword→message“密码重置成功” |
| GET /users/:id/roles | A/200 | getUserRoleCodes→userId原path值/roleCodes数组 |
| PUT /users/:id/roles | A/200 | AssignRoles→replaceRoles→userId原path值/roleCodes原输入数组；不按DB返回顺序改响应 |

### roles五项（class级ADMIN）

| 方法/路径 | 权限/候选成功 | 原调用、结果与拟Python职责 |
| --- | --- | --- |
| GET /roles/list | A/200 | listAll，仅status1、roleName ASC；四字段id/roleName/roleCode/description，无status；B role_router/role_schemas |
| GET /roles/:id | A/200 | getById不筛status；四字段加status |
| POST /roles | A/201 | create→四字段，无status |
| PUT /roles/:id | A/200 | update→五字段含status；不能统一套list响应模型 |
| DELETE /roles/:id | A/200 | delete查关联后物理删除→message“删除成功” |

### documents十六项（v7原controller逐字节不变）

| 方法/路径 | 权限/候选成功 | 保留入口与副作用 |
| --- | --- | --- |
| POST /documents | J/201 | 原CreateDTO，create传actor，显式/nullish审计规则不改 |
| POST /documents/upload/parse | J/201 | JWT后multipart/parse/S3/create(actor)，保持对象与双库边界 |
| GET /documents/reviews/tasks | JR/200 | 原分页/Query DTO |
| GET /documents/reviews/tasks/pending-count | JR/200 | 原数字text/html响应及HEAD长度 |
| GET /documents | J/200 | 原分页，不加ownership过滤 |
| PUT /documents/:id/publish | J/200 | 原审核政策/状态/三索引，不传actor |
| PUT /documents/:id/archive | J/200 | 原元数据/清理，不自动stamp |
| PUT /documents/:id/save-draft | J/200 | 原元数据/清理，不自动stamp |
| POST /documents/:id/reviews/submit | J/201 | 原提交，不要求reviewer角色 |
| GET /documents/:id/reviews/current | J/200 | 原review或空body，不转JSON null/404 |
| GET /documents/:id/reviews/history | J/200 | 原数组，不额外查文档归属 |
| POST /documents/reviews/tasks/:taskId/approve | JR/201 | 仅reviewComment，身份来自当前user |
| POST /documents/reviews/tasks/:taskId/reject | JR/201 | 同上，原trim/判空顺序 |
| GET /documents/:id | J/200 | 原详情/rawBSON边界 |
| PATCH /documents/:id | J/200 | 原UpdateDTO/actor/已验收v1恢复 |
| DELETE /documents/:id | J/200 | 原早清理和软删，不传actor |

新增管理入口只有ADMIN，不能借已有JR辅助函数让REVIEWER进入。41项不包含HEAD隐式处理、未知路由或Python docs/openapi/redoc工程入口；原Nest Hello World继续沿既有范围排除。不因新增users模块给文档附加作者/团队/公开性限制。

## 3. DTO、响应与可选字段

| 原DTO | 源声明 | Python落点候选与必须待R的边界 |
| --- | --- | --- |
| Login/Register/Refresh | 原String、Register password MinLength6、可选email Email/realName String；仅注释改动 | 沿identity/schemas.py、validation.py；注册response新增可省略字段，普通分支不能输出false/null |
| CreateUser | username String；password String+MinLength6；email Optional+Email；realName/avatar Optional+String；status Optional+Int；roleCodes Optional+Array+String(each) | user_schemas.py；status没有Type(Number)/0或1枚举；roleCodes无ArrayNotEmpty，[]经DTO后服务默认USER |
| UpdateUser | email/realName/avatar同上，status Optional+Int | 无username/password/roleCodes/emailVerified；空对象允许，null跳过DTO后仍可写库，不把null当省参 |
| UpdateProfile | email Optional+Email、realName/avatar Optional+String | 无status；avatar不校验URL，改email不重置verified或自动发送邮件 |
| QueryUser | keyword/roleCode Optional+String；status Optional+Type(Number)+Int；page Number/Int/Min1默认1；pageSize同且Max100默认20 | 缺省/null/空串/空白/科学计数/重复query的原转换及完整错误顺序待R；status无枚举 |
| AssignRoles | roleCodes Array+ArrayNotEmpty+String(each) | 非空要求只在此DTO；不去重/trim/枚举提前拒绝；重复字符串保留到业务 |
| ChangePassword/ResetPassword | oldPassword String；newPassword String+MinLength6；Reset只newPassword | 新密码无复杂度/maxLength；旧密码可空且由compare判断 |
| CreateRole | roleName/roleCode String；description Optional+String | role_schemas.py；两必需字符串可空，无trim/强制大写/业务长度提前400；status为未知字段 |
| UpdateRole | roleName/description Optional+String；**status只有IsOptional** | 不复用用户Int规则；任意JSON类型到DTO的结果以及PG阶段待R；roleCode不可输入 |
| SendResetCode | email IsEmail，必需 | identity/schemas.py候选；原服务精确email PG查询，不先lowercase |
| ResetPasswordByEmail | email Email、code String、newPassword String+MinLength6 | code无非空/6位数字要求；验码严格相等且不trim，属于C服务，不在DTO优化 |
| 原document/upload/review/query | v7源文件无增量 | 保留前版schema和旧细分证据的真实范围；新原回归再确认，不批量重写 |

UserVO业务模型由A单writer：id、username、email、realName、avatar、status、lastLoginAt、createdAt、updatedAt、roleCodes十字段；无password/deleted/emailVerified。AuthUser仍六字段（userId而非id）。角色list/create四字段、get/update五字段。日期ISO/毫秒、null与undefined省略、PG raw数值/首次save与重读差异仍需R，不能仅用TS VO声明生成“保证形状”。

新roleCodes为真实数组DTO。现body_reader.parse_form为前版标量场景保留的嵌套/数组形状，不保证完整qs数组语义；新表单`roleCodes[]`/索引/重复/嵌套须原R后最窄适配，旧标量/JSON/100KB/压缩错误不改。领域commands由A声明默认UNDEFINED；B只完成原HTTP校验和命名映射，不在dataclass重复约束direct调用。

## 4. 传输、guard与primitive query

原main、JwtAuthGuard、RolesGuard、AuthUser、JWT strategy未因本版管理路由变化。现Python调用顺序为全局路径归一→body解压/解析→匹配路径URI验证→IdentityRoute JWT→当前DB用户/角色→路由Roles→DTO/业务；这是已验收v7基线，新增路由的原Express顺序必须R，不机械套FastAPI依赖默认行为。

- UserController先注册PUT me、GET me/stats、PUT password/change、GET page，再动态`:id`；RoleController list在动态`:id`前。`GET /users/me`没有专门route，可能命中`:id`；不能新增当前用户详情API。GET/HEAD/错method、静态大小写/尾斜杠、编码静态段/坏URI的匹配与错误优先级逐项R。
- `verify-email`没有DTO类/required-token校验，但有`@Query('token') token:string`。**D**：同锁Nest11.1.28 `ValidationPipe.transformPrimitive`在metadata.data存在、query/param、metatype String且值非undefined时执行`String(value)`；undefined保留。不能把HTTP query数组直接交业务，也不能用FastAPI必需`Query(str)`提前422。v8 compiled design:paramtypes及Express重复key/括号key的实际形状仍待R；direct `verify_email(token:object)`继续可表达宽值。
- 新动态path id同属原param String处理；结果角色接口返回原path字符串，而UserVO ID来自DB转换，前导零等必须分别断言，不统一canonicalize响应。
- 新POST/PUT有DTO的入口进入现requires-body范围；logout没有body DTO，不据POST一概强制业务body。认出的JSON/表单仍全局解析，Public不忽略坏JSON，logout无效Bearer仍失败。
- 密码/邮箱/DTO错误数组的property与decorator顺序由原class-validator决定；root/null/unknown/constructor/__proto__、query多值均采证后匹配，不用默认Pydantic422。
- 身份不存在404、禁用401、PG/Redis/SMTP未捕获500沿原catch范围；JWT验证失败转原401、role失败403，不能为新管理接口统一异常包装。认证成功并不意味着邮箱已验证：buildAuthUser没有新增emailVerified检查。

候选生产职责：B唯一拥有identity/router、schemas、validation、guards、transport，新user_router/user_schemas、role_router/role_schemas；必要app/body_reader、transport仅新增路由/原query/数组边界。app/error_handlers、AuthService编排、Settings、factory/lifespan由root唯一writer。`IdentityServices(auth,tokens,users,roles)`由B扩声明、root唯一构造，沿同一UserService/PG资源；共享签名以[接口映射](interface-mapping.md)为准，B不并写A领域模型或store。

## 5. 失败与副作用必须穿透到HTTP证据

- 注册先PG user/role/link，再createToken（try外），仅SMTP发送在catch内；SMTP失败→await deleteByToken→400“激活邮件发送失败，请稍后再试”，cleanup失败可覆盖此400。普通返回不带verification键；验证成功分支带true。精确开关仅字符串`true`；没有email则不进入验证分支。
- verify先consume token（含原Redis删除）再activate PG；falsy userId为400“激活链接无效或已过期”，PG不存在404，删除token后PG失败不补回。已verified=1直接返回“账户已激活，请直接登录”，否则置verified/status1并返回“账户激活成功，请登录”。
- send-code先精确email查询，不存在404“该邮箱未注册”；Redis TTL>540拒绝400“验证码已发送，请稍后再试”（默认TTL600/cooldown60）。set在try外，SMTP失败才delete→400“邮件发送失败，请稍后再试”，cleanup错误覆盖；成功“验证码已发送”。
- reset先verify，不匹配400“验证码错误或已过期”；PG密码保存后DEL，再成功message。DEL失败时密码已改变；无新transaction/补偿/旧JWT撤销。
- 管理员create先user.save，再replaceRoles，controller额外getUserVO。无效角色/后续错误留下user；注册检查email重复而管理员create/update/profile不检查，不能统一加email唯一规则。
- replaceRoles先查未删user与启用roles，比较查询数/输入length；重复有效code可能抛“角色不存在: ”空missing，待R；成功先DELETE全部关联再逐个新ID/save，返回原数组。失败/并发不新增事务或去重。
- 删除用户仅soft delete，不清角色关联/文档；角色删除count所有关联（含软删用户），非零400“角色仍有关联用户，无法删除”，否则物理remove。无自删或最后ADMIN保护。
- 统计按authorId且deleted=false，先count再独立SUM三列→JS Number；不只Published、不按createBy、不合并查询。角色分页/排序/TypeORM save/remove的实际SQL与时间范围见A专题待R。

## 6. 原采证与前版承接矩阵（先行计划，已运行子集见第8节）

| 编号 | 原采证范围 | Python验证边界 |
| --- | --- | --- |
| H01 | 41操作无token/USER/REVIEWER/ADMIN/空roles、实时删/禁用/撤角色；新增auth三Public及一个受保护logout分别核 | 精确状态/body/无副作用；不以unit fakeauth替代原HTTP |
| H02 | 新DTO root/missing/null/数组/未知字段/混合错误、query默认和Number、重复roleCodes、UpdateRole任意status、UTF16密码 | 原完整错误数组/类型/顺序，unknown键不静默strip |
| H03 | JSON/URI/JWT/Roles/DTO竞争、压缩/100KB、JSON及urlencoded数组、无body/logout、错误method/HEAD/大小写/编码静态段 | 保留旧transport；新增匹配范围最窄，非JSON/空body bytes及HEAD实际长度 |
| H04 | verify-email缺token、空、重复、括号key、无关query、Unicode/空白，compiled metadata与primitive pipe | HTTP转换和direct object分层；不虚构DTO required/whitelist |
| H05 | UserVO/role四五字段、null/省略/日期、前导零raw路径、分页/空数组/统计大数、所有message | camelCase/ID与JS Number；不泄露password/emailVerified或改返回形状 |
| H06 | 注册开关精确true/无email/已占邮箱、登录status与verified竞争、verify重复/失效/先删后PG、send TTL/SMTP/cleanup、reset先PG后DEL、logout旧token复用 | 新错误和部分保存/Redis状态，合成SMTP/专用Redis；不发真实邮件 |
| H07 | user/role CRUD缺失/禁用/重复/超长/PG错误、空update、重复email、replaceRoles重复/失败/并发、角色关联软删user | 原HTTP+实际三表/SQL及时间；不把源码推导当实际阶段 |
| H08 | v7旧21操作相同输入/认证上下文、原JWT/DTO/actor/审核/恢复、三路消费者 | 旧金样不改；变化用v8新R，注册response条件变化及新增构造依赖明确承接 |

固定原source/lock/compiled/SDK/recipe指纹先保存，所有Python recipe经全format/check/strict mypy后运行；改recipe必须新目录重采，失败记录保留。映射提交时未导出/安装/启动v8；此后正式采证只用合成数据、独立库/Redis命名空间/本地SMTP，不能占旧版CLI资料或发真实邮件。对不可确定SDK默认和错误留D/R，不为覆盖数量无界扩展。

## 7. 原源指纹

下列为固定Git LF blob原bytes，不是构建产物；完整源码/实体/service哈希由总表与A专题共同归档。新增DTO/HTTP相关全部列在此。

| 原路径 | bytes | SHA256 |
| --- | ---: | --- |
| src/auth/auth.controller.ts | 1849 | 718aa159f314aaa75ebd56b7b791b3debbe4fc96316340405a652a47efa3e8da |
| src/auth/auth.service.ts | 6685 | 82287ba94cd3a6194aa864d5acd537684ad31fd2ed5b72c6d011f98626b0d3e6 |
| src/auth/dto/auth.dto.ts | 596 | 2041322c47fb8779299ae068263a23011ba5b42b258ecaad8f7ca3ea614da453 |
| src/user/user.controller.ts | 2936 | 45ba98ec7b66ba1f5d4c1253c5a7cfd8cfb50a0e4401d196b74ef9f25b6a74ad |
| src/user/role.controller.ts | 1695 | 90de4d3c8b66b714562cffa862f52646f265ee3b8e57350c777eaad23e5196ad |
| src/user/dto/assign-roles.dto.ts | 216 | 06b35cfc1d46b2eec4f9b6447968519500fdb6d08d3d69fb73a42d0bfdb55f8d |
| src/user/dto/create-user.dto.ts | 615 | c93c13e794a2c619efd9b196c86d819be8623d3acf394d49f4234a7254480c8a |
| src/user/dto/extra.dto.ts | 628 | b60b78cd5d72fec61eb80289f37918ba32377787173f8f4b7696fc6e1baf50c8 |
| src/user/dto/password.dto.ts | 270 | f481e740e9e8a98153586309de2e675a211b23a7a07d15525653ef7cc3813d8f |
| src/user/dto/profile.dto.ts | 281 | 4ce7267f60efb507b330cd554ccd282c3ba52ec21af1a03a44ffaacdc8e16d8a |
| src/user/dto/query-user.dto.ts | 606 | 32b9331feec31d269bc37e3814ef554f31837b2ddf030674e6d702063f3f65bf |
| src/user/dto/update-user.dto.ts | 335 | a352b88de9a94c9f97c55ef98df4247e51eaac9d3745cd178206b398cd98d194 |
| src/user/vo/user.vo.ts | 292 | 3ae5823d14ff3a01cc370cb1470b05e1f66fbfdc8a31f892d4f0fb6a8d0bd443 |
| src/document/document.controller.ts | 5090 | eff9f09f3876e83c695852c35f6e23a8a8e4aa66cad2f0cbf7a1294a794f0093 |
| src/main.ts | 417 | 9b9f44fb29fc58ba0d06999d10b60705c1d807ec307100cf1aea369ad933a468 |
| tsconfig.json | 677 | 8e755a976490a8c311848a89701feb4472c4b72920f43dd5fa911578d07a6caf |
| pnpm-lock.yaml | 378169 | 762ca992b973aba90621a2105530d00567740f7e63335ca90a5e1f995d34b180 |

锁定Nest/common/core/platform-express11.1.28、class-validator0.15.1、class-transformer0.5.1、TypeORM0.3.27、pg8.22.0、bcryptjs3.0.3、NestJWT11.0.2、passport-jwt4.0.1。primitive String规则先读既有固定v7安装的同版`@nestjs/common/pipes/validation.pipe.js`（10701 bytes，SHA256 `5be8f691616ebb89f6289783d7323208bbca2f36fdb9015f53e0caf65c42a94c`），当时仅D；本版独立安装/compiled和实际DTO采集在第8节另有R，不混淆来源。

## 8. 第一组原 R 收敛（代码之前）

[原档案](../../../tests/fixtures/contracts/v8/http/README.md)保存三模式498条HTTP（452/27/19）及632条DTO direct、13条primitive query direct。原Node22.23.2、85源/232compiled逐文件绑定，三个专属数据库与Redis DB1/2/4、回环SMTP；全静态门禁通过后采集，采证时尚未运行Python对照；后续限定验证见[实施记录](http-implementation.md)。完整HTTP/状态/headers是各observed.json中的原输出，不把以上输入数当测试通过数。

- **R H01/H03/H05：** 41操作五种身份均实采；新增管理仅ADMIN。`GET /users/me`进入动态id后PG错误500；`/users/%70age`、`/roles/%6cist`同样是解码后的动态id，不能改为静态page/list；编码根`/%75sers/page`为404。大小写与单尾斜杠、HEAD、错误method、坏URI、坏JSON/gzip与100KB先后见逐行trace。HEAD仍空body，保留原Content-Length与对应GET；Python沿既有JSON语义比较及各自实际GET字节长度，不据ASCII escaping差异删header断言。
- **R H02/H04：** verifyEmail compiled参数确为String；原pipe对null→`"null"`、[]→`""`、两元素数组→逗号连接、普通object→`"[object Object]"`，toString:null对象抛TypeError，undefined保留。HTTP query每个输入与最终400另存，direct转换不能冒充HTTP解析器返回对象。UpdateRole.status任意本矩阵JSON类型过DTO，HTTP随后进入角色读取；code空串过DTO但真实带空白验证码不匹配。Optional的null跳过校验，constructor/__proto__/prototype均在本矩阵被移除；完整错误顺序保留。首轮Python仍拒绝prototype导致14项差分，按固定ValidationPipe.stripProtoKeys源码纠正，原golden不改。
- **R DTO返回：** class实例包含own undefined字段，collector显式编码为`__undefined`；null/undefined root可变默认DTO实例，成功primitive/空数组保留原形。Query Number字段的数组不被整体压成数字。候选在identity.validation新增窄`transform_identity_dto(dto,value)->object`保留这个验证/转换边界，路由的Pydantic模型只接已验证字段并以fields_set区分缺省/null；共享commands仍归A。
- **R H05–H07：** UserVO十字段与AuthUser六字段、角色list/create四字段及get/update五字段、原path前导零、空update、重复email差别均有HTTP与库状态。重复有效roleCodes真实404且message保留尾空格`角色不存在: `；无效角色创建留下user，软删用户的关系仍阻止删role。注册需验证响应true，status0先禁用；显式status1/verified0才未激活。激活重复、验证码冷却/重用/空白、密码修改前后旧token、logout后旧token均实采。
- **范围限制：** 本组只观察HTTP服务与PG/Mongo/Redis状态；SMTP原始wire/故障、逐SQL内部事务/并发由A/C/root专题另证。旧版本完整same-input承接、图/ES/Rabbit三管线与完整验收未据本组宣称完成。Python RED/GREEN与独审由实施记录单独列明。

### Python 实库回放的动态值边界

498 原 HTTP 请求保留原输入顺序、响应和三存储 before/after；Python 使用独立 PG schema/Mongo collection、Redis DB10/11/12 的唯一 owner，以及测试内 port0 回环 SMTP。只有当前 owner 的键可清理，不 FLUSHALL、不访问原 DB1–6 或整链 DB13–15。

- 雪花 ID/ObjectId 按原行实体和响应绑定，raw path userId 前导零在绑定后仍逐字符保留；JWT 先验证同合成 secret 的 HS256、五 claims 与过期区间，才绑定签名随机时刻。HEAD 保持空 body，并各自核对应同应用 GET bytes 的 Content-Length，沿 v1 JSON 语义比较而不改变全局序列化。
- 每个首次出现的 bcrypt hash 必须由该次原输入的 password/newPassword 在原、新 hash 上均 compare=true，cost=10 且格式有效，随后同一 hash 不可重新绑定。种子 hash 保持原 bytes；不能删掉 password 列。日期格式与既有行每字段变更/未变关系继续检查。
- Redis 全键名/type/value 与两键出现/删除逐次比较；token/code 仅在真实原 redis_bind 步骤与新 Redis 实读后绑定，验证原长度/字符域。PTTL 为独立运行时钟：每键必须保留持久/到期类别、源 24h/10min/60s 上界，并核本轮剩余寿命随实际耗时递减；不把键缺失、TTL 重置或数值内容抹去。

这些是测试观测投影，不改生产密码/JWT/随机/时钟，也不把回放成功预写为事实。

### 表单数组 R→实现修正

原 default 的 form-role-array-0..5 六请求固定：重复 `roleCodes[]`、重复标量、`[0]`/`[2]` 均通过 DTO 后404；`[x]` 与空标量保持三项/两项400。锁定 qs6.15.3 `lib/parse.js` 的 parseValues/combine、parseObject 与 compact 将重复[]合并到同一层。Python v1 body_reader 原为标量 DTO 保存拒绝形状，重复[]错误成为嵌套 list；本版真实 HTTP RED 与独立六表单 RED（1失败/5通过）确认。只将两个已解析 list 同层连接，未改变旧 JSON、字符集、大小、参数数量/深度、路由或认证顺序。

## 9. 首次实现 CI 的 SDK recipe 导入排序修复映射（代码之前）

2026-12-02，实现提交 `fffce7a` 的 [CI46833034048](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46833034048) / job143294595909 在 Ruff I001 停止：`scripts/legacy_v8/http_sdk_capture.py` 将同包 `launch` 导入放在 `http_dto_cases` 之前，并以空行分开。root 的 `.local/v8-static-check-cached-diagnostic-017.log` 显示缓存检查通过，`v8-static-check-nocache-017.log` 与本次独立 `ruff check --no-cache scripts/legacy_v8/http_sdk_capture.py` 均复现唯一 I001；缓存最初形成原因未确定，不推断业务或原输出有误。失败 CI 未执行后续完整 suite，不能记为验收通过。

| 固定原事实 / 失败 | 本次最窄调整 | 必须保留与验证 |
| --- | --- | --- |
| 原固定 v8 `7c36ac86` 的 ValidationPipe、632 DTO 和 13 primitive 输入不变 | recipe 仅按 Ruff 交换两条同包 import 并去掉中间空行 | 不改 collector、输入生成、生产实现或原 expected；全仓 format/check 均 `--no-cache`、全范围 mypy、Node 语法通过后才重采 |
| 旧 `sdk/manifest.json` 及 default/email-verify/no-review 的 provenance 均绑定排序前 recipe SHA `3ecb340bda2013730ca4f72e177f4fd549ad0ff768c32c5d9692f65de8a3185c` | 先按原 bytes 保存 `scripts/legacy_v8/archives/http_sdk_capture-before-ci.py.txt`；四份旧 provenance 中只有此 recipe 显式指向历史快照 | 旧 `sdk` 三文件和其余 HTTP 档案、旧 manifest 条目原值/字节保留；其余旧 recipe 仍验证实际文件，不放宽校验 |
| 改 recipe 后必须由实际原程序重新生成 R | 在不存在的 `tests/fixtures/contracts/v8/http/sdk-ci/` 运行固定原 SDK collector；外层 `capture-run.json` 保留运行时间、退出码和始末绑定 | 四 recipe 运行前后 hash 相同；新 manifest 绑定当前 recipe，inputs 与全部 observed 原 bytes 均须等于旧 632+13；顶层 manifest 只新增新档案条目 |
| 正式 CLI 三时刻绑定 187 文件 | 只读核验本次 scope 与绑定文件交集及当前 digest | 不修改 CLI、生产、全链路、CI 配置或其他版本；不以此限定修复替代完整 Linux CI |

本节先于 recipe/测试改动记录；新 R、静态和限定测试此刻均未执行，后续实际结果追加至本节。

### 本次实际修复与验证

- 排序前 recipe 已原 bytes 保存到上述 `.py.txt` 历史快照，SHA 仍为 `3ecb340b...8a3185c`。当前 recipe 只调整两条 import 顺序/间隔，SHA 为 `a4e67a574ea98677260a2e1b5b70ab2a4ef5553d2b96814964ca3ed81ba4dff2`；无生产或 collector 算法变动。
- 新重采测试先真实 RED：`sdk-ci` 尚不存在，1 failed/646 deselected；日志 `.local/v8-sdk-ci-red.log`。历史四份 provenance 仅该 recipe 改为读取明确的原快照，其余仍核实际文件；632+13 原断言未改。
- 正式重采前，全仓 `ruff format --check --no-cache .` **637文件通过**、`ruff check --no-cache .` 通过；`mypy --no-incremental src scripts migrations tests/contract/comparison.py` **253文件通过**，`node --check scripts/legacy_v8/http_sdk.cjs` 通过。额外锁检查首次因宿主 uv cache 访问权限失败，保留诊断；改用独立 `.local/uv-sdk-ci-cache` 执行 `uv lock --check --offline` **95包通过**，未改锁或依赖。证据 `.local/v8-sdk-ci-pre-capture-002-gates.json` 及对应日志；测试补全始末绑定断言后，全仓无缓存 Ruff 再通过才启动 collector。
- Node **v22.23.2** 实际执行固定原 collector，exit **0**，输出 **632 DTO / 13 primitive**。新 [sdk-ci/manifest](../../../tests/fixtures/contracts/v8/http/sdk-ci/manifest.json) 和 [运行始末绑定](../../../tests/fixtures/contracts/v8/http/sdk-ci/capture-run.json) 保存当前四 recipe/source manifest/collector manifest 的绑定；四 recipe 始末 hash 一致，源85文件/compiled232文件由原 launcher 在运行前后逐文件核验。新 inputs/observed 与旧 `sdk` **精确 bytes 相同**，不是复制旧结果或只更新 hash。
- 顶层 HTTP manifest 仅插入四个 `sdk-ci` 条目，旧条目文本、值和其余字节不变；旧 `sdk` 三文件及所有既有 HTTP 档案不重写。最终限定 `tests/unit/identity/test_v8_http_dto.py` **647 passed / 0 skipped / 1.17秒**（645行为+2 provenance）；日志/XML `.local/v8-sdk-ci-green.*`。
- 正式 CLI startup/ready/ending 三份各187绑定全部仍与实际文件一致，digest 均为 `dc919feeff26400e0ed927cac951c30549165048e2dc620c00be612883b3375a`，不绑定此次 recipe；详见 `.local/v8-sdk-ci-cli-bindings.json`。本次未重跑完整多服务 suite 或声明新 CI 通过，root 独立复核与新实现提交 Linux CI 仍待完成。
