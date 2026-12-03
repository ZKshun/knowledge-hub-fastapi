# v9 正式CLI验证

2026-12-03，0.9.0真实TCP的CLI002已通过；实现精确提交Linux8076项与双平台包已通过，最终资料CI/PR集成见[验收](acceptance.md)。固定原v9 `64dedb2f442aed9d54b15da9877f34f38a256081`；Python分支v9从已验收main752fe61f派生，先行映射94c793a早于实现。本记录不是部署声明。

## 执行与绑定

实际运行`.local/v9-cli-run.py`，通过目录`.local/v9-cli-20261203_044951_297664/`；2026-12-03 04:49:51–04:51:21 UTC，harness退出0。应用使用`python -m knowledge_hub.main --env-file <synthetic.env>`，管理命令用`uv run --locked --offline --no-sync --env-file <正斜杠路径>`；dotenv所有值引号包裹，模型与SMTP仅回环合成。

`evidence.json`保存72次归档HTTP及每次原请求/响应bytes与十表PG、Mongo、Redis前后状态；其中65次为原完整流程（14身份、31管理、20文档），另7次为匿名检查和TXT上传收尾。另有7条管理命令及3条只读Git命令、18条AMQP消息、2封SMTP原bytes、3次embedding及3次chat实际请求与响应。

429个生产/迁移/实际比较器及依赖/模型脚本/输入/harness文件，startup、ready、ending摘要均为`68549d424cb226387c4b4726f3b9d0577e9804e8bb05b5d1e7407defbbeba965`。root逐一核当前bytes仍同、startup-source.zip完整429文件一致、外manifest20文件全部hash/size及72双向HTTP原bytes哈希一致。摘要见`.local/v9-cli-actual-002-root-summary.json`。运行时HEAD仍是映射94c793a加未提交实现，绑定依据为实际文件清单，不冒称已提交实现。

## 完整闭环

| 发起与流转 | 实际结束状态 |
| --- | --- |
| 新空PG库→upgrade head→downgrade base→upgrade head | 0001–0005实际上下迁移，5个新权限/团队表与原seed进入真实PG |
| Mongo初始化两次→初次recovery | 索引就绪；recovery completed/compensated/failed均0 |
| 正式进程→OpenAPI/docs/匿名documents | 0.9.0、62业务操作集合精确一致；docs200，匿名documents401 |
| 注册→Redis双键→回环SMTP→激活→登录/me/refresh→send-code/reset/logout | 原14身份步骤、动态JWT及邮件内容/两封MIME原bytes对应；旧token按原行为继续有效 |
| 管理员/审核员→权限CRUD与角色/用户赋权→团队及成员管理 | 原31操作及逐步十表/Redis/Mongo前后状态通过；保留Public团队树403、关联角色删除FK500、绑定权限删除400及raw true HTML |
| 普通作者草稿→审批拒绝→REVIEWER审核→发布/改稿/删除 | 原20文档步骤、review行/actor/响应与18rawAMQP消息逐项对应 |
| 三管线→ES文档/向量块与Neo4j→发布/替换/归档/删除 | 3 embedding+3 chat请求与响应核对；三个主队列各6 ACK，无ready/unacknowledged/redelivery残留；最终图0 |
| 真实multipart TXT上传→GET正文→RustFS GET | 中文/emoji原37bytes一致；对象SHA256 `40dbb37035ebe27f2ec96a20a5b18edce20d93c429885716baeb29a28a4339fe`，草稿status0及reviewer审计人一致 |
| 删除/404/分页→末次recovery | 两文档deleted=true、列表空；journal create2/update1/delete2全部completed，恢复三计数均0 |
| 按本轮ID清索引→关闭自有进程/Redis marker | 两文档ES结果均空，Redis临时业务键已消耗并释放owner；自有端口关闭，共享端口保持 |

## 隔离与关闭

新PG/Mongo库为`knowledge_hub_fastapi_v9_cli_20261203_044951_297664`，Rabbit vhost和RustFS bucket为`kh-v9-cli-20261203-044951-297664`。HTTP38129；PG55432/Mongo57017/RustFS59000/Rabbit55672及55673/ES59201/Neo4j57688/Redis56380 DB15均为任务隔离服务。Redis只在空库NX claim并按owner释放；旧source DB、旧ES59200及用户原卷未动。自有PG/Mongo/vhost/bucket及对象保留供复核。

Windows应用实际收到CTRL_BREAK，具备Shutting down、Waiting for application shutdown、Application shutdown complete、Finished server process四段日志，server exit3、harness0，无forced shutdown。合成辅助进程按原句柄停止，不能将其terminate描述为应用优雅关闭。模型launcher/runtime身份分别记录：embedding23384/24824、chat76804/88556；就绪文件与HTTP核对的是实际runtime。

## 失败保留与验证范围

- CLI001目录`.local/v9-cli-20261203_043845_48a3d7`：6管理+3Git命令完成，应用未启动/业务HTTP0。Windows Python启动器66276与实际模型63464不同，旧harness要求两PID相等，导致10秒就绪等待失败；startup=end `8b3a56a5ef53c0cd497ee2f0012ccf5831d58221c25c70b48c6e46b2708226de`，自有端口已关闭，共享端口保持，原失败资源与日志保留。
- 先保存`.local/v9-cli-provider-pid-mapping.md`再窄修：仅将fresh ready文件的正整runtime PID与完整HTTP就绪body匹配，并保留launcher存活、host/port/kind/log/recipe绑定。10秒、原model_server、全部业务代码与关闭逻辑不改。实际旧predicate RED003、新embedding/chat GREEN001均留证；32纯反例及root独立32复跑通过，root核7个关闭/错误/指纹函数AST不变，C0/I0/M0。早期两次model-only诊断清理错误单独保留，不当作完整CLI运行。
- 当前harness SHA为`7129bad9af0f1743d9da2730cd7128af37108f93e92b78bd7b4394fd7c3ff40b`；原94fdbc版本及失败目录未覆盖。
- 本CLI执行默认审核完整流程与真实上传；免审由原R与独立E2E覆盖。Windows首完整suite的历史测试装配遗漏、107限定修正验证及后续完整Linux CI分别见[验收](acceptance.md)，本CLI不替代整版测试和覆盖率。

独立C只读审查已关闭C0/I0/M0，报告`.local/v9-cli-002-independent-review.md/json`：再次核429当前输入、20manifest、65原请求及60,403个PG字段观察、130个Redis快照、最终八身份表、20步三管线和37byte对象raw。审查未重跑CLI或访问服务；观察核对数不是pytest测试数。
