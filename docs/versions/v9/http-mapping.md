# v9 HTTP、DTO 与权限守卫先行映射

2026-12-02，**mapping；原v9未导出/构建/运行，Python v9未实现。** v8已验收并合并；v9按root核验从accepted main `752fe61f583a9c6fabea8e863a879b7ad53d1dfe`创建，[Issue17](https://github.com/ZKshun/knowledge-hub-fastapi/issues/17)。固定Nest v9 `64dedb2f442aed9d54b15da9877f34f38a256081`，比较v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`。

**这是移植不是重写，不顺便优化；先映射再代码；不确定先查固定原项目。** 本文件与[契约](../../contracts/v9.md)只记录本版源边界。先映射独审/提交，之后才固定原锁隔离构建、原R→RED→最小实现。用户持续执行授权已存在，不为普通技术接线另设审批。

入口：[规格](spec.md)、[总映射](source-mapping.md)、[权限与身份存储](permission-storage-mapping.md)、[团队存储](team-storage-mapping.md)、[共享接口](interface-mapping.md)、[迁移](migration-mapping.md)、[兼容策略](../../refactor/compatibility.md)。本文件唯一writer/后续HTTP owner为B；文档分工不替代root整版集成。

S=固定Git源码/DDL/锁；D=同锁SDK及已验收v8事实的推导；R=真实固定原运行。本阶段只有S/D，没有v9 R。方法数量不是已通过用例数；TS注解、装饰器与源码return不是HTTP线协议证据。原主入口、JWT、AuthService、document controller和package/lock与v8原bytes相同，35份读取文件的指纹见末节。

## 1. 范围、数量与逐请求承接

S：旧41操作=auth9+documents16+users11+roles5；新权限CRUD/列表/树8、角色授权2、用户直授权2、团队9，共21；候选业务总62。既有公开Hello `/` 不新增，HEAD派生/OPTIONS/unknown route及Python工程OpenAPI不计入62。不增加`/api`或HTTP版本前缀。

旧41的路由metadata仅 `PUT /users/:id/roles` 增加RequirePermission(system:user)。这不等于旧请求无变化：AuthUser增加permissions，所有35旧非Public操作的JWT身份构建新增权限查询；login/refresh/me响应变化；新角色权限FK可能改变旧role remove的失败结果。对应需求→入口→副作用/失败→响应→原R计划见本文件各表及权限/团队专题。

### 新增21操作（S，状态/content-type/raw body均待R）

| 新操作 | 源门槛 / permission | 输入 | 源返回 | S位置 |
| --- | --- | --- | --- | --- |
| `GET /users/:id/permissions` | ADMIN；system:user | path id 或无 | {userId: raw id, permissionCodes, directPermissionIds} | `src/user/user.controller.ts:113` |
| `PUT /users/:id/permissions` | ADMIN；system:user | AssignPermissionIdsDto | {userId: raw id, permissionIds: dto原数组} | `src/user/user.controller.ts:125` |
| `GET /roles/:id/permissions` | ADMIN；system:role | path id 或无 | {roleId: raw id, permissionIds} | `src/user/role.controller.ts:78` |
| `PUT /roles/:id/permissions` | ADMIN；system:role | AssignPermissionIdsDto | {roleId: raw id, permissionIds: dto原数组} | `src/user/role.controller.ts:86` |
| `GET /permissions/list` | ADMIN；system:permission | path id 或无 | PermissionEntity[]（enabled、未删） | `src/user/permission.controller.ts:27` |
| `GET /permissions/tree` | ADMIN；system:permission | path id 或无 | 实体展开 + children 树 | `src/user/permission.controller.ts:33` |
| `GET /permissions/page` | ADMIN；system:permission | QueryPermissionDto | {items,total,page,pageSize} | `src/user/permission.controller.ts:39` |
| `GET /permissions/:id/children` | ADMIN；system:permission | path id 或无 | PermissionEntity[] | `src/user/permission.controller.ts:45` |
| `GET /permissions/:id` | ADMIN；system:permission | path id 或无 | PermissionEntity | `src/user/permission.controller.ts:51` |
| `POST /permissions` | ADMIN；system:permission:create | CreatePermissionDto | save 返回实体 | `src/user/permission.controller.ts:57` |
| `PUT /permissions/:id` | ADMIN；system:permission:edit | UpdatePermissionDto | save 返回实体 | `src/user/permission.controller.ts:63` |
| `DELETE /permissions/:id` | ADMIN；system:permission:delete | path id 或无 | {message: 删除成功} | `src/user/permission.controller.ts:69` |
| `POST /teams` | ADMIN；system:team | CreateTeamDto | save 返回TeamEntity | `src/team/team.controller.ts:27` |
| `PUT /teams/:id` | ADMIN；system:team | UpdateTeamDto | save 返回TeamEntity | `src/team/team.controller.ts:33` |
| `DELETE /teams/:id` | ADMIN；system:team | path id 或无 | {message: 删除成功} | `src/team/team.controller.ts:39` |
| `GET /teams/page` | ADMIN；system:team | QueryTeamDto | {items,total,page,pageSize} | `src/team/team.controller.ts:46` |
| `GET /teams/tree` | Public + class ADMIN；无RequirePermission（冲突） | @Query('rootOnly') rootOnly?: string; === 'true' | rootOnly时根实体数组；否则附children（HTTP是否可达待R） | `src/team/team.controller.ts:53` |
| `GET /teams/:id` | ADMIN；system:team | path id 或无 | 实体展开 + memberCount | `src/team/team.controller.ts:58` |
| `POST /teams/:id/members` | ADMIN；system:team | @Body() userIds: string[]，无DTO类 | JS true（wire/content-type待R） | `src/team/team.controller.ts:64` |
| `DELETE /teams/:id/members` | ADMIN；system:team | @Body() userIds: string[]，无DTO类 | JS true（wire/content-type待R） | `src/team/team.controller.ts:70` |
| `GET /teams/:id/members` | ADMIN；system:team | path id 或无 | {userId,memberRole,username,realName}[] | `src/team/team.controller.ts:76` |

权限/团队返回完整实体的边界不能套UserVO：PermissionRecord包含id/parentId/permissionName/permissionCode/permissionType/menuUrl/apiUrl/method/icon/sort/status/createdAt/updatedAt/deleted，TeamRecord包含id/teamName/teamCode/description/leaderId/parentId/sort/status/createdAt/updatedAt/deleted。首次save后的缺省/原值与重新查询可能不同，不能无条件再GET规范化。ID使用既有BIGINT映射；roleId/userId包裹响应取raw path，前导零保留。日期/undefined/null/字段存在性按R收口。

Nest默认POST201、其他方法200只作为D采证预期，本阶段不预写为全部成功状态。members的源return为JS true，不能先选择FastAPI JSON布尔；原content-type、raw bytes、HEAD Content-Length必须R。

### 旧41操作的v9变化（S）

| v8既有操作 | v9声明门槛 | 权限增量 / 响应影响 |
| --- | --- | --- |
| `POST /auth/register` | Public | 元数据不变 |
| `POST /auth/login` | Public | 元数据不变；userInfo新增permissions |
| `POST /auth/refresh` | Public | 元数据不变；userInfo新增permissions |
| `GET /auth/verify-email` | Public | 元数据不变 |
| `POST /auth/password/reset/send-code` | Public | 元数据不变 |
| `POST /auth/password/reset` | Public | 元数据不变 |
| `POST /auth/logout` | JWT | 元数据不变 |
| `GET /auth/me` | JWT | 元数据不变；返回新增permissions，guard与getMe分别构建身份 |
| `GET /auth/reviewer-ids` | JWT + ADMIN 或 REVIEWER | 元数据不变 |
| `POST /documents` | JWT | 元数据不变 |
| `POST /documents/upload/parse` | JWT | 元数据不变 |
| `GET /documents/reviews/tasks` | JWT + REVIEWER 或 ADMIN | 元数据不变 |
| `GET /documents/reviews/tasks/pending-count` | JWT + REVIEWER 或 ADMIN | 元数据不变 |
| `GET /documents` | JWT | 元数据不变 |
| `PUT /documents/:id/publish` | JWT | 元数据不变 |
| `PUT /documents/:id/archive` | JWT | 元数据不变 |
| `PUT /documents/:id/save-draft` | JWT | 元数据不变 |
| `POST /documents/:id/reviews/submit` | JWT | 元数据不变 |
| `GET /documents/:id/reviews/current` | JWT | 元数据不变 |
| `GET /documents/:id/reviews/history` | JWT | 元数据不变 |
| `POST /documents/reviews/tasks/:taskId/approve` | JWT + REVIEWER 或 ADMIN | 元数据不变 |
| `POST /documents/reviews/tasks/:taskId/reject` | JWT + REVIEWER 或 ADMIN | 元数据不变 |
| `GET /documents/:id` | JWT | 元数据不变 |
| `PATCH /documents/:id` | JWT | 元数据不变 |
| `DELETE /documents/:id` | JWT | 元数据不变 |
| `PUT /users/me` | JWT | 元数据不变 |
| `GET /users/me/stats` | JWT | 元数据不变 |
| `PUT /users/password/change` | JWT | 元数据不变 |
| `GET /users/page` | JWT + ADMIN | 元数据不变 |
| `GET /users/:id` | JWT + ADMIN | 元数据不变 |
| `POST /users` | JWT + ADMIN | 元数据不变 |
| `PUT /users/:id` | JWT + ADMIN | 元数据不变 |
| `DELETE /users/:id` | JWT + ADMIN | 元数据不变；仍只soft delete，新增user_permission关联保留 |
| `PUT /users/:id/password/reset` | JWT + ADMIN | 元数据不变 |
| `GET /users/:id/roles` | JWT + ADMIN | 元数据不变 |
| `PUT /users/:id/roles` | JWT + ADMIN | 新增 RequirePermission(system:user)；ADMIN通过角色后又被权限guard放行 |
| `GET /roles/list` | JWT + ADMIN | 元数据不变 |
| `GET /roles/:id` | JWT + ADMIN | 元数据不变 |
| `POST /roles` | JWT + ADMIN | 元数据不变 |
| `PUT /roles/:id` | JWT + ADMIN | 元数据不变 |
| `DELETE /roles/:id` | JWT + ADMIN | 元数据不变；新role_permission外键可能使旧remove被拒，PG错误wire待R |

元数据未变的受保护请求仍须真实v9身份查询。RoleService只count user_role后物理remove；新增kh_role_permission.role_id外键无ON DELETE CASCADE（源SQL122–128），没有用户但仍绑定权限时可能被PG拒绝，具体SQLSTATE/HTTP错误必须R。用户soft delete仍保留user_permission，后续删权限会计入这些关系；不能自动清理旧用户的授权。

## 2. Guard顺序与Public竞争

S：AuthModule按APP_GUARD注册 **JwtAuthGuard→RolesGuard→PermissionsGuard**。Roles/Permissions均 `getAllAndOverride(key,[handler,class])`：方法优先，非数组合并；空数组或缺metadata直接放行。多角色、多权限都用some/OR，不改成all/AND。

| 阶段 | 固定原判断/错误 | Python候选边界与待R |
| --- | --- | --- |
| JWT | Public直接true，不调用Passport、不填request.user；其他取Bearer→验签/type access→实时buildAuthUser | public仅跳JWT，不能把全部guard包进同一个public分支；无token/错误token/type及业务身份异常按原顺序 |
| Roles | 不读Public；required空即true；有要求且user/roles缺失或空403“权限不足”；任一role命中才通过 | classRoles须显式承接；ADMIN没有任意角色要求的全局豁免 |
| Permissions | 不读Public；required空即true；有要求但无user先403；user.roles含ADMIN直接true；否则Set(user.permissions ?? [])中任一码命中 | literal精确码，无通配/前缀/大小写归一；direct坏值/缺roles的实际异常需原guard R |
| DTO/handler | guards通过后才执行对应pipe/controller；global body parser可能更早失败 | 不能把FastAPI422/业务参数约束放到JWT/Roles之前；URI/解析竞争按真实HTTP |

**GET /teams/tree特殊事实（S，实际HTTP待R）**：类上Roles(ADMIN)，方法上Public，无方法Roles覆盖。JWT guard跳过且即使带有效Bearer也不运行strategy；RolesGuard继续取类ADMIN，在无request.user时403。因此“无需登录团队树”只是`curl-rbac.md:99`的文案，不能覆盖实际guard源码。需要无Bearer、有效ADMIN/USER、错误/refresh Bearer、GET/HEAD逐例R确认；当前没有获准修复该源缺陷。

当前Python v8 IdentityRoute把JWT和角色检查都放在`if not is_public`中；v9应据原R调整为独立阶段。正式映射明确此差异，不在本阶段改代码，也不默认把团队树变成公开成功。

新ADMIN_ROLES常量仅 `[RoleCode.ADMIN]`，用于PermissionService注入18个操作码，不是旧审核ADMIN或REVIEWER集合。PermissionsGuard另硬编码RoleCode.ADMIN；RolesGuard本身没有admin bypass。所有当前标RequirePermission的普通HTTP操作还要求ADMIN，因此仅有正确permission的USER先403；ADMIN通过角色后即跳过码比对。完整权限guard OR分支需要固定原guard级R，不能用这些HTTP成功例子冒称验证全部分支。

PermissionEntity.apiUrl/method仅为本版CRUD字段，guard不按数据库URL/method匹配请求。文档常量也不代表document controller新加RequirePermission；不构建动态API授权或提前加文档所有权/团队隔离。

JwtAuthGuard.handleRequest实际为`throw err ?? UnauthorizedException(...)`；新权限SQL异常会沿err传播，不应依据注释统一映成401。请求body/URI异常、无身份、角色拒绝、权限拒绝、DTO拒绝、PG异常的竞争次序及错误body都待R。

## 3. 精确新DTO（S）

原main仍whitelist=true/transform=true/forbidNonWhitelisted=true。下表只列**装饰器书写顺序**，不声称最终错误数组按此排序；错误property/decorator次序、类实例own undefined和primitive返回必须同锁原pipe R。所有新数据命令的缺失用UNDEFINED、null保留，不能用Pydantic Optional默认None抹平两者。

### CreatePermissionDto（S：`src/user/dto/permission.dto.ts:11`）

| 字段 | 源类型 / 可选标记 | 装饰器书写顺序 | 声明默认值 |
| --- | --- | --- | --- |
| `permissionName` | `string` | @IsString() | 无 |
| `permissionCode` | `string` | @IsString() | 无 |
| `permissionType` | `number` | @Type(() => Number) → @IsInt() | 无 |
| `parentId` | `string`，? | @IsOptional() → @IsString() | 无 |
| `menuUrl` | `string`，? | @IsOptional() → @IsString() | 无 |
| `apiUrl` | `string`，? | @IsOptional() → @IsString() | 无 |
| `method` | `string`，? | @IsOptional() → @IsString() | 无 |
| `icon` | `string`，? | @IsOptional() → @IsString() | 无 |
| `sort` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |
| `status` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |

### UpdatePermissionDto（S：`src/user/dto/permission.dto.ts:53`）

| 字段 | 源类型 / 可选标记 | 装饰器书写顺序 | 声明默认值 |
| --- | --- | --- | --- |
| `permissionName` | `string`，? | @IsOptional() → @IsString() | 无 |
| `permissionCode` | `string`，? | @IsOptional() → @IsString() | 无 |
| `permissionType` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |
| `parentId` | `string`，? | @IsOptional() → @IsString() | 无 |
| `menuUrl` | `string`，? | @IsOptional() → @IsString() | 无 |
| `apiUrl` | `string`，? | @IsOptional() → @IsString() | 无 |
| `method` | `string`，? | @IsOptional() → @IsString() | 无 |
| `icon` | `string`，? | @IsOptional() → @IsString() | 无 |
| `sort` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |
| `status` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |

### QueryPermissionDto（S：`src/user/dto/permission.dto.ts:98`）

| 字段 | 源类型 / 可选标记 | 装饰器书写顺序 | 声明默认值 |
| --- | --- | --- | --- |
| `keyword` | `string`，? | @IsOptional() → @IsString() | 无 |
| `page` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() → @Min(1) | 1 |
| `pageSize` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() → @Min(1) → @Max(100) | 20 |

### AssignPermissionIdsDto（S：`src/user/dto/permission.dto.ts:117`）

| 字段 | 源类型 / 可选标记 | 装饰器书写顺序 | 声明默认值 |
| --- | --- | --- | --- |
| `permissionIds` | `string[]` | @IsArray() → @IsString({ each: true }) | 无 |

### CreateTeamDto（S：`src/team/dto/team.dto.ts:4`）

| 字段 | 源类型 / 可选标记 | 装饰器书写顺序 | 声明默认值 |
| --- | --- | --- | --- |
| `teamName` | `string` | @IsString() | 无 |
| `teamCode` | `string`，? | @IsOptional() → @IsString() | 无 |
| `description` | `string`，? | @IsOptional() → @IsString() | 无 |
| `leaderId` | `string`，? | @IsOptional() → @IsString() | 无 |
| `parentId` | `string`，? | @IsOptional() → @IsString() | 无 |
| `sort` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |
| `status` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |

### UpdateTeamDto（S：`src/team/dto/team.dto.ts:35`）

| 字段 | 源类型 / 可选标记 | 装饰器书写顺序 | 声明默认值 |
| --- | --- | --- | --- |
| `teamName` | `string`，? | @IsOptional() → @IsString() | 无 |
| `teamCode` | `string`，? | @IsOptional() → @IsString() | 无 |
| `description` | `string`，? | @IsOptional() → @IsString() | 无 |
| `leaderId` | `string`，? | @IsOptional() → @IsString() | 无 |
| `parentId` | `string`，? | @IsOptional() → @IsString() | 无 |
| `sort` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |
| `status` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |

### QueryTeamDto（S：`src/team/dto/team.dto.ts:67`）

| 字段 | 源类型 / 可选标记 | 装饰器书写顺序 | 声明默认值 |
| --- | --- | --- | --- |
| `keyword` | `string`，? | @IsOptional() → @IsString() | 无 |
| `status` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() | 无 |
| `page` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() → @Min(1) | 1 |
| `pageSize` | `number`，? | @IsOptional() → @Type(() => Number) → @IsInt() → @Min(1) → @Max(100) | 20 |

permissionType虽有1菜单/2按钮/3接口enum，DTO只有Number+Int，没有IsIn/Min/Max；所有新status也是Number+Int，没有0/1枚举。String没有非空、maxlength、trim、decimal ID校验，列长/SMALLINT错误不得提前优化为DTO400。AssignPermissionIds允许空数组清空，区别于旧AssignRoles的ArrayNotEmpty；无ArrayUnique，重复输入不在DTO去重。

QueryPermission没有status，传该键须按原unknown-field行为采证；QueryTeam有status。page/pageSize初始默认1/20并有Min/Max，但显式null与undefined/root primitive/数组的转换不同，不能只用Python整型字段推断。Type(Number)对空串、bool、null、array/object及NaN/Infinity由SDK/HTTP两层分别R。

Team add/remove members直接 `@Body() userIds:string[]`，没有DTO类、IsArray或ParseArrayPipe。D：同锁emitDecoratorMetadata/ValidationPipe通常对Array跳过class DTO校验，但v9实际compiled metadata还未取得；必须实证再保留缺失/null/对象/数组/混合元素的入口形状。**DELETE /teams/:id/members有body**，不能以方法类别忽略它或新增强制必填数组规则。JSON primitive若先被body parser拒绝，与direct service接受raw object分层验证。

旧DTO声明不变：不能把新permission/team的Type(Number)套到旧Create/UpdateUser.status（无Type）、不能把旧UpdateRole.status的Optional-only收紧。旧原fixture不改，v9同输入重采决定调用方是否需窄适配。

## 4. 路由、URI、body、query与HEAD

S声明顺序：permissions GET list→tree→page→:id/children→:id；roles list→:id，新增:id/permissions在旧方法后；users旧me/me/stats/password/change/page先于对应:id，新增:id/permissions在:id/roles之后；teams POST根、PUT/DELETE:id、GET page→tree→:id、POST/DELETE/GET:id/members。多段:id/permissions与单段:id通常不互吞是D，不能替代真实匹配。

- 不新增GET /users/me；编码静态段不能事先decode后重选静态路由。重点采`/permissions/%74ree`、`/teams/%74ree`与真实tree handler的Public差别，大小写、单/多尾斜杠、坏百分号/UTF8、raw空白与前导零id、extra path、错误method。
- query/root/body/path各命名值沿既有UTF16和JS Number/String规则。`teams/tree?rootOnly`是named string query，controller只用`rootOnly === 'true'`，不是Boolean/trim/lowercase。缺省、空、false、True、空白、重复参数、括号嵌套/数组及同锁primitive String metadata都要R；direct getTree(bool)不证明Public/classRoles下HTTP可达。
- JSON与表单、Content-Type未知/无header、空body、null/数组/root primitive、unknown/constructor/__proto__/prototype、重复key/嵌套、gzip/deflate/br、字符集和既有100KB边界沿全局传输；新raw数组与DELETE body单独采证，不能批量改变旧接口解析。
- 全局JSON解析可能先于JWT；matching/URI错误、Roles拒绝与DTO错误、multipart interceptor先后分别R。上传50MiB、file字段、旧错误恢复保留，不为新JSON入口动parser/对象存储。
- 对每类GET实际HEAD必须检查状态/content-type/空响应体以及与同次对应GET的Content-Length；不得删除length断言来绕过JSON编码差异。JSON可沿已验收语义比较，非JSON/空body必须逐bytes比较。members JS true、pending-count数字text/html等要明确区分；不以response.json()强解所有结果。

## 5. Controller→服务→返回与失败链

| 入口 | 固定await/存储调用边界（S） | 返回/错误与证据要求 |
| --- | --- | --- |
| permissions list/tree/page/children/detail | 直接调用对应PermissionService；list/tree启用未删，page仅未删，children不先要求parent存在，detail不筛status | entity/tree/page完整wire；空列表、禁用、raw parent/id、排序/并发需R |
| permission create/update/delete | 服务按源duplicate/self-parent/child/role-bound/user-bound检查，PG保存或软删 | 409编码冲突；400父权限自己/有子/有关联；404缺失；未捕获PG原500边界；不新增循环/祖先校验 |
| role GET permissions | get_role_permission_ids中ensureRoleExists→link读取 | `{roleId: raw id, permissionIds}`；禁用role可存在，missing404 |
| role PUT permissions | assign_role_permissions中ensureRoleExists→validateIds→DELETE全部→逐个save | 原dto数组顺序返回；空数组清空；重复/禁用/部分失败、原无事务保留 |
| user GET permissions | **UserController先users.findByIdOrThrow**→get_user_permission_codes的三读→get_user_direct_permission_ids | `{userId,permissionCodes,directPermissionIds}`；两个集合不同，不把有效codes代替direct IDs |
| user PUT permissions | **controller先findByIdOrThrow**→assign_user_permissions(validate→DELETE→逐save) | service本身没有user存在检查，HTTP/direct边界不得合并；返回raw userId/原数组 |
| team create/update/detail/page/tree | 按对应TeamService；detail额外memberCount；rootOnly=true原根实体无children，false节点展开children | save原值不额外重读；entity/date/null/树根与排序依据原R |
| team delete | find→count未删children→team.deleted保存→member DELETE | 有子400，missing404；成员删除失败时team已软删，不新增补偿/事务 |
| team add members | find team→查未删users并核count与输入length→逐个查存在→缺失才save | duplicate ID计数差可404（待实库R）；重复已绑定用户会skip；返回JS true；不筛user.status |
| team remove/list members | remove先find team再In(raw)删除，list先find再join未删users | raw失败与空数组/不存在成员效果待R；list不因disabled user剔除，select四字段 |

明确源业务错误：permission“权限不存在”404、“权限编码已存在”409、“父权限不能是自己”400、“存在子权限，无法删除”400、“权限仍有关联角色或用户，无法删除”400、“部分权限不存在或已禁用”404；role目标“角色不存在”404；user目标“用户不存在”404；team“团队不存在”404、“父团队不能是自己”400、“存在子团队，无法删除”400、“部分用户不存在”404。原exception序列化/status/body及PG错误是否被上层捕获须R；不编造TeamConflict、统一403/400或新增约束消息。

## 6. AuthUser.permissions接线与旧响应

S：UserService依赖PermissionService；toAuthUser新增permissions，UserVO不加此字段。validateCredentials先username/status/emailVerified/bcrypt，再enabled roles、权限，成功后AuthService才touchLastLogin/发tokens。buildAuthUser先未删user/status，再enabled roles、权限，仍不加邮箱验证。

PermissionService聚合三读：direct enabled/nondeleted permission→via-role DISTINCT enabled/nondeleted permission（**不筛role.status**）→enabled role codes决定ADMIN注入。Set按direct后via-role及18常量追加次序组成；无SQL稳定排序的部分不能自造排序/统一snapshot。buildAuthUser的roles查询与聚合中的admin角色查询独立，竞态可能让roles/permissions不同步；不合并事务、缓存或原子化。ADMIN常量注入不以对应permission记录存在/启用为前提。

JWT payload未加permissions或roles；旧token下次请求实时取权限。POST login/refresh的userInfo与GET me增加第七字段permissions；GET me在JWT guard之后还会再buildAuthUser一次，不能省掉第二轮。所有35个旧非Public操作新增这些DB读取，权限查询故障的失败时点/HTTP状态与原部分副作用必须R，不以默认空权限reader吞掉新依赖。

## 7. 候选Python职责与共享接口（P，已与A/C/root协商）

| 唯一writer | 文件/职责 | 接口约定 |
| --- | --- | --- |
| B | identity/guards.py | IdentityServices追加显式`permissions: PermissionService`；JWT/roles/permissions阶段分开，class/handler有效metadata按源表达；不改AuthUser模型 |
| B | identity/router.py、schemas.py、user_router.py、user_schemas.py、role_router.py、role_schemas.py、validation.py、transport.py；候选permission_router.py、permission_schemas.py | 新权限及两类assignment HTTP、DTO/VO/route匹配；旧guard/原传输承接；不把业务SQL搬入router |
| B | modules/teams/router.py、schemas.py、transport.py | 9团队入口、raw body/query与source spread wire；`get_team_service(request)->TeamService`读取app.state.team_service |
| A | identity permission models/ports/store/service、AuthUser.permissions、UserService reader注入 | PermissionReader.get_user_permission_codes(raw_id:object)->list[str]；UserService必须显式permissions依赖，正常AuthUser含list[str] |
| C | modules/teams service/store/models/ports | TeamService原9方法/原查询保存顺序，不拥有HTTP路由和DTO |
| root | app factory/lifespan/error_handlers/wiring、实体注册/0005迁移/环境元数据 | create_app/lifespan显式permission_store/team_store注入；构造同PG的PermissionService/TeamService，填IdentityServices.permissions和独立app.state.team_service；无PG为unconfigured而非静默内存仓储；清理生命周期，错误到原HTTP映射 |

A候选`PermissionService(*,store:PermissionStore,ids:IdGenerator)`。Create/UpdatePermissionCommand十字段与PermissionQuery(keyword,page,page_size)、AssignPermissionIdsCommand(permission_ids)均用object=UNDEFINED保留宽原输入。create/update/page/两种assign接command；其他list_all/get_tree/get_by_id/get_children/get_role_permission_ids/get_user_direct_permission_ids/get_user_permission_codes按[共享接口](interface-mapping.md)。赋权返回object（正常list[str]），不在HTTP外强制转换。PermissionTreeNode组合permission record/children，B按源spread展开；PermissionPage的page/page_size仍object。

C候选`TeamService(*,store:TeamStore,ids:IdGenerator)`：async create(CreateTeamCommand)->TeamRecord；update(raw_id,UpdateTeamCommand)->TeamRecord；delete(raw_id)->None；get_detail(raw_id)->TeamDetail；page(TeamQuery)->TeamPage；get_tree(root_only:bool=False)->list[TeamRecord|TeamTreeNode]；add_members/remove_members(raw_team_id:object,raw_user_ids:object)->bool；list_members(raw_team_id)->list[TeamMemberView]。TeamDetail/TreeNode组合原record，B负责flatten；raw成员不得在router新增array校验。缺失/显式null均保留。错误类型TeamNotFound/TeamBadRequest由root映射；原SQL异常不另造业务Conflict。

共享接口名称/类型以冻结后的interface-mapping为整合入口。本阶段没有未决用户业务问题；compiled Array/String metadata、first-save wire、guard竞争属于必须原R确认的契约事实，不是可自行改设计的选项。若需触及root app/body_reader等公共文件，先按源R定位并明确writer，不越过本表并写。

## 8. 必需原R样本与证据链（未运行）

| 组 | 最小覆盖和输入 | 需要保存的实际证据 |
| --- | --- | --- |
| H9.01 | 62声明操作：无/坏/refresh/access token，USER/REVIEWER/ADMIN/空roles，仅正确permission无ADMIN，实时禁用/撤角色/撤权限 | 原request/response bytes、header/status、身份前后PG；不能仅fake guard |
| H9.02 | team tree GET/HEAD：无/有效ADMIN/USER/坏Bearer，原大小写/编码/路由差别 | Public/classRoles实际403或其他结果、未触发service证据；与curl文案差异单列 |
| H9.03 | 固定原guard直接调用：handler/class覆盖、空metadata、OR、missing user/roles/permissions、ADMIN绕过 | 原guard raw结果/errors，固定compiled/SDK绑定；与HTTP证明范围区分 |
| H9.04 | 7新DTO每field/root/missing/null/unknown/multiple-error/Number/UTF16/arrays/prototype；旧DTO同输入 | 原pipe结果、完整error数组顺序、输入与DTO metadata；不能Python造expected |
| H9.05 | raw成员body absent/null/object/[]/mixed/nested/duplicate/unknown，DELETE body；rootOnly named-string重复/括号/空白 | v9真实compiled metatype+direct pipe+实际HTTP三层，含JSON parser先拒与业务后来失败 |
| H9.06 | create/update/save/get/list/tree/page/delete、空更新、ID leading-zero/边界、permissionType/status宽值、长度、parent自身/孤儿 | 实体raw wire、PG列/行/关系before-after、错误阶段；tree/member true的content-type/HEAD |
| H9.07 | role/user assignment空/重复/禁用/不存在/超宽id、先删后逐写故障/并发；HTTP存在检查与direct不同 | request、原SQL顺序与残留、返回原数组及raw path；不新增事务/补偿 |
| H9.08 | login/refresh/me及35旧保护路径的实时权限、direct/via-role/disabled role/ADMIN注入/故障/竞态 | old/newAuthUser shape、JWT原claims、每次查询/身份快照；权限无法加载不可silent [] |
| H9.09 | 错method/HEAD/URI、100KB/压缩/字符集/JSON/form、坏body+无JWT+role拒绝+DTO竞争；旧上传50MiB/审核/管线 | 原wire与实际副作用/无副作用；沿v8/旧版本动态值限制，不扩大容忍 |
| H9.10 | 旧41全部同输入v9回放，尤其旧role DELETE新FK失败、user软删授权留存、v8两整链模式 | 新v9原档案独立目录、旧fixture hash不变、生产与比较器绑定；完整suite另行运行 |

正式采证前全仓Ruff format/check使用`--no-cache`、全范围strict mypy和Node语法，绑定实际v9 source/compiled/SDK文件及原锁、实际recipe集合始末hash；v9规模须导出后实测，不沿用v8的85/232数量假装v9构建。只用合成账号、独立PG/Mongo/Redis/vhost/bucket/index/图和回环SMTP/模型，不能复用真实.env/数据卷或外部付费模型。recipe变化后新目录真实重采，不改hash假装旧R有效；历史recipe必要时原bytes归档非可执行快照并明确引用。

## 9. 旧HTTP证据承接方案

1. 原v1–v8 golden、v8 sdk与sdk-ci及历史recipe快照全部保持bytes。先列每个受影响测试所用旧输入、预期变动来源、实际调用边界，再固定v9同输入重采；不把旧fixture的AuthUser手工加permissions当原证据。
2. 旧41的guard/HTTP/request顺序保留。v9 AuthUser响应变化使用新v9原结果；其余状态/body/字段/数据库期望仍逐项比对。不能全局pop permissions/删除新权限表状态或自动bypass guard。单测需要新reader时显式注入并验证是否应调用，不给生产或autouse配silent empty reader。
3. old role DELETE受FK变化、disabled-role权限、Public tree等新增行为由v9事实替换测试调用目标的对应预期，旧golden不重写；测试适配先映射→原R→真实RED→最窄改动，记录原先失败和GREEN。
4. HTTP快照包含请求涉及的权限三表、团队两表与旧身份/文档关系；保留部分写入/删除后失败，勿将目标权限集合全部排序或整块忽略。动态ID、BSON、日期、JWT/bcrypt仍先验证格式/绑定关系才归一；rootOnly、raw id、permission顺序和bool wire不是可抹除动态值。
5. 旧完整文档/上传/审核/三管线请求继续走真实JWT身份。B负责HTTP/helper窄适配并与A/C/root协调唯一writer，不能改旧helper掩盖新权限查询的缺失。限定结果不得相加为整版验收，最后仍需完整真实服务suite/覆盖/CLI/精确head Linux CI。

## 10. 固定源指纹（S）

以下来自只读固定Git blob，不依赖参考工作区当前分支/源导出目录；同名source在其他版本不可混用。实际v9构建/SDK指纹须后续新增，不以此表冒称R。

| 固定原路径 | bytes | SHA-256 |
| --- | ---: | --- |
| `curl-rbac.md` | 2920 | `9cf47188a25729f6dbe8ae8986e36f049872c26c81aba532dfeaeb7f36a3fd5e` |
| `package.json` | 3347 | `3900f333082ad7a29eb758004292f707b9bb00fc149e5b6db869bbc429be1a94` |
| `pnpm-lock.yaml` | 378169 | `762ca992b973aba90621a2105530d00567740f7e63335ca90a5e1f995d34b180` |
| `src/app.controller.ts` | 347 | `7ed987a3a95e577e15d95dea7090c9823ddc61cef1be561682fef0c353a25fa5` |
| `src/app.module.ts` | 3406 | `9328636c7d89071a8699320aa22bb069d894f66a61c5e2fe2adbf8c41b180be3` |
| `src/auth/auth-user.interface.ts` | 248 | `87dbf547695978479f2ab77cef1bb7e6f2cda6ca6d630d7580438fa651fd36af` |
| `src/auth/auth.controller.ts` | 1849 | `718aa159f314aaa75ebd56b7b791b3debbe4fc96316340405a652a47efa3e8da` |
| `src/auth/auth.module.ts` | 1605 | `391f9b25ff97cd8fdde16d4b9f0b611471327e1f02184efec0fe56242080caf0` |
| `src/auth/auth.service.ts` | 6685 | `82287ba94cd3a6194aa864d5acd537684ad31fd2ed5b72c6d011f98626b0d3e6` |
| `src/auth/decorators/current-user.decorator.ts` | 405 | `e6c0ae7fc9414c741f1e60160cf3e9379ae42688b92846a0d8a0fa04b0078da1` |
| `src/auth/decorators/public.decorator.ts` | 217 | `f1c75ba9008602a683569c51427ae529845abc273fea083f4e99159b553bb0c6` |
| `src/auth/decorators/require-permission.decorator.ts` | 307 | `b28bdca4ed9b5a42d0d6d9a196e448e3cee714ee0d6a02ec7ff984ed6205dcd2` |
| `src/auth/decorators/roles.decorator.ts` | 299 | `d5e9336d51ef7ec7c0be0f2b641101774f81952b4461776c717dd51dc6a8325d` |
| `src/auth/jwt-auth.guard.ts` | 1417 | `f1f842d7d6b066446b468fefbfe9c077a39fc9fb9855da03d60fbcfc5ee39648` |
| `src/auth/jwt.strategy.ts` | 938 | `cb71bb2939d8c6c0b018e843987916902a3f1af68cdb062834f0980acc5a00b4` |
| `src/auth/permissions.guard.ts` | 1363 | `02808a85a8ff2f57aed9903f6ea732c64d2d425ec182265d6d91370f2baea416` |
| `src/auth/roles.guard.ts` | 1572 | `1d080cdb25ecbd4a81a6b31cf537472398ea4f0125ff7733f96b3659c99ff7e8` |
| `src/common/constants/permissions.ts` | 695 | `68e722f70023135a927fced1eef70e4f887af226360ea22a296b15aed80a7943` |
| `src/common/constants/roles.ts` | 242 | `d50f4420c5e135ebac14009a5253fdc5daf6898c285a5807abbe41f0530344d5` |
| `src/document/document.controller.ts` | 5090 | `eff9f09f3876e83c695852c35f6e23a8a8e4aa66cad2f0cbf7a1294a794f0093` |
| `src/main.ts` | 417 | `9b9f44fb29fc58ba0d06999d10b60705c1d807ec307100cf1aea369ad933a468` |
| `src/team/dto/team.dto.ts` | 1287 | `3ae2a239df7d6d71702e51f8b384b1aeda967d7478c6affdbe47c91ead3e2b02` |
| `src/team/entities/team.entity.ts` | 1195 | `d78579ce98e77e39f366e225ef76769a2478b8c524e5a933e87ff0f405364bf6` |
| `src/team/team.controller.ts` | 2046 | `7b71bfcbe9e5328f88aaf038d60f29f350f2d4eba1e6b08627ae9732d31717e3` |
| `src/team/team.module.ts` | 586 | `fe13c55239b6563705d5209a5d4c95d8a9d6e985bd0258538728ffe52805a7a0` |
| `src/team/team.service.ts` | 5478 | `ad149455b1a161386610febc6736f0e5669c1aa039dabce65af0108ef3a99d37` |
| `src/user/dto/permission.dto.ts` | 1695 | `ec0818df640cf8df6d9af68923224a81b06d7c85fdda9cece178592ad0f9bb24` |
| `src/user/entities/permission.entity.ts` | 1484 | `3ede9c44708290c6c4b539619eedf2e748d286d962c81f8edecef99451309af5` |
| `src/user/permission.controller.ts` | 1935 | `bdcdf919d57a9db3d021ad7cb376614a207ab1ae16280962d928b4bf2768c6bc` |
| `src/user/permission.service.ts` | 8978 | `f745e4379dee9d1038d24d4f13f2926fda0c32dc57a170d57931aa535cc48a3b` |
| `src/user/role.controller.ts` | 2541 | `1956f2ca254c757a0b20eca48c2f4fe0ee7a4ebb3193f9b82f6a880416415f84` |
| `src/user/user.controller.ts` | 4099 | `8124b2785cc297de7a2622dea6ffa0b0ace9f0648bd2959261f18b3da27dc661` |
| `src/user/user.module.ts` | 1307 | `4cb0ae8a78eb6d7ef30e9a04027eb8ffcedb0748ea2ba5ac049f4920f7952615` |
| `src/user/user.service.ts` | 12770 | `a9af91acc04f68e171612d8242455806473f2664e5c37167caf3ce336e36fba1` |
| `tsconfig.json` | 677 | `8e755a976490a8c311848a89701feb4472c4b72920f43dd5fa911578d07a6caf` |

当前未运行：v9原导出/原锁安装/构建、HTTP/DTO/guard/存储原R、Python RED/GREEN、CLI、完整门禁。此阶段交付只含先行映射和契约；先独审并提交后继续。
