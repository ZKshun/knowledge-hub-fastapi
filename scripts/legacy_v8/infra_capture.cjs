'use strict';
// Real fixed original RedisService/ioredis and MailerService/Nodemailer, loopback only.
const fs = require('node:fs');
const path = require('node:path');
const { tag, sourceInfo, artifacts, outcome } = require('./infra_source.cjs');

async function redisCases(source, port, password, owner, output) {
  const { RedisService } = source.req('./dist/redis/redis.service.js');
  const observations = [];
  for (const database of [5, 6]) {
    const configValues = { REDIS_HOST: '127.0.0.1', REDIS_PORT: port,
      REDIS_DB: database, REDIS_PASSWORD: password || undefined };
    const service = new RedisService({ get: (name, fallback) =>
      configValues[name] === undefined ? fallback : configValues[name] });
    const client = service.client, trace = [], events = [];
    const send = client.sendCommand.bind(client);
    client.sendCommand = command => {
      trace.push({ command: command.name, args: tag(command.args), status: client.status });
      return send(command);
    };
    for (const event of ['connect', 'ready', 'close', 'reconnecting', 'end', 'error']) {
      client.on(event, value => events.push({ event,
        value: value instanceof Error ? { name: value.name, message: value.message } : tag(value) }));
    }
    try {
      // The marker is outside source application keys; it only guards this collector's exclusive DB.
      const marker = 'owner_v8_c_infra';
      const previous = await client.get(marker);
      if (previous !== null) throw new Error('Dedicated C database already owned; require fresh instance');
      if (await client.dbsize() !== 0) throw new Error('Dedicated C database is not empty');
      await client.set(marker, owner, 'NX');
      const startTrace = trace.length;
      if (database === 5) {
        const values = ['Synthetic 中文\u0000value', '', 0, 1.25, true, false, null, undefined, [], {}, ['a', 'b']];
        for (const [index, value] of values.entries()) {
          const key = `kh_v8_infra:${owner}:${index}`;
          const result = await outcome(() => service.set(key, value));
          observations.push({ name: 'set-value-' + index, database, value, result,
            stored: await service.get(key), ttl: await service.ttl(key) });
        }
        for (const ttl of [undefined, 600, 1, 0, -1, 1.5, '600', null, false, 'bad']) {
          const key = `kh_v8_infra:${owner}:ttl:${observations.length}`;
          observations.push({ name: 'set-ttl-' + observations.length, database, ttl,
            result: await outcome(() => service.set(key, 'value', ttl)),
            stored: await service.get(key), actualTtl: await service.ttl(key) });
        }
        const key = `kh_v8_infra:${owner}:delete`;
        await service.set(key, 'value', 600);
        observations.push({ name: 'delete-present', database,
          result: await outcome(() => service.del(key)), value: await service.get(key), ttl: await service.ttl(key) });
        observations.push({ name: 'delete-missing', database,
          result: await outcome(() => service.del(key)), value: await service.get(key), ttl: await service.ttl(key) });
      } else {
        const { EmailActivationService } = source.req('./dist/auth/email-activation.service.js');
        const { PasswordResetService } = source.req('./dist/auth/password-reset.service.js');
        const activation = new EmailActivationService(service), reset = new PasswordResetService(service);
        const id = '9007199254741038';
        const oldToken = await activation.createToken(id);
        const newToken = await activation.createToken(id);
        observations.push({ name: 'activation-replaced', database, oldToken, newToken,
          oldValue: await service.get('email:activation:token:' + oldToken),
          tokenValue: await service.get('email:activation:token:' + newToken),
          userValue: await service.get('email:activation:user:' + id),
          tokenTtl: await service.ttl('email:activation:token:' + newToken),
          userTtl: await service.ttl('email:activation:user:' + id) });
        observations.push({ name: 'activation-consume', database,
          result: await outcome(() => activation.consumeToken(newToken)),
          tokenValue: await service.get('email:activation:token:' + newToken),
          userValue: await service.get('email:activation:user:' + id) });
        observations.push({ name: 'activation-reconsume', database,
          result: await outcome(() => activation.consumeToken(newToken)) });
        await reset.set('Synthetic@EXAMPLE.invalid', '123456');
        observations.push({ name: 'reset-lower-key', database,
          stored: await reset.get('synthetic@example.invalid'), ttl: await reset.getTtl('Synthetic@EXAMPLE.invalid'),
          correct: await reset.verify('synthetic@example.invalid', '123456'),
          wrongType: await reset.verify('synthetic@example.invalid', 123456),
          padded: await reset.verify('synthetic@example.invalid', ' 123456 ') });
        await reset.delete('synthetic@example.invalid');
        observations.push({ name: 'reset-delete', database, stored: await reset.get('Synthetic@EXAMPLE.invalid'),
          ttl: await reset.getTtl('Synthetic@EXAMPLE.invalid') });
      }
      const closeResult = await outcome(() => service.onModuleDestroy());
      observations.push({ name: 'driver-lifecycle-' + database, configValues,
        trace: trace.slice(startTrace), events, closeResult, finalStatus: client.status });
    } finally {
      // Safety stop only this collector's client if a probe aborts before graceful source QUIT.
      client.disconnect();
      fs.writeFileSync(path.join(output, `redis-${database}-trace.json`),
        JSON.stringify(tag({ trace, events }), null, 2) + '\n', { flag: 'wx' });
    }
  }
  return observations;
}

async function smtpCases(source, port) {
  const { MailerService } = source.req('@nestjs-modules/mailer');
  const { EmailService } = source.req('./dist/auth/email.service.js');
  const options = { transport: { host: '127.0.0.1', port, secure: false,
    auth: { user: 'kh-v8-synthetic', pass: 'local-mail-contract-only' } },
    defaults: { from: 'Knowledge Hub <noreply@synthetic.invalid>' } };
  const mailer = new MailerService(options);
  const calls = [], originalSend = mailer.sendMail.bind(mailer);
  mailer.sendMail = message => { calls.push(message); return originalSend(message); };
  const email = new EmailService(mailer, { get: (_key, fallback) => fallback });
  const observations = [];
  try {
    observations.push({ name: 'real-smtp-activation', options,
      result: await outcome(() => email.sendActivationEmail('recipient@synthetic.invalid', 'Synthetic 中文', 'a'.repeat(64))) });
    observations.push({ name: 'real-smtp-reset', options,
      result: await outcome(() => email.sendResetCodeEmail('recipient@synthetic.invalid', 'Synthetic 中文', '123456')) });
  } finally {
    observations.push({ name: 'mailer-lifecycle', calls,
      result: await outcome(() => mailer.onModuleDestroy()) });
  }
  return observations;
}

async function main() {
  const [exported, manifest, output, redisPort, smtpPort, password = ''] = process.argv.slice(2);
  const ports = [Number(redisPort), Number(smtpPort)];
  if (ports.some(port => !Number.isInteger(port) || port < 1024 || port > 65535)) {
    throw new Error('Require explicit unprivileged loopback ports');
  }
  const source = sourceInfo(exported, manifest);
  source.req('@nestjs/common').Logger.overrideLogger(false);
  const owner = path.basename(output);
  if (!/^v8-infra-[a-zA-Z0-9_-]+$/.test(owner)) throw new Error('Require unique v8-infra evidence name');
  fs.mkdirSync(output, { recursive: false });
  const observations = [...await redisCases(source, ports[0], password, owner, output),
    ...await smtpCases(source, ports[1])];
  artifacts(output, observations, source, [__filename, path.join(__dirname, 'infra_source.cjs'),
    path.join(__dirname, 'infra_capture.py'), path.join(__dirname, 'smtp_sink.py')],
    'Original RedisService/ioredis on exclusive new loopback Redis DB5/6; original EmailService/MailerService/Nodemailer on synthetic loopback SMTP. No PG/HTTP/MQ claim.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
