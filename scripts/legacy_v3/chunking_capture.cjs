// Execute the fixed original, with logging disabled only. No Python implementation is imported.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const { spawnSync } = require('node:child_process');
const { cases } = require('./chunking_cases.cjs');
const SOURCE_SHA = '96707be645ed649dbf306b2c8585016dbb4f7ebc';
const SOURCE_HASH = '6e517ba24f07f848d65ddb6b7950c659fe1ea96add7b273d46bdecc71d0a0643';
const hash = data => crypto.createHash('sha256').update(data).digest('hex');
const encode = value => JSON.stringify(value, null, 2) + '\n';

async function worker(root) {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const req = createRequire(path.join(root, 'package.json'));
  req('reflect-metadata');
  req('@nestjs/common').Logger.overrideLogger(false);
  const { ConfigService } = req('@nestjs/config');
  const compiled = ['dist/pipeline/chunking.service.js', 'dist/src/pipeline/chunking.service.js']
    .map(name => path.join(root, name)).find(name => fs.existsSync(name));
  const { ChunkingService } = req(compiled);
  let stage = 'constructor';
  try {
    const service = new ChunkingService(new ConfigService(input.config));
    stage = 'chunk';
    const chunks = await service.chunk(input.params);
    process.stdout.write(encode({ id: input.id, ok: true, chunks }));
  } catch (error) {
    process.stdout.write(encode({ id: input.id, ok: false, error: { stage, name: error.name, message: error.message } }));
  }
}

function capture(root, destination) {
  const source = path.join(root, 'src/pipeline/chunking.service.ts');
  const sourceBytes = fs.readFileSync(source);
  // git archive on the configured Windows checkout emits CRLF; verify against
  // the fixed Git blob after this explicit transport conversion, and retain both hashes.
  if (hash(sourceBytes.toString('utf8').replace(/\r\n/g, '\n')) !== SOURCE_HASH) throw new Error('Original source hash mismatch');
  const req = createRequire(path.join(root, 'package.json'));
  const packages = {};
  for (const name of ['@nestjs/common', '@nestjs/config', '@langchain/textsplitters', '@langchain/core']) {
    const filename = req.resolve(name + '/package.json');
    packages[name] = { version: JSON.parse(fs.readFileSync(filename)).version };
  }
  if (packages['@langchain/textsplitters'].version !== '1.0.1' || packages['@langchain/core'].version !== '1.2.5') throw new Error('Dependency version mismatch');
  const splitter = path.join(path.dirname(req.resolve('@langchain/textsplitters/package.json')), 'dist/text_splitter.js');
  if (hash(fs.readFileSync(splitter)) !== 'f2e167c5aebee0d79e3d88ad0f39128b7585444f70566659641b42bb1f140b42') throw new Error('Splitter hash mismatch');
  const compiled = ['dist/pipeline/chunking.service.js', 'dist/src/pipeline/chunking.service.js']
    .find(name => fs.existsSync(path.join(root, name)));
  if (!compiled) throw new Error('Compile the original source first');
  if (fs.existsSync(path.join(destination, 'manifest.json'))) throw new Error('Refusing to overwrite existing evidence');
  fs.mkdirSync(path.join(destination, 'observations'), { recursive: true });
  const inputs = cases();
  const inputBytes = encode(inputs);
  fs.writeFileSync(path.join(destination, 'inputs.json'), inputBytes);
  const env = { ...process.env };
  delete env.RAG_CHUNK_SIZE;
  delete env.RAG_CHUNK_OVERLAP;
  const observations = [];
  for (const input of inputs) {
    const child = spawnSync(process.execPath, [__filename, '--worker', root], {
      input: encode(input), encoding: 'utf8', timeout: 8000, maxBuffer: 4 * 1024 * 1024, env,
    });
    if (child.error || child.status !== 0) throw new Error(`Harness failed for ${input.id}: ${child.error || child.stderr}`);
    const output = JSON.parse(child.stdout);
    const filename = `observations/${input.id}.json`;
    const bytes = encode(output);
    fs.writeFileSync(path.join(destination, filename), bytes);
    observations.push({ id: input.id, file: filename, sha256: hash(bytes) });
    process.stdout.write(`${input.id}: ${output.ok ? output.chunks.length + ' chunks' : output.error.stage + '/' + output.error.name}\n`);
  }
  const manifest = {
    sourceSha: SOURCE_SHA, sourceFile: 'src/pipeline/chunking.service.ts', sourceSha256: SOURCE_HASH,
    sourceExportSha256: hash(sourceBytes), sourceExportNewlines: sourceBytes.includes(Buffer.from('\r\n')) ? 'CRLF' : 'LF',
    lockSha256: hash(fs.readFileSync(path.join(root, 'pnpm-lock.yaml'))),
    compiledFile: compiled, compiledSha256: hash(fs.readFileSync(path.join(root, compiled))),
    splitterSha256: hash(fs.readFileSync(splitter)), node: process.version, platform: process.platform, packages,
    inputs: { file: 'inputs.json', sha256: hash(inputBytes) }, observations,
    scripts: ['chunking_capture.cjs', 'chunking_cases.cjs'].map(file => ({ file, sha256: hash(fs.readFileSync(path.join(__dirname, file))) })),
  };
  fs.writeFileSync(path.join(destination, 'manifest.json'), encode(manifest));
}

if (process.argv[2] === '--worker') worker(path.resolve(process.argv[3])).catch(error => { console.error(error); process.exitCode = 1; });
else {
  if (process.argv.length !== 4) throw new Error('Usage: node chunking_capture.cjs <compiled-original-root> <new-evidence-directory>');
  capture(path.resolve(process.argv[2]), path.resolve(process.argv[3]));
}
