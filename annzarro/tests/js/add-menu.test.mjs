/**
 * The shared Add menu (ui/add-menu.js): a press outside closes it, and the document listener exists only while it is open.
 *
 * Run:  node --test annzarro/tests/js/add-menu.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { createAddMenu } = await import('../../../static/js/ui/add-menu.js');

/** A DOM just big enough: elements with children, attributes, a document with listeners. */
function fake() {
    const listeners = new Map();
    const document = {
        activeElement: null,
        addEventListener: (t, f, c) => { const k = `${t}${c ? '!' : ''}`; if (!listeners.has(k)) listeners.set(k, new Set()); listeners.get(k).add(f); },
        removeEventListener: (t, f, c) => { const k = `${t}${c ? '!' : ''}`; if (listeners.has(k)) listeners.get(k).delete(f); }
    };
    const el = (tag, attrs = {}, ...kids) => {
        const e = { tag, attrs, children: [], hidden: attrs.hidden, parent: null, dataset: attrs.data || {}, handlers: attrs.on || {},
            setAttribute(k, v) { this.attrs[k] = v; }, focus() { document.activeElement = this; },
            appendChild(k) { k.parent = this; this.children.push(k); return k; },
            contains(n) { for (let x = n; x; x = x.parent) if (x === this) return true; return false; },
            querySelector() { return null; }, querySelectorAll() { return []; } };
        for (const k of kids) if (k && typeof k === 'object') e.appendChild(k);
        return e;
    };
    const D = { el, clear: (n) => { n.children = []; } };
    return { D, document, listeners };
}

test('the menu closes on a press outside, not on one inside, and the document listener lives only while it is open', () => {
    const { D, document, listeners } = fake();
    globalThis.document = document;
    const m = createAddMenu({ D, id: 'x', label: 'Add ▾', entries: () => [{ value: 'a', label: 'A', source: 'obs' }], onPick: () => {} });
    const count = () => (listeners.get('pointerdown!') || new Set()).size;
    assert.equal(count(), 0, 'nothing listens while it is closed');
    m.button.handlers.click();
    assert.equal(m.isOpen(), true);
    assert.equal(count(), 1);
    const press = [...listeners.get('pointerdown!')][0];
    press({ target: m.button });
    assert.equal(m.isOpen(), true, 'a press on its own button does not close it (the button toggles)');
    press({ target: m.menu.children[0] });
    assert.equal(m.isOpen(), true, 'a press inside the menu does not close it');
    press({ target: { parent: null } });
    assert.equal(m.isOpen(), false);
    assert.equal(count(), 0, 'closed: the listener is gone');
});

test('destroy takes the listener off an open menu, and nothing is left', () => {
    const { D, document, listeners } = fake();
    globalThis.document = document;
    const m = createAddMenu({ D, id: 'y', label: 'Add ▾', entries: () => [], onPick: () => {} });
    m.button.handlers.click();
    assert.equal(listeners.get('pointerdown!').size, 1);
    m.destroy();
    assert.equal(listeners.get('pointerdown!').size, 0);
});
