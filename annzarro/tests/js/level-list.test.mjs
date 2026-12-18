/**
 * The levels list of Choose levels (static/js/ui/level-list.js), lifted out of the Count Plot's controls: ticks, the off heading,
 * the search above a long list, Tick all / Tick none / Untick empty groups, the class prefix and the slot for extra rows.
 *
 * Run:  node --test annzarro/tests/js/level-list.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { levelList } from '../../../static/js/ui/level-list.js';

class Node_ {
    constructor(tag, props = {}, kids = []) {
        this.tag = tag; this.props = props; this.children = []; this.listeners = {};
        this.className = props.class || '';
        this.checked = props.checked;
        if (props.on) for (const [e, f] of Object.entries(props.on)) this.addEventListener(e, f);
        this.append(...kids);
    }
    append(...kids) { for (const k of kids.flat()) this.children.push(typeof k === 'string' ? Object.assign(new Node_('#text'), { text: k }) : k); }
    addEventListener(e, f) { (this.listeners[e] ||= []).push(f); }
    fire(e, extra = {}) { for (const f of this.listeners[e] || []) f({ target: this, ...extra }); }
    all(pred, out = []) { if (pred(this)) out.push(this); for (const c of this.children) c.all(pred, out); return out; }
    get text() { return this.props.text || this.children.map((c) => (c.text !== undefined ? c.text : '')).join(''); }
    set text(v) { this.props.text = v; }
}
const el = (tag, props = {}, ...kids) => new Node_(tag, props, kids.flat().filter((k) => k !== null && k !== undefined));

const WORDS = { searchPlaceholder: 'Search levels', showing: (n, t) => `${n} of ${t}`, offHeading: (g) => `Off in ${g}`, openGrouping: 'Open grouping', untickEmpty: 'Untick empty groups', untickEmptyTitle: 'x' };
const row = (id, over = {}) => ({ id, label: id.toUpperCase(), ticked: true, n: 5, tickable: true, ...over });

function make(rows, over = {}) {
    const calls = [];
    const out = levelList({ el, prefix: 'ccnt', label: 'levels', shown: { rows, total: rows.length, limited: false }, rows, searchable: true, long: 200, search: '', empties: 0,
        onSearch: (t) => calls.push(['search', t]), words: WORDS, onTick: (r, on) => calls.push(['tick', r.id, on]), onOpenGrouping: () => calls.push(['open']),
        actions: { tickAll: () => calls.push(['all']), tickNone: () => calls.push(['none']), untickEmpty: () => calls.push(['empty']) }, ...over });
    return { out, calls, root: el('div', {}, ...out) };
}

test('each row is a checkbox that reports its tick; the classes carry the prefix', () => {
    const { root, calls } = make([row('a'), row('b', { ticked: false })]);
    const list = root.all((n) => n.className.split(' ').includes('ccnt-levels__list'))[0];
    assert.equal(list.children.length, 2);
    const boxes = root.all((n) => n.tag === 'input' && n.props.type === 'checkbox');
    assert.deepEqual(boxes.map((b) => b.checked), [true, false]);
    boxes[1].checked = true; boxes[1].fire('change');
    assert.deepEqual(calls, [['tick', 'b', true]]);
    assert.ok(root.all((n) => n.className.split(' ').includes('ccnt-level__label')).length === 2);
});

test('the groups that are off come under one heading with the way to their grouping, and cannot be ticked', () => {
    const { root, calls } = make([row('a'), row('o1', { off: true, offIn: 'Cell types', tickable: false, ticked: null }), row('o2', { off: true, offIn: 'Cell types', tickable: false, ticked: null })]);
    const heads = root.all((n) => n.className.split(' ').includes('ccnt-levels__off-head'));
    assert.equal(heads.length, 1);
    assert.equal(heads[0].text.startsWith('Off in Cell types'), true);
    assert.equal(root.all((n) => n.tag === 'input' && n.props.type === 'checkbox').length, 1);
    root.all((n) => n.props.data && n.props.data.action === 'open-grouping')[0].fire('click');
    assert.deepEqual(calls, [['open']]);
});

test('a long list of a grouping has a search; a short one, or a column, has none; typing reports the text', () => {
    const many = Array.from({ length: 201 }, (_, i) => row(`g${i}`));
    const long = make(many.slice(0, 3), { rows: many });
    const field = long.root.all((n) => n.props.type === 'search')[0];
    assert.ok(field);
    field.fire('input', { target: { value: 'g1' } });
    assert.deepEqual(long.calls, [['search', 'g1']]);
    assert.equal(make(many.slice(0, 3)).root.all((n) => n.props.type === 'search').length, 0);
    assert.equal(make(many.slice(0, 3), { rows: many, searchable: false }).root.all((n) => n.props.type === 'search').length, 0);
    const limited = make(many.slice(0, 3), { shown: { rows: many.slice(0, 3), total: 201, limited: true } });
    assert.equal(limited.root.all((n) => n.className.startsWith('ccnt-levels__more'))[0].text, '3 of 201');
});

test('Tick all and Tick none are always there, Untick empty groups only with empty groups, and the extra rows sit before the buttons', () => {
    const extra = el('div', { class: 'slot' });
    const { out, root, calls } = make([row('a')], { empties: 2, extra: [extra] });
    assert.ok(out.indexOf(extra) < out.length - 1 && out[out.length - 1].className.startsWith('ccnt-levels__actions'));
    const buttons = root.all((n) => n.tag === 'button' && !(n.props.data && n.props.data.action));
    assert.deepEqual(buttons.map((b) => b.text), ['Tick all', 'Tick none', 'Untick empty groups']);
    buttons.forEach((b) => b.fire('click'));
    assert.deepEqual(calls, [['all'], ['none'], ['empty']]);
    assert.equal(make([row('a')]).root.all((n) => n.tag === 'button').length, 2);
});

test('without a mode there is no New levels control and no pinned line (the Count Plot until its amendment)', () => {
    const { root } = make([row('a')]);
    assert.equal(root.all((n) => n.props.role === 'radiogroup').length, 0);
    assert.equal(root.all((n) => n.className.split(' ').includes('ccnt-levels__pinned')).length, 0);
});

test('the New levels control ends the section: two radios, the selected one checked and the only tab stop, with the help of that state', () => {
    for (const fixed of [false, true]) {
        const { root, out } = make([row('a')], { mode: { fixed, unticked: 0, onMode: () => {} } });
        assert.equal(out[out.length - 1].className, 'ccnt-levels__new', 'last in the section, under Tick all / Tick none');
        const group = root.all((n) => n.props.role === 'radiogroup')[0];
        assert.equal(group.props.aria.label, 'New levels');
        const radios = group.children;
        assert.deepEqual(radios.map((r) => r.text), ['Start ticked', 'Start unticked']);
        assert.deepEqual(radios.map((r) => r.props.aria.checked), fixed ? ['false', 'true'] : ['true', 'false']);
        assert.deepEqual(radios.map((r) => r.props.tabindex), fixed ? ['-1', '0'] : ['0', '-1']);
        assert.match(root.all((n) => n.className.includes('ccnt-levels__mode-help'))[0].text, fixed ? /Only the ticked levels are kept/ : /appear later are drawn/);
    }
});

test('a click on the other segment and the arrows ask for the swap; the selected one asks for nothing', () => {
    const asked = [];
    const { root } = make([row('a')], { mode: { fixed: false, unticked: 0, onMode: (f) => asked.push(f) } });
    const [ticked, unticked] = root.all((n) => n.props.role === 'radio');
    ticked.fire('click');
    assert.deepEqual(asked, []);
    unticked.fire('click');
    ticked.fire('keydown', { key: 'ArrowRight' });
    unticked.fire('keydown', { key: 'ArrowLeft' });
    ticked.fire('keydown', { key: 'a' });
    assert.deepEqual(asked, [true, true], 'the arrow that lands on the selected segment asks for nothing');
});

test('a fixed list pins its line above the list, naming the present levels that are not ticked when there are some', () => {
    const wording = (mode) => make([row('a')], { mode }).root.all((n) => n.className.split(' ').includes('ccnt-levels__pinned')).map((n) => n.text);
    assert.deepEqual(wording({ fixed: false, unticked: 3, onMode: () => {} }), []);
    assert.match(wording({ fixed: true, unticked: 0, onMode: () => {} })[0], /Fixed list: new levels start unticked/);
    assert.match(wording({ fixed: true, unticked: 2, onMode: () => {} })[0], /Fixed list: 2 levels of this dataset are not ticked/);
    assert.match(wording({ fixed: true, unticked: 1, onMode: () => {} })[0], /Fixed list: 1 level of this dataset is not ticked/);
    const { out } = make([row('a')], { mode: { fixed: true, unticked: 0, onMode: () => {} } });
    assert.equal(out[0].className, 'ccnt-levels__pinned', 'before the list, so it is seen without scrolling to the control');
});

const OVER_MODE = (extra = {}) => ({ fixed: false, unticked: 0, onMode: () => { throw new Error('no swap over the limit'); }, over: { cap: 500, ticked: 3, reached: false }, ...extra });

test('over the limit: the pinned line says required, the counter shows, Tick all is off with its reason, and the control is disabled on Start unticked', () => {
    const { root, out } = make([row('a', { ticked: false })], { mode: OVER_MODE() });
    assert.equal(out[0].className, 'ccnt-levels__pinned');
    assert.match(out[0].text, /Fixed list \(required\): more than 500 levels can't be drawn/);
    assert.match(root.all((n) => n.className.split(' ').includes('ccnt-levels__counter'))[0].text, /3 of at most 500 ticked/);
    const buttons = root.all((n) => n.tag === 'button');
    const all = buttons.find((b) => b.text === 'Tick all');
    assert.equal(all.props.disabled, true);
    assert.match(all.props.title, /Tick all is off/);
    assert.notEqual(buttons.find((b) => b.text === 'Tick none').props.disabled, true, 'Tick none works');
    const radios = root.all((n) => n.props.role === 'radio');
    assert.deepEqual(radios.map((r) => r.props.aria.checked), ['false', 'true']);
    assert.ok(radios.every((r) => r.props.disabled === true));
    radios[0].fire('click'); radios[0].fire('keydown', { key: 'ArrowRight' });
    assert.match(root.all((n) => n.className.includes('mode-help'))[0].text, /Over the limit only a fixed list can be kept/);
});

test('over the limit a box cannot be ticked once the cap is reached; the ticked ones stay enabled', () => {
    const { root } = make([row('a'), row('b', { ticked: false })], { mode: OVER_MODE({ over: { cap: 1, ticked: 1, reached: true } }) });
    const boxes = root.all((n) => n.tag === 'input' && n.props.type === 'checkbox');
    assert.deepEqual(boxes.map((b) => !!b.props.disabled), [false, true]);
    assert.match(boxes[1].props.title, /At most 1 levels? can be ticked/);
});

test('over the limit with a long list the search field is marked to take the focus', () => {
    const rows = Array.from({ length: 300 }, (_, i) => row(`l${i}`, { ticked: false }));
    const { root } = make(rows.slice(0, 5), { rows, mode: OVER_MODE() });
    assert.equal(root.all((n) => n.className.includes('levels__search'))[0].props.data.focus, 'first');
});

test('the Not in this dataset block lists absent levels of both sets with their state, a Forget each and Forget all; it is the same in both modes', () => {
    const calls = [];
    const absent = [{ id: 'c:old', label: 'Old', ticked: true }, { id: 'c:gone', ticked: false }];
    const texts = [];
    for (const fixed of [false, true]) {
        const { root } = make([row('a')], { mode: { fixed, unticked: 0, onMode: () => {}, absent, onForget: (id) => calls.push(['forget', id]), onForgetAll: () => calls.push(['all']) } });
        const rows = root.all((n) => n.className.split(' ').includes('ccnt-levels__absent-row'));
        texts.push(rows.map((r) => r.text));
        assert.deepEqual(rows.map((r) => r.children[0].checked), [true, false]);
        assert.ok(rows.every((r) => r.children[0].props.disabled));
        if (fixed) {
            rows[1].children[2].fire('click');
            root.all((n) => n.className.includes('forget-all'))[0].fire('click');
        }
    }
    assert.deepEqual(texts[0], texts[1]);
    assert.match(texts[0][0], /Old: ticked, not in this dataset/);
    assert.match(texts[0][1], /c:gone: unticked, not in this dataset/);
    assert.deepEqual(calls, [['forget', 'c:gone'], ['all']]);
    assert.equal(make([row('a')], { mode: { fixed: false, unticked: 0, onMode: () => {}, absent: [] } }).root.all((n) => n.className.split(' ').includes('ccnt-levels__absent')).length, 0);
});

test('the absent block counts its rows, offers Forget all only from two rows, and is a collapsed details above ten rows (Amendment 3, F4)', () => {
    const abs = (n) => Array.from({ length: n }, (_, i) => ({ id: `x${i}`, label: `X${i}`, ticked: false }));
    const draw = (n) => make([row('a')], { mode: { fixed: false, unticked: 0, onMode: () => {}, absent: abs(n), onForget: () => {}, onForgetAll: () => {} } }).root;
    const one = draw(1);
    assert.equal(one.all((n) => n.className.split(' ').includes('ccnt-levels__absent-head'))[0].text, 'Not in this dataset (1)');
    assert.equal(one.all((n) => n.className.includes('forget-all')).length, 0, 'one row: no Forget all');
    assert.equal(draw(2).all((n) => n.className.includes('forget-all')).length, 1);
    assert.deepEqual(draw(1).all((n) => n.className.includes('levels__forget') && !n.className.includes('forget-all')).map((n) => n.props.aria.label), ['Forget X0'], 'Forget <name>');
    assert.equal(draw(10).all((n) => n.tag === 'details').length, 0);
    const many = draw(11);
    assert.equal(many.all((n) => n.tag === 'details').length, 1, 'above ten rows the block is collapsed');
    assert.equal(many.all((n) => n.className.split(' ').includes('ccnt-levels__absent-row')).length, 11, 'every row is still there');
});

test('every row carries the shared az-level classes beside the panel prefix (one stylesheet for all panels)', () => {
    for (const prefix of ['ccnt', 'cgene', 'sub']) {
        const rows = [row('a'), row('b', { empty: true, n: 0 })];
        const out = levelList({ el, prefix, label: 'levels', shown: { rows, total: 2, limited: false }, rows, searchable: true, long: 1, search: '', empties: 0,
            onSearch: () => {}, words: WORDS, onTick: () => {}, onOpenGrouping: () => {}, actions: { tickAll: () => {}, tickNone: () => {}, untickEmpty: () => {} } });
        const root = el('div', {}, ...out);
        const has = (cls) => root.all((n) => typeof n.className === 'string' && n.className.split(' ').includes(cls));
        for (const name of ['levels__list', 'level', 'level__tick', 'level__label', 'level__n', 'levels__search', 'levels__actions']) {
            assert.ok(has(`az-${name}`).length >= 1, `${prefix}: az-${name}`);
            assert.ok(has(`${prefix}-${name}`).length >= 1, `${prefix}-${name} kept`);
        }
        assert.equal(has('az-level').length, 2);
        assert.equal(has('az-level--empty').length, 1);
    }
});

// ---- ui/keep-view.js: a tick draws the body again; the lists, the focus and the closed sections stay where they were
import { createViewKeeper } from '../../../static/js/ui/keep-view.js';

class Fake {
    constructor(tag, { cls = '', id, rows = 0, height = 0, kids = [], text = '' } = {}) {
        Object.assign(this, { tag, cls, kids, text, open: true, disabled: false, parent: null, scrollHeight: height, clientHeight: height ? 100 : 0 });
        this.dataset = id === undefined ? {} : { id };
        this._top = 0;
        this.focused = 0;
        for (const k of kids) k.parent = this;
    }
    get textContent() { return this.text; }
    get scrollTop() { return this._top; }
    set scrollTop(v) { this._top = Math.max(0, Math.min(v, Math.max(0, this.scrollHeight - this.clientHeight))); }
    all(out = []) { for (const k of this.kids) { out.push(k); k.all(out); } return out; }
    matches(sel) {
        return sel.split(',').map((s) => s.trim()).some((s) => s === this.tag || (s.startsWith('.') && this.cls.split(' ').includes(s.slice(1))) || (s === '[data-id]' && this.dataset.id !== undefined));
    }
    querySelectorAll(sel) { return this.all().filter((e) => e.matches(sel)); }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
    closest(sel) { for (let e = this; e; e = e.parent) if (e.matches(sel)) return e; return null; }
    contains(e) { for (let n = e; n; n = n.parent) if (n === this) return true; return false; }
    focus() { this.ownerDocument.activeElement = this; }
}
const fakeRow = (id) => new Fake('li', { id, kids: [new Fake('input')] });
/** A body: optional controls before the list (a pinned button), the list of `ids` rows, the host scrollable by `hostHeight`. */
function body(ids, { before = 0, listHeight = 600, hostHeight = 0, open = true } = {}) {
    const lead = Array.from({ length: before }, () => new Fake('button'));
    const list = new Fake('ul', { cls: 'az-levels__list', height: listHeight, kids: ids.map(fakeRow) });
    const section = new Fake('details', { kids: [new Fake('summary', { text: 'Levels' }), list] });
    section.open = open;
    const host = new Fake('div', { height: hostHeight, kids: [...lead, section] });
    const doc = { activeElement: null };
    for (const e of [host, ...host.all()]) e.ownerDocument = doc;
    return { host, list, section, doc };
}

test('keep-view: the scrolled list and the focused box of a level stay across a redraw that adds a control before the list', () => {
    const first = body(['a', 'b', 'c', 'd']);
    const keeper = createViewKeeper(first.host);
    first.list.scrollTop = 120;
    first.list.querySelectorAll('input')[1].focus();                  // the box of b
    let next;
    keeper.redraw(() => { next = body(['a', 'c', 'd', 'b'], { before: 1 }); first.host.kids = next.host.kids; for (const k of first.host.kids) k.parent = first.host; for (const e of first.host.all()) e.ownerDocument = first.doc; });
    const list = first.host.querySelector('.az-levels__list');
    assert.equal(list.scrollTop, 120, 'the new list is put back where it was');
    const active = first.doc.activeElement;
    assert.equal(active.closest('[data-id]').dataset.id, 'b', 'the focus follows the level by its id, though b moved and a button now comes first');
});

test('keep-view: a paint without a list does not forget the place, and reset starts the next list at the top', () => {
    const view = body(['a', 'b']);
    const keeper = createViewKeeper(view.host);
    view.list.scrollTop = 200;
    const swap = (to) => { view.host.kids = to.host.kids; for (const k of view.host.kids) k.parent = view.host; for (const e of view.host.all()) e.ownerDocument = view.doc; };
    keeper.redraw(() => swap({ host: new Fake('div', { kids: [new Fake('small', { text: 'wait' })] }) }));      // the reply is awaited: no list
    assert.equal(view.host.querySelector('.az-levels__list'), null);
    keeper.redraw(() => swap(body(['a', 'b'])));
    assert.equal(view.host.querySelector('.az-levels__list').scrollTop, 200, 'back after the wait');
    view.host.querySelector('.az-levels__list').scrollTop = 200;
    keeper.reset();
    keeper.redraw(() => swap(body(['a', 'b'])));
    assert.equal(view.host.querySelector('.az-levels__list').scrollTop, 0, 'a new list (a search) starts at the top');
});

test('keep-view: the host scroll and a section the user closed are kept', () => {
    const view = body(['a'], { hostHeight: 500 });
    const keeper = createViewKeeper(view.host);
    view.host.scrollTop = 150;
    view.section.open = false;
    keeper.redraw(() => { const n = body(['a'], { hostHeight: 500 }); view.host.kids = n.host.kids; for (const k of view.host.kids) k.parent = view.host; for (const e of view.host.all()) e.ownerDocument = view.doc; });
    assert.equal(view.host.scrollTop, 150);
    assert.equal(view.host.querySelector('details').open, false, 'a closed section is not opened again by the redraw');
});
