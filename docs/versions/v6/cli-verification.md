# v6 正式CLI与审核全链路验证

2026-12-02，**当前CLI002已通过，证据独审C0/I0/M0；CLI001历史成功及独审记录保留**。真正运行`python -m knowledge_hub.main --env-file <本次合成env>`，经真实TCP发送请求，未使用ASGITransport或注入fake store。整版验收状态见[验收记录](acceptance.md)。

## CLI002：当前比较器的正式验证

完整002暴露的索引保留比较问题按[映射](pipeline-verification-mapping.md)最小修正：只排除hit顶层查询评分，
所有实际存储字段/时间/ID/版本与Graph仍严格。该比较器包含在运行源码指纹里，因此重新执行CLI，
没有拿001旧指纹证明新比较器。生产代码、原采证与旧v5通用helper未改。

- 证据：`.local/v6-cli-20261202_022804_e3cf5f`，日志`.local/v6-cli-run-002.log`，harness原样。
- 新PG/Mongo库`knowledge_hub_fastapi_v6_cli_20261202_022804_e3cf5f`；新Rabbit vhost/RustFS bucket `kh-v6-cli-20261202-022804-e3cf5f`。
- 实际2026-12-02T02:28:04.797680Z至02:28:38.351659Z。服务38125，合成Embedding3275/Chat3276。
- 143文件启动/ready/结束指纹一致：`e8a13c092b791fbf38aa04dd54721cf2b02b1d5277a10d6b51bd24325b47d67d`，含修改后的比较器。
- 25HTTP/19原步骤/18消息、16项OpenAPI、七管理命令exit0、3Embedding+3Chat、六存储及5条completed操作行通过。三个队列各6ack，ready/unacked0。
- 上传37bytes仍留1对象，SHA与001相同；key `documents/2026/12/02/cli-v6-f6f2e973-5817-4fef-82c8-c957b65fb1e7.txt`。Graph最终0，仅清理本次ES IDs，数据库/对象/证据保留。
- 正常Application shutdown complete，无强杀，Windows launcher exit3。自有launcher78916/runtime70632/Embedding11296/Chat77420及三端口结束已由独立审计再次核验。

旧失败测试ID386340324353511424的4图节点/1chunk已在运行前完整归档并按精确自有ID清理；
没有清理其他索引/数据，私有评分诊断索引另行保留。原19步HTTP仍含raw bytes/hash，额外6条只记parsed body。
新比较器真实两配置与12单测联合15passed/14.46秒、限定独审C0/I0/M0；完整003及Linux CI另行验收。

CLI002独审 `.local/v6-cli-002-independent-review.md` PASS：13个artifact、143文件三时刻与current、双库2软删文档/4已处理审核/5completed操作行、S3直接GET与进程端口均独立复核。001证据未覆盖；全套与CI另计。

## CLI001历史实例与指纹

证据目录`.local/v6-cli-20261202_013848_412b36`，harness `.local/v6-cli-run.py`，总日志`.local/v6-cli-run-001.log`。新PG/Mongo库`knowledge_hub_fastapi_v6_cli_20261202_013848_412b36`，新Rabbit vhost与RustFS bucket均`kh-v6-cli-20261202-013848-412b36`，全部创建前核不存在/为空。复用专用PG55432、Mongo57017、RustFS59000、Rabbit55672/admin55673、ES59201、Neo4j57688；原侧实例与原项目volumes不动。

服务38125，合成Embedding2193/Chat2194，worker936；清除继承的Settings环境键后使用显式合成env，模型仅回环。运行项目元数据0.6.0、Python3.12，锁定90包；Neo4j固定镜像与实际server版本沿用v5隔离环境，不宣称它是历史生产部署。

143个生产/迁移/配置/管理脚本/比较器文件启动前、ready后、结束时逐SHA256相同；汇总指纹`3643976844b6b0ec6cb91349188cdaf0f5c244707d5a706d8fd31df28babe210`。启动源码zip、三份源清单、Git状态与patch、运行依赖版本和完整artifact manifest保留。运行时HEAD仍为先行映射0d7de57，实现未提交，不能以该SHA替代143文件指纹。

## 结果

| 范围 | 实际结果 |
| --- | --- |
| 七运维CLI | 新空库upgrade head→downgrade base→upgrade head；Mongo索引初始化两次；恢复前后两次全0，七次exit0 |
| 正式API | OpenAPI精确16业务操作，docs可读；业务HTTP25条均符合预期，包括原400/404而非全为成功 |
| 审核完整链 | 默认开审19步逐步对照固定原003；提审/驳回/批准/正文修改/再提审/归档绕过/存草稿/待审删除/孤立审核先存后404/历史/计数 |
| 六存储 | 每步SQL文档/审核、Mongo、MQ、双ES、Neo4j真实核验；时间与API字段对应，无消息步骤索引完整保持 |
| 消息与消费 | 18条原三路消息；UUID/ID/type/routing/headers/body比较；三个主队列各6ack，ready/unacked均0 |
| 模型 | 3次Embedding、3次Chat，Chat完整请求body等于原默认3条且均200；免审失败marker由独立两配置E2E覆盖 |
| 上传 | 合成TXT37bytes，S3直接GET逐字节一致；上传创建Draft、删除零MQ，对象仍保留1个 |
| 最终库 | 2条文档均软删（原审核文档状态3、上传文档0）；审核独立保存原语义保留；5条CRUD journal均completed，恢复全0 |
| 索引清理 | 图0节点，只清理本次自有ES ID；保留库/vhost/bucket与原始证据，无卷删除 |
| 正常关闭 | 日志Application shutdown complete，无强杀；Windows launcher exit3，不能写成exit0 |
| 进程端口 | 自有launcher60180/runtime78464/Embedding35252/Chat82460及三端口已结束；共享端口仍监听 |

对象SHA256 `70198c4cc5544bb9610fcbba07efaa802c3d063362cfd79074335fec016ecbdc`。默认003原记录SHA `40ca6a6ee2f7811c5b7738f9c6cabad13675db8bd5e4c406285ad7314b35b608`；[完整链路采证映射](pipeline-verification-mapping.md)解释原002/003与旧配方保留关系。

新003两模式正式CLI前已再次真实回放：`tests/e2e/test_v6_pipeline_e2e.py` **3passed/12.07秒**，`.local/v6-pipeline-python-003.log`。这与CLI证据相互补充，不等于已经跑过全仓套件或最终Linux CI。降级演练只针对新空库，不可对已有业务库照搬。

独立审计 `.local/v6-cli-independent-review.md` 已核13个artifact hash、143个三时刻与当前源码指纹、16项操作/7管理命令/全部消息和行、4PID/3端口退出与保留对象。原19步HTTP保留raw bytes/hash；额外6个上传/清理HTTP只记录parsed body，审计不将其称为全25条raw记录。
