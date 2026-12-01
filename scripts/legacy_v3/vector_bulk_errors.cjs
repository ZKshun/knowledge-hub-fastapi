'use strict';
// Execute the fixed service's response handling, not a Python-generated golden.
const fs=require('node:fs');const path=require('node:path');const Module=require('node:module');
const root=path.resolve(__dirname,'../..');const legacy=path.join(root,'.local/legacy-v3');
const req=Module.createRequire(path.join(legacy,'package.json'));req('reflect-metadata');
req('@nestjs/common').Logger.overrideLogger(false);
const p=path.join(legacy,'src/pipeline/vector-index.service.ts');const ts=req('typescript');
const compiled=new Module(p,module);compiled.filename=p;compiled.paths=Module._nodeModulePaths(path.dirname(p));
compiled._compile(ts.transpileModule(fs.readFileSync(p,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,
 target:ts.ScriptTarget.ES2022,experimentalDecorators:true,emitDecoratorMetadata:true}}).outputText,p);
const responses=[
 {errors:true,items:[{index:{error:{}}}]},
 {errors:true,items:[{index:null},{create:{error:{reason:'wrong action'}}}]},
 {errors:true,items:[{index:{error:false}},{index:{error:0}},{index:{error:''}},{index:{error:null}}]},
 {errors:[],items:[]}, {errors:false,items:[{index:{error:{reason:'ignored'}}}]},
];
(async()=>{
 const observations=[];
 for(const response of responses){
  const service=new compiled.exports.VectorIndexService({get:(_key,fallback)=>fallback});
  service.es={indices:{exists:async()=>true},bulk:async()=>response};
  let error=null;
  try{await service.indexChunks([{chunkId:'A',documentId:'test',documentTitle:'t',content:'c',chunkIndex:0,totalChunks:1}]);}
  catch(e){error={name:e.name,message:e.message};}
  observations.push({response,error});
 }
 fs.writeFileSync(path.join(root,'tests/fixtures/contracts/v3/vector/bulk-errors.json'),JSON.stringify({
  sourceCommit:'96707be645ed649dbf306b2c8585016dbb4f7ebc',kind:'original service with controlled client responses',observations},null,2)+'\n');
})().catch(error=>{console.error(error);process.exitCode=1;});
