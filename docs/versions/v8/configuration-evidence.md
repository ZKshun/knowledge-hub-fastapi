# v8 配置与迁移实现证据

固定源7c36ac86，先行映射2a982086；这是移植不是重写。root配置配方读取真实编译AppModule的mail factory、RedisService构造、Auth flag及实际ConfigService，截获Redis构造参数而不连接。12字段×16原输入=192；源缺省/undefined、null、数字、布尔、空/非法字符串、数组与对象完整保留。

原config001成功后发现manifest未显式绑定ConfigService；补配方并全仓静态003/004后真实重采002，001保留不改。正式[raw](../../../tests/fixtures/contracts/v8/config/observed.json)、[manifest](../../../tests/fixtures/contracts/v8/config/manifest.json)由002原bytes归档。Python Settings保持raw/default，app.identity_config转换SDK选项，192回放通过0.81秒；不改旧pipeline数值函数。此项是配置转换，不宣称真实连接语义已验收。

0004只添加email_verified SMALLINT NOT NULL DEFAULT 1，downgrade只删列；不改0003。四初始真实PG测试全部因缺实现失败；首实现3pass/1fail揭示SQLAlchemy字符串默认输出`'1'::smallint`与原表达式`1`不同，按源使用sa.text('1')后4pass。追加原21列/7索引/约束/10seed比较与原CREATE IF NOT EXISTS在v7表不补列的真实验证，最终6pass/3.38秒。新测试保留旧文档、审核、journal、身份全部原行、定制角色、已删link；重复升级不重seed，降升/列冲突拒接管通过。列物理ordinal因显式ALTER追加不同，按列名比较定义，不改变公开字段或原DDL。

日志：`.local/v8-config-red-001.log`、`v8-config-green-001.log`；`.local/v8-migration-red-001.log`、green001/002及source003保留。未运行整版suite与最终独审，以上均限定结果。

后续限定验证：root三生命周期+48Auth+192config联合243pass/5.95秒；v7固定0003与v8当前0004迁移联合12pass/4.86秒；旧通用/v6两处head适配后7pass/3.52秒。factory挂两管理router后匿名新入口与wiring20pass/13.73秒。以上仍非整版suite；当前许可67原bytes（另补Nest common/class-transformer/class-validator三MIT），后续独审/CLI未完成。


## 旧配置导出回归（2026-12-02）

完整unit001为3628pass/4fail/75.20秒，四旧凭证redaction测试均在Settings.model_dump_json遇到新增邮件/Redis缺省UNDEFINED而无法编码。该哨兵是Python承接原ConfigService缺失值的内部表达，不改变192原工厂变换。先映射后窄修：缺失字段从配置导出省略，显式None仍保留，实例raw值及build_redis/build_smtp输入不变；新增raw MAIL_PASS/REDIS_PASSWORD像既有凭证一样不暴露于repr/JSON导出（字段exclude，不包装raw值）。四旧RED和新增直接缺失/null/凭证用例复核；不绕过原业务也不改旧测试断言。

正式CLI001未进入业务：合成env中MAIL_FROM带空格未加引号，被uv dotenv拒绝解析，Alembic因此采用默认localhost5432连接失败；harness还因subprocess默认GBK丢失原UTF8 stderr。原失败保留于.local/v8-cli-20261202_070559_682a37；恢复只读effective config明确证实uv默认端口而非PG55432服务故障。修harness生成带引号dotenv和显式UTF8，不改生产配置解析/数据库连接规则。诊断重试002误用了反斜杠env路径也保留，003原错误已保存bytes。
