/* Direct original Search catch boundary: ResponseError.message retains its JS value. */
'use strict';
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'../..'),legacy=path.resolve(process.argv[2]||path.join(root,'.local/legacy-v4'));
const output=path.resolve(process.argv[3]||path.join(root,'tests/fixtures/contracts/v4/search'));
const req=createRequire(path.join(legacy,'package.json'));req('reflect-metadata');req('@nestjs/common').Logger.overrideLogger(false);
const file=['dist/src/pipeline/search-index.service.js','dist/pipeline/search-index.service.js'].map(file=>path.join(legacy,file)).find(file=>fs.existsSync(file));
const {SearchIndexService}=req(file);
const sha=data=>crypto.createHash('sha256').update(data).digest('hex');
const bodies=[{error:{type:{toString:1}}},{error:{type:false}},{error:{type:'outer',caused_by:{type:'inner',reason:'synthetic'}}}];
async function capture(body){
  const requests=[];
  const server=http.createServer(async(request,response)=>{
    for await(const _ of request){}requests.push({method:request.method,url:request.url});
    response.setHeader('x-elastic-product','Elasticsearch');response.setHeader('content-type','application/json');
    if(request.url==='/_cluster/health'){response.end('{"status":"green"}');return;}
    if(request.method==='HEAD'){response.end();return;}
    response.statusCode=500;response.end(JSON.stringify(body));
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const service=new SearchIndexService({get:(key,fallback)=>key==='ELASTICSEARCH_NODE'?`http://127.0.0.1:${server.address().port}`:fallback});
  const steps=[];
  try{
    await service.onModuleInit();
    for(const [label,call]of[['index',()=>service.indexDocument({id:'v4-search-error-shape'})],['delete',()=>service.deleteDocument('v4-search-error-shape')]]){
      try{await call();steps.push({label,error:null});}catch(error){steps.push({label,error:{name:error.name,message:error.message}});}
    }
  }finally{await service.onModuleDestroy();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
  return{body,requests,steps};
}
(async()=>{
  const captures=[];for(const body of bodies)captures.push(await capture(body));
  fs.mkdirSync(output,{recursive:true});const target=path.join(output,'error-shape.json');
  fs.writeFileSync(target,JSON.stringify(captures,null,2)+'\n');
  fs.writeFileSync(path.join(output,'error-shape-manifest.json'),JSON.stringify({sourceCommit:'3199525bd11e7ea78de1c20217bb0b2ebab44420',
    recipeSha256:sha(fs.readFileSync(__filename)),compiledSha256:sha(fs.readFileSync(file)),
    file:'error-shape.json',sha256:sha(fs.readFileSync(target))},null,2)+'\n');console.log(captures.map(item=>item.steps));
})().catch(error=>{console.error(error);process.exitCode=1;});
