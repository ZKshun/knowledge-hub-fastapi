// Only the frozen original parser produces the expected spacing strings.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const Module = require('node:module');
const generator = path.join(__dirname, 'generate-and-capture.cjs');
const source = fs.readFileSync(generator, 'utf8');
const loaded = new Module(generator, module);
loaded.filename = generator;
loaded.paths = Module._nodeModulePaths(__dirname);
// Reuse only the deterministic generator and frozen-source verification prefix.
// Do not execute the existing capture loop or rewrite any earlier observation.
loaded._compile(source.split('const geometry=pdf')[0] +
  '\nmodule.exports={pdf,parsePdf,compiledParserSha256};', generator);
const { pdf, parsePdf, compiledParserSha256 } = loaded.exports;
const pages = [
  'BT /F1 12 Tf 4 Tc 40 740 Td (AB) Tj (C) Tj ET',
  'BT /F1 12 Tf 1 Tc 40 740 Td (AKB) Tj (C) Tj ET',
  'BT /F1 12 Tf 4 Tc 40 740 Td (AKB) Tj (C) Tj ET',
  'BT /F1 12 Tf 1 Tc 40 740 Td (A) Tj () Tj (B) Tj ET',
  'BT /F1 12 Tf 4 Tc 40 740 Td [(A) (B) 0 (C)] TJ [(D)] TJ ET',
  'BT /F1 12 Tf 1 Tc 40 740 Td [(AK) -400 (B) -400 (C)] TJ ET',
  'BT /F1 12 Tf 1 Tc 40 740 Td [(A) -400 -400 (B)] TJ ET',
];
const bytes = pdf(pages.map(content => ({ content })), [], { 75: '200E' });
const sha = data => crypto.createHash('sha256').update(data).digest('hex');
(async () => {
  const content = await parsePdf(bytes);
  const report = {
    sourceSHA: '4e4610079bf9fe43d7ee3bf9e2765996556a91e1',
    nodeVersion: process.version,
    compiledParserSha256,
    fixtureId: 'pdf-spacing',
    inputSha256: sha(bytes),
    content,
    uploads: [],
  };
  fs.writeFileSync(path.join(__dirname, 'pdf-spacing.pdf'), bytes);
  fs.writeFileSync(path.join(__dirname, 'pdf-spacing.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report));
})().catch(error => { console.error(error); process.exitCode = 1; });
