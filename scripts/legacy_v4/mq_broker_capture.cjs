'use strict';
const fs=require('node:fs'), path=require('node:path'), http=require('node:http');
const {sourceInfo,hash,writeRecord}=require('./mq_source.cjs');
const {AmqpProbeProxy}=require('../legacy_v3/mq_proxy.cjs');
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(predicate) {const end=performance.now()+15000;while(!predicate()){if(performance.now()>end)throw new Error('Event deadline');await sleep(10)}}
async function main() {
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root);
 const management='http://127.0.0.1:55673', user=process.env.KH_MQ_MANAGEMENT_USER, password=process.env.KH_MQ_MANAGEMENT_PASSWORD;
 if(!user||!password)throw new Error('Synthetic management credentials required');
 const vhost='mq-probe-v4-original-'+Date.now();
 const auth='Basic '+Buffer.from(user+':'+password).toString('base64');
 async function api(endpoint,method='GET',body) {
  const response=await fetch(management+endpoint,{method,headers:{authorization:auth,'content-type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
  if(!response.ok)throw new Error('Management status '+response.status);
  return response.status===204||method==='PUT'?null:response.json();
 }
 await api('/api/vhosts/'+vhost,'PUT',{});
 await api('/api/permissions/'+vhost+'/'+encodeURIComponent(user),'PUT',{configure:'.*',write:'.*',read:'.*'});
 const {RabbitMqService}=req('./dist/mq/rabbitmq.service.js');
 const {DocumentPipelineConsumer}=req('./dist/mq/document-pipeline.consumer.js');
 const {PipelineOrchestrator}=req('./dist/pipeline/pipeline.orchestrator.js');
 const {SearchIndexService}=req('./dist/pipeline/search-index.service.js');
 const {VectorIndexService}=req('./dist/pipeline/vector-index.service.js');
 const {ConfigService}=req('@nestjs/config');
 const amqp=req('amqplib'),proxy=new AmqpProbeProxy(55672),proxyPort=await proxy.start();
 const trace=[],requests=[];
 const server=http.createServer(async(request,response)=>{
  const buffers=[];for await(const chunk of request)buffers.push(chunk);
  const body=Buffer.concat(buffers).toString('utf8');requests.push({method:request.method,url:request.url,body});
  let status=200,result={result:'deleted'};
  if(request.url==='/_cluster/health')result={status:'green'};
  else if(request.method==='HEAD')result={};
  else if(request.url.startsWith('/kh_chunk/')){status=500;result={error:{type:'synthetic',reason:'vector delete failed'}}}
  else if(request.url.includes('index-fail')){status=400;result={error:{type:'synthetic',reason:'index failed'}}}
  else if(request.method==='PUT'){status=201;result={result:'created'}}
  else if(request.url.includes('delete-false')){status=500;result=false}
  else if(request.url.includes('delete-zero')){status=500;result=0}
  else if(request.url.includes('delete-number')){status=500;result=42}
  else if(request.url.includes('delete-ordinary')){status=500;result={error:{type:'synthetic',reason:'delete failed'}}}
  response.writeHead(status,{'content-type':'application/json','x-elastic-product':'Elasticsearch'});
  response.end(JSON.stringify(result));
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const config=new ConfigService({RABBITMQ_URL:`amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@127.0.0.1:${proxyPort}/${vhost}`,
  RABBITMQ_CONNECT_TIMEOUT_MS:'5000',ELASTICSEARCH_NODE:`http://127.0.0.1:${server.address().port}`,EMBEDDING_DIMENSION:'4'});
 const rabbit=new RabbitMqService(config),search=new SearchIndexService(config),vector=new VectorIndexService(config);
 const poison={findOne:async()=>{trace.push(['unexpected-load']);throw new Error('Unexpected load')}};
 const orchestrator=new PipelineOrchestrator(poison,poison,{}, {},vector,search);
 const consumer=new DocumentPipelineConsumer(rabbit,orchestrator);
 const control=await amqp.connect(`amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@127.0.0.1:55672/${vhost}`);
 const channel=await control.createConfirmChannel();
 const recipes=[
  {id:'rag-delete-swallow',route:'rag',value:{type:'DELETE_BY_DOC_IDS',documentIds:['1','2']}},
  {id:'rag-unknown',route:'rag',value:{type:'OTHER'}},
  {id:'search-index',route:'search',value:{type:'INDEX',documentId:'outer',document:{id:'inner',content:'synthetic'}}},
  {id:'search-missing',route:'search',value:{type:'INDEX',documentId:'outer'}},
  ...['index-fail','delete-ordinary','delete-false','delete-zero','delete-number'].map(id=>({id,route:'search',value:{type:id==='index-fail'?'INDEX':'DELETE',documentId:id,document:{id}}})),
  {id:'search-bad-log',route:'search',value:{type:'DELETE',documentId:{toString:1}}},
  {id:'rag-bad-log',route:'rag',value:{type:{toString:1}}},
  {id:'search-null',route:'search',body:'null'},
  {id:'rag-bad-json',route:'rag',body:'{'},
 ];
 try {
  await Promise.all([search.onModuleInit(),vector.onModuleInit()]);
  await rabbit.onModuleInit();
  const topology=(await api('/api/bindings/'+vhost)).filter(x=>['rag.reindex.exchange','search.index.exchange'].includes(x.source)).map(x=>({source:x.source,destination:x.destination,routing_key:x.routing_key}));
  const observations=[];
  for(const recipe of recipes) {
   const body=recipe.body??JSON.stringify(recipe.value),before=proxy.methods.length,start=requests.length;
   channel.publish(recipe.route==='rag'?'rag.reindex.exchange':'search.index.exchange',recipe.route==='rag'?'rag.reindex.delete':recipe.value?.type==='DELETE'?'search.index.delete':'search.index.document',Buffer.from(body),{contentType:'application/json',persistent:true});
   await channel.waitForConfirms();
   await until(()=>proxy.methods.slice(before).some(x=>x.direction==='client'&&x.classId===60&&[80,120].includes(x.methodId)));
   const terminal=proxy.methods.slice(before).find(x=>x.direction==='client'&&x.classId===60&&[80,120].includes(x.methodId));
   observations.push({id:recipe.id,route:recipe.route,bodyHex:Buffer.from(body).toString('hex'),terminal:{methodId:terminal.methodId,flags:terminal.flags},requests:requests.slice(start)});
  }
  // Different queues and deliveries begin concurrently before any handler is released.
  await rabbit.onModuleDestroy();
  const concurrent=new RabbitMqService(config),starts=[],finishes=[];let release;
  const gate=new Promise(resolve=>{release=resolve});
  for(const queue of ['kh.rag.reindex.queue','kh.search.index.queue']) concurrent.registerHandler(queue,async message=>{starts.push(message.content.toString());await gate;finishes.push(message.content.toString())});
  await concurrent.onModuleInit();
  for(const [exchange,route,value] of [['rag.reindex.exchange','rag.reindex.by_ids','rag-1'],['rag.reindex.exchange','rag.reindex.delete','rag-2'],['search.index.exchange','search.index.document','search-1']])channel.publish(exchange,route,Buffer.from(value));
  await channel.waitForConfirms();await until(()=>starts.length===3);
  const concurrency={startsBeforeRelease:[...starts],finishesBeforeRelease:[...finishes]};
  release();await until(()=>finishes.length===3);await concurrent.onModuleDestroy();
  const extraFiles=['src/pipeline/search-index.service.ts','dist/pipeline/search-index.service.js','src/pipeline/vector-index.service.ts','dist/pipeline/vector-index.service.js'].map(file=>({file,sha256:hash(fs.readFileSync(path.join(root,file)))}));
  writeRecord(destination,'broker',{vhost,topology,observations,concurrency,trace,methods:proxy.methods},
   {...metadata,extraFiles,proxy:{file:'scripts/legacy_v3/mq_proxy.cjs',sha256:hash(fs.readFileSync(path.join(__dirname,'../legacy_v3/mq_proxy.cjs')))},boundary:'Real RabbitMQ plus unmodified original consumer/orchestrator/Search/Vector; ES SDK connects only to local synthetic HTTP errors. No external ES data touched.'},__filename);
  console.log(JSON.stringify({cases:observations.length,vhost,topologyBindings:topology.length,terminal:observations.map(x=>[x.id,x.terminal.methodId])}));
 }finally {
  await rabbit.onModuleDestroy().catch(()=>{});await Promise.all([search.onModuleDestroy(),vector.onModuleDestroy()]);
  await channel.close();await control.close();await proxy.close();await new Promise(resolve=>server.close(resolve));
 }
}
main().then(()=>process.exit(0),error=>{console.error(error);process.exit(1)});
