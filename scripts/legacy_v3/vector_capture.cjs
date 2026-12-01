/* Capture fixed original VectorIndexService against a synthetic HTTP endpoint.
 * No service or model API is started outside the child process. No real env is read.
 */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const crypto = require('node:crypto');
const Module = require('node:module');
const { createRequire } = Module;

const root = path.resolve(__dirname, '../..');
const legacy = path.resolve(process.argv[2] || path.join(root, '.local/legacy-v3'));
const destination = path.resolve(process.argv[3] || path.join(root, 'tests/fixtures/contracts/v3/vector'));
const req = createRequire(path.join(legacy, 'package.json'));
const ts = req('typescript');
req('reflect-metadata');
req('@nestjs/common').Logger.overrideLogger(false);
const sourcePath = path.join(legacy, 'src/pipeline/vector-index.service.ts');
const sourceBytes = fs.readFileSync(sourcePath);
const source = ts.transpileModule(sourceBytes.toString('utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
    experimentalDecorators: true, emitDecoratorMetadata: true },
}).outputText;
const compiled = new Module(sourcePath, module);
compiled.filename = sourcePath;
compiled.paths = Module._nodeModulePaths(path.dirname(sourcePath));
compiled._compile(source, sourcePath);
const { VectorIndexService } = compiled.exports;
const RealDate = Date;
global.Date = class extends RealDate {
  constructor(...args) { super(...(args.length ? args : ['2026-12-01T00:00:00.123Z'])); }
  static now() { return RealDate.now(); }
};
const sha256 = value => crypto.createHash('sha256').update(value).digest('hex');
function packageInfo(name, resolver) {
  let folder = path.dirname(resolver.resolve(name));
  while (true) {
    const p = path.join(folder, 'package.json');
    if (fs.existsSync(p)) {
      const data = JSON.parse(fs.readFileSync(p, 'utf8'));
      if (data.name === name) return { name, version: data.version };
    }
    const next = path.dirname(folder);
    if (next === folder) throw new Error(`No package metadata for ${name}`);
    folder = next;
  }
}
const elasticReq = createRequire(req.resolve('@elastic/elasticsearch'));
const chunks = [
  { chunkId:'chunk-A',documentId:'9007199254740993',documentTitle:'标题 🦊',content:'正文\nA',
    chunkIndex:0,totalChunks:2,embedding:[0.25,-0.5,1] },
  { chunkId:'chunk-B',documentId:'9007199254740993',documentTitle:'标题 🦊',content:'正文 B',
    chunkIndex:1,totalChunks:2,heading:'',categoryId:'',authorId:null,teamId:'7',docStatus:0,
    publishTime:'2026-11-30T00:00:00.000Z',embedding:[] },
];
const errorBody = (type, reason) => ({error:{root_cause:[{type,reason}],type,reason},status:400});

async function capture(name) {
  const requests = [];
  let exists = name !== 'missing_index' && name !== 'create_race' && name !== 'create_failure';
  const start = performance.now();
  const server = http.createServer(async (incoming, response) => {
    const data = [];
    for await (const piece of incoming) data.push(piece);
    const raw = Buffer.concat(data);
    requests.push({method:incoming.method,url:incoming.url,headers:incoming.headers,
      bodyUtf8:raw.toString('utf8'),bodyBase64:raw.toString('base64'),atMs:performance.now()-start});
    response.setHeader('x-elastic-product','Elasticsearch');
    response.setHeader('content-type','application/json');
    const send = (status, body) => { response.statusCode=status; response.end(JSON.stringify(body)); };
    if (name === 'connection_reset') { incoming.socket.destroy(); return; }
    if (name === 'timeout') return;
    if (incoming.url.startsWith('/_cluster/health')) {
      if (name.startsWith('health_')) {
        const status = Number(name.slice(7));
        send(status,errorBody('synthetic_error','health failed')); return;
      }
      send(200,{status:'red'}); return;
    }
    if (incoming.method === 'HEAD') { send(exists?200:404,{}); return; }
    if (incoming.method === 'PUT') {
      if (name === 'create_race') {
        exists=true; send(400,errorBody('resource_already_exists_exception','already exists')); return;
      }
      if (name === 'create_failure') { send(400,errorBody('mapper_parsing_exception','invalid dims')); return; }
      exists=true;send(200,{acknowledged:true});return;
    }
    if (incoming.url.startsWith('/kh_chunk/_delete_by_query')) {
      if (name === 'delete_failure') { send(500,errorBody('synthetic_error','delete failed'));return; }
      if (name === 'delete_missing') { send(404,errorBody('index_not_found_exception','missing'));return; }
      send(200,{deleted:2});return;
    }
    if (incoming.url.startsWith('/_bulk')) {
      const items = [{index:{_id:'chunk-A',status:201}},{index:{_id:'chunk-B',status:201}}];
      if (name === 'bulk_partial') items[1].index.error={type:'mapper_parsing_exception',reason:'bad vector'};
      send(200,{errors:name==='bulk_partial'||name==='bulk_empty_errors',items});return;
    }
    send(500,{error:'unexpected request'});
  });
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  const node = `http://127.0.0.1:${server.address().port}`;
  const values = {ELASTICSEARCH_NODE:name==='invalid_url'?'not a URL':node,
    ELASTICSEARCH_ENABLED:name==='disabled'?'false':'true',EMBEDDING_DIMENSION:3};
  const service = new VectorIndexService({get:(key,fallback) => key in values?values[key]:fallback});
  const steps = [];
  const run = async (label, fn) => {
    try { await fn(); steps.push({label,error:null}); }
    catch(error) { steps.push({label,error:{name:error.name,message:error.message}}); }
  };
  try {
    await run('initialize',() => service.onModuleInit());
    if (!['connection_reset','timeout'].includes(name) && !name.startsWith('health_') && name!=='invalid_url') {
      await run('delete',() => service.deleteByDocId('9007199254740993'));
      const input = name==='nonfinite' ? [{...chunks[0],embedding:[NaN,Infinity,-Infinity]}] : chunks;
      await run('index',() => service.indexChunks(input));
      await run('empty_index',() => service.indexChunks([]));
    }
  } finally {
    // The original init catch discards its client; clean the probe's sockets only.
    await run('close',() => service.onModuleDestroy());
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  }
  const out={name,inputChunks:name==='nonfinite'?null:chunks,steps,requests,
    elapsedMs:performance.now()-start};
  fs.writeFileSync(path.join(destination,`${name}.json`),JSON.stringify(out,null,2)+'\n');
  return {name,file:`${name}.json`,sha256:sha256(fs.readFileSync(path.join(destination,`${name}.json`))),
    requests:requests.length,elapsedMs:out.elapsedMs};
}

(async () => {
  fs.mkdirSync(destination,{recursive:true});
  const names = ['missing_index','existing_index','disabled','create_race','create_failure',
    'delete_failure','delete_missing','bulk_partial','bulk_empty_errors','nonfinite',
    'health_429','health_500','health_502','health_503','health_504','connection_reset'];
  if (process.argv.includes('--timeout')) names.push('timeout');
  const captures=[];
  for (const name of names) { captures.push(await capture(name)); console.log(name,captures.at(-1).requests); }
  const manifest={sourceCommit:'96707be645ed649dbf306b2c8585016dbb4f7ebc',
    sourceFile:'src/pipeline/vector-index.service.ts',sourceSha256:sha256(sourceBytes),
    node:process.version,packages:[packageInfo('@elastic/elasticsearch',req),packageInfo('@elastic/transport',elasticReq)],
    recipeSha256:sha256(fs.readFileSync(__filename)),clock:'2026-12-01T00:00:00.123Z',captures};
  fs.writeFileSync(path.join(destination,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
})().catch(error => { console.error(error);process.exitCode=1; });
