'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const { AmqpProbeProxy } = require('./mq_proxy.cjs');
const hash = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
async function main() {
  const root = path.resolve(process.argv[2]), output = path.resolve(process.argv[3]);
  if (fs.existsSync(path.join(output, 'heartbeat.json'))) throw new Error('Refusing to overwrite evidence');
  const req = createRequire(path.join(root, 'package.json'));
  req('reflect-metadata'); req('@nestjs/common').Logger.overrideLogger(false);
  const { ConfigService } = req('@nestjs/config');
  const { RabbitMqService } = req('./dist/mq/rabbitmq.service.js');
  const user = process.env.KH_MQ_MANAGEMENT_USER, password = process.env.KH_MQ_MANAGEMENT_PASSWORD;
  if (!user || !password) throw new Error('Supply synthetic broker credentials');
  const records = [];
  for (const heartbeat of ['0', '7', '120', '', '7.9', '7suffix', 'bogus', '-1']) {
    const proxy = new AmqpProbeProxy(Number(process.env.KH_MQ_PORT || 55672));
    const port = await proxy.start();
    const url = `amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@127.0.0.1:${port}/mq-probe-original?heartbeat=${encodeURIComponent(heartbeat)}`;
    const service = new RabbitMqService(new ConfigService({ RABBITMQ_URL: url, RABBITMQ_CONNECT_TIMEOUT_MS: '500' }));
    const record = { heartbeat };
    try { await service.onModuleInit(); record.initialized = true; }
    catch (error) { record.initialized = false; record.errorName = error.name; }
    finally {
      record.negotiated = proxy.methods.filter(x => x.classId === 10 && x.methodId === 31).map(x => x.heartbeat);
      await service.onModuleDestroy().catch(() => {});
      await proxy.close();
    }
    records.push(record);
  }
  fs.mkdirSync(output, { recursive: true });
  const bytes = JSON.stringify(records, null, 2) + '\n';
  fs.writeFileSync(path.join(output, 'heartbeat.json'), bytes);
  const amqpRoot = path.dirname(req.resolve('amqplib'));
  fs.writeFileSync(path.join(output, 'heartbeat-manifest.json'), JSON.stringify({
    sourceSha: '96707be645ed649dbf306b2c8585016dbb4f7ebc', node: process.version,
    compiledSha256: hash(fs.readFileSync(path.join(root, 'dist/mq/rabbitmq.service.js'))),
    scripts: [__filename, path.join(__dirname, 'mq_proxy.cjs')].map(file => ({file:path.basename(file), sha256:hash(fs.readFileSync(file))})),
    dependencies: ['lib/connect.js', 'lib/connection.js'].map(file => ({ file:`amqplib/${file}`, sha256:hash(fs.readFileSync(path.join(amqpRoot,file))) })),
    evidenceSha256: hash(bytes), boundary: 'Unmodified original service and real RabbitMQ; proxy only records tune-ok, never credentials.',
  }, null, 2) + '\n');
  console.log(JSON.stringify(records));
}
main().then(() => process.exit(0), error => { console.error(error); process.exit(1); });
