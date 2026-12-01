/* Fixed original SDK, real loopback HTTP; only diagnostic timeout is scaled. */
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const legacy = path.resolve(process.argv[2]);
const output = path.resolve(process.argv[3]);
const req = createRequire(path.join(legacy, 'package.json'));
const elastic = req('@elastic/elasticsearch');
const transportReq = createRequire(req.resolve('@elastic/elasticsearch'));
const transportRoot = path.join(path.dirname(transportReq.resolve('@elastic/transport')), 'lib');
const digest = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
async function run(mode) {
  let attempts = 0, active = 0, maximum = 0;
  const server = http.createServer((request, response) => {
    attempts++; active++; maximum = Math.max(maximum, active);
    response.on('close', () => { active--; });
    response.setHeader('x-elastic-product', 'Elasticsearch');
    response.setHeader('content-type', 'application/json');
    response.flushHeaders();
    if (mode === 'first-body-stall' && attempts === 1) { response.write('{"status":'); return; }
    if (mode === 'streaming-body') {
      response.write('{"status":"green","padding":"');
      let count = 0;
      const timer = setInterval(() => {
        if (count++ === 6) { clearInterval(timer); response.end('"}'); }
        else response.write('a');
      }, 30);
      response.on('close', () => clearInterval(timer));
    } else if (mode === 'parallel-connections') {
      setTimeout(() => response.end('{"status":"green"}'), 150);
    } else response.end('{"status":"green"}');
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const options = { node: `http://127.0.0.1:${server.address().port}` };
  if (mode !== 'parallel-connections') options.requestTimeout = 80;
  const client = new elastic.Client(options);
  let result; const start = performance.now();
  try {
    const values = mode === 'parallel-connections'
      ? await Promise.all(Array.from({ length: 16 }, () => client.cluster.health()))
      : [await client.cluster.health()];
    result = { ok: true, values };
  } catch (error) { result = { ok: false, name: error.name, message: error.message }; }
  finally { await client.close(); server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); }
  return { mode, timeoutMs: options.requestTimeout ?? 600000, attempts, maximumConcurrent: maximum,
    elapsedMs: performance.now() - start, ...result };
}
(async () => {
  if (fs.existsSync(output)) throw new Error('Output already exists');
  const results = [];
  for (const mode of ['streaming-body', 'first-body-stall', 'parallel-connections']) results.push(await run(mode));
  const record = { kind: 'observed-original-es-timeout-shapes-and-connections',
    sourceCommit: '96707be645ed649dbf306b2c8585016dbb4f7ebc', node: process.version,
    recipeSha256: digest(__filename), sourceFiles: {
      '@elastic/elasticsearch/lib/client.js': digest(path.join(path.dirname(req.resolve('@elastic/elasticsearch')), 'lib/client.js')),
      '@elastic/transport/lib/connection/UndiciConnection.js': digest(path.join(transportRoot, 'connection/UndiciConnection.js')),
      '@elastic/transport/lib/Transport.js': digest(path.join(transportRoot, 'Transport.js')),
    }, results };
  fs.writeFileSync(output, JSON.stringify(record, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify(results.map(({ mode, ok, attempts, maximumConcurrent }) => ({ mode, ok, attempts, maximumConcurrent }))));
})().catch(error => { console.error(error); process.exitCode = 1; });
