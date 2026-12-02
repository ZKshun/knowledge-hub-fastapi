'use strict';
// Unmodified application service; controlled persistence/review/publisher ports, not HTTP/SQL proof.
const path=require('node:path');
const {sourceInfo,tag,writeRecord}=require('./document_source.cjs');
const SQL_DATE='2025-01-02T03:04:05.678Z';
const clone=value=>value===undefined?undefined:structuredClone(value);
function document(status=0){return {id:'9007199254741003',title:'Synthetic document',contentId:'6b0e8a52ae01e5cdcb0dc19d',summary:null,categoryId:null,teamId:null,authorId:null,coverImage:null,tags:null,status,remark:null,isPublic:false,viewCount:0,likeCount:0,commentCount:0,favouriteCount:0,wordCount:2,publishTime:null,createdAt:new Date(SQL_DATE),updatedAt:new Date(SQL_DATE),createBy:null,updateBy:null,deleted:false}}
function project(doc){return tag(Object.fromEntries(['id','status','deleted','publishTime'].map(key=>[key,doc[key]])))}
function recipes(){
 const result=[];const add=(operation,status,extra={})=>result.push({id:operation+'-'+String(status)+'-'+result.length,operation,status,approval:true,...extra});
 for(const approval of [true,false]){
  for(const value of ['absent',null,0,1,2,3,'Published','PendingReview',9])add('create',0,{approval,dto:{title:'Synthetic created',content:'Created body',...(value==='absent'?{}:{status:value})}});
  for(const status of [0,1,2,3,9,'missing','deleted'])add('publish',status,{approval});
  for(const status of [0,1,2,3])for(const changes of [{},{title:'Edited title'},{summary:'Edited summary'},{content:'Changed body'},{content:''},{status:0},{status:1},{status:2},{status:3},{content:null},{title:null},{status:null}])add('update',status,{approval,dto:changes});
 }
 for(const operation of ['archive','saveAsDraft','remove'])for(const status of [0,1,2,3,9,'missing','deleted'])add(operation,status);
 add('update',9,{dto:{}});add('update',9,{dto:{content:'Changed body'}});
 for(const operation of ['create','publish','update','archive','saveAsDraft','remove']){
  const stages=operation==='create'?['mongo-create','pg-save','publisher']:operation==='update'?['mongo-update','pg-save','mongo-get','publisher']:operation==='publish'?['pg-get','pg-save','mongo-get','publisher','review']:['pg-get','pg-save','publisher',...(operation==='remove'?['mongo-update']:[])];
  for(const failure of stages)add(operation,1,{approval:false,failure,dto:operation==='create'?{title:'Synthetic created',content:'Created body',status:1}:operation==='update'?{status:0}:undefined});
 }
 for(const operation of ['publish','archive','saveAsDraft','remove'])add(operation,1,{approval:false,requestId:'0009007199254741003'});
 for(const body of ['missing',null,false,0,'code','date'])add('publish',0,{approval:false,body});
 add('publish',2,{approval:true,secondStatus:3});add('publish',0,{approval:true,failure:'review'});
 add('update',1,{approval:false,dto:{content:'Changed body'},matched:0});
 add('update',1,{approval:false,dto:{summary:'Edited summary'},matched:0});
 return result;
}
async function capture(source,recipe){
 const {req}=source,{DocumentService}=req('./dist/document/document.service.js');
 const b=require('node:module').createRequire(req.resolve('mongoose'))('bson');
 const trace=[],logs=[],clock=[],uuids=[];let current=document(typeof recipe.status==='number'?recipe.status:0),gets=0;
 const requestId=recipe.requestId??current.id;
 let body=recipe.body===undefined?'Stored body':recipe.body==='code'?new b.Code('synthetic code'):recipe.body==='date'?new Date('2024-01-01T00:00:00Z'):recipe.body;
 const fail=stage=>{if(recipe.failure===stage)throw new Error('synthetic '+stage+' failure')};
 const em={
  create:(_,fields)=>({...fields}),
  findOne:async(_,query)=>{trace.push(['pg.get',tag(query.where)]);fail('pg-get');gets++;if(recipe.status==='missing'||recipe.status==='deleted')return null;const value=clone(current);if(gets===2&&recipe.secondStatus!==undefined)value.status=recipe.secondStatus;return value},
  save:async value=>{trace.push(['pg.save',project(value)]);fail('pg-save');if(value.publishTime instanceof Date)clock.push(value.publishTime.toISOString());const saved={...document(value.status),...value,createdAt:value.createdAt??new Date(SQL_DATE),updatedAt:new Date(SQL_DATE)};for(const key of Object.keys(saved))if(saved[key]===undefined)saved[key]=null;current=saved;return clone(saved)},
 };
 const mongo={
  create:async value=>{trace.push(['mongo.create',tag(value)]);fail('mongo-create');body=value.content;return{_id:new b.ObjectId(current.contentId)}},
  deleteOne:async value=>{trace.push(['mongo.delete',tag(value)]);return{deletedCount:1}},
  findOne:query=>({lean:async()=>{trace.push(['mongo.get',tag(query)]);fail('mongo-get');return body==='missing'?null:{content:body}}}),
  updateOne:async(query,value)=>{trace.push(['mongo.update',tag(query),tag(value)]);fail('mongo-update');if(value.$set?.content!==undefined)body=value.$set.content;return{matchedCount:recipe.matched??1}},
 };
 const {DocumentPipelinePublisher}=req('./dist/mq/document-pipeline.publisher.js');
 const {RabbitMqService}=req('./dist/mq/rabbitmq.service.js');
 const Encoder=req(path.join(path.dirname(req.resolve('amqp-connection-manager')),'ChannelWrapper.js')).default;
 const rabbit=new RabbitMqService({get:(_,fallback)=>fallback}),wire=[];
 rabbit.channel={publish:async(exchange,routingKey,payload,options)=>{const bytes=Encoder.prototype._getEncodedMessage.call({_json:true},payload);wire.push({exchange,routingKey,bodyHex:bytes.toString('hex'),options});uuids.push(payload.taskId);return true}};
 const realPublisher=new DocumentPipelinePublisher(rabbit);
 const publisher={afterPublish:async(doc,content)=>{trace.push(['publisher.index',tag(doc),tag(content)]);fail('publisher');await realPublisher.afterPublish(doc,content)},afterUnpublish:async id=>{trace.push(['publisher.delete',id]);fail('publisher');await realPublisher.afterUnpublish(id)}};
 const review={isRequireApproval:()=>recipe.approval,submitForReview:async id=>{trace.push(['review.submit',id]);fail('review');current={...current,status:3};return clone(current)}};
 const service=new DocumentService(em,mongo,{}, {},publisher,review);
 service.logger={log:message=>logs.push(['log',message]),warn:message=>logs.push(['warn',message])};
 let result;
 try{const value=recipe.operation==='create'?await service.create(recipe.dto):recipe.operation==='update'?await service.update(requestId,recipe.dto):await service[recipe.operation](requestId);result={kind:'success',value:tag(value)}}
 catch(error){result={kind:'error',name:error.name,message:error.message,status:error.getStatus?.()??500}}
 return{recipe,requestId,trace,logs,clock,wire,uuids,result,stored:tag(current)};
}
async function main(){
 const source=sourceInfo(path.resolve(process.argv[2])),cases=recipes(),observations=[];
 for(const recipe of cases)observations.push(await capture(source,recipe));
 source.metadata.boundary='Actual fixed DocumentService and Publisher/Rabbit/ChannelWrapper; controlled EntityManager, Mongo, review submit and confirm ports. No HTTP, SQL or real review workflow proof.';
 writeRecord(path.resolve(process.argv[3]),'direct',{sqlDate:SQL_DATE,observations},source,__filename);
 console.log(JSON.stringify({cases:cases.length,success:observations.filter(x=>x.result.kind==='success').length}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
