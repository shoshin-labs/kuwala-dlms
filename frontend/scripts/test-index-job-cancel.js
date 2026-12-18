const assert = require('node:assert/strict');
const test = require('node:test');
const babel = require('@babel/core');
const vm = require('node:vm');
const path = require('node:path');
const React = require('react');
const strings = require('../src/js/locales/manager.en.json').strings;

function load() {
  const context = {exports: {}, console, require(name) {
    if (name === 'react') return React;
    if (name === '@material-ui/core') return {};
    if (name === './manager_api') return {request: async () => ({})};
    if (name === './manager_strings') return {useManagerStrings: () => key => strings[key]};
    throw new Error(name);
  }};
  vm.runInNewContext(babel.transformFileSync(path.resolve(__dirname, '../src/js/manager_indexing.tsx'), {
    configFile: false, babelrc: false, presets: [[require.resolve('@babel/preset-env'), {targets: {node: 'current'}}],
      require.resolve('@babel/preset-typescript'), require.resolve('@babel/preset-react')]
  }).code, context);
  return context.exports;
}

test('a job asked to stop still blocks new rebuilds but cannot be cancelled twice', () => {
  const {activeJob, cancellableJob} = load();
  for (const state of ['queued', 'running', 'cancel_requested']) assert.equal(activeJob({state}), true, state);
  for (const state of ['succeeded', 'failed', 'cancelled']) assert.equal(activeJob({state}), false, state);
  assert.deepEqual(['queued', 'running', 'cancel_requested', 'cancelled'].map(state => cancellableJob({state})),
    [true, true, false, false]);
});

test('every job state and cancel message has curator copy', () => {
  for (const state of ['queued', 'running', 'cancel_requested', 'succeeded', 'failed', 'cancelled'])
    assert.equal(typeof strings['index_job_' + state], 'string', state);
  for (const key of ['index_cancel_job', 'index_cancelling', 'index_cancelled_notice', 'index_cancel_requested_notice', 'index_cancel_error'])
    assert.equal(typeof strings[key], 'string', key);
});
