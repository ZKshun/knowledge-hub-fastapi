'use strict';
// Read actual effective options of the fixed original client; no request is sent.
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'../..');
const req=createRequire(path.join(root,'.local/legacy-v3/package.json'));
const client=new (req('@elastic/elasticsearch').Client)({node:'http://127.0.0.1:59200'});
const values={};
for(const key of Object.getOwnPropertySymbols(client.transport)) {
  if (/^(request timeout|retry on timeout|max retries|compression)$/.test(key.description)) {
    values[key.description]=client.transport[key];
  }
}
const clientPath=path.join(path.dirname(req.resolve('@elastic/elasticsearch')),'lib/client.js');
const result={sourceCommit:'96707be645ed649dbf306b2c8585016dbb4f7ebc',
  package:'@elastic/elasticsearch',version:'8.19.2',effectiveOptions:values,
  sourceFile:'@elastic/elasticsearch/lib/client.js',
  sourceSha256:crypto.createHash('sha256').update(fs.readFileSync(clientPath)).digest('hex'),
  note:'Client default overrides Transport 30000ms with 600000ms; no HTTP sent.'};
fs.writeFileSync(path.join(root,'tests/fixtures/contracts/v3/vector/effective-options.json'),JSON.stringify(result,null,2)+'\n');
client.close().catch(error=>{console.error(error);process.exitCode=1;});
