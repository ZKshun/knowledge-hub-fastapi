# v7 原 HTTP、DTO 与 Bearer 证据

固定源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，Node22.23.2，原锁 Nest 构建68源/181编译。先行映射 `48c65e96` 后才运行；[专题映射](../../../../../docs/versions/v7/http-mapping.md)。所有请求、密码、JWT密钥与数据库均为合成测试数据。

- `default.json`：405次真实原 HTTP，默认开审，PG/Mongo独立库；包含请求原字节、响应原字节/headers、输入绑定、51份去重前后存储视图。
- `no-review.json`：19次真实原 HTTP，`DOCUMENT_REQUIRE_APPROVAL=false`精确值，另一个独立PG/Mongo库；23份存储视图。
- `sdk-inputs.json`、`sdk.json`、`sdk-manifest.json`：151次原ValidationPipe direct与25次原Passport Bearer direct；不是HTTP，输出含实际依赖文件hash。
- `source-build.json`、`manifest.json`：原导出/编译文件、原recipe与以上原始输出的SHA256。全部JSON按采集原bytes复制；没有从Python实现生成expected。

原HTTP实例禁用Rabbit/ES/Graph/RustFS，embedding/chat配置只指向已授权回环合成服务；本证据不声称验证了三管线。使用原DDL，包括源seed，再通过原register/login建立五种合成角色；显式SQL仅改变这个专属库中的测试身份状态，逐条记录setup和原前后状态。存储视图排除密码哈希，HTTP输入中的密码/JWT均为本测试专用。

可重跑入口是 `python -m scripts.legacy_v7.launch`、`http_capture`、`http_sdk_capture`。launcher在初始化时拒绝已有PG或Mongo库、拒绝占用或不可绑定端口，启动时复核源hash和owner marker；输出目录必须不存在。既有数据库不可直接重采setup；独立复审应另分配空库/端口或明确批准恢复本次合成before状态，不能静默清库。采集recipe变化必须重新运行原采证。

首次3113/3114属于Windows保留端口，只有listen失败日志，无HTTP结果；保留在`.local/v7-http-*-start-001`。当前43113/43114来自实际短暂bind检查，随后真实启动；SDK002在新launcher hash下重新运行，SDK001保留历史。生产实现不依赖这些端口。

原424与Python双库回放已经完成；下面14条续采补齐50 MiB与actor显式覆盖HTTP，最终合并范围验证和旧版本认证衔接另见实施记录；本档案不能被称为整版accepted。

`review-regression/` 保存旧 v6 的64个审核DTO body原字节交给固定v7 ValidationPipe的独立结果，36个身份字段删除导致的旧断言变化依此承接，旧v6文件不改。`additional/` 是默认405末态核验之后的14条真实HTTP续采，父文件hash固定：actor缺省/null/显式/空、真实TXT上传与50 MiB+1 multipart。大正文只存固定生成规则、长度与SHA，不存重复50 MiB；匿名只发声明头即收到401，认证请求确实发送完整正文并获413。这里不伪造“匿名完整上传后413”的观察。
