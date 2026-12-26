/**
 * The header's ladder (static/js/utils/header-fit.js): the focused cell input tightens, then the Agents button keeps its
 * icon, then the other buttons turn to icons, then the focused gene input tightens, then the buttons take a row of their own. The dataset is the button of the
 * dataset bar, so it is not a step of the header.
 *
 * Drives the REAL fitDatasetHeader against a header whose row width is a model of which steps are on.
 *
 * Run:  node --test annzarro/tests/js/header-fit.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.document = {
    getElementById: () => null,
    createElement: () => ({ getContext: () => ({ measureText: () => ({ width: 0 }) }) })
};

const { STEPS, WRAPPED_CLASS, fitDatasetHeader } = await import('../../../static/js/utils/header-fit.js');

/** A header whose one row is `room` px wide and needs `natural` px less what each step on frees. */
function header({ room, natural, frees }) {
    const classes = new Set(['app-header']);
    const h = {
        style: { setProperty() {} },
        classList: {
            toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)),
            contains: c => classes.has(c)
        },
        querySelector: sel => (sel === '.global-controls > .row' ? row : null)
    };
    const row = {
        clientWidth: room,
        get scrollWidth() {
            if (classes.has(WRAPPED_CLASS)) return room;
            return natural - [...classes].reduce((sum, c) => sum + (frees[c] || 0), 0);
        },
        children: []
    };
    return { h, classes };
}

const steps = classes => STEPS.filter(c => classes.has(c));
const FREES = { 'agents-compact': 45, 'cell-tight': 100, 'actions-compact': 375, 'focus-tight': 100 };

test('the header has four steps before it wraps: the cell box, the Agents label, the button labels, then the gene box', () => {
    assert.deepEqual(STEPS, ['cell-tight', 'agents-compact', 'actions-compact', 'focus-tight']);
});

test('a row short by more than the cell box can give costs the Agents button its label, no other', () => {
    const { h, classes } = header({ room: 1540, natural: 1660, frees: FREES });
    fitDatasetHeader(h);
    assert.deepEqual(steps(classes), ['cell-tight', 'agents-compact']);
});

test('a row that fits keeps every step off', () => {
    const { h, classes } = header({ room: 1762, natural: 1660, frees: FREES });
    fitDatasetHeader(h);
    assert.deepEqual(steps(classes), []);
    assert.ok(!classes.has(WRAPPED_CLASS));
});

test('a row a little short has only the cell box narrowed: the buttons keep their labels', () => {
    const { h, classes } = header({ room: 1600, natural: 1660, frees: FREES });
    fitDatasetHeader(h);
    assert.deepEqual(steps(classes), ['cell-tight']);
});

test('a row shorter still has the labels turned to icons and the gene box left whole', () => {
    const { h, classes } = header({ room: 1300, natural: 1660, frees: FREES });
    fitDatasetHeader(h);
    assert.deepEqual(steps(classes), ['cell-tight', 'agents-compact', 'actions-compact']);
});

test('the gene box gives way only once the buttons are icons', () => {
    const { h, classes } = header({ room: 1100, natural: 1660, frees: FREES });
    fitDatasetHeader(h);
    assert.deepEqual(steps(classes), ['cell-tight', 'agents-compact', 'actions-compact', 'focus-tight']);
    assert.ok(!classes.has(WRAPPED_CLASS));
});

test('a row that still does not fit wraps, with the tight layout kept', () => {
    const { h, classes } = header({ room: 700, natural: 1660, frees: FREES });
    fitDatasetHeader(h);
    assert.ok(classes.has(WRAPPED_CLASS));
    assert.deepEqual(steps(classes), ['cell-tight', 'agents-compact', 'actions-compact', 'focus-tight']);
});
