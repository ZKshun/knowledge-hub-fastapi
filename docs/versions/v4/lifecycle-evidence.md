# v4 生命周期原证据与资源适配

2026-12-01。映射先行提交 `d355729e9af9d41a923b8bb6f02193ad0e3989d6` 后运行固定原 v4 `3199525bd11e7ea78de1c20217bb0b2ebab44420`。本页补充 [R4.6 映射](source-mapping.md) 的运行依据，先于 Python 装配变更。

## 原观测

[采集器](../../../scripts/legacy_v4/lifecycle_capture.cjs) 加载固定构建的真实 Nest AppModule，连接专用 PostgreSQL/MongoDB，使用受控回环 ES HTTP。RabbitMQ/RustFS 在本探针中关闭，构造注册及 hook 仍由原类执行；普通原 HTTP3105 服务另外使用真实 Rabbit 两队列。包装器只记录原 hook 的进入/完成并委托原方法，不修改原源码/编译产物。运行前后 46 源/112 编译文件指纹均验证。

[原始观测](../../../tests/fixtures/contracts/v4/lifecycle/observed.json) 含四个场景与实际请求字节；[来源指纹](../../../tests/fixtures/contracts/v4/lifecycle/source-build.json) 同时保存 Git blob 与导出换行字节的 hash。仅最后日志 indexedAt 是自然运行时刻，不把该探针当作所有网络调度的穷尽证明。

| 场景 | Vector / Search可用 | ES结果 |
| --- | --- | --- |
| both-ready | true / true | 两个health、各自HEAD、RAG delete_by_query、Search单条PUT |
| vector-unavailable | false / true | kh_chunk HEAD500；仅Search后续PUT |
| search-unavailable | true / false | kh_document HEAD500；仅RAG后续delete_by_query |
| disabled | false / false | 无ES请求 |

四次都有：构造注册RAG→Search→app created→Rabbit init→Storage init→Vector与Search都进入初始化→两者完成→ready。Vector/Search在同一模块由Nest `Promise.all`调度，不能串行等待一方结束才启动另一方。销毁是两ES hook都进入并完成之后才进入Rabbit销毁；两ES完成顺序随场景不同，不固定其微观顺序。

## Python拟实施与RED

`PipelineRuntime` 持有独立 `search`，orchestrator注入第五个Search端口；`initialize_indexes()`按Vector→Search调度并等待两初始化。lifespan在此完成前不暴露ready。`close()`先并发关闭两ES，再Rabbit，最后释放Embedding连接；原v3关闭断言因本版真实hook证据更新，历史v3 golden不改。

Python异步资源适配继续沿已验收规则：启动中断时取消并等待尚未完成的初始化，再关闭已拥有client；关闭某资源抛错也继续释放其余已拥有资源。此为资源释放边界，不加入联网重试、索引恢复或新业务结果，也不声称原Nest异常退出时所有资源清理完全相同。

首次限定RED：`tests/unit/pipeline/test_v4_lifecycle.py::test_runtime_owns_independent_search_client`，1 failed，断言真实缺少独立Search实例；不是导入/环境失败。实现后生命周期及证据绑定11 passed；真实v3/v4 E2E联合2 passed、7.31秒。独立审查复跑两组13 passed、0 skipped、7.68秒，并以额外三项故障探针确认初始化取消、单路初始化失败、单路关闭失败时两ES→Rabbit→Embedding释放；Ruff/mypy通过。首次联合GREEN尝试曾因并行MQ常量尚未落盘而collection失败，接口齐备后才取得以上结果。整版全套、正式CLI和最终CI尚未完成，不能从这些限定结果推定验收。
