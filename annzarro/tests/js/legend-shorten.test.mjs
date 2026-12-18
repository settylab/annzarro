/**
 * Legend length on the Cell Plot and Gene Plot (0.9.6; design-legend-length.md D2, D3; utils/legend-shorten.js): the proxies past the
 * cap are unlisted, not removed; one more proxy says how many; the columns deal the listed ones; the rest of the figure is untouched.
 *
 * Run:  node --test annzarro/tests/js/legend-shorten.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { planLegendLength, withLegendLength, capOf, relistPlan, isMoreLine } = await import('../../../static/js/utils/legend-shorten.js');
const { withLegendColumns, legendOptionsIntoLayout, legendOptionKeys, planLegendColumns, proxiesInOrder } = await import('../../../static/js/utils/legend-options.js');
const { normalizePlotOptions, pickStyle, applyPreset, STYLE_KEYS } = await import('../../../static/js/panels/plot-utilities/plot-options.js');
const { applyGroupingLook, lookOf } = await import('../../../static/js/panels/plot-utilities/grouping-look.js');
const { moreHover, legendMaxOf } = await import('../../../static/js/utils/legend-length.js');
const { quiet } = await import('./panel-schema-lib.mjs');
const { drawnFacts } = await quiet('app/headless-inspect.js');

/** A categorical figure as the Cell Plot builds it: per level a point trace and a proxy (legend order = legendrank). */
function figure(n, { type = 'scattergl', max } = {}) {
    const data = [];
    for (let i = 0; i < n; i++) data.push({ type, name: `L${i}`, legendgroup: `g${i}`, azKey: `g${i}`, showlegend: false, meta: 'az-points', x: [i, i + 1], y: [1, 2], marker: { color: '#123456' } });
    for (let i = 0; i < n; i++) {
        const p = { type, name: `L${i}`, legendgroup: `g${i}`, azKey: `g${i}`, showlegend: true, meta: 'az-legend', legendrank: 1000 + i, x: [null], y: [null], marker: { size: 12, color: '#123456' } };
        if (type === 'scatter3d') p.z = [null];
        data.push(p);
    }
    data.push({ type, name: 'focus', showlegend: false, meta: 'az-focus', x: [0], y: [0] });
    const layout = { legend: { orientation: 'v' }, meta: {} };
    legendOptionsIntoLayout(layout, max === undefined ? {} : { legendMax: max });
    return { data, layout };
}
const listed = (data) => data.filter((t) => t.meta === 'az-legend' && t.showlegend !== false);
const names = (data) => proxiesInOrder(data).map((t) => t.name);
const clone = (v) => JSON.parse(JSON.stringify(v));

test('the setting becomes the layout\'s cap: a number, or "all" for the default', () => {
    assert.equal(legendMaxOf({}), 'all');
    assert.equal(legendMaxOf({ legendMax: 'all' }), 'all');
    assert.equal(legendMaxOf({ legendMax: 10 }), 10);
    assert.equal(legendMaxOf({ legendMax: 0 }), 'all');
    assert.equal(figure(3).layout.meta.azLegendMax, 'all');
    assert.equal(figure(3, { max: 7 }).layout.meta.azLegendMax, 7);
    assert.equal(legendOptionKeys({ legendMax: 5 })['meta.azLegendMax'], 5);
    assert.equal(capOf(figure(3).layout), Infinity);
    assert.equal(capOf({ meta: {} }), null, 'a layout with no cap (a count plot\'s) is left alone');
});

test('shortening: the first n in legend order stay listed, the others unlisted but in the figure, one line after the last entry', () => {
    const f = figure(8, { max: 3 });
    const before = clone(f.data);
    withLegendLength(f.data, f.layout);
    assert.deepEqual(names(f.data), ['L0', 'L1', 'L2', '+ 5 more']);
    assert.equal(f.data.length, before.length + 1, 'one trace more, none removed');
    const unlisted = f.data.filter((t) => t.meta === 'az-legend' && t.showlegend === false);
    assert.deepEqual(unlisted.map((t) => t.name), ['L3', 'L4', 'L5', 'L6', 'L7']);
    // display only: every trace but the line is what it was, apart from showlegend
    const strip = (t) => { const o = { ...t }; delete o.showlegend; return o; };
    assert.deepEqual(f.data.filter((t) => !t.azMore).map(strip), before.map(strip));
    // the line sits after the last entry, before the focus trace; it is a legend proxy of its own group
    const at = f.data.findIndex((t) => t.azMore);
    assert.equal(f.data[at + 1].name, 'focus');
    assert.equal(f.data[at].legendgroup, 'az-more');
    assert.equal(f.data[at].marker.color, 'rgba(0,0,0,0)');
    assert.equal(f.data[at].azHover, moreHover(['L3', 'L4', 'L5', 'L6', 'L7']));
});

test('n equal to the count, "all" and a larger n add no line; a line from before goes', () => {
    for (const max of [8, 9, 'all', undefined]) {
        const f = figure(8, { max });
        withLegendLength(f.data, f.layout);
        assert.equal(f.data.filter((t) => t.azMore).length, 0, String(max));
        assert.equal(listed(f.data).length, 8);
    }
    const f = figure(8, { max: 3 });
    withLegendLength(f.data, f.layout);
    f.layout.meta.azLegendMax = 'all';
    withLegendLength(f.data, f.layout);
    assert.equal(f.data.filter((t) => t.azMore).length, 0, 'the line is gone');
    assert.equal(listed(f.data).length, 8, 'and every entry is listed again');
});

test('drawing twice gives the same figure (the batch draws a copy of what was drawn)', () => {
    const f = figure(8, { max: 3 });
    withLegendLength(f.data, f.layout);
    const once = clone(f.data);
    withLegendLength(f.data, f.layout);
    assert.deepEqual(f.data, once);
    f.layout.meta.azLegendMax = 5;
    withLegendLength(f.data, f.layout);
    assert.deepEqual(names(f.data), ['L0', 'L1', 'L2', 'L3', 'L4', '+ 3 more']);
});

test('the order is the legend rank: a reordered list keeps its first n', () => {
    const f = figure(6, { max: 2 });
    f.data.filter((t) => t.meta === 'az-legend').forEach((t, i) => { t.legendrank = 1000 + (5 - i); });       // reversed
    withLegendLength(f.data, f.layout);
    assert.deepEqual(names(f.data), ['L5', 'L4', '+ 4 more']);
    assert.equal(f.data.find((t) => t.azMore).azHover.split('\n')[0], 'L3', 'the hidden ones in the legend\'s order');
});

test('a 3D figure\'s line is a scatter3d (a scattergl one would make a 2D subplot)', () => {
    const f = figure(6, { type: 'scatter3d', max: 2 });
    withLegendLength(f.data, f.layout);
    const line = f.data.find((t) => t.azMore);
    assert.equal(line.type, 'scatter3d');
    assert.deepEqual(line.z, [null]);
});

test('columns deal the listed entries and the line: the line is last, in the last column, and the unlisted are in no column', () => {
    const f = figure(40, { max: 10 });
    f.layout.meta.azLegendColumns = 3;
    withLegendColumns(f.data, f.layout);
    const entries = proxiesInOrder(f.data);
    assert.equal(entries.length, 11);
    assert.equal(entries[10].azMore, true);
    const col = (t) => t.legend || 'legend';
    assert.deepEqual([...new Set(entries.map(col))], ['legend', 'legend2', 'legend3']);
    assert.equal(col(entries[10]), 'legend3');
    assert.equal(f.layout.legend3 !== undefined, true);
    // 11 entries in 3 columns of ceil(11 / 3) = 4
    assert.deepEqual(['legend', 'legend2', 'legend3'].map((c) => entries.filter((t) => col(t) === c).length), [4, 4, 3]);
    assert.equal(f.data.filter((t) => t.meta === 'az-legend' && t.showlegend === false).every((t) => t.legend === undefined), true);
});

test('a figure with no cap in its layout is not touched (a count plot\'s own "+ k more" proxy stays)', () => {
    const data = [{ meta: 'az-legend', name: 'a', showlegend: true }, { meta: 'az-legend', name: '+ 2 more', azMore: true, showlegend: true }];
    const copy = clone(data);
    withLegendLength(data, { meta: { azLegendColumns: 1 } });
    assert.deepEqual(data, copy);
});

test('the setting is cleaned: a number from 1 to 500, "all", or absent', () => {
    const s = (v) => normalizePlotOptions({ legendMax: v });
    assert.equal(s(10).legendMax, 10);
    assert.equal(s('all').legendMax, 'all');
    assert.equal(s(9999).legendMax, 500);
    assert.equal(s(3.6).legendMax, 4);
    assert.equal('legendMax' in s(0), false);
    assert.equal('legendMax' in s('lots'), false);
    assert.equal('legendMax' in normalizePlotOptions({}), false, 'absent stays absent: an old link is stored as it was');
    assert.ok(STYLE_KEYS.includes('legendMax'), 'Apply to other panels carries it');
    assert.equal(pickStyle({ legendMax: 12 }).legendMax, 12);
    assert.equal(pickStyle({}).legendMax, null);
    const settings = { legendMax: 12 };
    applyPreset(settings, 'default', pickStyle({}));
    assert.equal(settings.legendMax, 'all', 'a preset puts the cap back to the default');
});

test('an in-place reorder or rename keeps an unlisted entry among its group\'s proxies', () => {
    const f = figure(4, { max: 2 });
    withLegendLength(f.data, f.layout);
    const ids = ['g0', 'g1', 'g2', 'g3'];
    const look = (extra = {}) => lookOf({ ids, names: ['L0', 'L1', 'L2', 'L3'], colours: null, rank: [0, 1, 2, 3], off: [], title: '', ...extra });
    const calls = [];
    const P = { restyle: (gd, update, at) => calls.push([update, at]) };
    assert.equal(applyGroupingLook(f, look(), look({ names: ['L0', 'L1', 'L2', 'Third'] }), P, { large: true }), true);
    const name = calls.find(([u]) => u.name)[1];
    const unlisted = f.data.findIndex((t) => t.meta === 'az-legend' && t.name === 'L3' && t.showlegend === false);
    assert.ok(name.includes(unlisted), 'the unlisted proxy is renamed with its points');
    assert.ok(!name.includes(f.data.findIndex((t) => t.azMore)), 'the line is nobody\'s');
});

test('the plan is pure: it says what is listed and what the line would say, and edits nothing', () => {
    const f = figure(5);
    const before = clone(f.data);
    const plan = planLegendLength(f.data, 2);
    assert.deepEqual(f.data, before);
    assert.equal(plan.listed.filter((x) => !x).length, 3);
    assert.deepEqual(plan.hidden, ['L2', 'L3', 'L4']);
    assert.equal(plan.more.name, '+ 3 more');
    assert.equal(planLegendLength(f.data, Infinity).more, null);
    assert.equal(planLegendLength(f.data, 0).listed.filter((x) => !x).length, 4, 'a cap under 1 is 1');
});

test('a drawn graph is brought to its cap in the columns\' plan: restyles for the listing, the new line as a trace to add, and nothing once it is as asked', () => {
    const f = figure(6);
    const gd = { data: f.data, layout: f.layout, _fullLayout: { _size: { w: 400, h: 300, l: 80, r: 80 }, width: 600, font: {} } };
    assert.deepEqual(relistPlan(gd), { restyle: [], add: null }, 'all: nothing to do');
    gd.layout.meta.azLegendMax = 2;
    const plan = relistPlan(gd);
    assert.equal(plan.add.trace.name, '+ 4 more');
    assert.equal(plan.add.at, f.data.findLastIndex((t) => t.meta === 'az-legend') + 1);
    assert.deepEqual(plan.restyle, [[{ showlegend: [false, false, false, false] }, [8, 9, 10, 11]]]);
    assert.equal(listed(gd.data).length, 2, 'the data is brought to the plan as the restyle will');
    gd.data.splice(plan.add.at, 0, plan.add.trace);                      // what addTraces does
    assert.deepEqual(relistPlan(gd), { restyle: [], add: null }, 'as asked: nothing more');
    gd.layout.meta.azLegendMax = 3;                                        // a larger cap: one more listed, the line says 3
    const more = relistPlan(gd);
    assert.equal(more.restyle.length, 2);
    assert.deepEqual(more.restyle[1][0].name, ['+ 3 more']);
    gd.layout.meta.azLegendMax = 'all';
    const back = relistPlan(gd);
    assert.deepEqual(back.restyle.at(-1), [{ showlegend: [false] }, [gd.data.findIndex((t) => t.azMore)]], 'the line is switched off, not removed');
    assert.ok(planLegendColumns(gd) === null || typeof planLegendColumns(gd) === 'object');
});

test('a click on the line is told apart from a click on an entry', () => {
    const f = figure(4, { max: 2 });
    withLegendLength(f.data, f.layout);
    const at = f.data.findIndex((t) => t.azMore);
    assert.equal(isMoreLine(f, { curveNumber: at }), true);
    assert.equal(isMoreLine(f, { curveNumber: 0 }), false);
    assert.equal(isMoreLine(null, { curveNumber: 0 }), false);
});

test('what an agent reads of a drawn graph counts the entries the legend lists, never the "+ k more" line', () => {
    const { data, layout } = figure(6, { max: 2 });
    withLegendLength(data, layout);
    assert.equal(listed(data).length, 3, 'two entries and the line are listed');
    // Plotly's full data keeps its own attributes and `index`, the trace's place in gd.data, not the app's (`azMore`)
    const gd = { data, _fullData: data.map((t, index) => ({ type: t.type, showlegend: t.showlegend, visible: true, index })), _fullLayout: { showlegend: true } };
    assert.equal(drawnFacts(gd).legend_entries, 2);
});
