# v9 权限与身份原采证

当前 **原 R001 已完成，Python RED/实现/GREEN 尚未开始**。先行映射提交为
94c793a8e4e2cb69279fb86804ac7bdea11c4d8c，固定Nest源为
64dedb2f442aed9d54b15da9877f34f38a256081；详见
[权限映射](../../../../../docs/versions/v9/permission-storage-mapping.md)及
[共享接口](../../../../../docs/versions/v9/interface-mapping.md)。
移植不是重写，不顺便优化；配方只有输入，不内置期望结果；本次原输出来自实际运行固定 compiled 服务。

唯一配方为 scripts/legacy_v9/permission_capture.py、permission_capture.cjs、
permission_cases.cjs。原构建manifest为.local/v9-source-build-manifest.json，
SHA256 f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0，
root已独立构建的100 source/277 compiled，wrapper逐字节复核。
**必须等root全仓无缓存静态与原构建release gate后才能运行；参数本身不证明门禁已通过。**

## 实际 R001 结果

root 完整 static002 放行后，于 2026-12-02 09:23:42.661792–09:24:56.184968 UTC 运行，
用时 73.523176 秒；wrapper/Node exit 0。**402 输入 = 402 原观察，185 原成功 / 217 原错误**；
错误包括非法输入、显式故障与真实 PG 约束，均按原样保留，不是 217 个采集失败。

原始 12 文件（23,628,036 bytes）逐字节归档于 [original-001](original-001/manifest.json)，
包括 [原观察](original-001/observed.json)、[配方](original-001/recipes.json)、
[汇总](original-001/summary.json)、[SDK 始](original-001/sdk-before.json)与
[SDK 末](original-001/sdk-after.json)。capture manifest SHA256
`7349c44b58fea60b477ca179a5d626c7aa3359b18b3e05087b3d8e0df028da84`。
100 source / 277 compiled / 3 recipes 始末相同；19 SDK 包组、1351 文件始末字节相同。
两份 observations 与 402 条 finished、输入顺序一致；各输出 hash 匹配，stdout/stderr 均为空。

下列结论只对应本批原场景，不替代尚待完成的 HTTP/DTO 或 Python 验证：

- `normal-buildAuthUser` 实际五读，权限默认顺序为 `direct, shared, role`。两个 admin-role 交错场景可产生旧 roles 与新权限组合，不能合并独立角色读取。
- `raw-id-14/20` 的 undefined/null findOptions 返回首条权限；`raw-id-19/25` 身份先找到用户 101，后续 raw ID 查询却返回空 roles/permissions。
- 两个 `assign-trigger-second-*` 真实 PG 第二项失败保留首项 402；两个 `assign-duplicate-generated-id-*` 返回输入 `[402,403]`，但重复生成主键 901 令 TypeORM 第二次 save 更新首行，最终只存 403。
- 重复或等价 ID 在 DELETE 前失败；缺失用户空授权成功，非空授权触发 FK。已软删用户可由 direct service 写入，Controller 存在检查则返回 404。
- 软删权限 code 仍触发全局 UNIQUE；`update-concurrent-field` 的加载后并发 icon 修改被旧实体 save 覆盖。旧角色物理删除受新增 role-permission FK 限制。
- `normal-page` 实际成功，total 13；禁用/软删父节点子树隐藏，独立 root-zero 环场景产生原 RangeError。
- 四个 `race-*` 使用真实双调用屏障：不同权限两者成功并留下并集；相同权限一方成功、一方嵌套 UNIQUE23505。此结论限定于显式控制的交错。

## 采集范围

本次 402 条输入/结果名称唯一，覆盖 23 种 dispatch 操作（含 13 个权限方法及身份/Controller/并发补充）。
原运行只使用本目录记录的固定配方；下表保留各组输入与观察边界。

| 输入组 | 原调用与观察边界 |
| --- | --- |
| 13个PermissionService方法 | listAll/getById/getChildren/create/update/delete/page/getTree、角色ID读取/全替换、用户direct ID读取/全替换及有效code计算；保留原返回实体、JS JSON.stringify和PG前后行 |
| raw/DTO分层 | direct命令root undefined/null/数组/primitive；字段缺失/null/空串/原数值类型；HTTP DTO与ValidationPipe由B另采，本目录不冒称已验证DTO |
| TypeORM findOptions与ID | undefined/null谓词、有效ID/前导零、空白/+号、非十进制/非法/溢出、原Number/数组/对象；直接QueryBuilder的NULL绑定与findOne忽略谓词分开记录 |
| 保存与约束 | 默认/全部字段、非枚举type/status、nullable/NOT NULL、列长/INT/SMALLINT/NUL/Unicode边界、软删code全局唯一、no-op、并发字段改写、原行物理删除后save、raw返回类型与GET不混同 |
| 删除 | child→roleBound→userBound严格顺序，禁用child、软删用户link、已roleBound仍读userBound、计数后新关联、各await故障与softsave残留 |
| 分页与树 | 无JOIN的getManyAndCount、首/中/空页、keyword trim与%/_、raw page参数；disabled/deleted parent、孤儿/自环/间接环；id=0递归异常作独立合成输入，不修树 |
| 全替换 | 空数组、重复/等价/禁用/软删/缺失ID、raw非数组；缺role/user、disabled/softdeleted user；DELETE前校验与逐save/ID/真实PG触发器第二项失败、重复生成ID；无补偿 |
| 权限聚合 | direct→viaRole DISTINCT→Set→enabled ADMIN-role重读→18隐式码，保留实际查询返回顺序；disabled role仍供码，隐式码不依赖DB记录启用/存在 |
| 身份五读 | buildAuthUser与login/refresh/getMe：user、原enabled roles、direct、viaRole、独立enabled roles；逐读故障、bcrypt、lastLogin/sign先后，旧JWT claims不增权限 |
| 可控交错与真正并行 | auth roles返回后另SQL禁用/添加管理员角色；两调用者在各自DELETE完成处设屏障，再并发逐save（同/不同permission ID）。配方/trace标注控制操作，不能当自然随机竞态 |
| Controller与旧角色 | 用户权限Controller的存在precheck与direct service无校验分开；raw wrapper ID；旧RoleService物理删除遭新role_permission FK。这里是Controller直接调用，不是HTTP |

## 隔离、真实证据与失败保留

本次 wrapper 创建新库 knowledge_hub_legacy_v9_permissions；重采允许同前缀加三位序号；
拒绝任何已存在数据库，不删除/覆盖旧库。只用回环55432和合成kh_test凭据，并写专属owner comment。
Node再核current_database、owner及空public schema，随后逐await执行固定原26条SQL，无外层事务。
仅在该新拥有数据库内重建合成场景，不共享B/C数据库，不触碰原数据卷。

每例保留recipe、before、原service outcome、实际SQL/仓储trace、after，undefined/Date/nonfinite/BigInt
使用可逆tag；另存原JSON.stringify结果，不能把标签格式当HTTP JSON。故障注入、SQL触发器、
人为交错与屏障均显式记录。成功/错误都是原观察，错误数量不等于collector失败；屏障不完整、
控制SQL失败或触发邮件/Redis越界会判采集无效。

wrapper绑定固定源码/compiled/recipe始末；Node绑定实际解析版本/入口及TypeORM、Nest、
pg和BIGINT/日期/数组解析相关SDK文件始末。输出包括initialization.json、baseline.json、
recipes.json、observations.ndjson、observed.json、progress.ndjson、sdk-before/after.json、
summary.json及stdout/stderr/manifest。任何中途失败保留当时输出与数据库；不覆盖旧结果或仅换hash。

只覆盖原服务/PG/身份与授权调用，不连接HTTP、Redis、SMTP、Mongo、RustFS、RabbitMQ、ES、
Neo4j或模型，不运行Python业务实现。完整DDL升级、原HTTP/DTO、跨服务链路、Python RED/GREEN
与最终验收仍由各对应任务执行。原 R 前本目录仅有待运行矩阵；当前新增 original-001 原字节归档。
