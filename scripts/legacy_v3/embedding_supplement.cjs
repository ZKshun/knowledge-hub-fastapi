'use strict';
// Fixed SDK HTTP supplements. Every fetch is checked/replaced with this process's
// loopback server, including fallback api.openai.com; no remote model is called.
const fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const {createRequire}=require('node:module');
const {sourceInfo,hash}=require('./embedding_source.cjs');
const root=path.resolve(process.argv[2]),output=path.resolve(process.argv[3]);
if(fs.existsSync(output))throw new Error('Refusing to overwrite original capture');
const source=sourceInfo(root),req=createRequire(path.join(root,'package.json'));
const {EmbeddingService}=req('./dist/pipeline/embedding.service.js'),{ConfigService}=req('@nestjs/config');
req('@nestjs/common').Logger.overrideLogger(false);
const realTimer=setTimeout,realFetch=global.fetch;
let delays=[];
global.setTimeout=function(fn,ms,...a){const caller=(new Error()).stack.replaceAll('\\','/').split('\n')[2]??'';if(caller.includes('utils/p-retry/')){delays.push(ms);return realTimer(fn,0,...a);}return realTimer(fn,ms,...a);};
const valid='{"data":[{"embedding":"AACAPw=="}]}';
const recipes=[
 {name:'text-json',status:200,type:'text/plain',raw:valid},
 {name:'json-empty',status:200,type:'application/json',raw:''},
 {name:'204',status:204,type:'application/json',raw:''},
 {name:'json-nan',status:200,type:'application/json',raw:'{"data":[{"embedding":[NaN,0,0,0]}]}'},
 {name:'json-truncated',status:200,type:'application/json',raw:'{"data":'},
 {name:'buffer-object',status:200,type:'application/json',raw:'{"data":[{"embedding":{"type":"Buffer","data":[0,0,128,63]}}]}'},
 {name:'array-like',status:200,type:'application/json',raw:'{"data":[{"embedding":{"0":0,"1":0,"2":128,"3":63,"length":4}}]}'},
 {name:'nested-bytes',status:200,type:'application/json',raw:'{"data":[{"embedding":[[],[0],[128],"63"]}]}'},
 {name:'empty-error',status:400,type:'application/json',raw:'{"error":{"message":""}}'},
 {name:'nested-error-message',status:400,type:'application/json',raw:'{"error":{"message":{"info":"x"}}}'},
 {name:'data-null',status:200,type:'application/json',raw:'{"data":null}'},
 {name:'data-missing',status:200,type:'application/json',raw:'{}'},
 {name:'data-object',status:200,type:'application/json',raw:'{"data":{}}'},
 {name:'embedding-null',status:200,type:'application/json',raw:'{"data":[{"embedding":null}]}'},
 {name:'retry-date',status:429,type:'application/json',headers:{'Retry-After':'2020-01-01T00:00:00Z'},raw:'{"error":{"message":"try later"}}'},
 {name:'context-overflow',status:400,type:'application/json',raw:'{"error":{"message":"maximum context length"}}'},
 {name:'tool-calls',status:400,type:'application/json',raw:'{"error":{"message":"bad tool_calls"}}'},
 {name:'delayed-body',status:200,type:'application/json',raw:valid,bodyDelayMs:300,timeoutMs:100},
 {name:'delayed-headers',status:200,type:'application/json',raw:valid,headersDelayMs:300,timeoutMs:100},
 {name:'body-eof',status:200,type:'application/json',raw:valid,eof:true},
 {name:'headers-default',status:200,type:'application/json',raw:valid},
 {name:'headers-sdk',status:200,type:'application/json',raw:valid,env:{OPENAI_ORG_ID:' org-sdk ',OPENAI_PROJECT_ID:' project-sdk '}},
 {name:'headers-langchain',status:200,type:'application/json',raw:valid,env:{OPENAI_ORGANIZATION:' org-lc ',OPENAI_ORG_ID:'org-sdk',OPENAI_PROJECT_ID:' project-sdk '}},
 {name:'headers-empty-langchain',status:200,type:'application/json',raw:valid,env:{OPENAI_ORGANIZATION:'',OPENAI_ORG_ID:'org-sdk'}},
 {name:'headers-custom',status:200,type:'application/json',raw:valid,env:{OPENAI_CUSTOM_HEADERS:'X-Synthetic: yes\nAuthorization: Bearer custom\nOpenAI-Project: custom-project'}},
 {name:'empty-base-sdk-fallback',status:200,type:'application/json',raw:valid,config:{EMBEDDING_BASE_URL:''},env:{OPENAI_BASE_URL:' http://127.0.0.1:58103/fallback '}},
 {name:'empty-base-default-fallback',status:200,type:'application/json',raw:valid,config:{EMBEDDING_BASE_URL:''}},
];
const envNames=['OPENAI_API_KEY','OPENAI_ORGANIZATION','OPENAI_ORG_ID','OPENAI_PROJECT_ID','OPENAI_BASE_URL','OPENAI_CUSTOM_HEADERS','OPENAI_ADMIN_KEY'];
async function capture(recipe){
 for(const name of envNames)delete process.env[name];Object.assign(process.env,recipe.env||{});
 const wire=[],requestedURLs=[];delays=[];
 const server=http.createServer(async(q,p)=>{
  const chunks=[];for await(const piece of q)chunks.push(piece);
  wire.push({method:q.method,path:q.url,body:JSON.parse(Buffer.concat(chunks)),headers:Object.fromEntries(Object.entries(q.headers).filter(([key])=>['authorization','openai-organization','openai-project','x-synthetic'].includes(key)))});
  if(recipe.headersDelayMs)await new Promise(x=>realTimer(x,recipe.headersDelayMs));
  if(p.destroyed)return;
  p.writeHead(recipe.status,{'content-type':recipe.type,'content-length':Buffer.byteLength(recipe.raw)+(recipe.eof?10:0),...recipe.headers});p.flushHeaders();
  if(recipe.bodyDelayMs)await new Promise(x=>realTimer(x,recipe.bodyDelayMs));
  if(recipe.eof){p.write('{"data":');await new Promise(x=>realTimer(x,10));p.destroy();}else p.end(recipe.raw);
 });
 await new Promise(x=>server.listen(0,'127.0.0.1',x));const base=`http://127.0.0.1:${server.address().port}`;
 global.fetch=(url,init)=>{const target=new URL(url);requestedURLs.push(target.origin==='https://api.openai.com'?target.toString():target.pathname);return realFetch(base+target.pathname+target.search,init);};
 let result,effective;
 try{const s=new EmbeddingService(new ConfigService({EMBEDDING_API_KEY:'synthetic',EMBEDDING_BASE_URL:base+'/v1',EMBEDDING_DIMENSION:4,...recipe.config}));if(recipe.timeoutMs)s.embeddings.timeout=recipe.timeoutMs;result={kind:'success',vectors:await s.embedBatch(['x'])};effective={timeout:s.embeddings.client?.timeout,baseURL:s.embeddings.client?.baseURL.replace(base,'<local>')};}
 catch(e){result={kind:'error',name:e.name,message:e.message};}
 server.closeAllConnections();await new Promise(x=>server.close(x));global.fetch=realFetch;
 return {recipe,wire,requestedURLs,requestedRetryDelaysMs:[...delays],effective,result};
}
(async()=>{const observations=[];for(const r of recipes){observations.push(await capture(r));console.log(r.name,observations.at(-1).wire.length,observations.at(-1).result.kind);}
 fs.mkdirSync(path.dirname(output),{recursive:true});fs.writeFileSync(output,JSON.stringify({source,recipeSha256:hash(fs.readFileSync(__filename)),
  interception:'Every fetch sent to child-only loopback; requested URL retained. Only direct p-retry timers accelerated. timeoutMs overrides explicitly scale diagnostics, not defaults.',observations},null,2)+'\n',{flag:'wx'});
})().catch(e=>{console.error(e);process.exitCode=1;});
