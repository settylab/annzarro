import test from 'node:test';
import assert from 'node:assert/strict';
import { pathPointCount, isEmptySelection, dropEmptySelections } from '../../../static/js/utils/plot-selections.js';

test('points of a path are counted once each', () => {
  assert.equal(pathPointCount('M1,2L1,2'), 1);
  assert.equal(pathPointCount('M1,2L3,4Z'), 2);
  assert.equal(pathPointCount('M1.5,-2e-3L3,4L5,6Z'), 3);
  assert.equal(pathPointCount(undefined), 0);
});

test('only a path of fewer than three points is empty', () => {
  assert.ok(isEmptySelection({ type: 'path', path: 'M1,2L1,2' }));
  assert.ok(isEmptySelection({ type: 'path', path: 'M1,2L3,2Z' }));
  assert.ok(!isEmptySelection({ type: 'path', path: 'M1,2L3,2L3,5Z' }));
  assert.ok(!isEmptySelection({ type: 'rect', x0: 1, x1: 1, y0: 2, y1: 2 }));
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
