# v9 共享接口与唯一文件写权映射

2026-12-02，**正式先行映射，S/P；所有v9原R和Python实施尚未运行**。固定原Nest `64dedb2f442aed9d54b15da9877f34f38a256081`，比较v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`。Python v9从已验收main `752fe61f583a9c6fabea8e863a879b7ad53d1dfe`创建，关联[Issue17](https://github.com/ZKshun/knowledge-hub-fastapi/issues/17)。这是移植不是重写，不顺便优化；先正式映射再代码；不确定查固定原版。

依据[权限/存储映射](permission-storage-mapping.md)、[团队映射](team-storage-mapping.md)、[HTTP映射](http-mapping.md)与[v9契约](../../contracts/v9.md)。**S**是固定源事实，**P**是以下候选接口，**R待证**是后续原运行要收敛的细节。Python注解只定义协作边界，不新增原DTO/服务没有的运行时校验。

## 1. 唯一writer与模块边界（P，root已确认）

下表定义后续实施所有权，**不代表本轮允许写生产或采证代码**。本轮A仅写本文与权限专题，B写HTTP/契约，C写团队专题，root汇总规格/总映射；未冻结文件不互改，也不作完成评审。

| Writer | 后续唯一写入范围 | 消费者/边界 |
| --- | --- | --- |
| A `/root/v8_cli_close` | `identity/permission_models.py`、`permission_storage_models.py`、`permission_store.py`、`permission_service.py`；既有`identity/models.py`只新增AuthUser.permissions，`user_service.py`只注入reader及补权限读取 | 权限仍按原UserModule内聚；不把新权限SQL塞进旧IdentityStore，不改旧角色/用户存储语义 |
| B `/root/v8_publish_audit` | `identity/guards.py`的权限guard/元数据及IdentityServices容器；权限HTTP/schema、既有身份/文档/审核HTTP必要增量；`teams/router.py`、`teams/schemas.py`与HTTP运输适配 | B只调用应用服务、映射DTO/响应，不写SQL或把Controller前置检查下沉到A/C |
| C `/root/v8_package_close` | `modules/teams/models.py`、`storage_models.py`、`store.py`、`service.py`、`errors.py` | team独立业务模块；共享UserRow的只读投影边界由root明确允许，不能改身份私有写路径 |
| root | `app/factory.py`、`lifespan.py`、`identity.py`及团队装配、错误适配、Alembic新revision/`migrations/env.py` metadata、统一配置与构建入口 | 同一PostgresDatabase/IDs/Clock；显式迁移，不另开权限/团队连接池；合并/测试/采证调度由root协调 |

`identity`与`teams`前缀均在`src/knowledge_hub/modules/`下。架构图中的`organizations`和`access_control`是未实施未来目录，root决定本版以`teams`对应原TeamModule，权限留identity；不借目录选择搬迁旧代码或提前实现文档可见性。相关测试/collector写权在实际实施前按同领域由root分配，不用本表授权修改公共测试支持文件。

现有`identity/models.py:9–15`仅六字段AuthUser，`user_service.py:37–86`无权限reader；`guards.py:25–29`容器仅auth/tokens/users/roles。本文是这些窄变化的先行接口，不声称当前代码已存在新增字段。

## 2. A公开权限类型与应用接口（P）

公开类型放`identity/permission_models.py`，不含ORM、Pydantic或网络操作；复用`core.json_values.UNDEFINED`，不再造missing sentinel。下列object表示需保留原raw/缺失/null宽度，HTTP是否允许交给B的原DTO结果，PG是否允许交给原存储证据。

| 类型 | 字段/合同 |
| --- | --- |
| `CreatePermissionCommand`、`UpdatePermissionCommand` | `parent_id, permission_name, permission_code, permission_type, menu_url, api_url, method, icon, sort, status`均`object=UNDEFINED`。两命令分开；DTO必填约束不放dataclass构造器；create的nullish默认与update的truthy/undefined规则在service按源执行 |
| `AssignPermissionIdsCommand` | `permission_ids:object=UNDEFINED`；B传DTO解析后的原字段，不能转set、去重、排序或先强制list。服务仍在角色存在检查之后才访问/验证赋权字段 |
| `PermissionQuery` | `keyword, page, page_size`均`object=UNDEFINED`；没有status。B执行DTO默认/Number；direct输入仍保留原值，由service执行`??1/20`、trim及JS算术 |
| `PermissionRecord` | 原14列映为snake_case。PG读取正常形状：id/parent_id/name/code为str，type/sort/status为int，四文本为str或None，created_at/updated_at为datetime，deleted为bool。候选record中可被direct赋值且save返回保留的parent/name/code/type/文本/sort/status字段用object；精确save的缺失属性/返回原类型须R收敛，不强制重读“修正” |
| `NewPermissionValues` | id:str与create明确设置的十字段；时间/deleted留原DB生成默认。与PermissionRecord分开，不拿当前应用时钟填DB默认时间 |
| `NewRolePermissionValues` / `NewUserPermissionValues` | id:str、role_id或user_id:object、permission_id:object；created_at由原DB默认。新link每次逐条分配ID |
| `PermissionPage` | `items:list[PermissionRecord], total:int, page:object, page_size:object`；保留direct返回分页原值 |
| `PermissionTreeNode` | `permission:PermissionRecord, children:list[PermissionTreeNode]`；B将record字段展开并追加children，叶子为空数组；仅P结构，不改变原wire |
| `PermissionReader` Protocol | `async get_user_permission_codes(raw_user_id:object)->list[str]`；由PermissionService实现，只读有效权限业务边界，不给UserService暴露permission表 |

`PermissionService(*, store:PermissionStore, ids:IdGenerator)`；复用`ids.next_id()`，无新Clock、密码/JWT或环境变量依赖。以下均async：

| 方法 | 输入/返回 | 调用边界 |
| --- | --- | --- |
| `list_all()` | `list[PermissionRecord]` | enabled/nondeleted，sort+createdAt |
| `get_by_id(raw_id:object)` | `PermissionRecord` | 非软删，禁用也可读；404复用IdentityNotFound |
| `get_children(raw_parent_id:object)` | `list[PermissionRecord]` | 不先查父；enabled/nondeleted，仅sort排序 |
| `create(command:CreatePermissionCommand)` | `PermissionRecord` | 同code查重→ID→create字段→save返回 |
| `update(raw_id:object, command:UpdatePermissionCommand)` | `PermissionRecord` | get→可选code查重→字段/自父检查→save返回；无间接环修复 |
| `delete(raw_id:object)` | `None` | get→child count→role count→user count→softsave，后两count不能短路合并 |
| `page(query:PermissionQuery)` | `PermissionPage` | 原无JOIN查询；type/错误及count优化待R |
| `get_tree()` | `list[PermissionTreeNode]` | 仅严格字符串'0'根，无rootOnly，隐藏孤儿/不连根环 |
| `get_role_permission_ids(raw_role_id:object)` | `list[str]` | 确认任意status角色存在→全部link IDs，无权限筛选/排序 |
| `assign_role_permissions(raw_role_id:object, command:AssignPermissionIdsCommand)` | `object`（正常list[str]） | ensure role→validate→DELETE→逐save，返回原permission_ids |
| `get_user_direct_permission_ids(raw_user_id:object)` | `list[str]` | 仅读全部direct links；没有用户预查 |
| `assign_user_permissions(raw_user_id:object, command:AssignPermissionIdsCommand)` | `object`（正常list[str]） | validate→DELETE→逐save；没有用户预查 |
| `get_user_permission_codes(raw_user_id:object)` | `list[str]` | direct→viaRole→Set→enabled-role重读→隐式码，见第4节 |

create/update的码重复使用现有IdentityConflict；自父、有子项/已有关系使用IdentityBadRequest；缺权限/角色/部分禁用用IdentityNotFound，消息按权限专题。PG/TypeORM意外错误不强转409/404；由已有安全异常出口映射原HTTP。原13个服务方法及两个private helper的源码位置见权限专题，不把本表注解当原运行结论。

## 3. A存储端口、DDL与提交边界（P）

`PermissionStore`定义在permission_models；`PostgresPermissionStore(postgres:PostgresDatabase)`在permission_store实现。`permission_storage_models`定义PermissionRow/RolePermissionRow/UserPermissionRow并复用既有Base，以及`identity/storage_models.py`的RoleRow/UserRoleRow（和FK指向的UserRow）。只复用同一张表的映射，不复制表或另建连接池。

以下端口均async，每个动作对应原独立repository/query边界。名字是候选，正式原R后若需收敛先改本文并通知B/root，不让消费者猜变动：

| 端口 | 返回及来源 |
| --- | --- |
| `list_enabled_permissions()` | list[PermissionRecord]；list/tree共用同查询，原sort+createdAt，不缓存 |
| `find_permission_by_id(raw_id:object)` | PermissionRecord或None，deleted=false；find-options缺失/null谓词原R待证 |
| `find_permission_by_code(code:object)` | PermissionRecord或None，deleted=false；区分全表DB UNIQUE |
| `list_enabled_children(raw_parent_id:object)` | list[PermissionRecord]；deleted=false/status=1，仅sort |
| `save_new_permission(values:NewPermissionValues)` | PermissionRecord；保留原save内部读取/default/返回行为 |
| `save_permission(permission:PermissionRecord)` | PermissionRecord；不以GET重读替代原save，部分字段/并发更新与no-op边界须R |
| `count_existing_children(raw_parent_id:object)` | int；deleted=false，不筛status |
| `count_role_permission_links(raw_permission_id:object)` | int；全部角色关系 |
| `count_user_permission_links(raw_permission_id:object)` | int；全部用户关系，包括软删用户 |
| `query_permissions(query:PermissionQuery)` | tuple[list[PermissionRecord],int]；deleted=false，原keyword/skip/take，status不限 |
| `find_role_by_id(raw_role_id:object)` | 既有RoleRecord或None；不筛status，与role_permission FK同原kh_role |
| `find_enabled_permissions_by_ids(raw_ids:object)` | list[PermissionRecord]；IN原输入、status=1/deleted=false，服务比较found.length与原length，不预去重 |
| `get_role_permission_ids(raw_role_id:object)` | list[str]，关系读取不join筛permission，不排序 |
| `delete_role_permission_links(raw_role_id:object)` | None；独立DELETE提交 |
| `save_role_permission_link(values:NewRolePermissionValues)` | None；一条独立save提交 |
| `get_user_direct_permission_ids(raw_user_id:object)` | list[str]，无user存在检查/排序 |
| `delete_user_permission_links(raw_user_id:object)` | None；独立DELETE提交 |
| `save_user_permission_link(values:NewUserPermissionValues)` | None；一条独立save提交，实际user FK裁定 |
| `direct_permission_codes(raw_user_id:object)` | list[str]；user_permission JOIN有效permission；无ORDER BY |
| `role_permission_codes(raw_user_id:object)` | list[str]；user_role JOIN role_permission JOIN有效permission，DISTINCT；**不join role，不筛role.status** |
| `enabled_role_codes(raw_user_id:object)` | list[str]；另一次user_role JOIN role/status=1；不能用先前UserService结果替代 |

不在一整个PermissionService用例共享事务；旧关系DELETE后第N次save失败保留前N−1条新关系，不补偿、不upsert/bulk替代。新service的角色检查可以用独立store的RoleRow查询；不得重用调用方的已读角色或加入隐含并发锁。

ID入口按既有`integrations/postgres/identifiers.bigint_parameter`做文本CAST，非法/溢出/leading-zero由原PG及固定R裁定；不得先int/strip。TypeORM find-options对null/undefined与QueryBuilder绑定的差异逐方法采证，不靠一个统一“安全ID”函数抹平。

root owns候选0005迁移，父0004：permission先于两link表，连同team两表及种子显式升级；降级先关联表后主表。权限共22列、3PK、3额外UNIQUE、4FK，无parentFK、cascade、额外index/type/status CHECK。17权限/8角色关联/0direct种子保持原SQL仅ON CONFLICT(id)。新FK影响旧RoleService物理删除，不能为了旧测试通过添加自动解绑。

`migrations/env.py`由root加载新metadata；应用启动只装配/连接，不自动迁移、seed或stamp。保存、DDL及seed失败的差异必须原R和真实PG测试，不能把S映射标成迁移已通过。

## 4. UserService、AuthUser与权限读序（S→P）

A对`identity/models.py`只新增必填`AuthUser.permissions:list[str]`；UserRecord/UserVO/Register/Login等字段保持原边界。必填表示显式装配，不引入缺依赖时静默返回空权限的默认。B更新AuthUserResponse及相关序列化，输出permissions在roles之后；UserVO仍roleCodes，JWT payload仍sub/username/type，不写权限快照。

候选构造：`UserService(*, store:IdentityStore, passwords:PasswordCodec, ids:IdGenerator, clock:Clock, permissions:PermissionReader)`。原四keyword不改，新增reader显式必需。`to_auth_user(user:UserRecord, roles:list[str], permissions:list[str])->AuthUser`。正常PG路径如下：

1. `build_auth_user(raw_id)`先find nondeleted user，status严格1，await原`store.role_codes(raw_id)`，再await `permissions.get_user_permission_codes(raw_id)`，最后构造AuthUser。**两次角色查询和权限查询都用原raw_id，不换前次返回的canonical user.id**。
2. `validate_credentials(username,password)`先查user→status→emailVerified→bcrypt，再await `store.role_codes(user.id)`→权限reader(user.id)。AuthService随后touchLastLogin→access签名→refresh签名；权限失败在touch之前。
3. reader内部按direct→viaRole→有序Set→再次enabled-role读→ADMIN追加；成功认证共user+roles+三权限查询五次DB读。不并发、不JOIN成一个SQL、不缓存/复用旧role结果；两个角色读可见不同时刻。
4. Set保持direct实际返回顺序在前、viaRole实际返回顺序在后、首次出现保留位置；无ORDER BY不意味着字典排序。ADMIN_ROLES仅ROLE_ADMIN；18隐式码按常量顺序追加，不查这些码在permission表是否存在/启用/软删。

隐式常量由A在permission_service或permission_models内按职责存放，不新增未来的通用access_control模块。role.status只影响显式roles与ADMIN判定，不影响viaRole授权查询。读取异常正常向上传播，不能生成空permissions“保证登录”。旧token继续实时读当前权限；refresh和getMe额外读序按既有AuthService，不能删重复构建。

所有测试构造应显式提供受控reader及AuthUser.permissions；是否/如何更新各测试文件由root安排writer。不得给生产reader加空实现以免改测试，亦不得重写旧golden来掩盖v9新增权限字段；保持旧原证据，采集v9自己的结果。

## 5. B HTTP/guard接口与Controller编排（S→P，B已确认）

B在现`IdentityServices(auth,tokens,users,roles)`追加`permissions:PermissionService`，root注入同一PermissionService实例；AuthService持有同一UserService。共享容器不保存当前请求用户，guard仍实时调用auth.build_auth_user。

- 权限八操作调用第2节服务；DTO转换只发生HTTP层。ID是原path字符串，不能先规范化BIGINT；返回实体/save字段由schema逐项映射，不直接返回ORM。
- `GET /roles/:id/permissions`：await permissions.get_role_permission_ids(id)→`{roleId:id,permissionIds}`；PUT传AssignPermissionIdsCommand后返回同包装。roleId保持raw path，不换PG canonical ID。
- `GET /users/:id/permissions`：await users.find_by_id_or_throw(id)→await permissions.get_user_permission_codes(id)→await permissions.get_user_direct_permission_ids(id)→`{userId:id,permissionCodes,directPermissionIds}`。Controller显式user检查只有deleted过滤，不额外要求目标status=1。
- `PUT /users/:id/permissions`：await users.find_by_id_or_throw(id)→await permissions.assign_user_permissions(id,command)→`{userId:id,permissionIds}`。这层precheck不移入A service；direct服务对不存在/软删/禁用user的[]/非空/FK差异仍须保留。
- 赋权DTO与team裸数组不同，不能共用“转为字符串列表”的快捷处理；用户旧replace_roles方法没有改为权限接口。
- JWT→Roles→Permission guard和Public交互、旧文档/审核行为按B固定源映射/R，服务不得复制guard或新增ownership。尤其team tree Public与类ADMIN叠加是否403须原R，不能为了开放树而修改源规则。

B owns已有role/user/auth schema、guards、route注册及运输边界的必要修改；root仅装配，不并写。没有RequirePermission的旧路由不因本版权限服务存在而自动增加权限要求；但认证会多读权限，新FK也可影响旧role delete，不能笼统写“旧41操作完全不变”。

## 6. C团队接口与root装配（P，C/B已确认）

`modules/teams/models.py`聚合TeamStore、CreateTeamCommand、UpdateTeamCommand、TeamQuery、TeamRecord、TeamDetail、TeamPage、TeamTreeNode、TeamMemberView；command/query沿UNDEFINED保留missing/null。TeamDetail/TreeNode可组合TeamRecord，B映射展开原wire，save返回须保留原输入类型/字段存在性，不替换成GET重读。

`TeamService(*, store:TeamStore, ids:IdGenerator)`，以下均async：

| 方法 | 返回 |
| --- | --- |
| `create(command:CreateTeamCommand)` | TeamRecord |
| `update(raw_id:object, command:UpdateTeamCommand)` | TeamRecord |
| `delete(raw_id:object)` | None |
| `get_detail(raw_id:object)` | TeamDetail |
| `page(query:TeamQuery)` | TeamPage |
| `get_tree(root_only:bool=False)` | list[TeamRecord\|TeamTreeNode]；true返回原roots**无children键**，false递归带children |
| `add_members(raw_team_id:object, raw_user_ids:object)` | bool |
| `remove_members(raw_team_id:object, raw_user_ids:object)` | bool |
| `list_members(raw_team_id:object)` | list[TeamMemberView] |

C store复用同PG，只读UserRow投影时按原id IN输入+deleted=false，不加status/email/角色/权限条件，不借用AuthService的认证资格过滤。成员raw入口不预限定list[str]；重复输入、软删边界、逐项添加部分失败/删除残留由团队专题与原R收敛。

B的teams router取`request.app.state.team_service:TeamService`，root构造/设置，独立于IdentityServices；不是另一个连接或身份容器。root在`create_app`/`application_lifespan`追加候选`permission_store:PermissionStore|None=None`、`team_store:TeamStore|None=None`并顺序透传。真实PG模式构造PostgresPermissionStore/PostgresTeamStore共用既有PostgresDatabase；显式测试注入使用对应协议。

root `build_identity_services`增加permission_store参数并构造PermissionService→UserService(permissions=该service)→AuthService/IdentityServices。未给store且没有真实PG资源时，沿既有UnconfiguredIdentityStore模式明确未配置；不连接默认库、不返回空授权、不为自定义docstore偷偷创建新资源。team同理。旧identity_store仍负责原用户/角色，其None/default语义不借此次拆分扩展。

## 7. 冻结次序、待原R及源绑定

1. root汇总正式spec/映射/契约并完成独审、先行提交，再导出/原锁构建、采集证据；本文不是原collector/代码实施授权。
2. A负责权限原服务/存储及身份新增读序，B负责DTO/HTTP/guard，C负责team，root负责DDL/seed/集成。各项原证据冻结后才做有意义RED与最小实现，保存旧raw/失败，不只更新manifest hash。
3. 必须原R收敛：权限save的raw/返回字段、重复与等价ID、排序/DISTINCT、两次角色读交错、全替换第N条失败、无用户预查与HTTPprecheck差异、软删/新FK、分页getManyAndCount实际SQL/错误、树孤儿/环、移植升级/降级和种子自然键冲突。
4. 若R要求接口变更，唯一writer先改本文/所属专题，通知root及消费者；不直接修改他人未冻结文件。并行阶段不先把mock/源码读数写成原R、实现通过或整版验收。

原服务/DTO/entity/SQL及三份Controller完整blob/SHA256见[权限源指纹](permission-storage-mapping.md#7-固定源指纹)；team源由[团队映射](team-storage-mapping.md)独立绑定。以下是本文核对的accepted Python基线Git对象，不是将来的实现hash：

| Python baseline path @752fe61f583a9c6fabea8e863a879b7ad53d1dfe | Git blob | SHA256 |
| --- | --- | --- |
| src/knowledge_hub/modules/identity/models.py | fbbfaa319de7aee089dbbbcc4a8c3400fba4ecf8 | fbe5fda68835963f6ae470fa6516a079c2bc34ef9c527a26db383a55c1abf612 |
| src/knowledge_hub/modules/identity/user_service.py | 117ef8397fb9a929d77fed6d4ab949d5f604aa74 | e503659a6500767a8cbc155061f84b1c6b6cd4625d2590a61510edb3db60cf24 |
| src/knowledge_hub/modules/identity/store.py | 029dea1bd13530cd9f756b77296714e632b200b7 | 33ba3c4448a3f217a4a881b80548c769a3e4cdab6f33d5680ac0c189d49ce7a1 |
| src/knowledge_hub/modules/identity/storage_models.py | 37ecc06c3668bcec554c0e326526704786ee5b2d | a414242fa61903d270c2977acd47c90ff10a8ae92d52770e696fb8c5e752f896 |
| src/knowledge_hub/modules/identity/guards.py | 3af151039bc1f1528e22144cd3dcf56997fec507 | 429c80ae9c63dd8c927f7404b65e487305ed0a5694dc1328588ba2e2fc432cd7 |
| src/knowledge_hub/app/identity.py | 9812c0f2da4958c35589ae9f66524eb98c811612 | b1b2ce90e2f12d5d77f90c340f88eb29c3d903700b6da966fa61bc5dd6830d3f |
| src/knowledge_hub/app/factory.py | 00c34743572f731493f051c1fce7430cee3b7a50 | 13360103d770c62684e132a149f11ebb2f2b83677b9c95dad4cfd7c6f50d916c |
| src/knowledge_hub/app/lifespan.py | 71c9b9780d4b0d0e0054b448d672cd6b7c42bf65 | ab130e393401e3fe832ded519c73e79b7392d60701dbebeef40590d27eea2686 |
| migrations/env.py | 060b3282f22cedd5dad93f4d0bb806b0c1bbee1e | bce1626036f44af131f9f9e7d668ab57f7edcf72dbf3c5cf0cdc29d28e634a12 |
| migrations/versions/0004_identity_email_verification.py | 4c69552ee6558a255413fffc0dd9b7039177805f | 63328b4ed7fa0e507a60a79de3927ccb5b11c11ad6d179eca47e192a86a639e3 |
