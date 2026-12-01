'use strict';
const path=require('node:path'),fs=require('node:fs');
const {sourceInfo,writeRecord,hash}=require('./graph_source.cjs');
async function main(){
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root),neo4j=req('neo4j-driver');
 const parserPath=path.join(root,'node_modules/.pnpm/neo4j-driver-core@6.2.0/node_modules/neo4j-driver-core/lib/internal/url-util.js');
 const {parseDatabaseUrl}=req(parserPath),observations=[];
 for(const uri of ['', 'not-a-uri', 'http://127.0.0.1:57687', 'bolt://localhost:not-a-port', ' bolt://127.0.0.1:57687 ', 'bolt://localhost:57687tail', 'bolt://localhost', 'bolt://[::1]:57687', 'BOLT://LOCALHOST:57687', 'bolt://localhost:57687/path']){
  let driver;let parsed;
  try{parsed=parseDatabaseUrl(uri);driver=neo4j.driver(uri,neo4j.auth.basic('neo4j','synthetic'));observations.push({uri,parsed,result:'created'});}
  catch(e){observations.push({uri,parsed,error:{name:e.name,message:e.message}});}
  finally{if(driver)await driver.close();}
 }
 metadata.sdkFiles=[{file:'neo4j-driver-core/lib/internal/url-util.js',sha256:hash(fs.readFileSync(parserPath))}];
 writeRecord(destination,'uri',{observations},metadata,__filename);
 console.log(JSON.stringify({cases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
