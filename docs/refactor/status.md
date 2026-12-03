# 当前重构状态

## 2026-12-03 v9 实现验收通过、最终资料与PR集成（当前）

**v8已合并；v9实现整版验收通过：两次精确实现CI各8076 passed/0skip，覆盖94.30%/94.34%；正式CLI002、Windows002/Linux包及独审均通过。历史Windows首轮失败和窄修验证保留。最终资料提交CI及PR18集成尚待核验。** 活动worktree `../knowledge-hub-fastapi-port`、v9；实现HEAD/origin/v9已推送`0c13dd5d90c6516caaeeb296cdaa5a24dec1a2e1`，先行映射94c793a仍早于代码。PR完整CI47042478874/job144034006710及push47042471954/job144033984537均success，17步骤全通过；每次8076项，1545.68/1603.71秒。PR checkout58de368与head0c13dd5d同树02188eb9。accepted main `752fe61f583a9c6fabea8e863a879b7ad53d1dfe`。[Issue17](https://github.com/ZKshun/knowledge-hub-fastapi/issues/17)、[PR18](https://github.com/ZKshun/knowledge-hub-fastapi/pull/18) Closes #17。[规格](../versions/v9/spec.md)、[计划](../superpowers/plans/2026-12-02-v9.md)、[验收](../versions/v9/acceptance.md)、[讲义](../versions/v9/implementation-flow-report.md)。

- **移植不是重写，不顺便优化；先映射再代码；不确定查固定源。** 持续授权v1–v21/MIT/逐版Issue+PR验收合并推送；仅D039源缺陷修复例外。不新增业务outbox/补偿/重试/撤销/新事务。原参考库只读，原main四用户文件和study不提交。无待用户决定事项，不在小阶段询问继续。
- 固定Nest v9 `64dedb2f442aed9d54b15da9877f34f38a256081`，27变化路径、62业务操作；100源/277编译、原锁构建与全部采证绑定。权限402、团队312、迁移10表91列40seed、HTTP1379/DTO1654/primitive39/raw30/guard70原证据已冻结。旧v8的498HTTP同输入前缀保留，原SDK/HTTP配方不改。
- T2权限作者450pass/0skip，root独立28关键PGpass/385deselected；跨夜55622.70秒仅墙钟不作性能结论。T3作者1888限定/真实3测试1379观察通过，raw guard源码两处兼容修正6RED→1900GREEN，A独立82关闭、C0/I0/M0。T4团队319限定、root30关键PG通过。T5新0005五表38列30seed，39迁移+4装配+1共享PG所有权通过，独审关闭。各次数重叠，不能相加冒充完整suite。
- 保留JWT→Roles→Permissions、Public团队树403、raw true HTML、via-role不筛role.status、删除后逐save局部失败、团队软删后删成员、旧role新FK500和五次身份查询。旧0001–0004原bytes不变；历史v7HTTP及v7/v8两模式流程限定8pass/0skip/118.55秒，五新表seed/前后不变。1631旧Git blob（1558fixture/69许可目录文件/4迁移）核验相同。0.9.0仅项目版本变化，94外部依赖记录不变，离线同步成功。
- **最新原整链成功**：ready004独审C0/I0/M0、root独立34安全测试和真实Win32锁probe通过后，全仓006 format/check无缓存、mypy、9Node及lock全0，381绑定前后同；真实default003与no-review002均success、recipe/runtime始末同、无finalization错误。各14auth+31管理；default20文档HTTP/18MQ/embedding3+chat3/SMTP2；免审16steps（14HTTP+2replay）/35MQ/embedding6+chat6/SMTP2。155文件/27.4MB完整raw、19recipe/test快照、4307SDK/start/命令/模型ready/进程关闭证据已封存，外manifest SHA2420b5f6129c029d249daa5a22f29f130d482fb7ca9200b63c4f8d60378eaea1。C逐raw独审C0/I0/M0；29359项文件/结构/语义核对为审查断言，不是pytest测试数。
- canonical default SHA6f88c5d23f9e04ecb5eac9575205a559ceb775d9c5b1b30fdb50dea5d1df1320；no-review d7b68edb8146d155b70c65ae4d71501c073526950eb3c575563bbcad4084f475。旧default002成功仍在default-r002.json及原目录（SHA d3058f2c…17e5），A逐raw审查与rootprovenance复核C0/I0/M0。旧外manifest原bytes另存provenance/manifests/default-r002.json；不要覆盖历史recipe或golden。
- 默认R001及免审R001曾因Windows observed替换WinError5失败，实际已产生的PG/Mongo/Redis/SMTP和失败证据保留。root真实Win32无shareDelete目标读锁复现5、源锁复现32、释放成功，实际锁持有者未知。仅采证Path.replace对Windows5/32有限≤1秒/40次并留诊断，不重复业务请求；永久锁仍失败且target/.part及主错误保持。新两R各2条瞬时I/O失败均恢复，没有业务重发。免审失败自有document386707136106991616的ES1doc1chunk/Neo4节点4边先完整归档再精确清理，旧库/Redis与原ES59200历史数据不动。
- Python整链已冻结：auth helper 23限定通过及root10个原JWT签名核验；state helper按原证据修正首次TTL下界、固定seed bcrypt和免审replay无request形状，50限定通过，A独审C0/I0/M0。最终两模式加完整provenance共3测试，作者48.49秒/独立44.77秒，均0skip；160绑定始末相同，独立6个权限/raw/header反例通过，C0/I0/M0。原R recipes/fixtures不再修改。Python ES59201/Neo57688/Redis56380 DB15写槽已归root，A末检均为空。
- 全静态gate007通过：无缓存Ruff format/check、strict mypy、9 Node syntax及lock，381绑定始末相同。完整suite001已实际启动（.local/v9-full-suite-001，统一执行session30726），八真实开关/独立coverage/JUnit/85%门槛。该轮实际结果及修正范围见下两条，不将上述限定次数相加。运行器独审及root10个纯内存异常场景通过，SHA d836cda8cee94d1ea834aa59e75842c0e179c91769aa80ae3e5f06911b4cf5b2；必须0失败/0错误/0skip、原始exit0与绑定无漂移才能判通过。
- Windows完整suite001于03:35:13–04:35:03 UTC实际结束：8076项，7972pass/104fail/0error/0skip，3579.71秒，coverage93.940431%；这是失败轮，不作整版通过。2563绑定始末相同、无finalization错误。root逐JUnit确认104全部同一TypeError missing required permission_store，四文件BSON9/http38/interleavings2/v4HTTP55。证据.local/v9-full-suite-001-root-summary.json及完整原始日志/JUnit/coverage。
- 已先形成[历史发布适配映射](../versions/v9/historical-publication-mapping.md)，源码/离线实际SQL及4反例经root审阅。仅修改tests/support/v7_storage_identity.py：显式permission_store=None复用真实PG，严格检查5次身份SQL后交完整tail给原业务oracle，不改生产/golden。A四文件107pass/0skip/93.47秒，2127绑定同；root独立2关键trace pass/37 deselected/2.57秒，C0/I0/M0；static008全部通过/381绑定同。当前helper ba7f4e5d…3ea59，原927edc4f…bba0保留；root核全套2563绑定仅此helper变化。服务槽已归root；Windows包002已实际执行并通过（见下）。
- 整版复验使用即将提交的精确head Linux完整CI：仍要求全部8076、0skip、覆盖≥85%、真实八开关及平台包。Windows首轮失败与修后限定结果分别记录；不把限定数相加或把首轮改成通过。单一测试辅助变更由对应全部真实用例验证，完整CI继续覆盖整版，不另重复同一一小时Windows全套。

- 正式CLI001已实际运行失败并完整退出：.local/v9-cli-20261203_043845_48a3d7，actual-001.log，源码startup=end摘要8b3a56a5ef53c0cd497ee2f0012ccf5831d58221c25c70b48c6e46b2708226de；6管理+3Git命令完成，应用未启动/业务HTTP0。就绪predicate错误要求Popen.pid=实际模型PID：Windows启动器66276而ready模型63464，导致10秒等待失败。自有端口均已关闭、Redis owner释放、共享端口原状态保持；新PG/Mongo/vhost/bucket失败资料保留。A只修.local CLI harness的launcher/runtime身份核验，先映射/实际模型GET复现/反例/两模型就绪probe，不改10秒/生产/冻结model_server/原R。旧94fdbc候选保留；修正与独审已完成，CLI002实际结果见下条。

- **正式CLI002实际通过**（04:49:51–04:51:21 UTC）：`.local/v9-cli-20261203_044951_297664`，harness0、无失败；72双向rawHTTP（原65步+7额外请求）、62业务OpenAPI、7管理+3只读Git命令、20文档步骤/18MQ、3 embedding+3 chat/2SMTP、真实37byte TXT与RustFS GET全部通过。429生产/迁移/比较器/输入文件startup=ready=ending=current，摘要68549d424cb226387c4b4726f3b9d0577e9804e8bb05b5d1e7407defbbeba965；ZIP429及manifest20文件逐hash一致。实际CTRL_BREAK及四段shutdown日志齐全、server3/harness0、无强杀；自有端口关闭、Redis owner释放、共享端口保持。root已逐原始文件复核，C独立产物审查已完成C0/I0/M0。[正式CLI报告](../versions/v9/cli-verification.md)记录边界和失败，不替代完整suite。
- CLI就绪harness只修launcher/runtime PID契约：先映射，实际旧predicate RED003、新双模型GREEN001，32纯用例及root独立32通过；关闭/错误/指纹七函数AST不变。当前harness7129bad9…ff40b，旧94fdbc与早期诊断失败全部保留，生产/冻结model_server/原R不改。

- 服务仍为PG55432/Mongo57017/RustFS59000/Rabbit55672、PythonES59201/sourceES59202、sourceNeo57687/Python57688、Redis56379及56380；源最新scope default_r003/DB5、no_review_r002/DB6。最新Node18152/88728已强制结束，launcher末检无漂移、exit4294967295且无runtime-ending，如实保留，不称优雅关闭。合成模型64956:58113、45756:58114及SMTP74944:58118和旧HTTP43124–26保留。仅回环模型/SMTP，源卷不动。
- Windows包001真实build/CI同代码gate均exit0，2828输入始末无变化；179生产PY、67许可、251RECORD，sdist2827文件/146docs/1940fixture，0005和排除规则通过。证据.local/v9-package-build001-result.json及v9-package-ci-gate001-result.json；包是当时候选bytes，后续验收MD不伪称同一快照。C实际产物只读独审C0/I0/M0（v9-package-result-independent-review-001）；Linux由最终精确head CI验证。
- **Windows包002实际通过**：2830输入始末同，wheel179生产PY/67许可/251RECORD、sdist2829文件/2827输入/148docs/1940fixture。wheel SHA98de3b4e…d1e8d、sdist4be05d3d…d72083；CI相同内容gate与C产物独审C0/I0/M0。构建后结果文案不冒充002快照，最新文案由最终Linux exacthead包覆盖。全版发布范围及增量审查关闭；root再次核1631历史bytes、381静态绑定和429CLI绑定无漂移。
- **Linux实现整版CI已通过**：PR run47042478874与push47042471954各8076/0fail-error-skip，coverage94.30%/94.34%；未修改30分钟时限，17steps含关闭全部success。Linux wheel179PY/67许可/252RECORD（唯一预期zlib.so），sdist2829文件/2827输入/148docs/1940fixture；两run包原bytes相同，实际sha和完整日志见[验收末节](../versions/v9/acceptance.md)。最终资料只改Markdown，仍需该提交完整CI再合并。
- 新用户备份.local/v9-user-before-sync-files及patch/audit已建立（6个文件：四tracked+两study），patch SHA a39253cd51caabfe69b7f1bea3c070d914655b24af12c73a60e29f067403db78；原main仍752fe61、20+/1−、两Python AST不变、study两hash不变。v9恢复器在内存中对当前候选四文件预演通过，尚未stash/FF/恢复。合并前重新核实际bytes，保留所有旧stash/备份，严禁重跑v8恢复器。
- **下一步**：提交/push本次最终验收资料→核其精确head完整CI→PR18merge/Issue17closed/远端main-v9同树并保留v9→保护用户改动FFmain→从新accepted main继续v10。v10只读预览索引`.local/v10-readonly-preview-index.json`含11份源/SDK接点资料，未建分支、正式映射、导出安装或实现。

## 2026-12-02 v8完整实现验收（历史，最终集成见上节）

**v7 merged；v8实现完整验收通过，最终资料CI/PR16集成待完成，尚未merge。** 隔离worktree `../knowledge-hub-fastapi-port`，v8，核验HEAD/origin `339b226a94e75f83a50be51b2cee8d24ba1e9952`；初始实现fffce7a、先行映射2a982086，起点accepted main bad3e047。[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)、[PR16](https://github.com/ZKshun/knowledge-hub-fastapi/pull/16) Closes #15。

- **移植不是重写，不顺便优化；先映射再代码；不确定查固定源。** 用户授权持续v1–v21/MIT/逐版Issue/PR验收合并推送，仅D039源缺陷修复例外；不得新增业务outbox/补偿/撤销/重试。原main用户四文件和study不提交。
- 固定Nest v8 7c36ac86。范围41操作、用户/角色管理、统计、激活/重置/logout、Redis/SMTP、0004单列迁移；原352身份/498HTTP/632DTO+13primitive/295infra/192配置及默认/免审全链已采证，领域/真实链/文档独审C0/I0/M0。[规格](../versions/v8/spec.md)、[验收](../versions/v8/acceptance.md)、[讲义](../versions/v8/implementation-flow-report.md)、[CLI](../versions/v8/cli-verification.md)、[计划](../superpowers/plans/2026-12-02-v8.md)。
- **完整实现CI通过**：[46834311057](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46834311057)/job143298835081，对应339b226、merge preview7336308b：**5279passed/0skipped/94.32%/866.25秒**，与本地收集5279一致。17步骤全部success，Ruff637/mypy253/uv95/真实八开关/正常关闭成功。证据`.local/v8-implementation-ci-summary.json`及完整log。
- 首CI46833034048仅采证脚本I001失败，缓存ruff曾误报；无缓存复现后仅排序，旧136HTTP/135manifest entries及recipe快照保留，再实际重采632+13，新旧inputs/observed原bytes相同。647限定与root647独立通过。后续原采证门禁使用无缓存Ruff；不只更新hash。
- Windows004与Linux平台包实际内容门禁成功：163生产PY/67许可、Windows235RECORD、Linux236含唯一预期zlib.so；sdist2354files/133docs/1557fixtures。旧1306fixture/59许可/92外部锁条目不变，只新增redis6.4.0和aiosmtplib5.1.3。001诊断/002中断/003历史包均保留。
- 正式CLI003 PASS，40HTTP（34raw+6parsed）/20doc/18msg/7管理命令/2SMTP/3embedding3chat/41OpenAPI；187文件startup-ready-ending/current同digest dc919fee…b3375a，正常CTRL_BREAK/server3/harness0。001dotenv/GBK及002ES超时失败保留；后续对象复读连接拒绝不冒称通过。生产和实际比较器未随文案/SDK修复改变，无须重复CLI。
- Docker引擎曾停止，已启动原安装程序并仅恢复九个任务容器全部healthy；原数据卷与其他项目不动。PG55432/Mongo57017/RustFS59000/Rabbit55672/ES59200–1/Neo4j57687–8/Redis56379保留。模型/SMTP只用回环合成，不使用付费模型或真实邮件。
- 新v8用户备份`.local/v8-user-before-sync-files`及patch SHA6ee3528c8109cef5d1756ca5fab36f473186bb118609e7fe5eae8effc80fac73；四文件20+/1−、两Python AST/study两hash不变，恢复器内存预检通过。尚未stash或同步原main；merge后必须重新核当前bytes再保护/FF/恢复，保留所有stash备份。
- v9固定源64dedb2f、27变化路径，服务/HTTP/DDL四份只读预览在.local；只预读，不曾创建v9正式分支/代码。必须v8合并并同步main后才派生v9。
- **下一步**：仅提交最终验收Markdown并等待精确head完整CI；成功后PR16 ready/merge、核Issue closed与远端main/v8同树、保护用户改动FFmain；从更新accepted main继续v9。无待用户问题，不在小阶段询问继续。

## 2026-12-02 v8 implementing与首轮CI（历史）

**v7 merged；v8候选0.8.0实现/限定独审/正式CLI通过，Windows包003通过，首轮Linux CI采证脚本静态问题已修并重采，修复head完整CI运行中，未整版验收或合并。** 活动worktree `../knowledge-hub-fastapi-port`，branch v8，HEAD/origin `339b226a94e75f83a50be51b2cee8d24ba1e9952`修复已推送，初始实现fffce7a；先行映射2a982086。起点main `bad3e047`。[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)、[草稿PR16](https://github.com/ZKshun/knowledge-hub-fastapi/pull/16) Closes #15。

- **移植不是重写，不顺便优化；先映射再代码；不确定先查固定源。** 已授权持续v1–v21/MIT/逐版Issue/PR验收合并推送，仅D039源缺陷修复例外。原main四用户文件/study、所有stash和备份保留，无用户待决策。
- 固定原v8 7c36ac86，85source/232compiled原锁构建后正式原R：身份352+6seed、498HTTP/632DTO+13primitive、C295观测、配置192；原完整两模式各14auth/2SMTP，默认20doc18msg、免审16doc35msg，chat3/6。所有recipe经全静态/始末hash才R，失败/诊断输出保留，旧1306fixture与main精确bytes不变。
- A身份独立537pass/0skip/202.48秒C0/I0/M0；B HTTP联合作者921pass/96.81%，root独立921pass/210.46秒C0/I0/M0，另55旧HTTP通过；root配置/Auth/接线/迁移C独立263pass/12.98秒C0/I0/M0。C先235独审发现Unicode邮件与INFO NOPERM两I，原3新R→实际3RED窄修后A独立239pass/2.90秒，两I关闭。
- root真实pipeline首3pass/28.28秒；独立001遇Rabbit setup timeout、002遇PG/host时钟窗口偏差，保留失败且不扩大超时/日期容忍。v8-only按源PG默认日期实测PG前后窗口，2RED后A独立3整链+2clock **5pass/38.64秒**，I1关闭；生产/历史helper未改。
- 完整unit001为3628pass/4fail/75.20秒，Settings新增UNDEFINED无法JSON导出；映射→2新RED→只省略缺失/隐藏rawsecret导出，原192配置不变，C独立339pass/12.38秒。完整unit002 **3634pass/0skip/146.47秒**。历史015缓存静态曾通过，首CI暴露I001后已修；最新无缓存 **Ruff637/check、mypy253通过**；uv95只新增redis6.4.0/aiosmtplib5.1.3，旧92外部package完整条目不变，67许可原bytes核验。
- 正式CLI003 **PASS**：`.local/v8-cli-20261202_071416_2b7eab`，40HTTP/20doc/18msg/7管理命令/2SMTP/3embedding3chat/41OpenAPI；187实际生产/比较器/输入三时刻digest `dc919feeff26400e0ed927cac951c30549165048e2dc620c00be612883b3375a`。正常CTRL_BREAK关闭server3、harness0。CLI001 dotenv MAIL_FROM引号+GBK日志harness问题、002 ES读等待30秒均失败保留；003无业务/timeout改动重跑通过。
- 原资源43118/43119/43121HTTP，43122/43123全链，SMTP58108；Redis56379专属DB1/2/4/5/6/13/14，Python测试8/9/10–12/15。CLI自有HTTP/模型/SMTP进程已停，DB/vhost/bucket保留；共享PG55432/Mongo57017/RustFS59000/Rabbit55672/ES59200–1/Neo4j57687–8/模型58103–4保留。模型/SMTP均回环合成，无外部邮件或付费模型。
- [验收记录](../versions/v8/acceptance.md)、[CLI](../versions/v8/cli-verification.md)、[教学讲义](../versions/v8/implementation-flow-report.md)保存逐需求/失败/实际结果。Windows包001仅诊断、002中断、003与004实际构建/审计通过；339b226完整Linux suite运行中，覆盖率和最终资料CI仍待结果，不能将限定次数相加当完整suite。
- **下一步**：等待339b226完整Linux CI；成功后记录实际数量/覆盖并提交最终验收资料、等待最终head CI→PR16merge/保护用户改动FFmain→从更新main继续v9。CLI/Windows004/发布独审均已完成。

- 续核：CLI产物独审C0/I0/M1（四处旧文案已修且窄复核关闭）；发布审查C0/I0/M0、386候选/287原始stage字节一致。Windows003构建exit0、163生产PY/67许可/235RECORD/2349sdist/133docs/1553fixture审计通过，绑定fffce7a。002中断日志及审计缓存集合初次失败保留。
- 实现CI46833034048/job143294595909在采证脚本http_sdk_capture.py唯一I001停止，未运行suite。已复现缓存ruff0而--no-cache1；已排序、保留136旧HTTP文件及配方快照、真实重采632DTO+13primitive，与旧inputs/observed精确bytes相同；647限定通过及root独立647/1.34秒通过，生产无改动。完整无缓存静态及新head CI必须通过。
- 新v8用户保护备份已建立，patch SHA `6ee3528c8109cef5d1756ca5fab36f473186bb118609e7fe5eae8effc80fac73`，四文件仍20+/1−/Python AST不变、study原hash相同；恢复器内存预检通过。尚未stash或写原main。

- SDK修复后无缓存全静态Ruff637/mypy253/Node/锁95通过。CI已在uv build后增加已要求的纯标准库包RECORD/完整源与许可/平台/排除规则验证；Windows004实际同门禁exit0；新head Linux静态/锁/构建/包检查通过，完整suite运行中。当前未整版验收。

- 当前CI [46834311057](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46834311057)/job143298835081对应339b226，全部服务启动成功、完整suite运行中。Windows004 2355输入不变、2354sdist/1557fixture，wheel同003，sdist SHAb15ad75f…b2e7c，独审C0/I0/M0。Docker引擎曾停，已仅恢复原九个任务容器且healthy，数据卷保留。v9只读27路径及服务/HTTP/DDL预览在.local，尚未创建分支或正式实现。

## 2026-12-02 v8 正式映射（当前，优先于下方历史）

**v7已验收合并；v8 mapping，未原导出/安装/运行或写业务代码。** 活动隔离工作树`../knowledge-hub-fastapi-port`，实际分支v8从已验收main `bad3e047b8635bb67f32628c6b695a2be0f2ca91` 创建；[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)。固定Nest v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`，比较v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，31变化路径。[规格](../versions/v8/spec.md)、[总映射](../versions/v8/source-mapping.md)、[接口](../versions/v8/interface-mapping.md)、[契约](../contracts/v8.md)、[计划](../superpowers/plans/2026-12-02-v8.md)为入口。

- **这是移植不是重写，不顺便优化；先映射再代码；不确定先查固定原项目。** 压缩和交接必须保留。已授权持续v1–v21、MIT公开仓库、每版Issue/PR/验收合并推送；仅D039批准PDF共享图片挂起修复。除原v1 CRUD恢复外不加身份/Redis/邮件补偿、outbox、原子消费、token撤销或业务重试。
- v7 [PR14](https://github.com/ZKshun/knowledge-hub-fastapi/pull/14)已merge、Issue13closed；保留v7 `2b4cff97452492ff2cc03143c3d6877e01dc6b39` 与main同树 `e01bbeaef447f496888dad076d57d510375239f0`。最终 [CI46817983629](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46817983629)/job143244311556：**3726pass/0skip/94.17%/352.02秒**，全部静态/锁/平台包/隔离服务成功；实现CI46816535735为3726pass/94.14%/378.22秒。最终资料只12Markdown差异，独审C0/I0/M0。
- Windows完整001仍按事实保留3714pass/12fail/93.64%/2239.01秒；11旧测试漏认证已窄修并独审，D039曾ObjectStorageError，具体存储根因未确诊，未改生产/PDF/超时；原单项与后续两次完整Linux皆通过。CLI/包/许可结果见[v7验收](../versions/v7/acceptance.md)，不把失败改写为通过。
- 原Python main已FF后恢复四份用户改动，仍未暂存20+/1−，两Python AST等于已验收main；study两原hash不变。新stash`ea0365eb5076d479d8f3a624130832aca10e3357`、`.local/v7-user-before-sync-files/`、patch SHA`25426d41a3fa9d560627b79e06c0b8dba1516330774a8316925b1b7c3c368ba9`及所有旧备份保留。恢复脚本先dry-run通过，sandbox写原文件拒绝且写入0；正式宿主权限应用后完整验证成功，`.local/v7-user-restore-audit.json`。未改用户文字或提交study。
- v8范围：新11users+5roles+4auth操作，候选业务总41；email_verified SMALLINT默认1、Redis双键/TTL、回环SMTP、原logout仅消息。源现无邮箱unique/角色替换事务/激活原子消费；保持待激活login先status再verified、PG邮箱精确匹配与Redis lowercase差异。原新增列只在CREATE，Python沿显式0004升级，保留0003和旧数据。
- 正式映射唯一writer：A identity-storage/interface；B http/contract；C infrastructure/auth-flow；root spec/source/migration/plan/状态。之后生产分界按总表：A身份模型/store/UserService/RoleService；B HTTP/DTO/guards；C Redis/SMTP/activation/reset/email；root AuthService/config/迁移/装配/整体。仅最小迁出UserService且同对象重导出，统计唯一同store的两个文档只读查询，不另造模块。
- 所有v8 R未执行；只读本地四预盘点草案已转正式资料中。必须完整映射独审、Git仅Markdown和源/链接核验、提交push并建Closes #15 PR后，才导出/安装/采证/写代码。旧v7服务/专属库/卷保留，无v8服务已启动；SMTP未来硬限回环合成sink，模型不付费。
- 三路正式映射独审已收口C0/I0/M0。仅文案/呈现问题：C表格管道转义、授权沿既有授权而非再询问、B误写验证码trim已按源严格相等且不trim修正；均窄修关闭。根17Markdown/286本地链接/31固定源blob及无v8导出、Git docs-only门禁通过。
- **下一步：先提交push映射并建Closes #15 PR；之后固定v8原锁导出构建，原R→RED→最小移植、完整门禁、逐版继续。** 无待用户问题，不在小阶段询问继续。

## 2026-12-02 v7 原实现与完整链路验证（当前，优先于下方历史）

**v6 merged；v7实现已accepted，最终资料CI与PR14集成待完成。** 活动隔离工作树`../knowledge-hub-fastapi-port`，v7严格从已验收main `a9d9a55862e87528975fe3196a04bd644fda6c46`派生；HEAD/origin/v7为实现`5a9c147653c401b81dee3f3eccdbf76740a79e2f`；先行映射48c65e96早于代码。[Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13)、[草稿PR14](https://github.com/ZKshun/knowledge-hub-fastapi/pull/14)，Closes #13。以Git核对，不能把映射CI当实现验收。

- **这是移植不是重写，不顺便优化；先映射再代码；不确定先查原项目。** 已授权持续完成v1–v21，每版Issue/PR/验收合并推送、MIT；仅D039允许PDF共享图片挂起修复。不在小阶段询问继续。不增加业务outbox/重试/补偿；保留已接受v1 CRUD恢复，身份注册无事务/补偿。
- 固定Nest v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，28变化路径、16新TS；隔离原68source/181compiled，原锁安装与构建成功，manifest SHA`af896088a23ef390c5e1222f85837c601552a09c90f6128489213a3154ce1984`。参考Nest/frontend只读；[规格](../versions/v7/spec.md)、[总映射](../versions/v7/source-mapping.md)、[接口](../versions/v7/interface-mapping.md)、[契约](../contracts/v7.md)、[计划](../superpowers/plans/2026-12-02-v7.md)为入口。
- v6已通过[PR12](https://github.com/ZKshun/knowledge-hub-fastapi/pull/12)合并、Issue11 closed；最终v6`78c4ace8a125f12517b6493c5833ec5dbeef0158`与main同树`f99e9d34af6b8ad012d5c1a80fef296119871e47`。精确head [CI46800055653](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46800055653)2964pass/0skip/94.05%/365.11秒，15步骤成功，分支保留。
- 原Python main四用户文件仍未暂存3+/1−、6+、5+、6+，共20+/1−；两Python AST等于main，study两hash不变。v6保护stash`8e12aaeeffe0341dcb229281701d1a2e90c6ead7`及旧备份保留；patch SHA`f02a58bd3eeaededd67bbe3acc101706e1420c27bcc7535e5c16b114d8a12c30`。下一次同步须新备份，不复用旧备份覆盖用户当前文件。
- 先行全部映射独审C0/I0/M0，唯一上传router writer归属已修；48c65e96提交后才原采证及实现。所有权A identity模型/store/service；B身份HTTP/guard与文档/上传/审核router；C文档/上传/review actor、reviews.models/store及documents.storage_models窄数值绑定；root crypto/app/迁移/整体E2E-CLI。单文件唯一writer。
- 原R归档：identity140服务+6seed；HTTP405默认+19免审、151DTO+25Bearer；actor69真实PG/Mongo+8controller；security45密码/41expiry/12sign/90verify。Windows保留端口3113–3212导致原启动失败，真实bind后改测试端口43113/43114/43115，不改系统；旧失败和原recipe保留。actor001中7upload因synthetic parser端口setup失败，002有效69；旧文件不覆盖。
- A身份scope最终162pass/0skip/97.44%/51.78秒，B独审C0/I0/M0，真实并发2项另独立复核；[身份实现](../versions/v7/identity-implementation.md)。B原424步真实HTTP回放通过2pytestcases/49.96秒；追加14原HTTP覆盖actor/TXT/50MiB边界已加入最终438步，最终限定和独审结果见下。空updateBy使原Mongo残留、Python已接受v1恢复，须显式检查compensated及before恢复，不能改生产或旧golden。
- root crypto189原测试通过；独审补26原key/EC边界，20RED后修正PSS参数与EC错误类型，新旧216pass/6.73秒，A独立216pass/6.82秒C0/I0/M0。成熟bcrypt5.0.0/PyJWT2.15.1/cryptography50.0.2/asn1crypto1.5.1，uv93；只读PEM ASN.1，不自研密码。59第三方许可（原41原bytes+18）归档，manifest原CRLF保留；完整打包核验待做。
- root0003身份迁移6真实PG RED→GREEN/2.84秒，20列/7索引/2FK/10seed、旧文档审核journal保留、down/up/无版本拒绝/冲突回滚；A独审app+迁移C0/I0/M0、10pass/10.39秒。旧migration两head断言已按新0003窄适应7pass；不修改原SQLseed或注册事务边界。
- B匿名53+DTO/Bearer177共230pass/19.24秒；早期40失败为缺lifespan/错误要求JSON UTF8原字节，修正测试为真实lifespan+语义JSON，保持原golden及accepted serializer。旧64review DTO同输入固定v7重采，36新增unknown字段差异先RED后133pass，8controller+binding9另通过。
- C actor初始51unit/69真实库通过，完整scope发现create数字0响应应rawnumber/PG应str；窄PGbinding修复已1GREEN。A独审另证PATCH actor1应成功rawnumber，Python旧_text拒绝；C按原证映射后新Number正式2场补证、2RED→2GREEN，A独立复核I1已关闭。undefined reviewer跳过实际最新DB列，null清空，保留并发与missing-row INSERT行为。旧review存储28项name默认变化按原R适应，scope已冻结，239限定/125独立结果见下。
- 首次完整unit诊断2448pass/41fail/66.19秒；其中36旧review DTO已如上适应，余5生命周期/日志/审核接线仅增加显式unit identity store+真实JWT。三原文件13pass/8.36秒，A独立13pass/6.12秒C0/I0/M0；[历史测试映射](../versions/v7/historical-test-mapping.md)。不使用autouse或guard bypass。整版再次运行尚待所有scope稳定。
- [完整链路映射](../versions/v7/pipeline-verification-mapping.md)先于新recipe。原auth失败raw保存/三身份表快照I1/M1经独审关闭，3RED→GREEN；完整Ruff532/check/mypy215后启动原43116/43117，worker47/48、新PG/Mongo/vhost。默认20steps/18msg、免审16steps/35msg均exit0，原完整bytes及3+6合成chat归档v7/pipeline；Python真实链路与历史v6回放6项已通过，独立6项也通过，详见下方实际记录。
- 原资源：HTTP43113 Node75752/launcher49504、43114 Node56296/launcher32896；全链路43116 Node74440/launcher65616（外wrapper73796），43117 Node76268/launcher83028（外20108）。专用PG55432/Mongo57017/RustFS59000/Rabbit55672-admin55673/原ES59200-Python59201/Neo4j57687-57688保留；loopback模型58103/58104，图/ES写root串行独占。旧3102–3112及数据卷不触。测试NO_PROXY=127.0.0.1,localhost。
- 最近全静态003 Ruff537/check、mypy216通过；前001 uv自动editable重建尝试PyPI被沙箱网络拒，002 B编辑中间format失败，日志均保留，003改用同一锁环境.venv工具运行。最终uv locked/sync/包构建仍必须实际完成。当时包版本0.6.0，随后已更新0.7.0并重新锁定同步，最新结果见下。
- 最新收口：C239pass/95.12秒及A125独立57.18秒C0/I0/M0；B374pass/96.92%/140.14秒、438实际HTTP步，A独立374/69.17秒C0/I0/M0。旧5集成/E2E首次109pass/2fail仅测试对400早拒PATCH过宽actor预期，正窄适应；B旧contract固定v7同输入重采推进，不动旧golden。
- root完整unit最新2499passed/0skip/56.10秒；v7两模式与v6历史consumer实际6pass/27.43秒，A独立6pass/31.32秒C0/I0/M0。前三轮pipeline比较器动态作者/同秒token假定失败已修，生产未改；失败自有5 IDs核对后清理，图0。
- 0.7.0 bump/uv locked offline sync93成功；最近全locked静态Ruff546/check/mypy217/锁通过。正式CLI `.local/v7-cli-20261202_042829_74be09` exit0/PASS、32记录HTTP/20docsteps/18msg/7管理命令、正常CTRL_BREAK关闭且server3（日志graceful、无force），168生产/比较器/input指纹startup-ready-ending同`d70425f96b9b1ae081e6f741f5580e273db7bef1112d1b2e8d1d7900871b0bb2`；A运行证据只读独审C0/I0/M0；13产物、168当前指纹、真实双库/对象/队列/ES/图与自有关闭均复核。[验收草稿](../versions/v7/acceptance.md)、[讲义](../versions/v7/implementation-flow-report.md)、[CLI实际](../versions/v7/cli-verification.md)已建。
- 最后旧回归已冻结：C5文件111pass/99.29秒，A限定3pass/6秒C0/I0/M0；B v1四文件186pass/94.85秒、v6两文件8pass/13.04秒（251步）、v2/编码/流五文件214pass/83.80秒，75+251固定原同输入重采，A105文件/326原记录与7变异独审C0/I0/M0。历史contract按测试边界实际签JWT并走真实guard/PG，不冒称每例login；C E2E实际seed登录。
- 发布材料独审C0/I0/M0：59原许可/旧41不变、68原Git源/181编译、163 SDK hashes、99完整链rawwire核验，300候选不含真实env/study/privatePEM/Node运行依赖；B旧HTTP105候选由A另核。交付文档两M（旧“未执行”状态、漏reviewer-ids教学链）已修并窄复核关闭。原Python main四用户文件最新仍20+/1−、未暂存。
- 完整Windows运行`.local/v7-complete-001.log/.xml`已启动（session64853），七真实服务开关/NO_PROXY/独立coverage与basetemp；之前locked全Ruff553/check、mypy219、uv93通过。尚未完成，不提前声称整版或覆盖率通过。三个agent只读预盘点固定v8`7c36ac86e3860f240c0dc9740177c6d505aaff52`，只写.local笔记，未创建v8分支/正式docs/代码；必须等v7验收合并main后才进入v8。
- 完整001当前已出现11F：`tests/integration/pipeline/test_publish_bson_boundaries.py`9参数、`test_publish_interleavings.py`patch/delete2；collect-only3726项与进度索引对应已核。两旧调用方直接建httpx client，漏接C新publish_app的认证上下文，guard先401；C正在独立PG/Mongo限定诊断，暂不改实际文件，待完整001结束收全失败后按原映射窄修。其余完整测试仍在运行，未验收；不改生产/旧golden/失败断言。
- **完整001已结束：3714pass/12fail/0skip，93.64%，2239.01秒。** 11项漏认证已按actor映射§8.1窄修，两旧文件正式12pass/7.93秒，原13条assert AST不变。另D039上传400伴2次ObjectStorageError，989.628秒total而上传请求仅1.169秒；无fixture分段及原400正文，不能确诊存储根因。单项原断言重现1pass/5.35秒，保存201正文/阶段耗时；未改生产、PDF、超时或golden。原失败和RustFS空日志保留，详见v7验收记录。
- Windows0.7.0源码包/平台wheel构建成功，146生产Python文件/59许可/RECORD及本地资料排除核验通过；`.local/dist-v7-001/audit.json`。B只读复核v1–v6全部1165原fixture Git blob原bytes不变，CLI168绑定文件仍与正式ending一致。
- **实现完整Linux CI通过**：[46816535735](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46816535735)/job143239450791，3726pass/0skip/94.14%/378.22秒，Ruff553/mypy219/uv93及源码/Linux平台wheel、服务启动关闭均通过，覆盖11项窄修与D039。两文件独审及Windows包独审C0/I0/M0，183原stage字节核验通过，只有两份.gitattributes增加-whitespace属性。没有修改尚未确诊的存储行为。
- **下一步：提交最终验收资料并等其精确head CI，PR14合并、保护用户改动同步main，再正式v8映射开发。** 新备份`.local/v7-user-before-sync-*`/patch SHA25426d41a3fa9d560627b79e06c0b8dba1516330774a8316925b1b7c3c368ba9已核，四文件20+/1−及study保持，守卫恢复器内存预检通过；尚未stash/写原main。

## 2026-12-02 v6 验收现场（历史，最终集成见上节）

**当前：v5 merged；v6 accepted，实现已提交推送且Linux完整CI通过，未关闭独审问题为0；待最终资料head CI、PR12合并与main/v6同步。** 活动隔离工作树 `../knowledge-hub-fastapi-port`、分支v6，严格从最新已验收main `97f4d5807c079c1028277f40914a3c4738c011ca` 创建。[Issue11](https://github.com/ZKshun/knowledge-hub-fastapi/issues/11)、[PR12](https://github.com/ZKshun/knowledge-hub-fastapi/pull/12)，关联Closes #11；先行映射head=`0d7de5731011666a83a9fb8db8ff0a1a6455cf40`，实现head=`50a04a80ef899ff56cc006285ce96b229b1bccb2`，不能将映射SHA当实现指纹。

- **实现Linux CI成功**：[run46798694652](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46798694652)/[job143179211125](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46798694652/job/143179211125)，对应PR head50a04a80：2964 passed/0 skipped/94.05%/226.33秒；Ruff466、strict mypy186、uv90锁、源码/Linux wheel构建、真实七开关与服务关闭共15步骤全部成功。原始摘要`.local/v6-implementation-ci-summary.json`；该完整运行已覆盖下述历史helper最后修正。本次只更新验收资料，最终资料head CI尚待执行。

- **这是移植不是重写，不顺便优化；先映射再代码；不确定先查原项目。** 已授权持续自主完成v1–v21及逐版Issue/PR/验收合并/推送，不在小阶段停下征询。D039仅授权已确认PDF共享跨页图片挂起修复。
- 固定源v6=`95917a30f695cb8df97e1f7f0060aeba033b50ab`；[规格](../versions/v6/spec.md)、[总映射](../versions/v6/source-mapping.md)、[HTTP/DTO](../versions/v6/http-dto-mapping.md)、[审核持久化](../versions/v6/review-persistence-mapping.md)、[文档流程](../versions/v6/document-flow-mapping.md)、[契约](../contracts/v6.md)、[计划](../superpowers/plans/2026-12-01-v6.md)。14路径/9新HTTP/审核表与两索引；包锁、Compose、pipeline/MQ不变。原隔离构建52源/133编译，Node22.23.2/pnpm12.5.1原锁install13.9秒/Nest build0；manifest `.local/v6-source-build-manifest.json` SHAa97a8b35efac4861e60e84a2eb02bdf86e5daa461de5b03ee1289b68b54e28da。
- v6严格保留默认开审、Archived仍可直发、Pending仅禁title/content、审核先保存结果后改文档、items-first/lazy COUNT、先消息后删除等原分支。新审核路径无锁/事务/唯一pending/补偿，旧v1 CRUD恢复保留且不重发消息；D043记录范围澄清。
- v5 [PR10](https://github.com/ZKshun/knowledge-hub-fastapi/pull/10)已合并，Issue9 closed/completed。最终head/v5=`18495eda7ff7075602504dbdd729f9201bf8b675`，[最终CI46619240043](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46619240043)/job142544301389 success：**2401 passed/0skip/93.71%/306.85秒**，15步骤全部成功；main merge=`97f4d5807c079c1028277f40914a3c4738c011ca`，main/v5同树`92bc74e655a92bdeeed1a7a463ffaa7c7e5b2af3`，远端均核对。
- 原Python main已FF，四用户文件恢复为未暂存：status3+/1-、work-log6+、factory5+、lifespan6+；两Python AST等于新main，study两hash不变，无暂存/冲突。新stash`1e001e55ed140464dd426f566148ccbcdad00055`及旧stash/patch均保留；v5 patch SHA`17dc3980753566ebc5186c408eb8a2407eed733cfd5f050af236d1662a78c943`，审计`.local/v5-user-restore-audit.json`。不得提交或清理用户资料/备份。
- 实施所有权：A=reviews模型/协议/PGstore/service/errors及专属原probe/tests；B=reviews路由/schema、documents.schema/transport及HTTP/DTO原probe/tests；C=documents.service/workflow/store/writes、3旧unit与2mutation文件及专属原probe/tests；root=documents.models/errors/repositories/storage_models公开边界、app/core/迁移/共享testhelpers/CI/E2E/CLI与聚合文档。新审核模块`modules/reviews`，共享接口已对齐，禁止并写。
- 专用PG55432/Mongo57017/RustFS59000/Rabbit55672-admin55673/ES59200-59201/Neo4j57687-57688保留；原HTTP3102–3106、embedding58103/chat58104沿前版资源记录。Neo4j固定digest/server2026.08.1，不推断原历史部署。v5正式CLI四PID已停，旧共享服务仍运行；图写入须独占。不碰其他项目或原volumes。
- v5全部已验收证据见[验收](../versions/v5/acceptance.md)；不重复业务验证。测试执行需`NO_PROXY=127.0.0.1,localhost`绕过Windows系统代理，仅测试环境，不改生产网络。
- 先行映射独审C0/I0/M0；计划CLI模块名M1已修并限定关闭。当时19文档/222本地链接/根12源hash与专题源依赖hash通过，Git仅文档且无v6导出，随后才提交0d7de57/push/PR12。历史审计.local/v6-*-mapping-review.md和v6-mapping-doc-audit-002.json保留。
- 两原HTTP实例：3107默认审核键缺失，库knowledge_hub_legacy_v6，Node72736/launcher70568；3108精确false，库knowledge_hub_legacy_v6_no_review，Node74384/launcher5760。PG/Mongo同前版回环端口，MQ/ES/Graph/RustFS禁用，仅证明HTTP/双库；新legacy-v6/python-v6 Rabbit vhost已建。主HTTP数据面B独占；A/C各有独立新库，不重置对方。源码/日志/原始失败均保留.local。
- 原证据阶段记录：B 215默认HTTP+18免审+18URI，空current/数字count及JSON→URI顺序已R；A真实PG/Mongo 81顺序+3并发，重复pending/双处理原竞态保留；C187受控文档观测（非真实SQL）及独立TypeORM/Mongoose元数据4观测；根16配置DI/9列schema。该轮各scope采证和实现仍在推进；后续结果见下，不以限定通过等同整版通过。
- 根共享配置/状态18RED、raw视图2RED（首次缺content_id为测试setup失败，002才正确RED）后与旧config36GREEN；schema迁移3RED后新旧7真实库通过，首GREEN仅char introspection bytes/text投影差异修测试，原fixture/迁移不改；UTF8纯函数公共复用AST/旧别名identity不变，27旧text+视图通过。新errors3RED→4GREEN，review DI/生命周期2RED→新旧8GREEN；正式文档/上传路由接线后6定向通过。[根实施记录](../versions/v6/app-migration-implementation.md)。
- 2026-12-02接续：A审核142旧范围根独立142pass/32.68秒；B完整HTTP发现generic plan在空partial索引跳过CAST，先补原80read+7并发删除写，再单SQL锚点/UPDATE CTE修正，A154/0skip/96.41%，根新12+旧enum联合28pass/6.31秒；B原251HTTP+133DTO共137测试通过/95.71%。审核scope独审C0/I0/M0；不改共享bigint helper、不禁prepared。C文档元数据同类诊断自然generic仍走PK Index Cond，根独立空表/10000全deleted重复确认22P02/22003，无证不扩大生产变更。
- C四生产文件291pass/0skip/89.04%/49.24秒冻结，根专属/恢复247pass/34.61秒；新confirm gate/取消/重启恢复不重投通过。根app/迁移由A独立45pass及18URI观测通过。B旧75请求before/input在原v6重采，9响应变化按原证据适应，旧fixture不改；旧185测试通过/72.67秒。该轮余4publish integration与历史3E2E分别交B/C衔接，后续已通过；不加旧行为生产模式、不跳过。
- 根完整原两配置35step=33HTTP+2显式Search重投，53msg；default19/18、no-review16/35。首次Python完整真实PG/Mongo/Rabbit/ES/Neo4j回放3pass/19.76秒，包含逐行审核/时间对应、三路消息属性、双ES/图、9合成Chat请求。首原001漏路由前缀的采集失败留存；有效002库default3112/knowledge_hub_legacy_v6_pipeline_002、no-review3111/knowledge_hub_legacy_v6_pipeline_no_review。原default Node74968/launcher44440；免审旧24476/75368/51352已核链停止，新launcher74940，原3110部分失败库/进程未动。
- 全unit初次2010pass/1fail/48.40秒，仅旧test_commands枚举期望漏3，按既有新状态映射修正后该文件16项与BIGINT联合28通过。uv离线sync到0.6.0/90锁完成。全mypy186文件发现原采证脚本4静态错误（生产无类型错误）：review_capture的Any返回、pipeline_capture三处Optional索引。各自窄修后真实重采，不改旧原记录hash冒称来自新recipe；旧pipeline6文件在.local/v6-pipeline-pre-typecheck完整保留，003追加新IDs前严格核旧自有已完成行，绝不重置旧库。
- [学习讲义](../versions/v6/implementation-flow-report.md)与[完整链路映射](../versions/v6/pipeline-verification-mapping.md)已写；当时正式CLI harness .local/v6-cli-run.py准备完成但**未运行**，后续CLI001已完成，结果见下。三时刻源码指纹、16项OpenAPI、默认19步、上传草稿删除零消息及附件保留、7运维CLI、关闭和队列ack均在计划中。
- 后续门禁进展：A采集器cast后真实00481+3重采及154回放通过；根采集器00335步/53msg重新采集并Python3pass/12.07秒；B格式AST不变后215原HTTP重采，最终138/95.71%，旧publish4文件107pass+2归档assert通过。历史v3/v4回放2pass、v5+provenance2pass，原40步/39消息bytes和11v5helper不变，B独审C0/I0/M0。新HTTP生产由C独立137pass/8.25秒C0/I0/M0。
- 正式CLI001历史PASS：.local/v6-cli-20261202_013848_412b36，默认19步/25HTTP/18msg/七运维/3Embed+3Chat/37byte保留对象，143文件运行三时刻digest3643976844b6b0ec6cb91349188cdaf0f5c244707d5a706d8fd31df28babe210一致。Windows正常关闭exit3，自有60180/78464/35252/82460与38125/2193/2194已停；A独立13artifact/PID/对象复核C0I0M0。报告见[CLI](../versions/v6/cli-verification.md)。
- 根正式静态Ruff465格式/check、mypy186、uv90 offline lock全通过；源码包0011749文件与Windows wheel176文件/130生产PY/41原许可bytes/RECORD通过，.local/dist-v6-001/audit.json。后续文档变更需最终源包重建，生产wheel指纹f7f29905539659b86cf8b194be2cb7716e9bd3826a7cfea46ba37e04d4780db8。公开独审41license/1051旧fixture未改，讲义M1旧pending措辞已修复关闭。
- **完整001：2951pass/1fail/0skip/93.48%/1018.00秒**，唯一旧lifecycle PATCH Draft→Published已按原合法PUT流程衔接，旧15assert保留，单项1pass/5.22秒及独审C0/I0/M0。
- **完整002：2951pass/1fail/0skip/93.48%/1007.59秒**，唯一default published-edit-stale-index的chunks保留比较失败；日志截断不能恢复exact diff。新私有ES诊断仅_score从0.2876821变4.2096553而GET源/版本/seq完全不变，证实原比较器把查询评分当存储状态的误拒绝；不是宣称已找回full002具体值。原probe .local/v6-retention-score-probe-001.json，私有新索引kh_v6_retention_probe_1796178140937437700保留。
- 比较器先补[映射](../versions/v6/pipeline-verification-mapping.md)，有效RED002为2fail/9pass（RED001另有fixture缺runtime version setup失败）；v6-only浅拷贝仅去hit顶层_score，原raw/所有_source/ID/时间/向量/Search版本/Graph仍严格，生产/旧v5helper/原golden不改。新12GREEN/2.60秒，A独立12/2.75秒+10离线assert C0/I0/M0；真实两模式+新unit15pass/14.46秒。原失败自有ID386340324353511424残留4图节点/1chunk先归档，再精确清理；没动无关ID，.local/v6-full002-owned-residue.json保留。首次清理脚本仅PYTHONPATH导入失败，补运行环境后执行成功。
- **正式CLI002已PASS并独审；Windows完整003为2964 passed/0 failed/0 skipped/93.49%/984.76秒。** CLI002目录`.local/v6-cli-20261202_022804_e3cf5f`，143文件三时刻digest `e8a13c092b791fbf38aa04dd54721cf2b02b1d5277a10d6b51bd24325b47d67d`，25HTTP/19步/18消息/七管理命令与六存储通过；独审C0/I0/M0，Windows正常关闭exit3。完整003日志/JUnit/coverage保留`.local/v6-full-003-*`，Ruff466/check通过。CLI001旧指纹与前两轮完整失败均保留，不用于冒称本轮结果。
- 完整003结束后，历史消息helper两条比较按已补映射复用`stored_index_state`，仅排除hit顶层查询_score，原39消息/40步与所有存储断言保持；真实旧3入口4case/0skip/10.43秒通过。`.local/v6-historical-retention-final-audit.json`精确核CLI143文件仍与002一致；历史helper不在该指纹范围。最新限定独审`.local/v6-historical-retention-final-review.md`已关闭，C0/I0/M0。该4项结果不是修改后再次Windows全套；随后实现head50a04a80的Linux完整2964项已覆盖最新helper。整版001/002和各轮采证失败记录保留。
- 资料构建003已审计：源码包1750文件，SHA256 `3da07cecb5c9024b68e85da60134e2a5522e697e0c0f3f2bc915cba2fbda8be9`；Windows wheel176文件，130生产PY/41原许可bytes与RECORD通过，SHA256仍为`f7f29905539659b86cf8b194be2cb7716e9bd3826a7cfea46ba37e04d4780db8`，见`.local/dist-v6-003/audit.json`。最终资料CI将重新构建最新文档，不把003包当成本次文案更新后的产物。
- **下一步：提交推送最终验收资料，核其精确head CI后合并PR12、确认Issue11关闭/main-v6远端同树；保留原四用户文件及study再同步本地main。** 完成后从更新main创建v7，继续至v21；无待用户决定事项。
- v7仅.local只读草稿准备：source-inventory及identity-storage/http/actor/security四专题，已交叉审查C0/I0/M0，全部v7 R仍未运行；无导出/安装/分支/Issue/正式docs/代码。必须v6验收合并后从新main正式映射，继续至v21。

## 2026-12-01 v5 最终验证（历史现场，集成结果以上节为准）

**当前：v4 merged；v5 accepted，实现与本地/Linux完整门禁通过，最终资料CI及PR集成待完成，先行映射905be97已提交push后才开始原采证/代码。** 活动工作树 `../knowledge-hub-fastapi-port`、分支v5；严格从最新已验收main `da60d315e888c7ba800b0b0fda9c9bcc1d051889` 创建。[Issue9](https://github.com/ZKshun/knowledge-hub-fastapi/issues/9)、[草稿PR10](https://github.com/ZKshun/knowledge-hub-fastapi/pull/10)，关联Closes #9。mapping exact head=`905be97f45cdc2552dd7c2e55e8b645baf717471`，实现c8fdd1d9fa6504e824529da4c58f56f4141ce795已push，Linux实现CI46617035705/job142536727883已success；实际head以Git为准，不把映射SHA当实现指纹。

- **移植不是重写，不顺便优化；先映射再代码；不确定先查原项目。** 用户授权持续自主完成v1–v21、逐版Issue/PR/验收合并推送；不以小阶段结束停下来询问。D039只允许已确认PDF跨页共享图片挂起修复。
- 固定源v5=`bb867d5e75d1c62d0d25243dd2f636492663b0fa`。入口：[规格](../versions/v5/spec.md)、[总映射](../versions/v5/source-mapping.md)、[发布/MQ](../versions/v5/publish-mq-mapping.md)、[抽取](../versions/v5/extraction-mapping.md)、[图谱](../versions/v5/graph-mapping.md)、[契约](../contracts/v5.md)、[计划](../superpowers/plans/2026-12-01-v5.md)。三路发布/KG消费/抽取/Neo4j，无新HTTP/PG-Mongo迁移/Outbox/任务表/独立worker/DLQ/业务重试/自动恢复；v1恢复保留但不重发新消息。
- v4 [PR8](https://github.com/ZKshun/knowledge-hub-fastapi/pull/8)已合并、Issue7 closed completed。最终资料head=`4f4808e7d0b091f5230bc38a4969111a59b201b3`，[最终CI46604702113](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46604702113)/job142494411302 success：**1897 passed/0skip/93.23%/157.00秒**，14步骤全部成功；不是仅实现CI。merge/main=`da60d315e888c7ba800b0b0fda9c9bcc1d051889`，main/v4同树`40b058722065634f0a7154bb137d1cf556d6c90a`，两个远端分支均核对。
- 原Python main已FF并恢复用户四文件为未暂存：status3+/1-、work-log6+、factory5+、lifespan6+；两个Python AST等于新main，study两hash不变，无暂存/冲突。保留新stash`f6b91ca4f461bae94c547ae1604deef9cc2dbcb6`、旧55fd15d3/b68897ea/f9236086及所有patch/完整备份。v4同步前patch SHA`8d4b1b9313d42331289f502608ce166671687b0517f7b3601f63183a52d644ad`；审计`.local/v4-user-restore-audit.json`。不要提交或删除用户资料/备份。
- 当前所有权：A=Graph/Neo4j适配与原图证据/专用tests；B=Extraction/schema/structured_chat及原模型证据/专用tests；C=三路publisher/consumer/topology/orchestrator/document reader及所列旧fake测试；根=models/config/app/lifecycle/锁/compose/CI/E2E/CLI/公共文档。映射独审C0/I0/M0，Graph日期M1已修并独立关闭；18文档/203本地链接/3Python围栏通过。共享文件不并发改。
- 固定v5已隔离原锁构建：46源/121编译，Node22.23.2/pnpm12.5.1，`.local/v5-source-build-manifest.json`记录Git LF与导出hash。新PG库knowledge_hub_legacy_v5、新Rabbit vhost legacy-v5/python-v5已建，原HTTP3106已运行（Node46844/launcher43472）。所有模型均loopback合成。原5场真实Nest hook已归档，三index并发init/close，关闭先于Rabbit；[运行依据](../versions/v5/lifecycle-evidence.md)。首启动器因PYTHONPATH缺失失败留日志，002成功。
- Neo4j专用Compose kh-fastapi-v5-graph-test：原57687/57474、Python57688/57475，四新卷，digest`d8f4c156caa3af76499134947deb11d13042e471d9733060449f2a01eb7a248e`；两server/APOC实测2026.08.1。源latest没有历史部署版本，本轮不作该推断。两图数据面已交根，完整原/Python链路及CLI已运行；完整套件独占Python实例，勿并发图写入。Python锁neo4j6.2.0+pytz2026.6、uv90包，无无关升级。
- 配置新增18RED→与旧配置97GREEN；app缺Graph真实RED后接三index与Extractor，接口暂缺第6参数造成中间4fail/4pass已保留，接口齐后新增取消/关闭故障及旧生命周期合计31passed/6.40秒。三个scope代码冻结，独审五项生产偏差及E2E消息断言缺口已全部修复/独立关闭，C0/I0/M0；完整本地与实现Linux已通过；最终资料head CI尚待执行。
- 保留专用PG55432/Mongo57017/RustFS59000/Rabbit55672-admin55673/ES59200-59201；原v2 HTTP3102/3103、v3 3104、v4 3105及合成embedding58103按前版记录保留。v4正式CLI进程已停止。只操作本项目合成资源，不删共享索引/其他项目卷。
- 原完整14步骤/20消息/5Chat已归档，PythonE2E2passed/15.64秒；其后增强type断言，完整套件覆盖。正式CLI002`.local/v5-cli-20261201_090926_193d87` PASS且独审：19HTTP/23消息/七admin、六存储/3Embedding+5Chat/37bytes对象保留/Graph0；130文件启动-ready-结束-current指纹`96e6345508d61ff53983e089c93a1e2877d9fe8140104e6c44d354725811c8f3`一致。正常shutdown，Windowslauncher exit3，四自有PID/三端口已停止。001仅采证GBK/UTF8等待失败，未改生产，证据/数据库保留，清理仅自有ID。
- 发布scope701/0skip/94.84%及日志修正201，抽取143/96.77%，Graph原80+限定13复核，配置97/生命周期31均有真实日志，详见[验收](../versions/v5/acceptance.md)。41许可hash/原bytes、锁90包/版本0.5.0、CI七开关、两recipe原CRLF保护已独审通过；Ruff400/mypy163/离线锁通过。完整001为2400passed/1failed/0skip/93.14%/743.83秒，唯一EOF因Windows系统代理转502；已同授权环境证实NO_PROXY回环直连后原样通过，固定Node也返回原Connection error。生产/golden不改，README/CI仅测试环境设置NO_PROXY。完整002七真实switch直连2401passed/0skip/93.08%/693.72秒；实现Linux2401passed/0skip/93.71%/272.90秒，Ruff400/mypy163/uv90/源码及Linux wheel/全部服务成功。源码1560文件/Windows wheel167文件，121生产PY/41许可bytes+RECORD通过；155暂存/88原证据recipe许可字节通过。
- 原main v5同步前四文件完整备份/patch已保存（尚未stash/FF），patch SHA`17dc3980753566ebc5186c408eb8a2407eed733cfd5f050af236d1662a78c943`，`.local/v5-user-before-sync-audit.json`；原20+/1-与study两hash未变。保留全部旧stash/备份，最终sync前再次确认没有新用户变动。
- **下一步：最终验收资料检查/提交push，确认最终exact-head Linux CI，再合并PR10与核验Issue9关闭/main-v5同树；保留用户改动同步main后创建v6。** v5验收合并后自动进入v6，直到v21；不要阶段性停下询问是否继续。

## 2026-12-01 v4 最终验证（当前，优先于下方历史）

**当前：v3 merged；v4 accepted，实现与Linux CI通过，待最终资料检查和PR合并。** 活动工作树 `../knowledge-hub-fastapi-port`，分支 v4，严格从已验收 main `27015aee8abe612167c65cebffcf260f486ad078` 创建。[Issue7](https://github.com/ZKshun/knowledge-hub-fastapi/issues/7)、[PR8](https://github.com/ZKshun/knowledge-hub-fastapi/pull/8)，关联`Closes #7`。先行映射`d355729e9af9d41a923b8bb6f02193ad0e3989d6`已提交推送，之后才采证/实现；实现9b143d22000c30878d2e4dcaf30d94baf8ce3b16已push；本次仅补最终验收资料，实际HEAD以Git为准。

- **这是移植不是重写，不顺便优化；先映射再代码；不确定先查原项目。** 用户授权持续自主完成v1–v21，逐版Issue/PR/验收合并推送；D039只允许PDF跨页共享图片挂起修复。
- 固定源v4=`3199525bd11e7ea78de1c20217bb0b2ebab44420`；[规格](../versions/v4/spec.md)、[映射](../versions/v4/source-mapping.md)、[契约](../contracts/v4.md)、[计划](../superpowers/plans/2026-12-01-v4.md)、[验收](../versions/v4/acceptance.md)、[学习讲义](../versions/v4/implementation-flow-report.md)。仅PUT发布/DELETE触发双管线，Search独立client写删kh_document，RAG按ID删除；无新查询API/Outbox/DLQ/自动重建，原乱序复活保留。既有v1恢复保留但扫描不发新消息。
- **Linux实现CI已success**：[46603339675](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46603339675)/job142489777798，精确head9b143d2，1897 passed/0skip/93.24%/272.47秒；Ruff350/mypy150/uv88、源码及Linux平台wheel、真实五存储/测试/清理全部通过。最终资料head CI仍待运行，尚未合并。
- **最终本地完整002：1897 passed、0 skipped、0 failed、92.56%、560.56秒**，全部六个真实集成开关开启，独立coverage文件；日志/JUnit `.local/v4-full-002.*`。Ruff350格式/check、strict mypy150、uv离线88包通过；最后两测试修改另做格式/lint通过。
- 发布独审135项、MQ独审173项、生命周期/E2E独审13项及3资源故障探针通过；Search三重要差异经原探针/正式3RED/最小修正/96GREEN，独立三trace与4正式项复核关闭；全部未关闭C/I/M为0。首轮完整001为1891pass/2fail/0skip，旧日志JSON测试范围和100ms诊断时序已修，原生产/golden及严格断言保留；两项修正独审通过，失败记录不删除。
- [正式CLI002](../versions/v4/cli-verification.md) `.local/v4-cli-20261201_074407_8a6230`及独审PASS：真实TCP、19业务HTTP、16消息、3合成模型、7运维命令、双索引与对象留存/正常关闭；121文件三时刻digest `05ac3a2e4f774b2492bf68e4e851945bbda49b7cc82b0e915ba1b0974196d026`与当前生产一致。Windows launcher退出码3，日志正常shutdown，自己的端口/进程已结束。001修复前运行另保留为历史。
- 源码包/Windows wheel构建与RECORD、113生产Python文件完整性/bytes、34原许可/NOTICE通过。170暂存文件/105新原证据与采集器blob逐字节一致；旧v1–v3 fixture不改，无.local/真实env/volumes/study/密钥模式混入。最后文档资料更新后重建包，Linux平台由最终CI验证。
- v3 PR6已合并、Issue5已关闭；main=`27015aee8abe612167c65cebffcf260f486ad078`、v3=`43e401f5e9f06080d87b79d3878e703f91cb0c81`，tree相同03e9b289…。原main用户4文件仍20增/1删、两Python AST等于main、study两hash不变。新v4同步前patch SHA`8d4b1b9313d42331289f502608ce166671687b0517f7b3601f63183a52d644ad`及4文件完整备份在port/.local，尚未stash/FF；旧stash55fd15d3、b68897ea、f9236086与所有备份继续保留，禁止提交用户资料。
- 原v4固定原锁导出/构建46源/112产物保留`.local/v4-source-build-manifest.json`；原HTTP3105 Node37128/launcher67076，独立knowledge_hub_legacy_v4库/legacy-v4 vhost；共享合成embedding58103。专用测试PG55432/Mongo57017/RustFS59000/Rabbit55672-admin55673/ES59200-59201保留；原v2 HTTP3102/3103、v3 3104仍运行，不操作其他项目容器/卷，不删共享索引，只清理自有ID。
- **下一步：最终资料提交push后确认其exact-head Linux CI；随后合并PR8并更新Issue7，核对Issue关闭/main-v4树与远端，保留用户改动同步main，再从新已验收main创建v5并自主继续。** v5仅有只读`.local/v5-source-preflight.md`（固定bb867d5e…），无分支/Issue/实现；不能从未合并v4开下一版。

## 2026-12-01 v3接续（当前，优先于下方所有历史）

**最新：v3 accepted，PR集成待完成。** 实现`3361aef81a8a10af1abe853b953d271dbc39a054`已push；[Linux CI46592348534](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46592348534)/job142453013887 success：1516 passed、0 skipped、92.91%、223.99秒，Ruff310/mypy140/uv88、源码及Linux平台包、真实五存储全部通过。本次仅补最终验收资料；待该文档head CI通过后合并PR6，核对Issue5关闭与远端main/v3并保留用户改动同步，再从更新main创建v4。原main用户4文件/study已另存v3同步前patch/audit于port/.local，尚未stash或同步。下面保留实施过程记录，以本段和Git为准。

- **移植不是重写；不顺便优化；先映射再代码；不确定先查原项目。** 用户授权持续自主完成v1–v21，逐版Issue/关联PR/验收后合并推送，不需逐任务确认。
- v2已通过[PR4](https://github.com/ZKshun/knowledge-hub-fastapi/pull/4)合并，Issue3关闭。main/原本地main=`4470019085ff7a713eb7d89c6b75994b6db0c7a2`，远端v2=`270a873cdd3ec675e9498e570684b3150698e3e2`，tree相同`43e2c57f`。[最终CI46573837512](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46573837512)success：1006 passed/0skip/92.82%/117.74秒，静态/锁/源码及平台包构建通过。
- 原main四文件用户改动已恢复为未暂存，仍20增/1删；factory/lifespan AST与已验收main相同，所有用户注释及study两文件hash保持。保留stash `b68897ea11a0f6fcf75c3191553393a952050f46`、更早`f92360867c196198428d45e499b33a0a7ca8699c`及port/.local两个同步前patch；不要清除。恢复冲突仅保留双方日志与注释，不撤回新上传代码。
- 活动worktree仍`../knowledge-hub-fastapi-port`，当前**v3 verifying**从上述已验收main新建。[Issue5](https://github.com/ZKshun/knowledge-hub-fastapi/issues/5)、[草稿PR6](https://github.com/ZKshun/knowledge-hub-fastapi/pull/6)。固定源v3=`96707be645ed649dbf306b2c8585016dbb4f7ebc`。映射先行提交/push=`cf7b5bf`，本次提交包含生产实现/证据与本地验收资料，实际head以Git和PR核对；[规格](../versions/v3/spec.md)、[总映射](../versions/v3/source-mapping.md)、[契约](../contracts/v3.md)、[计划](../superpowers/plans/2026-12-01-v3.md)。
- 已核源码：新增PUT publish、同进程Rabbit消费、UTF16分块、Embedding、ES kh_chunk；没有Outbox/独立Worker/DLQ/任务表。D040已按用户D038纠正旧规划，保留已验收v1恢复，不把它套入源v3发布顺序。
- 原v2 HTTP3102/3103和专用PG55432/Mongo57017/RustFS59000保留；两个已完成的诊断容器kh-pdf-ci-probe/kh-xlsx-ci-probe已停止，证据/镜像保留。不得操作其他项目容器。新增Compose `kh-fastapi-v3-pipeline-test`：RabbitMQ55672/admin55673，原ES59200/PythonES59201，均独立新卷；原v3 HTTP3104 NodePID69392（launcher65168），专用DB knowledge_hub_legacy_v3/vhost legacy-v3，合成embedding58103/PID31108，ES4维。明确只用合成凭据/数据，不调用收费模型。
- 原v3固定导出/原锁安装/编译已完成（Node22.23.2/pnpm12.5.1；副本三个无关安装脚本显式false）。`.local/v3-source-build-manifest.json`绑定44源/109编译文件；archive有CRLF转换，采证同时保留Git blob LF与实际导出hash。原32发布HTTP/33reader/101分块/26Embedding/27编排及ES真实/受控证据已保存或正在归档，不以局部通过等同整版验收。
- 分块102项/98.48%通过，独立400混合UTF16无差异；编排27原trace、应用生命周期11项定向通过。MQ已实现并由根独立复跑真实broker等76项通过；Embedding审查I4/M2及env/timeout已修复，原26字节不变、新27原HTTP补证，独立147项/0skip及原10缺陷探针通过，实施者scope覆盖88.32%。TypeORM并发save回写旧快照已按原补证保留；原32发布HTTP/33reader、2并发交错、10rawID、17BSON已有回放。
- 新审查已关闭：ES原body idle timeout/错误类别和连接上限256由第三代理独立复跑29 passed/0skip/10.35秒；BSON Code对象判别及扩展日期局部codec修复由根独立91 passed/0skip/15秒，原CRUD codec未变。新增原证据均先于修复归档，未关闭C/I/M均0。这些是Python移植偏差修正，不是新增原版缺陷修复。
- 旧v1/v2全回归1006 passed/0skip/219.97秒；新完整原版12步骤/5消息已归档，Python真实PG/Mongo/Rabbit/受控Embedding/ES逐步重放1passed/4.73秒。正式CLI新隔离资源完成12步/5消息/20业务HTTP、上传37bytes对象及删除后留存、7运维CLI/资源关闭；116生产/配置文件指纹启动至结束一致，见v3/cli-verification。完整套件001因单元/E2E测试同名收集失败，只重命名E2E为test_v3_pipeline_e2e.py；002完整1516 passed/0skip/92.16%/505.60秒已通过，尚无v3实现云端CI。
- 合成Embedding58103已换为新PID45832，支持仅测试使用的固定400 marker；原服务和其他容器保留。34项第三方许可/元数据/NOTICE已归档并校验hash，final-002源包1299文件/Windows wheel147文件、两包34份许可逐字节一致，RECORD/生产源码/重命名E2E均核验；后加验证表属于文档变化。全仓Ruff310格式/check、strict mypy140通过。公开文档/包独立审计完成，5份旧映射状态/签名/锁规则已修正；119本地链接与README无网络配置装配通过。
- 下一步：提交push v3并核验CI后merge PR6，本地全套及公开资料门禁已通过。再保留用户改动同步main、从更新main开v4；不要提前开v4或中断询问是否继续。v4仅只读盘点在.local/v4-source-inventory.md（固定3199525），尚未开分支/写代码。所有权以`.superpowers/sdd/2026-12-01-v3/progress.md`最新段为准。

## 2026-12-01 接续状态（优先于下方历史记录）

**最新：v2 accepted，PR集成待完成。** 完整代码`c5f523b001a2d93ac01a09b4fe76c6919be64174`的[Linux CI46572496999](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46572496999)已success：1006 passed、0 skipped、92.82%、123.21秒，Ruff227/mypy100/锁74/源码包与平台包均通过。本次只补最终验收资料；文档提交CI后合并PR4，核对Issue3关闭与main/v2远端，保留原4文件用户改动和study再同步本地main。从合并main开v3；只读v3盘点不等于已建分支或开始实现。下面保留本轮过程记录，阶段以此段为准。

- 第一性原则：**这是移植不是重写，不许顺便优化；先映射再写代码；不确定先查原项目。** 上下文压缩必须保留。
- 用户授权连续完成 v1–v21，逐版 Issue + 关联 PR + 验收后合并/同步远程，无需逐任务确认。
- 本地/远程 main 均为 `c5ba6c2e6d48bab68596debd65ece58ab53e17f3`；[v1维护PR #2](https://github.com/ZKshun/knowledge-hub-fastapi/pull/2)已合并并关闭Issue #1；[CI 46556619792](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46556619792) success。合并树与验收分支相同，v1及两个维护分支远程保留。
- 原工作区的 `docs/study/`、factory/lifespan 注释和两份清理记录已原样恢复为未暂存；仅工作日志追加段的合并冲突按保留双方内容解决，仍是原4文件20增/1删。备份stash `f92360867c196198428d45e499b33a0a7ca8699c` 和 port/.local/user-edits-before-v1-sync-20261201.patch 保留；不要自动清除。
- 活动隔离工作树：`../knowledge-hub-fastapi-port`；当前 `v2` 从更新main `c5ba6c2` 创建。原生worktree工具因导航根部非Git仓库不可用，使用明确Python仓库的git worktree建立。
- v2固定原版SHA=`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`；[Issue #3](https://github.com/ZKshun/knowledge-hub-fastapi/issues/3)、[草稿PR #4](https://github.com/ZKshun/knowledge-hub-fastapi/pull/4)。映射先于代码已提交`f343403`，Git换行派生hash修正`d0341d9`已推送。已写[规格](../versions/v2/spec.md)、[上传映射](../versions/v2/source-mapping.md)、[解析映射](../versions/v2/parser-mapping.md)、[契约](../contracts/v2.md)、[计划](../superpowers/plans/2026-12-01-v2.md)。当前implementing，不得合并或开v3。
- 独立测试 Compose 项目 `kh-fastapi-port-test` 已启动 PostgreSQL/MongoDB，使用新卷和回环测试端口 55432/57017；本轮完整 **441 passed、0 skipped、覆盖94.31%**（202.57秒）。Ruff格式137文件/check、mypy58文件、uv离线锁46包均通过。日志 `.local/v1-baseline-20261201.log`。
- 用户已确认 MIT；LICENSE 已合入main。独立维护审查 Critical/Important/Minor 均0：函数/类/常量 AST、142处全局引用与故障注入绑定保持，132个文档本地链接有效。
- v2已有52份真实HTTP/双库证据（201×20/400×28/500×2/413×2）归档至 tests/fixtures/contracts/v2/http，20成功链路/32失败零净增及所有请求/响应hash已验证；RustFS关闭，不代表S3已验证。解析器合成基线正在采集。
- 本机原版v2 PID55140、端口3102，专属库 knowledge_hub_legacy_v2；源码/锁/构建/环境/原始证据在.local/。001采集因大小写文件名覆盖无效，必须用002；原始证据保留。
- Task1证据工具已提交`d5d2268`，Task2文本/PPTX主路径随当前变更提交；联合真实双库回归**483 passed、0 skipped、覆盖93.89%**，159.04秒，日志`.local/v2-task12-full1.log`。后续审查4项Important全部经RED→GREEN及限定复审关闭：证据19项、文本/PPTX58项、第二轮PPTX10项分别通过，Ruff/mypy通过。修复后完整集成仍待后续统一运行，不标v2验收。
- 原版parser归档37输入/92观测/12PNG；4个PDF共享跨页图像超时已确认为依赖缺陷，用户明确允许仅修复此缺陷，见D039。保留超时golden并另测修复，不扩展授权到其他行为。
- 原版S3直连22+HTTP7证据已完成，21成功对象直接GET一致；HTTP4成功/1数据库失败保留对象/2解析失败无对象。新服务3103/PID29220、库knowledge_hub_legacy_v2_storage、RustFS59000（kh-fastapi-v2-storage-test）保持运行，3102不变。原版返回URL匿名403，不增设public policy。
- Task3依赖锁与RustFS实现已提交/推送`f0ac3ee`、`2691365`；[CI 46565247635](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46565247635) success。48单元+5真实S3通过，模块95.60%，原2项审查问题已复审关闭。
- Task4六格式解析、共享ZIP与Office fallback已实现并提交`8e1c90b`，DOCX76/PDF43/Office85等限定测试通过；独立审查的ZIP错误/XLSX empty inlineStr/unused坏deflate、Office重复辅助entry首值语义已修复并限定复审关闭。PDF Tc/Cf间距一项已修复，限定复审进行中。所有变更均按原证据保持行为；D039仍是唯一新授权缺陷修复。
- Task5上传HTTP/生命周期已接入（随本次提交）：原52真实双库用例、30新增multipart原HTTP样本×三种分块、24原charset观测已通过；37种格式样本HTTP/双库+10真实S3/E2E联合含边界集共161通过。5应用资源/取消/OpenAPI测试通过。v1-only测试明确关闭新S3以保持其隔离范围，118受影响测试通过。
- 本地完整v1/v2真实三存储回归998 passed、0 skipped、92.89%，338.57秒（`.local/v2-full-002.log`）；后增D039 HTTP1项与真实原文件上传失败3项定向通过。Ruff218格式/check、strict mypy98、uv离线74包通过。HTTP四项/PDF一项审查已独立关闭；正式CLI六格式与CRUD/33HTTP/8对象通过，README已同步。19派生文件仅归因注释（AST不变）；15第三方原许可+sdist/wheel打包核验通过。当前verifying，等待最终提交、Linux CI与PR合并。
- Task4/5已提交`8e1c90b`、`b090839`并推送，工作树在后续CI修复前干净。最新[Linux CI46569073423](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46569073423) **1000 passed / 2 failed，覆盖92.93%**；失败为pdf-pixels alpha PNG压缩字节跨平台不同（903→904字节IDAT）及XLSX合成generator重建ZIP字节不同。原golden不改、断言不放宽；PDF代理和XLSX代理分别定位，尚未验收/合并。
- 两项Linux差异已修正且独立复审通过：XLSX显式ZIP平台元数据，原12输入/输出不变；PDF原Node Linux/Win21PNG一致，Python现以原固定Chromium zlib私有库匹配。Win相关66测试、Linux正式wheel47测试通过；不替换系统zlib、不加生产Node。新增18许可/24vendor原文件hash核验、Windows平台wheel/sdist及混入异平台binary排除通过；Ruff227/mypy100/uv74通过。Linux从同一sdist构建平台wheel、18许可核验、独立导入/三导出符号与libc-only链接通过；修改临时C文件后uv自动重建已实测。
- 下一步：最终验收文档提交/push及其CI，随后合并PR4并同步main，从更新main开v3，无需用户逐步确认。

> 2026-10-30 补充：用户确认的 V1 功能模块整理已完成并以 `3f1a626` 合入本地 main；代码提交 `e7df960`，维护分支 `v1-modularization` 保留。隔离双库完整测试 441 passed、0 skipped、覆盖 94.31%；独立审查的两处文档偏差已修正，合并后关键回归 223 passed。当前规则不再设单文件行数硬门禁；详细方案和证据见[设计](../superpowers/specs/2026-10-30-v1-modularization-design.md)及[计划](../superpowers/plans/2026-10-30-v1-modularization.md)。本次尚未推送 GitHub，v2 尚未开始。

最后更新：2026-10-30。此文件是新会话入口中的当前状态摘要；先与实际 Git 核对。

## 当前定位

- 项目：`knowledge-hub/knowledge-hub-fastapi`，独立 Git 仓库。
- 最新交付：**v1 merged**；下一版本：**v2 planned，分支尚未创建**。
- 当前分支：`main`；v1 从原 main `5e43438819bb660612799983c6af52bdef99941e` 派生，验收提交 `75f62ed639f784cac5c2e039ac9afcb622327aa5`，首次合并提交 `d1d4a2703d6be62a4ce11efad9627fe874e897a6`。后续维护分支从 main `8b76e0d` 派生并已合并；始终先以 Git 核对实际状态。
- 公开仓库：[ZKshun/knowledge-hub-fastapi](https://github.com/ZKshun/knowledge-hub-fastapi)，`origin` 已配置，默认分支为 `main`；`main`、`v1` 已首次推送并设置 upstream。未发布 Release 或打标签。
- 首次云端 CI：[运行 40994987091](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/40994987091)，针对 `main` 的 `fe1da8f`，**success**：Ubuntu/Python3.12真实双库完整451项通过、0跳过、覆盖94.71%，静态门禁全部通过。随后托管记录仅修改文档；最新运行状态以GitHub为准。
- 来源后端 v1：`f9dfce20ffe798dc35ede0a74219f06bf3d6980f`。
- 参考后端本地 main：`b4dc6b2`，与本地 origin/main 一致，已取代旧的 v6 结论。

## 已完成

- [x] 用户确认接口/多数据库严格兼容、架构、代码规范、版本映射和跨会话文档方式。
- [x] 按用户修正规则记录 main→vN→验收→main，创建 Python main 和 v1。
- [x] 建立 README 业务闭环、精简 AGENTS、架构/兼容/质量/SOP/决策与路线文档。
- [x] 提取 v1 源码契约，写出 v1 规格和可执行实施计划。
- [x] Task 1：原版固定源码隔离构建/运行、75 份 HTTP/双库证据、严格比较器、并列时间断言及独立审查修复。
- [x] Python 3.12 独立环境、pyproject/uv.lock 和基础工具配置；31 项现有测试通过，Ruff/mypy 通过。
- [x] 新增 D015：每版必须向用户逐项汇报需求、实现方式、验证及未完成事项，并保存同一对照表。
- [x] Task 2：领域与存储协议、JS 文本规则、显式配置、Clock/雪花 ID、300 行门禁；实现/验证/独立审查通过。
- [x] Task 3：兼容迁移、双库读取/BSON映射、独立连接池文档锁和持久操作日志；完整133项测试无跳过，独立审查无待修复项。
- [x] Task4：创建与查询用例、可恢复创建、事务行锁屏障及空正文防迟到标记；审查1项BIGINT问题已修复，完整172项无跳过。
- [x] Task5：修改/软删除用例、完整恢复、内部CAS屏障、并发保护及独立恢复CLI；NUL快照问题经RED→GREEN修复，完整242项无跳过。
- [x] Task6：五个FastAPI文档接口、原请求/错误/传输、双库生命周期、日志与入口；原75项双库差分、65项传输及SQL文本编码补证通过。独立审查3项Important经同轮修复，最终444项无跳过、覆盖94.85%，见[需求与实现报告](../versions/v1/task-6-report.md)。
- [x] Task7：版本化原版SQL测试夹具、只读固定Action质量工作流、锁定依赖干净安装、全新隔离双库和正式CLI真实TCP实测；全分支审查发现的表单根级键与数字错误顺序已由真实旧服务证据RED→GREEN修复，最终451项0跳过、覆盖94.71%，静态门禁及文档审计通过；见[验收记录](../versions/v1/acceptance.md)和[学习讲义](../versions/v1/implementation-flow-report.md)。云端CI因无remote未运行。
- [x] v1验收后以`--no-ff`本地合并main，合并树与v1验收树相同；合并后原版契约/E2E关键回归197项通过、0跳过。v1分支保留。
- [x] 2026-10-30：按用户授权创建公开GitHub仓库、推送main/v1，并核验首次云端完整质量工作流成功。

## 尚未完成

- [ ] v2–v21全部未开始；v2尚无分支、规格、契约或实现。

## 下一项可直接执行的任务

V1 整理已本地合并；下次按用户要求开始 v2 前，先核对本地 main 与 origin/main。当前整理尚未推送，不能用远端覆盖本地新增提交。

下次按用户要求开始v2时：先核对main实际HEAD/工作区、`origin/main`及[验收记录](../versions/v1/acceptance.md)，读取[开发SOP](agent-sop.md)、[版本路线](roadmap.md)及旧NestJS v2来源；从**更新后的main**新建`v2`，先做v2源功能/协议/多数据库变化盘点，编写`docs/versions/v2/spec.md`、`docs/contracts/v2.md`和分步计划，再按契约→实现→验证→验收循环推进。v2范围为上传、PDF/DOCX/PPTX/XLSX/TXT解析与RustFS；具体接口以固定v2源码与运行证据为准，不沿用聊天猜测。v1不需重做；本次首次推送已获用户授权，后续推送与发布依当时授权执行。

## 验证与运行资源

2026-10-30首次GitHub托管：公开仓库创建成功，`main`（`fe1da8f`）与`v1`（`75f62ed`）首次推送的远端SHA和本地一致。GitHub Actions首次完整运行成功，451 passed in 52.53s、94.71%，静态门禁172文件格式检查、mypy94文件通过；测试容器在云端任务结束时停止。本机未重启双库。此前各Task记录中的“无remote/云端未运行”描述2026-10-29的验收现场。

Task 1：31 passed、0 skipped、0 failed；包括真实 MongoDB 索引准备和全部证据哈希/归一化验证。Ruff、mypy strict（13 个源文件）通过，最长手写生产/脚本文件 105 行。完整 v1 的生产覆盖率、CRUD、故障恢复及新旧服务差分尚未验证，不能据此验收 v1。

Task 2 本轮：完整测试113 passed、1 skipped（旧库探针未启用）；当前 src 覆盖率96.68%。Ruff/check、mypy strict（src/scripts 27文件）与文件门禁通过，最长105/300行。该覆盖率不包含尚未实现的 CRUD、恢复与 HTTP，不能验收 v1。

Task 3 当前：KH_RUN_STORAGE_DB_TESTS=1、KH_RUN_LEGACY_DB_TESTS=1，完整133 passed、0 skipped；当前生产覆盖95.10%。Ruff format/check、mypy strict（src/scripts/migrations 46文件）与行数门禁（44生产/脚本文件，最长105行）通过；uv lock --check --offline通过。尚未实现的写入恢复与HTTP/E2E不计作通过。

Task4最终：两个DB开关均1，完整172 passed、0 skipped，生产覆盖95.12%；Ruff format/check、mypy strict56文件、行数54文件最长133行通过。新增17项双库故障/恢复、10项用例单元、12项BIGINT原生解析/锁回归。独立审查1项Important经RED→GREEN修复、完整回归通过，无Critical/Minor，未二次审查。OS kill/整个PG容器关闭未执行，模拟中断及业务连接拒绝边界见Task4报告。

Task5最终：两个DB开关均1，task5-final-015完整242 passed、0 skipped、0 failed，生产覆盖95.01%；Ruff format123文件/check、mypy strict67文件、行数64文件最长133/300、uv lock45依赖通过。新增16项用例单元+54项真实库/子进程/恢复/并发测试；独立审查确认同一自查NUL快照Important，4项RED→编码修复→40项受影响GREEN，再完整242回归。无其他Critical/Important/Minor，未二次审查。具体测试边界及需求对照见[Task5报告](../versions/v1/task-5-report.md)。

Task6最终：两个DB开关均1，task6-final-026完整444 passed、0 skipped、0 failed，生产语句+分支覆盖94.85%，约197秒。Ruff check/format最终170文件通过；mypy strict94文件、行数91生产/脚本文件最长137/300、uv锁46依赖通过。独立审查0Critical/3Important/0Minor；Uvicorn异常泄漏、解码/压缩和JSON词法经一次修复轮RED→GREEN，未二次审查。补SQL文本编码与显式dotenv回归，细节见Task6报告。

Task7及合并最终：新锁定环境46依赖；新双库完整451 passed、0 skipped、94.71%，约181秒；Ruff format171文件/check、mypy strict94文件、生产/脚本91文件最长137/300、uv锁检查通过。正式CLI真实TCP五接口及SQL/Mongo状态通过；合并树与v1树相同，合并后契约/E2E197项通过。Task7审查0Critical/1Important/1Minor，后两项均按精确兼容要求经原版真实HTTP RED→GREEN修复，未二次独立审查。详细边界见[验收记录](../versions/v1/acceptance.md)。

Task1旧服务保持停止；Task7补采的原版HTTP进程在finally停止，正式FastAPI进程关闭；3101/38121无监听。最终只读审计临时SQL schema/Mongo集合均0残留；`kh-fastapi-v1-test`与本轮`kh-fastapi-v1-acceptance`各两个容器stop后均Exited(0)，卷保留。未使用旧数据卷，参考前后端Git均干净。`.local/legacy-v1`保留源副本，`.local`内保留原始采集和实际输出，均被忽略。当前无需要用户解除的阻塞。

当前主机系统pytest临时目录有账户权限差异；需要tmp_path时使用新命名的项目内`--basetemp=.local/pytest-runs/<本次标识>`，父目录先建立。真实库测试按[Task3复现](../versions/v1/task-3-report.md)启动两个专用容器并设两个环境开关。原HTTP仅在确需新旧对比时启动，不重复采集覆盖历史快照。

## 必须读取

1. [开发 SOP](agent-sop.md)
2. [版本路线](roadmap.md)与[v1验收记录](../versions/v1/acceptance.md)
3. 准备v2时先核对旧NestJS v2源，创建并读取v2规格、契约和计划；沿用的v1边界见[v1契约](../contracts/v1.md)
4. 按工作需要读取 [架构](architecture.md)、[代码规范](code-standards.md)、[兼容策略](compatibility.md)

接续时同步更新本文件、计划勾选和工作日志。v1已合并main；v2须从更新后的main创建，不能从v1派生。
