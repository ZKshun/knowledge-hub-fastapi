'use strict';
const path=require('node:path');
const {sourceInfo,writeRecord}=require('./mq_source.cjs');
async function main() {
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root),{PipelineOrchestrator}=req('./dist/pipeline/pipeline.orchestrator.js');
 const recipes=[
  {id:'rag-bad-type',route:'rag',type:{toString:1},ids:[]},
  {id:'rag-bad-array-type',route:'rag',type:[{toString:1}],ids:[]},
  {id:'search-bad-type',route:'search',type:{toString:1},documentId:'x',document:{}},
  ...[null,false,0,''].map((document,index)=>({id:'search-missing-bad-id-'+index,route:'search',type:'INDEX',documentId:{toString:1},document})),
 ];
 const observations=[];
 for(const recipe of recipes) {
  const service=new PipelineOrchestrator({}, {}, {}, {}, {}, {});let result;
  try {
   if(recipe.route==='rag')await service.handleRagReindex(recipe.type,recipe.ids);
   else await service.handleSearchIndex(recipe.type,recipe.documentId,recipe.document);
   result={kind:'success'};
  }catch(error){result={kind:'error',name:error.name,message:error.message}}
  observations.push({recipe,result,trace:[]});
 }
 writeRecord(destination,'warnings',{observations},metadata,__filename);
 console.log(JSON.stringify({cases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
