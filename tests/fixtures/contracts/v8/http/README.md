# v8 原 HTTP 与 DTO 证据

固定 Nest `7c36ac86e3860f240c0dc9740177c6d505aaff52`；先行映射提交 `2a982086` 后，原锁 Node22.23.2/pnpm12.5.1 构建85源/232编译，经统一静态门禁才采集。全部身份、密码、邮件地址和 JWT 都是专属测试数据，SMTP只指回环合成sink。

- `default/`：452条真实HTTP，原默认审核、邮箱验证false，PG/Mongo `knowledge_hub_legacy_v8_http`、Redis DB1；54个去重状态。
- `email-verify/`：27条真实HTTP，精确邮件验证true，独立PG/Mongo `knowledge_hub_legacy_v8_verify`、Redis DB2；38个状态。
- `no-review/`：19条真实HTTP，审批精确false，独立PG/Mongo `knowledge_hub_legacy_v8_no_review`、Redis DB4；21个状态。
- `sdk/`：14个原DTO共632个direct输入，加13个命名query String转换；包含实际compiled verifyEmail参数metadata和依赖哈希。它不是HTTP；`__undefined`/`__number`仅collector保存JS值的显式标记。
- `source-build.json`与根`manifest.json`绑定原source/compiled和本目录135个原文件。每份输入、raw.jsonl、observed.json、state文件、来源及采集manifest均按原字节复制，不从Python输出生成expected。

HTTP记录包含每次请求/响应原字节和headers、时间窗口、合成setup SQL、前后PG/Mongo/Redis状态、原返回ID/JWT与Redis中token/code的绑定。用户表包含合成密码哈希；不得把这些随机哈希当固定密码算法输出。Redis PTTL是实际读取时剩余期限，保留读取顺序，不声称跨存储快照事务。独立SMTP wire归C/root档案，本目录不冒充已验证SMTP所有回复和断线行为。

41个业务操作各用匿名/USER/REVIEWER/ADMIN/空角色采集；另包括DTO/URI/body/角色错误竞争、query与表单数组、大小写和编码路由、管理成功和失败残留、角色重复、资料/改密、邮箱激活/重置/logout、当前用户实时变化、默认和免审文档路径。没有开启Rabbit/ES/Graph/RustFS，不能据此声称三管线已验证。

重跑入口：`python -m scripts.legacy_v8.launch`准备并启动专属实例，`python -m scripts.legacy_v8.http_capture --mode ... --output <新目录>`，`python -m scripts.legacy_v8.http_sdk_capture --output <新目录> --node <固定Node>`。launcher拒绝覆盖已有PG/Mongo且核Redis空库/owner；capture再次核source、库marker和Redis owner，只有读Redis命令。既有数据库已有本次末态，禁止直接重跑setup或静默清库。任何recipe变化须完整静态后重新真实采集，并保留已有原证据。

本档案是冻结原R基线；后续Python RED/GREEN、921项限定联合结果与动态值验证边界见[HTTP实施记录](../../../../../docs/versions/v8/http-implementation.md)。独审、完整门禁和整版验收另行记录，不改变本档案原字节。
