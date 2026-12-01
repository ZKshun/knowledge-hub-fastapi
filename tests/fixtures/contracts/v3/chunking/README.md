# 固定原 v3 分块证据

原则：移植不是重写；先映射再实现；期望来自原版，不从 Python 输出生成。

`inputs.json` 全部由合成 recipe `scripts/legacy_v3/chunking_cases.cjs` 生成；无用户正文、真实文件或凭据。`observations/` 的 101 份 JSON 来自固定原 Nest `96707be645ed649dbf306b2c8585016dbb4f7ebc` 编译后未修改的 `ChunkingService`，并使用真实 `ConfigService`、textsplitters 1.0.1/core 1.2.5。只有 Nest 日志输出被关闭，不替换算法或依赖。执行环境 Node 22.23.2 / Windows。

结果为 95 成功、5 构造错误、1 分块 TypeError，共 858 个完整块。覆盖默认 1024/128 单元、size±1、重叠、中文、emoji/未配对代理字符、JS/Python 空白区别、H1–H7、多个标题/跨块继承、CR/LF/CRLF/Unicode 行终止符、fence/水平线、有序分隔符、metadata/稳定 ID、数值与异常配置，以及 36 个固定种子的组合输入。

异常也保留原结果：overlap>=size 在构造阶段报错；负 overlap 在部分合并路径访问空数组元素并抛 TypeError；NaN、Infinity、零和负 size 的结果没有修正为更严格的校验。每例独立子进程最多观察 8 秒；本轮无超时，采集器遇到超时会中止而不会把它写成原业务错误。

`manifest.json` 包含输入、每份原输出、生成/采集脚本、编译文件、依赖文件的 SHA256。源导出存在 Git 的 CRLF 转换，实际导出 hash 和 LF Git blob hash 同时保留；校验只撤销该已核对的源码换行转换。输入和输出的哈希不做任何归一化。所有 metadata 参数显式传 null 或合成值；这对应管线传入形状，不把内部 undefined 与 null 的差异掩盖成序列化规则。

复跑需要预先导出固定原仓库、按原锁安装并编译；这些操作不由采集脚本隐式执行。必须选择新的输出目录，脚本拒绝覆盖已完成证据：

```powershell
node scripts/legacy_v3/chunking_capture.cjs .local/legacy-v3 .local/chunking-recapture
```

然后比较 inputs 和 observations 的每个原始文件，manifest 的平台/Node/导出或编译元数据按真实环境记录，不要求换机后这些非业务文件哈希相同。Python 验证不需要 Node、网络或数据库：

```powershell
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_chunking.py -q
```

Task2 TDD 记录：typed `chunk()` 占位仅返回 `[]` 时，`default-plain` 的原版完整块断言真实失败（1 failed / 101 deselected）；按固定源码和依赖实现后，101 原观测加证据完整性检查共 102 passed。构造与运行错误分别断言发生阶段和原消息。这里仅记录分块范围验证，不代表 v3 全套/跨平台/外部服务已验收。

移植的第三方算法来自 `@langchain/textsplitters@1.0.1/dist/text_splitter.js`（MIT，Copyright (c) LangChain, Inc.），完整许可在 `licenses/third-party/langchain-textsplitters-MIT.txt`，来源映射在 `docs/versions/v3/pipeline-mapping.md`。
