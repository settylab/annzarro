/**
 * The Axes fields on a 2D axis and on the axes of a 3D scene (plot-utilities/axis-style.js, plot-style.js; plot unification M3).
 * At default values a figure is what its builder drew; a field set to another value reaches the scene.
 *
 * Run:  node --test annzarro/tests/js/axis-style.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { CASES, figureOf, schema, patchOf } from './helpers/plot-figures.mjs';
import { S3, cameraAt } from './helpers/scene-boxes.mjs';

const { axisLook, labelFlags } = await import('../../../static/js/panels/plot-utilities/axis-style.js');
const { applyPlotStyle } = await import('../../../static/js/panels/plot-utilities/plot-style.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');

const WHY = VOCABULARY.plotOptionsWhy;
const caseOf = (id) => CASES.find((c) => c.id === id);
const style = (kind, look = {}, config = {}) => schema.resolveStyle({ ...config, look }, kind);
const scenes = ['cell-count-heatmap-3d', 'cell-count-bar-3d-color', 'cell-gene-dots-3d', 'cell-gene-heatmap-3d'];
const names = (fig, name) => fig.layout.scene.annotations.filter((a) => a.name === name);

// ------------------------------------------------------------------ axisLook, field by field

test('2D: what applyPlotStyle always set on an axis', () => {
    const base = style('cell-count');
    assert.deepEqual(axisLook(base, { kind: 'cell-count', axis: {} }), { gridwidth: 1, showline: false });
    const set = style('cell-count', { grid: false, gridColor: '#aaaaaa', gridWidth: 2, axisLines: true, axisColor: '#ff0000', axisWidth: 3, tickMarks: true,
        axisTitles: false, tickLabels: false, zeroLines: false, tickCount: 5 });
    assert.deepEqual(axisLook(set, { kind: 'cell-count', axis: { title: { text: 'x' } } }), { showgrid: false, gridcolor: '#aaaaaa', gridwidth: 2, showline: true,
        linewidth: 3, linecolor: '#ff0000', ticks: 'outside', tickcolor: '#ff0000', title: { text: '' }, showticklabels: false, zeroline: false, nticks: 5 });
    // an axis with ticks of its own keeps them
    assert.equal(axisLook(set, { kind: 'cell-count', axis: { tickvals: [1] } }).nticks, undefined);
    // the Cell-Gene Plot's category axes: grid on is written (its default is off), Tick labels reach them, the rest is the Count Plot's only
    const gene = style('cell-gene', { tickLabels: false, grid: true });
    assert.deepEqual(axisLook(gene, { kind: 'cell-gene', axis: {} }), { showgrid: true, gridwidth: 1, showline: false, showticklabels: false });
});

test('a scene axis is written only for what differs from the default figure', () => {
    for (const kind of ['cell-count', 'cell-gene']) {
        for (const dim of ['x', 'y', 'z']) assert.deepEqual(axisLook(style(kind, {}, kind === 'cell-gene' ? { view: '3d' } : {}), { kind, scene: true, dim, axis: {} }), {}, `${kind} ${dim}`);
    }
    const set = style('cell-count', { grid: false, gridWidth: 2, axisLines: true, axisColor: '#ff0000', axisWidth: 3, tickMarks: true });
    assert.deepEqual(axisLook(set, { kind: 'cell-count', scene: true, dim: 'x', axis: {} }), { showgrid: false, gridwidth: 2, showline: true, linewidth: 3, linecolor: '#ff0000',
        ticks: 'outside', tickcolor: '#ff0000', zerolinecolor: '#ff0000' });
});

test('the height axis: zero line off; its labels and title are annotations in both panels', () => {
    const count = style('cell-count', { zeroLines: false, tickCount: 7, tickLabels: false, axisTitles: false });
    assert.deepEqual(axisLook(count, { kind: 'cell-count', scene: true, dim: 'z', axis: { title: { text: 'Cells' } } }), { zeroline: false });
    const gene = style('cell-gene', { zeroLines: false, tickCount: 7, tickLabels: false, axisTitles: false }, { view: '3d' });
    assert.deepEqual(axisLook(gene, { kind: 'cell-gene', scene: true, dim: 'z', axis: {} }), { zeroline: false });
    assert.deepEqual(labelFlags(gene), { showLabels: false, showTitle: false });
    assert.deepEqual(labelFlags(style('cell-gene')), { showLabels: true, showTitle: true });
});

// ------------------------------------------------------------------ the figures

test('Tick labels off leaves no category or height label and keeps the titles; Axis titles off the reverse, in both panels', () => {
    for (const id of scenes) {
        const c = caseOf(id);
        const shown = figureOf(c);
        assert.ok(names(shown, 'x label').length && names(shown, 'y label').length, `${id} draws its labels`);
        const noLabels = figureOf(c, patchOf(c.kind, { tickLabels: false }, c.base));
        for (const n of ['x label', 'y label', 'z label']) assert.equal(names(noLabels, n).length, 0, `${id}: ${n} with Tick labels off`);
        assert.ok(names(noLabels, 'x title').length && names(noLabels, 'y title').length, `${id}: the titles stay`);
        const noTitles = figureOf(c, patchOf(c.kind, { axisTitles: false }, c.base));
        for (const n of ['x title', 'y title', 'z title']) assert.equal(names(noTitles, n).length, 0, `${id}: ${n} with Axis titles off`);
        assert.equal(names(noTitles, 'x label').length, names(shown, 'x label').length, `${id}: the labels stay`);
        // the camera watcher re-places them for any camera, still hidden
        assert.equal(S3.sceneLabels(noLabels.labels3d, cameraAt(135, 30)).filter((a) => / label$/.test(a.name)).length, 0);
    }
});

test('Grid lines off: showgrid false on the three scene axes; a Cell-Gene config without look.grid has no 2D grid and a 3D grid', () => {
    for (const id of scenes) {
        const c = caseOf(id);
        const off = figureOf(c, patchOf(c.kind, { grid: false }, c.base));
        for (const a of ['xaxis', 'yaxis', 'zaxis']) assert.equal(off.layout.scene[a].showgrid, false, `${id} ${a}`);
        // not off: whatever the builder drew
        assert.notEqual(figureOf(c).layout.scene.xaxis.showgrid, false, id);
    }
    const dots = caseOf('cell-gene-dots');
    assert.equal(figureOf(dots).layout.xaxis.showgrid, false, 'no 2D grid');
    assert.equal(figureOf(caseOf('cell-gene-dots-3d')).layout.scene.xaxis.showgrid, undefined, 'the 3D grid is the builder\'s (on)');
    const gene = schema.fieldOf('cell-gene', 'grid');
    assert.equal(schema.defaultOf(gene, 'cell-gene', {}), false);
    assert.equal(schema.defaultOf(gene, 'cell-gene', { view: '3d' }), true);
    // a stored value holds in both views
    assert.equal(schema.readField({ look: { grid: true } }, gene, 'cell-gene'), true);
    assert.equal(schema.readField({ look: { grid: false }, view: '3d' }, gene, 'cell-gene'), false);
    assert.equal(schema.isSet({ view: '3d' }, gene, 'cell-gene'), false);
});

test('the Publication preset in 3D sets axis lines (width 1.5), as it does in 2D', () => {
    for (const id of scenes) {
        const c = caseOf(id);
        const config = schema.applyPreset(c.base, 'publication', c.kind);
        const fig = figureOf(c, config);
        assert.equal(fig.layout.scene.xaxis.showline, true, id);
        assert.equal(fig.layout.scene.xaxis.linewidth, 1.5, id);
        assert.equal(fig.layout.scene.zaxis.linewidth, 1.5, id);
    }
});

test('Ticks per axis: the height axis; Cell-Gene round ticks about that many', () => {
    // both panels draw the height axis the same way (M4): round ticks, about that many
    for (const id of ['cell-count-heatmap-3d', 'cell-gene-dots-3d']) {
        const c = caseOf(id);
        const ticks = (n) => figureOf(c, patchOf(c.kind, { tickCount: n }, c.base)).layout.scene.zaxis.tickvals.length;
        assert.ok(ticks(12) > ticks(2), id);
    }
});

test('Zero lines off: the height axis has no zero line', () => {
    for (const id of scenes) {
        const c = caseOf(id);
        assert.equal(figureOf(c, patchOf(c.kind, { zeroLines: false }, c.base)).layout.scene.zaxis.zeroline, false, id);
    }
});

test('the modebar follows the text color drawn, in 2D and 3D, in both panels', () => {
    for (const c of CASES) {
        const fig = figureOf(c);
        assert.equal(fig.layout.modebar.activecolor, fig.layout.font.color, c.id);
        const pinned = figureOf(c, patchOf(c.kind, { textColor: '#ff0000' }, c.base));
        assert.equal(pinned.layout.modebar.activecolor, '#ff0000', c.id);
    }
});

test('applyPlotStyle has no 3D exclusion: it styles a scene it is given', () => {
    const fig = { data: [], layout: { font: { color: '#000' }, scene: { xaxis: {}, yaxis: {}, zaxis: {}, camera: S3.DEFAULT_CAMERA } } };
    applyPlotStyle(fig, style('cell-gene', { axisLines: true, grid: false }, { view: '3d' }), 'cell-gene');
    assert.equal(fig.layout.scene.zaxis.showline, true);
    assert.equal(fig.layout.scene.xaxis.showgrid, false);
});

// ------------------------------------------------------------------ a control that cannot act says why

const disabled = (kind, id, config) => schema.disabledOf(schema.fieldOf(kind, id), config, { kind });
const AXES = ['grid', 'gridColor', 'gridWidth', 'axisLines', 'axisColor', 'axisWidth', 'tickMarks', 'axisTitles', 'tickLabels', 'zeroLines', 'tickCount'];
const LEGEND = ['showLegend', 'legendPosition', 'legendSpace', 'legendTitle', 'legendColumnGap', 'legendColumns', 'legendMax'];
const split = { source: { type: 'obs', key: 'b' } };

test(`"${WHY.noAxes}": every Axes field of a Count pie and a Venn, and no other plot's`, () => {
    for (const mode of ['pie', 'venn']) for (const id of AXES) assert.equal(disabled('cell-count', id, { mode }), WHY.noAxes, `${mode} ${id}`);
    for (const mode of ['bar', 'histogram', 'hist2d', 'density', 'density2d', 'upset']) for (const id of AXES) assert.equal(disabled('cell-count', id, { mode }), '', `${mode} ${id}`);
    assert.equal(disabled('cell-count', 'tickCount', { mode: 'heatmap' }), WHY.categoryTicks);
    assert.equal(disabled('cell-count', 'tickCount', { mode: 'heatmap', view: '3d' }), '', 'the height axis has ticks');
});

test(`"${WHY.noLegend}": the Count Plot's legend fields where no level legend is drawn, and only there`, () => {
    const drawn = [{ mode: 'bar', split }, { mode: 'histogram', split }, { mode: 'hist2d', split }, { mode: 'density', split }, { mode: 'pie' },
        { mode: 'heatmap', value: { kind: 'top_level' } }, { mode: 'heatmap', value: { kind: 'top_level' }, view: '3d' }];
    const none = [{ mode: 'bar' }, { mode: 'histogram' }, { mode: 'hist2d' }, { mode: 'heatmap' }, { mode: 'venn' }, { mode: 'upset' },
        { mode: 'bar', split, view: '3d' }, { mode: 'hist2d', view: '3d' }];
    for (const c of drawn) assert.equal(disabled('cell-count', 'showLegend', c), '', JSON.stringify(c));
    for (const c of none) for (const id of LEGEND) assert.equal(disabled('cell-count', id, c), WHY.noLegend, `${JSON.stringify(c)} ${id}`);
});

test(`"${WHY.notIn3d}": what 3D does not draw, in both panels; on in 2D`, () => {
    for (const id of LEGEND.filter((f) => f !== 'showLegend')) {
        assert.equal(disabled('cell-count', id, { mode: 'heatmap', value: { kind: 'top_level' }, view: '3d' }), WHY.notIn3d, id);
        assert.equal(disabled('cell-count', id, { mode: 'bar', split }), '', `${id} in 2D`);
    }
    const gene = ['legendSpace', 'legendColumns', 'legendMax', 'sectionTitles', 'strips', 'totals', 'colorStrips', 'outlineColor', 'outlineWidth', 'dotOpacity',
        'dotScale', 'dotSmallest', 'sizeLegend', 'sizeTitle'];
    for (const id of gene) {
        assert.equal(disabled('cell-gene', id, { mode: 'dots', view: '3d' }), WHY.notIn3d, id);
        assert.equal(disabled('cell-gene', id, { mode: 'dots' }), '', `${id} in 2D`);
    }
    // what 3D does draw stays on: the color bar and its title, the gene and group labels, the gap between sections
    for (const id of ['colorBar', 'colorTitle', 'geneLabels', 'groupLabels', 'gap', 'grid', 'tickLabels']) assert.equal(disabled('cell-gene', id, { mode: 'dots', view: '3d' }), '', id);
});

test('a disabled field keeps its stored value', () => {
    const field = schema.fieldOf('cell-count', 'axisLines');
    const config = { mode: 'pie', look: { axisLines: true } };
    assert.equal(disabled('cell-count', 'axisLines', config), WHY.noAxes);
    assert.equal(schema.readField(config, field, 'cell-count'), true);
});

// ------------------------------------------------------------------ the controls follow the view that is drawn, not the stored one

test('a stored 3D drawn in 2D over the bar cap: the controls that act in 2D are on, the 3D-only ones are off (they follow what the panel drew)', () => {
    const stored = { mode: 'dots', view: '3d' };
    const drawn2d = { kind: 'cell-gene', drawn3d: false };
    const drawn3d = { kind: 'cell-gene', drawn3d: true };
    const off = (id, env, config = stored) => schema.disabledOf(schema.fieldOf('cell-gene', id), config, env);
    const hidden = (id, env, config = stored) => !schema.fieldOf('cell-gene', id).when(config, 'cell-gene', env);
    // what the 3D bars do not draw is drawn in 2D: on there, off in a scene
    for (const id of ['outlineColor', 'outlineWidth', 'dotOpacity', 'dotScale', 'dotSmallest', 'sizeLegend', 'sizeTitle', 'sectionTitles', 'totals', 'colorStrips', 'legendSpace']) {
        assert.equal(off(id, drawn2d), '', `${id} over the cap`);
        assert.equal(off(id, drawn3d), WHY.notIn3d, `${id} in a scene`);
    }
    // the 3D-only controls are hidden when 2D is drawn
    for (const id of ['axisTitles', 'zeroLines', 'tickCount']) {
        assert.equal(hidden(id, drawn2d), true, `${id} over the cap`);
        assert.equal(hidden(id, drawn3d), false, `${id} in a scene`);
    }
    // before anything is drawn the stored view says
    assert.equal(off('totals', { kind: 'cell-gene' }), WHY.notIn3d);
    // the Count Plot the same: its legend fields are on in 2D, off in a scene
    const count = { mode: 'heatmap', value: { kind: 'top_level' }, view: '3d' };
    assert.equal(schema.disabledOf(schema.fieldOf('cell-count', 'legendColumns'), count, { kind: 'cell-count', drawn3d: false }), '');
    assert.equal(schema.disabledOf(schema.fieldOf('cell-count', 'legendColumns'), count, { kind: 'cell-count', drawn3d: true }), WHY.notIn3d);
});

test('the strip legend controls say "There is no strip legend.", only when it is the strip legend that is missing', () => {
    assert.equal(WHY.noStripLegend, 'There is no strip legend.');
    // Columns lays out the size legend's dots too (operator, 2026-12-02), so in dots it stays on without strips; Entries, at most is the strip legend's alone
    for (const id of ['strips', 'legendMax']) {
        assert.equal(disabled('cell-gene', id, { mode: 'dots', colorStrips: 'none' }), WHY.noStripLegend, id);
    }
    assert.equal(disabled('cell-gene', 'legendMax', { mode: 'dots', legend: { strips: false } }), WHY.noStripLegend);
    assert.equal(disabled('cell-gene', 'legendColumns', { mode: 'dots', colorStrips: 'none' }), '', 'the size legend uses the columns');
    assert.equal(disabled('cell-gene', 'legendColumns', { mode: 'dots', legend: { strips: false } }), '');
    assert.equal(disabled('cell-gene', 'legendColumns', { mode: 'dots', colorStrips: 'none', legend: { sizeLegend: false } }), WHY.noStripLegend, 'neither legend is drawn');
    assert.equal(disabled('cell-gene', 'legendColumns', { mode: 'heatmap', colorStrips: 'none' }), WHY.noStripLegend, 'a heatmap has no size legend');
    // the Strip legend switch itself stays on while the strips are drawn, and the size legend's and color bar's switches stay on without strips
    assert.equal(disabled('cell-gene', 'strips', { mode: 'dots', legend: { strips: false } }), '');
    for (const id of ['sizeLegend', 'colorBar', 'legendSpace']) assert.equal(disabled('cell-gene', id, { mode: 'dots', colorStrips: 'none' }), '', id);
});

test('after Bare, the settings of a part of the legend that is off say so and keep their values', () => {
    const WHYS = VOCABULARY.plotOptionsWhy;
    const bare = (kind, base) => schema.applyPreset(base, 'bare', kind);
    const count = bare('cell-count', { mode: 'bar', split });
    for (const id of ['legendPosition', 'legendSpace', 'legendTitle', 'legendColumnGap', 'legendColumns', 'legendMax']) {
        assert.equal(schema.disabledOf(schema.fieldOf('cell-count', id), count, { kind: 'cell-count' }), WHYS.legendOff, id);
    }
    assert.equal(schema.disabledOf(schema.fieldOf('cell-count', 'showLegend'), count, { kind: 'cell-count' }), '', 'the switch itself stays on');
    const gene = bare('cell-gene', { mode: 'dots' });
    const off = (id) => schema.disabledOf(schema.fieldOf('cell-gene', id), gene, { kind: 'cell-gene' });
    assert.equal(off('colorTitle'), WHYS.noColorBar);
    assert.equal(off('sizeTitle'), WHYS.noSizeLegend);
    assert.equal(off('legendDotMin'), WHYS.noSizeLegend);
    assert.equal(off('legendSpace'), WHYS.noLegend);
    // one part on again: its own settings, and the column's space, are on
    const colorBarOn = { ...gene, legend: { ...gene.legend, colorBar: true } };
    assert.equal(schema.disabledOf(schema.fieldOf('cell-gene', 'colorTitle'), colorBarOn, { kind: 'cell-gene' }), '');
    assert.equal(schema.disabledOf(schema.fieldOf('cell-gene', 'legendSpace'), colorBarOn, { kind: 'cell-gene' }), '');
});
