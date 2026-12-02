# v7 正式CLI验证

映射先于配方与执行。2026-12-02正式CLI首次执行exit0，下面记录实际结果；独立运行证据复核C0/I0/M0，实现完整Linux验收已通过，最终资料CI与PR集成待完成。固定原v7与完整链路证据见[映射](pipeline-verification-mapping.md)。这是移植不是重写，不顺便优化。

沿已接受v6正式TCP配方在`.local/v7-cli-run.py`建立独立v7采集：新PG/Mongo数据库、Rabbit vhost、RustFS bucket和bind验证端口，所有模型回环；只清本轮生成文档ID的ES记录，不清其他项目/卷。迁移up/down/up、Mongo索引两次及空恢复两次共7管理调用，正式`python -m knowledge_hub.main --env-file`启动/关闭保持。

与v6差别：包/API版本0.7.0、0003身份迁移；OpenAPI五个auth入口；原默认20文档步骤及6auth步骤通过实际TCP（JWT/HMAC、三身份表/操作者严格比较器复用已验证v7）；补上传TXT与RustFS原bytes、授权读取/删除和附件保留；无Bearer请求401及USER审批403由同链验证。上传后续请求从本次真实登录取得Bearer，不伪造身份。原18消息、3次embedding/3次chat及三主队列消费数保持。

启动/ready/结束/current全部生产Python、迁移、锁、配置、实际比较器、模型stub与本配方hash需相同；原JSON/HTTP响应bytes、认证与最终三表、双库/MQ/ES/图/S3证据保存。任一绑定文件变化则重新正式验证，不只修改hash。合成账号/令牌仅本地可用，不能调用付费模型。

## 实际结果

- 配方`.local/v7-cli-run.py`，原始输出目录`.local/v7-cli-20261202_042829_74be09/`，主记录`evidence.json`、原文件hash列表`manifest.json`、执行日志`.local/v7-cli-run-001.log`。实际2026-12-02 04:28:29–04:29:18 UTC，harness exit0/PASS。
- 数据库`knowledge_hub_fastapi_v7_cli_20261202_042829_74be09`，Rabbit vhost与RustFS bucket均`kh-v7-cli-20261202-042829-74be09`；正式HTTP38127，worker937。源模板原版本与账号输入不变，只生成本次资源名。
- 共32记录HTTP：6身份操作、20文档流程步骤、TXT上传/详情/两次不存在查询/删除/列表6次。另启动OpenAPI/docs/匿名401探针独立断言；21项业务操作的OpenAPI集合精确验证。
- 其中6身份+20流程的26响应保存raw body/base64/SHA；6次补充上传/读取/删除/列表记录JSON，没有冒称保存全部32响应原bytes。
- 原18消息，Search/RAG/KG各6次ACK、三主队列剩余0；3次embedding和3次chat与原请求逐项一致。两篇文档最终soft-deleted，Mongo/PG关联和审核行逐步匹配，图节点0，本轮ES残留按精确ID清理后0；TXT的S3原bytes/hash一致且删除文档后对象仍保留。
- 7条管理调用全部exit0：Alembic up/down/up、两次Mongo索引、两次恢复（completed/compensated/failed均0）。另外3次Git只读元数据调用不算管理命令。
- 168个实际依赖/输入指纹，startup/ready/ending均`d70425f96b9b1ae081e6f741f5580e273db7bef1112d1b2e8d1d7900871b0bb2`。预审发现缺5个间接比较器/原输入，正式运行前补齐；另原JSON初读bytes与每次fingerprint重新读取必须一致。配方独审C0/I0/M0，报告`.local/v7-cli-recipe-review.md`。
- 应用0.7.0，FastAPI0.162.0/Uvicorn0.54.0；bcrypt5.0.0/PyJWT2.15.1/cryptography50.0.2/asn1crypto1.5.1。全部模型回环，实际runtime版本完整存于记录。
- 自有launcher76304/runtime65208、provider82576/chat81644均停止；三自有端口无监听，共享原HTTP/存储/模型监听保留。Windows CTRL_BREAK后server返回3，日志完整出现`Application shutdown complete`与`Finished server process`，没有forcedShutdown；这里不把子进程返回码3描述成0。库/vhost/bucket和对象证据保留，不执行down -v。

本轮CLI仅覆盖默认审核模式；精确false由两种配置真实E2E覆盖。当前hash独立复核及完整门禁结果另写[验收](acceptance.md)，不能由该限定CLI替代全部权限/并发/故障测试。

独立复核`.local/v7-cli-independent-review.md`：13产物hash、168当前/ZIP/三时刻源指纹全部匹配；离线重放6身份/20流程/18消息与固定原一致；真实只读再核三身份表、4审核记录、2软删PG文档/2Mongo正文、37byte对象、三队列各ack6/ready0/unacked0、本轮ES/图0、自有4PID消失及3端口关闭。只读复核未重新执行业务，没有修改现有证据。当前source审计`.local/v7-cli-current-source-audit.json`同一digest；后续绑定代码变化需重新验证。
