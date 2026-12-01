'use strict';
// Dedicated original ES instance only; never deletes an index or another document.
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const Module=require('node:module');
const {createRequire}=Module;
const root=path.resolve(__dirname,'../..');
const legacy=path.join(root,'.local/legacy-v3');
const req=createRequire(path.join(legacy,'package.json'));
req('reflect-metadata');req('@nestjs/common').Logger.overrideLogger(false);
const sourcePath=path.join(legacy,'src/pipeline/vector-index.service.ts');
const ts=req('typescript');
const compiled=new Module(sourcePath,module);
compiled.filename=sourcePath;compiled.paths=Module._nodeModulePaths(path.dirname(sourcePath));
compiled._compile(ts.transpileModule(fs.readFileSync(sourcePath,'utf8'),{compilerOptions:{
  module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,
  experimentalDecorators:true,emitDecoratorMetadata:true}}).outputText,sourcePath);
const {VectorIndexService}=compiled.exports;
const {Client}=req('@elastic/elasticsearch');
const RealDate=Date;
global.Date=class extends RealDate{constructor(...a){super(...(a.length?a:['2026-12-01T00:00:00.123Z']));}static now(){return RealDate.now();}};
const node='http://127.0.0.1:59200';
const id=`v3-vector-probe-${crypto.randomUUID()}`;
const chunkId=i=>crypto.createHash('sha256').update(`${id}:${i}`).digest('hex');
const chunks=[0,1].map(i=>({chunkId:chunkId(i),documentId:id,documentTitle:'向量原版合成',
  content:`原文 ${i}`,chunkIndex:i,totalChunks:2,heading:i?'标题':null,docStatus:1,
  embedding:i?[0,1,0,0]:[1,0,0,0]}));
const admin=new Client({node});
const service=new VectorIndexService({get:(key,fallback)=>({ELASTICSEARCH_NODE:node,
  ELASTICSEARCH_ENABLED:'true',EMBEDDING_DIMENSION:4}[key]??fallback)});
const snapshots=[];
async function snapshot(label,error=null){
  const result=await admin.search({index:'kh_chunk',query:{term:{document_id:id}},size:100});
  snapshots.push({label,error,hits:result.hits.hits.map(hit=>({_id:hit._id,_source:hit._source})).sort((a,b)=>a._id.localeCompare(b._id))});
}
(async()=>{
  try{
    await service.onModuleInit();
    const mapping=await admin.indices.getMapping({index:'kh_chunk'});
    if(mapping.kh_chunk.mappings.properties.embedding.dims!==4)throw new Error('Refuse non-4-dimensional existing index');
    await snapshot('before');
    if(snapshots[0].hits.length)throw new Error('Refuse overwriting existing synthetic id');
    await service.indexChunks(chunks);await snapshot('indexed');
    const changed=chunks.map(c=>({...c,content:c.content+' changed'}));
    changed[1].embedding=[1,2];
    let error=null;
    try{await service.indexChunks(changed);}catch(e){error={name:e.name,message:e.message};}
    await snapshot('partial',error);
    await service.deleteByDocId(id);await snapshot('deleted');
    await service.indexChunks([]);await snapshot('empty');
    const settings=await admin.indices.getSettings({index:'kh_chunk'});
    const out={sourceCommit:'96707be645ed649dbf306b2c8585016dbb4f7ebc',node,documentId:id,
      sourceSha256:crypto.createHash('sha256').update(fs.readFileSync(sourcePath)).digest('hex'),
      inputChunks:chunks,mapping,settings,snapshots};
    fs.writeFileSync(path.join(root,'tests/fixtures/contracts/v3/vector/real-es.json'),JSON.stringify(out,null,2)+'\n');
    console.log('original real ES:',snapshots.map(s=>[s.label,s.hits.length,s.error]));
  }finally{
    await service.deleteByDocId(id);await service.onModuleDestroy();await admin.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
