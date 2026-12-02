'use strict';
// Loopback RESP endpoints exercise the original ioredis queue/reconnect boundary.
// This collector never sends a command to a real Redis instance.
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const { sourceInfo, artifacts, outcome } = require('./infra_source.cjs');

function decodeCommands(buffer) {
  const commands = [];
  let position = 0;
  while (position < buffer.length) {
    const start = position, end = buffer.indexOf('\r\n', position);
    if (end < 0 || buffer[position] !== 42) break;
    const size = Number(buffer.subarray(position + 1, end));
    position = end + 2;
    const args = [];
    for (let index = 0; index < size; index++) {
      const line = buffer.indexOf('\r\n', position);
      if (line < 0 || buffer[position] !== 36) return { commands, rest: buffer.subarray(start) };
      const length = Number(buffer.subarray(position + 1, line));
      if (buffer.length < line + 2 + length + 2) return { commands, rest: buffer.subarray(start) };
      args.push(buffer.subarray(line + 2, line + 2 + length).toString('utf8'));
      position = line + 2 + length + 2;
    }
    commands.push(args);
  }
  return { commands, rest: buffer.subarray(position) };
}

async function scenario(source, mode) {
  const { RedisService } = source.req('./dist/redis/redis.service.js');
  const sockets = new Set(), trace = [], events = [];
  let connections = 0, dropped = false;
  const started = performance.now();
  const server = net.createServer(socket => {
    connections++;
    const connection = connections;
    sockets.add(socket);
    socket.on('close', () => sockets.delete(socket));
    socket.on('error', () => {});
    let buffer = Buffer.alloc(0);
    if (mode === 'always-disconnect') { socket.destroy(); return; }
    socket.on('data', bytes => {
      buffer = Buffer.concat([buffer, bytes]);
      const parsed = decodeCommands(buffer);
      buffer = parsed.rest;
      for (const args of parsed.commands) {
        trace.push({ connection, args });
        const name = args[0].toLowerCase();
        if (name === 'info') socket.write('$9\r\nloading:0\r\n');
        else if (name === 'get') {
          if (mode === 'drop-first-get' && !dropped) { dropped = true; socket.destroy(); }
          else if (mode === 'server-error') socket.write('-ERR synthetic get rejected\r\n');
          else socket.write('$9\r\nsynthetic\r\n');
        } else if (name === 'quit') { socket.end('+OK\r\n'); }
        else socket.write('+OK\r\n');
      }
    });
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;
  const config = { REDIS_HOST: '127.0.0.1', REDIS_PORT: port, REDIS_DB: 5 };
  const service = new RedisService({ get: (name, fallback) => config[name] ?? fallback });
  const client = service.client;
  for (const event of ['connect', 'ready', 'close', 'reconnecting', 'end', 'error']) {
    client.on(event, value => events.push({ event,
      value: value instanceof Error ? { name: value.name, message: value.message } : value }));
  }
  let timer;
  const deadline = new Promise(resolve => { timer = setTimeout(() => resolve({ timedOut: true }), 5000); });
  try {
    const queued = outcome(() => service.get('synthetic-key'));
    const result = await Promise.race([queued, deadline]);
    const close = await Promise.race([outcome(() => service.onModuleDestroy()), deadline]);
    return { name: mode, port, result, close, trace, events, connections,
      elapsedMs: performance.now() - started, statusBeforeSafetyDisconnect: client.status };
  } finally {
    clearTimeout(timer);
    client.disconnect();
    for (const socket of sockets) socket.destroy();
    await new Promise(resolve => server.close(resolve));
  }
}

async function main() {
  const [exported, manifest, output] = process.argv.slice(2);
  const source = sourceInfo(exported, manifest);
  fs.mkdirSync(output, { recursive: false });
  const observations = [];
  for (const mode of ['healthy', 'always-disconnect', 'drop-first-get', 'server-error']) {
    observations.push(await scenario(source, mode));
  }
  artifacts(output, observations, source, [__filename, path.join(__dirname, 'infra_source.cjs')],
    'Original RedisService/ioredis against controlled loopback RESP endpoint. Startup/queue/retry/QUIT observed; bounded five-second diagnostic deadline is not an application timeout.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
