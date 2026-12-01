# v5 原版 → Python 总映射

日期：2026-12-01。**先映射后代码；这是移植，不重写、不顺便优化；疑问先查原项目。** 本稿已先行提交为实施依据；分层原证据、Python实现及独审完成，整版门禁见验收记录。固定源 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`，Python 分支起点 `da60d315e888c7ba800b0b0fda9c9bcc1d051889`。版本与验收边界见[规格](spec.md)。

## 两棵固定树的变化

相对固定 v4 `3199525bd11e7ea78de1c20217bb0b2ebab44420`：21 路径、832 增/16 删；16 文本、3 个 `.DS_Store`、2 个 PDF。只盘点后五项，不移植元数据或复制个人 PDF。无 controller/DTO/数据库实体/初始化/原 parser、storage、chunking、embedding、vector、search 行为修改；document service 仅注释改变。固定 v5 没有 `docs/kg-extraction-schema.md`，源码注释中的该路径不能用后期 main 文档补作依据。

| 固定原路径 | Python 落点 | 保留的行为/验证 | 详细依据 |
| --- | --- | --- | --- |
| `src/mq/document-pipeline.publisher.ts` | `workers/document_pipeline/publisher.py` | 既有两路后调用 KG；发布保存 ID、删除原请求 ID、三独立 UUID；Search 同步体在 async 函数内失败不阻止第三调用 | [发布/MQ](publish-mq-mapping.md) R5.1 |
| `src/mq/messages/pipeline.messages.ts`、`mq.constants.ts` | `workers/document_pipeline/topology.py` 与消费类型分支 | KG topic/durable exchange、queue、两个绑定；消息原字段；没有 BUILD_ALL 专用路由 | 同上 R5.2 |
| `src/mq/rabbitmq.service.ts` | `integrations/rabbitmq/models.py/client.py`（仅必要拓扑表达） | 三队列共用原 channel；原连接、confirm、ack/nack、重连不改 | 同上；真实 broker |
| `src/mq/document-pipeline.consumer.ts` | `workers/document_pipeline/consumer.py` | 第三注册，原 raw JSON、日志求值顺序、await dispatcher | 同上；坏输入和 callback trace |
| `src/pipeline/pipeline.orchestrator.ts` | `modules/pipeline/orchestrator.py`、`modules/documents/pipeline_reader.py` | KG 分支及 PG/Mongo 全发布读取；按 ID 不增状态过滤，重复 ID 保留；加载完才批建 | 同上 R5.3；真实双库证据 |
| `src/pipeline/types/pipeline.types.ts` | `modules/pipeline/models.py` | 归一后实体/关系/结果模型、最小 Extractor/GraphBuilder 协议；原 metadata/raw 值不过早强转 | [抽取](extraction-mapping.md)、[图谱](graph-mapping.md) |
| `src/pipeline/extraction.service.ts`、`kg-extraction.schema.ts` | `modules/pipeline/extraction.py` 及紧邻 schema；`integrations/llm/structured_chat.py` 窄技术适配 | 固定 prompt、两阶段验证、slice/normalize、配置与错误；业务 schema 不放通用 transport | [抽取映射](extraction-mapping.md) R5.4 |
| `src/pipeline/graph-build.service.ts` | `modules/pipeline/graph_build.py`；必要 `integrations/neo4j` 窄适配 | 七条原 Cypher/参数、原会话/错误、独立 driver 状态、应用 Clock 与 DB datetime 各保留 | [图谱映射](graph-mapping.md) R5.5 |
| `src/pipeline/pipeline.module.ts` | `app/pipeline.py`、既有 factory/lifespan 接入 | 构造 Extraction→Graph，注入 orchestrator；初始化/关闭并发与失败阶段先原 probe 后实现 | R5.6，见下文 |
| `.env.example` | `core/config.py`、`.env.example`、README | 原 KG/Neo4j 配置与默认；secret 不进入日志；不改既有 Embedding 优先级 | 三份专门映射 |
| `docker-compose.yml` | `deploy/compose.graph.test.yml`、CI 必要服务 | 独立原/Python Neo4j；固定实际 digest，真实查询；不挂源 volumes | R5.6；独立文件避免其他测试默认启动图服务 |
| `package.json`、`pnpm-lock.yaml` | `pyproject.toml`、`uv.lock`、许可清单 | Node neo4j-driver/core/bolt 6.2.0、zod4.4.3；Python SDK先核默认与真实协议再锁；不升级无关包 | 依赖原源/原 wire |
| `src/document/document.service.ts`（仅注释） | 既有文档用例不为本版改语义 | PUT/DELETE 旧 hook 不扩充；v1 恢复不触发发布 | v4 原契约及新三路证据 |

上述 Python 路径相对 `src/knowledge_hub`，不为文件行数分拆。实现发现实际文件名不同应在编码前更正映射；业务行为未知则补 S/D/R 证据，不自行优化。

## 共享内部接口

- `DocumentReader.get_document(document_id)` 保持；追加 `list_published_documents() -> list[PipelineDocument]`。PG 条件严格 `deleted=false,status=Published`、不指定 order，全部 PG 读完再逐项 Mongo；原空正文与 BSON 保留。实现放既有 reader 边界，不让 pipeline 访问 CRUD 私有 repository。
- `GraphBuilder.build_batch(docs: Sequence[PipelineDocument]) -> None`、`delete_for_document(document_id: object) -> None`；orchestrator 第六必需参数为 graph_builder。具体 GraphBuildService 可有 `build_for_document(...) -> int`，不扩大公共端口。
- `Extractor.extract(content: str, heading: str | None, document_title: str) -> ExtractionResult`；`ExtractedEntity(name,type,description='',aliases=新列表)`、`ExtractedRelation(source,target,relation,weight=0.5)`、`ExtractionResult(entities,relations)` 在 pipeline 模型。这里是归一后的结果，不替代原 SDK 输入验证；chunkId 由 Graph 内部绑定。
- Graph 构造接收 enabled/uri/user/password、chunker/extractor、Clock。应用 G83/G255 两次 `new Date().toISOString()` 使用 Clock；关系 Q7 的 `datetime()` 保持 Neo4j 服务端时钟。不要统一时间来源。
- Graph 的 publishTime 转换是三段：Date 直接严格 ISO；非 Date 且 JS 真值才 new Date 后严格 ISO；其余传 null，包括空串。与 RAG 宽容坏日期的区别不授权改变这个空值分支。
- 结构化 HTTP 适配接受预绑定 schema 与 validator，公共技术层不反向依赖 KG 规则；具体最小 transport 接口在原 wire 采证后确定并补记，不先搭通用模型框架。

## 装配、配置与资源映射（S，待 R）

原 PipelineModule provider 顺序 Chunking、Embedding、Vector、Search、Extraction、Graph、Orchestrator。源 Embedding 构造 key 要求仍存在；KG 缺 key 仅使其结构化模型未配置，非空 extract 时才报错。NEO4J_DISABLED 不等于不构造这些 provider；不能用一个开关跳过整个 pipeline。

新增 Settings 保持原字符串/JS Number 行为：`NEO4J_ENABLED` 只有精确 `'false'` 禁用；URI/user/password 默认分别 `bolt://localhost:7687`/`neo4j`/`password`（env 示例 password 为 `12345678`）；KG key/base/model/限量/timeout 按抽取映射。`MODEL_NAME` 和 `LLM_*` 不等同 Embedding 配置。新资源在 app 的明确生命周期创建/释放；需采集 Nest provider 构造失败、verify 失败及 close 失败、并发 hooks、MQ 注册/连接顺序。既有 Python 异常清理保证保留，不据此添加业务补偿。

原 Graph 使用 session.run，没有应用事务包装。必须先核 Node6.2 driver 实际结果消费、自动提交/重试/整数与浮点/取消语义，再选择 Python SDK 配置；`execute_write` 或简单 Python 默认值不能自动等价。源 `neo4j:latest` 仅证明未固定服务版本；原/Python 测试固定同一实际 digest，并写明实际版本而非假定旧生产版本。Graph 的七查询不使用 APOC，源 compose 插件配置仍要记录。

## 实施与证据顺序

1. 本总表及三个专门映射独立审查、提交推送，创建关联 Issue9 的草稿 PR。
2. 固定源隔离导出/原锁构建；源文件、锁、编译产物和依赖 hash 清单；所有 provider 请求 guard 到合成 loopback。
3. 各 owner 先原采证，再 RED 和最小实现；root 管共享模型、配置、锁、app、CI/E2E，避免同文件并发编辑。
4. 原 wire 和 Cypher 参数保留精确字节/类型，ID/时钟/随机端口只按已有明确规则归一；顺序、错误名/消息与副作用不能归一掉。动态分支和真实 DB 结果分别证明。
5. 变更的现行 app/publisher 测试用 v5 golden；历史单元可明确注入旧拓扑/禁用不相关新服务。保留旧 golden 字节，不因多第三路过滤掉新行为断言。

各明细的待采矩阵是本版范围，未运行项明确标注。完成验收后另写需求链路和正式 CLI 记录，不能把本映射当作完成报告。
