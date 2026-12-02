# v7 验收记录

2026-12-02最终集成完成：最终v7 `2b4cff97452492ff2cc03143c3d6877e01dc6b39` 的[CI46817983629](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46817983629)为3726pass/0skip/94.17%/352.02秒，全部步骤成功；PR14已merge为main `bad3e047b8635bb67f32628c6b695a2be0f2ca91`，Issue13关闭，远端main/v7同树并保留分支。原main四用户文件20+/1−及study原样恢复，备份/stash保留。下文实现验收与等待资料CI文字为先前阶段记录，以本段为最终状态。

2026-12-02，状态 **accepted（实现已验收；最终资料CI与PR集成待完成）**。v7起点main `a9d9a55862e87528975fe3196a04bd644fda6c46`；先行映射commit `48c65e96cc4fa5eb9b26eaab790d853156e57cf5`先提交，实现`5a9c147653c401b81dee3f3eccdbf76740a79e2f`已提交推送，精确head完整Linux CI通过。固定Nest源`84bc6b1054354b3b5bdff9a24e11f82fdbf07160`。[Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13)、[PR14](https://github.com/ZKshun/knowledge-hub-fastapi/pull/14)以Closes #13关联。

这是移植不是重写，不顺便优化；先映射再代码；不确定先查原项目。对照[规格](spec.md)、[计划](../../superpowers/plans/2026-12-02-v7.md)、[契约](../../contracts/v7.md)。

## 需求与实现对照

| 需求 | 入口→实现→持久化/副作用→失败→响应 | 已运行证据 | 当前结果 |
| --- | --- | --- | --- |
| R7.1 注册/登录/刷新/me | identity.router→AuthService/UserService→PG三表；注册user先独立save再role/link，登录touch后签两token；部分写入失败不补偿；camelCase响应 | 原140身份服务/6seed；真实仓储/服务/并发；[身份报告](identity-implementation.md) | scope通过，独审C0/I0/M0 |
| R7.2 JWT与角色 | transport/body→IdentityRoute真实Bearer verify→当前用户角色→精确五入口role guard→DTO；保留401/403/404/500及先后顺序 | 原438实际HTTP步、151DTO/25Bearer、HEAD与大multipart边界；[HTTP报告](http-implementation.md) | scope通过，独审C0/I0/M0 |
| R7.3 三表与迁移 | 0003_identity显式DDL/10seed，20列/7索引/2FK；旧文档/审核/journal不变；冲突/无版本拒绝而不auto-stamp | 6真实PG迁移及旧head测试7；A独审app+迁移10项 | scope通过，独审C0/I0/M0 |
| R7.4 密码/JWT | BcryptPasswordCodec/JsonWebTokenCodec，成熟bcrypt/PyJWT/cryptography与只读ASN.1；源UTF16、72byte、ms期限/claims/error/key类型保持 | 原45/41/12/90 SDK矩阵与26补充key/EC原观测，216回归 | scope通过，独审C0/I0/M0 |
| R7.5 操作者 | create/upload nullish fallback、PATCH键存在优先；review请求从current user传ID/name；undefined列跳过/null清空；数据库绑定与首次响应raw类型区分 | 原69双库+8controller、2数字PG补证、并发与missing INSERT；[actor报告](actor-implementation.md) | scope通过，独审C0/I0/M0 |
| R7.6 审核人名单 | reviewer-ids→独立ROLE_REVIEWER关系查询，保留角色状态过滤与getRoleCodes不同 | identity与HTTP矩阵的seed/撤角色/禁用/删除/排序观察 | scope通过 |
| R7.7 完整运维与前版回归 | 注册→登录→审核→Rabbit三路→ES/Neo4j，历史原消息独立消费者回放；正式CLI+S3+锁/包/CI | 两配置原36steps/53msg，Python与v6历史6项及正式CLI通过；整版3726项/包/CI通过 | 实现验收通过 |

## 实际限定验证

以下是不同范围、不同运行，**不能相加视为完整suite**。

| 范围 | 结果 | 本地原始记录 |
| --- | --- | --- |
| 身份scope | 162 passed/0skip/97.44%/51.78秒 | `.local/v7-identity-final-001.log/.xml` |
| HTTP/DTO/guard/current storage | 374 passed/0skip/96.92%/140.14秒，438实际请求步骤 | `.local/v7-http-final-002.log/.xml` |
| HTTP独立复核 | 374 passed/0skip/69.17秒；D011窄投影7类变异全部拒绝 | `.local/v7-http-independent-review.md/.log` |
| actor全部限定 | 239 passed/0skip/95.12秒 | `.local/v7-actor-final-002.log` |
| actor独立复核 | 125 passed/0skip/57.18秒，6生产hash不漂移 | `.local/v7-actor-independent-review.md/.log` |
| 密码/JWT及原edge | 216 passed/6.73秒；独立216/6.82秒 | `.local/v7-security-edge-independent-review.md` |
| 历史资源unit明确身份 | 原三文件13 passed/8.36秒；独立13/6.12秒 | `.local/v7-unit-auth-adaptation-002.log`、`.local/v7-historical-unit-auth-review.md` |
| v7实际认证完整链+v6历史消费者 | 6 passed/27.43秒，真实PG/Mongo/Rabbit/ES/Neo4j及loopback模型 | `.local/v7-pipeline-python-004.log` |
| 正式CLI默认审核+S3 | harness exit0，32HTTP/20docsteps/18msg/7管理调用；168指纹同一digest，独立C0/I0/M0 | [CLI实际](cli-verification.md)、`.local/v7-cli-independent-review.md` |
| 旧5 HTTP/E2E认证衔接 | 111 passed/0skip/99.29秒；独立3/6.00秒C0/I0/M0 | `.local/v7-prior-http-final-002.log`、`.local/v7-historical-storage-http-review.md` |
| 旧HTTP契约认证衔接 | v1 186/94.85秒、v6 8/13.04秒（251步骤）、v2/编码/流214/83.80秒，分别运行；独审C0/I0/M0 | [历史HTTP映射](historical-http-mapping.md)、`.local/v7-historical-contract-independent-review.md` |
| 完整unit（非完整suite） | 2499 passed/0skip/56.10秒 | `.local/v7-unit-full-002.log/.xml` |
| 0.7.0依赖同步 | `uv lock --offline`、`uv sync --locked --all-groups --link-mode=copy --offline` exit0，93包 | `.local/v7-package-sync-001.log` |
| 完整测试启动前全仓静态 | locked offline Ruff553/check、mypy219、uv93锁全部exit0 | `.local/v7-complete-{format,lint,mypy}-001.log` |

完整unit诊断首次2448通过/41失败；36项旧review DTO按原v7同输入64场补证修正，余5项新增显式真实JWT unit上下文。再次完整unit2499项通过；随后实现head完整Linux3726项通过，不能用unit代替完整suite。

## 兼容差异、审查与限制

- 不新增logout/撤销/一次性refresh/账户恢复/所有权过滤/身份补偿/业务重试。原注册部分保存、签名失败保留登录时间、Archived直发、审核先保存后文档错误等保持。
- 原seed密码123456实际compare通过；代码JWT默认与env示例不同，两者均按源保留。公开资料均为合成测试账户、key、token，不包含用户真实配置。
- D011已接受的v1 CRUD恢复继续存在：原PG失败可留下Mongo摘要，而Python恢复完整before。追加HTTP原证据保留，通过明确单记录投影及compensated journal证实，不扩展为新的业务修复。唯一获准原缺陷修复仍为v2的D039。
- 原SDK补证修正了PSS约束与短EC签名错误类型；actor补证修正数字ID的首次raw响应与PG绑定差异。均由固定原R→失败测试→最小修正→独立复核关闭。
- 原Python完整链前三轮失败均在测试比较器：不应要求消息含createBy/updateBy、索引/图author对应遗漏，以及原同秒token与本次跨秒重新签发的对应关系。原bytes不改，逐token独立验签/claims/期限/时间窗口后映射最新签发值；第四轮通过。失败生成的5个文档仅按日志ID/标题核对后清理，图计数0，审计`.local/v7-pipeline-failed-own-cleanup.json`。
- 真实服务测试不能证明任意外部模型、全部网络故障或任意自定义key/对象。模型均loopback，不调用付费API。正式CLI及Windows包审计、Linux完整覆盖率与平台构建已通过；最终资料CI和PR集成仍待完成。

## 集成状态

公开MIT仓库已存在；main/v1–v6已按版本保留。v7实现5a9c147已push，PR14仍草稿，实现完整CI通过。最终资料提交与其精确head CI通过后，按既定授权PR merge、核Issue关闭与main/v7同树，保护原main四份用户改动和study后同步；下一版必须从该更新main创建v8。

## 完整Windows首轮及后续处理

七开关完整运行 `.local/v7-complete-001.log/.xml` 已结束：**3714 passed、12 failed、0 skipped，93.64%，2239.01秒**。这不是通过的完整门禁。

其中11项是旧BSON发布9参数与两个发布并发测试漏带新认证上下文。先用原3函数做独立诊断，确认普通client实际401、真实seed登录后原断言通过，再按[actor映射§8.1](actor-mapping.md)仅替换两旧测试的client。正式12项全部通过（7.93秒），原13条assert AST、原golden、生产代码保持不变；见 `.local/v7-linked-publish-formal-001.log` 和 `.local/v7-linked-publish-fix-audit.json`。

另1项为D039 PDF上传：该case总耗时989.628秒，日志中的登录请求0.165秒、上传请求1.169秒；上传两张图片均发生ObjectStorageError，随后返回400，未触发10秒请求超时。等待不发生在已计时的PDF上传请求中；现有日志缺少fixture分阶段时间及400正文，不能断言具体存储根因。该时段RustFS容器日志为空。相同生产代码和测试单独重现时，通过原全部HTTP、三对象、双库断言，1 passed/5.35秒（setup1.18、call0.87、teardown0.05秒，上传201/0.50秒），只在 `.local` 诊断插件保存了响应，不修改PDF、S3超时、原断言或生产代码。原日志和诊断响应均保留，不把这次通过冒称原完整运行通过。

Windows源码包与平台wheel构建成功；`.local/dist-v7-001/audit.json`核对146生产Python文件、59原许可、wheel全部RECORD hash/大小、sdist文档和禁止混入的本地资料。该包早于最新status/work-log/acceptance与两份.gitattributes补充；不是最新资料包。A独审C0/I0/M0，wheel隔离导入及纯本地bcrypt/JWT烟测通过。Linux CI从实现提交重新构建源码及Linux wheel并完成完整测试。

## 实现提交完整Linux门禁

实现head `5a9c147653c401b81dee3f3eccdbf76740a79e2f` 的 [CI46816535735](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46816535735) / [job143239450791](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46816535735/job/143239450791) 成功：**3726 passed、0 skipped、94.14%、378.22秒**。PR测试merge commit为`12d6f46319eeedad65f005b17e6540a94ad1f668`，对应固定head和base a9d9a55。Ruff553、strict mypy219、93包锁、源码/Linux平台wheel、七隔离服务启动和关闭均成功。完整测试覆盖11项认证窄修及D039原HTTP/对象/双库断言；未修改生产存储行为，也未把Windows首轮失败改写成通过。原始结果摘要`.local/v7-implementation-ci-summary.json`。

最终资料head CI待本次文档提交后执行；本节不预写其结果或PR已合并。
