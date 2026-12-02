# v8 Python技术依赖选择

2026-12-02；先行映射2a982086已提交，固定原v8原锁构建成功。以下是SDK适配候选的D层选择，不表示已完成原R或生产实现。遵守移植、不优化、先映射；原运行时仍只用于取证，生产不依赖Node。

| 原技术 | Python精确依赖 | 已核官方依据与待适配边界 |
| --- | --- | --- |
| ioredis5.11.1 / RESP命令 | redis==6.4.0 | [版本发布信息](https://pypi.org/project/redis/6.4.0/)、[固定版本async客户端源码](https://raw.githubusercontent.com/redis/redis-py/v6.4.0/redis/asyncio/client.py)。使用成熟客户端；原offline queue/递增重连、maxRetriesPerRequest3、QUIT及宽参数转换需原D/R；不直接继承Python默认重试或把aclose当QUIT |
| 实际Mailer peer nodemailer9.0.5 | aiosmtplib==5.1.3 | [版本发布信息](https://pypi.org/project/aiosmtplib/5.1.3/)、[官方API](https://aiosmtplib.readthedocs.io/en/stable/reference.html)。Python3.12满足要求；支持实际SMTP/TLS/AUTH和bytes消息，默认timeout/STARTTLS/错误类型不能当原Nodemailer语义，须原D/R后窄适配 |

两库只承担技术协议。EmailService保持原subject/text/html/链接；激活双键与reset TTL业务仍在identity，AuthService负责源catch和cleanup顺序，不让client承担新增补偿。生产不使用静默no-op；模型和SMTP采证仅回环。

由root统一更新pyproject/uv.lock与原许可证，保留所有旧锁版本；C读取实际已安装SDK和元数据后再实现。安装成功、版本/许可原bytes及后续验证分别记录，不能把选型表当通过的运行证据。


## 实际依赖与许可核验

候选0.8.0 uv锁95；v7原92外部package完整条目不变，只新增上述两库，未批量升级。67许可/NOTICE/manifest一致；旧59原bytes/记录不变，新8份包括两Python库、ioredis/Mailer/Nodemailer和此版DTO所用Nest common/TypeStack两库。独立审计`.local/v8-package-independent-audit.json`：61份完整本地原bytes、2份历史连续原许可段、4份历史URL仅核accepted Git原bytes（本轮未重新下载）。1306旧fixtures逐字节匹配main。平台包验证另记验收，不由静态许可结果推断。
