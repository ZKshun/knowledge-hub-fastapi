// Independent-review supplement: three observed differences plus unchanged control.
// Previous 117+19 records remain frozen; only fixed original on loopback.
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),crypto=require('node:crypto');
const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
const {sourceInfo}=require('./graph_source.cjs');
const {req:sourceRequire,metadata}=sourceInfo(root);
const {ExtractionService}=sourceRequire('./dist/pipeline/extraction.service.js');
const {response}=require('./extraction_cases.cjs');
sourceRequire('@nestjs/common').Logger.overrideLogger(false);
for(const key of ['OPENAI_API_KEY','OPENAI_ADMIN_KEY','OPENAI_BASE_URL','OPENAI_ORGANIZATION','OPENAI_ORG_ID','OPENAI_PROJECT_ID','OPENAI_CUSTOM_HEADERS','LANGSMITH_TRACING','LANGCHAIN_TRACING_V2'])delete process.env[key];
const fetchOriginal=global.fetch;
global.fetch=(url,init)=>{if(new URL(url).hostname!=='127.0.0.1')throw Error('Remote model request denied');return fetchOriginal(url,init);};
const good={entities:[{name:'synthetic-A'}],relations:[]};
const message={role:'assistant',content:JSON.stringify(good),refusal:null};
const completion=msg=>({id:'review',model:'qwen-plus',choices:[{index:0,message:msg,finish_reason:'stop'}]});
const reviewCases=[
 {name:'completions-tool-calls-object',model:'qwen-plus',body:completion({...message,tool_calls:{}})},
 {name:'completions-null-function',model:'qwen-plus',body:completion({...message,tool_calls:[{id:'call_0',type:'function',function:null}]})},
 {name:'responses-missing-annotations',model:'fixture-codex',body:{id:'review',object:'response',status:'completed',output:[{id:'msg',type:'message',role:'assistant',content:[{type:'output_text',text:JSON.stringify(good)}]}]}},
 {name:'function-numeric-schema-error',model:'gpt-4',body:completion({...message,tool_calls:[{id:'call_0',type:'function',function:{name:'extract_knowledge_graph',arguments:'{"entities":[{"name":1e20}],"relations":[]}'}}]})},
];
const cases=reviewCases.map(({name,model,body})=>({name,config:{MODEL_NAME:model},rawResponse:body}));
async function capture(recipe){
  const wire=[],responses=[],logs=[];
  const server=http.createServer(async(req,res)=>{
    const chunks=[];for await(const chunk of req)chunks.push(chunk);
    const raw=Buffer.concat(chunks).toString('utf8');
    const request={method:req.method,path:req.url,raw,body:JSON.parse(raw),headers:{}};
    for(const key of ['authorization','content-type','openai-organization','openai-project','x-synthetic','x-stainless-helper-method'])if(req.headers[key]!==undefined)request.headers[key]=req.headers[key];
    wire.push(request);
    const result=recipe.rawResponse??response(recipe,request);
    const body=JSON.stringify(result);
    responses.push({status:200,headers:{'content-type':'application/json'},raw:body});
    res.writeHead(200,{'content-type':'application/json'});res.end(body);
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  let result;
  try{
    const values={OPENAI_API_KEY:'synthetic-local-key',OPENAI_BASE_URL:`http://127.0.0.1:${server.address().port}/v1`+(recipe.baseSuffix??''),...recipe.config};
    const service=new ExtractionService({get:(key,fallback)=>Object.hasOwn(values,key)?values[key]:fallback});
    service.logger={log:message=>logs.push(message)};
    result={kind:'success',value:await service.extract('合成财务部负责差旅报销。',null,'合成制度')};
  }catch(error){result={kind:'error',name:error.name,message:error.message};}
  server.closeAllConnections();await new Promise(resolve=>server.close(resolve));
  return {recipe,wire,responses,logs,result};
}
(async()=>{
  const observations=[];for(const recipe of cases)observations.push(await capture(recipe));
  const hash=file=>crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
  const record={sourceCommit:'bb867d5e75d1c62d0d25243dd2f636492663b0fa',node:process.version,source:{'dist/pipeline/extraction.service.js':hash(path.join(root,'dist/pipeline/extraction.service.js'))},metadata,recipes:{'extraction_review.cjs':hash(__filename),'extraction_cases.cjs':hash(path.join(__dirname,'extraction_cases.cjs')),'graph_source.cjs':hash(path.join(__dirname,'graph_source.cjs'))},observations};
  fs.writeFileSync(destination,JSON.stringify(record,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify(observations.map(o=>[o.recipe.name,o.result,o.wire.map(w=>w.path)])));
})().catch(error=>{console.error(error);process.exitCode=1;});
