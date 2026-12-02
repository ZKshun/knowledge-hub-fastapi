# Knowledge Hub · FastAPI

许可证：[MIT](LICENSE)。原 NestJS 项目出处与各版本固定提交见[源系统盘点](docs/refactor/source-inventory.md)。

企业级 RAG 知识库服务端的 Python + FastAPI 重构项目。按原项目 `v1`–`v21` 的功能边界递进实现，严格保留接口契约和 PostgreSQL、MongoDB、Elasticsearch、Neo4j、Redis、RabbitMQ、RustFS 的职责。

目标是让接手工程师和新会话中的 Coding Agent 都能清楚理解业务、定位代码、运行验证并继续上一阶段工作。

## 当前状态

2026-12-02：**v7已验收并通过[PR14](https://github.com/ZKshun/knowledge-hub-fastapi/pull/14)合并main；v8已从更新main创建，先行映射2a982086已提交，原版证据已归档，实现fffce7a及修复339b226已推送，完整Linux5279项/0skip/94.32%通过，最终资料CI与PR16集成待完成。** v7最终[Linux CI46817983629](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46817983629)全部通过：3726 passed、0 skipped、覆盖94.17%；原版差分、正式CLI、独审、静态/锁及平台构建通过。[v7验收](docs/versions/v7/acceptance.md)、[讲义](docs/versions/v7/implementation-flow-report.md)、[CLI](docs/versions/v7/cli-verification.md)保存范围与历史失败。

main=`bad3e047`与保留v7同树；原工作区四份用户改动和学习资料已完整恢复。v8固定源7c36ac86，范围为用户/角色管理、邮箱激活、密码重置和Redis；[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)、[规格](docs/versions/v8/spec.md)、[总映射](docs/versions/v8/source-mapping.md)、[计划](docs/superpowers/plans/2026-12-02-v8.md)。v8原R与候选0.8.0实现/限定独审已完成，完整unit3634和[正式CLI](docs/versions/v8/cli-verification.md)通过，Windows004与Linux包门禁已核验，修复head339b226的[完整CI](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46834311057)通过5279项/0skip/94.32%/866.25秒；[PR16](https://github.com/ZKshun/knowledge-hub-fastapi/pull/16)关联Issue15，下一步以[状态](docs/refactor/status.md)为准。

2026-12-01 维护版本发布复核：现有模块整理后的完整真实双库回归 **441 passed、0 skipped、覆盖率94.31%**，Ruff/mypy/锁检查通过；较首次验收减少的10项是已取消的文件行数门禁测试。原版协议测试和业务验证均保留。下段451项与94.71%是2026-10-29首次验收历史结果；维护PR与下一版状态以[当前状态](docs/refactor/status.md)为准。

**v1 五个 FastAPI 文档接口、双库存储与恢复、生命周期及协议适配已通过本地验收并合并 main**。原75份HTTP/双库证据重放通过；另补71份原版传输证据和1份SQL文本编码证据。新锁定环境与全新双库完整 **451项通过、0跳过，覆盖94.71%**；合并后关键回归197项通过。独立审查问题经原版证据驱动修复。当前进度及下一版入口见[状态](docs/refactor/status.md)。业务闭环图描述最终目标，后续版本功能尚未实现。

新会话从 [AGENTS.md](AGENTS.md) 开始，随后读取 [当前进度与下一步](docs/refactor/status.md) 和 [开发 SOP](docs/refactor/agent-sop.md)。

想从一次完整文档请求学习 FastAPI 的路由、用例、双库存储与恢复，阅读 [v1 文档服务学习讲义](docs/versions/v1/implementation-flow-report.md)。

公开代码仓库：[ZKshun/knowledge-hub-fastapi](https://github.com/ZKshun/knowledge-hub-fastapi)。`main` 为集成分支，`v1` 保留本版验收实现；2026-10-30首次[GitHub Actions](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/40994987091)通过，451项测试、0跳过、覆盖率94.71%。

## 完整业务闭环

```text
用户、角色、权限、团队
          ↓
创建文档 / 上传文件 / MinerU 解析
          ↓
PostgreSQL 元数据 + MongoDB 正文 + RustFS 附件
          ↓
草稿 → 提交审核 → 通过发布 / 驳回 → 归档 / 删除
          ↓
RabbitMQ 异步知识处理
          ├── 文档全文 → Elasticsearch kh_document
          ├── 分块 + Embedding → Elasticsearch kh_chunk
          └── 实体关系抽取 → Neo4j
          ↓
全文搜索 + BM25/向量混合检索 + Rerank + GraphRAG
          ↓
普通问答 / 流式问答 / Agentic RAG / 联网搜索
          ↓
会话、短期记忆、长期记忆、引用、评测和链路观测
          ↓
分类、版本、评论、点赞、收藏、分享、通知
```

贯穿全流程：认证、RBAC、团队范围、文档可见性、跨库一致性、异步幂等、错误处理和可观测性。流程中后期出现的权限和评测能力，其扩展边界从 v1 设计；具体功能按版本交付。

## 开发与版本

每版执行以下循环，两个版本之间必须完成合并：

```text
main → 派生 v1 → 实现/测试/验收 → 合并 main
main → 派生 v2 → 实现/测试/验收 → 合并 main
main → 派生 v3 → …
```

`vN` 是开发里程碑分支，不是 HTTP API 版本；不得因此把 `/documents` 改成 `/api/vN/documents`。

Python 仓库位于本目录；同级 `../knowledge-hub-backend` 与 `../knowledge-hub-frontend` 是参考系统。完整依据和固定提交见 [源系统盘点](docs/refactor/source-inventory.md)。

## 文档导航

| 想了解 | 文档 |
| --- | --- |
| 任务目标、范围和方案 | [总体设计](docs/refactor/design.md) |
| 下一步做什么、什么还没做 | [当前状态](docs/refactor/status.md) |
| 各版本功能与验收出口 | [v1–v21 路线图](docs/refactor/roadmap.md) |
| 代码存在哪里、怎样依赖 | [架构与目录](docs/refactor/architecture.md) |
| 命名、排版、类型和模块职责 | [代码规范](docs/refactor/code-standards.md) |
| 接口、数据、MQ、流式如何兼容 | [兼容策略](docs/refactor/compatibility.md)、[契约入口](docs/contracts/README.md) |
| Agent 开发、验证、恢复和交接 | [开发 SOP](docs/refactor/agent-sop.md) |
| 已确认的规则及其来源 | [决策记录](docs/refactor/decisions.md) |
| v1 的具体工作 | [规格](docs/versions/v1/spec.md)、[实施计划](docs/superpowers/plans/2026-10-28-v1.md) |
| 本阶段做了哪些需求、如何完成 | [Task 6 需求与实现报告](docs/versions/v1/task-6-report.md)、[Task 5](docs/versions/v1/task-5-report.md)、[Task 4](docs/versions/v1/task-4-report.md)、[Task 3](docs/versions/v1/task-3-report.md)、[Task 2](docs/versions/v1/task-2-report.md)、[Task 1](docs/versions/v1/task-1-report.md) |
| v1 全部需求如何实现、如何验收 | [v1 验收记录](docs/versions/v1/acceptance.md) |
| v2 正式启动、上传与三存储实测 | [CLI 验证与保留资源](docs/versions/v2/cli-verification.md)、[v2 规格](docs/versions/v2/spec.md) |
| v3 发布与向量索引 | [规格](docs/versions/v3/spec.md)、[学习讲义](docs/versions/v3/implementation-flow-report.md)、[验收进度](docs/versions/v3/acceptance.md) |
| v4 发布/删除双管线与全文索引 | [规格](docs/versions/v4/spec.md)、[总映射](docs/versions/v4/source-mapping.md)、[契约](docs/contracts/v4.md)、[学习讲义](docs/versions/v4/implementation-flow-report.md)、[验收](docs/versions/v4/acceptance.md)、[CLI验证](docs/versions/v4/cli-verification.md) |
| v5 KG消息、抽取与Neo4j | [规格](docs/versions/v5/spec.md)、[总映射](docs/versions/v5/source-mapping.md)、[契约](docs/contracts/v5.md)、[讲义](docs/versions/v5/implementation-flow-report.md)、[验收](docs/versions/v5/acceptance.md)、[CLI](docs/versions/v5/cli-verification.md) |
| v6 文档状态与发布审核 | [规格](docs/versions/v6/spec.md)、[总映射](docs/versions/v6/source-mapping.md)、[契约](docs/contracts/v6.md)、[实施计划](docs/superpowers/plans/2026-12-01-v6.md)、[讲义](docs/versions/v6/implementation-flow-report.md)、[验收进度](docs/versions/v6/acceptance.md)、[CLI](docs/versions/v6/cli-verification.md) |
| v7 认证、角色与操作者（已合并） | [规格](docs/versions/v7/spec.md)、[总映射](docs/versions/v7/source-mapping.md)、[契约](docs/contracts/v7.md)、[讲义](docs/versions/v7/implementation-flow-report.md)、[验收进度](docs/versions/v7/acceptance.md)、[CLI](docs/versions/v7/cli-verification.md) |
| 历次工作与证据 | [工作日志](docs/refactor/work-log.md) |

## 本地运行与验证

Linux 从源码安装前需 C 编译器及图像运行库：`sudo apt-get install build-essential libegl1 libfontconfig1`。构建时将原版固定的 Chromium zlib 编译为包内私有 PNG 依赖，以保持跨平台图片字节一致；Windows 使用现有 Skia 内置依赖，无需编译器。来源、安装包方式和平台验证范围见[固定依赖说明](vendor/chromium-zlib/README.md)。

需 Python 3.12、uv 和 Docker Compose。以下为 Windows PowerShell 的上传/CRUD 演示，只使用合成数据，明确关闭v3管线外部服务。原版即使关闭MQ/ES也要求Embedding key，因此示例提供不会用于模型调用的合成占位。先确认 55432/57017/59000/56379/38122 空闲；若专用测试服务已运行，应复用已核实的对应服务，跳过 `compose up`，不要另起同端口项目。本轮 CLI 实测复用 `kh-fastapi-port-test` 的 PostgreSQL/MongoDB 和 `kh-fastapi-v2-storage-test` 的 RustFS。

从空闲环境新建专用服务时使用下方 `kh-fastapi-v2-test` 项目。PostgreSQL 的[旧版 SQL 夹具](tests/fixtures/legacy_v1/postgresql/init.sql)仅用于原版契约库；FastAPI 自身另建全新命名的空库，迁移不接管已有无版本业务表。环境文件显式生成在 `.local/`，不读取真实 `.env`：

```powershell
uv sync --locked --all-groups --link-mode=copy
docker compose -p kh-fastapi-v2-test --profile object-storage -f deploy/compose.test.yml up -d --wait --wait-timeout 120
docker compose -p kh-fastapi-v8-identity-test -f deploy/compose.identity.test.yml up -d --wait --wait-timeout 90
$runTag = (Get-Date -Format 'yyyyMMddHHmmss') + [guid]::NewGuid().ToString('N').Substring(0, 6)
$cliDb = "knowledge_hub_fastapi_v8_cli_$runTag"
$cliBucket = "kh-v8-cli-$runTag"
$cliEnv = ".local/v8-cli-$runTag.env"
New-Item -ItemType Directory -Force .local | Out-Null
$env:KH_CLI_DATABASE = $cliDb
uv run --locked python -c "import os, psycopg; from psycopg import sql; c = psycopg.connect(host='127.0.0.1', port=55432, user='kh_test', password='local-contract-only', dbname='postgres', autocommit=True); c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(os.environ['KH_CLI_DATABASE']))); c.close()"
@"
PORT=38122
JWT_SECRET=synthetic-local-cli-secret
JWT_ACCESS_EXPIRES=2h
JWT_REFRESH_EXPIRES=7d
REQUIRE_EMAIL_VERIFICATION=false
APP_PUBLIC_URL=http://127.0.0.1:38122
REDIS_HOST=127.0.0.1
REDIS_PORT=56379
REDIS_DB=8
REDIS_PASSWORD=
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=55432
POSTGRES_USER=kh_test
POSTGRES_PASSWORD=local-contract-only
POSTGRES_DB=$cliDb
MONGO_URI=mongodb://127.0.0.1:57017/$cliDb
SNOWFLAKE_WORKER_ID=939
SNOWFLAKE_OFFSET=1704067200000
RUSTFS_ENABLED=true
RUSTFS_ENDPOINT=http://127.0.0.1:59000
RUSTFS_PUBLIC_URL=http://127.0.0.1:59000
RUSTFS_ACCESS_KEY=khstorageadmin
RUSTFS_SECRET_KEY=local-storage-contract-only
RUSTFS_BUCKET=$cliBucket
RUSTFS_REGION=us-east-1
RABBITMQ_ENABLED=false
ELASTICSEARCH_ENABLED=false
NEO4J_ENABLED=false
EMBEDDING_API_KEY=synthetic-disabled-pipeline
"@ | Set-Content $cliEnv -Encoding ascii
uv run --locked --env-file $cliEnv alembic upgrade head
uv run --locked python scripts/init_mongo_indexes.py --env-file $cliEnv
uv run --locked python scripts/recover_document_operations.py --env-file $cliEnv --limit 100
uv run --locked python -m knowledge_hub.main --env-file $cliEnv
```

`CREATE DATABASE`只创建这次新命名的数据库；重启同一次实例时保留其环境文件并跳过建库。服务绑定127.0.0.1，示例端口38122，默认PORT为8000；`knowledge_hub.main:app`也可作为ASGI入口。每个活动进程的 Snowflake worker ID 须唯一，示例939若已占用需另选0–1023。启动检查双库连接并尝试初始化 bucket，不自动迁移、建 Mongo 索引或执行恢复；RustFS 初始化失败不阻断服务启动，实际上传仍会重试并返回原错误。

v8在已验收v7基础上新增用户/角色管理、邮箱激活、验证码密码重置和退出，共41项业务操作；完整验收尚在进行，见[当前状态](docs/refactor/status.md)。Redis无论邮箱验证开关都构造；开启验证或发送重置码前须配置[SMTP字段](.env.example)，示例关闭验证只演示文档流程。原logout不撤销JWT。v7保留16项文档操作，新增注册、登录、刷新、当前身份和审核人名单五项操作。文档请求需要Bearer；审核人名单、待办、待审计数、批准/驳回要求ADMIN或REVIEWER。默认开启审核，Draft/Published调用publish会进入PendingReview，批准后才投递RAG/Search/KG索引；只有环境值`DOCUMENT_REQUIRE_APPROVAL=false`精确匹配时免审。Archived仍可直接publish，这是保留的原行为。

三路索引触发随v6改变：免审Published创建/正文修改会INDEX，已发布转待审、归档或草稿会DELETE；Published删除先投递再执行软删，其他状态删除无消息。上传仍只创建Draft。Search读消息快照，RAG/KG按消费时的库内容处理；HTTP成功不承诺三索引都成功。细节见[v6契约](docs/contracts/v6.md)和[学习讲义](docs/versions/v6/implementation-flow-report.md)。上面的演示关闭MQ，因此不生成索引；完整六存储与默认审核的正式启动实测见[v6 CLI记录](docs/versions/v6/cli-verification.md)。`GET /docs`和`GET /openapi.json`可检查接口定义。

在服务启动后，可以用迁移初始化的合成审核账号执行默认审核流程。v7命令的正式TCP验证状态见[CLI记录](docs/versions/v7/cli-verification.md)：

```powershell
$api = 'http://127.0.0.1:38122'
$login = Invoke-RestMethod -Method Post -Uri "$api/auth/login" -ContentType 'application/json' -Body '{"username":"reviewer","password":"123456"}'
$auth = @{ Authorization = "Bearer $($login.accessToken)" }
$document = Invoke-RestMethod -Method Post -Uri "$api/documents" -Headers $auth -ContentType 'application/json' -Body '{"title":"Review example","content":"Synthetic knowledge"}'
$pending = Invoke-RestMethod -Method Put -Uri "$api/documents/$($document.id)/publish" -Headers $auth
$review = Invoke-RestMethod -Uri "$api/documents/$($document.id)/reviews/current" -Headers $auth
$published = Invoke-RestMethod -Method Post -Uri "$api/documents/reviews/tasks/$($review.id)/approve" -Headers $auth -ContentType 'application/json' -Body '{"reviewComment":"Reviewed"}'
Invoke-RestMethod -Method Delete -Uri "$api/documents/$($document.id)" -Headers $auth
```

同一终端可上传仓库内的合成TXT；另开终端时先执行上面的登录以取得`$login`：

```powershell
curl.exe -H "Authorization: Bearer $($login.accessToken)" -F "file=@tests/fixtures/contracts/v2/parser/fixtures/text-basic.txt;type=text/plain" -F "isPublic=true" http://127.0.0.1:38122/documents/upload/parse
curl.exe -H "Authorization: Bearer $($login.accessToken)" http://127.0.0.1:38122/documents
```

支持扩展名 `pdf/docx/xlsx/pptx/txt/md`，单文件字段为`file`，必须小于50 MiB；七个可选元数据字段见OpenAPI。上传依次解析、可选上传原文件、创建草稿，返回字符串documentId及UTF-16长度/前200单元预览。PDF图片上传至`pdf-images/`；原文件在`documents/`；DOCX图片仍为内联data URI。`fileUrl`只在上传响应返回，不写入数据库。删除文档为双库软删除，已有对象保留。

RustFS使用S3 path style；`RUSTFS_PUBLIC_URL`为空时使用endpoint，返回URL直接拼接bucket/key，不自动设置公开读策略。CLI实测通过带签名的S3 GET核对字节、ContentType和ContentLength；浏览器匿名读取依部署的bucket策略。只有配置值`false`（忽略大小写）关闭存储，空串或`0`仍开启。关闭时原文件不上传、PDF不抽图，`fileUrl=null`。Linux PDF图像运行依赖见[质量工作流](.github/workflows/quality.yml)中的`libegl1/libfontconfig1`；Linux验证结果以实际CI记录为准。

本轮全新库实测：head→base→head、索引初始化两次、恢复前后全0、正式模块启动、六格式上传及详情/列表/创建/修改/删除、双库关联与8个对象读回/保留，详见[CLI验证](docs/versions/v2/cli-verification.md)。降级仅在该空测试库首次迁移后执行，不能用于已有业务数据的环境。

恢复命令输出`completed/compensated/failed`计数；failed>0退出1，配置/连接异常退出2。支持`--schema`、`--collection`指定资源；真实故障与重试演练见[Task5报告](docs/versions/v1/task-5-report.md)。内部创建标记不会被自动清除。

完整质量门禁与原版差分使用同一批专用容器：

```powershell
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy src scripts migrations tests/contract/comparison.py
$env:NO_PROXY='127.0.0.1,localhost'
$env:KH_RUN_STORAGE_DB_TESTS='1'
$env:KH_RUN_LEGACY_DB_TESTS='1'
$env:KH_RUN_OBJECT_STORAGE_TESTS='1'
$env:KH_RUN_MQ_TESTS='1'
$env:KH_RUN_VECTOR_ES_TESTS='1'
$env:KH_RUN_PIPELINE_TESTS='1'
$env:KH_RUN_GRAPH_NEO4J_TESTS='1'
$env:KH_RUN_REDIS_TESTS='1'
$env:REDIS_HOST='127.0.0.1'
$env:REDIS_PORT='56379'
$env:REDIS_DB='8'
$env:KH_MQ_MANAGEMENT_USER='kh_pipeline'
$env:KH_MQ_MANAGEMENT_PASSWORD='local-pipeline-contract-only'
docker compose -p kh-fastapi-v3-pipeline-test -f deploy/compose.pipeline.test.yml up -d --wait --wait-timeout 240 rabbitmq elasticsearch-python
docker compose -p kh-fastapi-v5-graph-test -f deploy/compose.graph.test.yml up -d --wait --wait-timeout 240 neo4j-python
docker compose -p kh-fastapi-v8-identity-test -f deploy/compose.identity.test.yml up -d --wait --wait-timeout 90
uv run --locked pytest tests/unit tests/integration tests/contract tests/e2e -q --cov=knowledge_hub --cov-report=term-missing --cov-fail-under=85
docker compose -p kh-fastapi-v8-identity-test -f deploy/compose.identity.test.yml stop
docker compose -p kh-fastapi-v5-graph-test -f deploy/compose.graph.test.yml stop
docker compose -p kh-fastapi-v3-pipeline-test -f deploy/compose.pipeline.test.yml stop
docker compose -p kh-fastapi-v2-test --profile object-storage -f deploy/compose.test.yml stop
```

Windows临时目录权限不同时给pytest增加新的项目内`--basetemp=.local/pytest-runs/<标识>`及`-o cache_dir=.local/pytest-caches/<标识>`，先建父目录。八个开关分别启用真实应用双库、原版双库探针、RustFS、RabbitMQ、ES、完整管线、Neo4j和Redis；MQ凭据仅属于专用合成测试broker。模型全部由loopback合成服务响应，不使用付费模型。缺少服务或开关造成的跳过不能算完整验收。[质量工作流](.github/workflows/quality.yml)复用这些命令；实际云端结果记录在[当前状态](docs/refactor/status.md)。只停止自己启动的Compose项目，CLI退出不要求停止共享测试服务。`stop`保留测试卷、数据库及bucket，不使用`down -v`。原版v1–v5证据均在`tests/fixtures/contracts/`版本化，重采入口见[v1基线](docs/versions/v1/contract-baseline.md)、[v2基线](docs/versions/v2/contract-baseline.md)及各版验收。

测试进程明确设置`NO_PROXY=127.0.0.1,localhost`，避免Windows系统代理将合成断链转换成502；这不修改生产网络设置。

JSON与URL编码表单的展开正文上限是100KB；兼容gzip/deflate/br及UTF-8/16/32，失败按原400/413/415返回。上传multipart使用独立的文件/字段限制，不受100KB正文门禁替代。请求日志只记录ID、方法、状态、耗时和异常类型。配置名称与占位示例见[.env.example](.env.example)，不会隐式读取本地.env；每个活动进程须共享相同Snowflake epoch，时间回拨或单毫秒超过4096个ID时明确失败，见[Task2报告](docs/versions/v1/task-2-report.md)。
