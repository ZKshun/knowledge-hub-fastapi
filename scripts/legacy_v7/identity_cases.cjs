'use strict';

// Input recipes only. Expected results come from the fixed original service.
module.exports = function recipes() {
  const cases = [];
  const add = (name, op, extra = {}) => cases.push({name, op, ...extra});
  for (const id of ['101', '000101', '+101', ' 101 ', '0x65', '0o145', '0b1100101', '9_01', '999', '', 'a/b', '9223372036854775808', '-9223372036854775809', undefined, null, 101, 101.5, true, false, [], [101], {}, {id:'101'}]) {
    add(`build-id-${cases.length}`, 'build', {id});
  }
  for (const id of [undefined, null, 101, false, [], {}, 'a/b']) add(`roles-id-${cases.length}`, 'roles', {id});
  for (const username of ['alice', 'ALICE', ' alice ', 'absent', undefined, null, false, 101, {}, []]) add(`username-${cases.length}`, 'findUsername', {username});
  for (const status of [0, 2, 9, -1]) add(`build-disabled-${status}`, 'build', {status});
  add('build-deleted', 'build', {deleted:true});
  add('build-role-disabled', 'build', {roleDisabled:true});
  add('build-no-roles', 'build', {noLinks:true});
  add('reviewer-ids', 'reviewers', {reviewerUsers:true});
  add('reviewer-role-disabled-still-selected', 'reviewers', {reviewerUsers:true, roleDisabled:true});
  for (const [name, input] of [
    ['normal', {username:'new-user', password:'synthetic-password'}],
    ['null-optionals', {username:'new-user', password:'synthetic-password', email:null, realName:null}],
    ['empty-optionals', {username:'new-user', password:'synthetic-password', email:'', realName:''}],
    ['unicode', {username:'合成😀\ud800', password:'synthetic-password', email:'合成@example.invalid', realName:'名字😀\ud800'}],
    ['duplicate', {username:'alice', password:'synthetic-password'}],
    ['case-distinct', {username:'ALICE', password:'synthetic-password'}],
    ['space-preserved', {username:' alice ', password:'synthetic-password'}],
    ['empty-username', {username:'', password:'synthetic-password'}],
    ['missing-username', {password:'synthetic-password'}],
    ['null-username', {username:null, password:'synthetic-password'}],
    ['long-username', {username:'u'.repeat(51), password:'synthetic-password'}],
    ['nul-username', {username:'a\u0000b', password:'synthetic-password'}],
    ['long-email', {username:'new-user', password:'synthetic-password', email:'e'.repeat(101)}],
    ['long-name', {username:'new-user', password:'synthetic-password', realName:'n'.repeat(51)}],
    ['bad-password', {username:'new-user', password:null}],
  ]) add(`register-${name}`, 'register', {input});
  add('register-reuse-deleted-username', 'register', {deleted:true, input:{username:'alice', password:'synthetic-password'}});
  add('register-missing-role-retains-user', 'register', {missingRole:true});
  for (const fail of ['hash', 'user.save', 'role.findOne', 'link.findOne', 'link.save']) add(`register-fail-${fail}`, 'register', {fail});
  add('register-user-save-trigger', 'register', {trigger:'user-insert'});
  add('register-link-save-trigger-retains-user', 'register', {trigger:'link-insert'});
  add('register-colliding-user-id-updates-existing', 'register', {idSequence:['101', '901']});
  add('assign-existing-no-id', 'assign');
  add('assign-new', 'assign', {roleCode:'ROLE_ADMIN'});
  add('assign-disabled-role', 'assign', {roleCode:'ROLE_REVIEWER', roleDisabled:true});
  add('assign-missing-role', 'assign', {roleCode:'ROLE_MISSING'});
  add('assign-missing-user-fk', 'assign', {id:'999', roleCode:'ROLE_ADMIN'});
  add('assign-colliding-link-id-updates-existing', 'assign', {roleCode:'ROLE_ADMIN', idSequence:['301']});
  for (const id of ['101', '999', undefined, null, false, [], {}, 'a/b']) add(`touch-${cases.length}`, 'touch', {id});
  add('touch-deleted-user-still-updates', 'touch', {deleted:true});
  add('login-normal', 'login');
  add('login-missing', 'login', {username:'absent'});
  add('login-deleted', 'login', {deleted:true});
  add('login-disabled-before-compare', 'login', {status:0, password:'wrong'});
  add('login-wrong-password', 'login', {password:'wrong'});
  add('login-null-password', 'login', {password:null});
  add('login-malformed-stored-hash', 'login', {storedPassword:'not-a-bcrypt-hash'});
  for (const fail of ['compare', 'roles.query', 'user.update', 'sign.access', 'sign.refresh']) add(`login-fail-${fail}`, 'login', {fail});
  add('login-touch-trigger', 'login', {trigger:'user-update'});
  add('login-user-removed-after-credentials', 'login', {deleteAfterCredentials:true});
  for (const accessExpires of ['2h', '120', '3w', '2H', ' 2h ', 3600, null, 'invalid']) add(`login-expiry-${cases.length}`, 'login', {accessExpires});
  add('refresh-normal', 'refresh');
  add('refresh-invalid-token', 'refresh', {token:'not-a-token'});
  add('refresh-access-token', 'refresh', {payload:{sub:'101', type:'access'}});
  for (const sub of [undefined, null, 101, false, [], {}, 'a/b', '999']) add(`refresh-sub-${cases.length}`, 'refresh', {payload:{sub, type:'refresh'}});
  add('refresh-disabled', 'refresh', {status:0});
  add('refresh-deleted', 'refresh', {deleted:true});
  add('refresh-role-disabled', 'refresh', {roleDisabled:true});
  add('refresh-string-payload', 'refresh', {payload:'synthetic-string'});
  add('refresh-null-verifier-result-boundary', 'refresh', {verifyResult:null});
  for (const fail of ['verify', 'user.findOne', 'roles.query', 'sign.access', 'sign.refresh']) add(`refresh-fail-${fail}`, 'refresh', {fail});
  add('me-two-reads-null-input', 'meSequence', {id:null});
  add('me-user-disabled-between-reads', 'meSequence', {changeBetweenReads:'disable'});
  add('me-user-deleted-between-reads', 'meSequence', {changeBetweenReads:'delete'});
  add('me-role-disabled-between-reads', 'meSequence', {changeBetweenReads:'role-disable'});
  add('build-invalid-after-seven-empty-reads', 'warmInvalid', {id:'a/b'});
  add('roles-invalid-after-seven-empty-reads', 'warmInvalid', {id:'a/b', target:'roles'});
  add('register-same-username-race', 'raceRegister');
  add('assign-same-pair-race', 'raceAssign');
  return cases;
};
