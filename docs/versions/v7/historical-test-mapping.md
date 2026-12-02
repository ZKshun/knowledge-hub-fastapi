# v7 既有测试的认证上下文衔接

这是移植不是重写，不顺便优化。固定原v7为全部文档和审核入口新增JWT，五个审核入口另查当前角色；旧测试仍须验证原有职责，不能因401提前返回而伪装通过。

| 既有验证 | v7必要上下文 | 保持的断言 |
| --- | --- | --- |
| ingestion lifecycle两项HTTP测试 | 显式注入单用户只读identity store，用真实应用token codec签名后发送Bearer | 对象存储后台初始化/取消/关闭顺序；解析取消不创建文档、事件循环可继续响应 |
| app request logging | 同一明确unit身份上下文 | 原文档store真实抛错、500、request-id、日志关联及私密正文不泄漏 |
| v6 review app wiring两项 | unit身份含ROLE_REVIEWER，仍走真实JWT和Roles guard | 共享IDs/clock/publisher和store、无意外DB构造、未配置review store显式500 |

只为上述边界单元测试添加显式helper，不使用autouse、不替换生产guard、不伪造数据库集成登录。身份模块本身及完整链路以真实三表/bcrypt/HTTP另验。诊断整unit首次2448通过/41失败，36项review DTO由固定原v7相同输入重采衔接；上表5项为新增身份校验提前拦截，修正上下文后须重跑其原文件全部断言。

## 原v6消息回归与当前完整HTTP的分工

固定v7已改变全部文档HTTP认证、操作者及审核DTO；v6的匿名HTTP及body审核人不能再作为当前HTTP合同。`test_v6_pipeline_e2e.py`保留原35steps/53msg/provenance与所有归档字节，把其两项历史E2E转为和已接受v3–v5相同的真实消费者回放：按原每步SQL/Mongo快照装载，只投递原AMQP bytes，核三路路由/属性/消息数、真实ES/图、9次原chat、无消息保留与空内容保留、晚到Search重投，以及消费者不写业务存储/不写journal。测试边界不经过HTTP，不是绕过生产认证。

当前认证→注册/登录/refresh→全部审核流程→三管线由新增v7两配置36steps/53msg完整真实HTTP覆盖；旧HTTP输入及其v7差异由B固定v7原重采。旧v6 HTTP回放函数和比较器保留供历史证据阅读，生产不设旧行为模式。root仅修改旧v6测试入口与`tests/support/v6_historical_pipeline.py`允许显式v6 source/原chat/调用数，不降低v3–v5默认断言；这组最终完整回归覆盖四代消费者。
