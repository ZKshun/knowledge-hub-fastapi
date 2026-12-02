'use strict';
// Fixed original business services with explicit controlled Redis/user/mailer ports.
// This does not claim real PG, SMTP or ioredis fault behavior.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { tag, sourceInfo, artifacts, outcome } = require('./infra_source.cjs');
const TOKEN = '01'.repeat(32), USER = '9007199254741038';

function redisPort(initial, failAt, trace) {
  const data = new Map(Object.entries(initial));
  let count = 0;
  const call = async (method, args, operation) => {
    trace.push([method, ...tag(args)]);
    if (++count === failAt) throw new Error('synthetic redis command ' + count);
    return operation();
  };
  return { data, port: {
    get: key => call('get', [key], () => data.get(key) ?? null),
    set: (key, value, ttl) => call('set', [key, value, ttl], () => { data.set(key, value); }),
    del: key => call('del', [key], () => { data.delete(key); }),
    ttl: key => call('ttl', [key], () => data.has(key) ? 600 : -2),
  } };
}

async function tokenCases(req) {
  const observations = [];
  const oldRandom = crypto.randomBytes;
  crypto.randomBytes = size => Buffer.alloc(size, 1);
  try {
    // Nest's compiled named import reads crypto.randomBytes at invocation time.
    const { EmailActivationService } = req('./dist/auth/email-activation.service.js');
    for (const operation of ['createToken', 'consumeToken', 'deleteByToken']) {
      for (const state of ['absent', 'present', 'empty-value', 'orphan-token']) {
        for (const failAt of [0, 1, 2, 3, 4]) {
          const initial = state === 'absent' ? {} : {
            ['email:activation:token:' + TOKEN]: state === 'empty-value' ? '' : USER,
            ['email:activation:user:' + USER]: state === 'orphan-token' ? 'new-token' : TOKEN,
          };
          const trace = [], redis = redisPort(initial, failAt, trace);
          const service = new EmailActivationService(redis.port);
          const result = await outcome(() => service[operation](operation === 'createToken' ? USER : TOKEN));
          observations.push({ name: `${operation}-${state}-fail${failAt}`, operation, state,
            failAt, before: initial, result, trace, after: Object.fromEntries(redis.data) });
        }
      }
    }
    for (const value of [undefined, null, '', 0, false, [], {}, { toString: 1 }]) {
      const trace = [], redis = redisPort({}, 0, trace);
      const service = new EmailActivationService(redis.port);
      observations.push({ name: 'consume-wide-' + observations.length, value,
        result: await outcome(() => service.consumeToken(value)), trace });
    }
  } finally { crypto.randomBytes = oldRandom; }
  return observations;
}

async function resetCases(req) {
  const { PasswordResetService } = req('./dist/auth/password-reset.service.js');
  const observations = [];
  for (const email of ['Synthetic@EXAMPLE.invalid', '', undefined, null, 0, [], {}]) {
    for (const operation of ['set', 'get', 'getTtl', 'verify', 'delete']) {
      const trace = [], redis = redisPort({}, 0, trace);
      const service = new PasswordResetService(redis.port);
      observations.push({ name: 'reset-' + observations.length, operation, email,
        result: await outcome(() => service[operation](email, '123456')), trace,
        after: Object.fromEntries(redis.data) });
    }
  }
  for (const stored of [null, '', '123456', ' 123456 ', '0']) {
    for (const code of [undefined, null, '', '123456', ' 123456 ', 123456, 0]) {
      const trace = [], initial = stored === null ? {} : { 'password:reset:code:a@invalid': stored };
      const redis = redisPort(initial, 0, trace), service = new PasswordResetService(redis.port);
      observations.push({ name: 'verify-' + observations.length, stored, code,
        result: await outcome(() => service.verify('A@invalid', code)), trace });
    }
  }
  return observations;
}

async function mailCases(req) {
  const { EmailService } = req('./dist/auth/email.service.js');
  const observations = [];
  for (const publicUrl of [undefined, null, '', 'http://127.0.0.1:3108/', 'synthetic<>&"']) {
    for (const operation of ['sendActivationEmail', 'sendResetCodeEmail']) {
      const messages = [], config = { get: (_key, fallback) => publicUrl === undefined ? fallback : publicUrl };
      const service = new EmailService({ sendMail: async message => { messages.push(message); } }, config);
      observations.push({ name: 'mail-' + observations.length, operation, publicUrl,
        result: await outcome(() => service[operation]('recipient@synthetic.invalid', '<>&"用户名', 'a&b?c')),
        messages });
    }
  }
  return observations;
}

async function authCases(req) {
  const { AuthService } = req('./dist/auth/auth.service.js');
  const observations = [];
  for (const operation of ['register', 'verifyEmail', 'sendResetCode', 'resetPasswordByEmail']) {
    const stages = { register: ['user-register', 'create-token', 'mail-activation', 'cleanup-activation'],
      verifyEmail: ['consume-token', 'activate-user'],
      sendResetCode: ['find-email', 'ttl', 'set-code', 'mail-reset', 'delete-code'],
      resetPasswordByEmail: ['verify-code', 'save-password', 'delete-code'] }[operation];
    for (const failure of [null, ...stages]) {
      for (const ttl of operation === 'sendResetCode' ? [-2, -1, 0, 540, 541, 600] : [0]) {
        const trace = [];
        const invoke = async (name, args, value) => {
          trace.push([name, ...tag(args)]);
          // Cleanup-stage cases must first fail sending to enter source's catch.
          if (failure === name || (failure === 'cleanup-activation' && name === 'mail-activation') ||
              (failure === 'delete-code' && operation === 'sendResetCode' && name === 'mail-reset')) {
            throw new Error('synthetic ' + name);
          }
          return value;
        };
        const users = {
          register: dto => invoke('user-register', [dto], { userId: USER, emailVerificationRequired: true }),
          activateEmail: id => invoke('activate-user', [id], 'synthetic activated'),
          findByEmail: email => invoke('find-email', [email], { username: 'synthetic-user' }),
          resetPasswordByEmail: (email, password) => invoke('save-password', [email, password]),
        };
        const activation = {
          createToken: id => invoke('create-token', [id], TOKEN),
          consumeToken: token => invoke('consume-token', [token], USER),
          deleteByToken: token => invoke('cleanup-activation', [token]),
        };
        const email = {
          sendActivationEmail: (...args) => invoke('mail-activation', args),
          sendResetCodeEmail: (...args) => invoke('mail-reset', args),
        };
        const reset = {
          getTtl: email => invoke('ttl', [email], ttl),
          set: (...args) => invoke('set-code', args),
          verify: (...args) => invoke('verify-code', args, true),
          delete: email => invoke('delete-code', [email]),
        };
        const config = { get: () => 'true' }, oldRandom = Math.random;
        Math.random = () => 0;
        try {
          const service = new AuthService(users, {}, config, email, activation, reset);
          const argument = operation === 'verifyEmail' ? TOKEN : {
            username: 'synthetic-user', email: 'Synthetic@invalid', password: 'Synthetic-only-123',
            code: '100000', newPassword: 'Synthetic-next-456',
          };
          observations.push({ name: `${operation}-${failure ?? 'success'}-ttl${ttl}`, operation,
            failure, ttl, argument, result: await outcome(() => service[operation](argument)), trace });
        } finally { Math.random = oldRandom; }
      }
    }
  }
  return observations;
}

async function main() {
  const [exported, manifest, output] = process.argv.slice(2);
  const source = sourceInfo(exported, manifest);
  fs.mkdirSync(output, { recursive: false });
  const observations = [...await tokenCases(source.req), ...await resetCases(source.req),
    ...await mailCases(source.req), ...await authCases(source.req)];
  artifacts(output, observations, source,
    [__filename, path.join(__dirname, 'infra_source.cjs'), path.join(__dirname, 'auth_flow_capture.py')],
    'Fixed compiled original services; controlled Redis/user/mailer ports and entropy/random. No real PG/SMTP/Redis claim.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
