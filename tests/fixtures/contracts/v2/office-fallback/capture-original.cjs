// Fixed original OfficeParser observations, including its AST and public wrappers.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=__dirname,legacy=process.env.LEGACY_V2_DIR;
if(!legacy)throw new Error('Set verified isolated LEGACY_V2_DIR');
const req=createRequire(path.join(path.resolve(legacy),'package.json'));
const JSZip=req('jszip'),{parseOffice}=req('officeparser');
const {parsePptx}=req(path.join(path.resolve(legacy),'dist/document/parser/parsers/pptx.parser.js'));
const {FileParserService}=req(path.join(path.resolve(legacy),'dist/document/parser/file-parser.service.js'));
req('@nestjs/common').Logger.overrideLogger(false);
const hash=data=>crypto.createHash('sha256').update(data).digest('hex');
const pns='xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"';
const sn='http://schemas.openxmlformats.org/spreadsheetml/2006/main';
const relns='http://schemas.openxmlformats.org/package/2006/relationships';
const esc=text=>text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const ar=(text,props='')=>`<a:r>${props?`<a:rPr ${props}/>`:''}<a:t>${esc(text)}</a:t></a:r>`;
const ap=(text,props='',runprops='')=>`<a:p>${props?`<a:pPr ${props}/>`:''}${ar(text,runprops)}</a:p>`;
const shape=(paragraphs,type='body')=>`<p:sp><p:nvSpPr><p:cNvPr id="1" name="synthetic"/><p:cNvSpPr/><p:nvPr><p:ph type="${type}"/></p:nvPr></p:nvSpPr><p:txBody>${paragraphs}</p:txBody></p:sp>`;
const slide=body=>`<p:sld ${pns}><p:cSld><p:spTree>${body}</p:spTree></p:cSld></p:sld>`;
async function zip(files,streamFiles=false){const z=new JSZip();for(const[name,bytes]of Object.entries(files))z.file(name,bytes);return z.generateAsync({type:'nodebuffer',compression:'DEFLATE',streamFiles});}
function method(bytes,selected,number){const data=Buffer.from(bytes);let at=0;while((at=data.indexOf(Buffer.from('PK\x03\x04'),at))>=0){const n=data.readUInt16LE(at+26),name=data.subarray(at+30,at+30+n).toString();if(name===selected)data.writeUInt16LE(number,at+8);at+=4;}at=0;while((at=data.indexOf(Buffer.from('PK\x01\x02'),at))>=0){const n=data.readUInt16LE(at+28),name=data.subarray(at+46,at+46+n).toString();if(name===selected)data.writeUInt16LE(number,at+10);at+=4;}return data;}
async function inputs(){
 const result=[];const add=(name,fileType,bytes)=>result.push({name,fileType,bytes});
 for(const fileType of ['xlsx','pptx']){
  add(fileType+'-nonzip',fileType,Buffer.from('synthetic not a ZIP'));add(fileType+'-zero',fileType,Buffer.alloc(0));add(fileType+'-pk',fileType,Buffer.from('PK\x03\x04'));add(fileType+'-emptyzip',fileType,await zip({}));
  const names=fs.readdirSync(path.join(root,'../parser/fixtures')).filter(name=>name.endsWith('.'+fileType));for(const name of names)add('baseline-'+name.replace('.','-'),fileType,fs.readFileSync(path.join(root,'../parser/fixtures',name)));
 }
 const cell=(reference,text,type='inlineStr',style='')=>`<c r="${reference}" t="${type}"${style?` s="${style}"`:''}>${type==='inlineStr'?`<is><t>${esc(text)}</t></is>`:`<v>${esc(text)}</v>`}</c>`;
 const sheets={'xl/worksheets/sheet2.xml':`<worksheet xmlns="${sn}"><sheetData><row r="1">${cell('A1',' H|A ')}${cell('C1','B')}</row><row r="3">${cell('B3',' x\ny ')}${cell('D3','0','b')}</row><row r="4"><c r="A4"/><c r="C4"><f>2+2</f><v>0</v></c></row></sheetData></worksheet>`,'xl/worksheets/sheet1.xml':`<worksheet xmlns="${sn}"><sheetData><row><c><v>2.500</v></c><c t="str"><v> hi &amp; raw </v></c></row></sheetData></worksheet>`};
 add('xlsx-missing-workbook-recovery','xlsx',await zip(sheets));
 const normalSheet=await zip(sheets);const central=normalSheet.indexOf(Buffer.from('PK\x01\x02'));add('xlsx-local-only-recovery','xlsx',normalSheet.subarray(0,central));
 add('xlsx-descriptor','xlsx',await zip(sheets,true));
 add('xlsx-sheet-bzip2-method','xlsx',method(normalSheet,'xl/worksheets/sheet1.xml',12));
 add('xlsx-unused-bzip2-method','xlsx',method(await zip({...sheets,'unused.bin':'unused'}),'unused.bin',12));
 const formatted={...sheets,'xl/sharedStrings.xml':`<sst xmlns="${sn}"><si><r><rPr><b/><i/><u/><strike/></rPr><t>Rich &amp; &lt;tag&gt;</t></r><r><t> tail</t></r></si><si><t> simple </t></si></sst>`,'xl/styles.xml':`<styleSheet xmlns="${sn}"><fonts><font><b/><i/><u/><strike/><vertAlign val="superscript"/></font></fonts><fills/><cellXfs><xf fontId="0"><alignment horizontal="center"/></xf></cellXfs></styleSheet>`,'xl/worksheets/sheet3.xml':`<worksheet xmlns="${sn}"><sheetData><row r="1">${cell('A1','0','s','0')}${cell('B1','value','inlineStr','0')}</row></sheetData></worksheet>`};
 add('xlsx-formatting','xlsx',await zip(formatted));
 const core=`<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"><dc:title>Title &quot;quoted&quot;\nnext</dc:title><dc:creator>Synthetic</dc:creator><dc:description>desc</dc:description><dcterms:created>2020-01-02T03:04:05+08:00</dcterms:created><dcterms:modified>not-a-date</dcterms:modified></cp:coreProperties>`;
 const custom=`<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><property name="Key:One"><vt:lpwstr>str\nvalue</vt:lpwstr></property><property name="Reviewed"><vt:bool>true</vt:bool></property><property name="Priority"><vt:i4>2</vt:i4></property><property name="When"><vt:filetime>2020-01-01T00:00:00Z</vt:filetime></property></Properties>`;
 for(const fileType of ['xlsx','pptx']){add(fileType+'-metadata',fileType,await zip({'docProps/core.xml':core,'docProps/custom.xml':custom,'docProps/app.xml':'<Properties><Application>Synthetic</Application></Properties>'}));add(fileType+'-bad-core-xml',fileType,await zip({'docProps/core.xml':'<broken>'}));}
 const table=`<p:graphicFrame><a:graphic><a:graphicData><a:tbl><a:tr><a:tc><a:txBody>${ap('H|A')}</a:txBody></a:tc><a:tc><a:txBody>${ap('Head B')}</a:txBody></a:tc></a:tr><a:tr><a:tc><a:txBody>${ap('Bold','','b="1"')}${ap('next')}</a:txBody></a:tc><a:tc><a:txBody>${ap('value')}</a:txBody></a:tc></a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>`;
 const listParagraph=(text,level,ordered)=>`<a:p><a:pPr lvl="${level}">${ordered?'<a:buAutoNum type="arabicPeriod"/>':'<a:buChar char="•"/>'}</a:pPr>${ar(text)}</a:p>`;
 const content=shape(ap('Title & <tag>'),'title')+shape(ap('bold','','b="1" i="1" u="sng" strike="sngStrike" baseline="-100"')+ap('right','algn="r"')+listParagraph('ordered',0,true)+listParagraph('deep',1,true)+listParagraph('back',0,true)+ap('normal')+listParagraph('bullet',0,false)+`<a:p>${ar('before')}<a:br/>${ar('after')}</a:p>`)+table;
 const pptFiles={'prefix/ppt/slides/slide2.xml':slide(content),'prefix/ppt/slides/slide1.xml':slide(shape(ap('First'),'title')),'ppt/notesSlides/notesSlide2.xml':slide(shape(ap('speaker note'))),'ppt/slideMasters/slideMaster1.xml':slide(shape(ap('ignored master')))};
 add('pptx-prefix-recovery','pptx',await zip(pptFiles));
 const canonical={'ppt/slides/slide2.xml':slide(content),'ppt/slides/slide1.xml':slide(shape(ap('First'),'title')),'ppt/notesSlides/notesSlide2.xml':slide(shape(ap('speaker note')))};
 add('pptx-structured-direct','pptx',await zip(canonical));const canonicalBytes=await zip(canonical);add('pptx-local-only-recovery','pptx',canonicalBytes.subarray(0,canonicalBytes.indexOf(Buffer.from('PK\x01\x02'))));
 add('pptx-descriptor','pptx',await zip(canonical,true));
 add('pptx-slide-bzip2-method','pptx',method(canonicalBytes,'ppt/slides/slide1.xml',12));add('pptx-unused-bzip2-method','pptx',method(await zip({...canonical,'unused.bin':'unused'}),'unused.bin',12));
 add('pptx-bad-slide-xml','pptx',await zip({'prefix/ppt/slides/slide1.xml':'<broken>'}));
 const image=`<p:pic><p:nvPicPr><p:cNvPr descr="Alt [x]"/></p:nvPicPr><p:blipFill><a:blip r:embed="image"/></p:blipFill></p:pic>`;
 const link=`<p:sp><p:txBody><a:p><a:r><a:rPr><a:hlinkClick r:id="link"/></a:rPr><a:t>click</a:t></a:r></a:p></p:txBody></p:sp>`;
 add('pptx-links-images','pptx',await zip({'prefix/ppt/slides/slide1.xml':slide(image+link),'ppt/slides/_rels/slide1.xml.rels':`<Relationships xmlns="${relns}"><Relationship Id="image" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image1.png"/><Relationship Id="link" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://example.test/a(b)?x=1&amp;y=2"/></Relationships>`}));
 return result;
}
async function main(){
 const output=path.join(root,process.argv[2]||'observations');if(fs.existsSync(output))throw new Error('Never overwrite saved original observations');fs.mkdirSync(output);fs.mkdirSync(path.join(output,'inputs'));
 const records=[];for(const sample of await inputs()){
  const{name,fileType,bytes}=sample,input='inputs/'+name+'.'+fileType;fs.writeFileSync(path.join(output,input),bytes);const record={name,fileType,input,inputSha256:hash(bytes)};
  try{const ast=await parseOffice(bytes,{fileType});record.fallback={ok:true,markdown:(await ast.to('md')).value,ast:{metadata:ast.metadata,content:ast.content,auxiliary:ast.auxiliary}};}catch(error){record.fallback={ok:false,error:{name:error.name,message:error.message}};}
  try{const markdown=fileType==='pptx'?await parsePptx(bytes):await new FileParserService({isEnabled:()=>false}).parse({originalname:name+'.xlsx',buffer:bytes,size:bytes.length});record.public={ok:true,markdown};}catch(error){record.public={ok:false,error:{name:error.name,message:error.message}};}
  records.push(record);
 }
 const tracked=['parsers/ExcelParser.js','parsers/PowerPointParser.js','utils/zipUtils.js','utils/xmlUtils.js','utils/dateUtils.js','utils/sanitize.js','generators/MarkdownGenerator.js','generators/BaseGenerator.js'];
 fs.writeFileSync(path.join(output,'observations.json'),JSON.stringify({source_sha:'4e4610079bf9fe43d7ee3bf9e2765996556a91e1',node:process.version,officeparser:JSON.parse(fs.readFileSync(path.join(legacy,'node_modules/officeparser/package.json'),'utf8')).version,config:{fileType:'xlsx|pptx'},sourceFiles:tracked.map(file=>({file,sha256:hash(fs.readFileSync(path.join(legacy,'node_modules/officeparser/dist',file)))})),records},null,2)+'\n');
 fs.writeFileSync(path.join(output,'manifest.json'),JSON.stringify({files:[...records.map(item=>item.input),'observations.json'].map(file=>({file,sha256:hash(fs.readFileSync(path.join(output,file)))}))},null,2)+'\n');
 console.log(JSON.stringify({cases:records.length,fallbackErrors:records.filter(r=>!r.fallback.ok).length}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
