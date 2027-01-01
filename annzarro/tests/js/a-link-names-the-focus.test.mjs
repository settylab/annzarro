import { test } from 'node:test';
import assert from 'node:assert/strict';
import { focusFromLink } from '../../../static/js/utils/url-history.js';

const view = (panelConfigs, constants) => ({ v: 1, ...(constants ? { constants } : {}), layout: { panelConfigs } });
const gene = (column, more) => ({ type: 'layer', key: 'X', column, ...more });
const focus = (v) => focusFromLink(v).constants;

test('a link with no focus takes the first gene an unlocked column names', () => {
    assert.equal(focus(view({ 'cell-plot-A': { color: gene('G4') }, 'cell-plot-B': { color: gene('G5') } })).focusedGene, 'G4');
});

test('a focus the link names wins, and a locked column names none', () => {
    assert.equal(focus(view({ 'cell-plot-A': { color: gene('G4') } }, { focusedGene: 'G2' })).focusedGene, 'G2');
    assert.equal(focus(view({ 'cell-plot-A': { color: gene('G4', { locked: true }) } })).focusedGene, undefined);
});

test('a gene plot reads genes from varp and cells from a layer; a cell plot reads cells from obsp', () => {
    assert.deepEqual(focus(view({ 'gene-plot-A': { x: gene('c1'), y: gene('c2'), color: { type: 'varp', key: 'k', column: 'G1' } } })), { focusedCell: 'c1', focusedGene: 'G1' });
    assert.deepEqual(focus(view({ 'cell-plot-A': { color: { type: 'obsp', key: 'k', column: 'c3' } } })), { focusedCell: 'c3' });
    assert.deepEqual(focus(view({ 'cell-count-A': { color: gene('G4') } })), {});
    assert.equal(focusFromLink(null), null);
});
