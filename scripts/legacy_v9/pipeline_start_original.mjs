// Load the fixed exported main without altering its source or application providers.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {createRequire} from 'node:module';

const [exported, outputDirectory] = process.argv.slice(2);
const scopes = new Map([
  ['43127', 'knowledge_hub_legacy_v9_pipeline_r003'],
  ['43128', 'knowledge_hub_legacy_v9_pipeline_no_review_r002'],
]);
if (!exported || !outputDirectory || !fs.existsSync(outputDirectory) || fs.existsSync(path.join(exported, '.env')) ||
    !scopes.has(process.env.PORT) ||
    scopes.get(process.env.PORT) !== process.env.POSTGRES_DB ||
    process.env.POSTGRES_HOST !== '127.0.0.1' || process.env.POSTGRES_PORT !== '55432' ||
    process.env.REDIS_HOST !== '127.0.0.1' || process.env.REDIS_PORT !== '56380' ||
    process.env.MAIL_HOST !== '127.0.0.1' || process.env.MAIL_PORT !== '58118' ||
    process.env.REDIS_DB !== (process.env.PORT === '43127' ? '5' : '6') ||
    process.env.MONGO_URI !== `mongodb://127.0.0.1:57017/${process.env.POSTGRES_DB}?appName=kh-v9-pipeline-${process.env.PORT === '43127' ? 'default' : 'no-review'}` ||
    process.env.RABBITMQ_URL !== `amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/${process.env.PORT === '43127' ? 'legacy-v9-pipeline-r003' : 'legacy-v9-pipeline-no-review-r002'}` ||
    process.env.ELASTICSEARCH_NODE !== 'http://127.0.0.1:59202' ||
    process.env.NEO4J_URI !== 'bolt://127.0.0.1:57687' ||
    process.env.EMBEDDING_BASE_URL !== 'http://127.0.0.1:58113/v1' ||
    process.env.OPENAI_BASE_URL !== 'http://127.0.0.1:58114/v1') {
  throw new Error('Only the explicitly assigned v9 pipeline synthetic scope may start');
}
// Preserve the fixed source main and providers; only the assigned complete-pipeline scope may start.
const original = createRequire(path.join(path.resolve(exported), 'package.json'));
original('./dist/main.js');
function fingerprints() {
  const result = {};
  for (const resolved of Object.keys(original.cache).sort()) {
    const relative = path.relative(exported, resolved).replaceAll('\\', '/');
    if (relative.startsWith('../') || path.isAbsolute(relative)) continue;
    const bytes = fs.readFileSync(resolved);
    result[relative] = {bytes: bytes.length, sha256: crypto.createHash('sha256').update(bytes).digest('hex')};
  }
  return result;
}
const startup = fingerprints();
fs.writeFileSync(path.join(outputDirectory, 'runtime-start.json'), JSON.stringify({node: process.version, files: startup}, null, 2)+'\n', {flag: 'wx'});
process.on('exit', () => {
  const ending = fingerprints();
  const changed = Object.keys(startup).filter(key => JSON.stringify(startup[key]) !== JSON.stringify(ending[key]));
  fs.writeFileSync(path.join(outputDirectory, 'runtime-ending.json'), JSON.stringify({node: process.version, files: ending, changed}, null, 2)+'\n', {flag: 'wx'});
});
