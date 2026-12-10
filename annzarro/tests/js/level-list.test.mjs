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
