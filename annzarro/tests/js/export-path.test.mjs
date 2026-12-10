/**
 * Which plots are drawn once and which twice, and the scratch layers Plotly's toSVG works on.
 *
 * Run:  node --test annzarro/tests/js/export-path.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { STAGED, pathFor, classOfPlot } = await import('../../../static/js/utils/export-path.js');
const { withScratchSvg } = await import('../../../static/js/utils/scratch-svg.js');

test('the classes whose equality rows are green are drawn once; every other class falls back with a reason that names the plots', () => {
    assert.deepEqual(Object.entries(STAGED).filter(([, on]) => on).map(([cls]) => cls).sort(), ['cell2d', 'gene2d']);
    for (const cls of Object.keys(STAGED)) {
        const way = pathFor(cls);
        if (STAGED[cls]) { assert.deepEqual(way, { drawn: 'once' }); continue; }
        assert.equal(way.drawn, 'twice');
        assert.match(way.why, /not yet exported from a single drawing/);
    }
    assert.match(pathFor('scene3d').why, /^3D plots/);
});

test('a class that is switched on is drawn once; the override beats the table either way', () => {
    const on = { cell2d: true, gene2d: false };
    assert.deepEqual(pathFor('cell2d', '', on), { drawn: 'once' });
    assert.equal(pathFor('gene2d', '', on).drawn, 'twice');
    assert.deepEqual(pathFor('gene2d', 'staged', on), { drawn: 'once' });
    assert.deepEqual(pathFor('cell2d', 'full', on), { drawn: 'twice', why: 'ANNZARRO_EXPORT_PATH=full' });
});

test('the class comes from the panel type and what the plot drew', () => {
    assert.equal(classOfPlot('cell-plot', { layout: {} }), 'cell2d');
    assert.equal(classOfPlot('gene-plot', { layout: {} }), 'gene2d');
    assert.equal(classOfPlot('cell-gene', { layout: {} }), 'cellGene');
    assert.equal(classOfPlot('cell-count', { layout: {} }), 'cellCount');
    assert.equal(classOfPlot('cell-plot', { layout: {}, __azLod: {} }), 'large2d');
    assert.equal(classOfPlot('cell-plot', { layout: { scene: {} } }), 'scene3d');
    assert.equal(classOfPlot('cell-plot', { layout: { scene: {} }, __azLarge3d: () => 1 }), 'largeScene3d');
});

/** a d3-like selection over a fake node: select(fn) gives a selection of what fn returns, select(css) of the child named so */
const sel = (node) => ({ node: () => node, select(pick) { return sel(typeof pick === 'function' ? pick() : node.children[pick]); } });
const node = (name, children = {}) => ({ name, children, cloneNode() { return node(name + '-copy', Object.fromEntries(Object.entries(children).map(([k, v]) => [k, v.cloneNode()]))); } });

test('toSVG works on copies of the layers and the graph gets its own back, also when it throws', () => {
    const paper = node('paper', { '.glimages': node('images'), '.draglayer': node('drag') });
    const top = node('top');
    const own = { _paper: sel(paper), _toppaper: sel(top), _glimages: sel(paper.children['.glimages']), _draggers: sel(paper.children['.draglayer']) };
    const graph = { _fullLayout: { ...own } };
    const seen = withScratchSvg(graph, () => ({ paper: graph._fullLayout._paper.node().name, top: graph._fullLayout._toppaper.node().name,
        images: graph._fullLayout._glimages.node().name, drag: graph._fullLayout._draggers.node().name }));
    assert.deepEqual(seen, { paper: 'paper-copy', top: 'top-copy', images: 'images-copy', drag: 'drag-copy' });
    for (const key of Object.keys(own)) assert.equal(graph._fullLayout[key], own[key], `${key} is put back`);
    assert.throws(() => withScratchSvg(graph, () => { throw new Error('toSVG failed'); }), /toSVG failed/);
    for (const key of Object.keys(own)) assert.equal(graph._fullLayout[key], own[key], `${key} is put back after a throw`);
});
