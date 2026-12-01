// Synthetic inputs only. Expected chunks must come from the fixed original service.
'use strict';

function cases() {
  const result = [];
  const params = {
    documentId: '18446744073709551615', documentTitle: 'Synthetic title',
    categoryId: null, authorId: null, teamId: null, docStatus: null, publishTime: null,
  };
  function add(id, content, config = {}, metadata = {}) {
    result.push({ id, config, params: { ...params, content, ...metadata } });
  }
  const small = { RAG_CHUNK_SIZE: 8, RAG_CHUNK_OVERLAP: 2 };
  add('default-plain', 'A short document.');
  add('empty', '');
  add('js-whitespace', '\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff');
  add('python-only-whitespace', '\u0085\u001c\u001d\u001e\u001f', small);
  for (const length of [15, 16, 17, 31, 32, 33]) add(`size-${length}`, 'x'.repeat(length), small);
  add('default-long', 'word '.repeat(500));
  add('space-overlap', 'alpha beta gamma delta epsilon zeta eta theta iota kappa', small);
  add('blank-paragraphs', '  first paragraph  \n\n\n\n  second paragraph\n\n third paragraph ', small);
  add('line-breaks', 'first line\nsecond line\nthird line\nfourth line', small);
  add('cjk', '知识库移植保持原始分块语义这是中文合成内容'.repeat(3), small);
  add('emoji', '😀🧪🚀'.repeat(8), small);
  add('emoji-odd-boundary', 'a😀b🧪c🚀d'.repeat(4), { RAG_CHUNK_SIZE: 2.5, RAG_CHUNK_OVERLAP: 0 });
  add('surrogate-unit', '😀A🧪', { RAG_CHUNK_SIZE: 0.5, RAG_CHUNK_OVERLAP: 0 });
  add('lone-surrogates', 'left\ud800middle\udfffend'.repeat(3), small);
  add('combining', 'e\u0301中\u200d😀'.repeat(8), small);
  add('metadata', 'one two three four five six seven eight nine', small, {
    documentId: '00000042', documentTitle: '标题 😀', categoryId: '0', authorId: '',
    teamId: '18446744073709551615', docStatus: 0, publishTime: '2026-01-02T03:04:05.006Z',
  });
  add('metadata-same-content-new-id', 'A short document.', {}, { documentId: '42' });
  add('metadata-lone-surrogate-id', 'A short document.', {}, { documentId: 'id\ud800🧪' });
  for (let level = 1; level <= 7; level++) {
    add(`heading-${level}`, `${'#'.repeat(level)} Heading ${level}\n${'alpha beta gamma delta '.repeat(4)}`, small);
  }
  add('heading-first-of-many', '# First\ntext\n## Second\ntext\n### Third\ntext');
  add('heading-transitions', '# First\n' + 'alpha beta '.repeat(8) + '\n# Second\n' + 'gamma delta '.repeat(8), small);
  add('heading-empty', '#    \n' + 'a b c d '.repeat(12), small);
  add('heading-whitespace-next-line', '#\nNext line\n' + 'word '.repeat(15), small);
  add('heading-hash-suffix', '# A title ###\n' + 'word '.repeat(15), small);
  add('heading-prefix-too-long', '# ' + 'LongHeading'.repeat(4) + '\n' + 'a '.repeat(40), small);
  add('heading-crlf', '# Alpha\r\n' + 'word '.repeat(8) + '\r\n## Beta\r\n' + 'text '.repeat(8), small);
  add('heading-cr', '# Alpha\r' + 'word '.repeat(8) + '\r## Beta\r' + 'text '.repeat(8), small);
  add('heading-unicode-lines', '# Alpha\u2028body\u2029## Beta\n' + 'word '.repeat(12), small);
  add('heading-unicode-space', '#\u00a0Alpha\n' + 'word '.repeat(12), small);
  add('heading-nel-not-space', '#\u0085Alpha\n' + 'word '.repeat(12), small);
  add('heading-trailing-line-terminators', '# One\n\n## Two\r\n\n### Three\u2028\n', small);
  add('fenced-code', '# Title\n\n```js\nconst x = 1;\n```\n\n' + 'after code '.repeat(10), small);
  for (const marker of ['***', '---', '___']) add(`rule-${marker[0] === '*' ? 'stars' : marker[0] === '-' ? 'dashes' : 'underscores'}`, 'before '.repeat(4) + `\n\n${marker}\n\n` + 'after '.repeat(4), small);
  add('separator-priority', 'first '.repeat(3) + '\n### Deep\n' + 'deep '.repeat(4) + '\n# Top\n' + 'top '.repeat(4), small);
  add('overlap-zero', '0123456789'.repeat(5), { RAG_CHUNK_SIZE: 5, RAG_CHUNK_OVERLAP: 0 });
  add('overlap-size-minus-one', '0123456789'.repeat(3), { RAG_CHUNK_SIZE: 5, RAG_CHUNK_OVERLAP: 4.5 });
  add('overlap-equal', 'abc', { RAG_CHUNK_SIZE: 5, RAG_CHUNK_OVERLAP: 5 });
  add('overlap-greater', 'abc', { RAG_CHUNK_SIZE: 5, RAG_CHUNK_OVERLAP: 6 });
  add('overlap-negative-merging', 'abc def ghi jkl mno pqr', { RAG_CHUNK_SIZE: 5, RAG_CHUNK_OVERLAP: -1 });
  add('overlap-negative-short', 'abc', { RAG_CHUNK_SIZE: 5, RAG_CHUNK_OVERLAP: -1 });
  add('size-zero', 'abc', { RAG_CHUNK_SIZE: 0, RAG_CHUNK_OVERLAP: 0 });
  add('size-zero-negative-overlap', 'abc def', { RAG_CHUNK_SIZE: 0, RAG_CHUNK_OVERLAP: -1 });
  add('size-negative', 'abc def', { RAG_CHUNK_SIZE: -1, RAG_CHUNK_OVERLAP: -2 });
  add('fractional-floor', '0123456789'.repeat(3), { RAG_CHUNK_SIZE: 3.9, RAG_CHUNK_OVERLAP: 1.9 });
  add('nan-size', '# T\nalpha beta\ngamma', { RAG_CHUNK_SIZE: 'NaN', RAG_CHUNK_OVERLAP: 1 });
  add('nan-overlap', '0123456789'.repeat(3), { RAG_CHUNK_SIZE: 4, RAG_CHUNK_OVERLAP: 'NaN' });
  add('infinite-size', 'alpha beta\n'.repeat(30), { RAG_CHUNK_SIZE: 'Infinity', RAG_CHUNK_OVERLAP: 1 });
  add('infinite-overlap', 'abc', { RAG_CHUNK_SIZE: 5, RAG_CHUNK_OVERLAP: 'Infinity' });
  add('both-infinite', 'abc', { RAG_CHUNK_SIZE: 'Infinity', RAG_CHUNK_OVERLAP: 'Infinity' });
  add('null-size', 'abc', { RAG_CHUNK_SIZE: null, RAG_CHUNK_OVERLAP: -1 });
  add('empty-size', 'abc', { RAG_CHUNK_SIZE: '', RAG_CHUNK_OVERLAP: -1 });
  add('numeric-string', 'abc def ghi jkl mno pqr', { RAG_CHUNK_SIZE: '0x5', RAG_CHUNK_OVERLAP: ' 1 ' });
  // Fixed PRNG supplements named boundaries with reproducible mixed-separator inputs.
  let state = 0x1a2b3c4d;
  function random() { state = (Math.imul(state, 1664525) + 1013904223) >>> 0; return state; }
  const atoms = ['a', 'word', '中文', '😀', '\n', '\n\n', ' ', '\t', '\n# Title\n', '\n## Sub\n', '```\n\n', '\u00a0', '\r\n', '\u2028'];
  for (let i = 0; i < 36; i++) {
    let content = '';
    for (let j = 0; j < 90; j++) content += atoms[random() % atoms.length];
    const size = 3 + random() % 24;
    add(`mixed-${String(i).padStart(2, '0')}`, content, { RAG_CHUNK_SIZE: size, RAG_CHUNK_OVERLAP: random() % size });
  }
  return result;
}

module.exports = { cases };
