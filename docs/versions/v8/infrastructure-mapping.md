# v8 Redis、SMTP与配置基础设施映射

2026-12-02，正式先行映射阶段。固定Nest v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`，对照v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`。v7已验收并经PR14合并，当前v8从main `bad3e047b8635bb67f32628c6b695a2be0f2ca91`创建，关联[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)。

**S**=固定原应用/锁事实；**D**=既有工程或拟Python接口/SDK静态旁证；**R**=必须实际运行才能确认。本页所有v8 R均未运行，未导出、安装、构建或启动v8；候选接口不代表实现通过。移植不是重写、不顺便优化；先映射再代码；不确定查固定原项目。

范围对应R8.7及R8.4/R8.5的技术依赖。总入口见[规格](spec.md)、[总映射](source-mapping.md)、[契约](../../contracts/v8.md)；业务顺序见[激活与重置流程](auth-flow-mapping.md)，共享模型/唯一writer见[接口映射](interface-mapping.md)，HTTP阶段见[HTTP映射](http-mapping.md)，PG列与初始化见[身份存储](identity-storage-mapping.md)。

## 1. 固定源与SDK边界

下列SHA256来自固定Git原blob，不是未生成的dist。源相对v7共31变化路径；本专题不扩大为新增缓存、邮件队列或RedisInsight业务API。

| 原文件 | Git blob SHA256 |
| --- | --- |
| `src/app.module.ts` | `51d2ff5963920ffe7649dd3caca52f4acb341ae4da5957dbb5037987600b2926` |
| `src/redis/redis.module.ts` | `63d750644ccd2c23cd59bc05b3b5edd82b915e56c9a805d1dcfebbdb02454fed` |
| `src/redis/redis.service.ts` | `bcb9257c9ad0545864b80dfc8e90e16a89f3e8808c4f56d1cab9dfef5c0c4419` |
| `src/auth/email.service.ts` | `e6c053036f1d48c39fa0ac2d3068155392f3e66b1d433be78f35b58f7af0622b` |
| `src/auth/auth.module.ts` | `24ecd266bac7a5d7a5b6a97573974bc93a18e59666bf12ff4739bb8472a18f77` |
| `.env.example` | `a648a45acc4d9cea8ed9492a01b1cb5ee090e95234c7c39817dbd58b4ab6b554` |
| `package.json` | `3900f333082ad7a29eb758004292f707b9bb00fc149e5b6db869bbc429be1a94` |
| `pnpm-lock.yaml` | `762ca992b973aba90621a2105530d00567740f7e63335ca90a5e1f995d34b180` |
| `docker-compose.yml` | `1dd9cc7633920c65e4fb06a0dc1e3bdbff01e082e65f9ea112627c34611bb286` |

- **S** 实际锁：ioredis5.11.1、@nestjs-modules/mailer2.3.7、其peer nodemailer9.0.5，dev @types/nodemailer8.0.1。锁内optional nodemailer8.0.5不等于实际Mailer发送版本。ioredis依赖commands1.10.0、redis-parser3.0.0、redis-errors1.2.0。
- **S/D** TypeORM核心仍0.3.27/pg8.22.0，peer上下文新增ioredis；Mailer带入模板/CSS等依赖不代表应用新增模板功能。正式采证须新锁安装后记录实际解析路径/SDK源码hash，不使用v7 node_modules冒充v8。
- **D/R** Python生产继续不依赖Node。异步Redis/SMTP客户端的选择与精确版本由root统一锁定；必须对照新原SDK配置、命令、重连/排队、错误和关闭实效，不能直接套候选库默认。目前没有安装或选择完成结论。

## 2. 12个配置字段：root与C的交界

**S** ConfigService的泛型不执行类型转换；get的fallback只用于缺失，不能把空串/null统统当缺省。下表“无fallback”指应用传入undefined，最终SDK行为仍R，不能拿.env.example充当程序默认。

| 源键 / root候选Settings名 | 源应用缺省与转换 | root装配到C的值/责任 |
| --- | --- | --- |
| `REQUIRE_EMAIL_VERIFICATION` / `require_email_verification` | 默认字符串`'false'`，仅严格`=== 'true'`为开启 | root保留raw配置后严格计算bool给AuthService；不是C Redis/SMTP开关 |
| `APP_PUBLIC_URL` / `app_public_url` | EmailService.get默认`http://localhost:3000` | root给EmailService `public_url:object`；保留显式空/null供原JS插值，不去尾斜杠 |
| `MAIL_HOST` / `mail_host` | 无fallback，原值 | `SmtpConfig.host:object` |
| `MAIL_PORT` / `mail_port` | 无fallback，执行JS `Number(raw)` | root用现JS Number语义转换到`SmtpConfig.port:float`，保留NaN/0等；有效port由SDK/R裁定 |
| `MAIL_SECURE` / `mail_secure` | 无fallback，严格`raw === 'true'` | `SmtpConfig.secure:bool`，boolean true不冒充源字符串true |
| `MAIL_USER` / `mail_user` | 无fallback，原值 | `SmtpConfig.username:object`，不自行补/移除auth对象 |
| `MAIL_PASS` / `mail_pass` | 无fallback，原值 | `SmtpConfig.password:object`；如工程使用SecretStr，root传实际raw值，不把包装对象送SDK |
| `MAIL_FROM` / `mail_from` | 无fallback，作为Mailer defaults.from | `SmtpConfig.from_address:object`；不由Email业务另造默认发件人 |
| `REDIS_HOST` / `redis_host` | 默认`localhost`，其余原值 | `RedisConfig.host:object` |
| `REDIS_PORT` / `redis_port` | 默认数字6379，不执行应用Number转换 | `RedisConfig.port:object`，不提前Pydantic转int/拒绝 |
| `REDIS_PASSWORD` / `redis_password` | 无get fallback，再执行`password \|\| undefined` | root对raw值用JS truthiness计算后给`RedisConfig.password:object`；不使用SecretStr包装对象的真值 |
| `REDIS_DB` / `redis_db` | 默认数字0，其余原值 | `RedisConfig.database:object` |

**D** root唯一写Settings、12字段默认/读取和源转换、factory/lifespan装配；C唯一写两个typed config声明与SDK适配。`object`是保留已知JS/config宽度的静态类型，不是Any或运行时自动校验。C不重复读取.env、不改root配置，不提前规范化host/邮箱/URL或给异常port补587。

## 3. Redis资源与命令映射

**S** `RedisModule`为Global；AppModule无条件导入，RedisService构造调用new Redis。显式只有host/port/password/db与`maxRetriesPerRequest:3`；没有应用级enabled/TLS/username/连接ready等待。

| 原入口 | 原行为 | Python候选落点 / 必保留边界 |
| --- | --- | --- |
| constructor，service:9–17 | 构造一个原Redis client | `integrations/redis/client.py`，两个验证服务复用同一实例；实际连接时机/是否阻塞启动R |
| get:20–22 | `client.get(key)`返回str或null | `RedisStore.get(key:object)->str\|None`；不把空str变None |
| set:24–30 | 仅ttlSeconds!==undefined时执行`SET key value EX ttl`，否则普通SET | `set(key:object,value:object,ttl_seconds:object=UNDEFINED)->None`；显式null/0/小数送SDK阶段R，不用`if ttl`跳过 |
| del:32–34 | await DEL，忽略计数 | `delete(key:object)->None`，不额外GET或不存在报业务错 |
| ttl:36–38 | 原TTL整数 | `ttl(key:object)->int`，保留-1/-2，不替业务计算剩余时间 |
| destroy:40–42 | await client.quit() | `close()->None`候选保留QUIT命令与等待/错误；不是任意disconnect的别名 |

**D** `integrations/redis/models.py`声明`RedisConfig(host,port,password,database:object)`与上述`RedisStore`协议。C负责技术client/models，root负责生命周期所有权；不为activation/reset各造资源、另加PG池或默认silent no-op。

**R门禁** 每请求maxRetriesPerRequest3不等于重连总共3次。离线队列/请求flush/reconnect/ready-check/quit等实际ioredis默认尚未读取新安装SDK；不能先新增await ready、延迟构造、后台任务超时或重试包装。原配置错误同步抛出与网络失败异步传播也需分开记录。

## 4. 邮件业务与SMTP技术边界

**S** AppModule MailerModule.forRootAsync无条件装配；AuthModule引用MailerModule。只有一个transport配置及defaults.from；EmailService没有显式SMTP close钩子，实际Mailer SDK生命周期仍R。

| 候选公开形状（D） | 唯一writer / 源责任 |
| --- | --- |
| `integrations/mail/models.py:SmtpConfig` | C；`host/username/password/from_address:object, port:float, secure:bool`；root按第2节传值 |
| 同文件`MailMessage` | C；`to:object, subject:str, text:str, html:str`，对应源sendMail四字段，不给HTTP新增输入 |
| 同文件`Mailer` | C；async `send(message:MailMessage)->None`；技术层负责实际SDK发送/错误，不更新Redis或PG |
| `integrations/mail/client.py` | C；复用配置的实际transport。SMTP verify/close能力及root调用顺序待SDK/R，不先固定no-op close或await verify |
| `modules/identity/email.py:EmailService` | C；构造`(*,mailer:Mailer,public_url:object)`，发送两种源消息，方法签名见[auth流程](auth-flow-mapping.md) |

**S/D** 中文主题、text/html、username/链接插值属于EmailService业务；发件人默认、envelope/MIME/中文编码、Date/Message-ID、TLS/认证/服务端拒绝属于SMTP技术SDK事实。正常参数注解不能提前排除direct undefined/null宽度。完整原message与完整SMTP DATA均须归档后才能界定动态字段；不先模板化、转义HTML、裁空白、重新选择编码或删MIME断言。

**S** EmailService只await sendMail，返回info不进入Auth成功响应；C.send不吞错误、不清Redis、不把任意邮件失败自行变400。源Auth catch/cleanup由root编排，包含cleanup再次失败覆盖原400的边界，见专题流程。

## 5. 原运行与迁移/交付的分层门禁（全部待R）

| R组 | 固定原需观察 | Python RED / 验证边界 |
| --- | --- | --- |
| I01 配置与生命周期 | 12键缺失/空/null/严格字符串/直接boolean；原Nest构造/init/HTTP可用/close，Redis认证错/网络断开/quit有未决请求；SMTP是否verify/close | raw Settings→typed config→实际SDK阶段；旧PG/Mongo/MQ/ES/图关闭顺序不靠数组书写顺序推定 |
| I02 Redis实际wire | GET/DEL/TTL missing、空值、-1/-2；SET无TTL/EX86400/600/0/负/小数/null/undefined；连接、重连、排队与失败 | 使用新专属Redis namespace/DB或实例，逐命令/返回/错误/TTL记录，不触原卷或清库 |
| I03 SMTP实际wire | 固定NodeMailer9.0.5→回环合成SMTP sink，envelope/完整DATA/服务端reply；EHLO/AUTH/STARTTLS/MAIL/RCPT/DATA失败 | 只用127.0.0.1、合成地址/凭据；所有动态归一先有原观察，不向smtp.qq.com或真实收件人发送 |
| I04 SDK默认与类型 | ioredis/Mailer/Nodemailer新锁解析路径、源码/许可hash，实际port/host/TLS/timeout/重试/关闭 | Python SDK官方API/源码+原R后锁版本及窄adapter，不运行Node作为生产依赖 |
| I05 PG升级与回归 | 新列默认1、旧行、原init.sql仅CREATE与实际缺列错误；同PG身份与文档/审核数据保持 | root显式Alembic候选0004，见身份专题；不自动stamp/启动补列/重seed/新增email唯一性 |

采证先固定v8 Git/原锁/source-build/compiled/SDK/recipe manifest，再区分controlled端口故障与实际PG/Redis/SMTP证据。来源原bytes、失败和合成环境保留；业务四流程的键/PG/mail残留另按auth专题矩阵核验，不能用纯技术send成功替代业务通过。

**S/D** Source Compose新增redis:7-alpine/RedisInsight2.50及独立volume；tag没有历史digest。正式测试仅使用新专属回环资源并记录实际版本/digest，不访问旧卷；RedisInsight不是应用必须运行依赖。源码没有SMTP容器，测试sink属于采证设施，不新增业务邮件API。

本页仅正式映射，无代码、依赖安装、源导出或运行结果；须映射独审并提交后按既有授权实施。root承担配置、装配、迁移、总集成/CLI/包/CI，C不同时编辑这些共享文件。
