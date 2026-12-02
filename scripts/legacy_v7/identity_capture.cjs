'use strict';

// Run only through identity_capture.py after its fixed-build and new-database guard.
// Original files are never changed. Faults and two-party barriers are explicit inputs.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const recipes = require('./identity_cases.cjs');
const DATABASE = 'knowledge_hub_legacy_v7_identity';
const OWNER = 'knowledge-hub v7 identity synthetic evidence only';
const STAMP = '2024-01-02T03:04:05.678Z';
const SECRET = 'synthetic-v7-identity-jwt-secret-only';
const has = (value, key) => Object.prototype.hasOwnProperty.call(value, key);

function plain(value) {
  if (value === undefined) return {$undefined:true};
  if (value instanceof Date) return {$date:value.toISOString()};
  if (typeof value === 'number' && !Number.isFinite(value)) return {$number:String(value)};
  if (Array.isArray(value)) return value.map(plain);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k,v]) => [k,plain(v)]));
  return value;
}

function failure(error) {
  const result = {name:error.name, message:error.message};
  for (const key of ['code','detail','constraint','table','column','query','parameters']) {
    if (error[key] !== undefined) result[key] = plain(error[key]);
  }
  if (typeof error.getStatus === 'function') result.status = error.getStatus();
  if (typeof error.getResponse === 'function') result.response = plain(error.getResponse());
  return result;
}

async function main() {
  const exported = path.resolve(process.argv[2]);
  const output = path.resolve(process.argv[3]);
  const req = createRequire(path.join(exported, 'package.json'));
  req('reflect-metadata');
  const {DataSource} = req('typeorm');
  const bcrypt = req('bcryptjs');
  const {JwtService} = req('@nestjs/jwt');
  const {ConfigService} = req('@nestjs/config');
  const ids = req('./dist/common/snowflake-id.js');
  const {UserEntity} = req('./dist/user/entities/user.entity.js');
  const {RoleEntity} = req('./dist/user/entities/role.entity.js');
  const {UserRoleEntity} = req('./dist/user/entities/user-role.entity.js');
  const {UserService} = req('./dist/user/user.service.js');
  const {AuthService} = req('./dist/auth/auth.service.js');
  const jwtReq = createRequire(req.resolve('@nestjs/jwt'));
  const jwtRoot = path.dirname(jwtReq.resolve('jsonwebtoken'));
  const sdkFiles = [
    'package.json','index.js','sign.js','verify.js','decode.js','lib/timespan.js',
    'lib/validateAsymmetricKey.js','lib/JsonWebTokenError.js','lib/NotBeforeError.js','lib/TokenExpiredError.js',
  ].map(name=>path.join(jwtRoot,name));
  const sdkHash = () => Object.fromEntries(sdkFiles.map(file=>[path.relative(exported,file).split(path.sep).join('/'),crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')]));
  const initialSdkHash = sdkHash();
  const originals = {hash:bcrypt.hash, compare:bcrypt.compare, nextId:ids.nextSnowflakeId};
  let trace = [];
  let recording = false;
  const note = value => { if (recording) trace.push(plain(value)); };
  const data = new DataSource({
    type:'postgres', host:'127.0.0.1', port:55432, username:'kh_test', password:'local-contract-only',
    database:DATABASE, entities:[UserEntity,RoleEntity,UserRoleEntity], synchronize:false,
    logging:['query','error'], logger:{
      logQuery:(query,parameters) => note({kind:'sql', query, parameters:parameters || []}),
      logQueryError:(error,query,parameters) => note({kind:'sql-error', message:String(error), query, parameters:parameters || []}),
      logQuerySlow(){}, logSchemaBuild(){}, logMigration(){}, log(){},
    },
  });
  const write = (name, value) => fs.writeFileSync(path.join(output,name), JSON.stringify(plain(value), null, 2)+'\n', {flag:'wx'});
  const append = value => fs.appendFileSync(path.join(output,'observations.ndjson'), JSON.stringify(plain(value))+'\n');
  try {
    write('jwt-dependencies.json',{files:initialSdkHash,version:JSON.parse(fs.readFileSync(path.join(jwtRoot,'package.json'),'utf8')).version});
    await data.initialize();
    const owner = await data.query("SELECT current_database() AS name, shobj_description(oid,'pg_database') AS owner FROM pg_database WHERE datname=current_database()");
    if (owner[0]?.name !== DATABASE || owner[0]?.owner !== OWNER) throw new Error('Refusing an unmarked identity database');
    await data.query("SET TIME ZONE 'UTC'");
    const initSql = fs.readFileSync(path.join(exported,'init-scripts/postgresql/init.sql'),'utf8');
    // This fixed SQL contains no quoted semicolons or procedural bodies. Send one
    // statement per await, preserving the source's absence of BEGIN/COMMIT.
    const statements = initSql.split(';').map(s=>s.trim()).filter(Boolean);
    if (statements.length !== 12 || statements.some(s=>s.includes('$$'))) throw new Error('Unexpected fixed initializer statement shape');
    trace = []; recording = true;
    for (const statement of statements) await data.query(statement);
    recording = false;
    const initTrace = trace;
    const snapshot = async () => ({
      users:await data.query('SELECT * FROM kh_user ORDER BY id'),
      roles:await data.query('SELECT * FROM kh_role ORDER BY id'),
      links:await data.query('SELECT * FROM kh_user_role ORDER BY id'),
      userTimeText:await data.query('SELECT id,last_login_at::text,created_at::text,updated_at::text FROM kh_user ORDER BY id'),
    });
    const seeded = await snapshot();
    const catalog = {
      columns:await data.query("SELECT table_name,column_name,data_type,is_nullable,column_default,character_maximum_length FROM information_schema.columns WHERE table_schema='public' AND table_name IN ('kh_user','kh_role','kh_user_role') ORDER BY table_name,ordinal_position"),
      indexes:await data.query("SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' AND tablename IN ('kh_user','kh_role','kh_user_role') ORDER BY tablename,indexname"),
      constraints:await data.query("SELECT c.relname AS table_name,k.conname,k.contype,pg_get_constraintdef(k.oid) AS definition FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname IN ('kh_user','kh_role','kh_user_role') ORDER BY c.relname,k.conname"),
      postgres:await data.query("SELECT version(), current_setting('TimeZone') AS timezone"),
      seedPasswordChecks:await Promise.all(seeded.users.map(async user => ({id:user.id, password:user.password, commentPasswordMatches:await originals.compare('123456',user.password)}))),
    };
    if (catalog.columns.length !== 20 || catalog.indexes.length !== 7) throw new Error('Unexpected identity table/index count');
    write('initialization.json', {statements, trace:initTrace, snapshot:seeded, catalog});
    const seedStatements = statements.filter(s => /INSERT INTO kh_(role|user|user_role)\s/.test(s));
    if (seedStatements.length !== 3) throw new Error('Expected three source seed statements');
    const seedObservations = [];
    for (const kind of ['repeat', 'same-id-retained', 'role-code-collision', 'username-collision', 'link-pair-collision', 'link-fk-after-explicit-user-removal']) {
      await data.query('TRUNCATE kh_user_role,kh_user,kh_role');
      if (kind === 'repeat' || kind === 'same-id-retained') for (const statement of seedStatements) await data.query(statement);
      if (kind === 'same-id-retained') await data.query("UPDATE kh_user SET username='synthetic-retained' WHERE id=1000000000000000001");
      if (kind === 'role-code-collision') await data.query("INSERT INTO kh_role(id,role_name,role_code) VALUES(999,'synthetic','ROLE_ADMIN')");
      if (kind === 'username-collision') await data.query("INSERT INTO kh_user(id,username,password) VALUES(999,'admin','synthetic-hash')");
      if (kind === 'link-pair-collision') {
        await data.query("INSERT INTO kh_role(id,role_name,role_code) VALUES(2000000000000000003,'synthetic-retained','ROLE_USER')");
        await data.query("INSERT INTO kh_user(id,username,password) VALUES(1000000000000000003,'user','synthetic-retained-hash')");
        await data.query('INSERT INTO kh_user_role(id,user_id,role_id) VALUES(999,1000000000000000003,2000000000000000003)');
      }
      if (kind === 'link-fk-after-explicit-user-removal') {
        await data.query(seedStatements[0]);
        await data.query(seedStatements[1]);
        await data.query('DELETE FROM kh_user WHERE id=1000000000000000001');
      }
      const before = await snapshot();
      trace = []; recording = true;
      let outcome;
      try {
        for (const statement of (kind === 'link-fk-after-explicit-user-removal' ? seedStatements.slice(2) : statements)) await data.query(statement);
        outcome = {ok:true};
      } catch (error) { outcome = {ok:false,error:failure(error)}; }
      recording = false;
      seedObservations.push({name:kind,before,outcome,trace,after:await snapshot()});
    }
    write('seeds.json', seedObservations);
    const baseHash = await originals.hash('synthetic-password',10);
    const repositories = {user:data.getRepository(UserEntity), role:data.getRepository(RoleEntity), link:data.getRepository(UserRoleEntity)};
    async function reset(recipe) {
      recording = false;
      await data.query('DROP TRIGGER IF EXISTS identity_probe_user_failure ON kh_user');
      await data.query('DROP TRIGGER IF EXISTS identity_probe_link_failure ON kh_user_role');
      await data.query('DROP FUNCTION IF EXISTS identity_probe_failure()');
      await data.query('TRUNCATE kh_user_role,kh_user,kh_role');
      await data.query("INSERT INTO kh_role(id,role_name,role_code,status) VALUES(201,'user','ROLE_USER',1),(202,'admin','ROLE_ADMIN',1),(203,'reviewer','ROLE_REVIEWER',$1)",[recipe.roleDisabled?0:1]);
      if (recipe.missingRole) await data.query('DELETE FROM kh_role WHERE id=201');
      await data.query('INSERT INTO kh_user(id,username,password,email,real_name,avatar,status,created_at,updated_at,deleted) VALUES(101,$1,$2,$3,$4,$5,$6,$7,$7,$8)', ['alice',recipe.storedPassword ?? baseHash,'alice@example.invalid','合成 Alice',null,recipe.status ?? 1,new Date(STAMP),recipe.deleted ?? false]);
      if (!recipe.noLinks && !recipe.missingRole) {
        await data.query('INSERT INTO kh_user_role(id,user_id,role_id,created_at) VALUES(301,101,201,$1),(302,101,203,$1)',[new Date(STAMP)]);
      }
      if (recipe.reviewerUsers) {
        for (const [id,status,deleted] of [['102',0,false],['103',1,true],['104',1,false]]) {
          await data.query('INSERT INTO kh_user(id,username,password,status,deleted,created_at,updated_at) VALUES($1,$2,$3,$4,$5,$6,$6)',[id,'synthetic-'+id,baseHash,status,deleted,new Date(STAMP)]);
          await data.query('INSERT INTO kh_user_role(id,user_id,role_id,created_at) VALUES($1,$2,203,$3)',[String(Number(id)+300),id,new Date(STAMP)]);
        }
      }
      if (recipe.trigger) {
        await data.query("CREATE FUNCTION identity_probe_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic identity write failure'; END $$");
        if (recipe.trigger === 'link-insert') await data.query('CREATE TRIGGER identity_probe_link_failure BEFORE INSERT ON kh_user_role FOR EACH ROW EXECUTE FUNCTION identity_probe_failure()');
        else await data.query(`CREATE TRIGGER identity_probe_user_failure BEFORE ${recipe.trigger === 'user-update' ? 'UPDATE' : 'INSERT'} ON kh_user FOR EACH ROW EXECUTE FUNCTION identity_probe_failure()`);
      }
    }
    function makeBarrier() {
      let count = 0;
      let release;
      const promise = new Promise(resolve => {release=resolve;});
      return async () => {count++; if(count===2) release(); await promise;};
    }
    function makeServices(recipe) {
      let idIndex = 0;
      const fail = stage => {if (recipe.fail === stage) throw new Error('synthetic '+stage+' failure');};
      ids.nextSnowflakeId = () => {
        const value = recipe.idSequence ? recipe.idSequence[idIndex++] : originals.nextId();
        if (value === undefined) throw new Error('Synthetic ID sequence exhausted');
        note({kind:'id',value,forced:Boolean(recipe.idSequence)});
        return value;
      };
      for (const method of ['hash','compare']) bcrypt[method] = async (...args) => {
        note({kind:'call',stage:method,args}); fail(method);
        const value = await originals[method](...args);
        note({kind:'return',stage:method,value}); return value;
      };
      const barrier = ['raceRegister','raceAssign'].includes(recipe.op) ? makeBarrier() : null;
      const repository = (kind, label) => new Proxy(repositories[kind], {
        get(target, prop) {
          if (['findOne','create','save','update'].includes(prop)) return (...args) => {
            const stage = kind+'.'+prop;
            note({kind:'call',stage,label,args}); fail(stage);
            if (prop === 'create') {
              const value = target[prop](...args); note({kind:'return',stage,label,value}); return value;
            }
            return (async () => {
              const value = await target[prop](...args);
              note({kind:'return',stage,label,value});
              if (barrier && value === null && ((recipe.op==='raceRegister' && stage==='user.findOne') || (recipe.op==='raceAssign' && stage==='link.findOne'))) {
                note({kind:'barrier',stage,label}); await barrier();
              }
              return value;
            })();
          };
          if (prop === 'createQueryBuilder') return (...args) => {
            const builder = target.createQueryBuilder(...args);
            const original = builder.getRawMany.bind(builder);
            builder.getRawMany = async () => {note({kind:'call',stage:'roles.query',label}); fail('roles.query'); const value=await original(); note({kind:'return',stage:'roles.query',label,value}); return value;};
            return builder;
          };
          return typeof target[prop] === 'function' ? target[prop].bind(target) : target[prop];
        },
      });
      const users = label => new UserService(repository('user',label),repository('role',label),repository('link',label));
      const user = users('main');
      if (recipe.deleteAfterCredentials) {
        const original = user.validateCredentials.bind(user);
        user.validateCredentials = async (...args) => {
          const value=await original(...args);
          await data.query('DELETE FROM kh_user_role WHERE user_id=101');
          await data.query('DELETE FROM kh_user WHERE id=101');
          note({kind:'controlled-delete-after-credentials'}); return value;
        };
      }
      const jwt = new JwtService({secret:SECRET});
      const realSign = jwt.sign.bind(jwt);
      const realVerify = jwt.verify.bind(jwt);
      jwt.sign = (payload,options) => {
        const stage = 'sign.'+payload.type;
        note({kind:'call',stage,payload,options}); fail(stage);
        const value=realSign(payload,options); note({kind:'return',stage,value,decoded:jwt.decode(value)}); return value;
      };
      jwt.verify = token => {
        note({kind:'call',stage:'verify',token}); fail('verify');
        const value=has(recipe,'verifyResult') ? recipe.verifyResult : realVerify(token);
        note({kind:'return',stage:'verify',value}); return value;
      };
      const config = {};
      if (has(recipe,'accessExpires')) config.JWT_ACCESS_EXPIRES=recipe.accessExpires;
      if (has(recipe,'refreshExpires')) config.JWT_REFRESH_EXPIRES=recipe.refreshExpires;
      return {user,users,auth:new AuthService(user,jwt,new ConfigService(config)),realSign};
    }
    async function invoke(recipe, services) {
      const {user,users,auth,realSign}=services;
      const id=has(recipe,'id')?recipe.id:'101';
      switch(recipe.op) {
        case 'build': return user.buildAuthUser(id);
        case 'roles': return user.getRoleCodes(id);
        case 'findUsername': return user.findByUsername(recipe.username);
        case 'reviewers': return auth.getReviewerIds();
        case 'register': return auth.register(recipe.input ?? {username:'new-user',password:'synthetic-password'});
        case 'assign': return user.assignRole(id,recipe.roleCode ?? 'ROLE_USER');
        case 'touch': return user.touchLastLogin(id);
        case 'login': return auth.login({username:has(recipe,'username')?recipe.username:'alice',password:has(recipe,'password')?recipe.password:'synthetic-password'});
        case 'refresh': {
          const token=has(recipe,'token')?recipe.token:realSign(has(recipe,'payload')?recipe.payload:{sub:'101',type:'refresh'});
          note({kind:'refresh-input',token}); return auth.refresh(token);
        }
        case 'meSequence': {
          const actor=await auth.buildAuthUser(id);
          note({kind:'guard-user',value:actor});
          if(recipe.changeBetweenReads==='disable') await data.query('UPDATE kh_user SET status=0 WHERE id=101');
          if(recipe.changeBetweenReads==='delete') await data.query('UPDATE kh_user SET deleted=true WHERE id=101');
          if(recipe.changeBetweenReads==='role-disable') await data.query('UPDATE kh_role SET status=0 WHERE id=203');
          return auth.getMe(actor.userId);
        }
        case 'warmInvalid': {
          for(let index=0;index<7;index++) {
            try {if(recipe.target==='roles') await user.getRoleCodes('999'); else await user.buildAuthUser('999');}
            catch(error) {note({kind:'warm-error',index,error:failure(error)});}
          }
          return recipe.target==='roles'?user.getRoleCodes(id):user.buildAuthUser(id);
        }
        case 'raceRegister':
        case 'raceAssign': {
          const left=users('left'), right=users('right');
          const call=actor=>recipe.op==='raceRegister'?actor.register({username:'race-user',password:'synthetic-password'}):actor.assignRole('101','ROLE_ADMIN');
          const outcomes=await Promise.allSettled([call(left),call(right)]);
          return outcomes.map(item=>item.status==='fulfilled'?{ok:true,value:item.value}:{ok:false,error:failure(item.reason)});
        }
        default: throw new Error('Unknown identity recipe '+recipe.op);
      }
    }
    const inputs=recipes();
    write('recipes.json',inputs);
    const observations=[];
    for (const recipe of inputs) {
      await reset(recipe);
      const before=await snapshot();
      const services=makeServices(recipe);
      trace=[]; recording=true;
      let outcome;
      try {outcome={ok:true,value:await invoke(recipe,services)};}
      catch(error) {outcome={ok:false,error:failure(error)};}
      recording=false;
      bcrypt.hash=originals.hash; bcrypt.compare=originals.compare; ids.nextSnowflakeId=originals.nextId;
      const observation={name:recipe.name,input:recipe,before,outcome,trace,after:await snapshot()};
      if (!trace.length) throw new Error('Recipe did not reach any original boundary: '+recipe.name);
      observations.push(observation); append(observation);
      process.stdout.write(recipe.name+'\n');
    }
    // Confirm representative successful paths execute the original repository.
    // Other recipes deliberately fail before SQL (for example update(undefined)).
    for (const name of ['build-id-0','register-normal','login-normal','refresh-normal','assign-new']) {
      const item=observations.find(value=>value.name===name);
      if (!item?.outcome.ok || !item.trace.some(t=>t.kind==='sql')) throw new Error('Missing successful original SQL path: '+name);
    }
    write('observed.json',observations);
    write('summary.json',{count:observations.length,seedCount:seedObservations.length,scope:'direct original services; real PG and SDK, controlled boundaries explicitly recorded',database:DATABASE});
    if(JSON.stringify(sdkHash())!==JSON.stringify(initialSdkHash)) throw new Error('JWT SDK changed during capture');
  } finally {
    recording=false;
    bcrypt.hash=originals.hash; bcrypt.compare=originals.compare; ids.nextSnowflakeId=originals.nextId;
    if(data.isInitialized) await data.destroy();
  }
}

main().catch(error=>{process.stderr.write(JSON.stringify(failure(error),null,2)+'\n');process.exitCode=1;});
