/* Fixed original DTO and Passport direct capture. No application service is replaced. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');

async function main() {
  const [exported, inputPath, outputPath] = process.argv.slice(2);
  if (fs.existsSync(outputPath)) throw new Error('Output already exists');
  const original = createRequire(path.join(exported, 'package.json'));
  const {ValidationPipe} = original('@nestjs/common');
  const dto = original('./dist/auth/dto/auth.dto.js');
  const review = original('./dist/document/dto/review.dto.js');
  const passportJwt = original('passport-jwt');
  const passportRequire = createRequire(original.resolve('passport-jwt'));
  const authHeader = passportRequire('./auth_header');
  const pipe = new ValidationPipe({whitelist: true, transform: true, forbidNonWhitelisted: true});
  const input = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  const dtos = [];
  for (const entry of input.dtos) {
    const metatype = {...dto, ...review}[entry.dto];
    if (!metatype) throw new Error(`Unknown original DTO ${entry.dto}`);
    try {
      const value = await pipe.transform(entry.undefined ? undefined : entry.value, {type: 'body', metatype});
      dtos.push({name: entry.name, ok: true, value: value === undefined ? {__undefined: true} : value});
    } catch (error) {
      dtos.push({name: entry.name, ok: false, error: {name: error.name, message: error.message,
        status: error.getStatus?.(), response: error.getResponse?.()}});
    }
  }
  const headers = input.headers.map(value => ({value, parsed: authHeader.parse(value),
    token: passportJwt.ExtractJwt.fromAuthHeaderAsBearerToken()({headers: {authorization: value}})}));
  const files = ['@nestjs/common/pipes/validation.pipe.js', 'class-validator/cjs/validation/ValidationExecutor.js',
    'class-validator/cjs/decorator/string/MinLength.js', 'class-validator/cjs/decorator/string/IsEmail.js',
    'passport-jwt/lib/auth_header.js', 'passport-jwt/lib/extract_jwt.js'];
  const dependencies = {};
  for (const file of files) {
    dependencies[file] = crypto.createHash('sha256').update(fs.readFileSync(original.resolve(file))).digest('hex');
  }
  fs.writeFileSync(outputPath, JSON.stringify({node: process.version, dependencies, dtos, headers}, null, 2) + '\n', {flag: 'wx'});
  process.stdout.write(JSON.stringify({dtos: dtos.length, headers: headers.length}) + '\n');
}
main().catch(error => {process.stderr.write(error.stack + '\n'); process.exitCode = 1;});
