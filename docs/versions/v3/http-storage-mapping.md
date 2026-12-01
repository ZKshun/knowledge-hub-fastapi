# v3 发布 HTTP 与存储映射

日期：2026-12-01。阶段：先行映射已提交，当前实现验证中。关联 [Issue #5](https://github.com/ZKshun/knowledge-hub-fastapi/issues/5)。本文保留原版到Python的职责与初始签名设计，后续实测补证和窄范围修订追加于下方；实际验证状态见[验收记录](acceptance.md)，映射本身不等于验收。

**这是移植不是重写，不许顺便优化。先映射再写代码；不确定先查原版。** 本版不新增 Outbox、消息恢复表或发布补偿，不给原 CREATE/PATCH/DELETE/上传附加索引副作用。历史文档中“v3 增加 Outbox”等预设不作为本版实现依据；以最新用户要求及本版固定源映射为准。

## 1. 固定来源与现有代码基线

| 项目 | 固定依据 |
| --- | --- |
| 原版 v2 | `4e4610079bf9fe43d7ee3bf9e2765996556a91e1` |
| 原版 v3 | `96707be645ed649dbf306b2c8585016dbb4f7ebc`；原仓库本地 `origin/v3` 与 `v3` 相同 |
| Python 起点 | 已合并 v2 的 main `4470019085ff7a713eb7d89c6b75994b6db0c7a2`；本文件开始时已核对活动分支为 v3 |
| 原版读取方式 | `git show 96707be645ed649dbf306b2c8585016dbb4f7ebc:<路径>`；行号指固定 Git 对象，不能拿后期 main 文件替代 |
| Python 读取方式 | 实读该 main 基线的 `documents` 模型、service/router/store/repositories/writes、HTTP 适配和 app 生命周期 |
| 先行映射时状态（历史） | 当时仅静态盘点，尚无原版运行证据；此后已采集HTTP/双库/MQ证据并实现回放，实际范围见[验收记录](acceptance.md) |

源 v3 的实际文档 API 增量只有 `PUT /documents/:id/publish`。DTO 目录 tree 保持 `4d26879438ab27fa3434b658db506f10d8d107d7`；PG entity、Mongo schema、两份初始化脚本没有变化。发布复用既有 `status`、`publish_time` 和正文关联，不新增业务列、Mongo 字段或迁移。

## 2. 原版规则到 Python 现有职责

以下 Python 路径均相对 `src/knowledge_hub/`；第二列行号固定于上述 Python 起点，是先行映射的历史基线。“新增”描述相对此起点的变化，现已实现；第三列及下文签名按后续原版补证校正。

| 原版证据与行为 | Python起点（历史） | 已实现落点与约束 |
| --- | --- | --- |
| `src/document/document.controller.ts:23,56–60`：PUT `/documents/:id/publish`；只绑定字符串 id，没有 PublishDto/Body/审核/鉴权 guard | `modules/documents/router.py:57–65,89–114` 已统一路由、服务注入、响应适配 | 新增 `@router.put('/{document_id}/publish', status_code=200)`；字符串 ID 仍经 `DocumentId` 传入，不增加数值 path 验证、body schema 或任务响应 |
| `document.service.ts:279–284`：PG 查 `{id,deleted:false}`；不存在抛 `Document ${id} not found` | `repositories.py:31–38` 同一 PG 选择器；`errors.py:5–8`、`app/error_handlers.py:27–36` 已有对应 404 | 复用 ID 绑定和不存在错误；保持非法 BIGINT 由 PG 决定，不能先 `int()`/strip 再查 |
| `document.service.ts:286–292`：只有 0/1 可发布，其他 status 抛 `当前文档状态不允许发布` | `models.py:14–17` 已有三个状态；`InvalidDocumentChange` 当前默认走 500 | 新增发布专属 `DocumentPublishNotAllowed`，在 HTTP error handler 映射 400、字符串 message；不改变旧 PATCH 错误语义 |
| `document.service.ts:294–296`：设置 Published、取新的 publishTime、PG save | `Document` 是 frozen dataclass，包含 status/publish_time/updated_at（`models.py:20–44`）；`service.py:23–49,52–86` 是 create/update 用例 | service 用纯 callback 形成目标 metadata，store 独立完成 PG 提交；重复发布也重新取 publishTime，不能使用 PATCH 中“只在状态变化时设时间”的条件 |
| `document.service.ts:298–301`：PG save 返回后，按保存实体的 contentId 查 Mongo；查无结果为空正文 | `store.get():49–58` 会先读 PG 再读 Mongo；`ContentRepository.get():105–125` 会构造完整 ContentSnapshot | 新 publish store 方法必须提交后仅查询该 saved.content_id；不能调用 `store.get()` 二次读取 PG，也不能要求正文无关字段齐全才能读 content，坏记录细节先采源证据 |
| `document.service.ts:303–311`：仅 MQ afterPublish 包在 catch 中，失败不回滚 | 当前 documents service 没有事件依赖 | 新 publish 用例在 store 返回后调用注入 publisher；仅捕获 publisher 普通异常并记录，不包住 PG/Mongo，也不调用 v1 RecoveryService |
| `document.service.ts:313–314`：返回 saved metadata 加 `content ?? ''`，无任务状态 | `models.py:47–50` 的 DocumentDetail；`schemas.py:227–262,325–326` 的完整响应、camelCase、毫秒时间、字符串 ID | 发布返回 PublishedDocumentDetail，由 published_document_response构造响应；既有CRUD仍用DocumentDetail/document_response。不新增 taskId/indexed/chunks 等 HTTP 字段；异常Mongo/BSON内容按下方原版补证转换 |
| `src/mq/document-pipeline.publisher.ts:20–36`：afterPublish 实际只使用 document.id，生成 UUID 后投递 BY_DOC_IDS | 当前没有 publisher port | documents 依赖小协议 `after_publish(document_id)`；具体消息与 RabbitMQ 交给 worker/integration。HTTP 不生成内容快照，不等待 ES 完成 |
| `src/app.module.ts:9–17` 与 `src/mq/mq.module.ts:7–15`：应用级共享 provider | `app/lifespan.py:36–65` 已由 AsyncExitStack 管理数据库、共享服务和 RustFS | lifespan 创建/注入新管线与 publisher，关闭也由生命周期管理；不在 route/import 中连 MQ，不每次请求创建客户端 |

### 不可直接复用的现有写路径

`PostgresMongoDocumentStore.mutate()`（`store.py:38–41`）进入 `WriteCoordinator.mutate()`（`writes.py:162–169`）。其 `MutationWriter.run()` 在 `writes.py:109–124` **先读取 Mongo**、构造 mutation、prepare journal，再执行写入；失败可能经 `recover_one()` 补偿（`126–129`）。即使本次只改 status，走该路径也改变原发布的 PG→Mongo 顺序和失败后的持久状态。

`get_document()`/`store.get()` 同样不能作为发布前的通用“读取详情”：它们会在状态校验及 PG 提交前读取 Mongo。发布必须有独立操作，但保持旧 CREATE/PATCH/DELETE 的既有写入与恢复路径。

## 3. 最小接口扩展（现行签名）

在现有 `modules/documents/models.py` 增加 publisher 协议，并给现有 DocumentStore 增加一个操作；不为本动作建立通用事件总线、第二套文档实体或发布 body DTO：

```python
class DocumentPipelinePublisher(Protocol):
    async def after_publish(self, document_id: DocumentId) -> None: ...


class DocumentStore(Protocol):
    # 保留已有 get/page/create/mutate/soft_delete。
    async def publish(
        self,
        document_id: DocumentId,
        transform: Callable[[Document], Document],
    ) -> PublishedDocumentDetail: ...
```

`publish()` 是“PG 发布后读取正文”的一次存储操作，明确不等于跨库 mutation。`transform` 只接受 PG metadata，不接受正文、MQ 客户端或 ORM 对象；它在 PG 读取之后、保存之前同步执行。

在现有 `modules/documents/service.py` 新增：

```python
async def publish_document(
    document_id: DocumentId,
    *,
    store: DocumentStore,
    publisher: DocumentPipelinePublisher,
    clock: Clock,
) -> PublishedDocumentDetail: ...
```

服务内的 callback 校验可发布状态并形成 Published metadata；`store.publish()` 完成 PG→Mongo；随后在独立 try/catch 中 `await publisher.after_publish(detail.document.id)`，最后返回同一个 detail。不得在投递后重新读取 metadata 来生成响应。

最小装配变化：

- `DocumentServices`（当前 `router.py:34–38`）增加 `publisher: DocumentPipelinePublisher`；既有 store/ids/clock 保留，旧动作仍只传原依赖。
- `create_app()` 已提供可选 keyword-only `document_publisher: DocumentPipelinePublisher | None = None` 和 `document_reader: DocumentReader | None = None`，转交 `application_lifespan()`，用于明确注入与隔离验证。生产未注入时创建真实实现，不能静默选择 no-op。
- publisher port 只暴露投递动作；客户端 initialize/close、consumer 注册和 Embedding/ES 装配仍由 app 与各适配器负责。注入 producer 不自动表示整条 consumer 管线停用；测试隔离必须显式配置对应依赖。
- `DocumentPublishNotAllowed(ApplicationError)` 固定消息为 `当前文档状态不允许发布`；新增一个 400 映射分支即可，不复用现有 500 的 `InvalidDocumentChange`，也不借用 ingestion 的 UploadError。

### PG / Mongo 适配的必要约束

1. PG 查询使用现有 `bigint_parameter`，保持 `{id,deleted:false}` 及 canonical 字符串 ID；不存在时保留请求 id 对应的原错误文案。
2. 原 SQL status **任何非 0/1 值**都应进入源版的 400 分支。现有 `storage_models.to_document():162` 会先 `DocumentStatus(row.status)`，raw status=9 等将 ValueError→500；新发布路径须在该转换前保留/检查原 status，不能修改旧全局 mapper 使其他入口行为顺便改变。具体窄适配先以原 v3 raw-state 录制确认。
3. PG 状态与 publishTime 必须 commit 成功后才开始 Mongo 网络查询；SQL 事务在 Mongo/MQ 期间不悬挂。publish路径不继承v1文档锁或pending门禁；不新增publish journal、operation kind、Outbox或恢复记录。旧CRUD的锁与恢复机制保留在原路径。
4. publishTime 取原 JS Date 的毫秒精度。`Clock` 已可注入，创建/修改已有毫秒截断示例（`service.py:41,75–78`）。updatedAt 应复现原 TypeORM save 行为，须以真实 SQL/HTTP 时刻证据确认；不宣称重复请求时刻必须严格递增，也不把注入固定时钟的同毫秒调用强制改成新时间。
5. 存储返回的是本次 saved metadata 加其 content_id 指向的正文。Mongo 选择器为 `{_id:ObjectId(contentId), deleted:false}`；正常无记录返回空正文，Mongo 查询失败原样向上抛。除定位/过滤逻辑外，现有 ContentSnapshot 对 version/summary/timestamps 等完整字段的要求不能未经证据强加到发布正文读取。
6. 元数据未提供的新字段、wordCount、updateBy、正文内容/version/timestamps、RustFS 对象均不因 publish 改写。正常 PG 已提交后遇到 Mongo/MQ 异常、连接中断或取消，不添加发布回滚、Mongo 补偿或后台重投；取消的精确可观察边界需另做原版/新实现证据。

管线消费另需一个**公开、只读 reader**，由管线 models 定义小协议、documents 适配器实现。原 `pipeline.orchestrator.ts:108–121` 按消息 IDs 重读 PG/Mongo，只筛 deleted，不筛 Published；其 `content ?? ''` 不能自动替换成全量 ContentSnapshot 校验。这个 reader 不复用带 pending/lock 的 `store.get()`，不新增锁或 pending 检查；实际适配为`documents/pipeline_reader.py::PostgresMongoDocumentReader`，实现`DocumentReader`协议；正常ID协议为`get_document(document_id: DocumentId) -> PipelineDocument | None`，适配入口接收`JsonValue`以保留原消息异常ID的PG行为。本文件的 publish store 扩展不替代该 reader。

## 4. 请求发起、提交与结束

```mermaid
sequenceDiagram
    participant H as PUT /documents/{id}/publish
    participant U as publish_document
    participant S as DocumentStore.publish
    participant P as PostgreSQL
    participant M as MongoDB
    participant Q as publisher / RabbitMQ
    H->>U: DocumentId + store/publisher/clock
    U->>S: publish(id, transform)
    S->>P: SELECT 非删除 metadata
    P-->>S: 当前行
    S->>S: 可发布校验；形成新 status/publishTime
    S->>P: 保存并 COMMIT
    P-->>S: saved metadata
    S->>M: 按 saved.contentId 查询非删除正文
    M-->>S: content 或无记录
    S-->>U: saved metadata + content/空串
    U->>Q: await after_publish(saved.id)
    Q-->>U: 完成、跳过或失败（仅此阶段容错）
    U-->>H: 原 detail，HTTP 200
    Note over P,Q: Mongo 失败时 PG 已提交；不进入 MQ。MQ 失败不撤销发布。
```

| 结束分支 | HTTP / 副作用目标 | 原版证据 |
| --- | --- | --- |
| 不存在 / 已删除 | 404；无 PG 更新、Mongo 查询、MQ | `document.service.ts:279–284` |
| Archived 或其他不可发布原始 status | 400 原字符串；无写入/投递 | `286–292` |
| PG 查询/保存失败 | 错误向上传播；没有后续 Mongo/MQ；不凭异常推断提交是否已发生 | `279–300` |
| PG 成功、Mongo 查询失败 | 请求错误；保留 PG 已发布及时间；不投 MQ | `294–305` |
| Mongo 正文不存在 / deleted | 正常空正文；仍然尝试投递，发布成功 | `298–305,314` |
| MQ disabled / publish 返回 false | HTTP 成功；原 publisher 只记录失败日志 | `mq/rabbitmq.service.ts:139–159`；`document-pipeline.publisher.ts:32–39` |
| publisher 普通异常 | HTTP 成功，保留已发布；不重投 | `document.service.ts:303–314` |
| 索引稍后失败 | 不追改已返回 HTTP；ack/nack 等由管线源码映射决定 | `mq/document-pipeline.consumer.ts:29–34` |

上表先由源码规定测试目标；后续HTTP精确字节及故障后存储观测的实际覆盖见[验收记录](acceptance.md)及发布fixtures，不由本表推断所有故障时序均已验证。

## 5. 旧接口、传输与生命周期边界

### 原入口的副作用保持

| 旧入口 | v3 原源码事实 | Python 约束 |
| --- | --- | --- |
| POST `/documents`，包括 status=1 | create 未改；保存后直接返回，未调用 afterPublish（`document.service.ts:60–109`） | 不在 `create_document` 或 store.create 全局挂事件 |
| PATCH `/documents/:id` 改状态/正文 | update 未改；唯一 afterPublish 调用位于新 publish（`document.service.ts:305`） | 不在 `update_document`、mutate 或 journal completed 时投递 |
| DELETE `/documents/:id` | 原软删 PG/Mongo，未删除 ES（`document.service.ts:321–335`） | 保留旧双库删除/恢复，不增加索引清理或消息 |
| POST `/documents/upload/parse` | 仍调用 create(status=Draft)（`document.service.ts:393–404`） | 不自动发布；RustFS 原文件/图片、fileUrl 及失败对象保留均沿用 v2 |
| GET /列表 | 原逻辑未变 | 不添加索引状态或管线任务字段 |

### HTTP 适配

- 发布结果使用 `PublishedDocumentResponse`及`published_document_response`，状态码200；正常字符串正文保留既有响应外形，BSON正文按下方补证转换。没有requestBody DTO；已解析body不参与状态更新，未知JSON属性不因PublishDto白名单被拒绝。
- “没有 body 参数”不等于绕过全局 HTTP body parser。现有 `app/body_reader.py:84–107` 仍会对带 JSON/form body 的请求做解码和格式检查；不把 PUT publish 加入要求文档 body 的 `document_requires_body()`。
- `documents/transport.py:4–14` 当前只规范化 documents 段、尾斜杠和 upload/parse 静态路径。发布静态 suffix 的大小写与尾斜杠必须采原 Express HTTP 后对齐；若增加规范化，只处理已识别路由静态部分，不能 lower 文档 ID 或整个路径。
- 正常 400/404 沿用现有 legacy error envelope；SQL/Mongo 未预期异常沿用脱敏 500，不将私有连接/正文内容放入 HTTP 或普通日志。源业务错误字符串与 framework transport 错误分别取证。

### 生命周期

当前 `app/lifespan.py:36–65` 创建共享双库/store、DocumentServices、RustFS/IngestionServices；`factory.py:16–35` 只装配应用。v3 在这条资源链中加入 publisher 与管线客户端，不在 documents service 管理连接。

必须保留原版启动差异：Embedding provider 无条件构造，三种 API key 全缺会抛错（`src/pipeline/embedding.service.ts:37–45`）；MQ enabled 时连接/拓扑就绪失败会 close 并重新抛出，阻断启动（`src/mq/rabbitmq.service.ts:83–104`）；ES health/ensure-index 失败捕获后 es=null，后续写入跳过（`src/pipeline/vector-index.service.ts:43–53`），但 Client 构造在该 try 之外（`L42`）。不能因为 v2 RustFS 初始化是后台 best-effort，就把新 MQ 初始化也改成后台忽略失败。

资源成功构造后及时登记现有 AsyncExitStack 的退出动作；部分启动失败清理已拥有客户端，consumer 退出后释放其使用的存储资源。创建/关闭的具体适配器签名在管线映射中确定；本文件不引入与原业务不同的自动恢复或新服务开关。

## 6. 先行采证清单与结果入口

下列为先行映射阶段的采证清单。此后已归档原版观测、实现及限定复审，逐项实际范围见[验收记录](acceptance.md)和下方补证；清单本身不表示每种输入、取消时序或网络调度均已穷尽。

- 固定 v3 真 HTTP：Draft、Published 重复发布、Archived、raw SQL 未知 status、不存在/已删/非法 BIGINT、空/额外/无效 body、路由大小写/尾斜杠、精确响应时间和完整字段。
- 双库存储顺序：PG 保存失败不查 Mongo、不投 MQ；Mongo 失败发生在 PG commit 之后且不补偿；无正文/正文 deleted/缺字段或异常类型分别录制，避免全量 ContentSnapshot 或响应模型引入额外错误。
- 投递顺序：仅新 publish 一次调用 publisher；禁用/返回 false/异常仍发布成功；不将 SDK 等待超时或“已入队”解释为索引完成。
- 旧行为回归：create(status=1)、PATCH 为 Published/Archived、DELETE、上传草稿不产生新 MQ/ES 副作用；既有 v1 操作日志与恢复协议保持。
- 生命周期：缺 key、MQ 连接超时/拓扑失败、ES 不可用、部分启动释放、关闭/取消边界；测试通过显式注入与隔离服务完成，不访问真实外部凭证或模型。

实现已依原版录制落实上述扩展；对于归档范围以外的时刻、原始SQL状态、异常Mongo记录和SDK等待细节，仍须先查源/采样，不能用新的统一一致性方案代替。

## 原运行补充：发布正文的 BSON → JSON（2026-12-01）

独立审查以真实Mongo写入17种合成正文，再请求未修改的原`PUT publish`，全部返回200。证据`tests/fixtures/contracts/v3/publish/bson-values.json`。原Mongoose9.7.4的lean结果保留BSON7.3.1对象，Express JSON.stringify再调用对象toJSON；Python不能先以仅JSON类型的Pydantic union拒绝这些值。最小映射是新增`documents/publication_content.py`在**发布响应**构建时递归适配，保持reader原始非字符串值和旧CRUD响应不变。

| 原Mongo值 | 原发布JSON / Python响应转换 |
| --- | --- |
| 非有限double（含嵌套） | null |
| Date / ObjectId / Decimal128 / Binary | UTC毫秒ISO / 十六进制字符串 / {$numberDecimal:字符串} / base64字符串 |
| Int64 | BSON7.3.1默认promoteLongs在闭区间[-2^53,2^53]转number；其余为signed32 high/low与unsigned:false |
| Regex / MinKey / MaxKey | {} |
| Timestamp | {$timestamp: 无符号64位十进制字符串} |
| Code / Code+scope | {code:字符串} / {code:字符串,scope:递归值} |
| DBRef | $ref/$id/可选$db及附加字段递归序列化 |

来源固定`bson7.3.1/lib/bson.cjs`的toJSON、deserializeObject的promoteLongs与JS_INT_MIN/MAX；不将这些异常正文转换成可分块文本。源consumer对非字符串trim失败仍逐文档捕获。原有32HTTP/33reader及新增17BSON记录都保留，不替换既有golden。

独立审查补证：可存储的 BSON Date `253402300800000ms` 原 publish 返回200及`+010000-01-01T00:00:00.000Z`；`8640000000000001ms`返回200及null。Python默认datetime解码在查询阶段抛InvalidBSON，两个真实双库RED。最小新增映射：只在`store.publish`和管线reader的Mongo查询派生`DatetimeConversion.DATETIME_AUTO` codec，正常日期仍为datetime，越界日期保留DatetimeMS；`publication_content`按源BSON→JS Date的±8640000000000000ms范围及扩展年份格式输出。旧CRUD collection/codec保持不变；管线读取的日期仍是非字符串，不转换为可索引文本。修复前独立报告与三项差异保留，新增证据单独归档。
