# v2 文件解析映射与 Python 候选

审计日期：2026-12-01。此映射已在 v2 分支实现前归档；不代表功能已实现或验收通过。

第一性原则：**移植不是重写，不许顺便优化；先映射再代码；不确定先找原项目。压缩上下文和交接必须保留。**

初稿依据 `git show` 固定旧源码及官方依赖文档；随后已在 Node 22.23.2 调用未修改的编译原版 parser 和 FileParserService，对 37 个纯合成文件采集 92 项观测：75 项返回内容、13 项原版异常、4 项 harness 超时。未读取真实 `.env` 或原项目个人样例，未写生产解析代码。源码推导、依赖实现和运行证据分层记录；harness 超时不属于原版响应或兼容通过。Python 候选须待锁定及差分后决定，不能因安装成功即认定兼容。

## 1. 固定来源及锁定依赖

- NestJS v2：`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`。
- 来源仓库：同级 `knowledge-hub-backend`。原版没有 `package-lock.json`，锁文件是 `pnpm-lock.yaml`。
- `pdf-parse 2.4.5` → `pdfjs-dist 5.4.296`、`@napi-rs/canvas 0.1.80`。
- `officeparser 7.3.0` → 另一套 `pdfjs-dist 6.1.200`；后者 Node engines 为 `>=22.13.0 || >=24`。
- `mammoth 1.12.0`、`turndown 7.2.4`、`turndown-plugin-gfm 1.0.2`。
- `exceljs 4.4.0`、`jszip 3.10.1`。
- 运行旧版时必须使用固定源码和原 pnpm lock，不使用 main 的 dist，不覆盖 `.local/legacy-v1`。

## 2. source → Python 函数规划

Python 路径均相对 `src/knowledge_hub/`，只是规划，不授权建立未来版本模块。

| 来源（均位于 `src/document/parser/`） | Python 规划 | 语义边界 |
| --- | --- | --- |
| `file-parser.service.ts::FileParserService` | `modules/ingestion/parsers/dispatcher.py::FileParser.parse(file)` / `is_supported(extension)` / `supported_list()` | 分发、结果非空校验、XLSX fallback；不操作文档数据库 |
| `utils/markdown.util.ts::cleanMarkdown` | `modules/ingestion/markdown.py::clean_markdown(text: str) -> str` | CRLF、连续 LF、JS trim |
| `::escapeTableCell` / `::toMarkdownTable` | 同文件 `escape_table_cell(value)` / `to_markdown_table(rows)` | 仅原版的转义、首行表头、补空列及尾换行 |
| `::getExtension` / `::decodeUploadFilename` / `::titleFromFilename` | 同文件 `get_extension(name)` / `decode_upload_filename(name)` / `title_from_filename(name)` | 最后点号、Node Latin1/UTF-8、原标题默认 |
| `parsers/plain-text.parser.ts::parsePlainText` | `modules/ingestion/parsers/text.py::parse_plain_text(data: bytes) -> str` | UTF-8 replacement decode，保留正文空白和 BOM |
| `parsers/pptx.parser.ts::parsePptx` | `modules/ingestion/parsers/pptx.py::parse_pptx(data: bytes) -> str` | ZIP 主路径与 officeparser 对应 fallback |
| 同文件 `parsePptxWithZip` 及提取函数 | 同文件 `parse_pptx_with_zip` / `slide_number` / `extract_tables` / `extract_placeholder_texts` / `extract_paragraph_texts` / `extract_runs_text` / `decode_xml` | 逐项机械移植正则；不改成不同 XML/OOXML 抽取算法 |
| `parsers/xlsx.parser.ts::parseXlsx` / `cellToString` | `modules/ingestion/parsers/xlsx.py::parse_xlsx(data: bytes) -> str` / `cell_to_string(value)` | ExcelJS 兼容对象值映射；只显示缓存公式结果 |
| `parsers/docx.parser.ts::parseDocx` | `modules/ingestion/parsers/docx.py::parse_docx(data: bytes) -> str` | Python Mammoth HTML 加 Turndown 兼容转换 |
| `parsers/pdf.parser.ts::parsePdf` | `modules/ingestion/parsers/pdf.py::parse_pdf(data, *, upload_image=None, image_threshold=50)` | 分页文字、图片顺序/容错、表格附录、finally 释放 |
| 同文件 `sniffImageContentType` / `normalizePdfTable` | 同文件 `sniff_image_content_type(data)` / `normalize_pdf_table(raw)` | JPEG/PNG/RIFF sniff 与递归结构转换 |

`upload_image` 应为注入协议：`async (bytes, file_name, content_type) -> public_url`。解析器不绑定 S3 SDK。阻塞解析进入受控执行边界；不能仅添加 async 宣称非阻塞。

## 3. 共用精确行为（源码推导）

1. 支持扩展名顺序 `pdf, docx, xlsx, pptx, txt, md`；大小写不敏感，以文件名最后一个点号后的字符串决定，不依据 MIME。
2. parser 不支持格式错误：`不支持的文件格式: ${extension || '(无扩展名)'}，支持的格式: pdf, docx, xlsx, pptx, txt, md`。上传 service 更早检查，因此无扩展名 HTTP 路径中的 extension 实际为空串，没有 `(无扩展名)`。
3. parser 的空 buffer 错误是 `文件内容为空，无法解析`；上传 service 更早抛 `文件不能为空`。
4. parser 结果仅用 JS trim 判断是否空；非空时返回原 result，不统一 trim。空结果错误：`文件解析结果为空，请确认文件包含可提取的文本内容`。
5. 普通解析异常由上传 service 包装为 `文件解析失败: ${error.message}`；BadRequestException 原样传播。第三方错误正文是契约的一部分，不能直接替换成 Python 库原生错误。
6. `cleanMarkdown`：CRLF → LF；4 个及以上连续 LF → 3 个 LF；最后 JS trim。不归一内部单独 CR，不压成两个 LF。
7. 表格 cell：`|` → `\|`；CRLF/LF → 空格；JS trim。全表最大列数补空，首行无条件作表头。每行 `| a | b |`，表头分隔 `| --- | --- |`，返回值有两个尾 LF。
8. `getExtension` 不使用 path 模块，`.hidden` 得到 `hidden`，`name.` 得到空串；`titleFromFilename` 仅在最后点号索引 >0 时去后缀，空名默认 `未命名文档`。
9. filename 解码是 Node `Buffer.from(name,'latin1').toString('utf8')`；结果含 U+FFFD 则保留原值。Node Latin1 会按 UTF-16 code unit 截低 8 位，不等于 Python strict latin1 编码。
10. v1 已有 `core/text.py::content_length` 的 UTF-16 语义；JS trim 集合当前在 documents/models.py 的私有常量内。新模块需共享等价公共能力，不跨模块导入私有常量，不改变旧行为。预览截断也须 UTF-16 slice。

## 4. 各格式行为与待证点

### TXT / MD

只有 `Buffer.toString('utf8')`。无 BOM 去除、无编码识别、无换行规范化。非法 UTF-8 使用 U+FFFD，UTF-16 也按 UTF-8 读取。原文首尾空白和 CRLF 可保留到 Mongo；全空白被 service 拒绝。需要 Node/Python 非法字节替换粒度基线。

### PPTX

- ZIP 路径筛选 `^ppt/slides/slide\d+\.xml$`（忽略大小写），按路径数字排序；标题使用遍历序号而非实际 slide 文件数字。不读取 presentation 的逻辑页序。
- 每页顺序：`## 幻灯片 N\n` → 所有表格 → 标题 → 正文。
- 按原正则抽取 a:tbl/a:tr/a:tc；单元格多段用空格连接。表格区域从正文删除，避免重复。
- shape 用 `<p:sp[\s>]` 分割；占位符类型 `/ctrTitle|title/i` 也匹配 `subTitle`，不能擅自收紧。
- 同一标题 shape 多段以 LF 合并。标题去重集合保存整个合并字符串，所以多段标题的单段可能在正文重复；原行为保留。
- run 顺序连接 a:t 和 a:br；后者转 LF。只按顺序解码 lt、gt、amp、quot、apos 五种实体，不解数字实体。
- 空 slide 仍产生章节标题，不因没有正文被拒绝。没有 slide 或主路径抛错才 fallback。
- fallback officeparser 的 value 经 cleanMarkdown；不提取或上传图片。
- 待证：ZIP 重复路径/大小写、JSZip UTF-8 字符串解码、fallback 接受而主路径拒绝的最小合成样本、fallback 错误文本。

### XLSX

- Sheet 按原 workbook 顺序，空 Sheet 也保留 `## SheetName`。
- includeEmpty=false 忽略空行；每行末列 max(actualCellCount, values.length-1)，保留稀疏列；全表按最大列数补空。
- 转换顺序：null → 空串；string 原样；number → JS Number String；boolean → 小写；Date → UTC ISO；对象非 null result 递归；text string；richText runs 连接；formula/sharedFormula 无 result → 空串；未知对象 → JS String。
- 应用源码的 cellToString 对非 null result 递归；但 **依赖实现及运行证据修正**：ExcelJS 4.4.0 `lib/doc/cell.js::FormulaValue._copyModel` 只复制 truthy 属性，`cell.value` 因而丢失缓存 result=0/false/空串。原版端到端 Markdown 中这三类公式为空串，不能依据 cellToString 单独推导“必须显示 0/false”。`xlsx-explicit-cache` 已通过直接写入 `<v>0</v>` 复证，不是生成器漏写。普通数值 0 和普通布尔 false 不受该公式 getter 规则影响。日期保留毫秒 ISO 格式。
- ExcelJS 抛错才 fallback；空结果不触发 fallback。XLSX fallback value 原样返回，**不调用 cleanMarkdown**。
- 运行已证：merged cell 在范围内重复主格值；普通/公式 error 对象显示 `[object Object]`；稀疏列补空、空 Sheet 标题、日期 ISO、richText 与 hyperlink 按上述顺序输出。完全非 ZIP 的合成输入在直接 parseXlsx 中抛错，却在 FileParserService 的 officeparser fallback 中返回成功正文 `---\n---`。不能“修复”为拒绝所有损坏文件。
- 仍待证：1900/1904 date system、极端浮点 JS 序列化、样式空 cell 是否扩展稀疏列，以及更多 fallback 容错类别。

### DOCX

- Mammoth styleMap：Title→h1、Subtitle→h2、英文 Heading 1–4、中文 标题 1–4；默认/embedded style maps 沿用。
- HTML → Turndown，配置 ATX、fenced code、bullet `-`，加载 GFM，最后 cleanMarkdown。
- 默认图片是内联 data URI，**不上传 RustFS**。
- Python Mammoth 是同作者 Python 实现，可作为读取层；其版本号不能与 npm mammoth 版本号直接视为等价。
- HTML 转换层必须覆盖原默认/GFM规则；仅替换 p/h/strong/a/img 会遗漏列表嵌套、inline whitespace、代码 fence、escape、表格 raw HTML 等。
- 运行已证：标题、多层列表、图片 data URI、链接 escape。带 header 的合成 DOCX 表格生成含大量 cell 内换行的 GFM，而无 header 表格保留 `<table><tbody>...` HTML；pipe 未被 DOCX GFM 规则自动转义。删除线输出单个 `~` 包裹。不得为了 Markdown 美观改写这些结果。
- 待证：Mammoth JS/Python HTML 差异、heading 样式大小写、文档内自定义 styleMap、脚注/尾注/书签、图片 alt、嵌套表格、合并单元格、无表头表格、保留 HTML 的序列化方式。

### PDF

应用层：getText → 可选 getImage → 顺序上传每图 → 按页文本+图片拼接 → 可选表格附录 → finally destroy。

- RustFS disabled 不抽图；enabled 传 threshold=50、imageBuffer=true、imageDataUrl=false。
- 本地二次过滤 `(width>0 && width<threshold) || (height>0 && height<threshold)`；空图片跳过。
- 每页 idx 从 0 开始，仅通过尺寸/非空检查后递增；上传失败仍消耗编号。名称 `pdf_img_p{pageNumber}_{idx}.{ext}`，prefix 为 `pdf-images`。
- JPEG 魔数得到 jpg/image/jpeg，PNG 得到 png/image/png，RIFF 粗判 webp 但扩展名仍 png，其余默认 png。
- 单图上传异常只跳该图；批次抽图异常只降级文本，已成功上传对象不清理。
- 有 pageTexts：每页 trim 文本、逐图 `![](url)`、有内容则追加空串；全体 join 双 LF 后 cleanMarkdown。无 pageTexts 才用全文 fallback，再追加所有图。
- 表格仅当正文不含字面 `| ---` 时追加；标题 `## 检测到的表格`、`### 表格 N`，序号跨页累计，表格异常忽略。
- normalizePdfTable 支持二维数组、递归拼接数组、对象 rows/data，cell String(nullish→空).trim。首项是数组时直接当二维行处理，不进行更深智能识别。
- always destroy；destroy 失败可覆盖主结果，不额外吞掉。
- 依赖官方源码补充：实际图片阈值为宽或高 **<=50**；Node 图片统一经 canvas 转 PNG；page.text 无全文页码标记；文本几何带 LF/Tab 默认规则。出处见末尾固定 pdf-parse 链接。
- 待证：glyph/item 分组、字体映射/ligature/旋转、Tab/行阈值、PDF table detection 算法、同图多次绘制顺序、mask/CMYK/inline image、PNG 像素及编码差异、损坏/加密文件错误消息。
- 运行已证：两页文本以 3 个 LF 分隔；有线表格追加检测章节；正文带 `| ---` 时不追加；宽 49/50 或高 50 的图片不上传，宽 51 高 60 上传 PNG；单图上传失败返回文本。两个不同对象跨页时按页上传，文件名分别为 `pdf_img_p1_0.png`、`pdf_img_p2_0.png`。
- 运行尚未得到结果：同一 Image XObject 跨页复用的两组合成 PDF，各自 images/images-fail-first 调用在 5 秒界限内未完成，共 4 项 harness 超时。独立诊断显示第二页 `g_*` 图像最初不在 commonObjs，100ms 后只在 commonObjs；原依赖按即时 `commonObjs.has(name)` 选择等待队列，疑似等待错误队列。这里只记录原版缺陷证据与定位，不改原源码，不把超时当正常解析错误，不据此要求 Python 永久挂起。该差异尚待判定。

## 5. 合成基线矩阵

| ID 前缀 | 合成输入 | 原版证据应记录 | Python 比较重点 |
| --- | --- | --- | --- |
| text | ASCII、中文、emoji、BOM、非法 UTF-8、UTF-16、纯空白、单 CR、CRLF、4+LF | 正文逐码点、错误体 | replacement 粒度、保留换行、JS trim |
| text-preview | 199/200 UTF-16 单元加 emoji | upload preview、length、detail、Mongo | 半个 surrogate 截断及网络/BSON 映射 |
| docx-structure | 中英 Title/Subtitle/Heading、粗斜体、删除线、嵌套有序/无序列表、硬换行 | Mammoth HTML（诊断）、最终 Markdown | 列表空格、inline escape、段落 join |
| docx-media | 透明 PNG、JPEG、带 alt、超链接/书签、脚注尾注 | 内联 URI、Markdown | 图片不上传、URL escape、HTML 差异 |
| docx-tables | 有表头/无表头、嵌套、合并单元格、pipe | HTML 与 Markdown | GFM heading 检测及 raw HTML |
| pptx-order | slide1/2/10，presentation 顺序相反 | 输出页序/章节 | 按文件数字而非 presentation 顺序 |
| pptx-shapes | subTitle、多段 title、run/br、五种/数字实体、重复正文 | 精确 Markdown | 保留原正则行为及重复规则 |
| pptx-tables | 多表、稀疏行、多段 cell、空 slide | Markdown、空结果行为 | 表格在标题前、空 slide 不拒绝 |
| xlsx-values | 空/多 Sheet，A/C 稀疏列，空行，date/bool/number/error/richText/hyperlink | Sheet/row/cell 到 Markdown | JS String、缓存、ISO、空行 |
| xlsx-formula | 0/false/空/缺失缓存、sharedFormula、merged cell | 原 ExcelJS value（诊断）与正文 | 不执行公式，遵循原getter丢弃falsy缓存行为 |
| office-fallback | 损坏主路径但 fallback 可读、完全损坏 ZIP | 主路径异常与 HTTP错误/正文 | XLSX 不 clean，PPTX clean |
| pdf-text | 两页、多列横距、不同字距/行距、旋转、原文 `| ---` | pages.text 诊断与最终正文 | Tab/LF、页拼装、表格抑制 |
| pdf-table | 规则线表、无边框表、合并格 | table 诊断与最终正文 | 不把不同算法结果默认为兼容 |
| pdf-image | 49/50/51px、同图重复绘制、RGB/gray/CMYK/mask | uploader 调用序列、对象 metadata/bytes | >50 阈值、顺序、PNG、idx |
| pdf-failure | 扫描图、全空白、加密、损坏、抽图异常/上传失败 | 精确错误、保留对象、正文 | 可降级与必须失败的边界 |

每个 upload 成功例同时验证响应、GET detail、Mongo content/contentLength/summary、SQL wordCount、对象 storage 前缀/类型/大小及读回，不只验证 parser string。动态 ID/UUID/时刻可按现有策略绑定，不能归一整个正文或任意图片字节以掩盖差异。

## 6. 无 Node 的 Python 候选及取舍

“Python 实现”可以不依赖 Node，但部分 Python PDF/图片包有原生二进制；不能把 Python API 等同于所有底层都为纯 Python。

| 候选 | 官方许可信息 | 用途 | 具体待证风险 |
| --- | --- | --- | --- |
| stdlib zipfile/re/html.parser | Python 标准库随运行时 | PPTX 主路径、文本/Markdown、Mammoth HTML DOM | html.parser 不自动执行 HTML5 tree correction，raw table 序列化可能与 Domino 不同 |
| mammoth | BSD-2-Clause | DOCX 到 HTML，style_map 和图片 data URI | npm/Python 跨版本 HTML 等价性；非主流 OOXML 特性 |
| openpyxl | MIT/Expat | XLSX 基础读取；data_only 与 rich_text | merged cell、ExcelJS 错误值、稀疏列与 fallback 不等价 |
| pdfplumber / pdfminer.six | MIT / MIT | 字符/线条/矩形几何、表格提取 | 字符/item 分组与 PDF.js 不同，默认 extract_text/table 不可直接认作契约 |
| pypdfium2 / PDFium | Apache-2.0 或 BSD-3-Clause；PDFium BSD-style 及 wheel 内第三方 notices | PDF 图片对象解码、native-size bitmap | PDF.js 绘制顺序/mask/重复图像匹配；PDFium 非线程安全 |
| Pillow | MIT-CMU | PNG 字节编码、像素比较 | Node canvas PNG 与 Pillow 字节不同，色彩/alpha 必须实证 |
| PyMuPDF | AGPL-3.0（另有商业授权） | 同库覆盖文字/图片/表格的备选 | 仍有抽取算法差异，且引入不同许可条件；本草稿不默认采用 |

推荐先验证组合：PPTX 机械移植；DOCX `mammoth + 原 Turndown/GFM 语义转换`；XLSX `openpyxl + 显式 ExcelJS 兼容映射`；PDF `pdfplumber 的原始几何 + pypdfium2 图片 bitmap + Pillow PNG`。这不是接受全部候选，也不是保证行为相同。PDF 先构建少量有区分力的合成基线；若几何差异不能解释，回到源算法，不以“抽到了差不多的文本”验收。

PDFium 必须由进程 worker 或互斥串行化保护，不能让多个线程同时执行 PDFium 调用。pdfplumber 本身不提供 image 内容重建，不能只依赖其 images metadata。不要通过整页截图替代内嵌图片，这会改变契约。

DOCX 最小可行 HTML 转换不是简化规则子集，而是原版可达输出的等价子集：构建保留父子/兄弟的 DOM；移植 whitespace collapse、flanking whitespace、block/void 判断、Markdown escaping、规则顺序与 newline join；覆盖 paragraph/headings/lists/strong/em/code/br/hr/links/images，以及 GFM 表格、删除线和 checkbox。无表头表格的 keep/raw HTML 必须保留。直接移植 Turndown 规则时保留其 MIT notices，collapse-whitespace 另有原作者 notice。

officeparser fallback 没有在本轮找到可直接等价的 Python 替代。正确流程是先读锁定包实现与运行可触发分支的合成输入，再按相同 OOXML/Markdown 规则移植 fallback；不能删除 fallback，也不能用另一个库的异常文本代替原版。

## 7. 官方出处（研究时读取；生产锁定另行验证）

- [pdf-parse v2.4.5 PDFParse.ts](https://raw.githubusercontent.com/mehmet-kozan/pdf-parse/v2.4.5/src/pdf-parse/PDFParse.ts)
- [pdf-parse v2.4.5 ParseParameters.ts](https://raw.githubusercontent.com/mehmet-kozan/pdf-parse/v2.4.5/src/pdf-parse/ParseParameters.ts)
- [Turndown v7.2.4 commonmark-rules](https://raw.githubusercontent.com/mixmark-io/turndown/v7.2.4/src/commonmark-rules.js)
- [Turndown v7.2.4 whitespace](https://raw.githubusercontent.com/mixmark-io/turndown/v7.2.4/src/collapse-whitespace.js)、[node](https://raw.githubusercontent.com/mixmark-io/turndown/v7.2.4/src/node.js)、[utilities](https://raw.githubusercontent.com/mixmark-io/turndown/v7.2.4/src/utilities.js)、[MIT](https://github.com/mixmark-io/turndown/blob/v7.2.4/LICENSE)
- [GFM tables 源码](https://raw.githubusercontent.com/mixmark-io/turndown-plugin-gfm/master/src/tables.js)：此链接为 master，实施前须和实际锁定 1.0.2 包核对，不能称作已固定依赖证据。
- [Python Mammoth API](https://github.com/mwilliamson/python-mammoth)、[BSD-2-Clause](https://raw.githubusercontent.com/mwilliamson/python-mammoth/master/LICENSE)
- [openpyxl API](https://openpyxl.readthedocs.io/en/3.1/api/openpyxl.reader.excel.html)、[许可](https://openpyxl.readthedocs.io/en/stable/)
- [pdfplumber 几何/图片限制/表格与许可](https://github.com/jsvine/pdfplumber)
- [pypdfium2 API 与线程约束](https://pypdfium2.readthedocs.io/en/stable/python_api.html)、[许可](https://github.com/pypdfium2-team/pypdfium2#licensing)
- [Pillow 许可](https://raw.githubusercontent.com/python-pillow/Pillow/main/LICENSE)
- [PyMuPDF 许可与能力](https://github.com/pymupdf/PyMuPDF)

## 8. 原版运行证据边界

采集位置为本地 `.local/v2-parser-baseline/evidence-003/manifest.json`，输入与输出均含 SHA-256；固定 source SHA、Node、依赖版本、编译 parser 哈希随 manifest 保存。输入均由脚本合成，未用源库 test-files。直接 parser 和 FileParserService 分别采集，避免把 parser 返回空串与 service 拒绝空结果混为一谈。

| 证据层 | 已确认事实 | 不可推出的结论 |
| --- | --- | --- |
| 应用源码 | 本文原始分发/拼装/异常规则 | 依赖返回对象一定符合注释 |
| 锁定依赖源码 | ExcelJS truthy getter、PDF.js 图像对象队列、Turndown/GFM 格式 | 所有文件均表现一致 |
| 原版运行 | 37 份合成文件、92 观测及 PNG 回调产物 | FastAPI 已兼容、真实 RustFS 已验证或 PDF 超时已解决 |

PPTX 实测补充：按 slide 文件数字排序，subTitle 被作为标题，多段标题在正文出现重复；空 slide 保留章节标题；非 ZIP 和无 slide 经 fallback 均返回 `---\n---`。这些行为由原版运行产生，不是 Python 预期快照。

Task2 补证：JSZip 默认不校验 ZIP CRC。仅将合成 `slide1.xml` 的 local/central CRC 改为0，原版仍返回 `## 幻灯片 1\n\nchecksum probe`（`.local/probe-pptx-crc.cjs`）。Python `ZipFile.read` 默认CRC校验不兼容；映射为读取 ZIP 目录定位压缩块，仅按原JSZip支持的stored/deflate解压，不增设CRC验证。输入边界仍由ZIP目录及压缩器验证。

Task2独立审查补证（`.local/v2-task2-review-probes`）：JSZip加载所有条目的local头、压缩方法/范围并取local文件名，不能直接用central名称；名称默认UTF8 replacement，未置UTF8位时优先用版本/名称CRC有效的Unicode Path extra。读取slide解压正文时仍检查central未压缩长度，即使CRC默认不查。三个真实差分已确认：central名称改foo仍读取local ppt；central长度改1原版主路径失败；非slide含BZIP2原版加载失败。Python按这些关系修复，不额外解压未使用条目。

Task4 XLSX补证：`.local/probe-xlsx-values.cjs`调用未修改原版，日期序号0/1/59/60/61分别为1899-12-30、1899-12-31、1900-02-27、1900-02-28、1900-03-01。ExcelJS按`round((serial-25569+1904offset)*86400000)`转换，openpyxl会把59和60合并为同一天，不能只将其datetime再反算。映射为从OOXML `<v>`保留原数值，在同一日期展示入口应用源公式。补证也覆盖科学计数法边界、负零和超过JS安全整数的舍入。

Task4实际共享边界：PPTX主路径、npm Mammoth和ExcelJS均由JSZip读取ZIP。已验收的local名称/不查CRC/按需解压/长度与加载检查移动到`zip_compat.py`共用。Python Mammoth使用每次调用独立的lazy reader；openpyxl通过ExcelReader实例的archive入口注入同一ZIP规则，不使用全局monkeypatch或全解压后重打包。**消费顺序不同**：ExcelJS `lib/xlsx/xlsx.js:279–308`在文件名分发前逐一解压每个非目录条目，因此仅XLSX必须读取全部非目录内容；DOCX仍不解压未使用条目。

Task4主路径独立审查补证（修复前采集，2026-12-01；固定SHA不变）：

| 原版实现/实测 | Python修复映射 | RED 回归边界 |
| --- | --- | --- |
| JSZip `zipEntry.js:121` 加密位 → `Encrypted zip are not supported`；`:92–94` 未知压缩 → `Corrupted zip : compression \\x0C\\x00 unknown (inner file : [Content_Types].xml)` | `zip_compat.py` 分别保留加密错误与原始local名字/压缩方法字节消息 | DOCX精确消息；PPTX共用加载仍失败 |
| ExcelJS `cell-xform.js:343–393` 的无文本inlineStr没有model.value，row排除空cell | XLSX保留原始inlineStr坐标，仅排除对应的空普通字符串；共享空字符串、空richText及公式cache=0不因此删除 | 空inline行/尾列，与共享空串/空richText/公式对照 |
| ExcelJS `xlsx.js:279–308` 每个非目录entry在dispatch前解压；JSZip `compressedObject.js:37–42` 校验产出长度 | 仅XLSX在读workbook前按原顺序读非目录entry；坏deflate保持原长度错误 | unused坏压缩必须失败，目录跳过，DOCX unused坏压缩仍成功 |

以上三项修复先写真实原版对照回归，再修改生产分支；不触及Office fallback、HTTP或PDF。

2026-12-01更新：4项跨页共享图片超时已定位为原依赖等待错误对象队列，真实HTTP35/45秒不返回；用户明确允许仅修复此缺陷（决策D039）。保留原始超时，Python修复用独立断言证明，不能替换为原版成功golden。S3原版22直连+7完整HTTP证据也已采集，含成功对象GET及失败留存。

2026-12-01实现验证更新：Python六格式差分、37样本HTTP/双库、原7组三存储HTTP与3Office原文件上传、15PNG完整字节、几何旋转补证及alpha样本已运行通过；D039另有真实HTTP完成断言。PDF Tc/Cf与ZIP/XLSX/Office独立审查差异均已按原证据修复并由另一代理复核。最终全套/LinuxCI和集成状态以[验收记录](acceptance.md)为准。

未穷尽验证：任意损坏ZIP/XML、ZIP64、任意HTML5非法树、加密/垂直字体PDF、CMYK、机器断电及压力性能边界；不将这些未测边界表述为通过或新增功能。

