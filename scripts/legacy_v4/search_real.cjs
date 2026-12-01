/* Real ES probe: only owns IDs prefixed v4-search-contract-, never deletes an index. */
'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'../..');
const legacy=path.resolve(process.argv[2]||path.join(root,'.local/legacy-v4'));
const destination=path.resolve(process.argv[3]||path.join(root,'tests/fixtures/contracts/v4/search'));
const req=createRequire(path.join(legacy,'package.json'));
req('reflect-metadata');req('@nestjs/common').Logger.overrideLogger(false);
const compiledPath=['dist/src/pipeline/search-index.service.js','dist/pipeline/search-index.service.js']
  .map(name=>path.join(legacy,name)).find(file=>fs.existsSync(file));
if(!compiledPath)throw new Error('Build fixed v4 first');
const {SearchIndexService}=req(compiledPath),{Client}=req('@elastic/elasticsearch');
const clock='2026-12-01T00:00:00.123Z',RealDate=Date;
global.Date=class extends RealDate{constructor(...args){super(...(args.length?args:[clock]));}static now(){return RealDate.now();}};
const sha=value=>crypto.createHash('sha256').update(value).digest('hex');
const node='http://127.0.0.1:59200',id='v4-search-contract-replace';
const first={id,title:'first 标题',summary:'summary',content:'full first body',tags:['alpha'],status:1,
  categoryId:null,authorId:'42',publishTime:'2026-11-30T00:00:00.000Z',isPublic:true,viewCount:0,
  customCamel:'retained',indexedAt:'2000-01-01T00:00:00.000Z'};
const second={id,title:'second',content:'replacement'};
const service=new SearchIndexService({get:(key,fallback)=>key==='ELASTICSEARCH_NODE'?node:fallback});
const admin=new Client({node});
(async()=>{
  fs.mkdirSync(destination,{recursive:true});
  const existed=await admin.indices.exists({index:'kh_document'});
  // An existing unrelated document under our unique test ID is an error, never overwritten.
  if(existed&&await admin.exists({index:'kh_document',id}))throw new Error('Owned probe ID is not empty');
  const snapshots=[];
  const snapshot=async label=>{
    try{const result=await admin.get({index:'kh_document',id});snapshots.push({label,found:result.found,source:result._source});}
    catch(error){if(error.statusCode!==404)throw error;snapshots.push({label,found:false});}
  };
  let mapping;
  try{
    await service.onModuleInit();
    mapping=await admin.indices.getMapping({index:'kh_document'});
    await snapshot('initial');
    await service.indexDocument(first);await snapshot('first');
    await service.indexDocument(second);await snapshot('replaced');
    await service.indexDocument(second);await snapshot('repeat');
    await service.deleteDocument(id);await snapshot('deleted');
    await service.deleteDocument(id);await snapshot('repeat_delete');
    await service.indexDocument(first);await snapshot('late_index');
    await service.deleteDocument(id);await snapshot('cleanup');
  }finally{await service.deleteDocument(id);await service.onModuleDestroy();await admin.close();}
  const result={sourceCommit:'3199525bd11e7ea78de1c20217bb0b2ebab44420',node:process.version,clock,id,
    existed,mapping,first,second,snapshots};
  const file=path.join(destination,'real-es.json');fs.writeFileSync(file,JSON.stringify(result,null,2)+'\n');
  fs.writeFileSync(path.join(destination,'real-manifest.json'),JSON.stringify({
    sourceCommit:result.sourceCommit,recipeSha256:sha(fs.readFileSync(__filename)),
    compiledSha256:sha(fs.readFileSync(compiledPath)),file:'real-es.json',sha256:sha(fs.readFileSync(file))},null,2)+'\n');
  console.log(snapshots.map(item=>[item.label,item.found]));
})().catch(error=>{console.error(error);process.exitCode=1;});
