# v9 原版→Python总映射

2026-12-02，正式映射阶段，所有v9原R/Python运行均未执行。固定Nest v9 `64dedb2f442aed9d54b15da9877f34f38a256081`，对照v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`；Python起点accepted main `752fe61f583a9c6fabea8e863a879b7ad53d1dfe`。这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原版。

[规格](spec.md)、[接口与写权](interface-mapping.md)、[权限](permission-storage-mapping.md)、[团队](team-storage-mapping.md)、[HTTP](http-mapping.md)、[迁移](migration-mapping.md)、[契约](../../contracts/v9.md)、[计划](../../superpowers/plans/2026-12-02-v9.md)共同约束实施。S为固定源，D为实际SDK/既有架构，P为候选Python，R为真实运行；目前只有S/D/P。

## 27个变化路径逐项映射

下表前缀均是源Git路径；Python业务文件默认位于src/knowledge_hub/modules，root装配位于src/knowledge_hub/app。A/B/C为接口表明确的唯一writer，禁止并写公共文件。

| 固定原路径 | 源变化→保留行为 | Python对应及writer |
| --- | --- | --- |
| `.env.example` | 配置不增加，只有SMTP说明注释变化 | root；保留现配置 |
| `curl-rbac.md` | 仅参考例子，以实际Controller/guard/R为准 | B；HTTP契约 |
| `curl-users.md` | 仅参考示例变更 | B；HTTP契约 |
| `init-scripts/postgresql/init.sql` | 5表/38列/30seed追加 | root；0005_permissions_and_teams.py |
| `src/app.module.ts` | 共享PG新5实体及TeamModule | root；app装配与metadata |
| `src/auth/auth-user.interface.ts` | AuthUser新增permissions | A models；B输出 |
| `src/auth/auth.module.ts` | JWT/Roles后注册PermissionsGuard | B guards；root装配 |
| `src/auth/decorators/require-permission.decorator.ts` | RequirePermission元数据 | B；identity/guards.py |
| `src/auth/permissions.guard.ts` | 未标注放行、ADMIN旁路、ANY匹配 | B；identity/guards.py |
| `src/auth/roles.guard.ts` | 原角色语义/注释对照，Public不免角色 | B；identity/guards.py |
| `src/common/constants/permissions.ts` | 18隐式权限按原顺序 | A；permission_service/models |
| `src/team/dto/team.dto.ts` | Create/Update/Query及转换校验 | B；teams/schemas.py |
| `src/team/entities/team-member.entity.ts` | 成员5列及raw实体 | C；teams/models/storage_models.py |
| `src/team/entities/team.entity.ts` | 团队11列及raw实体 | C；teams/models/storage_models.py |
| `src/team/team.controller.ts` | 9操作及裸成员数组 | B；teams/router/transport.py |
| `src/team/team.module.ts` | Team/Member/User同PG | root；lifespan |
| `src/team/team.service.ts` | 9方法与逐步提交/原树 | C；teams/store/service/errors.py |
| `src/user/dto/permission.dto.ts` | 权限Create/Update/Query/Assign DTO | B；identity schema/validation |
| `src/user/entities/permission.entity.ts` | 权限14列 | A；permission_models/storage_models.py |
| `src/user/entities/role-permission.entity.ts` | 角色权限4列 | A；permission_storage_models.py |
| `src/user/entities/user-permission.entity.ts` | 用户权限4列 | A；permission_storage_models.py |
| `src/user/permission.controller.ts` | 权限8操作 | B；identity router/transport |
| `src/user/permission.service.ts` | 13方法/3查询合并码 | A；permission_models/store/service.py |
| `src/user/role.controller.ts` | GET/PUT角色权限 | B；identity router/schema |
| `src/user/user.controller.ts` | GET/PUT直接权限；旧赋角色增加权限标注 | B；identity router/schema |
| `src/user/user.module.ts` | 新增3实体/权限service/controller | root；app/identity.py |
| `src/user/user.service.ts` | 先角色后权限，不改旧CRUD | A；identity/user_service.py |

## 冻结源指纹

以下SHA256为固定Git blob原bytes，不是当前参考工作区、编译产物或运行指纹。源package和lock无变化，原src/auth/auth.service.ts、JWT strategy与旧身份DTO按专题补充绑定；运行导出后必须另建source/build/SDK manifest。

| 路径 | Git blob | SHA256 | bytes |
| --- | --- | --- | ---: |
| `.env.example` | `d5dfeeb930eeb089cbc1e749e77b35ae4197ee6b` | `1e4b9b667eeac0b2795f9dbab05cc4769b5d3d77981eaed11b08976d7dc3f206` | 2329 |
| `curl-rbac.md` | `1478e8bccb5fdf786451ec04d2c3025fb51da2d1` | `9cf47188a25729f6dbe8ae8986e36f049872c26c81aba532dfeaeb7f36a3fd5e` | 2920 |
| `curl-users.md` | `930d9796ea990911b038b2944d322409225c55c0` | `8fd52e58b94b0d8c40b2feabd41fe5aa8d5b329bb1918f18bb130305b960cc67` | 3618 |
| `init-scripts/postgresql/init.sql` | `2a8465eb798403025abb7afa3cafa05b49114d75` | `4bf37fd79b3efaabf11978436862f312f47332b1bed2aac4f4149b89048b8abe` | 11864 |
| `src/app.module.ts` | `93fdb7c6afbd0f5c5ac8e4fa5343e8fbaffd7bd4` | `9328636c7d89071a8699320aa22bb069d894f66a61c5e2fe2adbf8c41b180be3` | 3406 |
| `src/auth/auth-user.interface.ts` | `853bb9996de608cab04356f4fd2fd8ac272d9fd4` | `87dbf547695978479f2ab77cef1bb7e6f2cda6ca6d630d7580438fa651fd36af` | 248 |
| `src/auth/auth.module.ts` | `5abb6d3f43075c278109f313a5bcc6f0be3d6a9b` | `391f9b25ff97cd8fdde16d4b9f0b611471327e1f02184efec0fe56242080caf0` | 1605 |
| `src/auth/decorators/require-permission.decorator.ts` | `301b376a71d1d92021fe29452f7d158a927bda84` | `b28bdca4ed9b5a42d0d6d9a196e448e3cee714ee0d6a02ec7ff984ed6205dcd2` | 307 |
| `src/auth/permissions.guard.ts` | `12a29895c0133e36f49b0c8c44f272a9672e4f2d` | `02808a85a8ff2f57aed9903f6ea732c64d2d425ec182265d6d91370f2baea416` | 1363 |
| `src/auth/roles.guard.ts` | `e16f9ead71892d81e53aee9151f3c3c15a0343f5` | `1d080cdb25ecbd4a81a6b31cf537472398ea4f0125ff7733f96b3659c99ff7e8` | 1572 |
| `src/common/constants/permissions.ts` | `35d86db23365e0cea3362023fa1c4a6103043891` | `68e722f70023135a927fced1eef70e4f887af226360ea22a296b15aed80a7943` | 695 |
| `src/team/dto/team.dto.ts` | `c3b64c27644f47369ccd7eab29431ab9c17f1593` | `3ae2a239df7d6d71702e51f8b384b1aeda967d7478c6affdbe47c91ead3e2b02` | 1287 |
| `src/team/entities/team-member.entity.ts` | `b0c4cb9680f4507e58bee23f2d2a8ea623a1bb91` | `d50183193e220e78e490d2d1643ee798de3d3ae501b682078855f0e05dcdd146` | 667 |
| `src/team/entities/team.entity.ts` | `7ab5fc9ac814a56f29ab10010c873a32ae8fd52b` | `d78579ce98e77e39f366e225ef76769a2478b8c524e5a933e87ff0f405364bf6` | 1195 |
| `src/team/team.controller.ts` | `7d701689feaa95671b2187e3160cef7e5a7a1781` | `7b71bfcbe9e5328f88aaf038d60f29f350f2d4eba1e6b08627ae9732d31717e3` | 2046 |
| `src/team/team.module.ts` | `3f35e13fe2d94d5528580576f421f4167030f5df` | `fe13c55239b6563705d5209a5d4c95d8a9d6e985bd0258538728ffe52805a7a0` | 586 |
| `src/team/team.service.ts` | `e1bb5c5a79f379868ac2ef70140f9afed2544915` | `ad149455b1a161386610febc6736f0e5669c1aa039dabce65af0108ef3a99d37` | 5478 |
| `src/user/dto/permission.dto.ts` | `ea42d001263ed4f85b016dac3b8a2d42e8b98e56` | `ec0818df640cf8df6d9af68923224a81b06d7c85fdda9cece178592ad0f9bb24` | 1695 |
| `src/user/entities/permission.entity.ts` | `43e3d6c5a4432d7f91656705ab015e95e235f5ab` | `3ede9c44708290c6c4b539619eedf2e748d286d962c81f8edecef99451309af5` | 1484 |
| `src/user/entities/role-permission.entity.ts` | `a92acfe3e30d0d4556b85f6cf488042cb94b482c` | `49d3c7ae2f53dd74ced4f1ceb6a413b2fb2c96fbc5996cdc9f1df63bc91dbccc` | 596 |
| `src/user/entities/user-permission.entity.ts` | `11660436f6de5d78dae86872984361c88458522f` | `d18af6d9c0cb26f85d61dbef558fff7e8d96982b538f719a0f59333696c55300` | 596 |
| `src/user/permission.controller.ts` | `b94b345f514cffd8bae4de52f637109043b9e809` | `bdcdf919d57a9db3d021ad7cb376614a207ab1ae16280962d928b4bf2768c6bc` | 1935 |
| `src/user/permission.service.ts` | `e1e7f549c69600bdeccaf4774da7756db3c8eff5` | `f745e4379dee9d1038d24d4f13f2926fda0c32dc57a170d57931aa535cc48a3b` | 8978 |
| `src/user/role.controller.ts` | `2be5ee00f8f478cecec79850fd8f5bf214260331` | `1956f2ca254c757a0b20eca48c2f4fe0ee7a4ebb3193f9b82f6a880416415f84` | 2541 |
| `src/user/user.controller.ts` | `6eb466b0fb1672999b50697fee89159a0ad59f19` | `8124b2785cc297de7a2622dea6ffa0b0ace9f0648bd2959261f18b3da27dc661` | 4099 |
| `src/user/user.module.ts` | `7a82ec7f70b452f0124f94bc6b77400b46e3d166` | `4cb0ae8a78eb6d7ef30e9a04027eb8ffcedb0748ea2ba5ac049f4920f7952615` | 1307 |
| `src/user/user.service.ts` | `51e736b37e1da273171890e2535fe83a0ab55c86` | `a9af91acc04f68e171612d8242455806473f2664e5c37167caf3ce336e36fba1` | 12770 |

## 模块与独审边界

权限CRUD及计算仍对应原UserModule，留identity内以permission_*文件聚合，不把新SQL塞入旧IdentityStore；TeamModule对应modules/teams，替代此前未实施的organizations目录占位。access_control仅保留未来文档可见性范围，本版不造空目录。该目录落实不改变API、存储职责或旧代码组织，见[架构](../../refactor/architecture.md)与D045。

同PG公开UserRow/RoleRow/UserRoleRow只作为对应原join/FK的存储投影复用，不调用别的模块私有repository、不借身份资格筛用户。TeamService只store+ids，PermissionService只store+ids；PG生成时间与save原返回按R，不能为统一风格加应用Clock。

A owns权限4新文件及AuthUser/UserService窄增量；B ownsDTO、HTTP、guard、IdentityServices及team路由；C owns团队models/storage/store/service/errors；root owns0005/env、factory/lifespan/identity/error_handlers、配置/包/CI和公共测试支持。专属collector/test路径在实施前明确登记，跨域文件只由root分配一次；所有Git index/commit/push由root串行。

## 不确定项与证据收敛

- raw/DTO/PG是不同边界：undefined/null find-options、Number和字符串等价ID、save返回类型、数组/对象/primitive输入、错误顺序及TypeORM分页COUNT必须原R，不能直接用Pydantic/SQLAlchemy默认补规则。
- SQL无order的权限码/成员返回不能擅自sort。直接码→角色码→JS Set→另读启用管理员角色→18隐式码；保持查询顺序/独立快照、无事务。
- 角色赋权先查角色，直接用户赋权service不查用户，HTTP Controller另查用户；关系先删后逐条存，成员先team→users IN→逐条find/save。失败留下原局部状态。
- TeamController Public树与ADMIN Roles叠加、旧/users/me动态路由、permissions字段影响旧auth接口、角色删除新FK，全部用v9自己的原证据，不改旧golden掩盖差异。
- 先原catalog/seed后0005 RED；保留旧SQL/seed/journal，缺引用seed时迁移回滚；无新依赖、额外索引、关系清理或文档可见性。

首次正式采证前必须全仓无缓存静态门禁和recipe/source指纹；改变recipe后真实重新采集并留旧失败/原始字节。完整pipeline/CLI映射在对应新采证前补齐；当前无v9导出、collector、生产代码或运行结果。映射独审提交push并建立Closes #17 PR后才进入实现。
