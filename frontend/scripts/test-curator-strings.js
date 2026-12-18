const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const strings = require('../src/js/locales/curator.en.json');

const source = fs.readFileSync(path.resolve(__dirname, '../src/js/reusable/content_search.tsx'), 'utf8');

test('the advanced document search reads every label from curator resources', () => {
  const used = [...source.matchAll(/\bstrings\.([a-z_]+)/g)].map(match => match[1]);
  assert.ok(used.filter(key => key.startsWith('search_')).length >= 20);
  for (const key of used) assert.equal(typeof strings[key], 'string', key);
  assert.doesNotMatch(source, /label=\{\s*["'`][A-Z]/, 'hard-coded label');
  assert.doesNotMatch(source, /title:\s*["'`][A-Z]/, 'hard-coded column title');
  assert.doesNotMatch(source, /<(MenuItem|InputLabel)[^>]*>\s*[A-Z][a-z]/, 'hard-coded option text');
});
