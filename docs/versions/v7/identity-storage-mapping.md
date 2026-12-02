# v7 身份存储映射

2026-12-02。固定 NestJS v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，对比 v6 `95917a30f695cb8df97e1f7f0060aeba033b50ab`。本映射承接[总映射](source-mapping.md)，覆盖 UserService/AuthService、三实体/DDL/seed 与已验收 Python v6 的持久化边界。

Python v7 从已合并 v6 的 main `a9d9a55862e87528975fe3196a04bd644fda6c46` 创建，关联[Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13)。前版[PR12](https://github.com/ZKshun/knowledge-hub-fastapi/pull/12)已合并，[最终CI46800055653](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46800055653)已通过；本版先行映射后已进入原采证，当前结果见第9节。专题交界见[共享接口](interface-mapping.md)、[密码/JWT](security-mapping.md)、[HTTP](http-mapping.md)、[actor](actor-mapping.md)及[规格](spec.md)。

**这是移植不是重写，不顺便优化；先正式映射再代码；不确定查固定原版。** 初稿只以 `git show` 固定blob和读取现有Python建立S/D映射，未运行v7；该历史门槛已按48c65e9先行提交满足。第9节新增原R收敛，仍按原采证→RED→最小实现推进，不把原成功等同Python通过。

证据分层：S=固定应用/DDL/lock直接事实；D-Python=现有已实现工程边界的静态读取；D-SDK=固定依赖实现待查；R=运行待采。以下SQL均是S对应的查询形状，不是假装捕获的SQL/事务trace。

原路径缩写：U=`src/user/user.service.ts`；A=`src/auth/auth.service.ts`；UE/RE/UR=`src/user/entities/{user,role,user-role}.entity.ts`；SQL=`init-scripts/postgresql/init.sql`。

## 1. 最小职责和来源

| 固定源 | Python候选落点 | 保留边界 |
| --- | --- | --- |
| U18–153与A26–126 | `modules/identity/service.py`，按功能聚合UserService/AuthService或等价局部用例 | 不把查角色、注册两次save或login更新时间/签名合成单事务；不是另建通用BaseService |
| UE11–45、RE5–20、UR10–22 | `identity/storage_models.py`中的3 ORM映射；`identity/models.py`公开应用模型和store端口 | DB实体含密码/状态/时间；AuthUser只含原6字段，不直接序列化ORM |
| 三repository操作 | `identity/store.py`的`PostgresIdentityStore(postgres)` | 复用已有PostgresDatabase，不创建第二业务池；普通PG会话，不走文档锁/journal/CAS |
| A53–73/92–103与U86/109 | 既有架构预留`core/security.py`或窄技术适配，具体Python包/接口待固定SDK D/R | bcrypt hash参数10；JWT sign/verify/expiry按源SDK，不能先选Python更严格默认 |
| SQL48–100 | 候选显式Alembic `0003_identity.py`（正式编号届时确认） | 3表20列、约束/index及原10条seed；仅显式迁移，启动不建表、不修复seed |
| AuthModule27/APP_GUARD、app.module33–40 | root统一app装配、路由/错误映射；公开身份放identity模块 | 同一PG/ID/Clock；`synchronize:false`保留；无额外身份连接或业务启动查询 |

已接受[架构](../../refactor/architecture.md)第23、39、77–92行预留identity/security。表中是本版目标职责；当前没有创建生产模块或修改既有公开协议，文件唯一写权见[共享接口](interface-mapping.md)。

## 2. 三表20列与实际约束

`SQL48–100`和实体逐列核对如下。已有document/review定义的前44行与固定v6逐行相同；不重建旧表、不新增document.author_id/reviewer_id到user的FK。

| 表/列 | 固定SQL类型、默认、nullable | 实体依据 |
| --- | --- | --- |
| kh_user.id | BIGINT PK，非序列/无default | UE13–14 bigintTransformer |
| username | VARCHAR(50) NOT NULL，无default | UE16–17 |
| password | VARCHAR(255) NOT NULL，无default | UE19–20 |
| email | VARCHAR(100) nullable | UE22–23 |
| real_name | VARCHAR(50) nullable | UE25–26 |
| avatar | VARCHAR(500) nullable | UE28–29 |
| status | SMALLINT NOT NULL DEFAULT 1，无CHECK | UE31–33 raw number |
| last_login_at | TIMESTAMP nullable | UE35–36 |
| created_at | TIMESTAMP NOT NULL DEFAULT NOW() | UE38–39 CreateDateColumn |
| updated_at | TIMESTAMP NOT NULL DEFAULT NOW() | UE41–42 UpdateDateColumn |
| deleted | BOOLEAN NOT NULL DEFAULT false | UE44–45 |
| kh_role.id | BIGINT PK，非序列/无default | RE7–8 bigintTransformer |
| role_name | VARCHAR(50) NOT NULL | RE10–11 |
| role_code | VARCHAR(50) NOT NULL UNIQUE | RE13–14 |
| description | VARCHAR(200) nullable | RE16–17 |
| status | SMALLINT NOT NULL DEFAULT 1，无CHECK | RE19–20 |
| kh_user_role.id | BIGINT PK，非序列/无default | UR12–13 bigintTransformer |
| user_id | BIGINT NOT NULL REFERENCES kh_user(id) | UR15–16只有Column，无Relation/FK decorator |
| role_id | BIGINT NOT NULL REFERENCES kh_role(id) | UR18–19只有Column，无Relation/FK decorator |
| created_at | TIMESTAMP NOT NULL DEFAULT NOW() | UR21–22 CreateDateColumn |

额外约束：

- `SQL62`明确named partial unique index `uk_kh_user_username(username) WHERE deleted=false`。不是全表用户名唯一，不加lower(username)/case-insensitive/trim。比较与错误取决于原PG实际语义，需R。
- `SQL67`role_code普通唯一约束；`SQL77`(user_id,role_id)普通联合唯一约束；不是按角色状态条件唯一。
- `SQL74–75`两个真实FK；未写ON DELETE CASCADE、ON UPDATE CASCADE或DEFERRABLE选项，实际catalog默认/名称由独立schema R比对。不能因UR实体没decorator而漏掉SQL里的FK。
- `SQL79`额外非唯一 `idx_kh_user_role_user_id`。加上3PK、role_code unique、pair unique、partial username unique，预期7个索引属于DDL静态推导，实际名称/定义/数量留R核验。
- 没有email unique、角色状态CHECK、用户名非空CHECK、自动timestamp触发器、soft-delete role/link、租户/团队授权表。status保持smallint而非Python枚举拒绝未知值。
- 三表TIMESTAMP都不带时区。应用clock不能替代created_at/updated_at的DB默认；User UpdateDateColumn对Repository.update及save的实际SQL需同锁TypeORM D/R。SQL默认不是“每次UPDATE自动刷新”的数据库trigger。

## 3. 种子数据与显式迁移候选

### 3.1 原始种子不是UserService.register

`SQL82–100`的顺序是三条批量INSERT：先3 role，再3 user，再4 user_role。全部`ON CONFLICT (id) DO NOTHING`；不是按username/role_code/pair跳过，也不是DO UPDATE。SQL文件没有BEGIN/COMMIT。来源Compose只把init-scripts挂载给PostgreSQL entrypoint（docker-compose.yml:3–15），应用本身synchronize=false；不能声称换源代码自动升级已有数据卷。entrypoint执行方式/报错停止及事务边界未经本次运行，须R单列。

| 原seed批次 | 固定ID/内容 | 默认与后续作用 |
| --- | --- | --- |
| roles | 2000000000000000001=ROLE_ADMIN/管理员；...002=ROLE_REVIEWER/审核员；...003=ROLE_USER/普通用户 | description分别系统管理/文档审核/默认角色；status省略→DB1 |
| users | 1000000000000000001=admin；...002=reviewer；...003=user | 原固定bcrypt文本相同，email/real_name/status1为显式值；avatar/last_login_at为NULL，created/updated/deleted为DB默认 |
| links | 3000000000000000001 admin→ADMIN；...002 admin→REVIEWER；...003 reviewer→REVIEWER；...004 user→USER | created_at省略→DB时间；ID不是运行时Snowflake新生成 |

完整seed原值以固定SQL及其SHA为准；不在本稿重抄密码hash，不随机生成/重新hash替换。源注释“密码均为123456”只属S文本，**没有执行bcrypt验证，不声称这三个账号已能用该密码登录**。若后续R证明注释不符，先如实记录原结果，不顺手改seed密码。

### 3.2 能否作为显式迁移

**可以作为候选：将原三表结构和这三批10行固定数据纳入同一显式v7增量迁移。** 依据是seed本身就是固定init.sql的一部分，角色USER又是注册后assignRole的必要依赖；只建表不提供role而声称“完整原初始化”会使新空库注册保存user后404。该交付策略仍须在本版映射中确定并经R验证，本阶段不创建迁移、不运行任何seed。

最小候选边界：

1. `0002→0003`建立3表/原约束/index，再按原role→user→link及原ID执行三条INSERT；原hash/中文名/默认省略保持。已有v1–v6文档、审核、journal、Mongo数据不更新。
2. 保留`ON CONFLICT(id) DO NOTHING`条件。预置ID已存在时不更新其角色名、密码、status或关系；其他唯一键冲突不能被泛化为“已有则成功”。同ID被其他内容占用可能导致后续link指向已有内容，原SQL不做修复。
3. 若新ID的role_code/用户名/pair与已有行冲突，应按原约束报错，不加upsert/随机改ID/补用户/删除旧记录。一个multi-row INSERT内原子性与三statement间残留需源R；当前Alembic已有整migration事务，迁移工程事务与运行时register不是同一合同，必须明确记录，不能把Alembic回滚误当原初始化/注册的行为证明。
4. Python当前显式migration门禁`migrations/env.py:23–33`只识别已有doc/journal/review。正式v7需把三identity表纳入同一“无版本不接管”范围，不auto-stamp、不推断已有表就是同schema。原init.sql的IF NOT EXISTS也不等于完整迁移器。
5. 降级按FK依赖先drop link，再role/user；仅本版表受影响。旧v1–v6记录保存证明是必要工程门禁；不要为seed增加启动时自动刷新或常驻管理员修复逻辑。
6. 若最终选择拆为显式schema迁移+显式seed步骤，也须在正式mapping/运行文档和新空库验收中体现两步，不能让安装默认行为悄悄缺失原预置数据。本稿推荐同次显式迁移的最小候选，不擅自增加新的运营接口。

## 4. UserService逐方法：SQL形状、调用顺序和失败

| 原方法 | S导出的SQL/行为 | Python候选store职责 | 必须保留 |
| --- | --- | --- | --- |
| findByUsername U28–32 | user WHERE username=:username AND deleted=false，findOne | find_user_by_username(username) | 无trim/lower/额外status筛选；无排序；findOne的实际LIMIT/SQL参数待D/R |
| findByIdOrThrow U34–42 | user WHERE id=:id AND deleted=false；无行404 用户不存在 | find_user_by_id(raw_id)返回None，service抛源错误 | 不能先int/UUID校验；raw/null/missing JWT sub的TypeORM行为待D/R |
| getRoleCodes U44–53 | ur INNER JOIN role ON r.id=ur.role_id WHERE ur.user_id=:id AND r.status=1 SELECT role_code | role_codes(user_id) | 无ORDER/DISTINCT，不sort/set；不JOIN user再次检查状态 |
| toAuthUser U55–64 | 只选userId/username/realName/email/avatar/roles | 纯模型构造 | 不含password/status/lastLoginAt/createdAt，nullable形状按原R |
| buildAuthUser U66–73 | findById→status!==1抛401账户已禁用→role_codes→AuthUser | service组合两次独立读取 | 角色每次查最新；不缓存，不合成全链事务 |
| validateCredentials U75–92 | findUsername→不存在401→disabled401→await bcrypt compare→错误401→roles→AuthUser | service与PasswordAdapter组合 | 禁用检查先于compare；roles失败不继续touch/sign |
| register U94–117 | findUsername→存在409用户名已存在→nextID→await hash10→create/save user→assignRole USER→返回userId | save_new_user供此处调用，保留TypeORM save边界 | ID先于hash；第一个save成功后不回滚用户；返回不带token |
| assignRole U119–136 | find roleCode→缺失404→find user/role pair→存在return→nextID→create/save link | find_role_by_code/find_user_role/save_new_link | 不筛role.status；已有关系不生成第二个ID；无包裹两save的事务 |
| touchLastLogin U138–140 | userRepo.update(userId,{lastLoginAt:new Date()}) | touch_last_login(raw_id, now) | 不是save/reload；不加deleted/status谓词；不检查affected；updatedAt ORM附加行为待D/R |
| getUserIdsByRoleCode U142–153 | ur JOIN role JOIN user，role_code=:code AND u.deleted=false AND u.status=1；SELECT u.id，String输出 | user_ids_by_role_code(code) | **不筛r.status**，不ORDER/DISTINCT；reviewer-ids只传ROLE_REVIEWER，非ADMIN并集 |

上述新增用户/关系的Repository.save返回值在源里不被业务读取，但不能据此省掉ORM自身的reload/默认列RETURNING或改变冲突顺序。它可能先按指定ID读实体再独立INSERT/UPDATE，属于固定TypeORM D/R；v6既有save证据可作研究线索，不能当成v7三实体已跑的R。不要一律用ON CONFLICT upsert或把每次save当单条INSERT。

### 4.1 注册具体故障/竞态

正常序列：查重 → userID → hash → user.save完成 → role查询 → pair查询 → linkID → link.save完成 → `{userId,message:'注册成功，请登录'}`。

- 已有非deleted同名在最初查重阶段409，未分配ID/未hash/未写库；disabled用户同名仍命中，soft-deleted同名不命中。
- hash或user.save失败：没有后续role/pair/link；userID已消耗不撤回。源无错误重试或密码hash重算循环。
- user保存后USER role不存在：404 `角色 ROLE_USER 不存在`，user保留；重复register会变最初409。不能自动补role或补偿删除user。
- USER role禁用仍可分配；登录角色读取过滤r.status1，可能得到空roles。不是新增拒绝注册条件。
- link失败（FK、pair unique、ID冲突、DB错误）：已提交user保留，不自动关联其他role。具体TypeORM same-ID save行为须R，不能预先把所有ID冲突都称唯一错误。
- 两次register同名都越过查重：partial unique最终裁定；源没有把后续PG异常catch转换为最初409。需真实屏障确认一方/两方结果和持久行，不加锁/CAS/unique pending/跨请求事务。
- 两次assignRole越过pair检查：独立ID后pair unique裁定；role在读后被删除、user软删/物理删、相同ID碰撞均按原发生点保留；不添加重试或归并。

## 5. AuthService与身份存储交界

### 5.1 登录与最后登录时间

A75–82调用validateCredentials，取早期AuthUser快照；随后await touchLastLogin；再依次signAccess、signRefresh、计算expiresIn、返回userInfo（A118–125）。

- touch失败发生在任何token生成之前；touch成功后access/refresh签名失败不撤销PG时间。access已签而refresh失败不会返回半个响应；签名无持久token记录。
- userInfo不重新读取更新后的User行；roles来自凭证校验阶段，可能在touch/sign之间改变。原无锁/缓存/事务，不优化成“最后返回再查询”。
- touchLastLogin WHERE只有ID，没有deleted=false/status1，校验后软删/禁用仍可能被更新；硬删导致0 affected时源未作检查，实际SQL/updatedAt/response留R。
- 应用new Date只用于last_login_at；NOW/UpdateDateColumn使用何种DB表达式需要原D/R。不能用同一个Clock值强行覆盖created/updated。

### 5.2 refresh / access / me

A92–104只将jwt.verify异常catch为401 `refresh token 无效或已过期`；verify后type非refresh另401；buildAuthUser/签名在catch之外，因此user不存在404、禁用401、PG错误按原边界。JWT返回形状与访问缺属性时异常需要固定SDK R，不能在进入store之前用Pydantic加原没有的payload schema。

JwtStrategy26–30对access做type检查后buildAuthUser；AuthController32–35的GET me再次调用A106–108→buildAuthUser，所以正常me是两轮user/roles读取，非仅回显request.user。两轮间用户/角色变化应保留，不缓存合并。

JwtAuthGuard41–44是`throw err ?? UnauthorizedException(...)`，不符合其注释“统一401”；现有Python app/error_handlers.py目前没有identity的401/409/403专用分支，正式v7须窄加原错误wrapper，保留用户缺失404与DB失败500，不blanket401。不把HTTP保护扩展到内部MQ/管理CLI入口。

### 5.3 所有JWT/bcrypt未定项

当前只能确认锁版本与应用调用：@nestjs/jwt11.0.2、@nestjs/passport11.0.5、jsonwebtoken9.0.3、passport-jwt4.0.1、passport0.7.0、bcryptjs3.0.3。未导出v7包，不声称已读其安装产物或运行。

必须后续D/R：bcrypt随机salt/hash结果、UTF16/UTF8/72-byte/孤立代理/NUL/坏hash、compare错误种类；JWT算法默认/secret边界/宽payload/sub/exp/nbf/iat、verify错误类型、Bearer提取与guard优先级。不要现在选择Python库/默认算法、强制sub字符串、增加token撤销或logout。

应用配置S：secret缺省`dev-secret-change-me`，access2h/refresh7d；响应expiresIn自己的`/^(\d+)([smhd])$/`小解析器不匹配返回7200，与JWT SDK签名expiry不是同一规则。DB没有token/session/refresh/revocation表，refresh不touch last_login_at，不撤销旧token。

## 6. 现有Python资源、ID与Clock落点

本节记录已验收v6代码的静态边界，作为v7起点；不将前版验证当作v7身份行为的R证据。

| 已有位置 | 当前实际边界 | 身份候选接法 |
| --- | --- | --- |
| integrations/postgres/database.py:43–54 | 一个PostgresDatabase持有business engine、现有文档advisory lock engine和sessions；expire_on_commit=False；close统一dispose | 从同一实例注入identity store，仅用sessions；不为身份新建pool，不调用lock_engine |
| app/lifespan.py:44–60,72–84 | 一个SystemClock；无自定义store时创建PG/Mongo并ping；同一个Snowflake供doc/review | identity共用同一ids/clock/PG，构造自身不查询seed、不执行DDL；自定义docstore时身份store必须显式注入或明确未配置，不能意外打开真实默认库 |
| app/reviews.py:51–67 | build_review_service复用PostgresMongoDocumentStore.postgres，否则UnconfiguredReviewStore明确失败 | 可参考同一装配边界，不让identity导入review私有store，不为缺资源返回假用户 |
| core/ids.py:19–50 | IdGenerator.next_id类型是DocumentId，运行值str，共享Snowflake每次递增 | 用户与link各在源相同节点调用同一generator；边界取str即可，无需为名称把全局ID协议重写；硬编码seed不消费ID |
| core/clock.py:5–11 | Clock.now aware UTC | touchLastLogin取一次now，对齐JS毫秒；具体时间投影待R；DB默认仍由PG生成，不把注册时间从Clock提前注入 |
| core/text.py:17–19 | Node PG/BSON孤立UTF16→U+FFFD纯函数已公共 | PG文本/参数复用已证字节规则；bcrypt/JWT输入不可无证先经过此替换，两个编码来源须分别采证 |
| integrations/postgres/identifiers.py:5–8 | CAST(Text AS bigint)保留PG语法，非Pythonint | 新身份查询须采原参数宽度和generic plan：不能直接假定新JOIN/partial unique路径始终校验；不改共享helper、不预先全面复制review锚点 |
| reviews/store.py:26–47,116–141 | 局部已证参数锚点/UPDATE CTE解决空集generic plan跳过CAST | 仅作为已有差异的研究线索；身份自己的真实ID/sub/空行查询证实后才局部适配，不跨业务复用私有函数 |
| migrations/env.py:13–36 | 显式迁移拒绝无版本业务表，target_metadata=None，事务包迁移 | 新三表加入同一未版本保护；无全局Base.metadata.create_all或startup迁移 |

### 6.1 公开接口候选（具体签名见[共享接口映射](interface-mapping.md)）

- `AuthUser`：user_id/username必需字符串，real_name/email/avatar可空，roles有序字符串序列；JSON仍camelCase原六字段。用户实体/密码不出此边界。
- `UserRecord`：原11列，status:int、ID字符串、PG日期；`RoleRecord`原5列；`UserRoleRecord`原4列。不加业务字段/default state machine。
- `IdentityStore`候选动作：find_user_by_username、find_user_by_id、role_codes、save_new_user、find_role_by_code、find_user_role、save_new_link、touch_last_login、user_ids_by_role_code。每个动作独立会话/保存边界，具体返回值保留源是否使用；不提供整段register_transaction。
- 正常业务ID签名可用str；JWT sub来自无runtime schema的解码对象，raw宽度在D/R后单独明确，不能凭TS注解先统一str()/int()。公开AuthUser出库ID始终按源string。
- 用例保持register/login/refresh/get_me/build_auth_user/get_reviewer_ids；User helper可同模块聚合，独立类数量不是合同。构造显式store/passwords/tokens/ids/clock及原JWT配置值，职责不下沉为通用JWT service读用户表。
- root装配与文档actor专题再协调：身份快照由公开identity模型供路由/文档用例；review API将请求身份明确传reviewer参数，不让review store主动查identity私有表。普通publish/archive/save-draft/delete没有源actor参数时不顺便写updateBy。

## 7. 待R矩阵（全部未运行，先原记录后Python RED）

| ID | 有界原采证 | 必须保存的事实 | Python门禁候选 |
| --- | --- | --- | --- |
| IS01 | 固定原构建/同锁包+独立PG schema按原SQL建库 | 源LF/导出/compiled、依赖/recipe hash；20列、7索引预期、2FK/约束catalog、DB/TZ版本 | 0002→0003原schema对照、旧数据/恢复行不改 |
| IS02 | 三批原seed：空库、重复执行、同ID异内容、不同ID同unique值、缺/坏FK | 三批SQL顺序、实际事务/错误停止/部分持久化；3+3+4原值/default；固定hash与注释密码实测分开 | 显式迁移seed结果与工程事务记录；无自动修复；down/up与无版本表拒绝接管 |
| IS03 | find用户名/ID、roles与reviewer IDs | deleted/status组合、同名softdeleted、ROLE_REVIEWER禁用但user有效、ADMIN-only、无role；SQL/参数/返回顺序 | 不sort、不加role.status到reviewer query、不提前enum |
| IS04 | register默认/nullable/empty/Unicode/长度/重复 | ID分配→hash→user.save→role/pair→linkID→link.save；PG各默认/错误与HTTP响应；用户名/email/realName不额外归一 | DTO与DB分别回放；两个save独立，不提前把varchar长度/NUL改400 |
| IS05 | register hash失败、用户save失败、role缺失/禁用、link失败 | 失败点后调用0，用户是否已提交，ID消耗次数，重试请求原409等 | 独立故障回归保留部分注册，无补偿 |
| IS06 | 两register同名/两assignRole同pair屏障；ID碰撞/读后删除 | TypeORM save预读/BEGIN/INSERT或UPDATE/RETURNING/COMMIT顺序、unique/FK错误、原残留 | 不新增锁/CAS/重试；同ID行为按原save不是upsert猜测 |
| IS07 | login missing/disabled/wrong password/role读错/touch错/sign两阶段错 | compare是否被调用、touch前后PG last_login/updatedAt、签名调用顺序、返回快照 | 先touch后sign，签名失败不回滚已写时间；affected0不加新拒绝 |
| IS08 | access/refresh/me前后user/roles变化 | 正常me两轮SQL，缺/软删404/禁用401/DB500与verify catch区别；refresh不touch | 无缓存/合并读/blanket401；原guard错误wrapper |
| IS09 | ID/sub合法符号/空白/前导零/进制/范围/非法/缺失/null/number/bool/object；7次合法空读后非法 | 固定JWT/TypeORM/pg真正到达的参数，泛型计划/空JOIN是否校验、SQLSTATE/时点 | 仅按已证做局部适配，不关闭prepared或全局codec |
| IS10 | 原固定bcrypt与JWT SDK依赖源码+有界loopback HTTP | 类型/expiry/编码/盐/算法/错误优先级，真实原seed密码结果 | 再选Python替代版本；与SQL故障区分，不把SDK未知写成已兼容 |
| IS11 | 正式app资源/新旧schema与actor衔接 | no runtimeDDL/seed；共享PG/IDs/clock；无配置显式失败；auth失败不落文档副作用 | 既有v1CRUD恢复/内部MQ/管理CLI不被新HTTPguard误改 |

此表保留映射阶段的有界采证计划，不是测试数量。后续已运行的原R在第9节列出；仍没有以原运行替代Python RED/GREEN、HTTP或迁移验收。

## 8. 读取指纹

原文件为固定Git blob LF；以下SHA不代表未发生的导出/compiled/SDK安装。Python指纹记录已验收v6的代码基线；本版映射阶段尚无生产变更。

| 固定v7源路径 | SHA256 |
| --- | --- |
| `src/user/user.service.ts` | `bb45ebca46e835888ac7aa34bc9c1d8ecad6fcce42a86a84da7701181a1cb56e` |
| `src/auth/auth.service.ts` | `7bd6e3cd3b597735de458cef8441a08ed95efe984098388bb51a9fd4eb2f43eb` |
| `src/user/entities/user.entity.ts` | `35220b3f9b44aad8a8c8253c9a514b166f39d12923e883bfc9c4ee09cd2a3eca` |
| `src/user/entities/role.entity.ts` | `af84f1628a28d14d805f8b7c1b038bf364424982bb14f0e7c78ce2c5ba462ad8` |
| `src/user/entities/user-role.entity.ts` | `8d7509717b33d36c9438ccf3a4a3418616fb4fa6db296820fb47e961c1a41d72` |
| `init-scripts/postgresql/init.sql` | `3615ce9a7ce6ba95a759696e4bd1f0900c08fe4aba3d970ae6b93e99138ee13a` |
| `src/auth/auth.module.ts` | `9fe79fd264fcf78fb6e3d1dfe7c48d1fb52a204856b458c7b0d468827c651624` |
| `src/app.module.ts` | `6bfa672f43e7f11d88c309064e07ec1e24cc0e62ca8fe95bda0b1c2751439806` |
| `src/common/snowflake-id.ts` | `71080cc54ad9ca7285576a1f807d9d56586bb028197fc8d0c93372755249954f` |
| `src/common/transformers/bigint.transformer.ts` | `4f88d8fa8351a7ce01351dab617a70ce8e8ee6dcdd342437c66f007994813408` |
| `src/auth/auth-user.interface.ts` | `6bdc942bca112e6d8877dcbeba6684a98e9014ad33409c9ac58a900f61e3ca35` |
| `src/auth/jwt.strategy.ts` | `cb71bb2939d8c6c0b018e843987916902a3f1af68cdb062834f0980acc5a00b4` |
| `src/auth/jwt-auth.guard.ts` | `f1f842d7d6b066446b468fefbfe9c077a39fc9fb9855da03d60fbcfc5ee39648` |
| `src/auth/auth.controller.ts` | `a5cb84f179294a0b4a2b38021f1ae6ae78e6314349b4cba9b24d268bbb0f2bcb` |
| `src/auth/dto/auth.dto.ts` | `a0263dc2f04f70a53e0a6d45865eb577844e16cedf1d33f35067b9f567d7aa10` |
| `package.json` | `502017c41bf4276130a6036f9f578bcbc696bf9f1020c72f0f31edb1e6c99d53` |
| `pnpm-lock.yaml` | `21eac75a9fe6f063df7938e70ae2416c67a495f50095fc3781a24eabf66cdfb5` |

| 已验收v6基线Python路径 | SHA256 |
| --- | --- |
| `src/knowledge_hub/integrations/postgres/database.py` | `7c6bbfee108524749579665633eb4b9372813e7f0d81adf3ab5df22712eeebf6` |
| `src/knowledge_hub/integrations/postgres/identifiers.py` | `55af9d23525cc55f2658aecbce01e106a14861788bf231219bc9bc6dff5c0083` |
| `src/knowledge_hub/core/ids.py` | `c1f01f21c21fe664afe5cc7117c88fd92f02727dbfce3cdec2cd1aeedfb8c1fd` |
| `src/knowledge_hub/core/clock.py` | `3460aee764aaacadc9aa0f2c7bf4594a749dc01a63277622135c9464fa733e78` |
| `src/knowledge_hub/core/text.py` | `542b8049b62d0da73d92ed637e58599877966a35feabb24e4246abb7cf39f40c` |
| `src/knowledge_hub/app/lifespan.py` | `5c420b11870d319d17bd578ccc3e7410a083ea76ab71f102a2e8ecd32b5d0cfa` |
| `src/knowledge_hub/app/reviews.py` | `336d3ae662fd705171d7976d9de2bb38394b8ae493c34b95d086eda854fd29ca` |
| `src/knowledge_hub/modules/reviews/store.py` | `2164d8a850ac8e60216d469334f0645b1dc75228c22735c0fea85b60417312d6` |
| `migrations/env.py` | `fee0f06e6319534b09b51f242f4d8080294d0684fa6839c3dc7ce5a749976fb3` |
| `migrations/versions/0002_document_reviews.py` | `6ccc83d3fb9aec73d5801266b4cb3ca440ec77fc84ea75e3630df11501f488f6` |

以上指纹/候选是映射阶段历史基线。先行映射48c65e9提交推送后才导出/构建/采证；任何证据改变接口或保存边界时，仍先更新映射并通知接口消费者。

## 9. 2026-12-02 原身份R收敛（先于Python实现）

[原档案](../../../tests/fixtures/contracts/v7/identity/README.md)保存140服务观测、6seed场景及原12 SQL初始化；manifest SHA256 `490a4502d6e6c2ba909521ac8a000d058469abfaae09a95feeabb5723208dda5`。Node22.23.2 / pnpm12.5.1、TypeORM0.3.27、pg8.22.0；独占新库knowledge_hub_legacy_v7_identity/worker17。数据库表20列、7索引、2FK实际核对，原seed密码123456三项真实compare为true。原SQL、随机ID/哈希/日期/JWT、SQLSTATE和部分提交均保留原bytes，尚无Python通过声明。

| 已证范围 | 原R与目标约束 |
| --- | --- |
| IS01/02 schema/seed | 源12语句逐条await，不外加事务；同ID保留原行。username碰撞时roles3已提交；pair碰撞时roles3/users3已提交、原link1保留、整条新link批回滚；分别23505。显式删用户后的原link语句23503。未来Alembic事务是单独工程边界，不能声称和原逐批相同 |
| IS03/09 raw ID | buildAuthUser missing/null忽略where.id，取首非删用户；角色SQL继续用原NULL，故roles=[]。number101及字符串进制/空白可匹配；bool/list/object走pg原prepareValue并22P02，越界22003。role_codes公开参数收敛为object，不能canonicalize/str() |
| IS04/05 register | 查重先于ID/hash；user save先独立commit再查role/pair及link save。缺ROLE_USER或link失败保留用户；用户名部分唯一、长度/NUL失败均原样。输出三nullable用户字段来自PG，不给其增加业务默认 |
| IS06 save与竞态 | user/link ID碰撞不是纯INSERT：原save先按ID读，随后更新旧行。两注册/赋同pair屏障并发各一成功、另一23505，不重试/转换409；不得换成ON CONFLICT或整注册事务 |
| IS07 login | status先于bcrypt；roles后touch，touch后access sign，再refresh sign。任一签名失败lastLoginAt/updatedAt已提交；验证后用户被删除时UPDATE affected0仍可返回此前快照和两token，不新增重读或拒绝 |
| IS08 refresh/me | verify仅自身catch转401，后续PG错误/404/签名异常在catch外。refresh不touch；missing/null sub可签回canonical userId但本次userInfo.roles仍为空。me第二次canonical读可返回真实roles，中间禁用/软删分别401/404，不能缓存或并读 |
| touch direct宽值 | missing/null/空array/空object在TypeORM update入口抛Empty criteria；false实测产生无ID谓词UPDATE。此处是原direct边界，不能为安全便利新增清洗；HTTP正常userId仍来自已查实体 |
| IS10分工 | root security001已运行45password/37expiry/12signing/83verify；JwtService与Passport verifier逐项一致，JwtCodec.verify去context，保留object宽返回。API expiresIn公共helper由root提供，签名parser独立 |

本轮没有运行HTTP、Mongo、Graph/ES或收费模型。受控fault/barrier是配方明确边界，并非声称原线上随机发生；首次初始化/逐项NDJSON及源68/编译181/SDK/采集器hash一并保留。IS11装配、Python真实泛型计划及数据库迁移仍须各自RED/GREEN；未采的任意坏类型/并发窗口不泛化宣称已覆盖。

### 0003 与历史迁移测试衔接

root显式0003已按原schema/seed实施，并由A限定独审10项通过；8条迁移SQL与原初始化第5–12条逐token一致，仅保留已约定去IF NOT EXISTS及显式Alembic事务的工程差别。旧`tests/integration/documents/test_migrations.py`与`test_v6_migration.py`调用的`databases.migrate()`一直表示当前head；v7 head因此由0002变成0003。只更新两处version_num期待，不删除/放宽原document、review、journal、schema、回退或无版本拒绝接管断言；不把旧测试改成固定停在0002来回避新迁移。
