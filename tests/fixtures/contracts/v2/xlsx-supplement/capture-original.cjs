// Run only after scripts.legacy_v2.capture_http.verify_source has validated this export.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const legacy = path.resolve(process.argv[2]);
const inputs = path.resolve(process.argv[3]);
const req = createRequire(path.join(legacy, 'package.json'));
const {parseXlsx} = req(path.join(legacy, 'dist/document/parser/parsers/xlsx.parser.js'));
const hash = data => crypto.createHash('sha256').update(data).digest('hex');
const originalFiles = [
  'pnpm-lock.yaml',
  'src/document/parser/parsers/xlsx.parser.ts',
  'dist/document/parser/parsers/xlsx.parser.js',
  'dist/document/parser/utils/markdown.util.js',
  'node_modules/exceljs/lib/xlsx/xlsx.js',
  'node_modules/exceljs/lib/xlsx/xform/sheet/cell-xform.js',
  'node_modules/exceljs/lib/doc/cell.js',
  'node_modules/jszip/lib/zipEntry.js',
  'node_modules/jszip/lib/compressedObject.js',
  'node_modules/jszip/lib/flate.js',
].map(file => ({file, sha256: hash(fs.readFileSync(path.join(legacy, file)))}));

(async () => {
  const observations = [];
  const names = ['values.xlsx', ...fs.readdirSync(path.join(inputs, 'inputs')).sort()
    .filter(name => name.endsWith('.xlsx')).map(name => `inputs/${name}`)];
  for (const input of names) {
    const data = fs.readFileSync(path.join(inputs, input));
    const record = {name: path.basename(input, '.xlsx'), input, inputSha256: hash(data)};
    try {
      observations.push({...record, ok: true, content: await parseXlsx(data)});
    } catch (error) {
      observations.push({...record, ok: false, error: {name: error.name, message: error.message}});
    }
  }
  process.stdout.write(JSON.stringify({
    sourceSha: '4e4610079bf9fe43d7ee3bf9e2765996556a91e1',
    node: process.version,
    versions: {exceljs: req('exceljs/package.json').version, jszip: req('jszip/package.json').version},
    originalFiles,
    observations,
  }, null, 2) + '\n');
})().catch(error => {console.error(error); process.exitCode = 1;});
