# v5 单块抽取原观测

固定Nest源 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`，Node22.23.2，原锁：
LangChain OpenAI1.5.6/Core1.2.5、OpenAI6.49.0、Zod4.4.3。没有付费模型、个人文档或真实env。

| 文件 | 内容 |
| --- | --- |
| observed.json | 117个固定原ExtractionService场景：配方、getter顺序/有效配置、请求、合成响应、原输出/错误/日志 |
| supplement.json | 19个后续交叉路由/Responses宽松结果/URL和错误边界，独立保留，不覆盖首117项 |
| review.json | 独立审查后4个原loopback：tool_calls对象、function:null控制、Responses缺annotations、function错误pretty数字；旧136项不改 |
| dependencies.json | 实际原安装版本及调用到的SDK文件/原LICENSE SHA256 |
| manifest.json | 上述证据bytes与采集器/配方hash；原compiled/lock hash也在observed中 |

所有模型请求使用真实loopback HTTP，fetch guard拒绝非127.0.0.1。原service方法与SDK未改；
仅替换实例logger为收集器，未冻结业务Date/计时、未加速HTTP/重试。header期限500ms与
延迟1500ms是显式合成配置；未冒称实际等待默认60秒。生产deadline保留配置原值。

请求method/path与JSON body raw文本逐字节保存；headers只保存authorization/content-type、
openai-organization/openai-project、X-Synthetic及x-stainless-helper-method，不把平台/SDK
诊断头、随机端口Host或连接头算作已验证的稳定契约。有效配置中的临时端口base只替换为
`$BASE`；wire path/body不替换。logger原elapsed保留；Python比较时只将非确定elapsed数字
替为标记，日志存在性、阶段、title/chars/entities和其他全文严格匹配。

关键差异保留：默认Completions两轮解析；refusal跳过首轮；Responses可绕过Zod，false/0
仍是parsed值；function与Responses可由同一配置模型名同时触发；空/错名tool返回undefined；
先slice后过滤、重复/self-loop/空relation遮蔽type、0/越界数值weight按实际路由；500ms
headers期限不覆盖body、307跟随、各HTTP错误只有一次原请求。

重跑到新文件（原归档禁止覆盖）：

```powershell
& 'D:/lxs-software/nodejs/node.exe' scripts/legacy_v5/extraction_capture.cjs .local/legacy-v5 .local/extraction-new.json
& 'D:/lxs-software/nodejs/node.exe' scripts/legacy_v5/extraction_supplement.cjs .local/legacy-v5 .local/extraction-supplement-new.json
& 'D:/lxs-software/nodejs/node.exe' scripts/legacy_v5/extraction_review.cjs .local/legacy-v5 .local/extraction-review-new.json
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_v5_extraction_original.py tests/unit/llm/test_v5_structured_chat_resources.py -q
```

先按根流程从固定Git对象导出/锁安装/构建`.local/legacy-v5`，核原构建manifest。
三个采集脚本使用`flag:wx`，已有输出时失败。平台计时变化不覆盖原档。范围验证与未测项见
[抽取实施报告](../../../../../docs/versions/v5/extraction-implementation.md)。


独立审查补证先核固定 OpenAI parser、LangChain Responses converter 和 function output
parser，再用新 `extraction_review.cjs` 重新运行原服务；不是复制Python预期。`sourceInfo`
核全导出/编译manifest，review记录保留该metadata及采集器/公共source guard hash。原
`tool_calls:{}` 和缺annotations均在成功日志前抛TypeError；`function:null`控制仍成功。
function schema错误中的1e20按原JS JSON.stringify显示完整整数。新增四项与原136项使用
同一严格wire/结果/日志回放；正式日志只归一elapsed。三项RED和修复验证见实施报告。
