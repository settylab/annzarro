/**
 * A grouping's look in place (plot-utilities/grouping-look.js, 0.8.2 T4): what moved between two looks, and the least restyle
 * that brings a drawn figure to the new one. Different groups, a group turned off, a changed title or a figure that is not
 * what was drawn: false, and nothing touched.
 *
 * Run:  node --test annzarro/tests/js/grouping-look.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { lookOf, lookDiff, applyGroupingLook } = await import('../../../static/js/panels/plot-utilities/grouping-look.js');

const IDS = ['a', 'b', 'c'];
const look = (extra = {}) => lookOf({ ids: IDS, names: ['A', 'B', 'C'], colours: ['#111', '#222', '#333'], rank: [0, 1, 2], off: [], title: 'G', ...extra });

test('a rename gives its names only, an order its rank only, a color its colours only, off its flag', () => {
    assert.deepEqual(lookDiff(look(), look({ names: ['A', 'Bee', 'C'] })), { names: [1], colours: [], rank: false, off: false, title: false });
    assert.deepEqual(lookDiff(look(), look({ rank: [2, 1, 0] })), { names: [], colours: [], rank: true, off: false, title: false });
    assert.deepEqual(lookDiff(look(), look({ colours: ['#111', '#222', '#999'] })), { names: [], colours: [2], rank: false, off: false, title: false });
    assert.equal(lookDiff(look(), look({ off: [1] })).off, true);
    assert.equal(lookDiff(look(), look({ title: 'H' })).title, true);
    assert.deepEqual(lookDiff(look(), look()), { names: [], colours: [], rank: false, off: false, title: false });
});

test('other ids, or another number of groups, are not a look: null', () => {
    assert.equal(lookDiff(look(), look({ ids: ['a', 'b', 'x'] })), null);
    assert.equal(lookDiff(look(), lookOf({ ids: ['a', 'b'], names: ['A', 'B'] })), null);
});

const figure = () => ({ data: IDS.flatMap((id, i) => [
    { name: ['A', 'B', 'C'][i], showlegend: false, azKey: id, legendgroup: id, legendrank: i + 1, marker: { color: ['#111', '#222', '#333'][i] },
      hovertemplate: `%{text}<br>x: %{x}<br>${['A', 'B', 'C'][i]}<extra></extra>` }
]).concat(IDS.map((id, i) => ({ name: ['A', 'B', 'C'][i], showlegend: true, azKey: id, legendgroup: id, legendrank: i + 1, marker: { color: ['#111', '#222', '#333'][i] } }))) });
const fake = () => { const calls = []; return { calls, restyle: (gd, update, at) => calls.push([update, at]),
    moveTraces: (gd, from, to) => { calls.push(['move', from, to]); const moved = from.map((i) => gd.data[i]); to.forEach((at, k) => { gd.data[at] = moved[k]; }); } }; };

test('a rename restyles the name of the two traces and the hover of the points; nothing else', () => {
    const gd = figure(); const P = fake();
    assert.equal(applyGroupingLook(gd, look(), look({ names: ['A', 'Bee', 'C'] }), P), true);
    assert.deepEqual(P.calls, [[{ name: ['Bee', 'Bee'] }, [1, 4]], [{ hovertemplate: ['%{text}<br>x: %{x}<br>Bee<extra></extra>'] }, [1]]]);
});

test('a label under the color\'s name is renamed in the group\'s own traces only, names that end alike included', () => {
    const names = ['1', '11', 'C'];
    const gd = figure();
    gd.data.forEach((t, k) => {
        t.name = names[k % 3];
        if (t.hovertemplate) t.hovertemplate = `%{text}<br>x: %{x}<br>Group: ${names[k % 3]}<extra></extra>`;
    });
    const P = fake();
    assert.equal(applyGroupingLook(gd, look({ names }), look({ names: ['one', '11', 'C'] }), P), true);
    assert.deepEqual(P.calls, [[{ name: ['one', 'one'] }, [0, 3]], [{ hovertemplate: ['%{text}<br>x: %{x}<br>Group: one<extra></extra>'] }, [0]]]);
});

test('an order restyles legendrank on every group trace, a color the marker color of that group only', () => {
    let P = fake();
    assert.equal(applyGroupingLook(figure(), look(), look({ rank: [2, 0, 1] }), P), true);
    assert.deepEqual(P.calls, [[{ legendrank: [3, 3, 1, 1, 2, 2] }, [0, 3, 1, 4, 2, 5]], ['move', [0, 2, 1], [0, 1, 2]], ['move', [3, 5, 4], [3, 4, 5]]],
        'the ranks, then the traces in the grouping order: the top group (rank 0) last, points and proxies alike');
    P = fake();
    assert.equal(applyGroupingLook(figure(), look(), look({ colours: ['#111', '#222', '#999'] }), P), true);
    assert.deepEqual(P.calls, [[{ 'marker.color': ['#999', '#999'] }, [2, 5]]]);
});

test('a figure that is not what was drawn is left alone and the plot is drawn again', () => {
    const gd = figure(); gd.data[1].name = 'something else'; const P = fake();
    assert.equal(applyGroupingLook(gd, look(), look({ names: ['A', 'Bee', 'C'] }), P), false);
    const gc = figure(); gc.data[2].marker.color = '#abc';
    assert.equal(applyGroupingLook(gc, look(), look({ colours: ['#111', '#222', '#999'] }), P), false);
    assert.deepEqual(P.calls, [], 'nothing was touched');
});

test('off, a new title, other groups and past 64 groups: drawn again', () => {
    const P = fake();
    assert.equal(applyGroupingLook(figure(), look(), look({ off: [1] }), P), false);
    assert.equal(applyGroupingLook(figure(), look(), look({ title: 'H' }), P), false);
    assert.equal(applyGroupingLook(figure(), look(), look({ ids: ['a', 'b', 'x'] }), P), false);
    const ids = Array.from({ length: 65 }, (_, i) => `g${i}`);
    const many = (n) => lookOf({ ids, names: ids.map((_, i) => `${n}${i}`), colours: null, rank: null });
    assert.equal(applyGroupingLook({ data: [] }, many('a'), many('b'), P), false);
    assert.deepEqual(P.calls, []);
});

// ---------------------------------------------------------------------------------------------- a grouping as an axis (T6)

const { axisOrder, applyAxisLook } = await import('../../../static/js/panels/plot-utilities/grouping-look.js');

test('axisOrder: the groups in the grouping order (a column own category order), the ones with a cell drawn only, the cells in no group last', () => {
    const series = { categories: ['A', 'B', 'C'], legendRank: [2, 0, 1], values: ['A', 'C', null, 'A'] };
    assert.deepEqual(axisOrder(series), ['C', 'A'], 'B has no cell; C is above A');
    assert.deepEqual(axisOrder({ ...series, hide: [1, 0, 0, 1] }), ['C'], 'the cells of an off group are not drawn');
    assert.deepEqual(axisOrder({ categories: ['B', 'A'], values: ['A', 'B', 'A'] }), ['B', 'A'], "a column's categories: its own order");
    assert.equal(axisOrder({ values: ['A'] }), null, 'no category list: no order to give');
    assert.deepEqual(axisOrder({ ...series, values: ['A', 'None', 'C'], missingLabel: 'None' }), ['C', 'A', 'None'], 'the cells in no group come last');
    assert.deepEqual(axisOrder({ ...series, values: ['A', 'C'], missingLabel: 'None' }), ['C', 'A'], 'and only when there are some');
});

test('an axis: a reorder is one relayout of categoryarray, a rename also renames the coordinates; nothing else', () => {
    const calls = [];
    const P = { restyle: (gd, u, at) => calls.push(['restyle', u, at]), relayout: (gd, u) => calls.push(['relayout', u]) };
    const gd = () => ({ layout: { xaxis: { categoryarray: ['A', 'B', 'C'] } }, data: [{ x: ['A', 'B', 'B', 'C'] }, { x: [1, 2] }] });
    assert.equal(applyAxisLook(gd(), 'x', look(), look({ rank: [2, 1, 0] }), P), true);
    assert.deepEqual(calls, [['relayout', { 'xaxis.categoryarray': ['C', 'B', 'A'] }]]);
    calls.length = 0;
    assert.equal(applyAxisLook(gd(), 'x', look(), look({ names: ['A', 'Bee', 'C'] }), P), true);
    assert.deepEqual(calls, [['restyle', { x: [['A', 'Bee', 'Bee', 'C']] }, [0]], ['relayout', { 'xaxis.categoryarray': ['A', 'Bee', 'C'] }]]);
    calls.length = 0;
    const tailed = gd(); tailed.layout.xaxis.categoryarray = ['A', 'B', 'C', 'None']; tailed.data[0].x.push('None');
    assert.equal(applyAxisLook(tailed, 'x', look(), look({ rank: [2, 1, 0] }), P), true);
    assert.deepEqual(calls, [['relayout', { 'xaxis.categoryarray': ['C', 'B', 'A', 'None'] }]], 'the cells in no group stay last');
    calls.length = 0;
    const odd = gd(); odd.layout.xaxis.categoryarray = ['A', 'Z', 'C'];
    assert.equal(applyAxisLook(odd, 'x', look(), look({ rank: [2, 1, 0] }), P), false, 'not what was drawn: draw again');
    assert.deepEqual(calls, []);
});

// --- a large plot (large-plot.js): one point trace per group (a view of the plot's X and Y), no hover text, its names as given -----

const largeFigure = () => ({ data: IDS.map((id, i) => (
    { name: ['A', 'B', 'C'][i], showlegend: false, legendgroup: id, hoverinfo: 'skip', marker: { color: ['#111', '#222', '#333'][i] } }))
    .concat(IDS.map((id, i) => ({ name: ['A', 'B', 'C'][i], showlegend: true, legendgroup: id, legendrank: i + 1, marker: { color: ['#111', '#222', '#333'][i] } }))) });

test('a large plot: a rename restyles the point trace and the legend entry of the group, its names as given, no hover text', () => {
    const gd = largeFigure(); const P = fake();
    assert.equal(applyGroupingLook(gd, look(), look({ names: ['A', 'B<b>', 'C'] }), P, { large: true }), true);
    assert.deepEqual(P.calls, [[{ name: ['B<b>', 'B<b>'] }, [1, 4]]]);
});

test('a large plot: an order restyles the legend ranks and moves the traces as in the regular plot (the fork uploads nothing for it)', () => {
    const P = fake();
    assert.equal(applyGroupingLook(largeFigure(), look(), look({ rank: [2, 0, 1] }), P, { large: true }), true);
    assert.deepEqual(P.calls, [[{ legendrank: [3, 3, 1, 1, 2, 2] }, [0, 3, 1, 4, 2, 5]], ['move', [0, 2, 1], [0, 1, 2]]],
        'the ranks, then the point traces in the grouping order, the top group (rank 0) last; the legend entries draw nothing and stay');
});

test('a large 3D plot: an order restyles the legend ranks and calls no moveTraces (the depth, not the order, decides what is in front)', () => {
    const P = fake();
    assert.equal(applyGroupingLook(largeFigure(), look(), look({ rank: [2, 0, 1] }), P, { large: true, scene: true }), true);
    assert.deepEqual(P.calls, [[{ legendrank: [3, 3, 1, 1, 2, 2] }, [0, 3, 1, 4, 2, 5]]], 'the ranks only: no move');
});

test('a large 3D plot: a colour change is one restyle of marker.color, with no alpha, over the group\'s traces', () => {
    const P = fake();
    const gd = largeFigure();
    assert.equal(applyGroupingLook(gd, look(), look({ colours: ['#111', 'rgba(1, 2, 3, 0.5)', '#333'] }), P, { large: true, scene: true }), true);
    assert.deepEqual(P.calls, [[{ 'marker.color': ['rgb(1, 2, 3)', 'rgb(1, 2, 3)'] }, [1, 4]]]);
});
