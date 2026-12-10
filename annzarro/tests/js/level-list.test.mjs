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
    const list = root.all((n) => n.className === 'ccnt-levels__list')[0];
    assert.equal(list.children.length, 2);
    const boxes = root.all((n) => n.tag === 'input' && n.props.type === 'checkbox');
    assert.deepEqual(boxes.map((b) => b.checked), [true, false]);
    boxes[1].checked = true; boxes[1].fire('change');
    assert.deepEqual(calls, [['tick', 'b', true]]);
    assert.ok(root.all((n) => n.className === 'ccnt-level__label').length === 2);
});

test('the groups that are off come under one heading with the way to their grouping, and cannot be ticked', () => {
    const { root, calls } = make([row('a'), row('o1', { off: true, offIn: 'Cell types', tickable: false, ticked: null }), row('o2', { off: true, offIn: 'Cell types', tickable: false, ticked: null })]);
    const heads = root.all((n) => n.className === 'ccnt-levels__off-head');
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
    assert.equal(root.all((n) => n.className === 'ccnt-levels__pinned').length, 0);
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
    const wording = (mode) => make([row('a')], { mode }).root.all((n) => n.className === 'ccnt-levels__pinned').map((n) => n.text);
    assert.deepEqual(wording({ fixed: false, unticked: 3, onMode: () => {} }), []);
    assert.match(wording({ fixed: true, unticked: 0, onMode: () => {} })[0], /Fixed list: new levels start unticked/);
    assert.match(wording({ fixed: true, unticked: 2, onMode: () => {} })[0], /Fixed list: 2 levels of this dataset are not ticked/);
    assert.match(wording({ fixed: true, unticked: 1, onMode: () => {} })[0], /Fixed list: 1 level of this dataset is not ticked/);
    const { out } = make([row('a')], { mode: { fixed: true, unticked: 0, onMode: () => {} } });
    assert.equal(out[0].className, 'ccnt-levels__pinned', 'before the list, so it is seen without scrolling to the control');
});

// ---- the levels the dataset lacks (Amendment 3, F4 and H6) ---------------------------------------------------------

import { levelAbsentBlock, ABSENT_WORDS } from '../../../static/js/ui/level-list.js';

const gone = (id, over = {}) => ({ id, label: id.toUpperCase(), was: null, ticked: false, ...over });
function absent(rows) {
    const calls = [];
    const block = levelAbsentBlock({ el, prefix: 'cgrp', rows, onForget: (r) => calls.push(['forget', r.id]), onForgetAll: (rs) => calls.push(['all', rs.map((r) => r.id)]) });
    return { block, calls, root: el('div', {}, block) };
}

test('"Not in this dataset (n)": greyed rows with a disabled box, the remembered state in words, no count, and a Forget button per row', () => {
    const { root, calls } = absent([gone('a'), gone('b', { ticked: true, was: 'bee' })]);
    assert.equal(root.all((n) => n.className === 'cgrp-levels__absent-title')[0].text, ABSENT_WORDS.heading(2));
    const rows = root.all((n) => n.className.startsWith('cgrp-level ') && n.className.includes('cgrp-level--absent'));
    assert.equal(rows.length, 2);
    const boxes = root.all((n) => n.tag === 'input' && n.props.type === 'checkbox');
    assert.deepEqual(boxes.map((b) => [b.checked, b.props.disabled]), [[false, true], [true, true]], 'the state is shown, and cannot be changed here');
    assert.ok(boxes.every((b) => b.props.title === ABSENT_WORDS.disabledTitle && b.props.aria.disabled === 'true'));
    assert.deepEqual(root.all((n) => n.className === 'cgrp-level__state').map((n) => n.text), ['unticked, not in this dataset', 'ticked, not in this dataset']);
    assert.equal(root.all((n) => n.className === 'cgrp-level__n').length, 0, 'no count');
    assert.equal(root.all((n) => n.className === 'cgrp-level__label')[1].props.title, 'Was: bee');
    const buttons = root.all((n) => n.props.data && n.props.data.action === 'forget');
    assert.deepEqual(buttons.map((b) => b.props.aria.label), ['Forget A', 'Forget B'], 'the accessible name says what is forgotten');
    buttons[1].fire('click');
    assert.deepEqual(calls, [['forget', 'b']]);
});

test('Forget all is in the heading from two rows, and not for one', () => {
    const two = absent([gone('a'), gone('b')]);
    const all = two.root.all((n) => n.props.data && n.props.data.action === 'forget-all');
    assert.equal(all.length, 1);
    all[0].fire('click');
    assert.deepEqual(two.calls, [['all', ['a', 'b']]]);
    assert.equal(absent([gone('a')]).root.all((n) => n.props.data && n.props.data.action === 'forget-all').length, 0);
});

test('the block is open up to ten rows and a collapsed details above', () => {
    const few = absent(Array.from({ length: 10 }, (_, i) => gone(`x${i}`)));
    assert.equal(few.block.tag, 'div');
    const many = absent(Array.from({ length: 11 }, (_, i) => gone(`x${i}`)));
    assert.equal(many.block.tag, 'details');
    assert.equal(many.root.all((n) => n.tag === 'summary').length, 1);
    assert.equal(many.root.all((n) => n.props.data && n.props.data.action === 'forget').length, 11, 'every row is still there');
});

test('levelList draws the block after the list when it is given rows, and not when there are none', () => {
    const calls = [];
    const absentOf = (rows) => ({ rows, onForget: (r) => calls.push(r.id), onForgetAll: () => {} });
    const withRows = make([row('a')], { absent: absentOf([gone('z')]) });
    assert.equal(withRows.root.all((n) => n.className === 'cgrp-levels__absent' || n.className === 'ccnt-levels__absent').length, 1);
    const none = make([row('a')], { absent: absentOf([]) });
    assert.equal(none.root.all((n) => n.className === 'ccnt-levels__absent').length, 0);
});
