/**
 * The range slider of the Values pop-overs (A5 V2, values-popover-sliders-082 section 1.2): one track, one or two thumbs, each thumb a
 * native `<input type="range">` (so keys, the slider role and touch come from the browser), the two lying over one track. A thumb
 * stands at the value the plot is drawn with: while a limit is automatic it is hollow and stands at the drawn limit, never at the track's
 * end by assumption.
 *
 * It owns the gesture, not the panel: it calls `onStart(key)` at the first change of a gesture, `onPreview(key, value)` per change,
 * `onCommit(key, value)` at its end and `onCancel(key)` on `cancel()`; `onHide()` is asked once the pointer has moved past the threshold
 * (4 px, 8 px for touch) and returns the function that shows the surface again (the pop-over's `peek`). A keyboard change never hides
 * anything: a burst of keys on one thumb is one gesture that ends 800 ms after the last key, or on blur. The value read off the track is
 * rounded to the track's decimals (slider-scales.js valueOnTrack: at least a ten-thousandth of the span and 3 significant digits, more where neighbouring steps would show the same number) and is the same number object the bubble shows and `onCommit` gets.
 *
 * ```
 * const slider = createRangeSlider({ el, thumbs: [{ key: 'min', label: 'Color minimum', side: 'low' }, { key: 'max', label: 'Color maximum', side: 'high' }],
 *     onStart, onPreview, onCommit, onCancel, onHide });
 * slider.set({ scales: [minScale, maxScale], values: [null, 4], auto: [0.1, 3.9], gradient, tick });   // on every paint
 * ```
 */
import { SLIDER_STEPS, formatOnTrack, valueOnTrack, thumbHolds } from '../utils/slider-scales.js';
import { formatRangeValue } from '../utils/array-stats.js';
import { VOCABULARY } from '../utils/vocabulary.js';

const T = VOCABULARY.rangeSlider;
/** Pixels of movement after which a press-and-drag hides the surface. */
const HIDE_AFTER_PX = 4;
const HIDE_AFTER_TOUCH_PX = 8;
/** A burst of key presses on one thumb is one gesture; it ends this long after the last one. */
const KEY_GESTURE_MS = 800;

const clamp01 = (p) => Math.min(1, Math.max(0, p));

/**
 * @param {Object} o
 * @param {Function} o.el - the page's element maker (D.el)
 * @param {{key: string, label: string, side: 'low'|'high'}[]} o.thumbs - one or two, low first
 * @param {string} [o.emptyText] - what a thumb that is not set says (bubble and aria-valuetext) instead of the automatic wording: the reference line's "No line"; it still stands where `auto` says
 * @param {(v: number) => string} [o.format] - the text of a value; default: a set value at the track's decimals (formatOnTrack), an automatic limit in three significant digits
 * @param {Function} [o.onStart] @param {Function} [o.onPreview] @param {Function} [o.onCommit] @param {Function} [o.onCancel]
 * @param {() => (Function|null)} [o.onHide] - hide the surface; returns the function that shows it again, or null when nothing is covered
 * @param {(timer: Function, ms: number) => any} [o.setTimer] @param {(handle: any) => void} [o.clearTimer] - for a test's clock
 * @returns {{element: HTMLElement, line: HTMLElement, inputs: HTMLInputElement[], set: Function, cancel: Function, finish: Function,
 *            active: Function, note: Function, destroy: Function}}
 */
export function createRangeSlider({ el, thumbs, format = null, emptyText = null, onStart, onPreview, onCommit, onCancel, onHide,
    setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (h) => clearTimeout(h) }) {
    const n = thumbs.length;
    const state = { scales: [], values: thumbs.map(() => null), auto: thumbs.map(() => null), disabled: false };
    let gesture = null;              // {index, key, pointer: bool, startX, startY, touch, end: (Function|null), last: number}
    let pressed = null;              // the pointer that is down on a thumb: {x, y, touch, index}
    let keyTimer = null;
    // Escape ended a drag whose pointer is still down: the browser's own drag goes on (Firefox sends one more input and change AFTER the
    // pointer's release), and is ignored until the next press or key
    let cancelled = false;

    const track = el('div', { class: 'az-rs__track' });
    const tick = el('span', { class: 'az-rs__tick', hidden: true });
    const inputs = thumbs.map((t) => el('input', { type: 'range', class: `az-rs__input az-rs__input--${t.side}`, min: '0', max: String(SLIDER_STEPS), step: '1',
        aria: { label: t.label }, data: { thumb: t.key } }));
    const bubbles = thumbs.map(() => el('output', { class: 'az-rs__bubble', aria: { hidden: 'true' } }));
    const noteEl = el('span', { class: 'az-rs__note', hidden: true, text: T.settle });
    const status = el('span', { class: 'visually-hidden', role: 'status', aria: { live: 'polite' } });
    const line = el('div', { class: 'az-rs', data: { slider: thumbs.map((t) => t.key).join('-') } }, track, tick, ...bubbles, ...inputs, noteEl, status);

    const scaleOf = (i) => state.scales[i] || state.scales[0] || null;
    // a value the user set reads at the track's decimals (it is what the slider commits); a limit the plot drew itself, as the boxes' placeholders show it
    const textOf = (i, v, set) => (format ? format(v) : set ? formatOnTrack(scaleOf(i), v) : formatRangeValue(v));
    const posOf = (i, v) => clamp01(scaleOf(i).toPos(v, thumbs[i].side));
    /** The value a thumb shows: the one set, else the limit drawn, else null. */
    const shown = (i) => (Number.isFinite(state.values[i]) ? state.values[i] : Number.isFinite(state.auto[i]) ? state.auto[i] : null);

    function paintThumb(i) {
        const v = shown(i);
        const set = Number.isFinite(state.values[i]);
        const scale = scaleOf(i);
        inputs[i].disabled = !scale || state.disabled;
        inputs[i].classList.toggle('az-rs__input--auto', !set);
        if (scale && v !== null && !(gesture && gesture.index === i) && !thumbHolds(scale, inputs[i].value, v)) inputs[i].value = String(Math.round(posOf(i, v) * SLIDER_STEPS));
        const text = !set && emptyText ? emptyText : v === null ? '' : textOf(i, v, set);
        bubbles[i].textContent = text;
        inputs[i].setAttribute('aria-valuetext', set ? text : emptyText || (v === null ? T.automatic : T.automaticValue(text)));
        line.style.setProperty(`--az-rs-pos-${i}`, String(Number(inputs[i].value) / SLIDER_STEPS));
    }

    const other = (i) => shown(1 - i);

    function onInput(i) {
        const scale = scaleOf(i);
        if (!scale) return;
        if (cancelled) { paintThumb(i); return; }
        const side = thumbs[i].side;
        let v = valueOnTrack(scale, Number(inputs[i].value));
        if (!Number.isFinite(v)) return;
        // the pair keeps its order: a thumb stops at the other
        const o = n === 2 ? other(i) : null;
        if (o !== null && (side === 'low' ? v > o : v < o)) {
            v = o;
            inputs[i].value = String(Math.round(posOf(i, v) * SLIDER_STEPS));
        }
        if (!gesture) begin(i);
        gesture.last = v;
        state.values[i] = v;
        paintThumb(i);
        if (onPreview) onPreview(thumbs[i].key, v);
        if (!gesture.pointer) armKeys();
    }

    function begin(i) {
        gesture = { index: i, key: thumbs[i].key, pointer: !!pressed, end: null, last: null };
        line.classList.add('az-rs--active');
        bubbles[i].classList.add('az-rs__bubble--on');
        if (n === 2) bubbles[1 - i].classList.add('az-rs__bubble--muted');
        if (onStart) onStart(thumbs[i].key);
    }

    function armKeys() {
        if (keyTimer !== null) clearTimer(keyTimer);
        keyTimer = setTimer(() => { keyTimer = null; finish(); }, KEY_GESTURE_MS);
    }

    function clearGesture() {
        if (keyTimer !== null) { clearTimer(keyTimer); keyTimer = null; }
        if (!gesture) return null;
        const g = gesture;
        gesture = null;
        line.classList.remove('az-rs--active');
        bubbles.forEach((b) => b.classList.remove('az-rs__bubble--on', 'az-rs__bubble--muted'));
        if (g.end) g.end();
        return g;
    }

    /** End the gesture with the value last previewed (the user saw it drawn): the pointer went up, the keys rested, or the pop-over closes. */
    function finish() {
        const g = clearGesture();
        if (!g) return;
        const v = g.last;
        if (onCommit) onCommit(g.key, v);
    }

    /** End the gesture as it was before: Escape. */
    function cancel() {
        const g = clearGesture();
        if (!g) return;
        if (pressed) cancelled = true;
        state.values[g.index] = null;
        if (onCancel) onCancel(g.key);
        status.textContent = T.canceled;
    }

    function startHide() {
        if (!gesture || gesture.end || !gesture.pointer) return;
        const end = onHide ? onHide() : null;
        if (end) gesture.end = end;
    }

    // ---- pointer
    const downs = inputs.map((_, i) => (e) => { cancelled = false; pressed = { x: e.clientX, y: e.clientY, touch: e.pointerType === 'touch', index: i }; });
    inputs.forEach((input, i) => {
        input.addEventListener('pointerdown', downs[i]);
        input.addEventListener('input', () => onInput(i));
        input.addEventListener('focus', () => { if (input.matches(':focus-visible')) bubbles[i].classList.add('az-rs__bubble--on'); });
        input.addEventListener('blur', () => {
            if (gesture && !gesture.pointer) finish();
            if (!gesture) bubbles[i].classList.remove('az-rs__bubble--on');
        });
        input.addEventListener('dblclick', () => toAuto(i));
        input.addEventListener('keydown', (e) => { cancelled = false; if ((e.key === 'Delete' || e.key === 'Backspace') && Number.isFinite(state.values[i])) { e.preventDefault(); toAuto(i); } });
    });

    /** Back to automatic: one change of its own. */
    function toAuto(i) {
        if (!Number.isFinite(state.values[i])) return;
        if (onStart) onStart(thumbs[i].key);
        state.values[i] = null;
        if (onPreview) onPreview(thumbs[i].key, null);
        if (onCommit) onCommit(thumbs[i].key, null);
    }

    // a press on the bare track (the inputs let it through): the nearer thumb goes there, and follows the pointer while it is down
    let dragging = null;                    // the index of the thumb a track press is moving
    const trackPos = (e) => {
        const r = line.getBoundingClientRect();
        return clamp01((e.clientX - r.left - 10) / Math.max(1, r.width - 20));
    };
    line.addEventListener('pointerdown', (e) => {
        if (e.target.closest('input') || e.button > 0 || !scaleOf(0) || state.disabled) return;
        const p = trackPos(e);
        let i = 0;
        if (n === 2) {
            const near = thumbs.map((_, k) => Math.abs((shown(k) === null ? (k === 0 ? 0 : 1) : posOf(k, shown(k))) - p));
            i = near[1] < near[0] || (near[1] === near[0] && p > posOf(0, shown(0) ?? 0)) ? 1 : 0;
        }
        cancelled = false;
        pressed = { x: e.clientX, y: e.clientY, touch: e.pointerType === 'touch', index: i };
        dragging = i;
        inputs[i].focus({ preventScroll: true });
        inputs[i].value = String(Math.round(p * SLIDER_STEPS));
        onInput(i);
        e.preventDefault();
    });
    const onMove = (e) => {
        if (dragging !== null && pressed) {
            inputs[dragging].value = String(Math.round(trackPos(e) * SLIDER_STEPS));
            onInput(dragging);
        }
        if (!pressed || !gesture || gesture.end) return;
        const limit = pressed.touch ? HIDE_AFTER_TOUCH_PX : HIDE_AFTER_PX;
        if (Math.hypot(e.clientX - pressed.x, e.clientY - pressed.y) >= limit) startHide();
    };
    const onUp = () => {
        const wasDown = pressed;
        pressed = null;
        dragging = null;
        if (wasDown && gesture) finish();
    };
    const onWindowBlur = () => { pressed = null; dragging = null; if (gesture) finish(); };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
    window.addEventListener('blur', onWindowBlur);
    inputs.forEach((input) => input.addEventListener('lostpointercapture', onUp));

    return {
        element: line, line, inputs, status,
        /**
         * Paint from the plot: `scales` (one for both thumbs, or one each), the `values` set (null is automatic), the `auto` limits the plot
         * draws, the track's CSS `gradient`, and `tick` (a value to mark, a color's Center).
         */
        set({ scales = [], values = [], auto = [], gradient = '', tick: at = null } = {}) {
            state.scales = scales;
            state.values = thumbs.map((_, i) => (gesture && gesture.index === i ? state.values[i] : Number.isFinite(values[i]) ? values[i] : null));
            state.auto = thumbs.map((_, i) => (Number.isFinite(auto[i]) ? auto[i] : null));
            track.style.background = gradient || '';
            const s = scaleOf(0);
            const marked = s && at !== null && Number.isFinite(at);
            tick.hidden = !marked;
            if (marked) line.style.setProperty('--az-rs-tick', String(clamp01(s.toPos(at, 'low'))));
            thumbs.forEach((_, i) => paintThumb(i));
        },
        cancel, finish,
        /** Grey the whole line and take it out of use (keys and pointer do nothing): a scale that does not apply now. */
        disable(on) { state.disabled = !!on; line.classList.toggle('az-rs--disabled', state.disabled); thumbs.forEach((_, i) => paintThumb(i)); },
        /** The scale of thumb `i` as last painted (null before the first paint). */
        scaleOf: (i) => scaleOf(i),
        active: () => gesture !== null,
        /** The muted line under the track: "Updates when you pause." while a slow plot is drawn on a pause. */
        note(on) { noteEl.hidden = !on; },
        destroy() {
            window.removeEventListener('pointermove', onMove);
            window.removeEventListener('pointerup', onUp);
            window.removeEventListener('pointercancel', onUp);
            window.removeEventListener('blur', onWindowBlur);
            if (keyTimer !== null) clearTimer(keyTimer);
        }
    };
}
