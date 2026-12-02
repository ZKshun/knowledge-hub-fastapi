# v8 HTTP、DTO 与身份入口实现记录

2026-12-02，B 范围：固定原 `7c36ac86e3860f240c0dc9740177c6d505aaff52`，先行映射 `2a982086` 之后采证并实现。依据[HTTP 映射](http-mapping.md)、[契约](../../contracts/v8.md)、[共享接口](interface-mapping.md)；[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)/[PR16](https://github.com/ZKshun/knowledge-hub-fastapi/pull/16)。这是移植，不顺便优化；本记录不等于整版验收、完整 CI 或合并。

## 1. 需求与原证据

[原档案](../../../tests/fixtures/contracts/v8/http/README.md)保留三模式 **498 HTTP**：default452、邮箱验证27、免审19；另 **632 DTO + 13 primitive**，不是 Python 通过数。原85 source/232 compiled、固定 SDK/recipe 与135原文件逐字节绑定；全仓静态门禁后才执行 R，没有从 Python 生成 expected。

| 需求 | 入口与本范围核对的结束点 | 原证据与失败边界 |
| --- | --- | --- |
| R8.1 用户管理 | users 11操作、profile、两种改密、角色分配；DTO→UserService→VO/message | 五身份逐路由；坏 DTO/URI/body/JWT/角色先后，重复角色/无效角色残留、raw path ID、软删关系保留 |
| R8.2 角色 | roles五操作；list/create四字段，get/update五字段 | 禁用/list排序、唯一冲突、有用户关联禁止删、宽 status 在 DTO 之后才入 PG |
| R8.3 统计 | GET users/me/stats→AuthUser→UserService两查询→四数字 | 当前身份、author统计与原数值 JSON；SQL/并发由身份专题另证 |
| R8.4 激活 | Public register→user已存→Redis双键→SMTP；verify query String→消费→PG→message | 精确 flag true模式、0/0先禁用、1/0未激活、重复token、缺/重复query与primitive边界 |
| R8.5 重置 | Public send-code/reset；原 DTO→PG/Redis/SMTP→message | 冷却、错误/空白/重复code；实际两键/密码hash与登录变化，旧token不撤销 |
| R8.6 旧身份 | logout仅消息；旧五auth与16文档操作仍走真实guards | 匿名/USER/REVIEWER/ADMIN/空角色；原400/401/403/404/500，默认审核与免审路径 |
| R8.7/8 接线边界 | IdentityServices(auth,tokens,users,roles)，由root单点装配 | 本范围不改config/迁移/store/AuthService，未开启Rabbit/ES/Graph/RustFS，不能代报三管线或正式CLI |

保留源缺陷：GET /users/me匹配动态id后500；编码静态段不变为page/list；truthy roleCode分页因固定TypeORM错误500。无新增endpoint、token撤销、角色事务、所有权过滤、邮箱约束或密码策略。

## 2. 实际文件与职责

```text
src/knowledge_hub/modules/identity/
  router.py          原五auth + verify/send-code/reset/logout四入口
  schemas.py         auth DTO、条件省略激活flag、MessageResponse/number边界
  validation.py      固定14 DTO字段顺序、Nest清理/Type/validation语义
  transport.py       auth/users/roles原路由规则、raw ID与query String
  guards.py          IdentityServices追加users/roles；guard算法未改
  user_router.py     新增11 users入口，静态优先，逐原await调用
  user_schemas.py    新增用户请求、VO/Page/Statistics响应与命令映射
  role_router.py     新增5 roles入口，全部ADMIN
  role_schemas.py    新增角色DTO、四/五字段响应
src/knowledge_hub/app/body_reader.py
                    重复表单[]同层合并，保留其余旧body规则
tests/unit/identity/test_v8_http_{dto,forms}.py
tests/contract/test_v8_http.py
tests/contract/test_v8_http_storage.py
tests/support/v8_http_replay.py
                    原请求/三库逐步对比与受限动态值绑定
scripts/legacy_v8/http_*.py、http_sdk.cjs
tests/fixtures/contracts/v8/http/
                    冻结原采集器与135份原字节
```

root拥有factory/body接线既有调用、AuthService、error_handlers、配置/迁移；A拥有models/UserService/RoleService/store；C拥有邮件与Redis。B未复制业务实现或额外包装公共store。原 MIT 派生来源在 validation.py 头部注明；Nest/common、TypeStack/class-transformer/class-validator、既有validator.js许可由root统一归档。

## 3. 请求如何结束，如何验证

```mermaid
flowchart TD
    A[HTTP原字节] --> B[body解压/JSON或表单/100KB]
    B --> C[原路径匹配与URI解码]
    C --> D{Public?}
    D -->|否| E[JWT→实时身份→Roles]
    D -->|是| F[原DTO与primitive pipe]
    E --> F
    F --> G[users/roles/auth原服务调用]
    G --> H[PG用户/角色/文档只读或原提交顺序]
    G --> I[需要时Redis/合成SMTP]
    H --> J[VO/消息/数字/空body原响应]
    I --> J
    B -->|失败| X[原状态/错误数组与未发生的后续副作用]
    E -->|失败| X
    F -->|失败| X
    G -->|失败| X
```

每条原请求依次在独立 PG schema/Mongo collection、Redis DB10/11/12重放；后者只允许空库设置本schema owner，并只清理该owner的键。SMTP在测试内只绑定127.0.0.1随机端口，不发送真实邮件，不占原DB1–6或root整链DB13–15。全部 PG/Mongo/Redis before/after、状态码/content-type/JSON结构或非JSON原bytes均比较，不用假认证跳过guard。

动态值先验证再绑定：雪花ID与ObjectId按实体行绑定，raw userId前导零保留；每个新密码hash对原输入和新旧hash实际bcrypt compare并核cost10，旧hash不能重绑；JWT验证同secret/HS256及五claims/expiry差。日期仍核格式与每字段变更/未变。Redis键/type/value/存在删除逐条核，真实token/code读取后才绑定；PTTL核原期限上界、持久类别及本轮耗时递减，允许2秒采样调度窗口，不忽略TTL或键缺失。HEAD空body各自对照同应用GET实际bytes的Content-Length，沿已接受v1 JSON语义比较。

## 4. 实际验证与未完事项

| 阶段 | 真实结果 |
| --- | --- |
| DTO初始RED | 600失败/46通过，真实行为断言，不只import缺失 |
| 首轮DTO实现 | 14失败/632通过；固定Nest prototype清理缺项，按原源码修，原golden未变 |
| DTO修正 | 646通过；旧177同跑823通过 |
| 新匿名路由 | 原17输入先17RED（404而非401），挂载/实现后17通过11.23秒 |
| HTTP首轮 | helper漏新lastLoginAt日期投影，未改生产；下一轮发现真实重复[]差异 |
| 表单窄修 | 六原输入1RED/5通过→六通过；合旧177+新646为829通过2.12秒。两次命令文件名笔误未收集测试，不记通过 |
| HTTP三模式 | 003为default helper前导零映射失败、另外两模式通过；仅比较器保留raw前缀绑定后004 default通过82.05秒。三模式498原请求分别已通过 |
| 最终联合门禁 | **921 passed / 0 skip / 263.00秒，10生产模块branch 96.81%**；含829 DTO/表单、新匿名17、三原HTTP序列3、旧v1传输72，不与前面重复次数相加。日志 `.local/v8-http-final-001.log`，独立coverage文件 |
| 静态 | 15 owned Python格式/check通过，10生产strict mypy通过 |
| 历史HTTP补充 | 旧v7匿名53 + default/no-review实库入口2，独立 **55通过/0skip/105.73秒**；未改旧测试/golden。日志 `.local/v8-historical-http-001.log`，不与921合计为单次结果 |

本范围独审、root正式全链路/CLI、完整suite、平台包/CI与PR合并仍按整版资料验收。没有声称任意嵌套qs值或全部Unicode邮箱/SMTP协议已穷举；本组SMTP只证明实际业务发送可用，C另核wire/错误。

### 历史入口盘点

旧DTO177与v1传输72已在921联合范围逐原断言通过；另旧v7两完整HTTP序列与匿名边界55通过，未出现需要改旧expected的差异。旧v3–v6 pipeline入口通过既有原AMQP承接helper，身份路由不参与其消息重放；旧document_lifecycle仍显式实际登录，v7 storage identity的三个must-not-call验证端口由root先行适配。旧v7完整pipeline新增email_verified列由root按固定v8无邮箱注册/seed原R先断言1再投影，其他字段不变。此处仅静态核接线，没有占用共享图/ES或声称重跑这些E2E。
