# v7 原语采证配方（实施前）

2026-12-02，先行映射48c65e96已推送后新增原采证配方`scripts/legacy_v7/security_capture.cjs`。
只加载固定v7原编译AuthService/JwtStrategy、实际Nest JwtService/ConfigService与原bcryptjs/JWT/JWS/Passport，不加载Python实现；不连接数据库或模型。
固定Date.now为1700000000123，固定bcrypt10 salt覆盖UTF16/NUL/72bytes/坏hash与原seed注释密码，另有随机salt真实hash10。JWT签名配置与API返回expiry分别观测；服务verify与Passport verifier逐个对照claims/header/算法/密钥类型。
RSA/EC密钥临时生成，仅公开key与签名token归档；私钥不归档，private-key签名拒绝只记合成类别。输入/输出均合成，不使用宿主JWT/模型密钥。
写出原raw、source-build manifest和SDK/recipe/hash绑定，输出目录存在即拒绝；原失败记录不得覆写。SDK实际依赖版本由新安装目录记录，直接root require不可解析的传递依赖由父包createRequire解析。
此配方已准备但**未运行**；统一全仓Ruff/mypy门禁通过后才采集，原证据到位后再建立Python RED及适配，不能把本段视为兼容结论。

## 原运行与实现收敛（2026-12-02）

统一采证前全Ruff483/strict mypy193/锁90通过。001实际45密码/37expiry/12签名/83校验；为消除2h与fallback7200相同的歧义，002追加1h尾部四换行、等价非规范签名和无typ的primitive JSON，重新全静态后真实完整采集：45/41/12/90。001及其recipe精确hash还原副本留.local，002原三文件逐bytes归档tests/fixtures/contracts/v7/security；不覆写旧证据。

- 90校验在JwtService与Passport下逐项完全相同，公开JwtCodec.verify(token:object)->object不需要context。不是只接收dict；null报原TypeError，其余primitive可返回，type/sub由应用按原后续步骤处理。
- 原默认不校验iat/aud/iss/sub/jti；nbf/exp仅原数值与时钟比较。合法HS256/384/512、RSA/PS/EC由配置密钥类型限定，不按token自行扩算法。none与坏签名拒绝；HMAC比较规范base64url字符串，解码字节等价仍拒绝非规范尾位。
- 固定salt得到原bcrypt兼容hash；UTF16有效pair合并而孤立surrogate按原自定义UTF8保留，NUL不截断，密码字节先截72。2a/2b/2y、坏hash返回/异常分别映射；原seed注释123456实测true。
- expiry API原正则与ms2.1.3签名parser分开，数值配置与字符串配置不同；签名JSON保留原键序/Unicode转义/IEEE Number，复用既有encode_json。原空secret启动失败、弱默认不改变。

实施选择：使用pyca bcrypt5.0.0完成密码学计算，PyJWT2.15.1的公开算法核心与cryptography密钥加载完成JWT签名验证，窄适配负责原JSON/输入/claims/异常，绝不手写密码学核心。cryptography直接声明锁定既有50.0.2，保留此前传递依赖版本；初次安装曾按候选范围解析49.0.0，发现会降级既有版本后已立即恢复50.0.2，没有在49版运行验收。新增bcrypt5.0.0和PyJWT2.15.1，锁总92包，随后归档原许可。官方已核[ bcrypt5.0.0元数据](https://pypi.org/pypi/bcrypt/5.0.0/json)、[PyJWT2.15.1元数据](https://pypi.org/pypi/PyJWT/2.15.1/json)。

Python落点：core/security.py是两个Protocol、原语错误和独立响应秒数规则；core/passwords.py负责bcrypt输入/异步库调用；core/tokens.py负责签名/校验与原JWT编码/时间语义，必要密钥适配放core/token_keys.py。按职责分文件，业务只依端口。接下来原向量有效RED后最小实现；本段不宣称Python已通过。

189参数测试先188RED/1原绑定pass，再45密码+绑定46GREEN/5.54秒，完整189GREEN/6.19秒。文件core/security.py、passwords.py、tokens.py、token_keys.py局部Ruff/strict mypy通过，C独立审查进行中；不等同整版或完整crypto输入空间已验收。

## 独审补证（先于修正）

C独立189向量通过后检查未覆盖SDK分支，报告.local/v7-security-independent-review.md为C0/I1/M1：受限RSA-PSS PEM不能仅保留RSA数学公钥；原按SPKI/PKCS8 id-RSASSA-PSS/hash/MGF1/最小salt限制先拒绝，Python初版丢失这些参数，三类诊断出现原拒绝/新接受。ECDSA JOSE短签名原抛带算法/期望实际byte的TypeError，初版统一invalid signature。两项都按原兼容修正，不属于优化原系统。

补充配方security_edge_capture.cjs及输入helper security_edge_inputs.py准备26向量，原JwtService/Passport拥有所有expected结果，输入用成熟库构造，私钥不归档；待全仓门禁后正式采集。计划使用[asn1crypto1.5.1](https://pypi.org/project/asn1crypto/1.5.1/)的PublicKeyInfo/PrivateKeyInfo算法元数据解析保留PSS参数（MIT），验签仍由PyJWT/cryptography负责；不手写ASN.1或密码学核心。新有效RED后才修正生产，旧002原文件不变。

正式edge采集已在全Ruff524/check/mypy214通过后完成26项，两原verify逐项相同，原bytes归档security-edge；两recipe未变。测试20RED/7pass（15 EC长度+5 PSS边界），最小修正后旧189+新27共216GREEN/6.73秒，core/token_keys与tokens、窄ASN.1 typing局部门禁通过。asn1crypto只读取配置原PEM的SPKI/PKCS8/certificate参数，不能从cryptography重新导出的普通RSA取参数；验签仍交成熟库。57许可扩为59（加ASN.1/ecdsa formatter完整原bytes），原41保留。A限定复审进行中，尚未宣称问题关闭或整版通过。

独立收口：A实际重新核26原双caller与source/compiled/SDK/recipe绑定，216passed/6.82秒，生产hash前后不变，报告`.local/v7-security-edge-independent-review.md`为C0/I0/M0，原PSS I1和EC M1均关闭。当前锁93包/59许可，原41许可hash和CRLFmanifest核验通过；完整unit2499与正式CLI0.7.0已运行，整版结果见[验收](acceptance.md)。
