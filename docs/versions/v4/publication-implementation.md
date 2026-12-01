# v4 Task2：发布快照与删除通知

日期：2026-12-01。实现依据先行提交的[发布/MQ映射](publish-mq-mapping.md)，固定原源
`3199525bd11e7ea78de1c20217bb0b2ebab44420`。这是移植，不重写原业务或补强消息一致性。
本记录覆盖发布/删除入口与publisher；拓扑、consumer、Search、应用装配由各自任务验收。

## 需求与实际链路

| 需求 | 入口→流转→结束 | 失败与不触发边界 |
| --- | --- | --- |
| R4.1 双发布 | PUT publish→既有store保存PG→读Mongo→将本次saved Document/raw正文交publisher→并发RAG与Search→原HTTP响应 | PG/Mongo错误发生在hook之前；普通hook异常只记录、不撤销已提交PG；不额外重读PG |
| R4.2 快照 | raw正文→JS真值/UTF16 1000单元预览→15字段日期快照→MQ JSON编码 | BSON Code/Binary保留原对象直到预览结束；构造异常可只发RAG，不能预先API JSON化来消除源错误 |
| R4.3 删除 | DELETE→既有soft_delete正常返回并退出锁→after_unpublish(raw请求id)→并发两路删除消息→原返回 | 404/存储异常无hook；普通消息错误不撤销删除；取消继续传播；recover_pending不投递 |
| R4.6 不触发 | create/PATCH/GET继续既有路径 | 不给归档PATCH补消息，不增加Outbox或恢复重发；上传链路由应用/E2E任务验证 |

```mermaid
sequenceDiagram
    participant HTTP
    participant Store as 既有双库store
    participant Publisher
    participant RAG
    participant Search
    HTTP->>Store: PUT publish
    Store->>Store: PG保存并提交，再取Mongo原正文
    Store-->>HTTP: 本次saved metadata + raw content
    HTTP->>Publisher: after_publish(document, content)
    par RAG
      Publisher->>RAG: UUID + BY_DOC_IDS
    and Search
      Publisher->>Publisher: 原值preview，再构造日期/15字段
      Publisher->>Search: 另一个UUID + INDEX + snapshot
    end
    Publisher-->>HTTP: 完成或首次异常（既有兄弟继续）
    HTTP-->>HTTP: 捕获普通hook错误，保持原HTTP结果
```

原Promise.all事件屏障证实先进入两路，再等待各自confirm；Search构造失败会先拒绝整体，
已经进入等待的RAG仍可完成。Python用gather保持首次错误及兄弟存续，未使用会取消兄弟的
TaskGroup。Rabbit的false只记录原业务结果。Python调用者取消属于运行时边界，删除用例
分别验证存储前取消零消息、存储后publisher取消向上传播；没有将它冒充Node客户端断连证据。

## 实际修改文件

| 文件 | 职责 |
| --- | --- |
| `modules/documents/models.py` | 发布协议改收Document/raw正文，新增after_unpublish |
| `modules/documents/service.py` | 发布转交保存快照；正常删除后的独立通知，保持普通异常捕获 |
| `modules/documents/router.py` | 从现有DocumentServices传递publisher到DELETE |
| `workers/document_pipeline/publisher.py` | 两路并发、两个UUID、四路消息与原false/首次异常边界 |
| `workers/document_pipeline/publisher_snapshot.py` | worker局部raw BSON预览/length比较/日期和MQ编码，复用已证明的BSON响应转换 |
| `tests/unit/pipeline/test_v4_publisher.py` | 原65值消息bytes、4并发trace、2组hash绑定 |
| `tests/unit/documents/test_delete_document.py` | 成功/缺失/重复/普通失败/rawid/取消 |
| `tests/integration/documents/test_mutation_semantics.py` | 真实双库锁退出、提交结果不确定和恢复零通知 |
| `tests/integration/pipeline/test_publish_http.py`、`test_publish_v4_http.py` | 原发布顺序、raw BSON参数与55操作HTTP/双库/MQ bytes回放 |
| `tests/integration/pipeline/test_publish_bson_boundaries.py` | 仅适配v4 Search依赖，并断言原RAG BSON失败不会调用Search |
| `scripts/legacy_v4/publish*`、`tests/support/v4_publish_evidence.py` | 可复现原采证及冻结输入重建 |

没有更改documents store/journal/recovery，也没有更改全局JSON codec。
`publisher_snapshot`只复用共享String及既有publication_content；先预览后转换的顺序由原证据决定。

## 原证据与RED→GREEN

证据说明及复现命令见[fixture README](../../../tests/fixtures/contracts/v4/publish/README.md)。
三个manifest绑定原记录/recipe/构建清单，HTTP还绑定输入重建helper。

| 阶段 | 真实证据与验证结果 |
| --- | --- |
| 原direct | 47值、4并发屏障；实际固定Publisher/RabbitService/ChannelWrapper，confirm channel受控 |
| 原HTTP | 55操作/88真实Rabbit消息；原HTTP3105、专用PG/Mongo、按本轮ID过滤的exclusive交换机副本 |
| 初始publisher | 51 failed/1 passed；实现后52 passed |
| 入口hooks | 7项RED；实现后入口、删除与mutation组合57 passed |
| 原HTTP回放 | 55操作+manifest共56 passed；Python消息边界为编码记录器，真实broker端到端另由E2E验证 |
| BSON length补证 | 原18值先冻结；11 failed/60 passed；局部转换修复后71 passed |
| 最终范围验证 | 见下方最终结果；不将局部通过写成整版验收 |

原raw length比较补证包括Code/Binary/ObjectId/Decimal128/Date/Long/Timestamp、嵌套数组及
自有toString。直接Date使用毫秒valueOf，而数组内Date转换为非数值字符串；只实现该比较
需要的局部转换，没有扩大或替换公共JS对象模型。

原始文件没有修饰。PythonHTTP回放只在比较副本中替换跨运行updatedAt，并独立断言时间范围；
task UUID固定为源观测值用于bytes差分。原delete-mongo-error的PG已删与Python既有v1保留行
差异显式分别断言，共同验证500/零新消息，不借v4改写已验收恢复机制。

## 收口与验证边界

定向全组首次244 passed/9 failed；9项均为既有BSON测试漏注入新增Search依赖，尚未进入业务。
补上遇调用即失败的测试fake，原BSON输入、错误与零调用断言不变。最终定向253 passed、
0 skipped、58.78秒（`.local/v4-publication-final-002.log`）；Ruff 13文件格式/check、
strict mypy 18源文件通过。该次coverage参数中helper模块误用斜杠，只计入另两个模块；
随即正确参数追加重跑71快测，0.92秒通过，三模块累计语句/分支覆盖92.45%
（`.local/v4-publication-coverage-003.log`）。累计覆盖保留253项的service数据，未把重复71项
加成新的唯一测试数。没有修改生产或golden来修复统计命令。

Task2生产、测试、证据现已冻结，等待独立审查；完整套件、最终CI、合并由根任务统一执行，
本记录不宣称这些已通过。
