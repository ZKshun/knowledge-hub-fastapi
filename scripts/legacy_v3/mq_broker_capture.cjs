'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const { AmqpProbeProxy } = require('./mq_proxy.cjs');
const hash = data => crypto.createHash('sha256').update(data).digest('hex');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const EXCHANGE = 'rag.reindex.exchange', QUEUE = 'kh.rag.reindex.queue', ROUTE = 'rag.reindex.by_ids';
async function until(predicate, timeout = 9000) {
  const deadline = performance.now() + timeout;
  while (!predicate()) { if (performance.now() > deadline) throw new Error('Probe event deadline exceeded'); await sleep(10); }
}
async function outcome(promise, ms = 200) {
  return Promise.race([promise.then(value => ({ settled: true, value }), error => ({ settled: true, error: error.message })), sleep(ms).then(() => ({ settled: false }))]);
}
async function main() {
  const root = path.resolve(process.argv[2]), destination = path.resolve(process.argv[3]);
  if (fs.existsSync(path.join(destination, 'broker.json'))) throw new Error('Refusing to overwrite evidence');
  const source = fs.readFileSync(path.join(root, 'src/mq/rabbitmq.service.ts'));
  if (hash(source.toString('utf8').replace(/\r\n/g, '\n')) !== 'ed176ceebbea70e321a149dee565add59ab04b8fd29fe83d4c05993321b071ce') throw new Error('Source mismatch');
  const management = new URL(process.env.KH_MQ_MANAGEMENT_URL || 'http://127.0.0.1:55673');
  if (management.hostname !== '127.0.0.1') throw new Error('Only isolated loopback broker is permitted');
  const user = process.env.KH_MQ_MANAGEMENT_USER, password = process.env.KH_MQ_MANAGEMENT_PASSWORD;
  if (!user || !password) throw new Error('Supply synthetic broker credentials via environment');
  const vhost = 'mq-probe-original';
  const auth = 'Basic ' + Buffer.from(`${user}:${password}`).toString('base64');
  for (const [url, body] of [[`/api/vhosts/${vhost}`, {}], [`/api/permissions/${vhost}/${encodeURIComponent(user)}`, { configure: '.*', write: '.*', read: '.*' }]]) {
    const response = await fetch(new URL(url, management), { method: 'PUT', headers: { authorization: auth, 'content-type': 'application/json' }, body: JSON.stringify(body) });
    if (!response.ok) throw new Error(`Probe setup failed: ${response.status}`);
  }
  const req = createRequire(path.join(root, 'package.json'));
  req('reflect-metadata');
  req('@nestjs/common').Logger.overrideLogger(false);
  const { ConfigService } = req('@nestjs/config');
  const { RabbitMqService } = req('./dist/mq/rabbitmq.service.js');
  const amqp = req('amqplib');
  const proxy = new AmqpProbeProxy(Number(process.env.KH_MQ_PORT || 55672));
  const proxyPort = await proxy.start();
  const url = `amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@127.0.0.1:${proxyPort}/${vhost}`;
  const control = await amqp.connect(`amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@127.0.0.1:${process.env.KH_MQ_PORT || 55672}/${vhost}`);
  const channel = await control.createChannel();
  const services = [];
  function service(config = {}) {
    const value = new RabbitMqService(new ConfigService({ RABBITMQ_URL: url, RABBITMQ_CONNECT_TIMEOUT_MS: '2000', ...config }));
    services.push(value);
    return value;
  }
  async function drain() {
    const messages = [];
    for (;;) {
      const message = await channel.get(QUEUE, { noAck: true });
      if (!message) return messages;
      messages.push({ bodyHex: message.content.toString('hex'), properties: message.properties, redelivered: message.fields.redelivered });
    }
  }
  const result = {};
  try {
    const disabled = service({ RABBITMQ_ENABLED: 'false' });
    await disabled.onModuleInit();
    result.disabled = { enabled: disabled.isEnabled, published: await disabled.publish(EXCHANGE, ROUTE, { id: 0 }) };
    const rabbit = service();
    result.beforeInitialize = await rabbit.publish(EXCHANGE, ROUTE, { id: 0 });
    await rabbit.onModuleInit();
    await channel.purgeQueue(QUEUE);
    result.basic = { published: await rabbit.publish(EXCHANGE, ROUTE, { taskId: 'synthetic', type: 'BY_DOC_IDS', documentIds: ['42'] }), messages: await drain() };
    result.unroutable = { published: await rabbit.publish(EXCHANGE, 'unroutable', {}), messages: await drain() };
    await channel.assertQueue('probe.reject', { durable: false, arguments: { 'x-max-length': 0, 'x-overflow': 'reject-publish' } });
    await channel.bindQueue('probe.reject', EXCHANGE, 'probe.reject');
    result.brokerNack = await rabbit.publish(EXCHANGE, 'probe.reject', {});
    proxy.holdConfirms = true;
    const delayed = rabbit.publish(EXCHANGE, ROUTE, { id: 'confirm-held' });
    await until(() => proxy.held.length > 0);
    result.confirm = { beforeRelease: await outcome(delayed) };
    proxy.releaseConfirms();
    result.confirm.afterRelease = await delayed;
    await drain();
    proxy.holdConfirms = true;
    const resend = rabbit.publish(EXCHANGE, ROUTE, { id: 'unconfirmed' });
    await until(() => proxy.held.length > 0);
    let disconnected = false;
    rabbit.connection.once('disconnect', () => { disconnected = true; });
    proxy.disconnect();
    await until(() => disconnected);
    proxy.holdConfirms = false;
    const start = performance.now();
    const queued = rabbit.publish(EXCHANGE, ROUTE, { id: 'offline' });
    result.reconnect = { beforeReconnect: await outcome(queued), unconfirmedBeforeReconnect: await outcome(resend) };
    result.reconnect.values = await Promise.all([resend, queued]);
    result.reconnect.elapsedMs = Math.round(performance.now() - start);
    result.reconnect.messages = await drain();
    let lateCalls = [];
    rabbit.registerHandler(QUEUE, async message => { lateCalls.push(message.content.toString('utf8')); });
    await rabbit.publish(EXCHANGE, ROUTE, { id: 'late-handler' });
    await sleep(100);
    result.lateRegistration = { beforeReconnect: lateCalls.length };
    proxy.disconnect();
    await until(() => lateCalls.length > 0);
    result.lateRegistration.afterReconnect = [...lateCalls];
    // Replace existing handler. Current consume closure keeps the old handler until setup.
    const replacement = [];
    rabbit.registerHandler(QUEUE, async message => { replacement.push(message.content.toString('utf8')); });
    await rabbit.publish(EXCHANGE, ROUTE, { id: 'old-closure' });
    await until(() => lateCalls.length === 2);
    result.replacementBeforeReconnect = { old: lateCalls.length, replacement: replacement.length };
    await rabbit.onModuleDestroy();
    const consumer = service();
    const starts = [], finishes = [];
    let release;
    const gate = new Promise(resolve => { release = resolve; });
    consumer.registerHandler(QUEUE, async message => {
      const id = JSON.parse(message.content).id;
      starts.push(id);
      await gate;
      finishes.push(id);
      if (id === 'fail') throw new Error('synthetic handler failure');
    });
    await consumer.onModuleInit();
    await Promise.all(['ok', 'fail'].map(id => consumer.publish(EXCHANGE, ROUTE, { id })));
    await until(() => starts.length === 2);
    result.consumer = { startedBeforeRelease: [...starts], finishedBeforeRelease: [...finishes] };
    release();
    await until(() => proxy.methods.some(x => x.direction === 'client' && x.classId === 60 && x.methodId === 120));
    result.consumer.after = { starts, finishes, remaining: await drain() };
    await consumer.onModuleDestroy();
    const closing = service();
    await closing.onModuleInit();
    disconnected = false;
    closing.connection.once('disconnect', () => { disconnected = true; });
    proxy.disconnect();
    await until(() => disconnected);
    const pending = closing.publish(EXCHANGE, ROUTE, { id: 'close-pending' });
    result.close = { before: await outcome(pending) };
    await closing.onModuleDestroy();
    result.close.pendingResult = await pending;
    result.close.publishAfterClose = await outcome(closing.publish(EXCHANGE, ROUTE, { id: 'after-close' }));
    const missing = service();
    await missing.onModuleInit();
    const missingPublish = missing.publish('probe.does-not-exist', ROUTE, {});
    result.channelClosed = { firstPublish: await outcome(missingPublish, 350) };
    result.channelClosed.nextPublish = await outcome(missing.publish(EXCHANGE, ROUTE, { id: 'channel-closed' }));
    await missing.onModuleDestroy();
    for (const timeout of ['80', 'NaN', '0', '-1', 'Infinity']) {
      const failing = service({ RABBITMQ_URL: `amqp://${user}:${password}@127.0.0.1:1/${vhost}`, RABBITMQ_CONNECT_TIMEOUT_MS: timeout });
      const before = performance.now();
      try { await failing.onModuleInit(); throw new Error('Expected timeout'); }
      catch (error) {
        (result.initialTimeouts ||= []).push({ timeout, elapsedMs: Math.round(performance.now() - before), message: error.message, publishAfterFailure: await failing.publish(EXCHANGE, ROUTE, {}) });
      }
    }
    result.methods = proxy.methods;
    fs.mkdirSync(destination, { recursive: true });
    const bytes = JSON.stringify(result, null, 2) + '\n';
    fs.writeFileSync(path.join(destination, 'broker.json'), bytes);
    fs.writeFileSync(path.join(destination, 'broker-manifest.json'), JSON.stringify({ sourceSha: '96707be645ed649dbf306b2c8585016dbb4f7ebc', node: process.version, vhost, sourceExportSha256: hash(source), evidenceSha256: hash(bytes), scripts: ['mq_broker_capture.cjs', 'mq_proxy.cjs'].map(file => ({ file, sha256: hash(fs.readFileSync(path.join(__dirname, file))) })), boundary: 'Unmodified original service and real RabbitMQ; loopback proxy only forwards frames, holds confirmations, or disconnects its own connections. AMQP auth frames are not recorded.' }, null, 2) + '\n');
    console.log(JSON.stringify({ scenarios: Object.keys(result).filter(x => x !== 'methods'), methods: result.methods.length, reconnectMs: result.reconnect.elapsedMs }));
  } finally {
    for (const value of services) await value.onModuleDestroy().catch(() => {});
    await control.close();
    await proxy.close();
  }
}
main().then(() => process.exit(0), error => { console.error(error); process.exit(1); });
