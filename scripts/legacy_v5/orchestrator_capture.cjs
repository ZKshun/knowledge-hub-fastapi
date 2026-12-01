'use strict';
const path=require('node:path');
const {sourceInfo,tagged,writeRecord}=require('./mq_source.cjs');
async function main() {
 const source=sourceInfo(path.resolve(process.argv[2])),{req}=source,destination=path.resolve(process.argv[3]);
 const {PipelineOrchestrator}=req('./dist/pipeline/pipeline.orchestrator.js');
 const values=[undefined,null,false,0,'',[],{},['1','2','1'],[0,false,null,{},[]],'1😀',{length:1},{length:0},{length:[]},{length:{}},42];
 const recipes=[];
 for(const type of ['DELETE_BY_DOC_IDS','BUILD_BY_DOC_IDS','BUILD_ALL','OTHER'])for(let i=0;i<values.length;i++)recipes.push({id:type+'-'+i,type,ids:values[i]});
 recipes.push({id:'delete-middle-failure',type:'DELETE_BY_DOC_IDS',ids:['1','2','3'],failure:'delete'});
 for(const type of ['BUILD_ALL','BUILD_BY_DOC_IDS'])for(const failure of ['pg','mongo','batch'])recipes.push({id:type+'-'+failure,type,ids:['1','2'],failure});
 recipes.push({id:'unknown-bad-type',type:{toString:1},ids:[]});
 const docs=[{id:'1',title:'Draft',status:0,content:'first',contentId:'1',deleted:false},{id:'2',title:'Published',status:1,content:'second',contentId:'2',deleted:false},
  {id:'3',title:'Archived',status:2,content:null,contentId:'3',deleted:false},{id:'4',title:'Deleted',status:1,content:'old',contentId:'4',deleted:true}].map(doc=>({summary:null,categoryId:null,authorId:null,teamId:null,tags:null,isPublic:false,viewCount:0,likeCount:0,commentCount:0,publishTime:null,createdAt:null,updatedAt:null,...doc}));
 const observations=[];
 for(const recipe of recipes) {
  const trace=[],logs=[];
  const em={findOne:async(_,query)=>{trace.push(['pg-id',tagged(query.where)]);if(recipe.failure==='pg')throw new Error('synthetic PG failure');return docs.find(doc=>doc.id===query.where.id&&!doc.deleted)??null},
   find:async(_,query)=>{trace.push(['pg-all',query]);if(recipe.failure==='pg')throw new Error('synthetic PG failure');return docs.filter(doc=>doc.status===query.where.status&&doc.deleted===query.where.deleted)}};
  const mongo={findOne:query=>({lean:async()=>{trace.push(['mongo',query]);if(recipe.failure==='mongo')throw new Error('synthetic Mongo failure');const doc=docs.find(doc=>doc.id===query._id);return doc?{content:doc.content}:null}})};
  const graph={deleteForDocument:async id=>{trace.push(['delete',tagged(id)]);if(recipe.failure==='delete'&&id==='2')throw new Error('synthetic delete failure')},
   buildBatch:async docs=>{trace.push(['batch',tagged(docs)]);if(recipe.failure==='batch')throw new Error('synthetic batch failure')}};
  const service=new PipelineOrchestrator(em,mongo,{}, {}, {}, {},graph);
  service.logger={log:value=>logs.push(['log',value]),warn:value=>logs.push(['warn',value]),error:value=>logs.push(['error',value])};
  let result;try{await service.handleKgBuild(recipe.type,recipe.ids);result={kind:'success'}}catch(error){result={kind:'error',name:error.name,message:error.message}}
  observations.push({recipe:tagged(recipe),docs,trace,logs,result});
 }
 writeRecord(destination,'original',{observations},source,__filename);console.log(JSON.stringify({cases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
