/**
 * Box and Violin in the Cell-Gene configuration (slice A3): the registry rows, `boxes` and `box` cleaned and kept through a mode
 * round trip, a link without `boxes` is Gene over groups, Color is called Value, no Size is read and no height drawn in the two
 * modes, and the panel summary names the arrangement.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-box-config.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const M = await import('../../../static/js/utils/cell-gene-model.js');
const { normalizeCellGene, heightOf } = await import('../../../static/js/panels/cell-gene/sections.js');
const { summarizeCellGene } = await import('../../../static/js/panels/summaries/cell-gene.js');

const norm = (raw) => normalizeCellGene({ version: 1, ...raw });

test('Box and Violin are registry rows that draw Color only and call it Value', () => {
    for (const mode of ['box', 'violin', 'swarm']) {
        assert.equal(M.modeShowsChannel(mode, 'color'), true);
        assert.equal(M.modeShowsChannel(mode, 'size'), false, 'no Size row');
        assert.equal(M.channelLabelOf(mode, 'color', 'Color'), 'Value');
        assert.equal(M.isDistributionMode(mode), true);
    }
    assert.equal(M.channelLabelOf('dots', 'color', 'Color'), 'Color');
    assert.equal(M.isDistributionMode('heatmap'), false);
    assert.deepEqual(M.BOX_ARRANGEMENTS.map((a) => a.value), ['gene_groups', 'group_genes', 'gene_cells', 'group_cells']);
    assert.equal(M.DEFAULT_BOXES, 'gene_groups');
});

test('mode box and violin are kept; an unknown mode falls back to dots with a problem line', () => {
    assert.equal(norm({ mode: 'box' }).config.mode, 'box');
    assert.equal(norm({ mode: 'violin' }).config.mode, 'violin');
    const bad = norm({ mode: 'ridge' });
    assert.equal(bad.config.mode, 'dots');
    assert.deepEqual(bad.problems, ['mode "ridge" is not dots, heatmap, box or violin, dots used']);
});

test('a link without boxes is Gene over groups, and the default is stored as nothing', () => {
    const none = norm({ mode: 'box' });
    assert.equal('boxes' in none.config, false);
    assert.equal(norm({ mode: 'box', boxes: 'gene_groups' }).config.boxes, undefined);
    assert.equal(norm({ mode: 'box', boxes: 'gene_cells' }).config.boxes, 'gene_cells');
    assert.equal(norm({ mode: 'box', boxes: 'group_genes' }).config.boxes, 'group_genes');
    const bad = norm({ mode: 'box', boxes: 'cells' });
    assert.equal('boxes' in bad.config, false);
    assert.equal(bad.problems.length, 1);
});

test('boxes and box survive a round trip through Dots and Heatmap', () => {
    const held = { boxes: 'group_genes', box: { whiskers: 'range', width: 0.5, color: '#112233', inner: false } };
    for (const mode of ['dots', 'heatmap', 'box', 'violin']) {
        const r = norm({ mode, ...held });
        assert.deepEqual([r.config.boxes, r.config.box], [held.boxes, held.box], mode);
        assert.deepEqual(r.problems, []);
    }
    const again = norm(norm({ mode: 'box', ...held }).config);
    assert.deepEqual(again.config.box, held.box, 'normalizing twice changes nothing');
});

test('box keeps only what is off its default and drops what is not allowed, with a problem line', () => {
    assert.equal('box' in norm({ mode: 'box', box: { whiskers: 'tukey', points: 'outliers', width: 0.7, opacity: 0.5, inner: true } }).config, false);
    const r = norm({ mode: 'box', box: { whiskers: 'wide', points: 'some', width: 5, opacity: -1, color: 'no no', inner: 'yes', extra: 1 } });
    assert.equal('box' in r.config, false);
    assert.equal(r.problems.length, 6);
    assert.deepEqual(norm({ mode: 'box', box: { points: 'all', opacity: 0.25 } }).config.box, { points: 'all', opacity: 0.25 });
    assert.equal(norm({ mode: 'box', box: 'wide' }).problems.length, 1);
});

test("a Violin's points have a key of their own: all is kept, none is the default, anything else is dropped", () => {
    assert.deepEqual(norm({ mode: 'violin', box: { violinPoints: 'all', points: 'none' } }).config.box, { points: 'none', violinPoints: 'all' });
    assert.equal('box' in norm({ mode: 'violin', box: { violinPoints: 'none' } }).config, false);
    const r = norm({ mode: 'violin', box: { violinPoints: 'outliers' } });
    assert.deepEqual(['box' in r.config, r.problems.length], [false, 1]);
});

test('no height is read or drawn in Box and Violin, whatever a stored 3D says', () => {
    const config = { view: '3d', height: { stat: 'sum', layer: 'X' } };
    assert.equal(heightOf(norm({ mode: 'dots', ...config }).config).stat, 'sum');
    assert.equal(heightOf(norm({ mode: 'box', ...config }).config), null);
    assert.equal(heightOf(norm({ mode: 'violin', ...config }).config), null);
    assert.equal(norm({ mode: 'box', ...config }).config.view, '3d', 'kept');
});

test('the panel summary names the arrangement', () => {
    const text = (c) => summarizeCellGene({ ...c, sections: [{ source: 'a' }, { source: 'b' }], cellAxis: { type: 'obs', key: 'cell_type' } }, { titleOf: () => 'x', sources: {} }).short;
    assert.equal(text({ mode: 'dots' }).startsWith('Dots'), true);
    assert.match(text({ mode: 'box' }), /^Box · one per gene, over groups · 2 sections/);
    assert.match(text({ mode: 'violin', boxes: 'group_genes' }), /^Violin · one per group · 2 sections/);
    assert.match(text({ mode: 'box', boxes: 'gene_cells' }), /^Box · one per gene, over cells/);
});

test('box.mean is kept when true, and left out when false (the default) or not allowed', () => {
    assert.deepEqual(norm({ mode: 'box', box: { mean: true } }).config.box, { mean: true });
    assert.equal('box' in norm({ mode: 'box', box: { mean: false } }).config, false);
    const r = norm({ mode: 'box', box: { mean: 'yes' } });
    assert.equal('box' in r.config, false);
    assert.equal(r.problems.length, 1);
    // the Box extras of Values travel as they are written: a number and a switch
    const v = norm({ mode: 'box', valueRef: 0, printMedians: true }).config;
    assert.equal(v.valueRef, 0);
    assert.equal(v.printMedians, true);
    assert.deepEqual(norm(v).config.valueRef, 0);
});

// ---- the reference line's on/off (design 0.9.1 amendment 2026-12-10, A3)

test('valueRefOff is kept only as true and only beside a value; a link with a value alone is on', async () => {
    const { normalizeCellGene } = await import('../../../static/js/panels/cell-gene/sections.js');
    const { refLineOf } = await import('../../../static/js/panels/cell-gene/box-config.js');
    const norm = (raw) => normalizeCellGene({ version: 1, mode: 'box', ...raw }).config;
    assert.deepEqual([norm({ valueRef: 0.5 }).valueRef, 'valueRefOff' in norm({ valueRef: 0.5 })], [0.5, false], 'every link from before has a line, on');
    assert.equal(refLineOf(norm({ valueRef: 0.5 })), 0.5);
    const off = norm({ valueRef: 0.5, valueRefOff: true });
    assert.deepEqual([off.valueRef, off.valueRefOff], [0.5, true], 'off, value kept');
    assert.equal(refLineOf(off), undefined, 'the figure draws no line');
    assert.equal('valueRefOff' in norm({}), false, 'neither: off, no value');
    assert.equal('valueRefOff' in norm({ valueRefOff: true }), false, 'a flag with no value is dropped');
    assert.equal('valueRefOff' in norm({ valueRef: 'x', valueRefOff: true }), false);
    for (const bad of [false, 1, 'true', null]) {
        const c = norm({ valueRef: 0.5, valueRefOff: bad });
        assert.equal('valueRefOff' in c, false, `${JSON.stringify(bad)} is dropped, the line is on`);
        assert.equal(refLineOf(c), 0.5);
    }
});

test('the tick box patches: unticking keeps the value, ticking removes the flag or starts at the resting place', async () => {
    const { refTickPatch } = await import('../../../static/js/panels/cell-gene/box-config.js');
    assert.deepEqual(refTickPatch(false, 0.5, 0), { patch: { valueRefOff: true }, label: 'off' });
    assert.deepEqual(refTickPatch(true, 0.5, 0), { patch: { valueRefOff: undefined }, label: 'on' }, 'the kept value comes back');
    assert.deepEqual(refTickPatch(true, null, 0), { patch: { valueRef: 0, valueRefOff: undefined }, label: 'on' }, 'no value: the resting place, 0 when the axis has it');
    assert.deepEqual(refTickPatch(true, null, 12.5), { patch: { valueRef: 12.5, valueRefOff: undefined }, label: 'on' }, 'else mid-axis');
    assert.equal(refTickPatch(true, null, null), null, 'nothing to draw it on');
    assert.equal(refTickPatch(false, null, 0), null, 'nothing to turn off');
});
