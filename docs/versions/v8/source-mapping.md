# v8 原版到 Python 总映射

2026-12-02先行mapping，原R和Python业务实现未开始。源`7c36ac86e3860f240c0dc9740177c6d505aaff52`，比较`84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，v8起点已验收main`bad3e047b8635bb67f32628c6b695a2be0f2ca91`；[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)。

**移植不是重写，不顺便优化；先映射再代码；不确定查固定原项目。** [规格](spec.md)、[契约](../../contracts/v8.md)、[计划](../../superpowers/plans/2026-12-02-v8.md)及下列专题为对应依据；候选签名不是已运行事实。

| 原版入口/职责 | Python落点与唯一writer | 专题和边界 |
| --- | --- | --- |
| UserService/RoleService、三实体与TypeORM | A：identity models/storage_models/store/errors、user_service/role_service | [身份](identity-storage-mapping.md)，同PG、原逐调用，UserVO与AuthUser分开 |
| auth/user/role controllers、DTO与guards | B：identity routers/schemas/validation/guards/transport及必要app body_reader/transport | [HTTP](http-mapping.md)，41入口及原权限/URI/body/DTO错误顺序 |
| RedisService/Mailer/EmailService | C：integrations.redis/mail、identity.email | [基础设施](infrastructure-mapping.md)，技术client不承担业务补偿，SDK默认需D/R |
| EmailActivation/PasswordResetService | C：identity.email_activation/password_reset/verification_ports | [认证编排](auth-flow-mapping.md)，原键/TTL与逐GET/DEL/SET |
| AuthService跨层顺序 | root：identity/service.py保留AuthService，重导出A迁出的同一UserService | [编排](auth-flow-mapping.md)、[接口](interface-mapping.md)，只在原catch转换错误 |
| app/auth/user modules、12配置 | root：core.config、app.identity/factory/lifespan/error_handlers | [接口](interface-mapping.md)，同PG/同UserService，原无条件Redis/Mailer构造，生命周期R |
| init.sql/email_verified | root：0004显式迁移；A：ORM/model列 | [迁移](migration-mapping.md)，区分原新库与Python已接受显式升级 |
| 锁/Compose/验证/发布 | root：依赖/许可/部署CI/完整E2E/CLI；各scope独有recipe/tests | 新专属资源、回环SMTP，不触原工作树/卷/真实配置 |

A共享模型/errors、C小协议、B DI字段按[接口](interface-mapping.md)先统一，再顺序做最小UserService单类拆分；不并写公共文件。统计唯一落在同PostgresIdentityStore的文档count与SUM两个只读方法，复用DocumentRow/同engine；不新增document统计模块、连接池或合并SQL。原TypeORM宽类型、save/remove与分页实效仍需R。

## 固定源变化

下表直接从固定Git blob计算，不导出/修改参考工作树。31路径，含锁文件；不把锁diff行数当包数。

| 状态 | 源路径 | bytes | SHA256 |
| --- | --- | ---: | --- |
| M | `.env.example` | 2352 | `a648a45acc4d9cea8ed9492a01b1cb5ee090e95234c7c39817dbd58b4ab6b554` |
| M | `curl-auth.md` | 3696 | `ab76b7487180c438c9188bb5df3395fcec596cdf622bea0a58dc27507261bd07` |
| A | `curl-users.md` | 3674 | `12402728128ecf1eff0cea7d9d81675c50b248b3e841d2b7ad52528951aac5ac` |
| M | `docker-compose.yml` | 6678 | `1dd9cc7633920c65e4fb06a0dc1e3bdbff01e082e65f9ea112627c34611bb286` |
| M | `init-scripts/postgresql/init.sql` | 5489 | `ade68645b4091b90762f500ac1e90e89f5e1fd5659d2b528185e02614525c972` |
| M | `package.json` | 3347 | `3900f333082ad7a29eb758004292f707b9bb00fc149e5b6db869bbc429be1a94` |
| M | `pnpm-lock.yaml` | 378169 | `762ca992b973aba90621a2105530d00567740f7e63335ca90a5e1f995d34b180` |
| M | `src/app.module.ts` | 2842 | `51d2ff5963920ffe7649dd3caca52f4acb341ae4da5957dbb5037987600b2926` |
| M | `src/auth/auth.controller.ts` | 1849 | `718aa159f314aaa75ebd56b7b791b3debbe4fc96316340405a652a47efa3e8da` |
| M | `src/auth/auth.module.ts` | 1476 | `24ecd266bac7a5d7a5b6a97573974bc93a18e59666bf12ff4739bb8472a18f77` |
| M | `src/auth/auth.service.ts` | 6685 | `82287ba94cd3a6194aa864d5acd537684ad31fd2ed5b72c6d011f98626b0d3e6` |
| M | `src/auth/dto/auth.dto.ts` | 596 | `2041322c47fb8779299ae068263a23011ba5b42b258ecaad8f7ca3ea614da453` |
| A | `src/auth/email-activation.service.ts` | 1897 | `8c5bfccaaf36d42973619efe74bd9c81a716cec55adc132f54c25bdf9923158b` |
| A | `src/auth/email.service.ts` | 1752 | `e6c053036f1d48c39fa0ac2d3068155392f3e66b1d433be78f35b58f7af0622b` |
| A | `src/auth/password-reset.service.ts` | 1090 | `b0ef686f917f6d225b13a108016b38c9468145908edc6e66c89691d53ffd393c` |
| A | `src/redis/redis.module.ts` | 205 | `63d750644ccd2c23cd59bc05b3b5edd82b915e56c9a805d1dcfebbdb02454fed` |
| A | `src/redis/redis.service.ts` | 1214 | `bcb9257c9ad0545864b80dfc8e90e16a89f3e8808c4f56d1cab9dfef5c0c4419` |
| A | `src/user/dto/assign-roles.dto.ts` | 216 | `06b35cfc1d46b2eec4f9b6447968519500fdb6d08d3d69fb73a42d0bfdb55f8d` |
| A | `src/user/dto/create-user.dto.ts` | 615 | `c93c13e794a2c619efd9b196c86d819be8623d3acf394d49f4234a7254480c8a` |
| A | `src/user/dto/extra.dto.ts` | 628 | `b60b78cd5d72fec61eb80289f37918ba32377787173f8f4b7696fc6e1baf50c8` |
| A | `src/user/dto/password.dto.ts` | 270 | `f481e740e9e8a98153586309de2e675a211b23a7a07d15525653ef7cc3813d8f` |
| A | `src/user/dto/profile.dto.ts` | 281 | `4ce7267f60efb507b330cd554ccd282c3ba52ec21af1a03a44ffaacdc8e16d8a` |
| A | `src/user/dto/query-user.dto.ts` | 606 | `32b9331feec31d269bc37e3814ef554f31837b2ddf030674e6d702063f3f65bf` |
| A | `src/user/dto/update-user.dto.ts` | 335 | `a352b88de9a94c9f97c55ef98df4247e51eaac9d3745cd178206b398cd98d194` |
| M | `src/user/entities/user.entity.ts` | 1279 | `7ea6b4a1af65a7083b648943831ccc7590f7811a55d9a7a69097b7568bf2ccc6` |
| A | `src/user/role.controller.ts` | 1695 | `90de4d3c8b66b714562cffa862f52646f265ee3b8e57350c777eaad23e5196ad` |
| A | `src/user/role.service.ts` | 2060 | `18d8cf306eede23d09de7ff560949d26e7bf92767043df86f90b6b748c250995` |
| A | `src/user/user.controller.ts` | 2936 | `45ba98ec7b66ba1f5d4c1253c5a7cfd8cfb50a0e4401d196b74ef9f25b6a74ad` |
| A | `src/user/user.module.ts` | 832 | `3450bd3a23d6f552f5bcc37f042178474774ac307f0219cbe8d1cbf0852753e4` |
| M | `src/user/user.service.ts` | 12385 | `3dc630abe3eac0a098ba5e7a8f7f6f89aa3cdfd2db47d833ae8340a944162bbc` |
| A | `src/user/vo/user.vo.ts` | 292 | `3ae5823d14ff3a01cc370cb1470b05e1f66fbfdc8a31f892d4f0fb6a8d0bd443` |

## SDK与原证据门禁

原锁新增mailer2.3.7、ioredis5.11.1、nodemailer9.0.5与types8.0.1；Mailer实际peer为9.0.5，optional8.0.5不能替代。TypeORM仍0.3.27但新增ioredis peer上下文，必须按v8新锁独立安装并记录实际SDK/compiled路径和hash，不能挪用v7 node_modules。

Redis离线队列/连接/quit、Nodemailer缺配置/地址/MIME/TLS/错误、TypeORM分页与save/remove事务细节尚未运行。Python新依赖由成熟库与原D/R选型，旧锁版本不顺便升级，原许可及派生来源按原bytes归档。

正式映射提交前禁止生产和collector代码；提交后原R→RED→最小实现及限定审查继续，不以本表存在视为已实现。
