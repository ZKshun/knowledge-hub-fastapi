/* Fixed original publisher: BSON values inside the raw content.length property. */
'use strict';
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const { createRequire } = require('node:module');
const root = path.resolve(process.argv[2]), manifestPath = path.resolve(process.argv[3]);
const output = path.resolve(process.argv[4]);
const digest = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
async function main() {
  if (fs.existsSync(output) || fs.existsSync(path.join(root, '.env'))) throw new Error('Unsafe evidence target');
  const manifest = JSON.parse(fs.readFileSync(manifestPath));
  if (manifest.source_commit !== '3199525bd11e7ea78de1c20217bb0b2ebab44420') throw new Error('Wrong source');
  for (const item of [...manifest.source_files, ...manifest.compiled_files])
    if (digest(path.join(root, item.path)) !== item.sha256) throw new Error(`Changed source: ${item.path}`);
  const req = createRequire(path.join(root, 'package.json'));
  req('@nestjs/common').Logger.overrideLogger(false);
  const b = createRequire(req.resolve('mongoose'))('bson');
  const { DocumentPipelinePublisher } = require(path.join(root, 'dist/mq/document-pipeline.publisher.js'));
  const encoderFile = path.join(path.dirname(req.resolve('amqp-connection-manager')), 'ChannelWrapper.js');
  const Encoder = require(encoderFile).default;
  const document = { id: '8100000000000000123', title: 'Synthetic length', status: 1,
    publishTime: new Date('2026-12-01T00:00:00.123Z') };
  const cases = [
    ['code', new b.Code('1001')], ['binary', new b.Binary(Buffer.from('1001'))],
    ['objectid', new b.ObjectId('000000000000000000001001')],
    ['objectid-nonnumeric', new b.ObjectId('abcdefabcdefabcdefabcdef')],
    ['decimal', b.Decimal128.fromString('1001')], ['date', new Date(1001)],
    ['date-small', new Date(999)], ['long', b.Long.fromString('9007199254740993')],
    ['timestamp', b.Timestamp.fromBits(7,123)], ['regex', /1001/],
    ['minkey', new b.MinKey()], ['maxkey', new b.MaxKey()],
    ['array-code', [new b.Code('1001')]], ['array-binary', [new b.Binary(Buffer.from('1001'))]],
    ['array-date', [new Date(1001)]], ['array-objectid', [new b.ObjectId('000000000000000000001001')]],
    ['array-nested', [[new b.Binary(Buffer.from('1001'))]]],
    ['shadowed-toString', { toString: '1001' }],
  ];
  const observations = [];
  for (const [name, length] of cases) {
    const content = { length }, calls = [];
    const rabbit = { publish: async (exchange, routingKey, payload) => {
      const bytes = Encoder.prototype._getEncodedMessage.call({ _json: true }, payload);
      calls.push({ exchange, routingKey, bodyHex: bytes.toString('hex') }); return true;
    } };
    let outcome;
    try { await new DocumentPipelinePublisher(rabbit).afterPublish(document, content); outcome = { ok: true }; }
    catch (error) { outcome = { ok: false, errorName: error.name, message: error.message }; }
    observations.push({ name, document, input: { kind: 'ejson', value: b.EJSON.stringify(content, { relaxed: false }) }, calls, ...outcome });
  }
  const record = { sourceCommit: manifest.source_commit, kind: 'fixed-v4-bson-length-comparison',
    node: process.version, buildManifestSha256: digest(manifestPath), recipeSha256: digest(__filename),
    channelEncoderSha256: digest(encoderFile), observations };
  fs.writeFileSync(output, JSON.stringify(record,null,2)+'\n', {flag:'wx'});
  console.log(JSON.stringify(observations.map(({name,ok,calls,message})=>({name,ok,calls:calls.length,message}))));
}
main().catch(error=>{console.error(error);process.exitCode=1});
