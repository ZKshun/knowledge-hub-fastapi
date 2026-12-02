# v8 历史验证边界适配

这是移植不是重写；旧原golden保持原bytes。新增AuthService三个原依赖必须显式注入，不能生产默认为空或测试全局绕过。

| 原验证 | v8适配 | 保留断言 |
| --- | --- | --- |
| v7直接构造AuthService且测试登录/旧注册/refresh | `tests/support/v8_identity_ports.py:unused_verification_arguments`显式三个端口、flag=false和可控random。任何端口被调用立即pytest.fail，而非silent no-op；A拥有的旧服务测试由A逐处适配 | JWT/注册PG/失败/旧trace断言全部保留 |
| v7迁移结构/seed | v7测试明确migrate0003；新v8迁移测试验证head0004、21列/7索引/源seed/旧行与升级降级 | 不改v7原结构golden；v8新增列由新证据验证 |
| root AuthService48原controlled trace | 仅register的共享采集DTO多出的code/newPassword未读字段不属于四字段RegisterCommand入口，比较时剔除这两个字段并显式记录 | 所有实际调用顺序、参数、邮件cleanup错误和响应完整比较；HTTP另以原498请求逐项验证 |

当前新配置192原输入回放已通过；迁移6真实PG通过；AuthService48原trace通过。均为限定结果，整版尚未验收。

`tests/support/v7_storage_identity.py`的同步身份装配没有app资源lifespan，现显式传同一个UnexpectedVerificationIO的三个端口；仅旧登录/guard路径使用，任意邮件/令牌操作立即失败。生产app默认仍无条件构造真实Redis/SMTP，支持显式redis_store/mailer注入且不关闭调用方资源。

旧通用migration与v6 migration测试的两处“当前head”断言从0003适应为0004，其他表/数据/回滚断言不变；v7精确结构比较则固定0003，二者目的分开。

旧v7完整管线身份快照使用当前UserRow会多email_verified。仅当旧expected不含此列时，比较器先断言实际新增列恒为1，再只投影这一列；seed/无邮箱注册的原v8同输入默认已由身份R和0004原结构验证。其他身份列、JWT、bcrypt、日期及actor消息比较不变。新v8整链expected含email_verified，必须完整比较而不投影。
