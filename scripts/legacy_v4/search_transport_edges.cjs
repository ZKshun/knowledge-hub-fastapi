/* Pinned Search SDK product-check and non-error HTTP status boundaries. */
'use strict';
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'../..'),legacy=path.resolve(process.argv[2]||path.join(root,'.local/legacy-v4'));
const output=path.resolve(process.argv[3]||path.join(root,'tests/fixtures/contracts/v4/search'));
const req=createRequire(path.join(legacy,'package.json'));req('reflect-metadata');req('@nestjs/common').Logger.overrideLogger(false);
const file=['dist/src/pipeline/search-index.service.js','dist/pipeline/search-index.service.js'].map(file=>path.join(legacy,file)).find(file=>fs.existsSync(file));
const {SearchIndexService}=req(file);const sha=data=>crypto.createHash('sha256').update(data).digest('hex');
async function capture(scenario){
  const requests=[],logs=[];
  const server=http.createServer(async(request,response)=>{
    for await(const _ of request){}requests.push({method:request.method,url:request.url});
    if(scenario!=='missing_product_init'&&!(scenario==='missing_product_index'&&request.method==='PUT'))
      response.setHeader('x-elastic-product','Elasticsearch');
    response.setHeader('content-type','application/json');
    if(request.url==='/_cluster/health'){response.end('{"status":"green"}');return;}
    if(request.method==='HEAD'){response.end();return;}
    if(scenario==='index_299'&&request.method==='PUT')response.statusCode=299;
    if(scenario==='index_302'&&request.method==='PUT')response.statusCode=302;
    if(scenario==='delete_302'&&request.method==='DELETE')response.statusCode=302;
    response.end('{"result":"ok"}');
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const node=`http://127.0.0.1:${server.address().port}`;
  const service=new SearchIndexService({get:(key,fallback)=>key==='ELASTICSEARCH_NODE'?node:fallback});
  service.logger={log:value=>logs.push({level:'log',message:value.replaceAll(node,'<NODE>')}),warn:value=>logs.push({level:'warn',message:value.replaceAll(node,'<NODE>')})};
  const steps=[];
  try{
    for(const[label,call]of[['initialize',()=>service.onModuleInit()],['index',()=>service.indexDocument({id:'v4-search-transport'})],['delete',()=>service.deleteDocument('v4-search-transport')]]){
      try{await call();steps.push({label,error:null});}catch(error){steps.push({label,error:{name:error.name,message:error.message}});}
    }
  }finally{await service.onModuleDestroy();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
  return{scenario,requests,steps,logs};
}
(async()=>{
  const captures=[];for(const scenario of ['missing_product_init','missing_product_index','index_299','index_302','delete_302'])captures.push(await capture(scenario));
  fs.mkdirSync(output,{recursive:true});const target=path.join(output,'transport-edges.json');
  fs.writeFileSync(target,JSON.stringify(captures,null,2)+'\n');
  fs.writeFileSync(path.join(output,'transport-edges-manifest.json'),JSON.stringify({sourceCommit:'3199525bd11e7ea78de1c20217bb0b2ebab44420',
    recipeSha256:sha(fs.readFileSync(__filename)),compiledSha256:sha(fs.readFileSync(file)),
    file:'transport-edges.json',sha256:sha(fs.readFileSync(target))},null,2)+'\n');console.log(captures.map(item=>[item.scenario,item.steps]));
})().catch(error=>{console.error(error);process.exitCode=1;});
