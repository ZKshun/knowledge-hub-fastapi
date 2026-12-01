// Call the unmodified compiled original orchestrator with traceable local ports.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=path.resolve(process.argv[2]),output=path.resolve(process.argv[3]);
const req=createRequire(path.join(root,'package.json'));
const {PipelineOrchestrator}=req('./dist/pipeline/pipeline.orchestrator.js');
const doc=(id,content='# title\n\nbody',extra={})=>({id,title:'Synthetic '+id,content,status:0,categoryId:null,authorId:'4',teamId:null,publishTime:null,...extra});
const cases=[
 {name:'normal',ids:['1','2'],docs:[doc('1'),doc('2','second',{status:2,publishTime:'2024-01-02T03:04:05.678Z'})]},
 {name:'duplicates',ids:['1','1'],docs:[doc('1')]},
 {name:'missing-document',ids:['missing','1'],docs:[doc('1')]},
 {name:'missing-content',ids:['1'],docs:[doc('1',null)]},
 ...['',' \t\n\ufeff','\u0085',0,false,42,{},[]].map((content,i)=>({name:`content-${i}`,ids:['1'],docs:[doc('1',content)]})),
 ...['load','mongo','delete','chunk','embed','index'].map(stage=>({name:`failure-${stage}`,ids:['1','2'],docs:[doc('1'),doc('2')],failure:stage})),
 {name:'empty-chunks',ids:['1'],docs:[doc('1')],emptyChunks:true},
 {name:'short-embeddings',ids:['1'],docs:[doc('1')],shortEmbeddings:true},
 {name:'unsupported',type:'OTHER',ids:['1'],docs:[doc('1')]},
 {name:'empty-ids',ids:[],docs:[]},
 {name:'null-ids',ids:null,docs:[]},
 {name:'string-ids',ids:'12',docs:[doc('1'),doc('2')]},
 {name:'number-ids',ids:42,docs:[]},
 {name:'object-length',ids:{length:1},docs:[]},
 {name:'object-no-length',ids:{},docs:[]},
];
async function capture(recipe){
 const trace=[],logs=[];
 const fail=(stage,id)=>{if(recipe.failure===stage&&id==='1')throw new Error('synthetic '+stage+' failure')};
 const em={findOne:async(_,query)=>{const id=query.where.id;trace.push(['pg',id]);fail('load',id);const found=recipe.docs.find(d=>d.id===id);return found?{...found,contentId:id}:null;}};
 const content={findOne:query=>({lean:async()=>{trace.push(['mongo',query._id]);fail('mongo',query._id);const found=recipe.docs.find(d=>d.id===query._id);return found?.content==null?null:{content:found.content};}})};
 const chunker={chunk:async params=>{trace.push(['chunk',params]);fail('chunk',params.documentId);if(recipe.emptyChunks)return[];return [0,1].map(index=>({chunkId:`${params.documentId}:${index}`,documentId:params.documentId,documentTitle:params.documentTitle,content:`${params.content}-${index}`,chunkIndex:index,totalChunks:2,heading:null,...{categoryId:params.categoryId,authorId:params.authorId,teamId:params.teamId,docStatus:params.docStatus,publishTime:params.publishTime}}));}};
 let currentId;
 const vector={deleteByDocId:async id=>{currentId=id;trace.push(['delete',id]);fail('delete',id)},indexChunks:async chunks=>{trace.push(['index',chunks]);fail('index',currentId)}};
 const embedder={embedBatch:async texts=>{trace.push(['embed',texts]);fail('embed',currentId);return recipe.shortEmbeddings?[[1,2]]:[[1,2],[3,4]]}};
 const orchestrator=new PipelineOrchestrator(em,content,chunker,embedder,vector);
 orchestrator.logger={log:x=>logs.push(['log',x]),warn:x=>logs.push(['warn',x]),error:x=>logs.push(['error',x])};
 let result;
 try{await orchestrator.handleRagReindex(recipe.type??'BY_DOC_IDS',recipe.ids);result={kind:'success'}}catch(error){result={kind:'error',name:error.name,message:error.message}}
 return {recipe,trace,logs,result};
}
(async()=>{const observations=[];for(const recipe of cases)observations.push(await capture(recipe));
 const record={sourceCommit:'96707be645ed649dbf306b2c8585016dbb4f7ebc',compiledSha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(root,'dist/pipeline/pipeline.orchestrator.js'))).digest('hex'),kind:'original-orchestrator-local-port-traces',observations};
 fs.mkdirSync(path.dirname(output),{recursive:true});fs.writeFileSync(output,JSON.stringify(record,null,2)+'\n',{flag:'wx'});console.log(JSON.stringify({cases:observations.length}));
})().catch(error=>{console.error(error);process.exitCode=1});
