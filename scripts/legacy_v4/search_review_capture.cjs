/* Original independent-review cases I1/I2/I3; fixed v4, synthetic loopback only. */
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),crypto=require('node:crypto'),{createRequire}=require('node:module');
const root=path.resolve(__dirname,'../..'),legacy=path.resolve(process.argv[2]||path.join(root,'.local/legacy-v4')),req=createRequire(path.join(legacy,'package.json'));
const destination=path.resolve(process.argv[3]||path.join(root,'tests/fixtures/contracts/v4/search/review-regressions.json'));
if(fs.existsSync(destination))throw Error('Choose a new evidence output');
const manifest=JSON.parse(fs.readFileSync(path.resolve(process.argv[4]||path.join(root,'.local/v4-source-build-manifest.json'))));
const compiled='dist/pipeline/search-index.service.js';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
if(sha(fs.readFileSync(path.join(legacy,compiled)))!==manifest.compiled_files.find(x=>x.path===compiled).sha256)throw Error('compiled mismatch');
if(manifest.source_commit!=='3199525bd11e7ea78de1c20217bb0b2ebab44420')throw Error('wrong source');
for(const item of [...manifest.source_files,...manifest.compiled_files]){if(sha(fs.readFileSync(path.join(legacy,item.path)))!==item.sha256)throw Error(item.path);}
req('reflect-metadata');req('@nestjs/common').Logger.overrideLogger(false);
const {SearchIndexService}=req(path.join(legacy,compiled));
async function capture(scenario){
 const requests=[],logs=[],steps=[];
 const server=http.createServer(async(q,s)=>{
  for await(const _ of q){} requests.push(q.method+' '+q.url);
  s.setHeader('x-elastic-product','Elasticsearch');s.setHeader('content-type','application/json');
  if(q.url==='/_cluster/health'){s.end('{"status":"green"}');return;}
  if(q.method==='HEAD'){s.statusCode=scenario==='head_302'?302:200;s.end();return;}
  if(q.url==='/kh_document'){s.statusCode=400;s.end('{"error":{"type":"resource_already_exists_exception"}}');return;}
  if(scenario==='index_redirect'&&q.method==='PUT'&&q.url.startsWith('/kh_document/_doc/')){
   s.statusCode=302;s.setHeader('location','/redirect-target');s.end('{"result":"redirect"}');return;
  }
  if(scenario==='cause_array') {s.statusCode=500;s.end('{"error":{"type":false,"caused_by":[]}}');return;}
  s.statusCode=200;s.end('{"result":"ok"}');
 });
 await new Promise(r=>server.listen(0,'127.0.0.1',r));const node=`http://127.0.0.1:${server.address().port}`;
 const service=new SearchIndexService({get:(k,f)=>k==='ELASTICSEARCH_NODE'?node:f});
 service.logger={log:x=>logs.push(['info',x.replaceAll(node,'<NODE>')]),warn:x=>logs.push(['warning',x.replaceAll(node,'<NODE>')])};
 try{for(const [label,fn]of[['initialize',()=>service.onModuleInit()],['index',()=>service.indexDocument({id:'review-owned'})],['delete',()=>service.deleteDocument('review-owned')]]){
  try{await fn();steps.push({label,error:null});}catch(e){steps.push({label,error:{name:e.name,message:e.message}});}
 }}finally{await service.onModuleDestroy();server.closeAllConnections();await new Promise(r=>server.close(r));}
 return{scenario,requests,steps,logs};
}
(async()=>{const observations=[];for(const s of ['head_302','index_redirect','cause_array'])observations.push(await capture(s));fs.mkdirSync(path.dirname(destination),{recursive:true});fs.writeFileSync(destination,JSON.stringify({source:manifest.source_commit,node:process.version,compiledSha256:sha(fs.readFileSync(path.join(legacy,compiled))),observations},null,2)+'\n');fs.writeFileSync(destination.replace(/\.json$/, '-manifest.json'),JSON.stringify({sourceCommit:manifest.source_commit,compiledSha256:sha(fs.readFileSync(path.join(legacy,compiled))),recipeSha256:sha(fs.readFileSync(__filename)),file:path.basename(destination),sha256:sha(fs.readFileSync(destination))},null,2)+'\n');console.log(observations);})().catch(e=>{console.error(e);process.exitCode=1;});
