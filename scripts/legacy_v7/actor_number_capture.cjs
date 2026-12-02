'use strict';
// Supplemental Number actor PG binding observations, not HTTP or real Mongo/MQ.
const fs=require('node:fs'),path=require('node:path'),{randomUUID}=require('node:crypto');
const {sourceInfo,tag,writeArtifacts}=require('./actor_source.cjs');
const exported=path.resolve(process.argv[2]), manifest=path.resolve(process.argv[3]);
const output=path.resolve(process.argv[4]), workspace=path.resolve(__dirname,'../..');
if(!output.toLowerCase().startsWith((workspace+path.sep).toLowerCase())||fs.existsSync(output))throw Error('New evidence destination inside workspace required');
const source=sourceInfo(exported,manifest),{req}=source;
const {Client}=req('pg'),{DataSource}=req('typeorm');
const {DocumentEntity}=req('./dist/document/entities/document.entity.js');
const {DocumentService}=req('./dist/document/document.service.js');
const schema='kh_v7_actor_number_'+randomUUID().replaceAll('-','');
const config={host:'127.0.0.1',port:55432,user:'kh_test',password:'local-contract-only',database:'knowledge_hub_fastapi_test'};
async function main(){
 const pg=new Client(config);let db,created=false;const sql=[],observations=[];
 await pg.connect();
 try{
  if((await pg.query('SELECT current_database() AS name')).rows[0].name!==config.database)throw Error('Unexpected PostgreSQL database');
  await pg.query('CREATE SCHEMA '+schema);created=true;
  await pg.query('SET search_path TO '+schema);
  await pg.query(fs.readFileSync(path.join(exported,'init-scripts/postgresql/init.sql'),'utf8').split(';')[0]);
  db=new DataSource({...config,username:config.user,type:'postgres',schema,entities:[DocumentEntity],synchronize:false,logging:['query'],logger:{logQuery:(query,parameters)=>sql.push({query,parameters:tag(parameters)}),logQueryError(){},logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){}}});
  await db.initialize();
  fs.mkdirSync(output,{recursive:true});
  fs.writeFileSync(path.join(output,'source-build.json'),source.buildBytes,{flag:'wx'});
  fs.writeFileSync(path.join(output,'.gitattributes'),'source-build.json -text\n',{flag:'wx'});
  fs.writeFileSync(path.join(output,'capture.jsonl'),'',{flag:'wx'});
  for(const value of [1,1.5]){
   await pg.query('TRUNCATE kh_document');
   await pg.query("INSERT INTO kh_document(id,title,content_id,update_by) VALUES(1001,'Synthetic numeric actor','6b0f93a25b30433c7dcd7a92',9)");
   const trace=[],content={findOne:query=>({lean:async()=>{trace.push(['controlled.mongo.get',tag(query)]);return {content:'Synthetic body'};}})};
   const publisher={afterPublish:async(...args)=>trace.push(['controlled.publisher.index',tag(args)]),afterUnpublish:async(...args)=>trace.push(['controlled.publisher.delete',tag(args)])};
   const service=new DocumentService(db.manager,content,{}, {},publisher,{isRequireApproval:()=>true});
   const before=tag((await pg.query('SELECT * FROM kh_document ORDER BY id')).rows),offset=sql.length,startedAt=new Date().toISOString();
   let result;
   try{result={kind:'success',value:tag(await service.update('1001',{}, {userId:value,username:'synthetic-number',roles:[]}))};}
   catch(error){result={kind:'error',name:error.name,message:error.message,status:error.getStatus?.()??500,code:error.driverError?.code??error.code??null};}
   const record={recipe:{name:'patch-number-'+value,operation:'update',actor:{userId:value}},before,result,after:tag((await pg.query('SELECT * FROM kh_document ORDER BY id')).rows),sql:sql.slice(offset),trace,startedAt,finishedAt:new Date().toISOString()};
   observations.push(record);fs.appendFileSync(path.join(output,'capture.jsonl'),JSON.stringify(record)+'\n');
  }
  const boundary='Fixed original v7 DocumentService and TypeORM/pg on a new isolated real PostgreSQL schema. Mongo content and publisher are controlled; no HTTP/guards/DTO, actual Mongo/broker/ES/graph evidence. Direct Number actor diagnostics only.';
  writeArtifacts(output,{schema,boundary,controller:[],observations},source,[__filename,path.join(__dirname,'actor_source.cjs')]);
  console.log(JSON.stringify({output,observations:observations.length}));
 }finally{
  if(db?.isInitialized)await db.destroy();
  if(created){if(!/^kh_v7_actor_number_[a-f0-9]{32}$/.test(schema))throw Error('Unsafe schema');await pg.query('DROP SCHEMA '+schema+' CASCADE');}
  await pg.end();
 }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
