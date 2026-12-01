/* Deterministically interleave two real original services; no storage method is stubbed. */
const fs = require('fs');
const path = require('path');

async function main() {
  const root = path.resolve(process.argv[2]);
  if (fs.existsSync(path.join(root, '.env'))) throw new Error('Original export must not contain .env');
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  for (const [value, protocol, port] of [
    [input.postgres, 'postgresql:', '55432'], [input.mongo, 'mongodb:', '57017'],
  ]) {
    const target = new URL(value);
    if (target.protocol !== protocol || target.hostname !== '127.0.0.1' || target.port !== port ||
        target.pathname !== '/knowledge_hub_legacy_v3' || target.search || target.hash) {
      throw new Error('Race probe requires dedicated v3 databases');
    }
  }
  const { DataSource } = require(path.join(root, 'node_modules/typeorm'));
  const mongoose = require(path.join(root, 'node_modules/mongoose'));
  const { DocumentEntity } = require(path.join(root, 'dist/document/entities/document.entity'));
  const { DocumentContentSchema } = require(path.join(root, 'dist/document/schemas/document-content.schema'));
  const { DocumentService } = require(path.join(root, 'dist/document/document.service'));
  const queries = [];
  const logger = { logQuery(query, parameters) { queries.push({ query, parameters }); },
    logQueryError() {}, logQuerySlow() {}, logSchemaBuild() {}, logMigration() {}, log() {} };
  const options = { type: 'postgres', url: input.postgres, entities: [DocumentEntity], synchronize: false, logger };
  const pg = new DataSource(options), other = new DataSource(options);
  let mongo;
  try {
    await pg.initialize(); await other.initialize();
    mongo = await mongoose.createConnection(input.mongo, { serverSelectionTimeoutMS: 5000 }).asPromise();
    const model = mongo.model('DocumentContent', DocumentContentSchema);
    const published = [];
    const publisher = { async afterPublish(doc) { published.push(doc.id); } };
    const secondary = new DocumentService(other.manager, model, null, null, publisher);
    const service = new DocumentService(pg.manager, model, null, null, publisher);
    const find = pg.manager.findOne.bind(pg.manager);
    let interleaved = false, middle, middleState;
    pg.manager.findOne = async (...args) => {
      const doc = await find(...args);
      if (!interleaved && doc && doc.id === input.id) {
        interleaved = true;
        middle = input.action === 'patch'
          ? await secondary.update(input.id, { title: 'Concurrent original PATCH title' })
          : await secondary.remove(input.id);
        middleState = {
          postgres: (await other.query('SELECT to_jsonb(d)::text AS value FROM kh_document d WHERE id=$1', [input.id]))[0].value,
          mongo: await model.findOne({ _id: doc.contentId }).lean(),
        };
      }
      return doc;
    };
    const startedAt = new Date().toISOString();
    const value = await service.publish(input.id);
    process.stdout.write(JSON.stringify({ kind: 'observed-original-publish-interleaving',
      startedAt, endedAt: new Date().toISOString(), action: input.action, interleaved,
      middle, middleState, value, published, queries }) + '\n');
  } finally {
    if (mongo) await mongo.close();
    if (other.isInitialized) await other.destroy();
    if (pg.isInitialized) await pg.destroy();
  }
}
main().catch(error => { process.stderr.write(String(error.stack || error) + '\n'); process.exitCode = 1; });
