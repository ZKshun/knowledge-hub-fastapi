# v7 密码与 JWT 原语映射

2026-12-02；正式先行映射，固定源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，Python起点 `a9d9a55862e87528975fe3196a04bd644fda6c46`，[Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13)。
**这是移植不是重写，不顺便优化；先映射再代码；不确定先查固定原版。**
职责由root独写；[总表](source-mapping.md)、[共享接口](interface-mapping.md)、[身份存储](identity-storage-mapping.md)、[HTTP](http-mapping.md)、[actor](actor-mapping.md)。
原SDK尚未隔离安装/运行，以下S是应用和锁事实，D/R缺口明确列出；Python库/宽值行为必须按原证据收敛，不能以经验代替。

## 应用已知事实（S）

| 原入口 | 原顺序/配置 | Python职责候选，原R后收敛 |
| --- | --- | --- |
| AuthModule + JwtStrategy | 两处secret默认dev-secret-change-me；Public是否也受空secret启动错误影响待R | 共用配置，但不得以.env示例替换代码fallback；应用装配原启动失败边界需记录 |
| AuthService.accessExpires/refreshExpires | 原ConfigService值默认2h/7d，不先校验/trim | Settings三个原键；sign适配必须接原值，不将API响应秒数用作签名参数 |
| accessExpiresSeconds | `^(\d+)([smhd])$`，不匹配返回7200；Number乘单位 | 独立JS行为函数，不能与JWT SDK expiry parser合并 |
| signAccess/Refresh | payload插入顺序sub,username,type；分别sign；同secret | 成熟密码库之上的窄兼容适配；禁止手写密码学核心 |
| buildLoginResult | 先access，再refresh，再expiresIn与userInfo；refresh签失败不能回滚先前touch | service显式顺序，无令牌表、撤销、logout、轮换ledger |
| refresh | 只有verify在catch内；verify失败统一401；type错另一401；用户查询/后签错误在catch外 | verify原错误→服务错误映射；不能catch整个refresh并把404/500统一401 |
| JwtStrategy | Bearer extractor/ignoreExpiration=false；type只认access；实时buildAuthUser | header extractor与校验选项单独映射，不能相信payload.roles/username做权限 |
| UserService.register | 查重→分配ID→hash(password,10)→save user→assign USER | hash开销发生前ID已消耗，失败不回收ID；随机salt输出和原bcrypt兼容 |
| validateCredentials | 不存在拒绝→status禁用拒绝→bcrypt.compare→roles | 不在禁用路径先hash/compare，不加额外密码策略/身份规范化 |

## 正式原SDK读取及R最小矩阵（全部未执行）

固定依赖来自v7锁：bcryptjs3.0.3、jsonwebtoken9.0.3、@nestjs/jwt11.0.2、passport-jwt4.0.1、passport0.7.0、ms2.1.3。需原锁隔离构建后同时记录package version/源码hash与52+增量应用编译产物，禁止借用v6编译。

1. bcrypt确定性向量：固定原salt对照ASCII/中文/emoji/组合字符/孤立UTF16/NUL/空/71–73 UTF8 bytes/72边界截断。DTO MinLength6另证，不把字符长度当bcrypt字节长度。原seed是否真匹配注释密码需实际compare。
2. bcrypt校验：原有效2a/2b等版本、成本位、空hash、截断、坏base64/前缀等SDK输入；源数据库varchar值可被改坏，返回false与抛异常须区分。Python库版本先读取官方行为再选，超长密码处理不能沿更严格默认。
3. JWT签名：固定clock/key/user后逐字节原token、header/payload/key顺序、Unicode JSON/UTF8/escaping、iat/exp整数。自然时间场景只显式容差时间，不能忽略header、claims、算法或签名可验证性。
4. expiry签名真实exp与响应expiresIn分别对照：缺省、空字符串、0s、数值/数值字符串、大小写、空白、小数、负数、长单位/毫秒、非法/超长。ConfigService测试输入类型与真实env字符串要分开。
5. verify：合法access/refresh、不同HMAC算法、签名坏/缺、alg none、头/claims不是对象、畸形base64/分段/JSON、exp/nbf/iat缺失/字符串/未来/边界、sub缺失/null/数字/非法BIGINT。passport与直接JwtService.verify选项若有差异分两条对照。
6. secret：缺省、空字符串、非ASCII、看似PEM文本；先确认原模块是否允许完成启动，再确认sign/verify错误。不要增加issuer/audience/jti必需条件。
7. Bearer前缀/空白/多头/大小写在真实HTTP单独由B矩阵负责；Public坏token、JSON/URI/guard/DTO顺序由B真实HTTP证明。
8. 同秒重复登录/refresh是否token相同、旧refresh可再次使用、过期与禁用/删用户/角色变化、两个签名之间故障/登录touch保留由A service真实存储矩阵承接。

## 实现边界与原R门禁

公开接口可用PasswordCodec.hash/compare与JwtCodec.sign/verify，使identity service只依赖原语和store/IDs/Clock。原bcrypt参数、JWT签名和SDK合法性可放core/security.py或其专用适配，按现架构择最少职责文件；不为了单文件行数拆碎。不要把JS兼容塞进通用HTTP错误层。

选用成熟Python密码库并锁定版本；是否必须额外兼容JSON签名、expiry、claim验证、bcryptUTF16和72字节行为以原运行差分为准。新Python依赖的精确版本/许可证应在正式v7映射/原SDK证据后确定，映射提交阶段未修改pyproject/uv.lock。迁移本身不授权增加新认证功能或修复原弱默认。

首轮原capture recipes必须先通过Ruff/mypy再采集，manifest绑定实际recipe/原源/锁/compiled；任何之后的recipe改动需要实际重采，新旧输出分别保留，不只更新旧hash。

## 已读取固定源指纹（Git LF blob）

| 原路径 | SHA256 |
| --- | --- |
| `src/auth/auth.service.ts` | `7bd6e3cd3b597735de458cef8441a08ed95efe984098388bb51a9fd4eb2f43eb` |
| `src/auth/auth.module.ts` | `9fe79fd264fcf78fb6e3d1dfe7c48d1fb52a204856b458c7b0d468827c651624` |
| `src/auth/jwt.strategy.ts` | `cb71bb2939d8c6c0b018e843987916902a3f1af68cdb062834f0980acc5a00b4` |
| `src/user/user.service.ts` | `bb45ebca46e835888ac7aa34bc9c1d8ecad6fcce42a86a84da7701181a1cb56e` |
| `package.json` | `502017c41bf4276130a6036f9f578bcbc696bf9f1020c72f0f31edb1e6c99d53` |
| `pnpm-lock.yaml` | `21eac75a9fe6f063df7938e70ae2416c67a495f50095fc3781a24eabf66cdfb5` |


## Python库候选的只读依据

这不是选包或兼容结论，仍须原SDK差分后锁定具体版本。pyca bcrypt官方记录5.0.0起拒绝超过72bytes、4.0.0起允许NUL；输入适配需匹配bcryptjs，不为迁移更改密码策略。[官方变更记录](https://github.com/pyca/bcrypt/blob/main/CHANGELOG.rst)。

PyJWT 2.15.1默认验证iat/aud/sub/jti等，并有JSON、header和base64url规则。不能默认等同原jsonwebtoken；候选可使用成熟签名核心配合有证据的编解码/claims适配，不能放松签名或根据不可信header扩大算法集合。[官方API](https://pyjwt.readthedocs.io/en/stable/api.html)、[固定api_jwt](https://github.com/jpadilla/pyjwt/blob/2.15.1/jwt/api_jwt.py)、[固定api_jws](https://github.com/jpadilla/pyjwt/blob/2.15.1/jwt/api_jws.py)。目前没有安装或变更Python锁。
