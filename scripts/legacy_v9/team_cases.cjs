'use strict';

// Inputs only. Outcomes must come from the immutable original service and SDK.
module.exports = function teamCases() {
  const cases = [];
  const add = (name, op, extra = {}) => cases.push({name, op, ...extra});
  for (const [name, input] of [
    ['defaults', {teamName:'new team'}], ['empty-text', {teamName:'',teamCode:'',description:''}],
    ['null-optionals', {teamName:'new',teamCode:null,description:null,leaderId:null,parentId:null,sort:null,status:null}],
    ['missing-name', {}], ['null-name', {teamName:null}],
    ['same-code-allowed', {teamName:'another',teamCode:'ROOT'}],
    ['absent-parent-and-leader', {teamName:'orphan',parentId:'999',leaderId:'999'}],
    ['numeric-ids', {teamName:'numeric',parentId:0,leaderId:101}],
    ['number-fields-string', {teamName:'strings',sort:'12',status:'9'}],
    ['unicode', {teamName:'团队😀\ud800',description:' raw spaces '}],
    ['long-name', {teamName:'x'.repeat(101)}],
    ['long-code', {teamName:'long code',teamCode:'x'.repeat(51)}],
    ['long-description', {teamName:'long description',description:'x'.repeat(501)}],
    ['nul-text', {teamName:'a\0b'}], ['null-dto', null], ['undefined-dto', undefined],
  ]) add('create-'+name, 'create', {input});
  for (const field of ['teamName','teamCode','description','leaderId','parentId','sort','status']) {
    for (const [name, value] of [['undefined',undefined],['null',null],['false',false],['zero',0],['empty',''],['array',[]],['object',{}]]) {
      add(`create-${field}-${name}`, 'create', {input:{teamName:'raw', [field]:value}});
    }
  }
  add('create-parent-self-no-check', 'create', {input:{teamName:'self',parentId:'901'},idSequence:['901']});
  add('create-team-save-fault', 'create', {input:{teamName:'new'},failAt:{stage:'team.save',call:1}});

  for (const [name, input] of [
    ['empty', {}], ['same-name', {teamName:'Root'}],
    ['all-fields', {teamName:'changed',teamCode:'new-code',description:'new',leaderId:'104',parentId:'999',sort:7,status:9}],
    ['clear-nullables', {teamCode:null,description:null,leaderId:null}],
    ['self-strict', {teamName:'not persisted',parentId:'401'}],
    ['self-leading-zero', {parentId:'000401'}], ['self-number', {parentId:401}],
    ['indirect-cycle', {parentId:'411'}], ['null-dto', null], ['undefined-dto',undefined],
  ]) add('update-'+name, 'update', {input,treeSeed:name==='indirect-cycle'});
  for (const field of ['teamName','teamCode','description','leaderId','parentId','sort','status']) {
    for (const [name,value] of [['undefined',undefined],['null',null],['empty',''],['number',1],['boolean',true]]) {
      add(`update-${field}-${name}`, 'update', {input:{[field]:value}});
    }
  }
  add('update-raw-path-strict', 'update', {id:'000401',input:{parentId:'401'}});
  add('update-concurrent-column', 'update', {input:{},after:{stage:'team.findOne',call:1,sql:["UPDATE kh_team SET description='concurrent' WHERE id=401"]}});
  add('update-physical-delete-reinsert', 'update', {input:{teamName:'after deletion'},after:{stage:'team.findOne',call:1,sql:['DELETE FROM kh_team_member WHERE team_id=401','DELETE FROM kh_team WHERE id=401']}});
  add('update-save-fault', 'update', {input:{teamName:'not saved'},failAt:{stage:'team.save',call:1}});

  for (const [name,id] of [
    ['normal','401'], ['leading-zero','000401'], ['spaces',' 401 '], ['plus','+401'],
    ['number',401], ['disabled','402'], ['deleted','403'], ['missing','999'],
    ['null',null], ['undefined',undefined], ['false',false], ['empty',''],
    ['array',[]], ['object',{}], ['bad','invalid'], ['overflow','9223372036854775808'],
  ]) {
    for (const op of ['getDetail','delete','listMembers','removeMembers','addMembers']) {
      add(`${op}-id-${name}`,op,{id,userIds:[]});
    }
  }
  add('delete-disabled-child-blocks','delete',{children:[{id:'411',parentId:'401',status:0}]});
  add('delete-softdeleted-child-allowed','delete',{children:[{id:'411',parentId:'401',deleted:true}]});
  add('delete-second-call','deleteTwice');
  add('delete-count-fault','delete',{failAt:{stage:'team.count',call:1}});
  add('delete-save-fault','delete',{failAt:{stage:'team.save',call:1}});
  add('delete-member-delete-fault-retains-links','delete',{failAt:{stage:'member.delete',call:1}});
  add('delete-member-delete-trigger-retains-links','delete',{trigger:'member-delete'});
  add('delete-count-then-child-insert','delete',{after:{stage:'team.count',call:1,sql:["INSERT INTO kh_team(id,team_name,parent_id) VALUES(411,'concurrent child',401)"]}});
  add('detail-count-fault','getDetail',{failAt:{stage:'member.count',call:1}});
  add('detail-team-deleted-before-count','getDetail',{after:{stage:'team.findOne',call:1,sql:['UPDATE kh_team SET deleted=true WHERE id=401']}});
  add('detail-member-added-before-count','getDetail',{after:{stage:'team.findOne',call:1,sql:['INSERT INTO kh_team_member(id,team_id,user_id) VALUES(604,401,104)']}});

  for (const [name,query] of [
    ['default',{}],['first',{page:1,pageSize:2}],['second',{page:2,pageSize:2}],['past',{page:99,pageSize:2}],
    ['null-page',{page:null,pageSize:null}],['string-page',{page:'2',pageSize:'2'}],
    ['zero-page',{page:0,pageSize:2}],['zero-size',{page:1,pageSize:0}],
    ['negative-page',{page:-1,pageSize:2}],['negative-size',{page:1,pageSize:-1}],
    ['fraction-page',{page:1.5,pageSize:2}],['fraction-size',{page:1,pageSize:1.5}],
    ['nan-page',{page:NaN,pageSize:2}],['infinity-size',{page:1,pageSize:Infinity}],
    ['object-page',{page:{},pageSize:2}],['array-size',{page:1,pageSize:[]}],
    ['keyword-trim',{keyword:' Root '}],['keyword-spaces',{keyword:'  '}],
    ['wildcard-percent',{keyword:'%'}],['wildcard-underscore',{keyword:'_'}],
    ['keyword-null',{keyword:null}],['keyword-number',{keyword:12}],['keyword-array',{keyword:[]}],
    ['status-undefined',{status:undefined}],['status-null',{status:null}],
    ['status-zero',{status:0}],['status-nine',{status:9}],['status-string',{status:'1'}],
  ]) add('page-'+name,'page',{query,treeSeed:true});
  add('page-terminal-fault','page',{query:{},failAt:{stage:'team.getManyAndCount',call:1}});
  for (const [name,rootOnly] of [['default',undefined],['false',false],['true',true],['string-false','false'],['zero',0]]) {
    add('tree-'+name,'getTree',{rootOnly,treeSeed:true});
  }
  add('tree-query-fault','getTree',{failAt:{stage:'team.find',call:1}});
  for (const [name,userIds] of [
    ['empty',[]],['existing',['101']],['new',['102']],['multiple',['104','102']],
    ['repeat',['102','102']],['equivalent',['102','000102']],['mixed-equivalent',[102,'102']],
    ['leading-zero',['000102']],['number-element',[102]],['missing',['999']],
    ['mixed-missing',['102','999']],['softdeleted-existing',['103']],
    ['unverified',['104']],['null',null],['undefined',undefined],['string','102'],
    ['number',102],['boolean',true],['object',{}],['arraylike',{0:'102',length:1}],
    ['null-element',[null]],['undefined-element',[undefined]],['nested-array',[['102']]],
    ['object-element',[{}]],['bad-element',['bad']],['overflow',['9223372036854775808']],
  ]) for (const op of ['addMembers','removeMembers']) add(op+'-'+name,op,{userIds});
  for (const stage of ['team.findOne','user.find','member.findOne','member.save']) {
    add('add-fault-'+stage,'addMembers',{userIds:['102','104'],failAt:{stage,call:1}});
  }
  add('add-second-save-fault-partial','addMembers',{userIds:['102','104'],failAt:{stage:'member.save',call:2}});
  add('add-second-save-trigger-partial','addMembers',{userIds:['102','104'],trigger:'member-insert-second'});
  add('add-reused-generated-id','addMembers',{userIds:['102','104'],idSequence:['901','901']});
  add('add-existing-generated-id','addMembers',{userIds:['102'],idSequence:['601']});
  add('add-user-deleted-after-validation','addMembers',{userIds:['102','104'],after:{stage:'user.find',call:1,sql:['UPDATE kh_user SET deleted=true WHERE id=104']}});
  add('add-user-removed-after-first-save','addMembers',{userIds:['102','104'],after:{stage:'member.save',call:1,sql:['DELETE FROM kh_user WHERE id=104']}});
  add('add-team-deleted-after-validation','addMembers',{userIds:['102'],after:{stage:'user.find',call:1,sql:['UPDATE kh_team SET deleted=true WHERE id=401']}});
  add('add-concurrent-same-pair','raceAdd',{userIds:['102']});
  add('remove-leader-does-not-clear-team','removeMembers',{userIds:['101']});
  add('remove-delete-fault','removeMembers',{userIds:['101'],failAt:{stage:'member.delete',call:1}});
  add('list-default-projection','listMembers');
  add('list-disabled-and-unverified-users','listMembers',{extraMembers:[['604','102'],['605','104']]});
  add('list-terminal-fault','listMembers',{failAt:{stage:'member.getRawMany',call:1}});
  add('list-team-deleted-after-find','listMembers',{after:{stage:'team.findOne',call:1,sql:['UPDATE kh_team SET deleted=true WHERE id=401']}});
  return cases;
};
