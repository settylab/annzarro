/**
 * The phases of a hold on the X of a panel (panels-groups-083.md 2.2, slice X2) and the sentence of a panel in use.
 *
 * Run:  node --test annzarro/tests/js/hold-menu.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { holdPhase, HOLD_SHOW_MS, HOLD_MS, HOLD_SLOP_PX } = await import('../../../static/js/ui/hold-menu.js');
const { usedByCountText } = await import('../../../static/js/utils/panel-users.js');

test('the constants are the design', () => assert.deepEqual([HOLD_SHOW_MS, HOLD_MS, HOLD_SLOP_PX], [150, 600, 8]));

test('a press is a click before 150 ms, a cue to 599, the menu from 600; moved over 8 px it is cancelled', () => {
    assert.equal(holdPhase(0, 0), 'click');
    assert.equal(holdPhase(149, 0), 'click');
    assert.equal(holdPhase(150, 0), 'cue');
    assert.equal(holdPhase(599, 0), 'cue');
    assert.equal(holdPhase(600, 0), 'open');
    assert.equal(holdPhase(100, 8), 'click', '8 px is still the same place');
    assert.equal(holdPhase(100, 9), 'cancel');
    assert.equal(holdPhase(700, 9), 'cancel');
});

test('the second line of Close and delete for a panel in use', () => {
    assert.equal(usedByCountText([{ id: 'cell-plot-1', kind: 'cell-plot' }]), '1 plot uses it');
    assert.equal(usedByCountText([{ id: 'cell-plot-1', kind: 'cell-plot' }, { id: 'cell-plot-2', kind: 'cell-plot' }, { id: 'cell-table-1', kind: 'cell-table' }]), '2 plots and 1 table use it');
});
