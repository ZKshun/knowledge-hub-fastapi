# v5 验收记录

2026-12-01 集成补记：**merged**。[PR10](https://github.com/ZKshun/knowledge-hub-fastapi/pull/10)已合并，Issue9关闭/completed；最终分支head `18495eda7ff7075602504dbdd729f9201bf8b675` 的 [Linux CI46619240043](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46619240043) **2401 passed、0 skipped、93.71%、306.85秒**，15步骤全部成功。main merge=`97f4d5807c079c1028277f40914a3c4738c011ca`，main/v5同树`92bc74e655a92bdeeed1a7a463ffaa7c7e5b2af3`，两远端分支保留并核对。本地main已FF，用户4文件20+/1-及study完整恢复为未暂存；备份不删。下一版v6已从该main进入先行映射。以下是最终head内的验收现场记录，待合并措辞已由本段完成。

2026-12-01，状态 **accepted，实现已验收，最终资料CI与PR合并待完成**。活动Python分支v5，先行映射提交
`905be97f45cdc2552dd7c2e55e8b645baf717471`，本次实现的实际提交以Git/PR head为准；该先行映射SHA不是运行源码指纹。
原版固定 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`；起点main
`da60d315e888c7ba800b0b0fda9c9bcc1d051889`。
[Issue9](https://github.com/ZKshun/knowledge-hub-fastapi/issues/9) /
[PR10](https://github.com/ZKshun/knowledge-hub-fastapi/pull/10)以Closes #9关联。

**这是移植不是重写，不许顺便优化；先产出映射表再写代码；不确定先查原项目。**
规格/映射/契约均先于实现提交，见[规格](spec.md)、[总映射](source-mapping.md)、
[契约](../../contracts/v5.md)、[实施计划](../../superpowers/plans/2026-12-01-v5.md)。

## 需求与实现对照

| 需求 | 实现方式与关键入口 | 实际证据及结果 |
| --- | --- | --- |
| R5.1 三路发布/删除 | 原publish/delete成功边界保留；publisher并行RAG→Search→KG，独立UUID | 65原输入/4并发屏障；Search构造失败后KG仍启动；旧HTTP/BSON子消息对照通过 |
| R5.2 KG消息消费/分发 | topology第三组；consumer原raw JSON与日志求值；orchestrator第六Graph依赖 | 原96消费者/12拓扑/68编排；真实broker六binding、12消息及四并发门控通过 |
| R5.3 全发布读取 | reader一次PG published+非deleted，无order/limit；逐Mongo后才batch | 原真实双库10行/3场景；按ID保留其他状态/重复，第二Mongo失败前无Graph调用 |
| R5.4 结构化抽取 | 固定prompt、UTF16前缀、模型路由/两轮parser、先slice后normalize | 原136基线/补证加4审查样例；143项范围通过，96.77%；三差异独立关闭 |
| R5.5 Neo4j图写删 | 七条Cypher、先清后建、逐块抽取、按name合并、原会话与错误边界 | 原10步真实库/51调用/6Bolt/18URI等；原80项范围独审，断链补证后84单元通过，M1复核关闭 |
| R5.6 装配/生命周期 | 三index并行init/close、Rabbit与HTTP资源顺序，独立降级和取消清理 | 原Nest五场，配置97项与生命周期31项；独立分批复核通过 |
| 完整闭环/旧入口 | 七HTTP不变，PG/Mongo/RustFS/Rabbit/双ES/Neo4j真实连接 | 原14步20消息5Chat；PythonE2E2项通过；正式CLI19HTTP/23消息/七运维命令通过 |
| 前版回归/完整门禁 | 原v1–v4 golden不改，七真实服务开关，平台包与CI | 本地2401/0skip/93.08%；实现Linux2401/0skip/93.71%，均通过 |

分层说明见[发布/MQ](publish-mq-implementation.md)、[抽取](extraction-implementation.md)、
[图谱](graph-implementation.md)、[生命周期](lifecycle-evidence.md)和[学习讲义](implementation-flow-report.md)。

## 已执行验证

Windows / Python3.12.14；uv90锁定包，新增仅neo4j6.2.0+pytz2026.6。
本次均合成数据/loopback模型，不调用收费模型。测试Neo4j实际server/APOC2026.08.1，
固定digest见[Compose](../../../deploy/compose.graph.test.yml)，不推断原latest历史部署版本。

| 检查 | 实际结果 | 证据 |
| --- | --- | --- |
| 发布/MQ/reader及旧范围 | 701passed/0skip/94.84%/90.72秒；两KG日志修正后编排201passed/1.56秒 | `.local/v5-task2-final.log`、`v5-kg-logs-green.log` |
| 根独立发布/MQ/reader | 310passed+2setup error；补合成MQ管理凭据后仅重跑2passed/1.01秒；日志修正68passed/1.02秒 | `.local/v5-task2-independent-review.md` |
| 抽取 | 143passed/0skip/96.77%/11.22秒；独立四补证+hash五项及原/Python探针复核通过 | `.local/v5-extraction-review-final-001.log`、独审记录 |
| 图谱 | 80项原范围独审97.73%；EOF修正后84单元97.44%；独立13项及三异常identity保护通过 | `.local/v5-graph-m1-rereview.md` |
| 配置与生命周期 | 97配置、31新旧生命周期；独立123+5项分批，不冒充一次128项 | `.local/v5-lifecycle-review.md` |
| 原全链路/PythonE2E | 原14步/20消息/5Chat；Python2passed/15.64秒，后加type严格断言已由本地与Linux完整2401项覆盖 | `.local/v5-pipeline-original-001.log`、`v5-e2e-001.log`及完整门禁 |
| 正式CLI002 | PASS：19HTTP/23消息/3Embedding+5Chat/七admin/六存储/正常关闭 | [正式CLI记录](cli-verification.md) |
| 静态与锁 | Ruff400格式/check、strict mypy163、uv离线90包；本地安装0.5.0成功 | 根执行实际输出，最终提交前再次核变更 |
| 公开准备独审 | C0/I0/M0；41许可hash/原bytes、两recipe EOL保护、CI隔离配置通过 | `.local/v5-publication-review.md` |
| 本地完整001 | 2400passed/1failed/0skip/93.14%/743.83秒；唯一EOF用例因Windows系统代理转502 | `.local/v5-full-001.log/.xml`，修正测试环境后002通过 |
| 源码包/Windows wheel001 | 1560/167文件；全部121生产Python和41许可bytes/RECORD校验通过 | `.local/dist-v5-001/audit.json`，最终资料后另重建 |
| 暂存字节/文档 | 155暂存文件、88原证据/recipe/许可blob字节相同，旧v1–v4 golden未改；26文档252links/3Python围栏通过 | `.local/v5-staged-byte-audit.json`、`v5-final-doc-check.json` |
| 本地完整002 | **2401passed/0failed/0skip/93.08%/693.72秒**，七真实开关/明确回环直连 | `.local/v5-full-002.log/.xml`、`v5-full-002-coverage.json` |
| 实现Linux CI | **2401passed/0skip/93.71%/272.90秒**；Ruff400/mypy163/uv90、源码/Linux wheel和六真实服务全部成功 | [46617035705](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46617035705)，job142536727883，精确head c8fdd1d9fa6504e824529da4c58f56f4141ce795 |
| 最终资料exact-head CI | 未运行，提交最终资料后再核 | 不以实现CI代替最终head结果 |

## 差异、失败与边界

独立审查的五项生产偏差全部关闭：抽取I2/M1（异常tool_calls、缺annotations、数值诊断格式）、
Graph M1（EOF错误文案）、KG编排M1（新日志文案）。均原记录先行、严格失败对照、最小Python修正；
旧golden不改。另修E2E/CLI消息type/ID断言缺口，并以污染消息证明拒绝。
公开两recipe由精确.gitattributes保持原CRLF，避免fresh-clone哈希变化。

CLI001因Windows测试进程GBK输出被UTF8日志等待器误读而超时；原业务建图完成、正常关闭，
仅测试环境指定PYTHONIOENCODING=utf-8后002通过。失败日志/独立数据库保留，清理仅自有ES/图ID。
完整001的request-eof实际收到502。相同授权环境中，无proxy环境变量却由Windows
urllib系统代理注册表选中HTTPX AsyncHTTPProxy；仅设NO_PROXY=127.0.0.1,localhost后
切为直连池，同用例通过。普通沙箱与固定Node原版均返回Connection error.；原Node在
有/无NO_PROXY下各一请求，排除原契约变化。README和CI只固定测试进程回环直连，
生产/原golden未改，完整002随后2401项全部通过；单项与完整运行分别记录。
初期采集器EJSON、PYTHONPATH和并行接口未齐的失败保留在各scope记录，不能冒充生产失败或删除历史。

无新业务DDL、Outbox、任务表、独立worker、DLQ、业务重试、幂等账本或自动恢复。既有v1 CRUD
恢复保留，但扫描不补发消息。空正文保留旧图；非空先删再建，抽取失败该块无实体关系，
图写失败可能部分提交；全局孤儿清理、别名仅CREATE和迟到Search复活均按原行为保留。
D039仍是唯一被用户授权修复的原版缺陷（前版PDF共享图挂起），本版没有扩大授权。
模型测试证明协议/处理行为，不证明真实模型的知识质量；路由集群/TLS全故障矩阵未穷尽。

## 集成

本版提交、推送及验收后PR合并已获持续授权。mapping905be97与实现c8fdd1d9fa6504e824529da4c58f56f4141ce795均已push；实现Linux CI46617035705已success，最终资料head CI待运行。
最终资料Linux exact-head CI通过后才merge PR10，确认Issue9关闭、main/v5远端同树，保留原main用户四文件
与docs/study再同步main。从更新后的已验收main创建v6，持续推进至v21。
