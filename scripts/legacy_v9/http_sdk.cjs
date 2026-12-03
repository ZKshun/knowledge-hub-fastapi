'use strict';
// Direct fixed Nest ValidationPipe/guards: no app bootstrap, services or network.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');

function encode(value) {
  if (value === undefined) return {__undefined: true};
  if (typeof value === 'number' && !Number.isFinite(value)) return {__number: String(value)};
  if (Array.isArray(value)) return value.map(encode);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k,v]) => [k,encode(v)]));
  return value;
}
function errorValue(error) {
  return encode({name: error.name, message: error.message,
    status: error.getStatus?.(), response: error.getResponse?.()});
}
async function transform(pipe, entry, metadata) {
  try { return {name: entry.name, ok: true, value: encode(await pipe.transform(entry.undefined ? undefined : entry.value, metadata))}; }
  catch (error) { return {name: entry.name, ok: false, error: errorValue(error)}; }
}
async function guardCall(guard, context) {
  try { return {ok: true, value: await guard.canActivate(context)}; }
  catch (error) { return {ok: false, error: errorValue(error)}; }
}
function fingerprints(exported) {
  const dependencies = {};
  for (const resolved of Object.keys(require.cache).sort()) {
    const relative = path.relative(exported,resolved).replaceAll('\\','/');
    if (relative.startsWith('../') || path.isAbsolute(relative)) continue;
    try {
      const bytes = fs.readFileSync(resolved);
      dependencies[relative] = {bytes: bytes.length, sha256: crypto.createHash('sha256').update(bytes).digest('hex')};
    } catch (error) { dependencies[relative] = {error: error.code || error.name}; }
  }
  return dependencies;
}
async function main() {
  const [exported, inputPath, outputPath] = process.argv.slice(2);
  if (fs.existsSync(outputPath)) throw new Error('Output already exists');
  const original = createRequire(path.join(path.resolve(exported), 'package.json'));
  process.on('exit', () => {
    fs.writeFileSync(path.join(path.dirname(outputPath),'sdk-dependencies-ending.json'),
      JSON.stringify(fingerprints(exported),null,2)+'\n',{flag:'wx'});
  });
  original('reflect-metadata');
  const {ValidationPipe} = original('@nestjs/common');
  const {Reflector} = original('@nestjs/core');
  const {RolesGuard} = original('./dist/auth/roles.guard.js');
  const {PermissionsGuard} = original('./dist/auth/permissions.guard.js');
  const {JwtAuthGuard} = original('./dist/auth/jwt-auth.guard.js');
  const {ROLES_KEY} = original('./dist/auth/decorators/roles.decorator.js');
  const {PERMISSIONS_KEY} = original('./dist/auth/decorators/require-permission.decorator.js');
  const {IS_PUBLIC_KEY} = original('./dist/auth/decorators/public.decorator.js');
  const input = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  const pipe = new ValidationPipe({whitelist: true, transform: true, forbidNonWhitelisted: true});
  for (const entry of input.dtos) original(`./dist/${entry.module}.js`);
  const {AuthController} = original('./dist/auth/auth.controller.js');
  const {TeamController} = original('./dist/team/team.controller.js');
  const dependenciesBefore = fingerprints(exported);
  fs.writeFileSync(path.join(path.dirname(outputPath),'sdk-dependencies-before.json'),
    JSON.stringify(dependenciesBefore,null,2)+'\n',{flag:'wx'});
  const dtos = [];
  for (const entry of input.dtos) {
    const metatype = original(`./dist/${entry.module}.js`)[entry.dto];
    if (!metatype) throw new Error(`Unknown fixed DTO ${entry.dto}`);
    dtos.push(await transform(pipe, entry, {type: entry.type, metatype}));
  }
  const metadata = {};
  const queries = [['verifyEmail', AuthController, 'verifyEmail', 0, 'query', 'token'],
    ['rootOnly', TeamController, 'getTree', 0, 'query', 'rootOnly'],
    ['teamId', TeamController, 'addMembers', 0, 'param', 'id'],
    ['addMembers', TeamController, 'addMembers', 1, 'body', undefined],
    ['removeMembers', TeamController, 'removeMembers', 1, 'body', undefined]];
  const primitives = [], rawMembers = [];
  for (const [name, controller, method, index, type, data] of queries) {
    const types = Reflect.getMetadata('design:paramtypes', controller.prototype, method);
    if (!types?.[index]) throw new Error(`Missing actual compiled metadata ${name}`);
    metadata[name] = types.map(t => t.name);
    for (const entry of type === 'body' ? input.rawMembers : input.primitives) {
      const row = await transform(pipe, entry, {type, data, metatype: types[index]});
      (type === 'body' ? rawMembers : primitives).push({probe: name, ...row});
    }
  }
  metadata.tree = {public: Reflect.getMetadata(IS_PUBLIC_KEY, TeamController.prototype.getTree),
    classRoles: Reflect.getMetadata(ROLES_KEY, TeamController),
    handlerRoles: encode(Reflect.getMetadata(ROLES_KEY, TeamController.prototype.getTree))};
  const reflector = new Reflector();
  const roles = new RolesGuard(reflector), permissions = new PermissionsGuard(reflector), jwt = new JwtAuthGuard(reflector);
  const guards = [];
  for (const entry of input.guards) {
    class Target {}
    const handler = function syntheticHandler() {};
    for (const [field,key,target] of [['classRoles',ROLES_KEY,Target], ['handlerRoles',ROLES_KEY,handler],
      ['classPermissions',PERMISSIONS_KEY,Target], ['handlerPermissions',PERMISSIONS_KEY,handler],
      ['public',IS_PUBLIC_KEY,handler]]) {
      if (Object.hasOwn(entry.metadata, field)) Reflect.defineMetadata(key, entry.metadata[field], target);
    }
    const request = entry.user === null ? {} : {user: entry.user};
    const context = {getHandler: () => handler, getClass: () => Target,
      switchToHttp: () => ({getRequest: () => request})};
    const row = {name: entry.name, roles: await guardCall(roles,context), permissions: await guardCall(permissions,context)};
    if (entry.metadata.public) row.jwtPublic = await guardCall(jwt,context);
    guards.push(row);
  }
  const dependencies = fingerprints(exported);
  const changed = Object.keys(dependenciesBefore).filter(key => JSON.stringify(dependenciesBefore[key]) !== JSON.stringify(dependencies[key]));
  if (changed.length) throw new Error(`SDK bytes changed during capture: ${changed}`);
  fs.writeFileSync(outputPath, JSON.stringify({node: process.version, dependenciesBefore, dependencies, metadata, dtos, primitives, rawMembers, guards},null,2)+'\n',{flag:'wx'});
  process.stdout.write(JSON.stringify({dtos:dtos.length, primitives:primitives.length,rawMembers:rawMembers.length,guards:guards.length})+'\n');
}
main().catch(error => {process.stderr.write(error.stack+'\n');process.exitCode=1;});
