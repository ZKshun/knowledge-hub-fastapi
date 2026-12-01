'use strict';
const path=require('node:path');
const {sourceInfo,tagged,writeRecord}=require('./graph_source.cjs');
async function main(){
 const root=path.resolve(process.argv[2]),destination=path.resolve(process.argv[3]);
 const {req,metadata}=sourceInfo(root),neo4j=req('neo4j-driver');
 const observations=[];
 for(const uri of ['', 'not-a-uri', 'http://127.0.0.1:57687', 'bolt://localhost:not-a-port', 'bolt://127.0.0.1:57687']){
  let driver;
  try{
   driver=neo4j.driver(uri,neo4j.auth.basic('neo4j','local-graph-contract-only'));
   const session=driver.session();
   const keys=['connectionTimeout','connectionAcquisitionTimeout','maxConnectionPoolSize','maxConnectionLifetime','maxTransactionRetryTime','fetchSize','connectionLivenessCheckTimeout'];
   observations.push({uri,result:'created',config:Object.fromEntries(keys.map(key=>[key,tagged(driver._config[key])])),session:{mode:session._mode,database:session._database,fetchSize:session._fetchSize,disableAutoCommitRetries:session._disableAutoCommitRetries}});
   await session.close();
  }catch(error){observations.push({uri,error:{name:error.name,message:error.message,code:error.code}});}
  finally{if(driver)await driver.close();}
 }
 const {GraphBuildService}=req('./dist/pipeline/graph-build.service.js');
 const logs=[];
 const service=new GraphBuildService({get:(key,fallback)=>({NEO4J_URI:'bolt://127.0.0.1:57687',NEO4J_USER:'neo4j',NEO4J_PASSWORD:'wrong-synthetic-password'}[key]??fallback)},{},{})
 service.logger={log:message=>logs.push(['log',message]),warn:message=>logs.push(['warn',message])};
 await service.onModuleInit();
 const result=await service.buildForDocument({id:'v5-config-probe',content:'synthetic'});
 await service.onModuleDestroy();
 writeRecord(destination,'config',{observations,authentication:{logs,result,driverNull:service.driver===null}},metadata,__filename);
 console.log(JSON.stringify({cases:observations.length,authentication:result}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
