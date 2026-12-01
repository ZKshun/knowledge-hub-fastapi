# v5 GraphBuild / Neo4j 正式映射

日期：2026-12-01；阶段：**先行映射，原v5运行、Python实现与测试全部未运行**。
活动分支v5从已验收v4合并main `da60d315e888c7ba800b0b0fda9c9bcc1d051889`创建，
关联[Issue9](https://github.com/ZKshun/knowledge-hub-fastapi/issues/9)。固定原v5为
`bb867d5e75d1c62d0d25243dd2f636492663b0fa`，对照原v4固定
`3199525bd11e7ea78de1c20217bb0b2ebab44420`最终树；不能用v5 Git parent替代该对照。

**这是移植不是重写，不许顺便优化；先映射再代码；不确定先查固定原项目。**
本文承接[版本规格](spec.md)，与[抽取映射](extraction-mapping.md)、
[发布/MQ映射](publish-mq-mapping.md)共享模型和调用边界。Graph业务Cypher归pipeline模块，
技术驱动归integrations/neo4j，不新增图查询HTTP、恢复框架、Outbox、唯一约束或自动重建。

证据级别：S为固定应用源码，L为固定锁，D为锁定依赖源码，R为固定原运行。
本文已经核对S/L；Node6.2.0实际lib、选定Python SDK和全部R仍待正式采证。
官方current文档只作背景，不用于替代固定原运行或擅定异步重试默认值。
源行号简称G均指`src/pipeline/graph-build.service.ts`，完整源码/锁hash见第9节。

## 1. 源→Python职责与需求闭环

| 图谱要求 | 固定源入口 | Python最小目标 | 必须保持的结果/边界 | 验证出口 |
| --- | --- | --- | --- | --- |
| 独立连接与降级 | G38–62，pipeline.module.ts注册Graph provider | core/config.py集中配置，integrations/neo4j连接，app/pipeline.py装配 | driver构造在降级catch外，verify失败close后置空；不影响既有两ES状态 | G01/G02 |
| 按当前正文建图 | orchestrator.ts:112–134、183–211→G69 | 公开reader→orchestrator→GraphBuildService | BY_IDS全部加载后batch；ALL仅Published/未删，无新增order；空正文保留旧图 | G03/G04 |
| 清旧图后逐条写新图 | G80–149 | modules/pipeline/graph_build.py | 两session有序，7条原Cypher；不把全篇变成一个managed事务或bulk UNWIND | G05/G06 |
| 每块抽取与实体关系 | G151–171、237–308 | GraphBuildService调用共享Extractor | chunk先写，抽取错误替换空结果；实体name共用、aliases只初建、关系按有向端点合并 | G07/G08 |
| 批量/删除失败 | G184–228、orchestrator.ts:113–117 | GraphBuilder端口，worker继续原ack/nack | batch逐doc普通错误继续，直接delete错误可外抛；已写副作用不补偿 | G09/G10 |
| 删除后全局孤儿清理 | G203–224 | 同一业务模块第二删除query | 无MENTIONS入边的所有KnowledgeEntity都可删除；不限定本doc | G11 |
| 生命周期/取消及旧路径 | PipelineModule与既有应用生命周期 | app/pipeline.py、lifespan/factory最小接线 | 新Graph资源独立登记；不改RAG/Search；create/upload/PATCH/GET不触发KG | G12及发布/MQ联合E2E |

调用链为PUT发布→既有PG/Mongo→三路publisher→KG队列→consumer→reader全量加载→
GraphBuildService；本模块不改变HTTP响应、不写PG/Mongo、不直接操作Rabbit ack/nack。
图写入是否完成也不回写文档status或新建任务表。DELETE沿原请求ID传图谱删除；归档PATCH
没有新hook。BUILD_ALL是consumer已有类型支持，没有新发送入口或HTTP重建API。

当前Python已只读核对：pipeline/models.py的PipelineDocument.content为JsonValue，
Chunker/DocumentReader是既有公开端口；documents/pipeline_reader.py保留宽松正文及
DATETIME_AUTO；app/pipeline.py当前构造五依赖编排器及两个独立ES。新增Graph/Extractor
需在这些职责内最小接入，不让pipeline访问documents私有store或把v1恢复屏障套进KG。

## 2. 共享接口与文件候选（先行协商，尚未落代码）

与抽取、发布/MQ两位映射作者及根协商一致：orchestrator仅依赖GraphBuilder的batch/delete；
具体GraphBuildService保留build_for_document返回int供原逐篇行为和差分验证。示例均为
契约签名，不能因类型注解提前清洗原消息/正文。

```python
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from knowledge_hub.core.clock import Clock
from knowledge_hub.modules.pipeline.models import Chunker, PipelineDocument


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractedEntity:
    name: str
    type: str
    description: str = ""
    aliases: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractedRelation:
    source: str
    target: str
    relation: str
    weight: float = 0.5


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractionResult:
    entities: list[ExtractedEntity]
    relations: list[ExtractedRelation]


class Extractor(Protocol):
    async def extract(
        self, content: str, heading: str | None, document_title: str
    ) -> ExtractionResult: ...


class GraphBuilder(Protocol):
    async def build_batch(self, docs: Sequence[PipelineDocument]) -> None: ...
    async def delete_for_document(self, document_id: object) -> None: ...


class GraphBuildService:
    def __init__(
        self,
        *,
        enabled: bool,
        uri: str,
        user: str,
        password: str,
        chunker: Chunker,
        extractor: Extractor,
        clock: Clock | None = None,
    ) -> None: ...
    async def initialize(self) -> None: ...
    async def close(self) -> None: ...
    async def build_for_document(self, doc: PipelineDocument) -> int: ...
    async def build_batch(self, docs: Sequence[PipelineDocument]) -> None: ...
    async def delete_for_document(self, document_id: object) -> None: ...
```

- 三个归一结果模型和Extractor/GraphBuilder协议统一放`modules/pipeline/models.py`。
  它们表示原Extraction normalize后的结果，不替代provider响应的Zod校验；optional原字段
  已在抽取阶段补齐。Graph可内部将chunk_id传给write_extraction，不必可变地挂到公共结果；
  原chunkId参数、真假分支和每条写入顺序必须不变。
- `modules/pipeline/graph_build.py`承载GraphBuildService和7条业务Cypher；不为行数拆成
  无职责文件。若需要独立query常量文件，也仍属于pipeline业务，不能放通用Neo4j integration。
- `integrations/neo4j`只提供driver构造与窄run/close适配，具体SDK类型及`run_query`结果
  完成语义待第7节证据决定。当前不新建通用存储框架或先选SDK版本。
- GraphBuildService构造保存配置，initialize才创建driver，对齐G49调用时机；driver构造
  仍在verify降级catch外。app从Settings读密码SecretStr并只在装配边界取值，不新增日志输出。
- Clock只供G83文档/块ISO时间及G255每块实体ISO时间；Q7的关系createdAt保留Neo4j
  `datetime()`，不能用该Clock替换服务端时钟。
- DocumentReader拟追加`async list_published_documents() -> list[PipelineDocument]`；
  既有get_document不变。orchestrator追加必需`graph_builder: GraphBuilder`依赖与
  `async handle_kg_build(message_type: object, document_ids: object = UNDEFINED) -> None`。
  GET全部Published仍先PG查询、逐Mongo读取、完整返回后才build_batch；不加排序/懒加载/分页。

## 3. 配置、初始化与关闭（S/L）

| 阶段 | 固定源码 | 精确行为 |
| --- | --- | --- |
| enabled | G38 | ConfigService.get('NEO4J_ENABLED','true') !== 'false'；仅精确字符串false禁用 |
| 构造driver | G46–49 | URI默认bolt://localhost:7687、user默认neo4j、password默认password；neo4j.auth.basic；无额外driver配置；构造在降级try外 |
| verify成功 | G50–52 | await verifyConnectivity，随后记录连接日志；未创建schema/index/constraint |
| verify失败 | G53–57 | 提取error.message/String→warn→await driver.close→driver=null；close若抛出会跳过置null并向外失败 |
| module destroy | G61–62 | await当前driver?.close；没有先置null或应用级close重试 |
| disabled运行 | G69–74/G198–200 | build先日志并返回0，delete直接返回；不会创建session、分块或调用抽取 |

NEO4J_ENABLED false不等于不构造其它PipelineModule provider。Graph不可用和LLM未配置是
两种独立状态；有driver且非空正文时，抽取未配置错误才会在逐块catch中出现。

Settings目标字段为`neo4j_enabled`、`neo4j_uri`、`neo4j_user`、`neo4j_password`，分别保留
NEO4J_ENABLED/URI/USER/PASSWORD别名；password使用SecretStr，默认值仍为源码的password。
enabled沿pipeline现有精确字符串false规则；URI/user/password的空串不擅自回退或增加非空
校验。URI有效性检查保持driver构造阶段，disabled时不能提前因坏URI阻止启动。

源码未给session指定database/defaultAccessMode/bookmarks，也未给query显式timeout/retry。
这些默认必须由锁定Node driver实际源与原运行确认，再映射Python；不要先选一个Python
driver默认配置就当兼容。L：neo4j-driver、driver-core、bolt-connection均锁6.2.0。
应用代码只有session.run，没有beginTransaction/executeWrite/executeRead或commit/rollback调用。
因此已确定**应用没有包住整个build/delete的显式事务**；每个await run的提交、结果消费、
驱动自动重试/会话bookmarks与取消效果仍需D/R补证，不从API名字推断全部持久性。

`.env.example`的NEO4J_PASSWORD示例12345678与G48默认password不同，应分别保留。
compose新增neo4j:latest、7474/7687、APOC插件及apoc.*权限、data/logs卷；G所有Cypher均不调用
APOC。latest不构成固定服务版本证据：正式阶段必须记录实际镜像digest/服务版本/插件，
隔离数据，不能挂原volumes或用当前任意版本结果冒充固定原运行。

## 4. 会话与完整调用顺序

```text
buildForDocument(doc)
  无driver → 返回0（先于content检查）
  content?.trim()为空 → 返回0，旧图完全保留
  非空 → await deleteForDocument(doc.id)
           session D = driver.session()
           await D.run(Q1 删除文档/块)
           await D.run(Q2 全局孤儿实体清理)
           finally await D.close()
         D完整结束后才继续
  session B = driver.session()
  now = JS ISO字符串（文档及本次所有chunk共用）
  try
    await B.run(Q3 文档MERGE)
    await chunker.chunk(原完整正文及metadata)
    for chunk，顺序：
      await B.run(Q4 chunk+HAS_CHUNK)
      try await extractor.extract(chunk.content, chunk.heading, doc.title)
      catch普通抽取异常 → 日志，替换{entities:[],relations:[]}
      result.chunkId = chunk.chunkId
      await writeExtraction(B,result)
        另取一次JS ISO now（该块实体共用，不复用文档now）
        for entity：await Q5实体；count++；chunkId真值时await Q6 MENTIONS
        for relation：await Q7 RELATED_TO
        返回输入实体循环成功次数count
    返回各块count总和
  finally await B.close()
```

G80的删除使用自己的session，G82的build session在删除结束后才创建；LLM请求期间仍持有
build session。没有bulk UNWIND、并发chunk/entity/relationship写入或每块新session。
删除session与build session的创建均在相应try外；session创建失败时不存在后续finally.close。
finally.close错误可以覆盖先前操作错误；批处理看到的是最终抛出的错误，不要“保留更有用
异常”而改变原结果。

G115–120按三段条件处理publishTime：Date实例严格调用toISOString；非Date且JS falsy
（包括空字符串、null/undefined）传null；其余truthy值严格调用new Date(value).toISOString。
进入日期转换的无效值会抛，不同于orchestrator.ts:173–179的RAG toIsoDate（无效日期返回
null）。日期失败发生在Q3文档写入之后、chunker调用之前；不能把空字符串当作坏日期，
也不能直接复用已有Python _iso_date来吞掉KG实际日期转换的错误。
正文来自宽松reader时也可能是BSON/非字符串，content?.trim会按JS方法规则报错；应沿原
阶段核验，不在新DTO里强制str或提前拒绝整个加载批次。

## 5. 七条真实Cypher与参数

以下仅排版去除源码内注释/外层缩进，**查询语句及参数名按固定源**；正式wire fixture应保留
原模板完整字节，不能用本文排版文本重建冒充原golden。参数类型先写应用JS值类型，Bolt
原生INTEGER/FLOAT及null/undefined编码留给锁定驱动采证。

### Q1 删除文档及所属chunk，G203–214

```cypher
MATCH (d:KnowledgeDocument {id: $id})
OPTIONAL MATCH (d)-[:HAS_CHUNK]->(c:DocumentChunk)
DETACH DELETE c, d
```

参数仅`id: documentId`，不String、不canonicalize。正常HTTP发布id来自PG字符串；KG DELETE
的消息元素无运行时schema，可为原JSON非字符串。删除不存在文档仍会继续Q2。DETACH移除
文档/chunk相连全部边，不只HAS_CHUNK；不新增“共享chunk不能删除”的保护。

### Q2 全局孤儿实体清理，G216–224

```cypher
MATCH (e:KnowledgeEntity)
WHERE NOT (e)<-[:MENTIONS]-()
DETACH DELETE e
```

调用run时**没有第二个参数对象**。这是全库扫描孤儿，不限制documentId或本轮实体；仅有
RELATED_TO连接而无MENTIONS入边的节点也会被删，DETACH同时清关系。正式测试须隔离整个
Neo4j实例/数据库，不能像ES一样只约定独立docID就假定安全。

### Q3 文档节点，G86–104

```cypher
MERGE (d:KnowledgeDocument {id: $id})
SET d.title = $title, d.summary = $summary, d.categoryId = $categoryId,
    d.authorId = $authorId, d.status = $status, d.updatedAt = $now,
    d.createdAt = coalesce(d.createdAt, $now)
```

`id/title/status`原值；`summary ?? ''`；`categoryId/authorId ?? null`；`now`JS ISO字符串。
正常值分别string/string/JS number/string/string|null/string|null/string。0/false/空串不是
nullish，不能Python `or`替代`??`。先Q1删除原文档意味着正常重建createdAt也重置；不能按
“保留首次createdAt”注释自行改成跨重建保留。teamId/tags/isPublic等不落文档节点。

### Q4 块与文档关联，G126–149

```cypher
MERGE (c:DocumentChunk {chunkId: $chunkId})
SET c.documentId = $documentId, c.content = $content, c.heading = $heading,
    c.chunkIndex = $chunkIndex, c.totalChunks = $totalChunks, c.updatedAt = $now
WITH c
MATCH (d:KnowledgeDocument {id: $documentId})
MERGE (d)-[r:HAS_CHUNK]->(c)
SET r.chunkIndex = $chunkIndex
```

`chunkId`为已有chunker的稳定hash string；`documentId=doc.id`；`content=chunk.content`完整
分块文本；`heading=chunk.heading ?? null`；index/total是JS number；now与Q3同一次值。
没有DocumentChunk.createdAt或额外来源字段；Q4先于抽取，所以抽取失败仍留下块与HAS_CHUNK。

### Q5 实体，G259–275

```cypher
MERGE (e:KnowledgeEntity {name: $name})
ON CREATE SET e.type = $type, e.description = $description,
              e.aliases = $aliases, e.createdAt = $now, e.updatedAt = $now
ON MATCH SET e.type = coalesce($type, e.type),
             e.description = CASE WHEN $description <> '' THEN $description ELSE e.description END,
             e.updatedAt = $now
```

`name/type`原normalized entity字符串；description nullish→空串，aliases nullish→空数组；
now为writeExtraction另取ISO字符串。仅按name合并，不包含type/docID；命中时type非null
覆盖、空description保留旧值、**aliases不更新**。重复输入仍各run并count++，不去重；count
不是新增节点数。抽取schema已限定的类型不等于私有helper自行校验更多输入。

### Q6 块提及实体，G278–286

```cypher
MATCH (c:DocumentChunk {chunkId: $chunkId})
MATCH (e:KnowledgeEntity {name: $name})
MERGE (c)-[:MENTIONS]->(e)
```

仅result.chunkId为JS真值时执行；参数chunkId/name原值。没有属性/权重；无对应chunk时MATCH
可能零行，源码不检查run结果。count已在Q5成功后加一，不能从返回值推断MENTIONS确实创建。

### Q7 实体关系，G291–305

```cypher
MATCH (a:KnowledgeEntity {name: $source})
MATCH (b:KnowledgeEntity {name: $target})
MERGE (a)-[r:RELATED_TO]->(b)
ON CREATE SET r.relation = $relType, r.weight = $weight, r.createdAt = datetime()
ON MATCH SET r.weight = coalesce($weight, r.weight)
```

source/target字符串；relType=normalized relation；weight=`rel.weight ?? 0.5`，正常JS number。
权重0必须保留。MERGE只按有向端点和RELATED_TO类型，**不以relType区分多关系**；命中仅
更新weight，relation与createdAt保持。没有updatedAt、doc/chunk来源、置信度聚合。
createdAt来自Neo4j服务端datetime()，是Cypher时间值，与其它节点的JS ISO字符串不同；
不要为了统一时间表示全转字符串或全转驱动DateTime。

## 6. 失败、部分写入和批处理

| 失败点 | 已执行步骤/后续行为（S） | R级需观察的真实留存 |
| --- | --- | --- |
| 空内容/driver不可用 | return0，完全不清旧图 | 原旧图保留，无chunk/LLM |
| Q1失败 | finally close删除session；Q2/build未执行 | 此语句是否原子与已有图状态 |
| Q2失败 | Q1已await完成；关闭删除session，build未开始 | 文档/块已删而孤儿实体留存 |
| 删除close失败 | build session尚未创建 | 已删除结果保留与批处理继续 |
| Q3成功后chunk/date失败 | finally关闭build session | 新文档存在、块尚未写；旧图已清 |
| 第N块抽取失败 | Q4已成功；抽取catch→空结果→下一块 | 文档/块在，无该块实体，后块照常 |
| Q5/Q6/Q7任一失败 | 不在抽取catch中；当前文档立即退出，关闭session | 前面已写节点/边留存，后块未处理 |
| build finally.close失败 | 向buildBatch抛出，即使业务写入成功 | 图已完成但记录失败；下一doc是否照常 |
| buildBatch某doc失败 | G184–192顺序try/catch日志，继续下一doc；没有并行/结果数组 | 常规Error不导致整个BUILD消息失败 |
| DELETE消息某ID失败 | orchestrator112–117无逐ID catch，后续ID不执行 | consumer收到异常，走原nack路径 |
| loader失败 | BY_IDS或ALL先读全列表；失败时buildBatch尚未调用 | 不能先建前几个doc再失败 |

“常规Error吞掉”不能泛化成所有非法对象均ack：catch内error.message/String及doc.id日志
转换仍可能再抛；原运行须按阶段记录。Python CancelledError不应自动当普通业务异常吞掉，
但取消/关闭的跨语言等价边界需要正式采证/既定资源原则，不在本稿臆造Node取消语义。

并发消息没有应用锁、唯一约束、图版本、任务状态或补偿；不同文档共用实体/关系，其属性
受原写入顺序影响。Q2全局清理可与其它消息竞态。不能把注释中的“幂等”扩展成跨消息
原子/并发保证，也不能新增数据库constraint或恢复重放来改善这些源限制。

## 7. SDK映射待证：不从官方背景推定固定异步行为

Neo4j官方[隐式事务说明](https://neo4j.com/docs/python-manual/current/query-advanced/)指出结果
需消费才能保证提交；current手册另描述6.2开始对服务端标记为幂等的错误作一次自动重试。
官方[异步API](https://neo4j.com/docs/api/python-driver/current/async_api.html)示例明确分开
`await session.run()`与`await result.consume()`。本次读取current页面不能证明待选固定
异步SDK有相同配置项/默认值；尤其不能把同步手册的disable_auto_commit_retries直接写进
异步装配。这些仅提示需要核验的差异，不构成版本选择或retry开关的结论。

| 待证项 | 固定Node证据 | Python对应需核对 | 未证前禁止推定 |
| --- | --- | --- | --- |
| await run完成点 | 6.2.0 Session.run/Result then实现，真实RUN/PULL/summary/错误阶段 | 固定AsyncSession.run、AsyncResult.consume/error/close；窄adapter对齐await边界 | run返回即已提交，或一律close后才发现错误 |
| 自动重试 | 6.2.0 app未配retry，锁定driver/协议实际行为与故障次数 | 固定异步driver默认、可用配置和版本；先记录再最小适配 | 永远不retry、默认相同、或按手册直接关闭所有retry |
| 数值/空值 | JS number、undefined、null、数组、字符串在Bolt中的编码 | Python int/float/None及范围检查 | 把TS number直接当Neo4j INTEGER，给输入补类型校验 |
| 会话/数据库 | driver.session()无选项；默认访问模式、database、bookmarks和连接复用 | 官方异步driver实际默认/线程任务限制 | 默认指定某数据库、引入共享bookmark manager |
| 初始化/关闭 | driver构造、verifyConnectivity、verify失败close再置空；正常module close | 同步构造/异步verify/close异常与资源释放 | 吞构造错误、close失败仍置空、自动后台重连恢复 |
| 错误/取消 | 源常规Error与消息形状；请求断开和服务停止需分层观测 | CancelledError、session/driver清理与原已写副作用 | 将取消吞成业务成功或自动rollback整篇 |

原driver/lib目前未安装到固定v5隔离副本，不能读取其他版本库冒充6.2.0来源。正式阶段应
记录SDK package/文件hash、许可证、Node/Python实际版本、Neo4j不可变镜像digest/版本，
再用受控故障和真实服务验证。技术适配完成后业务仍按第4节逐条await，不新增业务retry。

## 8. 原采证矩阵与验证交付（全部未运行）

先固定源导出/原锁安装/编译manifest和隔离Neo4j；本次正式映射本身不授权运行或实现。
采集器候选`scripts/legacy_v5/graph_*.cjs`，原数据归档`tests/fixtures/contracts/v5/graph/`，
Python范围测试候选`tests/unit/pipeline/test_graph_build.py`、
`tests/integration/pipeline/test_graph_neo4j.py`。这些路径是实施落点，不表示文件已经存在。

| 编号 | 输入/屏障 | 原记录与Python严格断言 |
| --- | --- | --- |
| G01 配置/构造 | enabled false/空串/大小写、默认/空URI/用户名密码、构造失败 | 是否构造driver、verify/close顺序、错误名称/message、disabled下0session/0LLM |
| G02 init-close | auth/verify失败、verify后close失败、正常close、与两ES并行初始化 | 是否置null、是否向上抛、后续build/delete状态、资源释放trace |
| G03 空/坏正文日期 | null/空白/raw BSON或JSON非str正文；publishTime空字符串/null、合法/无效Date与truthy日期值 | trim错误在delete前；非Date空字符串/null传null；Date与truthy值严格转换，坏日期在Q3后；空内容保留原图且不调抽取 |
| G04 batch/加载 | BY_IDS重复/未发布/缺失，ALL只Published，坏Mongo/PG错误 | PG→各Mongo完整读取先于batch；无ORDER BY新保证；load错不先建前doc |
| G05 七query正常 | 两块、多实体、多关系；冻结应用时钟、服务端时钟另记录 | 创建D→Q1/Q2→closeD→创建B→Q3/Q4/Q5/Q6/Q7→closeB；query原bytes/参数关联 |
| G06 参数/SDK | JS number/零/浮点、nullish、undefined、原DELETE非str ID | 实际Bolt类型/Neo4j属性类型、run/consume/错误/提交；不只比最终文本图 |
| G07 抽取失败 | 第N块本地LLM401/400/超时/解析错，或无key | chunk先写；该块空entities/relations，后块继续；无旧图恢复 |
| G08 共享与重复 | 同名不同type、aliases更新、空description、同端点不同relation、weight0 | aliases只create、relation标签只create、weight更新、count按循环；重复无新增去重 |
| G09 部分写失败 | Q1–Q7逐阶段失败、chunk失败、delete/build close失败 | 真实图前后及后续query缺失；已写数据是否留存；普通batch下一doc继续 |
| G10 删除消息 | 多ID中第N次失败、未知type/坏length/迭代、错误message/日志转换 | 后ID是否停止、consumer实际ack/nack；不把Vector吞错规则套入KG |
| G11 孤儿/竞态 | 不属当前doc的孤儿、别docMENTIONS保护、并发清/建/乱序 | 全局Q2实际影响，原关系留存/覆盖；不加锁/constraint/版本栅栏 |
| G12 应用联合 | 三路publish/delete、禁用Graph、模型失败、应用取消/正常退出 | 新真实Neo4j+PG/Mongo/Rabbit/ES/合成LLM链路；create/upload/PATCH/GET零KG；旧行为回归 |

必须隔离整个Neo4j实例/数据库：Q2是全局清理，不能沿用“只按自有docID操作共享图”的
测试假设。其它旧数据库、v4队列/ES/对象与服务不动。只用合成文本，不读源样本PDF或真实.env。
原query模板保留完整字节、参数类型与调用/异常阶段；每份记录绑定source/lock/compiled/SDK/
recipe/input/output hash。不得用Python图快照充当原expected，不能把普通mock driver验证
写成真实Neo4j通过。只有生成时刻/随机ID按约定核对格式与关联；节点属性类型、关系类型、
提交和失败时序不能整体归一化删除。

每个实现子步骤按源证据→有意义RED→最小实现→定向GREEN→独立审查推进；来源不支持
的新行为不做“顺手修复”。全R未跑时不宣称Graph功能完成，后续结果按证据追加到本版记录。

## 9. 固定源码与锁锚点

SHA256针对Git blob LF原字节；后续导出若CRLF转换，须另存export hash并核normalize后的
blob hash，再绑定完整compiled树，不把目录名legacy-v5当成版本证明。

| 固定v5路径 | Git blob | SHA256 |
| --- | --- | --- |
| src/pipeline/graph-build.service.ts | 7c6c5f4ce52af8368f4e446f18f478ff5bf6e2b5 | 835a36b4efd9f894232574b4475c18bf7387c3bcdd147d2bab29074124fbda7e |
| src/pipeline/pipeline.orchestrator.ts | 31364acb2453cf3d94ffef6acbca2707f416a95c | 38f367c6f8566490b07fc39c585528db6a98bc7738b1301e269393d412a48137 |
| src/pipeline/types/pipeline.types.ts | 362179ded63bd7684fb4f333e1ca2f8432050440 | 151e15f891c615a9ca70b149677b51eedb172593269b80cd9ed0e17e565f3741 |
| src/pipeline/pipeline.module.ts | e3818cba8a6151deb9b7fe6c7ba7f5211204cf2b | 7e00556f71eeb8f1579b4538785aa77ae9f90f7555ef1f15b98a4f29609adfe8 |
| src/pipeline/extraction.service.ts | b3e7d4deedc15f063769ed65cac33f351a6a15d4 | 4fb9319f6f600c979638c3d7ca90cf654586a2773ab4881ef1de8d0d4c5beacc |
| pnpm-lock.yaml | 2ff1cecececddd473b2bf8c71a459ff719a02267 | 35f774c455a5ac96a34d58b773ade096b6ad2133ea04ce8faf82edb766d1b959 |
| package.json | 08f724eb6b4c8f013e8f3482405069d8e34f18a6 | 55d0ad0522cf705f2aedd3d148c7aa317f1d1ab385abe8b71ab2fa1e071a68d2 |
| docker-compose.yml | feb1d9279d43b78a22e916bdb58c27895791a795 | 940ccfbcd7a5cb2a9227db91b82ade9629be5b60dd404b8db2df16932ec92cdb |
| .env.example | ff34412bfc0241c739988a543a7e7c2c4e452c65 | ed3914cfa4b1b6610b298cf454ddb507b135c30f5207b79b41169bde5aa56258 |

本文件只冻结已核定源规则、职责接口和取证出口。当前没有v5运行结果、依赖安装或实现通过；
先行映射审核提交后，才按根统一计划进入固定原采证和代码工作。

## 10. Task4 原运行补证（2026-12-01）

映射提交 `905be97f45cdc2552dd7c2e55e8b645baf717471` 后已获实施授权。固定导出/编译树
由 `v5-source-build-manifest.json` 绑定；以下新原记录位于
`tests/fixtures/contracts/v5/graph/`，各有独立 manifest，不能把本节读成整版验收。

- `calls.json`：51 个原服务调用/故障场景，七条 query 完整字节、参数、session与日志顺序。
  初次替身误绑定 CommonJS 顶层 driver 的失败记录留在 `diagnostics/unintercepted/`；
  正式记录绑定 default.driver，normal 必须实际执行 Q7，否则采集器拒绝成功。
- `driver-bolt.json`：真实固定 Node6.2 对合成 Bolt5.7 的六个场景。await Result等待summary；
  RUN错误且diagnostic._idempotent=true才重试一次，PULL错误与断链没有业务重试。
  固定 Python neo4j6.2.0 AsyncSession.run 的 attach_failed/一次retry条件与之对应；适配器
  每条 await run 后 consume，保持默认 auto-commit retry，不用managed transaction。
- `real.json`：独立 Neo4j2026.08.1（同digest原57687/Python57688）十步图状态与7种参数类型。
  JS number均为Neo4j FLOAT，Python仅在Bolt参数边界递归转float，bool保持；undefined对象键
  省略、数组元素为null。原await run后另一session能在写session关闭前读到已提交节点。
- `config.json`、`uri.json`、`uri-query.json`：源driver默认WRITE/home DB、fetch1000、pool100、
  建连30秒/获取60秒/寿命3600秒、无共享bookmark；实际18个URI解析结果已采。
  固定url-util先JS trim，保留scheme大小写；空host先报Illegal host，未知scheme报Unknown
  scheme。端口用parseInt前缀，无数字回7687；path不进入寻址。query键值按原字节trim，不
  percent decode，重复/空键值/不恰一个等号报源错误；bolt的非空query在构造期拒绝。
  Python URI参数校验/解码更严格之处由integrations/neo4j局部适配，不能提前改变失败阶段。

neo4j==6.2.0由根统一锁定安装；Neo4j与APOC实际2026.08.1，镜像digest为
`sha256:d8f4c156caa3af76499134947deb11d13042e471d9733060449f2a01eb7a248e`。
应用两处Clock和Q7服务端datetime仍分离。验证结果与未测范围见graph-implementation.md；
本节不声称全部G01–G12、CLI或CI已经通过。

### 独审M1：已归档TCP EOF错误消息

独审补证`drop-batch.json`使用未改原GraphBuildService/Node6.2 driver，合成Bolt peer在Q1
RUN后发送FIN；原batch resolved，失败日志为`Connection was closed by server`。旧六项
`driver-bolt.json`不变。Node固定`channel/node/node-channel.js:244–250`的end事件生成此文案；
Python6.2 `_async/io/_common.py`读到零字节抛`OSError('No data')`，再由`_bolt.py`包装为
read-defunct `ServiceUnavailable`。窄adapter只对这一已证原因链/读取错误形态还原原message，
保留异常传播与次数，不将DNS/TLS、write failure、服务器返回错误或取消统一改写。
