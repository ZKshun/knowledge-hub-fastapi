'use strict';
const path=require('node:path');
const {sourceInfo,tag,writeRecord}=require('./document_source.cjs');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function main(){
 const source=sourceInfo(path.resolve(process.argv[2])),{req}=source;
 const {DocumentService}=req('./dist/document/document.service.js'),{DocumentPipelinePublisher}=req('./dist/mq/document-pipeline.publisher.js'),{RabbitMqService}=req('./dist/mq/rabbitmq.service.js');
 const Encoder=req(path.join(path.dirname(req.resolve('amqp-connection-manager')),'ChannelWrapper.js')).default;
 const observations=[];
 for(const operation of ['remove','archive','publish','create']){
  let current={id:'9007199254741003',title:'Synthetic document',contentId:'6b0e8a52ae01e5cdcb0dc19d',status:1,publishTime:null,deleted:false};
  const trace=[],wire=[];let release,result=null;const gate=new Promise(resolve=>{release=resolve});
  const em={findOne:async()=>{trace.push('pg.get');return structuredClone(current)},create:(_,value)=>({...value}),save:async value=>{trace.push('pg.save');current={...current,...value};return structuredClone(current)}};
  const mongo={create:async()=>{trace.push('mongo.create');return{_id:current.contentId}},findOne:()=>({lean:async()=>{trace.push('mongo.get');return{content:'Stored body'}}}),updateOne:async()=>{trace.push('mongo.update');return{matchedCount:1}}};
  const rabbit=new RabbitMqService({get:(_,fallback)=>fallback});rabbit.channel={publish:async(exchange,routingKey,payload)=>{wire.push({exchange,routingKey,bodyHex:Encoder.prototype._getEncodedMessage.call({_json:true},payload).toString('hex')});await gate;return true}};
  const publisher=new DocumentPipelinePublisher(rabbit),service=new DocumentService(em,mongo,{}, {},publisher,{isRequireApproval:()=>false});
  const pending=(operation==='create'?service.create({title:'Synthetic created',content:'Created body',status:1}):service[operation](current.id)).then(value=>{result={kind:'success',value:tag(value)}},error=>{result={kind:'error',name:error.name,message:error.message}});
  await tick();const beforeRelease={trace:[...trace],metadata:tag(current),wireCount:wire.length,result};release();await pending;await tick();
  observations.push({operation,beforeRelease,afterRelease:{trace:[...trace],metadata:tag(current),wireCount:wire.length,result}});
 }
 source.metadata.boundary='Actual fixed DocumentService/Publisher/Rabbit/ChannelWrapper with all three confirm calls gated; controlled metadata/Mongo ports, not real broker/SQL or Node cancellation evidence.';
 writeRecord(path.resolve(process.argv[3]),'gates',{observations},source,__filename);console.log(JSON.stringify({cases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
