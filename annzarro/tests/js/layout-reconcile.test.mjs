/**
 * The layout reconciler (ui/layout-dom.js) on a small fake DOM: the page is built from a hierarchy, what is already on it is
 * moved and not built again, and describing the result gives the hierarchy back.
 *
 * Run:  node --test annzarro/tests/js/layout-reconcile.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

class El {
    constructor(tag) {
        this.tag = tag;
        this._children = [];
        this.parentElement = null;
        this.dataset = {};
        this.cls = new Set();
        this.vars = {};
        this.style = { setProperty: (k, v) => { this.vars[k] = v; }, getPropertyValue: (k) => this.vars[k] || '' };
        this.classList = {
            contains: (c) => this.cls.has(c),
            add: (c) => this.cls.add(c),
            remove: (c) => this.cls.delete(c)
        };
        this.moves = 0;
    }
    set className(value) { this.cls = new Set(value.split(/\s+/).filter(Boolean)); }
    get className() { return [...this.cls].join(' '); }
    get children() { return this._children.slice(); }
    get firstElementChild() { return this._children[0] || null; }
    _index() { return this.parentElement ? this.parentElement._children.indexOf(this) : -1; }
    get nextElementSibling() { return this.parentElement ? this.parentElement._children[this._index() + 1] || null : null; }
    get previousElementSibling() { return this.parentElement ? this.parentElement._children[this._index() - 1] || null : null; }
    get nextSibling() { return this.nextElementSibling; }
    contains(other) { for (let n = other; n; n = n.parentElement) if (n === this) return true; return false; }
    querySelector() { return null; }
    querySelectorAll() { return []; }
    addEventListener() {}
    removeChild(child) { child.parentElement = null; this._children.splice(this._children.indexOf(child), 1); return child; }
    insertBefore(node, ref) {
        if (node.parentElement) node.parentElement.removeChild(node);
        node.moves += 1;
        const at = ref ? this._children.indexOf(ref) : this._children.length;
        this._children.splice(at < 0 ? this._children.length : at, 0, node);
        node.parentElement = this;
        return node;
    }
    appendChild(node) { return this.insertBefore(node, null); }
}
globalThis.Element = El;
globalThis.document = {
    createElement: (tag) => new El(tag), activeElement: null, contains: () => true, addEventListener() {}, removeEventListener() {}
};
globalThis.window = { matchMedia: () => ({ matches: true }) };

const { reconcile, describe, buildHierarchy } = await import('../../../static/js/ui/layout-dom.js');
const { normaliseLayout } = await import('../../../static/js/utils/layout-tree.js');

const T = (id) => ({ type: 'tile', id });
const C = () => ({ type: 'selector' });
const S = (direction, kids, shares) => ({ type: 'split', direction, children: kids, panes: kids.map((_, i) => ({ percentage: shares ? shares[i] : 100 / kids.length })) });
const H = (kids, shares) => S('horizontal', kids, shares);
const V = (kids, shares) => S('vertical', kids, shares);
const bottom = () => ({ type: 'selector' });

function page() {
    const container = new El('main');
    const made = [];
    const make = {
        makeTile: (id) => { const t = new El('div'); t.className = 'tile'; t.dataset.tileId = id; made.push(id); return t; },
        makeChooser: (parent) => { const c = new El('div'); c.className = 'tile-selector'; parent.appendChild(c); made.push('chooser'); }
    };
    return { container, make, made };
}
const strip = (nodes) => JSON.parse(JSON.stringify(nodes, (k, v) => (k === 'cid' ? undefined : v)));
const withHeight = (h) => h.map((n) => (n.type === 'selector' ? n : { ...n, height: 500 }));
const rowsOf = (container) => container.children.filter((c) => c.cls.has('panel-wrapper'));
const tilesIn = (container) => {
    const out = {};
    const walk = (el) => { if (el.cls.has('tile')) out[el.dataset.tileId] = el; else el.children.forEach(walk); };
    container.children.forEach(walk);
    return out;
};

test('built from an empty container: a row per node with its handle, panes with shares and handles between them', () => {
    const { container, make } = page();
    const h = withHeight([H([T('A'), T('B'), T('C')], [20, 30, 50]), T('D'), bottom()]);
    reconcile(container, h, make);
    const rows = rowsOf(container);
    assert.equal(rows.length, 2);
    assert.ok(rows[0].nextElementSibling.cls.has('split-handle') && rows[0].nextElementSibling.dataset.panelHandle === 'true');
    const split = rows[0].children[0];
    assert.equal(split.children.length, 5, 'three panes, two handles');
    assert.deepEqual(split.children.filter((c) => c.cls.has('split-pane')).map((p) => String(p.dataset.flexPercentage)), ['20', '30', '50']);
    assert.equal(rows[0].vars['--panel-height'], '500px');
    assert.deepEqual(strip(describe(container).hierarchy), strip(h.slice(0, 2)));
});

test('an unchanged row is not touched; a changed row keeps its panels and its wrapper', () => {
    const { container, make, made } = page();
    reconcile(container, withHeight([H([T('A'), T('B')]), T('D'), bottom()]), make);
    const before = rowsOf(container);
    const tiles = tilesIn(container);
    const moves = new Map([...Object.values(tiles), ...before].map((e) => [e, e.moves]));
    reconcile(container, withHeight([H([T('A'), T('B'), T('C')]), T('D'), bottom()]), make);
    const after = rowsOf(container);
    assert.equal(after[0], before[0], 'the wrapper is reused');
    assert.equal(after[1], before[1]);
    assert.equal(tilesIn(container).A, tiles.A);
    assert.equal(tilesIn(container).B, tiles.B);
    assert.equal(tilesIn(container).D, tiles.D);
    assert.equal(tiles.D.moves, moves.get(tiles.D), 'the unchanged row did not move a panel');
    assert.equal(before[1].moves, moves.get(before[1]));
    assert.deepEqual(made.sort(), ['A', 'B', 'C', 'D'], 'only the new panel was built');
});

test('shares are set in place on a row of the same arrangement', () => {
    const { container, make } = page();
    reconcile(container, withHeight([H([T('A'), T('B')], [50, 50]), bottom()]), make);
    const [row] = rowsOf(container);
    const tileA = tilesIn(container).A;
    reconcile(container, [{ ...H([T('A'), T('B')], [30, 70]), height: 640 }, bottom()], make);
    assert.equal(rowsOf(container)[0], row);
    assert.equal(tilesIn(container).A, tileA);
    assert.equal(tileA.moves, 1);
    assert.deepEqual(describe(container).hierarchy[0].panes.map((p) => p.percentage), [30, 70]);
    assert.equal(row.vars['--panel-height'], '640px');
});

test('a closed panel and its row go; the others keep their place', () => {
    const { container, make } = page();
    reconcile(container, withHeight([T('A'), T('B'), T('C'), bottom()]), make);
    const tiles = tilesIn(container);
    reconcile(container, withHeight([T('A'), T('C'), bottom()]), make);
    assert.deepEqual(Object.keys(tilesIn(container)).sort(), ['A', 'C']);
    assert.equal(tilesIn(container).C, tiles.C);
    assert.equal(rowsOf(container).length, 2);
    // every handle follows its wrapper
    assert.deepEqual(container.children.map((c) => (c.cls.has('panel-wrapper') ? 'w' : 'h')), ['w', 'h', 'w', 'h']);
});

test('a panel moved to another row keeps its element; a stack in a row is rows', () => {
    const { container, make } = page();
    reconcile(container, withHeight([H([T('A'), T('B')]), T('C'), bottom()]), make);
    const tiles = tilesIn(container);
    reconcile(container, withHeight([T('A'), H([T('B'), T('C')]), bottom()]), make);
    assert.equal(tilesIn(container).B, tiles.B);
    assert.equal(tilesIn(container).C, tiles.C);
    assert.equal(tilesIn(container).A, tiles.A);
    assert.deepEqual(strip(describe(container).hierarchy).map((n) => n.id || n.children.map((c) => c.id)), ['A', ['B', 'C']]);
});

test('choosers are transported by their cid and new ones are made', () => {
    const { container, make, made } = page();
    reconcile(container, withHeight([H([T('A'), C()]), bottom()]), make);
    const d = describe(container);
    const chooser = d.choosers[0].el;
    const tree = JSON.parse(JSON.stringify(d.hierarchy));
    // the chooser's row gains a panel: the chooser stays the same element
    tree[0] = H([T('A'), tree[0].children[1], T('Z')]);
    tree[0].height = 500;
    reconcile(container, tree, make);
    assert.equal(describe(container).choosers[0].el, chooser);
    assert.deepEqual(made.filter((m) => m === 'chooser').length, 1);
});

test('describing the result gives the hierarchy back, for every small tree', () => {
    const leaves = (n, mk) => Array.from({ length: n }, (_, i) => mk(i));
    const shapes = [];
    for (const dir of [H, V]) {
        for (let n = 2; n <= 4; n++) shapes.push(dir(leaves(n, (i) => T(`t${i}`))));
    }
    shapes.push(H([T('a'), V([T('b'), T('c')])]), H([V([T('a'), T('b'), T('c')]), T('d')]), V([H([T('a'), C()]), T('b')]),
        H([T('a'), V([T('b'), H([T('c'), T('d')])])]), H([T('a'), C(), T('b')]));
    for (const shape of shapes) {
        const h = normaliseLayout([{ ...shape, height: 500 }, T('z'), bottom()]).map((n) => (n.type === 'selector' || n.height ? n : { ...n, height: 500 }));
        const { container, make } = page();
        reconcile(container, h, make);
        assert.deepEqual(strip(describe(container).hierarchy), strip(h.slice(0, -1)), JSON.stringify(shape));
        // and a second reconcile of the same layout changes nothing
        const snapshot = JSON.stringify(strip(describe(container).hierarchy));
        const tiles = tilesIn(container);
        reconcile(container, describe(container).hierarchy, make);
        assert.equal(JSON.stringify(strip(describe(container).hierarchy)), snapshot);
        for (const [id, el] of Object.entries(tilesIn(container))) assert.equal(el, tiles[id]);
    }
});

test('buildHierarchy reads three panes and drops a chooser-only row', () => {
    const { container, make } = page();
    reconcile(container, withHeight([H([T('A'), T('B'), T('C')]), bottom()]), make);
    assert.deepEqual(buildHierarchy(rowsOf(container)[0]).children.map((c) => c.id), ['A', 'B', 'C']);
});
