// Execute the fixed original approval rule without constructing network clients.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const [sourceArg, manifestArg, outputArg] = process.argv.slice(2);
const source = path.resolve(sourceArg);
const manifestBytes = fs.readFileSync(manifestArg);
const manifest = JSON.parse(manifestBytes);
const hash = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');
if (manifest.source_commit !== '95917a30f695cb8df97e1f7f0060aeba033b50ab') {
  throw new Error('Unexpected fixed source');
}
for (const item of [...manifest.source_files, ...manifest.compiled_files]) {
  if (hash(fs.readFileSync(path.join(source, item.path))) !== item.sha256) {
    throw new Error('Changed source: ' + item.path);
  }
}
const { DocumentReviewService } = require(path.join(source, 'dist/document/document-review.service.js'));
const { DocumentStatus } = require(path.join(source, 'dist/document/document-status.js'));
const inputs = [
  { name: 'missing', missing: true },
  ...['false', 'true', '', 'False', 'FALSE', ' false ', '0', 'off', 'no', 'null'].map(
    (value) => ({ name: 'string:' + value, value }),
  ),
  ...[false, true, null, 0, 1].map((value) => ({ name: 'direct:' + JSON.stringify(value), value })),
];
const observations = inputs.map((input) => {
  const calls = [];
  const context = { config: { get: (key, fallback) => {
    calls.push({ key, fallback });
    return input.missing ? fallback : input.value;
  } } };
  return { input, output: DocumentReviewService.prototype.isRequireApproval.call(context), calls };
});
fs.writeFileSync(outputArg, JSON.stringify({
  sourceCommit: manifest.source_commit,
  sourceManifestSha256: hash(manifestBytes),
  recipeSha256: hash(fs.readFileSync(__filename)),
  node: process.version,
  documentStatus: DocumentStatus,
  observations,
}, null, 2) + '\n');
process.stdout.write(JSON.stringify({ observations: observations.length, output: path.resolve(outputArg) }) + '\n');
