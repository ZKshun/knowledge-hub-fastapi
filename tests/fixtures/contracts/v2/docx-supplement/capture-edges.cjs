// More synthetic source-library boundaries; never import the Python port.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=__dirname,legacy=process.env.LEGACY_V2_DIR;
if(!legacy)throw new Error('Set verified isolated LEGACY_V2_DIR');
const req=createRequire(path.join(path.resolve(legacy),'package.json'));
const JSZip=req('jszip'),Turndown=req('turndown'),{gfm}=req('turndown-plugin-gfm');
const {parseDocx}=req(path.join(path.resolve(legacy),'dist/document/parser/parsers/docx.parser.js'));
const hash=data=>crypto.createHash('sha256').update(data).digest('hex');
const ns='xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"';
const xmls=[
 ['xml-unclosed-p',`<w:document ${ns}><w:body><w:p></w:body></w:document>`],
 ['xml-unbound-w','<w:document><w:body/></w:document>'],
 ['xml-empty',''],['xml-text','not xml'],['xml-unknown-root','<x/>'],
 ['xml-missing-body',`<w:document ${ns}/>`],
 ['xml-unknown-entity',`<w:document ${ns}><w:body><w:p><w:r><w:t>&fake;</w:t></w:r></w:p></w:body></w:document>`],
 ['xml-duplicate-attribute',`<w:document ${ns}><w:body><w:p w:rsidR="1" w:rsidR="2"/></w:body></w:document>`],
 ['xml-mismatched-tag',`<w:document ${ns}><w:body></w:oops></w:document>`],
 ['xml-dtd-entity',`<!DOCTYPE w:document [<!ENTITY test "synthetic entity">]><w:document ${ns}><w:body><w:p><w:r><w:t>&test;</w:t></w:r></w:p></w:body></w:document>`],
 ['xml-line-separators',`<w:document ${ns}><w:body><w:p><w:r><w:t>A\u0085B\u2028C\r\u0085D\r\nE</w:t></w:r></w:p></w:body></w:document>`],
 ['xml-comment-cdata',`<w:document ${ns}><w:body><w:p><w:r><w:t>A<!-- &fake; --><![CDATA[B &fake;]]>C</w:t></w:r></w:p></w:body></w:document>`],
];
const htmls=[
 ['ordered-empty-start','<ol start=""><li>a</li><li>b</li></ol>'],
 ['ordered-space-start','<ol start=" "><li>a</li></ol>'],
 ['ordered-hex-start','<ol start="0x10"><li>a</li><li>b</li></ol>'],
 ['ordered-invalid-start','<ol start="bad"><li>a</li></ol>'],
 ['ordered-negative-start','<ol start="-1"><li>a</li><li>b</li></ol>'],
 ['ordered-large-start','<ol start="1e21"><li>a</li><li>b</li></ol>'],
 ['ordered-small-start','<ol start="1e-7"><li>a</li></ol>'],
 ['ordered-binary-start','<ol start="0b11"><li>a</li></ol>'],
 ['raw-table-attrs','<table data-x="&lt;&gt;&amp;&quot;&nbsp;"><tr><td><p>x\ny</p></td></tr></table>'],
 ['inline-nested','<p>a <strong> <em> x </em> b </strong> c <code> z ` </code></p>'],
 ['blank-inline-markers','<p>x<em> </em>y<strong>\u00a0</strong>z</p>'],
 ['pre-spaces','<pre><code>  x\t y\r\nz\n\n</code></pre>'],
 ['pre-without-code','<pre>  a\n b </pre>'],
 ['pre-code-siblings','<pre><code>a</code><span>b</span></pre>'],
 ['escaped-line-starts','<p>1. test<strong>2. strong</strong><br/># line</p>'],
 ['raw-table-colgroup','<table><colgroup><col width="1"/></colgroup><tr><td>A</td></tr></table>'],
 ['table-header-multiple-body','<table><tbody><tr><th>A</th></tr></tbody><tbody><tr><th>B</th></tr></tbody></table>'],
 ['table-tfoot-before-body','<table><tfoot><tr><td>Z</td></tr></tfoot><tbody><tr><th>A</th></tr><tr><td>B</td></tr></tbody></table>'],
];
async function main(){
 const output=path.join(root,process.argv[2]||'edges');if(fs.existsSync(output))throw new Error('Refusing overwrite');fs.mkdirSync(output);fs.mkdirSync(path.join(output,'inputs'));
 const records=[];
 const base=fs.readFileSync(path.join(root,'../parser/fixtures/docx-basic.docx'));
 const docs=[];
 for(const[name,xml]of xmls){const zip=await JSZip.loadAsync(base);zip.file('word/document.xml',xml);docs.push([name,await zip.generateAsync({type:'nodebuffer'})]);}
 const crc=Buffer.from(base);let position=0;while((position=crc.indexOf(Buffer.from('PK\x03\x04'),position))>=0){crc.writeUInt32LE(0,position+14);position+=4;}position=0;while((position=crc.indexOf(Buffer.from('PK\x01\x02'),position))>=0){crc.writeUInt32LE(0,position+16);position+=4;}docs.push(['crc-ignored',crc]);
 const unusedZip=await JSZip.loadAsync(base);unusedZip.file('unused.bin','synthetic unused compressed payload',{compression:'DEFLATE'});const unused=await unusedZip.generateAsync({type:'nodebuffer',compression:'DEFLATE'});position=0;while((position=unused.indexOf(Buffer.from('PK\x03\x04'),position))>=0){const nameLength=unused.readUInt16LE(position+26),extraLength=unused.readUInt16LE(position+28),name=unused.subarray(position+30,position+30+nameLength).toString();if(name==='unused.bin'){const start=position+30+nameLength+extraLength;unused.fill(255,start,start+unused.readUInt32LE(position+18));break;}position+=4;}docs.push(['unused-corrupt-deflate',unused]);
 const styles=await JSZip.loadAsync(base),names=['Title','Subtitle','Heading 1','Heading 2','Heading 3','Heading 4','标题 1','标题 2','标题 3','标题 4','heading 1','TITLE'];styles.file('word/styles.xml',`<w:styles ${ns}>${names.map((name,index)=>`<w:style w:type="paragraph" w:styleId="S${index}"><w:name w:val="${name}"/></w:style>`).join('')}</w:styles>`);styles.file('word/document.xml',`<w:document ${ns}><w:body>${names.map((name,index)=>`<w:p><w:pPr><w:pStyle w:val="S${index}"/></w:pPr><w:r><w:t>${name}</w:t></w:r></w:p>`).join('')}</w:body></w:document>`);docs.push(['style-name-matrix',await styles.generateAsync({type:'nodebuffer'})]);
 const missing=await JSZip.loadAsync(fs.readFileSync(path.join(root,'../parser/fixtures/docx-format.docx')));missing.remove('word/media/synthetic.png');docs.push(['missing-image-recovery',await missing.generateAsync({type:'nodebuffer'})]);
 for(const[name,bytes]of docs){const input='inputs/'+name+'.docx';fs.writeFileSync(path.join(output,input),bytes);try{records.push({name,kind:'docx',input,inputSha256:hash(bytes),ok:true,markdown:await parseDocx(bytes)});}catch(error){records.push({name,kind:'docx',input,inputSha256:hash(bytes),ok:false,error:{name:error.name,message:error.message}});}}
 for(const[name,html]of htmls){try{const service=new Turndown({headingStyle:'atx',codeBlockStyle:'fenced',bulletListMarker:'-'});service.use(gfm);records.push({name,kind:'html',html,ok:true,markdown:service.turndown(html)});}catch(error){records.push({name,kind:'html',html,ok:false,error:{name:error.name,message:error.message}});}}
 fs.writeFileSync(path.join(output,'observations.json'),JSON.stringify({source_sha:'4e4610079bf9fe43d7ee3bf9e2765996556a91e1',node:process.version,observations:records},null,2)+'\n');
 fs.writeFileSync(path.join(output,'manifest.json'),JSON.stringify({files:[...docs.map(([name])=>'inputs/'+name+'.docx'),'observations.json'].map(file=>({file,sha256:hash(fs.readFileSync(path.join(output,file)))}))},null,2)+'\n');
 console.log(JSON.stringify({docx:docs.length,html:htmls.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
