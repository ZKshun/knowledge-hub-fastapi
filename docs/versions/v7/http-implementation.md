# v7 HTTP、DTO 与守卫实施记录

2026-12-02；固定源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，先行映射提交 `48c65e96cc4fa5eb9b26eaab790d853156e57cf5` 后采证与实现。[Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13) / [PR14](https://github.com/ZKshun/knowledge-hub-fastapi/pull/14)；[HTTP映射](http-mapping.md)、[共享接口](interface-mapping.md)。**移植不是重写，不顺便优化；先映射再代码；不确定先查原项目。**

本scope生产、原recipe与限定测试已冻结，A独立审查已关闭C0/I0/M0。本报告只覆盖 HTTP、DTO、身份转发和相应原证据，整版旧测试衔接、CLI、CI及合并尚待根任务验收。身份持久化、密码/JWT原语、业务actor/reviewer、app接线分别由对应scope承担，不能把下面局部验证相加冒称完整套件通过。

## 原始证据与边界

[HTTP原档案](../../../tests/fixtures/contracts/v7/http/README.md)保留全部输入/响应原bytes与PG/Mongo前后状态；没有修改原应用或依赖，没有由Python实现制造expected。固定原锁导出68源/181编译，Node22.23.2/pnpm12.5.1。原实例只用合成身份、密码、JWT密钥和正文，四个索引/对象服务禁用，不访问用户文件或收费模型。

| 档案 | 原观测与证明范围 |
| --- | --- |
| `http/default.json`、`no-review.json` | 默认审核405、精确false免审19真实HTTP；五类身份覆盖21操作、角色实时变化、JWT宽payload、parser/URI/guard/DTO优先级、完整文档审核流程与两库副作用 |
| `http/sdk*.json` | 固定ValidationPipe151、Passport Bearer25直接调用；不是HTTP。包含依赖文件指纹、UTF16长度/email/未知字段错误顺序、宽root输入 |
| `http/review-regression/` | 冻结v6的64个review DTO同body原bytes在固定v7重新执行；36个reviewerId/name输入因字段删除而变化，其他DTO断言保持 |
| `http/additional/` | 14真实HTTP续采，初始全库必须等于405末态：actor缺省/null/显式/空、两TXT真实解析、匿名未发送超大正文即401、已认证完整50 MiB+1文件413；大body保存生成规则/长度/SHA |
| `actor/observed.json.controller` | C采集的8条原controller参数trace：realName缺失/null回退username、空字符串不回退；Python对应router直接回放。明确不冒称该8条经过HTTP/guard |

初始候选3113/3114属于Windows保留端口，原Node listen EACCES，失败日志和recipe另保留；实际bind核验后使用43113/43114，回归候选43115。没有更改系统网络。launcher拒绝已存在库的初始化、占用/不可绑定端口，启动时再核源hash和PG/Mongo owner marker。原专库不清空，已有证据只追加新目的地。

## 文件职责与可观察行为

| 实现 | 职责与兼容结果 |
| --- | --- |
| `identity/guards.py` | `IdentityRoute`在已匹配handler、FastAPI正文/dependency之前运行JWT→Roles；Public忽略坏Authorization，未知route/method不额外401；只JWT verify错误转通用401，用户404/数据库500保留 |
| `identity/router.py`、`schemas.py` | 五auth入口，三POST为201；me保留guard后的第二次canonical用户读取；正常用户仅六字段；Register/Login/Refresh的原校验顺序，Login expiresIn在JSON边界按JS数值形状输出 |
| `identity/validation.py` | 固定validator13.15.35默认IsEmail/MinLength必要算法，UTF16代理对与presentation selector规则；不用Python默认len/EmailStr替代。MIT归因与root归档原LICENSE相连 |
| `identity/transport.py` | 仅auth字面静态路径大小写/尾斜线与三正文入口；保留raw escaped URL，不新增全局路径清洗 |
| `documents/router.py`、`transport.py` | 文档路由加真实guard，create/update传actor；generic ID路径窄扩沿既有URI解码顺序，坏URI仍先于JWT；没有所有权过滤 |
| `reviews/router.py`、`schemas.py` | 五受限操作中的审核四项按任一角色命中；body仅reviewComment，reviewerId/name即使null也400；审核身份从当前用户传入，comment原空白保留 |
| `ingestion/router.py` | JWT先于multipart读取；actor传给既有上传用例，parser/对象上传/文档创建职责不改 |

`app`的DI、body reader、错误适配由root接线；identity模型/服务由A提供，业务actor/reviewer由C实现。没有生产auth bypass、cookie session、logout、刷新撤销表、角色缓存或额外JWT sub schema，也没有为原Nest演示根入口新增Python业务API。

## RED、回放与严格比较

| 阶段 | 实际记录 |
| --- | --- |
| DTO有效RED | typed stub实际返回不符合原结果，117 failed/60 passed；随后177 passed。不是仅import缺失当行为RED |
| 匿名HTTP | 初始有效路由差异44 failed/9 passed；后续测试setup缺lifespan及JSON Unicode escape比较错误单独修正。最终53HTTP+177DTO/Bearer联合230 passed/19.24秒 |
| 首实库响应差异 | 原expiresIn为JSON整数7200，初版Python7200.0；仅LoginResponse沿number_text投影，core JS Number计算保留。没有放宽数值类型断言 |
| 两配置真实回放 | 原405+19逐步HTTP/两库前后对照：2 passed/49.96秒，`.local/v7-http-storage-005.log` |
| 旧审核DTO承接 | 原同输入重采后，旧36 failed/97 passed→133 passed；另8controller+来源校验，共142 passed/1.18秒。首次新测试将业务404文案错当DTO错误以及controller合成返回缺contentId，仅修测试setup，原日志保留 |
| 限定最终门禁 | **374 passed/0 skipped/96.92%/140.14秒**，包含438真实HTTP步骤；`.local/v7-http-final-002.log/.xml`，独立coverage `.local/.coverage-v7-http-final-002`，最终运行期间本scope文件未改 |
| 静态 | 23个自有Python文件Ruff format/check通过，10生产+7Python采集器strict mypy17通过；Node collector已node --check。原recipe改动必须重采，不能只更新manifest |

比较遵循既有v1合同：JSON字段、类型和值严格，原raw bytes永久保留；非JSON/空响应仍逐字节与长度对照。HEAD分别用对应原GET和Python GET真实body长度核Content-Length，而不是删除该断言或修改全局Unicode serializer。ID来自明确的源→新绑定；只有精确not-found消息中的已绑定ID允许替换。时间必须可解析，并逐步核PG日期字段是否发生变化；真实签发token还验证HMAC、完整claims字段/类型/相对expiry。

存储比较先调用既有v1 journal验证，只有符合原已验收条件的内部operationId/creationFence才排除。`additional-patch-empty`的原Mongo摘要写入后PG失败留下部分结果；Python按既有D011完整补偿。此单项明确断言500、全部业务after严格等于实际before、唯一update journal为compensated且last_error=null、Mongo rollback UUID与document/content关联。只有随后未再写入的同一content摘要/updatedAt按已验证恢复结果投影；其余列仍严格，后续原该记录变化立即失败。初次测试错误地要求成功compensated日志保留last_error，发现实际既有recovery会清空后改为精确null断言，不改生产。该轮372 passed/1 failed保留为修正前证据；最终002在helper职责提取/格式通过之后重新完整执行本范围，不能把001当最终通过。

最终coverage使用独立文件、随机测试schema/collection，旧原服务和证据库不改。不测未知任意payload对象的所有SDK分支，不把me两读之间尚未注入的任意竞态视为已验证；原missing/null sub及实时用户/角色观测已证明不能合并或缓存两次读取。全旧HTTP身份衔接及整版门禁仍属后续任务。

独立复审：A在冻结代码上另跑374 passed/0 skipped/69.17秒，10生产与replay helper SHA前后不变；核验438原响应raw hash/SDK/recipe，并用7类变异验证D011投影不会吞掉其他变化。报告 `.local/v7-http-independent-review.md`，结论C0/I0/M0；该独立运行与上方实施者140.14秒/coverage门禁分别记录，不相加。
