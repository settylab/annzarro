/**
 * The info flyout (static/js/ui/info-tip.js): when it shows (300 ms hover, focus at once, 500 ms touch press), what a long
 * press does to the click, the warm window, the native title set aside and put back, and where it is placed. A fake document
 * and injected timers stand in for the browser; the flyout in the real page is checked by test_palette_info.py.
 *
 * Run:  node --test annzarro/tests/js/info-tip.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

function fakeElement(tag, rect = { left: 0, top: 0, right: 100, bottom: 20, width: 100, height: 20 }) {
    const attrs = new Map();
    const listeners = new Map();
    const el = {
        tag, className: '', id: '', style: {}, dataset: {}, children: [], textContent: '', parent: null,
        setAttribute(k, v) { attrs.set(k, String(v)); },
        getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
        removeAttribute(k) { attrs.delete(k); },
        addEventListener(t, f) { (listeners.get(t) || listeners.set(t, []).get(t)).push(f); },
        removeEventListener(t, f) { listeners.set(t, (listeners.get(t) || []).filter((x) => x !== f)); },
        fire(t, e = {}) { for (const f of listeners.get(t) || []) f(e); },
        replaceChildren(...kids) { el.children = kids; },
        appendChild(k) { el.children.push(k); k.parent = el; return k; },
        remove() { if (el.parent) el.parent.children = el.parent.children.filter((x) => x !== el); el.parent = null; },
        getBoundingClientRect() { return el.style.width ? { ...rect, width: parseFloat(el.style.width) } : rect; }
    };
    return el;
}

const body = fakeElement('body');
globalThis.document = {
    body,
    documentElement: { clientWidth: 1000, clientHeight: 800 },
    createElement: (tag) => fakeElement(tag, tag === 'div' || tag === 'code' ? { left: 0, top: 0, right: 320, bottom: 60, width: 320, height: 60 } : undefined)
};
const { createInfoTip, TIP_DELAYS } = await import('../../../static/js/ui/info-tip.js');

function clock() {
    let t = 0;
    const pending = new Map();
    let next = 1;
    return {
        timers: { set: (fn, ms) => { const id = next++; pending.set(id, { fn, at: t + ms }); return id; }, clear: (id) => pending.delete(id) },
        now: () => t,
        advance(ms) {
            t += ms;
            for (const [id, p] of [...pending]) if (p.at <= t) { pending.delete(id); p.fn(); }
        },
        pending: () => pending.size
    };
}

const CONTENT = { name: 'Tol muted', lines: [{ text: 'Paul Tol.' }, { text: 'Muted.', kind: 'muted' }] };
const target = (rect) => { const e = fakeElement('div', rect); e.dataset.value = 'tol-muted'; return e; };
const make = (o = {}) => { const c = clock(); const tip = createInfoTip({ id: 'tip-1', timers: c.timers, now: c.now, ...o }); return { c, tip }; };
const shown = () => body.children.find((x) => x.id === 'tip-1') || null;

test.beforeEach(() => { body.children = []; });

test('hover shows after 300 ms and not before; leaving hides and cancels', () => {
    const { c, tip } = make();
    const t = target();
    tip.bind(t, { content: () => CONTENT });
    t.fire('mouseenter');
    c.advance(TIP_DELAYS.hover - 1);
    assert.equal(shown(), null);
    c.advance(1);
    assert.ok(shown());
    assert.equal(shown().getAttribute('role'), 'tooltip');
    assert.equal(shown().dataset.infoFor, 'tol-muted');
    t.fire('mouseleave');
    assert.equal(shown(), null);
    t.fire('mouseenter');
    c.advance(100);
    t.fire('mouseleave');
    c.advance(1000);
    assert.equal(shown(), null, 'a pointer that left before 300 ms shows nothing');
});

test('focus shows at once when focusShows says so, and blur hides', () => {
    const { tip } = make();
    const t = target();
    let allowed = false;
    tip.bind(t, { content: () => CONTENT, focusShows: () => allowed });
    t.fire('focus');
    assert.equal(shown(), null);
    allowed = true;
    t.fire('focus');
    assert.ok(shown());
    t.fire('blur');
    assert.equal(shown(), null);
});

test('a long press shows at 500 ms and sets the skip flag once; a short press does not', () => {
    const { c, tip } = make();
    const t = target();
    const b = tip.bind(t, { content: () => CONTENT });
    t.fire('pointerdown', { pointerType: 'touch' });
    c.advance(TIP_DELAYS.press - 1);
    assert.equal(shown(), null);
    c.advance(1);
    assert.ok(shown());
    assert.equal(b.consumePress(), true);
    assert.equal(b.consumePress(), false, 'read once');
    tip.hide();
    t.fire('pointerdown', { pointerType: 'touch' });
    c.advance(200);
    t.fire('pointerup');
    c.advance(1000);
    assert.equal(shown(), null);
    assert.equal(b.consumePress(), false);
    t.fire('pointerdown', { pointerType: 'mouse' });
    c.advance(1000);
    assert.equal(shown(), null, 'a mouse press is not a long press');
});

test('a warm flyout swaps content with no delay inside 400 ms, and waits the full delay after', () => {
    const { c, tip } = make({ warm: true });
    const a = target();
    const b = target();
    b.dataset.value = 'tol-bright';
    tip.bind(a, { content: () => CONTENT });
    tip.bind(b, { content: () => ({ name: 'Tol bright', lines: [{ text: 'Six colors.' }] }) });
    a.fire('mouseenter');
    c.advance(TIP_DELAYS.hover);
    const first = shown();
    a.fire('mouseleave');
    c.advance(TIP_DELAYS.warm - 50);
    b.fire('mouseenter');
    assert.ok(shown(), 'shown with no timer');
    assert.equal(shown().dataset.infoFor, 'tol-bright');
    assert.equal(shown().children[0].textContent, 'Tol bright');
    assert.notEqual(first, null);
    b.fire('mouseleave');
    c.advance(TIP_DELAYS.warm + 50);
    a.fire('mouseenter');
    assert.equal(shown(), null, 'cold again');
    c.advance(TIP_DELAYS.hover);
    assert.ok(shown());
});

test('a flyout that is not warm waits for every row', () => {
    const { c, tip } = make();
    const a = target();
    const b = target();
    tip.bind(a, { content: () => CONTENT });
    tip.bind(b, { content: () => CONTENT });
    a.fire('mouseenter');
    c.advance(TIP_DELAYS.hover);
    a.fire('mouseleave');
    b.fire('mouseenter');
    assert.equal(shown(), null);
});

test('the native title is set aside while the flyout shows and put back after', () => {
    const { tip } = make();
    const t = target();
    t.setAttribute('title', 'native');
    tip.bind(t, { content: () => CONTENT });
    t.fire('focus');
    assert.equal(t.getAttribute('title'), null);
    t.fire('blur');
    assert.equal(t.getAttribute('title'), 'native');
});

test('placement: beside on the right, on the left when the right has no room, under the row on a narrow sheet', () => {
    const t = target({ left: 10, top: 100, right: 110, bottom: 120, width: 100, height: 20 });
    // room on the right
    let m = make();
    m.tip.show(t, CONTENT, fakeElement('beside', { left: 0, top: 0, right: 200, bottom: 400, width: 200, height: 400 }));
    assert.equal(shown().style.left, '206px');
    assert.equal(shown().style.top, '100px');
    m.tip.hide();
    // no room on the right: left of the pop-over
    m = make();
    m.tip.show(t, CONTENT, fakeElement('beside', { left: 700, top: 0, right: 900, bottom: 400, width: 200, height: 400 }));
    assert.equal(shown().style.left, `${700 - 320 - 6}px`);
    m.tip.hide();
    // neither side has room: under the row, full width less the margins
    m = make();
    m.tip.show(t, CONTENT, fakeElement('beside', { left: 100, top: 0, right: 900, bottom: 400, width: 800, height: 400 }));
    assert.equal(shown().style.left, '4px');
    assert.equal(shown().style.width, '992px');
    assert.equal(shown().style.top, '124px');
    m.tip.hide();
    // no beside: under the target
    m = make();
    m.tip.show(t, CONTENT, null);
    assert.equal(shown().style.top, '124px');
    assert.equal(shown().style.left, '10px');
});
