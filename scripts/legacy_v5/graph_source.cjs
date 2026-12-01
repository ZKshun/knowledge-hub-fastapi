'use strict';
// Fixed-source binding for Graph probes. No .env, network, or mutable source writes.
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const {createRequire} = require('node:module');
const COMMIT = 'bb867d5e75d1c62d0d25243dd2f636492663b0fa';
const hash = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
function sourceInfo(root) {
  if (path.basename(root) !== 'legacy-v5') throw new Error('Only fixed legacy-v5 export permitted');
  const manifestPath = path.join(root, '..', 'v5-source-build-manifest.json');
  const manifest = JSON.parse(fs.readFileSync(manifestPath));
  if (manifest.source_commit !== COMMIT || process.version !== 'v22.23.2') throw new Error('Fixed source/runtime mismatch');
  const records = [...manifest.source_files, ...manifest.compiled_files];
  const files = records.map(record => {
    const actual = hash(fs.readFileSync(path.join(root, record.path)));
    if (actual !== record.sha256) throw new Error('Build manifest mismatch: ' + record.path);
    return {file:record.path, sha256:actual, ...(record.git_blob_sha256 ? {gitBlobSha256:record.git_blob_sha256} : {})};
  });
  const req = createRequire(path.join(root, 'package.json'));
  req('reflect-metadata'); req('@nestjs/common').Logger.overrideLogger(false);
  return {req, metadata:{sourceCommit:COMMIT, node:process.version,
    buildManifestSha256:hash(fs.readFileSync(manifestPath)),
    sourceNewlines:'export CRLF may differ from fixed Git LF; both hashes retained', files}};
}
function tagged(value) {
  if (value === undefined) return {$js:'undefined'};
  if (typeof value === 'number' && !Number.isFinite(value)) return {$js:String(value)};
  if (value instanceof Date) return {$js:'date',value:Number.isNaN(value.getTime()) ? 'invalid' : value.toISOString()};
  if (Array.isArray(value)) return value.map(tagged);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,tagged(v)]));
  return value;
}
function writeRecord(destination, name, record, metadata, harness, extraFiles=[]) {
  fs.mkdirSync(destination,{recursive:true});
  const bytes=JSON.stringify(record,null,2)+'\n';
  fs.writeFileSync(path.join(destination,name+'.json'),bytes,{flag:'wx'});
  fs.writeFileSync(path.join(destination,name+'-manifest.json'),JSON.stringify({...metadata,
    evidenceSha256:hash(bytes),scripts:[harness,__filename,...extraFiles].map(file=>({file:path.basename(file),sha256:hash(fs.readFileSync(file))}))},null,2)+'\n',{flag:'wx'});
}
module.exports={sourceInfo,tagged,writeRecord,hash};
