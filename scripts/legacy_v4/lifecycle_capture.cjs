'use strict';

// Instrument the fixed original hooks in the probe process only; no source/dist edits.
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');

const [exportArg, manifestArg, outputArg] = process.argv.slice(2);
if (!exportArg || !manifestArg || !outputArg) throw new Error('export manifest output required');
const exported = path.resolve(exportArg);
const manifestPath = path.resolve(manifestArg);
const output = path.resolve(outputArg);
const digest = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
if (manifest.source_commit !== '3199525bd11e7ea78de1c20217bb0b2ebab44420') throw new Error('wrong source');
for (const item of [...manifest.source_files, ...manifest.compiled_files]) {
  if (digest(fs.readFileSync(path.join(exported, item.path))) !== item.sha256) throw new Error(item.path);
}
if (fs.existsSync(path.join(exported, '.env'))) throw new Error('implicit .env is forbidden');
const requireOriginal = createRequire(path.join(exported, 'package.json'));
const { NestFactory } = requireOriginal('@nestjs/core');
const { AppModule } = requireOriginal('./dist/app.module');
const { VectorIndexService } = requireOriginal('./dist/pipeline/vector-index.service');
const { SearchIndexService } = requireOriginal('./dist/pipeline/search-index.service');
const { RabbitMqService } = requireOriginal('./dist/mq/rabbitmq.service');
const { RustfsService } = requireOriginal('./dist/storage/rustfs.service');

async function scenario(name, failPath, enabled = true) {
  const events = [];
  const requests = [];
  const server = http.createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    const body = Buffer.concat(chunks);
    requests.push({ method: request.method, path: request.url, body: body.toString('utf8'), sha256: digest(body) });
    response.setHeader('x-elastic-product', 'Elasticsearch');
    response.setHeader('content-type', 'application/json');
    if (request.url === failPath) {
      response.writeHead(500);
      response.end(JSON.stringify({ error: { type: 'synthetic_lifecycle_error', reason: name }, status: 500 }));
    } else if (request.method === 'HEAD') {
      response.writeHead(200);
      response.end();
    } else if (request.url.startsWith('/_cluster/health')) {
      response.end(JSON.stringify({ status: 'yellow' }));
    } else {
      response.end(JSON.stringify({ acknowledged: true, deleted: 1, result: 'created' }));
    }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  process.env.ELASTICSEARCH_NODE = `http://127.0.0.1:${server.address().port}`;
  process.env.ELASTICSEARCH_ENABLED = enabled ? 'true' : 'false';
  process.env.RABBITMQ_ENABLED = 'false';
  process.env.RUSTFS_ENABLED = 'false';
  const originals = [];
  for (const [label, cls] of [['rabbit', RabbitMqService], ['storage', RustfsService], ['vector', VectorIndexService], ['search', SearchIndexService]]) {
    for (const hook of ['onModuleInit', 'onModuleDestroy']) {
      const original = cls.prototype[hook];
      if (typeof original !== 'function') continue;
      originals.push([cls.prototype, hook, original]);
      cls.prototype[hook] = async function (...args) {
        events.push(`${label}.${hook}.start`);
        try {
          const value = await original.apply(this, args);
          events.push(`${label}.${hook}.end`);
          return value;
        } catch (error) {
          events.push(`${label}.${hook}.throw:${error.constructor.name}`);
          throw error;
        }
      };
    }
  }
  const register = RabbitMqService.prototype.registerHandler;
  RabbitMqService.prototype.registerHandler = function (queue, handler) {
    events.push(`register:${queue}`);
    return register.call(this, queue, handler);
  };
  let app;
  let available;
  try {
    app = await NestFactory.create(AppModule, { logger: false, abortOnError: false });
    events.push('app.created');
    await app.init();
    events.push('app.ready');
    const vector = app.get(VectorIndexService);
    const search = app.get(SearchIndexService);
    available = { vector: vector.es !== null, search: search.es !== null };
    await vector.deleteByDocId(`v4-lifecycle-${name}`);
    await search.indexDocument({ id: `v4-lifecycle-${name}`, title: name });
    events.push('operations.done');
    await app.close();
    events.push('app.closed');
    app = undefined;
  } finally {
    if (app) await app.close();
    for (const [prototype, hook, original] of originals) prototype[hook] = original;
    RabbitMqService.prototype.registerHandler = register;
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  }
  return { name, enabled, fail_path: failPath, available, events, requests };
}

async function main() {
  const scenarios = [];
  for (const input of [['both-ready', null], ['vector-unavailable', '/kh_chunk'], ['search-unavailable', '/kh_document'], ['disabled', null, false]]) {
    scenarios.push(await scenario(...input));
  }
  for (const item of manifest.source_files.concat(manifest.compiled_files)) {
    if (digest(fs.readFileSync(path.join(exported, item.path))) !== item.sha256) throw new Error('changed: ' + item.path);
  }
  fs.mkdirSync(path.dirname(output), { recursive: true });
  const result = { source_commit: manifest.source_commit, source_build_manifest_sha256: digest(fs.readFileSync(manifestPath)), recipe_sha256: digest(fs.readFileSync(__filename)), scope: 'Real Nest AppModule hooks, real PostgreSQL/MongoDB, controlled Elasticsearch HTTP; RabbitMQ/RustFS disabled. Hook wrappers only record and delegate original methods.', scenarios };
  fs.writeFileSync(output, JSON.stringify(result, null, 2) + '\n');
  console.log(JSON.stringify({ output, scenarios: scenarios.length, source_unchanged: true }));
}
main().then(() => process.exit(0), error => { console.error(error); process.exit(1); });
