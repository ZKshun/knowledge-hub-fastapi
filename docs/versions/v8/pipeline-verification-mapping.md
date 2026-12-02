# v8 邮箱身份贯穿真实三管线的验证映射

先映射再新增配方；固定原7c36ac86，Python起点bad3e047，映射先行提交2a982086。移植不是重写，不修原缺陷，不增加业务补偿/重试。

| 原入口/行为 | 新原R配方 | Python验证 |
| --- | --- | --- |
| 开启邮件验证，带合成邮箱注册→实际Redis双键→实际回环SMTP→GET激活→登录/me/refresh | 新pipeline_identity沿v7原六身份步骤增加激活；只从本轮专属Redis读动态token，不使用Python业务实现生成期望 | 请求返回与PG用户verified/status、双键消耗、实际邮件接收与token对应 |
| 发验证码→Redis/SMTP→重置密码→新密码登录→logout→旧Bearer仍可me/旧refresh仍可刷新 | 同一作者、独立Redis DB，动态code从实际Redis只读；原raw响应/调用时间完整保留 | 明确绑定动态token/code及bcrypt盐，验证新旧密码/旧token语义，不整块忽略身份 |
| 此作者创建/修改→USER审批403→REVIEWER审批→三条真实管线 | 沿v7固定20默认文档步骤/16免审步骤，新原v8全资源运行；原6/18和35消息实际数为准 | 同PG/Mongo/Rabbit/ES/Neo4j及真实Bearer，所有actor/消息/索引/图逐项比较 |
| 配置/资源 | 原HTTP候选43122/43123、worker55/56，knowledge_hub_legacy_v8_pipeline及_no_review，Rabbit legacy-v8-pipeline及-no-review；Redis13/14固定owner，SMTP仍58108 | Python新schema/vhost，Redis15固定owner+本轮随机邮箱，SMTP每测port0；按生成ID清理ES，不能flushdb或删共享卷 |
| CLI | 稳定后新CLI资源与0.8.0，0004上下迁移/Mongo/recovery/真实HTTP完整链及TXT上传 | 生产/比较器/输入脚本启动-ready-结束hash一致；源码变动须真实重跑 |

root独占新增scripts/legacy_v8/pipeline_{launch,identity,capture}.py与pipeline_redis_owner.cjs，旧v7配方和golden不改。新collector全部格式/lint/mypy和配方始末SHA门禁后才启动/采R；原失败输出保留。SMTP合成，模型回环，源图/ES采集串行，不与其他本项目写任务并行。

本表创建时尚未新增配方、启动两新服务或运行此v8整链；各scope已归档原证据不代替本表实际结果。

## 2026-12-02 配方审查与未运行状态

三新Python与专属Redis helper已准备，局部Ruff/mypy/Node语法及43122/43123真实bind通过；尚未启动两原服务或运行整链。A预审C0/I2/M1：继承的文档捕获只在完整成功后保存步骤，且配方仅结束时计算hash，新增SMTP仅收raw但未绑定作者/动态值。root以三项明确失败探针RED后修复：documentAttempts网络前登记，raw/status/JSON/已知ID和失败阶段提前保存；始末recipeHash全量比较，变化仍先写raw；邮件按本轮recipient精确筛选，要求两个subject和plain/html都含本轮Redis完整activationURL/code，其他mail只归档。当前9个无网络探针通过1.08秒，三配方静态通过，A限定复核与统一全仓原R前门禁待做。

根四配方SHA清单`.local/v8-pipeline-recipe-review-fix-hashes.json`；原I1三个RED与后续GREEN均保留。原整链将分别产生14个身份步骤（含一次预期401）及20/16文档步骤；18/35消息是v7对应流程计数，v8必须按实际结果记录。

## 2026-12-02 原整链与首轮 Python 回放

A配方限定复核C0/I0/M0、9pass后，统一013门禁Ruff627文件格式/lint、mypy252、Node语法及所有配方始末SHA均通过，才启动原43122/43123。两个原采集均成功：默认14身份/20文档步骤/18消息/2SMTP；免审14身份/16文档步骤/35消息/2SMTP。每条身份链包含预期旧密码401、实际Redis激活和重置code读取，结束三键均消耗，邮件收件人/subject/plain/html与真实值绑定通过。原raw与3/6条回环chat请求字节精确保存于[fixture manifest](../../../tests/fixtures/contracts/v8/pipeline/manifest.json)。

Python新`tests/support/v8_pipeline.py`完整比较21身份列、最终新密码bcrypt、JWT签名/claims/时间窗、明确保留重置前refresh签发的Bearer贯穿文档链；激活token与验证码仅在实际Redis读取并验证形状/双键后建立对应。真实SMTP两封MIME结构/编码、收件人和正文在动态值映射后比较，不忽略整块邮件。新增`tests/e2e/test_v8_pipeline_e2e.py`复用既有严格MQ/三索引/图比较器，专属Redis15仅空库claim并按owner删除本轮keys，SMTP为port0。第一轮限定**3pass/0skip/28.28秒**（含证据hash），日志`.local/v8-pipeline-python-001.log`；不代表全suite或CLI。随后仅抽取同一辅助函数以通过复杂度lint，待独审和后续验证。


### 独立回放发现的时钟测量边界

A独立001为1失败/2通过/40.21秒，默认模式在app启动前Rabbit管理PUT超时，原日志保留，未改生产超时；免审与provenance通过。仅默认002到submit后失败：review.created_at=07:00:08.634100Z，比主机请求开始早24.667ms。后续真实PG/主机8采样约-0.609～+2.248ms，不能断言已确定当刻瞬时时钟根因。明确源码事实是原@CreateDateColumn/DDL NOW及PythonReviewRow.server_default(now())使用数据库时钟；文档save_metadata的updated_at在状态操作也由PG CURRENT_TIMESTAMP生成，而reviewed_at/publish_time/CRUD时间使用主机Clock。

先修验证映射：仅v8比较器在每个文档步骤前/后真实读取同PG clock_timestamp，review.created_at及状态操作的document.updated_at用此数据库窗口，其余仍主机窗口。原值未变仍须完全相等，原响应仍对实际存储毫秒时间；不扩大既有2ms、不改旧v6/v7 helper、不改任何生产时钟。用显式独立时钟回归证明数据库字段可通过、主机字段错位/既有日期变化仍拒绝，再实际两模式复核。
