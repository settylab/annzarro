/**
 * No dead control (plot unification M0, design 2.5): in EVERY case (a kind, a mode, a view and its data, helpers/plot-figures.mjs),
 * every field the Plot Options pop-over shows and leaves enabled (its `when` is true or absent and `disabledOf` is empty) is
 * stored with a non-default value, the figure is built with the real builders and `applyPlotStyle`, and it must differ from the
 * default figure of the same case. A control that cannot act in a case is disabled there with its reason, or hidden: it may
 * not be shown and enabled where it does nothing, even if it acts in another view or on other data. A case that has data a
 * control needs (a Color by, strips) says so in its configuration (Color strips: none, a split), so the rule sees it.
 * Export fields are exempt: they act on the export.
 *
 * `DEAD` lists a case's dead fields with the design's row; it is empty since M3 and only shrinks (a line is never added to
 * quiet the test). The test fails both ways: a dead field that is not listed, and a listed one that acts.
 *
 * Run:  node --test annzarro/tests/js/no-dead-control.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { CASES, PRESET_CASES, shownFields, figureOf, serialize, patchOf, altValue, NEEDS } from './helpers/plot-figures.mjs';


/** [case id, field ids, row]: the dead fields of a case, with the row of the design that says so. Empty since M3: a control that cannot act is disabled with its sentence. */
const DEAD_ROWS = [];
const MEASURED_ROWS = [];

const DEAD = [...DEAD_ROWS, ...MEASURED_ROWS].flatMap(([id, fields, row]) => fields.map((field) => ({ group: id, field, row })));

/** Whether storing `field` at a non-default value changes the figure of `c`. The fields it needs are stored on both sides. */
function acts(c, field) {
    const needs = NEEDS[field.id] || {};
    const withNeeds = patchOf(c.kind, needs, c.base);
    const reference = serialize(c.build(withNeeds));
    const probe = serialize(c.build(patchOf(c.kind, { [field.id]: altValue(field, c.kind, withNeeds, c.env) }, withNeeds)));
    return probe !== reference;
}

/**
 * The ids of the dead fields of a case: every field the pop-over shows for it (its `when` true, not disabled) that leaves the figure
 * as it was. Per case, not per group: a control that is shown and enabled where it does nothing is dead, even when it acts in
 * another view or on other data. A control that cannot act in a case is disabled there with its reason, or hidden.
 */
function measure(c) {
    return shownFields(c).filter((f) => !acts(c, f)).map((f) => f.id);
}

// the cases after a preset (Publication, Bare) too: a preset leaves no state that makes a shown control inert (a Bare plot's Grid, its legend's settings)
for (const c of [...CASES, ...PRESET_CASES]) {
    test(`${c.id}: every control shown and enabled changes the figure, but the ones listed as dead`, () => {
        const listed = DEAD.filter((d) => d.group === c.id).map((d) => d.field).sort();
        const dead = measure(c).sort();
        const unlisted = dead.filter((f) => !listed.includes(f));
        const acting = listed.filter((f) => !dead.includes(f));
        assert.deepEqual(unlisted, [], `${c.id}: dead controls that are not in DEAD (make them act, or disable them with a reason): ${unlisted.join(', ')}`);
        assert.deepEqual(acting, [], `${c.id}: listed in DEAD but they act now (remove the lines): ${acting.join(', ')}`);
    });
}

test('the figures are deterministic: two builds of the default figure are the same', () => {
    for (const c of CASES) assert.equal(serialize(figureOf(c)), serialize(figureOf(c)), c.id);
});

test('every DEAD line names a case and a field the case shows', () => {
    for (const d of DEAD) {
        const c = CASES.find((x) => x.id === d.group);
        assert.ok(c, `unknown case ${d.group}`);
        assert.ok(shownFields(c).map((f) => f.id).includes(d.field), `${d.group}: ${d.field} is not shown there`);
    }
});

test('Tick marks, unticked, switches the ticks off in a 3D plot stored over the cap and drawn flat (and unset leaves them on)', () => {
    const c = CASES.find((x) => x.id === 'cell-gene-heatmap-over-the-cap');
    const field = shownFields(c).find((f) => f.id === 'tickMarks');
    assert.ok(field, 'the box shows Tick marks there');
    const ticksOf = (cfg) => c.build(cfg).layout.xaxis.ticks;
    assert.equal(ticksOf(c.base), undefined, 'unset: the flat fallback keeps the ticks it draws');
    assert.equal(ticksOf(patchOf(c.kind, { tickMarks: false }, c.base)), '', 'unticked: none');
});
