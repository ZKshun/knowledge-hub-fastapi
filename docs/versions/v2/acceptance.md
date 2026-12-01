# v2 验收记录

- 日期/执行者：2026-12-01，主控制器集成，独立代理分模块复核。
- 状态：**accepted，已合并**。最终代码和文档提交CI均通过；PR4于2026-12-01合并，main/v2远端及本地main已核对。原用户改动保持未暂存。
- Python分支：`v2`；验收代码 `c5f523b001a2d93ac01a09b4fe76c6919be64174`，包含Task4 `8e1c90b`、Task5 `b090839`及跨平台兼容修正。
- 来源：NestJS v2 `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`；起点main `c5ba6c2e6d48bab68596debd65ece58ab53e17f3`。
- [规格](spec.md)、[上传映射](source-mapping.md)、[解析映射](parser-mapping.md)、[契约](../../contracts/v2.md)、[计划](../../superpowers/plans/2026-12-01-v2.md)、[实现学习讲义](implementation-flow-report.md)。
- 环境：Windows/Python3.12.14，uv锁定74包；独立PG55432/Mongo57017/RustFS59000，合成请求/文件/凭据，不使用源项目运行数据或个人文件。

首次最终Linux CI的两项差异已按原版定位并修正：XLSX合成生成器显式保存ZIP创建平台字节；PDF采用原Canvas固定的Chromium zlib私有依赖，保持Linux/Windows原版一致的完整PNG字节。既有golden未改，断言未放宽。[PDF映射和验证](pdf-linux-ci.md)记录实际原Node双平台及正式Python wheel证据。[最终代码CI 46572496999](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46572496999) **1006 passed、0 skipped、92.82%，123.21秒**，所有步骤success。

## 需求与实现对照

| 需求 | 实现方式/入口 | 存储、副作用与失败路径 | 已有证据/结果 |
| --- | --- | --- | --- |
| 上传六格式文件并创建草稿 | `POST /documents/upload/parse` → ingestion.router/DTO → service → FileParser | 解析结果交给既有documents.create_document，PG元数据/Mongo正文；响应八个camelCase字段 | 原52HTTP/双库差分通过；37个原格式service样本经真实HTTP/双库通过 |
| Multer/Busboy请求兼容 | multipart流状态、头状态、参数与字段形状；DTO先验证再判断缺file | 原50MiB文件/1MiB字段临界值、错误顺序；失败不得创建文档 | 原52边界+30新增真实HTTP×3分块+24charset及7参数/字段回归，共121补充测试通过 |
| TXT/MD原文本 | UTF8 replacement解码，不额外清理正文 | 空/仅JS空白由parser service拒绝 | 原文本正常、UTF16原字节误解码、非法UTF8、空白样本匹配 |
| DOCX | Mammoth per-call lazy ZIP reader →原Turndown/GFM规则→cleanMarkdown | 图片仍内联data URI；缺图跳过；不新增对象上传 | 76 scoped测试；共享ZIP审查加密/未知压缩原消息补证已修 |
| XLSX | ExcelJS消费顺序映射→openpyxl工作簿读取→原值/日期/表格规则 | 主路径失败才officeparser fallback；主路径空字符串由service拒绝 | 日期序号0/1/59/60/61、公式缓存、inline空cell、unused坏压缩均有源补证；Office主路径联合108通过 |
| PPTX | JSZip local文件名/数字页序→原regex拼装→失败fallback→cleanMarkdown | 表格→标题→正文，subTitle及重复标题保持 | 原主路径、ZIP边界、公共fallback输出通过 |
| Office fallback | fflate local-header流语义、原AST和MarkdownGenerator可达规则 | 保留空AST metadata输出、重复sheet与辅助文件首值差别 | 独立85项通过，三manifest验证；不将任意错误统一为成功空串 |
| PDF文本/表格/图片 | PDFium/pdfminer低层信息→原PDF.js文本/双向规则及pdf-parse拼装；Skia+固定私有Chromium PNG编码 | storage关闭不抽图；小图过滤；单图失败跳过/批量失败文本回退；表格失败保留图 | Win/Linux PDF44通过、21份PNG完整字节相同；Tc/Cf及跨平台编码审查独立关闭 |
| 修复跨页共享图片挂起 | D039明确授权，正确获取PDF图像，不等待原错误队列 | 保留原4个超时观测，修复另测；只改变此缺陷 | 独立PDF修复断言通过；真实HTTP+双库+S3两页/两图片/原文件在10秒上限内完成 |
| RustFS原文件与图片 | boto3/path-style，HEAD→CREATE→PUT；原key/date/UUID/URL规则 | 解析后才上传原文件；SQL失败保留对象；删除文档不删除对象；URL不持久化 | 48单元+5真实集成；原7组HTTP/三存储链路+3Office上传通过，对象authenticated GET逐字节比对 |
| 资源与取消 | lifespan独立owned客户端；初始化不阻塞HTTP；同步解析to_thread；SDK线程shield/drain | 注入资源由调用方关闭，取消请求不创建文档；关闭拒绝新上传并等待已发SDK调用 | 原客户端取消/关闭故障测试及5应用生命周期/取消/OpenAPI测试通过 |
| 保持v1 | 复用v1领域、SQL/Mongo结构、恢复协议；只共享同一JS空白常量 | 无新业务表/字段/附件表；v1-only测试显式禁用新S3资源 | 118受影响v1测试通过；完整前版回归已随998项全套通过 |
| 公开仓库/分支/Issue/PR | 保留main与v2，Issue#3→PR#4 | 验收/CI通过才合并；下一版从更新main派生 | 完整v2已推送且代码CI通过；PR合并仍待文档提交检查 |

## 验证记录

| 实际检查 | 结果 | 证据 |
| --- | --- | --- |
| Task1/2联合真实双库回归 | 483 passed，0 skipped，93.89%；之后审查修复另有限定测试，不作为最终v2全套 | `.local/v2-task12-full1.log` |
| Task3单元+真实S3 | 53 passed，模块95.60% | [Task3报告](task-3-report.md) |
| DOCX/PDF/Office scoped | DOCX76、PDF43、Office85；主路径ZIP/XLSX联合108；各独立审查关闭 | 各模块实施记录及下面审查表 |
| 新multipart原HTTP+原52双库 | 142 passed | `.local/v2-multipart-green-002.log` |
| 六格式HTTP/三存储/charset补充 | 161 passed，0 skipped，39.12秒 | `.local/v2-formats-s3-003.log` |
| multipart四项审查修复后 | 121 passed，独立复跑一致 | `.local/v2-params-green.log`；独立8.64秒 |
| 原文件上传失败（真实SDK） | 3 passed，17.50秒；非法bucket/凭据/不可达端点原消息与HTTP400前缀，双库零写入 | tests/e2e/test_upload_lifecycle.py |
| 应用初始化/注入/取消/OpenAPI | 5 passed | tests/unit/ingestion/test_ingestion_lifecycle.py |
| D039真实上传链路 | 1 passed，10 deselected；2.22秒整项运行 | tests/e2e/test_upload_lifecycle.py 的D039场景 |
| 正式CLI/README流程 | 迁移head→base→head、索引×2、恢复前后0、六格式真实TCP及双库/8对象通过 | [CLI复现与证据](cli-verification.md) |
| 跨平台修正前静态检查 | 218文件格式/check通过，98源文件类型通过，74包锁通过；修正后227/100见下行 | `.local/v2-ruff-integration.log`及终端输出 |
| Windows完整真实三存储回归与覆盖 | **998 passed、0 skipped，92.89%，338.57秒，exit0** | `.local/v2-full-002.log`；首次无进度输出运行被中断，不计通过/失败证据；之后新增D0391项与上传失败3项均定向通过，最终Linux CI已运行当前完整集 |
| 跨平台修正前许可与打包 | 15原文hash+19文件AST不变；sdist/wheel0.2.0构建成功，wheel17份许可记录且15第三方文件逐字节相同；最终18第三方许可见后续行 | THIRD_PARTY_NOTICES.md、licenses/third-party/manifest.json、`.local/v2-final-publication-audit.json` |
| 首次最终Linux CI（历史失败） | 1000passed/2failed，92.93%，96.42秒；两项跨平台差异已按原证据修正，旧失败输出保留 | [首次CI](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46569073423) |
| 最终代码完整Linux CI | **1006 passed、0 skipped、92.82%，123.21秒**；依赖/静态/原生包构建/三存储全套/容器关闭全部success | [CI46572496999](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46572496999)，job142386795721，代码c5f523b |
| Linux差异修正限定回归 | Windows PDF/XLSX/codec联合66 passed；Linux正式安装wheel PDF44+codec3=47 passed；21份完整PNG与原版一致；XLSX10原输入跨平台重建一致 | [PDF跨平台证据](pdf-linux-ci.md)、XLSX supplement README；旧golden保留 |
| 修正后静态与打包 | Ruff227格式/check、mypy100、uv74通过；Windows平台wheel+sdist的18许可/24vendored文件hash一致，模拟混入.so/.dylib均被排除 | `.local/v2-native-windows-package-audit.json`；Linux同一sdist构建平台wheel/18许可/独立导入通过，私有库只链接libc；临时C文件变化触发uv重建已实测 |

局部数量存在交集，不相加作为独立用例总数。原观测、Python预期与用户允许的修复断言分开保存；文档中的未测边界不能当作通过。

## 差异、独立审查与限制

唯一新增授权差异是[D039](../../refactor/decisions.md)：原PDF跨页共享图片请求挂起，Python正常完成；原4个超时golden不改。其他已发现差异均按原版修复，包含其非理想行为：ZIP默认不查CRC、Excel日期序号、公式falsy缓存、重复辅助entry首值、Busboy不支持的charset返回undefined、原对象留存及匿名URL403。

| 审查 | 已发现/已关闭 | 复核 |
| --- | --- | --- |
| 证据工具+PPTX主路径 | 固定编译树、ZIP名称/范围/长度等全部关闭 | `.local/v2-task12-fix-review.md` |
| RustFS | OS extname与取消close跟踪两项关闭 | `.local/v2-task3-review.md` |
| DOCX/共享ZIP/XLSX | 3 Important：精确ZIP消息、empty inlineStr、全部非目录读取 | `.local/v2-task4-office-rereview.md`，另一代理确认关闭 |
| Office fallback | 1 Important：辅助文件first选择 | 同上，85 scoped独立通过 |
| PDF | 1 Important：horizontal Tc/Cf/TJ语义 | `.local/v2-task4-pdf-rereview.md`，43项+7页原版重采一致 |
| HTTP | 4 Important：charset、顶层重复boundary、filename*原字符集、无效[]路径 | `.local/v2-task5-review.md`，四项ADDRESSED，无待修C/I/M |
| 开源归因 | ExcelJS/pdfminer原许可遗漏已补15份原文；19文件头仅注释且AST保持；sdist/wheel打包已验证，独立归因复核两项均ADDRESSED，C/I/M均0 | `.local/v2-notices-review.md` |
| Linux修正 | XLSX生成器3文件及PDF窗口/CMF/PNG证据均独立通过；native/build review发现uv递归cache glob一项已修正并关闭；补zlib/Chromium/libpng完整许可至18份 | `.local/v2-xlsx-linux-rereview.md`、`.local/v2-png-adapter-rereview.md`；包装复核记录见后续CI |

验证边界：没有穷举所有恶意/损坏ZIP/XML组合、ZIP64、完整HTML5非法树、所有字体/垂直文字/加密PDF/CMYK、512MiB级Office压力或机器断电。已覆盖的文件正文、错误、PNG与三存储副作用均按源对比；不把剩余边界描述成新的功能。Linux alpha差异已由固定编码依赖修正，正式wheel限定验证与完整CI均通过。Windows原全套与本次66项受影响回归分开记录，不把它们相加为新的全套结果。macOS和非x86 Linux未实测。

v2没有数据库模型变化。正式CLI在独立新库执行迁移升/降/升，保留既有v1恢复机制，未对任何业务库做迁移/清理。合成测试S3桶及对象保留；原参考仓库、个人study文件、用户注释和备份不纳入提交。

## 集成与下一步

- 用户已授权MIT、公开新仓库、逐版Issue/关联PR与验收后合并/推送；无生产部署动作。
- [Issue #3](https://github.com/ZKshun/knowledge-hub-fastapi/issues/3)、[PR #4](https://github.com/ZKshun/knowledge-hub-fastapi/pull/4)，PR带`Closes #3`。
- 记录时本地/远程main仍为`c5ba6c2`；完整v2代码已推送至`c5f523b`且CI通过。合并SHA以PR和后续状态记录为准，本记录不预告未发生的合并。
- 最终文档270a873的[CI46573837512](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46573837512)成功：1006 passed、0 skipped、92.82%，117.74秒。PR4已合并为main `4470019085ff7a713eb7d89c6b75994b6db0c7a2`，Issue3关闭；远端v2保留`270a873cdd3ec675e9498e570684b3150698e3e2`。两者tree均`43e2c57fa28baffc720c89e56d23a8f6e905adda`。本地main已快进，用户四文件20增/1删及study hash保持，app AST与验收代码相同；备份stash b68897e和独立patch保留。v3已从该main派生。
