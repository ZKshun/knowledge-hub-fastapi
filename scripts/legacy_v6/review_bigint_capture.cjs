'use strict';
// Original v6 ID queries and original TypeORM UPDATE with a controlled concurrent deletion.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
async function main(){
 if(process.version!=='v22.23.2')throw new Error('Wrong Node');
 const root=path.resolve(process.argv[2]),manifestPath=path.resolve(process.argv[3]),out=path.resolve(process.argv[4]);
 if(fs.existsSync(out))throw new Error('Output already exists');
 const hash=p=>crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
 const build=JSON.parse(fs.readFileSync(manifestPath,'utf8'));
 if(build.source_commit!=='95917a30f695cb8df97e1f7f0060aeba033b50ab'||fs.existsSync(path.join(root,'.env')))throw new Error('Wrong source');
 for(const item of [...build.source_files,...build.compiled_files])if(hash(path.join(root,item.path))!==item.sha256)throw new Error('Source changed '+item.path);
 const req=createRequire(path.join(root,'package.json'));req('reflect-metadata');
 const {DataSource,IsNull}=req('typeorm'),{Client}=req('pg');
 const {DocumentReviewEntity:R}=req('./dist/document/entities/document-review.entity.js');
 const {DocumentEntity:D}=req('./dist/document/entities/document.entity.js');
 const {DocumentReviewService}=req('./dist/document/document-review.service.js');
 const connection={host:'127.0.0.1',port:55432,user:'kh_test',password:'local-contract-only',database:'knowledge_hub_legacy_v6_review'};
 let trace=[];
 const data=new DataSource({type:'postgres',...connection,username:connection.user,entities:[R,D],synchronize:false,logging:['query'],logger:{logQuery:(query,parameters)=>trace.push({query,parameters:parameters||[]}),logQueryError(){},logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){}}});
 const admin=new Client(connection);
 const result=async operation=>{try{return {kind:'success',value:await operation()}}catch(error){return {kind:'error',name:error.name,message:error.message,code:error.code??null,status:typeof error.getStatus==='function'?error.getStatus():null}}};
 try{
  await data.initialize();await admin.connect();
  const own=await data.query("SELECT current_database() AS name,shobj_description(oid,'pg_database') AS owner FROM pg_database WHERE datname=current_database()");
  if(own[0].name!==connection.database||own[0].owner!=='knowledge-hub v6 review synthetic evidence only')throw new Error('Unowned database');
  await data.query('TRUNCATE kh_document_review');
  await data.query("INSERT INTO kh_document_review(id,document_id,before_status,review_result,created_at) VALUES(201,101,0,1,'2024-01-02 03:04:05.678'),(202,101,0,2,'2024-01-02 03:04:06.678')");
  const service=new DocumentReviewService(data.manager,null,null,{get:(_k,fallback)=>fallback});
  const operations={
   current:id=>service.getCurrentReview(id),
   history:id=>service.getReviewHistory(id),
   find_review:id=>data.manager.findOne(R,{where:{id}}),
   pending_any:id=>data.manager.findOne(R,{where:{documentId:id,reviewResult:IsNull()}}),
  };
  const inputs=['101','201','000101','+101','  +000101\t','0x65','0o145','0b1100101','1_01','-1','9223372036854775807','-9223372036854775808','a/b','','9223372036854775808','-9223372036854775809','\u00a0101','１０１','101\u0000','\ud800'];
  const reads=[];
  for(const [operation,call]of Object.entries(operations)){
   const warmup=[];for(let index=0;index<7;index++)warmup.push(await result(()=>call(String(2000+index))));
   for(const input of inputs){trace=[];const outcome=await result(()=>call(input));reads.push({operation,input,warmupCount:warmup.length,outcome,trace:[...trace]});}
  }
  trace=[];const count=await result(()=>service.getPendingCount());const countTrace=[...trace];
  const writes=[];
  for(const input of ['42','  +00042\t','0x2a','bad','','9223372036854775808','\ud800']){
   await data.query('TRUNCATE kh_document_review');
   await data.query("INSERT INTO kh_document_review(id,document_id,before_status,created_at) VALUES(201,101,0,'2024-01-02 03:04:05.678')");
   const current=await data.manager.findOne(R,{where:{id:'201'}});
   current.reviewResult=1;current.reviewerId=input;
   const create=data.createQueryRunner.bind(data);let deleted=false;
   data.createQueryRunner=mode=>{const runner=create(mode),query=runner.query.bind(runner);runner.query=async(sql,parameters,...rest)=>{
    if(!deleted&&sql.startsWith('UPDATE "kh_document_review"')){deleted=true;await admin.query('DELETE FROM kh_document_review WHERE id=201');}
    return query(sql,parameters,...rest);
   };return runner;};
   trace=[];let outcome;
   try{outcome=await result(()=>data.manager.save(current));}finally{data.createQueryRunner=create;}
   const captured=[...trace];const after=await data.query('SELECT * FROM kh_document_review');
   if(!deleted||after.length)throw new Error('Concurrent deletion was not reached');
   writes.push({input,deletedBeforeUpdate:deleted,outcome,trace:captured,after});
  }
  if(reads.filter(x=>x.input==='a/b').some(x=>x.outcome.code!=='22P02'))throw new Error('Original invalid ID not rejected');
  if(reads.some(x=>x.trace.length!==1))throw new Error('Read query trace is not isolated');
  if(writes.find(x=>x.input==='bad').outcome.code!=='22P02')throw new Error('Original empty UPDATE did not validate bound BIGINT');
  fs.mkdirSync(out,{recursive:true});
  fs.writeFileSync(path.join(out,'bigint.json'),JSON.stringify({sourceCommit:build.source_commit,node:process.version,reads,count,countTrace,writes},null,2)+'\n',{flag:'wx'});
  fs.writeFileSync(path.join(out,'bigint-manifest.json'),JSON.stringify({sourceCommit:build.source_commit,node:process.version,buildManifestSha256:hash(manifestPath),recipe:{path:'scripts/legacy_v6/review_bigint_capture.cjs',sha256:hash(__filename)},output:{path:'bigint.json',sha256:hash(path.join(out,'bigint.json'))}},null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({reads:reads.length,writes:writes.length,count,output:out}));
 }finally{await admin.end();if(data.isInitialized)await data.destroy();}
}
main().catch(error=>{console.error(error);process.exitCode=1});
