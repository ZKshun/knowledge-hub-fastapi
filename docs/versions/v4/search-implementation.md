# v4 Search ES 实施记录

对应[R4.5/R4.6映射](search-mapping.md)，先行提交
`d355729e9af9d41a923b8bb6f02193ad0e3989d6`之后才采原版并实现。本记录仅Search范围，
不代表整版v4验收。移植不是重写，不顺便优化；不确定先查固定原版。

## 需求链路与实现

| 需求 | 原入口→Python | 存储与失败边界 | 原证据→Python验证 |
| --- | --- | --- | --- |
| R4.5 初始化 | SearchIndexService.onModuleInit→ElasticsearchSearchIndex.initialize | 独立client；禁用不校验URL；构造错误向上抛；health→exists→仅缺失create；health/exists/create普通失败永久禁用，无后台恢复 | 50组wire中的初始化案例、首次真实ES mapping；原请求次数/字节/日志逐项回放 |
| R4.5 写入 | indexDocument→index_document | String内层id，原字段浅展开/UTF16索引键/JS对象顺序，覆盖indexedAt，PUT完整替换+refresh；写入异常上抛 | 正常/empty/null/array/object/特殊URI/spread；真实8阶段结果 |
| R4.5 删除 | deleteDocument→delete_document | SDK id.toString再编码，缺值不发请求；普通错误吞掉；非字符串message `.includes`和日志插值可再次抛出 | 原wire失败分类、3组message形状补证；按原抛出值与日志回放 |
| R4.6 独立状态 | 两个Nest service→各自Python client | Search/Vector禁用互不影响；失败client按既有Python释放规则关闭 | 两组原独立health失败trace、Python真实HTTP请求序列 |
| 共用SDK边界 | JS SDK generated API/Transport→Search窄request适配 | 原空ID仍PUT/DELETE；保留%2C；每次2xx产品检查；299/3xx不被误拒绝；使用已有重试/期限 | 原50组+5组transport边界；旧v3 ES套件验证默认行为未改 |

生产职责：`modules/pipeline/search_index.py`负责kh_document业务与独立资源；
`integrations/elasticsearch/search_request.py`保留原请求/ResponseError/ProductError边界；
`search_values.py`只负责SDK .toString、URI和Search spread。
共同JS String/字段访问放`core/js_values.py`给MQ复用，UNDEFINED/JSON codec沿原文件，
不让MQ依赖ES业务。

共享改动已由根明确授权：`create_client`新增可选node_class默认OriginalHttpNode；
原node的_request_url默认仍字符串拼接，只有Search子类用encoded=True。没有改变Vector
URL、serializer、mapping、错误处理或重试。Search用client.options共享原transport的请求
视图校验产品头，不新建连接池、不新加重试。API写body使用已验收JSON codec产生bytes，
避免Python生成API把空ID改POST以及dict默认序列化改变JS数值键顺序。

Search独立实例无新后台任务；close沿原仅关闭持有client。health等失败时释放被丢弃的
Python HTTP session是已接受资源释放规则。应用整体两个ES并发初始化/销毁、MQ顺序、
取消/失败释放由根负责[R4.6生命周期](lifecycle-evidence.md)，本实现不另定义生命周期。

## 原证据与TDD

[证据说明](../../../tests/fixtures/contracts/v4/search/README.md)对应原采集脚本和后续独审补证；
固定source3199525、原编译文件、原锁和依赖版本绑定在各manifest。50个原wire记录不变；
后补证分别另存，未用Python输出回填golden。

1. 有类型空实现调用真实HTTP得到50失败/1 hash通过；真实ES缺失mapping得到1失败。
2. 首次实现49通过/2失败，失败均为YARL把%2C还原逗号；Search专属encoded URL修正后
   52通过（50wire+hash+真实ES）。
3. 加两组独立状态，连同原v3 ES29项回归，83通过/0跳过/16.92秒，覆盖95.05%。
4. 非字符串ResponseError.message再补三组原HTTP，1 RED/2 GREEN；移除提前字符串化后
   三组全部GREEN。这会影响index抛出类型及delete是否再次抛错，不能仅比最后日志。
5. 产品头/299/302五组原HTTP，5 RED→5 GREEN；适配仅位于Search，不修改旧Vector。
6. 公共JS helper复用附加identity回归；最终结果在下方记录，独立审查和整版CI由根统一。

独审前限定验证：**92 passed、0 skipped、16.00秒、覆盖95.82%**（63项Search含62单元和1真实ES，
以及29项既有v3 ES）。覆盖包含core/js_values、ES集成和Search/Vector业务；Search请求和
值转换及公共JS原语均100%，Search业务98%。6个生产文件加1测试support的strict mypy
通过；9个Python文件Ruff检查及11文件格式（含两篇文档）通过。

```powershell
$env:KH_RUN_VECTOR_ES_TESTS='1'
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_v4_search_index.py tests/integration/pipeline/test_v4_search_es.py tests/unit/pipeline/test_vector_index.py tests/unit/pipeline/test_vector_timeout_shapes.py tests/integration/pipeline/test_vector_es.py -q --cov=knowledge_hub.core.js_values --cov=knowledge_hub.integrations.elasticsearch --cov=knowledge_hub.modules.pipeline.search_index --cov=knowledge_hub.modules.pipeline.vector_index --cov-report=term-missing --cov-fail-under=85
```

本地完整输出`.local/v4-search-final.log`；RED输出分别为`v4-search-red.log`、
`v4-search-real-red.log`、`v4-search-message-red.log`和`v4-search-transport-red.log`，不以日志
文件存在代替上述实际执行结果。源与原输出hash还交叉绑定根公开的v4 source-build记录。

## 独立审查I1–I3修正

独立审查在原92项之外用固定原服务和真实loopback找到三处移植差异；这些分支不能用
原92项通过推断一致。先在[映射第9节](search-mapping.md#9-独立审查i1i3补证与修正映射)
记录源规则，再用新脚本`search_review_capture.cjs`重采，原输出与独审原记录逐字节一致。
新`review-regressions.json`及manifest独立保存，原50组和其他补证未重写。

| 项 | 原规则与实际差异 | 修正与正式回归 |
| --- | --- | --- |
| I1 | Node Transport HEAD302返回true；Python HeadApiResponse.body返回false，导致误发create并永久禁用Search | Search根据meta.status计算HEAD布尔；断言完整health/HEAD/index/delete序列，无多余create |
| I2 | 原Undici不跟随PUT302的Location；Python默认额外PUT重定向目标 | SearchHttpNode显式关闭redirect；共享node默认True保持Vector旧行为，回放确认没有额外写入 |
| I3 | 原isObject包含数组，false type加caused_by=[]组成字符串；Python字典限定保留false，delete二次抛错 | caused_by接受dict或list，保留既有非字符串message分支；比较index原ResponseError和delete warn后返回 |

正式新回归得到**3 failed、1 passed**，修正后逐项通过；完整限定集合为原92项加3个
真实loopback回放和1个来源完整性校验，最终**96 passed、0 skipped、15.94秒**。本次运行
报告分支覆盖95.83%，Search请求/值转换/公共JS原语100%；该值是本次限定命令输出，
不当作同时进行的整版门禁覆盖结果。Ruff10文件、strict mypy7文件和采集脚本Node语法检查
均通过。本地记录为`.local/v4-search-revision-red.log`与`.local/v4-search-revision-final.log`。

```powershell
$env:KH_RUN_VECTOR_ES_TESTS='1'
$env:COVERAGE_FILE='.local/.coverage-v4-search'
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_v4_search_index.py tests/unit/pipeline/test_v4_search_review_regressions.py tests/integration/pipeline/test_v4_search_es.py tests/unit/pipeline/test_vector_index.py tests/unit/pipeline/test_vector_timeout_shapes.py tests/integration/pipeline/test_vector_es.py -q --cov=knowledge_hub.core.js_values --cov=knowledge_hub.integrations.elasticsearch --cov=knowledge_hub.modules.pipeline.search_index --cov=knowledge_hub.modules.pipeline.vector_index --cov-report=term-missing --cov-fail-under=85
```

上述命令新增专用coverage文件以避免和根完整门禁竞争；本轮已执行时使用默认文件，已向根
披露，最终整版覆盖将单独重跑。生产仅修改`search_request.py`和共享`http_node.py`的窄
redirect扩展点，未改变Vector重试、期限或URL，未加新依赖。独立审查者尚需复核关闭
I1/I2/I3；这里的修复者定向GREEN不代替独审、完整CLI或Linux CI结论。

## 来源、许可与验证范围

`search_request.py`的ResponseError.message规则派生于固定
`@elastic/transport8.10.2/lib/errors.js`（SHA256
`6f0cf73de062ac60d4b742bf8f9ecf7247134daeb7a5d8f00c2f203735f6fa73`），
Apache-2.0/Elasticsearch B.V.；沿用仓库已归档原LICENSE及NOTICE，根统一更新归因索引。
API路径及产品校验依据同一固定SDK源码及原真实HTTP；没有生产Node依赖或新包。

本次用Windows Python3.12.14和专用原ES59200/PythonES59201，尚不能宣称Linux CI或整版
全链路验收。异步Rabbit确认/消息解析、v4发布与删除HTTP、双库、应用CLI/生命周期及旧
整套回归由其他职责完成；没有用直接service调用替代这些层次。所有真实ES清理仅限
`v4-search-contract-replace`，没有删除共享索引或更改其他服务数据。
