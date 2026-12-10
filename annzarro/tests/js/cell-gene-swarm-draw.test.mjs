/**
 * The Cell-Gene Swarm figure (panels/cell-gene/draw-box.js with draw-swarm.js, 0.9.1 swarm design 1.3 to 1.6): a constant number
 * of traces, Swap exchanges the axes only, a point per value in its own colour (a group's over groups), Auto lays a swarm out as a
 * beeswarm where it fits and as jitter where it does not and the figure says how many, the medians and hover, the stored keys.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-swarm-draw.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { boxFigure } = await import('../../../static/js/panels/cell-gene/draw-box.js');
const { summarize } = await import('../../../static/js/utils/box-summary.js');
const { cleanBox } = await import('../../../static/js/panels/cell-gene/box-config.js');
const { isDistributionMode, MODE_INFO } = await import('../../../static/js/utils/cell-gene-model.js');
const { BEESWARM_MAX_POINTS } = await import('../../../static/js/utils/swarm-layout.js');

const swarmItem = (i, n = 12, over = {}) => {
    const values = Float64Array.from({ length: n }, (_, k) => ((k * 37 + i * 11) % 101) / 10);
    return { label: `G${i}`, section: { index: 0, title: '' }, record: summarize(values), count: n, unit: 'groups', values,
        names: Array.from({ length: n }, (_, k) => `group ${k}`), ...over };
};
const items = (count, n) => Array.from({ length: count }, (_, i) => swarmItem(i, n));
const model = (over = {}) => ({ mode: 'swarm', boxes: 'gene_groups', items: items(4), pixels: { width: 900, height: 600 }, ...over });
const traceOf = (fig, name) => fig.data.find((t) => t.name === name);

test('Swarm is a distribution mode of the registry', () => {
    assert.ok(MODE_INFO.some((m) => m.value === 'swarm' && m.distribution));
    assert.equal(isDistributionMode('swarm'), true);
    assert.equal(isDistributionMode('dots'), false);
});

test('the number of traces does not grow with the swarms', () => {
    assert.equal(boxFigure(model({ items: items(200, 6) })).data.length, boxFigure(model({ items: items(2, 6) })).data.length);
    assert.equal(boxFigure(model()).data.length, 3, 'points, medians, the median hover');
    assert.equal(boxFigure(model({ box: { median: false } })).data.length, 2);
});

test('a point is drawn per finite value, in its own colour', () => {
    const its = items(2, 5);
    its[0].values[1] = NaN;
    its[0].pointColours = ['#ff0000', '#00ff00', '#0000ff', '#ffff00', '#00ffff'];
    its[1].colour = '#123456';
    const fig = boxFigure(model({ items: its }));
    const points = traceOf(fig, 'swarm points');
    assert.equal(points.y.length, 9);
    assert.equal(points.marker.color.length, 9);
    assert.match(points.marker.color[0], /^rgba\(255, 0, 0, 0\.8\)$/);
    assert.match(points.marker.color[8], /^rgba\(18, 52, 86, 0\.8\)$/);
    assert.ok(points.hovertext[0].includes('group 0') && points.hovertext[0].includes('G0'));
});

test('Swap exchanges x and y and nothing else', () => {
    const a = boxFigure(model());
    const b = boxFigure(model({ swap: true }));
    a.data.forEach((t, i) => { assert.deepEqual(b.data[i].x, t.y); assert.deepEqual(b.data[i].y, t.x); });
});

test('a beeswarm keeps its points apart; the figure counts no jittered swarm', () => {
    const fig = boxFigure(model({ items: items(3, 40) }));
    assert.deepEqual(fig.swarm, { count: 0, fit: 0, swarms: 0 });
    assert.equal(fig.swarmTotal, 3);
});

test('Auto draws a crowded swarm as jitter and says why; Layout Jitter says nothing', () => {
    const crowded = swarmItem(0, 600, {});
    crowded.values = new Float64Array(600);                       // 600 cells at exactly 0
    crowded.record = summarize(crowded.values);
    const small = swarmItem(1, 8);
    const fig = boxFigure(model({ items: [crowded, small] }));
    assert.deepEqual(fig.swarm, { count: 0, fit: 1, swarms: 1 });
    const hover = traceOf(fig, 'median hover').hovertext;
    assert.ok(hover[0].includes('jittered: does not fit') && !hover[1].includes('jittered'));
    const forced = boxFigure(model({ items: [crowded, small], box: { swarm: 'jitter' } }));
    assert.equal(forced.swarm.swarms, 0);
    const many = boxFigure(model({ items: [swarmItem(0, 30)], maxSwarmPoints: 10 }));
    assert.deepEqual(many.swarm, { count: 1, fit: 0, swarms: 1 });
    assert.ok(BEESWARM_MAX_POINTS > 0);
});

test('a swarm with no values says it is not drawn', () => {
    const noValues = items(3, 5).map((item) => ({ ...item, values: undefined }));
    const fig = boxFigure(model({ items: noValues }));
    assert.equal(fig.swarmNoValues, true);
    assert.equal(boxFigure(model()).swarmNoValues, false);
});

test('Point size and opacity, the median line and the mean marker', () => {
    const fig = boxFigure(model({ box: { pointSize: 7, pointOpacity: 0.5, mean: true } }));
    assert.equal(traceOf(fig, 'swarm points').marker.size, 7);
    assert.match(traceOf(fig, 'swarm points').marker.color[0], /, 0\.5\)$/);
    assert.ok(traceOf(fig, 'means'));
    assert.equal(traceOf(fig, 'medians').y.filter((v) => v !== null).length, 8);
});

test('the stored keys: written only off the default, bad ones dropped with a problem line', () => {
    const problems = [];
    assert.deepEqual(cleanBox({ swarm: 'jitter', pointSize: 6, pointOpacity: 0.8, median: false, palette: 'tableau' }, problems),
        { swarm: 'jitter', pointSize: 6, median: false, palette: 'tableau' });
    assert.equal(cleanBox({ swarm: 'auto', pointSize: 4, median: true }, problems), null);
    assert.deepEqual(problems, []);
    cleanBox({ swarm: 'beeswarm', pointSize: 50, pointOpacity: 0, median: 'x' }, problems);
    assert.equal(problems.length, 4);
    assert.ok(problems.every((p) => p.startsWith('box.') && p.endsWith('the default used')));
});

test('boxes of a cluster sit side by side in one tick, a tick per cluster, a gap between sections', () => {
    const make = (k, m, cluster, label, section) => ({ ...swarmItem(k, 6), label: `${label}${k}`, cluster, clusterLabel: label, dodge: { k, m }, section: { index: section, title: '' } });
    const its = [make(0, 2, 'A', 'A', 0), make(1, 2, 'A', 'A', 0), make(0, 2, 'B', 'B', 1), make(1, 2, 'B', 'B', 1)];
    for (const mode of ['box', 'violin', 'swarm']) {
        const fig = boxFigure(model({ mode, items: its, gap: 1 }));
        assert.deepEqual(fig.layout.xaxis.tickvals, [0, 2], `${mode}: a tick per cluster, a gap before the second section`);
        assert.deepEqual(fig.layout.xaxis.ticktext, ['A', 'B']);
    }
    const bars = boxFigure(model({ mode: 'box', items: its, gap: 1 })).data.find((t) => t.name === 'boxes');
    assert.deepEqual(bars.x, [-0.2, 0.2, 1.8, 2.2], 'two boxes share 80 % of a slot');
    assert.deepEqual(bars.width, [0.35, 0.35, 0.35, 0.35]);
    const plain = boxFigure(model({ mode: 'box', items: items(3, 6) })).data.find((t) => t.name === 'boxes');
    assert.equal(plain.width, 0.7, 'boxes with no cluster keep one width');
});

test('a swarm that draws a sample says so with the counts of one feature, and the CSV gains its columns after the others', async () => {
    const { boxCsv } = await import('../../../static/js/panels/cell-gene/draw-box.js');
    const { coverageOf } = await import('../../../static/js/panels/cell-gene/box-tags.js');
    const big = (feature, drawn, held) => ({ ...swarmItem(0, drawn), feature, count: held, groupName: 'G' });
    const fig = boxFigure(model({ items: [big(0, 5, 50), big(0, 3, 3), big(1, 5, 50)] }));
    assert.deepEqual(fig.sampled, { drawn: 8, held: 53, most: 5 });
    const coverage = coverageOf(fig, 53);
    assert.equal(coverage.shown, 8);
    assert.equal(coverage.total, 53);
    assert.equal(coverage.gaps[0].reason, 'sampled', 'its own reason, not a filter');
    assert.match(coverage.headline(), /Some cells are not drawn|8 of 53/);
    assert.match(coverage.gaps[0].detail, /draws 8 of 53 cells: at most 5 per swarm/);
    assert.equal(coverageOf(boxFigure(model()), 4).gaps.length, 0, 'drawn whole: complete');
    const lines = boxCsv([big(0, 5, 50)], true).trim().split('\n');
    assert.ok(lines[0].endsWith(',outliers,group,points drawn'));
    assert.ok(lines[1].endsWith(',G,5'));
    assert.ok(boxCsv(items(1, 3)).split('\n')[0].endsWith(',outliers'), 'no new columns without them');
});

test('on a log axis the points are laid out in log space, and the figure says the axis is log (a Box or a Swarm, never a Violin)', () => {
    // 1 and 2 are a third of a decade apart on a log axis 1 to 1000 (clear of each other) but touch on a linear one
    const values = Float64Array.from([1, 2, 1000, 1000, 1000]);
    const item = { label: 'G', section: { index: 0, title: '' }, record: summarize(values), count: 5, unit: 'groups', values };
    const base = { mode: 'swarm', boxes: 'gene_groups', items: [item], pixels: { width: 900, height: 600 }, box: { pointSize: 10 } };
    const linear = boxFigure({ ...base });
    const log = boxFigure({ ...base, valueScale: 'log' });
    assert.notEqual(linear.layout.yaxis.type, 'log');
    assert.equal(log.layout.yaxis.type, 'log');
    const offsets = (fig) => fig.data.find((t) => t.name === 'swarm points').x.map((x) => x - 0);
    const [a1, a2] = offsets(log);
    assert.equal(a1, a2, 'at 1 and 2 nothing crowds the swarm on the log axis');
    const [b1, b2] = offsets(linear);
    assert.notEqual(b1, b2, 'on the linear axis 1 and 2 are the same place and are moved apart');
    assert.deepEqual(log.data.find((t) => t.name === 'swarm points').y, [1, 2, 1000, 1000, 1000], 'the values themselves are drawn: Plotly makes the axis');
    // the jitter fallback shapes its spread by the density in log values
    const jittered = boxFigure({ ...base, valueScale: 'log', box: { swarm: 'jitter' } });
    assert.ok(jittered.data.find((t) => t.name === 'swarm points').x.every(Number.isFinite));
    assert.notEqual(boxFigure({ ...base, mode: 'violin', valueScale: 'log' }).layout.yaxis.type, 'log');
});
