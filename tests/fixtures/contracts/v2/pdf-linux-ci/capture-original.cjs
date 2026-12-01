const fs=require('fs'),path=require('path'),zlib=require('zlib'),crypto=require('crypto');
const {createRequire}=require('module');
if(!process.env.OUTPUT_DIR||!process.env.LEGACY_DIR)throw Error('Set OUTPUT_DIR and LEGACY_DIR explicitly');
const out=process.env.OUTPUT_DIR;fs.mkdirSync(out,{recursive:true});
const req=createRequire(path.join(process.env.LEGACY_DIR,'package.json'));
const expected=JSON.parse(fs.readFileSync(path.join(__dirname,'provenance.json'),'utf8'));
for(const [file,digest] of Object.entries(expected.compiledFiles)){const actual=crypto.createHash('sha256').update(fs.readFileSync(path.join(process.env.LEGACY_DIR,file.replace('legacy/','')))).digest('hex');if(actual!==digest)throw Error('Original compiled source drift '+file);}
const {parsePdf}=req(path.join(process.env.LEGACY_DIR||'/tmp/legacy','dist/document/parser/parsers/pdf.parser.js'));
req('@nestjs/common').Logger.overrideLogger(false);
const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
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

let seed=829341;const next=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed>>>24};
const dimensions=[[51,51],[63,64],[64,64],[128,128],[257,193],[1024,64]];
const images=dimensions.map(([width,height],i)=>{
 const data=Buffer.alloc(width*height*3),mask=i===1?undefined:Buffer.alloc(width*height);
 for(let n=0;n<width*height;n++){
  data[n*3]=i%3===0?n%256:next();data[n*3+1]=i%3===0?(n*7)%256:next();data[n*3+2]=i%3===0?(n*13)%256:next();
  if(mask)mask[n]=i%2===0?n%256:next();
 }
 return {width,height,data,mask};
});
const bytes=pdf([{content:'BT /F1 12 Tf 40 740 Td (PNG controls) Tj ET\n'+images.map((im,i)=>`q 51 0 0 51 ${40+i*70} 600 cm /Im${i} Do Q`).join('\n')}],images);
fs.writeFileSync(path.join(out,'controls.pdf'),bytes);
const imageDir=out;
(async()=>{
 const uploads=[];
 const content=await parsePdf(bytes,{uploadImage:async(data,fileName,contentType)=>{
  const index=uploads.length,bytesFile=`controls-${index}.png`;fs.writeFileSync(path.join(imageDir,bytesFile),data);
  uploads.push({fileName,contentType,bytesFile,size:data.length,sha256:hash(data)});
  return `https://synthetic.invalid/controls/${index}/${fileName}`;
 }});
 const report={fixtureId:'controls',sourceSHA:'4e4610079bf9fe43d7ee3bf9e2765996556a91e1',node:process.version,platform:process.platform,inputSha256:hash(bytes),dimensions,content,uploads};
 fs.writeFileSync(path.join(out,`original-${process.platform==='win32'?'windows':process.platform}.json`),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
})().catch(error=>{console.error(error);process.exitCode=1});
