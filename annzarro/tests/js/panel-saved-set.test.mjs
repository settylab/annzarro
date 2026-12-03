/**
 * The panels of a saved set, read from the set alone (panels-groups-083.md 1, slice P1): titles, what uses what, state and words.
 *
 * Run:  node --test annzarro/tests/js/panel-saved-set.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { referencesWithin } from '../../../static/js/utils/panel-references.js';
import { setTitleOf, savedSummaries } from '../../../static/js/utils/panel-summary.js';
import '../../../static/js/panels/summaries/index.js';
import { setPanelsText, SAVED_NOTE } from '../../../static/js/ui/panel-entry.js';

// the plot's own declaration (its module registers it when the summaries are imported)

const SET = [
    { id: 'gene-signature-S', type: 'gene-signature', title: 'T cell score', config: { genes: ['A', 'B'], down: [] } },
    { id: 'cell-table-A', type: 'cell-table', title: 'Table 1', config: { columns: [] , active: false } },
    { id: 'cell-plot-P', type: 'cell-plot', title: 'UMAP', config: { x: { type: 'obsm', key: 'X_umap', column: '0' }, y: { type: 'obsm', key: 'X_umap', column: '1' },
        color: { type: 'gene-score', key: 'gene-signature-S' }, tableFilter: 'cell-table-A' } },
];

test('setTitleOf names a source by the set\'s title and gives null for a panel the set does not hold', () => {
    const of = setTitleOf(SET);
    assert.equal(of('gene-signature-S'), 'T cell score');
    assert.equal(of('cell-plot-gone'), null);
});

test('referencesWithin: what a panel uses and is used by, inside the set; a reference outside it counts for nothing', () => {
    const out = referencesWithin([...SET, { id: 'cell-plot-Q', type: 'cell-plot', title: 'Other', config: { color: { type: 'gene-score', key: 'not-in-the-set' } } }]);
    assert.deepEqual(out.uses.get('cell-plot-P'), ['cell-table-A', 'gene-signature-S']);
    assert.deepEqual(out.usedBy.get('gene-signature-S'), ['cell-plot-P']);
    assert.deepEqual(out.uses.get('cell-plot-Q'), []);
    assert.deepEqual(out.usedBy.get('cell-table-A'), ['cell-plot-P']);
});

test('referencesWithin does not throw for a configuration that is not an object', () => {
    assert.deepEqual(referencesWithin([{ id: 'a', type: 'cell-plot', config: null }, { id: 'b', type: 'made-up', config: 7 }]).uses.get('a'), []);
});

test('savedSummaries: the set\'s own titles in the sources, the state from the saved config, uses and used by', () => {
    const [sig, table, plot] = savedSummaries(SET, referencesWithin(SET));
    assert.equal(sig.open, true);
    assert.equal(table.open, false, 'active:false means closed in the set');
    assert.deepEqual(plot.usedBy, []);
    assert.deepEqual(plot.uses, ['Table 1', 'T cell score']);
    assert.deepEqual(sig.usedBy, ['UMAP']);
    assert.match(plot.inputs.find(r => r.label === 'Color by').value, /T cell score/);
});

test('a summarizer that cannot read a saved config does not stop the list', () => {
    const out = savedSummaries([{ id: 'x', type: 'cell-plot', title: 'Odd', config: { x: 7, color: [] } }, { id: 'y', type: 'made-up', title: 'New', config: {} }], referencesWithin([]));
    assert.equal(out.length, 2);
    assert.equal(out[1].title, 'New');
});

test('the words of the strip and the pop-over, exactly', () => {
    assert.deepEqual(setPanelsText({ label: '"House style"', count: 9, dataset: 'pbmc3k_processed' }), {
        aria: 'Panels of "House style": 9 panels. Show what they are.', hint: 'Show the panels of this set',
        title: 'Panels of "House style"', subtitle: '9 panels, as saved on pbmc3k_processed' });
    assert.equal(setPanelsText({ label: 'the autosave', count: 1 }).aria, 'Panels of the autosave: 1 panel. Show what they are.');
    assert.equal(setPanelsText({ label: 'the autosave', count: 1 }).subtitle, '1 panel, as saved');
    assert.equal(SAVED_NOTE, 'As saved. Read from the saved settings; no data was loaded. On another dataset a source may be missing.');
});
