# v6 配置、迁移与应用接线记录

2026-12-01，**implementing，尚未整版验收**。先行映射0d7de57已push且PR12关联Issue11后才采证/实现。
固定原v6 `95917a30f695cb8df97e1f7f0060aeba033b50ab`；移植、不顺便优化，未知先查原版。
本记录仅说明root范围，不代替审核/文档/HTTP专题或完整CLI/CI验收。

## 原构建与证据

- `.local/legacy-v6`仅导出52份TS/配置示例/锁/DDL等；原Node22.23.2、pnpm12.5.1 frozen安装13.9秒，Nest build退出0，133编译文件。无实际.env/个人样本/运行卷；构建manifest原bytes SHA `a97a8b35efac4861e60e84a2eb02bdf86e5daa461de5b03ee1289b68b54e28da`。
- `scripts/legacy_v6/config_probe.cjs`调用固定编译版isRequireApproval，16项缺省、字符串及直接DI布尔/null/数字结果；唯一精确字符串false关闭。原DocumentStatus枚举同次记录。`tests/fixtures/contracts/v6/config/original.json`绑定recipe/源manifest。
- `schema_probe.py`只读原专用PG表：9列、2额外非唯一索引加PK、无FK/额外CHECK；schema/original.json绑定源manifest/recipe。SQL内部char经psycopg为str，Python asyncpg为bytes，测试查询仅将constraint tag投影为text，结构断言不放宽。
- 原3107/3108默认/免审HTTP仅接PG/Mongo，外部索引/MQ/RustFS关闭，启动6个只读请求确认root/count/current；不把此过程称真实消息链验证。B另归档完整HTTP，A/C使用独立新库，不改此处业务数据。

## 最小变更与局部验证

| 需求 | 实现及边界 | 实际结果 |
| --- | --- | --- |
| 审核开关/状态3 | Settings独立literal比较，模型补3；原始DTO标签到业务层；不改其他开关解析 | 16原观测+env/enum共18RED、1证据校验pass；实现后与raw视图/旧config36passed |
| 新metadata保留raw status | to_document/MetadataRepository.get显式raw_status=False，旧读取仍严格；只新workflow使用True | 首红测试遗漏content_id为setup失败；补合法输入并还原旧函数后002两项正确TypeError RED，再GREEN；不把第一次算行为证明 |
| 审核表迁移 | 0002创建原表/索引，0001不改；baseline拒绝无版本review表；不自动建表/stamp | 3RED/1证据pass→首6pass/1char投影差异→窄修测试后新旧7passed/2.03秒。新空库/v5升级/旧行保留/重复pending/无FK/raw9/回退/重复upgrade均通过 |
| 文本写PG复用 | node_utf8_string公开至core.text，旧storage_models显式重导出 | 与HEAD原函数AST完全同、旧import对象identity同；textmetrics与视图27passed |
| 业务错误 | ReviewNotFound404、ReviewNotAllowed/DocumentWorkflowRejected400，旧InvalidDocumentChange仍脱敏500 | 3行为RED→4GREEN；之后新旧HTTP由B验证 |
| 审核装配 | reviews路由先挂，同一PG/IDs/Clock/publisher；可注入ReviewStore；自定义docstore无reviewstore时明确未配置500，不偷偷建默认DB | 2RED→新旧生命周期8passed/5.13秒；正常/异常退出释放app.state.review_services |
| 文档/上传接线 | 显式publisher/require_approval，publish最小ReviewSubmitter；PATCH用原raw内容视图；archive/save-draft保留raw参数一次解码 | 接线后wiring/errors6passed，完整文档读写需C窄接点完成再联验 |
| URI错误顺序 | normalize保存raw，prepare_request_body后validate_document_path；只新review/状态路径 | B原18URI对照后实测通过，JSON错误先于URI，坏参数method也400，旧传输规则未重写 |

局部日志保留`.local/v6-config-*`、`v6-metadata-*`、`v6-migration-*`、`v6-errors-*`、`v6-wiring-*`。
失败/中间结果保留，不合并成一次全绿声明。三专题代码仍在并行推进，尚未完整静态/覆盖/真实全套、
独审、正式CLI、包/许可及Linux CI；不能据本表合并PR或开启v7。
