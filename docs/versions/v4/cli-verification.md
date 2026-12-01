# v4 正式 CLI 验证

## 当前结论与适用版本

2026-12-01 的第一次正式 CLI 运行成功：**19次业务HTTP、16条真实Rabbit消息、3次合成
Embedding调用**，14步原版流程逐项比较通过。独立只读审计确认原始证据、指纹、存储与
正常关闭记录相互一致，没有发现该次CLI结果的新增缺陷。

**这是Search独立审查修复前源码指纹的一次成功运行。** 它不关闭随后发现的HEAD 3xx、
Location跟随和caused_by数组三项Search差异，也不代表修复后代码或整版v4已验收。
最终修复后已使用新资源重跑成功并通过独立证据核验，见本文末尾最终段；本次历史结果保留。

运行时分支为v4，Git HEAD仍是先行映射
`d355729e9af9d41a923b8bb6f02193ad0e3989d6`，业务实现当时未提交。因此不能用HEAD替代
实际执行源码；本次以121文件指纹和启动归档绑定运行内容。

## 命令、环境与资源

本地记录目录：`.local/v4-cli-20261201_073505_7d42b7/`；harness为`.local/v4-cli-run.py`。
运行时间为2026-12-01 07:35:06.126277–07:35:28.417701 UTC，约22.29秒。
Windows/Python3.12.14；FastAPI0.162.0、Uvicorn0.54.0、PyMongo4.19.0、aio-pika9.5.5、
elasticsearch8.19.0、elastic-transport8.17.1、httpx0.28.1。

| 资源 | 本次实际值与隔离边界 |
| --- | --- |
| PostgreSQL55432 | 新库`knowledge_hub_fastapi_v4_cli_20261201_073505_7d42b7` |
| Mongo57017 | 同名新库；首次集合为空，再初始化索引 |
| Rabbit55672/admin55673 | 新vhost `kh-v4-cli-20261201-073505-7d42b7`；两个应用队列及exclusive/autodelete观测队列 |
| RustFS59000 | 新bucket `kh-v4-cli-20261201-073505-7d42b7`；开始为空 |
| ES59201 | 共享测试实例，仅本轮三个系统新生成ID；未删整个索引 |
| 正式应用 | TCP38124；launcher PID69792，实际Uvicorn PID70708 |
| 合成Embedding | TCP7520/PID66500；纯合成返回及一次预定400，不调用收费模型 |

harness生成自己的`synthetic.env`，没有读取用户真实`.env`。使用venv Python正式入口：

```powershell
.venv/Scripts/python.exe -m knowledge_hub.main --env-file .local/v4-cli-20261201_073505_7d42b7/synthetic.env
```

另有7次运维命令，均以`uv run --locked --offline --no-sync --env-file <本轮synthetic.env>`
执行并记录exitCode0：

| 命令 | 次数/结果 |
| --- | --- |
| `alembic upgrade head`、`alembic downgrade base`、再次`upgrade head` | 3；先验证新库迁移及逆向迁移，再进入流程 |
| `python scripts/init_mongo_indexes.py --env-file <本轮文件>` | 2；重复执行成功，documentId唯一索引与deleted索引存在 |
| `python scripts/recover_document_operations.py --env-file <本轮文件>` | 2；流程前后均completed/compensated/failed全部0 |

此外记录3次Git只读命令，共10条command记录。HTTP使用真实TCP与`trust_env=False`；
OpenAPI和`/docs`另行成功验证，不计入19次业务HTTP。OpenAPI只有既定7个文档操作，
没有新增全文搜索API。

## 实际流程、消息和存储

前14步由固定原v4 [端到端证据](../../../tests/fixtures/contracts/v4/pipeline/end-to-end.json)
逐步驱动；其中12步HTTP、2步原INDEX消息重放。观测队列接收交换机副本，业务队列由
实际consumer处理；没有用fake publisher或直接service调用代替正式链路。

| 步骤 | 结果 | 消息数 | ES结果 |
| --- | --- | ---: | --- |
| 创建草稿 | HTTP201 | 0 | 两索引均空 |
| 首次发布 | HTTP200 | 2 | 3个RAG块、1份Search快照 |
| PATCH归档并替换正文 | HTTP200 | 0 | 保留既有3块与旧快照 |
| PATCH回草稿并改标题 | HTTP200 | 0 | 继续保留既有索引 |
| 再发布 | HTTP200 | 2 | 完整替换为1块与新快照 |
| PATCH空正文 | HTTP200 | 0 | 索引仍保留 |
| 发布空正文 | HTTP200 | 2 | RAG保留既有1块，Search更新空正文快照 |
| PATCH合成模型失败正文 | HTTP200 | 0 | 索引仍保留 |
| 发布合成模型失败正文 | HTTP200 | 2 | RAG删除旧块后模型400，Search独立成功 |
| DELETE | HTTP200 | 2 | RAG与Search均删除 |
| 晚到旧INDEX重放 | broker确认 | 1 | Search按旧快照重新出现，RAG仍空 |
| 重复旧INDEX | broker确认 | 1 | Search仍为旧快照，没有去重或版本栅栏 |
| 直接创建status1文档 | HTTP201 | 0 | 不自动建立索引 |
| 删除该直接创建的文档 | HTTP200 | 2 | 两路均消费，索引为空 |

这14步共14条消息。额外7次业务HTTP验证TXT上传/获取、三文档删除后404以及列表total0；
上传删除新增2条消息，累计19HTTP/16消息。上传内容为37个UTF8字节，原对象实际读回一致，
SHA256为`e4fd696c11763456b35962233bd805fbe9f69dd4439512ad5a622d94d7e38cf7`。
文档删除后bucket仍有该对象，符合既有对象留存规则。

运行结束前记录的真实Rabbit管理数据：RAG队列ack7、Search队列ack9；两队列ready与
unacknowledged均为0。3次合成模型调用同时存在于provider.jsonl与evidence.json中。
PG共3文档，均deleted=true；journal有create3/update4/delete3，状态全部completed。
原流程结束时主文档因晚到INDEX仍有Search快照，harness随后仅清本轮三个ES ID，最终
各ID的kh_chunk与kh_document均空。这是测试清理，不将其描述成应用自动删除晚到快照。

## 源码指纹、原始证据与退出

启动、就绪、结束分别生成`startup-source.json`、`ready-source.json`、`ending-source.json`，
覆盖全部src Python、迁移、pyproject/uv.lock/alembic配置及使用的运维/合成模型脚本，
合计121文件。三份清单逐字节相同，汇总指纹均为：

```text
b8170f1c84934b25314de408ab330e6bf51f23cafe49bb9790a78d66575b6430
```

`startup-source.zip`包含这些121文件，独立审计逐文件重算SHA256后与清单一致。
`startup-tracked.patch`保存当时受Git跟踪文件的差异；未跟踪生产文件也由zip和指纹覆盖。
manifest绑定11份产物的size/hash，并绑定harness本身SHA256
`bbe3b78387b93c89a1c55174dcd5feecdb2a2197a647fd2bf969bb4b079be491`。

独立只读审计另核验16消息的原base64/sha256/解析JSON一致，12步HTTP原响应bytes/hash
一致；根据记录绑定的原fixture及validator哈希，离线重放14步PG/Mongo/ES差分与消息ID
检查全部通过。快照日期按ISO格式核对，UUID按格式、新ID按本轮归属核对；块的跨运行
indexed_at/publish_time不作原值相等比较。没有将这些结构检查写成严格时间范围证明，
也不修改原golden。

关闭使用Windows进程组CTRL_BREAK，记录的**launcher exitCode为3**；不得写成exit0。
正常关闭结论来自`server.log`中的`Application shutdown complete.`及
`Finished server process [70708]`，没有forcedShutdown或错误标记。应用及合成模型端口
结束后关闭；既有3102/3103/3104/3105、55432/57017/59000、55672/55673、59200/59201/58103
均仍监听，未停止其他任务的服务。

保留本轮PG/Mongo库、已完成journal、Rabbit vhost/应用拓扑、RustFS bucket及37字节对象，
并保留.local全部证据；exclusive观测队列随连接关闭。只清本轮ES ID并关闭本轮进程，
没有删除旧样本、共享索引或服务卷。`.local`不进入版本控制，本文记录摘要与准确定位；
公开可复现的固定原证据仍位于tests/fixtures/contracts/v4。

## 最终修复后复跑（CLI002，已独立核验）

Search I1/I2/I3均已独立限定复核关闭：原3场景的真实loopback完整trace与Python一致，
新增正式4项测试独立通过；没有通过修改原golden或Vector默认行为消除差异。随后核验
新的正式运行目录`.local/v4-cli-20261201_074407_8a6230/`，结果支持**最终生产指纹的CLI PASS**。
这是本地CLI结论，不代替完整回归、LinuxCI或PR合并。

| 项目 | CLI002实际记录 |
| --- | --- |
| 时间 | 2026-12-01 07:44:07.369455–07:44:35.381179 UTC，约28.01秒 |
| PG/Mongo | 新库`knowledge_hub_fastapi_v4_cli_20261201_074407_8a6230` |
| Rabbit/RustFS | 新vhost/bucket `kh-v4-cli-20261201-074407-8a6230` |
| 进程 | 应用38124，launcher PID7008/Uvicorn PID25660；合成模型51580/PID54364 |
| 业务验证 | 相同14步原流程及额外上传/删除，共19HTTP/16消息/3模型调用；7运维命令成功 |
| MQ确认 | RAG ack7/Search ack9，两个队列ready与unacknowledged均0 |
| 双库/对象 | 3文档均deleted，journal全completed；37字节原对象留存，SHA256与CLI001同值 |
| 清理边界 | 仅清三个本轮ES ID，最终两索引该ID均空；保留新库/vhost/bucket/对象/证据 |
| 关闭 | 日志shutdown complete及finished PID25660，无强制关闭；launcher exitCode仍为3 |

同一harness和原fixture/validator hash驱动本轮。启动、就绪、结束121文件清单完全相同，
归档zip逐文件hash一致，新指纹为：

```text
05ac3a2e4f774b2492bf68e4e851945bbda49b7cc82b0e915ba1b0974196d026
```

独立核验11产物及harness哈希、16消息原bytes/hash/JSON、12主步骤HTTP原bytes/hash，并
离线复核14步固定原PG/Mongo/ES对照及消息ID，全部一致。审计时当前121运行文件也与
本次指纹一致；没有把CLI001旧指纹沿用为修复证明。日志含少量非UTF8字节，保留原文件，
直接按ASCII原bytes核对关闭标记；未修饰日志来制造通过。既有12个服务端口仍监听，
本轮应用与合成模型端口已关闭。其余统计口径、日期比较与保留范围与上文相同。
