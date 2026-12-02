# v8 共享接口与唯一文件所有权映射

2026-12-02；固定 Nest v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`。Python v8 从已验收并合并 v7 的 main `bad3e047b8635bb67f32628c6b695a2be0f2ca91` 创建，关联 [Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)。这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原版。

依据 [总映射](source-mapping.md)、[规格](spec.md)、[身份存储](identity-storage-mapping.md)、[HTTP](http-mapping.md)、[Auth 流程](auth-flow-mapping.md)、[Redis/SMTP](infrastructure-mapping.md)、[迁移](migration-mapping.md)、[契约](../../contracts/v8.md)与[计划](../../superpowers/plans/2026-12-02-v8.md)。本文初始确定唯一writer和候选接口，映射先行提交时全部原R未执行；后续身份R001的收敛见末节，其他接口依各专题D/R，不把本页候选当实现通过。

**S** 为固定应用/DDL/锁事实，**D** 为已查前版实现或依赖推导，**P** 为目标候选，**R 待证**为原实际运行尚未完成。下列新增接口均 P；注解描述可表达的值，不为原业务增加输入校验。新原 R 改变理解时，先更新本稿再实施。

## 1. 唯一 writer 与最小拆分

| Writer | 唯一生产范围 | 共享交界 |
| --- | --- | --- |
| A | `modules/identity/models.py`、`storage_models.py`、`store.py`、`errors.py`、新 `user_service.py`、`role_service.py` | 公共模型、命令、返回值、IdentityStore 与身份错误由 A 独写；不写 AuthService、Settings、迁移、路由或 Redis/SMTP |
| B | `identity/router.py`、`guards.py`、`schemas.py`、`validation.py`、`transport.py`；新用户/角色 router/schema；必要 `app/body_reader.py`、`app/transport.py` | HTTP/DTO/wire 序列化与 URI/body/guard 顺序；IdentityServices 声明由 B 写，root 构造。新文件精确命名由 HTTP 专题保持一致，不把业务 command 重复定义成另一共享模型 |
| C | `integrations/redis`、`integrations/mail` 技术适配及局部 models；`identity/email.py`、`email_activation.py`、`password_reset.py`、`verification_ports.py` | 业务 key/TTL/邮件文本在 identity 小服务，SDK 参数/wire 在 integrations；不写 A 用户仓储或 root AuthService/配置/生命周期 |
| root | 现 `identity/service.py` 的 AuthService；`app/identity.py`、factory/lifespan/error_handlers；core.config、Alembic、依赖锁、deploy/CI、整体 E2E/CLI | 向 A/B/C 提交共享声明需求，不并写其文件；body/transport 此版归 B，不与 B 同时编辑 |

现 `identity/service.py` 同含 UserService/AuthService。**只迁出 UserService 到 A 的 `identity/user_service.py`，root 保留 AuthService，并显式 `from .user_service import UserService as UserService`。** 新 RoleService 对应源独立角色服务。无需再移动 AuthService、复制类、子类代理或通用 service 框架，不因文件行数拆分。

已只读核：`app/identity.py` 与三个 identity 测试沿旧路径导入 UserService；guards 沿旧路径导入 AuthService；`test_v7_identity_services.py` 动态 import 后构造两个类；`test_v7_identity_service_storage.py` patch 的是 users 实例 `validate_credentials`。重导出必须是同一 class，类/实例 patch 保持；没有发现依赖 `identity.service` 内 hash/clock 模块函数的既有 patch。对 app 模块早绑定符号的 patch 仍应在原 app 位置，不宣称 reexport 能转发任意未来模块变量替换。

映射提交、对应原 R 与有效 RED 完成后，实施时先由 A 准备原 UserService 的同语义迁出，root 顺序删除旧定义并重导出，核类方法/导入/patch 后再分别实施 v8 变化。此顺序只为文件唯一写权，不改变服务调用顺序；本轮尚未迁出任何代码。

## 2. A 公开模型、命令与错误（P）

| `modules/identity/models.py` | 候选合同 |
| --- | --- |
| AuthUser / LoginResult | 原六字段身份与既有登录返回保持；不加入 verified/status/password，不改变 JWT payload。raw sub 查询仍 object/UNDEFINED，不统一 str |
| UserRecord / UserRow | 新 `email_verified:int`，保留 12 列原意义；默认 1 的构造兼容方式在 R 后定，不能以 bool/enum 清洗 smallint9 |
| RoleRecord / UserRoleRecord | 原 5/4 列不变。读值和 save 后源对象的可观察值分开核；不能只以 DB reload 替代源返回对象 |
| NewUserValues / 必要 save 输入 | 新 email_verified、管理员 avatar；只写源明确提供的字段，UNDEFINED/null 分开；沿既有 save_new_user/save_new_link 调用边界 |
| RegisterCommand / RegisteredUser | RegisterCommand 原四字段保留；服务 keyword flag 另传。RegisteredUser 保留 user_id，新增 `email_verification_required:object=UNDEFINED`，容纳 direct `flag && !!email` 的结果 |
| RegistrationResult / MessageResult | 前者 user_id/message 加可省略 email_verification_required；后者 message。正常未验证注册不输出 false/null 键；B 只按原返回形状序列化 |
| UserVO | id/username/email/real_name/avatar/status/last_login_at/created_at/updated_at/role_codes；与 AuthUser 分开 |
| UserPage / UserStatistics | page 为 items/total/page/page_size；stats 为 document_count/view_count/like_count/comment_count。JS Number 范围/舍入由 R 决定，不自动用无限精度输出 |
| CreateUserCommand / UpdateUserCommand / UpdateProfileCommand / UserQuery | 字段对应源 DTO；query status/page/page_size 保留 null 与缺省；业务输入默认 UNDEFINED，不在 dataclass 复制 Pydantic 校验 |
| CreateRoleCommand / UpdateRoleCommand | name/code/description 与源一致；UpdateRole.status 为 object 可表达宽值，原 DTO 没有 Int/enum 校验；role_code 不成为 update 输入 |

复用 `core.json_values.UNDEFINED`。HTTP DTO 允许/拒绝、camelCase 和 primitive conversion 由 B，领域模型不提前把所有缺省/null 抹平。源 direct 坏输入仍应在对应业务/SDK 阶段失败。

`identity/errors.py` 由 A 增加候选 `IdentityBadRequest(message)`，root 映 HTTP400；既有 IdentityNotFound/Unauthorized/Forbidden/Conflict 的404/401/403/409保持。Redis/SMTP 原始异常由 C 上抛，只有 root AuthService 的源 catch 转业务错误；cleanup 再失败可以覆盖原错误，不 blanket400/401。

## 3. A 用户、角色与存储端口（P）

UserService 仍 `(*, store:IdentityStore, passwords:PasswordCodec, ids:IdGenerator, clock:Clock)`；RoleService 为 `(*, store:IdentityStore, ids:IdGenerator)`。复用已有 IDs/密码/应用 Clock，数据库生成时间不改成应用时钟。

既有 `core.security` 端口保持：PasswordCodec 的 async `hash(password:str,rounds:int)->str` / `compare(password:str,encoded:str)->bool`；JwtCodec 的同步 `sign(payload:dict[str,object],*,expires_in:object)->str` / `verify(token:object)->object`。服务仍按源显式传 rounds10，类型注解不预先校验 direct 坏输入，verify 不提前假定返回 dict；不因本版改密/激活重写密码或 JWT 原语。

| UserService async 方法 | 候选输入/返回与交界 |
| --- | --- |
| 现 find_by_username/find_by_id_or_throw/build_auth_user/validate_credentials/assign_role/touch_last_login/get_user_ids_by_role_code | 保留原公开名及 object 宽输入；只在 validate_credentials 的 status 检查后加 verified===0，build/refresh 不加该检查 |
| `find_by_email(email:object)->UserRecord\|None` | PG 原值/deleted=false，供 root send/reset；不 lower |
| `register(command:RegisterCommand, *, require_email_verification:object=UNDEFINED)->RegisteredUser` | root 正常传 strict 配置 bool；source direct 省 flag 仍可表示；保留 user-save→assign-role |
| `create_user(command:CreateUserCommand)->str` | 返回 ID，B controller 必须再调用 get_user_vo；不在 create 内省掉第二次读取 |
| `update_user(raw_id:object,command:UpdateUserCommand)->UserVO` / `update_profile(raw_id:object,command:UpdateProfileCommand)->UserVO` | 省略/null分开；先save再role查询，不重置verified |
| `delete_user(raw_id:object)->None` | 只软删 user，无角色/文档/索引清理 |
| `page_users(query:UserQuery)->UserPage` / `get_user_vo(raw_id:object)->UserVO` | 原分页/count→Promise.all role 查询；不给数据库/HTTP增加排序 |
| `get_user_role_codes(raw_id:object)->list[str]` / `replace_roles(raw_id:object,role_codes:object)->object` | 后者保留原输入数组返回与宽输入；按原 roles 查询序逐save，不set去重；B响应userId仍原path |
| `list_all_roles()->list[RoleRecord]` | 对应原 U318–322 的公开方法，与 RoleService.list_all 可复用同一只读 store 方法 |
| `change_password(raw_id:object,old_password:object,new_password:object)->None` / `reset_password(raw_id:object,new_password:object)->None` | compare/hash/save顺序；不撤token |
| `activate_email(raw_id:object)->str` / `reset_password_by_email(email:object,new_password:object)->None` | A 只做 PG；前者已验证分支不改status；Redis先消费/后删除属于 root |
| `get_user_statistics(raw_id:object)->UserStatistics` | user→COUNT→SUM，按author/deleted，不跨层调用文档API |

RoleService 五个 async 方法：`list_all()->list[RoleRecord]`、`get_by_id(raw_id:object)->RoleRecord`、`create(command:CreateRoleCommand)->RoleRecord`、`update(raw_id:object,command:UpdateRoleCommand)->RoleRecord`、`delete(raw_id:object)->None`。返回模型保留 source save 行为，B 按 list/create 与 get/update 差异投影 status。

`IdentityStore` 协议与 `PostgresIdentityStore(postgres:PostgresDatabase)` 保留现九方法。新增候选 `find_user_by_email`、`find_role_by_id`、`enabled_roles_by_codes`、`list_enabled_roles`、`query_users`、`save_user(current,target,*,provided_fields=...)`、`save_role(current,target,*,provided_fields=...)`、`delete_user_links`、`count_role_links`、`remove_role`。save 的字段 mask、返回值、TypeORM预读/diff/缺行INSERT须原 R 收敛，当前不宣称已冻结算法。

**统计唯一选定两个只读端口：** `count_authored_documents(raw_id:object)->int`、`sum_authored_document_metrics(raw_id:object)->dict[str,object]|None`，均由同一个 PostgresIdentityStore/engine 执行；raw SUM 留 UserService 做源 Number 转换。不新增 documents 模块接口、不把 COUNT/SUM 合并或放进同一快照事务。分页 query_users 同样保留 getManyAndCount 实际多 SQL/lazy count，端口数量不代表 SQL 数量。

## 4. C 技术模型与小服务端口（P，已与 C/root 协调）

| 公开位置 | 最小候选 |
| --- | --- |
| `integrations/redis/models.py:RedisConfig` | host/port/password/database 均 object；root 先应用源默认和 password\|\|undefined。C 不因 Python 字段类型提前拒字符串或补新默认 |
| 同模块 RedisStore 协议 | async `get(key:object)->str\|None`、`set(key:object,value:object,ttl_seconds:object=UNDEFINED)->None`、`delete(key:object)->None`、`ttl(key:object)->int`、`close()->None` |
| `integrations/mail/models.py:SmtpConfig` | host/username/password/from_address 为 object；port:float 为 JS Number 结果，secure:bool 为源严格字符串比较结果；不是 Python SDK 自动选择的默认 |
| 同模块 MailMessage / Mailer | MailMessage(to:object,subject:str,text:str,html:str)；Mailer async `send(message)->None`，保留原message文本/HTML/地址输入。SMTP close/verify 是否存在及顺序待SDK/R，不先加no-op或启动验证 |
| `identity/verification_ports.py:ActivationTokens` | async `create_token(user_id:object)->str`、`consume_token(token:object)->str\|None`、`delete_by_token(token:object)->None` |
| 同模块 ResetCodes | async `set(email:object,code:object)->None`、`get(email:object)->str\|None`、`get_ttl(email:object)->int`、`verify(email:object,code:object)->bool`、`delete(email:object)->None` |
| 同模块 IdentityEmail | async `send_activation_email(email:object,username:object,token:object)->None`、`send_reset_code_email(email:object,username:object,code:object)->None` |

C 的 EmailService 由 root 注入 `mailer` 与 `public_url:object`（按源 APP_PUBLIC_URL 默认处理）；邮件 subject/text/html/链接拼接在此业务类。技术 Mailer 不清 Redis，不更新 PG。Activation 服务只依 Redis 与独立的可控 bytes entropy；ResetCodes 只依 Redis；不把 verify/delete 合并，也不增加读用户的依赖。

Redis close 保留源 `await quit()` 的边界；构造/自动连接/offline queue/retry/QUIT等待/错误的实际语义须 ioredis5.11.1 与固定原 R，不预先加 initialize-await-ready，不把 maxRetriesPerRequest3说成只重连3次。SMTP实际 mailer2.3.7/nodemailer9.0.5、TLS/STARTTLS/timeout/close待新原SDK及回环R，不能拿锁里的optional nodemailer8代替。

token/email/code 的 object 是 direct 与 UNDEFINED 可表达宽度，不表示 HTTP 始终原样传数组。**D：Nest11.1.28 ValidationPipe.transformPrimitive 会对 metatype String 的非undefined `@Query('token')` 值执行 String；** v8 compiled 与 Express query 的具体形状尚待 B 原 R。B 保留这一步，不用 FastAPI Query(str) 自动规则或新 DTO 抢先改变错误。

## 5. root AuthService、配置与 app（P）

AuthService 保留在 `identity/service.py`，原 `users/tokens/access_expires/refresh_expires` keyword 名称不变；新增候选 `email:IdentityEmail`、`activation:ActivationTokens`、`reset_codes:ResetCodes`、`require_email_verification:bool`、可控 `random:Callable[[],float]`。root 正常配置严格比较后传 bool；UserService direct flag 仍宽。

保留 login/register/refresh/get_me/build_auth_user/get_reviewer_ids；新 async `verify_email(token:object)->MessageResult`、`send_reset_code(email:object)->MessageResult`、`reset_password_by_email(email:object,code:object,new_password:object)->MessageResult`。B DTO解包传参，source catch范围/调用顺序由 [Auth流程](auth-flow-mapping.md)锁定：

1. register：PG user/link→create_token（catch外）→send邮件；仅发信失败才cleanup→400，cleanup再失败覆盖；普通分支不输出verification键。
2. verify：Redis consume双键→PG activate；PG失败不恢复token。
3. send reset：PG查邮箱→RedisTTL阈值→Math.random生成码→SET（catch外）→邮件；失败DEL→400。
4. reset：Redis verify→PG hash/save→DEL；PG失败保留code，末DEL失败保留已改密码。

激活的 crypto.randomBytes32 在 C，重置码 Math.random 在 root；各自可控，不改成同一新算法。冷却读取 Redis 服务端 TTL，不用新应用 Clock 重算。新依赖没有 silent no-op 业务默认；旧直接构造测试按真实新依赖显式注入受控端口，不能用可选空值掩盖未装配。

root Settings 保留本版12字段的 raw/缺失意义：REQUIRE_EMAIL_VERIFICATION、APP_PUBLIC_URL、MAIL_HOST/PORT/SECURE/USER/PASS/FROM、REDIS_HOST/PORT/PASSWORD/DB。源默认、strict字符串、JS Number、password\|\|undefined 在 root 装配转换，再给 C typed config；真实SDK接受性仍待R。源 AppModule 无条件构造 Redis/Mailer，不用 require_email_verification 关闭资源。

B 声明的 `IdentityServices` 保留 auth/tokens，新增 users:UserService、roles:RoleService；root `app.identity` 是唯一实际构造处，填入 AuthService 持有的**同一个 users 实例**及同一个 PG。无需另建管理 DI 容器。guard 仍只依 auth/tokens，容器不存请求当前用户。

factory 保留明确 `identity_store` 注入与无PG时的 UnconfiguredIdentityStore；新增store动作仍明确报未配置，禁止意外连接默认库。root管理新技术资源的构造/释放，C仅提供已证端口；B负责body/URI，root不并写其文件。0004升级按 [迁移映射](migration-mapping.md)，不自动启动建表/seed/stamp。

## 6. B HTTP、旧 actor 与不新增业务的边界

本版41业务操作由 [HTTP映射](http-mapping.md)逐项定义：旧21，加 users11/roles5/auth4。新管理路由的 ADMIN 与当前用户操作 JWT 区分；没有新增 ownership筛选、REVIEWER全局管理豁免或最后ADMIN保护。既有5个 ADMIN/REVIEWER文档/审核操作保持原规则。

`POST /auth/logout` 为源受保护 Controller 消息返回，B直接保留；没有 AuthService.logout/revoke、token黑名单或 Redis 会话删除端口。修改密码/邮箱/角色不主动撤销token，后续guard实时数据库查询维持原影响。

旧文档create/update/upload actor、ReviewService reviewer的nullish/UNDEFINED保存mask、旧v1恢复和已有publisher/worker接口均保持。若完整回归需要新身份构造，只在已映射的调用边界补依赖；不改旧golden、不绕认证、不全块忽略SQL/恢复字段。

## 7. 实施交接与未决项

1. 本版全部正式映射独审、先行提交后，root才导出/原锁构建；此稿没有授权以未执行的原R写Python expected。
2. A 先协调models/errors/store候选，C先协调技术models/verification ports，B协调DI字段，root协调配置/迁移/资源。每个公共文件只有表中writer，消费者只提交需求。
3. 最小 UserService迁出与root旧模块reexport顺序交接；随后各scope原证据→有意义RED→最小实现。接口宽度或返回模型变化先改映射并通知消费者。
4. 未决必须用原R收敛：TypeORM新save/remove/分页JOIN/lazyCount/并发、rawID泛型计划、SUM Number、role status坏值、direct flag、Primitive String、Redis/SMTP实际SDK/lifecycle/异常；不以候选注解或Python库默认裁定。
5. 来源指纹见[身份源表](identity-storage-mapping.md#7-固定源与已验收-python-基线指纹)与各专题。任何collector修改先过统一静态门禁再真实重采，保存旧raw/失败；不只换manifest hash冒称来自新配方。

本节保留初始映射的交接次序；最新原证据与接口收敛见下，不标实现或整版accepted。

## 8. A 身份 R001 后的共享签名收敛（先于 RED/实现）

[身份352输入/6seed原证据](identity-storage-mapping.md#8-身份原-r001-与实施前接口收敛)已完成；A对B/root先通知以下实际差异，其余方法名/writer不变：

- `UserRecord.email_verified:int=1`；`NewUserValues.email_verified`默认1、avatar默认UNDEFINED，旧正常直接构造可表达原默认列，不能把SimpleNamespace缺属性的旧fake当生产宽度自动修补。
- `RoleRecord.status:object`、`UserVO.status:object`；原save成功返回可保留status字符串，数据库读取仍整数。`UserPage.page/page_size:object`保留direct返回的原类型。
- `RegisteredUser/RegistrationResult.email_verification_required:object=UNDEFINED`，`MessageResult(message:str)`；普通Auth注册wire不输出false/null键。UserService.register维持keyword `require_email_verification:object=UNDEFINED`。
- Store两个保存入口收敛为 `save_user(user:UserRecord)->UserRecord`、`save_role(role:RoleRecord)->RoleRecord`；source只接entity，内部按id再读最新行做diff/INSERT，返回源实体与数据库generated字段的合并结果，不是整体reload。撤销初始候选current/target/mask参数，不新增CAS/事务或provided-fields抽象。
- 统计两个端口签名不变，但 `count_authored_documents(None)` 的find-options忽略author谓词与`sum_authored_document_metrics(None)`的QueryBuilder NULL绑定实际不同，不能合并一套过滤构造。

A先写原R驱动RED，再落公开模型/端口；root独占旧service.py，待A通知UserService新路径可用再顺序移除旧定义并同类reexport。此段不表示代码已落盘或其他scope R已完成。

A身份公开模型/端口现已按上述R收敛落盘：UserRecord.status也保留object以承载save后原实体字符串状态，普通PG读取仍int；UserService已迁入user_service.py，root旧service.py同class重导出。create/update/page/roles/统计与全部原身份R的Python限定验证正在进行，尚不表示整版验收。
