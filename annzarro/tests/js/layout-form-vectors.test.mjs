/**
 * The layout normal form as a shared vector file: the Python reader (annzarro/agent/layout_form.py, used by `panel-sets check`)
 * and the page (static/js/utils/layout-tree.js) must give the same saved layout and view version for the same input.
 * This test regenerates the vectors from the page's functions and compares them with annzarro/tests/data/layout_form_vectors.json;
 * the Python test reads the same file. Rewrite it with `UPDATE_VECTORS=1 node --test <this file>` after a deliberate change.
 *
 * Run:  node --test annzarro/tests/js/layout-form-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { savedLayout, viewVersion } from '../../../static/js/utils/layout-tree.js';

const FILE = new URL('../data/layout_form_vectors.json', import.meta.url);
const T = (id, extra = {}) => ({ type: 'tile', id, ...extra });
const C = () => ({ type: 'selector' });
const S = (direction, kids, shares) => ({
    type: 'split', direction, children: kids,
    panes: kids.map((_, i) => ({ percentage: shares ? shares[i] : 100 / kids.length }))
});
const H = (kids, shares) => S('horizontal', kids, shares);
const V = (kids, shares) => S('vertical', kids, shares);

const CASES = {
    'one tile': [T('cell-plot-a')],
    'two rows': [T('cell-plot-a', { height: 400 }), T('gene-plot-b', { height: 300 })],
    'a plain pair': [H([T('cell-plot-a'), T('gene-plot-b')], [30, 70])],
    'a split inside a split of its own direction': [H([T('cell-plot-a'), H([T('cell-plot-b'), T('cell-plot-c')], [50, 50])], [34, 66])],
    'three children (v 2)': [H([T('cell-plot-a'), T('cell-plot-b'), T('cell-plot-c')], [20, 30, 50])],
    'a stacked split as a row, with a height': [{ ...V([T('gene-table-g'), H([T('gene-plot-g'), T('gene-set-g')])], [40, 60]), height: 2400 }],
    'a stacked split with no height': [V([T('cell-plot-a'), T('cell-plot-b')], [25, 75])],
    'panes that do not sum to 100': [H([T('cell-plot-a'), T('cell-plot-b')], [1, 3])],
    'a split of one child': [{ type: 'split', direction: 'horizontal', children: [T('cell-plot-a')], panes: [{ percentage: 100 }] }],
    'a chooser in the middle': [T('cell-plot-a'), C(), T('cell-plot-b')],
    'a trailing chooser': [T('cell-plot-a'), C()],
    'a pane without a share': [{ type: 'split', direction: 'horizontal', children: [T('cell-plot-a'), T('cell-plot-b')], panes: [{}, {}] }],
    'controls flags on panes': [H([T('cell-plot-a'), T('cell-plot-b')], [50, 50]).panes.map((p) => ({ ...p, controlsVisible: false })) && {
        ...H([T('cell-plot-a'), T('cell-plot-b')], [50, 50]), panes: [{ percentage: 50, controlsVisible: false }, { percentage: 50, controlsVisible: true }] }],
    'deep nesting': [V([H([T('a-1'), V([T('b-1'), T('c-1')])]), T('d-1')], [60, 40])],
    'empty': []
};

const compute = () => Object.entries(CASES).map(([name, hierarchy]) => ({
    name, hierarchy, saved: savedLayout(JSON.parse(JSON.stringify(hierarchy))), version: viewVersion(hierarchy)
}));

test('the layout vectors are what the page computes', () => {
    const now = compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});
