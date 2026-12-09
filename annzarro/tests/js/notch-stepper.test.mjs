/**
 * The number box that steps by its slider's notch (static/js/ui/notch-stepper.js): the keys, the buttons and their repeat, the wheel.
 *
 * Run:  node --test annzarro/tests/js/notch-stepper.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { bindNotchStepper, addNotchButtons } from '../../../static/js/ui/notch-stepper.js';

function target() {
    const handlers = {};
    return {
        handlers, scrollTop: 0,
        addEventListener(type, fn) { (handlers[type] ||= []).push(fn); },
        removeEventListener(type, fn) { handlers[type] = (handlers[type] || []).filter((f) => f !== fn); },
        fire(type, event = {}) { const e = { preventDefault() { e.prevented = true; }, cancelable: true, ...event }; for (const fn of handlers[type] || []) fn(e); return e; },
        focus() { this.focused = true; }, ownerDocument: {}
    };
}

function clock() {
    const timers = []; let now = 0;
    return {
        setTimer: (fn, ms) => { const t = { fn, at: now + ms }; timers.push(t); return t; },
        clearTimer: (t) => { const i = timers.indexOf(t); if (i >= 0) timers.splice(i, 1); },
        advance(ms) {
            const end = now + ms;
            for (;;) {
                timers.sort((a, b) => a.at - b.at);
                const t = timers[0];
                if (!t || t.at > end) break;
                timers.shift(); now = t.at; t.fn();
            }
            now = end;
        },
        pending: () => timers.length
    };
}

function setup(extra = {}) {
    const input = target(), up = target(), down = target(), calls = [], c = clock();
    const commits = [];
    bindNotchStepper({ input, up, down, step: (dir, count) => calls.push([dir, count]), commit: () => commits.push(1),
        setTimer: c.setTimer, clearTimer: c.clearTimer, isFocused: () => true, getStyle: () => ({ overflowY: 'visible' }), ...extra });
    return { input, up, down, calls, commits, c };
}

test('ArrowUp and ArrowDown step one notch and keep the browser from its own +-1', () => {
    const { input, calls, commits } = setup();
    assert.equal(input.fire('keydown', { key: 'ArrowUp' }).prevented, true);
    input.fire('keydown', { key: 'ArrowDown' });
    assert.deepEqual(calls, [[1, 1], [-1, 1]]);
    assert.equal(commits.length, 2, 'typed text is applied before every step');
    assert.equal(input.fire('keydown', { key: 'a' }).prevented, undefined);
});

test('Shift and the Page keys take ten notches; Ctrl, Alt and Meta take one', () => {
    const { input, calls } = setup();
    input.fire('keydown', { key: 'ArrowUp', shiftKey: true });
    input.fire('keydown', { key: 'PageUp' });
    input.fire('keydown', { key: 'PageDown' });
    input.fire('keydown', { key: 'ArrowDown', shiftKey: true });
    input.fire('keydown', { key: 'ArrowUp', ctrlKey: true });
    input.fire('keydown', { key: 'ArrowDown', altKey: true });
    input.fire('keydown', { key: 'ArrowUp', metaKey: true });
    assert.deepEqual(calls, [[1, 10], [1, 10], [-1, 10], [-1, 10], [1, 1], [-1, 1], [1, 1]]);
});

test('a button steps at once, a Shift press takes ten, and a hold repeats after 400 ms every 75 ms until release', () => {
    const { up, down, input, calls, c } = setup();
    up.fire('pointerdown', { button: 0 });
    assert.deepEqual(calls, [[1, 1]]);
    assert.equal(input.focused, true);
    c.advance(399); assert.equal(calls.length, 1);
    c.advance(1); assert.equal(calls.length, 2);
    c.advance(75 * 3); assert.equal(calls.length, 5);
    up.fire('pointerup');
    c.advance(1000); assert.equal(calls.length, 5, 'released');
    assert.equal(c.pending(), 0);
    calls.length = 0;
    down.fire('pointerdown', { button: 0, shiftKey: true });
    c.advance(400 + 75);                                       // Shift read at the press: every repeat is ten, also after it is let go
    assert.deepEqual(calls, [[-1, 10], [-1, 10], [-1, 10]]);
    down.fire('pointerleave');
    c.advance(1000); assert.equal(calls.length, 3);
});

test('a hold also ends on blur and on pointercancel; a right button does nothing', () => {
    const { up, input, calls, c } = setup();
    up.fire('pointerdown', { button: 2 });
    assert.equal(calls.length, 0);
    up.fire('pointerdown', { button: 0 });
    input.fire('blur');
    c.advance(1000); assert.equal(calls.length, 1);
    up.fire('pointerdown', { button: 0 });
    up.fire('pointercancel');
    c.advance(1000); assert.equal(calls.length, 2);
});

test('a wheel over a focused box is taken, scrolls the box\'s scroller, and does not step', () => {
    const scroller = Object.assign(target(), { scrollHeight: 1000, clientHeight: 200, scrollTop: 0, parentElement: null });
    const input = Object.assign(target(), { parentElement: scroller });
    const calls = [];
    bindNotchStepper({ input, step: (d, n) => calls.push([d, n]), isFocused: () => true, getStyle: (el) => ({ overflowY: el === scroller ? 'auto' : 'visible' }) });
    const e = input.fire('wheel', { deltaY: 120, deltaMode: 0 });
    assert.equal(e.prevented, true);
    assert.equal(scroller.scrollTop, 120);
    assert.deepEqual(calls, []);
});

test('an unfocused box, and a zoom wheel, are left alone', () => {
    const input = target(), calls = [];
    bindNotchStepper({ input, step: () => calls.push(1), isFocused: () => false });
    assert.equal(input.fire('wheel', { deltaY: 120 }).prevented, undefined);
    const focused = target();
    bindNotchStepper({ input: focused, step: () => {}, isFocused: () => true });
    assert.equal(focused.fire('wheel', { deltaY: 120, ctrlKey: true }).prevented, undefined);
});

test('the remover takes every listener off and ends a hold', () => {
    const input = target(), up = target(), c = clock(), calls = [];
    const off = bindNotchStepper({ input, up, step: (d, n) => calls.push([d, n]), setTimer: c.setTimer, clearTimer: c.clearTimer });
    up.fire('pointerdown', { button: 0 });
    off();
    c.advance(1000);
    assert.equal(calls.length, 1);
    input.fire('keydown', { key: 'ArrowUp' });
    assert.equal(calls.length, 1);
});

function fakeDocument() {
    const make = (tag) => {
        const el = { tag, children: [], parentElement: null, attrs: {}, className: '', title: '',
            classList: { contains: (c) => el.className.split(' ').includes(c) },
            appendChild(c) { if (c.parentElement) c.parentElement.children.splice(c.parentElement.children.indexOf(c), 1); c.parentElement = el; el.children.push(c); },
            insertBefore(c, ref) { c.parentElement = el; el.children.splice(el.children.indexOf(ref), 0, c); },
            querySelector(sel) { return el.children.find((c) => sel === '.' + c.className) || null; },
            setAttribute(k, v) { el.attrs[k] = v; } };
        return el;
    };
    return { createElement: make, make };
}

test('addNotchButtons wraps the box once and names the buttons', () => {
    const doc = fakeDocument(), row = doc.make('div'), input = doc.make('input');
    input.ownerDocument = doc;
    row.appendChild(input);
    const { up, down } = addNotchButtons(input, 'color minimum');
    const box = input.parentElement;
    assert.equal(box.className, 'az-notch-box');
    assert.equal(row.children[0], box);
    assert.deepEqual(box.children, [input, up, down]);
    assert.equal(up.attrs['aria-label'], 'Increase color minimum');
    assert.equal(down.attrs['aria-label'], 'Decrease color minimum');
    assert.match(up.title, /Shift: 10 steps/);
    const again = addNotchButtons(input, 'color minimum');         // bound twice: the same wrapper and buttons
    assert.equal(again.up, up);
    assert.equal(box.children.length, 3);
});

test('a disabled or read-only box takes no step by key or by button (and its keys are left to the browser)', () => {
    for (const flag of ['disabled', 'readOnly']) {
        const { input, up, down, calls, commits, c } = setup();
        input[flag] = true;
        assert.equal(input.fire('keydown', { key: 'ArrowUp' }).prevented, undefined);
        input.fire('keydown', { key: 'PageDown' });
        up.fire('pointerdown', { button: 0 });
        down.fire('pointerdown', { button: 0, shiftKey: true });
        c.advance(2000);
        assert.deepEqual(calls, [], flag);
        assert.equal(commits.length, 0, `${flag}: typed text is not applied either`);
        input[flag] = false;
        input.fire('keydown', { key: 'ArrowUp' });
        assert.deepEqual(calls, [[1, 1]], `${flag} off: steps again`);
    }
});
