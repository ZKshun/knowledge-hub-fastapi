'use strict';
// Fixed v7 provenance only. Loading this module does not open any service connection.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const SOURCE = '84bc6b1054354b3b5bdff9a24e11f82fdbf07160';
const sha = value => crypto.createHash('sha256').update(value).digest('hex');

function sourceInfo(exported, manifestPath) {
  if (path.basename(exported) !== 'legacy-v7' || fs.existsSync(path.join(exported, '.env'))) {
    throw new Error('Only fixed legacy-v7 without an implicit .env is allowed');
  }
  if (process.version !== 'v22.23.2') throw new Error('Fixed Node v22.23.2 is required');
  const bytes = fs.readFileSync(manifestPath), manifest = JSON.parse(bytes);
  if (manifest.source_commit !== SOURCE || manifest.source_files.length !== 68 ||
      manifest.compiled_files.length !== 181) throw new Error('Unexpected fixed v7 build');
  for (const item of [...manifest.source_files, ...manifest.compiled_files]) {
    if (sha(fs.readFileSync(path.join(exported, item.path))) !== item.sha256) {
      throw new Error('Changed fixed build: ' + item.path);
    }
  }
  const gitHashes = {
    'src/document/document.service.ts': 'bb760061678e5a29da73c193a6aef26d0c4778a95874b7e20eeed4e5577a8d3e',
    'src/document/document-review.service.ts': '2e7bd566589636b1b638284f31fe99d01db9e01bdaf4d1f136be97511f1c3e07',
    'src/document/document.controller.ts': 'eff9f09f3876e83c695852c35f6e23a8a8e4aa66cad2f0cbf7a1294a794f0093',
    'src/document/dto/review.dto.ts': 'f855d11bb00fec12100867ae69aa95799d2925abc50d95fb26230a19b02b9b64',
    'pnpm-lock.yaml': '21eac75a9fe6f063df7938e70ae2416c67a495f50095fc3781a24eabf66cdfb5',
  };
  for (const [file, digest] of Object.entries(gitHashes)) {
    if (sha(fs.readFileSync(path.join(exported, file), 'utf8').replace(/\r\n/g, '\n')) !== digest) {
      throw new Error('Changed fixed Git source: ' + file);
    }
  }
  const req = createRequire(path.join(exported, 'package.json'));
  req('reflect-metadata');
  req('@nestjs/common').Logger.overrideLogger(false);
  const dependencies = {};
  for (const name of ['typeorm', 'pg', 'mongoose', '@nestjs/common']) {
    const entry = req.resolve(name);
    let directory = path.dirname(entry), packageFile;
    while (true) {
      const candidate = path.join(directory, 'package.json');
      if (fs.existsSync(candidate) && JSON.parse(fs.readFileSync(candidate)).name === name) {
        packageFile = candidate;
        break;
      }
      const parent = path.dirname(directory);
      if (parent === directory) throw new Error('Cannot locate SDK package: ' + name);
      directory = parent;
    }
    const metadata = JSON.parse(fs.readFileSync(packageFile));
    dependencies[name] = {
      version: metadata.version,
      packageSha256: sha(fs.readFileSync(packageFile)),
      entrySha256: sha(fs.readFileSync(entry)),
    };
    for (const relative of name === 'typeorm' ?
      ['persistence/EntityPersistExecutor.js', 'persistence/SubjectExecutor.js',
        'persistence/SubjectChangedColumnsComputer.js'] :
      name === 'pg' ? ['lib/utils.js'] : []) {
      dependencies[name][relative] = sha(fs.readFileSync(path.join(directory, relative)));
    }
  }
  return {
    req, buildBytes: bytes,
    provenance: {
      sourceCommit: SOURCE, node: process.version, sourceBuildSha256: sha(bytes),
      sourceFiles: 68, compiledFiles: 181, gitSourceSha256: gitHashes, dependencies,
    },
  };
}

function tag(value) {
  if (value === undefined) return { $js: 'undefined' };
  if (value instanceof Date) return { $date: value.toISOString() };
  if (value && value._bsontype === 'ObjectId') return { $oid: value.toHexString() };
  if (typeof value === 'number' && !Number.isFinite(value)) return { $js: String(value) };
  if (Array.isArray(value)) return value.map(tag);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, tag(item)]));
  }
  return value;
}

function decode(value) {
  if (value && typeof value === 'object' && value.$js === 'undefined' &&
      Object.keys(value).length === 1) return undefined;
  if (Array.isArray(value)) return value.map(decode);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, decode(item)]));
  }
  return value;
}

function writeArtifacts(output, payload, source, recipePaths) {
  const bytes = JSON.stringify(tag(payload), null, 2) + '\n';
  fs.writeFileSync(path.join(output, 'observed.json'), bytes, { flag: 'wx' });
  fs.writeFileSync(path.join(output, 'manifest.json'), JSON.stringify({
    ...source.provenance,
    observedSha256: sha(bytes),
    captureLinesSha256: sha(fs.readFileSync(path.join(output, 'capture.jsonl'))),
    recipes: Object.fromEntries(recipePaths.map(file => [
      path.basename(file), sha(fs.readFileSync(file)),
    ])),
    counts: {
      controller: payload.controller.length,
      storage: payload.observations.length,
    },
    boundary: payload.boundary,
  }, null, 2) + '\n', { flag: 'wx' });
}
module.exports = { SOURCE, sha, sourceInfo, tag, decode, writeArtifacts };
