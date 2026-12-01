// Synthetic supplemental inputs; expected results come ONLY from unmodified Nest.
const fs=require('node:fs'),path=require('node:path'),zlib=require('node:zlib'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'../../../../..');
const legacy=process.env.LEGACY_V2_DIR||path.join(root,'.local/legacy-v2');
const req=createRequire(path.join(legacy,'package.json'));
const {parsePdf}=req(path.join(legacy,'dist/document/parser/parsers/pdf.parser.js'));
req('@nestjs/common').Logger.overrideLogger(false);
const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
const sourceManifest=JSON.parse(fs.readFileSync(path.join(__dirname,'../parser/source-manifest.json'),'utf8'));
for(const entry of sourceManifest.source_files.filter(x=>x.path.startsWith('src/')||['package.json','pnpm-lock.yaml'].includes(x.path))){
 if(hash(fs.readFileSync(path.join(legacy,entry.path)))!==entry.sha256) throw new Error(`Original source drift: ${entry.path}`);
}
const compiledParserSha256=hash(fs.readFileSync(path.join(legacy,'dist/document/parser/parsers/pdf.parser.js')));
function pdf(pages,images=[],unicode={}){
 const objects=[null,null,Buffer.from('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'),Buffer.from('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [65 /fi /fl /longs] >> >>')];
 const add=x=>(objects.push(Buffer.isBuffer(x)?x:Buffer.from(x)),objects.length);
 const stream=(bytes,extra='')=>Buffer.concat([Buffer.from(`<< /Length ${bytes.length} ${extra} >>\nstream\n`),bytes,Buffer.from('\nendstream')]);
 if(Object.keys(unicode).length){
  const pairs=Object.entries(unicode).map(([code,value])=>`<${Number(code).toString(16).padStart(2,'0')}> <${value}>`).join('\n');
  const cmap=Buffer.from(`/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def /CMapName /Synthetic def /CMapType 2 def 1 begincodespacerange <00> <FF> endcodespacerange ${Object.keys(unicode).length} beginbfchar\n${pairs}\nendbfchar endcmap CMapName currentdict /CMap defineresource pop end end`);
  const id=add(stream(cmap));objects[2]=Buffer.from(`<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode ${id} 0 R >>`);
 }
 const resources=[];
 for(let i=0;i<images.length;i++){
  const im=images[i];let mask='';
  if(im.mask){const id=add(stream(zlib.deflateSync(im.mask),`/Type /XObject /Subtype /Image /Width ${im.width} /Height ${im.height} /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode`));mask=`/SMask ${id} 0 R`;}
  const id=add(stream(zlib.deflateSync(im.data),`/Type /XObject /Subtype /Image /Width ${im.width} /Height ${im.height} /ColorSpace /${im.gray?'DeviceGray':'DeviceRGB'} /BitsPerComponent 8 /Filter /FlateDecode ${mask}`));resources.push(`/Im${i} ${id} 0 R`);
 }
 const pageIds=[];
 for(const page of pages){const content=add(stream(Buffer.from(page.content)));pageIds.push(add(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] ${page.extra||''} /Resources << /Font << /F1 3 0 R /F2 4 0 R >> /XObject << ${resources.join(' ')} >> >> /Contents ${content} 0 R >>`));}
 objects[0]=Buffer.from('<< /Type /Catalog /Pages 2 0 R >>');objects[1]=Buffer.from(`<< /Type /Pages /Kids [${pageIds.map(x=>`${x} 0 R`).join(' ')}] /Count ${pageIds.length} >>`);
 const chunks=[Buffer.from('%PDF-1.4\n%synthetic\n')],offsets=[0];let size=chunks[0].length;
 for(let i=0;i<objects.length;i++){offsets.push(size);const chunk=Buffer.concat([Buffer.from(`${i+1} 0 obj\n`),objects[i],Buffer.from('\nendobj\n')]);chunks.push(chunk);size+=chunk.length;}
 chunks.push(Buffer.from(`xref\n0 ${objects.length+1}\n0000000000 65535 f \n${offsets.slice(1).map(x=>`${String(x).padStart(10,'0')} 00000 n \n`).join('')}trailer\n<< /Size ${objects.length+1} /Root 1 0 R >>\nstartxref\n${size}\n%%EOF\n`));return Buffer.concat(chunks);
}
const geometry=pdf([
 {content:'BT /F1 12 Tf 40 740 Td (A) Tj 0.5 Tc (BC) Tj 0 Tc [ (D) -300 (E) -1000 (F) ] TJ ET\nBT /F1 12 Tf 40 700 Td (line) Tj ET\nBT /F1 12 Tf 40 698 Td (near) Tj ET\nBT /F1 18 Tf 100 698 Td (big) Tj ET\nBT /F2 12 Tf 40 650 Td (ABC) Tj ET'},
 {content:'BT /F1 12 Tf 0 1 -1 0 200 600 Tm (Rotated) Tj ET\nBT /F1 12 Tf 0 1 -1 0 230 600 Tm (Next) Tj ET\nBT /F1 12 Tf 40 500 Td (Normal) Tj ET'},
 {extra:'/CropBox [100 100 500 700]',content:'BT /F1 12 Tf 40 740 Td (Outside) Tj ET\nBT /F1 12 Tf 140 640 Td (Inside) Tj ET'},
 {extra:'/Rotate 90',content:'BT /F1 12 Tf 40 740 Td (Rotated page) Tj ET\nBT /F1 12 Tf 40 700 Td (Second) Tj ET'}
]);
let random=123456789;const noise=Buffer.alloc(100*100*3);for(let i=0;i<noise.length;i++){random=(Math.imul(random,1664525)+1013904223)>>>0;noise[i]=random>>>24;}
const gray=Buffer.from(Array.from({length:51*51},(_,i)=>i%256));
const colors=Buffer.alloc(60*51*3),mask=Buffer.alloc(60*51);for(let i=0;i<mask.length;i++){colors[i*3]=201;colors[i*3+1]=101;colors[i*3+2]=51;mask[i]=i%256;}
const pixels=pdf([{content:'BT /F1 12 Tf 40 740 Td (Pixels) Tj ET\nq 51 0 0 51 40 600 cm /Im0 Do Q\nq 100 0 0 100 150 600 cm /Im1 Do Q\nq 60 0 0 51 300 600 cm /Im2 Do Q'}],[{width:51,height:51,gray:true,data:gray},{width:100,height:100,data:noise},{width:60,height:51,data:colors,mask}]);
const bidi=pdf([
 {content:'BT /F1 12 Tf 40 740 Td (ABC 123 <ABC>) Tj 0 -40 Td (0123456789 ABC) Tj ET'},
 {content:'BT /F1 12 Tf 40 740 Td (DEF GH +12,34 99.5%) Tj 0 -40 Td (DTE SGH) Tj ET'},
 {content:'BT /F1 12 Tf 40 740 Td (IJ Q RR) Tj 0 -40 Td (AKBLACMDN EOF P) Tj ET'}
],[],{65:'05D0',66:'05D1',67:'05D2',68:'0627',69:'0644',70:'0645',71:'0661',72:'0662',73:'4E2D',74:'6587',75:'200E',76:'200F',77:'202A',78:'00AD',79:'061C',80:'00A0',81:'D83DDE00',82:'FB05',83:'060C',84:'0651'});
const strokes=pdf([{content:'BT /F1 12 Tf 40 740 Td (Skewed stroke bounds) Tj ET\nq 1 .3 .2 1 0 0 cm 40 500 100 100 re S 40 500 50 50 re S Q'}]);
(async()=>{
 for(const [name,bytes]of [['pdf-geometry',geometry],['pdf-pixels',pixels],['pdf-bidi',bidi],['pdf-strokes',strokes]]){
  fs.writeFileSync(path.join(__dirname,name+'.pdf'),bytes);const uploads=[];
  const content=await parsePdf(bytes,{uploadImage:async(data,fileName,contentType)=>{const order=uploads.length,file=`${name}-${order}.png`;fs.writeFileSync(path.join(__dirname,file),data);uploads.push({fileName,contentType,prefix:'pdf-images',size:data.length,sha256:hash(data),bytesFile:file});return `https://synthetic.invalid/${name}/${order}/${fileName}`;}});
  const report={sourceSHA:'4e4610079bf9fe43d7ee3bf9e2765996556a91e1',nodeVersion:process.version,compiledParserSha256,fixtureId:name,inputSha256:hash(bytes),content,uploads};fs.writeFileSync(path.join(__dirname,name+'.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({name,content,uploads}));
 }
})().catch(error=>{console.error(error);process.exitCode=1});
