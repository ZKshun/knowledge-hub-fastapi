# v7 身份持久化原版证据

固定源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，Node22.23.2 / pnpm12.5.1，原锁 TypeORM0.3.27、pg8.22.0、bcryptjs3.0.3、@nestjs/jwt11.0.2。2026-12-02 在专用新 PostgreSQL 库 `knowledge_hub_legacy_v7_identity` 采集，worker17；没有调用 HTTP、Mongo、模型服务、ES 或图库。

`identity_capture.py` 先检查固定源68文件和编译181文件、完整JS树及Git LF→导出CRLF对应，再拒绝任何已有数据库或输出目录。执行原12条初始化SQL时逐条await，没有外加BEGIN。仅该自有合成库在各场景间清空三张身份表，其他版本数据库不变。采集期间不修改原应用/SDK文件。

```powershell
.venv/Scripts/python.exe scripts/legacy_v7/identity_capture.py --source-export .local/legacy-v7 --build-manifest .local/v7-source-build-manifest.json --output .local/v7-identity-capture-001 --node D:/lxs-software/nodejs/node.exe
```

该命令在数据库已存在时会拒绝重复运行，不能覆盖原记录。需要再次采证时先协调新的独占资源和配方，不删除本次结果冒充首次运行。

- `initialization.json`：原12 SQL/PG catalog20列、7索引、2FK、原seed与三项真实bcrypt密码检查。
- `seeds.json`：6场景；完整init重放、同ID不覆盖、role-code/username/pair冲突的逐批提交残留；最后一项明确是先删除用户后单独执行原link INSERT的FK诊断。
- `recipes.json`、`observed.json`：140场服务输入、调用/SQL trace、响应或原错误、前后真实PG状态。含缺/null/宽ID、独立两save、ID碰撞更新、两屏障竞态、touch之后两sign失败、refresh与me第二读。
- `observations.ndjson`：采集时逐项追加的原记录；`stdout.log`、`stderr.log`、`summary.json` 保留实际进程输出和exit0结果。
- `manifest.json`：源/编译/采集器/SDK/每个原输出的SHA256；`jwt-dependencies.json` 记录实际解析到的jsonwebtoken文件。原始文件从本地输出逐字节复制，没有归一化ID、密码哈希、时间、JWT或错误消息。`$undefined`/`$date` 是采集器显式类型标签，不是HTTP JSON。

真实bcrypt盐、雪花ID和时间会变化；之后Python对照必须声明对应关系，并同时检查原始值与副作用关系，不能修改这些golden以适配实现。合成密码、合成JWT secret及原公开seed是配方内容，未读取用户真实环境或资料。

manifest SHA256 `490a4502d6e6c2ba909521ac8a000d058469abfaae09a95feeabb5723208dda5`；observed SHA256 `ed9104e54093d5d48a128bb0e3ba5a7821f373195b1a1a9ba002d6bef1653c16`。本轮仅证明原直接服务与真实PG边界，不能替代后续Python RED/GREEN、HTTP、迁移或整版验收。
