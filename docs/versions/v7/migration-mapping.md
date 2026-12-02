# v7 显式身份迁移与原初始化映射

这是移植不是重写；原表、约束与seed值不调整。固定源及原采证见[身份存储映射](identity-storage-mapping.md)和[原证据](../../../tests/fixtures/contracts/v7/identity/README.md)。本文件在0003实现前补明工程迁移边界。

原init.sql共12条，前4条为既有document/review；新增第5–9条建立kh_user/kh_role/kh_user_role及索引，第10–12条是3 role、3 user、4 link的三个批量INSERT，均仅ON CONFLICT(id) DO NOTHING。实际PG catalog为20列/7索引/2FK；seed密码123456原bcrypt验证三项为true。原逐条初始化无额外事务，username/pair冲突前面的批次已提交，此事实原seeds.json保留。

Python0003承接0002：按原DDL建立相同列序/类型/默认/null/约束名/索引与原三批seed，不改原值，不从测试fixture运行时读DDL。与既有Alembic工程一样，由显式迁移调用者的事务包住本次升级；失败回滚0003全部变化。这个显式工程事务不移植到register、login或业务save。迁移不接管无版本的三张身份表、不自动stamp，不在应用启动建表/修seed。已版本库若存在冲突对象仍失败，不用IF NOT EXISTS掩盖。

验证：原catalog逐项对照，原seed仅投影不同运行时间并单独断言数据库时间不空；旧document/review/操作日志行原样保留，升降级/up重放、删除seed后重复head不自动修复；已有无版本身份表拒绝且保留原数据；版本0002中冲突身份表导致事务失败、0002版本和原有对象保留。当前原R到位，Python测试与实现尚待执行。
