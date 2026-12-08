// How far Undo and Redo reach (utils/view-steps.js): from the browser's entries where it has them, from the page's ledger where not.
import test from 'node:test';
import assert from 'node:assert/strict';
import { reach, stepKey, stepTitle, copyKey } from '../../../static/js/utils/view-steps.js';

const view = (n) => ({ sameDocument: true, url: `http://h/?dataset_path=a.zarr#view=${n}` });
const welcome = { sameDocument: true, url: 'http://h/' };
const foreign = { sameDocument: false, url: 'http://h/?dataset_path=a.zarr#view=x' };
const other = { sameDocument: false, url: 'https://elsewhere.example/' };

test('first, middle and last entry of a chain of views', () => {
    const entries = [view(0), view(1), view(2), view(3)];
    assert.deepEqual(reach({ entries, at: 0, idx: 0, top: 3 }), { undo: 0, redo: 3 });
    assert.deepEqual(reach({ entries, at: 2, idx: 2, top: 3 }), { undo: 2, redo: 1 });
    assert.deepEqual(reach({ entries, at: 3, idx: 3, top: 3 }), { undo: 3, redo: 0 });
});

test('a foreign document behind, the welcome screen behind, another site ahead: the step stops there', () => {
    assert.deepEqual(reach({ entries: [foreign, view(1), view(2)], at: 2, idx: 2, top: 2 }), { undo: 1, redo: 0 });
    assert.deepEqual(reach({ entries: [welcome, view(1), view(2)], at: 2, idx: 2, top: 2 }), { undo: 1, redo: 0 });
    assert.deepEqual(reach({ entries: [view(0), view(1), other], at: 1, idx: 1, top: 1 }), { undo: 1, redo: 0 });
});

test('three view entries behind give three', () => {
    const entries = [other, view(0), view(1), view(2), view(3)];
    assert.deepEqual(reach({ entries, at: 4, idx: 3, top: 3 }), { undo: 3, redo: 0 });
});

test('without the Navigation API: the page knows its own entries only', () => {
    assert.deepEqual(reach({ entries: null, at: 0, idx: 0, top: 0 }), { undo: 0, redo: 0 });
    assert.deepEqual(reach({ entries: null, at: 3, idx: 3, top: 3 }), { undo: 3, redo: 0 });
    assert.deepEqual(reach({ entries: null, at: 1, idx: 1, top: 4 }), { undo: 1, redo: 3 });
});

test('without the Navigation API: the browser keeps 50 entries', () => {
    assert.deepEqual(reach({ entries: null, at: 60, idx: 60, top: 60 }), { undo: 49, redo: 0 });
    assert.deepEqual(reach({ entries: null, at: 55, idx: 55, top: 60 }), { undo: 44, redo: 5 });
});

// ---- the keys: a fake element answers what the key handler asks of one
const el = (tagName, extra = {}) => ({ tagName, closest: () => null, hasAttribute: () => false, ...extra });
const key = (k, mods = {}, target = el('DIV')) => ({ key: k, target, ...mods });
const ctx = (mac, active = null) => ({ mac, active });

test('the key table on both platforms', () => {
    for (const mac of [false, true]) {
        assert.equal(stepKey(key('z', { ctrlKey: true }), ctx(mac)), 'undo');
        assert.equal(stepKey(key('z', { metaKey: true }), ctx(mac)), 'undo');
        assert.equal(stepKey(key('Z', { ctrlKey: true, shiftKey: true }), ctx(mac)), 'redo');
        assert.equal(stepKey(key('Z', { metaKey: true, shiftKey: true }), ctx(mac)), 'redo');
        assert.equal(stepKey(key('z'), ctx(mac)), null, 'no modifier');
        assert.equal(stepKey(key('z', { ctrlKey: true, altKey: true }), ctx(mac)), null, 'alt is another shortcut');
        assert.equal(stepKey(key('x', { ctrlKey: true }), ctx(mac)), null);
    }
    assert.equal(stepKey(key('y', { ctrlKey: true }), ctx(false)), 'redo');
    assert.equal(stepKey(key('y', { ctrlKey: true }), ctx(true)), null, 'Ctrl+Y is not a Mac shortcut');
    assert.equal(stepKey(key('y', { ctrlKey: true, shiftKey: true }), ctx(false)), null);
});

test('a repeating key and an input method composing leave the event alone', () => {
    assert.equal(stepKey(key('z', { ctrlKey: true, repeat: true }), ctx(false)), null);
    assert.equal(stepKey(key('z', { ctrlKey: true, isComposing: true }), ctx(false)), null);
});

test('a text field, a text area and an editable element keep the key; a checkbox, a select and a tile do not', () => {
    const text = el('INPUT', { type: 'text' });
    assert.equal(stepKey(key('z', { ctrlKey: true }, text), ctx(false)), null);
    assert.equal(stepKey(key('z', { ctrlKey: true }, el('INPUT', { type: 'number' })), ctx(false)), null);
    assert.equal(stepKey(key('z', { ctrlKey: true }, el('TEXTAREA')), ctx(false)), null);
    assert.equal(stepKey(key('z', { ctrlKey: true }, el('DIV', { isContentEditable: true })), ctx(false)), null);
    assert.equal(stepKey(key('z', { ctrlKey: true }, el('DIV', { hasAttribute: (n) => n === 'contenteditable', getAttribute: () => 'true' })), ctx(false)), null);
    assert.equal(stepKey(key('z', { ctrlKey: true }, el('BODY'), ), ctx(false, text)), null, 'the focused element counts as well');
    for (const type of ['checkbox', 'radio', 'button', 'range', 'color', 'file']) {
        assert.equal(stepKey(key('z', { ctrlKey: true }, el('INPUT', { type })), ctx(false)), 'undo', type);
    }
    assert.equal(stepKey(key('z', { ctrlKey: true }, el('SELECT')), ctx(false)), 'undo', 'a select');
    const inTile = el('DIV', { closest: (sel) => (sel.includes('tile') ? {} : null) });
    assert.equal(stepKey(key('z', { ctrlKey: true }, inTile), ctx(false)), 'undo', 'inside a tile');
});

test('a dialog keeps the key', () => {
    const inModal = el('BUTTON', { closest: (sel) => (sel === '.modal.show, dialog[open]' ? {} : null) });
    assert.equal(stepKey(key('z', { ctrlKey: true }, inModal), ctx(false)), null);
    assert.equal(stepKey(key('z', { ctrlKey: true }, el('BODY')), ctx(false, inModal)), null);
});

test('the tooltips, in the three states and on both platforms', () => {
    const steps = { n: 2, label: 'close Cell Plot 2' };
    assert.equal(stepTitle('undo', steps, { mac: false }), 'Undo: close Cell Plot 2 (Ctrl+Z)');
    assert.equal(stepTitle('undo', steps, { mac: true }), 'Undo: close Cell Plot 2 (\u2318Z)');
    assert.equal(stepTitle('redo', { n: 1, label: 'move Gene Table' }, { mac: false }), 'Redo: move Gene Table (Ctrl+Shift+Z)');
    assert.equal(stepTitle('redo', { n: 1, label: 'move Gene Table' }, { mac: true }), 'Redo: move Gene Table (\u21e7\u2318Z)');
    assert.equal(stepTitle('undo', { n: 1, label: null }, { mac: false }), 'Undo the last change (Ctrl+Z)');
    assert.equal(stepTitle('redo', { n: 1, label: null }, { mac: false }), 'Redo (Ctrl+Shift+Z)');
    assert.equal(stepTitle('undo', { n: 0, label: null }, { mac: false }), 'Nothing to undo');
    assert.equal(stepTitle('redo', { n: 0, label: null }, { mac: true }), 'Nothing to redo');
    assert.equal(stepTitle('undo', steps, { mac: false, keys: false }), 'Undo: close Cell Plot 2');
});

// ---- copyKey: when Cmd/Ctrl+C is the plot's copy
const copyCtx = (mac, extra = {}) => ({ mac, active: null, selection: { isCollapsed: true }, ...extra });

test('copyKey: Cmd+C on a Mac and Ctrl+C elsewhere, exactly', () => {
    assert.equal(copyKey(key('c', { metaKey: true }), copyCtx(true)), true);
    assert.equal(copyKey(key('C', { metaKey: true }), copyCtx(true)), true);
    assert.equal(copyKey(key('c', { ctrlKey: true }), copyCtx(true)), false, 'Ctrl+C on a Mac is not Copy');
    assert.equal(copyKey(key('c', { ctrlKey: true }), copyCtx(false)), true);
    assert.equal(copyKey(key('c', { metaKey: true }), copyCtx(false)), false);
    for (const mac of [false, true]) {
        const mod = mac ? { metaKey: true } : { ctrlKey: true };
        assert.equal(copyKey(key('c', { ...mod, shiftKey: true }), copyCtx(mac)), false, 'Ctrl+Shift+C is the inspector');
        assert.equal(copyKey(key('c', { ...mod, altKey: true }), copyCtx(mac)), false);
        assert.equal(copyKey(key('c', { ...mod, repeat: true }), copyCtx(mac)), false);
        assert.equal(copyKey(key('c', { ...mod, isComposing: true }), copyCtx(mac)), false);
        assert.equal(copyKey(key('c', {}), copyCtx(mac)), false, 'plain C is the hover copy');
        assert.equal(copyKey(key('x', mod), copyCtx(mac)), false);
    }
});

test('copyKey: selected text anywhere, a text field, a dialog and a menu keep the key for the browser', () => {
    const mod = { ctrlKey: true };
    assert.equal(copyKey(key('c', mod), copyCtx(false, { selection: { isCollapsed: false } })), false, 'text selected');
    assert.equal(copyKey(key('c', mod), copyCtx(false, { selection: null })), true, 'no selection object');
    assert.equal(copyKey(key('c', mod, el('INPUT', { type: 'text' })), copyCtx(false)), false, 'a text field, even empty');
    assert.equal(copyKey(key('c', mod, el('BODY')), copyCtx(false, { active: el('TEXTAREA') })), false, 'the focused field');
    const inside = (sel) => el('DIV', { closest: (q) => (q.includes(sel) ? {} : null) });
    assert.equal(copyKey(key('c', mod, inside('.modal.show')), copyCtx(false)), false, 'a dialog');
    for (const sel of ['[role="menu"]', '[role="listbox"]', '.name-picker-menu', '.dropdown-menu.show']) {
        assert.equal(copyKey(key('c', mod, el('DIV')), copyCtx(false, { active: inside(sel) })), false, sel);
    }
    for (const type of ['checkbox', 'button', 'range']) {
        assert.equal(copyKey(key('c', mod, el('INPUT', { type })), copyCtx(false)), true, `a ${type} has nothing to copy`);
    }
    assert.equal(copyKey(key('c', mod, el('SELECT')), copyCtx(false)), true);
    assert.equal(copyKey(key('c', mod, el('BUTTON')), copyCtx(false)), true);
});
