# v2 上传、解析与草稿创建学习讲义

这堂课从一份带图片的《巡检报告.pdf》开始：客户端把文件和分类等字段一起发给 FastAPI，服务端提取内容、上传图片与原文件，再把结果保存为可查询的草稿。换成 Word、Excel 或 PowerPoint 时，入口和草稿存储相同，文件内部的读取规则不同。

本文解释当前实现如何协作，不作为版本验收声明。真实门禁、执行环境、未运行项及发布状态统一见[验收记录](acceptance.md)；安装、启动与请求命令见[CLI 实测记录](cli-verification.md)。两份记录由本版集成负责人汇总，不能从本文的流程图推断测试或合并已经完成。

## 1. 主要需求闭环：从文件得到可读取的草稿

v1 已提供文档的创建、列表、详情、修改和软删除。v2 在它前面接入“文件 → 内容”这段流程，继续使用既有文档用例和 PostgreSQL/MongoDB 存储，不另建一套上传文档数据库。

| 需求 | 贯穿示例中的结果 | 需要理解的技术 |
| --- | --- | --- |
| 单文件上传与元数据校验 | 接收 `file=巡检报告.pdf`，另收分类、作者等字段；输入不合规时按原接口报错 | FastAPI `Request`、multipart 流读取、Pydantic 模型和校验顺序 |
| 六种格式提取内容 | PDF 得到分页面文本和图片链接；Office 文件使用各自规则得到 Markdown | 扩展名分发、同步解析的线程边界、各格式专属 fallback |
| 可选对象存储 | PDF 图片和原 PDF 分别进入 RustFS；关闭存储仍可创建文字草稿 | S3 API、对象键、Content-Type、客户端生命周期 |
| 复用 v1 创建草稿 | 标题来自文件名，状态固定为草稿；正文进 Mongo，元数据进 PostgreSQL | 应用用例、领域命令、双库关联和既有恢复机制 |
| 返回结果并继续使用文档 | 收到字符串 `documentId`，随后用原有详情、列表、修改和删除接口 | camelCase 响应、UTF-16 长度/预览、接口复用 |
| 失败与取消后状态可解释 | 分清“跳过一张图”“整次上传失败”“数据库写入待恢复”和“在途线程尚未结束” | 异常边界、异步取消、连接释放和副作用顺序 |

这份 PDF 可以含有两页共用的图片对象。固定原版在这种情况下存在等待错误图片队列而挂起的问题；[D039](../../refactor/decisions.md)是本版**唯一获准修复的原版缺陷**。Python 可以完成该类文件的解析，但这不能写成“与原版超时完全一致”。原始四份超时观测仍保留，修复由单独用例证明。其他格式、错误、返回字段和存储行为继续按固定原版移植。

本版不包含分块、Embedding、向量检索、RAG 问答、审核、权限或异步处理队列；也不新增附件表或持久化 `fileUrl` 字段。范围和来源分别见[规格](spec.md)、[上传映射](source-mapping.md)及[解析映射](parser-mapping.md)。

## 2. 文件树：沿着请求读代码

下面以 v2 起点、已合并的 v1 `main=c5ba6c2` 为比较基准，覆盖 v2 已提交及当前待集成的实现。`新增`/`修改`表示相对 v1 的变化，不表示已经提交、验收或发布。讲义编写时分支为 `v2`，核验 HEAD 为 `2691365`，后续完整集成 SHA 由验收记录保存。

```text
knowledge-hub-fastapi/
├── src/knowledge_hub/
│   ├── app/
│   │   ├── factory.py / lifespan.py             修改：装配上传模块与存储生命周期
│   │   └── error_handlers.py                    修改：上传 400/413 错误外形
│   ├── core/config.py / text.py                 修改：RustFS 设置、共享 JS 字符串语义
│   ├── integrations/object_storage/             新增：3 个 Python 文件
│   │   ├── client.py                           RustfsStorage、S3 调用及关闭
│   │   └── errors.py                           存储边界错误
│   ├── integrations/png_codec/                  新增：原固定压缩依赖的私有Python绑定
│   └── modules/
│       ├── documents/
│       │   ├── models.py / transport.py          修改：共享空白定义、上传路径适配
│       │   └── service/store/writes/recovery 等  复用：v1 草稿、双库写入与恢复
│       └── ingestion/                           新增：含子目录共 34 个 Python 文件
│           ├── router.py / schemas.py           HTTP 入口、元数据和返回模型
│           ├── multipart*.py                    分块、part headers、大小与字段规则
│           ├── service.py / dispatcher.py       上传顺序、格式分发和结果检查
│           ├── models.py / errors.py            文件数据、存储协议、用例错误
│           ├── markdown.py                      标题、文件名和原 Markdown 规则
│           └── parsers/
│               ├── text.py                      TXT / MD
│               ├── docx.py / html_*.py           Mammoth → Turndown/GFM 规则
│               ├── xlsx.py / pptx.py             ExcelJS 兼容读取、PPTX ZIP 主路径
│               ├── zip_compat.py                JSZip 条目/名称/压缩语义
│               ├── office_*.py                  Office fallback 的 ZIP、AST、Markdown
│               └── pdf*.py                      解码、文本、bidi、图片、表格和编排
├── tests/
│   ├── unit/ingestion/                          新增解析、格式和生命周期断言
│   ├── unit/test_object_storage.py               新增存储边界断言
│   ├── integration/test_object_storage_integration.py  新增真实 S3 对照
│   ├── contract/test_v2_upload.py                新增 HTTP 与双库对照
│   ├── e2e/test_upload_lifecycle.py              新增 HTTP、正文、原文件和图片闭环
│   └── fixtures/contracts/v2/                   新增固定原版输入、结果与哈希
├── scripts/legacy_v2/                            新增原版验证、启动和采集工具
├── typings/                                     新增缺少上游类型的解析 SDK 声明
├── .env.example / deploy/compose.test.yml         修改：配置样例和隔离 RustFS profile
├── pyproject.toml / uv.lock                      修改：锁定解析与 S3 依赖
├── hatch_build.py / native/ / vendor/            新增：构建包内固定Chromium PNG依赖
└── THIRD_PARTY_NOTICES.md / licenses/third-party/ 新增派生规则的来源与许可原文
```

文件树按职责收拢了重复样本。编写时各证据目录的实际文件数如下，包含 recipe、manifest、不同模式观测和历史补证，**不等于独立测试数或需求数**：

| 证据目录 | 文件数 | 为什么不能逐文件当作一项功能 |
| --- | ---: | --- |
| `http` | 53 | 52 份请求/响应/双库观测加 manifest |
| `parser` | 157 | 同一个输入可分别运行 parser、service、图片成功/失败模式；另含原始 PNG 与生成脚本 |
| `docx-supplement` | 63 | 历史边界采集与当前补证分别保留，同名样本可能出现在不同采集目录 |
| `xlsx-supplement` | 17 | 历史值样本、10 项重采观测、边界输入、recipe 与 manifest |
| `office-fallback` | 65 | 主路径与 fallback 观测分开，含原始 AST 和重复条目修复补证 |
| `pdf-diagnostics` | 18 | 5 份合成 PDF、原版结果、3 份 PNG、采集/校验脚本与说明 |
| `storage` | 31 | 原版直接 S3/HTTP 观测及 Node 路径规则补证 |
| `multipart-supplement` | 6 | 原版附加头部/流边界观测及采集说明 |

阅读时先看 [service.py](../../../src/knowledge_hub/modules/ingestion/service.py)中的业务顺序，再沿函数调用进入 parser 或存储。`documents/models.py` 的改动只是复用同一套 JS 空白定义；v2 没有改写 v1 的字数规则，也没有为上传增加数据库迁移。

## 3. 每项需求的实现链路：发起 → 流转 → 结束

### 3.1 请求如何变成“文件 + 元数据”

客户端使用 `POST /documents/upload/parse`，multipart 的文件字段固定叫 `file`。`Request` 提供异步字节流，上传层逐块解析 part；文件内容最终仍收集为内存中的 `bytes`，这不是把 HTTP 文件流直接转发到 S3。

```mermaid
flowchart TD
    A[客户端发送 multipart 请求] --> B[FastAPI ingestion.router.upload]
    B --> C[read_upload / MultipartStream 解析 part]
    C -->|头部、字段名或边界错误| E[UploadError → 原 400 JSON]
    C -->|文件达到 50 MiB| F[UploadError → 原 413 JSON]
    C --> D[UploadedDocument 与 raw_meta]
    D --> G[Pydantic UploadParseRequest 校验元数据]
    G -->|校验失败| H[LegacyValidationError → 400 消息数组]
    G --> I[检查是否取得 file]
    I -->|缺文件| E
    I --> J[上传用例检查空 bytes、解码文件名、检查扩展名]
    J -->|通过| K[进入 FileParser]
    J -->|失败| E
```

这里没有直接依赖 FastAPI 默认表单校验来决定错误，因为要保留原 Multer/Busboy 的字段、大小边界和错误顺序。文件在**达到** 50 MiB 时就拒绝，普通字段达到 1 MiB 时也拒绝；不能把限制误写成“小于等于 50 MiB 均可上传”。两个文件、错误的文件字段、缺少结束 boundary 各有自己的错误。

元数据只接受 `categoryId/teamId/authorId/tags/remark/createBy/isPublic`。前六项是可选字符串；`isPublic` 对表单文本只认 `true/1/false/0`，不擅自接受 `TRUE` 或去掉两边空格。上传者不能借此覆盖标题、正文或状态。尤其注意：元数据校验在“缺文件”检查之前，所以同时缺文件又带非法元数据时，先出现的错误仍由元数据决定。

后缀决定分发，MIME 不代替后缀判断。文件名按原 Latin1/UTF-8 规则恢复后，《巡检报告.pdf》得到扩展名 `pdf`，稍后生成标题“巡检报告”。实现入口是 [multipart.py](../../../src/knowledge_hub/modules/ingestion/multipart.py)和 [schemas.py](../../../src/knowledge_hub/modules/ingestion/schemas.py)；对应证据是 [HTTP 契约测试](../../../tests/contract/test_v2_upload.py)及 [multipart 补证](../../../tests/fixtures/contracts/v2/multipart-supplement/)。这些测试不仅比较状态码，也比较原错误正文及双库净增。

### 3.2 六种格式为什么各走自己的读取路径

`FileParser` 的共同职责是选 parser、处理线程边界，并检查最终结果是否只含 JS 空白。它不统一清理所有格式的正文，因为这种“统一”会改变原有 TXT、Markdown 和 XLSX fallback 的内容。

```mermaid
flowchart TD
    A[已校验的 UploadedDocument] --> B[FileParser 按后缀分发]
    B --> P[PDF：文字几何 → 可选图片 → 表格附录]
    B --> D[DOCX：Mammoth HTML → Turndown/GFM → clean]
    B --> X[XLSX：openpyxl 加 ExcelJS 兼容规则]
    B --> T[PPTX：JSZip 规则及 slide 正则读取]
    B --> S[TXT / MD：UTF-8 replacement 解码]
    X -->|主路径抛异常| O[Office fallback：ZIP → AST → Markdown]
    T -->|主路径抛异常| O
    O -->|XLSX 原样返回| R[取得正文]
    O -->|PPTX clean_markdown| R
    P --> R
    D --> R
    X -->|主路径成功| R
    T -->|主路径成功| R
    S --> R
    R --> C{JS trim 后是否非空}
    C -->|否| E[400：解析结果为空]
    C -->|是| F[保留 parser 返回内容，交回上传用例]
```

| 格式 | 主路径及内容特点 | fallback / 图片边界 |
| --- | --- | --- |
| PDF | 保留固定 PDF.js/pdf-parse 的文字排列、分页及表格拼装规则 | 没有 Office fallback；图像批处理或单图失败可保留文字；图片可上传 RustFS |
| DOCX | Python Mammoth 负责读文档，HTML 层保留 Turndown/GFM 的列表、空白和表格规则 | 没有 Office fallback；图片是正文内的 data URI，不另上传 RustFS |
| XLSX | 保留 sheet 顺序、稀疏列、合并格、公式缓存及原始 Excel 日期序号 | 主路径**抛异常**才 fallback；fallback Markdown 原样返回，调用方不再 clean |
| PPTX | slide 按文件数字排序，依原正则提取标题、段落和表格 | 主路径异常，包括没有 slide，才 fallback；fallback 后调用 clean；不另上传图片，fallback 可保留原图片文件名链接 |
| TXT | UTF-8 replacement 解码，不做编码探测 | 无 fallback；首尾空白、BOM 和 CRLF 不统一清理 |
| MD | 与 TXT 使用同一解码路径，保留原文 | 无 fallback；不重新渲染或“修正”Markdown |

例如，把《巡检报告.pdf》换成《巡检统计.xlsx》时，公式取缓存值，不运行公式计算引擎。空 sheet 仍可生成标题；没有 sheet 的工作簿若主路径成功返回空串，随后被共同的非空检查拒绝，不能因为结果空就擅自启动 fallback。某些非 ZIP 内容经过原 Office fallback 反而能得到 `---\n---`，也不能自行改成“一切损坏文件均拒绝”。

DOCX 与 XLSX 都使用 [zip_compat.py](../../../src/knowledge_hub/modules/ingestion/parsers/zip_compat.py)，但消费方式不同：DOCX 按需解压；ExcelJS 会先读取所有非目录条目，所以 XLSX 也会因未被工作表引用的坏压缩条目失败。共享底层工具不意味着合并这些行为。

同步 DOCX、Office 和文本解析通过 `asyncio.to_thread` 调用；PDF 把解码、抽图和表格等同步工作放入线程，再异步等待逐张上传。这样 HTTP 事件循环能继续响应其他请求，并不意味着底层解析器变成了原生异步实现。细节和证据见 [DOCX 报告](docx-implementation.md)、[PDF 报告](pdf-implementation.md)、[Office fallback 映射](office-fallback-mapping.md)及 [parser 原版档案](../../../tests/fixtures/contracts/v2/parser/README.md)。

### 3.3 PDF 图片与原文件为什么分两次进入 RustFS

继续看《巡检报告.pdf》。当 RustFS 开启时，PDF parser 先尝试抽取内嵌图片：宽和高都必须超过 50 像素，按页和出现顺序生成 PNG；每张上传成功后，把 URL 放进对应页的 Markdown。图片名类似 `pdf_img_p1_0.png`，对象前缀为 `pdf-images`。这不是把整页截图当作图片，也没有 OCR。

相同像素不一定得到相同PNG字节：压缩器也参与输出。Windows的Skia内置依赖已与原Canvas一致；Linux的Skia wheel使用系统zlib，因此 `pdf_png.py` 保留其真实过滤后像素行，再通过原版固定Chromium压缩依赖生成IDAT，沿用原窗口、CMF和8192字节分块规则。依赖在构建时放入Python包的私有库，业务运行不需要Node，也不替换系统zlib。21个原版双平台PNG均按完整字节比较；原理、来源及构建验证见[跨平台记录](pdf-linux-ci.md)。

```mermaid
flowchart TD
    A[PDF 同步解码取得页文字与几何] --> B{RustFS 是否开启}
    B -->|否| C[只拼文字及可检测表格]
    B -->|是| D[PDFium 抽图，Skia与固定压缩依赖编码 PNG]
    D -->|批处理失败| C
    D --> E[按页顺序逐张 upload_bytes，前缀 pdf-images]
    E -->|某张失败| F[跳过该图，继续后续图片]
    F --> E
    E -->|完成| G[每页文字与成功图片 URL 组成 Markdown]
    G --> H[表格附录；失败则保留已有正文]
    C --> H
    H --> I[FileParser 非空检查通过]
    I --> J{RustFS 是否开启}
    J -->|否| K[fileUrl 为 null]
    J -->|是| L[上传原始 PDF bytes，前缀 documents]
    L -->|失败| M[400 原文件上传失败；已有图片不删除]
    L -->|成功| N[fileUrl 为原文件 URL]
    K --> O[进入草稿创建]
    N --> O
```

原文件上传属于 [上传用例](../../../src/knowledge_hub/modules/ingestion/service.py)，发生在解析成功之后。它保存收到的原始字节，不把 Markdown 替换成“原文件”。DOCX/XLSX/PPTX 同样可保存原文件，只是不会借用 PDF 的图片上传路径。

[RustfsStorage](../../../src/knowledge_hub/integrations/object_storage/client.py)通过 boto3 使用 S3 path-style 地址。每次上传先 HEAD bucket，失败后按原逻辑尝试 CREATE；已存在类错误可继续 PUT。对象键由前缀、服务端本地日期、处理后的文件名和 UUID 组成；PUT 明确带字节长度及内容类型。返回 URL 使用配置的公开地址或 endpoint 拼出，**生成 URL 不代表已配置匿名可读权限**；存储适配器不自动开放 bucket。

七个 `RUSTFS_*` 设置统一由 [Settings](../../../src/knowledge_hub/core/config.py)读取；关闭开关时不创建 SDK 客户端，PDF 不走图片上传，原文件的 `fileUrl` 返回 null。开启存储后的真实对象字节、键名结构和 MIME 对照见 [Task 3 报告](task-3-report.md)与 [S3 集成测试](../../../tests/integration/test_object_storage_integration.py)。

### 3.4 解析结果怎样进入 v1 的双库草稿

“上传成功”不能止于拿到 Markdown。用例要调用 v1 的 `create_document`，形成后续详情和列表能读取的文档。`CreateDocumentCommand` 的标题来自文件名，正文来自 parser，附带允许的元数据，状态明确为 `DRAFT=0`；客户端不能通过上传字段改成已发布。

```mermaid
flowchart TD
    A[正文与可选原文件 URL 已就绪] --> B[CreateDocumentCommand：标题、正文、元数据、DRAFT]
    B --> C[v1 create_document：字符串 ID、时间、字数]
    C --> D[PostgresMongoDocumentStore / WriteCoordinator]
    D --> E[文档锁、pending 检查、PostgreSQL prepare 操作日志]
    E --> F[MongoDB 写入完整正文与 content 元信息]
    F --> G[PostgreSQL 写文档元数据及 content_id]
    G --> H[同一 SQL 事务标记 completed 并提交]
    H -->|成功| I[返回 DocumentDetail → 上传响应]
    F -->|写入异常| R[v1 恢复：核对提交结果、条件补偿或保留 pending]
    G -->|写入异常| R
    H -->|提交结果不确定| R
    R --> J[不返回 201；沿原错误边界结束]
    R -.不管理对象删除.-> S[RustFS 已上传对象继续保留]
```

PostgreSQL 保存标题、分类、状态等元数据；MongoDB 保存完整 Markdown/文本及正文长度、摘要等字段。文档 ID 与 `contentId` 把两边关联起来。SQLAlchemy 的一次事务不能同时提交 Mongo，因此这里继续使用 v1 的持久操作日志和条件恢复；SQL 提交结果不确定时，要先核对真实结果，不能见到异常就断言“两个库都已回滚”。相关机制见 [v1 学习讲义](../v1/implementation-flow-report.md)。

必须分清两个 URL：

- **原文件 `fileUrl` 只在本次上传响应中返回。** 命令、PG 表和 Mongo 正文记录没有为它新增字段，详情接口也不返回这个字段。
- **PDF 图片 URL 是 Markdown 的一部分。** 因而会跟随正文进入 Mongo，读取详情时仍能看到 `![](URL)`。

例如 `categoryId` 是字符串但内容不能被数据库接受，可能在原文件和图片都已上传后才出现 SQL 错误。原版不删除这些对象，Python 也不新增 S3 补偿。双库恢复处理文档的一致性，不能被误读成“回收所有已上传文件”。[真实上传闭环测试](../../../tests/e2e/test_upload_lifecycle.py)逐项比较 HTTP、双库关联与 S3 对象；[HTTP 契约测试](../../../tests/contract/test_v2_upload.py)明确断言数据库和详情中没有 `fileUrl`。

### 3.5 响应结束后，用户怎样继续使用文档

草稿持久化完成后，`UploadResult` 用 Pydantic 别名生成 camelCase JSON，HTTP 状态为 201。它提供定位文档和显示预览所需的信息，完整正文通过 v1 的详情接口读取。

```mermaid
flowchart LR
    A[双库草稿创建成功] --> B[UploadResult → HTTP 201]
    B --> C[客户端取得 documentId]
    C --> D[GET /documents/id：组合元数据与正文]
    C --> E[GET /documents：列表看到新草稿]
    C --> F[PATCH /documents/id：继续编辑]
    C --> G[DELETE /documents/id：v1 软删除]
    G --> H[后续详情 404；原对象仍保留]
```

| 响应字段 | 来源与含义 |
| --- | --- |
| `documentId` | v1 生成的字符串 ID，不转成可能丢精度的 JSON 数值 |
| `title` | 文件名去掉最后一个有效后缀，保留原标题默认规则 |
| `fileUrl` | 原文件上传 URL，或存储关闭时的 null；不持久化 |
| `fileSize` / `fileExtension` | 收到的文件字节数 / 小写扩展名 |
| `contentLength` | 正文的 UTF-16 code unit 数量，与原 JS `length` 一致 |
| `contentPreview` | 正文前 200 个 UTF-16 code unit，与原 JS `slice` 一致 |
| `status` | 草稿状态 0 |

这里的“200”不是 Python 的 200 个 Unicode 字符。Emoji 等字符可能占两个 UTF-16 单元；预览甚至可能切在代理对中间。共享 [core/text.py](../../../src/knowledge_hub/core/text.py)保留这个边界，使 HTTP 预览、正文长度和原版一致。完整内容与 Mongo 写入中的字符处理仍沿用 v1 的既有规则。

本版没有替换 v1 的五个接口；上传只是增加一种创建草稿的入口。验证既要看到 POST 返回 201，也要读取详情、查列表、核对实际数据库；删除后还要确认文档不可见而 S3 对象未被擅自删除。这些断言位于同一个[上传 E2E](../../../tests/e2e/test_upload_lifecycle.py)，具体运行结果由验收记录提供。

### 3.6 失败、任务取消和应用关闭分别意味着什么

失败发生在哪一步，决定哪些副作用已经发生。不能把所有异常都解释为“没有保存任何东西”。

| 停止或降级位置 | HTTP / 调用结果 | 已有数据与后续动作 |
| --- | --- | --- |
| multipart、元数据、缺文件、空文件或不支持后缀 | 原 400；达到文件上限为 413 | 未进入 parser、对象上传或草稿创建 |
| 格式主路径失败 | XLSX/PPTX 可进入各自 fallback；其他格式按原解析错误返回 400 | 不是所有 parser 都 fallback；最终为空也有独立错误 |
| PDF 抽图批次或单图上传失败 | 继续拼文字/成功图片；若最终无有效内容，再由非空检查拒绝 | 单图失败不停止后续图；已成功的图不撤销 |
| PDF 表格检测失败 | 保留此前文字和成功图片 | 不因附加表格失败丢掉已解析正文 |
| 原文件上传失败 | 400，消息带“原文件上传失败” | 不创建草稿；解析阶段已经上传的图片保留 |
| 双库写入失败 | 沿 v1 错误路径结束；数据库类未处理异常为原 500 外形 | 文档写入按 v1 核对/恢复；已成功上传的图片与原文件保留 |
| 请求任务在持久化前收到取消 | `CancelledError` 向上传播，不伪装成普通 400 或成功 | 不继续执行后面的草稿步骤；已启动的同步线程可能仍完成解析或 PUT |
| 持久化进行中取消或中断 | 不能承诺没有写入 | SQL 连接不带未知事务状态回池；可能保留 pending，交给 v1 恢复核对 |

`asyncio.to_thread` 让同步工作离开事件循环，但取消等待不能强杀线程。对象存储因此跟踪正在执行的 SDK 调用，并用 `shield` 防止请求取消丢掉这些调用的跟踪状态。应用关闭时先停止接收新的存储操作，等待已开始的操作结束，再关闭 SDK 连接池。

```mermaid
flowchart TD
    A[FastAPI lifespan 启动] --> B[创建共享 RustfsStorage 与 FileParser]
    B --> C[后台 initialize 确认 bucket，不阻塞 HTTP 就绪]
    C --> D[请求通过 to_thread 解析或调用 SDK]
    D -->|请求任务取消| E[取消向上传播；在途同步工作可能继续]
    E --> F[Storage 保留 pending Task 跟踪]
    D -->|正常完成| G[交回 parser / 上传用例]
    B --> H[应用退出 lifespan]
    H --> I[取消初始化等待，调用 storage.close]
    F --> I
    I --> J[拒绝新上传，shield 等待 pending 完成]
    J --> K[关闭 SDK，再释放其余应用资源]
```

`lifespan` 只负责关闭自己创建的存储实例；测试或调用者注入的实例由调用者管理。PDFium 的原生文档、页和图像句柄在自己的作用域内关闭，抽图还使用进程内互斥锁，避免把库的非线程安全操作并发执行。同步 SDK 沿用原版未设置连接/读取超时的规则，因此“等待在途调用”不是一个新增的有界超时承诺。

这些边界由 [ingestion 生命周期测试](../../../tests/unit/ingestion/test_ingestion_lifecycle.py)、[对象存储测试](../../../tests/unit/test_object_storage.py)和 [PDF 取消/并发测试](../../../tests/unit/ingestion/test_pdf_parser.py)分别验证。测试中主动取消任务的结果，不等同于宣称任何网络断开都会在相同时间取消服务端任务。

## 4. 总结：实现、证据与验收各自回答什么

这条上传链的核心分工是：**FastAPI 接住请求，Pydantic 校验元数据，parser 解释文件，RustFS 保存对象，v1 文档用例创建草稿，双库存储与恢复机制保证文档状态可解释。** 图中每一层都有自己的结束条件，尤其是图片上传的可降级、原文件上传的必经成功和草稿写入的恢复边界。

验证也分层：固定原版档案证明“应该输出什么”；解析器测试比较完整正文、错误与 PNG 字节；HTTP 契约测试比较响应和双库副作用；真实 S3/E2E 再检查上传顺序、对象字节和后续文档查询。普通 mock 或仅返回 201，不能替代后三类证据。证据入口集中在[契约基线](contract-baseline.md)、各格式报告及[验收记录](acceptance.md)。

本文按实际实现、映射和断言编写；以下区分历史本地全套与最新完整CI。本次文档收口没有改变生产代码，也没有为文字修改重复运行本地门禁：

| 验证层 | 已取得的结果 | 结论范围 |
| --- | --- | --- |
| 完整本地测试一轮 | 998 passed、0 skipped，覆盖率 92.89%，338.57 秒 | 该轮实际执行的全套；日志 `.local/v2-full-002.log`，命令与环境由验收记录保存 |
| 全套之后新增的闭环回归 | D039 跨页共享图片 HTTP 1 passed；原文件上传失败真实集成 3 passed | 后者分别覆盖无效 bucket、凭据和拒绝连接，检查 400 前缀及零双库净增；这是分次验证，不能写成已经跑过一轮 1002 项全套 |
| 静态检查与依赖 | Ruff 227 文件 format/check、strict mypy 100 源文件、uv 74 包锁检查通过 | 最新代码CI实际执行；不代替运行时验证 |
| 分发包 | Windows与Linux平台wheel、同一sdist跨平台重建通过 | 18份第三方许可逐字节保留，异平台native产物排除，C源码变更触发editable重建；生产没有Node依赖 |
| 完整Linux CI | 1006 passed、0 skipped、92.82%，123.21秒；静态、源码包/平台包构建和三存储全部success | [代码c5f523b的CI](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46572496999)；最终文档270a873另通过1006项CI，并由PR4合并；详见验收记录 |

v2实现已通过验收；最终文档270a873的CI和PR4合并也已完成；集成结果以[验收记录](acceptance.md)、[CLI 实测](cli-verification.md)和[当前状态](../../refactor/status.md)为准。D039之外没有获得修改原行为的授权。

同样，当前合成样本通过不代表所有PDF/Office文件都已穷尽验证：例如未覆盖的竖排字体、加密/CMYK PDF、macOS/非x86平台、Office ZIP64/罕见损坏组合、原生库和长时间网络故障边界，仍须按各格式报告标明实际范围。到下一版本时，可以复用这里的文档内容和生命周期；不能提前把尚未实现的分块、检索或问答画进本版成功链路。
