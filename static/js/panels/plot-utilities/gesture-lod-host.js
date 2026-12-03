/**
 * The page's side of the gesture-time level of detail of a large plot (utils/gesture-lod.js, plotly-explore-083.md section 8, B4):
 * binds the clock to what moves the view, switches the scene between its preview draw and its full draw, and says what the preview is
 * in two places that never move anything: a standing tag in the status strip (`lodTag`) and a badge over the plot while a preview
 * frame is on screen (`lodBadge`). Each is one small function, so the way the preview says itself changes in one place.
 *
 * What moves the view is a drag or a wheel on the plot's drag layer that Plotly turns into range updates of the regl scene
 * (utils/gl-scene.js `onRange`): a pointer held or a wheel tick arms it, and the range update that follows starts the preview before the
 * first frame is drawn. A box zoom changes no range until it is released, a mode bar zoom or a reset is no drag: none of them preview.
 *
 * Test hooks: `host.dataset.azLod` is `off`, `ready` or `preview`; the badge is `.az-lod-badge`, `hidden` outside a preview once it has faded out (200 ms, at once under reduced motion; until then it has
 * the class `az-lod-badge--out`);
 * `host.__azLod` is `{stride, total, drawn, previews, fullDraws, settle()}` (the counters only go up). Whatever reads the canvas
 * (utils/panel-surface.js exportWithCoverage: the exports, the copy, the mode bar camera) calls `settle()` first.
 */
import { Config } from '../../config.js';
import { glPreview } from '../../utils/gl-scene.js';
import { lodStride, lodWords, createLodClock } from '../../utils/gesture-lod.js';
import { setStatusTag } from '../../utils/panel-surface.js';

const TAG = 'lod';
const DRAG_LAYER = '.draglayer, .nsewdrag, .drag';

/** The numbers this build uses, from Config (the lead re-measures them on the real GPU); 0 for `min` turns the preview off. */
function lodLimits() {
    const d = (Config && Config.DEFAULTS) || {};
    return { min: Number(d.LOD_MIN_POINTS) || 0, budget: Number(d.LOD_BUDGET) || 2500000, max: Number(d.LOD_MAX_STRIDE) || 64, settleMs: Number(d.LOD_SETTLE_MS) || 150 };
}

/**
 * The strip's standing tag: set once after the draw, never changed by a gesture (the strip is one live region whose HTML is rewritten on
 * every tag change, so a tag that came and went would be read aloud on every pan). `null` takes it away.
 */
function lodTag(host, words) {
    setStatusTag(host, TAG, words ? { text: words.tag, title: words.title, severity: 'notice', pop: { text: words.title } } : null);
}

/** How long the badge takes to fade out; styles.css `.az-lod-badge--out` carries the same number. */
const BADGE_FADE_OUT_MS = 200;

/**
 * The badge over the plot: on exactly while a preview frame is on screen. A DOM element, so it is in no exported image; aria-hidden, not
 * focusable and not a target of the pointer. Opacity only softens it (80 ms in, 200 ms out, none under reduced motion: styles.css).
 */
function lodBadge(host) {
    const el = document.createElement('div');
    el.className = 'az-lod-badge';
    el.setAttribute('aria-hidden', 'true');
    el.hidden = true;
    host.appendChild(el);
    let timer = null;
    const still = () => { if (timer !== null) { clearTimeout(timer); timer = null; } };
    const calm = () => typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    return {
        show: (text) => { still(); el.classList.remove('az-lod-badge--out'); el.textContent = text; el.hidden = false; },
        // fades for BADGE_FADE_OUT_MS, then is `hidden`; at once under reduced motion; a preview that starts again in between keeps it
        hide: () => {
            if (el.hidden) return;
            still();
            if (calm()) { el.hidden = true; return; }
            el.classList.add('az-lod-badge--out');
            timer = setTimeout(() => { timer = null; el.hidden = true; el.classList.remove('az-lod-badge--out'); }, BADGE_FADE_OUT_MS);
        },
        destroy: () => { still(); el.remove(); }
    };
}

/**
 * Bind the preview to a drawn large plot. A plot under the minimum (or with the preview off), or whose scene Plotly's internals do not give
 * (utils/gl-scene.js), has none: no tag, no badge, full draws as before.
 * @param {HTMLElement} host - the plot's container, drawn by Plotly
 * @param {{unit?: string}} [options]
 * @returns {{stride: number, destroy: () => void}|null}
 */
export function attachGestureLod(host, { unit = 'cell' } = {}) {
    detachGestureLod(host);
    const limits = lodLimits();
    const scene = glPreview(host);
    const stride = scene ? lodStride(scene.points, limits) : 0;
    if (!scene || !stride) {
        host.dataset.azLod = 'off';
        lodTag(host, null);
        if (limits.min > 0 && !scene) console.warn('Gesture preview is off: the plot\'s scene is not as it needs.');
        return null;
    }
    const words = lodWords(stride, scene.points, unit);
    const badge = lodBadge(host);
    const state = { stride, total: scene.points, drawn: Math.ceil(scene.points / stride), previews: 0, fullDraws: 0 };
    const clock = createLodClock({
        settleMs: limits.settleMs,
        later: (fn, ms) => setTimeout(fn, ms),
        cancel: (id) => clearTimeout(id),
        onPreview: () => {
            scene.setStride(stride);
            state.previews++;
            host.dataset.azLod = 'preview';
            badge.show(words.badge);
        },
        onSettle: () => {
            scene.setStride(0);
            if (dead) return;
            scene.redraw();
            state.fullDraws++;
            badge.hide();
            host.dataset.azLod = 'ready';
        }
    });
    let dead = false;
    let armed = false;
    let wheelTimer = null;
    const inDragLayer = (e) => !!(e.target && e.target.closest && e.target.closest(DRAG_LAYER) && host.contains(e.target));
    const listeners = [
        [host, 'pointerdown', (e) => { if (inDragLayer(e)) armed = true; }, true],
        [window, 'pointerup', () => { armed = false; }, true],
        [window, 'pointercancel', () => { armed = false; clock.settle('cancel'); }, true],
        [host, 'wheel', (e) => {
            if (!inDragLayer(e)) return;
            armed = true;
            clearTimeout(wheelTimer);
            wheelTimer = setTimeout(() => { armed = false; }, 0);
        }, true],
        [window, 'blur', () => { armed = false; clock.settle('blur'); }, false],
        [document, 'visibilitychange', () => { if (document.hidden) clock.settle('hidden'); }, false]
    ];
    for (const [target, type, fn, capture] of listeners) target.addEventListener(type, fn, capture);
    scene.onRange(() => { if (armed) clock.gesture(); });
    const resize = typeof ResizeObserver === 'function' ? new ResizeObserver(() => clock.settle('resize')) : null;
    if (resize) resize.observe(host);
    host.dataset.azLod = 'ready';
    lodTag(host, words);
    const handle = {
        stride,
        destroy() {
            for (const [target, type, fn, capture] of listeners) target.removeEventListener(type, fn, capture);
            scene.onRange(null);
            scene.setStride(0);
            if (resize) resize.disconnect();
            clearTimeout(wheelTimer);
            dead = true;
            clock.settle('destroy');
            badge.destroy();
            host.dataset.azLod = 'off';
            delete host.__azLod;
            host.__azLodHandle = null;
        }
    };
    host.__azLodHandle = handle;
    host.__azLod = { get stride() { return state.stride; }, get total() { return state.total; }, get drawn() { return state.drawn; },
        get previews() { return state.previews; }, get fullDraws() { return state.fullDraws; }, settle: () => clock.settle('api') };
    return handle;
}

/** Unbind the preview of a plot (it is drawn again, or leaves large mode): no tag, no badge, no listener. */
function detachGestureLod(host) {
    if (host && host.__azLodHandle) host.__azLodHandle.destroy();
    if (host && host.dataset && host.dataset.azLod) { host.dataset.azLod = 'off'; lodTag(host, null); }
}
