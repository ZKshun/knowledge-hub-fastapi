// Real fixed-source reader/reindex boundary; downstream recorders only observe reachability.
'use strict';
const fs = require('node:fs'), path = require('node:path');
async function main() {
  const root = path.resolve(process.argv[2]);
  if (fs.existsSync(path.join(root, '.env'))) throw new Error('Export must not contain .env');
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const { DataSource } = require(path.join(root, 'node_modules/typeorm'));
  const mongoose = require(path.join(root, 'node_modules/mongoose'));
  const { DocumentEntity } = require(path.join(root, 'dist/document/entities/document.entity'));
  const { DocumentContentSchema } = require(path.join(root, 'dist/document/schemas/document-content.schema'));
  const { PipelineOrchestrator } = require(path.join(root, 'dist/pipeline/pipeline.orchestrator'));
  const db = new DataSource({ type: 'postgres', host: '127.0.0.1', port: 55432,
    username: 'kh_test', password: 'local-contract-only', database: 'knowledge_hub_legacy_v3', entities: [DocumentEntity] });
  const mongo = await mongoose.createConnection('mongodb://127.0.0.1:57017/knowledge_hub_legacy_v3').asPromise();
  const model = mongo.model('DocumentContent', DocumentContentSchema);
  const calls = [];
  const pipeline = new PipelineOrchestrator(db.manager, model,
    { chunk: async () => { calls.push('chunk'); return []; } }, null,
    { deleteByDocId: async () => { calls.push('delete'); } });
  try {
    await db.initialize();
    const docs = await pipeline.loadDocumentsByIds([input.id]);
    const record = { contentType: docs[0].content.constructor.name, content: docs[0].content, calls };
    try { await pipeline.reindexOne(docs[0]); record.ok = true; }
    catch (error) { record.ok = false; record.error = error.message; }
    console.log(JSON.stringify(record));
  } finally { await mongo.close(); await db.destroy(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
