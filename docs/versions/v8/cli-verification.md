# v8 正式CLI验证

2026-12-02，候选0.8.0真实TCP验证已通过，整版Linux修复head339b226完整Linux CI已通过5279项/0skip/94.32%，最终资料CI5279项/0skip/94.29%通过，PR16已合并main752fe61f。固定原v8 7c36ac86，Python v8工作树从main bad3e047派生，先映射2a982086后实现。本记录不是部署声明。

## 执行与证据

正式运行`.local/v8-cli-run.py`，通过目录`.local/v8-cli-20261202_071416_2b7eab/`；2026-12-02 07:14:17–07:15:03 UTC，harness退出0。生产由`python -m knowledge_hub.main --env-file <本轮synthetic.env>`启动，管理命令用`uv run --locked --offline --no-sync --env-file <正斜杠路径>`，dotenv所有值带引号，仅回环合成凭证。

`evidence.json`记录40真实HTTP、20文档步骤、18消息、7管理命令（另3只读Git命令）、2封SMTP原bytes、3embedding及3chat请求；`manifest.json`/每份source.json/startup-source.zip保留实际指纹与输入原bytes。187个生产/迁移/实际比较器/合成provider/输入文件，startup-ready-ending摘要均为`dc919feeff26400e0ed927cac951c30549165048e2dc620c00be612883b3375a`，结束后再次逐文件比当前bytes全部相同。SDK版本写入evidence，不只绑定一个未实际调用的recipe。

## 真实闭环

| 发起与流转 | 验证结束状态 |
| --- | --- |
| 新空PG库→upgrade head→downgrade base→upgrade head | 实际0004连同0001–3上下迁移；未接管现有无版本业务表 |
| Mongo初始化两次→初次recovery | documentId唯一/删除索引存在；recovery completed/compensated/failed全0 |
| 正式进程→OpenAPI/docs/匿名documents | 0.8.0、41业务操作集合精确相同，docs200，匿名401 |
| 带邮箱注册→真实Redis双键→回环SMTP→激活→登录/me/refresh | 完整原14身份步骤语义/状态、21身份列、实际动态token和两封原邮件MIME正文对应 |
| send-code→真实Redis/SMTP→reset→旧密码401/新密码成功→logout→旧me/refresh | 无撤销；特意保留重置前Bearer继续后续文档链，三身份临时键均消耗 |
| 普通作者建草稿→USER审批拒绝→REVIEWER→发布/改稿/审核/删除 | 原20步骤逐PG/Mongo/review row、响应/actor、18rawAMQP交换机路由和消息逐项比较 |
| 三管线→ES文档/向量块与Neo4j→重复消息/失败provider/删除 | 与原默认模式3chat输入相同，3embedding请求；三个主队列各6ACK、无未确认/残留消息；最终图0 |
| 真实multipart TXT上传→GET正文→RustFS GET | 中文/emoji原bytes相同，草稿status0和三个reviewer actor相同，保留真实对象hash/size |
| 删除/404/分页/末次recovery | 两文档均deleted、列表0；原稿删除不新发消息；journal全completed、recovery三计数0 |
| 自有索引清理→停止自有进程 | 按本轮生成ID清理ES，Redis15 owner键确认后清本轮marker，SMTP/模型/HTTP自有端口无监听；共享服务端口仍在 |

## 隔离与保留资源

新PG/Mongo库`knowledge_hub_fastapi_v8_cli_20261202_071416_2b7eab`，Rabbit vhost与RustFS bucket为`kh-v8-cli-20261202-071416-2b7eab`；数据保留以便复核，不删除共享卷。PG55432/Mongo57017/RustFS59000/Rabbit55672和55673/ES59201/Neo4j57688/Redis56379均本项目测试服务。Redis DB15仅空库claim，完整结束只余owner且已删除；旧source DB13/14及原HTTP DB不动。模型与SMTP为本轮回环端口，不调用付费API或实际收件人。

Windows自有Uvicorn经CTRL_BREAK正常出现Application shutdown complete/Finished server process；进程exit3、harness0，未force kill。独立审阅另记验收，不把平台signal退出值冒记0。

## 失败保留与验证边界

- 001目录`.local/v8-cli-20261202_070559_682a37`：MAIL_FROM带空格未引号使uv dotenv拒整文件，首Alembic连默认localhost5432失败；harness默认GBK使stderr解码丢失。恢复诊断确证uv effective settings及PG55432正常，修dotenv值引号和subprocess UTF8，仅harness变更，未进入业务。
- 002目录`.local/v8-cli-20261202_071024_73ac46`：14身份成功后，ES只读GET等待超过原30秒；进程正常关闭/三时刻指纹一致，未改生产超时/断言。后续同ID404、ES health/search响应恢复，具体瞬时资源根因未确定。保留原失败并在不并行全unit时同代码完整重跑003通过，不把失败说成已通过。
- 两模式完整E2E及时间字段比较器另见[全链映射](pipeline-verification-mapping.md)；本正式CLI执行默认审核模式，免审由独立E2E覆盖。完整pytest/覆盖和Linux平台CI仍独立验收，不由本CLI替代。
