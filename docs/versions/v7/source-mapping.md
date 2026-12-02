# v7 原版到 Python 总映射

2026-12-02，先行映射已于48c65e96提交；当前**实现accepted，最终资料CI与PR集成待完成**。源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，比较固定v6 `95917a30f695cb8df97e1f7f0060aeba033b50ab`；Python分支v7从已验收main `a9d9a55862e87528975fe3196a04bd644fda6c46` 创建，[Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13)。
**这是移植不是重写，不顺便优化；先映射再代码；不确定先查固定原项目。** 先映射后完成固定原R与对应实现；当前实际结果见[验收记录](acceptance.md)。

## 入口与证据层

[规格](spec.md)、[契约](../../contracts/v7.md)、[计划](../../superpowers/plans/2026-12-02-v7.md)。S=固定应用/DDL/锁，D=明确版本SDK或既有工程源码，R=固定原运行和Python差分；先行阶段R待执行，现已按下表取证并限定验证，实现完整Linux3726项已通过。四专题和共享接口是实现的唯一对应依据：

| 专题 | 责任人 | 公开映射 |
| --- | --- | --- |
| 身份模型/仓储/UserService/AuthService | A | [身份存储](identity-storage-mapping.md) |
| DTO/路由/JWT与角色guard/HTTP错误竞争 | B | [HTTP](http-mapping.md) |
| 文档与上传actor、reviewer用例参数 | C | [actor](actor-mapping.md) |
| 密码/JWT、配置、迁移、app共享接线 | root | [原语](security-mapping.md) |
| 公开签名及跨模块交付顺序 | 各文件唯一writer | [共享接口](interface-mapping.md) |

## 版本增量与对应实现

固定树diff为28路径、1215新增/82删除。新增16个TS，共61个src TS；按既定隔离导出规则加7配置/DDL为68源文件，实际隔离构建为181个编译文件。Compose、MQ/pipeline/解析器及技术存储客户端无源变化，不借认证扩大这些模块。

| 原路径/责任 | Python落点 | 需求与必须保留的顺序 |
| --- | --- | --- |
| auth.service / user.service | identity/service.py、store.py、models.py、errors.py | R7.1/R7.6：register查重→ID→hash→user.save→role/pair→linkID/save；login验证→touch→access→refresh；me两次读取 |
| user/entities三表 + SQL | identity/storage_models.py + 显式0003迁移 | R7.3：20列、原长度/default/partial unique/2FK/7索引、3role+3user+4link种子；无新注册事务/补偿 |
| auth controller/DTO | identity/router.py、schemas.py | R7.1/R7.6：5操作；保持原POST201推导并以R确认，响应camelCase，不加logout |
| auth module/strategy/two guards/3decorators/roles常量 | identity/guards.py及app装配 | R7.2：Public三操作，16文档JWT；只有五路ROLE_ADMIN或ROLE_REVIEWER；实时DB身份，非空err原样传播 |
| auth-user interface | identity/models.py | 6字段AuthUser；业务不依赖FastAPI或JWT SDK，不从token.roles直接授权 |
| document controller/service | documents.router/service，ingestion.router/service | R7.5：create/upload nullish默认，PATCH updateBy键存在优先；不增加所有权/团队/公开性过滤 |
| document-review service/decision DTO | reviews.service/router/schemas | R7.5：reviewer来自当前user，body两个身份键删除；realName空串不回退；宽参数先R |
| package/lock + JWT三env键 | core/security.py、config、pyproject/uv.lock/许可 | R7.4/R7.7：成熟密码核心，独立API expiresIn与签名expiry，原弱default/SDK边界按原证据保留 |
| app.module与app.controller Public | app/factory/lifespan/transport/error_handlers | R7.7：共享PG/ID/Clock；原HelloWorld沿已接受文档API范围排除，无单独决定号；现PythonOpenAPI工程入口保持 |
| curl-auth / curl-document-status | 仅原说明旁证，正式测试用合成样例 | 不将curl当运行证据或复制私有环境；不推断注释密码一定匹配种子hash |

原两批不同保存可以留下user而无角色、review已处理而文档未变；不加事务/锁/journal/自动恢复。旧v1恢复保留，新身份路径不用它；原三路索引消息/源码保持。D039仅允许既有PDF挂起修复，不外推到默认secret、权限、seed或其他源缺陷。

## 先行采证与验收矩阵

| 需求 | 原R/有效RED | Python验证出口 |
| --- | --- | --- |
| R7.1 | 注册/登录/刷新/me完整HTTP与SQL阶段；缺/禁用角色、保存/签名失败，查库次数 | 状态/body/字段/部分保存、重复refresh与实时状态；不把verify外500/404变401 |
| R7.2 | 21操作按无token/三角色/空roles；body/URI/JWT/Roles/multipart/DTO竞争、unknown/HEAD | 原transport与角色边界，同锁Bearer提取、guard异常不提前覆盖 |
| R7.3 | catalog/seed/save/reload/BIGINT/并发/零行update及原init事务 | 新空库和v6升级/降级、原列约束/默认、旧数据恢复日志保留、拒绝接管无版本表 |
| R7.4 | bcrypt固定salt/UTF16/NUL/72bytes/坏hash；JWT固定clock/claims/算法/expiry/secret | 与原互验签名/密码和错误，随机部分显式约束，成熟库锁与许可归档 |
| R7.5 | actor missing/null/空/显式值与review身份、body旧字段拒绝、原调用trace | HTTP/PG-Mongo/MQ顺序和失败、旧CRUD CAS/恢复未被绕过 |
| R7.6 | reviewer-ids与role_codes不同过滤条件、禁用role/用户矩阵 | 数组字符串类型及真实查询，无额外ADMIN并集/sort/distinct |
| R7.7 | 固定源/compiled/SDK/recipehash、完整登录链和旧输入的新认证上下文 | 七真实开关完整suite、正式TCP CLI、静态/85%覆盖/包许可/双平台CI、Issue/PR合并 |

recipe先完成全仓Ruff format/check和mypy再采集；修改后真实重采，旧输出保留，禁止仅换manifest hash。旧v1–v6 goldens不改；受认证影响的输入按v7重新采证，不用生产auth bypass掩盖回归。模型只用loopback合成，测试NO_PROXY回环，图/ES写窗口统一协调。

## 固定源指纹

下列为28个Git LF blob的SHA256，不是导出或编译产物；隔离构建会另记archive/export/compiled/SDK实际指纹。主分支和本地临时草稿不是固定源替代。

| 原路径 | bytes | SHA256 |
| --- | ---: | --- |
| `.env.example` | 1991 | `596ed77296b342c8145d6639bb7dfe1bccfa419aa9a0fdbef8aa3fdeea6835c9` |
| `curl-auth.md` | 2582 | `9c5ce402aed93d9f6a9341e269bd8867a8d860341379f948e75b974ca5f46441` |
| `curl-document-status.md` | 5616 | `577a268040b7549467ed372562ee6bab4b9b6a9039140ce936b9899d865db765` |
| `init-scripts/postgresql/init.sql` | 5410 | `3615ce9a7ce6ba95a759696e4bd1f0900c08fe4aba3d970ae6b93e99138ee13a` |
| `package.json` | 3218 | `502017c41bf4276130a6036f9f578bcbc696bf9f1020c72f0f31edb1e6c99d53` |
| `pnpm-lock.yaml` | 293534 | `21eac75a9fe6f063df7938e70ae2416c67a495f50095fc3781a24eabf66cdfb5` |
| `src/app.controller.ts` | 347 | `7ed987a3a95e577e15d95dea7090c9823ddc61cef1be561682fef0c353a25fa5` |
| `src/app.module.ts` | 2125 | `6bfa672f43e7f11d88c309064e07ec1e24cc0e62ca8fe95bda0b1c2751439806` |
| `src/auth/auth-user.interface.ts` | 223 | `6bdc942bca112e6d8877dcbeba6684a98e9014ad33409c9ac58a900f61e3ca35` |
| `src/auth/auth.controller.ts` | 1182 | `a5cb84f179294a0b4a2b38021f1ae6ae78e6314349b4cba9b24d268bbb0f2bcb` |
| `src/auth/auth.module.ts` | 1460 | `9fe79fd264fcf78fb6e3d1dfe7c48d1fb52a204856b458c7b0d468827c651624` |
| `src/auth/auth.service.ts` | 3532 | `7bd6e3cd3b597735de458cef8441a08ed95efe984098388bb51a9fd4eb2f43eb` |
| `src/auth/decorators/current-user.decorator.ts` | 405 | `e6c0ae7fc9414c741f1e60160cf3e9379ae42688b92846a0d8a0fa04b0078da1` |
| `src/auth/decorators/public.decorator.ts` | 217 | `f1c75ba9008602a683569c51427ae529845abc273fea083f4e99159b553bb0c6` |
| `src/auth/decorators/roles.decorator.ts` | 299 | `d5e9336d51ef7ec7c0be0f2b641101774f81952b4461776c717dd51dc6a8325d` |
| `src/auth/dto/auth.dto.ts` | 558 | `a0263dc2f04f70a53e0a6d45865eb577844e16cedf1d33f35067b9f567d7aa10` |
| `src/auth/jwt-auth.guard.ts` | 1417 | `f1f842d7d6b066446b468fefbfe9c077a39fc9fb9855da03d60fbcfc5ee39648` |
| `src/auth/jwt.strategy.ts` | 938 | `cb71bb2939d8c6c0b018e843987916902a3f1af68cdb062834f0980acc5a00b4` |
| `src/auth/roles.guard.ts` | 1592 | `890b79590bbbc761a4ac29c4f3cb56137de16aa593a2358e9d52764225d9a3be` |
| `src/common/constants/roles.ts` | 242 | `d50f4420c5e135ebac14009a5253fdc5daf6898c285a5807abbe41f0530344d5` |
| `src/document/document-review.service.ts` | 7927 | `2e7bd566589636b1b638284f31fe99d01db9e01bdaf4d1f136be97511f1c3e07` |
| `src/document/document.controller.ts` | 5090 | `eff9f09f3876e83c695852c35f6e23a8a8e4aa66cad2f0cbf7a1294a794f0093` |
| `src/document/document.service.ts` | 20772 | `bb760061678e5a29da73c193a6aef26d0c4778a95874b7e20eeed4e5577a8d3e` |
| `src/document/dto/review.dto.ts` | 781 | `f855d11bb00fec12100867ae69aa95799d2925abc50d95fb26230a19b02b9b64` |
| `src/user/entities/role.entity.ts` | 643 | `af84f1628a28d14d805f8b7c1b038bf364424982bb14f0e7c78ce2c5ba462ad8` |
| `src/user/entities/user-role.entity.ts` | 622 | `8d7509717b33d36c9438ccf3a4a3418616fb4fa6db296820fb47e961c1a41d72` |
| `src/user/entities/user.entity.ts` | 1152 | `35220b3f9b44aad8a8c8253c9a514b166f39d12923e883bfc9c4ee09cd2a3eca` |
| `src/user/user.service.ts` | 4691 | `bb45ebca46e835888ac7aa34bc9c1d8ecad6fcce42a86a84da7701181a1cb56e` |
