# v8 用户、角色与身份存储映射

2026-12-02。固定 Nest v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`，对照 v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`。Python v8 从已验收并合并 v7 的 main `bad3e047b8635bb67f32628c6b695a2be0f2ca91` 创建，关联 [Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)。

这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原版。本稿初始映射提交 `2a982086a3a92a3eb6e936ae5c22b4c8663f9a61` 时全部原 R 未执行。其后统一静态门禁放行的身份原 R001 已完成，见末节；未标已R的 SDK/HTTP/其他专题仍待证，Python尚未验收。

入口：[规格](spec.md)、[总映射](source-mapping.md)、[共享接口与所有权](interface-mapping.md)、[HTTP/DTO](http-mapping.md)、[迁移](migration-mapping.md)、[Auth流程](auth-flow-mapping.md)、[契约](../../contracts/v8.md)、[实施计划](../../superpowers/plans/2026-12-02-v8.md)。配置、显式迁移和跨 PG/Redis/SMTP 的 AuthService 编排由总映射协调；本稿只拥有身份模型、仓储、UserService、RoleService。

需求对应：R8.1用户管理、R8.2角色CRUD、R8.3统计由本稿主映射；R8.4激活/R8.5邮件重置只承担其中PG动作，R8.6旧身份回归、R8.7新列/资源与R8.8完整交付由对应专题共同验证。

## 1. 证据级别与固定源边界

- **S**：本版固定 Git blob 的应用、实体、DDL、锁声明，源码行号均指该 SHA。下文 U=`src/user/user.service.ts`，R=`src/user/role.service.ts`，UC=`src/user/user.controller.ts`，RC=`src/user/role.controller.ts`。
- **D**：已验收 Python v7 的真实实现、前版已查 SDK 或从源码作出的推导。TypeORM 0.3.27、pg 8.22.0、bcryptjs 3.0.3 的版本沿锁未变，但 TypeORM 的 pnpm peer 上下文新增 ioredis；不能把旧安装目录冒充 v8 SDK/compiled 证据。
- **P**：Python 职责及接口候选；注解不增加运行时校验。原 R 如改变宽值、SQL 或返回对象认识，先更正本稿和接口映射，再做 RED/实现。
- **R**：固定原 v8 实际运行的输入、调用/SQL、结果、存储前后及故障观察。本稿所有 IS8 项仍待运行，不以 TypeScript 类型或 Python 预期代替。

源 `user.module.ts:12–23` 为 UserService 注入 User、Role、UserRole、Document 四个 repository，为 RoleService 注入 Role、UserRole；共享原数据源。目标继续复用已有 `PostgresDatabase`，不新增身份连接池，不经 Mongo/ES/Graph 读取用户统计。

## 2. 表、默认、迁移与返回模型

### 2.1 唯一 DDL 增量（S）

`init-scripts/postgresql/init.sql:48–80` 与 `entities/user.entity.ts:31–33` 新增 `kh_user.email_verified SMALLINT NOT NULL DEFAULT 1`。身份三表由 20 列变为 21 列：User 12、Role 5、UserRole 4。

| 表/字段 | 固定存储语义 | Python 落点 P |
| --- | --- | --- |
| `kh_user.id/username/password` | BIGINT PK；VARCHAR(50)/(255) 非空；未删除用户名 partial UNIQUE | 现 `UserRow` 与 `UserRecord`；外部 ID 仍 str，direct raw ID 进入原对应查询前不统一 str |
| `email/real_name/avatar` | nullable VARCHAR(100)/(50)/(500)；email 无 UNIQUE/大小写归一 | 现三字段；保存时按原缺省/null/文本绑定，不因 DTO 通过就省略 DB 错误 |
| `email_verified/status` | SMALLINT 非空，默认 1；没有 bool、0/1 CHECK 或枚举约束 | 新 `email_verified` 保留原整数；status 不改 enum；原 9 等可存值不清洗 |
| `last_login_at/created_at/updated_at/deleted` | nullable TIMESTAMP；两个 TIMESTAMP 默认 NOW；BOOLEAN 默认 false | 沿现 Node 毫秒日期读取适配；save 的时间/RETURNING 另做 R，不把 Clock 用于所有数据库时间 |
| `kh_role` | 5 列不变；role_code UNIQUE；status 默认 1，description nullable | 现 `RoleRow/RoleRecord`；新增管理服务，不新增 role 枚举约束 |
| `kh_user_role` | 4 列不变；PK、user/role 两 FK、(user_id,role_id) UNIQUE、user_id 普通索引 | 现 `UserRoleRow/UserRoleRecord`；不增加级联、去重或自动清孤儿关系 |

既有 7 个索引（含 3 PK）与 2 FK 不变；原三个实体与 DDL 的约束声明差异仍保留。`init.sql:83–101` 三批 seed（3 role、3 user、4 link）原字节不变，user INSERT 省略新列，新库采用默认 1。

原 SQL 只改 `CREATE TABLE IF NOT EXISTS`，没有 ALTER；`app.module.ts` 仍 `synchronize:false`。原脚本重跑到已有 v7 表不能自动升级。**P：root 在现 Alembic 链增加 0003→0004，仅加入该列/默认；旧身份、文档、审核、journal 数据及原 seed 不重写。** down/up、旧行默认 1、未跟踪已有表拒绝接管等由 root 迁移矩阵验证。这是显式升级的工程交付边界，不宣称源已有升级事务或自动恢复。

### 2.2 Entity、UserVO、AuthUser 分开（S/P）

- U68–81 的 UserVO 是 `id, username, email, realName, avatar, status, lastLoginAt, createdAt, updatedAt, roleCodes` 十字段；每次独立查询启用角色，不含 password/deleted/emailVerified。
- U84–102 的 AuthUser 保留已验收六字段 `userId, username, realName, email, avatar, roles`。不能用 UserVO 替换，也不把 emailVerified 加进 JWT 或全局 guard。
- U207–243 分页返回 `items,total,page,pageSize`，没有 pageCount。统计 U381–385 仅 `documentCount,viewCount,likeCount,commentCount`。
- RC 的 list/create 响应不含 status，get/update 含 status；由 B HTTP 映射精确投影，A RoleRecord 仍保存完整实体列。
- `RegisteredUser` 增加可省略的 `email_verification_required` 候选，必须能表达 `UNDEFINED`。U146 的 `flag && !!email` 不是强制布尔转换；正常 AuthService 传严格配置结果 bool，direct 缺省/宽值留 R。AuthService 普通注册响应不输出 false 字段，激活分支输出 true。

## 3. 逐方法源 → Python → SQL/副作用

以下 SQL 说明是 **S 的 repository/QueryBuilder 语义**，不是尚未采到的最终 SQL。ORM 预读、transaction、reload、NULL/default、JOIN 分页/count 省略规则与返回对象的精确行为须 IS8 的 D/R。

### 3.1 读取、认证与已有身份能力

| 固定源 | Python 方法/端口 P | 顺序与不变边界 |
| --- | --- | --- |
| U37–39 `findByEmail` | `UserService.find_by_email` → `IdentityStore.find_user_by_email(email:object)` | email 等值且 deleted=false；不 trim/lower，不按 status/verified 筛，不排序；重复 email 选择需 R |
| U41–54 `findByUsername/findByIdOrThrow` | 沿现同名方法、`find_user_by_username/find_user_by_id` | deleted=false；缺用户抛 404 `用户不存在`；TypeORM findOne 对 missing/null 谓词与 raw BIGINT 宽值保持，不提前校验成 UUID/int |
| U57–65 `getRoleCodes` | 现 `role_codes(raw_id)` | ur JOIN r，ur.user_id 原参数，r.status=1；无 ORDER BY/DISTINCT；不拿前次 canonical user.id 替代 buildAuthUser 的 raw ID |
| U68–81/246–254 | `to_user_vo/get_user_vo/get_user_role_codes` | VO 先用读取的 user，再按其 id 读角色；get_user_role_codes 先检查用户，再按原 raw ID 读角色；controller roles 响应 userId 保留 path 原文本 |
| U95–123 | 现 `build_auth_user/validate_credentials` 扩展后者 | build：用户→status!==1 拒绝→角色；不检查 verified。login：不存在→status!==1→verified===0→compare→角色。status0/verified0 先 `账户已禁用`；status1/verified0 才 `账户未激活，请先验证邮箱` |
| U282–303 | 现 `assign_role/touch_last_login` | assign 查 code 不过滤 role.status→查 pair→已有则返回→分配 link ID/save；touch 仍原 update(rawId,new Date)，不加 deleted/status 条件或 affected=0 拒绝 |
| U305–322 | 现 `get_user_ids_by_role_code`；新增 `list_all_roles` | reviewer IDs 仅 user.status1/deleted=false，**不滤 role.status**；无排序。list_all_roles 按 role.status1/roleName ASC；虽无新 controller 直接调用，也映射原公开方法 |

前版密码/JWT 原语、raw sub 查询及日期/UTF8/BIGINT adapter 继续保留；新的 null/数组/非法 ID、prepared generic plan 与空结果不应绕过原数据库输入校验，须在新增查询上验证，不能全局换掉旧 helper。

### 3.2 注册、管理员创建、修改与删除

| 固定源 | Python P | 调用与失败保留 |
| --- | --- | --- |
| U126–162 `register` | `register(command, *, require_email_verification=UNDEFINED)` | username 查重 409 `用户名已存在`；email 真值才查重 409 `邮箱已被使用`；再 ID→计算 needVerify→hash10→save user(status/verified 均 0 或 1)→旧 assign_role(USER)→返回 ID/原计算 flag |
| U166–188 `createUser`、UC64–66 | `create_user(command)->str`；B 再 `get_user_vo(id)` | 只查 username，不查 email；ID→hash10→save user，status=`dto.status ?? 1`、verified1、文本 nullish→null；roleCodes?.length 真用原输入，否则 USER→replace_roles→返回 ID→controller 第二次读 user/role |
| U191–199 `updateUser` | `update_user(raw_id,command)->UserVO` | 查未删用户→email/realName/avatar/status 仅 !==undefined 才赋值→save→to_user_vo；显式 null 保留。空 DTO 仍调用 save，最终 SQL/no-op 时间由 R 决定 |
| U325–332 `updateProfile` | `update_profile(raw_id,command)->UserVO` | 同上但没有 status；没有 email 查重、verified 清零、重发邮件、token 更新或索引写入 |
| U201–205 `deleteUser` | `delete_user(raw_id)->None` | 查未删用户→deleted=true→save；user_role、文档、审核、索引均不清理。不阻止自删/最后 ADMIN 删除；之后请求走既有实时查询 |

原没有包住 username/email 检查、user save、link save 的跨步骤事务；并发重复由实际约束决定。用户名有 partial UNIQUE，email 没有 UNIQUE。hash 失败已经消耗 user ID；角色不存在/禁用、delete/save link 或最后 VO 读取失败，先提交的 user 或关系仍保留。不能因为“注册失败”删除 user、清角色或接入文档 journal。

同名软删重建、ID 碰撞、读取后并发修改、缺行 save 的 INSERT，以及 `undefined` 跳过列与显式 null 的差别须按 TypeORM 实际 save 映射。不能直接把本段所有 save 当 SQL UPDATE，也不能把每次 save 的内部事务说成整个服务原子。

### 3.3 分页、角色全替换与统计

**分页 U207–243：** `page=query.page ?? 1`、`pageSize=query.pageSize ?? 20`；仅 deleted=false 为固定条件。keyword?.trim() 真才添加三列 OR ILIKE `%trim%`，保留用户 `%`/`_` 通配；status 仅 !==undefined 才过滤，null 与省略不同；roleCode 真才 inner join ur/r，条件含 code、没有 role.status=1。按 created_at DESC、无 ID 次序补充，skip/take 后 getManyAndCount，再 `Promise.all(users.map(toUserVO))`。并行角色读取的发起、失败与兄弟任务行为需原 R；不改成单个角色聚合查询或串行提前停止。

**角色替换 U257–279：**

1. find_by_id_or_throw；roleRepo.find 使用 `roleCode IN(input)` 且 status1，没有 ORDER BY。
2. 比较实际 roles.length 与原 input.length；不等时按原 input.filter 缺失 code，再 join(', ')，404 `角色不存在: ${missing}`。重复有效 code 可能触发空 missing 的错误（D，待 R），不去重。
3. delete 全部旧 user_role，再按 **role 查询返回顺序** 逐次分配 ID/create/save，最后返回原 roleCodes 数组，不返回查询排序后的 code。
4. delete 或第 N 次 save 失败、并发替换、唯一/FK 冲突保持原残留；无整段事务、CAS、自动重试或恢复。

**统计 U368–386：** 先 find_by_id_or_throw；再 documentRepo.count 按 authorId 原 raw ID、deleted=false；再另一条 SUM(view_count/like_count/comment_count)，同过滤、COALESCE0。返回每个 SUM 经 `Number(raw?.field ?? 0)`，大整数舍入由 JS Number 语义/原 R 决定，不保留更高精度而改变 JSON。两次查询可观察到不同瞬间，不添加事务快照。只按 authorId，不改 createBy，不筛 Published/public/team。

目标唯一落点为 `PostgresIdentityStore.count_authored_documents(raw_id)` 与 `sum_authored_document_metrics(raw_id)`，复用已有 DocumentRow 与 **同一个 engine/session factory**。不新建 documents 统计服务/端口，不调用文档详情、正文或索引；两次 await/查询保持独立。

### 3.4 密码、激活与角色管理

| 固定源 | Python P | 原顺序/错误 |
| --- | --- | --- |
| U334–344 | `change_password(raw_id,old_password,new_password)` | 查 user→compare 旧密码→false 时 400 `原密码错误`→hash10→save；没有修改 login 时间/撤销 JWT |
| U346–350 | `reset_password(raw_id,new_password)` | 查 user→hash10→save；无旧密码比较 |
| U352–357 | `reset_password_by_email(email,new_password)` | find_by_email→无用户 404 `该邮箱未注册`→hash10→save；Redis verify/末尾 DEL 留 root AuthService，不挪进 store |
| U359–365 | `activate_email(raw_id)->str` | 查 user；verified===1 返回 `账户已激活，请直接登录`，**不改 status**；否则 verified/status 皆置1→save→`账户激活成功，请登录`。Redis token 已由上层消费，不做失败补偿 |
| R23–30 | `RoleService.list_all/get_by_id` | list status1、roleName ASC；get 只按 ID，不筛状态，无角色 404 `角色不存在` |
| R33–45 | `RoleService.create(command)` | 按 roleCode 查重（含禁用），有则409 `角色编码已存在`；再 ID→create(status1,description??null)→save；不 trim/大写 roleCode |
| R48–53 | `RoleService.update(raw_id,command)` | 查角色→name/description/status 仅 !==undefined 赋值→save；不能改 code。status DTO 仅 IsOptional，非 null 宽值进入仓储的实际转换/错误待 R，不补 Int/enum |
| R56–62 | `RoleService.delete(raw_id)` | 先 get→count 全部 user_role（包括软删/禁用用户的关系）；>0 则400 `角色仍有关联用户，无法删除`；否则 remove 物理删除。count/remove 间竞态与 FK 错误保留 |

邮件修改成功不触发 v3–v5 的三管线；用户/角色状态不会回填既有文档作者、审核人名称或快照。只保持后续 guard/调用重新查询的原行为。

## 4. Python 最小职责与候选端口

精确公共声明归 [interface-mapping.md](interface-mapping.md)，本节说明存储落点；所有新增签名仍 P，原 R 后收敛。

| 文件 | 唯一作者/改动 |
| --- | --- |
| `modules/identity/models.py` | A：UserRecord/NewUserValues 新列及管理员 avatar；UserVO/UserPage/UserStatistics、commands、必要 save 输入与 IdentityStore 新方法；复用 UNDEFINED，不加 DTO 验证 |
| `identity/storage_models.py` | A：UserRow 新列、read/write model 转换，保持其他表、日期/BIGINT/UTF8 行为 |
| `identity/store.py` | A：PostgresIdentityStore 新读取/save/remove/link delete/count/分页与两项文档统计；保留现 9 个方法及已验收绑定行为 |
| `identity/user_service.py` | A：只迁出现 UserService，再逐源扩展本稿方法；业务判断留服务，不下沉通用 SQL hook |
| `identity/role_service.py` | A：对应源 RoleService 的五方法 |
| `identity/errors.py` | A：必要 IdentityBadRequest；既有404/401/403/409不变；root统一400错误映射 |
| 现 `identity/service.py` | root：保留 AuthService，仅显式重导出同一个 UserService 类；迁出与删除旧定义顺序交接，避免双 writer |
| app/config/Alembic；HTTP/DTO；Redis/mail | 分别 root、B、C；不能为方便越权改这些文件 |

新增 `IdentityStore` 候选：`find_user_by_email`、`find_role_by_id`、`enabled_roles_by_codes`、`list_enabled_roles`、`query_users`、`save_user(current,target,provided_fields)`、`save_role(current,target,provided_fields)`、`delete_user_links`、`count_role_links`、`remove_role` 与两项统计。已有 save_new_user/save_new_link 继续逐动作保存。

`query_users` 表示原 getManyAndCount 边界，不许把一个端口误读为只有一条 SQL；需要完整记录 JOIN 分页和 lazy count。`save_user/save_role` 必须区分源实体已提供字段/undefined、预读最新 DB、差异判断、缺行 INSERT、返回源对象与 DB 转换后的值；候选 current/target 不授权 added optimistic lock 或忽略原并发覆盖。R 若要求更窄参数，先修接口，不造泛用 repository 框架。

## 5. 失败、并发与不触发边界

数据库保存内部失败按原 transaction/SQLSTATE/R 映射；服务已完成的独立步骤不撤销。尤其检查：

- 两次并发注册相同 email 但不同 username：应用查重与无 email UNIQUE 的组合；不能加唯一 pending/identity lock。
- 管理员 create 的 role 失败或 controller 最后 get_user_vo 失败：user 已保存，不能删回。
- 全替换角色先 delete，再逐 save；兄弟并发不能用一个“replace all”数据库事务改变可见中间状态。
- 用户 save 以后角色查询失败：接口失败与用户修改同时存在；不能把 toUserVO 移到提交前。
- Role count 为 0 后另一请求插入 link：remove 可能 FK 失败；按原结果，不重试/级联。
- 激活消费 token 在 PG 前；reset PG 在 Redis DEL 前；A 只实现 PG 动作，保留上层故障后果。
- v1 CRUD 的 journal、CAS、补偿/恢复不删除，也不扩展到身份事务。旧 actor/reviewer、publish/worker/recovery 不增加当前用户或新索引副作用。

### 5.1 旧 v7 测试在本版的明确影响（P，先原对照再适配）

| 已有边界/测试入口 | 本版必核影响 | 适配约束与 writer |
| --- | --- | --- |
| `tests/integration/documents/test_v7_migration.py` 及旧 migration head/schema 断言 | 最新 head 将从0003到0004；身份20列变21列，旧列/7索引/2FK/10seed不变；新列默认及旧行值必须独立验证 | root 只适配最新head上下文并新增0004差分，不能删旧0003结构/回滚/冲突断言或改v7原schema golden |
| `tests/unit/identity/test_v7_identity_services.py`、`tests/support/unit_identity.py` 等直接构造/fake | UserRecord新增verified；旧SimpleNamespace没有该属性，新direct返回flag可能UNDEFINED；AuthService新增三个端口/strict flag/random依赖 | A 处理自有模型/服务fake，root/B/C按唯一文件交接处理其调用方；明确旧样本verified1与受控端口，不加生产getattr默认为已验证或silent no-op |
| 原register服务/HTTP/SQL观测，特别 `test_v7_identity_service_storage.py` | **无论邮箱验证开关值如何，只要email为JS真值，v8都新增email精确查重**；因此多一次SELECT、重复email新409，ID/hash/save可能不再到达；假store须有find_user_by_email | 固定原v8用旧同输入重采新对照；不得因为默认flag=false就假定所有v7注册trace/结果不变，也不全局忽略新增SQL |
| 原login/refresh/buildAuthUser与rawsub样本 | login新增status后verified===0检查，compare与role查询可能不发生；build/refresh不增加该检查；旧raw9、未配置store及query绑定边界保留 | A 先按IS8-02逐场原R，正常旧样本verified1；差异只限新列对应分支，不把所有认证错误投影为同一个401 |
| 原身份并发、文档HTTP/CLI seed登录与旧contract helper | 同username竞态仍依原UNIQUE，新增email读取可能改变交错屏障；新列/DI引起的是上下文变化，旧actor、恢复、SQL副作用仍须检查 | A拥有身份并发；其他旧测试由root分配唯一writer。原v1–v7 fixture bytes全保留，有变化另存v8同输入R；不能只改expected让Python通过 |

这些是映射阶段识别的待验证影响；当时尚未修改或运行旧测试。已实施的窄衔接见第8.1节。限定适配完成应在完整suite前独立核其投影和原断言保留；不把失败留到最终全量后才以“旧版用例”整体排除。

## 6. 有界原证据与 RED 矩阵（先行映射时全部未运行，R001结果见第8节）

| ID | 必须先取得的原 R | 之后 Python 断言/负责人交界 |
| --- | --- | --- |
| IS8-01 来源/schema | 新锁安装/compiled/实际 SDK hashes；12/5/4列、7索引、2FK、默认/原 seed；与 v7 DDL 的唯一差异 | A 源存储证据供 root 0004：旧行默认1、旧数据/seed不变、显式 down/up；迁移不冒充源升级 |
| IS8-02 认证矩阵 | status0/1/9 × verified0/1/9；login/build/refresh/touch 与 hash/role 调用顺序 | 只 login 新增 verified===0，status检查在先；AuthUser/JWT六字段和原sub宽度不改 |
| IS8-03 注册 | flag missing/null/false/true/direct宽值 × email missing/null/空/大小写/重复；ID/hash/user/link/返回flag | HTTP由root总编排；A只PG并保留raw/JSON两阶段；原flag false响应省键 |
| IS8-04 管理创建 | 默认/[]/null/重复/禁用/缺失角色；status/null；hash/user/replace/最终VO每步故障 | 已保存用户/部分关系保留；B controller二次读取不能省；不用默认USER掩盖非空无效输入 |
| IS8-05 修改/profile/delete | absent/null/空/超长/NUL/rawstatus；空DTO；同邮箱；自删/最后ADMIN；save后role失败 | TypeORM save/reload/返回对象及毫秒日期；不清关系/文档、不重置verified、不撤token |
| IS8-06 分页 | keyword空白/%/_/Unicode；roleCode空/空白/禁用；status null；page边界/无结果/同createdAt | 完整实际SQL/参数/总数与顺序、JOIN去重/lazyCount；Promise.all发起与故障；不加二级排序 |
| IS8-07 roles替换 | 重复code/输入序vs查询序；delete失败、第N个save失败；并发替换、唯一/FK冲突 | 原missing文案含尾空格，ID消耗及每步提交/残留；返回原数组与path ID |
| IS8-08 role CRUD | disabled重复code、空字段、宽status/null/越界、list排序、绑定软删用户、count/remove交错 | list/create与get/update shape不同；物理删除、错误与FK保留 |
| IS8-09 密码/激活 | compare/hash/save故障；verified1+status0激活；verified0/9；reset后旧JWT | 1分支不改status；PG动作不加入Redis，root检查consume-before-PG/PG-before-DEL |
| IS8-10 统计 | author!=createBy、各status/private/softdeleted、空集合、SUM超过2^53、两查询间写入 | count与SUM独立；Number舍入；无Mongo/索引读取；同engine无额外池 |
| IS8-11 ORM/ID | read后并发改列/删行、ID碰撞save；各外部ID missing/null/数字/bool/list/object/非法/越界；generic plan空结果 | 保留pg解析/SQLSTATE、TypeORM跳过谓词与QueryBuilder差异；不统一str或禁prepared规避 |
| IS8-12 衔接 | v7身份/角色/rawsub/actor/旧恢复回归，省verification配置的真实HTTP注册 | 旧golden保留；仅已证版本差异作窄投影，不auth bypass、不全块忽略SQL |

采证使用全新专属 PG 库/worker，先核不存在再创建；仅合成身份和统计文档行，不触现服务、真实邮箱或用户资料。不需要图/ES/收费模型。控制故障与真实 DB 观察分开标识；保存输入、未修饰结果/错误、三身份表与相关文档 before/after、调用顺序、SQL/参数、事务/ID/时间关联。collector/source/lock/SDK/compiled 与原 raw 字节绑定；配方改动须重采并保留旧失败。

## 7. 固定源与已验收 Python 基线指纹

下表为本轮重新读取 `git show 7c36ac86:<path>` 的原字节 SHA256，不是工作区换行后的导出；先行映射时v8实际导出/安装/编译指纹尚未生成；现R001完整绑定见第8节及归档manifest。

| 固定原路径 | bytes | SHA256 |
| --- | ---: | --- |
| `src/user/user.service.ts` | 12385 | `3dc630abe3eac0a098ba5e7a8f7f6f89aa3cdfd2db47d833ae8340a944162bbc` |
| `src/user/role.service.ts` | 2060 | `18d8cf306eede23d09de7ff560949d26e7bf92767043df86f90b6b748c250995` |
| `src/user/entities/user.entity.ts` | 1279 | `7ea6b4a1af65a7083b648943831ccc7590f7811a55d9a7a69097b7568bf2ccc6` |
| `src/user/entities/role.entity.ts` | 643 | `af84f1628a28d14d805f8b7c1b038bf364424982bb14f0e7c78ce2c5ba462ad8` |
| `src/user/entities/user-role.entity.ts` | 622 | `8d7509717b33d36c9438ccf3a4a3418616fb4fa6db296820fb47e961c1a41d72` |
| `src/user/user.module.ts` | 832 | `3450bd3a23d6f552f5bcc37f042178474774ac307f0219cbe8d1cbf0852753e4` |
| `src/user/vo/user.vo.ts` | 292 | `3ae5823d14ff3a01cc370cb1470b05e1f66fbfdc8a31f892d4f0fb6a8d0bd443` |
| `src/user/user.controller.ts` | 2936 | `45ba98ec7b66ba1f5d4c1253c5a7cfd8cfb50a0e4401d196b74ef9f25b6a74ad` |
| `src/user/role.controller.ts` | 1695 | `90de4d3c8b66b714562cffa862f52646f265ee3b8e57350c777eaad23e5196ad` |
| `src/auth/auth.service.ts` | 6685 | `82287ba94cd3a6194aa864d5acd537684ad31fd2ed5b72c6d011f98626b0d3e6` |
| `src/auth/auth-user.interface.ts` | 223 | `6bdc942bca112e6d8877dcbeba6684a98e9014ad33409c9ac58a900f61e3ca35` |
| `src/common/snowflake-id.ts` | 337 | `71080cc54ad9ca7285576a1f807d9d56586bb028197fc8d0c93372755249954f` |
| `src/common/transformers/bigint.transformer.ts` | 356 | `4f88d8fa8351a7ce01351dab617a70ce8e8ee6dcdd342437c66f007994813408` |
| `src/document/entities/document.entity.ts` | 3199 | `8af6e99c124fee1c3642af19690bdd6702f89aeeffaad949197b5362991ae66c` |
| `init-scripts/postgresql/init.sql` | 5489 | `ade68645b4091b90762f500ac1e90e89f5e1fd5659d2b528185e02614525c972` |
| `package.json` | 3347 | `3900f333082ad7a29eb758004292f707b9bb00fc149e5b6db869bbc429be1a94` |
| `pnpm-lock.yaml` | 378169 | `762ca992b973aba90621a2105530d00567740f7e63335ca90a5e1f995d34b180` |

已验收 Python 基线固定为本稿首部 main；现 `identity/models.py` 的 IdentityStore 9 方法、`store.py` 的参数锚点与 save/reload、`storage_models.py` 的毫秒日期/三表、`service.py` 的 UserService/AuthService 是延展起点，不重新实现密码/JWT或通用PG层。旧实现与证据见 [v7 身份映射](../v7/identity-storage-mapping.md)及[实现记录](../v7/identity-implementation.md)；它们证明旧范围，不填充本版尚空的 R。

## 8. 身份原 R001 与实施前接口收敛

先行映射提交后，全仓Ruff574/mypy229/全部v8 CJS语法门禁通过，2026-12-02执行固定85源/232编译。352输入（140旧v7同输入+212新v8）及6seed场景正常结束，exit0；187成功、165原异常均是实际结果，非Python通过数。[完整原归档](../../../tests/fixtures/contracts/v8/identity/README.md)保存逐SQL/调用/事务、raw对象与JSON.stringify、before/after、recipe/SDK/build hash；manifest SHA `2a8a1db7877e1585fa617a6e0243ad5564c5aa907580430c623732041303e6aa`。专属库保留，没有HTTP/Redis/SMTP/图采证；controlled故障与一项大SUM原值转换补证单独标识。

已证且先于RED的收敛：

- 原空DTO save正常不写UPDATE；若读后有并发email/role description修改，save再读当前DB并回写旧实体值。缺行save重新INSERT；不以current快照diff或CAS替代。因此候选 `save_user(current,target,provided_fields)` / `save_role(...)` 收敛为 `save_user(user:UserRecord)->UserRecord`、`save_role(role:RoleRecord)->RoleRecord`，按源单entity、内部仍独立最新预读/差异/事务；不新增mask协议。
- 原`status:'1'`成功保存至PG整数1，返回UserVO/Role实体却保留字符串；UserVO.status/RoleRecord.status用object表达该阶段。普通数据库读仍是整数。UserPage的page/pageSize在direct输入字符串时也返回原字符串，不能提前收窄为int。
- direct注册省flag的返回对象包含undefined属性，JSON省键；HTTP/Auth普通注册本来只返回ID/message。RegisteredUser/RegistrationResult的可省略flag保持UNDEFINED，UserRecord新email_verified默认1对应旧正常模型构造，NewUserValues新增列/可省avatar。
- 默认验证关闭时truthy email仍实际查询/409；login严格status后verified；build/refresh不检查verified。旧同输入R保留，不改旧fixture。
- 重复有效role实际404 `角色不存在: `含尾空格；角色替换第2save故障留下第1关系，并发同email注册均成功，旧实体回写/缺行INSERT/FK竞态如源码保留。
- raw null统计先findOne忽略id、document count忽略authorId条件，得到全部未删文档6；QueryBuilder SUM仍绑定NULL而返回0。两个统计端口必须独立保留各自谓词/绑定语义。
- JS Number大值来自明确controlled getRawOne补证；真实PG其他统计场景独立记录，不能声称已在PG插入超过int列范围的数据。
- 四个truthy roleCode分页原R均在发SQL前抛`Cannot read properties of undefined (reading 'databaseName')`：TypeORM0.3.27的JOIN分页排序查找把应用`u.created_at`当entity property。保留这个已证原缺陷，不把角色过滤改成成功查询。无JOIN分页按实际lazyCount：满页或正offset空页另查COUNT，其余以本页行数加offset返回；角色VO仍Promise.all，失败不取消已发起兄弟查询。

后续先建立有效RED，再按唯一writer落模型/仓储/服务；UserService迁出与root同类reexport顺序协调。原身份R与schema可供root0004，不替代迁移/HTTP/整体门禁。

### 8.1 旧身份测试的已证衔接

旧v7身份fixture全部保留。其独立schema在原9条DDL后显式增加本版`email_verified SMALLINT NOT NULL DEFAULT 1`；旧行完整字段继续比较，新增列另外严格断言1。旧AuthService构造显式注入must-not-call新基础设施端口、false验证配置和可控random；旧fake增加原默认verified字段，不以生产getattr替代。旧注册返回的新增UNDEFINED模型成员仅按原Auth wire省略，direct UserService的undefined属性仍另由本版原R断言。旧服务调用顺序使用本版140个同输入R中唯一新增的truthy email查重阶段，旧SQL错误、残留、ID/hash/JWT参数和恢复断言继续保留；不改任何旧golden。

新352回放的源`getRawOne`内层`getRawMany`只是固定SDK同一SUM查询的嵌套追踪，Python公开store边界映射一项SUM端口；仍分别核COUNT与SUM及其顺序/SQL数量。原raw记录不删除该事件。所有源生成时间采用执行前后PG时钟界限，并严格保留原固定2024种子时间；JS Number比较先按已有Node数字文本编码，不能以Python无限精度整数误报原舍入。
