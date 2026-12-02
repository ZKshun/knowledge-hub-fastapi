'use strict';
// Additional fixed-original observations. Python constructs synthetic input only.
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const {createRequire}=require('node:module'), {spawnSync}=require('node:child_process');
const root=path.resolve(process.argv[2]), destination=path.resolve(process.argv[3]);
const python=path.resolve(process.argv[4]);
const sha=value=>crypto.createHash('sha256').update(value).digest('hex');
const buildBytes=fs.readFileSync(path.join(root,'..','v7-source-build-manifest.json'));
const build=JSON.parse(buildBytes);
if(path.basename(root)!=='legacy-v7'||fs.existsSync(path.join(root,'.env'))||process.version!=='v22.23.2'||build.source_commit!=='84bc6b1054354b3b5bdff9a24e11f82fdbf07160')throw Error('Unexpected fixed source/runtime');
for(const item of [...build.source_files,...build.compiled_files])if(sha(fs.readFileSync(path.join(root,item.path)))!==item.sha256)throw Error('Changed original file '+item.path);
if(fs.existsSync(destination))throw Error('Refusing to overwrite evidence');
const req=createRequire(path.join(root,'package.json'));
const nestReq=createRequire(req.resolve('@nestjs/jwt'));
const jwtReq=createRequire(nestReq.resolve('jsonwebtoken'));
const jwsReq=createRequire(jwtReq.resolve('jws'));
const jwaReq=createRequire(jwsReq.resolve('jwa'));
const {JwtService}=req('@nestjs/jwt'), jwt=nestReq('jsonwebtoken');
const verifier=req('passport-jwt').Strategy.JwtVerifier;
const fixedMilliseconds=1700000000123, realNow=Date.now;
Date.now=()=>fixedMilliseconds;
const secret='synthetic-v7-security-contract-only', payload={sub:'review',exp:1700001000};
const helper=path.join(__dirname,'security_edge_inputs.py'), verification=[];
let inputGenerator;
function observed(run){try{return {value:run()};}catch(error){return {error:{name:error.name,message:error.message}};}}
async function add(name,token,key,input={}){
 const service=observed(()=>new JwtService({secret:key}).verify(token));
 const passport=await new Promise(resolve=>verifier(token,key,{audience:undefined,issuer:undefined,algorithms:undefined,ignoreExpiration:false},(error,value)=>resolve(error?{error:{name:error.name,message:error.message}}:{value})));
 verification.push({name,input:{token,secret:key,...input},service,passport});
}
function unrestrictedToken(keys,algorithm){
 const generated=spawnSync(python,[helper],{input:JSON.stringify({privatePem:keys.privateKey.export({format:'pem',type:'pkcs8'}).toString(),payload,algorithm}),encoding:'utf8',windowsHide:true});
 if(generated.status!==0)throw Error('Synthetic input generator failed: '+generated.stderr);
 const result=JSON.parse(generated.stdout);inputGenerator=result.inputGenerator;return result.token;
}
function packageInfo(name){
 let entry;for(const resolver of [req,nestReq,jwtReq,jwsReq,jwaReq]){try{entry=resolver.resolve(name);break;}catch(error){if(error.code!=='MODULE_NOT_FOUND')throw error;}}
 if(!entry)throw Error('Unresolved original SDK '+name);
 let folder=path.dirname(entry);
 while(!fs.existsSync(path.join(folder,'package.json'))||JSON.parse(fs.readFileSync(path.join(folder,'package.json'))).name!==name){const parent=path.dirname(folder);if(parent===folder||!parent.startsWith(root))throw Error('SDK outside export');folder=parent;}
 const metadata=JSON.parse(fs.readFileSync(path.join(folder,'package.json'))),files=[];
 function walk(directory){for(const item of fs.readdirSync(directory,{withFileTypes:true})){if(item.name==='node_modules')continue;const p=path.join(directory,item.name);if(item.isDirectory())walk(p);else if(item.isFile()&&/\.(?:js|json)$/.test(item.name))files.push({path:path.relative(root,p).split(path.sep).join('/'),sha256:sha(fs.readFileSync(p))});}}
 walk(folder);return {name,version:metadata.version,files};
}
async function main(){
 const valid=jwt.sign(payload,secret);
 for(const [i,tail]of ['\n','\r','\r\n','\u2028','\u2029'].entries())await add('HMAC-tail-'+i,valid+tail,secret);
 for(const [algorithm,namedCurve]of [['ES256','prime256v1'],['ES384','secp384r1'],['ES512','secp521r1']]){
  const keys=crypto.generateKeyPairSync('ec',{namedCurve}),key=keys.publicKey.export({format:'pem',type:'spki'}).toString();
  const token=jwt.sign(payload,keys.privateKey,{algorithm}),secured=token.split('.').slice(0,2).join('.');
  for(const [i,signature]of ['A','AA','AAA','AAAA',token.split('.')[2].slice(1)].entries())await add(algorithm+'-short-'+i,secured+'.'+signature,key);
 }
 const constrained=crypto.generateKeyPairSync('rsa-pss',{modulusLength:2048,hashAlgorithm:'sha256',mgf1HashAlgorithm:'sha256',saltLength:32});
 const constrainedPublic=constrained.publicKey.export({format:'pem',type:'spki'}).toString();
 for(const algorithm of ['PS256','PS384','RS256'])await add('PSS-restricted-'+algorithm,unrestrictedToken(constrained,algorithm),constrainedPublic);
 for(const [name,parameters]of [['hash384',{hashAlgorithm:'sha384',mgf1HashAlgorithm:'sha384',saltLength:48}],['mgf384',{hashAlgorithm:'sha256',mgf1HashAlgorithm:'sha384',saltLength:32}],['salt64',{hashAlgorithm:'sha256',mgf1HashAlgorithm:'sha256',saltLength:64}]]){
  const keys=crypto.generateKeyPairSync('rsa-pss',{modulusLength:2048,...parameters});
  await add('PSS-invalid-'+name,unrestrictedToken(keys,'PS256'),keys.publicKey.export({format:'pem',type:'spki'}).toString(),{parameters});
 }
 const bytes=JSON.stringify({sourceCommit:build.source_commit,fixedMilliseconds,verification},null,2)+'\n';
 const recipes=[__filename,helper].map(p=>({path:'scripts/legacy_v7/'+path.basename(p),sha256:sha(fs.readFileSync(p))}));
 const sdk=['@nestjs/jwt','passport-jwt','jsonwebtoken','jws','jwa','ecdsa-sig-formatter'].map(packageInfo);
 fs.mkdirSync(destination,{recursive:true});
 fs.writeFileSync(path.join(destination,'original.json'),bytes,{flag:'wx'});
 fs.writeFileSync(path.join(destination,'source-build-manifest.json'),buildBytes,{flag:'wx'});
 fs.writeFileSync(path.join(destination,'manifest.json'),JSON.stringify({sourceCommit:build.source_commit,node:process.version,buildManifestSha256:sha(buildBytes),recipes,evidenceSha256:sha(bytes),sdk,inputGenerator,count:verification.length,syntheticKeysOnly:true,privateKeysArchived:false,pythonGeneratesInputsOnly:true},null,2)+'\n',{flag:'wx'});
 console.log(JSON.stringify({directory:destination,count:verification.length}));
}
main().finally(()=>{Date.now=realNow;}).catch(error=>{console.error(error);process.exitCode=1;});
