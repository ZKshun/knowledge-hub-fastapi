'use strict';
// Provenance-only loader; callers determine which explicitly isolated ports are used.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const SOURCE = '7c36ac86e3860f240c0dc9740177c6d505aaff52';
const sha = bytes => crypto.createHash('sha256').update(bytes).digest('hex');

function tag(value) {
  if (value === undefined) return { $js: 'undefined' };
  if (typeof value === 'number' && !Number.isFinite(value)) return { $js: String(value) };
  if (Buffer.isBuffer(value)) return { $bytes: value.toString('base64') };
  if (Array.isArray(value)) return value.map(tag);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, tag(item)]));
  }
  return value;
}

function sdk(req, name, files) {
  const entry = req.resolve(name);
  let directory = path.dirname(entry);
  while (true) {
    const packagePath = path.join(directory, 'package.json');
    if (fs.existsSync(packagePath)) {
      const metadata = JSON.parse(fs.readFileSync(packagePath));
      if (metadata.name === name) {
        const hashes = { 'package.json': sha(fs.readFileSync(packagePath)) };
        for (const file of files) hashes[file] = sha(fs.readFileSync(path.join(directory, file)));
        return { version: metadata.version, entrySha256: sha(fs.readFileSync(entry)), files: hashes };
      }
    }
    const parent = path.dirname(directory);
    if (parent === directory) throw new Error('Missing SDK root: ' + name);
    directory = parent;
  }
}

function sourceInfo(exported, manifestPath) {
  if (path.basename(exported) !== 'legacy-v8' || fs.existsSync(path.join(exported, '.env'))) {
    throw new Error('Require fixed isolated legacy-v8 without implicit .env');
  }
  if (process.version !== 'v22.23.2') throw new Error('Require Node v22.23.2');
  const bytes = fs.readFileSync(manifestPath), manifest = JSON.parse(bytes);
  if (manifest.source_commit !== SOURCE || manifest.source_files.length !== 85 ||
      manifest.compiled_files.length !== 232) throw new Error('Unexpected fixed source build');
  for (const item of [...manifest.source_files, ...manifest.compiled_files]) {
    if (sha(fs.readFileSync(path.join(exported, item.path))) !== item.sha256) {
      throw new Error('Changed fixed source/build: ' + item.path);
    }
  }
  const req = createRequire(path.join(exported, 'package.json'));
  req('reflect-metadata');
  const dependencies = {
    ioredis: sdk(req, 'ioredis', ['built/Redis.js', 'built/redis/RedisOptions.js',
      'built/redis/event_handler.js', 'built/Command.js', 'built/connectors/StandaloneConnector.js']),
    mailer: sdk(req, '@nestjs-modules/mailer', ['dist/mailer.service.js']),
  };
  // Resolve nodemailer from the actually linked mailer dependency, not an unrelated optional lock row.
  const mailerRequire = createRequire(req.resolve('@nestjs-modules/mailer'));
  dependencies.nodemailer = sdk(mailerRequire, 'nodemailer', ['lib/smtp-transport/index.js',
    'lib/smtp-connection/index.js', 'lib/mail-composer/index.js', 'lib/mime-node/index.js']);
  return {
    req, bytes,
    provenance: { sourceCommit: SOURCE, node: process.version, sourceBuildSha256: sha(bytes),
      sourceFiles: manifest.source_files.length, compiledFiles: manifest.compiled_files.length,
      dependencies },
  };
}

function artifacts(output, observations, source, recipes, boundary) {
  const text = JSON.stringify(tag({ boundary, observations }), null, 2) + '\n';
  fs.writeFileSync(path.join(output, 'observed.json'), text, { flag: 'wx' });
  fs.writeFileSync(path.join(output, 'source-build-manifest.json'), source.bytes, { flag: 'wx' });
  fs.writeFileSync(path.join(output, 'manifest.json'), JSON.stringify({
    ...source.provenance, boundary, cases: observations.length, observedSha256: sha(text),
    recipes: Object.fromEntries(recipes.map(file => [path.basename(file), sha(fs.readFileSync(file))])),
  }, null, 2) + '\n', { flag: 'wx' });
}

async function outcome(operation) {
  try { return { ok: true, value: tag(await operation()) }; }
  catch (error) {
    return { ok: false, error: { name: error.name, message: error.message,
      properties: tag(Object.fromEntries(Object.entries(error).filter(([key]) => key !== 'stack'))),
      status: typeof error.getStatus === 'function' ? error.getStatus() : undefined } };
  }
}

module.exports = { SOURCE, sha, tag, sourceInfo, artifacts, outcome };
