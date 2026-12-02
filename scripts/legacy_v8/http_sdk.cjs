/* Exact fixed v8 ValidationPipe; no application service or network is invoked. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');

function encode(value) {
  if (value === undefined) return {__undefined: true};
  if (typeof value === 'number' && !Number.isFinite(value)) return {__number: String(value)};
  if (Array.isArray(value)) return value.map(encode);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, encode(v)]));
  return value;
}

function errorValue(error) {
  return {name: error.name, message: error.message,
    status: error.getStatus?.(), response: error.getResponse?.()};
}

async function main() {
  const [exported, inputPath, outputPath] = process.argv.slice(2);
  if (fs.existsSync(outputPath)) throw new Error('Output already exists');
  const original = createRequire(path.join(exported, 'package.json'));
  original('reflect-metadata');
  const {ValidationPipe} = original('@nestjs/common');
  const pipe = new ValidationPipe({whitelist: true, transform: true, forbidNonWhitelisted: true});
  const input = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  const dtos = [];
  const loaded = new Set();
  for (const entry of input.dtos) {
    const modulePath = `./dist/${entry.module}.js`;
    loaded.add(modulePath);
    const metatype = original(modulePath)[entry.dto];
    if (!metatype) throw new Error(`Unknown fixed DTO ${entry.dto}`);
    try {
      const result = await pipe.transform(entry.undefined ? undefined : entry.value,
        {type: entry.type, metatype});
      dtos.push({name: entry.name, ok: true, value: encode(result)});
    } catch (error) {
      dtos.push({name: entry.name, ok: false, error: errorValue(error)});
    }
  }
  const {AuthController} = original('./dist/auth/auth.controller.js');
  loaded.add('./dist/auth/auth.controller.js');
  const types = Reflect.getMetadata('design:paramtypes', AuthController.prototype, 'verifyEmail');
  if (!types || types.length !== 1 || types[0] !== String) throw new Error('Unexpected fixed verifyEmail metadata');
  const primitives = [];
  for (const entry of input.primitives) {
    try {
      const result = await pipe.transform(entry.undefined ? undefined : entry.value,
        {type: 'query', data: 'token', metatype: types[0]});
      primitives.push({name: entry.name, ok: true, value: encode(result)});
    } catch (error) {
      primitives.push({name: entry.name, ok: false, error: errorValue(error)});
    }
  }
  const files = [...loaded, '@nestjs/common/pipes/validation.pipe.js',
    'class-validator/cjs/validation/ValidationExecutor.js',
    'class-validator/cjs/decorator/common/IsOptional.js',
    'class-validator/cjs/decorator/string/MinLength.js',
    'class-transformer/cjs/TransformOperationExecutor.js'];
  const dependencies = {};
  for (const file of files) {
    const resolved = original.resolve(file);
    const bytes = fs.readFileSync(resolved);
    dependencies[file] = {path: path.relative(exported, resolved).replaceAll('\\', '/'),
      bytes: bytes.length, sha256: crypto.createHash('sha256').update(bytes).digest('hex')};
  }
  fs.writeFileSync(outputPath, JSON.stringify({node: process.version, dependencies,
    verifyEmailParamTypes: types.map(type => type.name), dtos, primitives}, null, 2) + '\n', {flag: 'wx'});
  process.stdout.write(JSON.stringify({dtos: dtos.length, primitives: primitives.length}) + '\n');
}
main().catch(error => {process.stderr.write(error.stack + '\n'); process.exitCode = 1;});
