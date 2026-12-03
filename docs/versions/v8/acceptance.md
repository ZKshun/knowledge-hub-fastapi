# v8 验收记录

2026-12-02，状态 **merged，完整验收通过并已通过PR16合并main**。Python分支v8从已验收main `bad3e047b8635bb67f32628c6b695a2be0f2ca91` 创建，先行映射 `2a982086a3a92a3eb6e936ae5c22b4c8663f9a61` 早于导出/采证/实现；候选0.8.0实现已提交推送为 `fffce7a0062b0b5916abcb52d0bfddc97446ff34`。[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)、[PR16](https://github.com/ZKshun/knowledge-hub-fastapi/pull/16)以Closes #15关联。固定原Nest v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`。

这是移植不是重写，不顺便优化；先映射再代码；不确定先查固定原项目。MIT和逐版Issue/PR/验收合并推送已获授权，仅D039原缺陷修复例外继续保留。原main四份用户注释/文档与docs/study不在本版提交中。

入口：[规格](spec.md)、[总映射](source-mapping.md)、[契约](../../contracts/v8.md)、[计划](../../superpowers/plans/2026-12-02-v8.md)、[教学讲义](implementation-flow-report.md)。环境Python3.12.14/Windows、uv95锁定包、项目0.8.0；首轮Linux CI静态失败已修，修复head339b226完整Linux suite **5279pass/0skip/94.32%/866.25秒**。

## 需求与实际实现

| 需求 | 完整实现与结束状态 | 当前证据 |
| --- | --- | --- |
| R8.1 用户资料、管理、改密与角色分配 | 11 users HTTP→原DTO/实时JWT角色→同一UserService/PostgresIdentityStore→UserVO/message；逐条角色替换及部分失败保留 | [身份实现](identity-implementation.md)、[HTTP实现](http-implementation.md)；352原服务/6seed、498原HTTP与实库并发边界 |
| R8.2 角色管理 | 5 ADMIN操作→RoleService→PG角色/link检查；list/create省status，get/update保留raw返回 | 角色状态/唯一冲突/软删关联/无事务与原服务逐调用对照 |
| R8.3 用户统计 | 当前身份→查user→按author独立COUNT/SUM，不改成一次事务查询；JS Number返回 | 原统计输入、真实SQL空/NULL/精度与交错验证 |
| R8.4 邮箱注册激活 | strict配置true且邮箱truthy→PG用户及link→Redis双键EX86400→真实SMTP；激活先删键再PG | [认证编排](auth-flow-mapping.md)、48原trace、实际两模式全链、原邮件/Redis证据 |
| R8.5 密码重置 | 精确PG邮箱→小写Redis键TTL600/冷却>540→6位code/SMTP；verify→PG改密→DEL | 原catch/cleanup覆盖错误、严格code比较、实际新密码登录/旧密码401，真实邮件绑定 |
| R8.6 logout与旧token | logout仅message；PG每次构建AuthUser；改密/logout后旧Bearer/refresh仍有效 | 498原HTTP与14步身份链，重置前token贯穿后续文档审核 |
| R8.7 Redis/SMTP/配置/DDL | 成熟redis-py/aiosmtplib技术协议适配；12raw配置；0004仅加SMALLINT默认1，保留旧行和0003 | [配置192原证据](configuration-evidence.md)、[基础设施](infrastructure-implementation.md)、6真实迁移与旧迁移回归 |
| R8.8 文档贯穿/交付 | 已验收文档三管线接新身份，默认/免审、PG/Mongo/Rabbit/ES/Neo4j；正式CLI003及完整Linux CI均通过，最终资料CI成功且PR16已merge | [全链映射和失败记录](pipeline-verification-mapping.md)，原默认20doc18msg/免审16doc35msg，各14身份/2mail |

## 当前验证

所有数量仅代表各次限定范围，不相加冒充完整suite。

| 验证 | 实际结果 |
| --- | --- |
| 原隔离构建 | 原锁install/build成功，85 source精确Gitblob/232 compiled，原manifest SHA6ab52365…83b；Node22.23.2/pnpm12.5.1 |
| 身份作者限定/独审 | 525pass/23skip（skip属于当时C新增Redis目录），另12SQL通过；B独立明确8文件537pass/0skip/202.48秒，C0/I0/M0；A生产覆盖96.09%单独记 |
| HTTP作者联合/独审 | 作者921pass/0skip/96.81%/263.00秒；root独立同921pass/0skip/210.46秒，C0/I0/M0；含498原HTTP三序列、DTO/primitive/表单和旧传输 |
| 历史HTTP | B另55pass/0skip/105.73秒，旧匿名53与两真实HTTP序列；旧golden不改 |
| root配置/Auth/接线/迁移 | 配置192/Auth48/接线3；C独立联合263pass/0skip/12.98秒，C0/I0/M0；包括6新真实迁移与旧14服务单元 |
| C Redis/SMTP | 初235pass/0skip/93.74%限定，A独立235pass但发现两Important；正式新原3R→实际3RED→窄修后作者239pass/0skip/3.01秒，A独立239pass/0skip/2.90秒，两I均关闭C0/I0/M0 |
| 原全链 | 013统一全静态/始末hash后，默认14auth20doc18msg2mail、免审14auth16doc35msg2mail，原raw与chat3/6精确归档 |
| Python全链 | 初3pass/0skip/28.28秒。A独立001两pass一Rabbit setup timeout；默认002遇PG日期被host窗口约束，v8-only比较器改为按真实时钟来源测量，2明确RED→GREEN；A独立新3整链+2时钟回归5pass/0skip/38.64秒，I1关闭 |
| 最近全静态 | 原补证前014：Ruff format632/check、mypy253、Node、两新recipe始末SHA均通过；之后窄修须最终再全检查 |
| 锁与许可 | uv95，旧92外部package完整条目不变，仅redis6.4.0/aiosmtplib5.1.3新增；67原许可，旧59不变。独审1306旧fixture/22,757,987bytes与accepted main精确相同 |
| 全unit | 首001为3628pass/4fail/75.20秒，新增UNDEFINED导出窄修后完整002 **3634pass/0skip/146.47秒**；不是含集成的完整suite |
| 配置导出限定 | 192原配置+2新export+旧四文件，作者339pass/4.17秒，C独立339pass/12.38秒C0/I0/M0；原工厂raw值保持 |
| 正式CLI | [完整CLI记录](cli-verification.md)：003通过、40HTTP/20doc/18msg/7管理命令/2SMTP/3embedding/3chat、41OpenAPI，187实际文件三时刻指纹一致，正常关闭 |
| 静态历史与最终修复门禁 | 015缓存模式曾通过，但首次CI发现采证脚本I001，不能把该lint结果当最终证据；修复后全无缓存Ruff637、no-incremental mypy253、Node语法、锁95通过，root独立018全无缓存Ruff637通过，339b226的Linux全静态也成功 |
| Windows包003 | uv build exit0；163生产PY、67许可、235项RECORD、2349个sdist文件、133docs/1553合同fixture核验，独立隔离导入9模块通过；构建绑定实现fffce7a，后续文案/采证脚本修订不在此快照中 |
| Windows包004 | 2355输入构建始末不变；实际CI同片段exit0，235RECORD/163PY/67许可、2354sdist/133docs/1557fixture完整核验，绑定339b226；生产wheel与003同hash |
| Linux包 / 静态 | 修复head339b226的[CI46834311057](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46834311057)/job143298835081：静态/锁、Linux构建与新增完整包内容门禁均成功，真实服务已启动 |
| 完整suite覆盖 | 上述CI **5279passed/0skipped/94.32%/866.25秒**，与本地收集5279一致；17步骤全部success，包括服务关闭。完整范围为unit/integration/contract/e2e及8服务开关 |

## 差异、失败与保留边界

- 保留源 `/users/me` 动态id错误、角色筛选分页TypeORM错误、非原子双键、无事务角色替换、注册PG残留、重置后不撤销JWT。只修Python相对源的偏差；未新增业务outbox/补偿/恢复/重试。
- 数据升级使用已接受Alembic显式0004；原CREATE IF NOT EXISTS不升级旧表。ADD列物理顺序与从零原DDL不同，但列名/类型/默认/约束、21身份列/7索引/10seed及旧数据逐项核对；没有擅加unique或重seed。
- Redis INFO NOPERM与合法Unicode邮件地址原wire成功、Python失败，按正式新原证据窄修；A独立239项复核已关闭，证据/三SDK/30冻结指纹全匹配。
- 表单重复[]原qs合并而旧Python嵌套造成DTO拒绝，六原输入1RED后窄修并保留旧传输回归。比较器leading-zero ID和lastLoginAt问题只修helper，未改生产或golden。
- 采证保留原失败retry001、config001缺SDK绑定、supplement001晚改recipe的诊断输出；所有正式更改均门禁后真实新R，不改hash冒充重采。
- 版本号更新离线001/002因cache缺元数据失败，003用原索引锁/同步成功；外部锁条目由独审精确验证未升级。
- 模型与邮件仅回环合成。真实SMTP/Redis/多库集成不等于外部生产供应商部署或线上故障演练；未部署。

## 首轮CI、包与产物独审

实现fffce7a的[CI46833034048](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46833034048)/job143294595909在 `scripts/legacy_v8/http_sdk_capture.py` 导入排序I001失败。本地同一文件 `ruff check .` 缓存模式exit0、`ruff check --no-cache .` exit1已复现；缓存初始成因未确定，不能归咎于Linux业务差异。只修采证脚本排序，旧原结果与配方留存，新配方已通过全无缓存Ruff637/no-incremental mypy253/Node语法/锁95，再真实重采632DTO+13primitive；新inputs/observed与旧SDK精确bytes相同。旧136HTTP文件、135原manifest条目及旧配方快照均保留，新目录sdk-ci保存实际始末hash/exit0；作者647pass/0skip/1.17秒，root独立647pass/0skip/1.34秒。不是只更新hash。此轮未运行任何业务suite。

Windows包001在配置修复前只作诊断；002进程已终止，仅留下构建开始日志，无产物/exit；均保留。003于07:27:12–07:28:14UTC成功，2350输入前后hash不变；wheel SHA `18c29832e1fc429a9fc9be2e39dc015e8d670bb1b3e377c0ce15565ccbaf0b36`，sdist SHA `c14dbee578fbab98414e8cff092003cade6ff52f65d9a1a05c9a0b9ab070ecb2`。审计首次把被Git忽略的ruff缓存当fixture而失败，只修本地审计集合为受控输入，随后实际包审计通过；不修改包或产品。

CLI独立复核涵盖34份raw HTTP与6份仅解析JSON的补充HTTP、两实际EML及10JWT签名，187当前/三时刻/ZIP字节一致。后续对象复读因59000连接拒绝未到GET，未重启服务；正式003及先前实际在线GET证据保留，不能声称这次再次在线GET通过。四处旧完成状态文案已纠正并独立窄复核关闭M1，C0/I0/M0。发布审查C0/I0/M0，386候选无运行数据/真实env/study，旧1306fixture与59许可原bytes不变。

Windows004于07:38:15–07:39:18UTC从修复后冻结字节成功构建，2355输入无变化；wheel与003同hash，sdist SHA `b15ad75fb7ee303da422d07664d4c73ccd13aa4126208a11906533bb4a9b2e7c`。实际提取quality.yml校验代码运行exit0，独立包审查C0/I0/M0；新增原SDK归档与历史快照已包含，242生产/许可/迁移构建输入和CLI187未变。此后验收文案更新由最终Linux包门禁检查，不声称004包含未来文案。

后续只读对象复核受阻时，确认宿主Docker引擎未运行。重新启动已安装Docker Desktop及原九个专用测试容器后均healthy，保留容器与数据卷，未触碰其他项目或重跑CLI。原先连接拒绝仍如实保留。

## 完整Linux实现验收

[CI46834311057](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46834311057)/job143298835081 对应PR head `339b226a94e75f83a50be51b2cee8d24ba1e9952`，实际checkout为GitHub合并预览 `7336308bbac6aa1cab41671870e4ff5819cb1e9a`，base仍bad3e047。完整 **5279 passed、0 skipped、94.32%、866.25秒**，与独立收集5279项一致；全部17步骤成功。Ruff637/strict mypy253/uv95、真实八开关服务、完整suite与正常服务关闭均通过。首次I001失败不删除，当前通过覆盖采证排序修复与原证据归档。

Linux wheel为py3-none-linux_x86_64，236个RECORD全部hash/size验证、163生产Python/67许可相符，唯一新增二进制为预期Chromium zlib .so；SHA `0704926902ecaf08690b8db493d514ac91183e77ee97f6270d1cad7ee278f99e`。sdist2354文件/2352输入/133docs/1557合同fixture均核对，SHA `f638e0501e722a5f2a89a8c8b06205f059bbb341ce8f8213cd57887385073e3a`。这些数值来自实际CI日志中的包门禁输出，不把构建成功代替内容核验。

最终独立文档预审C0/I0/M0，151本地链接有效；四部分教学讲义包含八条完整需求链，未关闭实现/交付问题为0。此次待提交变更仅验收Markdown，不修改187个CLI绑定文件或已验证生产代码。最终资料精确head CI仍必须通过才合并PR。

## 集成前记录（历史，最终结果见下节）

当时PR16仍草稿，Issue15开放；映射与实现fffce7a均已push。正式CLI及其产物独审、Windows包003和发布范围审查已完成；修复head339b226完整Linux CI已通过，最终资料CI仍待完成。验收后通过PR合并，保留main/v8；同步原main前创建新用户改动备份并核恢复，再从更新main继续v9，无需逐阶段询问。

## 2026-12-02 最终集成完成

最终资料head `9bc29858cab1a7723ba80fd8166d9390dbe75641` 的[CI46837605656](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46837605656)/job143309819661全部17步骤success：**5279passed/0skipped/94.29%/798.36秒**。完整log与摘要保留`.local/v8-ci-final-docs-001.log`、`.local/v8-final-ci-summary.json`。Linux wheel SHA0704926902ecaf08690b8db493d514ac91183e77ee97f6270d1cad7ee278f99e，最终sdist SHA21dd9b9c11c09198b27a3a736dff6f22585d19b3c9f1728660a30eeb8f0f0da0；包门禁通过。实现CI的94.32%仍是另一实际运行，不替换为最终数字。

PR16于08:19:21Z合并为 `752fe61f583a9c6fabea8e863a879b7ad53d1dfe`；Issue15closed/completed。远端main与保留v8同树 `8097bc049763e8636dc35c4a168a4cf0a2cabb11`。本地main已FF并恢复用户四文件20+/1−、Python AST及study原hash；stash368cb87a和所有备份保留，未提交用户内容。v9随后从该accepted main创建，继续既定任务。本节替代此前“最终资料CI/集成待完成”的时间点记录。
