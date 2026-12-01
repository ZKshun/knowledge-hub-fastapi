# v2 Task 3：RustFS / S3 适配

日期：2026-12-01。来源固定为 NestJS `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`，先依据 [源码映射](source-mapping.md) 和 Task 3 计划实施。**这是移植不是重写，不顺便优化；先映射再代码；不确定先查原版。** 本报告只覆盖对象存储适配，不表示 v2 或 Python 上传 HTTP 已验收。

## 需求与实现链路

| 需求 | 入口与实现 | 存储/失败行为 | 响应与验证 |
| --- | --- | --- | --- |
| 保留七个 RUSTFS 环境变量 | `core/config.py` 的 `rustfs_*` 字段，`.env.example` | 仅不区分大小写的精确 `false` 关闭；空串、`0`、`no` 仍开启；密钥用 SecretStr，不隐式读 dotenv | 配置单元测试覆盖原转换与日志/表示脱敏 |
| 生命周期与首次 bucket 创建 | `RustfsStorage(settings)` → `initialize()` → `_ensure_bucket()` | 构造不连网；初始化 HEAD 失败后 CREATE，初始化异常记录类型并保留后续上传重试；启动方可后台调度 initialize | 真实原版 HEAD404→CREATE200、重复 HEAD200；Python SDK 错误注入证明初始化失败不禁用上传 |
| 原文件/图片原字节上传 | `upload_bytes(data, file_name, content_type, prefix)` | 每次 HEAD→必要时 CREATE→PUT，保留 Body、ContentLength、ContentType、path-style；不创建公开策略、不删除对象 | 21 条真实原版成功观测逐项比对 Python 对象键，认证 GET 回读 SHA256/长度/MIME |
| 原键名与 URL | `client.py::_object_key`、`_extension` | 本地日期、随机 UUID、64 UTF-16 单元清洗名、Node 后缀语义、prefix 首尾斜杠；public URL 只去一个末尾斜杠 | ASCII、中文、emoji、多点、隐藏名、尾点、无后缀 MIME、长名、空 prefix、public URL 多斜杠均有原版实证 |
| 错误与并发 | `_ensure_bucket`、`_storage_failure` | HEAD 任意错误后尝试 CREATE；仅忽略原 message 正则匹配的 bucket 已存在错误；SDK service message 不带 Python 包装；已上传对象保留 | 真实无效 bucket、凭据、拒绝连接错误与原 message 一致；并发首次上传产生两个不同对象；后续失败不删除它们 |
| 不阻塞事件循环与关闭 | `_run`、`close` | 共享同步 SDK 在 `asyncio.to_thread` 中调用；取消请求不宣称线程已停止，close 等待在途调用后关闭连接池 | 用受控阻塞 SDK 边界证明事件循环可继续，取消调用后 close 不提前返回；无存储响应伪造 |

生产公开边界为 `RustfsStorage(Settings)`、`is_enabled()`、异步 `initialize()` / `upload_bytes()` / `close()`，满足 `ingestion/models.py::ObjectStorage`。`ObjectStorageError` 与 `ObjectStorageUnavailable` 位于 `integrations/object_storage/errors.py`；Task 5 的 HTTP 层负责将不可用错误映射为原 503，原文件上传失败则按原用例包装。Task 3 没有修改应用装配或上传路由。

## 证据与 TDD

`tests/fixtures/contracts/v2/storage/` 是原始采集紧凑目录的 **30 个文件逐字节复制**：29 条观测及 manifest。22 个原版服务场景包含 27 次上传尝试（21 成功、6 错误）；另 7 个原版真实 HTTP 场景包括 TXT、中文 MD、双图 PDF、仅图片 PDF、SQL 失败后对象保留，以及两种解析失败。完整请求/对象字节及数据库快照留在本机 `.local/v2-storage-baseline/`；紧凑 HTTP 请求可按 recipe 重建，导出时已与原请求逐字节核验。

证据完整性测试检查固定 source SHA 和全部 29 个观测文件 SHA256。成功期望来自旧版响应；未用 Python 自己生成的新结果替代原版基线。直连采集仅观察 SDK 调用后委托原始网络实现，HTTP 采集没有替换应用、数据库或对象存储。

执行记录：

- 首轮配置/适配测试实际 RED；复制固定证据后为 **39 failed、1 passed**，失败来自尚不存在的 S3 设置与适配模块。
- 最小实现后 **40 个单元测试通过**。
- 真实 RustFS 集成 **5 项通过**，包含 21 个逐对象旧版对照；没有删除测试 bucket 或对象。
- SDK 默认值复核发现 boto3 默认 60 秒连接/读取超时不同于锁定 `@smithy/node-http-handler@4.9.7` 的未设置超时。先补断言取得 `60 is not None` 的 RED，再显式设为 `None` 保留原版语义。SDK standard retry 总尝试次数固定 3，与原默认一致，未增加业务重试。
- 最终 Task 3 的组合测试、覆盖率和静态检查见本报告下方实测记录。全项目回归由主控制器在并行任务集成后统一执行；本代理曾启动全套测试，在收到协调要求后立即中断，**该中断运行不作为成功证据**。

计划中的集成测试文件名调整为 `tests/integration/test_object_storage_integration.py`：原计划与 unit 文件同名，现有测试目录不是包，pytest 会出现模块名冲突。只调整本测试名称，未改全局 import 模式。

## 真实设施与复现

原版采集与本轮 Python 集成使用专属 `kh-fastapi-v2-storage-test` 项目、回环端口 59000。镜像由原配置的官方 latest 拉取后固定为：

`rustfs/rustfs@sha256:69bd3c4d8d79b74723bfd68c9fbd9085155d4d4b44a5a136d87502f3075cc68c`（镜像标识 v1.0.7）。

`deploy/compose.test.yml` 新增 `object-storage` profile，挂载独立命名卷到镜像已分配 UID10001 的 `/data`。该配置另用全新 `kh-fastapi-v2-compose-check` 项目、59002 端口实测 healthy 后停止，卷保留；没有修改 59000 原基线容器。启动前检查端口空闲；已有本轮 59000 服务时直接复用，不再启动同端口的新项目。

```powershell
docker compose -p kh-fastapi-v2-test --profile object-storage -f deploy/compose.test.yml up -d --wait rustfs
$env:KH_RUN_OBJECT_STORAGE_TESTS='1'
uv run --locked pytest tests/unit/test_object_storage.py tests/integration/test_object_storage_integration.py -q --cov=knowledge_hub.integrations.object_storage --cov-report=term-missing --cov-fail-under=85
```

Windows 临时目录权限不同的环境给 pytest 指定新的项目内 `--basetemp`、`-o cache_dir`。集成测试只访问固定 127.0.0.1:59000，使用随机新 bucket 和合成凭据；不读取业务配置，不清空已有对象。未设置 `KH_RUN_OBJECT_STORAGE_TESTS=1` 会明确 skip，不能据此声称真实 S3 已验证。

SDK 使用 boto3 1.44.15；mypy-boto3-s3、boto3-stubs、botocore-stubs 由主控制器统一锁定，无自制宽泛 Any 类型屏蔽。共享客户端与显式 Session 的线程边界依据 [Boto3 客户端文档](https://docs.aws.amazon.com/boto3/latest/guide/clients.html)，重试/超时设置依据 [botocore Config](https://docs.aws.amazon.com/botocore/latest/reference/config.html)，service message 从 [ClientError 响应](https://docs.aws.amazon.com/boto3/latest/guide/error-handling.html) 提取；最终兼容期望仍以固定原源码和运行证据为准。

## 已知边界与未运行项

- 原版返回对象 URL 后没有设置 bucket 公开策略：真实匿名 GET 为 403；异常多斜杠 URL 为 400。Python 同样不擅自开放对象权限。
- 原版的 `pdf-images.pdf` 抽图模式存在未决挂起：原 HTTP 等待 45 秒无响应，早先 parser 证据也超时；单独保存，不当作 HTTP 错误响应。Task 3 没有修复或隐藏该解析差异。
- 无效 bucket、凭据和拒绝连接故障使用真实 RustFS/网络；CREATE 并发已存在的 message 分支及初始化失败后重试另用 SDK 边界错误注入覆盖，未伪称这部分是服务器故障演练。
- 本 Task 未接入 Python 上传 HTTP、未完成所有解析器、未改变 schema 或对象补偿规则，未宣称整个 v2 通过。
- 本 Task 未对长期黑洞连接做等待实验；保留原 SDK 未设置超时的行为，运维生命周期遇到仍在途的请求可能持续等待，不能宣称已增加有限超时取消。

## 首次实现验证

最终组合检查为 **45 passed in 38.71s**（40 单元 + 5 真实 RustFS 集成），对象存储模块语句与分支覆盖率 **95.45%**，达到 85% 门槛。完整输出保存在 `.local/v2-storage-baseline/task3-final-002.log`、`task3-final-coverage.json`。Ruff format/check 与 mypy strict 对本 Task 生产文件通过；Compose probe healthy 后正常停止。该结论限定于 Task 3，没有将并行中的其他模块算作已验收。

## 独立审查修复 round 1

独立审查提出 Important 2 项（Critical 0 / Minor 0）。先核对固定源码及运行证据，再逐项补 RED、修复、GREEN；本轮只修改本 Task 文件，不涉及 HTTP、解析器或数据库。

1. **Node 后缀兼容。** `ntpath.splitdrive` 把数字冒号与完整 UNC share 当作 drive，导致 `1:.txt`、`0:.pdf`、`_:.png` 和 `//server/share.txt` 丢失原后缀。原 `rustfs.service.ts` 使用运行平台的 Node `path.extname`，因此 Windows 仅跳过 ASCII 字母盘符且识别两种分隔符；POSIX 不处理盘符，反斜杠是普通字符。修复 `_extension` 保留这些差别，不额外清洗或拒绝直接调用的名称。HTTP 中 Multer 的 basename 行为仍由上传层处理。
2. **关闭取消保护。** 修复前 Python `close` 的 gather 被取消时会取消跟踪 Task，但同步 PUT 线程仍在执行，第二次 close 可提前关闭连接池。现对 gather 使用 shield，关闭取消不传播给在途线程跟踪任务；再次关闭继续等待 PUT 真正结束。受控线程测试同时验证关闭期间/关闭后的新上传被拒绝，旧 PUT 成功完成后才关闭连接池。没有新增上传补偿、删除对象或业务重试。

新证据 `storage/supplement/extname-platforms.json` 是锁定 Node **22.23.2** 在本机 Windows 实际调用 `path.extname`、`path.win32.extname`、`path.posix.extname` 的 **21 个名称 × 两种显式平台语义** 输出。该证据是 Node builtin 探针，**不是新增 S3 上传或在 POSIX 主机启动原版的证据**。文件 SHA256 为 `e81acdcaa6af90a7bbf47700be7adee241bad3f5293f00e98d947dd53870f7cd`；采集脚本在 `.local/v2-storage-baseline/extname-probe.cjs`，源方法 hash 同时保存在 JSON。原有 29 条 S3/HTTP 观测与 manifest 未改写。

RED 记录：后缀对照最初还发现新中文 fixture 读取缺少显式 UTF-8 的测试问题，修正测试编码后重新在旧实现执行，得到 **6 failed / 1 passed**（`task3-fix1-ext-red-002.log`）；修复后 7 项通过。关闭取消回归在旧实现得到 **1 failed**，失败原因为旧 PUT 未结束而第二次 close 已返回（`task3-fix1-close-red.log`）；修复后与原上传取消回归共 2 项通过。

本轮最终仅执行 Task 3：**53 passed in 39.60s**（48 单元 + 5 真实 RustFS 集成），对象存储模块语句与分支覆盖率 **95.60%**。日志为 `.local/v2-storage-baseline/task3-fix1-final.log`，覆盖数据为 `task3-fix1-coverage.json`。Ruff format/check 与 mypy strict 通过。未运行全项目回归；保留 59000 存储及原版 3102/3103 服务，没有删除既有对象。

限定复审round1已完成：两项均ADDRESSED，修复引入Critical/Important为0；独立48单元再运行通过，双平台各3905个extname输入与固定Node均0差异。报告.local/v2-task3-review.md。下一步是root的HTTP/解析集成与完整版本门禁，不代表v2已验收。
