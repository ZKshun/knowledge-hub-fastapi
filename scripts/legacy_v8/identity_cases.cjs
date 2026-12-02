'use strict';

// Inputs only: no Python expectations. The original v8 services produce outcomes.
const historical = require('./identity_cases_legacy.cjs');

module.exports = function recipes() {
  const cases = historical().map(value => ({...value, group:'v7-same-input'}));
  const add = (name, op, extra = {}) => cases.push({name:'v8-'+name, op, group:'v8-identity', ...extra});
  const fresh = {username:'new-user', password:'synthetic-password'};
  for (const status of [0,1,9]) for (const verified of [0,1,9]) {
    for (const op of ['login','build','refresh']) add(`${op}-status-${status}-verified-${verified}`,op,{status,verified});
  }
  for (const email of [undefined,null,'','alice@example.invalid','ALICE@example.invalid','new@example.invalid']) {
    add('email-lookup-'+cases.length,'findEmail',{email});
  }
  for (const flag of [undefined,null,false,true,0,1,'false','']) {
    for (const email of [undefined,null,'','new@example.invalid']) {
      add('direct-register-flag-'+cases.length,'registerDirect',{input:{...fresh,email,requireEmailVerification:flag}});
    }
  }
  add('register-existing-email-default-flag','register',{input:{...fresh,email:'alice@example.invalid'}});
  add('register-email-case-distinct','register',{input:{...fresh,email:'ALICE@example.invalid'}});
  add('register-email-deleted-user-reusable','register',{deleted:true,input:{...fresh,email:'alice@example.invalid'}});
  add('register-email-find-failure-before-id','register',{input:{...fresh,email:'new@example.invalid'},failAt:{stage:'user.findOne',call:2}});

  for (const [name,input] of [
    ['default',fresh],['empty-roles',{...fresh,roleCodes:[]}],['null-roles',{...fresh,roleCodes:null}],
    ['all-optionals',{...fresh,email:'alice@example.invalid',realName:'新用户',avatar:'raw-avatar',status:9,roleCodes:['ROLE_ADMIN','ROLE_USER']}],
    ['null-status',{...fresh,status:null}],['bad-status',{...fresh,status:40000}],
    ['null-text',{...fresh,email:null,realName:null,avatar:null}],
    ['repeat-role',{...fresh,roleCodes:['ROLE_USER','ROLE_USER']}],
    ['missing-role',{...fresh,roleCodes:['ROLE_ABSENT']}],
    ['disabled-role',{...fresh,roleCodes:['ROLE_REVIEWER']}],
  ]) add('admin-create-'+name,'createUser',{input,roleDisabled:name==='disabled-role'});
  for (const stage of ['hash','user.save','role.find','link.delete','link.save']) {
    add('admin-create-fail-'+stage,'createUser',{input:fresh,fail:stage});
  }
  add('admin-create-final-read-failure-retains-user','createUserController',{input:fresh,failAt:{stage:'user.findOne',call:3}});
  add('admin-create-controller-shape','createUserController',{input:{...fresh,avatar:'https://example.invalid/synthetic'}});
  add('admin-create-user-save-trigger','createUser',{input:fresh,trigger:'user-insert'});
  add('admin-create-link-trigger-retains-user','createUser',{input:fresh,trigger:'link-insert'});

  for (const [name,input] of [
    ['empty',{}],['undefined',{email:undefined,realName:undefined,avatar:undefined,status:undefined}],
    ['null',{email:null,realName:null,avatar:null}],['empty-text',{email:'',realName:'',avatar:''}],
    ['unicode',{email:'邮箱@example.invalid',realName:'名字😀\ud800',avatar:'头像\ud800'}],
    ['long-avatar',{avatar:'a'.repeat(501)}],['nul-name',{realName:'a\0b'}],
    ['status-null',{status:null}],['status-nine',{status:9}],['status-string',{status:'1'}],
  ]) add('update-'+name,'updateUser',{input});
  for (const [name,input] of [['empty',{}],['null',{email:null,realName:null,avatar:null}],['email',{email:'new@example.invalid'}]]) {
    add('profile-'+name,'updateProfile',{input,verified:0});
  }
  add('update-save-failure','updateUser',{input:{avatar:'changed'},fail:'user.save'});
  add('update-role-read-failure-after-commit','updateUser',{input:{avatar:'changed'},fail:'roles.query'});
  add('update-noop-with-concurrent-email','updateUser',{input:{},after:{stage:'user.findOne',call:1,sql:["UPDATE kh_user SET email='concurrent@example.invalid' WHERE id=101"]}});
  add('update-deleted-between-read-and-save-reinserts','updateUser',{input:{avatar:'changed'},after:{stage:'user.findOne',call:1,sql:['DELETE FROM kh_user_role WHERE user_id=101','DELETE FROM kh_user WHERE id=101']}});
  add('delete-user-leaves-links-and-documents','deleteUser',{documents:true});
  add('delete-user-second-call','deleteUserTwice');
  add('delete-user-save-failure','deleteUser',{fail:'user.save'});
  add('delete-only-admin-user','deleteUser',{adminOnly:true});
  add('user-vo-normal','getUserVO');
  add('user-role-codes-leading-zero','getUserRoleCodes',{id:'000101'});

  for (const [name,query] of [
    ['default',{}],['first',{page:1,pageSize:2}],['second',{page:2,pageSize:2}],['past',{page:20,pageSize:2}],
    ['null-page',{page:null,pageSize:null}],['status-null',{status:null}],['status-zero',{status:0}],['status-nine',{status:9}],
    ['keyword-space',{keyword:'   '}],['keyword-trim',{keyword:' Alice '}],['wildcard-percent',{keyword:'%'}],['wildcard-underscore',{keyword:'_'}],
    ['role-empty',{roleCode:''}],['role-space',{roleCode:' '}],['role-disabled',{roleCode:'ROLE_REVIEWER'}],
    ['join-page',{roleCode:'ROLE_USER',page:1,pageSize:2}],['join-second',{roleCode:'ROLE_USER',page:2,pageSize:2}],
    ['zero-page',{page:0,pageSize:2}],['negative-size',{page:1,pageSize:-1}],['string-page',{page:'2',pageSize:'2'}],
  ]) add('page-'+name,'pageUsers',{query,pageSeed:true,roleDisabled:name==='role-disabled'});
  add('page-role-sibling-failure','pageUsers',{query:{},pageSeed:true,failAt:{stage:'roles.query',call:2}});
  add('page-count-boundary-failure','pageUsers',{query:{},pageSeed:true,fail:'user.getManyAndCount'});

  for (const [name,roleCodes] of [
    ['one',['ROLE_ADMIN']],['reverse',['ROLE_REVIEWER','ROLE_USER']],['empty',[]],['null',null],['undefined',undefined],
    ['duplicate',['ROLE_USER','ROLE_USER']],['mixed-missing',['ROLE_USER','MISSING','MISSING']],['all-missing',['MISSING']],
    ['disabled',['ROLE_REVIEWER']],
  ]) add('replace-roles-'+name,'replaceRoles',{roleCodes,roleDisabled:name==='disabled'});
  add('replace-roles-leading-zero-controller','replaceRolesController',{id:'000101',roleCodes:['ROLE_ADMIN','ROLE_USER']});
  add('replace-roles-delete-failure','replaceRoles',{roleCodes:['ROLE_ADMIN'],fail:'link.delete'});
  add('replace-roles-second-save-failure','replaceRoles',{roleCodes:['ROLE_ADMIN','ROLE_USER'],failAt:{stage:'link.save',call:2}});
  add('replace-roles-insert-trigger-after-delete','replaceRoles',{roleCodes:['ROLE_ADMIN'],trigger:'link-insert'});
  add('replace-roles-same-id-save','replaceRoles',{roleCodes:['ROLE_ADMIN','ROLE_USER'],idSequence:['901','901']});
  add('replace-roles-parallel-distinct','raceReplace',{roleSets:[['ROLE_ADMIN'],['ROLE_REVIEWER']]});
  add('replace-roles-parallel-same','raceReplace',{roleSets:[['ROLE_ADMIN'],['ROLE_ADMIN']]});
  add('register-parallel-same-email-no-unique','raceEmail');

  add('role-list-normal','roleList');
  add('role-list-disabled-filter','roleList',{roleDisabled:true});
  add('user-list-all-roles','listAllRoles');
  add('role-get-disabled','roleGet',{roleId:'203',roleDisabled:true});
  add('role-get-missing','roleGet',{roleId:'999'});
  for (const [name,input] of [
    ['normal',{roleName:'新角色',roleCode:'ROLE_NEW'}],['empty',{roleName:'',roleCode:'',description:''}],
    ['null-description',{roleName:'new',roleCode:'ROLE_NEW',description:null}],['duplicate',{roleName:'new',roleCode:'ROLE_USER'}],
    ['disabled-duplicate',{roleName:'new',roleCode:'ROLE_REVIEWER'}],['case-distinct',{roleName:'new',roleCode:'role_user'}],
    ['long-code',{roleName:'new',roleCode:'R'.repeat(51)}],
  ]) add('role-create-'+name,'roleCreate',{input,roleDisabled:name==='disabled-duplicate'});
  add('role-create-controller-no-status','roleCreateController',{input:{roleName:'new',roleCode:'ROLE_NEW'}});
  add('role-create-save-failure','roleCreate',{input:{roleName:'new',roleCode:'ROLE_NEW'},fail:'role.save'});
  for (const status of [undefined,null,0,9,'1','',true,[],{},1.5,40000]) {
    add('role-update-status-'+cases.length,'roleUpdate',{roleId:'202',input:{status}});
  }
  add('role-update-empty','roleUpdate',{roleId:'202',input:{}});
  add('role-update-null-fields','roleUpdate',{roleId:'202',input:{roleName:null,description:null}});
  add('role-update-controller-shape','roleUpdateController',{roleId:'202',input:{roleName:'changed',status:0}});
  add('role-update-concurrent-description','roleUpdate',{roleId:'202',input:{roleName:'changed'},after:{stage:'role.findOne',call:1,sql:["UPDATE kh_role SET description='concurrent' WHERE id=202"]}});
  add('role-update-removed-row-reinserts','roleUpdate',{roleId:'202',input:{roleName:'changed'},after:{stage:'role.findOne',call:1,sql:['DELETE FROM kh_role WHERE id=202']}});
  add('role-delete-unbound','roleDelete',{roleId:'202'});
  add('role-delete-bound','roleDelete',{roleId:'201'});
  add('role-delete-bound-softdeleted-user','roleDelete',{roleId:'201',deleted:true});
  add('role-delete-count-then-new-link-fk','roleDelete',{roleId:'202',after:{stage:'link.count',call:1,sql:['INSERT INTO kh_user_role(id,user_id,role_id) VALUES(399,101,202)']}});
  add('role-delete-remove-failure','roleDelete',{roleId:'202',fail:'role.remove'});

  for (const [name,op,extra] of [
    ['change-ok','changePassword',{}],['change-wrong','changePassword',{oldPassword:'wrong'}],
    ['change-save-failure','changePassword',{fail:'user.save'}],['reset-admin','resetPassword',{}],
    ['reset-email','resetPasswordByEmail',{}],['reset-email-case-missing','resetPasswordByEmail',{email:'ALICE@example.invalid'}],
    ['reset-email-duplicate','resetPasswordByEmail',{duplicateEmail:true}],['reset-email-hash-failure','resetPasswordByEmail',{fail:'hash'}],
  ]) add('password-'+name,op,extra);
  for (const verified of [0,1,9]) for (const status of [0,1]) add(`activate-${verified}-${status}`,'activateEmail',{verified,status});
  add('activate-save-failure','activateEmail',{verified:0,status:0,fail:'user.save'});
  add('password-reset-old-refresh-token','resetThenRefresh');

  add('stats-empty','statistics');
  add('stats-author-deleted-and-all-statuses','statistics',{documents:true});
  add('stats-null-id-different-find-options','statistics',{id:null,documents:true});
  add('stats-count-then-change','statistics',{documents:true,after:{stage:'document.count',call:1,sql:["UPDATE kh_document SET view_count=view_count+10 WHERE author_id=101 AND deleted=false"]}});
  add('stats-wide-number-controlled-raw','statistics',{documents:true,rawSum:{viewCount:'9007199254740993',likeCount:'9223372036854775807',commentCount:null}});
  add('stats-sum-failure','statistics',{documents:true,fail:'document.getRawOne'});
  for (const target of ['getUserVO','getUserRoleCodes','roleGet','replaceRoles','statistics']) {
    add('invalid-id-after-empty-reads-'+target,'warmV8',{target,id:'a/b',roleCodes:['ROLE_ADMIN']});
  }
  return cases;
};
