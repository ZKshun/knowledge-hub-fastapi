# v8 邮箱激活与密码重置流程映射

2026-12-02，正式先行映射。固定Nest v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`，对照v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`。当前v8从已验收、经PR14合并的main `bad3e047b8635bb67f32628c6b695a2be0f2ca91`创建，关联[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)。

**S**=固定原应用事实；**D**=拟Python接口、既有工程或同版本SDK静态旁证；**R**=必须实际运行才能确认。初始映射提交前没有v8 R、导出/安装/构建/实现；后续实际补证见第7节及[实施记录](infrastructure-implementation.md)，其他R未凭此自动通过。移植不是重写、不顺便优化；先映射再代码；不确定查固定原项目。

本专题对应R8.4激活、R8.5邮件重置及R8.6旧身份/logout边界。另见[规格](spec.md)、[总映射](source-mapping.md)、[契约](../../contracts/v8.md)、[接口/唯一writer](interface-mapping.md)、[Redis/SMTP配置](infrastructure-mapping.md)、[HTTP/DTO阶段](http-mapping.md)、[身份持久化](identity-storage-mapping.md)。

## 1. 固定源与目标职责

| 原文件 | Git blob SHA256 / 入口 |
| --- | --- |
| `src/auth/auth.service.ts` | `82287ba94cd3a6194aa864d5acd537684ad31fd2ed5b72c6d011f98626b0d3e6`；flag62、register100、verify133、send142、reset165 |
| `src/auth/auth.controller.ts` | `718aa159f314aaa75ebd56b7b791b3debbe4fc96316340405a652a47efa3e8da` |
| `src/auth/email-activation.service.ts` | `8c5bfccaaf36d42973619efe74bd9c81a716cec55adc132f54c25bdf9923158b`；create22、consume45、cleanup54 |
| `src/auth/password-reset.service.ts` | `b0ef686f917f6d225b13a108016b38c9468145908edc6e66c89691d53ffd393c` |
| `src/auth/email.service.ts` | `e6c053036f1d48c39fa0ac2d3068155392f3e66b1d433be78f35b58f7af0622b` |
| `src/user/user.service.ts` | `3dc630abe3eac0a098ba5e7a8f7f6f89aa3cdfd2db47d833ae8340a944162bbc`；email37、credentials104、register126、reset352、activate359 |
| `src/auth/dto/auth.dto.ts` | `2041322c47fb8779299ae068263a23011ba5b42b258ecaad8f7ca3ea614da453` |
| `src/user/dto/extra.dto.ts` | `b60b78cd5d72fec61eb80289f37918ba32377787173f8f4b7696fc6e1baf50c8` |

**D，单writer** root保留`modules/identity/service.py:AuthService`跨层编排；A将UserService按同语义迁到`user_service.py`并扩用户/角色业务，旧`identity.service.UserService`由root显式同类重导出。C独占`email.py`、`email_activation.py`、`password_reset.py`、`verification_ports.py`及技术Redis/mail模块；B独占HTTP/DTO/guard。不是按文件长度拆分，不增加通用workflow框架。

## 2. 注册与激活：原await顺序

### 2.1 注册分支

1. **S** AuthService将配置严格`=== 'true'`的bool与原dto一并交给UserService.register；默认字符串false。只有email为JS真值时才查邮箱占用；username先查重。用户层ID/hash10→保存user→assignRole仍是独立步骤，无注册事务/补偿。
2. **S** `needVerify = input.requireEmailVerification && !!input.email`；需验证时同时status0/emailVerified0，否则1/1。direct省flag的`needVerify`可能undefined，不能把direct返回一律bool化；正常Auth调用传bool。
3. **S** UserService返回后，仅`result.emailVerificationRequired && dto.email`为真才进入邮件分支：先await createToken，**此调用在try之外**；再try await sendActivationEmail。
4. **S** 只有sendActivationEmail失败被catch：先await deleteByToken，再抛400 `激活邮件发送失败，请稍后再试`。cleanup自身失败会中断后续400；不撤销已保存user/link。Redis createToken失败也不进此catch。
5. **S** 邮件成功返回`userId/message:'注册成功，请查收邮件激活账户'/emailVerificationRequired:true`；其他分支返回原`userId/message:'注册成功，请登录'`，不输出false或null的verification键。

**D** A的RegisteredUser/RegistrationResult候选新增可省略字段，使用既有UNDEFINED表示缺键；root编排、B wire投影。开启验证而邮箱missing/null/空仍可直接启用，不新加“邮箱必填”。PG/status/email_verified/角色失败与先后见身份专题。

### 2.2 激活令牌服务

| 源方法 | 完整顺序（S） | 不得隐藏的保留/失败 |
| --- | --- | --- |
| createToken(userId) | GET `email:activation:user:${userId}`；旧值真则DEL `email:activation:token:${old}`；crypto.randomBytes(32).hex→64位小写token；SET token键→userId EX86400；SET user键→token EX86400；return token | 各命令分开；旧token先废止，第1/第2SET失败会留下不同键状态，不加MULTI/Lua/恢复 |
| consumeToken(token) | GET token正向键；userId为JS假值则return null；否则DEL token键→DEL user反向键→return userId | 不检查反向键是否仍指本token；消费在PG之前，空str与字符串0的真值不同 |
| deleteByToken(token) | GET正向键→无条件DEL正向键→userId真时DEL反向键 | 是注册SMTP失败后的清理；清理错误原样传播，不替原400或重建令牌 |

**S/D** 前缀键使用JS模板字符串语义，不用Python默认str(None)/str(list)替代；正常PG ID为字符串，direct宽值/键编码与错误阶段仍R。Entropy由C注入bytes callable以对应randomBytes(32)，不由Redis或SMTP产生。TTL固定86400，不新增配置或应用Clock重算。

### 2.3 verifyEmail

**S** AuthService先await consumeToken；返回falsy则400 `激活链接无效或已过期`，否则await UserService.activateEmail(userId)，把其字符串包为message。用户不存在/已删或PG失败发生时，两Redis键可能已经删掉，不返还令牌。

**S** activateEmail先读未删用户；emailVerified严格为1时直接返回`账户已激活，请直接登录`，不会顺便把status改1；其余值同时赋emailVerified1/status1后save，返回`账户激活成功，请登录`。没有新增JWT签发/撤销或邮件确认回执。

**S/D，HTTP与direct分开** 原controller使用`@Query('token') token:string`，没有DTO类。B已核同锁Nest11.1.28 ValidationPipe的String primitive转换：undefined保留，非undefined执行String(value)；重复query实际Express形状及v8编译metadata仍待R。不能把HTTP数组直接透传到service当已证事实；direct AuthService/ActivationTokens保留object宽入口。详见HTTP专题。

## 3. 邮件重置：TTL、随机和部分保存

### 3.1 重置码服务

**S** key为`password:reset:code:${email.toLowerCase()}`；set执行SET EX600，get返回原GET，getTtl返回原TTL，verify仅`stored !== null && stored === code`，delete执行DEL。verify不消费code，不用truthy stored替代非null判断；因此空str与null不同。对非字符串email调用toLowerCase的具体错误阶段仍R，不先通用String化。

### 3.2 sendResetCode

1. **S** UserService.findByEmail按原值等值查询且deleted=false；不存在404 `该邮箱未注册`。没有过滤status/emailVerified。
2. **S** await getTtl(email)；仅`ttl > 600 - 60`抛400 `验证码已发送，请稍后再试`。541拦、540允许，-1/-2也允许；不以应用Clock或发送记录表替代Redis TTL。
3. **S** code为`String(Math.floor(100000 + Math.random() * 900000))`，正常Math.random范围得到六位码；root负责独立可控random callable，不与激活crypto entropy合并。
4. **S** await passwordReset.set在try之外。随后仅sendResetCodeEmail包在try；SMTP失败后await delete(email)，再400 `邮件发送失败，请稍后再试`。DEL失败可覆盖该400；set失败不会发送邮件或执行此cleanup。
5. **S** 成功只返回`message:'验证码已发送'`，不返回code、TTL或新token。

### 3.3 resetPasswordByEmail

**S** 先await verify(email,code)，false则400 `验证码错误或已过期`；通过后await UserService.resetPasswordByEmail(email,newPassword)；用户层重新findByEmail、不存在404、hash10/save；再await delete(email)，最后返回`密码重置成功，请登录`。

PG/hash/save失败时code尚未删除；PG成功后DEL失败会返回错误但密码已改变。verify与delete是两个步骤，具有两个请求先通过verify的可交错顺序；实际竞态留R，不新增一次性CAS、事务、回滚密码、业务重试或补偿。重置不自动启用用户、不修改verified，也不作JWT版本更新。

## 4. 邮件消息与错误分层

| EmailService方法（S） | 传给Mailer的固定业务内容 |
| --- | --- |
| sendActivationEmail(email,username,token) | to=email；subject=`激活您的知识库账户`；text=`您好 ${username}，请点击以下链接激活账户（24 小时内有效）：\n${link}`；link=`${baseUrl}/auth/verify-email?token=${token}`；原多行html含strong用户名、该链接及非本人忽略提示 |
| sendResetCodeEmail(email,username,code) | to=email；subject=`密码重置验证码`；text为原用户名、code及10分钟有效/勿泄露说明；原多行html含固定font-size24px/font-weight:bold/letter-spacing4px和code |

**S/D** html的缩进/换行、原JS插值与未转义的username/link先保留，不在Python引入新模板、escape、URL规范化或邮箱lowercase。baseUrl缺失的应用fallback为`http://localhost:3000`，显式空/null不等同缺省；默认from由Mailer配置承担。实际MIME/主题编码/地址解析、Date/Message-ID、SMTP错误是技术SDK/R层，不从text/html源码推断完整wire bytes。

| 失败位置 | 源Auth处理 | Python边界（D） |
| --- | --- | --- |
| user/link/Redis createToken、sendCode的PG/TTL/SET | 不被SMTP catch捕获 | root保留原业务异常/技术错误阶段；不统一变邮件400 |
| activation SMTP拒绝或send抛错 | await deleteByToken后指定400 | C的IdentityEmail只抛技术错误，root唯一执行该cleanup/业务400 |
| reset-code SMTP拒绝或send抛错 | await delete后指定400 | 同上，不能放到技术send里自动清key |
| 上述cleanup又失败 | 后续指定400未执行 | 保留新的错误传播及真实键残留，不二次吞错 |
| consume之后PG、reset PG之后DEL | 没有跨层catch/恢复 | 保留用户/密码/Redis部分提交；既有文档v1 journal不扩展到此 |

HTTP envelope/公开错误内容由B与root沿现全局错误映射验证；未捕获SDK异常不能泄露敏感内部值，也不能为凑HTTP成功擅自吞掉。原SMTP服务详情错误与最终固定业务400分别采证，不混为同一层。

## 5. C小协议、root编排与旧身份边界

下列为**D候选**，只规定职责和已知宽度；具体R后再收敛，单一声明位置与writer见接口专题。

| `modules/identity/verification_ports.py`（C唯一写） | async候选签名 |
| --- | --- |
| `ActivationTokens` | `create_token(user_id:object)->str`；`consume_token(token:object)->str\|None`；`delete_by_token(token:object)->None` |
| `ResetCodes` | `set(email:object,code:object)->None`；`get(email:object)->str\|None`；`get_ttl(email:object)->int`；`verify(email:object,code:object)->bool`；`delete(email:object)->None` |
| `IdentityEmail` | `send_activation_email(email:object,username:object,token:object)->None`；`send_reset_code_email(email:object,username:object,code:object)->None` |

C实现候选`EmailActivationService(*,redis:RedisStore,entropy:Callable[[int],bytes])`、`PasswordResetService(*,redis:RedisStore)`和`EmailService(*,mailer:Mailer,public_url:object)`；共用root拥有的同一Redis资源。技术RedisStore/Mailer、两个typed config见基础设施专题。不存在三个服务各建客户端、技术层查PG或Auth直接操作C私有SDK。

root AuthService保留旧`users/tokens/access_expires/refresh_expires`，新增keyword-only `email/activation/reset_codes/require_email_verification/random`候选依赖；具体正常调用传源strict flag算出的bool。新verify_email(token:object)、send_reset_code(email:object)、reset_password_by_email(email:object,code:object,new_password:object)返回A声明的message结果候选；B负责DTO解包/response。旧direct测试用明确受控端口，不设silent no-op业务默认。

**S** login仍先validateCredentials→touchLastLogin→buildLoginResult；credentials先status!==1，再emailVerified===0，再compare。普通待激活0/0先报`账户已禁用`，1/0才报`账户未激活，请先验证邮箱`。buildAuthUser只查status，不查verified；不能让refresh/已有access token自动继承新的login verified判断。

**S** JWT payload/AuthUser仍原字段；改密、邮件重置和logout没有撤销逻辑。logout只在受保护Controller返回`已退出登录`，不为它新增AuthService revoke/Redis黑名单。PG email查询没有显式lower/ILIKE、没有新email唯一索引，但重置key会lower；profile/admin改email不清verified、管理员create固定verified1等由身份专题保留，相关冲突/竞态均待R。

## 6. 原采证→RED的初始分层矩阵（实际完成范围见第7节）

| R组 | 必需输入/故障 | 必须保存与断言 |
| --- | --- | --- |
| A01 注册 | strict flag各值×邮箱missing/null/空/有效；username/email占用、仅大小写不同；user save/role失败 | raw/JSON返回flag、user/link/status/verified、是否触Redis/SMTP与先后；无事务补偿 |
| A02 激活生成 | 无/有旧token；GET/旧DEL/第1SET/第2SET各失败；原entropy固定bytes | 完整两前缀key/value/TTL、token格式、PG保留、SMTP是否执行；不把单向残留清理掉 |
| A03 注册邮件失败 | SMTP抛错、cleanup GET/两DEL再失败 | 指定400或覆盖错误、完整PG/Redis/邮件残留；source与Python错误阶段分别记录 |
| A04 激活消费 | valid/used/expired/missing/重复query；user缺失/已删/status0/1/verified0/1/9；PG失败 | query primitive D/R与direct object分开；先消费后PG、精确提示、短路不修status、两键删除顺序 |
| A05 发送重置码 | TTL600/541/540/0/-1/-2；原random0/趋近1；PG/TTL/SET/SMTP/cleanup失败 | lower key与PG原值查询、600TTL、code不在HTTP返回、异常/保存先后；不真实等10分钟 |
| A06 重置执行 | 正确/错误/空code及stored空/null/过期；email变化/大小写、hash/PG/末DEL失败 | strict比较、PG密码/status/verified、code键、HTTP错误；原JWT/refresh边界不新增撤销 |
| A07 受控竞争 | 重发与旧token消费、同token双consume、双verify后改密码；相同/仅大小写不同邮箱 | barrier逐await，全部before/result/after/SQL/Redis/SMTP；不把静态可交错顺序当已证运行结论 |
| A08 实际资源/旧回归 | 新独立PG/Redis与loopback SMTP、Auth四操作及旧登录/refresh/logout/guard；技术SDK故障与生命周期 | 全source/lock/compiled/SDK/recipe hash，HTTP/raw值与真实副作用闭环；既有actor/文档恢复、消息及生产无Node回归 |

controlled业务端口可证明精确分支/失败顺序，不能替代真实PG/Redis/SMTP；真实SMTP必须硬限127.0.0.1 sink、合成地址/凭据，不使用示例smtp.qq.com或真实邮件。新库/namespace、原记录与失败保留，不复用旧原运行数据或覆写旧golden。

正式映射独审提交前不写生产/recipe或运行v8；之后先固定原R，再有效RED、最小移植和限定验证。root统一依赖/装配/配置/迁移/总体E2E、CLI、包与CI，C不并写这些入口。

## 7. 首批固定原 R 补证（2026-12-02）

先行映射2a982086提交后，原锁构建85source/232compiled，统一Ruff574/check/mypy229及CJS语法门禁通过。`tests/fixtures/contracts/v8/auth-flow/controlled`原字节归档196观测（含token双键故障、reset严格比较/宽值、Email文本、Auth逐await受控依赖）。受控user/Redis/mailer不能证明真实PG/Redis/SMTP提交；root/A/B各自原实库/HTTP证据分开承接。`infra/real`33条与`infra/retry`4条另证真实Redis/SMTP及队列，详基础设施映射。配方、SDK/全source-build与完整observed各manifest绑定，旧v1–v7金样不改。全部其他R矩阵仍按各自实际执行收敛，不泛称全通过。

`infra/supplement`002的两个受控原barrier另证：同token两个consume可同时返回userId并各删两键；旧consume跨createToken replacement可删除新反向指针而留下新token正向键。保持该源非原子顺序，不加Lua/MULTI/锁或pointer一致性修复；只属受控业务竞态，非真实Redis竞态时间保证。

独审补证映射：合法Unicode local/IDN email的SMTP规范化属于C技术adapter，原Auth注册/重置继续原email值与既有catch/cleanup顺序；不能因为Python默认ASCII误拒而将原成功发送改成邮件400/清token。固定源码与新正式R门禁见基础设施第8节，PG/raw email与Redis key不做额外punycode转换。

上述Unicode发送偏差已按独立正式3R→3RED窄修，并由A限定复核关闭；不改变本页原Auth阶段/存储顺序。最终C限定239/0skip及具体SDK/网络范围见[实施记录](infrastructure-implementation.md)。
