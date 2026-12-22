/** A canceled or failed request names what was computed, not the title of the panel that asked. */
import test from 'node:test';
import assert from 'node:assert/strict';

const { gridNotice } = await import('../../../static/js/panels/cell-count/states.js');
const { describeSource } = await import('../../../static/js/utils/source-notices.js');
const { NOTICE_WORDS } = await import('../../../static/js/panels/cell-gene/states.js');

test('the Count Plot and the Cell-Gene Plot name the column, canceled or failed', () => {
    const facts = { mode: 'bar', inputs: ['x'], nameOf: () => 'midres_celltype' };
    const count = (state) => gridNotice({ state, title: 'Failing count', message: 'broken' }, { role: 'x' }, 10, facts).headline;
    assert.equal(count('cancelled'), 'The count of midres_celltype was canceled.');
    assert.equal(count('failed'), 'The count of midres_celltype could not be computed: broken.');
    const summary = describeSource({ state: 'cancelled', title: 'midres_celltype' }, { role: 'x' }, NOTICE_WORDS);
    assert.equal(summary.headline, 'The summary of midres_celltype was canceled.');
});
