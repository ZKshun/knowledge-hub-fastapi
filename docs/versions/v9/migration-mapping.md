# v9 五表迁移与装配映射

2026-12-02，S/D先行，R未执行。固定源 `64dedb2f442aed9d54b15da9877f34f38a256081` 的 `init-scripts/postgresql/init.sql`（SHA256 `4bf37fd79b3efaabf11978436862f312f47332b1bed2aac4f4149b89048b8abe`）及App/User/Team模块。对照Python accepted main752fe61；[规格](spec.md)、[接口](interface-mapping.md)、[权限](permission-storage-mapping.md)、[团队](team-storage-mapping.md)。这是移植不是重写；先映射再代码；不确定查固定原版。

## 原DDL→0005

原v8的12条可执行SQL是v9的精确前缀，旧5表53列/10seed不变。Python还有已接受journal9列，因此现有6表62列；本版仅追加5表38列，预计11表100列、26个含PK/UNIQUE/journal的索引，不含alembic_version。以下 `?` 表示可NULL，其余含PK均NOT NULL；TIMESTAMP不带时区。

| 新表与Python位置 | 精确列类型 | 默认、约束、索引 |
| --- | --- | --- |
| kh_permission → identity/permission_storage_models.py | id BIGINT PK；parent_id BIGINT；permission_name VARCHAR(50)；permission_code VARCHAR(100)；permission_type SMALLINT；menu_url VARCHAR(200)?；api_url VARCHAR(500)?；method VARCHAR(10)?；icon VARCHAR(50)?；sort INT；status SMALLINT；created_at/updated_at TIMESTAMP；deleted BOOLEAN | parent_id=0、sort=0、status=1、两时间NOW()、deleted=false；permission_code UNIQUE |
| kh_role_permission → 同上 | id BIGINT PK；role_id BIGINT；permission_id BIGINT；created_at TIMESTAMP | NOW()；FK role/permission.id，UNIQUE(role_id,permission_id) |
| kh_user_permission → 同上 | id BIGINT PK；user_id BIGINT；permission_id BIGINT；created_at TIMESTAMP | NOW()；FK user/permission.id，UNIQUE(user_id,permission_id) |
| kh_team → teams/storage_models.py | id BIGINT PK；team_name VARCHAR(100)；team_code VARCHAR(50)?；description VARCHAR(500)?；leader_id BIGINT?；parent_id BIGINT；sort INT；status SMALLINT；created_at/updated_at TIMESTAMP；deleted BOOLEAN | parent_id=0、sort=0、status=1、两时间NOW()、deleted=false；idx_kh_team_parent_id(parent_id) |
| kh_team_member → 同上 | id BIGINT PK；team_id BIGINT；user_id BIGINT；member_role VARCHAR(20)；created_at TIMESTAMP | member_role='member'、NOW()；FK team/user.id；UNIQUE(team_id,user_id)；idx_kh_team_member_user_id(user_id) |

合计38列（31非空/7可NULL）、16默认值、5PK、6FK、4非PK UNIQUE、2显式普通索引，共11个新PG索引。没有identity/sequence/自增、parent或leader FK、team_code UNIQUE、enum/CHECK、CASCADE、文档team_id FK或额外索引。新FK保持默认NO ACTION。源实体未完整声明所有FK/复合UNIQUE，必须以init.sql为准，不能只从ORM推导。

| 原seed组 | 0005追加内容 | 必须保留的条件 |
| --- | --- | --- |
| 权限17行 | 根菜单5、文档按钮5、系统菜单4、权限按钮3，原ID/中文名/URL/icon/sort/type逐字段抄自固定INSERT | 9个type1、8个type2、0个type3；不按18隐式码补权限行 |
| 角色权限8行 | REVIEWER的document:list/review两项；USER的dashboard/document/document:list/create/search/profile六项 | 没有管理员关联seed；user_permission无seed |
| 团队2行 | 8000000000000000001 技术中心/TECH_CENTER/parent0；8000000000000000002 后端开发组/BACKEND_TEAM/parent前者；leader原admin，sort1 | 不补leader成员；只写原既有精确行 |
| 成员3行 | 9000000000000000001 技术中心/admin/leader；…002 后端组/admin/leader；…003 后端组/user/member | 依赖原admin/user ID，不补缺失旧用户 |

7条INSERT共30行，全部仅 `ON CONFLICT (id) DO NOTHING`。0005内完整常量须和原v9实际库seed证据逐字段核对，不用概述文本重建数据。新migration名 `0005_permissions_and_teams.py`，revision0005/down_revision0004；原0001–0004精确bytes不动。

升级按permission→role_permission/user_permission、team→team_member依赖创建，沿既有Alembic事务；不执行整份init、不IF NOT EXISTS静默接管、不auto-stamp。缺少被新seed引用的旧角色/用户时保留FK失败和迁移事务回滚，不重seed修复。降级仅依次drop team_member→team→user_permission→role_permission→permission；保留旧10seed、email_verified、document/review/journal及其全部数据。

## 装配与所有权

| 固定原事实 | Python接点与唯一writer | 验证 |
| --- | --- | --- |
| AppModule在同TypeORM连接加入5实体；synchronize:false | root装配元数据；A权限3row，C团队2row，均共享PostgresDatabase | metadata/catalog完整一致；不新增pool或库 |
| UserModule导出PermissionService并注入UserService | root app/identity.py创建PermissionService，注入同一对象至UserService与IdentityServices.permissions | login/build按原顺序独立读，显式fake也必须提供PermissionReader |
| TeamModule独立服务，使用Team/Member/User repositories | root lifespan创建app.state.team_service=TeamService(store,ids)；C store+models，B get_team_service | 同PG、公开UserRow只读join；日期由PG/原save决定，不额外加Clock |
| APP_GUARD顺序JWT→Roles→Permissions | B identity/guards.py；root app安装沿现有入口 | Public仅JWT跳过、roles仍执行；匿名/错误token/禁用/权限组合真实HTTP |
| factory/lifespan现有显式存储注入 | root增加permission_store:PermissionStore\|None与team_store:TeamStore\|None；无真实PG时明确unconfigured | 不默认空权限，不为unit偷偷连默认库；只关闭本次拥有资源 |
| 未版本化既有业务表拒绝迁移 | root migrations/env.py在原6表清单追加5新表 | 新表单独已存在且无版本同样拒绝；不静默接管 |
| 源package/lock无变化、env仅注释变化 | root仅本版项目版本0.9.0及相应锁项目记录；现有95个锁条目（含项目自身）需按实际核验，不升级依赖 | 旧外部package记录及67许可逐bytes核对；不添加配置项 |

`TeamNotFound`/`TeamBadRequest`由root映射既有404/400，具体message和raw返回按原R；数据库异常不新增TeamConflict包装。权限错误复用identity已接受异常边界，具体见接口。Node只用于原采证，生产无Node依赖。

## 必须执行的真实证据

1. 原固定SQL独立空库catalog、40seed与约束/索引；对照原v8 SQL前缀，不将源码计数当实测。
2. Python全新upgrade；真实0004库加入自定义旧行、软删/禁用/未验证用户、旧document/review/journal后upgrade0005，旧行/seed/索引指纹不变。
3. 全部38列类型/nullable/default、5PK/6FK/4UNIQUE/2普通索引和30seed逐字段一致；非法值、唯一冲突、NO ACTION及不存在的非FK parent/leader边界。
4. downgrade0004再upgrade；缺被引用旧seed时事务回滚；同名新表/无版本拒绝，不移除原数据。迁移失败证据保留。
5. 生命周期真实资源/可注入未配置边界、正常关闭与历史身份流程；正式CLI执行upgrade/down/up及新旧业务路径。上述当前均未运行。

## 2026-12-02 原catalog与seed实际R

全仓无缓存static002及采证脚本独审C0/I0/M0后，09:23:47–48Z在新owned库knowledge_hub_legacy_v9_migration执行固定26条原SQL，各statement单独提交。原10表91列、23索引、10PK/7UNIQUE/8FK和40seed全部核对，新增5表38列/30seed与映射一致。四份原始产物位于tests/fixtures/contracts/v9/migration/original-001；observed SHA a8b9a9cc622562a93479080e5de1f68708df37d64467bff6cd3419286153470f，原SQL SHA4bf37fd79b3efaabf11978436862f312f47332b1bed2aac4f4149b89048b8abe；source/recipe始末相同、exit0。

采证finalizer两项留证错误曾经5纯模拟中的3项RED，窄修后5全GREEN且独立复核，原SQL/查询不变，历史证明保留.local/v9-migration-collector-review.json。该R只证明原初始化/catalog/seed；Python0005、升级/降级与回滚均仍未实现/运行。
