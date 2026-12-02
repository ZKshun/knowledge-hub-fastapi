# v6 HTTP/DTO 实施证据

2026-12-02状态：本 scope 代码、tests、recipes 已冻结，限定验证与独立审查已通过，见[验收记录](acceptance.md)；整版门禁尚未关闭，未宣称验收。移植不是重写，不顺便优化；先映射再代码；不确定先查固定原版。
先行映射 `0d7de5731011666a83a9fb8db8ff0a1a6455cf40` 提交推送后才采原 HTTP 与写代码。
固定原源 `95917a30f695cb8df97e1f7f0060aeba033b50ab`，详见 [HTTP 映射](http-dto-mapping.md)
与 [原证据说明](../../../tests/fixtures/contracts/v6/http/README.md)。

## 需求与实现落点

| 需求 | 文件与职责 | 保留的源行为 |
| --- | --- | --- |
| R6.1 状态输入 | `modules/documents/schemas.py` | enum 增加 PendingReview/3；create status 标签保留至业务，不在 command 转换时提前拒绝 |
| R6.2 审核决定 DTO | `modules/reviews/schemas.py` | unknown 字段先报，reviewComment→reviewerId→reviewerName 错误顺序；null/missing 跳过字符串检查；没有新增 reviewer 必填规则 |
| R6.3 审核列表与响应 | 同上 + `modules/reviews/router.py` | query status 是任意字符串；JS Number 转换与 page/pageSize 约束顺序；九字段 camelCase 与 UTC 毫秒日期 |
| R6.6 七审核入口 | `modules/reviews/router.py` | POST 201、GET/HEAD 200、metadata-only 返回；pending-count 是 HTML 数字文本，current 无记录是空 bytes 而非 JSON null |
| R6.6 URI/优先级 | `modules/documents/transport.py` | 仅新增 v6 路径匹配 raw 静态段、一次解码参数；JSON parser→URI→DTO；编码斜杠仍为一个参数 |
| R6.6 旧 HTTP 衔接 | 三个 `tests/contract/test_v1_*` 与 `tests/support/v1_replay.py` | 旧输入和原 golden 保留；变化由 v6 重新运行证据说明，仍比较双库完整状态与原 D019 恢复边界 |

根负责装配 `ReviewServices`、错误映射、两个 documents 新入口及 JSON 后的 URI hook；
审核服务/仓储由审核范围负责，文档流程/存储由文档范围负责。没有把这些职责塞入 DTO 或路由。
无新权限、鉴权、业务重试、审核事务或补偿规则。

## 原运行证据

原 3107 默认开启审核、3108 精确字符串 `false`，分别使用本项目独立 PG/Mongo 库。
RustFS/MQ/ES/Graph 禁用；这些观测证明 HTTP 与双库，真实三管线由整版 E2E 验证。
原 build manifest 绑定 52 源/133 编译文件，Node 22.23.2、pnpm 12.5.1、原锁，未读取真实 `.env`。

- 主组 215 请求：108×400、52×404、47×200、6×201、2×500。保存输入/raw bytes/headers。
- URI 18 请求：编码静态段不匹配、编码斜杠参数、一次解码、非法 percent/UTF8、错误 method 与 JSON 优先级。
- 免审 18 请求：免审 Published 创建和重复发布、正文 PATCH、显式审核仍可用、审核中发布仍 400、批准/归档/草稿/删除。
- 历史 75 请求：每次独立植入旧 before-state，发送完全相同的旧 request，保存原 v6 响应与 PG/Mongo 状态。
- 额外 9 断言输入及 1 创建 setup：null 字段、whole-float/bool/enum 标签、多字段错误与 form 数字字符串。

所有原 JSON/recipe/build/旧输入 hash 保留在 `tests/fixtures/contracts/v6/http`。
URI 首次采集 001 只因 recipe 异步读取 hash 的静态检查调整而重采 002；原应用/输入未改，001 留 `.local`。
回归库只接受 `knowledge_hub_legacy_v6_regression`，Mongo 故障精准匹配 `kh-v6-http-regression` appName；
Python 每次回放创建独立 appName，先检查没有其他活动 failpoint，只关闭自己设置的故障。

## 实际 RED、修正与验证

1. DTO 类型接口声明后的行为测试：129 项中 **78 failed / 51 passed**；实现源校验后 129 passed。
   四项 create 标签 command 仍在旧转换层提前拒绝的 RED 后，改为 raw status 透传，合计 **133 passed**。
2. 新 COUNT 原 200、Python 旧无路由 404 的 RED；另 18 URI 与真实 PG/Mongo 的 RED。
   根接入 URI hook 和新 documents 路由后，URI 与 133 DTO 联合 **134 passed / 3.16 秒**。
3. 首次完整局部回放 **135 passed / 2 failed / 95.63%**：原 current 空 HEAD 没有 Content-Length，
   Starlette 自动加 0；只移除该空 HEAD 的 header，GET 的 0 保持。另一个是免审测试错传 Python boolean false，
   已改为原精确字符串 `false`，没有修改生产开关语义。
4. 第二轮 **136 passed / 1 failed / 95.71% / 21.24 秒**：免审 18 与 URI 18 已通过，主 215 到 `route-13`
   暴露审核查询 generic-plan 参数问题，见下节。未把这轮写成完整 251 通过。
5. 历史 HTTP 衔接 **185 passed / 0 skip / 72.67 秒**，包含 75 原请求真实双库回放、旧 DTO/transport
   及新增 hash 门禁；日志 `.local/v6-http-regression-green-001.log`。没有单独声称旧测试修改前 RED。
6. 10 个 owned 生产/采集脚本 strict mypy 与 owned Python Ruff 已通过。曾把旧非 typed 测试直接送入
   strict mypy，得到既存未注解/import 路径错误；项目正式 mypy 入口是 src/scripts/migrations/comparison，
   没有为这次检查扩大修改旧测试的类型范围。后续最终检查按正式入口执行。

### 仓储参数边界（修复后已完整回放）

`route-13` 输入编码斜杠，原500、Python第二轮200空。独立随机 schema 实验确认：首次非法 bigint
查询报错；多次有效空查询后 PG 切换 generic plan，空 pending partial-index 可使文本 CAST 不执行。
原 Node 参数由服务端按 bigint 推断，在 Bind 阶段拒绝同一输入，不受该扫描短路影响。
诊断 `.local/v6-http-bigint-plan-diagnostic.{py,json}` 保留 custom/generic plan 计数和参数类型。
审核仓储作者已以单条查询参数锚点窄修，保留 generic plan；HTTP 不特判 ID、不关闭 prepared 缓存。
修复后 251 原 HTTP 全匹配，连同 133 DTO 为 **137 passed / 0 skip / 21.58 秒 / 95.71%**，
新 reviews router/schema 各 100%，日志 `.local/v6-http-full-003.log`。

### 历史行为变化的归因

75 原请求中，009/011/012/018/019/035/036/061/063 的状态或错误随 v6 改变。
010 重复 Published PATCH 的 publishTime 原 v6 实际不变，保留原边界。
null title/content/isPublic 仍沿数据库 500；null status 为新业务 400。enum 3 已合法，因此多字段 PATCH
不再报 status enum 错误；数字字符串仍非法，错误列表仅多了 3。未更改传输层原类型/次序断言。
原 D019 的 Python恢复行为继续显式检查，未用源未补偿状态覆盖已验收的恢复约定。

## 发布集成回归衔接

先补第9节映射，再重采原32发布与55 HTTP/消息输入，归档 `publish-regression.json` + manifest。
原 AppModule/ValidationPipe 与真实PG/Mongo保持不改，Rabbit仅替换确认成功的channel边界，调用原
ChannelWrapper编码消息；不是实际broker投递证据。临时HTTP仅回环随机端口，采集结束已关闭。
87条逐项绑定旧文件SHA、完全相同request/before，并保留原raw响应、双库状态和三路消息bytes。

共享 `test_publish_http.publish_app` 明确使用 v6 支持的精确 false 配置与真实审核依赖，只隔离
未变directPublish/codec/save机制，不全局关闭审核。实际变更两个文件 `test_publish_http.py`、
`test_publish_v4_http.py`；获准范围另两个 interleavings/BSON-boundaries 文件原样回归通过。

- 原Archived发布400→200；原未知9/-1仍400。不能把四状态合并成一个允许集合推断结果。
- 原v4四个Draft删除仍200但清除消息从两路变0；两项直接PATCH跨状态200→400，完整双库状态随新原R比较。
- 免审Published create投递三路，标题-only PATCH/GET仍无投递，只有正文出现才contentChanged；
  Published删除投清除。此点同时引用根已归档 `pipeline/no-review.json` 的三个原步骤，不凭新版测试自证。
- 保留三次SELECT→UPDATE→COMMIT→Mongo→publisher和数据库失败分支、无journal前置、BSON Code/扩展日期、
  两项save交错回写断言。v4消息现在逐条核三路全部bytes，Search构建失败时保留RAG/KG兄弟分支。
  Source在Search预览失败前已分配UUID，因此UUID绑定按RAG/Search/KG槽位，未发Search使用无外部输出的占位ID。

实际原装配RED **27 failed / 6 passed / 11.14秒**。首次衔接 **102 passed / 5 failed**：
一项测试误写标题重投、四项测试UUID槽位漏掉失败Search，按固定源与原R纠正，不改生产。
002因exchange测试映射笔误主动中断，没有完成结果；003 **107 passed / 0 skip / 41.39秒**。
后加old before/request原样断言与pipeline来源断言，2项再次 **passed / 1.58秒**，Ruff通过。
日志 `.local/v6-publish-regression-{red-001,green-001,green-003,final-hash-002}.log`。

## 格式与真实重采闭环

根全仓检查发现 `http_cases.py` 一处换行。2026-12-02先完整备份当前HTTP候选/raw与全部http recipes
到 `.local/v6-http-static-refresh-20261202/before`，然后仅格式化，AST逐字相等。
核3107库只含旧采集3个明确synthetic文档及其2审核记录，按这3个ID清理原专属库后重新运行原215。
旧/新215的输入、status、Content-Type、Content-Length和按既定ID/日期绑定的body全部相等。
原旧raw SHA `70ccc55f6e9230700904a27ad4a2c5363550ac66a0c0debbcf26703739a55750` 保留备份；
新raw SHA `e5124b26c1e19c74d68165e0f1faf666b3b37b8c59a472e1915e98d73ea0922c` 正式归档，
新 `http_cases.py` SHA `b85632574727b488960233307346c24bea865020d0592bea8d52a343ec934331` 由真实采集记录。
87发布只绑定自己的Python/Node recipe；共享verify_source未变。免审仅用request函数，其AST也未变；
18免审/18URI/87发布的raw没有替换。不存在只改hash冒充重新采集。

## 限制与后续

旧 v2 上传和 lifecycle 只读盘点未发现必改契约；按原测试留给完整回归，不预防性删改断言。
本报告185旧HTTP、137新HTTP/DTO、107发布是不同限定执行，不能冒称完整suite。
格式重采后的最终限定运行 **138 passed / 0 skip / 17.53秒 / 95.71%**，包含251原HTTP、133 DTO
及87发布归档hash，不把215次请求写成215个pytest项。新review router/schema各100%。
日志 `.local/v6-http-static-refresh-20261202/python-final.log`；22个Python文件Ruff格式/check、
11个生产/recipe strict mypy、Node host语法和15个本地文档链接通过。

独立审查、完整套件、正式CLI、Linux CI和整版验收由根聚合，不能由这些限定结果推断；
此处不提前声明 accepted。
