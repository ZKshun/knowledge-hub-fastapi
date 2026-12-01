# 固定原版Office fallback补证

来源Nest SHA `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`，Node22.23.2，officeparser7.3.0；使用原pnpm lock和未修改编译应用。所有输入均为合成或既有合成parser fixture。没有DB、S3、个人文档或Python生产实现参与期望生成。

`observations/`保存37组输入、原OfficeParser默认config AST→Markdown，以及原public parsePptx/FileParserService输出或异常；`edges/`另存15组后续探针。每组输入SHA256和每目录manifest固定输入/观测文件字节。首批manifest另记录原Officeparser parser/util/generator模块哈希；后续探针使用同一已核验导出。

覆盖：既有XLSX/PPTX fixtures；非ZIP/零字节/仅PK/空ZIP；没有workbook但有可恢复工作表；去central仅保留local流；data descriptors；选中条目压缩方式12失败/未选中同方式跳过；selected坏deflate失败/unused坏deflate跳过；截断流；重复local路径；metadata引用换行/日期/custom数字key/Infinity/hex/指数；PPT标题/列表层级/softbreak/表格/notes/master/图片文件名/链接；XML未知entity可恢复与mismatch/缺root/重复attr/未绑定namespace的不同失败。

`bzip2-method`样本只把ZIP method字段改成12，是未知压缩分派探针，里面没有实际BZIP2压缩流；原版在解码前拒绝被选中的method12，未选中条目不解码。不能称为BZIP2解压内容验证。

重采到新目录：

```powershell
$env:LEGACY_V2_DIR=(Resolve-Path .local/legacy-v2).Path
node tests/fixtures/contracts/v2/office-fallback/capture-original.cjs observations-new
node tests/fixtures/contracts/v2/office-fallback/capture-edges.cjs edges-new
.venv/Scripts/python.exe -m pytest tests/unit/ingestion/test_office_fallback.py --basetemp=.local/pytest-runs/office-new
```

先按contract-baseline文档核验固定源码/锁/编译树。采集器拒绝已存在输出目录，ZIP时间戳可能使新生成输入hash不同；保存字节为当前权威。新结果必须人工核验，不自动替换golden。`.gitattributes`禁用本包换行转换。

public XLSX和direct fallback须区别：空ZIP/无sheet时ExcelJS主路径可能成功空串，由service拒绝空内容；同bytes直接OfficeParser有frontmatter。只能在主路径抛异常后降级。XLSX保留Office输出内部长换行；PPTX fallback应用cleanMarkdown。这里保存的public XLSX结果供root dispatcher回归，worker没有改其入口。
