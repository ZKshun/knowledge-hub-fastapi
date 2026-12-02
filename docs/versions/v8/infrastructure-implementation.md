# v8 Redis、邮件与验证小服务实施记录

2026-12-02；C范围独审两项Important已限定修正并复核关闭，当前C0/I0/M0；v8整体尚未最终验收，不表示PR16已合并。固定原Nest `7c36ac86e3860f240c0dc9740177c6d505aaff52`，先行映射提交`2a982086`。这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原版。

入口：[基础设施映射](infrastructure-mapping.md)、[认证流程](auth-flow-mapping.md)、[共享接口](interface-mapping.md)、[HTTP](http-mapping.md)、[规格](spec.md)。root拥有AuthService编排、配置、装配、迁移与整体交付；A拥有User/Role业务；本记录不代替其验收。

## 1. 实现及职责

| 入口 | 保留行为 |
| --- | --- |
| `integrations/redis/client.py:RedisClient` | 原eager连接/离线排队、RESP2、startup命令顺序、并发流水、断开后重发、50ms递增至2s的重连、maxRetriesPerRequest3、原ReplyError与QUIT边界；不在app启动await-ready |
| `integrations/redis/models.py` | raw有效配置与get/set/delete/ttl/close端口；ioredis的string port/db parseInt10及SDK缺省与应用配置分层 |
| `integrations/mail/client.py:SmtpMailer` | 原非池发送，构造不连接或verify；AUTH选择、MAIL/RCPT/DATA错误及属性；发送后直接close，不额外QUIT/RSET；连接120s/greeting30s/socket600s |
| `integrations/mail/models.py` | raw配置、MailMessage(to/subject/text/html)及send端口 |
| `identity/email_activation.py` | 32bytes entropy→64位token；两键/EX86400逐命令、替换与消费、故障残留及非原子竞态 |
| `identity/password_reset.py` | 原email.toLowerCase key、EX600、TTL、stored非null且严格等于code；verify/delete分开，不新增消费事务 |
| `identity/email.py` | 原中文subject、text/HTML缩进/末尾、JS插值、激活URL拼接；不新增escape或URL规范化 |
| `identity/verification_ports.py` | ActivationTokens/ResetCodes/IdentityEmail；不接管PG或AuthService的catch/cleanup |

RedisClient在运行中的loop构造并立即调度连接；pending caller等待后台连接，不靠可选空实现。错误密码立即返回原AUTH ReplyError；SELECT拒绝只记录错误后继续，无密码服务器的指定AUTH错误按原warn继续。无await-ready启动与正常释放由root实际装配证明。

## 2. 固定原证据

原构建85source/232compiled，Node22.23.2/pnpm12.5.1，source-build SHA256 `6ab52365968b6d954b318773da02023281b22990bdb6606a80d09902154ced3b`。每份capture绑定全构建、实际SDK和recipe哈希；archive-manifest另绑定归档全部文件，原source-build与原MIME/log用`.gitattributes`保字节。

| 原归档 | 观测数 | 证据边界 |
| --- | ---: | --- |
| [auth-flow/controlled](../../../tests/fixtures/contracts/v8/auth-flow/controlled/manifest.json) | 196 | 固定原Activation/Reset/Email/Auth类，受控Redis/user/mailer及entropy/random；148为C小服务，48为root AuthService。不是实库提交或SMTP证据 |
| [infra/real](../../../tests/fixtures/contracts/v8/infra/real/manifest.json) | 33 | 原RedisService/ioredis到专属Redis7.4.11 DB5/6；原Email/Mailer/Nodemailer到回环SMTP，含真实command trace与原始MIME |
| [infra/retry](../../../tests/fixtures/contracts/v8/infra/retry/manifest.json) | 4 | 原SDK到受控RESP endpoint：健康、持续断连、首GET断后重发、ERR不重试；不是服务器故障注入 |
| [infra/smtp](../../../tests/fixtures/contracts/v8/infra/smtp/archive-manifest.json) | 18 | 6模式×2send+close：accept、MAIL/RCPT/DATA拒绝、DATA后断连、坏AUTH；每模式私有回环sink及原始events/DATA |
| [infra/review-fixes](../../../tests/fixtures/contracts/v8/infra/review-fixes/capture/manifest.json) | 3 | 原validator接受的两个Unicode/IDN邮箱实际SMTP发送，以及原INFO NOPERM降级；独立端点/rawMIME/SDK绑定 |
| [infra/supplement](../../../tests/fixtures/contracts/v8/infra/supplement/manifest.json) | 41 | 5个transport、2个受控业务竞态、34个lazyConnect SDK options观测；后者不打开socket |

合计295原观测（前292原字节保持），不能把每条都称真实Redis/PG/SMTP。原Redis仅新实例56379；C的DB5/6先验证空库并写owner，不FLUSH。Python真实测试用DB9唯一key/用户ID，finally只删自己keys；root默认8、HTTP其他DB均不改。

`infra_retry_capture`第一次调用误用相对createRequire路径，仅setup失败，绝对路径第二次成功，配方未改。supplement001的最后写入晚于009部分日志，故仅诊断保留；**正式金样仅002**，经过static011全format615/check/mypy249/Node0，配方始末SHA256均为`2bd34e315d1f8d2df1457f407f723931fc08913d53b56217d694381e7b01d9d1`后完整重采。没有只换manifest冒称重采。

## 3. RED、实现与限定验证

1. 原归档后新增C测试，缺业务/技术模块的RED留存；三个业务服务148原观测回放GREEN。
2. 实际SMTP首轮11pass/1fail，揭示reset/plain由源自动选Base64；按固定mime-node的UTF16 latin/nonlatin计数规则收口，12原SMTP回放通过，未改原输出。比较稳定header、CTE与decoded text/html全部bytes（包括末尾），Date/Message-ID/boundary为动态；没有宣称完整MIME字节相同。
3. supplement正式002之后，原4+新5 transport及34options联合出现38fail/5pass，明确idle、SELECT、AUTH及缺少SDK规范化。窄修reader持续接收、startup流水及错误分类、parseInt；随后43项GREEN。两个受控竞态原trace与最终残留逐项相等，不新增锁/Lua/事务。
4. 初轮联合7个C测试文件：**235 passed / 0 skip / 4.08s**。其中24真实Python Redis，13真实loopback SMTP（含Python任务取消释放连接）；全部不使用图/ES。独立coverage文件：可执行9模块93.74%（415/431 statements，64/80 branches），纯Protocol声明未在该范围import，不充作运行覆盖。此为C限定结果，非全仓、CLI或CI。

测试入口为`tests/unit/identity/test_v8_{verification,verification_races,infra_provenance,redis,redis_options,mail}.py`与`tests/integration/identity/test_v8_redis_storage.py`。真实开关`KH_RUN_REDIS_TESTS=1`，`KH_TEST_REDIS_PORT`默认56379，NO_PROXY回环；不读取真实.env。局部Ruff format/check与10生产文件strict mypy通过。原执行日志、JUnit及机器freeze清单保留在本地`.local/v8-c-scope-002.*`、`v8-c-freeze-audit.json`；公开可重跑依据为上述测试和绑定金样，不把本地日志当CI。

## 4. SDK及来源许可

原实际依赖ioredis5.11.1、Mailer2.3.7、Nodemailer9.0.5；后者从实际mailer依赖解析，未拿optional8代替。Python固定redis6.4.0、aiosmtplib5.1.3，由root统一锁定，旧包未由C升级。

Redis adapter复用redis-py Connection/RESP2 parser，薄覆写error前缀、startup与pending队列；没有生产Node依赖或自写RESP解析器。SMTP连接建立阶段的adapter以aiosmtplib `_create_connection`流程改写为源分段timeout，保留其SMTPProtocol；MIME的Q/B选择及Unicode地址规范化来自固定Nodemailer `lib/mime-node/index.js::_getTextEncoding/_normalizeAddress`，原HTML/文本来自应用EmailService。redis-py、aiosmtplib及Node SDK原许可由root统一归档/notices，不由C复制到共享文件。

官方API依据：[redis-py固定6.4.0 async源码](https://github.com/redis/redis-py/blob/v6.4.0/redis/asyncio/client.py)、[aiosmtplib API](https://aiosmtplib.readthedocs.io/en/stable/reference.html)。版本和实际安装hash以锁/原manifest为准，文档stable URL不替代固定包。

## 5. 边界及后续

当前证明上述原分支和正常合成回环服务，不声称完整复刻两个通用SDK。port/db的34options观测不连接socket，未穷举所有坏socket配置的Node错误文字；TLS/STARTTLS、DNS与跨平台native错误不是这些明文sink结果。SMTP默认phase值有固定SDK源码依据，未实际等待120/600秒。Python取消测试证明自身连接释放，不冒称JS Promise具有取消语义。

root/A/B还需以各自证据承接PG保存/角色、HTTP/query/DTO、四Auth流程实际副作用、无条件资源装配/关闭与整体CLI/CI。共享accept SMTP58108保留（原ready PID21284、launcher78960，目录`.local/v8-smtp-source-001`），仅合成凭据/收件人且不relay；最终由root整体服务收口。C生产/测试/recipe已冻结，独立审查发现问题先限定复证，不扩大为新业务功能。

## 6. 独审两项 Important 的限定关闭

A初审C0/I2/M0：合法Unicode local与IDN邮箱被Python ASCII envelope误拒；INFO NOPERM没有按源跳过ready check。先补专题映射，再新增独立infra_review_capture.py/cjs；统一static014 format632/check/mypy253/Node0及两recipe始末SHA一致后，正式新路径完整采3R。没有改原292观测、旧10recipe或已被整体整链绑定的smtp_sink.py。

`infra/review-fixes`另绑定真实class-validator0.15.1/validator.isEmail SDK hash；两个邮箱原isEmail=true且SMTP成功，并保留envelope/原始MIME。新的3条正式测试先全部RED（两UnicodeEncodeError、一个MaxRetries），再窄修mail/redis两个client：按源Unicode local/IDN算法构造header与UTF8 envelope，仅服务器宣告时附SMTPUTF8；NOPERM仅该INFO错误跳过并保留原warning文字。PG/email/reset键及AuthService catch均不改。新3测试比完整commands、稳定headers/CTE/decoded parts与ready trace/连接数/日志；未把动态MIME字段当字节相同。

最终8文件联合 **239 passed / 0 skip / 4.83s**，独立coverage数据为9个可执行模块 **92.59%**（纯Protocol本次未import，仍不充作运行覆盖）；日志/JUnit/JSON为`.local/v8-c-review-scope-004.*`、`v8-c-review-coverage-004.json`。最终30文件SHA记录`.local/v8-c-freeze-audit-002.json`，旧235/27文件snapshot作为初审历史保留，不冒称当前。

A限定独立复核 **239 passed / 0 skip / 2.90s，C0/I0/M0**，两I均ADDRESSED：原3R/全门禁及SHA、有效3RED、修后source/测试及原10recipe均已核。报告`.local/v8-infrastructure-independent-review.md`及`v8-infra-fix-independent-bindings.json`；这是独立审查结论，不是作者自行关闭。C生产/测试/recipe再次冻结，root可据当前生产hash运行整体CLI/CI。
