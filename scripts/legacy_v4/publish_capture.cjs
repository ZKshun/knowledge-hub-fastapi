/* Fixed v4 publisher + RabbitMqService + actual ChannelWrapper JSON encoder.
 * The confirm-channel boundary is controlled; this is not a real broker capture.
 */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const SOURCE = '3199525bd11e7ea78de1c20217bb0b2ebab44420';
const root = path.resolve(process.argv[2]);
const manifestPath = path.resolve(process.argv[3]);
const outputPath = path.resolve(process.argv[4]);
const hash = data => crypto.createHash('sha256').update(data).digest('hex');
const fileHash = name => hash(fs.readFileSync(name));
function verify() {
  if (fs.existsSync(outputPath)) throw new Error('Use a new evidence output path');
  if (fs.existsSync(path.join(root, '.env'))) throw new Error('Unexpected .env in source export');
  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  if (manifest.source_commit !== SOURCE) throw new Error('Wrong v4 source commit');
  const entries = manifest.compiled_files;
  if (!Array.isArray(entries) || !entries.length) throw new Error('Missing compiled tree binding');
  const actual = fs.readdirSync(path.join(root, 'dist'), { recursive: true, withFileTypes: true })
    .filter(item => item.isFile()).map(item => path.relative(root,
      path.join(item.parentPath, item.name)).split(path.sep).join('/')).sort();
  if (JSON.stringify(actual) !== JSON.stringify(entries.map(item => item.path).sort()))
    throw new Error('Compiled tree has missing or extra files');
  for (const item of [...manifest.source_files, ...entries]) {
    const target = path.resolve(root, item.path);
    if (!target.startsWith(root + path.sep) || fileHash(target) !== item.sha256)
      throw new Error(`Build binding failed: ${item.path}`);
  }
  const source = fs.readFileSync(path.join(root, 'src/mq/document-pipeline.publisher.ts'));
  if (hash(Buffer.from(source.toString('utf8').replace(/\r\n/g, '\n'))) !==
      '3e628385b30c40fd68a77d94e16ce5f872896291cf70bd21c98e6247fa000f4b')
    throw new Error('Publisher is not fixed v4 Git source');
  if (process.version !== 'v' + manifest.node) throw new Error('Node differs from fixed build');
  return { buildManifestSha256: fileHash(manifestPath),
    publisherSourceSha256: hash(source),
    publisherGitBlobSha256: '3e628385b30c40fd68a77d94e16ce5f872896291cf70bd21c98e6247fa000f4b',
    sourceDerivation: 'UTF8 CRLF-to-LF must equal fixed Git blob',
    publisherCompiledSha256: fileHash(path.join(root, 'dist/mq/document-pipeline.publisher.js')) };
}
const tick = () => new Promise(resolve => setImmediate(resolve));
const fixedDocument = () => ({ id: '8100000000000000123', title: 'Synthetic v4 文档',
  summary: 'summary', categoryId: '101', teamId: '202', authorId: '303', tags: 'one,two',
  status: 1, isPublic: false, viewCount: 11, likeCount: 12, commentCount: 13,
  favouriteCount: 14, wordCount: 15, deleted: false,
  publishTime: new Date('2026-12-01T00:00:00.123Z'),
  createdAt: new Date('2024-01-02T03:04:05.678Z'), updatedAt: new Date('2026-12-01T00:00:00.456Z') });

async function main() {
  const binding = verify();
  const req = createRequire(path.join(root, 'package.json'));
  req('@nestjs/common').Logger.overrideLogger(false);
  const { DocumentPipelinePublisher } = require(path.join(root, 'dist/mq/document-pipeline.publisher.js'));
  const { RabbitMqService } = require(path.join(root, 'dist/mq/rabbitmq.service.js'));
  const mongooseReq = createRequire(req.resolve('mongoose'));
  const bson = mongooseReq('bson');
  const managerEntry = req.resolve('amqp-connection-manager');
  const encoderFile = path.join(path.dirname(managerEntry), 'ChannelWrapper.js');
  const ChannelWrapper = require(encoderFile).default;
  const encode = value => ChannelWrapper.prototype._getEncodedMessage.call({ _json: true }, value);
  const observations = [];
  const cases = [
    ['normal', 'body'], ['empty', ''], ['spaces', ' \n\t'], ['null', null], ['undefined', undefined],
    ['false', false], ['true', true], ['zero', 0], ['negative-zero', -0], ['nan', NaN],
    ['infinity', Infinity], ['number', 12.5], ['empty-list', []], ['empty-object', {}],
    ['nested', { a: [1, null, false] }], ['ascii-999', 'x'.repeat(999)],
    ['ascii-1000', 'x'.repeat(1000)], ['ascii-1001', 'x'.repeat(1001)],
    ['surrogate-edge', 'x'.repeat(999) + '🧠'], ['astral-501', '🧠'.repeat(501)],
    ['array-1000', Array(1000).fill(1)], ['array-1001', Array(1001).fill(1)],
    ['length-object', { length: 1001 }], ['length-string', { length: '1001' }],
    ['length-null', { length: null }], ['length-array', { length: [1001] }],
    ['bson-code-empty', new bson.Code('')], ['bson-code-long', new bson.Code('x'.repeat(1001))],
    ['bson-code-scope', new bson.Code('synthetic', { n: NaN })],
    ['bson-binary', new bson.Binary(Buffer.from('abc'))],
    ['bson-binary-long', new bson.Binary(Buffer.alloc(1100, 65))],
    ['bson-objectid', new bson.ObjectId('000000000000000000000001')],
    ['bson-decimal', bson.Decimal128.fromString('1.25')],
    ['bson-long', bson.Long.fromString('9007199254740993')],
    ['bson-date', new Date('2024-01-02T03:04:05.678Z')],
    ['bson-date-large', new Date(253402300800000)], ['bson-date-invalid', new Date(8640000000000001)],
    ['bson-regex', new RegExp('synthetic', 'im')],
    ['bson-timestamp', bson.Timestamp.fromBits(7, 123)],
    ['bson-minkey', new bson.MinKey()], ['bson-maxkey', new bson.MaxKey()],
    ['bson-dbref', new bson.DBRef('synthetic', new bson.ObjectId('000000000000000000000002'), 'example')],
  ];
  function rabbitFor(calls, events, gate) {
    const rabbit = new RabbitMqService({ get: (key, fallback) => fallback });
    rabbit.channel = { publish: async (exchange, routingKey, payload, options) => {
      events.push(`enter:${routingKey}`);
      const bytes = encode(payload);
      calls.push({ exchange, routingKey, bodyHex: bytes.toString('hex'), options });
      events.push(`encoded:${routingKey}`);
      if (gate) await gate(routingKey);
      events.push(`confirmed:${routingKey}`);
      return true;
    } };
    return rabbit;
  }
  for (const [name, content] of cases) {
    const calls = [], events = [], document = fixedDocument();
    const publisher = new DocumentPipelinePublisher(rabbitFor(calls, events));
    let outcome;
    try { await publisher.afterPublish(document, content); outcome = { ok: true }; }
    catch (error) { outcome = { ok: false, errorName: error.name, message: error.message }; }
    await tick();
    let input;
    if (content === undefined) input = { kind: 'undefined' };
    else if (content instanceof Date && Number.isNaN(content.getTime())) input = { kind: 'invalid-date' };
    else input = { kind: 'ejson', value: bson.EJSON.stringify(content, { relaxed: false }) };
    observations.push({ name, input, document: fixedDocument(), calls, events, ...outcome });
  }
  for (const [name, changes] of [
    ['missing-fields', {}], ['null-dates', { ...fixedDocument(), publishTime: null, createdAt: null, updatedAt: null }],
    ['bad-date-string', { ...fixedDocument(), publishTime: '2024-01-02' }],
    ['bad-date-zero', { ...fixedDocument(), publishTime: 0 }],
    ['invalid-date-metadata', { ...fixedDocument(), publishTime: new Date(NaN) }],
  ]) {
    const calls = [], events = [];
    let outcome;
    try { await new DocumentPipelinePublisher(rabbitFor(calls, events)).afterPublish(changes, 'body'); outcome = { ok: true }; }
    catch (error) { outcome = { ok: false, errorName: error.name, message: error.message }; }
    await tick();
    observations.push({ name, input: { kind: 'metadata', changes }, calls, events, ...outcome });
  }
  const concurrency = [];
  for (const mode of ['both-held', 'search-build-error', 'rag-reject-search-held', 'delete-held']) {
    const calls = [], events = [];
    let release;
    const held = new Promise(resolve => { release = resolve; });
    const rabbit = rabbitFor(calls, events, async key => {
      if (mode === 'rag-reject-search-held' && key.startsWith('rag.')) throw new Error('synthetic-confirm-rejection');
      await held;
    });
    const publisher = new DocumentPipelinePublisher(rabbit);
    const operation = mode === 'delete-held' ? publisher.afterUnpublish('000101')
      : publisher.afterPublish(fixedDocument(), mode === 'search-build-error' ? Array(1001).fill(1) : 'body');
    let outcome = null;
    const pending = operation.then(() => { outcome = { ok: true }; events.push('resolved'); },
      error => { outcome = { ok: false, errorName: error.name, message: error.message }; events.push('rejected'); });
    await tick();
    const beforeRelease = { outcome, events: [...events], callCount: calls.length };
    events.push('release'); release(); await pending; await tick();
    concurrency.push({ mode, beforeRelease, outcome, events, calls });
  }
  const record = { sourceCommit: SOURCE, kind: 'fixed-v4-publisher-controlled-confirm-channel',
    node: process.version, recipeSha256: fileHash(__filename), ...binding,
    channelEncoderSha256: fileHash(encoderFile), observations, concurrency };
  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  fs.writeFileSync(outputPath, JSON.stringify(record, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify({ observations: observations.length, concurrency: concurrency.length, outputPath }));
}
main().catch(error => { console.error(error); process.exitCode = 1; });
