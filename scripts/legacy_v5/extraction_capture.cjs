// Fixed v5 ExtractionService + actual locked SDK, synthetic loopback only.
const fs=require('node:fs');
const path=require('node:path');
const http=require('node:http');
const crypto=require('node:crypto');
const {createRequire}=require('node:module');
const {cases,response}=require('./extraction_cases.cjs');
const root=path.resolve(process.argv[2]);
const destination=path.resolve(process.argv[3]);
const sourceRequire=createRequire(path.join(root,'package.json'));
const {ExtractionService}=sourceRequire('./dist/pipeline/extraction.service.js');
sourceRequire('@nestjs/common').Logger.overrideLogger(false);
const envKeys=['OPENAI_API_KEY','OPENAI_ADMIN_KEY','OPENAI_BASE_URL','OPENAI_ORGANIZATION','OPENAI_ORG_ID','OPENAI_PROJECT_ID','OPENAI_CUSTOM_HEADERS','LANGSMITH_TRACING','LANGCHAIN_TRACING_V2'];
for(const key of envKeys) delete process.env[key];
const originalFetch=global.fetch;
global.fetch=(input,init)=>{
  const url=new URL(typeof input==='string'?input:input.url??input);
  if(url.hostname!=='127.0.0.1') throw Error('Remote model request rejected by synthetic capture guard');
  return originalFetch(input,init);
};
function hash(bytes){return crypto.createHash('sha256').update(bytes).digest('hex');}
function tagged(value){
  if(value===undefined) return {$undefined:true};
  if(typeof value==='number'&&!Number.isFinite(value)) return {$number:String(value)};
  return value;
}
async function capture(recipe){
  const wire=[],responses=[],logs=[],getters=[];
  const server=http.createServer(async(req,res)=>{
    const chunks=[];for await(const chunk of req)chunks.push(chunk);
    const raw=Buffer.concat(chunks).toString('utf8');
    const request={method:req.method,path:req.url,raw,body:JSON.parse(raw),headers:{}};
    for(const key of ['authorization','content-type','openai-organization','openai-project','x-synthetic','x-stainless-helper-method']) {
      if(req.headers[key]!==undefined) request.headers[key]=req.headers[key];
    }
    wire.push(request);
    if(recipe.disconnect){responses.push({disconnect:true});req.socket.destroy();return;}
    if(recipe.redirect&&!req.url.endsWith('/redirected')){responses.push({status:307,headers:{location:'/redirected'},raw:''});res.writeHead(307,{Location:'/redirected'});res.end();return;}
    const rawResponse=JSON.stringify(response(recipe,request));
    responses.push({status:recipe.status??200,headers:{'content-type':'application/json'},raw:rawResponse});
    if(recipe.headersDelayMs) await new Promise(resolve=>setTimeout(resolve,recipe.headersDelayMs));
    res.writeHead(recipe.status??200,{'content-type':'application/json','content-length':Buffer.byteLength(rawResponse)+(recipe.eof?10:0)});
    res.flushHeaders();
    if(recipe.bodyDelayMs) await new Promise(resolve=>setTimeout(resolve,recipe.bodyDelayMs));
    if(recipe.eof){res.write('{"choices":');res.socket?.destroy();return;}
    res.end(rawResponse);
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const base=`http://127.0.0.1:${server.address().port}/v1`;
  for(const key of envKeys) delete process.env[key];
  Object.assign(process.env,recipe.env??{});
  const settings={OPENAI_API_KEY:'synthetic-local-key',OPENAI_BASE_URL:base,...recipe.config};
  let result,effective;
  try{
    const service=new ExtractionService({get(key,fallback){getters.push(key);return Object.hasOwn(settings,key)?settings[key]:fallback;}});
    service.logger={log(message){logs.push(String(message));},warn(message){logs.push(String(message));}};
    const bound=service.structuredLlm?.first?.bound??service.structuredLlm?.first;
    effective={maxEntities:tagged(service.maxEntities),maxRelations:tagged(service.maxRelations),configured:!!service.structuredLlm};
    if(bound)effective.chat={model:bound.model,temperature:bound.temperature,timeout:bound.timeout,maxRetries:bound.caller?.maxRetries,apiKey:bound.apiKey,baseURL:bound.clientConfig?.baseURL};
    const value=recipe.mode==='config'?null:await service.extract(recipe.omitContent?undefined:(Object.hasOwn(recipe,'content')?recipe.content:'合成财务部负责差旅报销。'),Object.hasOwn(recipe,'heading')?recipe.heading:null,Object.hasOwn(recipe,'title')?recipe.title:'合成制度');
    result={kind:'success',value:tagged(value)};
  }catch(error){result={kind:'error',name:error.name,message:error.message};}
  server.closeAllConnections();await new Promise(resolve=>server.close(resolve));
  if(effective?.chat?.baseURL===base)effective.chat.baseURL='$BASE';
  return {recipe,wire,responses,logs,getters,effective,result};
}
(async()=>{
  const observations=[];
  for(const recipe of cases){observations.push(await capture(recipe));process.stderr.write(recipe.name+'\n');}
  const files=['dist/pipeline/extraction.service.js','dist/pipeline/kg-extraction.schema.js','pnpm-lock.yaml',
    'node_modules/@langchain/openai/dist/chat_models/base.js','node_modules/@langchain/openai/dist/chat_models/completions.js',
    'node_modules/@langchain/openai/dist/chat_models/responses.js','node_modules/@langchain/openai/dist/chat_models/index.js',
    'node_modules/@langchain/core/dist/output_parsers/structured.js','node_modules/@langchain/core/dist/utils/types/zod.js'];
  const source=Object.fromEntries(files.map(file=>[file,hash(fs.readFileSync(path.join(root,file)))]));
  const recipes=Object.fromEntries([__filename,path.join(__dirname,'extraction_cases.cjs')].map(file=>[path.basename(file),hash(fs.readFileSync(file))]));
  const record={sourceCommit:'bb867d5e75d1c62d0d25243dd2f636492663b0fa',node:process.version,platform:process.platform,source,recipes,
    instrumentation:'Original service methods and SDK unchanged. Instance logger collected; environment cleared per recipe; only loopback fetch allowed. Real HTTP timers; no retry timer virtualization. Ephemeral base URL only in effective config replaced with $BASE; raw wire untouched.',observations};
  fs.mkdirSync(path.dirname(destination),{recursive:true});fs.writeFileSync(destination,JSON.stringify(record,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({observations:observations.length,results:observations.map(item=>[item.recipe.name,item.wire.length,item.result.kind,item.result.name])}));
})().catch(error=>{console.error(error);process.exitCode=1;});
