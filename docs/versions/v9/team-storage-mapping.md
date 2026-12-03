# v9 团队服务与存储映射

2026-12-02，状态 **先行映射已独审并提交94c793a；团队原服务/PG R001已采312例，Python未实现**。Python v9 从已验收 main `752fe61f583a9c6fabea8e863a879b7ad53d1dfe` 派生，[Issue17](https://github.com/ZKshun/knowledge-hub-fastapi/issues/17)。固定 Nest v9 `64dedb2f442aed9d54b15da9877f34f38a256081`，比较 v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`。

**这是移植不是重写，不顺便优化；先映射再代码；不确定先查固定源。** 本文覆盖团队模型、九个服务方法、PG读写和失败顺序；[HTTP/DTO](http-mapping.md)、[契约](../../contracts/v9.md)、[公共接口](interface-mapping.md)、[权限](permission-storage-mapping.md)和[显式迁移](migration-mapping.md)由各负责人维护。全部正式映射独审并提交后，才固定原锁导出/安装/构建、绑定SDK/recipe采R和写Python；先行S映射不能代替原运行结果，已采R以第9节绑定的原始产物为准。

证据标记：**S**为固定源代码/DDL事实及明确标出的推导；**D**为已验收Python架构或固定依赖的待核适配边界；**R**为原真实运行证据。第1–8节保留先行映射及采证要求，第9节记录已执行的原服务/PG R001收敛；HTTP原R由其负责人另行核验，Python验证仍待完成。源实体、SQL、service和controller需一起核对，实体装饰器没有声明全部数据库约束。

## 1. 固定来源与职责

| 固定源文件 | 作用与行号 | SHA-256 |
| --- | --- | --- |
| `src/team/team.service.ts` | 29–177，九方法及未删除团队查找 | `ad149455b1a161386610febc6736f0e5669c1aa039dabce65af0108ef3a99d37` |
| `src/team/entities/team.entity.ts` | 1–54，团队字段及BIGINT转换 | `d78579ce98e77e39f366e225ef76769a2478b8c524e5a933e87ff0f405364bf6` |
| `src/team/entities/team-member.entity.ts` | 1–20，成员字段 | `d50183193e220e78e490d2d1643ee798de3d3ae501b682078855f0e05dcdd146` |
| `src/team/team.module.ts` | 9–16，同一TypeORM连接的Team/Member/User仓储 | `fe13c55239b6563705d5209a5d4c95d8a9d6e985bd0258538728ffe52805a7a0` |
| `src/team/dto/team.dto.ts` | 4–89，创建/更新/分页DTO | `3ae2a239df7d6d71702e51f8b384b1aeda967d7478c6affdbe47c91ead3e2b02` |
| `src/team/team.controller.ts` | 22–79，路由、原始成员body、rootOnly转换 | `7b71bfcbe9e5328f88aaf038d60f29f350f2d4eba1e6b08627ae9732d31717e3` |
| `init-scripts/postgresql/init.sql` | 180–214，团队两表、约束、索引和seed | `4bf37fd79b3efaabf11978436862f312f47332b1bed2aac4f4149b89048b8abe` |

辅助源为同一commit的 `src/common/transformers/bigint.transformer.ts`、`src/common/snowflake-id.ts`、`src/user/entities/user.entity.ts`、`src/app.module.ts`、`src/auth/{auth.module,jwt-auth.guard,roles.guard,permissions.guard}.ts` 和 `src/main.ts`。bigint transformer写入原值、读取非null值转String；全局ValidationPipe启用whitelist/transform/forbidNonWhitelisted。

| Python位置 / 唯一写权 | 本版职责与边界 |
| --- | --- |
| `modules/teams/models.py`，团队负责人 | `TeamRecord`、创建/更新命令、分页查询、详情/分页/树/成员投影及`TeamStore`协议；不依赖Pydantic、ORM、Request或隐式I/O |
| `modules/teams/storage_models.py`，团队负责人 | `TeamRow`/`TeamMemberRow`及记录转换，共用现有`Base`；实际DDL由root的0005创建，不调用create_all |
| `modules/teams/store.py`，团队负责人 | `PostgresTeamStore(PostgresDatabase)`，团队/成员SQL及按源条件读取公开`UserRow`存储投影；不导入身份私有仓储或调用Auth服务 |
| `modules/teams/service.py`，团队负责人 | `TeamService(*, store: TeamStore, ids: IdGenerator)`；按原await/ID分配顺序编排，无FastAPI/SQLAlchemy依赖 |
| `modules/teams/errors.py`，团队负责人 | `TeamNotFound`和`TeamBadRequest`，保存原中文消息；不新增TeamConflict或捕获全部PG错误改成400 |
| `modules/teams/{router,schemas,transport}.py`，HTTP负责人 | 九入口、原DTO/primitive转换、raw成员body、记录→原JSON映射；不承担SQL和事务 |
| `app`与0005，root | 独立`request.app.state.team_service`，create_app/lifespan显式接收team_store注入，复用同一PG和ID生成器，安装路由/错误映射；没有可用PG或显式store时明确unconfigured，不能空仓储静默成功；0005与metadata接线/未版本化表拒绝策略统一维护 |

本版采用明确范围名`modules/teams`，不提前实现架构路线中的其他组织能力。跨模块只读`UserRow`为公开存储投影边界：与原UserEntity共用表，仅按团队用例指定条件查询；不复制用户表、不写身份行、不增加status/verified资格条件。团队只访问PG，既有Mongo/Redis/MQ/ES/Neo4j/SMTP/文档journal不参与团队新动作。资源所有权遵循[架构](../../refactor/architecture.md)和[代码规范](../../refactor/code-standards.md)。

## 2. 公共调用与返回边界

以下均为async方法；字段内部snake_case，输出由HTTP负责人映射camelCase。`object`表示尚未收窄的原边界值，不是允许随意传播`Any`；内部通过显式分支处理现有JSON值/UNDEFINED。

| TeamService签名 | 成功结果及调用方责任 |
| --- | --- |
| `create(command: CreateTeamCommand) -> TeamRecord` | 原repo.save结果的字段和值；不能额外GET后代替保存返回 |
| `update(raw_id: object, command: UpdateTeamCommand) -> TeamRecord` | 先读再应用非UNDEFINED字段，保留原save返回语义 |
| `delete(raw_id: object) -> None` | controller在全部await成功后组`{message:'删除成功'}` |
| `get_detail(raw_id: object) -> TeamDetail` | TeamRecord加member_count；HTTP按原spread展开为同级字段 |
| `page(query: TeamQuery) -> TeamPage` | items、total、page、page_size；HTTP输出`pageSize` |
| `get_tree(root_only: bool = False) -> list[TeamRecord \| TeamTreeNode]` | true直接根TeamRecord，**无children**；false为带children的树节点，HTTP按原spread展开 |
| `add_members(raw_team_id: object, raw_user_ids: object) -> bool` | 成功为原JS true，保留输入数组顺序/重复与原始body形状 |
| `remove_members(raw_team_id: object, raw_user_ids: object) -> bool` | 成功为true，不预查用户存在性 |
| `list_members(raw_team_id: object) -> list[TeamMemberView]` | raw投影user_id/member_role/username/real_name，HTTP只转换原字段名，不加包装或排序 |

`CreateTeamCommand`/`UpdateTeamCommand`只表达team_name/team_code/description/leader_id/parent_id/sort/status及缺失；沿用现有UNDEFINED，不把缺失变成None。`TeamQuery`表达keyword/status/page/page_size。`TeamDetail`、`TeamTreeNode`可组合团队记录，不能把组合字段名`team`暴露到原响应；`TeamMemberRecord`表达link存储记录，`TeamMemberView`只表达原四字段投影。

TeamRecord需区分“数据库读取实体”与“save生成/覆盖后的返回值”：数据库BIGINT读为十进制字符串、时间按已接受Node日期精度适配；save不能无条件覆盖用户赋入的原值、补上源未返回的属性或删去deleted/时间字段。类型与字段存在性以原R确定；沿用现有TypeORM适配思路，不为团队提炼通用BaseRepository。创建所需时间由PG/default和原save决定，不能用注入Clock凭空替代数据库时间；TeamService只需store和ids。

## 3. 九方法：发起→存储/副作用→失败恢复→结果

所有“查团队”均指 `teamRepo.findOne({where:{id:原参数,deleted:false}})`，缺失抛404 `团队不存在`；**不筛status**。find条件对null/UNDEFINED及特殊BIGINT输入的SDK行为单独采R，不能把HTTP常规字符串前提外推到service原值探针。

| 用例 / 固定service行 | 必须保留的顺序与存储操作 | 失败、状态残留和结束结果 |
| --- | --- | --- |
| 创建，29–41 | 分配一次Snowflake→构造字段及`??`默认→一次repo.save | 不查teamCode重复、父/leader存在，不写成员；单次save失败向上抛，已分配ID不回收；返回save实体 |
| 更新，43–58 | await查团队→依次赋teamName/teamCode/description/leaderId→若parentId非undefined先与**原id严格比较**→赋parentId→sort/status→await save | 自父相等400 `父团队不能是自己`，在save前不落库；其他无父存在/环/leader资格检查；缺失字段保持，显式null继续到save；返回原save结果 |
| 删除，60–71 | await查团队→await count(parentId=原id,deleted=false)→大于0拒绝→置deleted=true→await team.save→await member.delete(teamId=原id) | 子项禁用仍计数，软删不计；400 `存在子团队，无法删除`；成员删除失败时团队已软删，已有成员保留，不回滚/重试/补偿；全部成功才返回None给controller |
| 详情，73–77 | await查团队→await member.count(teamId=原id) | count不join用户、不筛成员角色；返回团队spread加memberCount；与listMembers过滤后的长度可以不同 |
| 分页，79–100 | page/pageSize用`??1/20`→deleted=false→关键词可选ILIKE→status非undefined才加等号→sort ASC、created_at DESC→skip/take→getManyAndCount | 不按成员/leader/status默认限制；返回`{items,total,page,pageSize}`；SDK计数省略/查询次数及分页边界待R，不能预定总是两条独立SQL或套用旧用户JOIN分页缺陷 |
| 树，102–123 | 一次find(deleted=false,status=1,sort ASC/createdAt ASC)→内存找根→按严格parentId相等递归 | rootOnly=true直接根实体数组，false才扩children；不加自动提根、环修复、ID兜底排序；这是service语义，HTTP tree可达性另见下文 |
| 加成员，125–146 | await查团队→await用户IN原输入且deleted=false→比较返回行数与**原输入length**→按原输入顺序逐项await查link→已存在continue，否则分配ID/create(memberRole='member')/await save | 用户集合长度不等404 `部分用户不存在`，在任何成员写入前；每个save独立完成，后项失败保留前项；不先去重、不upsert/bulk、不全循环事务；成功true |
| 移除成员，148–152 | await查团队→一次member.delete(teamId=原id,userId=In原输入) | 不读取用户、不要求所有link存在、不保护leader；删除失败直接向上抛；成功true，空/异常输入的SDK SQL和异常待R |
| 成员列表，154–168 | await查团队→member INNER JOIN UserEntity ON用户id→m.team_id=原id→u.deleted=false→select四别名/getRawMany | 不筛用户status/verified，无ORDER BY；返回原投影数组，不补成员总数、密码/邮箱或用户完整对象；raw BIGINT与null字段类型待R |

源没有跨以上多个await的事务。单个repo.save可能使用其SDK自身事务与重读，不应误写成“底层完全无事务”；需要保留的是**多次repo操作没有共同原子边界**。Python store每个独立repo操作使用独立session/提交边界，不持有同一请求事务包住整个service。错误由原阶段传播，不能回滚已经完成的前序调用。

## 4. TeamStore端口与SQL对应

名称在公共接口中统一；下列粒度是必须保持的调用边界，不得以一个“便利方法”合并源多次await。存储记录不把SQLAlchemy Row/Session带入service。

| 端口职责（候选名） | 源SQL/SDK约束 |
| --- | --- |
| `find_team_by_id(raw_id)` | id条件+deleted=false；与source findOne同null/UNDEFINED和BIGINT行为，返回TeamRecord或None |
| `save_team(record)` | 创建/更新的单次TypeORM save语义；保留省略字段、DB默认/自动时间、无变更save与返回原值；不得变成全列无条件UPDATE+重新GET |
| `count_undeleted_children(raw_parent_id)` | 只parent_id与deleted=false；不筛status、不递归子孙 |
| `delete_team_members(raw_team_id)` | 删除该team全部link；与团队软删save分开 |
| `count_team_members(raw_team_id)` | 对成员表直接COUNT，不join/过滤用户 |
| `query_teams(query)` | source builder条件/顺序/skip/take/getManyAndCount；保留ILIKE通配符、null与原参数转换；返回items和total供service组page |
| `list_enabled_teams()` | deleted=false AND status=1，sort ASC、created_at ASC，不加id排序 |
| `list_undeleted_user_ids(raw_user_ids)` | 对公开UserRow仅id IN原值、deleted=false；返回查询实际行集合用于长度判断，不能直接拿输入长度或调用身份资格检查 |
| `find_member(raw_team_id, raw_user_id)` | 查该pair是否存在，先查后写窗口保留；不因memberRole为leader另做处理 |
| `save_member(record)` | 单次原repo.save；ID只在确认pair未存在后分配，保存memberRole='member'；PK不存在时INSERT，已存在时可UPDATE该PK行（R001重复901）；不ON CONFLICT DO NOTHING |
| `remove_members(raw_team_id, raw_user_ids)` | 源delete+In组合，不预查用户；空/重复/异常参数按固定SDK R落实 |
| `list_member_views(raw_team_id)` | 与公开UserRow INNER JOIN，只排除user.deleted，原四字段和未指定排序 |

外部ID沿[架构的BIGINT边界](../../refactor/architecture.md)：使用参数化SQL及现有PG标识符适配，原字符串由PostgreSQL解析合法语法/范围，不先Python int/strip/标准化。源findOne与QueryBuilder/delete/In的参数行为不能一概归并：例如findOne忽略null条件与显式`= NULL`并非同一查询。具体SDK驱动值准备、IN空输入和raw异常body必须独立R；不能先用Python容器转换改变异常阶段。

关键词只有搜索时执行原JS trim，保存teamName/teamCode不trim。查询 `%${keyword.trim()}%` 原样保留 `%`/`_` 通配，不能escape成字面匹配；AND条件与原参数绑定顺序保留。page和tree对created_at排序方向相反，不能统一。并列值无id兜底；成员列表未ORDER BY，比较器不能擅自排序后冒称原wire相同。

## 5. DTO、service原值和PG约束三层

DTO与传输的唯一实现者为HTTP负责人，本节限定传入service的值及不能提前添加的业务约束；具体错误数组、query重复键、表单和Number转换由HTTP原R确认。

| 边界 | S事实 / 必须保留 | D/R待证 |
| --- | --- | --- |
| CreateTeam | teamName只IsString，无NotEmpty/MaxLength；teamCode/description/leaderId/parentId为Optional+String；sort/status为Optional+Type(Number)+IsInt，无0/1或范围限制 | missing/null、空串、超长UTF-16/PG字符、数字/布尔/数组转换；DTO通过不代表PG类型/长度通过 |
| create `??` | code/description/leader缺失或null→null；parent缺失或null→字符串`'0'`；sort→0、status→1；teamName无service默认，字符串原样保存 | false/0/空串等非null值不能被Python`or`替换默认；绕过DTO的原值探针与HTTP分开 |
| UpdateTeam | 全字段Optional；service只用`!== undefined`，因此缺失不赋值，显式null赋值；name/code/description/leader在自父检查之前先修改内存 | nullable字段清空与NOT NULL字段失败；save无变更是否触发UPDATE/updatedAt、输入原值/DB转换后返回差异 |
| 自父检查 | 只在update显式提供parent时做`dto.parentId === 原path id`；create没有该检查 | `'01'`与`'1'`可能在PG指同一行但原字符串不等，不能先规范ID修复；无父存在/间接环检查 |
| QueryTeam | keyword Optional+String；status Optional+Number+Int；page初始1且Min1，pageSize初始20且Min1/Max100；service再`??`默认 | status=null仍与undefined不同；原builder加入status等号条件；DTO初始化/null/超限/非有限数的实际阶段须R |
| 成员body | controller只是TypeScript `string[]`，无IsArray/逐项String成员DTO；参数原形交service | 根null/object/primitive、空数组、重复/混合等值ID；先用户IN查询，再访问原length/循环；不得加新422或默认空数组 |
| rootOnly | controller对其primitive转换后的值仅做严格`=== 'true'`，然后传bool | B负责primitive String及重复query/大小写/数组形状；服务不读取Request或重新解析query |

应用错误只有源显式的404 `团队不存在`、404 `部分用户不存在`、400 `父团队不能是自己`、400 `存在子团队，无法删除`。SQL长度/NOT NULL/FK/unique/整数范围错误及未预料JS错误由现有总异常边界与原R决定；不主动包装成“团队编码重复”“用户无资格”等新业务错误。

## 6. 树、成员与部分失败边界

**树（S）**：一次取全部启用未删实体；根为`!t.parentId || t.parentId === '0'`，子项比较`===`。PG有效非空BIGINT读回通常是字符串`'0'`，但服务原值探针不把falsy判断改成单一整数比较。rootOnly=true返回rootNodes本身，不附children；false展开每个根，叶子children=[]。父禁用、软删、不存在时其子项不会自动变根；无根的自环/多节点环组件不自动展示。保持原过滤/遍历顺序，不新增visited修复或树缓存。

**tree HTTP可达性仅S推导，必须先R**：controller类有ADMIN，tree方法有Public；JWT guard遇Public直接通过而不装填user，RolesGuard不识别Public仍要求类ADMIN。因此匿名及带有效ADMIN Bearer的tree都**可能403**；不能把“Public”直接写成HTTP公开成功，也不能修原守卫组合。服务树R与真实HTTP拒绝R是两条独立证据，HTTP负责人承接守卫细节。

**成员集合（S）**：先查未删除用户集合再与原输入length比，重复ID通常使查询行数少于数组长度而在写前404；不同原字符串但PG等值的ID也需R。已存在成员只有全量用户检查通过后才跳过；软删用户即使已有link仍可能造成404，禁用或未验证用户不因这些状态被拒绝。ID分配仅发生在每个不存在link的分支，不能批量预分配或去重输入。

**独立关系（S）**：team.leaderId与member.memberRole无自动同步。改leader不建立成员/改角色，移除leader成员不清team.leaderId；团队create不写leader成员。detail成员计数含软删用户link，list通过JOIN隐藏这些用户；raw成员列表不筛status/verified。已有document.team_id没有新增FK、级联或可见性过滤。

| 原窗口 | 必须保留的失败/并发状态 | 后续证据 |
| --- | --- | --- |
| delete的child count→soft save | count后可能新增子团队，没有锁或复合事务消除此窗口 | 真实PG屏障/交错；按原状态而非“理想一致性”断言 |
| delete的soft save→member delete | 先软删后成员删除失败，团队deleted=true且link残留；再次经findById将404，不能暗自清理 | 原故障trace+PG before/after，Python相同阶段失败及残留 |
| addMembers逐项find→save | 两请求可能都未发现link，后来的唯一冲突向上抛；先前成功项仍在 | 原/PG受控交错与部分列表，不用upsert把失败改成功 |
| addMembers前项成功→后项失败 | 没有整体rollback；已有member原角色不被覆盖为member | 顺序/ID调用次数/各项SQL落库及失败后重读 |
| findTeam→list/count/remove | 团队状态/成员可在后续查询前改变，源没有一致性快照或业务锁 | 有意义的交错取证；不新增串行化或自动重试 |

上述不是待修复的可靠性缺陷。仅移植偏差可按原证据修正；不能把既有文档journal、恢复/补偿、outbox或成员批量事务套入团队流程。

## 7. 团队DDL与0005协作

本节给root迁移的团队子集事实；完整权限+团队五表合并在[迁移映射](migration-mapping.md)，本负责人不写0005/env或权限表。

| 表 | 精确列/约束 |
| --- | --- |
| `kh_team`，11列 | id BIGINT PK；team_name VARCHAR(100) NOT NULL；team_code VARCHAR(50) NULL；description VARCHAR(500) NULL；leader_id BIGINT NULL；parent_id BIGINT NOT NULL DEFAULT0；sort INT NOT NULL DEFAULT0；status SMALLINT NOT NULL DEFAULT1；created_at/updated_at TIMESTAMP NOT NULL DEFAULTNOW()；deleted BOOLEAN NOT NULL DEFAULTfalse |
| `kh_team_member`，5列 | id BIGINT PK；team_id/user_id BIGINT NOT NULL，分别REFERENCES kh_team(id)/kh_user(id)；member_role VARCHAR(20) NOT NULL DEFAULT'member'；created_at TIMESTAMP NOT NULL DEFAULTNOW()；UNIQUE(team_id,user_id) |

显式普通索引仅 `idx_kh_team_parent_id(team.parent_id)`、`idx_kh_team_member_user_id(member.user_id)`。team_code不unique，leader_id/parent_id无FK，member_role/status无CHECK，两个FK均未设置cascade。TIMESTAMP不改时区列，ID不改序列；实体的CreateDateColumn/UpdateDateColumn需与SQL默认和save时机共同核验。

团队seed精确为2+3行，均`ON CONFLICT(id) DO NOTHING`：技术中心 `8000000000000000001` 为root、后端开发组 `8000000000000000002` parent=前者，leader均原admin `1000000000000000001`；member `9000000000000000001/2` 分别把admin以leader放入两团队，`9000000000000000003` 把原user `1000000000000000003`以member放入后端组。名称/code/description/sort及全量常量以固定SQL为准，不能按自然键冲突忽略。

0005从0004新增团队表与seed，不重写旧0001–4或旧10身份seed。升级/降级需保持旧身份状态/email_verified、document/review及journal；团队子集降级先member再team。新member seed引用旧user ID，缺失时不得自动补seed消除FK失败。原v9实时catalog/seed已采R001（第9节），Python新库/旧库升级、降级与失败验证仍待执行。

## 8. 最小采证与验收追踪（先行要求，执行状态见第9节）

| 证据组 | 输入/环境与观测 | 需求→Python接点→判定 |
| --- | --- | --- |
| T9-SAVE | 创建完整/缺失/null/空串/边界长度；非法BIGINT；重复teamCode；无效父/leader；更新显式null、自父原值、无改动save | create/update→commands/service/store；保存前后PG、save返回与GET区别、生成ID/时间/字段存在性、错误阶段一致 |
| T9-QUERY | keyword空白/%/_、status缺失/null/0/禁用、分页边界及并列排序；getManyAndCount SQL trace | page→TeamQuery/query_teams；items/total/page/pageSize、参数与真实SQL/计数分支，不靠单元推导 |
| T9-TREE | rootOnly两模式、孤儿/隐藏父/无根环/并列时间；独立服务调用及匿名/ADMIN/坏Bearer真实HTTP | get_tree与HTTP守卫；true无children、falsechildren[]、集合/顺序；Public+ADMIN可能403须先确认 |
| T9-MEMBER | 空/重复/混合等值ID及raw非数组body；禁用/未验证/软删用户；已存在link/leader；remove无效用户；list/detail不同计数 | 三成员方法与detail→公开UserRow投影/store；严格原查找顺序/length/循环、四字段类型和未指定排序 |
| T9-FAILURE | 删除软保存后成员删除失败；逐项保存后项失败；双请求唯一冲突；子count后插入及状态变化 | service/store；原await trace、PG每阶段、前序提交残留、ID调用数；不新增恢复和重试 |
| T9-DDL | 固定原新库两表16列/PK/2FK/复合UNIQUE/2显式索引/5seed及缺失约束 | storage_models与root0005；实际catalog/seed对比、旧库数据/journal/seed不变、降级再升级和失败回滚 |

采证只用固定原源码/锁、隔离合成数据和既有专用PG资源；原SDK/compiled/collector/输入必须始末绑定。HTTP原值转换、直接service输入、PG原约束分层记录，不把一个层的成功或失败冒作其他层结论。原R→有意义RED→最小实现→限定测试→独审后，才进入整版真实服务/CLI/包/CI验收。第9节仅声明已执行的原服务/PG观察，不声明Python移植、HTTP或整版验收完成。

## 9. 原服务/PG R001收敛

全仓无缓存静态002及采证配方独审通过后，冻结配方实际执行于2026-12-02 09:23:57.560594–09:24:43.447011 UTC，专属库`knowledge_hub_legacy_v9_team`，owner为`knowledge-hub v9 team synthetic evidence only`。启动命令为`.venv/Scripts/python.exe -B scripts/legacy_v9/team_capture.py --source-export .local/legacy-v9 --build-manifest .local/v9-source-build-manifest.json --output tests/fixtures/contracts/v9/team/original-001 --node D:/lxs-software/nodejs/node.exe`；launcher/collector均exit0。

原始证据为[manifest](../../../tests/fixtures/contracts/v9/team/original-001/manifest.json)、[observed](../../../tests/fixtures/contracts/v9/team/original-001/observed.json)、[逐条观察](../../../tests/fixtures/contracts/v9/team/original-001/observations.ndjson)及[初始化catalog/seed](../../../tests/fixtures/contracts/v9/team/original-001/initialization.json)。312输入/观察顺序与原值完全对应，172例顶层返回、140例顶层原异常或受控故障，另有并发结果数组内1个23505；这些异常是被采行为，不是采证进程失败。stderr为空，10产物均保留，未覆盖或修饰原始输出。

| 绑定 | 实际核验值 |
| --- | --- |
| 固定构建manifest SHA-256 | `f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0` |
| R001 manifest SHA-256 | `6caf3929a128d89e51385639f0a096409824c3784130202bebfdfdcbe28eaa3a` |
| R001 observed SHA-256 | `7056a6bf8f011674ae23f47218661021670d93dd7b7f46582ba0957d0fdfaf84` |
| 始末指纹 | 固定100源码/277compiled、3配方、21 SDK文件与3个解析入口均一致；具体文件hash见manifest/sdk-resolution |
| 原运行栈 | TypeORM0.3.27、pg8.22.0、Nest common11.1.28；PostgreSQL16.15，UTC |
| 原初始化 | 26条固定原SQL；团队两表16列、5索引（含约束索引）、5约束（2PK/2FK/1UNIQUE）、2团队+3成员seed |

| 原R用例 | trace/PG/返回实际事实 | Python边界收敛 |
| --- | --- | --- |
| `update-empty`、`update-same-name` | 无UPDATE SQL；PG原时间文本微秒不变，返回JS Date按毫秒 | 不以无条件UPDATE模拟save，不用毫秒返回覆盖PG原微秒 |
| `create-numeric-ids`、`create-number-fields-string` | save返回leaderId保留输入number；parentId经RETURNING成为字符串`'0'`，sort/status字符串输入成为number | 分开处理赋入值、生成/default列RETURNING与后续读回实体；不统一GET规范化 |
| `update-self-strict`、`update-self-leading-zero`、`update-self-number`、`update-raw-path-strict` | 同原字符串自父400；`'000401'`或number401可绕过严格比较，PG存为`'401'`而save仍保留赋入原值 | 不在service比较前规范ID，不修原自父漏洞 |
| `getDetail-id-null`、`getDetail-id-undefined` | find-options省略ID条件，在此数据集中返回首个未删除401及memberCount2 | 保留findOne与其他builder/delete/IN的不同空值准备，不能统一提前拒绝 |
| `addMembers-repeat`、`addMembers-equivalent` | 重复及PG等值ID使用户查询行数少于原length，在写前404 | 不去重、不提前规范数组，保留查用户→长度判断→逐项写顺序 |
| `add-second-save-fault-partial`、`add-second-save-trigger-partial` | 后项受控异常或真实PG P0001后，前项user102已提交，user104未写入 | 每次save独立提交，不为整个成员循环新增事务/补偿 |
| `delete-member-delete-fault-retains-links`、`delete-member-delete-trigger-retains-links` | 后续成员delete失败时团队已deleted=true，两条原link残留 | 保持软删save先于独立delete，不自动清理或回滚软删 |
| `add-concurrent-same-pair` | 两次原findOne均先观察不存在；屏障后一个save成功、另一个23505，最终只有一个新link | 保留读写窗口和复合UNIQUE错误，不改为upsert/冲突忽略 |
| `add-reused-generated-id` | 控制生成ID连续为901；先INSERT user102，再按同PK UPDATE为user104；service返回true | `save_member`必须覆盖PK已有时的原save行为，不能固定为INSERT |
| `list-default-projection`、`list-disabled-and-unverified-users`、`remove-leader-does-not-clear-team` | detail包含软删用户link，list只隐藏deleted；禁用/未验证用户仍返回；移除leader成员不清team.leaderId | 公开UserRow读取仅按源deleted条件，不调用Auth资格过滤，不同步独立关系 |
| `tree-true`、`tree-false` | 根顺序420/401/419；true无children键，false展开401→411→412；孤儿、无根环和隐藏父子项不自动提根 | 保留源排序/严格比较/树结构；此服务R不证明tree HTTP可达 |

三层证据仍分别验收：本节是直接原TeamService与真实PG/SDK的观察，原DTO、primitive、守卫和wire由HTTP采证承担；Python生产、RED/回放、0005升级降级、整链CLI和双平台包仍未由本节证明。九个公开方法及TeamStore端口粒度保持第2–4节，收敛只纠正原save的INSERT/UPDATE语义及落实已有边界。
