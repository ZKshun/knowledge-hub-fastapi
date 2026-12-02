'use strict';
// Final bounded transport supplements: idle reconnect, pipelining, SELECT and AUTH errors.
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const crypto = require('node:crypto');
const { sourceInfo, artifacts, outcome } = require('./infra_source.cjs');

function commands(buffer) {
  const rows = []; let position = 0;
  while (position < buffer.length) {
    const start = position, end = buffer.indexOf('\r\n', position);
    if (end < 0) break;
    const count = Number(buffer.subarray(position + 1, end)); position = end + 2;
    const args = [];
    for (let index = 0; index < count; index++) {
      const line = buffer.indexOf('\r\n', position);
      if (line < 0) return { rows, rest: buffer.subarray(start) };
      const length = Number(buffer.subarray(position + 1, line));
      if (buffer.length < line + 2 + length + 2) return { rows, rest: buffer.subarray(start) };
      args.push(buffer.subarray(line + 2, line + 2 + length).toString());
      position = line + 2 + length + 2;
    }
    rows.push(args);
  }
  return { rows, rest: buffer.subarray(position) };
}

async function scenario(source, mode) {
  const { RedisService } = source.req('./dist/redis/redis.service.js');
  const sockets = new Set(), trace = [], events = [];
  let connections = 0, gets = 0, resolveReconnected;
  const reconnected = new Promise(resolve => { resolveReconnected = resolve; });
  const server = net.createServer(socket => {
    const connection = ++connections; sockets.add(socket);
    socket.on('close', () => sockets.delete(socket)); socket.on('error', () => {});
    let buffer = Buffer.alloc(0);
    socket.on('data', bytes => {
      buffer = Buffer.concat([buffer, bytes]); const parsed = commands(buffer); buffer = parsed.rest;
      for (const args of parsed.rows) {
        trace.push({ connection, args }); const name = args[0].toLowerCase();
        if (name === 'info') {
          socket.write('$9\r\nloading:0\r\n');
          if (connection === 2) resolveReconnected(true);
        } else if (name === 'select' && mode === 'select-rejected') {
          socket.write('-ERR DB index is out of range\r\n');
        } else if (name === 'auth') {
          socket.write(mode === 'auth-wrong-password' ?
            '-WRONGPASS invalid username-password pair or user is disabled.\r\n' :
            '-ERR AUTH <password> called without any password configured for the default user. Are you sure your configuration is correct?\r\n');
        } else if (name === 'get') {
          gets++;
          if (mode === 'pipeline') { if (gets === 2) socket.write('$9\r\nsynthetic\r\n$9\r\nsynthetic\r\n'); }
          else {
            socket.write('$9\r\nsynthetic\r\n');
            if (mode === 'idle-close' && connection === 1) setTimeout(() => socket.end(), 20);
          }
        } else if (name === 'quit') socket.end('+OK\r\n');
        else socket.write('+OK\r\n');
      }
    });
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const config = { REDIS_HOST: '127.0.0.1', REDIS_PORT: server.address().port, REDIS_DB: 5,
    REDIS_PASSWORD: mode.startsWith('auth-') ? 'synthetic-password' : undefined };
  const service = new RedisService({ get: (name, fallback) => config[name] ?? fallback });
  service.client.on('error', error => events.push({ name: error.name, message: error.message }));
  let timer;
  const deadline = new Promise(resolve => { timer = setTimeout(() => resolve({ timedOut: true }), 2000); });
  try {
    const result = await Promise.race([outcome(() => mode === 'pipeline' ?
      Promise.all([service.get('pipeline-a'), service.get('pipeline-b')]) : service.get('synthetic-key')), deadline]);
    const idleReconnected = mode === 'idle-close' ? await Promise.race([reconnected, deadline]) : null;
    const close = await Promise.race([outcome(() => service.onModuleDestroy()), deadline]);
    return { name: mode, result, idleReconnected, close, trace, events, connections };
  } finally {
    clearTimeout(timer); service.client.disconnect();
    for (const socket of sockets) socket.destroy();
    await new Promise(resolve => server.close(resolve));
  }
}

async function main() {
  const [exported, manifest, output] = process.argv.slice(2), source = sourceInfo(exported, manifest);
  fs.mkdirSync(output, { recursive: false }); const observations = [];
  for (const mode of ['idle-close', 'pipeline', 'select-rejected', 'auth-not-required', 'auth-wrong-password']) {
    observations.push(await scenario(source, mode));
  }
  observations.push(...await tokenRaces(source));
  observations.push(...optionCases(source));
  artifacts(output, observations, source, [__filename, path.join(__dirname, 'infra_source.cjs')],
    'Fixed original RedisService/ioredis on private controlled loopback RESP. No real Redis AUTH/DB mutation; two-second diagnostic bound is not a source timeout.');
}

function optionCases(source) {
  const Redis = source.req('ioredis'), observations = [];
  const inputs = [undefined, null, '', 0, '0', 5, '5', '5x', '5.9', ' +005x', '-1', '0x10', 'bad', false, true, 5.5];
  for (const field of ['port', 'db']) {
    for (const [index, value] of [undefined, ...inputs].entries()) {
      const options = { host: '127.0.0.1', lazyConnect: true, maxRetriesPerRequest: 3 };
      if (index !== 0) options[field] = value;
      const client = new Redis(options);
      observations.push({ name: `option-${field}-${index}`, kind: 'sdk-options', field,
        input: value, omitted: index === 0, status: client.status,
        options: { port: client.options.port, db: client.options.db, host: client.options.host,
          password: client.options.password, maxRetriesPerRequest: client.options.maxRetriesPerRequest } });
      client.disconnect();
    }
  }
  return observations;
}

async function tokenRaces(source) {
  const { EmailActivationService } = source.req('./dist/auth/email-activation.service.js');
  const user = '9007199254741038', token = 'old-token', observations = [];
  for (const mode of ['double-consume', 'consume-old-after-replacement']) {
    const state = new Map([['email:activation:token:' + token, user], ['email:activation:user:' + user, token]]);
    const trace = []; let release, started, reads = 0;
    const blocked = new Promise(resolve => { release = resolve; });
    const waiting = new Promise(resolve => { started = resolve; });
    const redis = {
      get: async key => {
        trace.push(['get', key]); const value = state.get(key) ?? null;
        if (key === 'email:activation:token:' + token) {
          reads++; started(); if (mode === 'double-consume' && reads === 2) release();
          await blocked;
        }
        return value;
      },
      set: async (key, value, ttl) => { trace.push(['set', key, value, ttl]); state.set(key, value); },
      del: async key => { trace.push(['del', key]); state.delete(key); },
    };
    const service = new EmailActivationService(redis), oldRandom = crypto.randomBytes;
    crypto.randomBytes = size => Buffer.alloc(size, 2);
    try {
      const first = service.consumeToken(token);
      await waiting;
      let result;
      if (mode === 'double-consume') result = await Promise.all([first, service.consumeToken(token)]);
      else {
        const created = await service.createToken(user); release();
        result = [created, await first];
      }
      observations.push({ name: mode, result: { ok: true, value: result }, trace,
        after: Object.fromEntries(state), boundary: 'Controlled Redis command barriers, original business class; no real Redis claim.' });
    } finally { crypto.randomBytes = oldRandom; release(); }
  }
  return observations;
}
main().catch(error => { console.error(error); process.exitCode = 1; });
