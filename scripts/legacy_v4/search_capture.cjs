/* Fixed v4 SearchIndexService against a real loopback HTTP endpoint.
 * Synthetic inputs only; never loads .env. Run after the fixed build manifest exists.
 */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const root = path.resolve(__dirname, '../..');
const legacy = path.resolve(process.argv[2] || path.join(root, '.local/legacy-v4'));
const destination = path.resolve(process.argv[3] || path.join(root, 'tests/fixtures/contracts/v4/search'));
const req = createRequire(path.join(legacy, 'package.json'));
req('reflect-metadata');
const compiledPath = ['dist/src/pipeline/search-index.service.js', 'dist/pipeline/search-index.service.js']
  .map(name => path.join(legacy, name)).find(name => fs.existsSync(name));
if (!compiledPath) throw new Error('Build the fixed v4 original before capture');
const { SearchIndexService } = req(compiledPath);
req('@nestjs/common').Logger.overrideLogger(false);
const RealDate = Date;
const clock = '2026-12-01T00:00:00.123Z';
global.Date = class extends RealDate {
  constructor(...args) { super(...(args.length ? args : [clock])); }
  static now() { return RealDate.now(); }
};
const sha = value => crypto.createHash('sha256').update(value).digest('hex');
const errorBody = (kind, reason) => ({error:{root_cause:[{type:kind, reason}],type:kind,reason},status:400});
const normal = {id:'v4-search-wire', title:'标题 🦊',content:'A\nB',customCamel:'retained'};
const cases = [];
for (const scenario of ['existing','missing','disabled','disabled_invalid_url','invalid_url',
  'health_null','health_no_status','health_500','health_503','exists_500','create_race','create_failure',
  'index_400','index_503','delete_404','delete_404_empty','delete_500','delete_message404',
  'delete_false','delete_zero','delete_number','delete_null','delete_array','delete_object']) {
  cases.push({name:scenario,scenario,document:normal,id:'v4-search-wire'});
}
for (const [label, id] of [['missing',undefined],['null',null],['zero',0],['false',false],['empty',''],
  ['empty_array',[]],['array',['a',null,'b']],['object',{}],['bad_to_string',{toString:1}],
  ['punctuation',"a,b/c d!'()*中文🦊"],['lone_surrogate','\ud800']]) {
  cases.push({name:`id_${label}`,scenario:'existing',document:{id,title:'id probe'},id});
}
for (const [label,document] of [['missing',undefined],['null',null],['empty_object',{}],
  ['empty_array',[]],['array',['one','🦊']],['string','A🦊'],['true',true],['number',17],
  ['zero',0],['false',false],['empty',''],['overwrite',{id:'v4-search-wire',indexedAt:'old',title:'new'}],
  ['integer_keys',{'12':'twelve','2':'two',id:'v4-search-wire','01':'one',nested:{'5':5,'1':1}}]]) {
  cases.push({name:`shape_${label}`,scenario:'existing',document,id:'v4-search-wire'});
}
cases.push({name:'disabled_bad_id',scenario:'disabled',document:{id:{toString:1}},id:{toString:1}});
cases.push({name:'disabled_null_document',scenario:'disabled',document:null,id:null});

function outputValue(value) { return value === undefined ? {kind:'undefined'} : {kind:'json',value}; }
async function capture(input) {
  const requests = [], logs = [], steps = [];
  const scenario = input.scenario;
  const server = http.createServer(async (request,response) => {
    const data = [];
    for await (const part of request) data.push(part);
    const raw = Buffer.concat(data);
    requests.push({method:request.method,url:request.url,bodyUtf8:raw.toString('utf8'),
      bodyBase64:raw.toString('base64'),headers:request.headers});
    response.setHeader('x-elastic-product','Elasticsearch');
    response.setHeader('content-type','application/json');
    const send = (status,body) => { response.statusCode=status; response.end(body===undefined?'':JSON.stringify(body)); };
    if (request.url === '/_cluster/health') {
      if (scenario==='health_null') return send(200,null);
      if (scenario==='health_no_status') return send(200,{});
      if (scenario==='health_500'||scenario==='health_503')
        return send(Number(scenario.slice(7)),errorBody('synthetic_error','health failed'));
      return send(200,{status:'red'});
    }
    if (request.method==='HEAD')
      return send(scenario==='exists_500'?500:['missing','create_race','create_failure'].includes(scenario)?404:200,{});
    if (request.method==='PUT' && request.url==='/kh_document') {
      if (scenario==='create_race') return send(400,errorBody('resource_already_exists_exception','already exists'));
      if (scenario==='create_failure') return send(400,errorBody('mapper_parsing_exception','bad mapping'));
      return send(200,{acknowledged:true});
    }
    if (request.method==='DELETE') {
      if (scenario==='delete_404') return send(404,errorBody('document_missing_exception','missing'));
      if (scenario==='delete_404_empty') return send(404,undefined);
      if (scenario==='delete_500') return send(500,errorBody('synthetic_error','delete failed'));
      if (scenario==='delete_message404') return send(500,errorBody('synthetic_error','contains 404'));
      const errors={delete_false:false,delete_zero:0,delete_number:42,delete_null:null,
        delete_array:[],delete_object:{message:'plain'}};
      if (Object.hasOwn(errors,scenario)) return send(500,errors[scenario]);
      return send(200,{result:'deleted'});
    }
    if (scenario==='index_400'||scenario==='index_503')
      return send(Number(scenario.slice(6)),errorBody('synthetic_error','index failed'));
    return send(201,{result:'created'});
  });
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  const node = `http://127.0.0.1:${server.address().port}`;
  const values={ELASTICSEARCH_ENABLED:scenario.startsWith('disabled')?'false':'true',
    ELASTICSEARCH_NODE:scenario.includes('invalid_url')?'not a URL':node};
  const service=new SearchIndexService({get:(key,fallback)=>key in values?values[key]:fallback});
  service.logger={log:value=>logs.push({level:'log',message:value.replaceAll(node,'<NODE>')}),
    warn:value=>logs.push({level:'warn',message:value.replaceAll(node,'<NODE>')})};
  const run=async (label,fn)=>{
    try { await fn(); steps.push({label,error:null}); }
    catch(error) { steps.push({label,error:{name:error.name,message:error.message}}); }
  };
  try {
    await run('initialize',()=>service.onModuleInit());
    await run('index',()=>service.indexDocument(input.document));
    await run('delete',()=>service.deleteDocument(input.id));
    await run('close',()=>service.onModuleDestroy());
  } finally {
    await service.onModuleDestroy();
    server.closeAllConnections();
    await new Promise(resolve=>server.close(resolve));
  }
  return {name:input.name,scenario,document:outputValue(input.document),id:outputValue(input.id),steps,requests,logs};
}
function packageInfo(name,resolver) {
  let folder=path.dirname(resolver.resolve(name));
  while (true) {
    const file=path.join(folder,'package.json');
    if (fs.existsSync(file)) { const info=JSON.parse(fs.readFileSync(file));
      if(info.name===name) return {name,version:info.version}; }
    const parent=path.dirname(folder); if(parent===folder) throw new Error(name); folder=parent;
  }
}
(async()=>{
  fs.mkdirSync(destination,{recursive:true});
  const captures=[];
  for (const input of cases) {
    const result=await capture(input); const file=`${input.name}.json`;
    fs.writeFileSync(path.join(destination,file),JSON.stringify(result,null,2)+'\n');
    captures.push({file,sha256:sha(fs.readFileSync(path.join(destination,file))),requests:result.requests.length});
    console.log(input.name,result.requests.length,result.steps.filter(step=>step.error).map(step=>step.label));
  }
  const elasticReq=createRequire(req.resolve('@elastic/elasticsearch'));
  const sourceFile='src/pipeline/search-index.service.ts';
  const manifest={sourceCommit:'3199525bd11e7ea78de1c20217bb0b2ebab44420',clock,node:process.version,
    sourceFile,sourceSha256:sha(fs.readFileSync(path.join(legacy,sourceFile))),
    compiledFile:path.relative(legacy,compiledPath).replaceAll('\\','/'),compiledSha256:sha(fs.readFileSync(compiledPath)),
    lockSha256:sha(fs.readFileSync(path.join(legacy,'pnpm-lock.yaml'))),
    recipeSha256:sha(fs.readFileSync(__filename)),
    packages:[packageInfo('@elastic/elasticsearch',req),packageInfo('@elastic/transport',elasticReq)],captures};
  fs.writeFileSync(path.join(destination,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
})().catch(error=>{console.error(error);process.exitCode=1;});
