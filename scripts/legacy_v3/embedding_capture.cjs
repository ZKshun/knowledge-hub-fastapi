// Original v3 EmbeddingService against a loopback HTTP fixture. No remote model calls.
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const root = path.resolve(process.argv[2]);
const output = path.resolve(process.argv[3]);
const source = require('./embedding_source.cjs').sourceInfo(root);
const sourceRequire = createRequire(path.join(root, 'package.json'));
const {EmbeddingService} = sourceRequire('./dist/pipeline/embedding.service.js');
const {ConfigService} = sourceRequire('@nestjs/config');
sourceRequire('@nestjs/common').Logger.overrideLogger(false);
for (const name of ['OPENAI_ORGANIZATION','OPENAI_ORG_ID','OPENAI_PROJECT_ID','OPENAI_BASE_URL','OPENAI_CUSTOM_HEADERS','OPENAI_ADMIN_KEY']) delete process.env[name];
const originalFetch = global.fetch;
global.fetch = (url, init) => {
  if (new URL(url).hostname !== '127.0.0.1') throw new Error('Only synthetic loopback embedding HTTP is authorized');
  return originalFetch(url, init);
};
const originalTimer = global.setTimeout;
let currentDelays = [];
// Only the original p-retry delay clock is virtualized. HTTP/fetch timers stay real.
global.setTimeout = function(callback, milliseconds, ...args) {
  const caller = new Error().stack.replaceAll('\\', '/').split('\n')[2] ?? '';
  if (caller.includes('utils/p-retry/')) {
    currentDelays.push(milliseconds);
    return originalTimer(callback, 0, ...args);
  }
  return originalTimer(callback, milliseconds, ...args);
};
const cases = [
  {name:'normal', texts:['# A\n\n中文😀','second'], config:{}},
  {name:'empty',texts:[],config:{}},
  {name:'batch-cap',texts:Array.from({length:25},(_,i)=>`input-${i}`),config:{EMBEDDING_BATCH_SIZE:'99'}},
  {name:'fractional',texts:Array.from({length:7},(_,i)=>`part-${i}`),config:{EMBEDDING_BATCH_SIZE:'2.5'}},
  {name:'sparse-fractional',texts:['a','b','c'],config:{EMBEDDING_BATCH_SIZE:'0.5'}},
  {name:'dimension-zero',texts:['a'],config:{EMBEDDING_DIMENSION:'0'}},
  {name:'dimension-nan',texts:['a'],config:{EMBEDDING_DIMENSION:'bad'}},
  {name:'dimension-infinity',texts:['a'],config:{EMBEDDING_DIMENSION:'Infinity'}},
  {name:'response-index-ignored',texts:['a','b'],config:{},mode:'reverse-index'},
  {name:'short-response',texts:['a','b'],config:{},mode:'short'},
  {name:'numeric-vector',texts:['a'],config:{},mode:'numeric'},
  {name:'bad-base64',texts:['a'],config:{},mode:'bad-base64'},
  {name:'base64-tail',texts:['a'],config:{},mode:'base64-tail'},
  {name:'missing-key',texts:['a'],config:{EMBEDDING_API_KEY:'',DASHSCOPE_API_KEY:'',OPENAI_API_KEY:''}},
  {name:'key-fallback',texts:['a'],config:{EMBEDDING_API_KEY:'',DASHSCOPE_API_KEY:'synthetic-fallback'}},
  ...[400,401,404,409,429,500,502].map(status=>({name:`http-${status}`,texts:['a'],config:{},status})),
  {name:'rate-short',texts:['a'],config:{},status:429,retryAfter:'0'},
  {name:'rate-long',texts:['a'],config:{},status:429,retryAfter:'61'},
  {name:'rate-quota',texts:['a'],config:{},status:429,errorCode:'insufficient_quota'},
  {name:'retry-then-success',texts:['a'],config:{},status:503,failCount:1},
];
async function capture(recipe) {
  const wire=[]; let active=0,maxActive=0;
  const server=http.createServer(async(req,res)=>{
    const buffers=[]; for await(const part of req) buffers.push(part);
    const raw=Buffer.concat(buffers); const body=JSON.parse(raw);
    wire.push({path:req.url,method:req.method,body,authorization:req.headers.authorization});
    active++;maxActive=Math.max(maxActive,active);
    await new Promise(resolve=>originalTimer(resolve,15));
    if(recipe.status && wire.length<=(recipe.failCount??Infinity)) {
      res.writeHead(recipe.status,{'Content-Type':'application/json',...(recipe.retryAfter?{'Retry-After':recipe.retryAfter}:{})});
      res.end(JSON.stringify({error:{message:'synthetic provider failure',type:'fixture_error',code:recipe.errorCode??'synthetic_error'}}));
    } else {
      const inputs=Array.isArray(body.input)?body.input:[body.input];
      let data=inputs.map((text,index)=>{
        const values=[index+0.25,-0.5,1.125,0];
        const bytes=Buffer.alloc(16);values.forEach((value,i)=>bytes.writeFloatLE(value,i*4));
        let embedding=bytes.toString('base64');
        if(recipe.mode==='numeric') embedding=values;
        if(recipe.mode==='bad-base64') embedding='!!!';
        if(recipe.mode==='base64-tail') embedding=Buffer.concat([bytes,Buffer.from([1])]).toString('base64');
        return {object:'embedding',index:recipe.mode==='reverse-index'?99-index:index,embedding};
      });
      if(recipe.mode==='short') data=data.slice(0,1);
      res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify({data,model:'synthetic-v3',object:'list'}));
    }
    active--;
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  currentDelays=[]; let result, effective;
  try {
    const service=new EmbeddingService(new ConfigService({
      EMBEDDING_API_KEY:'synthetic-local-key',EMBEDDING_BASE_URL:`http://127.0.0.1:${server.address().port}/v1`,
      EMBEDDING_DIMENSION:'4',EMBEDDING_MODEL:'synthetic-v3',...recipe.config,
    }));
    effective={batchSize:service.embeddings.batchSize,maxConcurrency:service.embeddings.caller.maxConcurrency,maxRetries:service.embeddings.caller.maxRetries};
    result={kind:'success',vectors:await service.embedBatch(recipe.texts)};
    if(service.embeddings.client) effective.clientTimeout=service.embeddings.client.timeout;
  } catch(error) { result={kind:'error',name:error.name,message:error.message}; }
  const delays=[...currentDelays];
  server.closeAllConnections();await new Promise(resolve=>server.close(resolve));
  return {recipe,wire,maxActive,requestedRetryDelaysMs:delays,effective,result};
}
(async()=>{
  const observations=[];
  for(const recipe of cases) observations.push(await capture(recipe));
  const original=fs.readFileSync(path.join(root,'dist/pipeline/embedding.service.js'));
  const record={sourceCommit:'96707be645ed649dbf306b2c8585016dbb4f7ebc',node:process.version,
    compiledSha256:crypto.createHash('sha256').update(original).digest('hex'),
    source,
    recipeSha256:crypto.createHash('sha256').update(fs.readFileSync(__filename)).digest('hex'),
    retryClock:'Only p-retry setTimeout is recorded and accelerated to 0ms; request/response are real HTTP.',observations};
  fs.mkdirSync(path.dirname(output),{recursive:true});fs.writeFileSync(output,JSON.stringify(record,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify(observations.map(o=>({case:o.recipe.name,requests:o.wire.length,...o.result}))))
})().catch(error=>{console.error(error);process.exitCode=1;});
