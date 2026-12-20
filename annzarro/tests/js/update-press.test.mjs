/**
 * A press of Update means the whole chain, also where it goes through panels that are no derived source (static/js/utils/update-press.js).
 * A table T, a grouping G of it, a table U filtered by a column of G, a grouping H of U, its plot P; and a plot Q that reads none of them.
 *
 * Run:  node --test annzarro/tests/js/update-press.test.mjs
 */
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';

const { beginWork, notifySettle } = await import('../../../static/js/utils/settle-bus.js');
const { setReferenceHost, registerPanelSourceType } = await import('../../../static/js/utils/panel-references.js');
const { pressChain, isPressed } = await import('../../../static/js/utils/update-press.js');

registerPanelSourceType('cell-group');
registerPanelSourceType('table');
// a table masked by another stands for a grouping made of it: both are references of the same kind
const PANELS = {
    T: { type: 'cell-table', config: {} },
    G: { type: 'cell-table', config: { tableFilter: 'T' } },
    U: { type: 'cell-table', config: { columns: [{ type: 'cell-group', key: 'G', column: '' }],
        searchBuilderConfig: { criteria: [{ condition: '=', origData: 'cell-group_G_main', value: ['a'] }] } } },
    S: { type: 'cell-table', config: { columns: [{ type: 'cell-group', key: 'G', column: '' }] } },      // shows the groups, keeps every row
    H: { type: 'cell-table', config: { tableFilter: 'U' } },
    P: { type: 'cell-plot', config: { color: { type: 'cell-group', key: 'H' } } },
    Q: { type: 'cell-plot', config: { color: { type: 'obs', key: 'batch' } } }
};

test('without a page nothing is pressed, and nothing fails', () => {
    pressChain('G');
    assert.equal(isPressed('H'), false);
});

test('a press reaches what is made of the pressed one through tables, not what is above or beside it, and ends with the work', () => {
    setReferenceHost({ ids: () => Object.keys(PANELS), panel: (id) => PANELS[id] || null });
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const end = beginWork('new values');
        pressChain('G');
        assert.deepEqual(Object.keys(PANELS).filter(isPressed), ['U', 'H', 'P']);
        assert.equal(isPressed('axis:P#boxes'), true, 'the axis of a plot is that plot');
        assert.equal(isPressed('table-cells:U'), true, 'the cells of a table are that table');
        mock.timers.tick(60000);
        assert.equal(isPressed('H'), true, 'while the work goes on, however long');
        end();
        mock.timers.tick(500);
        const next = beginWork('the next of the chain');
        notifySettle();
        mock.timers.tick(60000);
        assert.equal(isPressed('H'), true, 'a short pause between two of the chain is not the end');
        next();
        mock.timers.tick(1000);
        assert.equal(isPressed('H'), false, 'a later edit waits for a press of its own');
    } finally {
        mock.timers.reset();
    }
});

test('a press that has nothing to do is over as well', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        pressChain('G');
        mock.timers.tick(1000);
        assert.equal(isPressed('H'), false);
    } finally {
        mock.timers.reset();
    }
});
