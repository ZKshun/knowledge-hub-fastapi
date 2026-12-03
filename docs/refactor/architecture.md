# 架构与目录规范

本文件适用于新 Python 项目。总体约束来自 [设计](design.md) 与 [已接受决策](decisions.md)。路线图展示最终模块，按版本创建需要的目录；禁止预先批量生成空模块。

## 总体结构

```text
knowledge-hub-fastapi/
├── AGENTS.md
├── README.md
├── pyproject.toml              # 包、依赖组、工具配置
├── uv.lock                     # 实施时生成并提交
├── src/knowledge_hub/
│   ├── main.py                 # ASGI 导出，不含业务逻辑
│   ├── app/
│   │   ├── factory.py          # create_app，装配路由、依赖和错误处理
│   │   ├── lifespan.py         # 客户端连接与释放
│   │   └── transport.py        # HTTP 传输兼容
│   ├── core/
│   │   ├── config.py           # 类型化配置与环境变量校验
│   │   ├── errors.py           # 稳定的应用错误类型
│   │   ├── logging.py          # 结构化日志和请求关联
│   │   ├── security.py         # 通用密码/JWT 原语，v7 起按需加入
│   │   └── ids.py              # ID 生成协议及实现
│   ├── integrations/
│   │   ├── postgres/          # engine、session、共享 ORM metadata
│   │   ├── mongodb/           # AsyncMongoClient 的生命周期
│   │   ├── redis/
│   │   ├── rabbitmq/
│   │   ├── elasticsearch/
│   │   ├── neo4j/
│   │   ├── object_storage/    # S3 兼容客户端，不在业务代码绑定 RustFS SDK
│   │   └── llm/               # 模型、Embedding、Reranker 的适配
│   ├── modules/
│   │   ├── documents/         # 元数据/正文/分类/版本
│   │   ├── ingestion/         # 文件、解析器及 Markdown 处理
│   │   ├── pipeline/          # v3源同进程分块、Embedding与索引编排
│   │   ├── reviews/           # 审核与发布状态机
│   │   ├── identity/          # 登录、用户、角色、权限、邮箱与密码流程
│   │   ├── access_control/    # 后续文档可见性策略，按版创建
│   │   ├── teams/            # v9团队树与成员
│   │   ├── search/           # 文档级全文搜索
│   │   ├── rag/              # 分块、混合召回、融合、重排
│   │   ├── knowledge_graph/  # 抽取、建图、图谱读取
│   │   ├── conversations/    # 会话、消息、问答、记忆和 Agent 调度
│   │   ├── engagement/       # 点赞、收藏、评论与分享
│   │   └── notifications/
│   └── workers/
│       └── document_pipeline/ # 消费入口、消息验证、调度，不承载业务算法
├── migrations/                # Alembic 元数据迁移与恢复表迁移
├── scripts/                   # 运维、回填、兼容快照和门禁命令
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   ├── e2e/
│   └── fixtures/             # 合成、脱敏、固定样本
├── deploy/                    # 容器与独立测试基础设施配置
└── docs/
    ├── refactor/
    ├── contracts/
    ├── versions/
    ├── templates/
    └── superpowers/plans/
```

## 模块内部职责

模块按功能组织，同一业务目录可直接包含多个职责明确的文件，不强制创建分层子目录。保持下面的逻辑依赖方向，不把路由、SQL、外部调用和业务规则混在一个文件。

```text
api → application → domain
infrastructure → application 中的 ports / domain
app 装配具体 infrastructure，再注入 application 与 api
```

| 位置 | 可以做 | 不可以做 |
| --- | --- | --- |
| 路由与 schema | 路由、请求校验、身份依赖、响应映射、协议适配 | SQL、Mongo 查询、业务状态转换 |
| 业务 service | 用例编排与业务规则 | 导入 FastAPI Request/Response、直接绑定存储 SDK |
| 业务 models | 业务类型、不变量、纯规则、状态机 | 网络、数据库、全局设置或隐式 I/O |
| 存储与适配文件 | 本模块仓储、查询、外部 API 适配、写入恢复 | 反向调用路由、替其他模块操作私有表 |
| `integrations/` | 共享连接、连接池、基础客户端配置 | 文档发布、审核等具体业务规则 |
| `workers/` | 消息接入、调度、重试与确认 | 复制一份 API 里的业务实现 |

v1 的 `documents` 直接包含 `router.py`、`schemas.py`、`service.py`、`models.py`、`store.py`、`repositories.py`、`storage_models.py`、`operations.py`、`writes.py`、`recovery.py`、`errors.py` 与 `transport.py`。业务动作集中在 service，双库写入与恢复各自聚合；文件按实际依赖分工，不按行数机械拆分。

跨模块只依赖公开应用接口、协议或事件，不导入别人的私有仓储。核心业务对象不含 ORM/Pydantic/SDK 类型。`core/` 不得逐渐变成承载所有业务的 `common`，不建立万能 `utils.py` 或全能 BaseService。

`Clock/SystemClock` 位于 `core/clock.py`，轻量 `DocumentId` 位于 `core/identifiers.py`。文档数据、命令、文本规则及 `DocumentStore` 存储协议聚合在 `documents/models.py`；通用 UTF-16 长度计算位于 `core/text.py`。不可变 `UpdateDocumentCommand.changes` 保留显式 null，`DocumentMutation.provided_fields` 必须沿用到写入器；不能按新旧内容相等与否推断版本动作。

`text_metrics` 保留原 JS 的空白集合和 UTF-16 单元语义，摘要截断可能得到未配对代理字符。Task 3 的 BSON 映射必须将这种字符按原 Node UTF-8 写入行为替换为 U+FFFD；Task 6 独立保证 JSON 转义兼容。不要把数据库编码清洗混入领域规则，也不能用 UTF-8 的 `errors="replace"` 生成问号来替代。

## 数据与客户端约束

- SQLAlchemy AsyncSession 按请求/任务独立创建；禁止多个并发协程共享一个 session。用例明确拥有提交/回滚边界。
- MongoDB 使用 PyMongo Async。正文的持久化字段保持原 camelCase；应用内部由映射转换。
- 外部BIGINT文本通过integrations/postgres/identifiers.bigint_parameter绑定为Text再CAST BIGINT，由数据库决定合法语法/范围和错误；不要用Python int或strip先处理。文档锁也先按PG规范化键，使16与0x10锁住同一行；内部Snowflake/DB读回ID是规范十进制数。此规则覆盖写入、查询和pending检查（D022）。
- 客户端由 lifespan 创建和关闭，不在模块 import 阶段连网，不每个请求新建连接池。
- v1 Task 3 的 PostgresDatabase 已分离业务engine与lock_engine：持有/等待session锁不占业务池；每池默认5+10连接、单进程两池最多30，部署必须按进程数预算。DocumentLock必须接lock_engine，不能因“复用连接”重新引入已复现的连接池饥饿；close需释放两池。
- PostgreSQL 迁移用 Alembic；Mongo 索引、ES mapping、Neo4j 约束、MQ 拓扑用有版本、可重复执行的初始化命令维护。
- 首轮保留所有存储职责。v1 只启动 PostgreSQL、MongoDB；其余随版本加入，不要求 v1 配齐模型、图谱和队列。
- 阻塞 SDK 封装在线程边界；CPU 密集解析进入受控 Worker；不能仅给同步函数加 `async` 就宣称非阻塞。

## 一致性方案

v1 使用跨库操作日志记录创建、修改、软删除的步骤、目标版本及补偿状态；记录与 PostgreSQL 元数据在同一 SQL 事务中维护可提交部分，显式处理 SQL 确定回滚后的 Mongo 补偿。操作日志包含恢复所需的有限快照并控制访问，不能把完整正文写入普通日志。

commit抛错不等于SQL确定回滚：提交可能成功而响应丢失。在线异常与重启恢复均须结束/丢弃旧连接，重取同文档session锁，再在新SQL事务取得对应日志行的FOR UPDATE锁。写入器从Mongo前持有此行锁到metadata/completed提交，因此恢复取得行锁才证明旧业务事务已结束；随后核对completed与元数据。已提交保留Mongo，确定未提交才补偿；SQL不可用或行锁仍被旧事务持有时保留pending并阻止同文档写，绝不凭查询暂未看到completed就补偿。

创建时先预分配Mongo ObjectId并在prepared快照仅保存content_id。补偿使用_id/documentId/operationId/version条件原子替换为空正文、deleted=true、creationFence=true的持久标记；不存在时upsert占住同一_id。迟到insert会因唯一_id失败，不能在SQL回滚/恢复后重建孤立正文。不得物理删除此标记或覆盖不同operation/version的正文；原API只读取未删除正文且无SQL元数据，标记不作为文档暴露。D021是内部可靠性扩展，代价为少量保留行；修改/删除补偿在Task5另证。

后续实现者需在 v1 故障测试中验证进程中断、Mongo 成功但 SQL 失败、补偿失败和重试。没有恢复证据的用例不能标记完成。

v3按固定原版`96707be6`移植：PG发布提交后读Mongo并尝试MQ；消息仅taskId/type/documentIds，同一应用进程消费，没有Outbox、任务表、独立发布器、内容版本或幂等记录。逐doc失败被捕获后仍ack，加载失败nack且不重入队；空正文保留旧向量。早期拟加Outbox的规划已由用户D038和来源澄清D040覆盖，不能当作本版要求。既有v1操作日志/恢复协议不删除，也不自动套用到这个不同顺序的新发布动作。

既有v1可靠性表和内部状态字段继续保留；后续版本不据此推定可任意添加可靠性表。新增schema必须来自对应固定源码或明确授权。现有数据导入、已有库Alembic baseline使用明确操作流程，不在启动时自动stamp或覆盖表。

v6 按固定源 `95917a30` 增加 `modules/reviews` 审核用例、DTO/路由、PG表与仓储。它组合 documents 的公开PG-only元数据读取/保存和后置正文读取接口，不操作 documents 私有表或使用含CRUD恢复的详情读取。原review save与document save独立提交，没有复合事务/唯一pending/审核补偿；既有CRUD恢复继续保留，正常请求新增的状态/消息hook不进入恢复扫描。仅为当前先行映射，实施和R证据见[v6总表](../versions/v6/source-mapping.md)。

原 v1 已实现 prepare 独立提交、pending 门禁、单文档 pending 唯一、metadata/completed 同事务、行锁屏障及条件补偿。get 对未决详情继续显式拒绝，恢复入口单独调用；写入、存储记录、恢复和 CLI 按职责组织。历史测试证据见 v1 验收记录，本次整理结果以当前状态为准。

修改与删除的Mongo CAS同时匹配version和operationId，每次实际正文/摘要/删除写入设置新operationId。补偿恢复公开版本与字段，但设置固定rollback:<operation_id>新标记，绝不恢复旧标记；原状态、本次应用状态和相同补偿状态均原子匹配，其他版本/标记明确拒绝。这样既可重复恢复，也能阻止公开版本回退后的旧在途写入再次命中（D023）。普通元数据PATCH不改变Mongo版本/标记。

旧正文/摘要在 JSONB 快照中通过 `storage_models.py` 的快照编码函数执行 UTF-8→Base64 编码，补偿严格解码；null 与空串分别保存。BSON 允许 NUL 而 PG JSONB 拒绝，内部日志不能因此拒绝合法正文（D024）。这只是可逆编码，私有快照仍需数据库权限控制；代价是快照文本约三分之一额外存储。

## v1 HTTP适配与装配

`documents/router.py` 负责路由、依赖和调用业务服务；`schemas.py` 聚合请求、响应、文档校验和映射。provided_fields 由模型 exclude_unset 保留。协议错误消息顺序由固定 Nest 证据确定，Pydantic 模型负责明确类型与 schema，不将默认 422/detail 作为接口。

app/factory汇总路由、OpenAPI、错误处理和中间件；lifespan显式持有DocumentServices、共享Snowflake/Clock与双库，使用AsyncExitStack清理。main导出默认延迟配置app，CLI显式Settings/--env-file传入同一实例；仅连接ping，不自动执行迁移、索引或恢复。

HTTP 通用兼容在 `app/transport.py`、`body_reader.py` 和 `json_errors.py` 实现；文档路径规范化和空请求判断位于 `documents/transport.py`。SDK 解压在 integrations/http，类型声明在 typings。按字符集校验→有界解压→解码→DTO 顺序处理，规范化值重放给 FastAPI。表单嵌套保留非标量形状供 v1 标量字段拒绝，后续复杂类型须按对应版本契约扩展。

SafeExceptionMiddleware包在请求日志和协议适配外层，消费HTTP未预期异常，避免Starlette外层处理后再次抛给Uvicorn打印私有消息。core/logging只记录关联和类型。PG/BSON文本共用node_utf8_string，网络UTF-8替换不混入wordCount/UTF-16纯规则。

测试共享隔离库夹具在tests/support/storage.py，差分状态/比较/执行分文件；旧integration/conftest保留类型导出以接续前版测试。范围及可靠性期望见[Task6报告](../versions/v1/task-6-report.md)。

## 问答与流式复用

非流式与流式入口调用共享的意图、检索、评估、改写、记忆和工具用例；输出适配器分别生成普通 JSON 与 AI SDK UI 消息流。提示词按用途独立成文件/常量模块，与 Cypher、SQL、事件编码分开。

身份、角色权限和数据可见性是不同检查。可见性策略生成 SQL、ES、Cypher 的等价过滤，结果与引用输出前再次检查；不在路由、检索器和图谱查询里分别发明不同规则。

## 配置及依赖锁定

实现默认选择 Python 3.12、uv、FastAPI/Pydantic、SQLAlchemy Async + asyncpg、Alembic、PyMongo Async；其余存储采用官方客户端或薄适配器。保留旧环境变量名称与单位，在配置层集中转换，禁止业务代码散读环境变量。

依赖必须锁定并通过安装及测试。库和框架建议依据官方文档：[FastAPI](https://fastapi.tiangolo.com/tutorial/bigger-applications/)、[SQLAlchemy](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html)、[PyMongo Async](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/reference/migration/)、[Alembic](https://alembic.sqlalchemy.org/en/latest/tutorial.html)。文档链接用于设计依据，实际版本以将来提交的 `uv.lock` 为准。

v7按固定源`84bc6b10`在`modules/identity`承载AuthUser、注册/登录/角色用例、PG仓储与HTTP守卫；密码/JWT技术适配属于`core/security`，复用同一PG/ID/Clock。角色guard不替代用例，也不新增文档ownership过滤；actor只按原入口传到create/upload/PATCH及审核身份。注册两save及login touch/sign顺序不套v1 journal/补偿；三表与原种子仅显式迁移，启动不建表/补seed。共享接口和唯一写权见[v7接口映射](../versions/v7/interface-mapping.md)，当前为先行映射而非已运行结论。

## v9 原模块目录落实

按固定源UserModule/TeamModule，权限CRUD与身份权限计算以identity/permission_*聚合，团队使用modules/teams；原organizations只是未实施占位，现按源落实，不搬迁旧代码。access_control仅保留后续文档可见性，不在v9造空模块。公开存储投影UserRow/RoleRow/UserRoleRow允许对应原join/FK只读复用，业务service不访问另一模块私有仓储；teams筛deleted用户而不复用认证资格。新stores共享现有PostgresDatabase，不建额外pool。见D045及[v9接口](../versions/v9/interface-mapping.md)。
