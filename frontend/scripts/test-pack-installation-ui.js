const assert = require('node:assert/strict');
const test = require('node:test');
const babel = require('@babel/core');
const vm = require('node:vm');
const path = require('node:path');
const React = require('react');
const strings = require('../src/js/locales/manager.en.json').strings;

function harness(request) {
  const values = [], effects = [], timers = new Map(); let cursor = 0, nextTimer = 1;
  const react = {...React,
    useState(initial) { const slot = cursor++; if (!(slot in values)) values[slot] = initial;
      return [values[slot], next => { values[slot] = typeof next === 'function' ? next(values[slot]) : next; }]; },
    useRef(initial) { const slot = cursor++; if (!(slot in values)) values[slot] = {current: initial}; return values[slot]; },
    useEffect(callback, deps) { const slot = cursor++, old = values[slot];
      if (!old || deps.some((value, index) => !Object.is(value, old.deps[index]))) {
        effects.push(() => { old?.cleanup?.(); values[slot] = {deps, cleanup: callback()}; });
      }
    }
  };
  const context = {exports: {}, Set, console, crypto: {randomUUID: () => 'synthetic-request-id'},
    window: {setInterval(callback) {const id = nextTimer++; timers.set(id, callback); return id;}, clearInterval: id => timers.delete(id)},
    require(name) {
      if (name === 'react') return react;
      if (name === './manager_api') return {request};
      if (name === './manager_strings') return {useManagerStrings: () => key => strings[key]};
      throw new Error(name);
    }};
  vm.runInNewContext(babel.transformFileSync(path.resolve(__dirname, '../src/js/manager_packs.tsx'), {
    configFile: false, babelrc: false, presets: [[require.resolve('@babel/preset-env'), {targets:{node:'current'}}],
      require.resolve('@babel/preset-typescript'), require.resolve('@babel/preset-react')]
  }).code, context);
  function render() {cursor = 0; const result = context.exports.default(); while (effects.length) effects.shift()(); return result;}
  function nodes(node, predicate, found = []) {
    if (!node || typeof node !== 'object') return found;
    if (predicate(node)) found.push(node);
    React.Children.forEach(node.props?.children, child => nodes(child, predicate, found)); return found;
  }
  function button(label) {const found = nodes(render(), node => node.type === 'button' && node.props.children === label);
    assert.equal(found.length, 1, label); return found[0];}
  const inputs = () => nodes(render(), node => node.type === 'input');
  async function settle() {for (let count=0; count<20; count++) {await Promise.resolve(); render();} render();}
  async function open() {render().props.onToggle({currentTarget:{open:true}}); render(); await settle();}
  const tick = () => Array.from(timers.values()).forEach(callback => callback());
  return {render, nodes, button, inputs, open, settle, tick};
}
const pack = {pack_id:'malawi-farming', title:'Synthetic Malawi farming', release_id:'fixture-one', document_count:1, bytes:1000};
const available = {configured:true, packs:[pack], publication_sha256:'a'.repeat(64), free_bytes:20*1024**3, page:1, has_more:false};
// Plays the box: PDFs always, Kiwix libraries only when given a second lane.
function box(packs, files) {
  const calls = [], state = {packs, files};
  const answer = async (url, method, body) => {
    if (method === 'POST') { calls.push(body); if (state.post) return state.post(body, state); return {}; }
    if (url.includes('lane=files')) return state.files || {configured: false, packs: []};
    return typeof state.packs === 'function' ? state.packs(url) : state.packs;
  };
  return {calls, state, ui: harness(answer)};
}
const tick = (ui, index) => ui.inputs()[index].props.onChange({target:{checked:true}});
const text = (ui, value) => ui.nodes(ui.render(), node => node.props?.children === value).length;

test('opening is read-only; installation requires an explicit selection and restart acknowledgement', async () => {
  const {ui, calls, state} = box(available);
  state.post = (body, now) => { now.packs = {...available, job:{phase:'queued'}}; return {}; };
  await ui.open(); assert.equal(calls.length,0);
  assert.equal(ui.button(strings.packs_install).props.disabled,true);
  tick(ui, 0); assert.equal(ui.button(strings.packs_install).props.disabled,true);
  tick(ui, 1); assert.equal(ui.button(strings.packs_install).props.disabled,false);
  await ui.button(strings.packs_install).props.onClick(); await ui.settle();
  assert.equal(calls.length,1);
  assert.equal(calls[0].publication_sha256,available.publication_sha256);
  assert.deepEqual(Array.from(calls[0].pack_ids),['malawi-farming']);
  assert.equal('remove_pack_ids' in calls[0],false);
  assert.equal(ui.button(strings.packs_install).props.disabled,true);
});

test('every bounded page is listed and checking for bundles clears the selection', async () => {
  const {ui, calls} = box(url => url.endsWith('page=2') ? {...available,packs:[{...pack,pack_id:'another-pack'}],page:2} : {...available,has_more:true});
  await ui.open(); assert.equal(ui.inputs().length,2);
  tick(ui, 1); tick(ui, 2);
  assert.equal(ui.button(strings.packs_install).props.disabled,false);
  await ui.button(strings.packs_refresh).props.onClick(); await ui.settle();
  assert.deepEqual(calls.map(call=>call.action),['refresh']);
  assert.equal(ui.inputs()[1].props.checked,false);
  assert.equal(ui.button(strings.packs_install).props.disabled,true);
});

test('installed, outdated and withdrawn bundles say so, and removal names only that bundle', async () => {
  const installed = (id, extra) => ({pack_id:id, title:id, document_count:1, offered:true, update_available:false, ...extra});
  const {ui, calls} = box({...available, packs:['now','old','new'].map(id=>({...pack,pack_id:id,title:id})),
    installed:[installed('now'), installed('old',{update_available:true}), installed('gone',{offered:false})]});
  await ui.open();
  for (const name of ['installed','update','withdrawn','available']) assert.equal(text(ui, strings['packs_state_'+name]),1,name);
  assert.equal(ui.inputs().length,2, 'only an outdated and a new bundle can be ticked');
  const removes = ui.nodes(ui.render(), node=>node.type==='button' && node.props.children===strings.packs_remove);
  assert.equal(removes.length,3); removes[2].props.onClick();
  assert.equal(calls.length,0);
  await ui.button(strings.packs_remove_confirm).props.onClick(); await ui.settle();
  assert.deepEqual([Array.from(calls[0].pack_ids),Array.from(calls[0].remove_pack_ids)],[[],['gone']]);
});

const library = state => ({configured:true, publication_sha256:'f'.repeat(64), bundles:[{id:'malawi-farming', title:pack.title, state, file_count:1, bytes:2000, files:[]}]});
test('a bundle with both kinds installs its PDFs first, then its Kiwix files', async () => {
  const {ui, calls, state} = box(available, library('available'));
  state.post = (body, now) => {
    if (body.action === 'install') now.packs = {...available, job:{phase:'indexing'}};
    return {};
  };
  await ui.open(); assert.equal(ui.inputs().length,1); tick(ui, 0); tick(ui, 1);
  await ui.button(strings.packs_install).props.onClick(); await ui.settle();
  assert.deepEqual(calls.map(call=>call.action),['install']);
  state.packs = {...available, job:{phase:'active'}, installed:[{...pack, offered:true, update_available:false}]};
  ui.tick(); await ui.settle();
  assert.deepEqual(calls.map(call=>call.action),['install','files-install']);
  assert.equal(calls[1].publication_sha256,'f'.repeat(64));
  assert.equal(text(ui, strings.packs_state_partly),1);
});

test('Kiwix files do not start after the PDFs failed, and the reason is explained', async () => {
  const {ui, calls, state} = box(available, library('available'));
  state.post = (body, now) => { now.packs = {...available, job:{phase:'failed', reason:'too_large', error:'fixed text'}}; return {}; };
  await ui.open(); tick(ui, 0); tick(ui, 1);
  await ui.button(strings.packs_install).props.onClick(); await ui.settle();
  assert.equal(calls.length,1);
  assert.equal(text(ui, strings.packs_reason_too_large),1);
});

test('one empty lane is normal when checking, a refused box is not', async () => {
  const {ui, state} = box(available, library('available'));
  state.post = body => { if (body.action === 'refresh') throw new Error('pack:nothing_published'); return {}; };
  await ui.open(); await ui.button(strings.packs_refresh).props.onClick(); await ui.settle();
  assert.equal(ui.nodes(ui.render(),node=>node.props?.role==='alert').length,0);
  state.post = () => { throw new Error('pack:access_refused'); };
  await ui.button(strings.packs_refresh).props.onClick(); await ui.settle();
  assert.equal(ui.nodes(ui.render(),node=>node.props?.role==='alert')[0].props.children,strings.packs_reason_access_refused);
});

for (const failure of ['answers unavailable', 'does not answer']) test(`a running job is still followed when a status read ${failure}`, async () => {
  const down = () => { if (failure === 'does not answer') throw new Error('Synthetic outage'); return {configured:false, packs:[], blocked_reason:'Synthetic outage'}; };
  let offline = false; const running = {...library('available'), job:{phase:'downloading', download_bytes:2000}};
  const ui = harness(async url => offline ? down() : url.includes('lane=files') ? running : available);
  await ui.open(); offline = true; ui.tick(); await ui.settle();
  assert.equal(ui.nodes(ui.render(),node=>node.props?.role==='alert')[0].props.children,'Synthetic outage');
  assert.equal(ui.button(strings.packs_refresh).props.disabled,true);
  ui.tick(); await ui.settle(); offline = false; running.job = {phase:'active'};
  ui.tick(); await ui.settle();
  assert.equal(ui.nodes(ui.render(),node=>node.props?.role==='alert').length,0);
  assert.equal(ui.button(strings.packs_refresh).props.disabled,false);
});

test('Kiwix bundles can be managed while the PDF installer is unavailable', async () => {
  const {ui, calls} = box({configured:false, packs:[], blocked_reason:'Synthetic PDF outage'}, library('available'));
  await ui.open(); assert.equal(text(ui,'Synthetic PDF outage'),1);
  tick(ui, 0); tick(ui, 1); await ui.button(strings.packs_install).props.onClick(); await ui.settle();
  assert.deepEqual(calls.map(call=>call.action),['files-install']);
  assert.equal(ui.button(strings.packs_rollback).props.disabled,true);
});

test('unknown install outcome is checked without resubmitting the operation', async () => {
  let posted=0;
  const ui=harness(async (url,method) => {if(method==='POST'){posted++;throw new Error('Synthetic connection lost');}
    return posted ? {...available,job:{phase:'downloading',download_bytes:1000},received_bytes:512} : available;});
  await ui.open(); ui.inputs()[0].props.onChange({target:{checked:true}}); ui.inputs().at(-1).props.onChange({target:{checked:true}});
  await ui.button(strings.packs_install).props.onClick(); await ui.settle();
  assert.equal(posted,1); assert.equal(ui.button(strings.packs_install).props.disabled,true);
  assert.equal(ui.nodes(ui.render(),node=>node.props?.role==='alert')[0].props.children,'Synthetic connection lost');
});

test('an uncommissioned installer is explicit and offers no install or rollback action', async () => {
  const ui=harness(async()=>({configured:false,packs:[],blocked_reason:'Synthetic installer unavailable'}));
  await ui.open();
  assert.equal(ui.nodes(ui.render(),node=>node.props?.children==='Synthetic installer unavailable').length,1);
  assert.equal(ui.nodes(ui.render(),node=>node.type==='button'&&node.props.children===strings.packs_install).length,0);
});
