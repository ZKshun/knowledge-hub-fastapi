'use strict';
// Original GraphBuildService with observed collaborator calls, never a reimplementation.
const path = require('node:path');
const {sourceInfo,tagged,writeRecord} = require('./graph_source.cjs');
const RealDate = Date;
const NOW = '2026-12-01T00:00:00.123Z';
const doc = {id:'v5-graph-A', title:'合成图谱 🦊', content:'first\nsecond', status:1,
  summary:null, categoryId:null, authorId:'author-A', teamId:'team-A', publishTime:null};
const entity = {name:'shared',type:'CONCEPT',description:'description',aliases:['alias']};
const extracted = {entities:[entity,{name:'target',type:'PRODUCT'}],
  relations:[{source:'shared',target:'target',relation:'USES',weight:0}]};
function recipe(name, options={}) { return {name,operation:'build',doc:{...doc},...options}; }
const recipes = [
  recipe('normal'), recipe('two_chunks',{chunkCount:2}), recipe('no_chunks',{chunkCount:0}),
  recipe('disabled',{config:{NEO4J_ENABLED:'false'}}), recipe('disabled_bad_uri',{config:{NEO4J_ENABLED:'false',NEO4J_URI:''}}),
  recipe('enabled_empty',{config:{NEO4J_ENABLED:''}}), recipe('enabled_upper',{config:{NEO4J_ENABLED:'FALSE'}}),
  recipe('driver_construct_fails',{failures:['driver']}), recipe('verify_fails',{failures:['verify']}),
  recipe('verify_and_close_fail',{failures:['verify','driver.close']}),
  recipe('destroy_fails',{failures:['driver.close']}), recipe('delete_session_fails',{failures:['session:1']}),
  recipe('build_session_fails',{failures:['session:2']}), recipe('delete_close_fails',{failures:['close:1']}),
  recipe('build_close_fails',{failures:['close:2']}), recipe('query_and_close_fail',{failures:['Q3','close:2']}),
  recipe('chunk_fails',{failures:['chunk']}), recipe('extract_first_fails',{chunkCount:2,failures:['extract:1']}),
  recipe('empty_extraction',{extraction:{entities:[],relations:[]}}),
  recipe('duplicates',{extraction:{entities:[entity,entity],relations:[]}}),
  recipe('empty_chunk_id',{chunkId:''}), recipe('batch_continues',{operation:'batch',failures:['Q3:1']}),
  recipe('delete',{operation:'delete'}), recipe('delete_disabled',{operation:'delete',config:{NEO4J_ENABLED:'false'}}),
];
for (const stage of ['Q1','Q2','Q3','Q4','Q5','Q6','Q7']) recipes.push(recipe('fail_'+stage,{failures:[stage],chunkCount:2}));
for (const [name,value] of [['null',null],['empty',''],['whitespace',' \t\n\ufeff'],['false',false],['zero',0],['array',[]],['object',{}]])
  recipes.push(recipe('content_'+name,{doc:{...doc,content:value}}));
for (const [name,value] of [['null',null],['empty',''],['date',new RealDate('2024-03-04T05:06:07.890Z')],
  ['iso','2024-03-04T05:06:07+08:00'],['bad','not-a-date'],['invalid_date',new RealDate(NaN)],['zero',0],['false',false]])
  recipes.push(recipe('date_'+name,{doc:{...doc,publishTime:value}}));
for (const [name,value] of [['null',null],['zero',0],['false',false],['array',[]],['object',{}]])
  recipes.push(recipe('delete_'+name,{operation:'delete',deleteId:value}));

function queryLabel(query) {
  if(query.includes('DETACH DELETE c, d')) return 'Q1';
  if(query.includes('DETACH DELETE e')) return 'Q2';
  if(query.includes('MERGE (d:KnowledgeDocument')) return 'Q3';
  if(query.includes('MERGE (c:DocumentChunk')) return 'Q4';
  if(query.includes('MERGE (e:KnowledgeEntity')) return 'Q5';
  if(query.includes('MERGE (c)-[:MENTIONS]')) return 'Q6';
  if(query.includes('MERGE (a)-[r:RELATED_TO]')) return 'Q7';
  throw new Error('Unknown query');
}
async function capture(GraphBuildService, neo4j, recipe) {
  const trace=[], counts={};
  const event=(name,fields={})=>{trace.push({name,...tagged(fields)});counts[name]=(counts[name]??0)+1;
    if((recipe.failures??[]).some(item=>item===name||item===name+':'+counts[name])) throw new Error('synthetic '+name+' failure');};
  let sessionCount=0,extractCount=0, clock=0;
  global.Date=class extends RealDate {constructor(...args){super(...(args.length?args:[RealDate.parse(NOW)+1000*clock++]));}};
  const driver={verifyConnectivity:async()=>event('verify'), close:async()=>event('driver.close'),session:()=>{
    const id=++sessionCount;event('session:'+id);
    return {run:async(query,parameters)=>{event(queryLabel(query),{session:id,query,parameters});return {};},
      close:async()=>event('close:'+id)};
  }};
  const target=neo4j.default??neo4j;
  const originalDriver=target.driver;
  target.driver=(uri,auth)=>{event('driver',{uri,auth});return driver;};
  const config={get:(key,fallback)=>{const value=Object.hasOwn(recipe.config??{},key)?recipe.config[key]:fallback;
    trace.push({name:'config',key,value:tagged(value)});return value;}};
  const chunker={chunk:async params=>{event('chunk',{params});return Array.from({length:recipe.chunkCount??1},(_,i)=>({
    chunkId:recipe.chunkId??recipe.doc.id+':'+i,documentId:recipe.doc.id,documentTitle:recipe.doc.title,
    content:'chunk '+i,heading:i?'第二节':null,chunkIndex:i,totalChunks:recipe.chunkCount??1}));}};
  const extractor={extract:async(content,heading,title)=>{event('extract:'+(++extractCount),{content,heading,title});
    return structuredClone(recipe.extraction??extracted);}};
  const service=new GraphBuildService(config,chunker,extractor);
  service.logger=Object.fromEntries(['log','warn','error'].map(level=>[level,message=>trace.push({name:'log',level,message})]));
  const outcomes=[];
  const run=async(name,fn)=>{try{const value=await fn();outcomes.push({name,value:tagged(value)});}
    catch(error){outcomes.push({name,error:{name:error.name,message:error.message}});}};
  try {
    await run('initialize',()=>service.onModuleInit());
    if(recipe.operation==='delete') await run('delete',()=>service.deleteForDocument(Object.hasOwn(recipe,'deleteId')?recipe.deleteId:recipe.doc.id));
    else if(recipe.operation==='batch') await run('batch',()=>service.buildBatch([recipe.doc,{...recipe.doc,id:'v5-graph-B'}]));
    else await run('build',()=>service.buildForDocument(recipe.doc));
    await run('close',()=>service.onModuleDestroy());
  } finally {target.driver=originalDriver;global.Date=RealDate;}
  if(recipe.name==='normal'&&!trace.some(event=>event.name==='Q7'))throw new Error('Graph driver interception failed');
  return {recipe:tagged(recipe),trace,outcomes};
}
async function main(){
  const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
  const {req,metadata}=sourceInfo(root), neo4j=req('neo4j-driver');
  const {GraphBuildService}=req('./dist/pipeline/graph-build.service.js');
  const observations=[];
  for(const item of recipes) observations.push(await capture(GraphBuildService,neo4j,item));
  writeRecord(destination,'calls',{clock:NOW,observations},metadata,__filename);
  console.log(JSON.stringify({cases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
