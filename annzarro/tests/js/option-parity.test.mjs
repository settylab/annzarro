/**
 * Option parity (plot unification M0, design 1.5): the Cell Count Plot and the Cell-Gene Plot offer the same control for
 * the same concept.
 *   1. Every pair of fields with the same `concept` has the same id, path, label, type, min, max, step and section.
 *      (A default may differ: Grid lines, Entries at most are justified, rows 8 and 20.)
 *   2. A field one kind has and the other lacks is in `ONLY`, with its row of the design. Rows 1 to 13 are justified by
 *      what the plot is; rows 14 and above are gaps that later phases close (M2: 25-29, M3: 30-39, M4: 21, 40-43,
 *      M7: 44-47). A phase that closes a gap removes its line.
 * The test fails both ways: a difference not listed, and a listed difference that no longer exists. `ONLY` only shrinks.
 *
 * Run:  node --test annzarro/tests/js/option-parity.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { fieldsOf } from './helpers/plot-figures.mjs';

const CC = 'cell-count';
const CG = 'cell-gene';
const ATTRIBUTES = ['id', 'path', 'label', 'type', 'min', 'max', 'step', 'section'];

/** concept -> { has: the kind that has it, row: the design's row(s), why: the reason (justified rows) or the gap } */
const ONLY = Object.freeze({
    // ---- justified by what the plot is (rows 1 to 13)
    outlineColor: { has: CG, row: '1', why: 'only the Cell-Gene Plot draws dots' },
    outlineWidth: { has: CG, row: '1', why: 'dots' },
    dotOpacity: { has: CG, row: '1', why: 'dots' },
    dotScale: { has: CG, row: '1', why: 'dots' },
    dotSmallest: { has: CG, row: '1', why: 'dots' },
    gap: { has: CG, row: '2', why: 'only it has sections' },
    sectionTitles: { has: CG, row: '2', why: 'sections' },
    totals: { has: CG, row: '3', why: 'annotations: cells per group' },
    colorStrips: { has: CG, row: '3', why: 'annotations: color strips' },
    sizeLegend: { has: CG, row: '4', why: 'its legend column has a size legend' },
    strips: { has: CG, row: '4', why: 'its legend column has a strip legend' },
    sizeTitle: { has: CG, row: '4', why: 'the size legend title' },
    legendDotMin: { has: CG, row: '4', why: 'the smallest dot of the size legend; the Count Plot has no size legend' },
    showLegend: { has: CC, row: '10', why: 'the Count Plot has a level legend; the Cell-Gene Plot builds a legend column' },
    legendPosition: { has: CC, row: '10', why: 'level legend' },
    legendTitle: { has: CC, row: '10', why: 'level legend' },
    legendColumnGap: { has: CC, row: '10', why: 'level legend' },
    // the Count Plot's density Cell points (Q3, A5 M7a): the Cell-Gene Plot draws dots, with their own size and opacity (row 1)
    pointSize: { has: CC, row: '14, Q3', why: 'Cell points of a 2D density; the Cell-Gene Plot has dots' },
    pointOpacity: { has: CC, row: '14, Q3', why: 'Cell points' },
    pointFade: { has: CC, row: '14, Q3', why: 'Cell points take the density as their opacity' },
    // ---- the same thing under another name or key, or two views of one (rows 18, 12)
    geneLabels: { has: CG, row: '18', why: 'Q2: one Tick labels switch, Gene labels and Group labels stay in the Cell-Gene Plot' },
    groupLabels: { has: CG, row: '18', why: 'Q2' },
    footprint3d: { has: CC, row: '12, 43', why: 'in dots the footprint is Size (justified); in a heatmap the Cell-Gene Plot lacks it (row 43)' },
    // ---- gaps (rows 25 to 46)
    tickLabels: { has: CC, row: '30', gap: 'Cell-Gene gains Tick labels (all axes; acts in 3D)' },
    axisTitles: { has: CC, row: '31', gap: 'Cell-Gene gains Axis titles (3D)' },
    zeroLines: { has: CC, row: '38', gap: 'Cell-Gene gains Zero lines (3D)' },
    tickCount: { has: CC, row: '39', gap: 'Cell-Gene gains Ticks per axis (3D)' },
    labels3dSide: { has: CG, row: '25', gap: 'Count Plot gains Label side' },
    labels3dJustify: { has: CG, row: '26', gap: 'Count Plot gains Label justification' },
    labels3dRotation: { has: CG, row: '27', gap: 'Count Plot gains Label rotation' },
    labels3dAngle: { has: CG, row: '28', gap: 'Count Plot gains Label angle' },
    labels3dPadding: { has: CG, row: '29', gap: 'Count Plot gains Label padding' },
    lighting3d: { has: CC, row: '40', gap: 'Cell-Gene gains Lighting' },
    axisBox3d: { has: CC, row: '41', gap: 'Cell-Gene gains Axis box' },
    zTitle3d: { has: CC, row: '42', gap: 'Cell-Gene gains Height title' },
    colorBar: { has: CG, row: '45', gap: 'Count Plot gains Color bar on/off' },
    colorTitle: { has: CG, row: '46', gap: 'Count Plot gains Color bar title' }
});

const byConcept = (kind) => new Map(fieldsOf(kind).map((f) => [f.concept, f]));
const cc = byConcept(CC);
const cg = byConcept(CG);

test('a concept both plots offer is the same control: id, path, label, type, min, max, step, section', () => {
    const differ = [];
    for (const [concept, a] of cc) {
        const b = cg.get(concept);
        if (!b) continue;
        for (const attr of ATTRIBUTES) if (JSON.stringify(a[attr]) !== JSON.stringify(b[attr])) differ.push(`${concept}.${attr}: ${CC} ${JSON.stringify(a[attr])} vs ${CG} ${JSON.stringify(b[attr])}`);
    }
    assert.deepEqual(differ, []);
});

test('a control only one plot has is in ONLY, with its row; a listed one that is no longer one-sided is removed', () => {
    const actual = {};
    for (const concept of cc.keys()) if (!cg.has(concept)) actual[concept] = CC;
    for (const concept of cg.keys()) if (!cc.has(concept)) actual[concept] = CG;
    const unlisted = Object.keys(actual).filter((c) => !ONLY[c]);
    assert.deepEqual(unlisted, [], `one-sided controls not in ONLY (add them to both plots, or list them with a row and a reason): ${unlisted.join(', ')}`);
    const gone = Object.keys(ONLY).filter((c) => !actual[c]);
    assert.deepEqual(gone, [], `listed in ONLY but both plots have them now (remove the lines): ${gone.join(', ')}`);
    const wrongSide = Object.keys(ONLY).filter((c) => actual[c] !== ONLY[c].has);
    assert.deepEqual(wrongSide, [], `listed on the wrong plot: ${wrongSide.join(', ')}`);
});

test('every ONLY line has a row and a reason', () => {
    for (const [concept, line] of Object.entries(ONLY)) {
        assert.ok(line.row, `${concept}: a row of design 1.5`);
        assert.ok(line.why || line.gap, `${concept}: why it is justified, or which gap it is`);
    }
});
