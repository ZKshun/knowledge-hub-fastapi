// Calls compiled, unmodified v2 parsers; outputs are observations, never expectations.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const root=__dirname, legacy=process.env.LEGACY_V2_DIR||path.resolve(root,'../legacy-v2');
const req=createRequire(path.join(legacy,'package.json'));
req('@nestjs/common').Logger.overrideLogger(false);
const parsers=Object.fromEntries(['docx','pptx','xlsx','pdf','plain-text'].map(kind=>[kind,req(path.join(legacy,`dist/document/parser/parsers/${kind}.parser.js`))]));
const {FileParserService}=req(path.join(legacy,'dist/document/parser/file-parser.service.js'));
const inputs=JSON.parse(fs.readFileSync(path.join(root,'inputs.json'),'utf8'));
const outputName=process.argv[2]||'evidence-002';
if(!/^evidence-[0-9]+$/.test(outputName))throw new Error('output must be a new evidence-NNN directory');
const output=path.join(root,outputName);if(fs.existsSync(output))throw new Error('refusing to overwrite evidence');fs.mkdirSync(output);
const uploadsDir=path.join(output,'uploads');fs.mkdirSync(uploadsDir,{recursive:true});
const hash=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
function errorRecord(error) { return {name:error?.name??typeof error,message:error?.message??String(error),...(typeof error?.getStatus==='function'?{status:error.getStatus(),response:error.getResponse()}: {})}; }
async function observe(fixture, mode, invoke) {
 const uploads=[];
 const upload=async(bytes,fileName,contentType)=>{
   const order=uploads.length, bytesName=`${fixture.id}-${mode}-${order}.png`;
   fs.writeFileSync(path.join(uploadsDir,bytesName),bytes);
   const record={order,fileName,contentType,size:bytes.length,sha256:hash(bytes),bytesFile:`uploads/${bytesName}`};
   uploads.push(record);
   if(mode==='images-fail-first'&&order===0){record.error='synthetic upload failure';throw new Error(record.error);}
   record.url=`https://synthetic.invalid/${fixture.id}/${order}/${fileName}`;
   return record.url;
 };
 let outcome;let timer;
 try {
   const timeout=new Promise((resolve,reject)=>{timer=setTimeout(()=>{const err=new Error('Original parser promise did not settle within 5000ms');err.name='HarnessObservationTimeout';reject(err);},5000);});
   const value=await Promise.race([invoke(upload),timeout]);outcome={ok:true,content:value,utf16Length:value.length};
 }
 catch(error){outcome={ok:false,...(error.name==='HarnessObservationTimeout'?{harnessTimeout:true,timeoutMs:5000}:{}),error:errorRecord(error)};}
 finally{clearTimeout(timer);}
 const result={fixtureId:fixture.id,inputSha256:fixture.sha256,mode,uploads,...outcome};
 fs.writeFileSync(path.join(output,`${fixture.id}-${mode}.json`),JSON.stringify(result,null,2)+'\n');
 return result;
}
async function main(){
 const observations=[];
 for(const f of inputs.fixtures){
   const bytes=fs.readFileSync(path.join(root,f.file));
   if(hash(bytes)!==f.sha256)throw new Error(`input hash mismatch: ${f.id}`);
   const kind=['txt','md'].includes(f.extension)?'plain-text':f.extension;
   const fn=parsers[kind][{'plain-text':'parsePlainText',docx:'parseDocx',pptx:'parsePptx',xlsx:'parseXlsx',pdf:'parsePdf'}[kind]];
   observations.push(await observe(f,'parser',()=>fn(bytes)));
   const service=new FileParserService({isEnabled:()=>false});
   observations.push(await observe(f,'service',()=>service.parse({originalname:path.basename(f.file),buffer:bytes,size:bytes.length})));
   if(f.extension==='pdf'&&f.features.some(x=>x.includes('image')||x.includes('pixel'))){
     observations.push(await observe(f,'images',uploadImage=>fn(bytes,{uploadImage})));
     observations.push(await observe(f,'images-fail-first',uploadImage=>fn(bytes,{uploadImage})));
   }
 }
 const trackedFiles=['pnpm-lock.yaml','package.json',...['file-parser.service.js','utils/markdown.util.js',...['docx','pdf','plain-text','pptx','xlsx'].map(n=>`parsers/${n}.parser.js`)].map(p=>`dist/document/parser/${p}`)];
 const sourceManifestPath=process.env.LEGACY_V2_SOURCE_MANIFEST||(fs.existsSync(path.join(root,'source-manifest.json'))?path.join(root,'source-manifest.json'):path.join(legacy,'../legacy-v2-source-manifest.json'));
 const sourceManifest=JSON.parse(fs.readFileSync(sourceManifestPath,'utf8'));
 if(sourceManifest.source_sha!=='4e4610079bf9fe43d7ee3bf9e2765996556a91e1')throw new Error('wrong original source SHA');
 const manifest={sourceSha:sourceManifest.source_sha,nodeVersion:process.version,platform:process.platform,arch:process.arch,timezone:process.env.TZ??null,synthetic:true,networkUsedByHarness:false,
  sourceManifestSha256:hash(fs.readFileSync(sourceManifestPath)),
  originalFiles:trackedFiles.map(file=>({file,sha256:hash(fs.readFileSync(path.join(legacy,file)))})),
  harnessFiles:['generate-fixtures.cjs','extend-fixtures.cjs','extend2-fixtures.cjs','capture-original.cjs','inputs.json','xlsx-cache-diagnostic.json','pdf-operator-diagnostic.json'].map(file=>({file,sha256:hash(fs.readFileSync(path.join(root,file)))})),
  dependencies:Object.fromEntries(['jszip','exceljs','mammoth','turndown','turndown-plugin-gfm','officeparser','pdf-parse'].map(name=>[name,JSON.parse(fs.readFileSync(path.join(legacy,'node_modules',name,'package.json'),'utf8')).version])),
  fixtureCount:inputs.fixtures.length,observationCount:observations.length,successes:observations.filter(x=>x.ok).length,errors:observations.filter(x=>!x.ok&&!x.harnessTimeout).length,harnessTimeouts:observations.filter(x=>x.harnessTimeout).length,
  evidence:observations.map(x=>{const file=`${x.fixtureId}-${x.mode}.json`;return{fixtureId:x.fixtureId,mode:x.mode,ok:x.ok,file,sha256:hash(fs.readFileSync(path.join(output,file)))}})};
 fs.writeFileSync(path.join(output,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
 console.log(JSON.stringify({fixtures:manifest.fixtureCount,observations:manifest.observationCount,successes:manifest.successes,errors:manifest.errors,harnessTimeouts:manifest.harnessTimeouts}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
