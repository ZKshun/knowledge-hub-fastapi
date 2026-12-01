# DOCX 移植映射与证据

这是移植不是重写，不许顺便优化；先映射再代码；不确定先查原项目。

固定应用SHA `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`；读取本地隔离固定源码及其锁定依赖：npm Mammoth1.12.0、Turndown7.2.4、turndown-plugin-gfm1.0.2。Python读取层Mammoth1.13.0；版本号不代表行为等价，须先对比实际HTML。

## 实施前映射

| 原入口/规则 | Python位置 | 保留关系 |
| --- | --- | --- |
| docx.parser.ts::parseDocx | parsers/docx.py::parse_docx | BytesIO→Mammoth同十条styleMap→HTML转换→clean_markdown；图片默认内联URI，不调用storage |
| turndown.cjs.js::RootNode / collapseWhitespace / next / remove | parsers/html_dom.py | 父/子/前后兄弟节点；PRE不压空白；文本只压ASCII空格/CR/LF/Tab；block/BR与void边界保留原遍历语义 |
| ::Node/isBlank/edgeWhitespace/isFlankedByWhitespace | parsers/html_dom.py | JS空白、祖先code、空元素优先、inline两侧空白从内容移至标记外，兄弟ASCII空格避免重复 |
| ::process/replacementForNode/join/postProcess/escapeMarkdown | parsers/html_markdown.py | 逐子节点处理、最多两个join换行、原escape顺序、原leading/trailing裁剪；不使用markdownify默认结果 |
| commonmark rules paragraph/heading/blockquote/list/listItem | parsers/html_markdown.py | ATX、`-   `、有序列表起始值/索引、嵌套末列表、保留段落尾换行与按prefix长度缩进 |
| commonmark fencedCodeBlock/code/inlineLink/image/emphasis/strong/br/hr | parsers/html_markdown.py | fence避冲突、code不转义、URL括号/空格包裹、alt/title escape、默认`_`/`**`/双空格换行/`* * *` |
| gfm highlightedCodeBlock/strikethrough/taskListItems | parsers/html_markdown.py | class语言、单`~`删除线、LI直接checkbox标记 |
| gfm tables isHeadingRow/isFirstTbody/cell/tableSection/table keep | parsers/html_markdown.py + html_dom.py | THEAD或首TBODY全TH判定；cell按childNodes位置拼接；只替换首个双LF；无表头保存DOM outerHTML，不自动escape pipe |
| 第三方解析错误 | parsers/docx.py::DocxParseError | 有真实原版观测的ZIP/XML错误显式映射；不会把任意Python异常文本默认当成原契约 |
| Mammoth JSZip读取/Python docx.read编排 | parsers/docx.py::_Archive/_read_html | 每调用独立lazy ZIP reader；复用既有JSZip兼容local名称/重复覆盖/CRC不查/请求时解压，注入Python Mammoth内部reader实例，不repack、不全局patch；只读被请求条目 |
| xmldom0.8.13 normalizeLineEndings/errorHandler/fixSelfClosed | parsers/docx.py XML边界 | XML UTF8 replacement/BOM/CR+NEL/NEL/LS→LF；缺root/body、未知entity、重复属性、未闭合标签错误据原文及新增运行证据分开映射；不统一改成一个Python异常 |

DOM只处理Mammoth产生的HTML和embedded styleMap可达结构；需要浏览器修复的table隐式TBODY和HTML序列化以原Domino观测确认。转换器保持固定原配置，不增加可供业务设置的新选项。

ZIP补证：修改所有CRC为0原版仍成功；在未引用unused.bin的deflate压缩块填FF使其解压损坏，原版仍成功。因此禁止通过重封整个ZIP预先解压未引用数据。Python Mammoth公开API没有reader参数；仅派生其固定1.13.0 `__init__.py::convert`和`docx/__init__.py::read`的编排层，以每次独立reader调用既有part/notes/comments/body转换实现。新增BSD-2-Clause来源通知root统一归档。

精确来源：`.local/legacy-v2/node_modules/turndown/lib/turndown.cjs.js`（Turndown7.2.4，含collapse-whitespace的Luc Thevenard MIT声明）；`.local/legacy-v2/node_modules/turndown-plugin-gfm/lib/turndown-plugin-gfm.cjs.js`（1.0.2）。许可原文分别在同包 `LICENSE`，collapse-whitespace声明在前述Turndown文件的注释中。root统一维护THIRD_PARTY_NOTICES；本worker不改公共notice。

## 完成的行为和入口

`parse_docx(data:bytes)->str`为同步入口；root的dispatcher负责线程执行。可预期的已观测失败使用本模块 `DocxParseError(message)`，empty DOCX由parser直接返回空串，非空拒绝仍由dispatcher负责。无存储副作用，无Node生产运行依赖。

读层实际比较：在新增转换实现前，用原版同styleMap分别调用npm/Python Mammoth，docx-basic/format/empty及新增inline-boundaries、notes-bookmarks、nested-merged-tables、embedded七份成功HTML逐字相同。不能由此推断所有DOCX HTML等价。后续新增样本均用原版parseDocx采集最终Markdown/异常，而非Python快照。

Turndown/GFM已保留父子/兄弟DOM、ASCII whitespace collapse、JS空白/flanking、空节点规则优先、inline escape、ATX、fence冲突处理、code祖先不escape、blockquote、段落/嵌套列表/ordered start、link/title/alt转义、内联图片、默认/高亮code、单~删除线、checkbox以及表头GFM/无表头raw HTML序列化。表格不使用公用escape_table_cell，因为原DOCX GFM没有该pipe escape规则。

其他补证驱动修复：JSZip CRC不查与unused坏deflate不解压；Python Mammoth图片失败仅捕获特定错误，与原recoveringConvertImage捕获所有图片失败不同，因此注入每调用image wrapper保留文字。XML字节经原UTF8 replacement/换行/BOM语义；DTD不扩展原五实体映射；分裂w:t/instrText按原Element.text抛Not implemented。

已观测异常包含：非ZIP的JSZip文档链接错误、空bytes的End of data reached、只有PK头的Corrupted zip、缺main part、缺body、空/非XML、未知entity、重复属性、未闭合标签warning、第二root hierarchy错误、Not implemented。消息逐字来自原版补证；不是Python库默认异常文案。

## TDD和针对性验证

所有命令在Python仓库根使用 `.venv/Scripts/python.exe`，独占临时目录 `.local/pytest-runs/v2-docx-*`。

| 阶段 | 真实运行结果 |
| --- | --- |
| 已先保存本映射，建立带类型的parse_docx/html_to_markdown stub，然后运行test_docx.py（v2-docx-red） | RED：38 failed、1 passed，真实原版断言命中NotImplementedError |
| 初始完整规则移植（v2-docx-green1） | GREEN：39 passed |
| 新增ZIP/XML/ordered start/属性HTML补证后（v2-docx-edges-red） | RED：14 failed、51 passed；保留原golden，修复读层/错误分类/Number及属性escape |
| lazy reader与source规则修复（v2-docx-edges-green） | GREEN：67 passed |
| 新增DTD/分裂TEXT/缺图/Number指数边界（v2-docx-extra-red） | RED：5 failed、71 passed |
| 上述源差异修复后（v2-docx-extra-green） | GREEN：76 passed |
| 最终公开zip_compat API导入、typed fixture后（v2-docx-final） | 76 passed、无skip，三owned模块branch coverage94.37%（491语句、184分支），85%门禁通过 |

最终静态检查：Ruff check/format通过；mypy strict检查docx.py/html_dom.py/html_markdown.py和test_docx.py，4 source files无问题。完整suite依root指令**未运行**，由root协调合并检查；本worker未改配置、dispatcher、依赖、status或公共notice，未提交/推送。

证据位于 `tests/fixtures/contracts/v2/docx-supplement/`：当前28份DOCX、44份直接HTML逐字输出/异常对比，加四份历史manifest完整性共76项；baseline parser archive不变。README给出新目录重采命令。首次/中间边界观测保留，不覆盖为Python结果。

## 已知验证边界和交接

- 常见DOCX读取、样式、notes、embedded map、格式、raw/GFM table及上述错误均有原版观测。任意XML损坏组合、非典型DOCTYPE/命名空间、任意embedded styleMap造成的HTML5非法嵌套尚未穷尽验证；stdlib DOM只实现Mammoth可达有效结构及已证Domino修复，不能宣称完整浏览器HTML5解析器。
- 后续独立审查已对shared ZIP未知压缩方式、加密及长度错误补采原版消息并修复，联合DOCX/PPTX/XLSX108项通过且另一代理限定复审关闭；DOCX unused坏压缩仍按源lazy忽略。任意截断位置/压缩流损坏组合的文案未穷尽，不能扩大为所有ZIP异常均完整兼容。
- 这里没有验证HTTP multipart、线程取消、双库、S3；图片仅内联URI，不增加上传。
- root统一第三方notice：Turndown/GFM MIT、collapse-whitespace Luc Thevenard MIT；Python Mammoth编排层BSD-2-Clause；npm Mammoth lib/xml/nodes.js的Element.text语义（同包BSD）；xmldom0.8.13 lib/dom-parser.js的normalizeLineEndings、lib/sax.js的fixSelfClosed（同包MIT）。精确许可位置已通过worker消息交接，不修改公共文件。
