# v5 实体关系抽取与 Neo4j 建图规格

日期：2026-12-01。状态：**accepted；先行映射905be97之后完成移植，完整本地2401项与实现Linux2401项通过；最终资料CI和PR合并待完成**。

**这是移植不是重写，不许顺便优化；先产出映射表再写代码；不确定先查固定原项目。压缩上下文必须保留。** 用户已授权持续完成 v1–v21、每版 Issue/关联 PR、验收合并与推送，无需逐任务确认。D039 仍只授权 PDF 跨页共享图片挂起修复。

## 固定来源与起点

- NestJS v5：`bb867d5e75d1c62d0d25243dd2f636492663b0fa`；比较固定 v4 `3199525bd11e7ea78de1c20217bb0b2ebab44420` 的最终文件树。v5 的实际 parent 是主线另一 v4 `3d0c682f2b292b003fae67aee4bb5027c6759da6`，不能用祖先日志代替两树比较。
- Python v5 从已验收并同步的 main `da60d315e888c7ba800b0b0fda9c9bcc1d051889` 创建。v4 [PR8](https://github.com/ZKshun/knowledge-hub-fastapi/pull/8) 已合并，[Issue7](https://github.com/ZKshun/knowledge-hub-fastapi/issues/7) 已关闭；远端 v4 保留 `4f4808e7d0b091f5230bc38a4969111a59b201b3`，与 main 同树 `40b058722065634f0a7154bb137d1cf556d6c90a`。
- v4 最终 [Linux CI46604702113](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46604702113)：1897 passed、0 skipped、93.23%。这是前版结果，不能作为 v5 验证。
- 活动工作树 `../knowledge-hub-fastapi-port`，分支 v5；[Issue9](https://github.com/ZKshun/knowledge-hub-fastapi/issues/9)。正式映射审查、提交推送后建立 `Closes #9` 草稿 PR，再开始采证和实现。
- 原 main 的四文件用户改动及 `docs/study/` 已恢复并审计；实现只写活动工作树，不提交学习资料。

## 需求与边界

| 编号 | 原版需求 | 本版出口 |
| --- | --- | --- |
| R5.1 | PUT 发布、DELETE 删除新增第三路 KG 消息 | RAG→Search→KG 调用顺序、独立 taskId、异步失败不取消兄弟；HTTP/数据库顺序沿 v4 |
| R5.2 | KG exchange/queue、原消息消费和分发 | 三队列六 binding；按 ID 构建、按 ID 删除、消息体 BUILD_ALL；原 ack/nack 与坏形状行为 |
| R5.3 | 发布文档全量读取 | BUILD_ALL 仅 deleted=false/status=Published、无排序；按 ID 路径无 Published 过滤；先读完再 build_batch |
| R5.4 | LLM 结构化抽取 | 固定 prompt/schema、配置优先级、UTF16 截断、先 slice 再归一、SDK 两阶段解析与异常 |
| R5.5 | Neo4j 文档/块/实体/关系写删 | 七条原 Cypher、会话顺序、参数与时钟、重复/共享名称、局部持久化与原错误边界 |
| R5.6 | 生命周期、配置和完整链路 | 原启动/降级/关闭边界；真实六存储与合成模型；正式 CLI、前版回归、包及 CI |

公开 HTTP 仍是前版七项；controller/DTO/PG entity/Mongo schema/init 脚本均无变化。原 `document.service.ts` 仅注释变化。create/upload/PATCH（含归档）/GET 不触发新任务。BUILD_ALL 是已有消费者支持的消息体类型，源码没有对应 publisher、专用 routing key 或 HTTP API，不能补造入口。无 PG/Mongo 业务迁移、Outbox、任务表、独立 worker、DLQ、业务重试、幂等账本或失败自动恢复。既有 v1 CRUD 恢复继续保留，扫描不发新消息。

抽取不是跨块推理：实体不去重、别名不合并、关系端点仅匹配当前归一后的实体名；负数/NaN 等限额保持原 Number/slice 规则。Graph 空正文保留旧图；非空先删除再建。抽取失败按原逐块置空继续，图写失败由批处理逐文档捕获，删除失败可外抛；不得概括成“失败可恢复/整个重建幂等”。细节以三份专门映射为准。

## 文档与验证门槛

先读[总映射](source-mapping.md)、[发布/MQ 映射](publish-mq-mapping.md)、[抽取映射](extraction-mapping.md)、[图谱映射](graph-mapping.md)、[契约](../../contracts/v5.md)、[实施计划](../../superpowers/plans/2026-12-01-v5.md)。S 为固定应用源码，D 为固定依赖源码，R 为真实原运行；先行稿区分S/D推导；后续R原证据已在各专题补证节归档，不混称推导。

1. 先行映射提交后，隔离导出固定源/原锁并构建，保存 Git blob 与实际构建输入/产物 hash；不复制真实 `.env`、个人 PDF 或运行卷。
2. 原版与 Python 使用相同已记录 digest/版本的独立 Neo4j 实例与新卷。源 `neo4j:latest` 不是版本证明；记录实际镜像、server/driver 版本和必要插件，不能声称复现未知历史部署。
3. 模型请求只发本地合成 provider，冻结原 wire/schema/错误/次数；不调用付费模型。真实 Neo4j 验证查询结果及部分写入，不以 mock 替代。
4. 原证据→有意义的 RED→最小移植→受影响验证→独立审查。原 v1–v4 golden 不改；变更的应用路径新增 v5 golden，不能删 KG 断言让旧测试通过。
5. 全套真实集成无关键跳过、覆盖≥85%、Ruff/mypy/锁/源码与平台包/第三方许可、正式 CLI、Linux CI 全部通过才 accepted。之后通过 PR 合并，核对 Issue 关闭及 main/v5 远端，保留用户改动同步 main，再创建 v6。

原锁构建、独立Neo4j与分层probe已开始；原5场Nest生命周期、配置97项和装配/旧生命周期31项已验证，详见[运行依据](lifecycle-evidence.md)。三模块scope、独审、全链路和正式CLI002已通过；完整回归、包与实现CI均通过，最终资料CI和合并待完成，见[验收](acceptance.md)。没有待用户决策事项；依赖默认值/协议歧义继续从固定源和原运行找答案。
