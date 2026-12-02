# v6 原版 → Python 总映射

2026-12-01。**这是移植，不重写、不顺便优化；先映射再代码；疑问先查原项目。** 固定源 `95917a30f695cb8df97e1f7f0060aeba033b50ab`，Python 起点 main `97f4d5807c079c1028277f40914a3c4738c011ca`。[规格](spec.md)、[契约](../../contracts/v6.md)、[计划](../../superpowers/plans/2026-12-01-v6.md)。本表及专题先于代码提交；后续原R、限定验证与独审已完成，整版门禁进行中，实际证据见[验收记录](acceptance.md)。

## 固定树与落点

v5 tree `536d29aec63b47da852e9c3c4dce034993196784` → v6 tree `b1d0c897f8768fddad751dc7da6dc9b9552c06a2`，14路径、882增/82删；其中 `.DS_Store` 仅盘点、不读取复制。13文本为下表业务/装配/说明。`package.json`、`pnpm-lock.yaml`、`docker-compose.yml` 与 v5 字节相同；pipeline tree `296790f553db53a1799289ed42069e0ef40b79b8`、mq tree `80a6f03f1a69e71a750c67949c92b91b42241bbf` 不变。不会因升级框架新增依赖或改旧管线。

Python 模块路径以下相对 `src/knowledge_hub`；新增文件按功能聚合，不按行数拆分。候选签名在原证据收敛前可修正映射，但必须先修表再写对应实现。

| 原路径 | Python 落点 | 行为与证据出口 |
| --- | --- | --- |
| `src/document/document-status.ts`，entity 状态重导出 | `modules/documents/models.py` 与局部状态用例 | 四状态与显式允许集合；raw DB status 不先被 enum 抛错遮住原业务分支；R6.1 |
| `src/document/document.service.ts` | `modules/documents/service.py`、`store.py`、`writes.py`，必要 `workflow.py` | 创建/发布/PATCH/删除及新增归档/草稿，逐操作读写与三消息触发；[流程映射](document-flow-mapping.md) |
| `src/document/document-review.service.ts` | `modules/reviews/service.py`、`store.py`、`models.py` | 审核用例/PG仓储/数据接口；分步独立提交、列表/当前/历史/计数；[审核映射](review-persistence-mapping.md) |
| `src/document/entities/document-review.entity.ts` 与 `init-scripts/postgresql/init.sql` | `modules/reviews/storage_models.py`，`migrations/versions/0002_document_reviews.py` | 原9列/两索引（含非唯一部分索引），不加外键/唯一pending/结果CHECK；已有v1表不重建；R6.4 |
| `src/document/document.controller.ts` | `modules/documents/router.py` 与 `modules/reviews/router.py` | 新9操作；review路由先于动态详情挂载；POST默认201、元数据返回与空/数字响应；[HTTP映射](http-dto-mapping.md) |
| `src/document/dto/review.dto.ts`，`create-document.dto.ts` | `modules/reviews/schemas.py`、`modules/documents/schemas.py` | 可选字符串、JS Number、未知字段/错误顺序、四enum标签不提前转值；R6.3/R6.6 |
| `src/document/document.module.ts`、`src/app.module.ts` | `app/factory.py`、`app/lifespan.py`，`DocumentServices` 装配 | Review依赖同PG、IDs、Clock、publisher，注册新entity/路由，资源不重复建；不开新worker |
| service中配置读取、`.env.example` | `core/config.py`、`.env.example`、README | 新DOCUMENT_REQUIRE_APPROVAL精确'false'规则；示例注明源未声明、实际默认开启；不作泛bool转换 |
| `curl-document-status.md` | v6契约及正式CLI记录 | 仅场景线索，冲突时以固定执行源码/原运行为准；不能据注释禁止Archived正文或补身份认证 |
| 未改的Nest/Express ValidationPipe与ORM锁定依赖 | 既有 `documents/transport.py`、`app/body_reader.py`、错误响应及窄路由识别 | 保留body解析先后、根类型、JSON/表单、HEAD/路由大小写；原依赖文件hash与R互证，不重写全传输层 |

## 共享接口与旧恢复边界

1. 新状态/审核用例需分开的 `get_metadata(document_id) -> Document | None`、`save_metadata(current, target) -> Document`、`load_publication_content(content_id) -> JsonValue`。前两项只读/写PG，最后才读Mongo；每次save独立提交。保留原 TypeORM save 重读、全实体diff及DB updatedAt规则，可窄复用已验收 `_save_publication`。不调用会读Mongo/取锁/查pending的 `store.get`。
2. 新元数据读取保留原 smallint，即使是未知状态也先走业务检查；不能在 `DocumentStatus(...)` 提前500。既有 CRUD 原有转换/恢复行为不能因此悄悄改变。实际最小类型表达与原probe一起确认。
3. `reviews.models.ReviewStore` 是只负责审核记录的Protocol：find pending/by id、insert/save、page/current/history/count；`reviews.store.PostgresReviewStore`为具体适配。用例接同一IDs/Clock及文档元数据端口；不共享跨save事务，不包装review+document原子性，不新增重试。审核文本需要相同Node UTF8替换，现有`node_utf8_string`纯函数公开到`core.text`，旧storage_models路径显式重导出，算法/旧调用不变。
4. 按已接受架构使用 `modules/reviews`；`ReviewServices` 独立注入审核路由，`DocumentServices` 增最小提审依赖和 require_approval 配置；root统一接factory/lifespan，避免owner并改。`app/reviews.py`可聚合装配和明确未配置的ReviewStore适配：自定义文档store场景需显式注入审核store，否则审核动作抛未配置错误，不偷偷打开默认PG或返回空成功。审核组合documents的公开元数据端口，documents只需最小submit端口，避免互相导入具体service。状态/正文规则仍属documents，审核DTO/表/仓储属reviews，不放通用pipeline或技术HTTP层。
5. 旧 CRUD 保留 D011/D019–D025 的锁、pending、CAS、journal及恢复。必要扩展仅让 v6 状态检查在首Mongo前、DELETE的本次 `before_delete(metadata)` callback在Mongo快照/prepare前执行一次；恢复服务不保存/调用此callback。
6. metadata-only PATCH须保留原PG保存→Mongo读取→消息顺序；涉及正文/摘要Mongo变更的旧流程仍保持恢复。最终正文可能是raw BSON值，沿既有publication内容视图/codec，不强塞 `DocumentDetail.content: str` 或先转换后投消息。具体拆分见[流程映射](document-flow-mapping.md)，原probe先证明触发分类和失败时刻；不能借此取消全部journal或新增审核补偿。
7. 全部 INDEX/DELETE 复用 v5 publisher，无新wire/consumer类型。日志/错误以源为准，普通投递失败被原safe函数捕获；不能把已返回改为报MQ错，也不能在故障恢复重新投递。

## 证据与职责

- S：固定v6业务源码；D：同锁TypeORM/Nest/Express/class-validator依赖分析；R：固定v6原构建与运行。专题hash表区分Git blob字节与之后导出CRLF，绝不悄悄改原golden。
- A：审核持久化映射/源probe/局部数据与用例；B：HTTP/DTO映射/源HTTP证据/专属schema路由；C：文档状态、CRUD必要边界与hook映射/源probe；root：共享models/config/app/migration/依赖/CI/E2E/CLI与聚合资料。实施前另确认文件所有权，不能越界并写。
- 正式映射独立审查并提交推送后，才导出固定v6/原锁构建/建立隔离PG-Mongo及Rabbit vhost，模型只用回环合成服务；原仓库/个人资料/其他项目资源不动。
- 原验证矩阵详见三个专题；新匿名fixtures放 `tests/fixtures/contracts/v6/`，采集器 `scripts/legacy_v6/`。真实PG/Mongo/MQ和受控顺序探针互补；全链路另接RustFS/ES/Neo4j，不能用fake替代集成。
- v1–v5 fixture保持原字节；被v6业务明确改变的现行测试需以v6原证据更新或显式旧配置隔离，不能过滤差异使旧golden伪通过。
