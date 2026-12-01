// Synthetic inputs only. Expected values are obtained from the fixed original.
const value = {
  entities: [
    {name:' 财务部 ',type:' organization ',description:' 审批 ',aliases:[' 财务 ','','财务']},
    {name:'差旅报销',type:'流程'},
    {name:'财务部',type:'PERSON'},
    {name:' '},
  ],
  relations: [
    {source:' 财务部 ',target:'差旅报销',type:' responsible_for ',weight:0},
    {source:'财务部',target:'差旅报销',relation:'',type:'USES',weight:1},
    {source:'财务部',target:'财务部',relation:'unknown'},
    {source:'财务',target:'差旅报销',relation:'USES'},
  ],
};
const empty = {entities:[],relations:[]};
const cases = [
  {name:'normal',output:value},
  {name:'empty-result',output:empty},
  {name:'unknown-fields',output:{...empty,unused:1,entities:[{name:'A',extra:2}]}},
  ...['',' \t\n\ufeff',null,0,false,[],{},'\u0085'].map((content,i)=>({name:`content-${i}`,content})),
  {name:'content-undefined',omitContent:true},
  {name:'heading-empty',heading:''},
  {name:'heading-array',heading:['A',null,2],title:{a:1}},
  {name:'heading-bad-object',heading:{toString:1}},
  {name:'title-bad-object',title:{toString:1}},
  {name:'utf16-split',content:'a'.repeat(3999)+'😀tail'},
  {name:'utf16-4000',content:'😀'.repeat(2000)+'tail'},
  {name:'raw-whitespace',content:' \ufeffA \n',heading:null},
  {name:'no-key',config:{OPENAI_API_KEY:'',LLM_API_KEY:'',DASHSCOPE_API_KEY:''}},
  {name:'no-key-empty',content:'',config:{OPENAI_API_KEY:''}},
  ...['-1','2.7','0','NaN','Infinity','-Infinity',null,''].map((limit,i)=>({name:`limits-${i}`,config:{KG_MAX_ENTITIES:limit,KG_MAX_RELATIONS:limit},output:value})),
  ...['qwen-plus','gpt-3.5-turbo','gpt-4','gpt-4-turbo','gpt-4o','gpt-4.1','o3-mini','gpt-5','gpt-5-chat','gpt-5.2-pro','fixture-codex'].map(model=>({name:`model-${model}`,config:{MODEL_NAME:model}})),
  ...[
    ['root-null',null],['root-array',[]],['entities-missing',{relations:[]}],
    ['entities-null',{entities:null,relations:[]}],['relations-missing',{entities:[]}],
    ['entity-null',{entities:[null],relations:[]}],
    ['name-number',{entities:[{name:42}],relations:[]}],
    ['name-missing',{entities:[{}],relations:[]}],
    ['type-null',{entities:[{name:'A',type:null}],relations:[]}],
    ['alias-number',{entities:[{name:'A',aliases:[1]}],relations:[]}],
    ...[true,'0.5',-0.1,1.1,null].map((weight,i)=>[`weight-${i}`,{entities:[{name:'A'}],relations:[{source:'A',target:'A',weight}]}]),
  ].map(([name,output])=>({name:`schema-${name}`,output})),
  ...[
    ['bad-json','{'],['fenced','```json\n{"entities":[],"relations":[]}\n```'],
    ['empty',''],['null',null],['trailing','{"entities":[],"relations":[]} trailing'],
  ].map(([name,text])=>({name:`content-response-${name}`,text})),
  {name:'refusal-valid',refusal:'synthetic refusal'},
  {name:'refusal-fenced',refusal:'synthetic refusal',text:'```json\n{"entities":[],"relations":[]}\n```'},
  {name:'refusal-null',refusal:'synthetic refusal',text:null},
  {name:'choices-empty',choices:[]},
  {name:'finish-length',finish:'length'},
  {name:'finish-filter',finish:'content_filter'},
  {name:'choices-second-invalid',secondChoice:true},
  {name:'schema-multiple',output:{entities:[{name:3,type:null,aliases:[false]}],relations:[{}]}},
  {name:'refusal-schema',refusal:'synthetic refusal',output:{entities:[{name:3}],relations:[]}},
  {name:'responses-fenced',config:{MODEL_NAME:'fixture-codex'},text:'```json\n{"entities":[],"relations":[]}\n```'},
  {name:'responses-schema',config:{MODEL_NAME:'fixture-codex'},output:{entities:[{name:3}],relations:[]}},
  ...[
    ['null',null],['missing',{}],['entities-object',{entities:{},relations:[]}],
    ['entity-null',{entities:[null],relations:[]}],
    ['aliases-loose',{entities:[{name:'A',aliases:[null,true,12,{},[],['x']]}],relations:[]}],
    ['aliases-object',{entities:[{name:'A',aliases:{}}],relations:[]}],
    ['type-number',{entities:[{name:'A',type:1}],relations:[]}],
    ['description-number',{entities:[{name:'A',description:1}],relations:[]}],
    ['weight-loose',{entities:[{name:'A'}],relations:[{source:'A',target:'A',weight:3},{source:'A',target:'A',weight:'0.2'}]}],
    ['relations-object',{entities:[],relations:{}}],
  ].map(([name,output])=>({name:`responses-raw-${name}`,config:{MODEL_NAME:'fixture-codex'},output})),
  {name:'responses-empty',config:{MODEL_NAME:'fixture-codex'},responseOutput:[]},
  {name:'responses-refusal',config:{MODEL_NAME:'fixture-codex'},responseOutput:[{id:'msg_refusal',type:'message',role:'assistant',content:[{type:'refusal',refusal:'synthetic'}]}]},
  ...[
    ['one',[{name:'extract_knowledge_graph',arguments:JSON.stringify(value)}]],
    ['two',[{name:'extract_knowledge_graph',arguments:JSON.stringify(empty)},{name:'extract_knowledge_graph',arguments:'{'}]],
    ['wrong',[{name:'other',arguments:JSON.stringify(empty)}]],
    ['none',[]],['bad',[{name:'extract_knowledge_graph',arguments:'{'}]],
    ['schema',[{name:'extract_knowledge_graph',arguments:'{"entities":[{"name":2}],"relations":[]}'}]],
    ['invalid-then-valid',[{name:'extract_knowledge_graph',arguments:'{'},{name:'extract_knowledge_graph',arguments:JSON.stringify(value)}]],
  ].map(([name,tools])=>({name:`function-${name}`,config:{MODEL_NAME:'gpt-4'},tools})),
  ...[400,401,404,429,503].map(status=>({name:`http-${status}`,status})),
  {name:'http-quota',status:429,code:'insufficient_quota'},
  {name:'http-context',status:400,errorMessage:'maximum context length exceeded'},
  {name:'http-tools',status:400,errorMessage:'invalid tool_calls payload'},
  {name:'http-redirect',redirect:true},
  {name:'header-timeout',config:{KG_LLM_TIMEOUT_MS:'500'},headersDelayMs:1500},
  {name:'body-after-deadline',config:{KG_LLM_TIMEOUT_MS:'500'},bodyDelayMs:1500},
  {name:'response-eof',eof:true},
  {name:'request-eof',disconnect:true},
  {name:'headers',env:{OPENAI_ORGANIZATION:' org ',OPENAI_ORG_ID:'other',OPENAI_PROJECT_ID:' project ',OPENAI_CUSTOM_HEADERS:'X-Synthetic: probe\nAuthorization: Bearer override'}},
  {name:'config-key-fallback',mode:'config',config:{OPENAI_API_KEY:'',LLM_API_KEY:'second',DASHSCOPE_API_KEY:'third'}},
  {name:'config-key-priority',mode:'config',config:{OPENAI_API_KEY:'first',LLM_API_KEY:'second',DASHSCOPE_API_KEY:'third'}},
  {name:'config-key-whitespace',mode:'config',config:{OPENAI_API_KEY:' '}},
  {name:'key-fallback-wire',config:{OPENAI_API_KEY:'',LLM_API_KEY:'synthetic-llm',DASHSCOPE_API_KEY:'synthetic-dashscope'}},
  {name:'key-dashscope-wire',config:{OPENAI_API_KEY:'',DASHSCOPE_API_KEY:'synthetic-dashscope'}},
  {name:'config-base-model-fallback',mode:'config',config:{OPENAI_BASE_URL:'',LLM_BASE_URL:'http://127.0.0.1:1/fallback',MODEL_NAME:'',LLM_MODEL:'fallback'}},
  ...[null,'','0','-1','1.25','NaN','Infinity'].map((timeout,i)=>({name:`config-timeout-${i}`,mode:'config',config:{KG_LLM_TIMEOUT_MS:timeout}})),
];
function response(recipe, request) {
  if (recipe.status) return {error:{message:recipe.errorMessage??'synthetic provider failure',type:'fixture_error',code:recipe.code??'synthetic_error'}};
  const output=Object.hasOwn(recipe,'output')?recipe.output:empty;
  const content=Object.hasOwn(recipe,'text')?recipe.text:JSON.stringify(output);
  if(request.path.endsWith('/responses')) return {
    id:'resp_synthetic',object:'response',created_at:0,status:'completed',model:request.body.model,
    output:recipe.responseOutput??[{id:'msg_synthetic',type:'message',role:'assistant',status:'completed',content:[{type:'output_text',text:content,annotations:[]}]}],
    usage:{input_tokens:1,output_tokens:1,total_tokens:2},
  };
  const tools=recipe.tools??(request.body.tools?[{name:'extract_knowledge_graph',arguments:JSON.stringify(output)}]:undefined);
  const message={role:'assistant',content,refusal:recipe.refusal??null};
  if(tools) message.tool_calls=tools.map((item,i)=>({id:`call_${i}`,type:'function',function:item}));
  const choices=Object.hasOwn(recipe,'choices')?recipe.choices:[{index:0,message,finish_reason:recipe.finish??'stop'}];
  if(recipe.secondChoice) choices.push({index:1,message:{role:'assistant',content:'{'},finish_reason:'stop'});
  return {id:'chatcmpl-synthetic',object:'chat.completion',created:0,model:request.body.model,choices,usage:{prompt_tokens:1,completion_tokens:1,total_tokens:2}};
}
module.exports={cases,response};
