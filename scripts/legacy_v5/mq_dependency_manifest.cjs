'use strict';
// Supplemental dependency verification after the immutable captures, not a recapture.
const fs = require('node:fs'), path = require('node:path');
const { sourceInfo, hash } = require('./mq_source.cjs');
const root = path.resolve(process.argv[2]), destination = path.resolve(process.argv[3]);
const source = sourceInfo(root);
const packages = [];
for (const name of ['amqp-connection-manager', 'amqplib', 'typeorm', 'mongoose']) {
 const folder = fs.realpathSync(path.join(root, 'node_modules', name));
 const metadata = JSON.parse(fs.readFileSync(path.join(folder, 'package.json')));
 const files = [];
 function walk(current) {
  for (const entry of fs.readdirSync(current, { withFileTypes: true }).sort((a,b)=>a.name.localeCompare(b.name,'en'))) {
   if (entry.name === 'node_modules' || entry.name === '.git') continue;
   const target = path.join(current, entry.name);
   if (entry.isDirectory()) walk(target);
   else if (entry.isFile() && (entry.name === 'package.json' || /\.(cjs|mjs|js)$/.test(entry.name))) files.push({ file: path.relative(folder,target).replaceAll('\\','/'), sha256: hash(fs.readFileSync(target)) });
  }
 }
 walk(folder);
 packages.push({ name, version: metadata.version, files });
}
const manifest = { ...source.metadata, boundary: 'Supplemental installed SDK byte inventory after capture; frozen-lock source build and unchanged immutable records are bound separately.', recipeSha256: hash(fs.readFileSync(__filename)), packages };
fs.writeFileSync(destination, JSON.stringify(manifest,null,2)+'\n', {flag:'wx'});
console.log(JSON.stringify(packages.map(({name,version,files})=>({name,version,files:files.length}))));
