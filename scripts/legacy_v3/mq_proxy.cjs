'use strict';
// Loopback-only byte-forwarding proxy. It records selected AMQP methods, never SASL/auth frames.
const net = require('node:net');
class AmqpProbeProxy {
  constructor(backendPort) {
    this.backendPort = backendPort;
    this.pairs = new Set();
    this.methods = [];
    this.holdConfirms = false;
    this.held = [];
    this.started = performance.now();
  }
  async start() {
    this.server = net.createServer(client => {
      const backend = net.connect({ host: '127.0.0.1', port: this.backendPort });
      const pair = { client, backend };
      this.pairs.add(pair);
      client.on('error', () => {});
      backend.on('error', () => {});
      client.on('close', () => { backend.destroy(); this.pairs.delete(pair); });
      backend.on('close', () => client.destroy());
      this.pipe(client, backend, 'client');
      this.pipe(backend, client, 'broker');
    });
    await new Promise(resolve => this.server.listen(0, '127.0.0.1', resolve));
    return this.server.address().port;
  }
  pipe(source, target, direction) {
    let pending = Buffer.alloc(0);
    let header = direction === 'client';
    source.on('data', data => {
      pending = Buffer.concat([pending, data]);
      if (header) {
        if (pending.length < 8) return;
        target.write(pending.subarray(0, 8));
        pending = pending.subarray(8);
        header = false;
      }
      while (pending.length >= 7) {
        const length = pending.readUInt32BE(3) + 8;
        if (pending.length < length) break;
        const frame = pending.subarray(0, length);
        pending = pending.subarray(length);
        let confirm = false;
        if (frame[0] === 1) {
          const payload = frame.subarray(7, -1);
          const classId = payload.readUInt16BE(0), methodId = payload.readUInt16BE(2);
          confirm = direction === 'broker' && classId === 60 && [80, 120].includes(methodId);
          // Never record class 10 start/start-ok: those contain authentication data.
          if ([20, 40, 50, 60, 85].includes(classId) || (classId === 10 && methodId === 31)) {
            const record = { direction, classId, methodId, atMs: Math.round(performance.now() - this.started) };
            if (classId === 60 && [80, 120].includes(methodId)) record.flags = payload[12];
            if (classId === 10 && methodId === 31) record.heartbeat = payload.readUInt16BE(10);
            this.methods.push(record);
          }
        }
        if (confirm && this.holdConfirms) this.held.push({ target, frame });
        else target.write(frame);
      }
    });
  }
  releaseConfirms() {
    this.holdConfirms = false;
    for (const { target, frame } of this.held.splice(0)) if (!target.destroyed) target.write(frame);
  }
  disconnect() {
    this.held = [];
    for (const { client, backend } of this.pairs) { client.destroy(); backend.destroy(); }
  }
  async close() {
    this.disconnect();
    await new Promise(resolve => this.server.close(resolve));
  }
}
module.exports = { AmqpProbeProxy };
