// Synthetic inputs only. Saved bytes are authoritative; ZIP timestamps may vary on regeneration.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const zlib = require('node:zlib');
const { createRequire } = require('node:module');
const root = __dirname;
const legacy = process.env.LEGACY_V2_DIR || path.resolve(root, '../legacy-v2');
const req = createRequire(path.join(legacy, 'package.json'));
const JSZip = req('jszip');
const ExcelJS = req('exceljs');
const fixtures = path.join(root, 'fixtures');
fs.mkdirSync(fixtures, { recursive: true });
const records = [];
const stamp = new Date('2020-01-02T03:04:06Z');
function sha(data) { return crypto.createHash('sha256').update(data).digest('hex'); }
function save(id, extension, data, features) {
  const bytes = Buffer.from(data);
  const file = `${id}.${extension}`;
  fs.writeFileSync(path.join(fixtures, file), bytes);
  records.push({ id, extension, file: `fixtures/${file}`, size: bytes.length, sha256: sha(bytes), features });
}
async function zipped(files) {
  const zip = new JSZip();
  for (const [name, contents] of Object.entries(files)) zip.file(name, contents, { date: stamp });
  return zip.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE', platform: 'UNIX' });
}
function xml(value) { return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'); }
function crc32(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
  }
  return (crc ^ 0xffffffff) >>> 0;
}
function pngChunk(type, bytes) {
  const name = Buffer.from(type);
  const head = Buffer.alloc(4); head.writeUInt32BE(bytes.length);
  const tail = Buffer.alloc(4); tail.writeUInt32BE(crc32(Buffer.concat([name, bytes])));
  return Buffer.concat([head, name, bytes, tail]);
}
function png(width, height) {
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(width); ihdr.writeUInt32BE(height, 4); ihdr[8] = 8; ihdr[9] = 2;
  const scan = Buffer.alloc(height * (1 + width * 3));
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const at = y * (1 + width * 3) + 1 + x * 3;
    scan[at] = x % 2 ? 255 : 20; scan[at + 1] = y % 2 ? 80 : 200; scan[at + 2] = 40;
  }
  return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]), pngChunk('IHDR', ihdr), pngChunk('IDAT', zlib.deflateSync(scan)), pngChunk('IEND', Buffer.alloc(0))]);
}
const typesHead = '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">';
const relsHead = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">';
const wns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"';
function wrun(text, props = '') { return `<w:r>${props ? `<w:rPr>${props}</w:rPr>` : ''}<w:t xml:space="preserve">${xml(text)}</w:t></w:r>`; }
function wp(text, props = '') { return `<w:p>${props ? `<w:pPr>${props}</w:pPr>` : ''}${wrun(text)}</w:p>`; }
function wt(rows, header = false) { return `<w:tbl>${rows.map((row,i) => `<w:tr>${header && i === 0 ? '<w:trPr><w:tblHeader/></w:trPr>' : ''}${row.map(cell => `<w:tc>${wp(cell)}</w:tc>`).join('')}</w:tr>`).join('')}</w:tbl>`; }
async function docx(body, image = false) {
  const files = {
    '[Content_Types].xml': `${typesHead}<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/></Types>`,
    '_rels/.rels': `${relsHead}<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>`,
    'word/document.xml': `<?xml version="1.0" encoding="UTF-8"?><w:document ${wns}><w:body>${body}<w:sectPr/></w:body></w:document>`,
    'word/styles.xml': `<w:styles ${wns}>${[['Title','Title'],['Subtitle','Subtitle'],['Heading1','Heading 1'],['ChineseHeading','标题 2']].map(([id,name]) => `<w:style w:type="paragraph" w:styleId="${id}"><w:name w:val="${name}"/></w:style>`).join('')}</w:styles>`,
    'word/numbering.xml': `<w:numbering ${wns}><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/></w:lvl><w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%2."/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>`,
    'word/_rels/document.xml.rels': `${relsHead}<Relationship Id="styles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/><Relationship Id="numbering" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/><Relationship Id="link" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://example.test/a(b)?x=1&amp;y=2" TargetMode="External"/>${image ? '<Relationship Id="image1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/synthetic.png"/>' : ''}</Relationships>`,
  };
  if (image) files['word/media/synthetic.png'] = png(3, 2);
  return zipped(files);
}
const pns = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"';
function ap(text) { return `<a:p><a:r><a:t>${xml(text)}</a:t></a:r></a:p>`; }
function shape(type, paragraphs) { return `<p:sp><p:nvSpPr><p:cNvPr id="1" name="synthetic"/><p:nvPr>${type ? `<p:ph type="${type}"/>` : ''}</p:nvPr></p:nvSpPr><p:txBody><a:bodyPr/><a:lstStyle/>${paragraphs}</p:txBody></p:sp>`; }
function slide(body) { return `<p:sld ${pns}><p:cSld><p:spTree>${body}</p:spTree></p:cSld></p:sld>`; }
async function pptx(slides) {
  const numbers = Object.keys(slides);
  const files = {
    '[Content_Types].xml': `${typesHead}<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>${numbers.map(n => `<Override PartName="/ppt/slides/slide${n}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>`).join('')}</Types>`,
    '_rels/.rels': `${relsHead}<Relationship Id="root" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/></Relationships>`,
    'ppt/presentation.xml': `<p:presentation ${pns}><p:sldIdLst>${numbers.slice().reverse().map(n => `<p:sldId id="${255 + Number(n)}" r:id="slide${n}"/>`).join('')}</p:sldIdLst></p:presentation>`,
    'ppt/_rels/presentation.xml.rels': `${relsHead}${numbers.map(n => `<Relationship Id="slide${n}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide${n}.xml"/>`).join('')}</Relationships>`,
  };
  for (const [n, body] of Object.entries(slides)) files[`ppt/slides/slide${n}.xml`] = slide(body);
  return zipped(files);
}
function pdf(pages, images = []) {
  const objects = [null, null, null];
  function add(obj) { objects.push(Buffer.isBuffer(obj) ? obj : Buffer.from(obj, 'ascii')); return objects.length; }
  function stream(data, extra = '') { const body = Buffer.isBuffer(data) ? data : Buffer.from(data, 'ascii'); return Buffer.concat([Buffer.from(`<< /Length ${body.length} ${extra} >>\nstream\n`), body, Buffer.from('\nendstream')]); }
  objects[2] = Buffer.from('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>');
  const imageRefs = {};
  for (const image of images) {
    const bytes = Buffer.alloc(image.width * image.height * 3);
    for (let i = 0; i < bytes.length; i += 3) { bytes[i] = 180; bytes[i+1] = (i / 3) % 255; bytes[i+2] = 50; }
    imageRefs[image.name] = add(stream(zlib.deflateSync(bytes), `/Type /XObject /Subtype /Image /Width ${image.width} /Height ${image.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode`));
  }
  const refs = [];
  for (const commands of pages) {
    const contents = add(stream(commands));
    refs.push(add(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 3 0 R >> /XObject << ${Object.entries(imageRefs).map(([name,id]) => `/${name} ${id} 0 R`).join(' ')} >> >> /Contents ${contents} 0 R >>`));
  }
  objects[0] = Buffer.from('<< /Type /Catalog /Pages 2 0 R >>');
  objects[1] = Buffer.from(`<< /Type /Pages /Kids [${refs.map(ref => `${ref} 0 R`).join(' ')}] /Count ${refs.length} >>`);
  const chunks = [Buffer.from('%PDF-1.4\n%synthetic\n')]; const offsets = [0]; let offset = chunks[0].length;
  for (let i = 0; i < objects.length; i++) { const chunk = Buffer.concat([Buffer.from(`${i+1} 0 obj\n`),objects[i],Buffer.from('\nendobj\n')]); offsets.push(offset); chunks.push(chunk); offset += chunk.length; }
  chunks.push(Buffer.from(`xref\n0 ${objects.length+1}\n0000000000 65535 f \n${offsets.slice(1).map(n => `${String(n).padStart(10,'0')} 00000 n \n`).join('')}trailer\n<< /Size ${objects.length+1} /Root 1 0 R >>\nstartxref\n${offset}\n%%EOF\n`));
  return Buffer.concat(chunks);
}
function textAt(x,y,text) { return `BT /F1 12 Tf ${x} ${y} Td (${text.replaceAll('\\','\\\\').replaceAll('(','\\(').replaceAll(')','\\)')}) Tj ET\n`; }
async function main() {
  save('text-basic','txt',Buffer.from('Hello 中文 😀\nSecond line\n'),['utf8','cjk','emoji','trailing-newline']);
  save('text-format','md',Buffer.from('\uFEFF  # title\r\n\r\n\r\n\r\nbody\rsolo  '),['bom','crlf','four-newlines','lone-cr','whitespace']);
  save('text-invalid-utf8','txt',Buffer.from([0x61,0xc0,0xaf,0xed,0xa0,0x80,0xf0,0x9f,0x92]),['invalid-utf8']);
  save('text-utf16','txt',Buffer.from('\uFEFFHello中文','utf16le'),['utf16-as-utf8']);
  save('text-whitespace','txt',Buffer.from(' \t\r\n\uFEFF'),['whitespace']);
  save('text-empty','txt',Buffer.alloc(0),['empty-bytes']);
  save('docx-basic','docx',await docx(wp('Hello synthetic DOCX')+wp('第二段 😀')),['paragraph','cjk','emoji']);
  const listProps = level => `<w:numPr><w:ilvl w:val="${level}"/><w:numId w:val="1"/></w:numPr>`;
  let docxBody = wp('Document title','<w:pStyle w:val="Title"/>')+wp('Subtitle','<w:pStyle w:val="Subtitle"/>')+wp('English heading','<w:pStyle w:val="Heading1"/>')+wp('中文标题','<w:pStyle w:val="ChineseHeading"/>');
  docxBody += `<w:p>${wrun('Bold','<w:b/>')}${wrun(' italic ','<w:i/>')}${wrun('strike','<w:strike/>')}${wrun(' literal [x] * star _ x 1. ')}<w:r><w:br/></w:r>${wrun('after break')}</w:p>`;
  docxBody += wp('First list',listProps(0))+wp('Nested ordered',listProps(1))+wp('Second list',listProps(0));
  docxBody += wt([['Head A','Head B'],['A|B','C']],true)+wt([['No header','Two'],['3','4']]);
  docxBody += `<w:p><w:hyperlink r:id="link">${wrun('Synthetic link')}</w:hyperlink></w:p>`;
  docxBody += '<w:p><w:r><w:drawing><wp:inline><wp:extent cx="28575" cy="19050"/><wp:docPr id="2" name="Synthetic image" descr="Alt [x]"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="synthetic.png"/></pic:nvPicPr><pic:blipFill><a:blip r:embed="image1"/></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="28575" cy="19050"/></a:xfrm><a:prstGeom prst="rect"/></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>';
  save('docx-format','docx',await docx(docxBody,true),['headings','chinese-style','lists','nested-list','tables','inline-image','hyperlink','inline-format']);
  save('docx-empty','docx',await docx(''),['empty-document']);
  save('docx-corrupt','docx',Buffer.from('synthetic not a ZIP'),['invalid-archive']);
  save('pptx-basic','pptx',await pptx({1:shape('title',ap('Basic title'))+shape('',ap('Basic body'))}),['title','body']);
  const table = '<p:graphicFrame><a:tbl><a:tr><a:tc>'+ap('H|A')+'</a:tc><a:tc>'+ap('H2')+'</a:tc></a:tr><a:tr><a:tc>'+ap('Row 1')+ap('Line 2')+'</a:tc><a:tc>'+ap('Cell')+'</a:tc></a:tr></a:tbl></p:graphicFrame>';
  const rawEntities = '<a:p><a:r><a:t>&amp;lt; &lt; &gt; &amp; &quot; &apos; &#65; &#x42;</a:t></a:r><a:br/><a:r><a:t>after break</a:t></a:r></a:p>';
  save('pptx-format','pptx',await pptx({10:shape('title',ap('Slide ten')),2:shape('subTitle',ap('Subtitle treated title'))+shape('title',ap('Multi one')+ap('Multi two'))+shape('',ap('Multi one')+rawEntities)+table,1:shape('title',ap('Slide one'))}),['numeric-slide-order','presentation-order-opposite','subtitle','multiline-title','duplicate-body','entities','br','table']);
  save('pptx-empty-slide','pptx',await pptx({1:''}),['empty-slide']);
  save('pptx-no-slides','pptx',await pptx({}),['fallback-no-slides']);
  save('pptx-corrupt','pptx',Buffer.from('synthetic not a ZIP'),['fallback-invalid-archive']);
  const basic = new ExcelJS.Workbook(); basic.created = stamp; basic.modified = stamp; const bs = basic.addWorksheet('Basic'); bs.addRow(['Name','Value']);bs.addRow(['Alpha',42]);
  save('xlsx-basic','xlsx',await basic.xlsx.writeBuffer(),['header','string','number']);
  const wb = new ExcelJS.Workbook();wb.created = stamp;wb.modified = stamp;
  const types = wb.addWorksheet('Types');types.addRow(['String','Integer','Float','Boolean','Date','Rich','Link','Error']);
  types.addRow(['A|B\nC',42,0.1,true,new Date('2020-01-02T03:04:05.000Z'),{richText:[{text:'Red ',font:{bold:true}},{text:'Blue'}]},{text:'Example',hyperlink:'https://example.test/'},{error:'#DIV/0!'}]);
  types.getCell('E2').numFmt='yyyy-mm-dd hh:mm:ss';types.getCell('A4').value='Gap row';types.getCell('D4').value=false;
  const sparse=wb.addWorksheet('Sparse');sparse.getCell('A1').value='A';sparse.getCell('C1').value='C';sparse.getCell('C3').value='last';
  wb.addWorksheet('Empty sheet');
  const formulas=wb.addWorksheet('Formula');formulas.addRow(['Zero','False','Empty','Missing','Value','Error','Shared']);
  formulas.getCell('A2').value={formula:'1-1',result:0};formulas.getCell('B2').value={formula:'1=2',result:false};formulas.getCell('C2').value={formula:'""',result:''};formulas.getCell('D2').value={formula:'1+1'};formulas.getCell('E2').value={formula:'20+22',result:42};formulas.getCell('F2').value={formula:'1/0',result:{error:'#DIV/0!'}};
  formulas.getCell('G2').value={formula:'A2+1',result:1};formulas.getCell('G3').value={sharedFormula:'G2',result:2};
  const merged=wb.addWorksheet('Merged');merged.getCell('A1').value='Header';merged.mergeCells('A1:C1');merged.getCell('A2').value='value';merged.mergeCells('A2:B2');merged.getCell('C2').value='tail';
  save('xlsx-format','xlsx',await wb.xlsx.writeBuffer(),['sparse','empty-sheet','boolean','date','formula-cached-values','hyperlink','rich-text','merged','error','pipe','newline']);
  const empty=new ExcelJS.Workbook();empty.created=stamp;empty.modified=stamp;empty.addWorksheet('Empty');save('xlsx-empty-sheet','xlsx',await empty.xlsx.writeBuffer(),['empty-sheet']);
  const noSheets=new ExcelJS.Workbook();noSheets.created=stamp;noSheets.modified=stamp;save('xlsx-no-sheets','xlsx',await noSheets.xlsx.writeBuffer(),['no-sheets']);
  save('xlsx-corrupt','xlsx',Buffer.from('synthetic not a ZIP'),['fallback-invalid-archive']);
  save('pdf-basic','pdf',pdf([textAt(40,740,'Hello synthetic PDF')]),['text']);
  save('pdf-two-pages','pdf',pdf([textAt(40,740,'Left')+textAt(200,740,'Right')+textAt(40,700,'Next line'),textAt(40,740,'Page two')+textAt(40,726,'Close line')]),['two-pages','horizontal-gap','line-gap']);
  let tableCommands='0.5 w\n';for(const x of [40,180,320])tableCommands+=`${x} 600 m ${x} 720 l S\n`;for(const y of [600,640,680,720])tableCommands+=`40 ${y} m 320 ${y} l S\n`;tableCommands+=textAt(50,695,'Head A')+textAt(190,695,'Head B')+textAt(50,655,'Row 1')+textAt(190,655,'Value 1')+textAt(50,615,'Row 2')+textAt(190,615,'Value 2');
  save('pdf-table','pdf',pdf([tableCommands]),['line-table']);
  save('pdf-table-marker','pdf',pdf([textAt(40,760,'literal | --- marker')+tableCommands]),['table-suppression-marker']);
  const imageDefs=[{name:'Im49',width:49,height:60},{name:'Im50',width:50,height:60},{name:'Im51',width:51,height:60},{name:'Height50',width:60,height:50}];
  const imagesCommands=textAt(40,740,'Image thresholds')+'q 49 0 0 60 40 600 cm /Im49 Do Q\nq 50 0 0 60 120 600 cm /Im50 Do Q\nq 51 0 0 60 200 600 cm /Im51 Do Q\nq 60 0 0 50 280 600 cm /Height50 Do Q\nq 51 0 0 60 360 600 cm /Im51 Do Q\n';
  save('pdf-images','pdf',pdf([imagesCommands,textAt(40,740,'Image page two')+'q 51 0 0 60 40 600 cm /Im51 Do Q\n'],imageDefs),['49-50-51-pixels','height50','same-image-repeat','two-page-images']);
  save('pdf-image-only','pdf',pdf(['q 51 0 0 60 40 600 cm /Im51 Do Q\n'],[{name:'Im51',width:51,height:60}]),['scan-like-image-only']);
  save('pdf-blank','pdf',pdf(['']),['blank-page']);
  save('pdf-corrupt','pdf',Buffer.from('synthetic not a PDF'),['invalid-pdf']);
  save('pdf-empty-bytes','pdf',Buffer.alloc(0),['empty-bytes']);
  fs.writeFileSync(path.join(root,'inputs.json'),JSON.stringify({synthetic:true,generator:'generate-fixtures.cjs',fixtures:records},null,2)+'\n');
  console.log(`Generated ${records.length} synthetic fixtures`);
}
if(require.main===module)main().catch(err => { console.error(err); process.exitCode=1; });
module.exports={pdf,textAt,save,records};
