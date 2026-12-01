'use strict';
const path=require('node:path');
const {createRequire}=require('node:module');
const {sourceInfo,writeRecord}=require('./mq_source.cjs');
async function main(){
 const source=sourceInfo(path.resolve(process.argv[2])),{req}=source,destination=path.resolve(process.argv[3]);
 const name='knowledge_hub_v5_reader_'+Date.now();if(!/^knowledge_hub_v5_reader_[0-9]+$/.test(name))throw new Error('Unsafe database name');
 const {Client}=req('pg'),admin=new Client({host:'127.0.0.1',port:55432,user:'kh_test',password:'local-contract-only',database:'knowledge_hub_fastapi_test'});
 await admin.connect();await admin.query('CREATE DATABASE '+name);await admin.end();
 const {DataSource}=req('typeorm'),mongoose=req('mongoose'),b=createRequire(req.resolve('mongoose'))('bson');
 const {DocumentEntity}=req('./dist/document/entities/document.entity.js');
 const {DocumentContent,DocumentContentSchema}=req('./dist/document/schemas/document-content.schema.js');
 const {PipelineOrchestrator}=req('./dist/pipeline/pipeline.orchestrator.js');
 const sql=[];const logger={logQuery:(query,parameters)=>sql.push({query,parameters}),logQueryError(){},logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){}};
 const pg=new DataSource({type:'postgres',host:'127.0.0.1',port:55432,username:'kh_test',password:'local-contract-only',database:name,entities:[DocumentEntity],synchronize:true,logging:['query'],logger});
 const mongo=await mongoose.createConnection('mongodb://127.0.0.1:57017/'+name).asPromise(),model=mongo.model(DocumentContent.name,DocumentContentSchema);
 try{
  await pg.initialize();
  const seeds=[['9007199254741003',1,false,false,'published-private'],['9007199254741001',0,false,true,'draft'],['9007199254741002',2,false,true,'archived'],
   ['9007199254741004',1,true,true,'deleted'],['9007199254741005',1,false,true,null],['9007199254741006',1,false,true,new b.Code('')],
   ['9007199254741007',1,false,true,new Date(253402300800000)],['9007199254741008',1,false,true,false],['9007199254741009',1,false,true,0],['9007199254741010',9,false,true,'raw-status']];
  for(const [id,status,deleted,isPublic,body]of seeds){
   const contentId=new b.ObjectId().toHexString();
   await pg.manager.save(DocumentEntity,{id,title:'Synthetic '+id,contentId,status,deleted,isPublic,summary:null,categoryId:null,authorId:null,teamId:null,tags:null,
    publishTime:status===1?new Date('2026-12-01T00:00:00.123Z'):null,createdAt:new Date('2024-01-02T03:04:05.678Z'),updatedAt:new Date('2024-01-02T03:04:05.678Z')});
   if(body!==null)await model.collection.insertOne({_id:new b.ObjectId(contentId),documentId:id,content:body,deleted:false});
  }
  const postgres=(await pg.query('SELECT * FROM kh_document')).map(row=>Object.fromEntries(Object.entries(row).map(([key,value])=>[key,value instanceof Date?value.toISOString():value])));
  const mongoEjson=b.EJSON.stringify(await model.collection.find({}).toArray(),{relaxed:false});
  const observations=[];
  for(const recipe of [{name:'all',mode:'all'},{name:'ids-preserve-status-duplicates',mode:'ids',ids:['9007199254741999','9007199254741003','9007199254741001','9007199254741002','9007199254741003','9007199254741010']},
   {name:'all-second-mongo-failure',mode:'all',failure:true}]){
   const queries=[],sqlStart=sql.length;let counter=0;
   const content={findOne(query){queries.push(query);counter++;if(recipe.failure&&counter===2)return{lean:async()=>{throw new Error('synthetic second Mongo failure')}};return model.findOne(query)}};
   const service=new PipelineOrchestrator(pg.manager,content,{}, {}, {}, {},{});let docs,result;
   try{docs=recipe.mode==='all'?await service.loadAllPublishedDocuments():await service.loadDocumentsByIds(recipe.ids);result={kind:'success'}}catch(error){result={kind:'error',name:error.name,message:error.message}}
   observations.push({recipe,result,mongoQueries:queries,sql:sql.slice(sqlStart),documents:docs?.map(doc=>{const {content,...metadata}=doc;return{metadata,contentEjson:b.EJSON.stringify(content,{relaxed:false})}})});
  }
  writeRecord(destination,'original',{database:name,postgres,mongoEjson,observations},source,__filename);
  console.log(JSON.stringify({database:name,cases:observations.length,rows:postgres.length}));
 }finally{if(pg.isInitialized)await pg.destroy();await mongo.close()}
}
main().then(()=>process.exit(0),error=>{console.error(error);process.exit(1)});
