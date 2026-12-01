const fs=require('node:fs');const path=require('node:path');const {pdf,textAt,save,records}=require('./generate-fixtures.cjs');
save('pdf-images-repeat-one-page','pdf',pdf([textAt(40,740,'Same page repeat')+'q 51 0 0 60 40 600 cm /Im Do Q\nq 51 0 0 60 140 600 cm /Im Do Q\n'],[{name:'Im',width:51,height:60}]),['image-repeat-one-page']);
save('pdf-images-distinct-two-pages','pdf',pdf([textAt(40,740,'First page')+'q 51 0 0 60 40 600 cm /ImA Do Q\n',textAt(40,740,'Second page')+'q 60 0 0 51 40 600 cm /ImB Do Q\n'],[{name:'ImA',width:51,height:60},{name:'ImB',width:60,height:51}]),['image-distinct-two-pages']);
const inputPath=path.join(__dirname,'inputs.json');const inputs=JSON.parse(fs.readFileSync(inputPath,'utf8'));
for(const record of records){if(inputs.fixtures.some(f=>f.id===record.id))throw new Error(`duplicate ${record.id}`);inputs.fixtures.push(record);}
inputs.extensionGenerator2='extend2-fixtures.cjs';fs.writeFileSync(inputPath,JSON.stringify(inputs,null,2)+'\n');console.log(`Added ${records.length} fixtures`);
