'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { sourceInfo, artifacts, outcome } = require('./infra_source.cjs');

async function main() {
  const [exported, manifest, output, portText, mode] = process.argv.slice(2);
  const port = Number(portText);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) throw new Error('Explicit loopback port required');
  const source = sourceInfo(exported, manifest);
  source.req('@nestjs/common').Logger.overrideLogger(false);
  fs.mkdirSync(output, { recursive: false });
  const { MailerService } = source.req('@nestjs-modules/mailer');
  const { EmailService } = source.req('./dist/auth/email.service.js');
  const config = { transport: { host: '127.0.0.1', port, secure: false,
    auth: { user: 'kh-v8-synthetic', pass: mode === 'bad-auth' ? 'synthetic-wrong' : 'local-mail-contract-only' } },
    defaults: { from: 'Knowledge Hub <noreply@synthetic.invalid>' } };
  const mailer = new MailerService(config);
  const email = new EmailService(mailer, { get: (_key, fallback) => fallback });
  const observations = [];
  try {
    for (const method of ['sendActivationEmail', 'sendResetCodeEmail']) {
      observations.push({ name: mode + '-' + method, method, config,
        result: await outcome(() => email[method]('recipient@synthetic.invalid', 'Synthetic mail', '123456')) });
    }
  } finally {
    observations.push({ name: mode + '-close', result: await outcome(() => mailer.onModuleDestroy()) });
  }
  artifacts(output, observations, source, [__filename, path.join(__dirname, 'infra_mail_capture.py'),
    path.join(__dirname, 'smtp_sink.py'), path.join(__dirname, 'infra_source.cjs')],
    'Actual original EmailService/MailerService/Nodemailer against private synthetic loopback SMTP endpoint. No PG/HTTP/AuthService error-conversion claim.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
