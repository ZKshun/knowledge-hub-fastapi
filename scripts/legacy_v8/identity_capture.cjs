'use strict';

// Run only through identity_capture.py after its fixed-build and new-database guard.
// Original files are never changed. Faults and two-party barriers are explicit inputs.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const recipes = require('./identity_cases.cjs');
const DATABASE = 'knowledge_hub_legacy_v8_identity';
const OWNER = 'knowledge-hub v8 identity synthetic evidence only';
const STAMP = '2024-01-02T03:04:05.678Z';
const SECRET = 'synthetic-v8-identity-jwt-secret-only';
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
  const {RoleService} = req('./dist/user/role.service.js');
  const {UserController} = req('./dist/user/user.controller.js');
  const {RoleController} = req('./dist/user/role.controller.js');
  const {DocumentEntity} = req('./dist/document/entities/document.entity.js');
  const {AuthService} = req('./dist/auth/auth.service.js');
  const jwtReq = createRequire(req.resolve('@nestjs/jwt'));
  const jwtRoot = path.dirname(jwtReq.resolve('jsonwebtoken'));
  const sdkFiles = [
    'package.json','index.js','sign.js','verify.js','decode.js','lib/timespan.js',
    'lib/validateAsymmetricKey.js','lib/JsonWebTokenError.js','lib/NotBeforeError.js','lib/TokenExpiredError.js',
  ].map(name=>path.join(jwtRoot,name));
  const sdkHash = () => Object.fromEntries(sdkFiles.map(file=>[path.relative(exported,file).split(path.sep).join('/'),crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')]));
  const initialSdkHash = sdkHash();
  const resolvedSdks=Object.fromEntries(['typeorm','pg','bcryptjs','@nestjs/jwt','@nestjs/config'].map(name=>{
    const entry=req.resolve(name);
    let directory=path.dirname(entry);
    while(true) {
      const candidate=path.join(directory,'package.json');
      if(fs.existsSync(candidate)) {
        const metadata=JSON.parse(fs.readFileSync(candidate,'utf8'));
        if(metadata.name===name) return [name,{version:metadata.version,entry:path.relative(exported,fs.realpathSync(entry)).split(path.sep).join('/'),entrySha256:crypto.createHash('sha256').update(fs.readFileSync(entry)).digest('hex'),packageSha256:crypto.createHash('sha256').update(fs.readFileSync(candidate)).digest('hex')}];
      }
      const parent=path.dirname(directory);
      if(parent===directory) throw new Error('Cannot bind resolved SDK '+name);
      directory=parent;
    }
  }));
  const originals = {hash:bcrypt.hash, compare:bcrypt.compare, nextId:ids.nextSnowflakeId};
  let trace = [];
  let recording = false;
  const note = value => { if (recording) trace.push(plain(value)); };
  const data = new DataSource({
    type:'postgres', host:'127.0.0.1', port:55432, username:'kh_test', password:'local-contract-only',
    database:DATABASE, entities:[UserEntity,RoleEntity,UserRoleEntity,DocumentEntity], synchronize:false,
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
    write('sdk-resolution.json',resolvedSdks);
    await data.initialize();
    const owner = await data.query("SELECT current_database() AS name, shobj_description(oid,'pg_database') AS owner FROM pg_database WHERE datname=current_database()");
    if (owner[0]?.name !== DATABASE || owner[0]?.owner !== OWNER) throw new Error('Refusing an unmarked identity database');
    const existingTables=await data.query("SELECT tablename FROM pg_tables WHERE schemaname='public'");
    if(existingTables.length) throw new Error('Refusing to reuse an initialized identity capture database; preserve its rows');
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
      documents:await data.query('SELECT * FROM kh_document ORDER BY id'),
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
    if (catalog.columns.length !== 21 || catalog.indexes.length !== 7) throw new Error('Unexpected identity table/index count');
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
    const repositories = {user:data.getRepository(UserEntity), role:data.getRepository(RoleEntity), link:data.getRepository(UserRoleEntity), document:data.getRepository(DocumentEntity)};
    async function reset(recipe) {
      recording = false;
      await data.query('DROP TRIGGER IF EXISTS identity_probe_user_failure ON kh_user');
      await data.query('DROP TRIGGER IF EXISTS identity_probe_link_failure ON kh_user_role');
      await data.query('DROP FUNCTION IF EXISTS identity_probe_failure()');
      await data.query('TRUNCATE kh_user_role,kh_user,kh_role,kh_document_review,kh_document');
      await data.query("INSERT INTO kh_role(id,role_name,role_code,status) VALUES(201,'user','ROLE_USER',1),(202,'admin','ROLE_ADMIN',1),(203,'reviewer','ROLE_REVIEWER',$1)",[recipe.roleDisabled?0:1]);
      if (recipe.missingRole) await data.query('DELETE FROM kh_role WHERE id=201');
      await data.query('INSERT INTO kh_user(id,username,password,email,real_name,avatar,status,email_verified,created_at,updated_at,deleted) VALUES(101,$1,$2,$3,$4,$5,$6,$7,$8,$8,$9)', ['alice',recipe.storedPassword ?? baseHash,'alice@example.invalid','合成 Alice',null,recipe.status ?? 1,recipe.verified ?? 1,new Date(STAMP),recipe.deleted ?? false]);
      if (!recipe.noLinks && !recipe.missingRole) {
        await data.query('INSERT INTO kh_user_role(id,user_id,role_id,created_at) VALUES(301,101,201,$1),(302,101,203,$1)',[new Date(STAMP)]);
      }
      if (recipe.reviewerUsers) {
        for (const [id,status,deleted] of [['102',0,false],['103',1,true],['104',1,false]]) {
          await data.query('INSERT INTO kh_user(id,username,password,status,deleted,created_at,updated_at) VALUES($1,$2,$3,$4,$5,$6,$6)',[id,'synthetic-'+id,baseHash,status,deleted,new Date(STAMP)]);
          await data.query('INSERT INTO kh_user_role(id,user_id,role_id,created_at) VALUES($1,$2,203,$3)',[String(Number(id)+300),id,new Date(STAMP)]);
        }
      }
      if (recipe.adminOnly) {
        await data.query('DELETE FROM kh_user_role');
        await data.query('INSERT INTO kh_user_role(id,user_id,role_id,created_at) VALUES(301,101,202,$1)',[new Date(STAMP)]);
      }
      if (recipe.duplicateEmail) {
        await data.query("INSERT INTO kh_user(id,username,password,email,created_at,updated_at) VALUES(102,'duplicate-email',$1,'alice@example.invalid',$2,$2)",[baseHash,new Date(STAMP)]);
      }
      if (recipe.pageSeed) {
        for (const [id,username,email,status,deleted,created] of [
          ['102','ALICE','second@example.invalid',1,false,STAMP],
          ['103','  Alice  ','spaces@example.invalid',0,false,'2024-01-03T00:00:00.000Z'],
          ['104','percent%underscore_','wild@example.invalid',9,false,'2024-01-04T00:00:00.000Z'],
          ['105','合成用户','unicode@example.invalid',1,false,'2024-01-05T00:00:00.000Z'],
          ['106','deleted','deleted@example.invalid',1,true,'2024-01-06T00:00:00.000Z'],
        ]) {
          await data.query('INSERT INTO kh_user(id,username,password,email,status,deleted,created_at,updated_at) VALUES($1,$2,$3,$4,$5,$6,$7,$7)',[id,username,baseHash,email,status,deleted,new Date(created)]);
          await data.query('INSERT INTO kh_user_role(id,user_id,role_id,created_at) VALUES($1,$2,201,$3)',[String(Number(id)+300),id,new Date(STAMP)]);
        }
        await data.query('INSERT INTO kh_user_role(id,user_id,role_id,created_at) VALUES(499,104,203,$1)',[new Date(STAMP)]);
      }
      if (recipe.documents) {
        for (const [id,author,creator,status,deleted,isPublic,views,likes,comments] of [
          ['701','101','999',0,false,false,3,4,5],
          ['702','101','999',1,false,true,7,8,9],
          ['703','101','101',2,false,false,11,12,13],
          ['704','101','101',3,false,false,17,18,19],
          ['705','101','101',1,true,true,100,100,100],
          ['706','999','101',1,false,true,200,200,200],
          ['707',null,'101',0,false,false,300,300,300],
        ]) {
          await data.query('INSERT INTO kh_document(id,title,content_id,author_id,create_by,status,deleted,is_public,view_count,like_count,comment_count,created_at,updated_at) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$12)',[id,'synthetic stats '+id,'synthetic-stat-content-'+id,author,creator,status,deleted,isPublic,views,likes,comments,new Date(STAMP)]);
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
      let release, reject, timer;
      const promise = new Promise((resolve, fail) => {release=resolve; reject=fail;});
      return {
        async wait() {
          count++;
          if (count === 1) timer=setTimeout(()=>reject(new Error('Synthetic barrier did not receive both callers')),10000);
          if (count === 2) {clearTimeout(timer); release();}
          await promise;
        },
        assertComplete() {if(count!==2) throw new Error('Invalid original race observation: barrier count '+count);},
      };
    }
    function makeServices(recipe) {
      let idIndex = 0;
      const calls = new Map();
      const pending = new Set();
      const enter = stage => {
        const count=(calls.get(stage)||0)+1; calls.set(stage,count);
        if (recipe.fail===stage || (recipe.failAt?.stage===stage && recipe.failAt.call===count)) {
          note({kind:'controlled-fault',stage,call:count});
          throw new Error('synthetic '+stage+' failure');
        }
        return count;
      };
      const track = task => {
        pending.add(task); task.then(()=>pending.delete(task),()=>pending.delete(task)); return task;
      };
      const after = async (stage,count) => {
        if(recipe.after?.stage===stage && recipe.after.call===count) {
          note({kind:'controlled-concurrent-write',stage,call:count,statements:recipe.after.sql});
          for(const query of recipe.after.sql) await data.query(query);
        }
      };
      ids.nextSnowflakeId = () => {
        const value = recipe.idSequence ? recipe.idSequence[idIndex++] : originals.nextId();
        if (value === undefined) throw new Error('Synthetic ID sequence exhausted');
        note({kind:'id',value,forced:Boolean(recipe.idSequence)});
        return value;
      };
      for (const method of ['hash','compare']) bcrypt[method] = (...args) => track((async () => {
        note({kind:'call',stage:method,args}); enter(method);
        const value = await originals[method](...args);
        note({kind:'return',stage:method,value}); return value;
      })());
      const barrier = ['raceRegister','raceAssign','raceEmail','raceReplace'].includes(recipe.op) ? makeBarrier() : null;
      const repository = (kind, label) => new Proxy(repositories[kind], {
        get(target, prop) {
          if (['findOne','find','count','create','save','update','delete','remove'].includes(prop)) return (...args) => {
            const stage = kind+'.'+prop;
            note({kind:'call',stage,label,args});
            const count=enter(stage);
            if (prop === 'create') {
              const value = target[prop](...args); note({kind:'return',stage,label,value}); return value;
            }
            return track((async () => {
              const value = await target[prop](...args);
              note({kind:'return',stage,label,value});
              await after(stage,count);
              const raceRead = value===null && (
                (recipe.op==='raceRegister' && stage==='user.findOne' && has(args[0].where,'username')) ||
                (recipe.op==='raceEmail' && stage==='user.findOne' && has(args[0].where,'email')) ||
                (recipe.op==='raceAssign' && stage==='link.findOne')
              );
              if(barrier && (raceRead || (recipe.op==='raceReplace' && stage==='link.delete'))) {
                note({kind:'barrier',stage,label}); await barrier.wait();
              }
              return value;
            })());
          };
          if (prop === 'createQueryBuilder') return (...args) => {
            const builder = target.createQueryBuilder(...args);
            for(const terminal of ['getRawMany','getRawOne','getManyAndCount']) {
              const original=builder[terminal].bind(builder);
              builder[terminal]=(...queryArgs)=>track((async()=>{
                const stage=kind==='link' && terminal==='getRawMany'?'roles.query':kind+'.'+terminal;
                note({kind:'call',stage,label,args:queryArgs}); const count=enter(stage);
                let value;
                if(kind==='document' && terminal==='getRawOne' && has(recipe,'rawSum')) {
                  note({kind:'controlled-number-conversion-only',stage,raw:recipe.rawSum});
                  value=recipe.rawSum;
                } else value=await original(...queryArgs);
                note({kind:'return',stage,label,value}); await after(stage,count); return value;
              })());
            }
            return builder;
          };
          return typeof target[prop] === 'function' ? target[prop].bind(target) : target[prop];
        },
      });
      const users = label => new UserService(repository('user',label),repository('role',label),repository('link',label),repository('document',label));
      const user = users('main');
      const roles = new RoleService(repository('role','main'),repository('link','main'));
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
        note({kind:'call',stage,payload,options}); enter(stage);
        const value=realSign(payload,options); note({kind:'return',stage,value,decoded:jwt.decode(value)}); return value;
      };
      jwt.verify = token => {
        note({kind:'call',stage:'verify',token}); enter('verify');
        const value=has(recipe,'verifyResult') ? recipe.verifyResult : realVerify(token);
        note({kind:'return',stage:'verify',value}); return value;
      };
      const config = {REQUIRE_EMAIL_VERIFICATION:'false'};
      if (has(recipe,'accessExpires')) config.JWT_ACCESS_EXPIRES=recipe.accessExpires;
      if (has(recipe,'refreshExpires')) config.JWT_REFRESH_EXPIRES=recipe.refreshExpires;
      // This scope observes PG and old auth inputs. Any unexpected mail/Redis
      // dependency call is retained and makes the collector invalid, not a no-op.
      let unexpectedExternalCall=false;
      const controlled = name => new Proxy({}, {
        get(_target, prop) {return async (...args)=>{
          unexpectedExternalCall=true;
          note({kind:'unexpected-external-boundary',stage:name+'.'+String(prop),args});
          throw new Error('Unexpected external dependency in identity-only recipe');
        };},
      });
      return {
        user,users,roles,userController:new UserController(user),roleController:new RoleController(roles),
        auth:new AuthService(user,jwt,new ConfigService(config),controlled('email'),controlled('activation'),controlled('reset')),realSign,
        async drain() {
          if(pending.size) note({kind:'capture-drain-after-service-outcome',count:pending.size});
          while(pending.size) await Promise.allSettled([...pending]);
        },
        validateCapture() {
          if(unexpectedExternalCall) throw new Error('Invalid identity-only observation reached an external dependency');
          if(barrier) barrier.assertComplete();
        },
      };
    }
    async function invoke(recipe, services) {
      const {user,users,roles,userController,roleController,auth,realSign}=services;
      const id=has(recipe,'id')?recipe.id:'101';
      const roleId=has(recipe,'roleId')?recipe.roleId:id;
      switch(recipe.op) {
        case 'build': return user.buildAuthUser(id);
        case 'roles': return user.getRoleCodes(id);
        case 'findUsername': return user.findByUsername(recipe.username);
        case 'findEmail': return user.findByEmail(recipe.email);
        case 'reviewers': return auth.getReviewerIds();
        case 'register': return auth.register(recipe.input ?? {username:'new-user',password:'synthetic-password'});
        case 'registerDirect': return user.register(recipe.input);
        case 'createUser': return user.createUser(recipe.input);
        case 'createUserController': return userController.createUser(recipe.input);
        case 'updateUser': return user.updateUser(id,recipe.input);
        case 'updateProfile': return user.updateProfile(id,recipe.input);
        case 'deleteUser': return user.deleteUser(id);
        case 'deleteUserTwice': await user.deleteUser(id); return user.deleteUser(id);
        case 'getUserVO': return user.getUserVO(id);
        case 'getUserRoleCodes': return user.getUserRoleCodes(id);
        case 'pageUsers': return user.pageUsers(recipe.query);
        case 'replaceRoles': return user.replaceRoles(id,recipe.roleCodes);
        case 'replaceRolesController': return userController.assignRoles(id,{roleCodes:recipe.roleCodes});
        case 'listAllRoles': return user.listAllRoles();
        case 'roleList': return roles.listAll();
        case 'roleGet': return roles.getById(roleId);
        case 'roleCreate': return roles.create(recipe.input);
        case 'roleUpdate': return roles.update(roleId,recipe.input);
        case 'roleDelete': return roles.delete(roleId);
        case 'roleCreateController': return roleController.createRole(recipe.input);
        case 'roleUpdateController': return roleController.updateRole(roleId,recipe.input);
        case 'changePassword': return user.changePassword(id,has(recipe,'oldPassword')?recipe.oldPassword:'synthetic-password','synthetic-new-password');
        case 'resetPassword': return user.resetPassword(id,'synthetic-new-password');
        case 'resetPasswordByEmail': return user.resetPasswordByEmail(has(recipe,'email')?recipe.email:'alice@example.invalid','synthetic-new-password');
        case 'activateEmail': return user.activateEmail(id);
        case 'statistics': return user.getUserStatistics(id);
        case 'resetThenRefresh': {
          const token=realSign({sub:'101',type:'refresh'});
          note({kind:'controlled-pre-reset-token',token});
          await user.resetPassword('101','synthetic-new-password');
          return auth.refresh(token);
        }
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
        case 'warmV8': {
          const call=value=>{
            if(recipe.target==='roleGet') return roles.getById(value);
            if(recipe.target==='replaceRoles') return user.replaceRoles(value,recipe.roleCodes);
            if(recipe.target==='statistics') return user.getUserStatistics(value);
            return user[recipe.target](value);
          };
          for(let index=0;index<7;index++) {
            try {await call('999');}
            catch(error) {note({kind:'warm-error',index,error:failure(error)});}
          }
          return call(id);
        }
        case 'raceEmail': {
          const left=users('left'), right=users('right');
          const outcomes=await Promise.allSettled([
            left.register({username:'left-email',password:'synthetic-password',email:'shared@example.invalid'}),
            right.register({username:'right-email',password:'synthetic-password',email:'shared@example.invalid'}),
          ]);
          return outcomes.map(item=>item.status==='fulfilled'?{ok:true,value:item.value}:{ok:false,error:failure(item.reason)});
        }
        case 'raceReplace': {
          const left=users('left'), right=users('right');
          const outcomes=await Promise.allSettled([
            left.replaceRoles('101',recipe.roleSets[0]),right.replaceRoles('101',recipe.roleSets[1]),
          ]);
          return outcomes.map(item=>item.status==='fulfilled'?{ok:true,value:item.value}:{ok:false,error:failure(item.reason)});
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
    if(new Set(inputs.map(item=>item.name)).size!==inputs.length) throw new Error('Duplicate identity recipe name');
    if(inputs.filter(item=>item.group==='v7-same-input').length!==140) throw new Error('Historical input group changed unexpectedly');
    write('recipes.json',inputs);
    const observations=[];
    for (const recipe of inputs) {
      fs.appendFileSync(path.join(output,'progress.ndjson'),JSON.stringify(plain({phase:'starting',input:recipe}))+'\n');
      let before;
      try {await reset(recipe); before=await snapshot();}
      catch(error) {write('setup-failure.json',{phase:'setup',input:recipe,error:failure(error)}); throw error;}
      const services=makeServices(recipe);
      trace=[]; recording=true;
      let outcome;
      try {
        const value=await invoke(recipe,services);
        outcome={ok:true,value,json:JSON.stringify(value)};
      }
      catch(error) {outcome={ok:false,error:failure(error)};}
      await services.drain();
      recording=false;
      bcrypt.hash=originals.hash; bcrypt.compare=originals.compare; ids.nextSnowflakeId=originals.nextId;
      const observation={name:recipe.name,input:recipe,before,outcome,trace,after:await snapshot()};
      if (!trace.length) throw new Error('Recipe did not reach any original boundary: '+recipe.name);
      observations.push(observation); append(observation);
      services.validateCapture();
      process.stdout.write(recipe.name+'\n');
    }
    // Confirm representative successful paths execute the original repository.
    // Other recipes deliberately fail before SQL (for example update(undefined)).
    for (const name of ['build-id-0','register-normal','login-normal','refresh-normal','assign-new','v8-admin-create-default','v8-admin-create-controller-shape','v8-update-empty','v8-page-default','v8-replace-roles-one','v8-role-create-normal','v8-role-delete-unbound','v8-stats-author-deleted-and-all-statuses']) {
      const item=observations.find(value=>value.name===name);
      if (!item?.outcome.ok || !item.trace.some(t=>t.kind==='sql')) throw new Error('Missing successful original SQL path: '+name);
    }
    write('observed.json',observations);
    write('summary.json',{count:observations.length,historicalCount:inputs.filter(item=>item.group==='v7-same-input').length,seedCount:seedObservations.length,scope:'direct original v8 services/controllers; real PG and SDK, controlled boundaries and Number-only raw SUM supplement explicitly recorded',database:DATABASE});
    if(JSON.stringify(sdkHash())!==JSON.stringify(initialSdkHash)) throw new Error('JWT SDK changed during capture');
  } finally {
    recording=false;
    bcrypt.hash=originals.hash; bcrypt.compare=originals.compare; ids.nextSnowflakeId=originals.nextId;
    if(data.isInitialized) await data.destroy();
  }
}

main().catch(error=>{process.stderr.write(JSON.stringify(failure(error),null,2)+'\n');process.exitCode=1;});
