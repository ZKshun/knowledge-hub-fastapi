# v3 正式 CLI 与真实 TCP 验证

日期：2026-12-01。**本次 CLI 闭环通过；v3 仍在验证，尚未验收或合并。** 核验时 HEAD=`cf7b5bf17ccc62c6fffa709ff15c1d87193cce09`（映射提交），实测包含当前尚未提交的实现。这里不代替全套回归、独立审查或Linux CI。

这是移植不是重写。先参考 [v2 CLI 记录](../v2/cli-verification.md)和固定原版的12步/5消息完整管线证据，再从正式 `python -m knowledge_hub.main` 入口走真实TCP；没有注入ASGITransport、仓储替身或假MQ/ES客户端。Embedding使用另起的回环合成provider，不调用收费模型。

## 资源、源码与进程

复用既有专用设施，没有启动、重建或停止共享容器：PostgreSQL55432、MongoDB57017、RustFS59000、RabbitMQ55672/管理55673、Python ES59201。**新建并只写本次命名资源**：

| 对象 | 成功运行实际值 |
| --- | --- |
| PostgreSQL / MongoDB | `knowledge_hub_fastapi_v3_cli_20261201_062016_37f19a` |
| RabbitMQ vhost | `kh-v3-cli-20261201-062016-37f19a` |
| S3 bucket | `kh-v3-cli-20261201-062016-37f19a` |
| HTTP | `127.0.0.1:38123`，启动前确认空闲 |
| 本地合成provider | `127.0.0.1:29772`，不复用共享58103进程/日志 |
| Snowflake worker | `938`，epoch=`1704067200000` |
| 正式HTTP进程 | Windows venv launcher PID71096，实际Uvicorn PID72424 |
| 合成provider进程 | PID67508 |
| 时间 | `2026-12-01T06:20:16.520889Z` 至 `06:20:37.918367Z`（UTC） |
| 环境文件 | `.local/v3-cli-20261201_062016_37f19a/synthetic.env`，仅合成凭据 |
| 核验器 | `.local/v3-cli-run.py` |

PG创建前核实新名字不存在，连接后确认current_database和public无表；Mongo同名库无集合；bucket无对象；Rabbit vhost不存在，再创建并仅授予专用测试用户该vhost权限。没有读取真实`.env`、旧文档或原数据卷。ES索引名按源固定`kh_chunk`，复用4维测试mapping，所有查询/清理都限定本次document_id，不删除共享索引。

**精确未提交源码指纹**：116个生产Python/迁移/入口/依赖文件的路径+raw SHA-256清单及聚合hash保存在startup-source.json。聚合值为：

```text
55e038ab0ffc738168babd3384f064f92912180480300fd647ac05018dd9e689
```

启动前、HTTP就绪后、全部结束时三次聚合值一致。实测已包含本轮ES http_node和BSON判别修复；没有在导入/运行期间发生源码漂移。`startup-source.zip`另保留对应文件bytes，`startup-tracked.patch`保存当时tracked差异，后者SHA256=`abcb525681b2a46231e63f6c82a5f3fe233c56aa20aab2edd2426acca85d3414`。不能仅凭HEAD把这次运行误认成只有映射文档的构建。

证据目录 `.local/v3-cli-20261201_062016_37f19a/` 包含evidence.json、server.log、provider.jsonl、provider-process.log、openapi.json、合成env、三次源码清单、源码zip、tracked patch和结束后的postcheck.json；manifest校验12份证据的大小/SHA-256及核验器hash。核验器hash=`f306883255209596257cf65a7eb5871b18a1df7d8567ef225e8608773ec88573`。这些本地诊断不提交；本页保留可追溯实际值。

## 正式命令与配置

在本仓库已同步的锁定`.venv`执行。`--no-sync`仅避免改动与其他核验共享的环境，`--locked --offline`仍核对锁；没有临时安装依赖。uv加载显式合成env供Alembic使用，应用入口自己读取`--env-file`。核验器先清除进程环境中同名Settings变量，保证不被其他任务的值覆盖。

```powershell
$cliEnv = ".local/v3-cli-20261201_062016_37f19a/synthetic.env"
# 此次仅在确认全新空测试库后验证 head→base→head；不是现有数据升级步骤。
uv run --locked --offline --no-sync --env-file $cliEnv alembic upgrade head
uv run --locked --offline --no-sync --env-file $cliEnv alembic downgrade base
uv run --locked --offline --no-sync --env-file $cliEnv alembic upgrade head
uv run --locked --offline --no-sync --env-file $cliEnv python scripts/init_mongo_indexes.py --env-file $cliEnv
uv run --locked --offline --no-sync --env-file $cliEnv python scripts/init_mongo_indexes.py --env-file $cliEnv
uv run --locked --offline --no-sync --env-file $cliEnv python scripts/recover_document_operations.py --env-file $cliEnv
.venv/Scripts/python.exe -m knowledge_hub.main --env-file $cliEnv
```

迁移3次、索引2次、前后recover2次，共7次运维CLI调用均退出0；另正式HTTP入口以进程方式启动并正常关闭（Windows信号退出码见下）。Mongo documentId唯一索引和deleted索引存在，重复初始化成功；前后recover都是`completed=0, compensated=0, failed=0`。应用使用Rabbit/ES/RustFS三开关=true，原精确false/大小写差异规则没有在此测试中改变。ES和Embedding均为4维，模型名`synthetic-v3`，batch10、chunk512/overlap64。

运行时记录的包版本：FastAPI0.162.0、Uvicorn0.54.0、PyMongo4.19.0、aio-pika9.5.5、elasticsearch8.19.0、elastic-transport8.17.1、httpx0.28.1。完整版本/argv/stdout/stderr保存在evidence.json。

## 真实请求与副作用

`/openapi.json`、`/docs`实际200，业务恰七个操作：既有创建/上传/列表/详情/修改/删除，加`PUT /documents/{document_id}/publish`。以下12步逐步对照原 [完整管线证据](../../../tests/fixtures/contracts/v3/pipeline/end-to-end.json)；仅归一化新ID、chunk SHA、indexed_at和publish_time，其他ES字段/正文/heading/向量、PG字段和Mongo内容/version均按原期望检查。

| 步骤 | HTTP及实际结果 | MQ / ES / 双库 |
| --- | --- | --- |
| 创建草稿 | POST201 | 双库各1条；不投消息，ES0块 |
| 首次发布 | PUT200 | 投1条；PG published/publishTime；ES3块 |
| PATCH正文 | PATCH200 | Mongo version2；不投消息，保留原3块 |
| 重复发布 | PUT200 | 再投1条，publishTime刷新；ES重建为1块 |
| PATCH空白+BOM | PATCH200 | Mongo version3，wordCount0；不投消息，保留1块 |
| 发布空正文 | PUT200 | 投1条，消费者明确记录Empty document content；保留旧1块，不调Embedding |
| PATCH失败marker | PATCH200 | Mongo version4；不投消息，保留旧1块 |
| 发布provider失败 | PUT200 | 投1条；合成provider400；日志RAG indexing failed；删除已发生，ES0块，无补偿 |
| PATCH恢复正文 | PATCH200 | Mongo version5；不投消息，仍ES0块 |
| 再发布 | PUT200 | 第5条消息，ES1块，向量与源匹配 |
| DELETE | DELETE200 | 双库软删除；不投消息，**ES1块仍保留** |
| 直接创建status=1 | POST201 | 双库新增，不投消息、不索引 |

独立tap queue捕获恰5条消息，均只有taskId/type/documentIds，UUID合法、ID为字符串、contentType=application/json、deliveryMode=2。应用主queue最终ready=0、unacked=0、broker ack计数=5，包含provider失败消息被确认的原边界。合成provider恰4次HTTP请求；发布HTTP成功不代表索引成功。

另走真实上传：`cli-v3.txt`共37字节，包含中文/emoji，201后详情正文一致。RustFS通过认证GET读取完整bytes，SHA256=`8c920812f54bd16e1e88036e3cd302eb0299cd1688b654d5c1a395d1985465ef`；没有更改匿名访问策略。最后将两条仍有效文档DELETE，3个详情均404、列表total=0；PG/Mongo各3条软删除，原文件对象仍留在新bucket。PG操作日志create3/update4/delete3共10条均completed，publish没有新增Outbox/任务记录。

本次记录20条业务HTTP请求/响应（另有就绪/OpenAPI/docs轮询）。文档ID为`386038848812654592`、`386038855481597952`、`386038856089772032`。先记录DELETE后ES仍保留的快照，再仅按这三个ID清理ES；结束时各ID均0块，不影响其他测试文档。

## 关闭、留存与尝试记录

只向本次启动的HTTP进程组发送Windows CTRL_BREAK；日志明确`Application shutdown complete.`和`Finished server process [72424]`。launcher退出码3是Windows信号传播结果，核验器整体退出0；没有以强制终止代替应用正常关闭。自己的provider也已停止，38123/29772无监听。

结束后重新实测3102/3103/3104、55432、57017、59000、55672/55673、59200/59201、共享58103全部仍监听。没有停止共享容器/服务。新PG/Mongo库、Rabbit vhost和bucket保留供复查；ES只清理自己ID。

首轮`.local/v3-cli-20261201_061842_f19ae0/`亦保留：首次发布已写3块，但核验器未对原ES结果按chunk_index排序而超时；这是核验器错误，未改生产。该次HTTP正常关闭，自己的单个document_id对应3块已先归档再清理，新库/vhost/空bucket保留。成功结果来自随后全新资源的一次完整运行，不把首轮失败记作通过。

本步骤未做全套/CI、整机中断、broker断线恢复或真实模型效果评估；这些结论不从CLI闭环推定。最终状态由[当前状态](../../refactor/status.md)和本版验收记录统一说明，本文只记录上述源码指纹对应的实测。
