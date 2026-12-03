'use strict';

// Inputs only. No expected Python result or fabricated original observation.
module.exports = function permissionCases() {
  const cases = [];
  const add = (name, op, extra = {}) => cases.push({name, op, ...extra});
  const fresh = {permissionName:'合成权限', permissionCode:'new:permission', permissionType:2};
  for (const op of ['listAll','getTree','page','getById','getChildren','getRolePermissionIds',
    'getUserDirectPermissionIds','getUserPermissionCodes','buildAuthUser','validateCredentials',
    'login','refresh','getMe','getUserPermissionsController']) add('normal-'+op, op);
  for (const id of [undefined,null,'','0','000402',' 402 ','+402','4.02e2','0x192',
    'a/b','9223372036854775808',402,true,[],{},'999']) {
    for (const op of ['getById','getChildren','getRolePermissionIds','getUserDirectPermissionIds',
      'getUserPermissionCodes','buildAuthUser']) add('raw-id-'+cases.length,op,{id});
  }
  for (const op of ['getRolePermissionIds','getUserDirectPermissionIds','getUserPermissionCodes','buildAuthUser']) {
    const id=op==='getRolePermissionIds'?'000201':'000101';
    add('equivalent-existing-id-'+op,op,{id});
  }
  for (const input of [undefined,null,[],42,'']) {
    for (const op of ['create','update','assignRolePermissions','assignUserPermissions']) {
      add('raw-dto-root-'+cases.length,op,{input});
    }
  }
  for (const [name,input] of [
    ['empty',{}],['normal',fresh],['empty-strings',{...fresh,permissionName:'',permissionCode:''}],
    ['nulls',{...fresh,parentId:null,menuUrl:null,apiUrl:null,method:null,icon:null,sort:null,status:null}],
    ['all-fields',{...fresh,parentId:'401',menuUrl:'/x',apiUrl:'/x/:id',method:'PUT',icon:'icon',sort:9,status:9}],
    ['duplicate',{...fresh,permissionCode:'direct'}],
    ['deleted-code',{...fresh,permissionCode:'deleted'}],
    ['case-code',{...fresh,permissionCode:'DIRECT'}],
    ['missing-parent',{...fresh,parentId:'999'}],
    ['null-name',{...fresh,permissionName:null}],
    ['long-name',{...fresh,permissionName:'x'.repeat(51)}],
    ['long-code',{...fresh,permissionCode:'x'.repeat(101)}],
    ['nul-name',{...fresh,permissionName:'a\0b'}],
    ['unicode',{...fresh,permissionName:'名字😀\ud800'}],
    ['smallint-overflow',{...fresh,permissionType:40000}],
    ['non-enum-type',{...fresh,permissionType:9}],
    ['raw-types',{...fresh,parentId:401,permissionType:'2',sort:'3',status:'1'}],
  ]) add('create-'+name,'create',{input});
  add('create-self-parent-unchecked','create',{input:{...fresh,parentId:'901'},idSequence:['901']});
  for (const [field,length] of [['menuUrl',201],['apiUrl',501],['method',11],['icon',51]]) {
    add('create-long-'+field,'create',{input:{...fresh,[field]:'x'.repeat(length)}});
  }
  for (const [field,value] of [['sort',2147483648],['sort',1.5],['status',40000]]) {
    add('create-range-'+field+'-'+cases.length,'create',{input:{...fresh,[field]:value}});
  }
  for (const failAt of [{stage:'permission.findOne',call:1},{stage:'permission.save',call:1},{stage:'id',call:1}]) {
    add('create-fault-'+cases.length,'create',{input:fresh,failAt});
  }
  for (const field of ['permissionName','permissionCode','permissionType','parentId',
    'menuUrl','apiUrl','method','icon','sort','status']) {
    for (const value of [undefined,null,'',0,false]) {
      add('update-'+field+'-'+cases.length,'update',{input:{[field]:value}});
    }
  }
  add('update-empty','update',{input:{}});
  add('update-existing-code','update',{input:{permissionCode:'shared'}});
  add('update-self-parent','update',{input:{parentId:'402'}});
  add('update-equivalent-parent','update',{id:'000402',input:{parentId:'402'}});
  add('update-indirect-cycle','update',{id:'401',input:{parentId:'402'}});
  add('update-deleted-code','update',{input:{permissionCode:'deleted'}});
  add('update-concurrent-field','update',{input:{permissionName:'changed'},
    after:[{stage:'permission.findOne',call:1,sql:["UPDATE kh_permission SET icon='concurrent' WHERE id=402"]}]});
  add('update-removed-row','update',{id:'411',input:{permissionName:'changed'},
    after:[{stage:'permission.findOne',call:1,sql:['DELETE FROM kh_permission WHERE id=411']}]});
  for (const id of ['401','402','403','405','406','407','408','411','999']) add('delete-'+id,'delete',{id});
  add('delete-disabled-child','delete',{id:'401',
    setup:['DELETE FROM kh_user_permission','DELETE FROM kh_role_permission',"UPDATE kh_permission SET status=0 WHERE parent_id=401"]});
  add('delete-role-count-does-not-shortcircuit-user','delete',{id:'403',
    failAt:{stage:'userPermission.count',call:1}});
  add('delete-softdeleted-user-link','delete',{id:'402',
    setup:['DELETE FROM kh_user_permission WHERE user_id<>103','DELETE FROM kh_role_permission']});
  add('delete-count-then-new-link','delete',{id:'411',
    after:[{stage:'userPermission.count',call:1,sql:['INSERT INTO kh_user_permission(id,user_id,permission_id) VALUES(899,101,411)']}]});
  for (const failAt of [{stage:'permission.findOne',call:1},{stage:'permission.count',call:1},
    {stage:'rolePermission.count',call:1},{stage:'userPermission.count',call:1},{stage:'permission.save',call:1}]) {
    add('delete-fault-'+cases.length,'delete',{id:'411',failAt});
  }
  for (const query of [{},{page:1,pageSize:2},{page:2,pageSize:2},{page:99,pageSize:2},
    {page:null,pageSize:null},{keyword:' '},{keyword:' direct '},{keyword:'%'},{keyword:'_'},
    {keyword:42},{keyword:[]},{page:'2',pageSize:'2'},{page:0},{page:-1},{pageSize:0},
    {pageSize:-1},{page:NaN},{pageSize:Infinity},{status:0}]) add('page-'+cases.length,'page',{query});
  for (const query of [undefined,null,42,'',[]]) add('page-raw-root-'+cases.length,'page',{query});
  add('tree-disabled-parent','getTree',{setup:['UPDATE kh_permission SET status=0 WHERE id=401']});
  add('tree-deleted-parent','getTree',{setup:['UPDATE kh_permission SET deleted=true WHERE id=401']});
  add('tree-id-zero-cycle','getTree',{setup:["INSERT INTO kh_permission(id,parent_id,permission_name,permission_code,permission_type) VALUES(0,0,'cycle zero','zero',1)"]});
  for (const ids of [undefined,null,[],['402'],['403','402'],['402','402'],['402','000402'],
    ['405'],['406'],['999'],[''],['9223372036854775808'],[402],[null],[],{},42,false,'','402']) {
    for (const op of ['assignRolePermissions','assignUserPermissions']) add('assign-raw-'+cases.length,op,{input:{permissionIds:ids}});
  }
  for (const op of ['assignRolePermissions','assignUserPermissions']) {
    for (const id of ['999','000201',undefined,null]) {
      for (const ids of [[],['402']]) add('assign-target-'+cases.length,op,{id,input:{permissionIds:ids}});
    }
    for (const stage of ['permission.find',
      op==='assignRolePermissions'?'rolePermission.delete':'userPermission.delete',
      op==='assignRolePermissions'?'rolePermission.save':'userPermission.save']) {
      add('assign-fault-'+cases.length,op,{input:{permissionIds:['402','403']},failAt:{stage,call:1}});
    }
    add('assign-second-save-'+op,op,{input:{permissionIds:['402','403']},
      failAt:{stage:op==='assignRolePermissions'?'rolePermission.save':'userPermission.save',call:2}});
    add('assign-duplicate-generated-id-'+op,op,{input:{permissionIds:['402','403']},idSequence:['901','901']});
    add('assign-second-id-failure-'+op,op,{input:{permissionIds:['402','403']},failAt:{stage:'id',call:2}});
    add('assign-trigger-second-'+op,op,{input:{permissionIds:['402','403']},
      trigger:op==='assignRolePermissions'?'role-link':'user-link'});
  }
  for (const id of ['102','103']) for (const op of ['getUserDirectPermissionIds',
    'getUserPermissionCodes','assignUserPermissions','getUserPermissionsController','assignUserPermissionsController']) {
    add('disabled-deleted-user-'+cases.length,op,{id,input:{permissionIds:['403']}});
  }
  add('disabled-role-assign','assignRolePermissions',{id:'204',input:{permissionIds:['402']}});
  add('disabled-role-grants','getUserPermissionCodes',{
    setup:['INSERT INTO kh_user_role(id,user_id,role_id) VALUES(399,101,204)']});
  for (const op of ['getUserPermissionCodes','buildAuthUser','login','refresh','getMe']) {
    add('admin-'+op,op,{setup:['UPDATE kh_user_role SET role_id=202 WHERE user_id=101']});
    add('admin-disabled-'+op,op,{setup:['UPDATE kh_user_role SET role_id=202 WHERE user_id=101','UPDATE kh_role SET status=0 WHERE id=202']});
  }
  add('admin-implicit-disabled-db-permission','getUserPermissionCodes',{
    setup:['UPDATE kh_user_role SET role_id=202 WHERE user_id=101',"UPDATE kh_permission SET status=0,deleted=true WHERE permission_code='document:list'"]});
  add('admin-role-flip-between-auth-reads','buildAuthUser',{
    setup:['UPDATE kh_user_role SET role_id=202 WHERE user_id=101'],
    after:[{stage:'authRoles.getRawMany',call:1,sql:['UPDATE kh_role SET status=0 WHERE id=202']}]});
  add('admin-role-added-after-auth-roles','buildAuthUser',{
    after:[{stage:'authRoles.getRawMany',call:1,sql:['UPDATE kh_user_role SET role_id=202 WHERE user_id=101']}]});
  const readStages = [
    {stage:'user.findOne',call:1},{stage:'authRoles.getRawMany',call:1},
    {stage:'userPermission.getRawMany',call:1},{stage:'permissionRoles.getRawMany',call:1},
    {stage:'permissionRoles.getRawMany',call:2},
  ];
  for (const op of ['buildAuthUser','login','refresh','getMe']) {
    for (const failAt of readStages) add('auth-read-fault-'+cases.length,op,{failAt});
  }
  add('login-last-login-failure','login',{failAt:{stage:'user.update',call:1}});
  add('login-first-sign-failure','login',{failAt:{stage:'sign.access',call:1}});
  add('login-refresh-sign-failure','login',{failAt:{stage:'sign.refresh',call:1}});
  for (const id of ['101','102','103','104','999']) add('build-state-'+id,'buildAuthUser',{id});
  for (const username of ['active','disabled','deleted','unverified','missing']) {
    add('login-user-'+username,'login',{username});
  }
  add('credentials-bad-password','validateCredentials',{password:'wrong'});
  add('role-delete-new-fk','legacyRoleDelete',{id:'204'});
  add('role-delete-no-permissions','legacyRoleDelete',{id:'202'});
  add('controller-missing-user-before-assignment','assignUserPermissionsController',{id:'999',input:{permissionIds:[]}});
  add('controller-leading-zero','getUserPermissionsController',{id:'000101'});
  for (const op of ['parallelRoleAssign','parallelUserAssign']) {
    add('race-distinct-'+op,op,{sets:[['402'],['403']]});
    add('race-same-'+op,op,{sets:[['402'],['402']]});
  }
  const names = new Set(cases.map(item => item.name));
  if (names.size !== cases.length) throw new Error('Duplicate permission recipe name');
  return cases;
};
