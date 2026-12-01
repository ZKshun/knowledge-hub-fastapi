'use strict';
const path=require('node:path');
const {sourceInfo,tagged,writeRecord}=require('./mq_source.cjs');
async function main() {
 const root=path.resolve(process.argv[2]), destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root);
 const {RabbitMqService}=req('./dist/mq/rabbitmq.service.js');
 const {ConfigService}=req('@nestjs/config');
 const {DocumentPipelineConsumer}=req('./dist/mq/document-pipeline.consumer.js');
 const topology=[];
 const rabbit=new RabbitMqService(new ConfigService({RABBITMQ_ENABLED:'false'}));
 await rabbit.assertTopology(Object.fromEntries(['assertExchange','assertQueue','bindQueue'].map(method=>[method,async(...args)=>topology.push([method,...args])])));
 const inputs=[
  ['rag','{"type":"DELETE_BY_DOC_IDS","taskId":"synthetic","documentIds":["1","2"]}'],
  ['search','{"type":"INDEX","taskId":"synthetic","documentId":"1","document":{"id":"2"}}'],
  ...['null','false','true','0','42','"text"','[]','{}','{"type":null}','{"documentId":null}','{"document":false}',
   '{"type":{},"taskId":[],"documentId":0}', '{"type":{"toString":1}}','{"taskId":{"toString":null}}',
   '{"documentId":{"toString":false}}','{"documentIds":{"toString":1}}',
   '{"type":[null,[1,2],{}]}','{"type":{"toString":1,"valueOf":2}}',
   '{"type":"INDEX","document":[]}','{"type":"DELETE","documentId":null}',
   '{"type":"BY_DOC_IDS","documentIds":"😀"}','NaN','{','', '\ufeff{}'].map((body,index)=>['shape-'+index,body]),
  ['bad-utf8',Buffer.from([0xff])],['replacement-string',Buffer.concat([Buffer.from('{"type":"'),Buffer.from([0xff]),Buffer.from('"}')])],
 ];
 const observations=[];
 for(const [id,body] of inputs) for(const route of ['rag','search']) {
  const registrations=[], callbacks={}, calls=[], logs=[];
  const handler={async handleRagReindex(...args){calls.push(['rag',...tagged(args)])},async handleSearchIndex(...args){calls.push(['search',...tagged(args)])}};
  const consumer=new DocumentPipelineConsumer({registerHandler(queue,callback){registrations.push(queue);callbacks[queue]=callback}},handler);
  consumer.logger={log:message=>logs.push(message)};
  const content=Buffer.from(body), queue=registrations[route==='rag'?0:1];
  let result;
  try {await callbacks[queue]({content});result={kind:'success'}} catch(error){result={kind:'error',name:error.name,message:error.message}}
  observations.push({id:id+'-'+route,route,bodyHex:content.toString('hex'),registrations,calls,logs,result});
 }
 writeRecord(destination,'consumer',{topology,observations},metadata,__filename);
 console.log(JSON.stringify({topologyCalls:topology.length,consumerCases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
