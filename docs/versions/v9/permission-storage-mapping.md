# v9 权限服务、PostgreSQL 与认证读取映射

2026-12-02，正式先行映射，**仅S/P；原R、Python实现和验收均未运行**。v8已通过PR16合并至main `752fe61f583a9c6fabea8e863a879b7ad53d1dfe`，v9由该accepted main创建，关联[Issue17](https://github.com/ZKshun/knowledge-hub-fastapi/issues/17)。这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原版。

固定原Nest v9 `64dedb2f442aed9d54b15da9877f34f38a256081`，对比v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`。本轮用参考仓库Git对象只读核对，不读取运行数据，不修改原仓库。**S**=固定源码事实/明确推导，**P**=拟议Python接口，**R待证**=须实际原锁构建/原服务/PG或HTTP观察。类型注解、源码阅读、已有v8测试均不能冒充v9原R。

本专题负责权限服务、三张PG表、身份权限读序及失败残留；[共享接口](interface-mapping.md)定义唯一writer与装配，HTTP/DTO由B的[HTTP映射](http-mapping.md)与[契约](../../contracts/v9.md)承接，team由C的[团队映射](team-storage-mapping.md)承接。

| 需求 | HTTP/DTO入口（S） | 应用/存储闭环 | 响应及失败边界 |
| --- | --- | --- | --- |
| 权限列表、树、分页、子项和详情 | PermissionController27–54；QueryPermissionDto98–115 | listAll/getTree/page/getChildren/getById，PG筛选/排序各自保留 | 完整实体、children树或page对象；父不存在不拦子项查；详情缺失404 |
| 新建、修改、软删权限 | PermissionController57–73；Create/UpdatePermissionDto11–96 | 查重或按ID读取→逐字段处理→save；删除先child/role/user三个count | create/update返回save实体，不强制GET重读；delete由Controller返回删除成功消息；失败前已提交动作不补偿 |
| 角色权限全替换 | RoleController78–96；AssignPermissionIdsDto117–120 | ensure role→有效permissionIds验证→DELETE全旧关联→逐个save | GET/PUT返回raw roleId与permissionIds；重复ID不先去重；部分save失败留下已写新关联 |
| 用户直接授权与有效权限 | UserController113–137；同赋权DTO | **Controller先findByIdOrThrow**；GET再有效codes三读→direct IDs；PUT再全替换 | Controller返回raw userId；服务direct方法本身无user存在/status/deleted校验，不把HTTP前置检查下沉 |
| 当前认证身份权限 | UserService86–134；AuthUser interface9 | user→enabled roles→direct→viaRole→再次enabled roles→有序Set+ADMIN追加 | AuthUser新增permissions；UserVO/JWT claims不增加；读取失败传播，login尚未touch/sign |
| 显式schema升级 | SQL105–176与三个entity | 新permission/link表及17/8/0种子，与teams同版迁移 | 不启动建表/seed；自然键冲突不吞；新role-permission FK可使旧role物理删除失败 |

## 1. 当前身份的权限是按顺序读出的

`UserService.buildAuthUser`（user.service.ts102–110）严格执行：await查未删除user→status必须严格等于1→await查启用角色→await PermissionService查权限→toAuthUser。没有补emailVerified检查。正常成功路径是**5次数据库读取**：user、roles、direct permissions、via-role permissions、再次roles。

`validateCredentials`（113–134）先查username→status→emailVerified→await bcrypt→启用roles→同权限服务。AuthService.login随后才touchLastLogin并签token（auth.service.ts91–97）。权限查询失败发生在lastLogin写入之前；不能预先写登录时间或把权限失败当空列表。

`toAuthUser`新增permissions（user.service.ts86–99；auth-user.interface.ts9）。UserVO仍只有roleCodes，没有新增permissions（70–83）。JWT payload仍为sub/username/type，未把permissions写进token（auth.service.ts69–88）；refresh、Bearer和getMe继续通过buildAuthUser读取当前PG。因此不能增加权限缓存、快照token或复用上一个请求结果。

### PermissionService.getUserPermissionCodes（208–252）

| 顺序 | 实际查询/运算 | 必须保留的边界 |
| --- | --- | --- |
| 1，210–217 | user_permission JOIN permission；user_id匹配，p.status=1、p.deleted=false，取code | 无user存在/status/deleted校验；无ORDER BY |
| 2，219–227 | user_role JOIN role_permission JOIN permission；同p筛选，SELECT DISTINCT code | **不join角色表、不筛role.status**；禁用角色关联的有效权限仍可能返回；无ORDER BY |
| 3，229–232 | new Set([...direct codes,...viaRole codes]) | 按实际查询返回序列先direct后role，第一次出现的位置保留；不能统一按字典排序 |
| 4，234–240 | 再查询user_role JOIN role，筛r.status=1，取roleCode | 与UserService之前的启用roles查询是不同时间点，不可合并/复用 |
| 5，242–251 | 存在ADMIN_ROLES成员则按常量顺序Set.add18码，返回数组 | ADMIN_ROLES仅ROLE_ADMIN；不读取这些码是否有权限记录、是否禁用/软删，也不是追加所有权限/菜单 |

三次权限查询顺序await，不是Promise.all或单SQL，也没有跨查询事务。角色在UserService角色读取与第4步之间变化，返回roles与管理员隐式权限可以不一致；要以原交错R证明，不优化成同一快照。SQL DISTINCT不等于确定的字典排序；最终序列关系要结合真实PG和受控返回记录。

`ADMIN_OPERATION_PERMISSIONS`（constants/permissions.ts4–23）精确18码，追加顺序如下：

```text
document:list, document:create, document:edit, document:delete, document:review,
document:category, document:category:query, document:tag, document:version,
system:user, system:role, system:permission,
system:permission:create, system:permission:edit, system:permission:delete,
system:team, system:statistics, system:settings
```

其中category/category:query/tag/version/statistics/settings六码没有本版SQL权限seed；不能因为查不到行而删掉隐式权限，也不能补造菜单或功能。直接调用权限服务可为软删/禁用用户读出关联码；正常认证先有UserService的用户过滤，两层不能混为一层。

## 2. PermissionService逐await、响应与失败

下表行号均指 `src/user/permission.service.ts`，返回值是service结果，HTTP状态/异常wire留给原R。

| 需求/方法 | 顺序与结束状态 | 关键失败/残留 |
| --- | --- | --- |
| listAll 41–46 | find deleted=false/status=1；sort ASC、createdAt ASC→完整实体数组 | 不返回禁用/软删，不仅summary |
| getById 48–54 | await按id/deleted=false查→实体 | 禁用可读，缺失404“权限不存在” |
| getChildren 56–61 | find parentId相等/deleted=false/status=1，sort ASC→数组 | **不先确认parent存在、启用或未删除**；相同sort无额外createdAt/ID顺序 |
| create 63–82 | await查同code且未删除→存在409“权限编码已存在”→Snowflake/create→save返回 | 无父存在/环校验；已软删同code不被应用查重命中，但仍占PG UNIQUE，会走数据库冲突 |
| update 84–108 | await getById→truthy且变更code才await查重并赋值→逐字段赋值→parentId严格等于原path id则400“父权限不能是自己”→save返回 | code=null/空串不改；其他定义为null的字段仍尝试写入。查重后尚未save即自父报错，无已提交字段更新；无间接环校验 |
| delete 110–129 | await getById→await未删除child count→有child先400→await role-link count→**仍await user-link count**→任一>0才400→deleted=true/await save | roleBound>0也不提前跳过userBound；后者失败可先传播。禁用child、禁用role/软删user的link仍阻止删除；只软删，不自动删关联 |
| page 131–149 | page/pageSize??默认1/20；deleted=false；keyword?.trim为真才ILIKE name/code；sort ASC、created_at ASC；skip/take→await getManyAndCount→{items,total,page,pageSize} | **没有status筛选，没有JOIN**；关键词%/_保留通配符，无escape；计数优化、raw异常/SQL行为需R |
| getTree 151–164 | await enabled/nondeleted find，sort/createdAt ASC→内存build('0')→带children的完整实体树 | root严格parentId==='0'，不含team的falsy-root或rootOnly逻辑；叶children=[] |
| getRolePermissionIds 166–170 | await ensureRoleExists（254–257，不筛status）→find全部role-link→permissionId数组 | 不筛权限状态/软删、不排序；角色不存在404“角色不存在” |
| assignRolePermissions 172–186 | await确保角色→await验证ids→await删此角色全部旧link→按**原输入顺序**逐项生成ID/create/await save→返回原permissionIds | 角色禁用仍可分配；无去重、事务、补偿；第N次save失败保留前N−1条新link，原link已全删 |
| getUserDirectPermissionIds 188–191 | 仅find此user的全部direct-link→permissionId数组 | **无user存在/软删/status校验**，不筛权限、不排序；合法不存在id可返回[] |
| assignUserPermissions 193–206 | await验证ids→await删此user全部direct-link→按原输入逐个save→返回原permissionIds | **无user预查**；不存在user+[]可直接返回[]，非空只由FK判断；软删/禁用用户真实行仍存在可插link |

`validatePermissionIds`（259–266）先`if(!ids.length)return`，否则find id IN原ids、deleted=false、status=1；found.length必须等于原ids.length，否则404“部分权限不存在或已禁用”。**重复ID通常在DELETE之前失败**，不是忽略重复或先去重。不同文本却同一个BIGINT（如leading-zero）也须原R。验证与删除/插入存在状态变化或物理删除窗口，允许由SQL外键/唯一约束报告，不能补锁。

重复全替换不会保留原link id/createdAt，仍先删再建。没有变更集优化、upsert/bulk或成功后统一提交。删除permission时的三个count也不是锁，计数后新关联/子项可以与软删交错；物理FK不禁止关联一个软删permission。

## 3. DTO前后与分页/树边界

DTO事实来自 `src/user/dto/permission.dto.ts`，只作为service输入分层说明；HTTP错误数组及transform行为需专门R。

- create（11–51）要求name/code字符串、permissionType经Type(Number)+IsInt；无NotEmpty/MaxLength，无1/2/3 enum限制。parentId、menuUrl/apiUrl/method/icon为Optional+String，sort/status为Optional+Number+Int，无0/1限定。DB长度和SMALLINT范围不能伪装成额外DTO规则。
- create默认（service70–79）：parentId缺失/null→'0'；四nullable文本缺失/null→null；sort→0/status→1。name/code/type不默认、不trim。PermissionType枚举只是常量定义，service/DTO/DDL均未强制仅三种值。
- update（dto53–96）全部Optional。**permissionCode是truthy规则**，空串/null/false/0在直接服务层不修改；其余字段仅排除undefined，因此null可以清可空文本，非空name/type/parent/sort/status会尝试NULL写入并由PG裁定。HTTP null可被Optional跳过，其余原始类型不一定能过DTO。
- assignment（117–120）有IsArray及IsString(each)，没有ArrayNotEmpty/ArrayUnique；[]允许清空，重复非空会进入service并按count失败。与team裸数组Body不同，不要复用team输入规则。
- 直接服务调用保留TS类型擦除后的原行为：permissionIds=null/undefined在读length阶段报错，发生在DELETE前；空字符串length=0，跳过验证、DELETE、空迭代，可能返回原空串；非可迭代object/number等falsy-length值可能跳过验证，在DELETE之后for-of抛错。非空string/异常数组会走TypeORM In；精确异常、阶段与残留必须原R，不能仅靠Python类型提示推导。
- query（98–115）只有keyword/page/pageSize；page默认1且>=1，pageSize默认20且1..100。**没有status**；HTTP全局forbidNonWhitelisted可能拒额外status，而直接service即便传入也不用。直接keyword为非null非字符串可能在trim失败，直接page类型可能参与JS算术后由TypeORM处理；不能用正式DTO结果替代raw服务采证。

分页疑点应分开：PermissionService.page不JOIN，orderBy采用`p.created_at`原列名；须真实PG证明查询与getManyAndCount的计数/空页/排序/错误。旧UserService.pageUsers在truthy roleCode时JOIN角色（user.service.ts235–252），保留raw `u.created_at`排序；v8已有TypeORM分页databaseName问题，v9这段未改，应重采同输入回归，**不能因权限也分页就假定同错误，或顺手修旧路径**。

树只取enabled/nondeleted行，从字符串'0'递归。父禁用/软删/缺失时，其启用后代不自动提为root；常规无root的自环/间接环组件不会出现。create没有自父检查，update只raw id严格相等，仍允许间接环；leading-zero等价ID须R。getChildren独立按parentId查询，所以tree隐藏的后代仍可能由getChildren返回。无数据库父FK、无cycle修复；特殊手工id=0数据的递归风险若纳入输入范围须单独受控采证。

## 4. DDL、seed与旧功能受到的新约束

原SQL `init-scripts/postgresql/init.sql:105–176`新增3表，总22列。source实体不是全部关系约束的来源：两个关联entity仅列字段，而FK/复合UNIQUE在SQL中。

| 表 | 列与约束 |
| --- | --- |
| kh_permission，14列（105–120） | id BIGINT PK；parent_id BIGINT NOT NULL DEFAULT0，**无父FK**；permission_name VARCHAR50 NOT NULL；permission_code VARCHAR100 NOT NULL **全表UNIQUE，不排除软删**；permission_type SMALLINT NOT NULL无default；menu_url VARCHAR200/api_url VARCHAR500/method VARCHAR10/icon VARCHAR50可空；sort INT DEFAULT0、status SMALLINT DEFAULT1、两个TIMESTAMP DEFAULTNOW()、deleted BOOLEAN DEFAULTfalse均NOT NULL；无type/status CHECK |
| kh_role_permission，4列（122–128） | id BIGINT PK；role_id与permission_id BIGINT NOT NULL，FK到role和permission；created_at TIMESTAMP NOT NULL DEFAULTNOW()；UNIQUE(role_id,permission_id) |
| kh_user_permission，4列（130–136） | id BIGINT PK；user_id与permission_id BIGINT NOT NULL，FK到user和permission；created_at同上；UNIQUE(user_id,permission_id) |

共3个PK、3个额外UNIQUE、4个FK，没有额外CREATE INDEX、cascade或软删条件约束。BIGINT transformer读取字符串、写入原样交PG（共用transformer7–9）。不能把permissionCode唯一性改为只约束未删行，也不能依据注释补CHECK。

seed为17权限（5根菜单+5文档按钮+4系统菜单+3权限按钮），8个role links，**0个user direct links**；精确ID/字段保留原SQL。8关系为REVIEWER→document:list/review两条，USER→dashboard/document/document:list/document:create/search/profile六条；ADMIN角色本身无role_permission seed。原admin已有ADMIN+REVIEWER角色（SQL97–98），隐式18码仍由常量追加，不能把常量实体化成seed。所有INSERT只`ON CONFLICT(id) DO NOTHING`，同code/复合键不同id仍可能冲突，不扩成无目标冲突忽略。

**新FK影响旧RoleService.delete**：旧service56–62只查user_role count，无用户才physical remove；它没有先查role_permission。v9若角色只剩权限绑定，remove会被新FK拒绝。保留该路径，原R需核实际错误与原行残留，不自动解绑/软删角色。旧UserService.deleteUser仍只软删user（212–215），直接权限link继续存在，permission delete的userBound仍会阻止删除。

UserModule（user.module.ts19–31）把3实体加入同PG forFeature，提供/导出PermissionService并注入UserService，无新数据源。root负责下一份显式Alembic迁移（候选0005，父revision为0004）：先新增permission再两个link，seed依赖既有role/user；与team两表协调同版revision，保留0001–0004和v8数据/journal。降级先依赖表后permission，验证旧身份功能恢复。本文先冻结映射；此轮不生成迁移、不运行升级或原版。

## 5. Python职责与原R清单（P，未实施）

候选：在现identity领域增加PermissionService与命令/实体结果模型、独立PermissionStore/PostgresPermissionStore的精确查询/关系操作及3份表元数据（同identity模块，复用既有RoleRow/UserRoleRow）；继续同PG资源，不为权限另建连接池。UserService注入权限协作者，保留独立role查询，AuthUser增加permissions而UserVO/JWT claims不变。HTTP/guard层由[HTTP映射](http-mapping.md)确定，不在storage静默补用户存在、状态或权限校验。

原R必须覆盖以下闭环，正式v9映射提交与固定构建后再执行：

1. direct→viaRole→Set→admin角色重查→隐式码精确顺序，重复交叉、SQL DISTINCT真实序列与无ORDER BY事实；每个await故障先后。
2. 禁用角色仍viaRole授权、禁用/软删permission被查询过滤、ADMIN隐式码对应DB行缺失/禁用/软删仍追加；auth两次role读取之间的并发翻转。
3. buildAuthUser与login的5次读、bcrypt和lastLogin/sign顺序；既有JWT读取新权限、权限失败不生成空权限或提前写lastLogin。
4. role不存在/禁用；user不存在/软删/禁用的direct读/赋予，空数组与非空FK差异；重复、leading-zero及非法BIGINT、raw非数组的DELETE前后错误。
5. 全替换第N条失败、ID生成/unique/FK失败、重复请求及并发交错，确认旧关系已删和部分新关系残留，不能补偿。
6. create/update missing/null/空串/数值转换、NOT NULL/长度/SMALLINT、已软删code数据库冲突、no-op/save返回与重读差异、父不存在/自环/间接环。
7. delete按child→roleBound→userBound全部调用的错误优先级，禁用child、软删user关联、计数与save间新关联；tree/children隐藏父/孤儿/循环与排序。
8. Permission page无JOIN真实查询、count优化和raw参数；旧user truthy-roleCode的JOIN分页错误单独回归，不扩大修复。
9. 全22列、3PK/3UNIQUE/4FK、17/8/0seed、新旧数据升级与降级、自然键冲突和旧role删除新FK失败。完整DDL/seed由本节和源指纹绑定，不依赖未提交的.local预读产物。

## 6. 精确种子输入（S，尚未执行）

以下仅为固定源SQL138–176的17权限/8角色关联；未列字段采用第4节原DDL默认值或NULL。`kh_user_permission`没有INSERT。原种子ID、文字、父子、URL、icon、sort及仅按id忽略冲突的目标全部保留，不能用隐式管理员码替代。

```sql
INSERT INTO kh_permission (id, parent_id, permission_name, permission_code, permission_type, menu_url, icon, sort) VALUES
    (4000000000000000001, 0, '首页', 'dashboard', 1, '/dashboard', 'DashboardOutlined', 1),
    (4000000000000000002, 0, '文档中心', 'document', 1, '/documents', 'FileTextOutlined', 2),
    (4000000000000000003, 0, '搜索', 'search', 1, '/search', 'SearchOutlined', 3),
    (4000000000000000004, 0, '个人中心', 'profile', 1, '/profile', 'UserOutlined', 4),
    (4000000000000000005, 0, '系统管理', 'system', 1, '/admin', 'SettingOutlined', 5)
ON CONFLICT (id) DO NOTHING;

INSERT INTO kh_permission (id, parent_id, permission_name, permission_code, permission_type, sort) VALUES
    (4000000000000000011, 4000000000000000002, '文档列表', 'document:list', 2, 1),
    (4000000000000000012, 4000000000000000002, '创建文档', 'document:create', 2, 2),
    (4000000000000000013, 4000000000000000002, '编辑文档', 'document:edit', 2, 3),
    (4000000000000000014, 4000000000000000002, '删除文档', 'document:delete', 2, 4),
    (4000000000000000015, 4000000000000000002, '文档审核', 'document:review', 2, 5)
ON CONFLICT (id) DO NOTHING;

INSERT INTO kh_permission (id, parent_id, permission_name, permission_code, permission_type, menu_url, sort) VALUES
    (4000000000000000021, 4000000000000000005, '用户管理', 'system:user', 1, '/admin/users', 1),
    (4000000000000000022, 4000000000000000005, '角色管理', 'system:role', 1, '/admin/roles', 2),
    (4000000000000000023, 4000000000000000005, '权限管理', 'system:permission', 1, '/admin/permissions', 3),
    (4000000000000000024, 4000000000000000005, '团队管理', 'system:team', 1, '/admin/teams', 4)
ON CONFLICT (id) DO NOTHING;

INSERT INTO kh_permission (id, parent_id, permission_name, permission_code, permission_type, sort) VALUES
    (4000000000000000041, 4000000000000000023, '新增权限', 'system:permission:create', 2, 1),
    (4000000000000000042, 4000000000000000023, '编辑权限', 'system:permission:edit', 2, 2),
    (4000000000000000043, 4000000000000000023, '删除权限', 'system:permission:delete', 2, 3)
ON CONFLICT (id) DO NOTHING;

INSERT INTO kh_role_permission (id, role_id, permission_id) VALUES
    (4100000000000000001, 2000000000000000002, 4000000000000000011),
    (4100000000000000002, 2000000000000000002, 4000000000000000015),
    (4100000000000000003, 2000000000000000003, 4000000000000000001),
    (4100000000000000004, 2000000000000000003, 4000000000000000002),
    (4100000000000000005, 2000000000000000003, 4000000000000000011),
    (4100000000000000006, 2000000000000000003, 4000000000000000012),
    (4100000000000000007, 2000000000000000003, 4000000000000000003),
    (4100000000000000008, 2000000000000000003, 4000000000000000004)
ON CONFLICT (id) DO NOTHING;
```

## 7. 固定源指纹

完整18源的Git blob与SHA256如下（15份服务/存储来源及3份Controller交界来源）；行定位已随上文方法给出。

| Source path | Git blob | SHA256 |
| --- | --- | --- |
| src/user/permission.service.ts | e1e7f549c69600bdeccaf4774da7756db3c8eff5 | f745e4379dee9d1038d24d4f13f2926fda0c32dc57a170d57931aa535cc48a3b |
| src/user/entities/permission.entity.ts | 43e3d6c5a4432d7f91656705ab015e95e235f5ab | 3ede9c44708290c6c4b539619eedf2e748d286d962c81f8edecef99451309af5 |
| src/user/entities/role-permission.entity.ts | a92acfe3e30d0d4556b85f6cf488042cb94b482c | 49d3c7ae2f53dd74ced4f1ceb6a413b2fb2c96fbc5996cdc9f1df63bc91dbccc |
| src/user/entities/user-permission.entity.ts | 11660436f6de5d78dae86872984361c88458522f | d18af6d9c0cb26f85d61dbef558fff7e8d96982b538f719a0f59333696c55300 |
| src/common/constants/permissions.ts | 35d86db23365e0cea3362023fa1c4a6103043891 | 68e722f70023135a927fced1eef70e4f887af226360ea22a296b15aed80a7943 |
| src/user/user.service.ts | 51e736b37e1da273171890e2535fe83a0ab55c86 | a9af91acc04f68e171612d8242455806473f2664e5c37167caf3ce336e36fba1 |
| src/user/dto/permission.dto.ts | ea42d001263ed4f85b016dac3b8a2d42e8b98e56 | ec0818df640cf8df6d9af68923224a81b06d7c85fdda9cece178592ad0f9bb24 |
| src/user/user.module.ts | 7a82ec7f70b452f0124f94bc6b77400b46e3d166 | 4cb0ae8a78eb6d7ef30e9a04027eb8ffcedb0748ea2ba5ac049f4920f7952615 |
| src/auth/auth-user.interface.ts | 853bb9996de608cab04356f4fd2fd8ac272d9fd4 | 87dbf547695978479f2ab77cef1bb7e6f2cda6ca6d630d7580438fa651fd36af |
| src/common/constants/roles.ts | c03ff346e287a07b2726a1db51aa7339890b57e0 | d50f4420c5e135ebac14009a5253fdc5daf6898c285a5807abbe41f0530344d5 |
| init-scripts/postgresql/init.sql | 2a8465eb798403025abb7afa3cafa05b49114d75 | 4bf37fd79b3efaabf11978436862f312f47332b1bed2aac4f4149b89048b8abe |
| src/user/role.service.ts | 2dd72885d519942b7f29f5a527300606ff935cd4 | 18d8cf306eede23d09de7ff560949d26e7bf92767043df86f90b6b748c250995 |
| src/auth/auth.service.ts | c8c63bf208deb0849338926b7a4333cdb2adba77 | 82287ba94cd3a6194aa864d5acd537684ad31fd2ed5b72c6d011f98626b0d3e6 |
| src/auth/jwt.strategy.ts | 87e620365ffa0ede7d081173b41bd932b65f3575 | cb71bb2939d8c6c0b018e843987916902a3f1af68cdb062834f0980acc5a00b4 |
| src/common/transformers/bigint.transformer.ts | 5fede6a7121d689e2dc859a2aeba7d9f12486ca6 | 4f88d8fa8351a7ce01351dab617a70ce8e8ee6dcdd342437c66f007994813408 |
| src/user/permission.controller.ts | b94b345f514cffd8bae4de52f637109043b9e809 | bdcdf919d57a9db3d021ad7cb376614a207ab1ae16280962d928b4bf2768c6bc |
| src/user/role.controller.ts | 2be5ee00f8f478cecec79850fd8f5bf214260331 | 1956f2ca254c757a0b20eca48c2f4fe0ee7a4ebb3193f9b82f6a880416415f84 |
| src/user/user.controller.ts | 6eb466b0fb1672999b50697fee89159a0ad59f19 | 8124b2785cc297de7a2622dea6ffa0b0ace9f0648bd2959261f18b3da27dc661 |


## 8. 原 R001 收敛（2026-12-02，Python 尚未实施）

第 1–7 节及文首“仅 S/P、原 R 未运行”保留先行映射时点的事实；本节记录随后在完整静态 gate 放行后取得的 **R**，只收敛已实际观察的存储行为。共享接口签名不变，HTTP/DTO、Python RED/GREEN、升级/降级与完整验收不能由本节推定完成。

固定源仍为 `64dedb2f442aed9d54b15da9877f34f38a256081`，先行映射提交 `94c793a8e4e2cb69279fb86804ac7bdea11c4d8c`。构建 manifest SHA256 `f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0`。原采证 09:23:42.661792–09:24:56.184968 UTC，wrapper/Node exit 0；**402 输入/观察、185 原成功/217 原错误、23 操作含全部 13 权限方法**。错误包含非法输入、显式故障与真实 PG 约束，不是 217 个采集失败。

证据为 [原观察与逐调用 trace](../../../tests/fixtures/contracts/v9/permissions/original-001/observed.json)、[输入](../../../tests/fixtures/contracts/v9/permissions/original-001/recipes.json)、[manifest](../../../tests/fixtures/contracts/v9/permissions/original-001/manifest.json)和[汇总](../../../tests/fixtures/contracts/v9/permissions/original-001/summary.json)。12 原文件按原字节保留；manifest SHA256 `7349c44b58fea60b477ca179a5d626c7aa3359b18b3e05087b3d8e0df028da84`。100 source/277 compiled/3 recipes 始末一致；实际19 SDK包组/1351文件始末字节相同；HTTP/DTO pipe未在本批执行。

| 需求链与实际 case | R：入口→存储/副作用→失败/响应 | 对 Python 存储实现的约束（仍为待实施 P） |
| --- | --- | --- |
| 身份当前权限；`normal-buildAuthUser`、`admin-role-flip-between-auth-reads`、`admin-role-added-after-auth-roles` | user→旧 enabled roles→direct→viaRole→新的 enabled roles，共5次读；默认 codes=`direct,shared,role`。中间禁用ADMIN可返回roles含ADMIN但没有隐式码；中间新增ADMIN可返回roles为USER但已有隐式码 | 必注入permission reader；保留5个await边界和两次独立角色读，不能缓存或合并查询；direct先于viaRole、Set按插入顺序去重 |
| 禁用角色/隐式权限；`disabled-role-grants`、`admin-implicit-disabled-db-permission` | disabled role仍由viaRole提供关系码；ADMIN隐式码在相应permission行禁用/软删时仍追加 | viaRole不能额外join/filter角色status；隐式码不改成数据库seed/存在校验 |
| 缺失/null路径；`raw-id-14/20`、`raw-id-19/25` | findOptions省略undefined/null ID，本基准getById取得401、buildAuthUser先取得101；后续仍使用原raw ID作查询，roles/permissions为空 | 不能统一拒绝、canonicalize后代换或把已读user.id替换所有raw参数；401/101是本基准观察，不是给无ORDER BY查询增加“首ID”排序 |
| **关联 save 不是“新link必定INSERT”**；两个`assign-duplicate-generated-id-*` | 每项仍重新分配ID、调用原save；显式重复ID901时，第二次save按已存在PK发UPDATE，返回原输入`[402,403]`，实际只剩`901→403` | `NewRolePermissionValues/NewUserPermissionValues`只是service创建值，不保证PK未存在；两个`save_*_permission_link`必须保留TypeORM按PK读取后插入/更新的行为。不能强制INSERT、用ON CONFLICT吞错或批量upsert替代；不改变公开接口签名 |
| 全替换故障与重复；两个`assign-trigger-second-*`、`assign-raw-275/277` | DELETE旧关系后首项402已COMMIT，真实PG触发器令第二项403以P0001失败并回滚该次save，首项保留。重复402及等价`402/000402`在数量验证处404，尚未DELETE | 单次save内部事务不等于整段服务事务；保留原输入、验证数量、逐项提交、原错误与部分残留，不补偿 |
| 用户预查边界；`assign-target-320/321/324/325`、`disabled-deleted-user-342/343` | 缺user+[]成功；缺user+非空是FK23503；undefined空集成功而非空23502。软删用户可由direct service分配，Controller先查用户则404；禁用用户通过Controller存在检查 | 不把HTTP存在检查移入PermissionService；FK/NOT NULL仍由存储裁定，不能对空集合额外查用户 |
| 更新/删除；`create-deleted-code`、`update-deleted-code`、`update-concurrent-field`、`delete-role-count-does-not-shortcircuit-user`、`delete-count-then-new-link`、`role-delete-new-fk` | 软删code触发UNIQUE23505；加载后另改icon再save会用旧实体覆盖icon。roleBound>0仍可先传播后续userBound错误；计数后新link可留在已软删permission；旧RoleService remove触发新FK23503 | 保留save的实体快照/并发覆盖、三个count顺序及错误优先级；不新增锁/删除关联/回滚整段；不修旧角色业务以绕过FK |
| 分页/树；`normal-page`、`tree-disabled-parent`、`tree-deleted-parent`及独立root-zero环输入 | 无JOIN的权限page实际成功：page1/pageSize20/total13；禁用/软删父节点下子树隐藏；root-zero环保留原RangeError | 不因旧UserService分页的另一种JOIN错误而给权限page预造同样异常；保留原filter/order/递归规则，不提升孤儿为根或提前修环 |
| 真正双调用但受控交错；四个`race-*` | 两调用者各DELETE后才释放屏障；不同权限均成功并留下402+403并集；相同权限一成功、一嵌套23505，最终只存402 | 保留无全局事务/补锁的原边界；该结果限定于显式屏障调度，不写成任何自然竞态必然发生的结果 |

后续实现和测试应直接引用这些 case 的 input/outcome/trace/after 原值，保留生成ID、PG时间、SQL类型与显式故障标签的含义。新增代码仍按职责映射落在 identity 权限模块；本节不扩展 HTTP、修改 shared interface，也不提前加入 v10 行为。
