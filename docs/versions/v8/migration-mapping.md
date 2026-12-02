# v8 身份列、配置与资源映射

2026-12-02，S/D先行、R未运行。固定源`7c36ac86e3860f240c0dc9740177c6d505aaff52`；[规格](spec.md)、[身份](identity-storage-mapping.md)、[基础设施](infrastructure-mapping.md)、[接口](interface-mapping.md)。这是移植不是重写；先映射再代码；不确定查原版。

| 固定原事实S | Python对应D/候选 | 必须执行的R |
| --- | --- | --- |
| init.sql/UserEntity新增email_verified SMALLINT NOT NULL DEFAULT1 | 新0004_identity_email_verification、down_revision0003，仅ADD COLUMN；A model用int，不改AuthUser输出 | 新库身份21列/7索引/2FK；原3roles/3users/4links的新增列默认1 |
| 其余DDL与seed不变，源CREATE IF NOT EXISTS且synchronize:false | 原新库与Python显式升级分层，旧行新增值1，不重建/重seed、不修改0003 | 原已有v7表重跑init无新列；Python升级/降升/错误事务回滚和旧数据保留 |
| SMALLINT无0/1 CHECK、无email UNIQUE | 保留SQL范围及省字段/null差别，不改bool或新增约束 | 省列1、0/1/9、null/超范围错误；register/admin/activate不同赋值 |
| 文档/review/journal及role/link无结构差异 | 不改这些表、类型、索引/关系/恢复 | 完整旧行和约束一致，downgrade仅移除新增列 |

0004沿已接受Alembic机制实施源版本差异，不声称原Nest提供自动ALTER。未版本化已有业务库仍拒绝接管；不auto-stamp或启动补列。migrations/env.py只有实际必要时改，本版没有新表需要扩大拒绝集合。

## 配置与生命周期

原App无条件import Global Redis与Mailer，验证flag仅控制业务分支；模块数组不是构造/初始化/关闭顺序的运行证据。Python factory import无网络，lifespan按原R创建与回收；不能因验证关闭省略资源，不能新增await ready改变原可启动范围。

原UserModule注入User/Role/Link/Document四repository，仍同PG。Python复用documents.postgres和同IdentityStore；明确注入非真实document store时保留显式identity未配置边界，不偷偷连默认库。资源错误影响范围由原R证明。

12源字段：REQUIRE_EMAIL_VERIFICATION、APP_PUBLIC_URL、MAIL_HOST/PORT/SECURE/USER/PASS/FROM、REDIS_HOST/PORT/PASSWORD/DB。root Settings与装配保留缺省/raw值、strict字符串开关、MAIL_PORT的JS Number转换；Redis ConfigService数字泛型不等于运行时转换。C拥有RedisConfig/SmtpConfig小模型与客户端，实际有效port/default由SDK D/R收敛，不先以Pydantic拒绝或规范化。

退出只回收本次拥有资源。源Redis.quit明确存在，Mailer关闭与verify/并发取消仍需SDK/R；不新加业务重试/恢复或启动自动发信。

## 验证与隔离

迁移使用新PG schema和显式旧v7 schema，数据均合成；故障局限专用连接/事务，不停共享库。Redis使用新专属回环端口/DB，SMTP硬限回环sink；保存镜像digest、端口/进程和source/recipe指纹。不部署业务服务，不读原.env或数据卷。

## 2026-12-02 配置边界收敛

root独占`app/identity_config.py`将raw Settings转换为C的RedisConfig/SmtpConfig，供app.identity/lifespan共用。该文件只承接原AppModule mail factory/RedisService构造参数，不引入业务。12字段在Settings保留原raw/default，flag仅比较字符串true；mail端口Number转换须包含数组ToPrimitive，不改变现有旧pipeline数值函数。已运行config001的192输入；补绑定实际ConfigService SDK后必须真实重采002，再据新归档RED与实现。构造SDK替身只截获选项，不冒充真实连接证据。
