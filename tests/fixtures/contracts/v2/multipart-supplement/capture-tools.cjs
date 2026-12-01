'use strict';

// Direct source-tool probes only: never import AppModule or start HTTP/database clients.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');

const SOURCE_SHA = '4e4610079bf9fe43d7ee3bf9e2765996556a91e1';
const sha256 = (data) => crypto.createHash('sha256').update(data).digest('hex');
const readJson = (file) => JSON.parse(fs.readFileSync(file, 'utf8'));
const inside = (parent, child) => {
  const relative = path.relative(parent, child);
  return relative === '' || (!relative.startsWith(`..${path.sep}`)
    && relative !== '..' && !path.isAbsolute(relative));
};

async function main() {
  if (process.argv.length !== 4) {
    throw new Error('Usage: node capture-tools.cjs ORIGINAL_EXPORT NEW_OUTPUT_DIRECTORY');
  }
  const source = fs.realpathSync(path.resolve(process.argv[2]));
  const requestedOutput = path.resolve(process.argv[3]);
  if (fs.existsSync(requestedOutput)) throw new Error('Output directory already exists');
  // Resolve the existing parent to detect symlinks into the export or evidence directory.
  const output = path.join(fs.realpathSync(path.dirname(requestedOutput)),
    path.basename(requestedOutput));
  const evidence = fs.realpathSync(__dirname);
  if (inside(source, output) || inside(evidence, output)) {
    throw new Error('Output must be outside the original export and accepted evidence');
  }
  const manifest = readJson(path.join(evidence, 'manifest.json'));
  if (manifest.source_sha !== SOURCE_SHA || process.version !== manifest.node) {
    throw new Error('Fixed source SHA or Node version does not match');
  }
  for (const [name, expected] of Object.entries(manifest.files)) {
    if (sha256(fs.readFileSync(path.join(evidence, name))) !== expected) {
      throw new Error(`Accepted evidence/tool hash mismatch: ${name}`);
    }
  }
  for (const [name, expected] of Object.entries(manifest.source_guards)) {
    const file = fs.realpathSync(path.join(source, name));
    if (!inside(source, file) || sha256(fs.readFileSync(file)) !== expected) {
      throw new Error(`Original source/dependency hash mismatch: ${name}`);
    }
  }
  const utilsName = 'node_modules/.pnpm/busboy@1.6.0/node_modules/busboy/lib/utils.js';
  const appendName = 'node_modules/.pnpm/append-field@1.0.0/node_modules/append-field/index.js';
  const parsePathName = 'node_modules/.pnpm/append-field@1.0.0/node_modules/append-field/lib/parse-path.js';
  const dtoName = 'dist/document/dto/upload-parse.dto.js';
  const req = createRequire(path.join(source, 'package.json'));
  const utils = req(path.join(source, utilsName));
  const appendField = req(path.join(source, appendName));
  req('reflect-metadata');
  const { ValidationPipe } = req('@nestjs/common');
  const { UploadParseDto } = req(path.join(source, dtoName));
  const pipe = new ValidationPipe({
    whitelist: true, transform: true, forbidNonWhitelisted: true,
  });
  const common = {
    source_sha: SOURCE_SHA,
    node: process.version,
    busboy: manifest.busboy,
    source_utils_sha256: manifest.source_guards[utilsName],
  };
  const charsets = {
    ...common,
    cases: readJson(path.join(evidence, 'charsets.json')).cases.map((recipe) => {
      const { sample, input_base64, charset } = recipe;
      const value = utils.getDecoder(charset)(Buffer.from(input_base64, 'base64'), 0);
      return {
        sample, input_base64, charset,
        result: value === undefined ? { kind: 'undefined' } : { kind: 'string', value },
      };
    }),
  };
  const parameters = {
    ...common,
    cases: readJson(path.join(evidence, 'parameters.json')).cases.map((recipe) => {
      const { name, kind, raw } = recipe;
      let result;
      if (kind === 'disposition') result = utils.parseDisposition(raw, (value) => value);
      else if (kind === 'content-type') result = utils.parseContentType(raw);
      else throw new Error(`Unknown parameter recipe: ${kind}`);
      return { name, kind, raw, result: result === undefined ? null : result };
    }),
  };
  const fieldCases = [];
  for (const recipe of readJson(path.join(evidence, 'fields.json')).cases) {
    const { name, value } = recipe;
    const mapped_fields = Object.create(null);
    appendField(mapped_fields, name, value);
    let result;
    try {
      result = { ok: true, value: await pipe.transform(mapped_fields,
        { metatype: UploadParseDto, type: 'body' }) };
    } catch (error) {
      result = { ok: false, status: error.getStatus(), body: error.getResponse() };
    }
    fieldCases.push({ name, value, mapped_fields, result });
  }
  const fields = {
    source_sha: SOURCE_SHA,
    node: process.version,
    append_field: manifest.append_field,
    source_parse_path_sha256: manifest.source_guards[parsePathName],
    compiled_dto_sha256: manifest.source_guards[dtoName],
    cases: fieldCases,
  };
  // Finish all guards and calls before creating any output. Never overwrite an existing file.
  fs.mkdirSync(output);
  for (const [name, observation] of Object.entries({
    'charsets.json': charsets, 'parameters.json': parameters, 'fields.json': fields,
  })) {
    const bytes = Buffer.from(`${JSON.stringify(observation, null, 2)}\n`, 'utf8');
    fs.writeFileSync(path.join(output, name), bytes, { flag: 'wx' });
    console.log(`${name} ${sha256(bytes)}`);
  }
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
