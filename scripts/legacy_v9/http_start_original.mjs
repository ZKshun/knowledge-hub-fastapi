// Load the fixed exported main without altering its source or application providers.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {createRequire} from 'node:module';

const [exported, outputDirectory] = process.argv.slice(2);
const scopes = new Map([
  ['43124', 'knowledge_hub_legacy_v9_http'],
  ['43125', 'knowledge_hub_legacy_v9_http_verify'],
  ['43126', 'knowledge_hub_legacy_v9_http_no_review'],
]);
if (!exported || !outputDirectory || !fs.existsSync(outputDirectory) || fs.existsSync(path.join(exported, '.env')) ||
    scopes.get(process.env.PORT) !== process.env.POSTGRES_DB ||
    process.env.POSTGRES_HOST !== '127.0.0.1' || process.env.POSTGRES_PORT !== '55432' ||
    process.env.REDIS_HOST !== '127.0.0.1' || process.env.REDIS_PORT !== '56380' ||
    process.env.MAIL_HOST !== '127.0.0.1' || process.env.MAIL_PORT !== '58118') {
  throw new Error('Only the explicitly assigned v9 HTTP synthetic scope may start');
}
// The source creates Redis and Mailer even with the optional document pipeline off.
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
