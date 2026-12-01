'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const canonical=b=>Buffer.from(b.toString('utf8').replace(/\r\n/g,'\n'));
function sourceInfo(root){
 const req=createRequire(path.join(root,'package.json'));
 const service=fs.readFileSync(path.join(root,'src/pipeline/embedding.service.ts'));
 const lock=fs.readFileSync(path.join(root,'pnpm-lock.yaml'));
 const compiled=fs.readFileSync(path.join(root,'dist/pipeline/embedding.service.js'));
 const expected={source:'b1be433b092b23d63e07debd4915d2715d8c5ae4863e9ad38614953bf3d0c0a8',
 lock:'4d1b1bafb8d48339d0e27064693f0ab9fbb551867e729bca5063472a92acb731',
 compiled:'f4b87cdcb2312617607e21ad7c9b752f40ad8c34d3d8d0efe27b045c00a16666'};
 if(hash(canonical(service))!==expected.source||hash(canonical(lock))!==expected.lock||hash(compiled)!==expected.compiled)throw new Error('Fixed embedding source/lock/compiled hash mismatch');
 const openaiReq=createRequire(req.resolve('@langchain/openai'));
 const expectedSdk={"@langchain/openai/dist/embeddings.js":"32d2c072dacf38f05006976ffcb654025bde6a2adce59cdf19d21a6f2c9ecbc2","@langchain/openai/dist/utils/client.js":"1036aaa3b04eb47399e73fbb6995e95e58a0d6e19dd322a684308a349ea1b7ab","@langchain/openai/dist/utils/azure.js":"22790e2f15976005eb9fe12ca810d5145b4509761303e5ed06c31f2dc3797cf0","@langchain/core/dist/utils/async_caller.js":"7bea36b597fc869845560414aa443a717980b9386992cbd5719ba83cf4b3ee2f","@langchain/core/dist/utils/p-retry/index.js":"4a624b7fff47c16c775f4dfc3facf58044142346570dbe68e478a88e738e56cb","@langchain/core/dist/utils/chunk_array.js":"de5ff4e34585f0d002ead1f4e28d2524624819cf3cc757d71c5f29be475cfc7d","openai/client.js":"7ceed4b8b719d529d76f46c8c2860bd445ad0c76dd1c187598489292951be7e2","openai/resources/embeddings.js":"d635c5c84aa9c4a3dc07fcf04b304c5f1ef06cb12c9b7a66afdcced078d0fc7f","openai/internal/parse.js":"4812a95d8a46434146c65ef90a4731c679d98cf8b15bacacc995294ba0d438fe","openai/internal/utils/base64.js":"e1cb6f5fcaa74251279e5d0e6d9ca1e011af4b9cd9410a23c8974da600fcf8d9","openai/core/error.js":"da1608f20141771610ddd7deb14ca5696d92dffdc11fa9d8840d5cc81109257f"};
 const packages=[];
 for(const [name,version,resolver,files] of [
  ['@langchain/openai','1.5.6',req,['dist/embeddings.js','dist/utils/client.js','dist/utils/azure.js']],
  ['@langchain/core','1.2.5',req,['dist/utils/async_caller.js','dist/utils/p-retry/index.js','dist/utils/chunk_array.js']],
  ['openai','6.49.0',openaiReq,['client.js','resources/embeddings.js','internal/parse.js','internal/utils/base64.js','core/error.js']],
 ]){
  let dir=path.dirname(resolver.resolve(name));
  while(!fs.existsSync(path.join(dir,'package.json'))||JSON.parse(fs.readFileSync(path.join(dir,'package.json'))).name!==name){const next=path.dirname(dir);if(next===dir)throw new Error('Missing package '+name);dir=next;}
  const pkg=JSON.parse(fs.readFileSync(path.join(dir,'package.json')));if(pkg.version!==version)throw new Error('Fixed SDK version mismatch '+name);
  packages.push({name,version,files:files.map(file=>{const sha256=hash(fs.readFileSync(path.join(dir,file)));if(sha256!==expectedSdk[name+'/'+file])throw new Error('Fixed SDK file hash mismatch '+name+'/'+file);return {file,sha256};})});
 }
 return {commit:'96707be645ed649dbf306b2c8585016dbb4f7ebc',sourceSha256:expected.source,
  sourceExportSha256:hash(service),lockSha256:hash(lock),lockCanonicalSha256:expected.lock,
  compiledSha256:hash(compiled),packages,node:process.version};
}
module.exports={sourceInfo,hash};
