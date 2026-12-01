# v5 三路发布、KG消费与reader实施记录

2026-12-01；先行映射提交`905be97f45cdc2552dd7c2e55e8b645baf717471`，固定原源`bb867d5e75d1c62d0d25243dd2f636492663b0fa`。本scope已实施并完成局部验证，等待独立审查与整版验收；没有把本地范围通过称作全套、CI或合并。**移植不是重写，不顺便优化；先映射再代码，不确定查原版。**

## 需求与实际链路

| 需求 | 实际入口与行为 | 证据/失败边界 |
| --- | --- | --- |
| R5.1三路发布 | publisher.after_publish并发启动RAG/Search/KG，各自UUID；after_unpublish各发delete，保持原request ID | 65原输入+4gate；Search快照构造错误仍启动KG/RAG，首错误不取消已开始兄弟；Rabbit普通false保持原成功返回 |
| R5.2三队列 | topology追加KG第三组、两binding；consumer第三注册，原raw UTF8/JSON/log求值后传type/ids | 96consumer+12声明trace；真实6binding、12KG消息ack/nack flags与4delivery gate，无prefetch/重入队 |
| R5.2KG编排 | 第六必需GraphBuilder；DELETE逐ID直接删图且不读库；BY_IDS完整load后batch；ALL忽略ids | 68原trace覆盖伪length/混合ids/空/未知/日志错误及PG/Mongo/batch/delete失败；普通错误传播给consumer，Graph内部catch另由Graph scope负责 |
| R5.3published reader | pipeline_reader.list_published_documents一次PG deleted=false/status=1，无order/limit；之后按返回顺序逐Mongo | 真实原PG/Mongo三场景/10seed行；IDs不加published过滤，保留草稿/归档/status9与重复；第二Mongo失败不返回部分列表 |
| R5.6旧边界 | HTTP/service/recovery生产不改；历史消息先断言KG新增再比较原RAG/Search bytes | 旧v3/v4golden未改；旧55HTTP/存储、rawID/BSON和transport范围实跑。完整三管线HTTP/CLI/恢复由根验证 |

生产改动仅五文件：`workers/document_pipeline/{publisher,topology,consumer}.py`、`modules/pipeline/orchestrator.py`、`modules/documents/pipeline_reader.py`。Rabbit通用client无改动，继续使用既有tuple topology/transport适配。共享models/config/app由根负责。没有Outbox/任务表/业务重试/自动恢复/独立worker/新路由。

## 原证据与RED

[先行映射](publish-mq-mapping.md)保留原静态规则；原锁导出46source/121compiled、Node22.23.2/pnpm12.5.1。各目录的原字节build清单包含package/lock及Git LF与实际导出hash，manifest另绑定recipe/guard/输入/output。SDK补充盘点明确是采集后同一固定安装的字节inventory，不伪装采集当时记录；详见[MQ证据](../../../tests/fixtures/contracts/v5/mq/README.md)。

| 目录 | 固定原实际观测 | 真正RED |
| --- | --- | --- |
| [publish](../../../tests/fixtures/contracts/v5/publish/README.md) | 65输入+4并发，原Publisher/Rabbit/ChannelWrapper；受控confirm | 69failed，缺第三条消息及KG并发；原日志.local/v5-publisher-red.log |
| [mq](../../../tests/fixtures/contracts/v5/mq/README.md) | consumer96+声明12；真实broker6binding/12KG确认/4gate | 与编排联合165failed，缺第三注册/拓扑/KG入口；.local/v5-mq-orchestrator-red.log |
| [orchestrator](../../../tests/fixtures/contracts/v5/orchestrator/README.md) | 68原调用trace，记录数据库/Graph DI | 同上；记录DI不是实际图库/双库证明 |
| [reader](../../../tests/fixtures/contracts/v5/reader/README.md) | 真实TypeORM/Mongoose双库10seed，ALL/IDs/第二Mongo失败 | 缺list方法2failed/1passed；.local/v5-reader-red.log。setup兼容性错误未算有效RED |

首次publisher重建EJSON输入把primitive/RegExp变成BSON对象，发现4项差异属于采集器；原始诊断保留，按原声明修正recipe并用固定原版重新采集。65项新原RAG/Search子消息只归一对应UUID后与旧v4字节完全一致；生产snapshot和旧golden没变。reader首次非数字缺失ID引起PG bigint错误另留诊断，正式样例改为合法缺失数值并新库重采。详情见对应证据README。

## 实际范围验证

Windows/Python3.12.14，所有下列范围执行均0skip。没有在此scope运行全套、Docker或远程模型。

- 新pub/MQ/orchestrator：234passed/2.39秒；旧单元317passed/2.11秒。
- 新真实broker/reader与旧v4broker/HTTP/BSON联合：73passed/28.94秒，`.local/v5-task2-integration-001.log`。
- 最终联合18个测试文件：**701passed/90.72秒，六模块branch coverage94.84%**，`.local/v5-task2-final.log`、JUnit`.local/v5-task2-final.xml`、`.local/v5-task2-coverage.json`。六模块是上述五文件和未改的Rabbit client；这不是全仓覆盖率。
- 最终701之后增加SDK补充inventory绑定断言，证据文件测试7项另执行；与前次六项重叠，不把两次数量相加成新的联合运行数。
- 21个拥有范围Python文件Ruff格式/check及六个生产/脚本入口strict mypy，最终检查日志`.local/v5-task2-static-final.log`；具体结果由实际日志为准。

复跑使用`.venv/Scripts/python.exe -m pytest`，文件集合为：unit/pipeline的`test_pipeline_messages.py`、`test_v4_publisher.py`、`test_v4_mq.py`、`test_v4_orchestrator.py`、`test_orchestrator.py`、`test_v5_publisher.py`、`test_v5_mq.py`、`test_v5_mq_evidence.py`、`test_v5_orchestrator.py`、`test_mq_client.py`；integration/pipeline的`test_v5_mq_broker.py`、`test_v5_reader_db.py`、`test_v4_mq_broker.py`、`test_publish_v4_http.py`、`test_publish_bson_boundaries.py`、`test_mq_transport.py`、`test_publish_reader.py`、`test_publish_reader_ids.py`。

需显式`KH_RUN_MQ_TESTS=1`、`KH_RUN_STORAGE_DB_TESTS=1`和专用合成MQ管理凭据。coverage另设独立COVERAGE_FILE，只覆盖上述六模块。真实broker55672/admin55673，PG55432/Mongo57017均回环专用服务。原新命名vhost/reader DB保留；Pythonbroker每次新vhost，Pythonreader测试只删自身新UUID数据库，不触共享图/数据。没有接触A的真实Neo4j数据面。

## 交接边界

根独立审查指出两条KG日志文字未等于原记录，原68测试漏日志断言。已先补严格level/message比较得到53failed/15passed（.local/v5-kg-logs-red.log），仅两条本版KG日志改原中文后，新旧编排201passed/1.56秒（.local/v5-kg-logs-green.log）；Ruff格式/check和strict mypy通过，原golden及旧RAG/Search日志不动。上述701联合属于日志修正前，未伪称日志修正后重跑701。此项交根限定复核，不由实现者自称独立关闭。

待根独立审查、本版app/Graph/Extraction整链路、正式CLI、全套/包/许可/最终Linux CI。SDK许可与公共notice沿用既有依赖并由根统一更新固定应用来源，本scope没有新Python依赖。没有声称无ORDER BY的自然顺序跨运行固定、记录DI等同真实数据库，或旧v4通过自动证明v5三管线通过。
