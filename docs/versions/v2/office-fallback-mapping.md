# Office fallback 映射与证据

这是移植不是重写，不许顺便优化；先映射再代码；不确定先查原项目。

固定Nest SHA `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`，officeparser7.3.0，fflate0.8.3，officeparser实际xmldom0.9.10（不能误用Mammoth的0.8.13）。源文件位于已隔离原导出node_modules/officeparser/dist。仅实现原v2调用的 `{fileType:'xlsx'|'pptx'}` 与默认Markdown生成配置；不增加配置API、OCR、附件抽取或其他格式。

## 实施前source→Python映射

| 源入口/关系 | Python规划 | 固定可达语义 |
| --- | --- | --- |
| parseOffice(buffer,{fileType})→ExcelParser/PowerPointParser→ast.to('md') | office_fallback.py::parse_office_fallback | bytes输入，默认配置，返回原Markdown；失败保留 `[OfficeParser]: ` 包装，不使用业务端口/Node运行 |
| zipUtils::extractFiles + fflate::Unzip/UnzipInflate | office_zip.py | 按localheader流读取并过滤；不依赖central目录；非ZIP可能返回零文件；仅解压选中文件，selected未知压缩失败；10k条目/512MiB实际解压上限 |
| xmlUtils::parseXmlString/getElementsByTagName/getFirstElementByTagName | office_xml.py | UTF8 replacement，首BOM去一字符否则JS trim；精确tagName，getElements支持仅在缺prefixed结果时查localName字符串；strict xmldom错误据原观测适配 |
| ExcelParser::sharedStrings/styles/rowRegex/cRegex | office_excel.py | 共享/富文本格式、字体/填充/对齐；原正则row/cell/v/t提取；仅非空cell；保留col gap；公式只用v原字符串，布尔仍为原缓存数字 |
| PowerPointParser::metadata/relationships/shape/tree/table/note | office_powerpoint.py | 按原数字文件排序、XML shape顺序、title/ctrTitle精确判断、列表跨shape计数/层级、notes附各slide；默认master只辅助不输出；图片无附件仍可输出filename链接；chart无children默认不输出 |
| xmlUtils::parseOfficeMetadata/parseOOXMLCustomProperties/dateUtils | office_metadata.py | core title/author/description/created/modified与customProperty插入序；app nativeProperties不直接输出；frontmatter JSON标量与日期ISO |
| MarkdownGenerator/ BaseGenerator/ sanitize | office_markdown.py | 自有AST的原默认Markdown规则；metadata即空对象仍输出---；不使用Turndown；格式嵌套、heading slug、paragraph/list/table gap/br/pipe、slide/sheet分隔、notes及最终JS trim |
| pptx.parser::parsePptx | pptx.py新增parse_pptx wrapper | 主路径任意Exception→fallback→clean_markdown；既有parse_pptx_zip算法不改 |
| FileParserService XLSX fallback | root所有的dispatcher/XLSX调用方 | worker只提供fallback函数；调用方不clean_markdown，与PPTX不同 |

默认 `extractAttachments=false/ocr=false/includeRawContent=false/ignoreNotes=false/ignoreComments=false/ignoreSlideMasters=false/includeBreakNodes=false`；generator `includeFormatting=true/generateIds=true/includeImages=true/fallbackToHtml=true/ignoreInternalLinks=false`。所有未实现可达行为必须先回到固定源码与原版补证，不能用“坏ZIP→---”替代提取器。

第三方直接派生来源：officeparser/dist/parsers/{ExcelParser,PowerPointParser}.js、utils/{zipUtils,xmlUtils,dateUtils,sanitize}.js、generators/{MarkdownGenerator,BaseGenerator}.js，MIT版权2019 Harsh Ankur；许可原文同包LICENSE。fflate流ZIP规则来源其lib/node.cjs（0.8.3）；许可同包LICENSE。root统一notice，此worker不改公共notice。

## 实现和差分结果

公开入口 `parse_office_fallback(data:bytes,file_type:Literal['xlsx','pptx'])->str`。`OfficeFallbackError`保留原消息；parseOffice阶段失败含 `[OfficeParser]: `，而Markdown生成阶段例如负list indentation的RangeError消息不含该前缀。PPTX public wrapper只新增try主路径→catch全部Exception→fallback→clean_markdown，既有主算法未改。XLSX集成由root负责。

八个紧密相关模块分别负责ZIP、DOM、metadata、Excel/PPT AST、默认Markdown和入口，没有全局patch、Node子进程或运行数据读写。Office AST不使用DOCX/Turndown：删除线为双~~，italic为单*，表格分隔单元格有原额外空格，sheet不输出名称标题，内部多余LF在XLSX保持原样。metadata即空对象也有frontmatter，所以非ZIP结果由真实“零文件→空AST→frontmatter”链路产生，没有按坏文件类别硬编码成功正文。

源补证进一步区分：fflate不看central目录，可恢复local-only流和重复local文件；选中method12报unknown compression type12，未选中跳过；其XML依赖0.9.10的unknown entity只是可恢复error并保留字面量，与DOCX的Mammoth/xmldom0.8.13不同，不能共用错误规则。core metadata日期转UTC ISO、custom数字key按JS Object.entries数值key顺序、非有限Number输出JSON null、hex/指数使用JS Number/JSON显示。负list层级原生成器会抛Invalid count value，未改成无缩进。

证据位置 `tests/fixtures/contracts/v2/office-fallback/{observations,edges}`：37+15组固定原版输入和direct/public结果，共52组；保存original AST便于排查，未用于让Python“照存档AST输出”伪装读取。每次测试重建真实ZIP/文本读取路径，再比较最终字符串或异常。两manifest及所有input哈希核验。无需Node运行测试。

## TDD与门禁

均使用Python3.12 `.venv/Scripts/python.exe`，临时目录 `.local/pytest-runs/v2-office-*`。

| 阶段 | 运行结果 |
| --- | --- |
| 映射、原版37组补证、typed stub和真实断言后运行v2-office-red | RED：51 failed、6 passed，命中NotImplementedError；6项为已存在主路径/完整性 |
| 最小完整读取/AST/默认Markdown路径后v2-office-green1 | GREEN：57 passed |
| 增加15组XML/ZIP/metadata边界后v2-office-edges-red | RED：19 failed、63 passed；保留原golden，定位0.9 XML恢复、Number/对象key序、generator error前缀差异 |
| 源规则修复后v2-office-edges-green | GREEN：82 passed |
| v2-office-coverage（仅八owned Office模块） | 82 passed、0skip，branch coverage88.44%（776语句/366分支），85%门禁通过 |
| 受影响DOCX+PPTX ZIP+Office最终回归v2-office-final-corrected | 168 passed、0skip |

最终Ruff check/format通过；mypy strict检查八模块、typed test和PPTX wrapper，10 source files无问题。最初受影响回归命令误写test_pptx.py，pytest退出4且未运行测试；核对文件名后改为现有test_pptx_zip.py，以上168项为实际成功结果。首批采集曾因package exports不允许require package.json而失败，未成有效观测；中间输入移到.local/office-fallback-capture-failed-001保留，修为直接读包package.json后全新重采。未覆盖或更改有效原观测。

## 交接和验证边界

Review修复映射（先于修改）：原ExcelParser对sharedStrings/styles/workbook/rels/comments辅助条目均使用 `files.find`，Office流ZIP保留重复路径，因此命名索引必须保留**首个**条目；sheet正文仍遍历每个条目，不去重。此前 `dict(files)` 错取最后，review原版观测已证明duplicate-sharedStrings与duplicate-styles正文不同。metadata现有next(generator)及PowerPoint单辅助find均已为first语义；PowerPoint关系map/slide内容逐遍历覆盖则属于原源码明确覆盖，不改成first。

Review round1执行记录：归档独立review的两份原输入/node.json/probe.cjs为review-duplicates补证，原字节未改；新增manifest固定SHA与版本。`test_duplicate_excel_auxiliary_entries_use_first`两例先RED（v2-office-duplicates-red：2failed/82deselected，first/last与bold/italic真实差分），再将辅助索引改为setdefault保留first，sheet正文仍遍历全部；v2-office-duplicates-green全Office **85passed**（54direct、28public PPTX、3manifest）。Ruff通过，mypy strict变更模块/typed test通过。已请求原独立reviewer仅复核此项；没有更改其他正常覆盖语义或golden。

public XLSX观测也已保存，root须用dispatcher对比，尤其empty ZIP/no-sheets是主路径成功空串而不会降级。

512MiB实际解压总量/10k条目限制按原源实现，未对真实512MiB解压压力运行；ZIP64、任意deflate损坏类别、罕见XML语法组合、Date原生解析接受的全部非ISO表示尚未穷尽原版差分。此实现覆盖原默认无OCR/附件配置；不实现其他parser格式、未来用户generator配置、浏览器模式或任意AST新节点。上述边界不能写成全部Officeparser库已等价。整体v2上传/HTTP/双库/S3验收及fullsuite均由root执行；本worker依指令不跑fullsuite、不提交、不推送、不改公共notice/依赖/dispatcher/status。
