'use strict';
// Original callback and JSON encoder observations; transport is recorded, never emulated as success.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const { EventEmitter } = require('node:events');
const hash = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const encode = value => JSON.stringify(value, null, 2) + '\n';
function tagged(value) {
  if (value === undefined) return { $js: 'undefined' };
  if (typeof value === 'number' && !Number.isFinite(value)) return { $js: String(value) };
  if (Array.isArray(value)) return value.map(tagged);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, tagged(v)]));
  return value;
}

async function main() {
  const root = path.resolve(process.argv[2]);
  const output = path.resolve(process.argv[3]);
  if (fs.existsSync(path.join(output, 'messages.json'))) throw new Error('Refusing to overwrite evidence');
  const req = createRequire(path.join(root, 'package.json'));
  req('reflect-metadata');
  req('@nestjs/common').Logger.overrideLogger(false);
  const { DocumentPipelineConsumer } = req('./dist/mq/document-pipeline.consumer.js');
  const { DocumentPipelinePublisher } = req('./dist/mq/document-pipeline.publisher.js');
  const { default: ChannelWrapper } = req(path.join(path.dirname(req.resolve('amqp-connection-manager')), 'ChannelWrapper.js'));
  const inputs = [];
  function add(id, body) { inputs.push({ id, bodyHex: Buffer.from(body).toString('hex') }); }
  for (const [id, body] of [
    ['normal', '{"taskId":"synthetic","type":"BY_DOC_IDS","documentIds":["42","42"]}'],
    ['unknown', '{"type":"other","documentIds":["42"]}'], ['missing', '{}'],
    ['null', 'null'], ['false', 'false'], ['true', 'true'], ['zero', '0'],
    ['number', '42'], ['big-number', '9007199254740993'], ['string', '"hello"'],
    ['array', '[]'], ['nonempty-array', '[1,"two"]'], ['empty', ''], ['space', '  '],
    ['broken', '{'], ['trailing-comma', '{"type":"BY_DOC_IDS",}'], ['nan', 'NaN'],
    ['infinity', 'Infinity'], ['negative-infinity', '-Infinity'], ['bom', '\ufeff{}'],
    ['duplicate-key', '{"type":"bad","type":"BY_DOC_IDS","documentIds":[]}'],
    ['null-fields', '{"type":null,"taskId":null,"documentIds":null}'],
    ['string-ids', '{"type":"BY_DOC_IDS","documentIds":"42"}'],
    ['object-ids', '{"type":"BY_DOC_IDS","documentIds":{"length":1,"0":"42"}}'],
    ['mixed-ids', '{"type":"BY_DOC_IDS","documentIds":[0,42,false,true,null,{},[]]}'],
    ['overflow-number', '{"type":"BY_DOC_IDS","documentIds":[1e309,9007199254740993,-0]}'],
    ['unicode', '{"type":"BY_DOC_IDS","taskId":"中文😀","documentIds":["\\ud800"]}'],
    ['prototype-keys', '{"__proto__":{"type":"BY_DOC_IDS"},"constructor":1}'],
  ]) add(id, body);
  add('replacement-inside-string', Buffer.concat([Buffer.from('{"type":"'), Buffer.from([0xff, 0xe2, 0x82]), Buffer.from('","documentIds":[]}')]));
  add('replacement-outside-string', Buffer.from([0xff]));
  const observations = [];
  for (const input of inputs) {
    let callback;
    const registrations = [];
    const calls = [];
    const rabbit = { registerHandler(queue, handler) { registrations.push(queue); callback = handler; } };
    const orchestrator = { async handleRagReindex(...args) { calls.push(tagged(args)); } };
    new DocumentPipelineConsumer(rabbit, orchestrator);
    try {
      await callback({ content: Buffer.from(input.bodyHex, 'hex') });
      observations.push({ ...input, ok: true, registrations, calls });
    } catch (error) {
      observations.push({ ...input, ok: false, registrations, calls, error: { name: error.name, message: error.message } });
    }
  }
  const publisher = [];
  for (const ok of [true, false]) {
    const calls = [];
    const rabbit = { async publish(...args) { calls.push(args); return ok; } };
    const result = await new DocumentPipelinePublisher(rabbit).afterPublish({ id: '18446744073709551615' });
    publisher.push({ transportResult: ok, calls, result: tagged(result) });
  }
  const encoder = new ChannelWrapper(new EventEmitter(), { json: true });
  const values = [null, false, true, 0, -0, 1.0, 1e-7, 1e-6, 1e20, 1e21, NaN, Infinity,
    '中文😀\ud800\udfff\u2028', { b: 1, '10': 2, '2': 3, a: NaN }, [NaN, -0, 'text']];
  const encoded = values.map(value => ({ value: tagged(value), bodyHex: encoder._getEncodedMessage(value).toString('hex') }));
  fs.mkdirSync(output, { recursive: true });
  const bytes = encode({ observations, publisher, encoded });
  fs.writeFileSync(path.join(output, 'messages.json'), bytes);
  const sourceFiles = ['src/mq/document-pipeline.consumer.ts', 'src/mq/document-pipeline.publisher.ts', 'src/mq/rabbitmq.service.ts', 'dist/mq/document-pipeline.consumer.js', 'dist/mq/document-pipeline.publisher.js'];
  fs.writeFileSync(path.join(output, 'messages-manifest.json'), encode({
    sourceSha: '96707be645ed649dbf306b2c8585016dbb4f7ebc', node: process.version,
    files: sourceFiles.map(file => ({ file, sha256: hash(fs.readFileSync(path.join(root, file))) })),
    scriptSha256: hash(fs.readFileSync(__filename)), evidenceSha256: hash(bytes),
    boundary: 'Original consumer/publisher methods with recording DI; original ChannelWrapper JSON encoding. No broker behavior inferred.',
  }));
  console.log(JSON.stringify({ messages: observations.length, errors: observations.filter(x => !x.ok).length, publisher: publisher.length, encoded: encoded.length }));
}
main().catch(error => { console.error(error); process.exitCode = 1; });
