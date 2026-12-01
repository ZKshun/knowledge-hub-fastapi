# XLSX primary supplemental evidence

固定源：`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`，Node `v22.23.2`，ExcelJS `4.4.0`、JSZip `3.10.1`。只使用合成输入，直接调用未修改的编译原版 `parseXlsx`，不调用 Python parser 生成 expected，不涉及真实 `.env`、HTTP、数据库或 Office fallback。

`values.xlsx` 和 `original.json` 是原有日期/JS Number 补证，字节保持不变。`generate.py` 将最初 openpyxl 生成器中的日期序号、数字及日期样式原样保留；固定 core XML 的创建/修改时间与 ZIP 头时间/权限，重建结果与历史 `values.xlsx` 逐字节相同。openpyxl 版本随本仓库 `uv.lock` 锁定。`0.30000000000000004` 经 openpyxl 写 XML 后实际为 `0.3`，这项观测不证明原版在未舍入输入上的行为。

`inputs/` 是本轮审查对应的最小差分及必要对照：空 inlineStr 行/尾列、空普通str、共享空字符串、空 richText、公式缓存零，以及不被工作表引用的坏 DEFLATE 文件和两种目录标志。模板是已归档 `../parser/fixtures/xlsx-basic.xlsx`；生成器先校验其固定 SHA-256，再仅替换 worksheet/sharedStrings XML，或追加固定内容并破坏压缩数据。目录对照证明 ExcelJS 跳过目录，DOCX 的 lazy 规则由其已有独立回归保护。

`observations.json` 是新一次原版直调的原始 JSON，包括上述 10 个输入的 SHA-256、完整成功内容/异常正文、固定源及 Node/依赖版本、执行模块和有关锁定依赖源码哈希。新记录中 `values` 内容与历史 `original.json` 完全一致；历史记录没有被补写或替换。`manifest.json` 覆盖全部输入、两份观测和本目录 recipe/说明文件的哈希。

从全新克隆复现（先按 `docs/versions/v2/contract-baseline.md` 准备固定源码、pnpm lock 和编译 export；以下从 Python 仓库根执行，选择新的输出目录）：

```powershell
uv sync --locked --all-groups
uv run python tests/fixtures/contracts/v2/xlsx-supplement/capture.py --legacy .local/legacy-v2 --output .local/xlsx-supplement-recapture
uv run pytest tests/unit/ingestion/test_xlsx.py -q
```

`capture.py` 首先复用 `verify_source` 验证固定 source/lock、完整 24 个编译 JS、原始 parser hash 与 Node 版本，然后生成输入并执行 `capture-original.cjs`。只往显式输出目录写，不覆盖本目录的已归档观测；进程失败或超时直接报错，不能生成成功结果。可将输出目录中的 `values.xlsx`、`inputs/*`、`observations.json` 与本目录逐字节比较。跨平台 zip/zlib 工具链若产生不同输入字节，先调查并重新对照原版，不能修改 recorded hash 来掩盖差异。

普通 pytest 不需要 Node 或原仓库：它校验记录哈希、重跑 Python 解析器对照，并在临时目录执行生成器证明输入 recipe 可重建保存字节。原版采集是额外、显式的复现步骤。

## Linux recipe 元数据映射（2026-12-01，先于修复）

Linux CI 的 recipe 断言暴露了生成器遗漏，未发现本例的压缩正文差异。标准库 `ZipInfo.__init__` 根据 `sys.platform` 将 `create_system` 默认为 Windows 的 `0` 或 Unix 的 `3`；现有 `values_workbook` 已显式固定此字段，`worksheet` 也沿用固定模板的 ZipInfo，但 `unused_corrupt_entry` 新建的条目遗漏了该赋值。

真实 Linux 复现使用 `python:3.12-bookworm@sha256:5f0cc9bc924d72614831d2b1575de5d7c4114609a0d42ca60dfc2f0abca10dd6`（Python 3.12.16、zlib 1.2.13，openpyxl 3.1.5）。修复前 10 份输入中 7 份完全一致；三个 `unused-corrupt-*` 样本各只有新增条目中央目录的创建平台字节从 `0` 变成 `3`，其余 ZipInfo 公开字段及全部其他字节一致。`unused-corrupt-deflate.xlsx` 的差异位置为 offset 6474，Linux SHA-256 为 `c2dc2d626307fed726b9247e0a65957acbd0f3562c6527c9981fa7049fbcc735`，与 CI 的实际失败值相同；归档值仍为 `1e419038256ebf54448157926d4ab1a1ecb0129bea95aa43f8dcbc46c3b0812f`。

对应修复仅在新建 extra ZipInfo 后显式设置 `create_system = 0`，重建归档输入的原始平台元数据，不读取当前宿主平台。保留原输入、`original.json`、`observations.json` 以及其中所有预期哈希，不更改生产 XLSX parser。已有 `test_xlsx_recipe_rebuilds_recorded_input_bytes` 在实际 Linux 环境取得 RED，继续用它验证修复；只更新本 README 与生成器本身的 manifest 哈希。

修复后，Windows（Python 3.12.14 / zlib 1.3.2）和上述 Linux 镜像分别重新生成，均为 **10/10 输入逐字节等于归档输入**；两平台的 recipe 与 manifest 两项针对性测试均通过。10 份输入及两份原始观测 JSON 的 12 项 SHA-256 与修复前一致。此验证限定为生成器可重建性，不冒充整套应用或新的原版解析采集；Python parser、原始输入、原始结果均未改动。
