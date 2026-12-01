# v3 验收记录

- 日期：2026-12-01；状态：**merged，最终head43e401f的CI通过，PR6已合并、Issue5已关闭，main/v3远端与本地核验完成**。
- 分支：v3；先行映射已提交并推送 `cf7b5bf17ccc62c6fffa709ff15c1d87193cce09`，实现提交 `3361aef81a8a10af1abe853b953d271dbc39a054` 已推送并通过Linux CI；本次仅补验收记录，实际当前head以Git核验。
- 原版：NestJS `96707be645ed649dbf306b2c8585016dbb4f7ebc`。
- 起点：已验收 main `4470019085ff7a713eb7d89c6b75994b6db0c7a2`。
- 范围：[规格](spec.md)、[总映射](source-mapping.md)、[契约](../../contracts/v3.md)、[计划](../../superpowers/plans/2026-12-01-v3.md)、[学习讲义](implementation-flow-report.md)。
- 原则：**移植不是重写，不顺便优化；先映射后代码；不确定先查原项目。**

## 需求与实现对照

| 需求 | 入口、实现与副作用 | 失败与响应 | 证据和当前结果 |
| --- | --- | --- | --- |
| 发布草稿/重复发布 | PUT `/documents/{id}/publish` → documents service/store；PG 先保存状态/时刻，后读 Mongo，再发消息 | 非允许状态400；未找到404；Mongo失败不撤销PG；MQ失败不撤销发布；成功返回文档与正文 | 原32 HTTP、33 reader（UTC正式基线），2并发交错、10 raw ID、17 BSON已回放；新增9 BSON Code/扩展日期实测，修复后独立91项通过 |
| 消费文档列表 | pipeline_reader按顺序加载整个列表，保持原PG参数及缺失/null正文；无额外Published过滤 | 加载失败向外抛，消息nack；不套v1读取锁或恢复日志 | 原reader/JSON ID/编排trace及真实双库测试；BSON边界独立复核通过 |
| RabbitMQ发布/消费 | 同进程publisher/consumer；固定topic/durable拓扑，JSON三字段及原wire属性 | confirm、不路由、nack、内存待发/断线、channel-only错误、close及启动总期限按原证据 | 独立76 passed/0skip/24.72秒，包含真实broker；未宣称所有网络调度穷尽等价 |
| Markdown分块 | 固定分隔符、UTF16长度、overlap、heading、稳定chunkId和metadata | 保留构造错误和边界行为，不改为tokenizer | 102项限定通过/98.48%；独立400个混合UTF16输入无差异 |
| Embedding | 原key/URL/model/dimension/batch和并发2，真实HTTP编码与float32解码 | 固定SDK错误包装、重试和超时阶段；不做业务补偿 | 原26 bytes保持，新27受控HTTP/请求字节；审查修复后独立147 passed/0skip/4.41秒；实施scope覆盖88.32% |
| ES向量索引 | kh_chunk原mapping、每文档delete→chunk→embed→bulk；refresh与稳定ID | 空正文保留旧块；失败无回滚；bulk部分成功保留；init失败后本进程降级 | body idle与连接256修复后实施scope29项/92.80%；另一审查者独立29 passed/0skip/10.35秒 |
| 全链路 | 真实PG/Mongo/Rabbit/本地模型HTTP/ES，逐步核对响应、存储、消息、chunk/hash/vector | 重复发布、空正文保留、模型失败清空、创建/修改/删除不触发索引 | 原12步骤/5消息归档；Python完整重放1 passed/4.73秒；正式CLI同12步/5消息及上传37bytes/对象留存通过 |
| v1/v2保持 | 旧CRUD恢复、上传/六格式解析/RustFS不增加新索引副作用 | 生产新增配置保持原默认；旧测试显式隔离管线 | 旧版全部1006 passed/0skip/219.97秒；新完整1516项/0skip/92.16%已通过 |

## 环境与命令

Windows / Python3.12.14；原Node22.23.2/pnpm12.5.1；uv锁88包。
专用PG55432、Mongo57017、RustFS59000；新增专用RabbitMQ55672/admin55673、
原ES59200/PythonES59201。原HTTP3104与受控Embedding58103只使用合成数据和凭据。
测试分别用专属库/vhost/文档ID，不能删除整个共享 `kh_chunk` 或其他项目卷。

```powershell
$env:KH_RUN_STORAGE_DB_TESTS='1'
$env:KH_RUN_LEGACY_DB_TESTS='1'
$env:KH_RUN_OBJECT_STORAGE_TESTS='1'
$env:KH_RUN_MQ_TESTS='1'
$env:KH_RUN_VECTOR_ES_TESTS='1'
$env:KH_RUN_PIPELINE_TESTS='1'
$env:KH_MQ_MANAGEMENT_USER='kh_pipeline'
$env:KH_MQ_MANAGEMENT_PASSWORD='local-pipeline-contract-only'
uv run --locked pytest tests/unit tests/integration tests/contract tests/e2e -q --cov=knowledge_hub --cov-report=term-missing --cov-fail-under=85
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy src scripts migrations tests/contract/comparison.py
uv lock --check --offline
uv build --out-dir .local/dist
```

上面对应已执行的本地整版验收命令；Linux CI另行记录。Windows系统临时目录权限不同时追加
全新的项目内 `--basetemp=.local/pytest-runs/<本次名称>`，可禁用pytest缓存插件。
原版重采脚本在 `scripts/legacy_v3/`，输入、输出和来源归档在
`tests/fixtures/contracts/v3/`。重采使用新目录，不用Python输出改写原golden。

| 已执行检查 | 结果 | 本地证据 |
| --- | --- | --- |
| 旧版本完整回归 | 1006 passed/0skip；219.97秒 | `.local/v3-prior-regression-001.log` |
| 新完整链路重放 | 1 passed；4.73秒 | `.local/v3-pipeline-e2e-002.log` |
| MQ独立复跑 | 76 passed/0skip；24.72秒 | `.local/v3-root-mq-review-001.log` |
| BSON修复独立复跑 | 91 passed/0skip；15.00秒 | `.local/v3-root-bson-review-001.log` |
| ES修复独立复跑 | 29 passed/0skip；10.35秒 | `.local/v3-es-timeout-fix-rereview.md` |
| Embedding修复独立复跑 | 147 passed/0skip；4.41秒 | `.local/v3-root-embedding-review-001.log` |
| 原Embedding 10项独立缺陷探针再运行 | 返回/错误/请求次数与原版一致 | `.local/v3-embedding-fix-review-green.json`；原RED差异保留在独立审查报告表中，临时comparison文件由再次运行更新 |
| 锁检查与环境同步 | 88包；editable版本更新0.3.0 | 本轮uv命令输出 |
| 初次源码包/Windows平台wheel构建 | 成功；后续修复后须重建最终包 | `.local/dist-v3-001/` |
| 许可归档hash | 34项通过，包含两份Elastic NOTICE | `licenses/third-party/manifest.json` |
| 全仓静态检查 | Ruff310文件格式/check、strict mypy140文件通过 | 本轮冻结代码执行输出 |
| 正式CLI | 7运维调用exit0、20业务HTTP/7OpenAPI操作、12步/5消息/4模型调用、对象与关闭核验通过 | [CLI实测记录](cli-verification.md) |
| 最终全套回归与覆盖 | 1516 passed、0 skipped、0 failed；92.16%；505.60秒，exit0 | `.local/v3-full-002.log` / 同名JUnit |
| 最终包重建/审计 | 源包1299文件、Windows wheel147文件；两包各34份许可原bytes一致，wheel RECORD及生产源码一致；E2E重命名已入源包 | `.local/dist-v3-final-002/`及`audit.json`；本表等随后追加的验证记录属于文档变化 |
| Linux CI实现提交3361aef | 1516 passed、0 skipped、92.91%、223.99秒；Ruff310/mypy140/uv88、源码包与Linux平台wheel构建、真实五存储全部通过 | [运行46592348534](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46592348534)，job142453013887 |

## 差异、审查与限制

1. D039仍是唯一授权原版缺陷修复，已在v2完成；本版不扩展授权。
2. D040确认源v3没有Outbox/独立worker/DLQ/任务表；原失败后的索引空缺、
   部分bulk成功、并发快照保存、删除后索引留存等行为按源保留。
3. 发布/reader、分块/config/Embedding、ES/app/orchestrator分配不同代理独立审查，
   修复者不自行关闭自己的问题。MQ、Embedding、BSON由根独立复核，ES由第三名
   代理独立复核；已发现问题均关闭，未关闭C/I/M均0。局部通过不等于版本验收。
4. ES初始化失败后Python显式释放已分配客户端以符合其异步资源要求；原版置null
   后没有显式close。该资源适配已记录在映射，不改变后续本进程禁用ES的业务结果。
5. 缩短预算的timeout实验只证明阶段/分类，不是默认600秒的全链路长时测试。
   没有测试远程模型质量、生产数据迁移、真实DNS/TLS/代理及所有OS网络调度。
6. 不修改原参考仓库、已有用户注释或 `docs/study/`，不清除保留的stash/patch。

## 集成

- [Issue5](https://github.com/ZKshun/knowledge-hub-fastapi/issues/5)、[PR6](https://github.com/ZKshun/knowledge-hub-fastapi/pull/6)，PR通过 `Closes #5` 关联。
- 用户已授权提交、推送、公开MIT仓库及验收后PR合并；无需逐任务确认。
- 实现3361aef已推送且CI成功；本次验收资料提交仍需最新head CI。main仍为已验收v2。
- 实现CI已通过；最终文档head CI、合并SHA、远端main/v3树核验和用户改动保留同步：待执行。
- 下一版v4须从本版验收合并后的main创建；不得从未合并v3派生。

## 最终合并核验（2026-12-01）

最终 v3 head `43e401f5e9f06080d87b79d3878e703f91cb0c81` 的 [CI46593340215](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46593340215)/job142456302028 全部成功：1516 passed、0 skipped、92.90%、193.18秒；静态、锁、源码/Linux平台包及真实五存储通过。以该 exact head 合并 [PR6](https://github.com/ZKshun/knowledge-hub-fastapi/pull/6)，main=`27015aee8abe612167c65cebffcf260f486ad078`，Issue5 closed/completed。远端main与v3分别核验，两tree同为`03e9b2892c0ced7b42198158e178a2978c880115`。

原main用户4文件恢复后仍20增/1删、全部未暂存；Python AST与新main一致，study hash保持，stash/patch/完整文件备份保留。后续v4严格从该已验收main新建。这段为v4先行文档提交中的历史收口，不修改已保留v3分支。
