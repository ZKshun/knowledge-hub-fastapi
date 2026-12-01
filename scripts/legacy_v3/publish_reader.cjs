/* Read the fixed original loader against dedicated synthetic PG/Mongo records. */
const fs = require('fs');
const path = require('path');

async function main() {
  const root = path.resolve(process.argv[2]);
  if (fs.existsSync(path.join(root, '.env'))) throw new Error('Original export must not contain .env');
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  for (const [value, protocol, port] of [
    [input.postgres, 'postgresql:', '55432'],
    [input.mongo, 'mongodb:', '57017'],
  ]) {
    const target = new URL(value);
    if (target.protocol !== protocol || target.hostname !== '127.0.0.1' ||
        target.port !== port || target.pathname !== '/knowledge_hub_legacy_v3' ||
        target.search || target.hash) throw new Error('Reader requires dedicated v3 databases');
  }
  const { DataSource } = require(path.join(root, 'node_modules/typeorm'));
  const mongoose = require(path.join(root, 'node_modules/mongoose'));
  const { DocumentEntity } = require(path.join(root, 'dist/document/entities/document.entity'));
  const { DocumentContentSchema } = require(path.join(root, 'dist/document/schemas/document-content.schema'));
  const { PipelineOrchestrator } = require(path.join(root, 'dist/pipeline/pipeline.orchestrator'));
  const postgres = new DataSource({ type: 'postgres', url: input.postgres, entities: [DocumentEntity], synchronize: false });
  let mongo;
  try {
    await postgres.initialize();
    mongo = await mongoose.createConnection(input.mongo, { serverSelectionTimeoutMS: 5000 }).asPromise();
    const model = mongo.model('DocumentContent', DocumentContentSchema);
    // Constructor stores dependencies only. This probe calls the actual original
    // read method; unused write-side dependencies are not started or replaced.
    const reader = new PipelineOrchestrator(postgres.manager, model, null, null, null);
    const results = [];
    for (const query of input.queries) {
      try {
        results.push({ name: query.name, ids: query.ids, ok: true,
          value: await reader.loadDocumentsByIds(query.ids) });
      } catch (error) {
        results.push({ name: query.name, ids: query.ids, ok: false,
          error: { name: error.name, message: error.message } });
      }
    }
    process.stdout.write(JSON.stringify({ kind: 'observed-original-reader', results }) + '\n');
  } finally {
    if (mongo) await mongo.close();
    if (postgres.isInitialized) await postgres.destroy();
  }
}

main().catch(error => { process.stderr.write(String(error.stack || error) + '\n'); process.exitCode = 1; });
