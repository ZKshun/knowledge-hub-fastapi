'use strict';
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const {createRequire} = require('node:module');
const COMMIT = '3199525bd11e7ea78de1c20217bb0b2ebab44420';
const hash = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
function sourceInfo(root) {
  if (path.basename(root) !== 'legacy-v4') throw new Error('Only fixed legacy-v4 export permitted');
  const manifestPath = path.join(root, '..', 'v4-source-build-manifest.json');
  const manifest = JSON.parse(fs.readFileSync(manifestPath));
  if (manifest.source_commit !== COMMIT || process.version !== 'v22.23.2') throw new Error('Fixed source/runtime mismatch');
  const paths = ['src/mq/document-pipeline.consumer.ts', 'src/mq/rabbitmq.service.ts', 'src/mq/mq.constants.ts',
    'src/pipeline/pipeline.orchestrator.ts', 'pnpm-lock.yaml', 'dist/mq/document-pipeline.consumer.js',
    'dist/mq/rabbitmq.service.js', 'dist/pipeline/pipeline.orchestrator.js'];
  const records = [...manifest.source_files, ...manifest.compiled_files];
  const files = paths.map(file => {
    const sha256 = hash(fs.readFileSync(path.join(root,file)));
    if (!records.some(record => record.path === file && record.sha256 === sha256)) throw new Error('Build manifest mismatch: '+file);
    return {file,sha256};
  });
  const req = createRequire(path.join(root,'package.json'));
  req('reflect-metadata'); req('@nestjs/common').Logger.overrideLogger(false);
  return {req, metadata:{sourceCommit:COMMIT,node:process.version,buildManifestSha256:hash(fs.readFileSync(manifestPath)),files}};
}
function tagged(value) {
  if(value === undefined) return {$js:'undefined'};
  if(typeof value === 'number' && !Number.isFinite(value)) return {$js:String(value)};
  if(Array.isArray(value)) return value.map(tagged);
  if(value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([key,item])=>[key,tagged(item)]));
  return value;
}
function writeRecord(destination,name,record,metadata,harness) {
  fs.mkdirSync(destination,{recursive:true});
  const bytes = JSON.stringify(record,null,2)+'\n';
  fs.writeFileSync(path.join(destination,name+'.json'),bytes,{flag:'wx'});
  fs.writeFileSync(path.join(destination,name+'-manifest.json'),JSON.stringify({...metadata,evidenceSha256:hash(bytes),
    scripts:[harness,__filename].map(file=>({file:path.basename(file),sha256:hash(fs.readFileSync(file))}))},null,2)+'\n',{flag:'wx'});
}
module.exports={sourceInfo,tagged,writeRecord,hash};
