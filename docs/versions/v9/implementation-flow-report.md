# v9 学习讲义：权限、身份与团队怎样连接起来

2026-12-03，当前实现已验收。核心实现、逐域回放以及新版默认/免审完整业务链已通过，原版证据与Python主编排的独审均已关闭；正式CLI002与Windows包已通过；修后完整Linux8076项和双平台包已通过，最终资料CI/PR集成继续按门禁核验。实际范围见[验收记录](acceptance.md)。来源固定Nest `64dedb2f442aed9d54b15da9877f34f38a256081`，比较基准为Python v8已验收main `752fe61f`。这是按[先行映射](source-mapping.md)移植，不借机改变原业务规则。

## 1. 主要需求闭环

设想管理员维护一个“资料维护”权限，将它授予自定义角色，再让小林拥有这个角色和一项直接权限。小林下次携带原来的access token请求个人身份时，服务器重新查询数据库，返回合并后的权限码。管理员还可以建立父子团队，并将小林加入子团队。随后小林用同一旧token创建带子团队ID的文档，经过审核或免审发布，进入全文、向量和图谱三条管线；管理员最后解除本轮授权并删除测试团队。这条贯穿流程已在固定原版与Python中实际执行。

这一版完成权限目录、分配关系、身份权限与团队管理。权限码和角色分别经过守卫判断；团队只是当前的数据组织能力，尚不限制文档可见性。原代码没有的事务、失败补偿、自动加入负责人或token撤销均没有添加。

权限留在`identity`模块，因为它与现有用户和角色共同完成身份构建；团队放在`teams`模块。两者复用同一个PostgreSQL连接资源。文档仍分别由PostgreSQL管理元数据、MongoDB管理正文，其余原有存储和消息管线保持职责。

## 2. 文件树：从入口找到负责的层

下列树只列本版生产主线；原版采证配方、封存夹具和逐例测试位于各自的`scripts/legacy_v9`、`tests/fixtures/contracts/v9`及测试目录，避免把重复证据文件混进阅读主线。

```text
src/knowledge_hub/
├── app/
│   ├── factory.py / lifespan.py       修改：路由与资源生命周期
│   ├── identity.py                   修改：显式权限依赖、共享PG
│   ├── teams.py                      新增：团队服务装配
│   └── error_handlers.py             修改：团队业务异常出口
└── modules/
    ├── identity/
    │   ├── guards.py                 修改：JWT→Roles→Permissions
    │   ├── models.py / user_service.py 修改：必填permissions与查询顺序
    │   ├── permission_router.py      新增：权限HTTP入口
    │   ├── permission_schemas.py     新增：原DTO转换与验证
    │   ├── permission_models.py      新增：数据与存储端口
    │   ├── permission_service.py     新增：业务步骤与失败顺序
    │   ├── permission_store.py       新增：真实PG操作及原SDK保存语义
    │   ├── permission_storage_models.py 新增：三张权限表
    │   └── role_router.py / user_router.py 修改：授权入口
    └── teams/
        ├── router.py / schemas.py / transport.py
        ├── models.py / errors.py / service.py
        └── storage_models.py / store.py
migrations/versions/0005_permissions_and_teams.py
```

路由负责HTTP参数和响应，服务负责先做什么、失败在哪里停止，存储实现负责SQL和每次保存的提交边界。`Protocol`声明服务需要的存储能力，使生命周期装配可以显式传入同一个数据库资源；它不是在生产缺依赖时偷偷返回空权限的替代品。

## 3. 每项需求的实现链路

### 权限目录：返回值与数据库状态都要对应原版

```mermaid
flowchart LR
  A[管理员POST /permissions] --> G[IdentityRoute三道守卫]
  G --> D[permission_schemas原DTO转换与验证]
  D --> S[PermissionService.create]
  S --> Q[查询未软删同编码]
  Q -->|已存在| E[409 原业务错误]
  Q -->|不存在| I[分配字符串ID]
  I --> P[PostgresPermissionStore单次save]
  P -->|成功| R[201 save结果]
  P -->|约束失败| F[原异常出口与已提交状态]
```

查询只排除未软删的编码冲突，但数据库的唯一约束覆盖软删行。因此删除一个权限后重用其编码，仍可能得到数据库错误。这不是新增的校验规则，也没有改成自动复用旧行。

修改权限时，缺字段、显式null和假值按原源码分别处理。存储层还保留固定TypeORM版本的“先读取、比较变化、INSERT或UPDATE、返回save对象”行为。空修改不会多写一条UPDATE，也不会改变数据库已有的微秒时间。不能用“保存后统一重新GET”代替它，因为原返回值与数据库规范化后的字段可能不同。

分页、列表、子级和树各有过滤与排序。树只从字符串`"0"`开始构造启用节点，孤儿与被禁用父节点下的子节点不会自动提升为根。原异常和不完整树结构均保留，依据见[权限映射](permission-storage-mapping.md)。

### 分配权限：每一个await都是可观察的业务边界

```mermaid
flowchart TD
  A[角色权限PUT] --> B[角色存在检查]
  B --> C[查询启用且未删除的权限]
  C --> D{查询数量等于原数组长度}
  D -->|否| E[404且尚未删除旧关联]
  D -->|是| F[DELETE旧关联并提交]
  F --> G[逐条分配ID并save]
  G -->|下一条| G
  G -->|全部成功| H[返回原permissionIds数组]
  G -->|中途失败| I[传播异常；保留已提交关联]
```

这解释了为什么重复ID不会自动去重：两个输入只查到一条权限时，数量判断先失败。也解释了为什么第二次保存失败时，旧关联已删除、第一条新关联仍可能存在。移植没有把这一段包装成事务。

直接用户授权在服务内部没有相同的用户存在性检查；HTTP用户授权路由先调用旧UserService检查用户，再进入权限服务。将检查放到错误的一层会改变直接服务调用、错误优先级和查询次数，所以路由与服务分别验证。原角色删除只检查用户角色关联，新权限外键可能使删除返回500；没有自动清理权限来绕开该结果。

### 当前身份：旧token也会读取新的权限关系

```mermaid
sequenceDiagram
  participant C as 客户端
  participant G as JWT守卫
  participant U as UserService
  participant P as PermissionService
  participant DB as PostgreSQL
  C->>G: Bearer access token
  G->>U: build_auth_user(raw_id)
  U->>DB: 1. 用户
  U->>DB: 2. 启用角色
  U->>P: get_user_permission_codes(raw_id)
  P->>DB: 3. 直接权限码
  P->>DB: 4. 经角色关联的权限码
  P->>DB: 5. 再读启用角色以判断ADMIN
  P-->>U: direct后via-role去重，ADMIN追加18码
  U-->>G: AuthUser含roles和permissions
  G-->>C: 后续角色/权限守卫与HTTP结果
```

五次查询保持独立，未合并成一条SQL或快照。第四次查询不筛角色是否启用，第五次查询才用于判断是否追加管理员操作码；它与第二次角色读取也不能合并。并发修改可能让`roles`与`permissions`反映不同读取时点，这正是原版可观察的行为。

JWT载荷没有新增角色或权限字段。`GET /auth/me`在守卫通过后还会构建一次身份，原流程里的第二轮查询也保留。

角色守卫先于权限守卫。拥有某个权限码的普通用户，仍可能先被路由要求的ADMIN角色拒绝；权限守卫的ADMIN旁路不会倒过来绕过角色守卫。`GET /teams/tree`的Public只跳过JWT，类上的角色守卫继续执行，因此固定原版即使带有效token也返回403。这一源行为有真实HTTP证据，未按接口文案擅自改开放。

### 团队与成员：负责人、成员数量和成员列表不是同一条规则

```mermaid
flowchart LR
  A[管理员创建团队] --> T[TeamService.create]
  T --> P[保存kh_team]
  P --> R[返回团队；不自动加入leader]
  B[POST团队members原数组] --> C[读取团队]
  C --> U[查询未软删用户并核对数量]
  U --> L[逐用户检查已有成员]
  L --> W[逐条保存kh_team_member]
  W --> S[返回原成功响应]
  W --> F[中途异常；先前保存保持]
```

团队编码没有新增唯一约束；父团队和负责人没有新增外键。详情的成员数量统计关联行，成员列表则连接未软删用户，因此两者在软删用户场景下可能不同。成员输入保留原数组的语义，没有提前转成更严格的字符串ID列表。

删除团队先检查未软删子团队；通过后先软删团队，再删除成员关联。如果后一步失败，团队仍已软删。团队树、分页和子项阻删各自采用原过滤，不能把它们统一成“只看启用数据”。

### 迁移与应用生命周期

`0005`只追加`kh_permission`、`kh_role_permission`、`kh_user_permission`、`kh_team`、`kh_team_member`，共38列和30条原种子。旧四份迁移保持字节不变。种子引用旧用户和角色，缺失引用时升级失败并回滚，不私自修补用户数据。

`lifespan`将同一PostgreSQL资源交给身份、权限和团队存储。同一个PermissionService既注入UserService，也放入HTTP依赖容器。调用方拥有的资源不会由应用擅自关闭；未配置存储时明确报错，避免把配置缺失误当作空权限。

文档处理仍沿原有审核、RabbitMQ、Elasticsearch和Neo4j管线运行。这一版新权限与团队管理本身不额外发布MQ消息；端到端验证将团队ID作为原文档字段贯穿流程，但没有增添团队可见性过滤。

### 把身份、授权与团队放进一条真实文档流程

完整流程先完成真实注册、邮件激活、登录、刷新、密码重置和退出。测试保留刷新时获得的旧Bearer，用它观察后续授权变化；每一次新JWT仍验证真实v9签名、身份claims和有效期，退出后的旧token能否继续使用也按原版响应判断。激活与重置邮件来自回环SMTP，邮件里的token或验证码对应实际Redis键，不能只用一条“发送成功”响应替代。

```mermaid
flowchart TD
  A[注册与激活、重置密码] --> R[Redis双键与实际SMTP邮件]
  A --> U[保留作者旧Bearer]
  M[管理员创建权限、角色和父子团队] --> P[PG权限关系与成员行]
  P --> U
  U --> I[重读roles与permissions]
  I --> D[创建带子teamId的文档]
  D --> S[PG元数据与Mongo正文]
  S --> V[原审核或免审规则]
  V --> Q[RabbitMQ三类消息]
  Q --> E[ES全文文档与向量分块]
  Q --> G[Neo4j文档、实体与关系]
  E --> C[文档结束后按原API解除授权和删除团队]
  G --> C
  C --> F[核最终关系、软删行与原seed]
```

管理员给作者角色权限，再增加直接权限和重叠权限。作者仍使用原来的Bearer调用`/auth/me`，返回数组需要保留原直接查询结果、角色查询结果及去重顺序。即使作者已经拥有`system:permission`，请求`GET /permissions/list`仍因角色条件得到403。管理步骤还实际检查绑定权限删除400、角色仍关联权限时删除500，以及Public团队树403。测试比较每次失败前后的完整存储状态，不把错误请求从流程中删掉。

创建子团队时把作者设为leader，成员数仍为0；实际添加成员后才变为1，HTTP返回原raw `true`和HTML类型。子团队ID随后进入文档元数据、MQ文档快照、ES chunk与图谱Document。这里验证的是原字段对应关系，不是增加团队权限过滤。每个请求都核十张PG表、Mongo、Redis前后状态，因此授权变化、文档写入与无关数据保持都能被发现。

默认模式执行20个文档HTTP步骤；免审模式执行14个文档HTTP步骤和2次消息重放。消息重放直接发布先前真实收到的INDEX原bytes，没有HTTP request，也不能为了适配测试而造一个。删除后的迟到与重复INDEX按原行为使全文索引重新出现，向量和图谱不复活；免审中的合成模型400、空正文更新及其索引/图谱残留也保留原结果。模型请求与响应、每条MQ、ES双索引和Neo4j都参与比较，不能只看最终文档HTTP状态。

流程最后通过原管理API清理授权和团队，先解除用户角色关联仍不足以删除有权限关联的角色；只有后续清除角色权限后才成功。新增权限和团队留下原软删行，原seed不重建。这样的结束检查把前面的正常路径、失败边界和最终数据库状态连接起来。

## 4. 验证与交付状态

权限、团队、HTTP与迁移都已用固定原版输出进行逐域回放，并记录状态、副作用、错误和保存顺序。原始权限守卫的两处移植差异已通过[补充映射与测试](guard-review-mapping.md)修正并独审关闭。历史v7/v8的真实完整文档流程也已通过，新五表状态保持不变。

最新原版默认R003与免审R002已成功封存，各14次身份操作、31次管理操作；两模式共124HTTP、2次消息重放、53MQ、18模型调用和4封SMTP邮件。C独立核查原raw、252个全状态快照与155份档案，结论C0/I0/M0。当前canonical与各自archive原bytes相同；旧成功默认R002、失败记录和各版配方快照均保留。精确路径、哈希和计数见[验收记录](acceptance.md)，不能把历史配方的哈希更新成当前文件来代替重采。

Python作者的两模式真实回放加原provenance校验为3 passed/0 skip/48.49秒；A独立执行相同3项为44.77秒，160个输入和比较器始末相同，另6个响应正反探针通过，主编排C0/I0/M0。身份比较器23项由root独审关闭；状态比较器50项由A独审关闭，覆盖首次Redis TTL下界、固定seed密码原bytes，以及免审消息重放不带request的真实形状。这些比较器只允许明确的随机ID、token和时间对应，不删除整个权限数组或忽略变化字段。

第三项provenance测试从仓库里的档案核source/runtime、recipe快照、原HTTP/MQ/model/SMTP bytes；不依赖`.local`、原Nest目录、node_modules或私有环境。两原Node实际为强制停止，exit4294967295且无runtime-ending，关闭事实同样保留，未称为优雅关闭。Windows文件共享锁导致的采证写盘失败只在完整临时文件的替换处有限恢复，没有重复业务请求。

完整流程测试使用真实PG/Mongo/Redis、RabbitMQ、ES、Neo4j与回环模型/SMTP，RustFS在该组测试中关闭；上传链已由[正式CLI002](cli-verification.md)的真实37byte TXT和RustFS GET验证，72个TCP请求与7条管理命令通过，429绑定三时刻一致，应用正常关闭。Windows首完整suite因旧测试辅助装配漏传新增依赖产生104失败，窄修后的相关107项实库用例通过；Windows包002内容检查已通过；修后完整Linux suite实际8076 passed/0 skip，PR覆盖94.30%（push94.34%），Linux包和17个CI步骤均success；完整结论来自整版运行，未将限定通过数相加。当前实现0c13dd5d已提交推送到PR，实现完整CI已通过，发布与合并状态以[验收记录](acceptance.md)和[当前状态](../../refactor/status.md)为准。
