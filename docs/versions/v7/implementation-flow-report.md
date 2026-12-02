# v7 学习讲义：从登录身份到文档审核

本版把原NestJS的认证、角色和操作者传递移植到FastAPI。以一名员工注册后提交知识文档、审核人批准发布为例，说明请求怎样走到数据库与三条索引管线。固定来源和实际验证见[验收记录](acceptance.md)；实现完整验收已通过，最终资料CI与PR集成待完成，尚未合并main。

## 1. 主要需求闭环

员工先注册得到用户ID，再登录取得accessToken和refreshToken。访问文档时发送`Authorization: Bearer <accessToken>`；服务验证签名后从PostgreSQL读取当前用户和角色。员工可以建文档、提审、查看进度；审核操作要求ADMIN或REVIEWER。审核通过沿用原发布路径，RabbitMQ把工作分别交给全文、向量和知识图谱消费者。

身份验证与角色判断是两个步骤。JWT证明令牌的签名和期限，数据库确定此刻用户是否还可用、角色是否仍有效。因此禁用用户或移除角色会影响后续请求。token里的角色字段不会代替数据库判断。本版也没有新增作者/团队范围限制：具体哪些请求要求角色，严格保持原五个入口。

## 2. 按职责找代码

相对已验收v6，新增identity业务模块、密码/JWT适配及身份迁移；既有文档、上传、审核流程只接入源版新增的身份参数。

```text
src/knowledge_hub/
├── modules/identity/
│   ├── router.py / schemas.py / validation.py   HTTP与DTO
│   ├── guards.py                               JWT与当前角色检查
│   ├── models.py / errors.py                   业务输入、结果、存储协议
│   ├── service.py                             注册、登录、刷新、当前用户
│   └── storage_models.py / store.py            三表与独立数据库操作
├── core/
│   ├── security.py                            端口、原期限换算与错误
│   ├── passwords.py                           bcrypt兼容边界
│   └── tokens.py / token_keys.py               JWT与配置key类型
├── app/identity.py / factory.py / lifespan.py   依赖装配与生命周期
└── modules/{documents,ingestion,reviews}/       既有流程接入actor
migrations/versions/0003_identity.py            显式三表和seed增量
```

业务服务接受`IdentityStore`、时钟、ID生成器及密码/token端口，不依赖FastAPI Request。路由负责HTTP输入和当前身份，仓储负责真实PostgreSQL行为，适配器负责成熟库与原SDK之间的语义差异。这样可以分别核对每层与原版的对应关系，同时通过真实HTTP验证连接顺序。

## 3. 每项需求怎样流转

### 注册与三表

```mermaid
flowchart TD
    A[POST /auth/register] --> B[全局body解析与Register DTO]
    B --> C[AuthService / UserService 查用户名]
    C --> D[Snowflake ID与bcrypt hash10]
    D --> E[IdentityStore保存 kh_user]
    E --> F[查询 ROLE_USER 与已有关系]
    F --> G[保存 kh_user_role]
    G --> H[返回 userId 和注册信息]
    F --> I[原错误返回；已保存用户保留]
    G --> I
```

`kh_user`保存身份和密码哈希，`kh_role`定义角色，`kh_user_role`保存关系。注册的用户保存与角色分配是原版两个独立阶段；后一步失败时前一步可能已经提交。移植保留这个可观察结果，不把它改成跨步骤事务，也不把v1文档恢复日志接到身份模块。

建表属于部署时显式Alembic迁移，和运行时注册不同。`0003_identity`在既有v6表旁加入三表、索引、外键和原seed；不会启动时补建/自动修复seed。迁移测试验证旧文档、审核记录和恢复日志仍在，并验证降级、重复升级和冲突回滚。

### 登录、刷新与密码/token

```mermaid
flowchart LR
    A[POST /auth/login] --> B[用户状态与bcrypt compare]
    B --> C[读取当前角色]
    C --> D[写 last_login_at]
    D --> E[签 access / refresh]
    E --> F[Bearer token与userInfo]
    G[POST /auth/refresh] --> H[verify与refresh类型检查]
    H --> I[重新读取当前身份和角色]
    I --> E
```

登录先写最后登录时间，再签两种token；签名错误不会撤销该时间。刷新不更新登录时间，原verify捕获范围与后续业务错误也分别保留。`me`在guard读取之后还会按canonical用户ID再次读取，这个二次读取不是在移植时合并掉的冗余。

密码采用成熟bcrypt库，但输入仍遵守原bcryptjs的UTF-16/UTF-8与72字节边界。JWT采用PyJWT/cryptography完成密码学运算，并适配原jsonwebtoken的期限、错误、key类型及claims规则。API返回`expiresIn`的换算和签名库解析期限不是同一规则；必须分别保留，不能因为两个函数都处理时间就合并。原SDK向量与补证覆盖了这类跨语言差异。

### 认证入口、角色与操作者

```mermaid
flowchart TD
    A[带Bearer的请求] --> B[全局body / URI处理]
    B --> C[IdentityRoute 验签]
    C --> D[当前数据库用户与角色]
    D --> E{当前入口需要审核角色?}
    E -->|需要| F[ADMIN或REVIEWER]
    E -->|不需要| G[业务DTO与multipart]
    F --> G
    G --> H[文档/上传/审核服务]
    C --> I[原认证错误]
    F --> J[403且无业务副作用]
```

guard放在业务DTO之前，才能保留“没有权限且请求体也有错”时原版先返回哪种错误。全局JSON解析仍可能先于认证失败，multipart的文件限制则遵守原路径顺序。HEAD同样参加身份检查，但保持无响应正文。

创建与上传会在作者或审计字段缺失/null时采用当前用户，显式值按原规则优先。PATCH对`updateBy`区分“键缺失”和“键存在但值为空”。审核请求体只接受`reviewComment`，审核人ID和名称从当前身份取得；空名称不被自动换成默认值。内部调用还必须区分undefined和null：undefined不更新数据库列，null清空列，避免把并发写入的最新值错误覆盖。

### 查找审核人

```mermaid
flowchart LR
    A[GET /auth/reviewer-ids] --> B[JWT与请求者当前ADMIN或REVIEWER角色]
    B --> C[AuthService.get_reviewer_ids]
    C --> D[UserService按ROLE_REVIEWER查询]
    D --> E[PG关联user / user_role / role]
    E --> F[启用且未删除用户的字符串ID数组]
```

入口guard检查请求者能否调用，后面的查询决定名单内容。名单只要求角色code为`ROLE_REVIEWER`及用户启用未删除；不会把仅有ADMIN的用户自动加入，也不额外排序、去重或过滤role.status。这和构建当前身份时`role_codes`只读取启用角色的规则不同，两条查询分别按原版保留。没有匹配结果返回空数组；数据库错误沿原业务错误边界返回，不生成默认审核人。

### 审核与三条管线

```mermaid
flowchart LR
    A[员工创建Draft] --> B[提交Pending]
    B --> C[审核人登录并Approve]
    C --> D[先存审核结果，再改文档状态]
    D --> E[RabbitMQ三个原消息]
    E --> F[Search用消息快照写ES全文]
    E --> G[RAG读双库正文分块与Embedding]
    E --> H[KG读双库正文抽取并写Neo4j]
```

本版身份沿请求进入业务服务，但没有改变三条消费者的职责。Search依消息中的文档快照；RAG和KG按消费时的文档读取内容。HTTP成功仍不承诺所有异步索引成功，模型失败、空内容、晚到消息和孤立审核的原结果都保留。

完整验证从真实注册和两种用户登录开始，每步核HTTP、PG、Mongo、审核记录、Rabbit属性、ES和Neo4j。动态用户ID只通过明确对应关系投影，不忽略作者字段；token独立验签、验证claims/期限和执行时间窗口。历史v3–v6消息保持原bytes，通过真实消费者证明未变部分继续工作。

## 4. 验证与交付边界

身份、HTTP、actor、密码/JWT及迁移已完成限定差分与独立审查；两种配置的原完整链路共有36步骤/53消息，Python回放与v6历史回放6项通过。正式CLI32HTTP/18消息/7管理调用及独立复核已通过；实现head完整Linux3726项/0skip/94.14%与Windows包审计、Linux平台构建已通过，具体范围和Windows首轮失败见[验收记录](acceptance.md)，不能用限定结果替代完整suite。

当前PR14尚未合并。验收后按既定流程合并并保留main/v7，再从更新后的main继续v8；本版没有提前加入后续会话、Agent、记忆或其他RAG功能。
