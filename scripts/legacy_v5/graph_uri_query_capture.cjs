'use strict';
const path=require('node:path');
const {sourceInfo,writeRecord}=require('./graph_source.cjs');
async function main(){
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root),neo4j=req('neo4j-driver');
 const parse=req(path.join(root,'node_modules/.pnpm/neo4j-driver-core@6.2.0/node_modules/neo4j-driver-core/lib/internal/url-util.js')).parseDatabaseUrl;
 const observations=[];
 for(const uri of ['bolt://localhost?x=y','neo4j://localhost?x=y','neo4j://localhost?x=a%20b&z=a+b','neo4j://localhost?x','neo4j://localhost?x=','neo4j://localhost?=y','neo4j://localhost?x=y&x=z','neo4j://localhost?x=y=z']){
  let driver,parsed;
  try{parsed=parse(uri);driver=neo4j.driver(uri,neo4j.auth.basic('neo4j','synthetic'));observations.push({uri,parsed,result:'created'});}
  catch(e){observations.push({uri,parsed,error:{name:e.name,message:e.message}});}
  finally{if(driver)await driver.close();}
 }
 writeRecord(destination,'uri-query',{observations},metadata,__filename);
 console.log(JSON.stringify({cases:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
