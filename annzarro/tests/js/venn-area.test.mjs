/**
 * The Venn with "Area reflects counts" (venn-area-082.md, V1a and V1b): the arrangement's areas are the geometry's, a region without
 * cells has no area, the layout is the same for the same counts and in a fixed position, the plot always says how well it fits, and
 * every region with cells has its count.
 *
 * Run:  node --test annzarro/tests/js/venn-area.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const E = await import('../../../static/js/utils/venn-euler.js');
const D = await import('../../../static/js/panels/cell-count/draw-sets.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');
const LIGHT = PLOT_PALETTES.light;

const maxOf = (a) => a.reduce((m, v) => (v > m ? v : m), -Infinity);
const minOf = (a) => a.reduce((m, v) => (v < m ? v : m), Infinity);

/** Counts by region code 1..7 (A, B, AB, C, AC, BC, ABC). */
const CASES = {
    screenshots: [1271, 9000, 2100, 14000, 3300, 0, 0],
    screenshotsSmallA: [200, 9000, 2100, 14000, 3300, 0, 0],
    allPairsNoTriple: [500, 500, 300, 500, 300, 300, 0],
    twoDisjointThirdApart: [100, 100, 0, 100, 0, 0, 0],
    insideAndApart: [0, 500, 200, 300, 0, 0, 0],
    nested: [0, 0, 0, 300, 0, 200, 100],
    equal: [100, 100, 100, 100, 100, 100, 100],
    core: [100, 100, 10, 100, 10, 10, 600],
    lopsided: [120, 60, 40, 30, 25, 15, 10],
    geneSets: [300, 250, 120, 200, 60, 80, 40]
};
/** A inside B and C, which do not meet, with nothing of A alone: the circles cannot draw it. */
const ACROSS = [0, 300, 100, 300, 100, 0, 0];

function plotOf(counts, k = 3) {
    const regions = [];
    for (let code = 1; code < (1 << k); code++) {
        const key = new Uint8Array(k);
        let degree = 0;
        for (let s = 0; s < k; s++) if (code & (1 << s)) { key[s] = 1; degree++; }
        regions.push({ key, degree, count: counts[code - 1], share: 0, color: null });
    }
    const inSets = regions.reduce((a, r) => a + r.count, 0), universe = inSets + 100;
    for (const r of regions) r.share = r.count / universe;
    const sets = Array.from({ length: k }, (_, i) => ({
        index: i, letter: 'ABC'[i], name: `set ${i}`, size: regions.filter((r) => r.key[i]).reduce((a, r) => a + r.count, 0), noValue: 0, state: 'ok'
    }));
    return { mode: 'venn', universe, inNone: 100, sets, regions, shown: regions.map((_, i) => i), hidden: { regions: 0, cells: 0, share: 0 }, options: null, color: null };
}
const layoutOf = (counts, k = 3) => E.eulerLayout(k, (code) => counts[code - 1]);

/** Whether a point is inside a circle `{x, y, r}` or an ellipse `{x, y, a, b, phi}` (V2). */
function inShape(c, x, y) {
    if (c.a === undefined || c.a === c.b) return Math.hypot(x - c.x, y - c.y) < (c.r === undefined ? c.a : c.r);
    const dx = x - c.x, dy = y - c.y, u = (dx * Math.cos(c.phi) + dy * Math.sin(c.phi)) / c.a, v = (-dx * Math.sin(c.phi) + dy * Math.cos(c.phi)) / c.b;
    return u * u + v * v < 1;
}
const halfOf = (c) => E.halfExtent(c);

/** Each region's share of the drawn area, by counting grid points (an independent check of the arrangement). */
function gridShares(circles, n = 500) {
    const x0 = minOf(circles.map((c) => c.x - halfOf(c)[0])), x1 = maxOf(circles.map((c) => c.x + halfOf(c)[0]));
    const y0 = minOf(circles.map((c) => c.y - halfOf(c)[1])), y1 = maxOf(circles.map((c) => c.y + halfOf(c)[1]));
    const hit = new Array(1 << circles.length).fill(0);
    let total = 0;
    for (let i = 0; i < n; i++) {
        for (let j = 0; j < n; j++) {
            const x = x0 + ((i + 0.5) * (x1 - x0)) / n, y = y0 + ((j + 0.5) * (y1 - y0)) / n;
            let m = 0;
            circles.forEach((c, s) => { if (inShape(c, x, y)) m |= 1 << s; });
            if (m) { hit[m]++; total++; }
        }
    }
    return hit.map((h) => (total ? h / total : 0));
}

test('1. every region\'s reported area is the geometry\'s: a count of grid points agrees within 0.5% of the total', () => {
    for (const [name, counts] of Object.entries(CASES)) {
        const layout = layoutOf(counts);
        const grid = gridShares(layout.circles);
        for (const r of layout.regions) assert.ok(Math.abs(r.area - grid[r.code]) < 0.005, `${name} region ${r.code}: ${r.area} against ${grid[r.code]}`);
    }
});

test('2. two sets are exact: disjoint ones do not touch, a subset is inside, equal ones are one outline, and the sentence says they match', () => {
    const pair = (counts) => E.eulerLayout(2, (code) => counts[code - 1]);
    for (const counts of [[700, 300, 200], [500, 300, 0], [200, 0, 300], [400, 0, 400]]) {
        const layout = pair(counts);
        const total = counts.reduce((a, v) => a + v, 0);
        for (const r of layout.regions) assert.ok(Math.abs(r.area - counts[r.code - 1] / total) < 1e-3, `${counts} region ${r.code}`);
        assert.equal(layout.exact, true);
        assert.equal(layout.outcome, 'exact');
    }
    const [a, b] = pair([500, 300, 0]).circles;
    assert.ok(Math.hypot(b.x - a.x, b.y - a.y) > a.r + b.r, 'disjoint sets leave a visible gap');
    const [big, small] = pair([200, 0, 300]).circles;
    assert.ok(Math.hypot(small.x - big.x, small.y - big.y) + small.r <= big.r + 1e-9, 'a subset lies inside its superset');
    const [p, q] = pair([0, 0, 400]).circles;
    assert.ok(Math.hypot(p.x - q.x, p.y - q.y) < 1e-9 && Math.abs(p.r - q.r) < 1e-9, 'equal sets are one outline');
    const fig = D.buildFigure(plotOf([700, 300, 200], 2), LIGHT, { proportional: true });
    assert.ok(fig.layout.annotations.some((n) => n.text === 'Areas match the counts.'));
});

test('3. zero stays zero: a region without cells has no area, no arc and no label, in every case', () => {
    for (const [name, counts] of Object.entries(CASES)) {
        const layout = layoutOf(counts);
        for (const r of layout.regions) {
            if (counts[r.code - 1] > 0) continue;
            assert.equal(r.area, 0, `${name} region ${r.code} has no cells and no area`);
            assert.equal(r.exists, false, `${name} region ${r.code} does not exist`);
        }
        // sets with nothing in common are kept at the visible gap, not wherever the fit left them: the picture is compact
        const width = maxOf(layout.circles.map((c) => c.x + c.r)) - minOf(layout.circles.map((c) => c.x - c.r));
        assert.ok(width < 2 * layout.circles.reduce((a, c) => a + c.r, 0) + 0.5, `${name}: ${width} wide`);
    }
});

test('4. containment: A in B in C draws three nested outlines and none of the regions that are empty', () => {
    const layout = layoutOf(CASES.nested);
    const [a, b, c] = layout.circles;
    assert.ok(Math.hypot(a.x - b.x, a.y - b.y) + a.r <= b.r + 1e-9 && Math.hypot(b.x - c.x, b.y - c.y) + b.r <= c.r + 1e-9, 'each circle inside the next');
    assert.deepEqual(layout.regions.filter((r) => r.exists).map((r) => r.code), [4, 6, 7]);
    const n = [300, 200, 100].map((v) => v / 600);
    layout.regions.filter((r) => r.exists).forEach((r, i) => assert.ok(Math.abs(r.area - n[i]) < 0.01));
});

test('5. the screenshots\' pattern: within 1%, five regions exist and two do not; with a small A-only it is off or within a third', () => {
    const layout = layoutOf(CASES.screenshots);
    assert.ok(layout.diagError <= 0.01, `error ${layout.diagError}`);
    assert.deepEqual(layout.regions.filter((r) => r.exists).map((r) => r.code), [1, 2, 3, 4, 5]);
    const small = layoutOf(CASES.screenshotsSmallA);
    const only = small.regions[0];
    assert.ok(only.area <= only.counted * (1 + 1 / 3) || only.off, `A only drawn ${only.area} for ${only.counted}, off: ${only.off}`);
    assert.equal(small.regions.filter((r) => r.code === 6 || r.code === 7).every((r) => r.area === 0), true);
});

test('6. all seven regions equal: three circles cannot (5.6%, a sweep of the symmetric layouts finds no better), three ellipses can (V2): within 1%, said so', () => {
    const layout = layoutOf(CASES.equal);
    assert.equal(layout.shape, 'ellipses');
    assert.ok(layout.diagError <= 0.01, `error ${layout.diagError}`);
    for (const c of layout.circles) assert.ok(Math.max(c.a, c.b) / Math.min(c.a, c.b) <= E.ASPECT_MAX + 1e-9, 'the aspect cap');
    const sentence = sentenceOf(D.buildFigure(plotOf(CASES.equal), LIGHT, { proportional: true }));
    assert.match(sentence, /^Areas match the counts within 1% of the cells in the sets, drawn with ellipses\.$/);
});

test('7. a large core: each region is within a third of its share or marked off', () => {
    const layout = layoutOf(CASES.core);
    for (const r of layout.regions) assert.ok(r.area <= r.counted * (1 + 1 / 3) + 1e-9 && r.area >= r.counted * (1 - 1 / 3) - 1e-9 || r.off, `region ${r.code}: ${r.area} for ${r.counted}`);
});

test('8. not drawable: an empty intersection is never drawn, and the figure falls back with the sentence', () => {
    const layout = layoutOf(ACROSS);
    assert.ok(['none', 'partial'].includes(layout.outcome));
    for (const r of layout.regions) if (ACROSS[r.code - 1] === 0 && layout.outcome !== 'none') assert.equal(r.area, 0);
    assert.equal(layout.outcome, 'none');
    assert.match(layout.reason, /a set lies across two sets that do not overlap/);
    const fig = D.buildFigure(plotOf(ACROSS), LIGHT, { proportional: true });
    assert.match(sentenceOf(fig), /^Areas cannot follow these counts: a set lies across two sets that do not overlap\. Showing equal circles\.$/);
    assert.equal(fig.layout.shapes.length, 3);
    assert.deepEqual(fig.layout.xaxis.range, [-2.4, 2.4], 'the equal circles');
    assert.equal(fig.fit.outcome, 'none');
});

test('9. determinism: the same counts give the same circles to 12 digits, from a fresh module too; one cell moves a centre by under 2%; scaling by 10 changes nothing', async () => {
    const fresh = await import('../../../static/js/utils/venn-euler.js?fresh=1');
    for (const [name, counts] of Object.entries(CASES)) {
        const a = layoutOf(counts).circles, b = fresh.eulerLayout(3, (code) => counts[code - 1]).circles;
        a.forEach((c, i) => Object.keys(c).forEach((f) => assert.ok(Math.abs(c[f] - b[i][f]) < 1e-12, `${name} ${f}`)));
    }
    for (const counts of [CASES.lopsided, CASES.geneSets, CASES.screenshots, CASES.equal]) {
        const big = counts.map((v) => v * 100);
        const base = layoutOf(big).circles;
        const largest = maxOf(base.map((c) => c.r));
        // a region with no cell that gets one changes the topology, which is a jump by design (the wall), so only regions with cells are moved
        for (let code = 0; code < 7; code++) {
            if (!(counts[code] > 0)) continue;
            const bumped = big.slice();
            bumped[code] += 1;
            const moved = layoutOf(bumped).circles;
            base.forEach((c, i) => assert.ok(Math.hypot(c.x - moved[i].x, c.y - moved[i].y) < 0.02 * largest, `${counts} +1 in ${code + 1}`));
        }
        const times10 = layoutOf(counts.map((v) => v * 10)).circles, once = layoutOf(counts).circles;
        once.forEach((c, i) => Object.keys(c).forEach((f) => assert.ok(Math.abs(c[f] - times10[i][f]) < 1e-6, `scaled ${f}`)));
    }
});

test('10. orientation: B is right of A on the horizontal, C is not above, and swapping A and B mirrors the picture', () => {
    for (const [name, counts] of Object.entries(CASES)) {
        const [a, b, c] = layoutOf(counts).circles;
        if (a.r > 0 && b.r > 0) assert.ok(Math.abs(a.y - b.y) < 1e-9 && b.x >= a.x - 1e-9, `${name}: B right of A`);
        if (c.r > 0) assert.ok(c.y <= a.y + 1e-9, `${name}: C not above`);
    }
    const swap = (counts) => [counts[1], counts[0], counts[2], counts[3], counts[5], counts[4], counts[6]];
    for (const counts of [CASES.lopsided, CASES.geneSets, CASES.screenshots, CASES.core]) {
        const one = layoutOf(counts).circles, two = layoutOf(swap(counts)).circles;
        const d = (cs, i, j) => Math.hypot(cs[i].x - cs[j].x, cs[i].y - cs[j].y);
        for (const [i, j, i2, j2] of [[0, 1, 1, 0], [0, 2, 1, 2], [1, 2, 0, 2]]) assert.ok(Math.abs(d(one, i, j) - d(two, i2, j2)) < 5e-3, `${counts}`);
        assert.ok(Math.abs(one[0].r - two[1].r) < 5e-3 && Math.abs(one[1].r - two[0].r) < 5e-3);
    }
    // a start that is flat (B and C do not meet) leaves C on the line or below, in ten variants of the counts
    for (let n = 0; n < 10; n++) {
        const [x, y, z] = [900 + 130 * n, 4000 + 300 * n, 7000 - 200 * n];
        const c = layoutOf([x, y, 700, z, 900, 0, 0]).circles;
        assert.ok(c[2].y <= c[0].y + 1e-9, `variant ${n}`);
    }
});

/** The sentence under the plot, its lines joined (they wrap at the plot's width). */
const sentenceOf = (fig) => { const n = fig.layout.annotations.find((a) => a.yref === 'paper' && a.yanchor === 'top'); return n ? n.text.replace(/<br>/g, ' ') : undefined; };

test('11. the sentence is always there with the option on, and is the right one for each outcome; an off region\'s hover has its drawn share', () => {
    const say = (counts, k = 3) => sentenceOf(D.buildFigure(plotOf(counts, k), LIGHT, { proportional: true }));
    assert.equal(say([700, 300, 200], 2), 'Areas match the counts.');
    assert.match(say(CASES.screenshots), /^Areas match the counts within 1% of the cells in the sets\.$/);
    // V2: the lopsided counts, which three circles draw to 2% with regions off, three ellipses draw within 1%
    assert.match(say(CASES.lopsided), /^Areas match the counts within 1% of the cells in the sets, drawn with ellipses\.$/);
    assert.match(say(CASES.core), /^† marks a region drawn off scale\. Areas are approximate, within \d+% of the cells in the sets\.( Drawn too (large|small): [^.]+\.)+$/);
    assert.ok(!say(CASES.core).includes('ellipses'), 'a circle layout does not say ellipses');
    // the note is there when a † is, and only then: no label, no †, no note
    const quiet = sentenceOf(D.buildFigure(plotOf(CASES.core), LIGHT, { proportional: true, labels: 'none' }));
    assert.match(quiet, /^Areas are approximate, within \d+%/);
    assert.ok(!quiet.includes('†'));
    assert.ok(!say(CASES.screenshots).includes('†'));
    assert.match(say(CASES.allPairsNoTriple), /^† marks a region drawn off scale\. Areas do not follow the counts well \(within 13%\)\. Not drawn: A and B only, 300 cells\.$/);
    assert.equal(sentenceOf(D.buildFigure(plotOf(CASES.lopsided), LIGHT)), undefined, 'the fixed layout says nothing');
    const fig = D.buildFigure(plotOf(CASES.core), LIGHT, { proportional: true });
    const off = layoutOf(CASES.core).regions.filter((r) => r.off);
    assert.ok(off.length > 0);
    for (const r of off) assert.match(fig.data[0].hovertext[r.code - 1], /drawn [\d.]+% of the area, [\d.]+% of the cells/);
    assert.match(fig.data[0].hovertext[0], /drawn [\d.]+% of the area/);
});

/** Every non-empty region's count: the region's text, a leader annotation at its pole, or the Not drawn line. */
function counted(plot, fig) {
    const out = new Map();
    plot.regions.forEach((r, i) => {
        if (!(r.count > 0)) return;
        const code = r.key.reduce((a, v, s) => a + (v ? 1 << s : 0), 0);
        const text = fig.data[0].text[i];
        const x = fig.data[0].x[i], y = fig.data[0].y[i];
        const leader = fig.layout.annotations.find((n) => n.showarrow && Math.abs(n.x - x) < 1e-9 && Math.abs(n.y - y) < 1e-9);
        const line = sentenceOf(fig);
        out.set(code, text ? 'inside' : leader ? 'leader' : (line && /Not drawn/.test(line) ? 'listed' : null));
    });
    return out;
}

test('12. every region with cells has its count: inside, on a leader, or in the Not drawn line, at 720 by 540 and at 320 by 280', () => {
    for (const [name, counts] of Object.entries(CASES)) {
        for (const [width, height] of [[720, 540], [320, 280]]) {
            const plot = plotOf(counts);
            const fig = D.buildFigure(plot, LIGHT, { proportional: true, width, height });
            for (const [code, where] of counted(plot, fig)) assert.ok(where, `${name} at ${width}: region ${code} has no count`);
        }
    }
    // a small plot cannot hold the labels inside: they go on leaders, none is dropped
    const tiny = plotOf([10000, 10000, 5000, 10000, 5000, 5000, 1]);
    const narrow = D.buildFigure(tiny, LIGHT, { proportional: true, width: 150, height: 130 });
    const where = [...counted(tiny, narrow).values()];
    assert.ok(where.includes('leader') && where.every(Boolean), `at 150 px: ${where}`);
});

test('13. leaders do not collide: no two labels\' boxes meet, and none meets a set\'s name', () => {
    const boxesOf = (fig, width, height, plot) => {
        const proportionalPx = Math.min((width - 32) / (fig.layout.xaxis.range[1] - fig.layout.xaxis.range[0]), (height - 16 - fig.layout.margin.b) / (fig.layout.yaxis.range[1] - fig.layout.yaxis.range[0]));
        const boxes = [];
        for (const n of fig.layout.annotations) {
            if (!n.showarrow) continue;
            const lines = n.text.split('<br>'), w = (maxOf(lines.map((l) => l.length)) * 7.2) / proportionalPx, h = (lines.length * 16 + 4) / proportionalPx;
            const px = n.x + n.ax / proportionalPx, py = n.y - n.ay / proportionalPx;
            boxes.push({ x0: n.xanchor === 'left' ? px : px - w, x1: n.xanchor === 'left' ? px + w : px, y0: py - h / 2, y1: py + h / 2, name: false });
        }
        void plot;
        return boxes;
    };
    const meet = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
    for (const counts of [CASES.core, CASES.equal, CASES.geneSets, [10000, 10000, 5000, 10000, 5000, 5000, 1]]) {
        const plot = plotOf(counts);
        const fig = D.buildFigure(plot, LIGHT, { proportional: true, width: 320, height: 280 });
        const boxes = boxesOf(fig, 320, 280, plot);
        for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) assert.ok(!meet(boxes[i], boxes[j]), `${counts}: leaders ${i} and ${j}`);
    }
    // the placement itself, with obstacles standing in the names' places
    const items = Array.from({ length: 8 }, (_, i) => ({ code: i + 1, at: [0.1 * i, 0.05 * i], chars: 12, lines: 2 }));
    const obstacles = [{ x0: -2, x1: -0.5, y0: 1.0, y1: 1.2 }];
    const placed = D.placeLeaders(items, { lo: [-1, -1], hi: [1, 1], px: 100, obstacles });
    for (let i = 0; i < placed.length; i++) {
        for (const o of obstacles) assert.ok(!meet(placed[i].box, o));
        for (let j = i + 1; j < placed.length; j++) assert.ok(!meet(placed[i].box, placed[j].box));
    }
});

test('14. a label place is inside its region: exactly the circles of its code contain it, for every drawn region', () => {
    for (const [name, counts] of Object.entries(CASES)) {
        const layout = layoutOf(counts);
        for (const r of layout.regions) {
            if (!r.exists) continue;
            const inside = layout.circles.reduce((m, c, s) => m | (inShape(c, r.pole.x, r.pole.y) ? 1 << s : 0), 0);
            assert.equal(inside, r.code, `${name} region ${r.code}`);
        }
    }
});

test('15. the set\'s size is in its name, in both Venn layouts', () => {
    for (const proportional of [false, true]) {
        const plot = plotOf(CASES.geneSets);
        const names = D.buildFigure(plot, LIGHT, { proportional }).layout.annotations.filter((a) => /^[ABC] · /.test(a.text)).map((a) => a.text);
        assert.deepEqual(names, plot.sets.map((s) => `${s.letter} · ${s.name} (${s.size.toLocaleString('en-US')})`));
    }
    const big = plotOf([6671, 0, 0, 0, 0, 0, 0], 1);
    big.sets[0].name = 'in Old';
    assert.equal(D.buildFigure(big, LIGHT).layout.annotations.find((a) => /^A · /.test(a.text)).text, 'A · in Old (6,671)');
});

test('the fit stays in its budget and is memoised, held as the work it does and not as the time it takes: arrangements and curve evaluations per fit, and the same object the second time', () => {
    // Before: the median cold fit under 250 ms and none over a second, as CPU time (about 30 ms alone). CPU time still moved with the load of the
    // machine (a median of 267 ms at load 26 to 36, on a fit whose work had not changed), so the cost is held as what it is made of, which load
    // cannot move, as V2 h does for the ellipse fit. Measured on these counts: 6,960 to 10,080 arrangements per fit (median about 9,300) and
    // 1.24 to 1.28 million curve evaluations; each bound is a quarter above the largest.
    const work = [], summary = [];
    for (const [name, counts] of Object.entries(CASES)) {
        const fresh = counts.map((v) => v + 7919);   // counts no earlier test used, so the memo is cold
        const first = layoutOf(fresh);
        const second = layoutOf(fresh);
        summary.push(`${name} ${first.work}/${first.scans}`);
        work.push(first.work);
        assert.ok(first.work <= 12600, `${name}: ${first.work} arrangements`);
        assert.ok(first.scans <= 1600000, `${name}: ${first.scans} curve evaluations`);
        assert.equal(second, first, `${name} again: the memoised layout is the same object, nothing is fitted`);
    }
    work.sort((x, y) => x - y);
    assert.ok(work[Math.floor(work.length / 2)] <= 11600, `median ${work[Math.floor(work.length / 2)]} arrangements`);
    console.log(`# fit work (arrangements/curve evaluations): ${summary.join(', ')}`);
});

// ================================================================================================ V2: ellipses (0.8.3)

/** Ellipses whose pairs cross in four points, nested ones, and a thin overlap: the arrangement's areas against a count of grid points. */
const ELLIPSES = {
    fourCrossings: [{ x: 0, y: 0, a: 1, b: 0.4, phi: 0 }, { x: 0, y: 0, a: 1, b: 0.4, phi: Math.PI / 2 }, { x: 0.3, y: 0.5, a: 0.8, b: 0.5, phi: 0.7 }],
    nested: [{ x: 0, y: 0, a: 1, b: 0.6, phi: 0.3 }, { x: 0.1, y: 0, a: 0.5, b: 0.25, phi: 0.3 }, { x: 0.8, y: 0, a: 0.3, b: 0.3, phi: 0 }],
    thin: [{ x: 0, y: 0, a: 1, b: 0.5, phi: 0 }, { x: 1.97, y: 0, a: 1, b: 0.5, phi: 0 }, { x: 0.9, y: -1.2, a: 1, b: 0.5, phi: 1.2 }],
    mixed: [{ x: 0, y: 0, r: 1 }, { x: 1, y: 0.2, a: 1.2, b: 0.5, phi: 0.4 }, { x: 0.5, y: -0.7, a: 0.6, b: 0.6, phi: 0 }]
};

test('V2 a. the arrangement of ellipses (and of ellipses with circles): every region\'s area is a count of grid points, within 0.5% of the total', () => {
    for (const [name, shapes] of Object.entries(ELLIPSES)) {
        const ar = E.arrange(shapes), total = ar.areas.reduce((a, v) => a + v, 0), grid = gridShares(shapes, 700);
        for (let code = 1; code < 8; code++) assert.ok(Math.abs(ar.areas[code] / total - grid[code]) < 0.005, `${name} region ${code}: ${ar.areas[code] / total} against ${grid[code]}`);
        // a region has area exactly when an arc bounds it
        for (let code = 1; code < 8; code++) assert.equal(ar.exists[code], ar.areas[code] > 0, `${name} existence of ${code}`);
    }
    // the crossings themselves: two ellipses at right angles cross in four points, and a lens of two ellipses has the area of the grid's
    const four = E.arrange(ELLIPSES.fourCrossings.slice(0, 2));
    assert.equal(four.arcs[3].length, 4, 'four arcs bound the overlap of two crossed ellipses');
});

test('V2 b. a circle layout is unchanged by the ellipse code: the same areas as the closed form of two circles', () => {
    const ar = E.arrange([{ x: 0, y: 0, r: 1 }, { x: 1.3, y: 0, r: 0.8 }]);
    assert.ok(Math.abs(ar.areas[3] - E.lensArea(1, 0.8, 1.3)) < 1e-12);
});

test('V2 c. counts three circles miss, three ellipses draw: within 1%, drawn with ellipses, with the sentence saying so', () => {
    for (const name of ['equal', 'lopsided', 'geneSets', 'screenshotsSmallA']) {
        const layout = layoutOf(CASES[name]);
        assert.equal(layout.shape, 'ellipses', name);
        assert.ok(layout.diagError <= 0.01, `${name} ${layout.diagError}`);
        assert.equal(layout.outcome, 'exact');
        const fig = D.buildFigure(plotOf(CASES[name]), LIGHT, { proportional: true });
        assert.equal(fig.layout.shapes.filter((s) => s.type === 'path').length, 3, 'three ellipses are three paths');
        assert.equal(fig.layout.shapes.filter((s) => s.type === 'circle').length, 0);
        assert.match(sentenceOf(fig), /[dD]rawn with ellipses\.$/);
    }
    // what the circles reach on the same counts, with the shapes limited to circles (the cap on the ratio: none, so the first stage's result)
    assert.ok(layoutOf(CASES.equal).circleDiagError > 0.05, 'three circles are off by more than 5% on seven equal regions');
});

test('V2 d. the ratio of an ellipse\'s axes stays within 2.5, in every case', () => {
    for (const [name, counts] of Object.entries(CASES)) {
        for (const c of layoutOf(counts).circles) {
            const a = c.a === undefined ? c.r : c.a, b = c.b === undefined ? c.r : c.b;
            if (a > 0 && b > 0) assert.ok(Math.max(a, b) / Math.min(a, b) <= E.ASPECT_MAX + 1e-9, `${name}`);
        }
    }
});

test('V2 e. circles are kept when they are good, and when ellipses do not halve their error', () => {
    for (const name of ['screenshots', 'twoDisjointThirdApart', 'insideAndApart', 'nested']) assert.equal(layoutOf(CASES[name]).shape, 'circles', name);
    // a large core: ellipses cannot draw it without cutting a region in two, so the circles' picture stays, with its off regions named
    const core = layoutOf(CASES.core);
    assert.equal(core.shape, 'circles');
    assert.ok(core.regions.some((r) => r.off));
    const fig = D.buildFigure(plotOf(CASES.core), LIGHT, { proportional: true });
    assert.ok(!/ellipses/.test(sentenceOf(fig)));
    assert.equal(fig.layout.shapes.filter((s) => s.type === 'circle').length, 3);
});

test('V2 f. ellipses keep the rules: a region without cells has no area, none of a region with cells is cut in two, and the position is canonical', () => {
    for (const [name, counts] of Object.entries(CASES)) {
        const layout = layoutOf(counts);
        if (layout.shape !== 'ellipses') continue;
        for (const r of layout.regions) {
            if (!(counts[r.code - 1] > 0)) assert.equal(r.area, 0, `${name} region ${r.code} has no cells`);
            else assert.ok(r.exists, `${name} region ${r.code} is drawn`);
        }
        const ar = E.arrange(layout.circles);
        for (let code = 1; code < 8; code++) assert.ok(ar.pieces[code] <= 1, `${name} region ${code} in ${ar.pieces[code]} pieces`);
        const [a, b, c] = layout.circles;
        assert.ok(Math.abs(a.y - b.y) < 1e-9 && b.x >= a.x - 1e-9 && c.y <= a.y + 1e-9, `${name} position`);
    }
});

test('V2 g. the sets lie where the equal-circle Venn has them, and ellipses leave each set on its side', () => {
    for (const name of ['equal', 'lopsided', 'geneSets']) {
        const [a, b, c] = layoutOf(CASES[name]).circles;
        assert.ok(a.x < b.x && c.y < Math.min(a.y, b.y), `${name}: A left, B right, C below`);
    }
});

test('V2 h. the ellipse fit stays in its budget, held as the work it does and not as the time it takes: arrangements per fit, and crossing-scan evaluations per arrangement', () => {
    // 0.8.3 measured under run-timed: median 77 ms, worst about 293 ms per fit (design-next/venn-area-082.md, 9). Wall time and CPU time both inflate
    // on a machine at load 40 (shared cores and caches, more for the larger code: a ratio of ellipse to circle arrangements went from 6.5 to 8.9), so
    // the cost is held as what it is made of, which load cannot move: how many arrangements a fit makes, and how many curve evaluations each makes.
    const work = [], perArrangement = [];
    for (const name of ['equal', 'lopsided', 'geneSets', 'core']) {
        const layout = layoutOf(CASES[name].map((v) => v + 6007));
        work.push(layout.work);
        perArrangement.push(layout.scans / layout.work);
        // measured on these counts: 8,600 to 9,700 arrangements per fit; the bound is a quarter above the largest
        assert.ok(layout.work <= 12500, `${name}: ${layout.work} arrangements`);
    }
    work.sort((x, y) => x - y);
    assert.ok((work[1] + work[2]) / 2 <= 11500, `median ${(work[1] + work[2]) / 2} arrangements`);   // measured 9,400
    perArrangement.sort((x, y) => x - y);
    // measured up to 145 evaluations per arrangement (three pairs of curves at 72 samples each, with the circle fit's arrangements, which scan nothing, in the mean); four times the samples is about 500
    assert.ok(perArrangement[perArrangement.length - 1] <= 175, `${perArrangement[perArrangement.length - 1].toFixed(0)} curve evaluations per arrangement`);
    console.log(`# ellipse fit work: ${work.join(', ')} arrangements; ${perArrangement.map((v) => v.toFixed(0)).join(', ')} curve evaluations each`);
});

test('V2 i. a plot whose circles already fit, or that no shapes can draw, is drawn exactly as before ellipses: the whole figure equals the one recorded from 8492e2af', () => {
    const recorded = JSON.parse(readFileSync(new URL('./fixtures/venn-082-figures.json', import.meta.url), 'utf8'));
    for (const name of Object.keys(recorded.counts)) {
        const fig = JSON.parse(JSON.stringify(D.buildFigure(plotOf(recorded.counts[name]), LIGHT, { proportional: true })));
        assert.deepEqual(fig, recorded[name], name);
    }
    assert.deepEqual(JSON.parse(JSON.stringify(D.buildFigure(plotOf([700, 300, 200], 2), LIGHT, { proportional: true }))), recorded.twoSets, 'two sets');
});
