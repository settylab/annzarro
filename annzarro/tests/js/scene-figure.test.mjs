/**
 * One scene figure for both panels (utils/scene-3d.js `sceneFigure`) and the 3D section of Plot Options (plot unification M4): the
 * Cell-Gene Plot gains Lighting, Axis box, Height title and Bar footprint (heatmap); the Count Plot's height axis, colour bar and
 * background are the Cell-Gene Plot's.
 *
 * Run:  node --test annzarro/tests/js/scene-figure.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { CASES, figureOf, patchOf, schema } from './helpers/plot-figures.mjs';

const caseOf = (id) => CASES.find((c) => c.id === id);
const withLook = (c, values) => figureOf(c, patchOf(c.kind, values, c.base));
const meshes = (fig) => fig.data.filter((t) => t.type === 'mesh3d');
const names = (fig, name) => fig.layout.scene.annotations.filter((a) => a.name === name);
const FLAT = { ambient: 1, diffuse: 0, specular: 0, roughness: 1, fresnel: 0 };
const GENE = ['cell-gene-dots-3d', 'cell-gene-heatmap-3d'];
const COUNT = ['cell-count-heatmap-3d', 'cell-count-hist2d-3d', 'cell-count-bar-3d-color'];

test('Lighting off: the bars have the flat lighting, in both panels; on, the bars have the shaded one', () => {
    for (const id of [...GENE, ...COUNT]) {
        const c = caseOf(id);
        assert.deepEqual(meshes(withLook(c, { lighting3d: false }))[0].lighting, FLAT, id);
        assert.notDeepEqual(meshes(figureOf(c))[0].lighting, FLAT, id);
    }
});

test('Axis box off: no grid, line, zero line or pane on any of the three axes, in both panels', () => {
    for (const id of [...GENE, ...COUNT]) {
        const fig = withLook(caseOf(id), { axisBox3d: false });
        for (const axis of ['xaxis', 'yaxis', 'zaxis']) {
            const a = fig.layout.scene[axis];
            assert.deepEqual([a.showgrid, a.showline, a.zeroline, a.showbackground], [false, false, false, false], `${id} ${axis}`);
        }
        const on = figureOf(caseOf(id)).layout.scene.xaxis;
        assert.notEqual(on.showgrid, false, id);
    }
});

test('Height title: the "z title" annotation reads it, in both panels', () => {
    for (const id of [...GENE, ...COUNT]) {
        const fig = withLook(caseOf(id), { zTitle3d: 'My <height>' });
        // the markup escaped, each panel by its own rule ('>' stays in the Cell-Gene Plot)
        assert.match(names(fig, 'z title')[0].text, /^My &lt;height(>|&gt;)$/, id);
        assert.doesNotMatch(names(figureOf(caseOf(id)), 'z title')[0].text, /^My /, id);
    }
});

test('Bar footprint 0.5 narrows a heatmap\'s bars, in both panels; in Cell-Gene dots it is disabled ("In dots the footprint shows Size.")', () => {
    const side = (mesh) => mesh.x[1] - mesh.x[0];
    for (const id of ['cell-gene-heatmap-3d', ...COUNT]) {
        const wide = side(meshes(withLook(caseOf(id), { footprint3d: 1 }))[0]);
        const narrow = side(meshes(withLook(caseOf(id), { footprint3d: 0.5 }))[0]);
        assert.ok(Math.abs(wide - 1) < 1e-6 && Math.abs(narrow - 0.5) < 1e-6, `${id}: ${wide}, ${narrow}`);
    }
    const dots = caseOf('cell-gene-dots-3d');
    assert.equal(schema.disabledOf(schema.fieldOf('cell-gene', 'footprint3d'), dots.base, { kind: 'cell-gene' }), 'In dots the footprint shows Size.');
    assert.equal(schema.disabledOf(schema.fieldOf('cell-gene', 'footprint3d'), caseOf('cell-gene-heatmap-3d').base, { kind: 'cell-gene' }), '');
    // the dots' footprint is Size, whatever is stored
    assert.deepEqual(meshes(withLook(dots, { footprint3d: 0.5 }))[0].x, meshes(figureOf(dots))[0].x);
});

test('the Count Plot\'s height axis is the Cell-Gene Plot\'s: a range from the bars, round ticks, labels and title as annotations, no native ones', () => {
    for (const id of COUNT) {
        const fig = figureOf(caseOf(id));
        const z = fig.layout.scene.zaxis;
        assert.equal(z.showticklabels, false, id);
        assert.equal(z.title.text, '', id);
        assert.equal(z.tickmode, 'array', id);
        assert.equal(z.autorange, false, id);
        assert.ok(z.range[1] > z.range[0] && z.tickvals.length >= 2, id);
        assert.ok(names(fig, 'z label').length > 0 && names(fig, 'z title').length === 1, `${id}: the height's labels and title are annotations`);
        // the floor's tick is not labelled: the floor corner is where the category labels start
        assert.ok(names(fig, 'z label').every((a) => a.z > z.range[0]), id);
    }
});

test('the Count Plot\'s colour bar is the Cell Plot\'s, 12 px thick and 0.7 long; its paper is the background color, not transparent', () => {
    for (const id of ['cell-count-heatmap-3d', 'cell-count-hist2d-3d', 'cell-count-bar-3d-color']) {
        const fig = figureOf(caseOf(id));
        const bar = meshes(fig)[0].colorbar;
        assert.equal(bar.thickness, 12, id);
        assert.equal(bar.len, 0.7, id);
        assert.equal(fig.layout.paper_bgcolor, fig.layout.plot_bgcolor, id);
        assert.notEqual(fig.layout.paper_bgcolor, 'rgba(0,0,0,0)', id);
        const pinned = withLook(caseOf(id), { bgColor: '#102030' });
        assert.equal(pinned.layout.paper_bgcolor, '#102030', id);
    }
});

test('the 3D section: both plots have the same nine controls under one heading, shown in 3D only; the Axes section has no label field', () => {
    const IDS = ['labels3dSide', 'labels3dJustify', 'labels3dRotation', 'labels3dAngle', 'labels3dPadding', 'footprint3d', 'lighting3d', 'axisBox3d', 'zTitle3d'];
    for (const kind of ['cell-count', 'cell-gene']) {
        const section = schema.sectionsOf(kind).find((s) => s.id === 'view3d');
        assert.equal(section.title, '3D', kind);
        assert.deepEqual(section.fields.map((f) => f.id), IDS, kind);
        assert.ok(section.fields.every((f) => !f.when({ view: '3d', labels3d: { rotation: 'angle' } }, kind) === false), kind);
        assert.ok(section.fields.every((f) => f.when({}, kind) === false), `${kind}: hidden in 2D`);
        assert.ok(!schema.sectionsOf(kind).find((s) => s.id === 'axes').fields.some((f) => IDS.includes(f.id)), `${kind}: Axes has none of them`);
        // before Legend, after the plot's own sections
        const order = schema.sectionsOf(kind).map((s) => s.id);
        assert.ok(order.indexOf('view3d') < order.indexOf('legend') && order.indexOf('view3d') > order.indexOf('axes'), kind);
    }
});
