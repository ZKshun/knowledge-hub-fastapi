'use strict';
// Real isolated PG/Mongo adapter observations; no HTTP, Rabbit broker or graph writes.
const path=require('node:path');
const {sourceInfo,tag,writeRecord}=require('./document_source.cjs');
async function main(){
 const source=sourceInfo(path.resolve(process.argv[2])),{req}=source,destination=path.resolve(process.argv[3]);
 const name='knowledge_hub_legacy_v6_document_'+Date.now();if(!/^knowledge_hub_legacy_v6_document_[0-9]+$/.test(name))throw new Error('Unsafe database target');
 const {Client}=req('pg'),control=new Client({host:'127.0.0.1',port:55432,user:'kh_test',password:'local-contract-only',database:'knowledge_hub_fastapi_test'});
 await control.connect();const exists=await control.query('SELECT 1 FROM pg_database WHERE datname=$1',[name]);if(exists.rowCount)throw new Error('Refuse existing database');await control.query('CREATE DATABASE '+name);await control.end();
 const pg=new Client({host:'127.0.0.1',port:55432,user:'kh_test',password:'local-contract-only',database:name});await pg.connect();
 await pg.query(require('node:fs').readFileSync(path.resolve(process.argv[2],'init-scripts/postgresql/init.sql'),'utf8'));
 const {DataSource}=req('typeorm'),mongoose=req('mongoose'),b=require('node:module').createRequire(req.resolve('mongoose'))('bson');
 const {DocumentEntity}=req('./dist/document/entities/document.entity.js'),{DocumentReviewEntity}=req('./dist/document/entities/document-review.entity.js');
 const {DocumentContent,DocumentContentSchema}=req('./dist/document/schemas/document-content.schema.js'),{DocumentReviewService}=req('./dist/document/document-review.service.js');
 const sql=[];const logger={logQuery:(query,parameters)=>sql.push({query,parameters}),logQueryError(){},logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){}};
 const db=new DataSource({type:'postgres',host:'127.0.0.1',port:55432,username:'kh_test',password:'local-contract-only',database:name,entities:[DocumentEntity,DocumentReviewEntity],synchronize:false,logging:['query'],logger});
 const mongo=await mongoose.createConnection('mongodb://127.0.0.1:57017/'+name).asPromise(),model=mongo.model(DocumentContent.name,DocumentContentSchema,'document_content');
 try{
  await db.initialize();const em=db.manager,identity='9007199254741003',contentId=new b.ObjectId('6b0e8a52ae01e5cdcb0dc19d');
  await pg.query("INSERT INTO kh_document(id,title,content_id,status,created_at,updated_at) VALUES($1,$2,$3,9,$4,$4)",[identity,'Synthetic metadata',String(contentId),'2025-01-02T03:04:05.678Z']);
  await model.collection.insertOne({_id:contentId,documentId:identity,content:new b.Code('raw code'),contentLength:8,contentSummary:'raw code',version:7,deleted:false,createdAt:new Date('2025-01-02T03:04:05.678Z'),updatedAt:new Date('2025-01-02T03:04:05.678Z')});
  const observations=[];
  let offset=sql.length;const raw=await em.findOne(DocumentEntity,{where:{id:'000'+identity,deleted:false}});observations.push({id:'metadata-raw9',value:tag(raw),sql:sql.slice(offset)});
  offset=sql.length;const absent=await em.findOne(DocumentEntity,{where:{id:'9007199254741999',deleted:false}});observations.push({id:'metadata-missing',value:tag(absent),sql:sql.slice(offset)});
  const review=new DocumentReviewService(em,model,{}, {get:(_,fallback)=>fallback});const content=await review.loadContent(String(contentId));observations.push({id:'raw-code',ejson:b.EJSON.stringify(content,{relaxed:false})});
  offset=sql.length;const target={...raw,title:'Changed metadata',status:2};const saved=await em.save(DocumentEntity,target);observations.push({id:'save-metadata',current:tag(raw),target:tag(target),value:tag(saved),sql:sql.slice(offset)});
  const after=(await pg.query('SELECT * FROM kh_document')).rows;
  source.metadata.boundary='Real original TypeORM/PostgreSQL and Mongoose/Mongo in a new retained database. Explicit adapter calls and original ReviewService.loadContent; no workflow/HTTP/AMQP/Bolt proof.';
  writeRecord(destination,'metadata',{database:name,observations,after:tag(after)},source,__filename);console.log(JSON.stringify({database:name,cases:observations.length}));
 }finally{await mongo.close();if(db.isInitialized)await db.destroy();await pg.end()}
}
main().catch(error=>{console.error(error);process.exitCode=1});
