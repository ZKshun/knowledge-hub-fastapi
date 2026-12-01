const fs=require('node:fs');const path=require('node:path');const {createRequire}=require('node:module');
const req=createRequire(path.join(process.env.LEGACY_V2_DIR || path.resolve(__dirname,'../legacy-v2'),'package.json'));
const JSZip=req('jszip');const ExcelJS=req('exceljs');
const {pdf,textAt,save,records}=require('./generate-fixtures.cjs');
(async()=>{
for(const [name,width,height] of [['width49',49,60],['width50',50,60],['width51',51,60],['height50',60,50]]){
 save(`pdf-image-${name}`,'pdf',pdf([textAt(40,740,name)+`q ${width} 0 0 ${height} 40 600 cm /Im Do Q\n`],[{name:'Im',width,height}]),['image-single',name]);
}
save('pdf-images-two-pages','pdf',pdf([textAt(40,740,'Page one')+'q 51 0 0 60 40 600 cm /Im Do Q\n',textAt(40,740,'Page two')+'q 51 0 0 60 40 600 cm /Im Do Q\n'],[{name:'Im',width:51,height:60}]),['image-shared-two-pages']);
const bytes=fs.readFileSync(path.join(__dirname,'fixtures/xlsx-format.xlsx'));
const zip=await JSZip.loadAsync(bytes);
let sheet=await zip.file('xl/worksheets/sheet4.xml').async('string');
const sourceCells=[...sheet.matchAll(/<c\b[^>]*r="[A-G]2"[^>]*>[\s\S]*?<\/c>/g)].map(m=>m[0]);
// Explicit cached values independently confirm ExcelJS value getter drops falsy results.
sheet=sheet.replace(/<c\b[^>]*r="A2"[^>]*>[\s\S]*?<\/c>/,'<c r="A2"><f>1-1</f><v>0</v></c>');
sheet=sheet.replace(/<c\b[^>]*r="B2"[^>]*>[\s\S]*?<\/c>/,'<c r="B2" t="b"><f>1=2</f><v>0</v></c>');
sheet=sheet.replace(/<c\b[^>]*r="C2"[^>]*>[\s\S]*?<\/c>/,'<c r="C2" t="str"><f>""</f><v></v></c>');
zip.file('xl/worksheets/sheet4.xml',sheet,{date:new Date('2020-01-02T03:04:06Z')});
const modified=await zip.generateAsync({type:'nodebuffer',compression:'DEFLATE',platform:'UNIX'});
save('xlsx-explicit-cache','xlsx',modified,['formula-cache-zero','formula-cache-false','formula-cache-empty','writer-reader-separation']);
const loaded=new ExcelJS.Workbook();await loaded.xlsx.load(modified);const formula=loaded.getWorksheet('Formula');
fs.writeFileSync(path.join(__dirname,'xlsx-cache-diagnostic.json'),JSON.stringify({sourceCells,modifiedCells:[...sheet.matchAll(/<c\b[^>]*r="[A-G]2"[^>]*>[\s\S]*?<\/c>/g)].map(m=>m[0]),loadedValues:Object.fromEntries(['A2','B2','C2','D2','E2','F2','G2'].map(cell=>[cell,formula.getCell(cell).value]))},null,2)+'\n');
const inputPath=path.join(__dirname,'inputs.json');const inputs=JSON.parse(fs.readFileSync(inputPath,'utf8'));
for(const record of records){if(inputs.fixtures.some(f=>f.id===record.id))throw new Error(`duplicate fixture ${record.id}`);inputs.fixtures.push(record);}
inputs.extensionGenerator='extend-fixtures.cjs';fs.writeFileSync(inputPath,JSON.stringify(inputs,null,2)+'\n');
console.log(`Added ${records.length} synthetic fixtures`);
})().catch(error=>{console.error(error);process.exitCode=1});
