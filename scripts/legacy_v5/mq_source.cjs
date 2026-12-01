'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const SOURCE='bb867d5e75d1c62d0d25243dd2f636492663b0fa';
const hash=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
function sourceInfo(root) {
 if(path.basename(root)!=='legacy-v5'||fs.existsSync(path.join(root,'.env')))throw new Error('Only fixed v5 export without .env permitted');
 const manifestPath=path.join(root,'..','v5-source-build-manifest.json'),buildBytes=fs.readFileSync(manifestPath),build=JSON.parse(buildBytes);
 if(build.source_commit!==SOURCE||process.version!=='v22.23.2')throw new Error('Fixed source/runtime mismatch');
 for(const item of [...build.source_files,...build.compiled_files])if(hash(fs.readFileSync(path.join(root,item.path)))!==item.sha256)throw new Error('Build binding mismatch: '+item.path);
 const expected={'src/mq/document-pipeline.publisher.ts':'b43bd194bfa6aa51460093fc8122004c4dcbd532c3233cc6a378b82ea57cce9c',
  'src/mq/document-pipeline.consumer.ts':'2d276c9966abd32fc4a5cac045d5400d0c2709af0dd0f31a4b81a6bc39d79d16',
  'src/mq/rabbitmq.service.ts':'b1072e09b2d7d2dfe4c92492b7e801524f845686be0a86ad9c1ee4667c094a5f',
  'src/pipeline/pipeline.orchestrator.ts':'38f367c6f8566490b07fc39c585528db6a98bc7738b1301e269393d412a48137'};
 for(const [file,digest] of Object.entries(expected))if(hash(Buffer.from(fs.readFileSync(path.join(root,file),'utf8').replace(/\r\n/g,'\n')))!==digest)throw new Error('Fixed Git source mismatch '+file);
 const req=createRequire(path.join(root,'package.json'));req('reflect-metadata');req('@nestjs/common').Logger.overrideLogger(false);
 return {req,metadata:{sourceCommit:SOURCE,node:process.version,buildManifestSha256:hash(buildBytes),gitSourceSha256:expected},buildBytes};
}
function tagged(value) {
 if(value===undefined)return {$js:'undefined'};
 if(typeof value==='number'&&!Number.isFinite(value))return {$js:String(value)};
 if(Array.isArray(value))return value.map(tagged);
 if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,tagged(v)]));
 return value;
}
function writeRecord(destination,name,record,source,harness,inputs=[]) {
 fs.mkdirSync(destination,{recursive:true});const bytes=JSON.stringify(record,null,2)+'\n';
 const buildPath=path.join(destination,'source-build-manifest.json');
 if(fs.existsSync(buildPath)){if(hash(fs.readFileSync(buildPath))!==hash(source.buildBytes))throw new Error('Existing build manifest mismatch')}
 else fs.writeFileSync(buildPath,source.buildBytes,{flag:'wx'});
 fs.writeFileSync(path.join(destination,name+'.json'),bytes,{flag:'wx'});
 fs.writeFileSync(path.join(destination,name+'-manifest.json'),JSON.stringify({...source.metadata,evidenceSha256:hash(bytes),
  scripts:[harness,__filename].map(file=>({file:path.basename(file),sha256:hash(fs.readFileSync(file))})),
  inputs:inputs.map(file=>({file,sha256:hash(fs.readFileSync(file))}))},null,2)+'\n',{flag:'wx'});
}
module.exports={sourceInfo,tagged,writeRecord,hash};
