# 固定原版Embedding观测与补证

原Nest提交 `96707be645ed649dbf306b2c8585016dbb4f7ebc`；LangChain OpenAI1.5.6/core1.2.5/OpenAI6.49.0。全部synthetic，未读取真实.env、未访问收费模型。

- `original.json`：根任务首次正确timer采集的26例，原始SHA256=`4da0599141045f7cf9440c41bdec4e0da00e35ee113bd2baa0276b41caf3337f`；保持bytes不变。无效clock-002留在.local，未加入这里。
- `baseline-replay.json`：使用新增固定source/lock/compiled/SDK guard，另行重采26例；recipe/wire/result/effective/maxActive与旧26逐项一致。原随机退避不要求逐点一致，保留实际观测。首次旧文件没有recipe哈希，不追认当前recipe为首次采集字节；重采建立可复放来源链。
- `supplement.json`：独立审查发现差异后的27组原HTTP补证：媒体类型/204/空body/严格JSON/Buffer对象及array-like/错误包装/ISO Retry-After/timeout阶段/EOF/SDK环境字段。所有fetch都改写到子进程自己的loopback，原意图URL保留；包括fallback到api.openai.com的用例也绝不外呼。
- `request-bytes.json`：原真实HTTP请求raw bytes的base64；4维整数、中文/emoji、孤立UTF16代理字符。Python请求应逐byte一致。
- `manifest.json`：绑定以上4文件、4个Node capture/guard脚本、固定source/lock/compiled及SDK关键文件hash。旧26compiled hash与新guard一致。`embedding_manifest.py` 校验原26不可变、重采对照、来源与全部artifact hash。

源guard校验TS规范LF bytes、lock规范LF bytes、原compiled hash，以及11份固定SDK关键文件/精确版本；同时保存Windows导出原bytes hash与换行事实。capture脚本的clock hook只加速**直接调用方**为p-retry的延迟；HTTP/fetch计时器正常运行。27组中的timeoutMs=100只用于诊断100ms header期限和300ms delayed-body，不冒充默认600秒超时实测；Node原生connect10秒、headers/body idle300秒由固定官方源确认，未长时等待穷举网络。

```powershell
node scripts/legacy_v3/embedding_capture.cjs .local/legacy-v3 <新输出文件>
node scripts/legacy_v3/embedding_supplement.cjs .local/legacy-v3 <新输出文件>
node scripts/legacy_v3/embedding_request_bytes.cjs .local/legacy-v3 <新输出文件>
.venv/Scripts/python.exe scripts/legacy_v3/embedding_manifest.py
```

三个capture均拒绝覆盖已有输出。不得为通过测试覆盖golden或把Python结果写成原结果。源码版本、SDK private行为变化时先补原版证据；本文不把有限样例说成完整OpenAI SDK或跨平台复刻。
