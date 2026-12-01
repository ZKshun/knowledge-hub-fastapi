'use strict';
const path=require('node:path');
const {sourceInfo,tagged,writeRecord}=require('./mq_source.cjs');
async function main() {
 const root=path.resolve(process.argv[2]), destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root);
 const {PipelineOrchestrator}=req('./dist/pipeline/pipeline.orchestrator.js');
 const values=[undefined,null,false,0,'',[],{},['1','2','1'],[0,false,null,{},[]],'1😀',
  {length:1},{length:0},{length:[]},{length:{}},{length:''},42,true];
 const recipes=values.map((ids,index)=>({id:'rag-delete-'+index,route:'rag',type:'DELETE_BY_DOC_IDS',ids}));
 recipes.push({id:'rag-delete-failure',route:'rag',type:'DELETE_BY_DOC_IDS',ids:['1','2','3'],failure:'2'});
 for(const type of ['INDEX','DELETE','OTHER',null,{},['INDEX']]) for(const document of [undefined,null,false,0,'',[],{},['snapshot'],'body',true,42,{id:'inner',title:'Synthetic'}]) {
  recipes.push({id:'search-'+recipes.length,route:'search',type,documentId:'outer',document});
 }
 for(const documentId of [undefined,null,0,false,[],{},'00101']) recipes.push({id:'search-id-'+recipes.length,route:'search',type:'DELETE',documentId});
 recipes.push({id:'search-index-failure',route:'search',type:'INDEX',documentId:'outer',document:{id:'inner'},failure:'index'});
 recipes.push({id:'search-delete-failure',route:'search',type:'DELETE',documentId:'outer',failure:'delete'});
 const observations=[];
 for(const recipe of recipes) {
  const trace=[],logs=[];
  const poison={findOne:async()=>{trace.push(['unexpected-read']);throw new Error('Unexpected load')}};
  const vector={deleteByDocId:async id=>{trace.push(['vector-delete',tagged(id)]);if(id===recipe.failure)throw new Error('synthetic vector failure')}};
  const search={indexDocument:async doc=>{trace.push(['search-index',tagged(doc)]);if(recipe.failure==='index')throw new Error('synthetic search index failure')},
   deleteDocument:async id=>{trace.push(['search-delete',tagged(id)]);if(recipe.failure==='delete')throw new Error('synthetic search delete failure')}};
  const orchestrator=new PipelineOrchestrator(poison,poison,{}, {},vector,search);
  orchestrator.logger={log:message=>logs.push(['log',message]),warn:message=>logs.push(['warn',message]),error:message=>logs.push(['error',message])};
  let result;
  try {
   if(recipe.route==='rag') await orchestrator.handleRagReindex(recipe.type,recipe.ids);
   else await orchestrator.handleSearchIndex(recipe.type,recipe.documentId,recipe.document);
   result={kind:'success'};
  }catch(error){result={kind:'error',name:error.name,message:error.message}}
  observations.push({recipe:tagged(recipe),trace,logs,result});
 }
 writeRecord(destination,'original',{observations},metadata,__filename);
 console.log(JSON.stringify({cases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
