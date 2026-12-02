import test from 'node:test';
import assert from 'node:assert/strict';
import { dropEmptySelections } from '../../../static/js/utils/plot-selections.js';

test('a path of fewer than three distinct points is dropped, one of three or more is kept', async () => {
  const Plotly = { relayout: async () => {} };
  const empty = ['M1,2L1,2', 'M1,2L3,2Z', 'M1,2', 'M1.5,-2e-3L1.5,-2e-3Z'];
  for (const path of empty) assert.equal(await dropEmptySelections({ layout: { selections: [{ type: 'path', path }] } }, Plotly), 1, path);
  for (const path of ['M1,2L3,2L3,5Z', 'M1.5,-2e-3L3,4L5,6Z']) {
    assert.equal(await dropEmptySelections({ layout: { selections: [{ type: 'path', path }] } }, Plotly), 0, path);
  }
  assert.equal(await dropEmptySelections({ layout: { selections: [{ type: 'rect', x0: 1, x1: 1, y0: 2, y1: 2 }] } }, Plotly), 0);
});

test('empty shapes are removed with one relayout, the others kept', async () => {
  const calls = [];
  const Plotly = { relayout: async (gd, u) => { calls.push(u); } };
  const keep = { type: 'path', path: 'M0,0L1,0L1,1Z' };
  const gd = { layout: { selections: [{ type: 'path', path: 'M1,1L1,1' }, keep] } };
  assert.equal(await dropEmptySelections(gd, Plotly), 1);
  assert.deepEqual(calls, [{ selections: [keep] }]);
  assert.equal(await dropEmptySelections({ layout: { selections: [keep] } }, Plotly), 0);
  assert.equal(calls.length, 1);
  assert.equal(await dropEmptySelections({ layout: {} }, Plotly), 0);
});
