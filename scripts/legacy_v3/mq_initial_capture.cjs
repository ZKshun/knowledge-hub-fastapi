'use strict';
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const { AmqpProbeProxy } = require('./mq_proxy.cjs');
const hash = value => crypto.createHash('sha256').update(value).digest('hex');
async function main() {
  const root = path.resolve(process.argv[2]), output = path.resolve(process.argv[3]);
  if (fs.existsSync(path.join(output, 'initial.json'))) throw new Error('Refusing to overwrite evidence');
  const req = createRequire(path.join(root, 'package.json'));
  req('reflect-metadata'); req('@nestjs/common').Logger.overrideLogger(false);
  const { ConfigService } = req('@nestjs/config');
  const { RabbitMqService } = req('./dist/mq/rabbitmq.service.js');
  const user = process.env.KH_MQ_MANAGEMENT_USER, password = process.env.KH_MQ_MANAGEMENT_PASSWORD;
  if (!user || !password) throw new Error('Supply synthetic broker credentials');
  const observations = [];
  for (const recover of [true, false]) {
    const proxy = new AmqpProbeProxy(Number(process.env.KH_MQ_PORT || 55672));
    const forwardPort = await proxy.start();
    const attempts = [], sockets = new Set();
    const started = performance.now();
    const gate = net.createServer(socket => {
      sockets.add(socket); socket.on('error', () => {}); socket.on('close', () => sockets.delete(socket));
      attempts.push(Math.round(performance.now() - started));
      if (!recover || attempts.length === 1) return socket.destroy();
      const upstream = net.connect({ host: '127.0.0.1', port: forwardPort });
      upstream.on('error', () => socket.destroy()); socket.on('close', () => upstream.destroy());
      socket.pipe(upstream).pipe(socket);
    });
    await new Promise(resolve => gate.listen(0, '127.0.0.1', resolve));
    const url = `amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@127.0.0.1:${gate.address().port}/mq-probe-original`;
    const service = new RabbitMqService(new ConfigService({ RABBITMQ_URL: url, RABBITMQ_CONNECT_TIMEOUT_MS: recover ? '6500' : '5400' }));
    const record = { recover, attempts };
    try {
      await service.onModuleInit();
      record.initialized = true;
      record.elapsedMs = Math.round(performance.now() - started);
      proxy.holdConfirms = true;
      const pending = service.publish('rag.reindex.exchange', 'unroutable', { id: 'close-confirm' });
      while (!proxy.held.length) await new Promise(resolve => setTimeout(resolve, 10));
      await service.onModuleDestroy();
      record.closeUnconfirmed = await pending;
    } catch (error) {
      record.initialized = false;
      record.elapsedMs = Math.round(performance.now() - started);
      record.errorName = error.name;
    } finally {
      await service.onModuleDestroy().catch(() => {});
      for (const socket of sockets) socket.destroy();
      await new Promise(resolve => gate.close(resolve));
      await proxy.close();
    }
    observations.push(record);
  }
  fs.mkdirSync(output, { recursive: true });
  const bytes = JSON.stringify(observations, null, 2) + '\n';
  fs.writeFileSync(path.join(output, 'initial.json'), bytes);
  fs.writeFileSync(path.join(output, 'initial-manifest.json'), JSON.stringify({
    sourceSha: '96707be645ed649dbf306b2c8585016dbb4f7ebc', node: process.version,
    compiledSha256: hash(fs.readFileSync(path.join(root, 'dist/mq/rabbitmq.service.js'))),
    scriptSha256: hash(fs.readFileSync(__filename)), evidenceSha256: hash(bytes),
    boundary: 'Original service; loopback TCP gate rejects the first or every own connection, then forwards to the dedicated real broker vhost.',
  }, null, 2) + '\n');
  console.log(JSON.stringify(observations));
}
main().then(() => process.exit(0), error => { console.error(error); process.exit(1); });
