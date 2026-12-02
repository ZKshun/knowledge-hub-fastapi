# v6 学习讲义：一篇文档如何经过审核再进入知识索引

固定 NestJS v6 `95917a30f695cb8df97e1f7f0060aeba033b50ab`，Python 起点为已合并的 v5 main `97f4d58`。**这是移植不是重写，不顺便优化；先映射再写代码；不确定先查原版。** v6已通过最终资料Linux CI并由PR12合并；正式CLI与独审通过，具体提交和历史验证边界见[验收记录](acceptance.md)。阅读[总映射](source-mapping.md)了解源文件对应关系，[计划](../../superpowers/plans/2026-12-01-v6.md)列出剩余集成步骤。

## 一、主要需求闭环

继续以《差旅报销办法》为例。以前的发布入口直接保存发布状态并发送三路索引消息。v6 引入待审状态和审核记录：默认创建草稿，调用 `PUT /documents/107/publish` 后得到待审文档；审核人通过后，文档才变成已发布并投递索引消息。只有配置值精确等于字符串 `false` 时，才允许创建已发布文档，且草稿或已发布文档的发布入口直接发布。原版另允许归档文档在两种配置下直接发布，此分支保持不变。

这里的“审核记录”和“文档状态”是两种数据。PostgreSQL `kh_document_review` 每次提交新增一行，记录提交前状态、处理人、意见和结果；`kh_document` 保存当前文档状态。MongoDB 继续只存正文。审核没有把这两次 PostgreSQL 保存包在同一个事务里，也没有引入账号认证或任务恢复系统。

| 需求 | 当前实现的出口 | 主要阅读入口 |
| --- | --- | --- |
| R6.1 状态与审核开关 | 草稿0、发布1、归档2、待审3；创建、修改、发布、归档、存草稿、删除各按原条件处理 | [文档实施](document-implementation.md) |
| R6.2 提审/批准/驳回 | 保存审核行与文档行的顺序、缺文档时的局部保存、意见校验及消息触发 | [审核实施](review-implementation.md) |
| R6.3 待办和历史 | 待办分页、待审计数、当前待审、历史；保留未知status值的原查询行为 | [HTTP实施](http-implementation.md) |
| R6.4 新表迁移 | 九列、主键、两非唯一索引；从v5升级，不加外键或唯一pending约束 | [应用与迁移实施](app-migration-implementation.md) |
| R6.5 三路索引触发 | 继续复用RAG、Search、KG，只改变原版要求改变的调用时机 | [完整链路映射](pipeline-verification-mapping.md) |
| R6.6 HTTP和装配 | 九个新增操作、旧七个操作、DTO与错误响应、配置和生命周期 | HTTP与应用实施记录 |

这是一份原行为的解释，不是理想工作流的重新设计。例如，原版允许归档文档调用 publish 绕过审核；开审时编辑已发布正文也不会立刻更新索引。这些分支都保留并有运行证据。后续检索、问答、用户与权限仍按后续版本推进。

## 二、文件树：按一次请求的职责阅读

下图以 v5 main 为基准，`+` 表示新增，`~` 表示修改；完整路径清单以本版 Git 差异为准。

```text
src/knowledge_hub/
├─ app/
│  ├─ reviews.py                     + 审核用例装配，共用PG/ID/时钟/publisher
│  ├─ factory.py / lifespan.py       ~ 注册路由和应用状态，资源仍由生命周期管理
│  └─ error_handlers.py / transport.py ~ 原400/404/500与JSON→URI→DTO顺序
├─ core/
│  ├─ config.py                     ~ 精确字符串false配置规则
│  └─ text.py                       ~ 原UTF8纯函数公共入口，旧导入仍可用
├─ modules/reviews/
│  ├─ models.py / storage_models.py + 审核记录、仓储协议和SQLAlchemy表映射
│  ├─ store.py                      + PostgreSQL查询、TypeORM保存语义适配
│  ├─ service.py / errors.py         + 提审/决策/查询与原业务错误
│  └─ router.py / schemas.py         + FastAPI接口和原DTO/响应契约
├─ modules/documents/
│  ├─ workflow.py                   + 状态检查与原安全投递规则
│  ├─ service.py                    ~ 按审核配置组合保存、正文读取和索引投递
│  ├─ store.py / writes.py           ~ 元数据端口、旧CRUD中的窄前置接点
│  ├─ models.py / errors.py          ~ 待审状态、原始状态视图与跨模块协议
│  ├─ router.py / schemas.py / transport.py ~ 新动作、status值与参数解码
│  └─ repositories.py / storage_models.py ~ 显式raw状态读取，旧严格读取保留
└─ modules/ingestion/service.py      ~ 上传仍创建草稿，传入同一配置与publisher

migrations/versions/0002_document_reviews.py + 审核表与索引
migrations/env.py                           ~ 无版本业务表保护覆盖新表
scripts/legacy_v6/                           + 固定原版采证，不是生产运行依赖
tests/fixtures/contracts/v6/                 + 原HTTP/SQL/消息/图与绑定manifest
tests/{unit,integration,contract,e2e}/        + 分层回放和真实服务验证
docs/versions/v6/                            + 规格、先行映射、实施与验证记录
```

FastAPI 的 router 负责把路径、查询和 JSON 变成用例参数；service 决定先执行哪一项业务操作；store 处理数据库。`ReviewService` 通过文档元数据协议读写文档，不穿透到旧 CRUD 的 journal 或正文修改逻辑。这个边界让“独立审核保存”和“已接受的旧CRUD恢复”各自保留原有规则。

## 三、每项需求的发起、流转与结束

### R6.1/R6.2：提交与决策

对草稿107调用发布时，文档用例读取当前状态，再委托审核用例提审。审核用例先找现有待审记录，保存新审核，再把文档改为3。原版没有唯一约束或加锁，所以普通并发可能产生多个待审记录；移植没有消除这种竞争。

```mermaid
flowchart TD
  A[POST 提审 或默认 PUT 发布] --> B[FastAPI 路由与原DTO规则]
  B --> C[Document/Review service 读取PG元数据]
  C --> D{状态允许且无现有pending}
  D -->|否| E[原400或404响应]
  D -->|是| F[独立保存Review pending]
  F --> G[独立保存Document status3]
  G --> H{提交前是Published}
  H -->|是| I[三路DELETE投递]
  H -->|否| J[不投消息]
  I --> K[返回文档元数据或发布详情]
  J --> K
  F -->|后续保存失败| L[已存审核保留 返回500]
```

批准先确认审核仍待处理，保存批准结果，再读取未删除文档，保存发布状态和新的发布时间，读 Mongo 正文，最后发送三路 INDEX。若审核对应文档已经删除，保存后的审核结果仍然存在，然后返回404。驳回先按 JavaScript trim 规则检查意见，再保存驳回结果并把文档设成草稿；它不恢复 beforeStatus，也不清空原发布时间。

```mermaid
flowchart LR
  A[POST approve/reject] --> B[校验意见与待处理审核]
  B --> C[PG独立保存审核结果]
  C --> D[查未删除文档]
  D -->|不存在| E[404 审核结果已保留]
  D -->|批准| F[PG保存Published及发布时间]
  F --> G[Mongo读取正文]
  G --> H[三路INDEX 然后返回元数据]
  D -->|驳回| I[PG保存Draft 无消息 返回元数据]
```

安全投递捕获普通消息异常，所以投递失败不会撤销已经保存的状态。HTTP 等待投递调用结束，但不等待下游索引完成。Search 使用消息中的快照，RAG/KG 按ID重新读取正文；三路仍由同一个应用进程中的消费者处理。

### R6.1/R6.5：修改、归档与删除的顺序

待审时，传入 title 或 content 即被拒绝，包含显式 null；其他元数据仍可改。PATCH 改状态只允许同值或 Published→Draft。只改元数据时先保存 PostgreSQL，再读 Mongo 正文生成响应；不能为了复用旧详情读取而提前访问 Mongo，改变失败时已经落库的状态。

归档和保存草稿都只允许从 Published 发起：保存2或0后，投递三路 DELETE。删除则不同：读取文档后，如果原状态为Published，先投三路 DELETE，再进入原软删除操作。因此删除后续失败时，索引清理可能已经启动。旧CRUD已有的日志、CAS与恢复仍保留，但恢复扫描不会重发本次请求的消息钩子。

```mermaid
flowchart TD
  A[PATCH] --> B[状态与字段检查]
  B --> C[原CRUD journal/CAS与必要正文写入]
  C --> D[PG保存完成]
  D --> E[无新正文时读取Mongo]
  E --> F{状态/开关/内容变化}
  F -->|Published离开1| G[三路DELETE]
  F -->|免审且Published正文变化| H[三路INDEX]
  F -->|其他| I[无消息]
  J[DELETE] --> K[读原状态]
  K -->|Published| L[先投三路DELETE]
  L --> M[旧双库软删除与恢复机制]
  K -->|其他状态| M
```

### R6.3/R6.4/R6.6：查询、表结构和应用运行

审核列表先查当前页，只有原 TypeORM 规则需要时再 COUNT。未知非空status值表示不筛选，不应被新的枚举校验改成400。历史记录没有文档删除过滤；因此删除文档后仍能查询其审核历史。无当前审核返回200空body，数量返回 `text/html` 数字，不能统一包装为 JSON 对象。

审核表没有外键、结果CHECK或唯一pending。Alembic只显式升级；启动不会接管无迁移版本的业务表。配置由 Settings 读取，但审核开关需要保留原字符串比较语义：直接传 Python `False` 并不等同环境字符串 `false`。装配层共用已有 PostgreSQL、雪花ID、时钟和publisher，关闭时仍由原资源生命周期释放。

## 四、验证与当前边界

原版完整链路两配置共35步、53条消息；Python首次逐步回放3项通过，比较HTTP全部字段、PG/Mongo/审核行、时间与ID对应、消息属性、双ES与Neo4j，以及合成Chat请求。原失败采证与后续有效采证分开保留。文档范围独立247项、审核旧冻结范围独立142项、根配置/迁移/接线独立45项等是各自的限定验证，不能相加当成一次完整套件。

完整HTTP回放发现的 PostgreSQL generic plan 非法BIGINT校验偏差，已按原80读与7并发写补证修复并通过限定独审。正式CLI002已用当前比较器指纹再次通过默认19步/18消息与上传附件实测，CLI001历史成功保留，见[CLI记录](cli-verification.md)。Windows完整003为2964 passed/0 skipped/93.49%/984.76秒；其后历史helper两处比较修正另有4项真实回放通过，CLI143文件指纹未变。完整001/002的失败和修正依据继续保留，不能把不同时间的结果相加。

实现`50a04a80ef899ff56cc006285ce96b229b1bccb2`已提交推送；对应[Linux CI46798694652](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46798694652)完整2964项通过、0跳过、覆盖94.05%、226.33秒，已覆盖最新历史helper。Ruff466、strict mypy186、uv90包锁、源码/Linux wheel构建和隔离服务关闭全部成功；旧版回归、原差分与独审均通过，未关闭问题为0。源码包003为1750文件，Windows wheel176文件、130份生产Python和41份原许可字节审计通过，完整hash见[验收记录](acceptance.md)。本版已accepted，最后资料CI将重新构建更新后的文档；通过后按Issue11/PR12流程合并、同步main/v6并保护用户资料，再从更新main进入v7。
