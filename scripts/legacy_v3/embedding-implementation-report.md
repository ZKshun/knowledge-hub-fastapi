# v3 Embedding 补证与修复实现报告

2026-12-01；本任务由原只读审查者转为实现者，**尚待其他审查者独立复审**，不自称关闭独立审查。没有提交、切分支或运行全套；根继续负责app/E2E/许可/最终验收。

## 先映射与原证据

先在 `docs/versions/v3/pipeline-mapping.md` 追加SDK响应阶段、错误包装、Date.parse、环境fallback和纯JSON helper移动映射，再写实现。固定原Nest SHA仍为 `96707be645ed649dbf306b2c8585016dbb4f7ebc`，LangChain OpenAI1.5.6/core1.2.5/OpenAI6.49.0。

- 原 `embedding/original.json` 26例 **bytes未变**，SHA256 `4da0599141045f7cf9440c41bdec4e0da00e35ee113bd2baa0276b41caf3337f`。
- 新 `baseline-replay.json`：在固定源/lock/compiled/SDK guard下另行重采26例；recipe/wire/result/effective/maxActive逐项等于旧26，不把重复采集算新增覆盖。随机retry delay保留原值，按源窗口检查。
- 新 `supplement.json`：27组源service+真实原SDK的回环HTTP补证，含审查10例、超时阶段、EOF、环境/URLfallback及Buffer扩展。全部fetch被改写到子进程自己的loopback，原意图URL保留；默认api.openai.com fallback仅被拦截，未外呼。
- 新 `request-bytes.json`：4维整数、中文emoji与孤立UTF16代理字符的原请求base64 bytes，Python逐byte比较。请求用共享core/json_values.encode_json，不依赖MQ integration；公共helper由MQ代理维护，本任务未改。
- manifest绑定以上4文件、4个Node capture/guard脚本，以及固定源/lock/compiled/精确SDK和11个关键SDK文件hash。source guard实际验证TS规范LF、lock规范LF、compiled与SDK版本/文件hash；保留导出原bytes hash。旧26首次未保存recipehash，明确不追认当前recipe为旧采集字节，新增guarded重采建立复放链。
- 根的无效clock-002及审查初次无效timer探索仍在.local，**均未进入golden**。

## RED→实现

新增24组非计时source单元重放初始 **23 failed/1 passed**，覆盖以下差异；原26保留回归：

| 原审查项 | 最小实现与证据 |
| --- | --- |
| I1 response媒体类型/204/CL0/严格JSON | 按SDK阶段返回text/null/undefined；仅JSON媒体类型严格解析；保留SDK解码在retry内、LangChain提取在Promise.all之后。裸NaN不再被造为0向量；204/空响应不再额外重试6次 |
| I2 ContextOverflow包装 | 先按原marker包装并丢弃status/code，保留cause/message；400 context overflow按原7次并返回ContextOverflowError；tool_calls附加原INVALID_TOOL_RESULTS URL |
| I3 Retry-After ISO日期 | Number之后增加源已证ISO日期解析，过去日期为0；保留RFC日期、message hint和原capacity/quota分类。原past-ISO429恢复7次 |
| I4 SDK Buffer行为 | 保留字符串base64宽松规则、数字数组byte转换、Buffer JSON对象、array-like和嵌套数组ToPrimitive/Number；不做维度/长度修复或补零业务规则 |
| M1 错误文案 | 按原APIError.makeMessage的truthy message→error对象→原文本顺序；data null/undefined和forEach错误保持源异常位置与消息 |
| M2 来源链 | source/lock/compiled/SDK guard、原26guarded重采、artifact manifest和corruption测试；不可覆盖capture输出 |
| 已知env | Settings仅新增OPENAI_ORGANIZATION/ORG_ID/PROJECT_ID/BASE_URL/CUSTOM_HEADERS，旧数值/开关规则不改。保持LangChain原organization优先（显式空串也保留）、SDK trim与fallback；custom headers按原合并，库User-Agent不让env覆盖 |
| 已知timeout/EOF | SDK600秒deadline仅包围send取得headers；body另读。Node22.23.2 native connect10秒/headers-body idle300秒来自固定官方源；Python分别适配。EOF保持TypeError terminated并按原network-TypeError重试，不吞取消 |

另有两个明确RED→GREEN：请求原byte比较先RED（4.0、空格、ASCII转义不同），用core encode_json后GREEN；custom header名字先trim再判断library User-Agent优先级的用例先RED、修正后GREEN。

## 实现位置与API

- `integrations/llm/embeddings.py`：保留公开 `EmbeddingService(settings, *, transport, sleep, random)`、`embed/embed_batch/close`；保留共享Semaphore2、同batch包括retry占槽、batch小数/稀疏数组行为。`EmbeddingError`保持原导入位置的显式reexport。
- `embedding_errors.py` / `embedding_response.py`：固定SDK错误/解析/Buffer规则，按职责聚合；不复制完整SDK、不建通用重试库。
- `core/json_errors.py`：原app纯helper算法原样移动，旧算法AST SHA256=`51ed7ee4fd41069c5f8ab4da25202acfdbf847e1b075bbb759587e1ab5e3b4e3`保持。只新增允许primitive JSON的parse入口，不改原HTTP validate_json的根级限制。
- `app/json_errors.py`：6个原public API薄reexport，身份检查均与core同一对象。integration只依赖core，不依赖app。
- `embedding_server.py`：仅合成provider增加固定marker `__KH_SYNTHETIC_EMBEDDING_ERROR__`→HTTP400 fixture_error，保留请求日志；未改生产模型行为。已通知根启用新脚本。

## 最终实际验证

```powershell
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_pipeline_config.py tests/unit/pipeline/test_embeddings.py tests/unit/pipeline/test_embeddings_supplement.py tests/unit/pipeline/test_embeddings_json_compat.py tests/integration/pipeline/test_embedding_http.py -q -p no:cacheprovider --basetemp=<全新工作区内目录> --cov=knowledge_hub.integrations.llm --cov-report=term-missing --cov-fail-under=85
```

**147 passed，0 skipped，6.79秒；LLM限定模块branch coverage88.32%。** JUnit保存 `.local/v3-embedding-final-junit.xml`。其中29个真实TCP检查包含27组原补证重放、跨调用并发2/取消释放、独立provider CLI marker；所有网络仅loopback，fallback都由transport拦截。未访问收费模型。

100ms预算/300ms delayed-body原SDK成功、delayed-headers原7次TimeoutError以及EOF原7次TypeError均由真实TCP重放确认。该缩放实验**不是默认600秒长时实测**，也不声称穷举DNS/TLS/代理、多平台或所有JS Date.parse/Buffer原生边界。

Ruff check/format通过；strict mypy本任务9个source/script文件通过；原helper AST/public身份通过；source guard实际读取固定SDK通过；manifest8个artifact与原26不可变校验通过；scope diff-check通过。首次provider CLI测试的系统Temp权限失败，改用全新workspace basetemp后实际通过，未当作业务失败或跳过。

未执行全版回归、Linux CI、完整MQ/PG/Mongo/ES发布闭环或独立复审。本实现已交给根继续集成和另人复审，不能仅由上述范围测试标记v3 accepted。

## 来源许可与移交

错误/重试规则改写自LangChain OpenAI1.5.6/core1.2.5（MIT），Buffer/响应/APIError规则按OpenAI6.49.0（Apache-2.0）的固定源码移植；根统一THIRD_PARTY_NOTICES/许可证归档，本任务不改公共notice。已查三个Node包根均无NOTICE*。JSON共享移动是本项目既有v1算法，保留AST与兼容API。

另按根要求仅纠正此前ES实现报告中“无NOTICE”一句：@elastic/transport8.10.2确有NOTICE.txt，根负责按原bytes归档，冻结ES代码未改。
