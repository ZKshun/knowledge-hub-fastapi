'use strict';
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const { createRequire } = require('node:module');
const SOURCE = '95917a30f695cb8df97e1f7f0060aeba033b50ab';
const sha = value => crypto.createHash('sha256').update(value).digest('hex');
function sourceInfo(root) {
 if (path.basename(root) !== 'legacy-v6' || fs.existsSync(path.join(root, '.env'))) throw new Error('Only fixed legacy-v6 without .env');
 const buildBytes = fs.readFileSync(path.join(root, '..', 'v6-source-build-manifest.json')), build = JSON.parse(buildBytes);
 if (build.source_commit !== SOURCE || process.version !== 'v22.23.2') throw new Error('Fixed source/runtime mismatch');
 for (const item of [...build.source_files, ...build.compiled_files]) if (sha(fs.readFileSync(path.join(root,item.path))) !== item.sha256) throw new Error('Changed fixed build: ' + item.path);
 const git = {
  'src/document/document.service.ts': '94b65b0a19509e39fe532e4ebb2b335ba9fc79429e0cac7c305424e4cc5bb07c',
  'src/document/document-status.ts': '70bf20dd6dbcf966ae84c0f21fbcb4a20157e3e4ffde6924806416c5fa0f7aac',
  'src/document/document-review.service.ts': 'a5be36d0b939a7cc1d1f44a5ba1210910662d0671a533f68291c39fe9c58496c',
 };
 for (const [file,digest] of Object.entries(git)) if (sha(fs.readFileSync(path.join(root,file),'utf8').replace(/\r\n/g,'\n')) !== digest) throw new Error('Changed source Git bytes: '+file);
 const req = createRequire(path.join(root,'package.json')); req('reflect-metadata'); req('@nestjs/common').Logger.overrideLogger(false);
 return { req, buildBytes, metadata: {sourceCommit:SOURCE,node:process.version,buildManifestSha256:sha(buildBytes),gitSourceSha256:git} };
}
function tag(value) {
 if (value === undefined) return {$js:'undefined'};
 if (value && value._bsontype === 'ObjectId') return {$oid:value.toHexString()};
 if (value instanceof Date) return {$date:Number.isFinite(value.valueOf()) ? value.toISOString() : 'invalid'};
 if (typeof value === 'number' && !Number.isFinite(value)) return {$js:String(value)};
 if (Array.isArray(value)) return value.map(tag);
 if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([key,item])=>[key,tag(item)]));
 return value;
}
function writeRecord(destination,name,record,source,recipe,inputs=[]) {
 fs.mkdirSync(destination,{recursive:true});
 const buildPath=path.join(destination,'source-build-manifest.json');
 if (fs.existsSync(buildPath)) {if (sha(fs.readFileSync(buildPath)) !== sha(source.buildBytes)) throw new Error('Existing manifest mismatch')}
 else fs.writeFileSync(buildPath,source.buildBytes,{flag:'wx'});
 const bytes=JSON.stringify(record,null,2)+'\n';
 fs.writeFileSync(path.join(destination,name+'.json'),bytes,{flag:'wx'});
 fs.writeFileSync(path.join(destination,name+'-manifest.json'),JSON.stringify({...source.metadata,evidenceSha256:sha(bytes),scripts:[recipe,__filename].map(file=>({file:path.basename(file),sha256:sha(fs.readFileSync(file))})),inputs:inputs.map(file=>({file,sha256:sha(fs.readFileSync(file))}))},null,2)+'\n',{flag:'wx'});
}
module.exports={sourceInfo,tag,writeRecord,sha};
