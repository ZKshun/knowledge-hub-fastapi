'use strict';

// Fixed original service; all mutations are confined to the explicitly marked
// synthetic review database. Boundary faults/barriers are recorded in recipes.
const fs = require('node:fs');
const path = require('node:path');
const {createRequire} = require('node:module');
const DATABASE = 'knowledge_hub_legacy_v6_review';
const OWNER = 'knowledge-hub v6 review synthetic evidence only';
const STAMP = '2024-01-02T03:04:05.678Z';
const DOC_ID = '101';
const REVIEW_ID = '201';
const BODY_ID = '65a000000000000000000001';

async function main() {
  const exported = path.resolve(process.argv[2]);
  const output = path.resolve(process.argv[3]);
  const req = createRequire(path.join(exported, 'package.json'));
  req('reflect-metadata');
  const {DataSource} = req('typeorm');
  const mongoose = req('mongoose');
  const {EJSON, ObjectId, Code} = createRequire(req.resolve('mongoose'))('bson');
  const {DocumentEntity} = req('./dist/document/entities/document.entity.js');
  const {DocumentReviewEntity} = req('./dist/document/entities/document-review.entity.js');
  const {DocumentContent, DocumentContentSchema} = req('./dist/document/schemas/document-content.schema.js');
  const {DocumentReviewService} = req('./dist/document/document-review.service.js');
  const plain = value => value === undefined ? {$undefined: true} : EJSON.serialize(value, {relaxed: true});
  let trace = [];
  const data = new DataSource({
    type:'postgres',host:'127.0.0.1',port:55432,username:'kh_test',password:'local-contract-only',
    database:DATABASE,entities:[DocumentEntity,DocumentReviewEntity],synchronize:false,
    logging:['query','error'],logger:{
      logQuery:(query,parameters)=>trace.push({kind:'sql',query,parameters:plain(parameters||[])}),
      logQueryError:(error,query,parameters)=>trace.push({kind:'sql-error',message:String(error),query,parameters:plain(parameters||[])}),
      logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){},
    },
  });
  let mongo;
  try {
    await data.initialize();
    const owner = await data.query("SELECT current_database() AS name, shobj_description(oid,'pg_database') AS owner FROM pg_database WHERE datname=current_database()");
    if (owner[0]?.name !== DATABASE || owner[0]?.owner !== OWNER) throw new Error('Refusing an unmarked database');
    mongo = await mongoose.createConnection(`mongodb://127.0.0.1:57017/${DATABASE}`).asPromise();
    const model = mongo.model(DocumentContent.name, DocumentContentSchema);
    await model.init();
    const collection = model.collection;
    const ddl = {
      columns:await data.query("SELECT column_name,data_type,is_nullable,column_default FROM information_schema.columns WHERE table_schema='public' AND table_name='kh_document_review' ORDER BY ordinal_position"),
      indexes:await data.query("SELECT indexname,indexdef FROM pg_indexes WHERE schemaname='public' AND tablename='kh_document_review' ORDER BY indexname"),
      postgres:await data.query("SELECT version(),current_setting('TimeZone') AS timezone"),
      mongoose:mongoose.version,typeorm:JSON.parse(fs.readFileSync(path.join(path.dirname(req.resolve('typeorm')),'package.json'),'utf8')).version,
    };
    const cases = [];
    const add = (name,op,extra={})=>cases.push({name,op,...extra});
    for (const status of [0,1,2,3,9]) add(`submit-status-${status}`,'submit',{status});
    add('submit-missing','submit',{missingDocument:true});
    add('submit-deleted','submit',{deleted:true});
    add('submit-pending','submit',{pending:true});
    add('submit-status-precedes-pending','submit',{status:3,pending:true});
    add('submit-pg-document-failure','submit',{documentSaveFailure:true});
    add('submit-mq-reject','submit',{status:1,mqFailure:true});
    for (const id of ['000101','+101','0x65','bad','9223372036854775808']) add(`submit-id-${id}`,'submit',{inputId:id,status:1});
    add('approve-defaults','approve');
    add('approve-empty-values','approve',{decision:{reviewerName:'',reviewComment:'  keep  '}});
    add('approve-explicit-null','approve',{decision:{reviewerId:null,reviewerName:null,reviewComment:null}});
    for (const id of ['00042','+42','0x2a','','bad','9223372036854775808']) add(`approve-reviewer-${id||'empty'}`,'approve',{decision:{reviewerId:id}});
    add('approve-unicode','approve',{decision:{reviewerName:'合成😀\ud800',reviewComment:'\ufeff 原样 \u00a0'}});
    add('approve-comment-nul','approve',{decision:{reviewComment:'a\u0000b'}});
    for (const result of [0,1,2,9]) add(`approve-result-${result}`,'approve',{result});
    add('approve-review-missing','approve',{missingReview:true});
    for (const reviewId of ['000201','+201','0xc9','bad','9223372036854775808']) add(`approve-review-id-${reviewId}`,'approve',{reviewId});
    add('approve-document-missing','approve',{missingDocument:true});
    add('approve-document-deleted','approve',{deleted:true});
    add('approve-status-9','approve',{status:9});
    add('approve-status-2','approve',{status:2});
    add('approve-document-save-failure','approve',{documentSaveFailure:true});
    add('approve-mongo-failure','approve',{mongoFailure:true});
    add('approve-mq-reject','approve',{mqFailure:true});
    for (const body of ['missing','null','false','zero','object','date','code']) add(`approve-body-${body}`,'approve',{body});
    add('reject-normal','reject',{decision:{reviewComment:'\ufeff  合成拒绝  \u00a0'}});
    add('reject-default-missing-comment','reject');
    add('reject-null-comment','reject',{decision:{reviewComment:null}});
    add('reject-blank-comment','reject',{decision:{reviewComment:'\t \ufeff\u00a0\n'}});
    add('reject-comment-precedes-missing','reject',{missingReview:true,decision:{reviewComment:''}});
    add('reject-review-missing','reject',{missingReview:true,decision:{reviewComment:'reason'}});
    add('reject-document-missing','reject',{missingDocument:true,decision:{reviewComment:'reason'}});
    add('reject-document-deleted','reject',{deleted:true,decision:{reviewComment:'reason'}});
    add('reject-before-published','reject',{beforeStatus:1,status:3,decision:{reviewComment:'reason',reviewerName:''}});
    add('reject-status-9','reject',{status:9,decision:{reviewComment:'reason'}});
    add('reject-document-save-failure','reject',{status:3,documentSaveFailure:true,decision:{reviewComment:'reason'}});
    add('reject-noop-document-save-trigger','reject',{status:0,documentSaveFailure:true,decision:{reviewComment:'reason'}});
    for (const status of [undefined,'pending','approved','rejected','','unexpected']) add(`list-${status===undefined?'default':status||'empty'}`,'list',{listSeed:true,query:status===undefined?{}:{status}});
    for (const [page,pageSize] of [[1,2],[2,2],[3,2],[4,2],[5,2],[1,20]]) add(`list-page-${page}-${pageSize}`,'list',{listSeed:true,query:{status:'unexpected',page,pageSize}});
    add('list-empty-first','list',{query:{}});
    add('count-orphans','count',{listSeed:true});
    add('current-newest-pending','current',{listSeed:true});
    add('current-no-record','current');
    add('history-all-results','history',{listSeed:true});
    add('history-no-record','history');

    async function reset(recipe) {
      await data.query('DROP TRIGGER IF EXISTS review_probe_document_failure ON kh_document');
      await data.query('DROP FUNCTION IF EXISTS review_probe_document_failure()');
      await data.query('TRUNCATE kh_document_review,kh_document');
      await collection.deleteMany({});
      const rawBody = {_id:new ObjectId(BODY_ID),documentId:DOC_ID,content:'synthetic review body',contentLength:21,contentSummary:'synthetic',version:7,deleted:false,createdAt:new Date(STAMP),updatedAt:new Date(STAMP)};
      if (recipe.body==='missing') delete rawBody.content;
      else if (recipe.body==='null') rawBody.content=null;
      else if (recipe.body==='false') rawBody.content=false;
      else if (recipe.body==='zero') rawBody.content=0;
      else if (recipe.body==='object') rawBody.content={synthetic:true};
      else if (recipe.body==='date') rawBody.content=new Date(STAMP);
      else if (recipe.body==='code') rawBody.content=new Code('synthetic code');
      await collection.insertOne(rawBody);
      if (!recipe.missingDocument) await data.query(
        'INSERT INTO kh_document(id,title,content_id,status,deleted,created_at,updated_at,publish_time) VALUES($1,$2,$3,$4,$5,$6,$6,$6)',
        [DOC_ID,'synthetic review document',BODY_ID,recipe.status??0,recipe.deleted??false,new Date(STAMP)],
      );
      if (recipe.listSeed) {
        for (const [index,result] of [null,1,2,0,9,null].entries()) {
          const when = new Date(Date.parse(STAMP)+index*1000);
          await data.query('INSERT INTO kh_document_review(id,document_id,review_result,before_status,created_at) VALUES($1,$2,$3,$4,$5)',[String(201+index),index===5?'999':DOC_ID,result,index%2,when]);
        }
        await data.query('INSERT INTO kh_document_review(id,document_id,review_result,before_status,created_at) VALUES($1,$2,NULL,0,$3)',['207',DOC_ID,new Date(Date.parse(STAMP)+7000)]);
      } else if (recipe.pending || (['approve','reject'].includes(recipe.op) && !recipe.missingReview)) {
        await data.query('INSERT INTO kh_document_review(id,document_id,review_result,before_status,created_at) VALUES($1,$2,$3,$4,$5)',[REVIEW_ID,DOC_ID,recipe.result??null,recipe.beforeStatus??0,new Date(STAMP)]);
      }
      if (recipe.documentSaveFailure) {
        await data.query("CREATE FUNCTION review_probe_document_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic document save failure'; END $$");
        await data.query('CREATE TRIGGER review_probe_document_failure BEFORE UPDATE ON kh_document FOR EACH ROW EXECUTE FUNCTION review_probe_document_failure()');
      }
    }
    async function snapshot() {
      return {
        documents:await data.query('SELECT * FROM kh_document ORDER BY id'),
        reviews:await data.query('SELECT * FROM kh_document_review ORDER BY id'),
        reviewTimeText:await data.query('SELECT id,created_at::text,reviewed_at::text FROM kh_document_review ORDER BY id'),
        content:await collection.find({}).sort({_id:1}).toArray(),
      };
    }
    function serviceFor(recipe) {
      const publisher = {
        afterPublish:async(document,content)=>{trace.push({kind:'publish',document:plain(document),content:plain(content)});if(recipe.mqFailure)throw new Error('synthetic MQ rejection');},
        afterUnpublish:async(id)=>{trace.push({kind:'unpublish',id});if(recipe.mqFailure)throw new Error('synthetic MQ rejection');},
      };
      const modelBoundary = {findOne:selector=>({lean:async()=>{
        trace.push({kind:'mongo-read',selector:plain(selector)});
        if(recipe.mongoFailure)throw new Error('synthetic Mongo read failure');
        const value=await model.findOne(selector).lean();
        trace.push({kind:'mongo-result',value:plain(value)});return value;
      }})};
      const service = new DocumentReviewService(data.manager,modelBoundary,publisher,{get:(_key,fallback)=>fallback});
      service.logger={log:message=>trace.push({kind:'log',message}),warn:message=>trace.push({kind:'warn',message})};
      return service;
    }
    async function invoke(service,recipe) {
      const decision=recipe.decision||{},id=recipe.inputId??DOC_ID;
      if(recipe.op==='submit')return service.submitForReview(id);
      if(recipe.op==='approve')return service.approveReview(recipe.reviewId??REVIEW_ID,decision.reviewerId,decision.reviewerName,decision.reviewComment);
      if(recipe.op==='reject')return service.rejectReview(recipe.reviewId??REVIEW_ID,decision.reviewComment,decision.reviewerId,decision.reviewerName);
      if(recipe.op==='list')return service.listTasks(recipe.query||{});
      if(recipe.op==='count')return service.getPendingCount();
      if(recipe.op==='current')return service.getCurrentReview(id);
      if(recipe.op==='history')return service.getReviewHistory(id);
      throw new Error('Unknown recipe operation');
    }
    async function outcome(promise) {
      try{return {kind:'success',value:plain(await promise)}}
      catch(error){return {kind:'error',name:error.name,message:error.message,status:typeof error.getStatus==='function'?error.getStatus():null,code:error.code??null}}
    }
    const records=[];
    for (const recipe of cases) {
      await reset(recipe);
      const before=plain(await snapshot());trace=[];
      const result=await outcome(invoke(serviceFor(recipe),recipe));
      const captured=trace;trace=[];const after=plain(await snapshot());
      records.push({recipe,before,result,trace:captured,after});
    }
    // Both calls observe the actual NULL result before either starts saving.
    // This proves the service's absence of a unique/CAS pending constraint.
    const concurrent=[];
    for (const mode of ['double-submit','double-approve','approve-reject']) {
      const recipe={name:mode,op:mode==='double-submit'?'submit':'approve',status:mode==='double-submit'?0:3};
      await reset(recipe);const before=plain(await snapshot());trace=[];
      const realFind=data.manager.findOne.bind(data.manager);
      let waiting=0,release;const gate=new Promise(resolve=>{release=resolve});
      data.manager.findOne=async(entity,options)=>{
        const value=await realFind(entity,options);
        if(entity===DocumentReviewEntity && ++waiting<=2){trace.push({kind:'barrier-read',call:waiting,value:plain(value)});if(waiting===2)release();await gate;}
        return value;
      };
      let results;
      try {
        const service=serviceFor(recipe);
        const second=mode==='approve-reject'?{...recipe,op:'reject',decision:{reviewComment:'synthetic concurrent rejection'}}:recipe;
        results=await Promise.all([outcome(invoke(service,recipe)),outcome(invoke(service,second))]);
      } finally {data.manager.findOne=realFind;}
      const captured=trace;trace=[];
      concurrent.push({recipe,before,results,trace:captured,after:plain(await snapshot())});
    }
    const byName=name=>records.find(record=>record.recipe.name===name);
    if(byName('submit-status-0').after.reviews.length!==1 || byName('submit-status-0').after.documents[0].status!==3)throw new Error('Submit did not exercise original persistent review creation');
    if(byName('approve-defaults').after.reviews[0].review_result!==1 || byName('approve-defaults').after.documents[0].status!==1)throw new Error('Approval did not exercise both original commits');
    if(byName('reject-document-save-failure').result.message!=='synthetic document save failure')throw new Error('Reject document fault was not reached');
    if(byName('reject-noop-document-save-trigger').result.kind!=='success')throw new Error('No-op save control unexpectedly updated document');
    if(byName('count-orphans').result.value!==3 || byName('current-newest-pending').result.value.id!=='207')throw new Error('Query seeds did not reach expected original selection');
    const countQueries=name=>byName(name).trace.filter(event=>event.kind==='sql'&&event.query.includes('COUNT(')).length;
    if(countQueries('list-page-5-2')!==1 || countQueries('list-page-4-2')!==0)throw new Error('Lazy-count paths were not reached');
    if(concurrent[0].after.reviews.length!==2 || concurrent.some(item=>item.results.some(result=>result.kind!=='success')))throw new Error('Concurrent calls did not cross both original pending reads');
    const file=path.join(output,'direct.json');
    fs.writeFileSync(file,JSON.stringify({sourceCommit:'95917a30f695cb8df97e1f7f0060aeba033b50ab',database:DATABASE,ddl,records,concurrent},null,2)+'\n',{flag:'wx'});
    console.log(JSON.stringify({records:records.length,concurrent:concurrent.length,output:file}));
  } finally {
    if(mongo)await mongo.close();
    if(data.isInitialized)await data.destroy();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
