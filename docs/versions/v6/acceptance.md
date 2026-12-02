# v6 验收记录

- 日期：2026-12-02；状态：**merged**。最终资料head `78c4ace8a125f12517b6493c5833ec5dbeef0158` 的[CI46800055653](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46800055653)/job143183879119成功：2964 passed/0skip/94.05%/365.11秒，15步骤全部通过。PR12已合并main `a9d9a55862e87528975fe3196a04bd644fda6c46`，Issue11已关闭；远端main/v6同树`f99e9d34af6b8ad012d5c1a80fef296119871e47`，版本分支保留。以下保留验收时记录，集成事实以本段为准。
- Python分支v6，映射先行提交`0d7de5731011666a83a9fb8db8ff0a1a6455cf40`；实现`50a04a80ef899ff56cc006285ce96b229b1bccb2`已提交推送，对应实现Linux CI成功，不能把映射SHA当实现指纹。
- 固定源`95917a30f695cb8df97e1f7f0060aeba033b50ab`；起点main`97f4d5807c079c1028277f40914a3c4738c011ca`。
- [Issue11](https://github.com/ZKshun/knowledge-hub-fastapi/issues/11)、[PR12](https://github.com/ZKshun/knowledge-hub-fastapi/pull/12)，`Closes #11`；已标记ready，尚未合并。
- [规格](spec.md)、[总映射](source-mapping.md)、[契约](../../contracts/v6.md)、[计划](../../superpowers/plans/2026-12-01-v6.md)、[学习讲义](implementation-flow-report.md)。

## 需求与实现对照

| 需求 | 入口、存储/副作用与失败路径 | 证据及当前结果 |
| --- | --- | --- |
| R6.1四状态/配置 | documents.workflow/service按原状态检查；精确字符串false；待审只禁title/content；Archived发布仍绕过审核 | 原16配置、187受控文档观察与28真实存储、4metadata；文档291项及根独立247项通过 |
| R6.2审核操作 | reviews.service按原先审后文档独立保存；approve读取Mongo后INDEX；reject先trim、存0、无消息；孤立审核先保存后404 | 原81顺序/3并发/4save；审核154项，独立旧142+新增12边界通过 |
| R6.3查询 | 同表查pending/history/page/count；items-first/lazy COUNT；无文档删除过滤；空body与数字text/html | 原251HTTP含查询/URI/两开关，133DTO；合为137测试通过/95.71% |
| R6.4迁移 | Alembic0002九列与两非唯一索引，无FK/CHECK/unique pending，旧无版本表保护覆盖新表 | 原schema与新旧迁移7项；根应用/迁移由独立代理45项与18URI观察通过 |
| R6.5索引触发 | 新状态流复用三路publisher，DELETE原Published先消息后软删，旧CRUD恢复不重投 | 原confirm gate4；原两模式35step/53msg；Python003版3项完整回放通过/12.07秒，CLI默认19步/18消息通过 |
| R6.6协议/装配 | reviews/router先于动态详情，原DTO/JSON/URI/HEAD顺序；共用PG/ID/时钟/publisher；上传仍Draft | 原251+历史75重采；旧185测试通过；4旧publish integration联合107项及历史3管线回放已通过，衔接独审C0/I0/M0 |

## 已执行验证

这些是不同时间、不同范围的结果，不能相加冒称一次完整套件。

| 验证 | 实际结果 | 原始本地证据 |
| --- | --- | --- |
| 审核完整限定 | 154 passed、0skip、96.41%、49.90秒 | `.local/v6-review-bigint-final-001.log` |
| 审核独审 | 旧142/32.68秒；新增BIGINT12与enum16联合28/6.31秒 | `.local/v6-review-root-001.log`、`v6-bigint-root-001.log` |
| 文档完整限定 | 291 passed、0skip、89.04%、49.24秒 | `.local/v6-document-final-001.log` |
| 文档独审 | 247 passed、0skip、34.61秒 | `.local/v6-document-root-001.log` |
| HTTP完整限定 | 137 passed、0skip、95.71%、21.58秒 | `.local/v6-http-full-003.log` |
| HTTP最后静态重采与回放 | 138 passed、0skip、95.71%、17.53秒；保留上行较早137结果 | `.local/v6-http-static-refresh-20261202/python-final.log` |
| 旧75请求衔接 | 185 passed、0skip、72.67秒 | `.local/v6-http-regression-green-001.log` |
| 两配置完整管线002 | 3 passed、19.76秒；35原步骤/53消息 | `.local/v6-pipeline-python-001.log` |
| 003原完整管线重新采集 | 默认19步18消息、免审16步35消息；原bytes/recipe检查1 passed | `.local/v6-pipeline-*-capture-003.log`与fixture |
| 全unit初跑 | 2010 passed、1 failed、48.40秒，旧枚举断言漏3；该文件16项修正后通过 | `.local/v6-unit-001.log`、`v6-bigint-root-001.log` |
| 全类型初跑 | 186文件4错，均为两个collector的类型声明/Optional处理；生产无报错，窄修后重新采证 | `.local/v6-mypy-001.log`；后续通过结果见本表静态门禁 |
| 正式CLI001 | 25HTTP/19原步骤/18消息/七管理命令/六存储通过；证据独审C0/I0/M0 | [CLI记录](cli-verification.md)、`.local/v6-cli-20261202_013848_412b36/` |
| 最新静态门禁 | Ruff466格式/check、strict mypy186、uv offline90包锁全部通过 | 根实际门禁命令输出 |
| 源码包/Windows wheel001（历史） | 1749/176文件，130生产Python与41许可bytes、RECORD核验通过 | `.local/dist-v6-001/audit.json`；后续构建见003 |
| 源码包/Windows wheel003 | 1750/176文件，130生产Python与41许可bytes、RECORD核验通过；wheel字节与前轮相同 | `.local/dist-v6-003/audit.json`；最终资料CI将重新构建最新文档 |
| Windows全仓七服务/覆盖率001 | 2951 passed、1 failed、0skip、93.48%、1018.00秒；唯一旧lifecycle PATCH发布路径与原v6不符，单项修正1pass/5.22秒及独审C0/I0/M0 | `.local/v6-full-001.log`、`v6-full-001-junit.xml`、`v6-lifecycle-green-001.log` |
| Windows全仓七服务/覆盖率002 | 2951 passed、1 failed、0skip、93.48%、1007.59秒；默认链retained chunks差异日志截断。私有ES确定性复现仅动态_score误拒绝，窄修后15项真实联合通过/14.46秒 | `.local/v6-full-002.log`、`v6-retention-score-probe-001.json`、`v6-retention-real-001.log` |
| 比较器限定独审 | 新12项独立通过/2.75秒；额外10离线断言保留所有业务字段与raw，C0/I0/M0 | `.local/v6-retention-comparator-review.md` |
| 正式CLI002 | PASS，25HTTP/19步/18消息；独审C0/I0/M0，143文件新digest `e8a13c092b791fbf38aa04dd54721cf2b02b1d5277a10d6b51bd24325b47d67d`一致 | [CLI记录](cli-verification.md)、`.local/v6-cli-002-independent-review.md`；不沿用001旧指纹 |
| Windows全仓七服务/覆盖率003 | 2964 passed、0 failed、0 skipped、93.49%、984.76秒；发生在后续历史helper两处比较修改之前 | `.local/v6-full-003.log`、`v6-full-003-junit.xml`、`v6-full-003-coverage.xml` |
| 后续历史helper限定回放与独审 | 旧3入口4case passed、0skip、10.43秒；40步/39原消息与旧入口/golden保留；CLI143当前指纹仍等于002；独审ADDRESSED，C0/I0/M0 | `.local/v6-historical-retention-real-001.log`、`v6-historical-retention-final-audit.json`、`v6-historical-retention-final-review.md`；不是再跑完整套件 |
| 实现head Linux CI | **2964 passed、0 skipped、94.05%、226.33秒**；覆盖最新历史helper；Ruff466、strict mypy186、uv90锁、源码/Linux wheel、隔离服务启动/关闭共15步骤全部成功 | [run46798694652](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46798694652)、[job143179211125](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46798694652/job/143179211125)；`.local/v6-implementation-ci-summary.json`，PR head50a04a80 |
| 最终资料head CI | 待本次文档提交推送后执行 | 不把实现CI当成最后资料head已验证 |

003源码包SHA256为`3da07cecb5c9024b68e85da60134e2a5522e697e0c0f3f2bc915cba2fbda8be9`；Windows wheel为`f7f29905539659b86cf8b194be2cb7716e9bd3826a7cfea46ba37e04d4780db8`。它们记录本次最终文案更新前的构建；最后资料CI会重新构建源码及Linux平台包。

## 差异与审查

BIGINT输入在原Node参数绑定时校验；初始Python文本CAST可能在generic plan空partial索引下不执行。原80read+7并发删除写补证后，审核仓储使用单SQL锚点和UPDATE CTE保留原校验，不改全局驱动设置或共享helper。根限定独审关闭该Important问题。文档主键查询另经自然generic/空和10000全deleted独立诊断，仍执行PK Index Cond中的CAST，未无证扩大修复。

原重复pending、双审核并发、先保存审核后缺文档、归档绕审核、开审正文编辑保留旧索引等均保留。D039仍是唯一用户额外批准的原缺陷修复，已在v2完成。本版不加事务、审核恢复、Outbox、独立worker、业务重试或权限。

根应用/迁移、审核和文档范围独审C0/I0/M0；pipeline/CLI比较器及新采证guard独审完成；003原链路证据回放与正式CLI001/002均通过，CLI证据独审C0/I0/M0。原采证001错误及002旧版本、所有hash和备份保留；不得只改manifest掩盖旧输出来源。旧HTTP/发布集成/历史消息回放已通过且限定独审C0/I0/M0；包001与文档链接通过。完整001保留唯一旧测试失败；旧15assert保留、新增2项，合法PUT发布衔接后单项1pass/5.22秒并独审C0/I0/M0。完整002保留一次chunks比较失败；其日志精确字段被截断，不能反推_score已确认为那次唯一差异。独立私有ES证明_score非存储状态且会误拒绝；v6-only只投影该顶层字段，其余业务/raw严格，12项独审及15项真实联合通过。

Windows完整003通过之后，同类历史helper两处比较按映射窄修，真实旧3入口4case/0skip/10.43秒通过；生产、原golden和旧3入口字节不改。最新限定独审已关闭，ADDRESSED，C0/I0/M0，全部范围未关闭问题为0。CLI143文件已精确复核仍一致；Windows完整003早于这两处修改，其历史范围不变。随后实现head50a04a80的Linux完整2964项已经覆盖最新helper，满足本版实现验收门禁；仅最终资料head CI与PR集成待完成。

## 集成与下一步

v6实现50a04a80已提交推送且验收通过，PR12尚未合并；main保持已验收v5。现有公开MIT仓库与v1–v5远端版本分支保留。提交本次最终验收资料并确认其精确head CI通过后，以PR12合并并核Issue11关闭，再同步远端/本地main和v6，保留原工作区四用户文件与学习资料。随后从更新main创建v7并继续至v21，无需逐阶段再次确认。

2026-12-02集成核验完成：最终CI和PR结果如首段；原main已FF并将四文件用户改动恢复未暂存，仍20增/1删，两Python AST等于已验收main，study两hash不变，无暂存/冲突。保留stash`8e12aaeeffe0341dcb229281701d1a2e90c6ead7`及全部旧stash/patch/完整备份，审计`.local/v6-user-restore-audit.json`。已从更新main创建v7/Issue13，持续执行；不在main直接加入未验收业务。
