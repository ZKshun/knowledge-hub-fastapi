// Synthetic supplemental observations from the unmodified fixed original.
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const {createRequire}=require('node:module');
const root=__dirname, legacy=process.env.LEGACY_V2_DIR;
if(!legacy)throw new Error('Set LEGACY_V2_DIR to the verified isolated original export');
const req=createRequire(path.join(path.resolve(legacy),'package.json'));
const mammoth=req('mammoth'), JSZip=req('jszip'), Turndown=req('turndown'), {gfm}=req('turndown-plugin-gfm');
const {parseDocx}=req(path.join(path.resolve(legacy),'dist/document/parser/parsers/docx.parser.js'));
const hash=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
const styleMap=["p[style-name='Title'] => h1:fresh","p[style-name='Subtitle'] => h2:fresh",...Array.from({length:4},(_,i)=>`p[style-name='Heading ${i+1}'] => h${i+1}:fresh`),...Array.from({length:4},(_,i)=>`p[style-name='标题 ${i+1}'] => h${i+1}:fresh`)];
const htmlCases=[
 ['flanking','<p>before <strong> bold </strong> after <em> italic </em>end</p>'],
 ['non-ascii-whitespace','<p>a<strong>\u00a0 b \u00a0</strong> c <em>\ufeffx\ufeff</em></p>'],
 ['void-whitespace','<p>a <img src="x"/> b <br/> c <input type="checkbox"/> d</p>'],
 ['blank','<p> </p><strong> </strong><p><em>\t</em></p><p><a id="bookmark"></a></p><p><img alt="no src"/></p>'],
 ['escapes','<p>\\ * _ [x] # h</p><p>- dash</p><p>+ plus</p><p>===equal</p><p>### heading</p><p>~~~ fence</p><p>&gt; quote</p><p>12. ordered</p><p>12) untouched</p>'],
 ['code','<p><code> `a`` b` </code> <code>   </code> <code> a </code> <code>a\r\nb</code></p>'],
 ['fenced','<pre><code class="language-js">a\n```\n````\nz\n</code></pre>'],
 ['highlighted','<div class="highlight-source-python"><pre> x\n</pre></div>'],
 ['blockquote','<blockquote><p>a</p><p><strong>b</strong></p><blockquote><p>nested</p></blockquote></blockquote>'],
 ['lists','<ol start="9"><li><p>one</p><p>two</p><ul><li>x</li><li>y</li></ul></li><li>last<br/>line</li></ol>'],
 ['list-trailing-block','<ul><li>first<ol start="3"><li>nested</li></ol><p>after</p></li><li>last</li></ul>'],
 ['task-list','<ul><li><input type="checkbox" checked="checked"/>done</li><li><input type="checkbox"/>todo</li></ul>'],
 ['links','<p><a href="https://e.test/a(b)&lt;x&gt; c" title="a &quot;b&quot;\n c">label [x]</a><a id="only">anchor</a></p>'],
 ['image-attributes','<p><img src="path (x).png" alt="a [x] * _ \\" title="a &quot;b&quot;\n c"/></p>'],
 ['headings','<h1>a</h1><h2>b</h2><h3>c</h3><h4>d</h4><h5>e</h5><h6>f</h6><hr/>'],
 ['strikes','<p><s>one</s><del>two</del><strike> three </strike><s> </s></p>'],
 ['table-header','<table><tr><th align="left">a</th><th align="center">b</th><th align="right">c</th></tr><tr><td>x|y</td><td><p>z</p></td><td><strong>b</strong></td></tr></table>'],
 ['table-raw','<table class="raw"><tr><td><p>A &amp; &lt; &gt; &nbsp; "</p></td><td rowspan="2">B<br/>C</td></tr><tr><td></td></tr></table>'],
 ['table-nested','<table><tr><th>head</th></tr><tr><td><table><tr><td>inner</td></tr></table></td></tr></table>'],
 ['table-empty-thead','<table><thead></thead><tbody><tr><th>A</th></tr><tr><td>B</td></tr></tbody></table>'],
 ['table-thead-td','<table><thead><tr><td>A</td></tr></thead><tbody><tr><td>B</td></tr></tbody></table>'],
 ['table-caption','<table><caption>caption</caption><tr><td>raw</td></tr></table>'],
 ['table-empty','<table></table>'],
 ['sup-sub','<p>x<sup>2</sup> H<sub>2</sub>O <u>under</u></p>'],
 ['comments','<p>a<!-- discarded --> b</p>'],
 ['paragraph-boundaries',' <p> a\t\n b </p><p> c </p>\n<p>\u0085</p>'],
];
const ns='xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"';
const run=text=>`<w:r><w:t xml:space="preserve">${text}</w:t></w:r>`;
const paragraph=(text,props='')=>`<w:p><w:pPr>${props}</w:pPr>${run(text)}</w:p>`;
async function makeVariants(){
 const base=fs.readFileSync(path.join(root,'../parser/fixtures/docx-basic.docx'));
 const variants=[];
 async function save(name,edit){const zip=await JSZip.loadAsync(base);await edit(zip);variants.push([name,await zip.generateAsync({type:'nodebuffer'})]);}
 await save('inline-boundaries',zip=>{
  zip.file('word/document.xml',`<w:document ${ns}><w:body><w:p>${run('prefix ')}<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve"> bold </w:t></w:r>${run(' suffix')}${run(' [x] * _ \\ ` | &amp; &lt; &gt;')}<w:r><w:tab/><w:br/></w:r>${run('after')}</w:p><w:p><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="subscript"/></w:rPr><w:t>3</w:t></w:r></w:p></w:body></w:document>`);
 });
 await save('notes-bookmarks',zip=>{
  zip.file('word/document.xml',`<w:document ${ns}><w:body><w:p><w:bookmarkStart w:id="1" w:name="spot"/>${run('bookmark')}<w:bookmarkEnd w:id="1"/><w:hyperlink w:anchor="spot">${run('jump')}</w:hyperlink><w:r><w:footnoteReference w:id="1"/></w:r><w:r><w:endnoteReference w:id="2"/></w:r></w:p></w:body></w:document>`);
  zip.file('word/footnotes.xml',`<w:footnotes ${ns}><w:footnote w:id="1">${paragraph('footnote')}</w:footnote></w:footnotes>`);
  zip.file('word/endnotes.xml',`<w:endnotes ${ns}><w:endnote w:id="2">${paragraph('endnote')}</w:endnote></w:endnotes>`);
 });
 await save('nested-merged-tables',zip=>{
  const cell=(text,props='')=>`<w:tc><w:tcPr>${props}</w:tcPr>${paragraph(text)}</w:tc>`;
  zip.file('word/document.xml',`<w:document ${ns}><w:body><w:tbl><w:tr><w:trPr><w:tblHeader/></w:trPr>${cell('merged','<w:gridSpan w:val="2"/>')}</w:tr><w:tr><w:tc><w:tbl><w:tr>${cell('inner &amp; &lt; &gt;')}</w:tr></w:tbl></w:tc>${cell('B')}</w:tr></w:tbl></w:body></w:document>`);
 });
 await save('embedded',async zip=>{
  zip.file('word/styles.xml',`<w:styles ${ns}><w:style w:type="paragraph" w:styleId="Code"><w:name w:val="Code"/></w:style><w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/></w:style></w:styles>`);
  zip.file('word/document.xml',`<w:document ${ns}><w:body>${paragraph('```','<w:pStyle w:val="Code"/>')}${paragraph(' a `code` ','<w:pStyle w:val="Code"/>')}${paragraph('quote','<w:pStyle w:val="Quote"/>')}</w:body></w:document>`);
  const bytes=await zip.generateAsync({type:'nodebuffer'}),embedded=await mammoth.embedStyleMap({buffer:bytes},"p[style-name='Code'] => pre > code:fresh\np[style-name='Quote'] => blockquote > p:fresh");
  const final=await JSZip.loadAsync(embedded.toBuffer());for(const [name,file] of Object.entries(final.files))if(!file.dir)zip.file(name,await file.async('nodebuffer'));
 });
 await save('missing-main',zip=>zip.remove('word/document.xml'));
 await save('malformed-document',zip=>zip.file('word/document.xml','<w:document><broken>'));
 variants.push(['zero-bytes',Buffer.alloc(0)],['truncated-pk',Buffer.from('PK\x03\x04')]);
 return variants;
}
async function main(){
 const output=path.join(root,process.argv[2]||'observations');
 if(fs.existsSync(output))throw new Error('Output must be new; never overwrite observations');
 fs.mkdirSync(output);fs.mkdirSync(path.join(output,'inputs'));
 const observations=[];
 for(const [name,html] of htmlCases){try{const service=new Turndown({headingStyle:'atx',codeBlockStyle:'fenced',bulletListMarker:'-'});service.use(gfm);observations.push({name,kind:'html',html,ok:true,markdown:service.turndown(html)});}catch(error){observations.push({name,kind:'html',html,ok:false,error:{name:error.name,message:error.message}});}}
 const docs=[...['docx-basic','docx-format','docx-empty','docx-corrupt'].map(name=>[name,fs.readFileSync(path.join(root,'../parser/fixtures',name+'.docx'))]),...await makeVariants()];
 for(const [name,bytes] of docs){const input='inputs/'+name+'.docx';fs.writeFileSync(path.join(output,input),bytes);let html;
  try{html=(await mammoth.convertToHtml({buffer:bytes},{styleMap})).value;const markdown=await parseDocx(bytes);observations.push({name,kind:'docx',input,inputSha256:hash(bytes),html,ok:true,markdown});}
  catch(error){observations.push({name,kind:'docx',input,inputSha256:hash(bytes),...(html===undefined?{}:{html}),ok:false,error:{name:error.name,message:error.message}});}
 }
 const capture={source_sha:'4e4610079bf9fe43d7ee3bf9e2765996556a91e1',node:process.version,versions:Object.fromEntries(['mammoth','turndown','turndown-plugin-gfm'].map(name=>[name,req(name+'/package.json').version])),styleMap,originalFiles:['dist/document/parser/parsers/docx.parser.js','node_modules/turndown/lib/turndown.cjs.js','node_modules/turndown-plugin-gfm/lib/turndown-plugin-gfm.cjs.js'].map(file=>({file,sha256:hash(fs.readFileSync(path.join(legacy,file)))})),observations};
 fs.writeFileSync(path.join(output,'observations.json'),JSON.stringify(capture,null,2)+'\n');
 fs.writeFileSync(path.join(output,'manifest.json'),JSON.stringify({files:[...docs.map(([name])=>'inputs/'+name+'.docx'),'observations.json'].map(file=>({file,sha256:hash(fs.readFileSync(path.join(output,file)))}))},null,2)+'\n');
 console.log(JSON.stringify({html:htmlCases.length,docx:docs.length,observations:observations.length}));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
