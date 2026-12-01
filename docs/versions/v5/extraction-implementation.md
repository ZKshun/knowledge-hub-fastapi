# v5 抽取实施与限定验证

2026-12-01。范围R5.4：一个已分好的chunk如何成为实体/关系结果，以及固定Chat SDK的
配置、请求、解析与失败阶段。先行[映射](extraction-mapping.md)提交905be97后才采证/写代码；
固定原v5为bb867d5e75d1c62d0d25243dd2f636492663b0fa。**这是移植不是重写，不顺便优化；
先映射再代码；不确定先查固定原版。** 本报告仅限定scope，不是v5整版验收。

## 入口与职责

| 位置（相对src/knowledge_hub） | 职责 |
| --- | --- |
| modules/pipeline/extraction.py | ExtractionService(settings, transport=None)、extract/close，原配置优先级、空内容/缺key、UTF16 prompt、成功日志与归一化 |
| modules/pipeline/extraction_schema.py | 固定KG字段、类型表、prompt，原Zod字段检查/unknown strip/错误issue文本；不把业务规则塞入通用HTTP |
| integrations/llm/structured_chat.py | 绑定配置/schema/validator，模型路由、请求body/头、headers期限/错误分类、Completions与Responses转换、HTTP资源 |
| integrations/llm/structured_chat_schema.py | 两轮文本解析、function结果筛选与验证、title转换，完全不导入KG业务 |
| modules/pipeline/models.py、core/config.py | 根提供共享不可变结果/Extractor和7个Settings字段，本scope未修改这些文件 |

已有Embedding实现/配置/重试不改。Chat复用原JSON、UTF16及已验收OpenAI错误函数，
只调用错误分类，不复制Embedding的七次尝试、批次或并发2限制。没有新增Python依赖，
没有生产Node子进程或在运行时读取fixture。

## 需求到结果

```mermaid
flowchart TD
    A[Graph已写chunk后调用extract] --> B{原content.trim为空?}
    B -->|是| C[空结果 / 无HTTP]
    B -->|否| D[检查key / 固定prompt与UTF16前4000单元]
    D --> E[StructuredChat按原model选择method与API]
    E --> F[真实HTTP / headers期限 / 无重试]
    F --> G{解析路径}
    G --> H[Completions: JSON/Zod 再文本parser]
    G --> I[function: 首个合法同名call与Zod]
    G --> J[Responses: SDK parsed直返或原fallback]
    H --> K[原成功日志]
    I --> K
    J --> K
    K --> L[实体先slice过滤 / 关系按名称Set过滤]
    L --> M[共享ExtractionResult交Graph]
    F -->|错误| N[向Graph抛出 / 本层不补偿]
    H -->|错误| N
    I -->|错误| N
    J -->|错误| N
    L -->|宽松结果方法错误| N
```

以“财务部负责差旅报销”为贯穿输入：原模型可返回带空白的名字、重复财务部、未知类型和
别名。归一后保留实体顺序/重复，仅trim名字，未知类型回CONCEPT；关系端点按保留名称精确
匹配，别名不能自动补点。weight0保持0，空relation遮蔽type并回RELATED_TO。数量先slice，
过滤空名后不补足。系统prompt的原示例及所有中文描述原样保持。

同一模型配置也影响失败阶段。默认qwen的name数字在Zod阶段失败，没有成功日志；含codex
的Responses路径原本没有该Zod校验，会先打印成功日志，再在应用trim时报错。将两条路径
统一为严格DTO会改变Graph捕获到的错误/日志，因此本实现按原SDK保留不同路径。原缺key
只在非空抽取时抛固定错误；Graph无driver或空正文提前返回的边界由Graph专题验证。

## 原证据与RED→GREEN

原档见[fixture说明](../../../tests/fixtures/contracts/v5/extraction/README.md)，首次136场为
117基线+19独立supplement。两份档案含实际请求/合成响应/最终输出或错误、原日志和绑定hash。
没有用Python输出生成原expected；原失败也未删除。实际覆盖如下：

| 来源/需求 | 已执行验证 |
| --- | --- |
| X01 配置 | 三key回退/优先级、空白key、base/model回退，max负数/小数/0/null/NaN/±Infinity，timeout非法回默认及1.25ms保留；原getter顺序归档 |
| X02 prompt | 空/null/undefined/非str、JS空白、NEL非空、heading空与坏插值、3999+emoji断点与4000 UTF16、原完整chars |
| X03 wire | qwen、gpt-3.5/gpt-4/gpt-4-turbo/gpt-4o/gpt-4.1/o3/gpt5/gpt5-chat/pro/codex及gpt-4-codex交叉；path/role/schema/title/strict/tool_choice/body原bytes |
| X04–X07 解析 | 正常重复/alias/self-loop/悬空关系/weight，Zodmissing/null/错type/范围/unknown，refusal与fenced、finish/空/多choices、tool坏JSON/多call/错名，Responses宽松primitive/object/alias/weight及错误 |
| X08 HTTP | 400/401/404/429/503/quota/context/tool错误，原一次请求；307两次POST；500ms headers超时、1500ms晚body成功；headers/body阶段EOF；query/fragment/尾空格base |
| Python资源边界 | 真实TCP body读取中取消，close释放所持client且可重复close；三个独立Chat同时进入provider后才响应，无Embedding并发2限制 |

实际日志（.local仅本地审计，不是公开fixture）按顺序保留：

- `v5-extraction-red-001.log`：normal空实现返回空结果，实际业务断言1失败，非import错误。
- `v5-extraction-red-002.log`：112失败/6通过；原空输入与hash校验本就通过。
- `v5-extraction-green-001.log`：117通过/1失败，暴露缺refusal的第二choice漏检；最小修正后
  `green-002`为118通过/97.46%。
- `v5-extraction-supplement-red.log`：9失败/128通过，交叉route/length日志/SDK错误与URL边界；
  `supplement-green-001`为137通过/10.07秒。
- `v5-extraction-final-001.log`：**139通过、0跳过、13.73秒；四生产模块branch覆盖97.71%**。
  其中136原场景、1证据完整性、2资源/并发检查，不把补证/重复运行累计成不同测试数。
- strict mypy检查4生产文件通过；Ruff检查/格式覆盖4生产+2测试。后续文档/归因及manifest
  收口再次确认6文件Ruff format/check、strict mypy4通过；证据hash测试1通过/0.57秒，
  3份说明7个本地链接与映射diff空白检查通过。不把限定通过泛称整仓/跨平台完成。

可重跑限定门禁：

```powershell
$env:COVERAGE_FILE='.local/.coverage-v5-extraction-review'
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_v5_extraction_original.py tests/unit/llm/test_v5_structured_chat_resources.py -q --cov=knowledge_hub.modules.pipeline.extraction --cov=knowledge_hub.modules.pipeline.extraction_schema --cov=knowledge_hub.integrations.llm.structured_chat --cov=knowledge_hub.integrations.llm.structured_chat_schema --cov-report=term-missing --cov-fail-under=85
.venv/Scripts/python.exe -m mypy src/knowledge_hub/modules/pipeline/extraction.py src/knowledge_hub/modules/pipeline/extraction_schema.py src/knowledge_hub/integrations/llm/structured_chat.py src/knowledge_hub/integrations/llm/structured_chat_schema.py
```

## 限制、归因与交接

仅Windows本机真实loopback；不宣称付费provider线上接受所有schema，不宣称穷尽DNS/TLS/
代理/Node原生300秒body idle或全部SDK配置字段。body原JSON、method/path和六类所选头精确
比较，未宣称所有SDK平台诊断头逐字节相同。elapsed唯一归一化字段；未归一化错误或schema。
Python取消/关闭属于资源释放验证，未声称原Extractor存在公开取消接口。

领域schema派生Zod4.4.3（MIT/Colin McDonnell）的检查/issue结构；窄传输/parser派生
LangChain OpenAI1.5.6/Core1.2.5（MIT/LangChain）与OpenAI6.49.0（Apache-2.0）。文件头已
标出处，精确SDK/原LICENSE bytes hash见dependencies.json；原许可/NOTICE由根统一整理。

Graph联合失败边界、Nest装配/全链路、完整旧版回归、正式CLI、包、Linux CI由各scope及根
统一验收；本scope没有提交、推送或将v5标accepted。独立审查及限定修复见下节。


## 独立审查三项修复（2026-12-01）

独立审查报告 `.local/v5-extraction-independent-review.md` 给出 C0/I2/M1，逐项核固定SDK
源码后先追加[映射](extraction-mapping.md)再采原证据。`review.json`新增四项原实际HTTP：
三项差异和一个原样成功控制；原117+19的文件字节及哈希保持。

| 项目 | 原版与原Python差异 | 限定修复 |
| --- | --- | --- |
| I1 Completions工具校验 | 合法正文配`tool_calls:{}`，原首轮抛不可迭代TypeError，Python原成功落实体；function:null控制两边成功 | 正文parse前执行原`toolCalls || []`遍历和function类型检查；无params.tools时不新增function对象schema |
| I2 Responses内容转换 | 合法output_text缺annotations，原converter读map失败，Python原提前返回parsed成功 | response.error之后、最终parsed/function返回之前执行message内容/annotations的可观察属性读取；不对缺字段补空数组 |
| M1 function错误文本 | name=1e20两边都schema失败，但Pythonpretty显示指数，原显示完整整数 | 复用已有JS JSON编码的数字、键顺序和字符串转义，再对token插入2空格缩进；不改共享codec和errors.issues |

`.local/v5-extraction-review-red-001.log`实际为**3失败/1通过**，随后限定4项
**4通过/0.78秒**；完整本scope回归 `.local/v5-extraction-review-final-001.log` 为
**143 passed / 0 skipped / 11.22秒，branch96.77%**（140原观测+1完整性+2资源检查）。
没有将旧139与新143累计计数。strict mypy四生产文件通过，六文件Ruff format/check通过。
新增校验分支使覆盖率分母增加，仍通过85%范围门禁；不靠删分支或改golden提高数字。

生产只改两个StructuredChat文件，无新依赖、无模型/prompt/schema/路由/期限/重试改动。
生产重新冻结后，原审查者限定复核三项均为 **ADDRESSED，C0/I0/M0**，记录追加于
`.local/v5-extraction-independent-review.md`。审查者重新采集正式4项，与review.json的完整
observations/metadata对齐（仅elapsed归一）；首审四probe的outcome/wire/log重放也一致。
独立新4项+hash为**5 passed / 0 skipped / 0.68秒**，Ruff2/mypy2通过；不与作者143项累计。
整版完整回归、CLI、包与Linux CI仍由根统一执行，本报告不据局部关闭声明v5accepted。
