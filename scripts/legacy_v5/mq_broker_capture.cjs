'use strict';
const fs=require('node:fs'),path=require('node:path');
const {sourceInfo,writeRecord,hash}=require('./mq_source.cjs');
const {AmqpProbeProxy}=require('../legacy_v3/mq_proxy.cjs');
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(predicate){const end=performance.now()+10000;while(!predicate()){if(performance.now()>end)throw new Error('Broker event deadline');await sleep(10)}}
async function main(){
 const source=sourceInfo(path.resolve(process.argv[2])),{req}=source,destination=path.resolve(process.argv[3]);
 const user=process.env.KH_MQ_MANAGEMENT_USER,password=process.env.KH_MQ_MANAGEMENT_PASSWORD;
 if(!user||!password)throw new Error('Synthetic credentials required');
 const vhost='mq-probe-v5-original-'+Date.now(),auth='Basic '+Buffer.from(user+':'+password).toString('base64');
 async function api(endpoint,method='GET',body){const r=await fetch('http://127.0.0.1:55673'+endpoint,{method,headers:{authorization:auth,'content-type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});if(!r.ok)throw new Error('Management '+r.status);return method==='PUT'?null:r.json()}
 await api('/api/vhosts/'+vhost,'PUT',{});await api('/api/permissions/'+vhost+'/'+encodeURIComponent(user),'PUT',{configure:'.*',write:'.*',read:'.*'});
 const {RabbitMqService}=req('./dist/mq/rabbitmq.service.js'),{ConfigService}=req('@nestjs/config');
 const {PipelineOrchestrator}=req('./dist/pipeline/pipeline.orchestrator.js'),{DocumentPipelineConsumer}=req('./dist/mq/document-pipeline.consumer.js');
 const amqp=req('amqplib'),proxy=new AmqpProbeProxy(55672),port=await proxy.start();
 const config=new ConfigService({RABBITMQ_URL:`amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@127.0.0.1:${port}/${vhost}`,RABBITMQ_CONNECT_TIMEOUT_MS:'5000'});
 const control=await amqp.connect(`amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@127.0.0.1:55672/${vhost}`),channel=await control.createConfirmChannel(),services=[];
 const trace=[];let failure;
 const document=id=>({id,title:'Synthetic '+id,contentId:id,status:id==='1'?0:1});
 const em={findOne:async(_,query)=>{trace.push(['pg',query.where.id]);if(failure==='load')throw new Error('synthetic load failure');return ['1','2'].includes(query.where.id)?document(query.where.id):null},
  find:async()=>{trace.push(['all-pg']);if(failure==='load')throw new Error('synthetic load failure');return[document('2')]}};
 const mongo={findOne:query=>({lean:async()=>{trace.push(['mongo',query._id]);return{content:'Synthetic body'}}})};
 const graph={buildBatch:async docs=>{trace.push(['batch',docs.map(doc=>[doc.id,doc.status])]);if(failure==='batch')throw new Error('synthetic batch rejection')},
  deleteForDocument:async id=>{trace.push(['delete',id]);if(failure==='delete'&&id==='2')throw new Error('synthetic delete rejection')}};
 const service=new RabbitMqService(config);services.push(service);
 new DocumentPipelineConsumer(service,new PipelineOrchestrator(em,mongo,{}, {}, {}, {},graph));
 const inputs=[
  {id:'by-ids',value:{type:'BUILD_BY_DOC_IDS',documentIds:['1','2','1']}},
  {id:'all-ignores-ids',value:{type:'BUILD_ALL',documentIds:{length:{toString:1}}}},
  {id:'delete',value:{type:'DELETE_BY_DOC_IDS',documentIds:['1','2']}},
  {id:'empty',value:{type:'BUILD_BY_DOC_IDS',documentIds:[]}},
  {id:'unknown',value:{type:'UNKNOWN'}},
  {id:'load-failure',value:{type:'BUILD_BY_DOC_IDS',documentIds:['1','2']},failure:'load'},
  {id:'batch-failure',value:{type:'BUILD_ALL'},failure:'batch'},
  {id:'delete-failure',value:{type:'DELETE_BY_DOC_IDS',documentIds:['1','2','3']},failure:'delete'},
  {id:'bad-log',value:{type:{toString:1}}},
  {id:'bad-length',value:{type:'BUILD_BY_DOC_IDS',documentIds:{length:1}}},
  {id:'null-root',body:'null'},{id:'bad-json',body:'{'},
 ];
 try{
  await service.onModuleInit();
  const topology=(await api('/api/bindings/'+vhost)).filter(item=>['rag.reindex.exchange','search.index.exchange','kg.graph.exchange'].includes(item.source)).map(({source,destination,routing_key})=>({source,destination,routing_key}));
  const observations=[];
  for(const input of inputs){
   failure=input.failure;const start=proxy.methods.length,startTrace=trace.length,body=input.body??JSON.stringify(input.value);
   const route=input.value?.type==='DELETE_BY_DOC_IDS'?'kg.graph.delete':'kg.graph.build.by_ids';
   channel.publish('kg.graph.exchange',route,Buffer.from(body),{contentType:'application/json',persistent:true});await channel.waitForConfirms();
   await until(()=>proxy.methods.slice(start).some(item=>item.direction==='client'&&item.classId===60&&[80,120].includes(item.methodId)));
   const end=proxy.methods.slice(start).find(item=>item.direction==='client'&&item.classId===60&&[80,120].includes(item.methodId));
   observations.push({...input,bodyHex:Buffer.from(body).toString('hex'),routingKey:route,terminal:{methodId:end.methodId,flags:end.flags},trace:trace.slice(startTrace)});
  }
  await service.onModuleDestroy();
  const concurrent=new RabbitMqService(config);services.push(concurrent);const starts=[],finishes=[];let release;const gate=new Promise(resolve=>{release=resolve});
  for(const queue of ['kh.rag.reindex.queue','kh.search.index.queue','kh.kg.graph.queue'])concurrent.registerHandler(queue,async message=>{starts.push(message.content.toString());await gate;finishes.push(message.content.toString())});
  await concurrent.onModuleInit();
  for(const [exchange,route,value]of[['rag.reindex.exchange','rag.reindex.by_ids','rag'],['search.index.exchange','search.index.document','search'],['kg.graph.exchange','kg.graph.build.by_ids','kg1'],['kg.graph.exchange','kg.graph.delete','kg2']])channel.publish(exchange,route,Buffer.from(value));
  await channel.waitForConfirms();await until(()=>starts.length===4);const concurrency={startsBeforeRelease:[...starts],finishesBeforeRelease:[...finishes]};release();await until(()=>finishes.length===4);
  source.metadata.proxy={file:'scripts/legacy_v3/mq_proxy.cjs',sha256:hash(fs.readFileSync(path.join(__dirname,'../legacy_v3/mq_proxy.cjs')))};
  source.metadata.boundary='Real isolated RabbitMQ, original Rabbit/consumer/orchestrator; recording graph/database DI ports, no Neo4j/LLM/real database inference.';
  writeRecord(destination,'broker',{vhost,topology,observations,concurrency,methods:proxy.methods},source,__filename);
  console.log(JSON.stringify({vhost,bindings:topology.length,cases:observations.length,terminals:observations.map(item=>[item.id,item.terminal.methodId])}));
 }finally{for(const item of services)await item.onModuleDestroy().catch(()=>{});await channel.close();await control.close();await proxy.close()}
}
main().then(()=>process.exit(0),error=>{console.error(error);process.exit(1)});
