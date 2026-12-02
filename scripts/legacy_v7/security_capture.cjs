'use strict';
// Fixed original SDK observations only; no Python implementation or external services.
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const {createRequire} = require('node:module');
const root = path.resolve(process.argv[2]), destination = path.resolve(process.argv[3]);
const sha = value => crypto.createHash('sha256').update(value).digest('hex');
const buildPath = path.join(root,'..','v7-source-build-manifest.json');
const buildBytes = fs.readFileSync(buildPath), build = JSON.parse(buildBytes);
if (path.basename(root) !== 'legacy-v7' || fs.existsSync(path.join(root,'.env')) || process.version !== 'v22.23.2' || build.source_commit !== '84bc6b1054354b3b5bdff9a24e11f82fdbf07160') throw Error('Unexpected fixed source/runtime');
for (const item of [...build.source_files,...build.compiled_files]) if (sha(fs.readFileSync(path.join(root,item.path))) !== item.sha256) throw Error('Changed original file '+item.path);
if (fs.existsSync(destination)) throw Error('Refusing to overwrite raw evidence');
const req = createRequire(path.join(root,'package.json')); req('reflect-metadata'); req('@nestjs/common').Logger.overrideLogger(false);
const nestReq = createRequire(req.resolve('@nestjs/jwt'));
const jwtReq = createRequire(nestReq.resolve('jsonwebtoken'));
const jwsReq = createRequire(jwtReq.resolve('jws'));
const {JwtService} = req('@nestjs/jwt'), {ConfigService} = req('@nestjs/config');
const {AuthService} = req(path.join(root,'dist/auth/auth.service.js'));
const {JwtStrategy} = req(path.join(root,'dist/auth/jwt.strategy.js'));
const bcrypt = req('bcryptjs'), jwt = nestReq('jsonwebtoken'), jws = jwtReq('jws');
const verifier = req('passport-jwt').Strategy.JwtVerifier;
const fixedMilliseconds = 1700000000123, fixedSeconds = Math.floor(fixedMilliseconds/1000);
const realNow = Date.now; Date.now = () => fixedMilliseconds;
const secret = 'synthetic-v7-security-contract-only';
function tag(value) {
 if (value === undefined) return {$js:'undefined'};
 if (value instanceof Date) return {$date:value.toISOString()};
 if (typeof value === 'number' && !Number.isFinite(value)) return {$js:String(value)};
 if (Array.isArray(value)) return value.map(tag);
 if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,tag(v)]));
 return value;
}
function errorView(error) { return {name:error.name,message:error.message,...(error.expiredAt ? {expiredAt:tag(error.expiredAt)}:{}),...(error.date ? {date:tag(error.date)}:{})}; }
async function observe(name,input,run) { try {return {name,input:tag(input),value:tag(await run())};} catch(error) {return {name,input:tag(input),error:errorView(error)};} }
function config(values) {const c=new ConfigService(values);c.skipProcessEnv=true;return c;}
function passportVerify(token,key) {return new Promise((resolve,reject)=>verifier(token,key,{audience:undefined,issuer:undefined,algorithms:undefined,ignoreExpiration:false},(error,value)=>error?reject(error):resolve(value)));}
function rawToken(header,payload,key=secret,algorithm='sha256') {
 const h=Buffer.from(typeof header==='string'?header:JSON.stringify(header),'binary').toString('base64url');
 const p=Buffer.from(payload,'utf8').toString('base64url');
 return h+'.'+p+'.'+crypto.createHmac(algorithm,key).update(h+'.'+p).digest('base64url');
}
function packageInfo(name) {
 let entry;
 for (const resolver of [req,nestReq,jwtReq,jwsReq]) {try {entry=resolver.resolve(name);break;}catch(error){if(error.code!=='MODULE_NOT_FOUND')throw error;}}
 if (!entry) throw Error('Unresolved original SDK '+name);
 let folder=path.dirname(entry);
 while (!fs.existsSync(path.join(folder,'package.json')) || JSON.parse(fs.readFileSync(path.join(folder,'package.json'))).name!==name) {
  const parent=path.dirname(folder); if(parent===folder || !parent.startsWith(root))throw Error('SDK path outside export'); folder=parent;
 }
 const metadata=JSON.parse(fs.readFileSync(path.join(folder,'package.json'))),files=[];
 function walk(directory) {for(const item of fs.readdirSync(directory,{withFileTypes:true})) {if(item.name==='node_modules')continue; const p=path.join(directory,item.name);if(item.isDirectory())walk(p);else if(item.isFile() && /\.(?:js|json)$/.test(item.name))files.push({path:path.relative(root,p).split(path.sep).join('/'),sha256:sha(fs.readFileSync(p))});}}
 walk(folder); return {name,version:metadata.version,files};
}
async function main() {
 const password=[]; const salt='$2b$10$abcdefghijklmnopqrstuu';
 const words=['','password','123456','密码和文本','😀emoji','e\u0301','\ud800','\udc00','\ud800\udc00','A\ud800B','abc\0def','\0','a'.repeat(71),'a'.repeat(72),'a'.repeat(73),'a'.repeat(71)+'é','é'.repeat(36),'é'.repeat(37),'a'.repeat(69)+'😀'];
 for (const [i,word] of words.entries()) password.push(await observe('fixed-'+i,{password:word,salt},async()=>{const encoded=await bcrypt.hash(word,salt);return {encoded,match:await bcrypt.compare(word,encoded),wrong:await bcrypt.compare(word+'!',encoded),truncates:bcrypt.truncates(word)};}));
 const encoded=await bcrypt.hash('password',salt);
 const badHashes=['',encoded.slice(1),encoded+'x',encoded.replace('$2b$','$2a$'),encoded.replace('$2b$','$2y$'),encoded.replace('$2b$','$2x$'),'!'.repeat(60),encoded.replace('$10$','$03$'),encoded.replace('$10$','$32$'),encoded.replace('$10$','$x0$'),encoded.slice(0,7)+'!'+encoded.slice(8),encoded.slice(0,28)+'v'+encoded.slice(29)];
 for(const [i,hash] of badHashes.entries())password.push(await observe('stored-hash-'+i,{password:'password',encoded:hash},()=>bcrypt.compare('password',hash)));
 for(const [i,value] of [undefined,null,true,7,[],{}].entries()) {password.push(await observe('password-type-'+i,{password:value,encoded},()=>bcrypt.compare(value,encoded)));password.push(await observe('hash-type-'+i,{password:'password',encoded:value},()=>bcrypt.compare('password',value)));}
 password.push(await observe('random-cost10',{password:'synthetic-password',rounds:10},async()=>{const hash=await bcrypt.hash('synthetic-password',10);return {encoded:hash,rounds:bcrypt.getRounds(hash),match:await bcrypt.compare('synthetic-password',hash)};}));
 const sql=fs.readFileSync(path.join(root,'init-scripts/postgresql/init.sql'),'utf8');
 const seedHashes=[...new Set(sql.match(/\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}/g)||[])];
 for(const hash of seedHashes)password.push(await observe('seed-comment-password',{password:'123456',encoded:hash},()=>bcrypt.compare('123456',hash)));
 const expiry=[], user={userId:'1000000000000000001',username:'测试😀\ud800',realName:null,email:null,avatar:null,roles:['ROLE_USER']};
 const expiryValues=[undefined,null,'','2h','7d','0s','01h','2H',' 2h','2h ','2h\n','2h\r\n','2h\u2028','2h\u2029','1h\n','1h\r\n','1h\u2028','1h\u2029','120','0','1.5h','-1s','.5h','2 hours','1 week','1y','1 ms','1millisecond','1.','+2h','１h','1e3','1h\t','9'.repeat(101)+'s','9'.repeat(80)+'s',0,120,1.5,false,[],{}];
 for(const [i,value]of expiryValues.entries()) {
  const service=new AuthService({},new JwtService({secret}),config({JWT_ACCESS_EXPIRES:value,JWT_REFRESH_EXPIRES:'7d'}));
  expiry.push({name:'expiry-'+i,input:tag({value}),seconds:await observe('seconds',{},()=>service.accessExpiresSeconds()),token:await observe('token',{},()=>service.signAccessToken(user))});
 }
 const signing=[];
 for(const [i,key]of [undefined,'',secret,'密钥😀\ud800','-----BEGIN PUBLIC KEY-----\ninvalid\n-----END PUBLIC KEY-----'].entries()) {
  signing.push(await observe('secret-'+i,{secret:key,payload:{sub:user.userId,username:user.username,type:'access'},expiresIn:'2h'},()=>new JwtService({secret:key}).sign({sub:user.userId,username:user.username,type:'access'},{expiresIn:'2h'})));
  signing.push(await observe('strategy-secret-'+i,{secret:key},()=>{const strategy=new JwtStrategy(config({JWT_SECRET:key}),{});return {name:strategy.name,verifyOptions:tag(strategy._verifOpts)};}));
 }
 const verification=[];
 async function verifyCase(name,token,key=secret,input={}) {verification.push({name,input:tag({token,secret:key,...input}),service:await observe('service',{},()=>new JwtService({secret:key}).verify(token)),passport:await observe('passport',{},()=>passportVerify(token,key))});}
 for(const algorithm of ['HS256','HS384','HS512']) await verifyCase(algorithm,jwt.sign({sub:user.userId,username:user.username,type:'access'},secret,{algorithm,expiresIn:'2h'}));
 const valid=jwt.sign({sub:user.userId,type:'access'},secret,{expiresIn:'2h'});
 for(const [i,token]of [undefined,null,'',0,true,{},[], 'a.b','a.b.c.d','a.b.c', valid+'.', ' '+valid,valid+' ',valid.replace(/.$/,'!'),valid.slice(0,-1)+(valid.endsWith('a')?'b':'a'),valid.split('.').slice(0,2).join('.')+'.',valid+'=', valid.replace('.', '=.')].entries()) await verifyCase('malformed-'+i,token);
 const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
 const tail=valid.slice(-1), alternate=alphabet[alphabet.indexOf(tail)^1], sameBytes=valid.slice(0,-1)+alternate;
 if(!Buffer.from(valid.split('.')[2],'base64url').equals(Buffer.from(sameBytes.split('.')[2],'base64url')))throw Error('Noncanonical signature setup failed');
 await verifyCase('noncanonical-equal-signature-bytes',sameBytes,secret,{equalDecodedBytes:true});
 const payloads=[{sub:user.userId,type:'access'},{sub:user.userId,type:'refresh'},{type:'access'},{sub:null,type:'access'},{sub:17,type:'access'},{sub:{nested:true},type:'access'},{sub:[],type:'access'},{sub:user.userId,type:'access',iat:'not-number',aud:['unconfigured'],iss:7,jti:null},{sub:user.userId,type:'access',iat:fixedSeconds+1000}];
 for(const claim of ['exp','nbf']) for(const value of [fixedSeconds-1,fixedSeconds,fixedSeconds+1,0,-1,1.5,'1700000000',null,true,[],{}])payloads.push({sub:user.userId,type:'access',[claim]:value});
 for(const [i,payload]of payloads.entries()) await verifyCase('payload-'+i,rawToken({alg:'HS256',typ:'JWT'},JSON.stringify(payload)));
 for(const [i,payload]of ['null','true','7','"string"','[]','{"exp":1e400,"type":"access"}','{"nbf":-1e400,"type":"access"}','{broken'].entries())await verifyCase('raw-payload-'+i,rawToken({alg:'HS256',typ:'JWT'},payload));
 for(const [i,header]of [null,true,7,[],{}, {alg:'hs256',typ:'JWT'},{alg:'none',typ:'JWT'},{alg:7,typ:'JWT'},{alg:'HS256'},{alg:'HS256',typ:'other'},{alg:'HS256',typ:'JWT',crit:['unknown'],unknown:true},{alg:'HS256',typ:'JWT',b64:false}].entries())await verifyCase('header-'+i,rawToken(header,'{"sub":"1000000000000000001","type":"access"}'));
 await verifyCase('missing-secret',valid,'');
 await verifyCase('unsigned',jws.sign({header:{alg:'none',typ:'JWT'},payload:{sub:user.userId,type:'access'},secret:''}));
 for(const [i,payload]of ['null','true','7','"string"','[]','{broken'].entries())await verifyCase('untyped-payload-'+i,rawToken({alg:'HS256'},payload));
 const rsa=crypto.generateKeyPairSync('rsa',{modulusLength:2048});
 const publicKey=rsa.publicKey.export({type:'spki',format:'pem'}).toString();
 const privateKey=rsa.privateKey.export({type:'pkcs8',format:'pem'}).toString();
 signing.push(await observe('rsa-private-sign-default',{secretKind:'synthetic-rsa-private'},()=>new JwtService({secret:privateKey}).sign({sub:user.userId,type:'access'},{expiresIn:'2h'})));
 signing.push(await observe('rsa-public-sign-default',{secret:publicKey},()=>new JwtService({secret:publicKey}).sign({sub:user.userId,type:'access'},{expiresIn:'2h'})));
 for(const algorithm of ['RS256','RS384','RS512','PS256','PS384','PS512'])await verifyCase(algorithm,jwt.sign({sub:user.userId,type:'access'},privateKey,{algorithm,expiresIn:'2h'}),publicKey);
 for(const [algorithm,namedCurve]of [['ES256','prime256v1'],['ES384','secp384r1'],['ES512','secp521r1']]) {const keys=crypto.generateKeyPairSync('ec',{namedCurve});const pub=keys.publicKey.export({type:'spki',format:'pem'}).toString();await verifyCase(algorithm,jwt.sign({sub:user.userId,type:'access'},keys.privateKey,{algorithm,expiresIn:'2h'}),pub);}
 const record={sourceCommit:build.source_commit,fixedMilliseconds,secret,password,expiry,signing,verification};
 const sdk=['bcryptjs','@nestjs/jwt','@nestjs/config','passport-jwt','jsonwebtoken','jws','jwa','ms'].map(packageInfo);
 fs.mkdirSync(destination,{recursive:true}); const bytes=JSON.stringify(record,null,2)+'\n';
 fs.writeFileSync(path.join(destination,'original.json'),bytes,{flag:'wx'});
 fs.writeFileSync(path.join(destination,'source-build-manifest.json'),buildBytes,{flag:'wx'});
 fs.writeFileSync(path.join(destination,'manifest.json'),JSON.stringify({sourceCommit:build.source_commit,node:process.version,buildManifestSha256:sha(buildBytes),recipeSha256:sha(fs.readFileSync(__filename)),evidenceSha256:sha(bytes),sdk,counts:{password:password.length,expiry:expiry.length,signing:signing.length,verification:verification.length},syntheticKeysOnly:true,privateKeysArchived:false},null,2)+'\n',{flag:'wx'});
 console.log(JSON.stringify({directory:destination,password:password.length,expiry:expiry.length,signing:signing.length,verification:verification.length}));
}
main().finally(()=>{Date.now=realNow;}).catch(error=>{console.error(error);process.exitCode=1;});
