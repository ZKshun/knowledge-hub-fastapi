'use strict';
const fs=require('node:fs'),path=require('node:path');
const {sourceInfo,tagged,writeRecord}=require('./mq_source.cjs');
async function main() {
 const source=sourceInfo(path.resolve(process.argv[2])),{req}=source,destination=path.resolve(process.argv[3]);
 const {RabbitMqService}=req('./dist/mq/rabbitmq.service.js'),{ConfigService}=req('@nestjs/config');
 const {DocumentPipelineConsumer}=req('./dist/mq/document-pipeline.consumer.js');
 const topology=[],rabbit=new RabbitMqService(new ConfigService({RABBITMQ_ENABLED:'false'}));
 await rabbit.assertTopology(Object.fromEntries(['assertExchange','assertQueue','bindQueue'].map(method=>[method,async(...args)=>topology.push([method,...args])])));
 const inputFile='tests/fixtures/contracts/v4/mq/consumer.json';
 const inputs=JSON.parse(fs.readFileSync(inputFile)).observations.filter(item=>item.route==='rag').map(item=>({id:item.id,bodyHex:item.bodyHex}));
 for(const [id,value] of [['kg-build',{taskId:'synthetic',type:'BUILD_BY_DOC_IDS',documentIds:['1','1']}],['kg-all',{type:'BUILD_ALL',documentIds:{length:{toString:1}}}],['kg-delete',{type:'DELETE_BY_DOC_IDS',documentIds:[0,false,null,{},[]]}]])inputs.push({id,bodyHex:Buffer.from(JSON.stringify(value)).toString('hex')});
 const observations=[];
 for(const input of inputs)for(const route of ['rag','search','kg']) {
  const callbacks={},registrations=[],calls=[],logs=[];
  const recorder={async handleRagReindex(...args){calls.push(['rag',...tagged(args)])},async handleSearchIndex(...args){calls.push(['search',...tagged(args)])},async handleKgBuild(...args){calls.push(['kg',...tagged(args)])}};
  const consumer=new DocumentPipelineConsumer({registerHandler(queue,callback){callbacks[queue]=callback;registrations.push(queue)}},recorder);
  consumer.logger={log:message=>logs.push(message)};let result;
  try{await callbacks[registrations[['rag','search','kg'].indexOf(route)]]({content:Buffer.from(input.bodyHex,'hex')});result={kind:'success'}}
  catch(error){result={kind:'error',name:error.name,message:error.message}}
  observations.push({...input,id:input.id+'-'+route,route,registrations,calls,logs,result});
 }
 writeRecord(destination,'consumer',{topology,observations},source,__filename,[inputFile]);
 console.log(JSON.stringify({topologyCalls:topology.length,cases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
