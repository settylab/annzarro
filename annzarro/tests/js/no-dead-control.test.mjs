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
import { CASES, shownFields, figureOf, serialize, patchOf, altValue, NEEDS } from './helpers/plot-figures.mjs';

const AXES_2D = ['grid', 'gridColor', 'gridWidth', 'axisLines', 'axisColor', 'axisWidth', 'tickMarks', 'axisTitles', 'tickLabels', 'zeroLines', 'tickCount'];
const LEGEND = ['showLegend', 'legendPosition', 'legendSpace', 'legendTitle', 'legendColumnGap', 'legendColumns', 'legendMax'];

const NO_LEGEND = 'measured: the mode draws no legend, so the legend fields have nothing to act on';
const GRID_3D = AXES_2D.filter((f) => f !== 'gridColor');
const SCENE_AXES_CG = ['grid', 'gridWidth', 'axisLines', 'axisColor', 'axisWidth', 'tickMarks'];
const ONLY_COLOR_BAR = 'measured: 3D draws bars and the color bar only (no dots, brackets, strips, totals; the size legend controls are off with Not drawn in 3D)';

/** [group, field ids, row]: the dead fields of a group, with the row of the design that says so (or 'measured' by M0). */
const DEAD_ROWS = [
    // Count Plot 3D: ten Axes fields and six legend fields do nothing (1.3, rows 30-39 and 47); Grid color works (it travels through styleTheme)
    ['cell-count:heatmap:3d', GRID_3D, '30-39'],
    ['cell-count:heatmap:3d', LEGEND.filter((f) => f !== 'showLegend'), '47'],
    ['cell-count:hist2d:3d', GRID_3D, '30-39'],
    ['cell-count:hist2d:3d', LEGEND, NO_LEGEND],
    ['cell-count:bar:3d', GRID_3D, '30-39'],
    ['cell-count:bar:3d', LEGEND, NO_LEGEND],
    // Cell-Gene Plot 3D: six Axes fields and the legend space (1.3, rows 32-37)
    ['cell-gene:dots:3d', SCENE_AXES_CG, '32-37'],
    ['cell-gene:heatmap:3d', SCENE_AXES_CG, '32-37'],
    ['cell-gene:dots:3d', ['legendSpace'], '1.3'],
    ['cell-gene:heatmap:3d', ['legendSpace'], '1.3'],
    // Count pie: every Axes field (a pie has no axes; row 48)
    ['cell-count:pie:2d', AXES_2D, '48'],
    // Count heatmap: both axes are categories, one tick per level (1.3)
    ['cell-count:heatmap:2d', ['tickCount'], '1.3']
];

// What M0 measured that the design had not (Venn, UpSet and the modes with no legend were read, not probed)
const MEASURED_ROWS = [
    ['cell-count:hist2d:2d', LEGEND, NO_LEGEND],
    ['cell-count:venn:2d', LEGEND, NO_LEGEND],
    ['cell-count:venn:2d', ['grid', 'axisTitles', 'tickLabels', 'zeroLines'], 'measured: a Venn has hidden axes (draw-sets.js:103)'],
    ['cell-count:upset:2d', LEGEND, NO_LEGEND],
    ['cell-gene:dots:3d', ['legendColumns', 'legendMax', 'outlineColor', 'outlineWidth', 'dotOpacity', 'dotScale', 'dotSmallest', 'sectionTitles',
        'strips', 'totals', 'colorStrips'], ONLY_COLOR_BAR],
    ['cell-gene:heatmap:3d', ['legendColumns', 'legendMax', 'sectionTitles', 'strips', 'totals', 'colorStrips'], ONLY_COLOR_BAR]
];

const DEAD = [...DEAD_ROWS, ...MEASURED_ROWS].flatMap(([group, fields, row]) => fields.map((field) => ({ group, field, row })));

const groups = [...new Set(CASES.map((c) => c.group))];

/** Whether storing `field` at a non-default value changes the figure of `c`. The fields it needs are stored on both sides. */
function acts(c, field) {
    const needs = NEEDS[field.id] || {};
    const reference = serialize(figureOf(c, patchOf(c.kind, needs)));
    const probe = serialize(figureOf(c, patchOf(c.kind, { ...needs, [field.id]: altValue(field, c.kind) })));
    return probe !== reference;
}

/** The ids of the dead fields of a group, from the figures. */
function measure(group) {
    const cases = CASES.filter((c) => c.group === group);
    const out = [];
    for (const field of shownFields(cases[0])) {
        if (!cases.some((c) => acts(c, field))) out.push(field.id);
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
        const shown = shownFields(CASES.find((c) => c.group === d.group)).map((f) => f.id);
        assert.ok(shown.includes(d.field), `${d.group}: ${d.field} is not shown there`);
    }
});
