'use strict';
// Isolated real Neo4j only. Synthetic own graph IDs, never a shared application graph.
const path=require('node:path');
const {sourceInfo,tagged,writeRecord}=require('./graph_source.cjs');
const RealDate=Date,NOW='2026-12-01T00:00:00.123Z';
function encode(value,neo4j){
 if(neo4j.isInt(value))return {$neo4j:'Integer',value:value.toString()};
 if(neo4j.isDateTime(value))return {$neo4j:'DateTime',value:value.toString()};
 if(Array.isArray(value))return value.map(x=>encode(x,neo4j));
 if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,encode(v,neo4j)]));
 return tagged(value);
}
async function main(){
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root),neo4j=req('neo4j-driver');
 const uri=process.argv[4]??'bolt://127.0.0.1:57687';
 if(uri!=='bolt://127.0.0.1:57687')throw new Error('Only dedicated original Neo4j57687 allowed');
 const auth=neo4j.auth.basic('neo4j','local-graph-contract-only');
 const admin=neo4j.driver(uri,auth);
 const query=async(text,parameters)=>{const session=admin.session();try{return await session.run(text,parameters);}finally{await session.close();}};
 const prefix='v5-graph-real-';
 const existing=await query('MATCH (n) RETURN count(n) AS count');
 if(existing.records[0].get('count').toNumber()!==0)throw new Error('Real capture requires empty dedicated original instance');
 const version=await query('CALL dbms.components() YIELD name, versions, edition RETURN name, versions, edition');
 const {GraphBuildService}=req('./dist/pipeline/graph-build.service.js');
 global.Date=class extends RealDate {constructor(...args){super(...(args.length?args:[NOW]));}};
 let mode='normal';const logs=[],operations=[],snapshots=[];
 const config={get:(key,fallback)=>({NEO4J_URI:uri,NEO4J_USER:'neo4j',NEO4J_PASSWORD:'local-graph-contract-only'}[key]??fallback)};
 const chunker={chunk:async p=>[{chunkId:p.documentId+':0',documentId:p.documentId,documentTitle:p.documentTitle,
  content:'synthetic chunk',heading:null,chunkIndex:0,totalChunks:1}]};
 const extractor={extract:async()=>{
  if(mode==='extract_failure')throw new Error('synthetic extraction failure');
  return {entities:[{name:prefix+'shared',type:mode==='changed'?'PRODUCT':'CONCEPT',
    description:mode==='changed'?'':'first description',aliases:mode==='changed'?['new alias']:['first alias']},
    {name:prefix+'target',type:'CONCEPT',description:'target',aliases:[]}],
    relations:[{source:prefix+'shared',target:prefix+'target',relation:mode==='changed'?'REQUIRES':'USES',weight:mode==='changed'?0.75:0}]};
 }};
 const service=new GraphBuildService(config,chunker,extractor);
 service.logger=Object.fromEntries(['log','warn','error'].map(level=>[level,message=>logs.push({level,message})]));
 const doc={id:prefix+'A',title:'Synthetic graph A',content:'body',status:1,summary:null,categoryId:null,authorId:null,publishTime:null};
 async function snapshot(name){
  const nodes=await query('MATCH (n) RETURN labels(n) AS labels, properties(n) AS properties ORDER BY labels(n), coalesce(n.id,n.chunkId,n.name)');
  const edges=await query('MATCH (a)-[r]->(b) RETURN coalesce(a.id,a.chunkId,a.name) AS source, type(r) AS type, coalesce(b.id,b.chunkId,b.name) AS target, properties(r) AS properties ORDER BY source,type,target');
  snapshots.push({name,nodes:nodes.records.map(r=>encode(r.toObject(),neo4j)),edges:edges.records.map(r=>encode(r.toObject(),neo4j))});
 }
 async function step(name,fn){try{operations.push({name,result:tagged(await fn())});}catch(e){operations.push({name,error:{name:e.name,code:e.code,message:e.message}});}await snapshot(name);}
 try{
  await service.onModuleInit();
  await query('CREATE (:KnowledgeEntity {name: $name})',{name:prefix+'orphan'});
  await step('build_A',()=>service.buildForDocument(doc));
  await step('empty_keeps_A',()=>service.buildForDocument({...doc,content:' \n'}));
  await step('build_B',()=>service.buildForDocument({...doc,id:prefix+'B',title:'Synthetic graph B'}));
  mode='changed';await step('rebuild_A_shared',()=>service.buildForDocument(doc));
  await step('delete_A_keeps_B_shared',()=>service.deleteForDocument(doc.id));
  await step('delete_missing_still_sweeps',async()=>{await query('CREATE (:KnowledgeEntity {name: $name})',{name:prefix+'orphan2'});await service.deleteForDocument(prefix+'missing');});
  await step('invalid_date_leaves_document',()=>service.buildForDocument({...doc,publishTime:'invalid'}));
  mode='extract_failure';await step('extract_failure_leaves_chunk',()=>service.buildForDocument(doc));
  await step('delete_B_sweeps_entities',()=>service.deleteForDocument(prefix+'B'));
  await step('delete_A',()=>service.deleteForDocument(doc.id));
  const numberTypes=[];
  for(const value of [1,0,0.5,false,null,[1,2],{nested:1}]){
   const result=await query('RETURN valueType($value) AS type, $value AS value',{value});
   numberTypes.push({input:value,output:encode(result.records[0].toObject(),neo4j)});
  }
  const writing=admin.session();await writing.run('CREATE (:GraphCommitProbe {id: $id})',{id:prefix+'commit'});
  const visible=await query('MATCH (n:GraphCommitProbe {id: $id}) RETURN count(n) AS count',{id:prefix+'commit'});
  const commitBeforeClose=visible.records[0].get('count').toNumber();await writing.close();
  await query('MATCH (n:GraphCommitProbe {id: $id}) DELETE n',{id:prefix+'commit'});
  metadata.server=version.records.map(r=>r.toObject());
  metadata.imageDigest='neo4j@sha256:d8f4c156caa3af76499134947deb11d13042e471d9733060449f2a01eb7a248e';
  writeRecord(destination,'real',{uri,clock:NOW,prefix,operations,snapshots,logs,numberTypes,commitBeforeClose},metadata,__filename);
  console.log(JSON.stringify({operations:operations.length,server:metadata.server,commitBeforeClose}));
 }finally{global.Date=RealDate;await service.onModuleDestroy();await admin.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
