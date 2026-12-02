# v7 认证贯穿发布、审核与三管线的采证映射

本表先于新增完整链路配方。固定Nest v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，映射先行提交48c65e96；这是移植不是重写，不顺便优化。身份与HTTP/actor/原语各自原R已归档，不能代替本表的真实完整副作用验证。

| 原业务/证据 | 原采证范围 | Python验证落点 |
| --- | --- | --- |
| register→login→me→refresh；新注册默认USER，审核人用原seed真实登录 | 新独占两配置库、合成用户名，原auth响应bytes/用户行与token完整保存；真实bcrypt与JWT，不注入假认证 | 用户ID/时间显式对应，issued token类型、签名、claims与响应秒数；不把token整块忽略 |
| JWT用户创建、PATCH操作人；未授权USER不能审核，REVIEWER执行审核 | 默认审核沿v6完整19步加入一次USER审批403，body移除原v7不接受的reviewer字段；身份来自请求Bearer | 每步HTTP/SQL/Mongo/review、author/createBy/updateBy/reviewer四类ID逐项对应，403无存储或消息变化 |
| 审核批准/Archived直发、正文保留索引、archive/save-draft/delete、孤立审核部分保存 | 同原步骤真实Rabbit三路/原ES+Neo4j，publisher非stub；保留53条预期消息关系，以实际计数为准 | 复用已验收索引/图/消息断言；存储状态投影仅沿v6已接受的hit顶层_score，raw照存 |
| 精确false的Published创建/PATCH、空文本/模型失败、显式审核、晚到Search重投 | 独立no-review库/vhost与auth上下文，v6未变消费者原消息重投逻辑保留 | 真实三管线结果和原失败行为，固定loopback模型；旧golden不改 |
| 运行和清理 | 新pipeline_launch.py候选43116/43117、worker47/48、新PG/Mongo/vhost，存在拒绝或精确owner重用；仅按本轮生成ID清ES残留 | Python独占schema/vhost；图与ES数据面串行协调；正式CLI另用新资源和启动/结束生产指纹 |

v7新recipe可以只读复用旧v5索引/图等待与v6保留状态比较，但manifest必须绑定实际全部文件；不改旧source捕获器/夹具。先全Ruff/mypy后采，修改recipe必须真实新输出重采。原auth记录和文档steps分开，以免把身份ID误当document ID读副作用；所有raw仍保留。

原使用三个seed账号不改hash/角色；注册的新作者用于新文档链，审核人用seed reviewer。显式DTO作者覆盖和实时删/禁用/撤角色已由HTTP原R证明，本链验证授权进入三存储副作用路径，不重复所有400/401矩阵。尚未创建本表的资源、采集或实现回放，下面实际结果待执行后追加。

采证前独审C0/I1/M1：认证后续失败会在赋值前丢失已有raw，且缺身份三表行。已经用无网络register成功→login500复现（.local/v7-pipeline-auth-failure-probe.json），尚未正式启动原服务。本次修正为外部可增量Authentication，网络调用前先存request，响应bytes先于JSON解析/raise保存，注册ID即时保留；finally写出已完成及失败记录。另加identityBefore/After三表全行快照，PG读取失败显式记error不冒充空状态。3保留测试RED→GREEN，包含JSON500、非JSON500和连接失败；修正后仍须限定复审及全静态gate再实际原R。

实际采证：上述问题经独立复审C0/I0/M0关闭，完整Ruff532/check、mypy215通过后启动新原43116/43117（worker47/48），默认20步骤/18消息、精确false16步骤/35消息，均exit0。原完整文件和原chat日志连续第24–26/27–32条原字节归档至`tests/fixtures/contracts/v7/pipeline/`，不改此前v6记录。原日志没有其他并发图任务；9次chat包含2次原模型失败400。

Python回放先使用原六个auth输入真实注册/登录/刷新，映射注册生成ID与token；独立HMAC校验token头、claims顺序/类型/期限/调用时间窗口，不整块忽略token。三张身份表before/after全部列比较，bcrypt随机salt只允许不同hash且必须原cost/前缀和实际明文验证；不变seed/日期逐列不变，新/变化日期限定执行区间。文档四actor列只映射这个注册ID，seed审核ID严格保留；三管线沿原v6比较器，仅在送入消息比较前投影已明确的actor ID，不修改归档。新测试`tests/e2e/test_v7_pipeline_e2e.py`和`tests/support/v7_pipeline.py`承接该映射。
