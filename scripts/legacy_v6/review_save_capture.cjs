'use strict';
// Four save boundaries reached by the mapped ReviewStore; fixed TypeORM only.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
async function main(){
 if(process.version!=='v22.23.2')throw new Error('Expected fixed Node v22.23.2');
 const root=path.resolve(process.argv[2]),buildPath=path.resolve(process.argv[3]),out=path.resolve(process.argv[4]);
 if(fs.existsSync(out))throw new Error('Output already exists');
 const build=JSON.parse(fs.readFileSync(buildPath,'utf8'));
 if(build.source_commit!=='95917a30f695cb8df97e1f7f0060aeba033b50ab'||fs.existsSync(path.join(root,'.env')))throw new Error('Wrong source export');
 const hash=file=>crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
 for(const item of [...build.source_files,...build.compiled_files])if(hash(path.join(root,item.path))!==item.sha256)throw new Error('Changed original '+item.path);
 const req=createRequire(path.join(root,'package.json'));req('reflect-metadata');
 const {DataSource}=req('typeorm');const {DocumentReviewEntity}=req('./dist/document/entities/document-review.entity.js');
 let trace=[];
 const data=new DataSource({type:'postgres',host:'127.0.0.1',port:55432,username:'kh_test',password:'local-contract-only',database:'knowledge_hub_legacy_v6_review',entities:[DocumentReviewEntity],synchronize:false,logging:['query'],logger:{logQuery:(query,parameters)=>trace.push({query,parameters:parameters||[]}),logQueryError(){},logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){}}});
 try{
  await data.initialize();
  const own=await data.query("SELECT current_database() AS name,shobj_description(oid,'pg_database') AS owner FROM pg_database WHERE datname=current_database()");
  if(own[0].name!=='knowledge_hub_legacy_v6_review'||own[0].owner!=='knowledge-hub v6 review synthetic evidence only')throw new Error('Unowned database');
  const records=[];
  for(const name of ['no-op','whole-snapshot-overwrite','deleted-after-read','insert-id-collision']){
   await data.query('TRUNCATE kh_document_review');
   await data.query("INSERT INTO kh_document_review(id,document_id,reviewer_name,before_status,created_at) VALUES(201,101,'old name',0,'2024-01-02 03:04:05.678')");
   const before=await data.query('SELECT * FROM kh_document_review');
   const current=await data.manager.findOne(DocumentReviewEntity,{where:{id:'201'}});
   if(name==='whole-snapshot-overwrite')await data.query("UPDATE kh_document_review SET review_result=2,review_comment='other decision',reviewer_name='concurrent name' WHERE id=201");
   if(name==='deleted-after-read')await data.query('DELETE FROM kh_document_review WHERE id=201');
   const concurrent=await data.query('SELECT * FROM kh_document_review');
   let target=current;
   if(name==='insert-id-collision')target=data.manager.create(DocumentReviewEntity,{id:'201',documentId:'000202',beforeStatus:1});
   else if(name!=='no-op'){target.reviewResult=1;target.reviewedAt=new Date('2024-02-03T04:05:06.789Z');}
   trace=[];const result=await data.manager.save(target);const captured=trace;trace=[];
   const after=await data.query('SELECT * FROM kh_document_review');
   records.push({name,before,concurrent,target,result,trace:captured,after});
  }
  if(records[0].trace.some(x=>x.query.startsWith('UPDATE')))throw new Error('No-op unexpectedly wrote');
  if(records[1].after[0].review_comment!==null||records[1].after[0].reviewer_name!=='old name')throw new Error('Whole snapshot did not overwrite');
  if(!records[2].trace.some(x=>x.query.startsWith('INSERT')))throw new Error('Missing-after-read not reinserted');
  if(records[3].after[0].document_id!=='202'||records[3].after[0].reviewer_name!=='old name')throw new Error('Partial new entity collision differed');
  fs.mkdirSync(out,{recursive:true});
  fs.writeFileSync(path.join(out,'save-boundaries.json'),JSON.stringify({sourceCommit:build.source_commit,records},null,2)+'\n',{flag:'wx'});
  fs.writeFileSync(path.join(out,'save-boundaries-manifest.json'),JSON.stringify({sourceCommit:build.source_commit,node:process.version,buildManifestSha256:hash(buildPath),recipe:{path:'scripts/legacy_v6/review_save_capture.cjs',sha256:hash(__filename)},output:{path:'save-boundaries.json',sha256:hash(path.join(out,'save-boundaries.json'))}},null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({records:records.length,output:out}));
 }finally{if(data.isInitialized)await data.destroy();}
}
main().catch(error=>{console.error(error);process.exitCode=1});
