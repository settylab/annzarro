/**
 * A number box that steps by the notch of the slider beside it, not by 1 (amendment 2026-12-07c).
 *
 * The browser's own step cannot do it: one `step` attribute holds one distance, and the notches of a quantile track are not
 * evenly spaced. So the box's up and down keys are taken over (`keydown` + `preventDefault`), its native spinner is hidden
 * (css) and two buttons of ours do the same thing, held or clicked. The step itself (`nextNotch`) is pure and lives in
 * utils/slider-scales.js; this module is the gesture: the keys, the buttons, the repeat, and the wheel.
 *
 *   ArrowUp / ArrowDown (Ctrl, Alt, Meta ignored)          1 notch
 *   Shift+ArrowUp / Shift+ArrowDown, PageUp / PageDown     10 notches (also on a button pressed with Shift)
 *   a held button                                          one step, then every REPEAT_MS after HOLD_MS
 *   the wheel over a focused box                           scrolls what the box sits in, never changes the value
 *
 * ```
 * bindNotchStepper({ input, up, down, step: (dir, count) => bool, commit });
 * ```
 */
import { findScrollers, splitDelta, pixelDelta } from '../utils/wheel-handover.js';

/**
 * Put the two buttons beside a number box, inside a `.az-notch-box` wrapper made around it (no markup string: the box is the
 * panel's own). The box takes any decimal (`step="any"` in its markup, or every value is a step mismatch) and css hides its native
 * spinner. Done once: a box already wrapped gets its buttons back.
 * @param {HTMLInputElement} input
 * @param {string} what - "color minimum": the buttons' names
 * @returns {{up: HTMLElement, down: HTMLElement}}
 */
export function addNotchButtons(input, what) {
    const doc = input.ownerDocument;
    let box = input.parentElement;
    if (!box || !box.classList.contains('az-notch-box')) {
        box = doc.createElement('span');
        box.className = 'az-notch-box';
        input.parentElement.insertBefore(box, input);
        box.appendChild(input);
    }
    const button = (cls, verb) => {
        let b = box.querySelector('.' + cls);
        if (!b) {
            b = doc.createElement('button');
            b.type = 'button';
            b.className = cls;
            b.tabIndex = -1;
            b.title = 'One step of the slider; Shift: 10 steps';
            box.appendChild(b);
        }
        b.setAttribute('aria-label', `${verb} ${what}`);
        return b;
    };
    return { up: button('az-notch-up', 'Increase'), down: button('az-notch-down', 'Decrease') };
}

/** A button held this long starts to repeat. */
const HOLD_MS = 400;
/** The repeat's period. */
const REPEAT_MS = 75;
/** Notches of a large step. */
const LARGE_STEP = 10;

/**
 * @param {Object} o
 * @param {HTMLInputElement} o.input - the number box
 * @param {HTMLElement} [o.up] @param {HTMLElement} [o.down] - the box's own buttons
 * @param {(dir: number, count: number) => void} o.step - take `count` notches in direction `dir` (+1 up, -1 down); a no-op at an end
 * @param {() => void} [o.commit] - called before a step: typed text not yet applied is applied first
 * @param {(timer: Function, ms: number) => any} [o.setTimer] @param {(handle: any) => void} [o.clearTimer] - for a test's clock
 * @param {() => boolean} [o.isFocused]
 * @param {(el: Element) => CSSStyleDeclaration} [o.getStyle]
 * @returns {() => void} removes the listeners
 */
export function bindNotchStepper({ input, up, down, step, commit = () => {}, setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (h) => clearTimeout(h),
    isFocused = () => input.ownerDocument.activeElement === input, getStyle = (el) => getComputedStyle(el) }) {
    // a disabled or read-only box takes no step, by key or by button (the buttons are ours, so the browser does not stop them)
    const take = (dir, count) => { if (input.disabled || input.readOnly) return; commit(); step(dir, count); };

    const onKey = (e) => {
        const dir = e.key === 'ArrowUp' || e.key === 'PageUp' ? 1 : e.key === 'ArrowDown' || e.key === 'PageDown' ? -1 : 0;
        if (!dir || input.disabled || input.readOnly) return;
        e.preventDefault();                       // no key falls through to the browser's own +-1
        take(dir, e.shiftKey || e.key.startsWith('Page') ? LARGE_STEP : 1);
    };

    // a held button: one step at once, repeating after HOLD_MS; Shift is read once, at the press
    let timer = null;
    const stop = () => { if (timer !== null) { clearTimer(timer); timer = null; } };
    const press = (dir) => (e) => {
        if (e.button > 0 || input.disabled || input.readOnly) return;
        e.preventDefault();                       // the press must not take the focus from the box, nor start a selection
        if (typeof input.focus === 'function') input.focus({ preventScroll: true });
        const count = e.shiftKey ? LARGE_STEP : 1;
        stop();
        take(dir, count);
        const again = () => { take(dir, count); timer = setTimer(again, REPEAT_MS); };
        timer = setTimer(again, HOLD_MS);
    };
    const onUp = press(1), onDown = press(-1);

    // the wheel scrolls the box's surroundings and never moves the value (it did, +-1 a tick, in Chromium and Safari)
    const onWheel = (e) => {
        if (!isFocused() || e.ctrlKey) return;
        if (e.cancelable) e.preventDefault();
        const dy = pixelDelta(e, 800);
        if (!dy) return;
        for (const { el, dy: part } of splitDelta(findScrollers(input, null, getStyle), dy)) el.scrollTop += part;
    };

    input.addEventListener('keydown', onKey);
    input.addEventListener('wheel', onWheel, { passive: false });
    input.addEventListener('blur', stop);
    const buttons = [[up, 'pointerdown', onUp], [down, 'pointerdown', onDown]].filter(([b]) => b);
    for (const [b, type, fn] of buttons) b.addEventListener(type, fn);
    const ends = ['pointerup', 'pointercancel', 'pointerleave'];
    for (const [b] of buttons) for (const type of ends) b.addEventListener(type, stop);
    return () => {
        stop();
        input.removeEventListener('keydown', onKey);
        input.removeEventListener('wheel', onWheel, { passive: false });
        input.removeEventListener('blur', stop);
        for (const [b, type, fn] of buttons) b.removeEventListener(type, fn);
        for (const [b] of buttons) for (const type of ends) b.removeEventListener(type, stop);
    };
}
