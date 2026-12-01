# v2 正式 CLI 与真实 TCP 验证

日期：2026-12-01。分支 `v2`，本轮核验时 HEAD 为 `2691365`，实测包含当前尚未提交的 v2 实现。**v2 仍在验收，尚未合并；本文不代表全套回归、Linux CI 或版本验收已完成。**

这是移植不是重写。该步骤只验证正式入口、显式配置和真实存储闭环，没有修改生产实现、原 Nest 服务、已有数据库或数据卷，也没有执行全套测试、提交或推送。

## 隔离资源与证据

复用已核实的专用容器：`kh-fastapi-port-test` 的 PostgreSQL `127.0.0.1:55432`、MongoDB `127.0.0.1:57017`，以及独立 `kh-fastapi-v2-storage-test` 的 RustFS `127.0.0.1:59000`。本轮没有启动、停止或重建这些容器。

| 资源 | 成功运行实际值 |
| --- | --- |
| PostgreSQL / MongoDB | `knowledge_hub_fastapi_v2_cli_20261201_032013_7170c5` |
| S3 bucket | `kh-v2-cli-20261201-032013-7170c5` |
| HTTP | `127.0.0.1:38122`，运行前确认端口空闲 |
| Snowflake | worker `939`，epoch `1704067200000` |
| Python | 本仓库锁定 Python 3.12 `.venv` |
| 环境文件 | `.local/v2-cli-20261201_032013_7170c5/synthetic.env`，仅合成配置/测试凭据 |
| 自动核验器 | `.local/v2-cli-run.py` |
| 原始证据 | `.local/v2-cli-20261201_032013_7170c5/{evidence.json,server.log,openapi.json,postcheck.json,manifest.json}` |

PostgreSQL 建库前通过 `pg_database` 检查该新名字不存在，连接后确认 `current_database()` 与新名字一致且 public 没有表。MongoDB 同名库起初没有集合，bucket 起初没有对象。只在这些资源中创建合成记录。数据库和 bucket 最终保留，供继续核验。

证据 `manifest.json` 保存五份本地证据的大小/SHA-256及核验器 SHA-256；它们含完整请求结果、双库快照、对象 hash 和子进程输出。`.local/` 不纳入版本控制，本文保存可复查的资源名、步骤及结果，正式仓库的原版 golden 不受影响。

## 实际执行顺序

正式命令均退出0。实测使用 `uv run --locked --offline --no-sync`：环境此前已按锁同步，`--no-sync` 仅避免改动与主代理全套测试共享的 `.venv`。通常独立运行按[README](../../../README.md)先执行 `uv sync --locked --all-groups --link-mode=copy`，再用普通 `uv run --locked` 即可。

```powershell
$cliEnv = '.local/v2-cli-20261201_032013_7170c5/synthetic.env'
uv run --locked --offline --no-sync --env-file $cliEnv alembic upgrade head
uv run --locked --offline --no-sync --env-file $cliEnv alembic downgrade base
uv run --locked --offline --no-sync --env-file $cliEnv alembic upgrade head
uv run --locked --offline --no-sync python scripts/init_mongo_indexes.py --env-file $cliEnv
uv run --locked --offline --no-sync python scripts/init_mongo_indexes.py --env-file $cliEnv
uv run --locked --offline --no-sync python scripts/recover_document_operations.py --env-file $cliEnv --limit 100
.venv/Scripts/python.exe -m knowledge_hub.main --env-file $cliEnv
```

以上降级发生在新空库首次迁移之后、写入任何文档之前。它证明空库迁移可逆，不是已有业务数据的降级操作说明。首次/第二次 head 均核对 `alembic_version=0001`，base 后确认两个 `kh_document*` 表不存在。

两次索引命令都输出 `document_content: indexes ready`，最终包含 `_id_`、唯一 `documentId_1` 与 `deleted_1`。恢复命令在 HTTP 操作前后均输出 `{"completed":0,"compensated":0,"failed":0}`，退出0；没有遗留待恢复操作。

正式模块由 Python `subprocess.Popen` 直接启动，stdout/stderr 写入合成日志，没有可见新窗口。全部请求使用真实 loopback TCP 和 `httpx.Client(trust_env=False)`，没有 ASGI 测试 transport。启动就绪后确认 `/docs` 返回200。

## 六格式上传与存储关联

所有输入来自已归档的合成 parser fixture。上传名为 `cli-<扩展名>.<扩展名>`，均携带 `categoryId=123/teamId=234/authorId=345/createBy=456/isPublic=true/tags=cli-v2`。

| 格式 / 输入 fixture | 原文件字节 | 返回 UTF-16 长度 | 实际 documentId |
| --- | ---: | ---: | --- |
| TXT / `text-basic.txt` | 30 | 24 | `385993516330430464` |
| MD / `text-format.md` | 31 | 29 | `385993517123153920` |
| DOCX / `docx-basic.docx` | 2386 | 28 | `385993517718745088` |
| PPTX / `pptx-basic.pptx` | 1927 | 37 | `385993518297559040` |
| XLSX / `xlsx-basic.xlsx` | 6428 | 55 | `385993518880567296` |
| PDF / `pdf-images-distinct-two-pages.pdf` | 2443 | 300 | `385993519564238848` |

六次上传均201，响应恰含八字段：`documentId/title/fileUrl/fileSize/fileExtension/contentLength/contentPreview/status`。ID为十进制字符串，标题来自文件名，`status=0`，长度和200单元预览按UTF-16精确核对；详情正文与固定原版 parser 输出逐字比较。PDF只将原观测中的两个动态 URL 替换为本次实际上传 URL，其他正文不归一。

每次上传后立即 GET 详情，并用该 documentId 读取两库：PostgreSQL 的 `content_id`、MongoDB 的 `_id` 和响应 `contentId` 一致；正文、UTF-16 `contentLength`、单词数、草稿状态及元数据对应。SQL `summary` 保持可空；Mongo `contentSummary` 按原规则独立生成，不能把这两字段假定成同值。详情/Mongo均无 `fileUrl`，并核对 SQL 没有 fileUrl 列。

原文件6个对象均通过带签名 S3 GET 逐字节等于请求输入，并核对 ContentType、ContentLength和SHA-256。PDF两个 PNG 的完整字节分别等于原版归档图片，保持第一页/第二页的提取和命名顺序；因此最终共8个对象，前缀分别为 `documents/` 和 `pdf-images/`。

## 六接口、失败零净增与结束状态

证据中保存33条实际 HTTP 请求/响应，另做就绪轮询和 `/docs` 检查：

| 需求 | 实际行为与结果 | 双库 / 对象核对 |
| --- | --- | --- |
| OpenAPI | `/openapi.json` 200；业务恰六项操作；上传要求binary `file`及七个meta字段 | 不产生业务数据 |
| 上传与详情 | 六次201，各自详情200 | 6条PG与6条Mongo；6原文件+2 PNG |
| 列表 | 分页列表200、total=6，ID集合等于六次上传 | 列表不返回content/fileUrl |
| 直接创建 | `POST /documents` 201，ID `385993520117886976` | 第7条双库记录，无新增原文件对象 |
| 修改 | TXT的PATCH200，正文更新为`Updated synthetic 中文 😀`，发布状态1及publishTime存在 | PG标题/status/update_by对应；Mongo version=2及正文对应 |
| 删除 | 7次DELETE200，各自随后详情404；最终列表total=0 | PG/Mongo各7条软删除，全部8对象仍在 |
| 失败 | 缺文件400、不支持`.exe`400 | PG总数仍7、S3仍8，无净增 |
| 恢复 | HTTP结束后正式recover命令再次全0、退出0 | 操作日志create7/update1/delete7，15条全completed |

HTTP核验结束后只向本次创建的进程组发送 Windows CTRL_BREAK，日志明确出现 `Application shutdown complete.` 和 `Finished server process`。Windows虚拟环境启动器PID `39152`、实际Uvicorn PID `44596` 均已退出；信号传播后启动器退出码3记录在证据中，不是启动/请求或生命周期失败。核验器自身退出0。

结束后重新确认：38122无监听；原Nest3102、Python3103、PostgreSQL55432、Mongo57017及RustFS59000仍在监听。没有终止其他服务、删除库/bucket或修改旧数据卷。

## 尝试记录与适用边界

两次前置尝试的合成资源亦保留：

- `...20261201_031916_feb9d4`：建空库/bucket后，uv把带反斜杠的绝对env-file路径按其解析规则丢失反斜杠，迁移未执行；改用正斜杠路径。README使用相对正斜杠路径。
- `...20261201_031929_4b1753`：迁移/索引/启动及首个TXT上传成功；核验器误把SQL可空summary和Mongo自动contentSummary当同值，断言中止。未改生产代码，按原语义纠正核验器；该HTTP进程同样正常关闭。

成功证据来自随后全新的一次完整运行，不把前置失败伪报成通过。未使用真正 `.env`、用户文件或非合成凭据。本步骤没有执行Linux运行、整机中断/性能测试或全套回归；CI、覆盖率及版本最终验收由主代理记录，不能从本文推定。
