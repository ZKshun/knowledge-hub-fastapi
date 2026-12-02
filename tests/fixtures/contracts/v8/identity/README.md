# 固定 v8 身份与管理服务原证据

固定源 `7c36ac86e3860f240c0dc9740177c6d505aaff52`。先行映射提交 `2a982086a3a92a3eb6e936ae5c22b4c8663f9a61` 与全仓 Ruff574/mypy229/CJS语法门禁之后，于2026-12-02运行本目录原采证；退出码0，原输出文件逐字节复制归档，没有编辑原结果。

352输入：保留原v7配方字节的140同输入，另212个v8服务/管理/状态/分页/角色/统计/故障/并发输入；6个固定SQL seed场景另计。187个服务结果成功，165个原错误是实际观察，不等于165个采集失败；原失败SQLSTATE/异常/trace/存储留存都保留。`summary.json`只陈述采集范围，不是Python验收。

命令（必须使用不存在的新库/输出；本次数据库与输出保留，不能直接覆盖重跑）：

```powershell
.venv/Scripts/python.exe scripts/legacy_v8/identity_capture.py --source-export .local/legacy-v8 --build-manifest .local/v8-source-build-manifest.json --output .local/v8-identity-capture-001 --node D:/lxs-software/nodejs/node.exe
```

- 专属新PG库 `knowledge_hub_legacy_v8_identity`，回环55432/合成kh_test凭据，worker17、UTC；wrapper拒已有库和输出，collector另拒已初始化public schema。仅在新拥有的库内按配方重建合成场景，不删数据库、不动其他服务。
- 固定构建manifest SHA256 `6ab52365968b6d954b318773da02023281b22990bdb6606a80d09902154ced3b`：85源、232编译；导出core.autocrlf=false，源bytes等Git blob。`manifest.json`含完整build、配方与24SDK文件hash，捕获前后检查；`sdk-resolution.json`记录实际解析路径/版本/入口hash，`jwt-dependencies.json`记录实际JWT依赖链。
- `initialization.json`保留12条原初始化SQL的逐条trace、21身份列/7索引/2FK及seed原行/default/版本；`seeds.json`保留6个重复/冲突/部分提交场景。显式Python0004是另一迁移门禁，不把该原新库初始化称为升级。
- `recipes.json`是完整输入，`observations.ndjson`与`observed.json`是逐输入before/outcome/trace/after；`progress.ndjson`记录开始输入，stdout/stderr与任何失败保留。原undefined/Date/nonfinite使用可逆tag；成功outcome的json另存原JSON.stringify结果，不把raw对象和JSON输出混同。
- 真实TypeORM0.3.27/pg8.22.0/PG、bcryptjs3.0.3、JwtService运行；仓储方法故障/写触发器/屏障/并发写显式记在输入和trace。分页Promise.all返回失败后，采集器只等待已启动边界结束再取after，另记capture-drain；不取消兄弟查询。
- `v8-stats-wide-number-controlled-raw`只补原UserService对受控SUM原始字符串的Number转换（真实PG COUNT仍执行）；该例不宣称真实PG存了超大计数。其他统计场景来自实际合成文档行。
- 旧AuthService输入只验证PG/原JWT边界，新增邮件/激活/重置端口是显式受控边界；若被意外调用，采集器会记录并判整次无效。没有HTTP、Redis、SMTP、Mongo、模型、ES或图运行；完整跨层由其他专题证据覆盖，不在此冒称。

主要原观察与后续RED范围见 [身份映射](../../../../../docs/versions/v8/identity-storage-mapping.md) 与 [共享接口](../../../../../docs/versions/v8/interface-mapping.md)。旧v1–v7 golden完全保留，同输入差异使用本版记录核对。
