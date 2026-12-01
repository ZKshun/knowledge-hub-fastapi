/* Fixed v4 classes sharing one process, but independent ES client state. */
'use strict';
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'../..'),legacy=path.resolve(process.argv[2]||path.join(root,'.local/legacy-v4'));
const output=path.resolve(process.argv[3]||path.join(root,'tests/fixtures/contracts/v4/search'));
const req=createRequire(path.join(legacy,'package.json'));
req('reflect-metadata');req('@nestjs/common').Logger.overrideLogger(false);
const compiled=fs.existsSync(path.join(legacy,'dist/src'))?'dist/src':'dist';
const searchFile=path.join(legacy,compiled,'pipeline/search-index.service.js');
const vectorFile=path.join(legacy,compiled,'pipeline/vector-index.service.js');
const {SearchIndexService}=req(searchFile),{VectorIndexService}=req(vectorFile);
const clock='2026-12-01T00:00:00.123Z',RealDate=Date;
global.Date=class extends RealDate{constructor(...args){super(...(args.length?args:[clock]));}static now(){return RealDate.now();}};
const sha=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
async function capture(failed){
  const requests={search:[],vector:[]};
  const server=http.createServer(async(request,response)=>{
    const raw=[];for await(const part of request)raw.push(part);
    const lane=request.url.split('/')[1],url=request.url.slice(lane.length+1);
    requests[lane].push({method:request.method,url,bodyUtf8:Buffer.concat(raw).toString('utf8')});
    response.setHeader('x-elastic-product','Elasticsearch');response.setHeader('content-type','application/json');
    if(url==='/_cluster/health'&&lane===failed){response.statusCode=500;response.end(JSON.stringify({error:{type:'synthetic_error',reason:'health failed'}}));return;}
    response.end(JSON.stringify(url==='/_cluster/health'?{status:'green'}:{result:'ok'}));
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const node=`http://127.0.0.1:${server.address().port}`;
  const config=lane=>({get:(key,fallback)=>key==='ELASTICSEARCH_NODE'?`${node}/${lane}`:key==='EMBEDDING_DIMENSION'?4:fallback});
  const search=new SearchIndexService(config('search')),vector=new VectorIndexService(config('vector'));
  try{
    await Promise.all([search.onModuleInit(),vector.onModuleInit()]);
    await search.indexDocument({id:'v4-search-independent',title:'independent'});
    await vector.deleteByDocId('v4-search-independent');
  }finally{await Promise.all([search.onModuleDestroy(),vector.onModuleDestroy()]);server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
  return{failed,requests};
}
(async()=>{
  const captures=[await capture('search'),await capture('vector')];
  fs.mkdirSync(output,{recursive:true});const file=path.join(output,'independence.json');
  fs.writeFileSync(file,JSON.stringify(captures,null,2)+'\n');
  fs.writeFileSync(path.join(output,'independence-manifest.json'),JSON.stringify({sourceCommit:'3199525bd11e7ea78de1c20217bb0b2ebab44420',
    clock,recipeSha256:sha(fs.readFileSync(__filename)),compiled:[searchFile,vectorFile].map(file=>({path:path.relative(legacy,file).replaceAll('\\','/'),sha256:sha(fs.readFileSync(file))})),
    file:'independence.json',sha256:sha(fs.readFileSync(file))},null,2)+'\n');console.log(captures);
})().catch(error=>{console.error(error);process.exitCode=1;});
