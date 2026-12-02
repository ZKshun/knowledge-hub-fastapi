'use strict';
const path=require('node:path'),fs=require('node:fs');
const {sourceInfo,tag,writeRecord}=require('./document_source.cjs');
const ID='9007199254741003',CONTENT='6b0e8a52ae01e5cdcb0dc19d',STAMP='2025-01-02T03:04:05.678Z';
function recipes(){
 const values=[
  {id:'metadata-down-read-fails',operation:'update',status:1,dto:{status:0},failure:'mongo-get'},
  {id:'metadata-down',operation:'update',status:1,dto:{status:0}},
  {id:'pending-title-before-mongo',operation:'update',status:3,dto:{title:'Rejected'},failure:'mongo-get'},
  {id:'raw-status-before-mongo',operation:'update',status:9,dto:{},failure:'mongo-get'},
  {id:'published-content',operation:'update',status:1,dto:{content:'Changed body'},approval:false},
  {id:'published-content-approval',operation:'update',status:1,dto:{content:'Changed body'},approval:true},
  {id:'summary-post-read-fails',operation:'update',status:1,dto:{summary:'Changed summary'},failure:'mongo-get'},
  {id:'summary-only',operation:'update',status:1,dto:{summary:'Changed summary'}},
  {id:'archive-no-mongo',operation:'archive',status:1,failure:'mongo-get'},
  {id:'draft-no-mongo',operation:'saveAsDraft',status:1,failure:'mongo-get'},
  {id:'remove-before-pg-failure',operation:'remove',status:1,failure:'pg-save'},
  {id:'remove-before-mongo-failure',operation:'remove',status:1,failure:'mongo-update'},
  {id:'publish-after-pg-mongo-failure',operation:'publish',status:0,failure:'mongo-get',approval:false},
  {id:'publish-archived-approval',operation:'publish',status:2,approval:true},
  {id:'publish-raw-code',operation:'publish',status:0,approval:false,body:'code'},
  {id:'pending-summary',operation:'update',status:3,dto:{summary:'Pending summary'}},
 ];
 for(const status of [0,1,2,3,9])values.push({id:'remove-status-'+status,operation:'remove',status});
 for(const status of [0,1,2])for(const approval of [true,false])values.push({id:'null-title-'+status+'-'+approval,operation:'update',status,approval,dto:{title:null}});
 values.push({id:'content-then-null-title-pg-error',operation:'update',status:1,approval:false,dto:{title:null,content:'Changed before SQL failure'}});
 return values;
}
async function main(){
 const source=sourceInfo(path.resolve(process.argv[2])),{req}=source;
 const name='knowledge_hub_legacy_v6_document_'+Date.now();if(!/^knowledge_hub_legacy_v6_document_[0-9]+$/.test(name))throw new Error('Unsafe target');
 const {Client}=req('pg'),opts={host:'127.0.0.1',port:55432,user:'kh_test',password:'local-contract-only'};
 const admin=new Client({...opts,database:'knowledge_hub_fastapi_test'});await admin.connect();if((await admin.query('SELECT 1 FROM pg_database WHERE datname=$1',[name])).rowCount)throw new Error('Refuse existing DB');await admin.query('CREATE DATABASE '+name);await admin.end();
 const pg=new Client({...opts,database:name});await pg.connect();await pg.query(fs.readFileSync(path.resolve(process.argv[2],'init-scripts/postgresql/init.sql'),'utf8'));
 const {DataSource}=req('typeorm'),mongoose=req('mongoose'),b=require('node:module').createRequire(req.resolve('mongoose'))('bson');
 const {DocumentEntity}=req('./dist/document/entities/document.entity.js'),{DocumentReviewEntity}=req('./dist/document/entities/document-review.entity.js');
 const {DocumentContent,DocumentContentSchema}=req('./dist/document/schemas/document-content.schema.js');
 const {DocumentService}=req('./dist/document/document.service.js'),{DocumentReviewService}=req('./dist/document/document-review.service.js');
 const {DocumentPipelinePublisher}=req('./dist/mq/document-pipeline.publisher.js'),{RabbitMqService}=req('./dist/mq/rabbitmq.service.js');
 const Encoder=req(path.join(path.dirname(req.resolve('amqp-connection-manager')),'ChannelWrapper.js')).default;
 const sql=[],logger={logQuery:(query,parameters)=>sql.push({query,parameters}),logQueryError(){},logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){}};
 const db=new DataSource({...opts,database:name,type:'postgres',username:opts.user,entities:[DocumentEntity,DocumentReviewEntity],synchronize:false,logging:['query'],logger});
 const mongo=await mongoose.createConnection('mongodb://127.0.0.1:57017/'+name).asPromise(),model=mongo.model(DocumentContent.name,DocumentContentSchema,'document_content');
 try{
  await db.initialize();const observations=[];
  for(const recipe of recipes()){
   await pg.query('DELETE FROM kh_document_review');await pg.query('DELETE FROM kh_document');await model.collection.deleteMany({});
   await pg.query('INSERT INTO kh_document(id,title,content_id,status,word_count,created_at,updated_at) VALUES($1,$2,$3,$4,2,$5,$5)',[ID,'Synthetic document',CONTENT,recipe.status,STAMP]);
   await model.collection.insertOne({_id:new b.ObjectId(CONTENT),documentId:ID,content:recipe.body==='code'?new b.Code('raw code'):'Stored body',contentLength:11,contentSummary:'Stored body',version:7,deleted:false,createdAt:new Date(STAMP),updatedAt:new Date(STAMP)});
   const trace=[],logs=[],wire=[],uuids=[];const fail=stage=>{if(recipe.failure===stage)throw new Error('synthetic '+stage+' failure')};
   const em=new Proxy(db.manager,{get(target,key){if(key==='findOne')return async(...args)=>{trace.push(['pg.get',tag(args[1])]);return target.findOne(...args)};if(key==='save')return async entity=>{trace.push(['pg.save',tag({status:entity.status,deleted:entity.deleted})]);fail('pg-save');const result=await target.save(entity);trace.push(['pg.saved']);return result};const value=target[key];return typeof value==='function'?value.bind(target):value}});
   const contentModel={findOne:query=>({lean:async()=>{trace.push(['mongo.get',tag(query)]);fail('mongo-get');return model.findOne(query).lean()}}),updateOne:async(query,value)=>{trace.push(['mongo.update',tag(query),tag(value)]);fail('mongo-update');return model.updateOne(query,value)}};
   const rabbit=new RabbitMqService({get:(_,fallback)=>fallback});rabbit.channel={publish:async(exchange,routingKey,payload,options)=>{const bytes=Encoder.prototype._getEncodedMessage.call({_json:true},payload);wire.push({exchange,routingKey,bodyHex:bytes.toString('hex'),options});uuids.push(payload.taskId);return true}};
   const actualPublisher=new DocumentPipelinePublisher(rabbit),publisher={afterPublish:async(doc,content)=>{trace.push(['publisher.index']);return actualPublisher.afterPublish(doc,content)},afterUnpublish:async id=>{trace.push(['publisher.delete',id]);return actualPublisher.afterUnpublish(id)}};
   const review=new DocumentReviewService(em,contentModel,publisher,{get:(_,fallback)=>recipe.approval===false?'false':fallback});
   const service=new DocumentService(em,contentModel,{}, {},publisher,review);service.logger={log:message=>logs.push(['log',message]),warn:message=>logs.push(['warn',message])};
   const before={postgres:tag((await pg.query('SELECT * FROM kh_document')).rows[0]),mongoEjson:b.EJSON.stringify(await model.collection.findOne({documentId:ID}),{relaxed:false})};
   const start=sql.length,startedAt=new Date().toISOString();let result;
   try{const value=recipe.operation==='update'?await service.update(ID,recipe.dto):await service[recipe.operation](ID);result={kind:'success',value:tag(value)}}catch(error){result={kind:'error',name:error.name,message:error.message,status:error.getStatus?.()??500}}
   observations.push({recipe,startedAt,finishedAt:new Date().toISOString(),before,result,trace,logs,wire,uuids,sql:sql.slice(start),after:{postgres:tag((await pg.query('SELECT * FROM kh_document')).rows[0]),mongoEjson:b.EJSON.stringify(await model.collection.findOne({documentId:ID}),{relaxed:false})}});
  }
  source.metadata.boundary='Actual fixed v6 DocumentService/TypeORM/Mongoose and real isolated PG/Mongo; original Publisher/Rabbit/ChannelWrapper with controlled confirm. Explicit proxy-injected pg-save/mongo-get/mongo-update faults; no HTTP, broker or graph proof.';
  writeRecord(path.resolve(process.argv[3]),'storage',{database:name,observations},source,__filename);console.log(JSON.stringify({database:name,cases:observations.length}));
 }finally{await mongo.close();if(db.isInitialized)await db.destroy();await pg.end()}
}
main().catch(error=>{console.error(error);process.exitCode=1});
