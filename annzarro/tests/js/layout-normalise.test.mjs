/**
 * The normal form of the layout (n-ary splits, rows, chooser rows) and the pure operations that end in it.
 *
 * Run:  node --test annzarro/tests/js/layout-normalise.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { normaliseLayout, savedLayout, viewVersion, removeLeaf, insertBeside, splitAt } from '../../../static/js/utils/layout-tree.js';

const T = (id) => ({ type: 'tile', id });
const C = () => ({ type: 'selector' });
const S = (direction, kids, shares) => ({
    type: 'split', direction, children: kids,
    panes: kids.map((_, i) => ({ percentage: shares ? shares[i] : 100 / kids.length }))
});
const H = (kids, shares) => S('horizontal', kids, shares);
const V = (kids, shares) => S('vertical', kids, shares);
const BOTTOM = C();
const clone = (x) => JSON.parse(JSON.stringify(x));

const tilesOf = (n) => (!n ? [] : n.type === 'tile' ? [n.id] : n.type === 'split' ? n.children.flatMap(tilesOf) : []);
const leavesOf = (n) => (!n ? [] : n.type === 'split' ? n.children.flatMap(leavesOf) : [n.type === 'tile' ? n.id : 'chooser']);

/** N1 to N4 on a row list. */
function invariants(rows, where = '') {
    const check = (node, parentDir, top) => {
        if (node.type === 'split') {
            assert.ok(node.children.length >= 2, `N1 ${where}`);
            assert.equal(node.panes.length, node.children.length, `N1 panes ${where}`);
            assert.ok(node.panes.every((p) => p.percentage > 0), `N1 positive ${where}`);
            assert.ok(Math.abs(node.panes.reduce((s, p) => s + p.percentage, 0) - 100) < 1e-6, `N1 sum ${where}`);
            assert.notEqual(node.direction, parentDir, `N2 ${where}`);
            if (top) assert.equal(node.direction, 'horizontal', `N3 ${where}`);
            node.children.forEach((c) => check(c, node.direction, false));
        }
        if (!top) assert.equal(node.height, undefined, `N4 ${where}`);
    };
    rows.forEach((r) => check(r, null, true));
}

/** Every ordered tree of k leaves; the leaves at the indexes in `choosers` are choosers. */
function* trees(k, next = { n: 0 }, choosers = new Set()) {
    if (k === 1) {
        const i = next.n++;
        yield choosers.has(i) ? C() : T(`t${i}`);
        next.n--;
        return;
    }
    // compositions of k into 2 or more parts
    function* comps(left, parts) {
        if (left === 0) { if (parts.length >= 2) yield parts; return; }
        for (let p = 1; p <= left; p++) yield* comps(left - p, parts.concat(p));
    }
    for (const parts of comps(k, [])) {
        for (const dir of ['horizontal', 'vertical']) {
            const build = function* (i, acc, used) {
                if (i === parts.length) { yield S(dir, acc.map(clone)); return; }
                const saved = next.n;
                next.n = used;
                for (const t of trees(parts[i], next, choosers)) yield* build(i + 1, acc.concat([t]), used + parts[i]);
                next.n = saved;
            };
            yield* build(0, [], next.n);
        }
    }
}

const corpus = [];
for (let k = 1; k <= 5; k++) {
    for (const choosers of [new Set(), new Set([1]), new Set([0, k - 1])]) {
        for (const t of trees(k, { n: 0 }, choosers)) corpus.push(t);
    }
}

test('the corpus is not empty and covers n-ary trees', () => {
    assert.ok(corpus.length > 500);
});

test('normal form: N1 to N4 hold, the pass is idempotent and bit-equal, leaves are kept, the input is not changed', () => {
    for (const tree of corpus) {
        const before = leavesOf(tree);
        for (const height of [undefined, 1000]) {
            const input = [height ? { ...clone(tree), height } : clone(tree), clone(BOTTOM)];
            const frozen = JSON.stringify(input);
            const once = normaliseLayout(input);
            assert.equal(JSON.stringify(input), frozen, 'input untouched');
            invariants(once.slice(0, -1), JSON.stringify(tree));
            assert.deepEqual(normaliseLayout(once), once, 'idempotent');
            assert.equal(JSON.stringify(normaliseLayout(once)), JSON.stringify(once), 'bit-equal');
            assert.deepEqual(once.slice(0, -1).flatMap(leavesOf).sort(), before.slice().sort(), 'every leaf once');
            assert.equal(once[once.length - 1].type, 'selector', 'the bottom chooser stays last');
        }
    }
});

test('flatten keeps the fractions, three levels deep', () => {
    const h = normaliseLayout([H([T('A'), H([T('B'), H([T('C'), T('D')], [50, 50])], [50, 50])], [50, 50])]);
    assert.deepEqual(h[0].children.map((c) => c.id), ['A', 'B', 'C', 'D']);
    assert.deepEqual(h[0].panes.map((p) => p.percentage), [50, 25, 12.5, 12.5]);
    const flat = normaliseLayout([H([T('A'), H([T('B'), T('C')], [50, 50])], [50, 50])]);
    assert.deepEqual(flat[0].panes.map((p) => p.percentage), [50, 25, 25]);
});

test('a lifted pane keeps its own controlsVisible', () => {
    const inner = H([T('B'), T('C')], [50, 50]);
    inner.panes[0].controlsVisible = false;
    const h = normaliseLayout([H([T('A'), inner], [50, 50])]);
    assert.equal(h[0].panes[1].controlsVisible, false);
    assert.equal(h[0].panes[2].controlsVisible, undefined);
});

test('release: a stack as a row is rows with their share of its height', () => {
    const rows = normaliseLayout([{ ...V([T('A'), T('B')], [30, 70]), height: 1000 }, BOTTOM]);
    assert.deepEqual(rows.slice(0, 2), [{ ...T('A'), height: 300 }, { ...T('B'), height: 700 }]);
    const none = normaliseLayout([V([T('A'), T('B')]), BOTTOM]);
    assert.deepEqual(none.slice(0, 2), [T('A'), T('B')]);
    assert.equal(none[0].height, undefined);
});

test('release is recursive: closing the beside panel of a deep stack makes rows in one call', () => {
    const h = [H([T('X'), V([T('A'), V([T('B'), T('C')])])]), BOTTOM];
    const after = removeLeaf(h, 'X');
    assert.deepEqual(after.map((n) => n.id || n.type), ['A', 'B', 'C', 'selector']);
    invariants(after.slice(0, -1));
});

test('savedLayout drops chooser rows but the bottom chooser; a layout without one gets none', () => {
    assert.deepEqual(savedLayout([T('A'), C(), T('B'), BOTTOM]).map((n) => n.type), ['tile', 'tile', 'selector']);
    assert.deepEqual(savedLayout([T('A'), C()]).map((n) => n.type), ['tile', 'selector']);
    assert.deepEqual(savedLayout([T('A'), C(), T('B')]).map((n) => n.type), ['tile', 'tile']);
});

test('splitAt: stacked on a full-width panel in a middle row is a chooser row; the source row is untouched', () => {
    const h = [{ ...T('A'), height: 500 }, { ...T('B'), height: 400 }, BOTTOM];
    const after = splitAt(h, 'A', 'vertical');
    assert.deepEqual(after, [{ ...T('A'), height: 500 }, C(), { ...T('B'), height: 400 }, BOTTOM]);
});

test('splitAt: stacked on the last row shows the bottom chooser and changes nothing', () => {
    assert.deepEqual(splitAt([T('A'), T('B'), BOTTOM], 'B', 'vertical'), { bottom: true });
});

test('splitAt: stacked beside something is a stack in its slot; side by side adds a pane', () => {
    const h = [{ ...H([T('X'), T('A')], [40, 60]), height: 700 }, BOTTOM];
    const stacked = splitAt(h, 'A', 'vertical');
    assert.deepEqual(stacked[0].children[1], V([T('A'), C()], [50, 50]));
    assert.deepEqual(stacked[0].panes.map((p) => p.percentage), [40, 60]);
    assert.equal(stacked[0].height, 700);
    const wide = splitAt([T('A'), BOTTOM], 'A', 'horizontal');
    assert.deepEqual(wide[0].children, [T('A'), C()]);
    assert.equal(splitAt([T('A')], 'nobody', 'horizontal'), null);
});

test('order independence: three side by side splits end in equal panes whichever panel is split', () => {
    const permutations = (list) => (list.length <= 1 ? [list] : list.flatMap((x, i) => permutations([...list.slice(0, i), ...list.slice(i + 1)]).map((p) => [x, ...p])));
    const results = [];
    for (const order of permutations([0, 1, 2])) {
        // order[i]: which existing panel (by age) is split at step i; a new panel is added to its right
        let h = [T('p0'), BOTTOM];
        const ids = ['p0'];
        order.forEach((which, step) => {
            const target = ids[Math.min(which, ids.length - 1)];
            const id = `p${step + 1}`;
            h = insertBeside(h, target, 'right', T(id));
            ids.push(id);
        });
        assert.equal(h[0].children.length, 4);
        h[0].panes.forEach((p) => assert.ok(Math.abs(p.percentage - 25) < 1e-9, JSON.stringify(h[0].panes)));
        results.push(h[0].children.map((c) => c.id).sort());
    }
    results.forEach((r) => assert.deepEqual(r, results[0]));
    // from 60 / 40, two insertions in either order give equal new shares
    const base = [H([T('A'), T('B')], [60, 40]), BOTTOM];
    const one = insertBeside(insertBeside(base, 'A', 'right', T('X')), 'A', 'right', T('Y'));
    const two = insertBeside(insertBeside(base, 'B', 'left', T('Y')), 'B', 'left', T('X'));
    const shareOf = (h, id) => h[0].panes[h[0].children.findIndex((c) => c.id === id)].percentage;
    assert.ok(Math.abs(shareOf(one, 'X') - shareOf(one, 'Y')) < 1e-9);
    assert.ok(Math.abs(shareOf(two, 'X') - shareOf(two, 'Y')) < 1e-9);
    assert.ok(Math.abs(shareOf(one, 'X') - 25) < 1e-9);
});

test('insert then remove returns the other shares', () => {
    const base = [H([T('A'), T('B')], [30, 70]), BOTTOM];
    const grown = insertBeside(base, 'B', 'right', T('N'));
    assert.equal(grown[0].children.length, 3);
    const back = removeLeaf(grown, 'N');
    assert.ok(back[0].panes.every((p, i) => Math.abs(p.percentage - [30, 70][i]) < 1e-9), JSON.stringify(back[0].panes));
});

test('insertBeside: a stacked insert on a full-width panel is a new row; the node keeps its height', () => {
    const h = [{ ...T('A'), height: 500 }, BOTTOM];
    assert.deepEqual(insertBeside(h, 'A', 'bottom', { ...T('N'), height: 300 }), [{ ...T('A'), height: 500 }, { ...T('N'), height: 300 }, BOTTOM]);
    assert.deepEqual(insertBeside(h, 'A', 'top', T('N')), [T('N'), { ...T('A'), height: 500 }, BOTTOM]);
    const side = insertBeside(h, 'A', 'left', T('N'));
    assert.deepEqual(side[0].children.map((c) => c.id), ['N', 'A']);
    assert.equal(side[0].height, 500);
    assert.equal(side[0].children[1].height, undefined);
    assert.equal(insertBeside(h, 'A', 'diagonal', T('N')), null);
});

test('removeLeaf sweeps: the emptied row goes, chooser rows at the end go, a pane chooser beside a panel stays', () => {
    const rows = [T('A'), { ...H([T('B'), C()]), height: 400 }, T('D'), BOTTOM];
    assert.deepEqual(removeLeaf(rows, 'B').map((n) => n.id || n.type), ['A', 'D', 'selector'], 'the row that held B and a chooser');
    assert.deepEqual(removeLeaf([T('A'), C(), T('D'), BOTTOM], 'D').map((n) => n.id || n.type), ['A', 'selector'], 'a chooser row at the end');
    const stays = removeLeaf([H([T('A'), T('B'), C()]), BOTTOM], 'B');
    assert.deepEqual(stays[0].children.map((c) => c.id || c.type), ['A', 'selector']);
    assert.deepEqual(removeLeaf([H([T('A'), C()]), T('Z'), BOTTOM], [0, 1]).map((n) => n.id || n.type), ['A', 'Z', 'selector'], 'a chooser removed by its path');
    assert.equal(removeLeaf([T('A')], 'nobody'), null);
});

test('a closed panel in a split: the siblings take its room in proportion', () => {
    const after = removeLeaf([H([T('A'), T('B'), T('C')], [20, 30, 50]), BOTTOM], 'B');
    assert.deepEqual(after[0].panes.map((p) => Math.round(p.percentage * 1e6) / 1e6), [28.571429, 71.428571]);
});

test('viewVersion: 1 for two-way splits, 2 with a three-way one anywhere', () => {
    assert.equal(viewVersion([H([T('A'), V([T('B'), T('C')])]), BOTTOM]), 1);
    assert.equal(viewVersion([H([T('A'), T('B'), T('C')]), BOTTOM]), 2);
    assert.equal(viewVersion([H([T('A'), V([T('B'), T('C'), T('D')])]), BOTTOM]), 2);
    assert.equal(viewVersion([]), 1);
});

// every shipped panel set and the compat corpus
const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..', '..');
function jsonFiles(dir) {
    return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? jsonFiles(path.join(dir, e.name)) : e.name.endsWith('.json') ? [path.join(dir, e.name)] : []));
}
const hierarchies = [];
for (const dir of ['docs/_static/panelsets', 'annzarro/tests/compat']) {
    for (const file of jsonFiles(path.join(ROOT, dir))) {
        let data;
        try { data = JSON.parse(fs.readFileSync(file, 'utf8')); } catch { continue; }
        const hierarchy = (data.view && data.view.layout && data.view.layout.hierarchy) || (data.layout && data.layout.hierarchy);
        if (Array.isArray(hierarchy)) hierarchies.push([path.relative(ROOT, file), hierarchy]);
    }
}

test('shipped panel sets and the compat corpus load into the normal form with every panel', () => {
    assert.ok(hierarchies.length > 20, `found ${hierarchies.length}`);
    for (const [name, hierarchy] of hierarchies) {
        const saved = savedLayout(hierarchy);
        invariants(saved.filter((n) => n.type !== 'selector'), name);
        assert.deepEqual(saved.flatMap(tilesOf).sort(), hierarchy.flatMap(tilesOf).sort(), name);
        assert.deepEqual(savedLayout(saved), saved, `${name} idempotent`);
    }
});
