# 固定v7完整链路原始证据

源`84bc6b1054354b3b5bdff9a24e11f82fdbf07160`；source/build manifest内含68源与181编译指纹，recipeHashes绑定实际执行配方。所有账号、JWT、数据库、模型响应均为独立loopback合成测试，原seed密码123456为原项目公开测试seed。

默认审核20步骤/18消息、精确false16步骤/35消息；各另含register/login/me/refresh/reviewer login/reviewer-ids六个原HTTP及身份三表前后快照。53消息包含原routing、属性与base64/SHA原bytes；HTTP JSON按语义比较，非JSON按原bytes。chat为实际模型stub日志连续第24–26和27–32条原bytes（每模式3/6），包括免审两次故意模型400。原服务43116/43117使用worker47/48，不复用旧版本数据。

`.local/v7-pipeline-{default,no-review}-001.json`实际成功输出不作编辑后复制归档；`manifest.json`验证归档bytes。采证前全仓静态及独审通过，详细命令、失败原始记录和对应Python验证见`docs/versions/v7/pipeline-verification-mapping.md`。用户ID/时间/随机任务ID通过严格对应校验；不能删字段或把整token忽略。
