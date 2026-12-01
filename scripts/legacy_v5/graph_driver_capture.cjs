'use strict';
// Actual locked Node driver against a synthetic, bounded loopback Bolt 5.7 peer.
const net=require('node:net'),path=require('node:path'),fs=require('node:fs');
const {sourceInfo,writeRecord,hash}=require('./graph_source.cjs');
setTimeout(()=>{console.error('Synthetic Bolt probe exceeded 30 seconds');process.exit(2);},30000).unref();
function pack(value){
 if(value===null)return Buffer.from([0xc0]);
 if(typeof value==='boolean')return Buffer.from([value?0xc3:0xc2]);
 if(typeof value==='number'){if(value>=0&&value<128)return Buffer.from([value]);const b=Buffer.alloc(9);b[0]=0xc1;b.writeDoubleBE(value,1);return b;}
 if(typeof value==='string'){const b=Buffer.from(value);const n=b.length;let h;if(n<16)h=Buffer.from([0x80+n]);else if(n<256)h=Buffer.from([0xd0,n]);else{h=Buffer.alloc(3);h[0]=0xd1;h.writeUInt16BE(n,1);}return Buffer.concat([h,b]);}
 if(Array.isArray(value))return Buffer.concat([Buffer.from([0x90+value.length]),...value.map(pack)]);
 const entries=Object.entries(value);return Buffer.concat([Buffer.from([0xa0+entries.length]),...entries.flatMap(([k,v])=>[pack(k),pack(v)])]);
}
function message(signature,fields){const body=Buffer.concat([Buffer.from([0xb0+fields.length,signature]),...fields.map(pack)]),header=Buffer.alloc(2);header.writeUInt16BE(body.length);return Buffer.concat([header,body,Buffer.from([0,0])]);}
async function probe(neo4j,scenario){
 const trace=[],sockets=new Set();let runs=0,pulls=0;
 const failure={code:'Neo.TransientError.General.DatabaseUnavailable',message:'synthetic graph unavailable',
   gql_status:'50N42',description:'error: general processing exception',diagnostic_record:{_idempotent:scenario!=='run_not_idempotent'}};
 const server=net.createServer(socket=>{
  sockets.add(socket);socket.on('close',()=>sockets.delete(socket));socket.on('error',()=>{});
  let bytes=Buffer.alloc(0),handshake=false,parts=[],failed=false;
  socket.on('data',chunk=>{
   bytes=Buffer.concat([bytes,chunk]);
   if(!handshake){if(bytes.length<20)return;bytes=bytes.subarray(20);handshake=true;socket.write(Buffer.from([0,0,7,5]));}
   while(bytes.length>=2){const length=bytes.readUInt16BE();if(bytes.length<length+2)return;
    const piece=bytes.subarray(2,2+length);bytes=bytes.subarray(2+length);
    if(length){parts.push(piece);continue;}
    if(!parts.length)continue;
    const body=Buffer.concat(parts);parts=[];const signature=body[1];
    const send=(sig,data)=>socket.write(message(sig,[data]));
    if(signature===0x01){send(0x70,{server:'Neo4j/2025.01',connection_id:'synthetic-graph'});}
    else if(signature===0x6a||signature===0x54){send(0x70,{});}
    else if(signature===0x0f){failed=false;trace.push('RESET');send(0x70,{});}
    else if(signature===0x02){socket.end();}
    else if(failed){send(0x7e,{});}
    else if(signature===0x10){runs++;trace.push('RUN:'+runs);
     if(scenario==='drop_run'){socket.destroy();}
     else if(scenario.startsWith('run_')&&(runs===1||scenario==='run_idempotent_twice')){failed=true;send(0x7f,failure);}
     else send(0x70,{fields:[],t_first:0});
    }else if(signature===0x3f||signature===0x2f){pulls++;trace.push('PULL:'+pulls);
     if(scenario==='pull_idempotent'){failed=true;send(0x7f,failure);}
     else setTimeout(()=>{trace.push('SUMMARY');send(0x70,{type:'w',t_last:0,db:'neo4j',bookmark:'synthetic:1'});},20);
    }else throw new Error('Unexpected Bolt signature '+signature);
   }
  });
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const driver=neo4j.driver('bolt://127.0.0.1:'+server.address().port,neo4j.auth.basic('neo4j','synthetic'));
 const session=driver.session();let outcome;
 try{
  const result=session.run('CREATE (:SyntheticGraphProbe {id: $id})',{id:'synthetic'});trace.push('RESULT_RETURNED');
  await result;trace.push('AWAIT_COMPLETED');outcome={kind:'success'};
 }catch(error){outcome={kind:'error',name:error.name,code:error.code,message:error.message,diagnostic: error.diagnosticRecord};}
 finally{await session.close();await driver.close();for(const socket of sockets)socket.destroy();await new Promise(resolve=>server.close(resolve));}
 return {scenario,runs,pulls,trace,outcome};
}
async function main(){
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root),neo4j=req('neo4j-driver');
 const observations=[];
 for(const scenario of ['normal','run_idempotent_once','run_idempotent_twice','run_not_idempotent','pull_idempotent','drop_run'])observations.push(await probe(neo4j,scenario));
 const sdkFiles=['neo4j-driver-core@6.2.0/node_modules/neo4j-driver-core/lib/session.js',
  'neo4j-driver-core@6.2.0/node_modules/neo4j-driver-core/lib/result.js',
  'neo4j-driver-bolt-connection@6.2.0/node_modules/neo4j-driver-bolt-connection/lib/packstream/packstream-v1.js'];
 metadata.sdkFiles=sdkFiles.map(file=>({file,sha256:hash(fs.readFileSync(path.join(root,'node_modules/.pnpm',file)))}));
 writeRecord(destination,'driver-bolt',{protocol:'5.7',observations},metadata,__filename);
 console.log(JSON.stringify({cases:observations.length,counts:observations.map(x=>[x.scenario,x.runs,x.pulls])}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
