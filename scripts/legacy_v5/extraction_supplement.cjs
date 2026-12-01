// Follow-up cross-route and raw Responses boundaries. Original 117 records remain frozen.
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),crypto=require('node:crypto');
const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
const sourceRequire=require('node:module').createRequire(path.join(root,'package.json'));
const {ExtractionService}=sourceRequire('./dist/pipeline/extraction.service.js');
const {response}=require('./extraction_cases.cjs');
sourceRequire('@nestjs/common').Logger.overrideLogger(false);
for(const key of ['OPENAI_API_KEY','OPENAI_ADMIN_KEY','OPENAI_BASE_URL','OPENAI_ORGANIZATION','OPENAI_ORG_ID','OPENAI_PROJECT_ID','OPENAI_CUSTOM_HEADERS','LANGSMITH_TRACING','LANGCHAIN_TRACING_V2'])delete process.env[key];
const fetchOriginal=global.fetch;
global.fetch=(url,init)=>{if(new URL(url).hostname!=='127.0.0.1')throw Error('Remote model request denied');return fetchOriginal(url,init);};
const tool={id:'fc_synthetic',type:'function_call',call_id:'call_0',name:'extract_knowledge_graph',arguments:'{"entities":[{"name":"A"}],"relations":[]}'};
const cases=[
  {name:'responses-function',config:{MODEL_NAME:'gpt-4-codex'},responseOutput:[tool]},
  {name:'responses-function-wrong',config:{MODEL_NAME:'gpt-4-codex'},responseOutput:[{...tool,name:'wrong'}]},
  {name:'responses-function-bad',config:{MODEL_NAME:'gpt-4-codex'},responseOutput:[{...tool,arguments:'{'}]},
  ...[false,0,'a',[],{entities:'AB',relations:[]},{entities:[{name:'A'}],relations:[null]}].map((output,i)=>({name:`responses-primitive-${i}`,config:{MODEL_NAME:'fixture-codex'},output})),
  {name:'responses-entity-length',config:{MODEL_NAME:'fixture-codex'},output:{entities:{length:'synthetic'},relations:[]}},
  {name:'responses-error',config:{MODEL_NAME:'fixture-codex'},rawResponse:{output:[],error:{code:'synthetic_code',message:'synthetic response failure'}}},
  {name:'choices-missing',rawResponse:{id:'x'}},
  {name:'choice-message-missing',rawResponse:{choices:[{index:0,finish_reason:'stop'}]}},
  {name:'schema-overflow',text:'{"entities":[{"name":"A"}],"relations":[{"source":"A","target":"A","weight":1e309}]}'},
  ...['/','?q=fixture','#fragment',' '].map((suffix,i)=>({name:`base-suffix-${i}`,baseSuffix:suffix})),
  {name:'refusal-newline',refusal:'synthetic',text:'{"entities":[{"name":"a\nb"}],"relations":[]}'},
];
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
  const record={sourceCommit:'bb867d5e75d1c62d0d25243dd2f636492663b0fa',node:process.version,source:{'dist/pipeline/extraction.service.js':hash(path.join(root,'dist/pipeline/extraction.service.js'))},recipes:{'extraction_supplement.cjs':hash(__filename),'extraction_cases.cjs':hash(path.join(__dirname,'extraction_cases.cjs'))},observations};
  fs.writeFileSync(destination,JSON.stringify(record,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify(observations.map(o=>[o.recipe.name,o.result,o.wire.map(w=>w.path)])));
})().catch(error=>{console.error(error);process.exitCode=1;});
