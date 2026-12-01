# v4 Task3：双队列、consumer与orchestrator实施结果

2026-12-01。先行映射已提交`d355729e9af9d41a923b8bb6f02193ad0e3989d6`，固定原版`3199525bd11e7ea78de1c20217bb0b2ebab44420`。本报告仅Task3，不代表整版验收；未提交、切分支或运行全套。**移植不是重写，不顺便优化；先映射后代码；不确定先查固定原版。**

## 改动及来源

生产仅六文件：`integrations/rabbitmq/{models,client}.py`、`workers/document_pipeline/{topology,consumer}.py`、`modules/pipeline/{models,orchestrator}.py`。RabbitTopology改为各含routing_keys的有序tuple，client同channel依次声明两组四binding，再绑定handlers；未增加prefetch/DLQ或更改重连/confirm逻辑。新增SearchIndex小协议和orchestrator必需search_index依赖，RAG DELETE顺序删块且不读库/分块/模型，Search透传snapshot与原始ID。

consumer先执行原日志中的JS属性/String/JSON求值，再调用handler；共享helper由Search代理拥有`core/js_values.py`，本任务只导入。保留UNDEFINED/null、空容器真值、坏toString异常、原宽松shape和ack/nack(false,false)。Search业务错误处理仍属Search模块，未在consumer套新catch。原BY_DOC_IDS加载/逐文档失败边界保持。

原证据：MQ `consumer.json`58例+8拓扑调用；orchestrator `original.json`99例；真实`broker.json`13消息、4binding、3delivery门闩并发。broker使用未修改原Rabbit/consumer/orchestrator/Search/Vector和固定SDK，本地合成HTTP错误端点；不是实际ES数据存储测试。原队列/容器未改，只创建`mq-probe-v4-original-1796109891956`；Python限定回归创建各自新`mq-probe-v4-python-*`。自身连接/代理/HTTP均关闭，测试vhost保留。

## RED与修复链

1. 原拓扑/consumer采证后，拓扑及协议3项实际RED：旧单拓扑类型、少5次声明、缺SearchIndex；最小实现后3GREEN。
2. 原99编排及58consumer观测回放实际157RED/3pass：缺第5依赖及双注册/日志转换。最小实现后160GREEN。曾有一例harness误把null ID和未设置failure作Python相等比较，修正为只有recipe明确含failure才注入，不改原证据。
3. 真实broker原证据归档后增加Python真实回放，并保留v3 transport黄金回归。首次HTTP请求比较对无body DELETE错误调用json.loads，修正harness后13条分类/请求与并发回放通过；生产未因该问题变动。旧超时文案五项仅将本轮新vhost参数代入原预期，其余完整文案仍严格相等。
4. 根独立审查M1发现direct未知/缺snapshot分支丢失warn插值。另采`warnings.json`7原样本，不改原99；7RED→在三分支调用共享js_string→106GREEN。根已独立复跑106项并确认M1关闭；实现者不自称独立关闭。

## 最终范围验证

最终联合命令包含：`test_pipeline_messages.py`、`test_mq_client.py`、`test_orchestrator.py`、`test_v4_mq.py`、`test_v4_orchestrator.py`五份unit，以及`test_mq_transport.py`、`test_v4_mq_broker.py`两份integration；显式开启KH_RUN_MQ_TESTS与合成凭据。结果 **276 passed、0 skipped、33.63秒**，六个生产模块branch coverage **95.44%**，机器结果`.local/v4-mq-coverage.json`；覆盖文件`.local/v4-mq.coverage`。不是全量覆盖或Linux验证。

真实13条消息精确terminal：RAG普通ES删错、unknown、Search正常INDEX/缺snapshot、Search普通删除错误均ack80/flags0；Search写错、删除error.message=false/0/42、坏日志值、null根及坏JSON均nack120/flags0。请求method/path/body逐项比原版，只有生成indexedAt作时刻归一化。两队列与同队列三个delivery均在gate释放前进入，未新增串行屏障。真实传输旧边界含confirm、重连、unconfirmed/unsent、channel-only失败、late handler、close和初始总期限均通过；v3 golden字节未改。

Ruff format/check **15个Python文件**通过；strict mypy **7个source/script文件**通过（六生产及mq_probe.py）。四份manifest与原证据/harness/build指纹校验通过；build manifest原bytes已保存在MQ fixture。integration与unit新文件分别命名test_v4_mq_broker/test_v4_mq，避免同basename收集冲突。

## 尚待与权限边界

独立MQ审查和整版E2E/正式CLI、全套、打包、Linux CI由根协调；本报告不替代它们。未穷尽网络调度/关闭取消的全部交错或多平台原生行为。未添加依赖、拷贝第三方实现或改统一许可文件；复用已固定SDK的原采证及既有MQ代理，原来源/锁/版本仍按v4 manifest保留。Task2 publisher与HTTP由另一作者负责，本任务仅适应旧test_pipeline_messages的调用签名和保留RAG消息子集，不修改publisher生产或其新golden。
