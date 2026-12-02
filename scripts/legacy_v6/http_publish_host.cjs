'use strict';
// Fixed Nest HTTP/real databases. Only the Rabbit channel confirmation boundary is controlled.
const path = require('node:path');
const readline = require('node:readline');
const { createRequire } = require('node:module');
const req = createRequire(path.resolve(process.argv[2], 'package.json'));
if (process.env.POSTGRES_DB !== 'knowledge_hub_legacy_v6_regression' ||
    process.env.MONGO_URI !== 'mongodb://127.0.0.1:57017/knowledge_hub_legacy_v6_regression' ||
    process.env.DOCUMENT_REQUIRE_APPROVAL !== 'false' || process.env.RABBITMQ_ENABLED !== 'false') {
  throw new Error('Only the exclusive synthetic regression targets are allowed');
}
async function main() {
  const { NestFactory } = req('@nestjs/core');
  const { ValidationPipe } = req('@nestjs/common');
  const { AppModule } = req('./dist/app.module.js');
  const { RabbitMqService } = req('./dist/mq/rabbitmq.service.js');
  const Encoder = req(path.join(path.dirname(req.resolve('amqp-connection-manager')), 'ChannelWrapper.js')).default;
  const app = await NestFactory.create(AppModule, { logger: false });
  app.useGlobalPipes(new ValidationPipe({ whitelist: true, transform: true, forbidNonWhitelisted: true }));
  await app.listen(0, '127.0.0.1');
  const rabbit = app.get(RabbitMqService);
  let messages = [];
  rabbit.enabled = true;
  rabbit.channel = {
    publish: async (exchange, routingKey, payload, options) => {
      const body = Encoder.prototype._getEncodedMessage.call({ _json: true }, payload);
      messages.push({ exchange, routingKey, bodyHex: body.toString('hex'), options });
      return true;
    },
    close: async () => {},
  };
  const emit = data => process.stdout.write(JSON.stringify(data) + '\n');
  emit({ ready: true, port: app.getHttpServer().address().port });
  for await (const line of readline.createInterface({ input: process.stdin })) {
    if (line === 'messages') {
      emit({ messages });
      messages = [];
    } else if (line === 'close') {
      break;
    } else {
      throw new Error('Unexpected control message');
    }
  }
  await app.close();
}
main().catch(error => { process.stderr.write(error.stack + '\n'); process.exitCode = 1; });
