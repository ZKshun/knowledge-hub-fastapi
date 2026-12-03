# v9 权限与团队贯穿真实文档管线的验证映射

2026-12-02先行验证映射；2026-12-03默认原R003与免审原R002完整成功，Python两模式限定回放及独审已通过。**正式CLI002与实现完整Linux8076项均已通过，最终资料CI及PR集成见[验收](acceptance.md)。**固定源64dedb2f442aed9d54b15da9877f34f38a256081；v9先行总映射94c793a已提交并关联PR18。移植不是重写，不顺便优化；先映射再代码；不确定先查固定源。

本表落实[规格R9.7](spec.md)，衔接[HTTP](http-mapping.md)、[权限](permission-storage-mapping.md)、[团队](team-storage-mapping.md)与[迁移](migration-mapping.md)。v8的邮箱、验证码、旧令牌、文档审核/免审、Rabbit三消息、ES双索引和Neo4j证据保持原bytes，v9使用固定新构建重采。下列正常路径和预期错误是S/D候选，具体响应/顺序必须原R，不预填通过数。

## 发起→流转→结果

| 需求 | 新原版配方与真实副作用 | Python回放与失败边界 |
| --- | --- | --- |
| 原邮箱身份与旧token | 延续v8的合成邮箱注册→实际Redis双键→实际回环SMTP→激活→登录/me/refresh→验证码/第二封邮件→重置→新密码登录/旧密码401→logout→旧Bearer/me和旧refresh；在本轮库中重新运行 | 身份三表共21列（user12/role5/user_role4）、bcrypt、JWT签名/claims/时间窗、真实键消费、邮件recipient/subject/plain/html逐项对应；增加真实permissions数组，不能丢弃整个userInfo或旧身份检查 |
| 管理员与角色授权 | 新admin登录；创建两项有效permission（permissionType=3明确提供）和ROLE_V9_PIPELINE自定义角色；给角色第一项权限；给作者分配ROLE_USER及新角色；给作者直接分配第二项及重叠第一项 | 相同旧Bearer读实时roles/permissions；direct→viaRole→Set次序按原R，不排序；重复码只出现一次。自定义角色不变成ADMIN/REVIEWER，不把拥有权限当成可绕过角色guard |
| 权限与角色失败 | 普通作者带system权限也不能调用ADMIN接口；admin针对仍有赋权关系的permission删除失败；清理阶段先解除自定义角色的用户绑定，保留role_permission时验证删除role的原FK失败；成功删除只在末行顺序执行一次 | 本行定义失败断言，不提前执行末行的成功清理；校验原HTTP错误及四类关系表未被自动清理。失败不引入补偿或级联，新token/旧token均实时读取 |
| 团队父子与成员 | admin创建父/子团队，leader设作者但先检查memberCount为0；添加作者为member→detail/list；父有子时删除失败；GET tree的Public/ADMIN冲突必须实测并保留 | PG团队11列/成员5列全量对比，leader不自动加入、detail count与list边界按原R；原HTTP若403不开放路由，内部tree由独立团队R覆盖 |
| 同一作者与文档审核 | 新团队操作后使用原作者的旧Bearer创建/修改文档、USER审批403、REVIEWER审批；把本轮子team ID作为文档teamId动态绑定，其余沿v8默认20步骤与免审16步骤的真实调用 | teamId仅原元数据，不新增成员/可见性过滤；实际PG/Mongo、每条MQ消息、ES双索引和Neo4j节点边全部比较；预期18/35消息只是v8参照，v9以实测为准 |
| 资源清理的业务顺序 | 文档链结束后，只通过原API清自定义直接赋权、清用户自定义角色、清角色权限→删自定义role→软删两permission；删除子team后再删父team，观察原成员删除 | 最终新permission/team软删、成员及新关系按源消失，旧seed与原数据不重建；过程中每次失败/局部状态均保存。此处是测试输入顺序，不给生产增加自动恢复 |

所有新管理操作由新admin token执行，默认作者/reviewer继续各自原角色边界。权限/团队变更不能被解释为文档三管线的新增触发条件。仅文档原create/PATCH/审核/发布/归档/下架(save-draft)/删除产生原消息；管理请求不投递业务MQ。

具体输入收敛：两项新permission使用本轮唯一的测试code；作者直接权限除第二项及重叠第一项外，再包含原seed `4000000000000000023`（`system:permission`）。因此普通作者访问`GET /permissions/list`时确实拥有该路由要求的码，仍受ADMIN角色限制403；不以一个不相关的`system:*`测试码冒充已证明角色guard优先。此追加只明确测试输入，既有seed不修改，结束时通过同一清直接赋权操作解除。

## 对照、时钟与留证

- root新增`pipeline_launch.py`、`pipeline_identity.py`、`pipeline_capture.py`及必要`pipeline_redis_owner.cjs`，均在`scripts/legacy_v9/`。允许只读复用既有纯工具，必须把实际导入的旧配方/比较器列入始末指纹，不改旧v8原始证据或修改其helper以适配v9。
- 新`tests/support/v9_pipeline.py`与`tests/e2e/test_v9_pipeline_e2e.py`用真实存储和JWT，不用guard bypass。新权限/团队/关系的完整行快照随各请求保存，不仅核最终状态；JSON按原语义，非JSON、headers、空body保留raw。
- 动态user/role/permission/team/member/document/review IDs显式建立对应；前导零/raw输入不先canonicalize。时间分别按源PG时钟窗口和主机时钟窗口核验，沿v8已接受规则，不扩大2ms容忍或抹除变化字段；save返回和存储读取各自比较。
- 每个请求前保存输入及attempt，完成后立即保存原raw/状态和已知ID/副作用，失败也输出阶段与已完成步骤。网络、进程、source/SDK/recipe后检或cleanup错误全部保留，最终exit非0，不让finally覆盖原错误或把失败写为成功。
- 模型仅回环合成，保存实际embedding/chat请求与响应；SMTP只接收不外发，动态激活URL/code必须与本轮真实Redis值绑定。模型/邮件无付费外部调用。

## 隔离资源及运行门禁

原整链候选HTTP43127/43128，worker64/65；PG/Mongo `knowledge_hub_legacy_v9_pipeline`及`_no_review`，Rabbit vhost `legacy-v9-pipeline`及`legacy-v9-pipeline-no-review`。Redis使用新56380的DB13/14，仅空DB claim owner；B HTTP的DB1/2/3不得触碰。Python后续独立schema/vhost及Redis15 owner，不能flushdb或删除共享卷。SMTP58118本轮sink；新合成embedding58113/chat58114。端口需实际bind并记进程，未启动的资源不写为可用。

PG55432/Mongo57017/RustFS59000/Rabbit55672、PythonES59201、原Neo4j57687/Python57688沿现有测试服务。原版v9全链使用新独占ES59202：复用现有Compose的elasticsearch-legacy定义、同一8.17.0镜像，项目名`kh-fastapi-v9-pipeline-source`、独立新卷，只启动该服务。ES和图写入root串行独占，只清本轮明确ID，不触其他项目/源volumes。此表不授权覆盖已有同名库、输出或owner。

2026-12-03原R前只读预检发现旧原ES59200中已有50个document和28个chunk，旧ID清单保存在`.local/v9-preexisting-original-es-001.json`，未删除任何记录。选用新服务避免清理历史状态。新launcher的ELASTICSEARCH_NODE、collector及其复用的原纯查询helper运行时配置必须一致指向59202；旧helper文件保持原bytes。对应新配方需重新独审与全仓静态检查，不能沿用003门禁直接运行。

### 默认模式R001失败后的独立资源

2026-12-03，ready002经独审与全仓004后实际运行默认R001。首个注册请求返回201且前后状态完整，但最后一次证据文件原子替换遇Windows WinError5，采集以失败结束，source/runtime/recipe绑定未漂移。该次运行已新增一个合成用户、角色关系、激活双键及一封回环邮件；这些失败现场保持不动。相同账户在独立目录重复200次原子替换均成功，尚无证据确定外部锁原因，不修改业务或添加HTTP重试。

R002使用全新默认模式PG/Mongo `knowledge_hub_legacy_v9_pipeline_r002`、Rabbit vhost `legacy-v9-pipeline-r002`及56380 Redis DB4，必须逐项预检为空/不存在。原R001的库、vhost和Redis DB13保持。只停止本次R001的原Node/launcher以释放43127，再以新配置启动同一固定原构建；免审43128及其原计划资源不变。专属启动入口必须只接受新配置对应范围，不能放宽为任意数据库/端口。该最小测试资源变化先映射、再改配方、再独审/全静态，随后在新目录真实重采；R001不覆盖、不冒称通过。

先独审本映射，再编写/审查整链配方；全部相关无缓存静态与Node语法通过、source/SDK/recipe始末绑定后才原R。两模式原R成功后再RED→Python回放，限定成功不等于整版验收。

## Windows采证文件替换失败的最小处理映射

2026-12-03，ready003及全仓005通过后，默认R002实际成功：14身份、31管理、20文档请求、18条MQ、embedding/chat各3次、SMTP2封；原数据和配方完整保留。随后同配方的免审R001完成14身份、19管理和首个文档创建201及其三管线，第二个文档请求发送前checkpoint再次因`observed.json.part → observed.json`的WinError5中止。两次失败均不漂移，实际HTTP成功不冒充整个采集成功。

实际持锁进程未知。root在独立合成文件上使用Win32 `CreateFileW`验证：读取目标文件并允许共享读写但不允许共享删除时，`Path.replace`稳定得到WinError5；同样锁源文件得到WinError32；关闭句柄后替换成功。这证明可重现的文件共享机制，不能据此声称发现了现场锁持有者。微软[文件移动与替换说明](https://learn.microsoft.com/en-us/windows/win32/fileio/moving-and-replacing-files)要求已打开的目标文件具有适用共享权限；Python[os.replace说明](https://docs.python.org/3.12/library/os.html#os.replace)也明确替换受文件权限约束。纯诊断保存在`.local/v9-win32-replace-lock-probe-001/result.json`，不修改安全软件或系统设置。

| 层次 | 旧配方与失败 | 最小处理及验证边界 |
| --- | --- | --- |
| 采证文件I/O | 每个checkpoint已完整写入`.part`，一次替换失败立即中止采集 | 仅Windows `winerror`为5或32时，在总计不超过1秒的有限等待中再次尝试替换**同一个完整临时文件**；每次失败追加时间/错误/尝试数诊断。其他平台、其他错误立即抛出；永久锁到界限仍失败并保留临时文件及原始错误。最终写盘错误不能覆盖已存在的业务主错误 |
| 真实业务调用 | 注册、赋权、文档请求及MQ可能已产生副作用 | 完全不重复HTTP、SQL、Redis、MQ或SMTP操作；不改生产代码、原超时、原业务失败及部分保存。有限等待只发生在采证脚本本地替换调用内，不是原服务重试策略 |
| 测试证据 | 之前200次无锁替换成功不能证明实际无锁 | 先真实持有目标句柄观察原实现RED，再受控释放验证GREEN；持续持锁、非目标错误及主/次错误均测试。保存默认R002成功和两次失败的全部原recipe，再独审新recipe与全仓静态，重新实际采集两模式 |

下一次默认R003使用PG/Mongo `knowledge_hub_legacy_v9_pipeline_r003`、vhost `legacy-v9-pipeline-r003`和56380 Redis DB5；免审R002使用PG/Mongo `knowledge_hub_legacy_v9_pipeline_no_review_r002`、vhost `legacy-v9-pipeline-no-review-r002`和Redis DB6。均须先证明空或不存在；旧数据库、vhost、Redis4/13/14及SMTP保留。只停止已核所属的43127/43128 Node，再完成其旧launcher后检，才修改资源白名单与配方。

免审失败后ES59202/原Neo57687的本轮文档状态须完整归档，并依据失败记录中的确切自有documentId清理，随后只读确认空预检；不清旧ES59200，不删数据库或数据卷，不能证明归属则不删除。归档在保留原产物bytes之外补充启动、SDK4307明细与进程provenance/外层manifest，使公开仓库可复核来源；不得收录父进程全环境或真实凭据。

## 正式CLI承接

候选0.9.0 CLI使用新独占PG/Mongo/vhost/bucket/Redis和回环端口，执行0005 upgrade/down/up、Mongo索引初始化两次、v1恢复命令两次、真实TCP的新身份/权限/团队与文档默认链及TXT上传。收录62个业务OpenAPI操作并核HTTP实际可达性；工程OpenAPI不冒称原接口。

生产、迁移、实际比较器、输入和启动命令文件在startup/ready/ending绑定；任何绑定文件变化都须真实重跑，不仅更新hash。正常关闭自有进程并保存退出代码/实际日志，不能把强杀当优雅关闭。正式CLI002已实际通过，详见[正式CLI报告](cli-verification.md)：429绑定三时刻一致，72实际HTTP、7管理命令、37byte TXT/RustFS及正常关闭；两模式原链路与Python回放的限定验证已完成，实现完整Linux8076项/0skip及双平台包也已通过；最终资料CI和PR集成按验收门禁继续。本表不是部署声明。


## 实际完成补记（2026-12-03）

ready004及全仓006之后，默认003实际14auth+31管理+20文档HTTP/18MQ，免审002实际14auth+31管理+16steps（14HTTP+2消息重放）/35MQ；模型请求/响应分别3+3、6+6，SMTP各2。每模式两条本地replace诊断均恢复，无业务重发。155个原档案及完整provenance已封存，C独审C0/I0/M0；旧default002成功、两失败原现场和recipe均保留。ready004绑定的本表原bytes另存`.local/v9-pipeline-mapping-ready004.md`，本补记只更新已执行结果，不把新文案冒称原采集输入。

Python helper按身份、全状态、主编排职责协作；真实E2E两模式与原证据回归共3pass/0skip/48.49秒，A独立3pass/44.77秒、160输入始末相同。首次免审回放发现两条非HTTP消息重放没有request，已按真实shape仅跳过密码输入提取并保留全部前后状态，50纯回归及独审通过。比较器另按原24h/10min有效期和固定seed bcrypt补严核验，没有修改生产、原行为或旧helpers。正式CLI另验证实际TCP、RustFS及管理命令；上述ASGI整链不是正式CLI或完整suite结果。
