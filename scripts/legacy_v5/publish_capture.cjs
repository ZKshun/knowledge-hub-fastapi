'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const {sourceInfo,writeRecord}=require('./mq_source.cjs');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function main() {
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]),source=sourceInfo(root),{req}=source;
 const {DocumentPipelinePublisher}=req('./dist/mq/document-pipeline.publisher.js');
 const {RabbitMqService}=req('./dist/mq/rabbitmq.service.js');
 const b=createRequire(req.resolve('mongoose'))('bson');
 const Encoder=req(path.join(path.dirname(req.resolve('amqp-connection-manager')),'ChannelWrapper.js')).default;
 const inputs=['tests/fixtures/contracts/v4/publish/direct.json','tests/fixtures/contracts/v4/publish/length.json'];
 const old=inputs.flatMap(file=>JSON.parse(fs.readFileSync(file)).observations);
 let uuids=[];const realUuid=crypto.randomUUID;crypto.randomUUID=()=>{const id=realUuid();uuids.push(id);return id};
 function reconstruct(item) {
  const spec=item.input,document={...(spec.kind==='metadata'?spec.changes:item.document)};
  for(const key of ['publishTime','createdAt','updatedAt'])if(typeof document[key]==='string'&&document[key].endsWith('Z'))document[key]=new Date(document[key]);
  if(item.name==='invalid-date-metadata')document.publishTime=new Date(NaN);
  let content=spec.kind==='metadata'?'body':spec.kind==='undefined'?undefined:spec.kind==='invalid-date'?new Date(NaN):b.EJSON.parse(spec.value,{relaxed:false});
  // EJSON erases native-vs-BSON numeric/RegExp identity. Restore the declared
  // inputs from the immutable original capture recipes, not a production rule.
  if(['zero','negative-zero','nan','infinity','number'].includes(item.name))content=Number(content.valueOf());
  if(item.name==='bson-regex')content=new RegExp(content.pattern,content.options);
  if(item.name==='regex')content={length:new RegExp(content.length.pattern,content.length.options)};
  return {document,content};
 }
 function rabbitFor(calls,events,gate) {
  const rabbit=new RabbitMqService({get:(key,fallback)=>fallback});
  rabbit.channel={publish:async(exchange,routingKey,payload,options)=>{
   events.push('enter:'+routingKey);
   const bytes=Encoder.prototype._getEncodedMessage.call({_json:true},payload);
   calls.push({exchange,routingKey,bodyHex:bytes.toString('hex'),options});events.push('encoded:'+routingKey);
   if(gate)await gate(routingKey);
   events.push('confirmed:'+routingKey);return true;
  }};return rabbit;
 }
 const observations=[];
 for(const item of old) {
  uuids=[];const {document,content}=reconstruct(item),calls=[],events=[];let result;
  try{await new DocumentPipelinePublisher(rabbitFor(calls,events)).afterPublish(document,content);result={kind:'success'}}
  catch(error){result={kind:'error',name:error.name,message:error.message}}
  await tick();observations.push({inputCase:item,uuids:[...uuids],calls,events,result});
 }
 const concurrency=[];
 for(const mode of ['all-held','search-build-error','kg-reject-others-held','delete-held']) {
  uuids=[];const calls=[],events=[];let release,outcome=null;const gate=new Promise(resolve=>{release=resolve});
  const rabbit=rabbitFor(calls,events,async route=>{if(mode==='kg-reject-others-held'&&route.startsWith('kg.'))throw new Error('synthetic confirm rejection');await gate});
  const publisher=new DocumentPipelinePublisher(rabbit),{document}=reconstruct(old[0]);
  const operation=mode==='delete-held'?publisher.afterUnpublish('000101'):publisher.afterPublish(document,mode==='search-build-error'?Array(1001).fill(1):'body');
  const pending=operation.then(()=>{outcome={kind:'success'};events.push('resolved')},error=>{outcome={kind:'error',name:error.name,message:error.message};events.push('rejected')});
  await tick();const beforeRelease={outcome,events:[...events],callCount:calls.length};release();events.push('release');await pending;await tick();
  concurrency.push({mode,uuids:[...uuids],beforeRelease,outcome,calls,events});
 }
 writeRecord(destination,'direct',{observations,concurrency},source,__filename,inputs);
 console.log(JSON.stringify({cases:observations.length,concurrency:concurrency.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
