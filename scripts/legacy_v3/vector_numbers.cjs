'use strict';
const fs=require('node:fs');const path=require('node:path');const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'../..');const req=createRequire(path.join(root,'.local/legacy-v3/package.json'));
const transportReq=createRequire(req.resolve('@elastic/elasticsearch'));
const {Serializer}=transportReq('@elastic/transport');
const input=['1','-0','0.000001','0.0000001','1e20','1e21','1.0000000000000001e18','1.2345678901234567','NaN','Infinity','-Infinity'];
const serializer=new Serializer();
const observations=input.map(text=>({input:text,body:serializer.serialize({embedding:[Number(text)]})}));
observations.push({input:'lone-surrogate',body:serializer.serialize({content:String.fromCharCode(0xd800)})});
fs.writeFileSync(path.join(root,'tests/fixtures/contracts/v3/vector/numbers.json'),JSON.stringify({
  source:'@elastic/transport8.10.2 Serializer.serialize → JSON.stringify',observations},null,2)+'\n');
