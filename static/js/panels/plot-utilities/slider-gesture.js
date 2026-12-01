/**
 * The glue between a range slider, its pop-over and a panel's transaction (A5 V2, values-popover-sliders-082 section 2.3):
 *
 *   onStart    opens a transaction of the panel (utils/config-transaction.js);
 *   onPreview  previews the configuration the slider's value makes (drawn live, or on a pause when the plot is slow: the slider says so);
 *   onHide     passing the pointer threshold shows the slider alone over the plot (`ctl.peek`), unless the surface covers none of it;
 *   onCommit   one undo step, and the surface comes back;
 *   onCancel   Escape: the configuration as it was, no step.
 *
 * The same glue serves the Cell-Gene and the Count Plots' Values pop-overs and (V3) Plot Options.
 *
 * ```
 * const gesture = bindGesture({ transaction, label: (key) => 'color maximum', next: (key, value, config) => ({ ...config, ... }),
 *     ctl: () => colorState.ctl, plot: () => plotElement, settle: () => view === '3d' });
 * const slider = createRangeSlider({ el, thumbs, ...gesture.handlers });
 * gesture.attach(slider);
 * ```
 */

/** Whether two rectangles share any area. */
// export-unused-ok: the Node test states the rule
export function overlaps(a, b) {
    return !!a && !!b && a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
}

/**
 * @param {Object} o
 * @param {(label: string, opts?: {settle?: boolean}) => Object} o.transaction - the panel's `transaction`
 * @param {(key: string) => string} o.label - the undo step's label for a thumb
 * @param {(key: string, value: (number|null), config: Object) => Object} o.next - the configuration a thumb's value makes (null: automatic)
 * @param {() => ({peek: Function, surface: HTMLElement}|null)} o.ctl - the pop-over's ctl, while it is open
 * @param {() => (HTMLElement|null)} [o.plot] - the plot the surface may cover
 * @param {() => boolean} [o.settle] - the panel draws slowly (3D): start by drawing on a pause
 * @returns {{handlers: Object, attach: (slider: Object) => void}}
 */
export function bindGesture({ transaction, label, next, ctl, plot = () => null, settle = () => false }) {
    let tx = null;
    let slider = null;
    const say = () => { if (slider) slider.note(!!tx && tx.mode() === 'settle'); };
    const handlers = {
        onStart(key) {
            tx = transaction(label(key), { settle: settle() });
        },
        onPreview(key, value) {
            if (!tx) return;
            tx.preview(next(key, value, tx.before));
            say();
        },
        onCommit() {
            if (!tx) return;
            const done = tx;
            tx = null;
            done.commit();
            if (slider) slider.note(false);
        },
        onCancel() {
            if (!tx) return;
            const done = tx;
            tx = null;
            done.cancel();
            if (slider) slider.note(false);
        },
        onHide() {
            const c = ctl();
            if (!c || typeof c.peek !== 'function' || !slider) return null;
            const p = plot();
            if (p && c.surface && !overlaps(c.surface.getBoundingClientRect(), p.getBoundingClientRect())) return null;   // nothing is covered
            return c.peek(slider.line, { onEscape: () => slider.cancel() });
        }
    };
    return { handlers, attach: (s) => { slider = s; } };
}

/**
 * A linear track over `[lo, hi]` (a statistic with a fixed domain: a fraction is 0 to 1), in the shape `slider-scales.js` scales have.
 * @returns {{min: number, max: number, constant: boolean, fromPos: Function, toPos: Function}}
 */
export function linearTrack(lo, hi) {
    const span = hi - lo;
    return {
        min: lo, max: hi, constant: !(span > 0),
        fromPos: (p) => lo + Math.min(1, Math.max(0, p)) * span,
        toPos: (v) => (span > 0 ? Math.min(1, Math.max(0, (v - lo) / span)) : 0)
    };
}

/**
 * `compute(values)` once per `values` array and `key` (the scales of a sorted sample are not made again for every preview of a drag).
 * @returns {(values: ArrayLike<number>|null, key?: any) => any}
 */
export function memoByValues(compute) {
    let last = { values: null, key: undefined, out: null };
    return (values, key) => {
        if (last.values !== values || last.key !== key) last = { values, key, out: values ? compute(values, key) : null };
        return last.out;
    };
}

const HIDE_PX = 4;
const HIDE_TOUCH_PX = 8;

/**
 * A pointer drag of a plain native slider (Plot Options' `range`, `scaled` and Margins rows, A5 V3) as one transaction of the panel, with
 * the pop-over hidden but the row while it lasts. The slider's own `input` handler asks `take(value)`: true while a drag is going (the
 * drag previews it through the transaction), false for a key press or a script (it commits as before). `swallow()` answers true once
 * for the `change` event that follows the release, whose value the commit already holds.
 *
 * @param {Object} o
 * @param {HTMLInputElement} o.input - the slider
 * @param {HTMLElement} o.row - what stays visible while it is dragged
 * @param {(label: string, opts?: Object) => (Object|null)} o.transaction - the panel's `transaction`, or null for a panel without one
 * @param {() => string} o.label - the undo step's label
 * @param {(value: *) => Object} o.next - the configuration the value makes
 * @param {() => ({peek: Function, surface: HTMLElement}|null)} o.ctl - the pop-over's ctl while it is open
 * @param {() => (HTMLElement|null)} [o.plot]
 * @param {() => boolean} [o.settle]
 */
export function bindNativeDrag({ input, row, transaction, label, next, ctl, plot = () => null, settle = () => false }) {
    let pressed = null;
    let tx = null;
    let end = null;
    let cancelled = false;
    let swallowNext = false;
    let rowEl = row;
    const finish = () => {
        const was = pressed;
        pressed = null;
        if (end) { end(); end = null; }
        if (tx) { const done = tx; tx = null; done.commit(); swallowNext = true; }
        else if (was) swallowNext = false;
    };
    input.addEventListener('pointerdown', (e) => { cancelled = false; swallowNext = false; pressed = { x: e.clientX, y: e.clientY, touch: e.pointerType === 'touch' }; });
    input.addEventListener('keydown', () => { cancelled = false; swallowNext = false; });
    window.addEventListener('pointermove', (e) => {
        if (!pressed || !tx || end) return;
        if (Math.hypot(e.clientX - pressed.x, e.clientY - pressed.y) < (pressed.touch ? HIDE_TOUCH_PX : HIDE_PX)) return;
        const c = ctl();
        if (!c || typeof c.peek !== 'function') return;
        const p = plot();
        if (p && c.surface && !overlaps(c.surface.getBoundingClientRect(), p.getBoundingClientRect())) return;
        end = c.peek(rowEl, { onEscape: () => { end = null; if (tx) { const t = tx; tx = null; t.cancel(); } cancelled = true; } });
    });
    window.addEventListener('pointerup', finish);
    window.addEventListener('pointercancel', finish);
    input.addEventListener('lostpointercapture', finish);
    return {
        /** The row to keep visible, once it is made. */
        row(el) { rowEl = el; },
        /** True when a drag takes this value (previewed, not committed). */
        take(value) {
            if (cancelled) return !!pressed || swallowNext;
            if (!pressed || typeof transaction !== 'function') return false;
            if (!tx) tx = transaction(label(), { settle: settle() });
            if (!tx) return false;
            tx.preview(next(value));
            return true;
        },
        /** True once, for the `change` that follows a drag's release (or a cancelled drag's). */
        swallow() {
            if (cancelled || swallowNext) { swallowNext = false; return true; }
            return false;
        }
    };
}
