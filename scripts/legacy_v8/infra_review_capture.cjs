'use strict';
// Two independent-review findings only; private loopback endpoints, no real PG/Redis mutation.
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { sourceInfo, artifacts, outcome, sha } = require('./infra_source.cjs');

async function main() {
  const [exported, manifest, output, smtpText, redisText] = process.argv.slice(2);
  const smtpPort = Number(smtpText), redisPort = Number(redisText);
  if ([smtpPort, redisPort].some(port => !Number.isInteger(port) || port < 1024 || port > 65535)) {
    throw new Error('Explicit private loopback ports required');
  }
  const source = sourceInfo(exported, manifest);
  source.req('@nestjs/common').Logger.overrideLogger(false);
  const validatorEntry = source.req.resolve('class-validator');
  const validatorReq = createRequire(validatorEntry);
  source.provenance.dependencies.classValidator = {
    version: source.req('class-validator/package.json').version,
    entrySha256: sha(fs.readFileSync(validatorEntry)),
    isEmailSha256: sha(fs.readFileSync(path.join(path.dirname(validatorEntry), 'decorator/string/IsEmail.js'))),
    validatorVersion: validatorReq('validator/package.json').version,
    validatorIsEmailSha256: sha(fs.readFileSync(validatorReq.resolve('validator/lib/isEmail.js'))),
  };
  const { MailerService } = source.req('@nestjs-modules/mailer');
  const { EmailService } = source.req('./dist/auth/email.service.js');
  const { RedisService } = source.req('./dist/redis/redis.service.js');
  const { isEmail } = source.req('class-validator');
  const mailer = new MailerService({ transport: { host: '127.0.0.1', port: smtpPort, secure: false,
    auth: { user: 'kh-v8-synthetic', pass: 'local-mail-contract-only' } },
    defaults: { from: 'Knowledge Hub <noreply@synthetic.invalid>' } });
  const email = new EmailService(mailer, { get: (_key, fallback) => fallback });
  const observations = [];
  try {
    for (const [name, recipient] of [
      ['unicode-local', '合成@synthetic.invalid'], ['unicode-domain', 'synthetic@例子.invalid'],
    ]) {
      observations.push({ name, kind: 'smtp', recipient, dtoValid: isEmail(recipient),
        result: await outcome(() => email.sendActivationEmail(recipient, 'Synthetic', '123456')) });
    }
  } finally { await mailer.onModuleDestroy(); }
  const config = { REDIS_HOST: '127.0.0.1', REDIS_PORT: redisPort, REDIS_DB: 5 };
  const redis = new RedisService({ get: (key, fallback) => config[key] ?? fallback });
  const events = [];
  redis.client.on('error', error => events.push({ name: error.name, message: error.message }));
  let timer;
  const deadline = new Promise(resolve => { timer = setTimeout(() => resolve({ timedOut: true }), 2000); });
  try {
    const result = await Promise.race([outcome(() => redis.get('synthetic-key')), deadline]);
    const close = await Promise.race([outcome(() => redis.onModuleDestroy()), deadline]);
    observations.push({ name: 'info-noperm', kind: 'redis-ready', database: 5, result, close, events });
  } finally { clearTimeout(timer); redis.client.disconnect(); }
  fs.mkdirSync(output, { recursive: false });
  artifacts(output, observations, source, [__filename, path.join(__dirname, 'infra_review_capture.py'),
    path.join(__dirname, 'infra_source.cjs'), path.join(__dirname, 'smtp_sink.py')],
    'Fixed original valid Unicode/IDN recipient sends to private SMTP; original INFO NOPERM readiness against controlled RESP. No PG/HTTP/real-Redis ACL claim.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
