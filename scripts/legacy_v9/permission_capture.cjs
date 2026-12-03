'use strict';

// Execute only through permission_capture.py after the coordinator's release.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const recipes = require('./permission_cases.cjs');
const SOURCE = '64dedb2f442aed9d54b15da9877f34f38a256081';
const OWNER = 'knowledge-hub v9 permissions synthetic evidence only';
const STAMP = '2024-01-02T03:04:05.678Z';
const PASSWORD = 'synthetic-v9-permission-password';
const SECRET = 'synthetic-v9-permission-jwt-secret';
const has = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
const hash = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');

function plain(value) {
  if (value === undefined) return {$undefined:true};
  if (value instanceof Date) return {$date:value.toISOString()};
  if (typeof value === 'bigint') return {$bigint:String(value)};
  if (typeof value === 'number' && !Number.isFinite(value)) return {$number:String(value)};
  if (typeof value === 'function') return {$function:value.name};
  if (typeof value === 'symbol') return {$symbol:String(value)};
  if (Array.isArray(value)) return value.map(plain);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key,item]) => [key,plain(item)]));
  }
  return value;
}

function failure(error) {
  const result = {name:error.name, message:error.message};
  for (const key of ['code','detail','constraint','table','column','query','parameters']) {
    if (error[key] !== undefined) result[key] = plain(error[key]);
  }
  if (typeof error.getStatus === 'function') result.status = error.getStatus();
  if (typeof error.getResponse === 'function') result.response = plain(error.getResponse());
  if (Array.isArray(error.errors)) result.errors = error.errors.map(failure);
  return result;
}

function packageRoot(requireFrom, name) {
  const entry = requireFrom.resolve(name);
  let directory = path.dirname(entry);
  while (true) {
    const file = path.join(directory,'package.json');
    if (fs.existsSync(file) && JSON.parse(fs.readFileSync(file,'utf8')).name === name) {
      return {entry, directory, metadata:JSON.parse(fs.readFileSync(file,'utf8'))};
    }
    const parent = path.dirname(directory);
    if (parent === directory) throw new Error('Cannot resolve SDK package '+name);
    directory = parent;
  }
}

function bindSdk(req, exported) {
  const pgReq=createRequire(req.resolve('pg'));
  const typeReq=createRequire(pgReq.resolve('pg-types'));
  const groups = [
    [req,'typeorm'],[req,'pg'],[req,'bcryptjs'],[req,'@nestjs/common'],
    [req,'@nestjs/jwt'],[req,'@nestjs/config'],[req,'@nestjs/typeorm'],[req,'reflect-metadata'],
    [createRequire(req.resolve('@nestjs/jwt')),'jsonwebtoken'],
    ...['pg-types','pg-protocol','pg-connection-string','pg-pool','pgpass'].map(name=>[pgReq,name]),
    ...['pg-int8','postgres-array','postgres-bytea','postgres-date','postgres-interval'].map(name=>[typeReq,name]),
  ];
  const files = new Map();
  const packages = {};
  const walk = directory => {
    for (const item of fs.readdirSync(directory,{withFileTypes:true})) {
      if (item.name === 'node_modules') continue;
      const file = path.join(directory,item.name);
      if (item.isDirectory()) walk(file);
      else if (item.isFile() && /\.(?:js|cjs|mjs|json|node)$/.test(item.name)) {
        const relative = path.relative(exported,fs.realpathSync(file)).split(path.sep).join('/');
        if (relative.startsWith('../')) throw new Error('SDK escaped the fixed export: '+relative);
        files.set(relative,hash(file));
      }
    }
  };
  for (const [requireFrom,name] of groups) {
    const found = packageRoot(requireFrom,name);
    packages[name] = {
      version:found.metadata.version,
      entry:path.relative(exported,fs.realpathSync(found.entry)).split(path.sep).join('/'),
      entrySha256:hash(found.entry),
    };
    walk(found.directory);
  }
  return {packages,files:Object.fromEntries([...files].sort(([a],[b])=>a.localeCompare(b)))};
}

function barrier() {
  let count = 0, release, reject, timer;
  const promise = new Promise((resolve,fail) => {release=resolve; reject=fail;});
  return {
    async wait() {
      count++;
      if (count === 1) timer=setTimeout(()=>reject(new Error('Capture barrier incomplete')),10000);
      if (count === 2) {clearTimeout(timer);release();}
      await promise;
    },
    complete() {return count === 2;},
  };
}

async function main() {
  if (process.env.KH_V9_PERMISSION_CAPTURE !== SOURCE) throw new Error('Use the guarded Python wrapper');
  const exported = path.resolve(process.argv[2]);
  const output = path.resolve(process.argv[3]);
  const database = process.argv[4];
  if (!/^knowledge_hub_legacy_v9_permissions(?:_[0-9]{3})?$/.test(database)) {
    throw new Error('Database is outside the assigned permission prefix');
  }
  const req = createRequire(path.join(exported,'package.json'));
  const sdkBefore = bindSdk(req,exported);
  req('reflect-metadata');
  const {DataSource} = req('typeorm');
  const bcrypt = req('bcryptjs');
  const {JwtService} = req('@nestjs/jwt');
  const {ConfigService} = req('@nestjs/config');
  const ids = req('./dist/common/snowflake-id.js');
  const originals = {nextId:ids.nextSnowflakeId,compare:bcrypt.compare};
  const entities = {};
  for (const [key,file,name] of [
    ['permission','user/entities/permission.entity','PermissionEntity'],
    ['rolePermission','user/entities/role-permission.entity','RolePermissionEntity'],
    ['userPermission','user/entities/user-permission.entity','UserPermissionEntity'],
    ['userRole','user/entities/user-role.entity','UserRoleEntity'],
    ['role','user/entities/role.entity','RoleEntity'],
    ['user','user/entities/user.entity','UserEntity'],
    ['document','document/entities/document.entity','DocumentEntity'],
  ]) entities[key] = req('./dist/'+file+'.js')[name];
  const {PermissionService} = req('./dist/user/permission.service.js');
  const {UserService} = req('./dist/user/user.service.js');
  const {RoleService} = req('./dist/user/role.service.js');
  const {UserController} = req('./dist/user/user.controller.js');
  const {AuthService} = req('./dist/auth/auth.service.js');
  let trace = [], recording = false, harnessFailure = null;
  const note = value => {if (recording) trace.push(plain(value));};
  const data = new DataSource({
    type:'postgres',host:'127.0.0.1',port:55432,username:'kh_test',
    password:'local-contract-only',database,entities:Object.values(entities),synchronize:false,
    extra:{max:6,options:'-c timezone=UTC'},
    logging:['query','error'],logger:{
      logQuery:(query,parameters)=>note({kind:'sql',query,parameters:parameters || []}),
      logQueryError:(error,query,parameters)=>note({kind:'sql-error',message:String(error),query,parameters:parameters || []}),
      logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){},
    },
  });
  const write = (name,value) => fs.writeFileSync(path.join(output,name),
    JSON.stringify(plain(value),null,2)+'\n',{flag:'wx'});
  const append = (name,value) => fs.appendFileSync(path.join(output,name),JSON.stringify(plain(value))+'\n');
  const tableNames = ['kh_permission','kh_role_permission','kh_user_permission',
    'kh_user','kh_role','kh_user_role','kh_document','kh_document_review','kh_team','kh_team_member'];
  const snapshot = async () => {
    const result = {};
    for (const table of tableNames) result[table] = await data.query('SELECT * FROM '+table+' ORDER BY id');
    result.permission_times = await data.query('SELECT id,created_at::text,updated_at::text FROM kh_permission ORDER BY id');
    result.user_times = await data.query('SELECT id,created_at::text,updated_at::text,last_login_at::text FROM kh_user ORDER BY id');
    return result;
  };
  const captureErrors = [];
  try {
    write('sdk-before.json',sdkBefore);
    await data.initialize();
    const owners = await data.query("SELECT current_database() AS name,shobj_description(oid,'pg_database') AS owner FROM pg_database WHERE datname=current_database()");
    if (owners[0]?.name !== database || owners[0]?.owner !== OWNER) throw new Error('Unowned database');
    const tables = await data.query("SELECT tablename FROM pg_tables WHERE schemaname='public'");
    if (tables.length) throw new Error('Existing public tables; retain the old database');
    const sql = fs.readFileSync(path.join(exported,'init-scripts/postgresql/init.sql'),'utf8');
    const statements = sql.split(';').map(item=>item.trim()).filter(Boolean);
    if (statements.length !== 26 || statements.some(item=>item.includes('$$'))) {
      throw new Error('Fixed v9 initializer statement shape changed');
    }
    trace=[];recording=true;
    for (const statement of statements) await data.query(statement);
    recording=false;
    const catalog = {
      columns:await data.query("SELECT table_name,column_name,data_type,is_nullable,column_default,character_maximum_length FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name,ordinal_position"),
      indexes:await data.query("SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY tablename,indexname"),
      constraints:await data.query("SELECT c.relname AS table_name,k.conname,k.contype,pg_get_constraintdef(k.oid) AS definition FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' ORDER BY c.relname,k.conname"),
      postgres:await data.query("SELECT version(),current_setting('TimeZone') AS timezone"),
    };
    write('initialization.json',{statements,trace,catalog,snapshot:await snapshot()});
    const repositories = Object.fromEntries(Object.entries(entities).map(([key,entity])=>[key,data.getRepository(entity)]));
    const baseHash = await bcrypt.hash(PASSWORD,10);
    const baselineSql = [
      "INSERT INTO kh_role(id,role_name,role_code,status) VALUES (201,'regular','ROLE_USER',1),(202,'admin','ROLE_ADMIN',1),(203,'reviewer','ROLE_REVIEWER',1),(204,'disabled','ROLE_DISABLED',0)",
      "INSERT INTO kh_permission(id,parent_id,permission_name,permission_code,permission_type,sort,status,deleted,created_at,updated_at) VALUES (401,0,'root','root',1,1,1,false,'"+STAMP+"','"+STAMP+"'),(402,401,'direct','direct',2,2,1,false,'"+STAMP+"','"+STAMP+"'),(403,401,'role','role',2,3,1,false,'"+STAMP+"','"+STAMP+"'),(404,401,'shared','shared',2,4,1,false,'"+STAMP+"','"+STAMP+"'),(405,401,'disabled','disabled',2,5,0,false,'"+STAMP+"','"+STAMP+"'),(406,401,'deleted','deleted',2,6,1,true,'"+STAMP+"','"+STAMP+"'),(407,999,'orphan','orphan',1,7,1,false,'"+STAMP+"','"+STAMP+"'),(408,405,'hidden child','hidden:child',2,8,1,false,'"+STAMP+"','"+STAMP+"'),(409,0,'permission menu','system:permission',1,9,1,false,'"+STAMP+"','"+STAMP+"'),(410,0,'list','document:list',2,10,1,false,'"+STAMP+"','"+STAMP+"'),(411,0,'unbound','unbound',1,1,1,false,'2024-01-03T00:00:00Z','2024-01-03T00:00:00Z'),(412,413,'cycle-a','cycle:a',1,12,1,false,'"+STAMP+"','"+STAMP+"'),(413,412,'cycle-b','cycle:b',1,13,1,false,'"+STAMP+"','"+STAMP+"'),(414,414,'self','self',1,14,1,false,'"+STAMP+"','"+STAMP+"')",
      "INSERT INTO kh_user_role(id,user_id,role_id,created_at) VALUES(301,101,201,'"+STAMP+"'),(302,102,201,'"+STAMP+"'),(303,103,201,'"+STAMP+"')",
      "INSERT INTO kh_role_permission(id,role_id,permission_id,created_at) VALUES(501,201,403,'"+STAMP+"'),(502,201,404,'"+STAMP+"'),(503,204,402,'"+STAMP+"')",
      "INSERT INTO kh_user_permission(id,user_id,permission_id,created_at) VALUES(601,101,402,'"+STAMP+"'),(602,101,404,'"+STAMP+"'),(603,102,402,'"+STAMP+"'),(604,103,402,'"+STAMP+"')",
    ];
    write('baseline.json',{timestamp:STAMP,password:PASSWORD,passwordHash:baseHash,statements:baselineSql});
    async function setup(recipe) {
      await data.query('DROP FUNCTION IF EXISTS permission_probe_failure() CASCADE');
      await data.query('TRUNCATE '+tableNames.join(','));
      for (const [id,username,status,deleted,verified] of [
        ['101','active',1,false,1],['102','disabled',0,false,1],
        ['103','deleted',1,true,1],['104','unverified',1,false,0],
      ]) await data.query('INSERT INTO kh_user(id,username,password,status,deleted,email_verified,created_at,updated_at) VALUES($1,$2,$3,$4,$5,$6,$7,$7)',
        [id,username,baseHash,status,deleted,verified,new Date(STAMP)]);
      for (const statement of baselineSql) await data.query(statement);
      for (const statement of recipe.setup || []) await data.query(statement);
      if (recipe.trigger) {
        const table = recipe.trigger === 'role-link' ? 'kh_role_permission' : 'kh_user_permission';
        await data.query("CREATE FUNCTION permission_probe_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.permission_id=403 THEN RAISE EXCEPTION 'synthetic second permission failure'; END IF; RETURN NEW; END $$");
        await data.query('CREATE TRIGGER permission_probe BEFORE INSERT ON '+table+' FOR EACH ROW EXECUTE FUNCTION permission_probe_failure()');
      }
    }
    function services(recipe) {
      const counts = new Map();
      let idIndex = 0;
      const race = recipe.op.startsWith('parallel') ? barrier() : null;
      const enter = stage => {
        const call=(counts.get(stage)||0)+1;counts.set(stage,call);
        if (recipe.failAt?.stage === stage && recipe.failAt.call === call) {
          note({kind:'controlled-fault',stage,call});
          throw new Error('synthetic '+stage+' failure');
        }
        return call;
      };
      const after = async (stage,call,label) => {
        for (const change of recipe.after || []) {
          if (change.stage !== stage || change.call !== call) continue;
          note({kind:'controlled-interleaving',stage,call,label,sql:change.sql});
          try {for (const statement of change.sql) await data.query(statement);}
          catch (error) {harnessFailure=failure(error);throw error;}
        }
        if (race && stage === (recipe.op === 'parallelRoleAssign' ? 'rolePermission.delete' : 'userPermission.delete')) {
          note({kind:'two-caller-barrier',stage,label});await race.wait();
        }
      };
      ids.nextSnowflakeId = () => {
        enter('id');
        const value = recipe.idSequence ? recipe.idSequence[idIndex++] : originals.nextId();
        note({kind:'id',value,controlled:Boolean(recipe.idSequence)});
        if (value === undefined) throw new Error('Synthetic ID sequence exhausted');
        return value;
      };
      bcrypt.compare = async (...args) => {
        note({kind:'call',stage:'bcrypt.compare',args});enter('bcrypt.compare');
        const value=await originals.compare(...args);note({kind:'return',stage:'bcrypt.compare',value});return value;
      };
      const repository = (kind,stageName,label) => new Proxy(repositories[kind],{
        get(target,prop) {
          if (['findOne','find','count','create','save','delete','update','remove'].includes(prop)) {
            return (...args) => {
              const stage=stageName+'.'+prop;note({kind:'call',stage,label,args});const call=enter(stage);
              if (prop === 'create') {
                const value=target[prop](...args);note({kind:'return',stage,label,value});return value;
              }
              return (async()=>{
                try {
                  const value=await target[prop](...args);
                  note({kind:'return',stage,label,value});await after(stage,call,label);return value;
                } catch(error) {note({kind:'throw',stage,label,error:failure(error)});throw error;}
              })();
            };
          }
          if (prop === 'createQueryBuilder') return (...args) => {
            const builder=target.createQueryBuilder(...args);
            for (const terminal of ['getRawMany','getManyAndCount','getRawOne']) {
              const original=builder[terminal].bind(builder);
              builder[terminal]=async (...queryArgs)=>{
                const stage=stageName+'.'+terminal;note({kind:'call',stage,label,args:queryArgs});
                const call=enter(stage);
                try {
                  const value=await original(...queryArgs);
                  note({kind:'return',stage,label,value});await after(stage,call,label);return value;
                } catch(error) {note({kind:'throw',stage,label,error:failure(error)});throw error;}
              };
            }
            return builder;
          };
          return typeof target[prop] === 'function' ? target[prop].bind(target) : target[prop];
        },
      });
      const permission = label => new PermissionService(
        repository('permission','permission',label),repository('rolePermission','rolePermission',label),
        repository('userPermission','userPermission',label),repository('userRole','permissionRoles',label),
        repository('role','role',label));
      const permissions=permission('main');
      const user = new UserService(repository('user','user','main'),repository('role','authRole','main'),
        repository('userRole','authRoles','main'),repository('document','document','main'),permissions);
      const jwt = new JwtService({secret:SECRET});
      const originalSign=jwt.sign.bind(jwt);
      jwt.sign=(payload,options)=>{
        const stage='sign.'+payload.type;note({kind:'call',stage,payload,options});enter(stage);
        const value=originalSign(payload,options);note({kind:'return',stage,value,decoded:jwt.decode(value)});return value;
      };
      const prohibited = new Proxy({}, {get:(_target,name)=>()=>{
        harnessFailure={name:'ScopeViolation',message:'Unexpected mail/Redis dependency '+String(name)};
        throw new Error(harnessFailure.message);
      }});
      const auth=new AuthService(user,jwt,new ConfigService({REQUIRE_EMAIL_VERIFICATION:'false'}),
        prohibited,prohibited,prohibited);
      const legacyRole=new RoleService(repository('role','legacyRole','main'),repository('userRole','legacyUserRole','main'));
      const controller=new UserController(user,permissions);
      return {permissions,permission,user,auth,legacyRole,controller,race,
        refreshToken:originalSign({sub:'101',username:'active',type:'refresh'},{expiresIn:'7d'})};
    }
    async function dispatch(recipe,context) {
      const {permissions,user,auth,controller,legacyRole}=context;
      const permissionId=has(recipe,'id')?recipe.id:'402';
      const roleId=has(recipe,'id')?recipe.id:'201';
      const userId=has(recipe,'id')?recipe.id:'101';
      const credentials={
        username:has(recipe,'username')?recipe.username:'active',
        password:has(recipe,'password')?recipe.password:PASSWORD,
      };
      switch(recipe.op) {
        case 'listAll':return permissions.listAll();
        case 'getById':return permissions.getById(permissionId);
        case 'getChildren':return permissions.getChildren(has(recipe,'id')?recipe.id:'401');
        case 'create':return permissions.create(recipe.input);
        case 'update':return permissions.update(permissionId,recipe.input);
        case 'delete':return permissions.delete(permissionId);
        case 'page':return permissions.page(has(recipe,'query')?recipe.query:{});
        case 'getTree':return permissions.getTree();
        case 'getRolePermissionIds':return permissions.getRolePermissionIds(roleId);
        case 'assignRolePermissions':return permissions.assignRolePermissions(roleId,recipe.input);
        case 'getUserDirectPermissionIds':return permissions.getUserDirectPermissionIds(userId);
        case 'assignUserPermissions':return permissions.assignUserPermissions(userId,recipe.input);
        case 'getUserPermissionCodes':return permissions.getUserPermissionCodes(userId);
        case 'buildAuthUser':return user.buildAuthUser(userId);
        case 'validateCredentials':return user.validateCredentials(credentials.username,credentials.password);
        case 'login':return auth.login(credentials);
        case 'refresh':return auth.refresh(context.refreshToken);
        case 'getMe':return auth.getMe(userId);
        case 'getUserPermissionsController':return controller.getUserPermissions(userId);
        case 'assignUserPermissionsController':return controller.assignUserPermissions(userId,recipe.input);
        case 'legacyRoleDelete':return legacyRole.delete(roleId);
        case 'parallelRoleAssign':
        case 'parallelUserAssign': {
          const method=recipe.op === 'parallelRoleAssign' ? 'assignRolePermissions' : 'assignUserPermissions';
          const id=recipe.op === 'parallelRoleAssign' ? roleId : userId;
          const outcomes=await Promise.allSettled(recipe.sets.map((permissionIds,index)=>
            context.permission('parallel-'+index)[method](id,{permissionIds})));
          if (!context.race.complete()) {
            harnessFailure={name:'InvalidBarrier',message:'Capture concurrency barrier was not completed'};
            throw new Error(harnessFailure.message);
          }
          return outcomes.map(value=>value.status==='fulfilled' ?
            {status:value.status,value:value.value} : {status:value.status,error:failure(value.reason)});
        }
        default:throw new Error('Unknown capture operation '+recipe.op);
      }
    }
    const inputs=recipes();
    write('recipes.json',inputs);
    const observations=[];
    for (const recipe of inputs) {
      recording=false;trace=[];harnessFailure=null;
      append('progress.ndjson',{stage:'start',name:recipe.name,at:new Date().toISOString()});
      await setup(recipe);
      const before=await snapshot();
      const context=services(recipe);
      trace=[];recording=true;
      let outcome;
      try {
        const value=await dispatch(recipe,context);
        outcome={ok:true,value:plain(value),json:plain(JSON.stringify(value))};
      } catch(error) {outcome={ok:false,error:failure(error)};}
      recording=false;
      const observation={name:recipe.name,input:recipe,before,outcome,trace,after:await snapshot()};
      observations.push(observation);append('observations.ndjson',observation);
      if (harnessFailure) throw new Error('Invalid capture control: '+JSON.stringify(harnessFailure));
      append('progress.ndjson',{stage:'finished',name:recipe.name,at:new Date().toISOString()});
    }
    write('observed.json',observations);
    const sdkAfter=bindSdk(req,exported);
    write('sdk-after.json',sdkAfter);
    const sdkUnchanged=JSON.stringify(sdkBefore) === JSON.stringify(sdkAfter);
    write('summary.json',{
      inputs:inputs.length,observed:observations.length,original_success:observations.filter(x=>x.outcome.ok).length,
      original_errors:observations.filter(x=>!x.outcome.ok).length,sdk_unchanged:sdkUnchanged,
      all_inputs_recorded:inputs.length===observations.length,
      operations:[...new Set(inputs.map(x=>x.op))],
      scope:'Original service/real PG/controlled faults and concurrency only; no HTTP/DTO pipe or Python validation',
    });
    if (!sdkUnchanged) throw new Error('SDK changed during original capture');
  } catch(error) {
    captureErrors.push(error);
  } finally {
    try {
      ids.nextSnowflakeId=originals.nextId;bcrypt.compare=originals.compare;
    } catch(error) {captureErrors.push(error);}
    try {
      if (!fs.existsSync(path.join(output,'sdk-after.json'))) {
        write('sdk-after.json',bindSdk(req,exported));
      }
    } catch(error) {captureErrors.push(error);}
    try {
      if (data.isInitialized) await data.destroy();
    } catch(error) {captureErrors.push(error);}
  }
  if (captureErrors.length === 1) throw captureErrors[0];
  if (captureErrors.length) throw new AggregateError(captureErrors,'Permission capture and completion failures');
}

main().catch(error=>{process.stderr.write(JSON.stringify(failure(error),null,2)+'\n');process.exitCode=1;});
