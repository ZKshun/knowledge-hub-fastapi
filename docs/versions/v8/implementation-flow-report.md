# v8 实现链路讲义：从邮箱注册到文档三管线

2026-12-02，**实现完整验收通过，最终资料CI与PR集成待完成**。固定原Nest版本为`7c36ac86e3860f240c0dc9740177c6d505aaff52`，Python分支从已验收main `bad3e047b8635bb67f32628c6b695a2be0f2ca91`建立；[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)、[PR16](https://github.com/ZKshun/knowledge-hub-fastapi/pull/16)关联本版。本文解释当前代码与已归档原证据，不以代码存在或局部测试通过代替完整门禁。

这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原版。阅读依据为[规格](spec.md)、[总映射](source-mapping.md)、[HTTP契约](../../contracts/v8.md)和[实施计划](../../superpowers/plans/2026-12-02-v8.md)。

## 1. 主要需求闭环

贯穿例子是一位员工注册合成邮箱账户、点击激活链接，由管理员配置角色，然后上传知识文档并交审核。员工忘记密码时用邮箱验证码重置，再拿原来的token访问。这条路径同时经过身份、邮件、文档与异步处理，但每种存储负责的事实不同：PostgreSQL保存用户、角色、审核和文档元数据；Redis保存短期激活令牌与验证码；SMTP发送邮件；MongoDB保存文档正文；RustFS保存原文件和解析图片；RabbitMQ把发布后的工作交给三个消费者，分别写全文索引、向量索引和知识图谱。

FastAPI路由负责接收HTTP和生成原响应，guard负责当前身份与角色，业务服务决定调用顺序，技术适配层执行数据库或网络操作。这些边界让我们能分别核对“输入是否被允许”“哪个动作已经提交”“最后返回什么”，不把多次调用误当成一个可整体回滚的事务。

| 需求 | 例子中的闭环 | 当前证据与交界 |
| --- | --- | --- |
| R8.1 用户管理 | 员工修改自己的资料和密码；管理员创建、分页、修改、软删除用户及分配角色 | [身份实现](identity-implementation.md)、[HTTP映射](http-mapping.md)；UserVO与登录用AuthUser分开 |
| R8.2 角色管理 | 管理员创建、查询、修改角色；删除前检查已有关系 | [身份映射](identity-storage-mapping.md)；角色删除为物理删除，用户删除为软删除 |
| R8.3 用户统计 | 员工查看自己作为author的文档数量和浏览等累计值 | 同IdentityStore执行两个独立文档查询，保留过滤、精度和调用时刻差异 |
| R8.4 邮箱激活 | 注册先落身份，再写Redis双键、发邮件；点击链接先消费键，再激活PG用户 | [认证编排](auth-flow-mapping.md)、[基础设施实现](infrastructure-implementation.md)；失败不自动撤销已提交用户 |
| R8.5 邮箱重置 | 查邮箱、检查TTL、发验证码；验证后改PG密码，再删除验证码 | 与激活共用Redis/邮件技术资源，保留独立业务键与逐await顺序 |
| R8.6 logout及旧身份 | logout返回提示；已有token继续按原验签并读取当前身份 | 没有token撤销记录；登录、refresh和Bearer各自的检查范围不合并 |
| R8.7 配置与迁移 | 显式升级email_verified列，装配并关闭Redis/SMTP资源 | [迁移映射](migration-mapping.md)、[配置证据](configuration-evidence.md)、[依赖映射](dependency-mapping.md) |
| R8.8 完整交付 | 激活后的员工进入原上传、审核、Rabbit与三管线，再验证CLI和产物 | [完整链路映射](pipeline-verification-mapping.md)；两模式原证据与独立5项回放/时钟回归已完成，正式CLI003及完整Linux5279项/94.32%已通过，最终资料CI与PR集成待完成 |

本版共有41项业务HTTP操作：9项auth、11项users、5项roles和既有16项文档/上传/审核操作。GET的HEAD行为也按原版保留，但不作为另一项业务需求重复计数。用户管理没有新增ownership、最后一个管理员保护或邮箱唯一约束；修改资料中的邮箱也不会清除验证状态或自动重发激活邮件。这些是固定源的边界，不在移植时补新业务。

## 2. 文件树：按职责阅读代码

比较基准是上述v8起点main。下图只列本版主线的新增/修改文件；原文档与三管线模块继续存在，不因新增身份流程另建一套存储。路径相对仓库根目录。

```text
src/knowledge_hub/
  modules/identity/
    user_service.py / role_service.py       新增：用户业务和角色业务
    service.py                             修改：AuthService编排；同class重导出UserService
    models.py / storage_models.py          修改：命令、UserVO/Page/Stats与email_verified列
    store.py / errors.py                   修改：同PG查询保存和业务错误
    user_router.py / user_schemas.py        新增：11项用户HTTP与原DTO转换
    role_router.py / role_schemas.py        新增：5项角色HTTP与原DTO转换
    router.py / schemas.py                 修改：邮箱流程与logout
    guards.py / validation.py / transport.py 修改：共享身份注入及原校验/序列化边界
    email.py                               新增：原邮件subject/text/HTML与链接拼接
    email_activation.py                    新增：激活双键与24小时TTL
    password_reset.py                      新增：验证码键、10分钟TTL与严格比较
    verification_ports.py                  新增：编排所需小协议
  integrations/redis/{models,client}.py     新增：Redis配置、连接、命令与关闭
  integrations/mail/{models,client}.py      新增：SMTP配置、发送与MIME技术边界
  app/identity_config.py                   新增：原配置到两个技术模型的转换
  app/{identity,factory,lifespan,error_handlers}.py 修改：装配、已有资源复用和错误映射
  core/config.py                          修改：12项原配置
migrations/versions/0004_identity_email_verification.py 新增：显式单列迁移
scripts/legacy_v8/                         新增：固定原采证配方，仅验证工具
tests/fixtures/contracts/v8/              新增：原输出、source/SDK/recipe绑定
tests/unit/identity/ / tests/integration/identity/ 新增及修改：限定行为与真实存储对照
```

UserService单独放入文件是为了让AuthService保留跨层顺序、用户服务专注PG身份操作；旧`identity.service.UserService`仍重导出同一个class。RoleService通过同一个IdentityStore查询，不创建额外连接池。统计也复用该store的两个只读方法，不让路由访问文档私有表。

`verification_ports.py`使AuthService只表达“生成激活令牌”“发送邮件”“读取验证码”等业务动作。具体Redis客户端不决定何时删除token，SMTP客户端不回滚用户；这些决定保留在固定源对应的服务中。

夹具按来源与职责分组，不按生产模块复制。身份原证据352输入中有140个旧v7同输入的新v8对照，另6个DDL/seed场景；基础设施与编排初批292观测中含root的48个AuthService受控流程（之后另补3个独审修复原场景），不能再次把这48算成独立的新原样本。旧v1–v7金样保持，必要的历史测试衔接依据[历史测试映射](historical-test-mapping.md)。原Node只运行采证工具，生产FastAPI不调用Node。

## 3. 逐需求的发起、流转与结束

### R8.4：员工注册并激活邮箱

假设`REQUIRE_EMAIL_VERIFICATION`的实际配置恰为字符串`true`，注册输入带有合成邮箱。路由接受请求后把已按原DTO检查的命令交给AuthService；UserService先查用户名，再对truthy邮箱查重，随后生成ID、hash密码、保存用户并关联ROLE_USER。需要验证时，用户初始`status=0`、`email_verified=0`。

```mermaid
flowchart TD
    A[员工 POST /auth/register] --> B[FastAPI 原DTO → AuthService]
    B --> C[UserService查重 → PG保存用户 → 保存ROLE_USER关系]
    C --> D[EmailActivationService生成32字节令牌]
    D --> E[Redis SET token到userId → SET userId到token / EX86400]
    E --> F[EmailService拼链接与正文 → SmtpMailer发送]
    F --> G[201 / 提示检查激活邮件]
    F -->|发送失败| H[逐键cleanup → 400 / PG用户仍在]
    H -->|cleanup也失败| I[后一个错误向外传播]
    E -->|Redis写失败| J[保留已完成写入并抛错]
    G --> K[员工 GET /auth/verify-email?token=...]
    K --> L[Redis GET → DEL token键 → DEL user键]
    L --> M[UserService读PG → save激活状态]
    M --> N[200 / 激活提示]
    L -->|无有效值| O[400 / 链接无效或过期]
    M -->|PG失败| P[令牌已消费，不自动补回]
```

两个Redis键分别回答“点击这个token会激活谁”和“这个用户上次的token是什么”。重发前会删除旧token，再逐个写入新键；不存在跨两键事务。消费也先GET、再两次DEL，所以两个并发请求可能先读到同一值。代码与测试保留这种交错，没有加Lua或GETDEL改变原行为。

普通注册在验证开关关闭或没有truthy邮箱时仍执行原用户/角色保存，但不走Redis/SMTP。无论开关是否关闭，truthy邮箱查重都已进入本版UserService。开关控制业务分支，不控制基础设施是否构造。

### R8.1：管理员管理用户，员工管理自己

激活后员工可以登录。对于受保护路由，IdentityRoute先验Bearer，再查当前PG用户和角色；需要ADMIN的管理入口还要检查角色，之后才执行业务DTO和服务。全局body/URI处理仍可能早于guard，不能将全部解析错误都改成401。本人资料/改密使用guard中的用户ID，不让客户端另传目标用户替代它。

```mermaid
flowchart TD
    A[管理员 POST /users 或 PUT /users/id/roles] --> B[Bearer → 当前PG身份 → ADMIN → DTO]
    B --> C{创建用户还是替换角色}
    C -->|创建| D[用户名检查 → ID/hash → 用户save提交]
    D --> E[读目标用户 → 查启用角色并核输入长度]
    C -->|替换| E
    E --> F[DELETE旧关系 → 每个新关系分别save]
    F --> G[创建入口再读UserVO / 分配入口返回原roleCodes]
    D -->|后续失败| H[用户保留]
    E -->|缺失或重复code| I[原404 / 不把输入去重]
    F -->|第N条失败| J[已提交关系保留]
    K[员工 PUT /users/me 或 /users/password/change] --> L[Bearer中的本人ID → UserService]
    L --> M[读用户 → 修改允许字段或校验旧密码/hash → save]
    M --> N[UserVO或改密提示]
```

用户save不只是对初次读取做字段比较：仓储按原TypeORM保存规则再次读当前行，再diff/UPDATE；目标行已消失时可能INSERT。这样才能保留并发写入与返回值的原行为，而不是把空DTO直接当作无操作。profile不会修改用户名或角色，改邮箱不会重新激活；软删除只标记用户，不删除关联关系或文档。

分页按原created_at降序，不能自行加ID排序；非满页可能省略COUNT。固定原的truthy roleCode分页组合会在SQL前触发TypeORM的databaseName错误，已有原记录与回放保留，不能在讲义中描述为已修好的角色筛选功能。详见[身份实现](identity-implementation.md)。

### R8.2：角色CRUD与已有关系

```mermaid
flowchart TD
    A[管理员 /roles请求] --> B[Bearer → ADMIN → 原DTO]
    B --> C{操作}
    C -->|list| D[查询status等于1的角色 → summary数组]
    C -->|create| E[查code → 分配ID → status1保存 → summary]
    C -->|get或update| F[按ID读 → 可选字段save → 含status详情]
    C -->|delete| G[先读角色 → count用户角色关系]
    G -->|有关系| H[400 / 不删除]
    G -->|无关系| I[物理DELETE → 删除成功]
    I -->|并发出现关系| J[由原FK错误结束]
```

list/create的summary省略status，get/update详情包含status；这不是同一个响应模型的偶然差异。UpdateRole.status在原DTO中只有Optional，因此保持宽输入，再由业务/PG决定结果。关联计数不会因为用户已软删除而忽略关系；查询后删除也没有新锁或跨步骤事务来消除竞态。

### R8.3：查看自己创作的文档统计

```mermaid
flowchart LR
    A[员工 GET /users/me/stats] --> B[当前身份 → UserService.get_user_statistics]
    B --> C[PG确认用户存在]
    C --> D[COUNT kh_document / author_id / deleted=false]
    D --> E[另一次SUM view/like/comment]
    E --> F[按JS Number转换 → 统计响应]
```

作者`author_id`决定统计归属，`create_by`只是审计信息；两者不能互换。查询不额外限制发布状态或公开性，所以草稿也可能计入。COUNT与SUM是两个先后请求，保留它们之间可观察到的并发变化和原数值精度，不合并成“更一致”的新SQL。

### R8.5：忘记密码、发送验证码与重置

```mermaid
flowchart TD
    A[员工 POST /auth/password/reset/send-code] --> B[原DTO → 按原email精确查PG]
    B -->|不存在| C[404]
    B --> D[PasswordResetService用lowercase邮箱读Redis TTL]
    D -->|TTL大于540秒| E[400 / 冷却期]
    D -->|其余| F[生成6位code → SET EX600]
    F --> G[EmailService → SMTP]
    G --> H[201 / 已发送]
    G -->|发送失败| I[DEL code → 400；DEL错误可覆盖]
    H --> J[POST /auth/password/reset / email+code+newPassword]
    J --> K[Redis GET并严格比较code]
    K -->|不匹配| L[400]
    K -->|匹配| M[PG重新查邮箱 → hash → save密码]
    M --> N[Redis DEL → 201 / 重置成功]
    N -->|DEL失败| O[密码已改，错误仍返回]
```

PG邮箱查询保持原精确值，Redis键使用lowercase，两层规则不同。TTL必须严格大于540才拒绝，等于540已可继续。verify和delete分开，因此并发重置可能都通过验证码读取，并以最后一次PG保存为准。密码hash失败不会提前删除验证码；PG成功后的DEL失败也不会回滚密码。

### R8.6：登录、logout与旧token继续使用

```mermaid
flowchart TD
    A[POST /auth/login] --> B[查username → status → email_verified → bcrypt compare]
    B --> C[查当前角色 → 写last_login_at]
    C --> D[签access与refresh → 201]
    D --> E[POST /auth/logout / Bearer]
    E --> F[正常guard → 201 已退出登录]
    F --> G[同一个旧access调用 /auth/me]
    G --> H[验签 → 当前PG用户状态/角色 → me再读]
    D --> I[旧refresh调用 /auth/refresh]
    I --> J[验签和type检查 → 当前PG身份 → 再签token]
```

logout没有写Redis黑名单或修改PG，改密也没有改变token的签名有效性。旧token仍要通过到期/签名和当前用户状态检查，并非永久可用。角色按当前数据库读取，所以更改角色可以影响后续请求；refresh和Bearer的buildAuthUser没有新增email_verified检查，不能把登录的全部规则复制过去。last_login_at在签token之前保存，签名失败也保留该时间。

### R8.7：显式迁移与应用资源生命周期

```mermaid
flowchart TD
    A[运维显式执行Alembic upgrade] --> B[0004给kh_user加email_verified SMALLINT DEFAULT1 NOT NULL]
    B --> C[旧用户默认1 / 旧role-link-document-review-journal保留]
    D[启动FastAPI lifespan] --> E[Settings原12字段 → identity_config转换]
    E --> F[构造Redis/Mailer与三个验证小服务]
    F --> G[复用现PG资源 → IdentityStore/UserService/RoleService/AuthService]
    G --> H[app.state注入IdentityServices → 请求可用]
    H --> I[应用退出 → 回收本次拥有的资源]
    I --> J[Redis await QUIT / 非池SMTP发送连接已释放]
```

源新库DDL和Python显式升级不是同一机制。原CREATE TABLE IF NOT EXISTS不会给已有v7表补列；Python沿已接受的Alembic机制用0004升级，不修改0003或在启动时自动改表。新增列是SMALLINT，不加0/1 CHECK，也不把旧用户默认变成待激活。

配置转换保留源的字符串strict开关和JS Number规则。Redis构造即安排连接与离线队列；不会为了“启动检查”增加await-ready。SMTP构造不发送测试邮件，也不额外verify；每次非池发送独立释放连接。验证开关关闭仍装配原有资源。若显式注入特殊document store且未提供identity store，未配置边界会明确失败，不偷偷连接另一套PG。

### R8.8：把邮箱身份接回上传、审核与三条管线

```mermaid
flowchart TD
    A[员工激活后登录 / 带Bearer上传知识文件] --> B[FastAPI multipart → 原文件限制与metadata]
    B --> C[IngestionService → 对应格式parser]
    C --> D[RustFS存解析图片与原文件]
    D --> E[文档用例 / 当前actor补原nullish字段]
    E --> F[PG元数据 + Mongo正文 → Draft响应]
    F --> G[提交审核 / 默认需审配置]
    G --> H[USER审批被403拒绝 / REVIEWER审批]
    H --> I[先审核行save → 文档发布save → publisher]
    I --> J[RabbitMQ三个原消息]
    J --> K[Search消费者 / 消息快照 → ES全文]
    J --> L[RAG消费者 / 读双库 → 分块+Embedding → ES向量]
    J --> M[KG消费者 / 读双库 → 抽取 → Neo4j]
    I --> N[HTTP响应不等待三个索引全部完成]
```

新身份流程没有把文档正文搬入PG或Redis。上传路径继续保留既有文件解析、对象存储和v1双库恢复边界：原文件上传在草稿落库之前，后续SQL失败不删除已上传对象；返回的fileUrl不因此新增为持久化字段。默认需审与免审模式沿原分支分别验证，不能用一个模式代替另一个。

审核人由当前身份进入审核服务。普通员工即使已激活，也不会自动获得审核权限；被guard拒绝的请求没有审核/发布副作用。Search依发布消息快照，RAG与KG按消费时再读取正文，两类来源不能合并。模型失败、空内容、删除和晚到消息沿既有行为处理；HTTP成功不是三套索引的同步提交承诺。

v1双库journal与恢复继续只服务其原文档范围，不能借此为身份/Redis补新补偿。D039仍是唯一已批准修复的原文件解析缺陷；v8不借邮箱功能修改它或其他原缺陷。完整验证必须从真实注册/激活开始核HTTP、PG三身份表、Redis键、实际邮件、文档双库、Rabbit、ES与图，并用独立签名/时刻关系校验动态token；只对明确动态字段建立对应，不整块忽略身份数据。具体资源与逐步证据由[完整链路映射](pipeline-verification-mapping.md)承接。

## 4. 实际验证与未完成边界

截至本草案，原85源/232编译、Node22.23.2与新锁依赖已绑定。身份352输入及6seed、基础设施/编排初批292观测及独审修复新增3观测已分别归档；它们包含受控服务/故障、真实PG/Redis/SMTP等不同层级，不能一概称为完整HTTP成功。

| 已确认的限定事实 | 范围与限制 |
| --- | --- |
| 身份独立审查：537 passed / 0 skip / 202.48s，C0/I0/M0 | 精确8文件的新旧身份/真实PG范围；实现阶段525与后补12的历史结果仍分别保留在[身份记录](identity-implementation.md) |
| 基础设施独立复核：239 passed / 0 skip / 2.90s，C0/I0/M0 | 初轮235通过仍发现两个额外差异；正式补3个原场景及对应RED后，8文件独立回归关闭两项，不代替全仓门禁 |
| root完整链路首轮回放：3 passed / 0 skip / 28.28s | 默认14身份/20文档步骤/18消息/2邮件，免审14身份/16文档步骤/35消息/2邮件；这是独审前的首轮历史结果，后续独审见下一行；不是CLI或全suite |
| 独立完整链路复跑 | 首轮2通过/1失败40.21s（默认模式Rabbit管理API初始化超时）；仅重跑默认模式1失败16.30s（PG默认时间与宿主窗口比较），均保留；限定修复后独立5通过/0skip/38.64s，两种时间来源分开测量且持续值严格，I1已关闭 |
| 完整链路配方修复独立复核：9 passed / 0 skip / 1.16s | 证明失败raw提前保存、始末recipe指纹、邮件与本轮Redis动态值绑定；不是实际完整管线回放 |

**两项基础设施差异已独立关闭**：初审真实原对照发现合法Unicode邮箱原SMTP成功而Python ASCII发送失败，以及INFO NOPERM原继续GET而Python重连失败。正式补3个原场景并产生针对性3RED后，邮件技术层保留Unicode/IDN地址与UTF8 envelope，Redis只对原NOPERM分支跳过ready check；独立239项回归通过。原失败记录保留，DTO、PG邮箱、Redis权限及其他错误范围均未为规避问题而改变。

[正式CLI003](cli-verification.md)已完成40条HTTP、20文档步骤、18消息和7管理命令，187绑定文件一致且正常关闭；独立产物审查已通过。Windows0.8.0包004已构建并通过实际CI同片段审计；修复head339b226的Linux构建与包内容核验也成功。完整Linux suite已通过5279项/0skip/94.32%/866.25秒，最终资料CI和PR合并仍待完成。首轮Linux CI在采证脚本导入排序检查停止，业务suite未运行，失败记录见[验收记录](acceptance.md)。本讲义不把局部覆盖率当全仓覆盖率，也未声明PR16已合并main或下一版已开始。
