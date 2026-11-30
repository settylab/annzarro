/**
 * No dead control (plot unification M0, design 2.5): every field the Plot Options pop-over would show for a plot, set to
 * a value of its own, changes the figure. For each kind, mode and view (a GROUP of cases, helpers/plot-figures.mjs),
 * every field of `fieldsOf(kind)` whose `when` is true (or absent) and whose `disabledOf` is empty is stored with a
 * non-default value, the figure is built with the real builders and `applyPlotStyle`, and it must differ from the default
 * figure of the same data. A field is DEAD in a group when it changes none of the group's data variants (the ones with a
 * legend are where the legend fields have something to act on). Export fields are exempt: they act on the export.
 *
 * `DEAD` lists every dead field with the design's row (plot-options-unify-082.md 1.3 and 1.5; 'measured' = found by M0,
 * not in the design's inventory). The test fails both ways: a dead field that is not listed, and a listed one that acts.
 * The list only shrinks: a phase that makes a field act removes its line; a line is never added to quiet the test.
 *
 * Run:  node --test annzarro/tests/js/no-dead-control.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { CASES, fieldsOf, shows, shownFields, figureOf, serialize, patchOf, altValue, NEEDS } from './helpers/plot-figures.mjs';


/** [group, field ids, row]: the dead fields of a group, with the row of the design that says so. Empty since M3: a control that cannot act is disabled with its sentence. */
const DEAD_ROWS = [];
const MEASURED_ROWS = [];

const DEAD = [...DEAD_ROWS, ...MEASURED_ROWS].flatMap(([group, fields, row]) => fields.map((field) => ({ group, field, row })));

const groups = [...new Set(CASES.map((c) => c.group))];

/** Whether storing `field` at a non-default value changes the figure of `c`. The fields it needs are stored on both sides. */
function acts(c, field) {
    const needs = NEEDS[field.id] || {};
    const withNeeds = patchOf(c.kind, needs, c.base);
    const reference = serialize(figureOf(c, withNeeds));
    const probe = serialize(figureOf(c, patchOf(c.kind, { [field.id]: altValue(field, c.kind, withNeeds) }, withNeeds)));
    return probe !== reference;
}

/**
 * The ids of the dead fields of a group: shown (and not disabled) in some case of the group and acting in none of the cases it is
 * shown in. A field that is off in every case (disabled with its sentence, or hidden) is not dead.
 */
function measure(group) {
    const cases = CASES.filter((c) => c.group === group);
    const out = [];
    for (const field of fieldsOf(cases[0].kind).filter((f) => f.section !== 'export')) {
        const where = cases.filter((c) => shows(c, field));
        if (where.length && !where.some((c) => acts(c, field))) out.push(field.id);
    }
    return out;
}

for (const group of groups) {
    test(`${group}: every control shown changes the figure, but the ones listed as dead`, () => {
        const listed = DEAD.filter((d) => d.group === group).map((d) => d.field).sort();
        const dead = measure(group).sort();
        const unlisted = dead.filter((f) => !listed.includes(f));
        const acting = listed.filter((f) => !dead.includes(f));
        assert.deepEqual(unlisted, [], `${group}: dead controls that are not in DEAD (make them act, or hide them with a reason): ${unlisted.join(', ')}`);
        assert.deepEqual(acting, [], `${group}: listed in DEAD but they act now (remove the lines): ${acting.join(', ')}`);
    });
}

test('the figures are deterministic: two builds of the default figure are the same', () => {
    for (const c of CASES) assert.equal(serialize(figureOf(c)), serialize(figureOf(c)), c.id);
});

test('every DEAD line names a group of the cases and a field the group shows', () => {
    for (const d of DEAD) {
        assert.ok(groups.includes(d.group), `unknown group ${d.group}`);
        const shown = CASES.filter((c) => c.group === d.group).flatMap((c) => shownFields(c).map((f) => f.id));
        assert.ok(shown.includes(d.field), `${d.group}: ${d.field} is not shown there`);
    }
});
