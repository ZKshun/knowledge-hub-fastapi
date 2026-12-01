# v5 生命周期与隔离运行依据

2026-12-01。映射提交 `905be97f45cdc2552dd7c2e55e8b645baf717471` 已推送，草稿[PR10](https://github.com/ZKshun/knowledge-hub-fastapi/pull/10)以Closes #9关联。以下原观测先于Python装配实现，不代表完整v5已验收。

## 固定源与原Nest观测

固定原v5 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`：仅46源/配置文件导出，排除DS_Store/真实env/个人PDF/运行卷；原pnpm锁安装、Nest构建成功，121编译文件。Node22.23.2/pnpm12.5.1；三个无关构建脚本在副本显式关闭，与前版隔离方式一致。Git blob与CRLF导出hash分别保存。

[采集器](../../../scripts/legacy_v5/lifecycle_capture.cjs)加载真实原AppModule，连接专属PG/Mongo与Neo4j，ES由回环HTTP控制，Rabbit/RustFS关闭。包装器仅记录并调用原hook，不改源或dist；不执行图写入或模型请求。每场检查三注册、Graph可用状态和全部Graph/ES关闭后才关闭Rabbit，运行前后全部源/编译指纹相同。

[原观测](../../../tests/fixtures/contracts/v5/lifecycle/observed.json)与[来源清单](../../../tests/fixtures/contracts/v5/lifecycle/source-build.json)已归档。五场实际结果：

| 场景 | Vector/Search/Graph 可用 | Extraction 模型对象 |
| --- | --- | --- |
| all-ready | true/true/true | 已构造，未调用 |
| vector-unavailable | false/true/true | 同上 |
| search-unavailable | true/false/true | 同上 |
| graph-unavailable | true/true/false | 同上 |
| disabled | false/false/false | 仍已构造，未调用 |

三consumer构造注册RAG→Search→KG，随后app created；Rabbit init→Storage init→Vector/Search/Graph都开始初始化，全部完成后ready。三个index的init和destroy各自并发，微观完成顺序不固定；全部index销毁完成后才Rabbit销毁。Graph连接失败降级独立于两ES；禁用Graph不省略Extraction构造。

原启动器首次001因未设置项目PYTHONPATH在导入scripts时失败，未进入原服务；002显式PYTHONPATH后五场全部通过。两份运行日志保留.local，不能把001写成原服务失败。

## Python资源边界

PipelineRuntime新增Extractor与Graph，Graph注入orchestrator第六依赖；三index并发initialize/close，关闭index后Rabbit，再释放Extraction/Embedding HTTP资源。启动取消/失败时先取消并等待尚未完成的init，再继续关闭所有已拥有资源；单close失败不阻止剩余资源释放。这是沿既有Python资源适配，不增加业务重试/恢复，也不声称复刻原Nest所有异常退出调度。

首个有意义RED断言运行时缺少Graph，确实失败。随后限定8项初跑4pass/4fail，后四项在并行orchestrator第六参数尚未落盘时TypeError；不能把它归因于原版。接口齐备后新增取消用例，装配/关闭失败/取消及旧生命周期联合**31 passed、6.40秒**；相关Ruff通过。独立复核97配置与26生命周期联合123项、另5项启动回归通过；整版回归仍以验收记录为准。配置18项新增RED后与旧配置合计97项GREEN；测试只证明配置规则，不替代Graph/抽取运行。

## Neo4j 实际运行环境

源compose使用`neo4j:latest`，没有固定历史server版本。本轮复用已存在的官方镜像，明确固定为
`neo4j@sha256:d8f4c156caa3af76499134947deb11d13042e471d9733060449f2a01eb7a248e`；这不是对原历史部署版本的推断。

- 专用Compose `kh-fastapi-v5-graph-test`；原Bolt57687/HTTP57474、Python Bolt57688/HTTP57475，均只监听127.0.0.1，四个全新命名data/logs卷，不挂源volumes。
- 两实例真实`dbms.components()`均Neo4j Kernel **2026.08.1 community**，支持Cypher5/25；`apoc.version()`均**2026.08.1**。源APOC配置保留；七条业务查询没有APOC调用。
- [固定Compose](../../../deploy/compose.graph.test.yml)使用`NEO4J_PLUGINS`加载APOC，方法依据[Neo4j官方Docker插件文档](https://neo4j.com/docs/operations-manual/current/docker/plugins/)，具体版本来自上述实际容器查询。默认镜像内存配置沿用，未换生产参数。
- Node driver锁6.2.0；Python新锁neo4j6.2.0及其pytz2026.6依赖，uv总90包，其他原锁未升级。选择依据是固定Node源码和原Bolt故障证据，而非两个SDK版本号相同即可认为行为等价；run后的结果consume、仅RUN幂等错误一次驱动重试及Bolt数值由Graph专题验证。

图服务测试包含全局孤儿清理，必须隔离整个实例；Graph专题完成后已将数据面交根，根已顺序执行原全链路、PythonE2E及正式CLI；完整套件随后独占Python实例，不与另一测试同时清图。
