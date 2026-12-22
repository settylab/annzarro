/**
 * What a section says about a source that draws no gene: nothing chosen yet is a step to take (`blank`, drawn in a neutral colour),
 * genes the dataset lacks are a fault.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-source-empty.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveSourceOf } from '../../../static/js/panels/cell-gene/source-resolve.js';

const resolve = (kind, genes) => resolveSourceOf('s', {
    panelId: 'p', cache: new Map(), hasGene: (g) => g.startsWith('G'), perGroup: () => false,
    adapter: { get: () => ({ kind, title: 'Gene Signature 1', gate: () => null, recipe: () => ({ genes, down: [] }) }) }
});

test('a signature with no gene ticked says what to do', () => {
    const r = resolve('signature', []);
    assert.equal(r.empty, 'Gene Signature 1 has no genes yet. Tick genes in it.');
    assert.equal(r.blank, true);
});

test('a table no gene passes says so', () => {
    assert.equal(resolve('table', []).empty, 'No gene passes the filter of Gene Signature 1.');
});

test('genes the dataset lacks stay a fault', () => {
    const r = resolve('signature', ['x1']);
    assert.equal(r.empty, 'No gene of Gene Signature 1 is in this dataset.');
    assert.equal(r.blank, false);
});
