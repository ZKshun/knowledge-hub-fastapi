# v4 发布/删除双管线与全文索引规格

日期：2026-12-01。状态：**merged，PR8已合并，最终资料head CI通过；main与v4远端同树**。

**这是移植不是重写，不许顺便优化；先产出映射表再写代码；不确定先查原项目。压缩上下文必须保留。** 用户已授权持续自主完成各版、Issue/PR、验收合并及推送，不增加逐任务确认。

## 固定来源与版本起点

- NestJS v4：`3199525bd11e7ea78de1c20217bb0b2ebab44420`。前版固定 v3：`96707be645ed649dbf306b2c8585016dbb4f7ebc`；两者不是直接父子，比较最终文件树，不混用主线另一个 v4 提交。
- Python v4 从已验收且已同步远端的 main `27015aee8abe612167c65cebffcf260f486ad078` 创建；[PR6](https://github.com/ZKshun/knowledge-hub-fastapi/pull/6) 已合并，Issue5 已关闭，远端 v3 保留 `43e401f5e9f06080d87b79d3878e703f91cb0c81`。
- 前版最终 [CI46593340215](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46593340215)：1516 passed、0 skipped、92.90%。这是 v3 结果，不能当作 v4 验收。
- 本版 [Issue7](https://github.com/ZKshun/knowledge-hub-fastapi/issues/7)；活动工作树 `../knowledge-hub-fastapi-port`，分支 v4；原 main 的四个用户修改文件和 `docs/study/` 保留，不混入提交。
- 实现前必须读[总映射](source-mapping.md)、[发布/MQ 映射](publish-mq-mapping.md)、[Search 映射](search-mapping.md)、[契约](../../contracts/v4.md)和[计划](../../superpowers/plans/2026-12-01-v4.md)。

## 需求与边界

| 编号 | 原版需求 | Python 完成出口 |
| --- | --- | --- |
| R4.1 | PUT publish 保存 PG、读取 Mongo 后，平行投递 RAG 与 Search | 原 HTTP/双库顺序及响应不变；两路不同 UUID，等待确认；一路失败不取消已开始的另一路，不回滚已发布数据 |
| R4.2 | Search 消息携带发布时快照 | 精确字段/顺序/null；正文按 JS 真值与 UTF-16 前 1000 单元规则；原始 BSON 在原定阶段序列化，日期按源严格调用 |
| R4.3 | DELETE 正常双库删除成功后发两路清理 | 原请求 ID 投递；RAG 顺序按 ID 删块，Search 单条删文档；投递失败不撤销删除；不让恢复扫描重复投递 |
| R4.4 | 单进程、同一 Rabbit channel 的两组队列与四条绑定 | 原声明/注册顺序、confirm、重连及 ack/nack；消息无新增 schema，RAG 删除不读库、不分块、不调用模型 |
| R4.5 | 独立 Search ES client 写入/删除 kh_document | 原 mapping、refresh、String ID、整体替换和 indexedAt；保留初始化降级、写错外抛、删除错误处理及 SDK 线协议 |
| R4.6 | 生命周期与前版能力保持 | Search/Vector 独立可用状态，真实初始化/关闭顺序；旧 HTTP/解析/存储/分块/模型不变，不提前实现后续搜索或权限 |

实际源增量为 11 个文本文件加 3 个 `.DS_Store` 元数据文件。controller、DTO、实体、数据库初始化、依赖锁、部署服务和环境键不变。Python 无业务 DDL 或新外部依赖的预期；若采证发现必要适配，先更新映射。

仅 `PUT /documents/{id}/publish` 与 `DELETE /documents/{id}` 触发这些副作用。create、upload、PATCH（含 status=1 或 status=2）、GET 不触发。没有新的搜索查询、归档、重建或任务状态 HTTP 接口；公开业务操作仍七项。源注释中的“归档/删除”不能代替实际调用链。

Search 用消息里的旧快照，RAG 用消费时数据库内容。消息重复或乱序可使旧 INDEX 重新出现；没有版本栅栏或补偿。原版普通 ES 删除错误吞掉，索引写入错误外抛；异常 message 非字符串等 SDK 边界需采证，不能提前声称所有删除失败均 ack。

既有 v1 操作日志/恢复是已接受能力，继续保留。新增删除 hook 仅位于正常 `store.soft_delete` 成功后，既有失败/恢复不自动投递；新发布仍不套 v1 mutation。依据 D038/D040，不增加 Outbox、DLQ、任务表、业务重试、自动恢复或统一索引事务。D039 仍仅授权 PDF 已确认挂起修复。

## 验收条件

1. 映射提交先于代码，固定原版隔离导出、原锁构建及源码/编译产物指纹；所有新 golden 来自原版实际输出，不由 Python 自证。
2. 原版与 Python 的 HTTP/PG/Mongo/Rabbit/ES 对照覆盖发布、重复、删除、未触发路径、快照/当前库分歧、乱序及失败；模型端点使用合成 HTTP，不能宣称真实模型质量验证。
3. publisher 的并发/部分失败、UTF-16/BSON；consumer 的坏 JSON/原始值、inner/outer ID；Search health/exists/create race、mapping、覆盖、删除/错误 wire 均有原证据和 Python 回放。
4. 旧版回归按源 v4 的真实变化调整预期，保留旧原版证据，不能放宽断言来掩盖差异。真实集成不跳过、全量覆盖≥85%、Ruff、strict mypy、锁、源码/平台包和独立审查通过。
5. 正式 CLI 在新命名的隔离资源完成业务路径，记录过程与资源关闭；更新 README、验收记录、四部分实现学习讲义及所有文档入口。
6. 最终 head 的云端 CI 通过，以 `Closes #7` 的 PR 合并；核验 main/v4 远端及 Issue 关闭，保留用户改动同步 main 后再创建 v5。

原版已按固定锁构建，发布/消息/ES/生命周期及完整链路证据已归档；静态推导与运行证据分别标记。实现、正式CLI、独审及完整1897项/0skip/92.56%本地回归已通过，首轮两项测试问题已修并独立复核。静态/锁/许可/Windows包通过；最终资料head 4f4808e的Linux CI46604702113为1897项/0skip/93.23%。PR8已合并到main da60d315e888c7ba800b0b0fda9c9bcc1d051889，Issue7关闭，main/v4同树；实际结果见[验收记录](acceptance.md)和[状态](../../refactor/status.md)。
