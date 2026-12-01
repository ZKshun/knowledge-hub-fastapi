# v5 GraphBuild / Neo4j 实施与验证

2026-12-01；先行映射提交为`905be97f45cdc2552dd7c2e55e8b645baf717471`，固定原版为
`bb867d5e75d1c62d0d25243dd2f636492663b0fa`。本报告仅覆盖Graph scope，整版装配、全套、CLI、
CI与合并由根统一验收。**这是移植不是重写，不顺便优化；先映射再代码，不确定先查原版。**

## 原需求如何落实

实现位于`modules/pipeline/graph_build.py`，公开`GraphBuildService`签名与
[先行映射](graph-mapping.md)保持一致。GraphBuilder仅供编排器调用batch/delete；具体服务还
公开逐篇build返回实体循环计数，初始化/关闭由应用拥有。

每篇正文进入后，driver不可用或空正文保持原旧图；其余先用一个session执行Q1文档/块删除
和Q2全局孤儿实体删除并关闭，再创建build session。Q3文档成功后才转换publishTime并分块。
每块先Q4写块与HAS_CHUNK，随后抽取；只捕获这一调用错误并用空结果继续。Q5实体、Q6MENTIONS、
Q7RELATED_TO顺序写入，数据库写错向外抛，batch捕获当前篇普通错误后继续下一篇。

没有整篇事务、批量UNWIND、应用锁、约束、去重、补偿、自动重建或任务表。Q5别名只在CREATE
设置；Q7仅按有向端点和RELATED_TO合并，已有relation不改，weight更新。两处应用ISO时钟与
Q7 Neo4j `datetime()`分开。空非Date/falsy publishTime传null，真实转换失败在Q3之后抛。

技术边界在`integrations/neo4j/client.py`和`uri.py`。根统一安装锁定`neo4j==6.2.0`；不需要
生产Node。每次`run`后显式`consume`对齐Node await Result完成点，不使用managed事务。
默认的一次幂等RUN错误重试保留；PULL错误与普通业务失败不增加重试。JS number仅在Bolt参数
边界转FLOAT，bool不变；undefined对象键省略、数组元素转null。URI处理仅移植固定SDK的寻址/
query校验边界，保留原构造错误和大小写，不用Python更严格规则提前拒绝。

## 固定原证据与RED

[归档说明](../../../tests/fixtures/contracts/v5/graph/README.md)列出脚本、实际环境与记录边界。
所有正式输出都有source/compiled/recipe/hash绑定；原始失败采集也保留，没有改写原记录。

| 证据 | 实际内容 | RED→GREEN |
| --- | --- | --- |
| calls | 51原Graph服务调用：七query字节、参数、日志、会话、Q1–Q7失败、close覆盖错误、空/坏正文日期、batch继续 | 先保存import未实现诊断，再用无行为接口脚手架执行真正断言：51failed/1hash passed，normal实体数0≠原2；实现后52passed |
| driver-bolt | 六真实TCP场景：RUN一次重试/两次失败上限、非幂等/PULL/断链、summary先于await结束 | Python同协议故障端点6passed；无伪造Neo4j服务器故障声明 |
| real | 十步真实图库操作：孤儿删除、共享实体、重建别名/关系保留、空正文保留、坏日期后的文档、抽取失败后的块、删除收尾 | 相同snapshot通过；7种参数类型和另一session提交可见通过 |
| config/uri | 实际SDK默认、认证失败降级、18 URI构造/解析/query结果 | 修正测试自身IPv6/routing地址读取后，14行为RED/11GREEN；局部URI适配后25driver tests GREEN |
| Python资源边界 | 取消发生于Q4之后、抽取等待中，batch不吞CancelledError，build session关闭且不报成功 | 单独取消回归通过；不声称Node有同一取消API |

原调用probe最初误替换CommonJS顶层driver，未命中原default导出；其原字节留作失败历史。
修正probe增加normal实际Q7断言后重新采集，正式calls仅使用有效结果。原应用未被修改。

## 已执行验证

原环境：Node22.23.2、pnpm12.5.1、Node driver/core/bolt-connection6.2.0。真实原57687与
Python57688为同不可变镜像的独立新卷，Neo4j/APOC2026.08.1。所有模型/文档/凭据为合成值；
没有读取实际.env或个人PDF。应用钟固定，关系数据库时间仍使用服务端真实值。

```powershell
$env:KH_RUN_GRAPH_NEO4J_TESTS='1'
$env:COVERAGE_FILE='.local/.coverage-v5-graph'
uv run --locked pytest tests/unit/pipeline/test_v5_graph_build.py tests/unit/pipeline/test_v5_graph_driver.py tests/integration/pipeline/test_v5_graph_neo4j.py --cov=knowledge_hub.modules.pipeline.graph_build --cov=knowledge_hub.integrations.neo4j --cov-report=term-missing --cov-fail-under=85
```

本机实际以同一已锁venv执行以上pytest参数：**80 passed / 0 skipped，4.24秒，97.73%**，
日志`.local/v5-graph-final-001.log`。范围Ruff format/check与strict mypy四个生产文件通过。
不使用默认`.coverage`与根全套竞争。未执行整仓全套、CLI、Linux CI；不能据此宣称v5完成。

## 审查与边界

独立首审为C0/I0/M1，M1的限定修正如下，等待独立复核关闭。根已接线共享models/config/app，相关文件不由本scope改写；初始化三资源并发、
消费者全链路和不触发边界由根/C专题验证。源DELETE的全局孤儿清理保留，真实测试须使用隔离库。

受控Q1–Q7故障trace证明应用传播/close顺序，真实库证明列出的持久化结果；两者不能混称七种
真实服务器故障。未穷尽路由集群/TLS/DNS/服务器故障消息、每种非法URI、所有并发消息交错。
真实输入时间经既有PG reader提供datetime；已采直接Date/ISO/null/empty/invalid路径，不声称
实现了浏览器Date.parse的全部非标准字符串。后续若发现可达差异，应先补固定原证据再限定修正。

## 独审M1：断链日志修正与冻结

原已归档的`drop_run`在Q1 RUN后收到TCP EOF，Node驱动抛出`Connection was closed by server`；
Python驱动原样传播含连接地址的read-defunct文本。首审确认这会改变batch失败日志，旧测试曾跳过
该场景message断言。先核固定Node socket `end`分支与Python6.2 `recv(0)`异常链，再追加映射及
`graph_drop_capture.cjs`正式补证：未改编译原Graph服务连接合成Bolt peer，观测一条RUN、batch正常
返回和原失败日志。新`drop-batch.json`及manifest独立归档，既有六组原记录不改。

严格driver message断言和新batch log断言先得到**2 failed / 24 passed**（1.23秒，
`.local/v5-graph-m1-red.log`）。最小适配仅在`GraphSession.run`识别精确
`ServiceUnavailable`、直接`OSError("No data")`原因及read-defunct前缀，改为源消息；
非此形状原异常原样传播。五项保护断言覆盖不同原因、write-defunct、无原因、SessionExpired
及IncompleteCommit，不改retry次数、consume、close或应用catch。

修后两个unit文件实际**84 passed / 0 skipped / 2.14秒 / 97.44%**，
`.local/v5-graph-m1-green.log`，独立coverage文件`.local/.coverage-v5-graph-m1`。
Ruff三文件format/check、strict mypy三个Neo4j适配文件通过。此次只用合成TCP，没有重跑真实图库
或整仓全套。原PULL计数因peer读到帧的关闭时点存在差异，仍仅豁免该计数；message/RUN数均严格。
生产和测试现已冻结，交独立审查者限定复核M1；本段不宣称整版验收或CI通过。
