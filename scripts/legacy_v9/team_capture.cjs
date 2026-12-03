'use strict';

// Invoke only through team_capture.py after root releases the original-run gate.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const recipes = require('./team_cases.cjs');
const DATABASE = 'knowledge_hub_legacy_v9_team';
const OWNER = 'knowledge-hub v9 team synthetic evidence only';
const STAMP = '2024-01-02 03:04:05.123456';
const has = (value, key) => Object.prototype.hasOwnProperty.call(value, key);

function plain(value) {
  if (value === undefined) return {$undefined:true};
  if (value instanceof Date) return {$date:value.toISOString()};
  if (typeof value === 'number' && !Number.isFinite(value)) return {$number:String(value)};
  if (Array.isArray(value)) return value.map(plain);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,plain(v)]));
  return value;
}

function failure(error) {
  const result = {name:error.name, message:error.message};
  for (const key of ['code','detail','constraint','table','column','query','parameters']) {
    if (error[key] !== undefined) result[key] = plain(error[key]);
  }
  if (typeof error.getStatus === 'function') result.status = error.getStatus();
  if (typeof error.getResponse === 'function') result.response = plain(error.getResponse());
  if (error instanceof AggregateError) result.errors = error.errors.map(failure);
  return result;
}

function barrier() {
  let count = 0;
  let release, reject, timer;
  const promise = new Promise((resolve, fail)=>{release=resolve; reject=fail;});
  return {
    async wait() {
      count++;
      if (count === 1) timer=setTimeout(()=>reject(new Error('Synthetic team barrier timed out')),10000);
      if (count === 2) {clearTimeout(timer); release();}
      await promise;
    },
    validate() {if(count !== 2) throw new Error('Race did not reach both original reads: '+count);},
  };
}

async function main() {
  if (process.env.KH_V9_TEAM_CAPTURE_RELEASED !== '1') throw new Error('Use the guarded Python launcher after release');
  const exported = path.resolve(process.argv[2]);
  const output = path.resolve(process.argv[3]);
  const req = createRequire(path.join(exported,'package.json'));
  req('reflect-metadata');
  const {DataSource} = req('typeorm');
  const {TeamService} = req('./dist/team/team.service.js');
  const {TeamEntity} = req('./dist/team/entities/team.entity.js');
  const {TeamMemberEntity} = req('./dist/team/entities/team-member.entity.js');
  const {UserEntity} = req('./dist/user/entities/user.entity.js');
  const ids = req('./dist/common/snowflake-id.js');
  const originalId = ids.nextSnowflakeId;
  let trace = [], recording = false;
  const note = value=>{if(recording) trace.push(plain(value));};
  const write = (name,value)=>fs.writeFileSync(path.join(output,name),JSON.stringify(plain(value),null,2)+'\n',{flag:'wx'});
  const append = (name,value)=>fs.appendFileSync(path.join(output,name),JSON.stringify(plain(value))+'\n');
  const data = new DataSource({
    type:'postgres',host:'127.0.0.1',port:55432,username:'kh_test',password:'local-contract-only',
    database:DATABASE,entities:[TeamEntity,TeamMemberEntity,UserEntity],synchronize:false,
    extra:{options:'-c timezone=UTC'},logging:['query','error'],logger:{
      logQuery:(query,parameters)=>note({kind:'sql',query,parameters:parameters || []}),
      logQueryError:(error,query,parameters)=>note({kind:'sql-error',message:String(error),query,parameters:parameters || []}),
      logQuerySlow(){},logSchemaBuild(){},logMigration(){},log(){},
    },
  });
  let captureError = null;
  try {
    const sdk = Object.fromEntries(['typeorm','pg','@nestjs/common'].map(name=>{
      const entry=req.resolve(name);
      let current=path.dirname(entry);
      while (true) {
        const candidate=path.join(current,'package.json');
        if(fs.existsSync(candidate)) {
          const metadata=JSON.parse(fs.readFileSync(candidate,'utf8'));
          if(metadata.name===name) return [name,{version:metadata.version,entry:path.relative(exported,fs.realpathSync(entry)).split(path.sep).join('/'),entrySha256:crypto.createHash('sha256').update(fs.readFileSync(entry)).digest('hex'),packageSha256:crypto.createHash('sha256').update(fs.readFileSync(candidate)).digest('hex')}];
        }
        const parent=path.dirname(current);
        if(parent===current) throw new Error('Cannot bind SDK '+name);
        current=parent;
      }
    }));
    write('sdk-resolution.json',sdk);
    await data.initialize();
    const owner = await data.query("SELECT current_database() AS name,shobj_description(oid,'pg_database') AS owner FROM pg_database WHERE datname=current_database()");
    if(owner[0]?.name!==DATABASE || owner[0]?.owner!==OWNER) throw new Error('Refusing an unowned team database');
    const tables = await data.query("SELECT tablename FROM pg_tables WHERE schemaname='public'");
    if(tables.length) throw new Error('Refusing an initialized team database; retain all previous rows');
    const initSql=fs.readFileSync(path.join(exported,'init-scripts/postgresql/init.sql'),'utf8');
    const statements=initSql.split(';').map(s=>s.trim()).filter(Boolean);
    if(statements.length!==26 || statements.some(s=>s.includes('$$'))) throw new Error('Unexpected fixed initializer');
    trace=[]; recording=true;
    for(const statement of statements) await data.query(statement);
    recording=false;
    const initTrace=trace;
    const snapshot = async()=>({
      teams:await data.query('SELECT * FROM kh_team ORDER BY id'),
      members:await data.query('SELECT * FROM kh_team_member ORDER BY id'),
      users:await data.query('SELECT id,username,real_name,status,email_verified,deleted FROM kh_user ORDER BY id'),
      teamTimeText:await data.query('SELECT id,created_at::text,updated_at::text FROM kh_team ORDER BY id'),
      memberTimeText:await data.query('SELECT id,created_at::text FROM kh_team_member ORDER BY id'),
    });
    const catalog={
      columns:await data.query("SELECT table_name,column_name,data_type,is_nullable,column_default,character_maximum_length FROM information_schema.columns WHERE table_schema='public' AND table_name IN ('kh_team','kh_team_member') ORDER BY table_name,ordinal_position"),
      indexes:await data.query("SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' AND tablename IN ('kh_team','kh_team_member') ORDER BY tablename,indexname"),
      constraints:await data.query("SELECT c.relname AS table_name,k.conname,k.contype,pg_get_constraintdef(k.oid) AS definition FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname IN ('kh_team','kh_team_member') ORDER BY c.relname,k.conname"),
      postgres:await data.query("SELECT version(),current_setting('TimeZone') AS timezone"),
    };
    if(catalog.columns.length!==16 || catalog.indexes.length!==5) throw new Error('Unexpected team catalog');
    write('initialization.json',{statements,trace:initTrace,snapshot:await snapshot(),catalog});
    const repositories={team:data.getRepository(TeamEntity),member:data.getRepository(TeamMemberEntity),user:data.getRepository(UserEntity)};

    async function insertTeam(value) {
      await data.query('INSERT INTO kh_team(id,team_name,team_code,description,leader_id,parent_id,sort,status,deleted,created_at,updated_at) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$10)',[
        value.id,value.name ?? 'Team '+value.id,value.code ?? null,value.description ?? null,
        value.leaderId ?? null,value.parentId ?? '0',value.sort ?? 0,value.status ?? 1,
        value.deleted ?? false,value.createdAt ?? STAMP,
      ]);
    }
    async function reset(recipe) {
      await data.query('DROP TRIGGER IF EXISTS team_capture_member_failure ON kh_team_member');
      await data.query('DROP FUNCTION IF EXISTS team_capture_failure()');
      await data.query('TRUNCATE kh_team_member,kh_team,kh_user_permission,kh_role_permission,kh_permission,kh_user_role,kh_role,kh_user,kh_document_review,kh_document');
      for(const [id,status,verified,deleted,name] of [
        ['101',1,1,false,'Alice'],['102',0,1,false,null],['103',1,1,true,'Deleted'],
        ['104',1,0,false,'Unverified'],['105',1,1,false,'Other'],
      ]) await data.query('INSERT INTO kh_user(id,username,password,real_name,status,email_verified,deleted,created_at,updated_at) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$8)',[id,'synthetic-'+id,'synthetic-no-login-hash',name,status,verified,deleted,STAMP]);
      await insertTeam({id:'401',name:'Root',code:'ROOT',leaderId:'101',description:'original'});
      await insertTeam({id:'402',name:'Disabled',status:0});
      await insertTeam({id:'403',name:'Deleted',deleted:true});
      const treeRows=[
        {id:'411',name:'Child',parentId:'401'},
        {id:'412',name:'Grandchild',parentId:'411'},
        {id:'413',name:'Disabled parent child',parentId:'402'},
        {id:'414',name:'Deleted parent child',parentId:'403'},
        {id:'415',name:'Orphan',parentId:'999'},
        {id:'416',name:'Self cycle',parentId:'416'},
        {id:'417',name:'Cycle left',parentId:'418'},
        {id:'418',name:'Cycle right',parentId:'417'},
        {id:'419',name:'Root later',code:'wild%_',createdAt:'2024-01-03 00:00:00.654321'},
        {id:'420',name:'Root sort first',sort:-1},
        {id:'421',name:'Other status',status:9},
      ];
      for(const value of recipe.treeSeed ? treeRows : recipe.children || []) await insertTeam(value);
      for(const [id,userId,role] of [['601','101','leader'],['603','103','member'],...(recipe.extraMembers || [])]) {
        await data.query('INSERT INTO kh_team_member(id,team_id,user_id,member_role,created_at) VALUES($1,401,$2,$3,$4)',[id,userId,role ?? 'member',STAMP]);
      }
      if(recipe.trigger) {
        const condition=recipe.trigger==='member-insert-second' ? 'IF NEW.user_id=104 THEN' : '';
        const end=condition ? 'END IF; RETURN NEW;' : '';
        await data.query(`CREATE FUNCTION team_capture_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN ${condition} RAISE EXCEPTION 'synthetic team member write failure'; ${end} END $$`);
        const event=recipe.trigger==='member-delete' ? 'DELETE' : 'INSERT';
        await data.query(`CREATE TRIGGER team_capture_member_failure BEFORE ${event} ON kh_team_member FOR EACH ROW EXECUTE FUNCTION team_capture_failure()`);
      }
    }

    function services(recipe) {
      const calls=new Map();
      let idIndex=0;
      const rendezvous=recipe.op==='raceAdd' ? barrier() : null;
      const enter=stage=>{
        const count=(calls.get(stage)||0)+1; calls.set(stage,count);
        if(recipe.failAt?.stage===stage && recipe.failAt.call===count) {
          note({kind:'controlled-fault',stage,call:count});
          throw new Error('synthetic '+stage+' failure');
        }
        return count;
      };
      const after=async(stage,count)=>{
        if(recipe.after?.stage===stage && recipe.after.call===count) {
          note({kind:'controlled-concurrent-write',stage,call:count,statements:recipe.after.sql});
          for(const query of recipe.after.sql) await data.query(query);
        }
      };
      ids.nextSnowflakeId=()=>{
        const value=recipe.idSequence ? recipe.idSequence[idIndex++] : originalId();
        if(value===undefined) throw new Error('Synthetic ID sequence exhausted');
        note({kind:'id',value,forced:Boolean(recipe.idSequence)}); return value;
      };
      const repository=(kind,label)=>new Proxy(repositories[kind],{
        get(target,prop) {
          if(['findOne','find','count','create','save','delete'].includes(prop)) return (...args)=>{
            const stage=kind+'.'+prop;
            note({kind:'call',stage,label,args}); const count=enter(stage);
            if(prop==='create') {
              const value=target[prop](...args); note({kind:'return',stage,label,value}); return value;
            }
            return (async()=>{
              const value=await target[prop](...args);
              note({kind:'return',stage,label,value}); await after(stage,count);
              if(rendezvous && stage==='member.findOne' && value===null) {
                note({kind:'barrier',stage,label}); await rendezvous.wait();
              }
              return value;
            })();
          };
          if(prop==='createQueryBuilder') return (...args)=>{
            const builder=target.createQueryBuilder(...args);
            for(const terminal of ['getRawMany','getManyAndCount']) {
              const original=builder[terminal].bind(builder);
              builder[terminal]=async(...queryArgs)=>{
                const stage=kind+'.'+terminal;
                note({kind:'call',stage,label,args:queryArgs}); const count=enter(stage);
                const value=await original(...queryArgs);
                note({kind:'return',stage,label,value}); await after(stage,count); return value;
              };
            }
            return builder;
          };
          return typeof target[prop]==='function' ? target[prop].bind(target) : target[prop];
        },
      });
      return {
        make:label=>new TeamService(repository('team',label),repository('member',label),repository('user',label)),
        validate:()=>{if(rendezvous) rendezvous.validate();},
      };
    }
    async function invoke(recipe, suite) {
      const team=suite.make('main');
      const id=has(recipe,'id') ? recipe.id : '401';
      switch(recipe.op) {
        case 'create': return team.create(recipe.input);
        case 'update': return team.update(id,recipe.input);
        case 'delete': return team.delete(id);
        case 'deleteTwice': await team.delete(id); return team.delete(id);
        case 'getDetail': return team.getDetail(id);
        case 'page': return team.page(recipe.query);
        case 'getTree': return team.getTree(recipe.rootOnly);
        case 'addMembers': return team.addMembers(id,recipe.userIds);
        case 'removeMembers': return team.removeMembers(id,recipe.userIds);
        case 'listMembers': return team.listMembers(id);
        case 'raceAdd': {
          const results=await Promise.allSettled([
            suite.make('left').addMembers(id,recipe.userIds),
            suite.make('right').addMembers(id,recipe.userIds),
          ]);
          return results.map(item=>item.status==='fulfilled'?{ok:true,value:item.value}:{ok:false,error:failure(item.reason)});
        }
        default: throw new Error('Unknown team recipe '+recipe.op);
      }
    }
    const inputs=recipes();
    if(new Set(inputs.map(item=>item.name)).size!==inputs.length) throw new Error('Duplicate team recipe name');
    write('recipes.json',inputs);
    fs.writeFileSync(path.join(output,'observations.ndjson'),'',{flag:'wx'});
    fs.writeFileSync(path.join(output,'progress.ndjson'),'',{flag:'wx'});
    const observations=[];
    for(const recipe of inputs) {
      append('progress.ndjson',{phase:'starting',input:recipe});
      try {await reset(recipe);}
      catch(error) {write('setup-failure.json',{input:recipe,error:failure(error)}); throw error;}
      const before=await snapshot();
      const clockBefore=await data.query('SELECT clock_timestamp()::text AS now');
      const suite=services(recipe);
      trace=[]; recording=true;
      let outcome;
      try {const value=await invoke(recipe,suite); outcome={ok:true,value,json:JSON.stringify(value)};}
      catch(error) {outcome={ok:false,error:failure(error)};}
      recording=false; ids.nextSnowflakeId=originalId;
      const observation={name:recipe.name,input:recipe,before,clockBefore,outcome,trace,after:await snapshot(),clockAfter:await data.query('SELECT clock_timestamp()::text AS now')};
      observations.push(observation); append('observations.ndjson',observation);
      suite.validate();
      process.stdout.write(recipe.name+'\n');
    }
    for(const name of ['create-defaults','update-empty','getDetail-id-normal','delete-id-normal','page-default','tree-false','addMembers-new','removeMembers-existing','list-default-projection']) {
      const item=observations.find(value=>value.name===name);
      if(!item?.outcome.ok || !item.trace.some(t=>t.kind==='sql')) throw new Error('Missing successful original SQL path: '+name);
    }
    write('observed.json',observations);
    write('summary.json',{count:observations.length,database:DATABASE,operations:[...new Set(inputs.map(item=>item.op))],scope:'Original direct TeamService; real fixed TypeORM and PG, raw values, explicitly tagged faults/races; no HTTP/DTO/guard acceptance'});
  } catch (error) {
    captureError = error;
  } finally {
    recording=false; ids.nextSnowflakeId=originalId;
    try {
      if(data.isInitialized) await data.destroy();
    } catch (error) {
      captureError = captureError
        ? new AggregateError([captureError,error],'Team capture and cleanup failed')
        : error;
    }
  }
  if (captureError) throw captureError;
}

main().catch(error=>{process.stderr.write(JSON.stringify(failure(error),null,2)+'\n');process.exitCode=1;});
