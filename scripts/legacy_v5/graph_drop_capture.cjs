'use strict';
// Real locked GraphBuildService + driver; peer sends FIN after receiving Q1 RUN.
const net=require('node:net'),path=require('node:path');
const {sourceInfo,writeRecord}=require('./graph_source.cjs');
function pack(value){
 if(typeof value==='string'){const bytes=Buffer.from(value);return Buffer.concat([bytes.length<16?Buffer.from([0x80+bytes.length]):Buffer.from([0xd0,bytes.length]),bytes]);}
 const entries=Object.entries(value);return Buffer.concat([Buffer.from([0xa0+entries.length]),...entries.flatMap(([k,v])=>[pack(k),pack(v)])]);
}
function success(value){const body=Buffer.concat([Buffer.from([0xb1,0x70]),pack(value)]);const head=Buffer.alloc(2);head.writeUInt16BE(body.length);return Buffer.concat([head,body,Buffer.from([0,0])]);}
async function main(){
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root),neo4j=req('neo4j-driver');
 const {GraphBuildService}=req('./dist/pipeline/graph-build.service.js');
 const sockets=new Set(),trace=[],logs=[];
 const server=net.createServer(socket=>{sockets.add(socket);socket.on('close',()=>sockets.delete(socket));socket.on('error',()=>{});let bytes=Buffer.alloc(0),ready=false,parts=[];
  socket.on('data',data=>{bytes=Buffer.concat([bytes,data]);
   if(!ready){if(bytes.length<20)return;bytes=bytes.subarray(20);ready=true;socket.write(Buffer.from([0,0,7,5]));}
   while(bytes.length>=2){const size=bytes.readUInt16BE();if(bytes.length<size+2)return;const part=bytes.subarray(2,size+2);bytes=bytes.subarray(size+2);if(size){parts.push(part);continue;}if(!parts.length)continue;
    const body=Buffer.concat(parts);parts=[];const signature=body[1];
    if(signature===0x10){trace.push('RUN');socket.end();return;}
    if(signature===0x02){socket.end();return;}
    socket.write(success(signature===0x01?{server:'Neo4j/2025.01',connection_id:'synthetic-graph'}:{}));
   }
  });
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const uri='bolt://127.0.0.1:'+server.address().port;
 const service=new GraphBuildService({get:(key,fallback)=>fallback},{},{});
 service.driver=neo4j.driver(uri,neo4j.auth.basic('neo4j','synthetic'));
 service.logger=Object.fromEntries(['log','warn','error'].map(level=>[level,message=>logs.push([level,message])]));
 let outcome;
 try{await service.buildBatch([{id:'synthetic-drop',title:'Synthetic',content:'body',status:1}]);outcome='resolved';}
 finally{await service.onModuleDestroy();for(const socket of sockets)socket.destroy();await new Promise(resolve=>server.close(resolve));}
 if(trace.length!==1||!logs.some(x=>x[1].includes('Connection was closed by server')))throw Error('Drop not exercised');
 writeRecord(destination,'drop-batch',{outcome,trace,logs},metadata,__filename);
 console.log(JSON.stringify({outcome,trace,logs}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
