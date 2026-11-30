/**
 * The Count Plot's Cell points are Plot Options' Points section, and its Values pop-over is named as the Cell-Gene Plot's
 * (A5 M7a, plot unification M7, design 3.4 and Q3): one name, one section order, and the stored keys of the points unchanged
 * (`pointSize`, `pointOpacity`, `pointFade`), so a link made before opens and draws the same.
 *
 * Run:  node --test annzarro/tests/js/count-plot-points-section.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const S = await import('../../../static/js/panels/plot-utilities/options-schema.js');
const O = await import('../../../static/js/panels/cell-count/options.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const CM = await import('../../../static/js/panels/cell-count/controls-model.js');

const obs = (key) => ({ source: { type: 'obs', key } });
const norm = (config) => M.normalizeCountPlot({ version: 1, ...config }).config;
const KIND = 'cell-count';
const field = (id) => S.fieldOf(KIND, id);
const two = { mode: 'density2d', x: obs('a'), y: obs('b') };

test('both panels name the pop-over from the one key `valuesMenu`, and no string of it says Display', () => {
    const C = VOCABULARY.countPlot.colour;
    const K = VOCABULARY.valuesMenu;
    assert.equal(C.button, K.name);
    assert.equal(C.title, K.name);
    assert.equal(VOCABULARY.cellGene.options.popoverTitle.color, K.name);
    assert.equal(VOCABULARY.cellGene.options.colorMenu, K.button);
    assert.equal(K.button, `${K.name} ▾`);
    for (const text of [K.name, K.button, ...Object.values(C).map(String)]) assert.ok(!/display/i.test(text), text);
});

test('both pop-overs start with the same two sections: Color map, then Color range', () => {
    const C = VOCABULARY.countPlot.colour;
    const G = VOCABULARY.cellGene.options.heading;
    assert.deepEqual([C.sectionMap, C.sectionRange], ['Color map', 'Color range']);
    assert.deepEqual([G.colorMap, G.colorRange], [C.sectionMap, C.sectionRange]);
    assert.equal(VOCABULARY.cellGene.options.colorScale, VOCABULARY.countPlot.colour.map, 'the select of the map says the same in both');
});

test('Plot Options has a Points section after Axes, holding Point size, Point opacity and Density as opacity at the keys they always had', () => {
    const sections = S.sectionsOf(KIND).map((s) => s.id);
    assert.equal(sections.indexOf('panel:points'), sections.indexOf('axes') + 1);
    assert.equal(O.COUNT_SECTIONS['panel:points'].title, 'Points');
    const ids = S.sectionsOf(KIND).find((s) => s.id === 'panel:points').fields.map((f) => [f.id, f.path, f.label]);
    assert.deepEqual(ids, [['pointSize', 'pointSize', 'Point size (px)'], ['pointOpacity', 'pointOpacity', 'Point opacity'], ['pointFade', 'pointFade', 'Density as opacity']]);
});

test('the section is there while Cell points is a layer, and the fade only with a Color by', () => {
    const shown = (c, id) => field(id).when(norm(c));
    assert.equal(O.COUNT_SECTIONS['panel:points'].when(norm(two)), false);
    assert.equal(O.COUNT_SECTIONS['panel:points'].when(norm({ ...two, layers: { points: true } })), true);
    assert.equal(shown({ ...two, layers: { points: true } }, 'pointFade'), false);
    assert.equal(shown({ ...two, split: obs('s'), layers: { points: true } }, 'pointFade'), true);
    assert.equal(O.COUNT_SECTIONS['panel:points'].when(norm({ mode: 'hist2d', x: obs('a'), y: obs('b') })), false);
});

test('a value is stored only when it is not the default, and reads and draws as before', () => {
    const write = (config, id, value) => S.writeField(config, field(id), value, KIND);
    let c = norm({ ...two, layers: { points: true } });
    assert.deepEqual(Object.keys(write(c, 'pointSize', 3)).includes('pointSize'), false, 'the default is absent');
    assert.equal(write(c, 'pointSize', 6).pointSize, 6);
    assert.equal(write(c, 'pointSize', 6.4).pointSize, 6, 'whole pixels');
    assert.equal(write(c, 'pointSize', 99).pointSize, 12);
    assert.equal(write(c, 'pointOpacity', 1).pointOpacity, undefined);
    assert.equal(write(c, 'pointOpacity', 0.4).pointOpacity, 0.4);
    assert.equal(write(c, 'pointFade', true).pointFade, true);
    assert.equal(write(write(c, 'pointFade', true), 'pointFade', false).pointFade, undefined);
    // what the figure is drawn with is the config's own keys, through the model that always read them
    c = write(write(write(c, 'pointSize', 7), 'pointOpacity', 0.4), 'pointFade', true);
    const o = CM.drawOptions(norm({ ...two, layers: { points: true }, split: obs('s'), pointSize: 7, pointOpacity: 0.4, pointFade: true }));
    assert.deepEqual([o.pointSize, o.pointOpacity, o.pointFade], [7, 0.4, true]);
    assert.deepEqual([c.pointSize, c.pointOpacity, c.pointFade], [7, 0.4, true]);
});

test('the points are a view: not a look, not copied to other panels, so Apply and Reset leave them', () => {
    for (const id of ['pointSize', 'pointOpacity', 'pointFade']) {
        assert.equal(field(id).look, false, id);
        assert.equal(field(id).copy, false, id);
    }
});
