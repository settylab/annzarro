/**
 * The page's side of a large plot's level of detail (utils/gesture-lod.js; the Plotly fork's annzarro/perf-083 draws it): follows the
 * fork's `plotly_lod` events and says what is on screen, in two places that never move anything: a tag in the status strip while the
 * plot is a preview or holds its last full picture (`lodTag`), and a badge over the plot while a preview frame is on screen
 * (`lodBadge`). Each is one small function, so the way the plot says itself changes in one place. The fork owns the draw, the stride
 * and the clock; nothing here listens to the pointer.
 *
 * Test hooks: `host.dataset.azLod` is `off` (no level of detail), `full`, `preview` or `stale`; the badge is `.az-lod-badge`, `hidden`
 * outside a preview once it has faded out (200 ms, at once under reduced motion; until then it has the class `az-lod-badge--out`);
 * `host.__azLod` is `{state, stride, total, shown, previews, stales, fullDraws, settle()}` (the counters only go up; `total` and `shown`
 * count the visible points). Whatever reads the canvas (utils/panel-surface.js exportWithCoverage: the exports, the copy, the mode bar
 * camera) calls `settle()` first, which draws the full picture at once.
 */
import { lodWords } from '../../utils/gesture-lod.js';
import { setStatusTag } from '../../utils/panel-surface.js';

const TAG = 'lod';

/**
 * The strip's tag: the words of a preview or a hold, none for the full picture. Quiet: shown in the strip but not said by its live
 * region (panel-surface.js), as it comes and goes with every pan; a screen reader reads it when it reads the strip.
 */
function lodTag(host, words) {
    setStatusTag(host, TAG, words ? { text: words.tag, title: words.title, severity: 'notice', quiet: true, pop: { text: words.title } } : null);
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
 * The scene of a drawn large plot that has the fork's level of detail: the xy subplot's (2D) or the 3D scene's, whose `getLOD()`
 * answers what `scene.lod` is in 2D: {state, stride, shown, total, settle()}.
 */
function sceneOf(host, subplot = 'xy') {
    const fl = host && host._fullLayout;
    if (subplot === 'scene') {
        const scene = fl && fl.scene && fl.scene._scene;
        return scene && fl.scene.lod && typeof scene.getLOD === 'function' && scene.getLOD() ? scene : null;
    }
    const scene = fl && fl._plots && fl._plots.xy && fl._plots.xy._scene;
    return scene && scene.lod && typeof scene.lod === 'object' ? scene : null;
}

/** The state a scene reports now. */
const lodOf = (scene, subplot) => (subplot === 'scene' ? scene.getLOD() : scene.lod);

/**
 * Follow the level of detail of a drawn large plot (layout.lod set before its draw: large-plot.js). The open's first preview is
 * emitted inside the draw, before this can listen, so the scene's state is read once here and every later state comes from
 * `plotly_lod`. A plot without it (LOD off, under the minimum, or a bundle without the fork's scene.lod) says nothing.
 * @param {HTMLElement} host - the plot's container, drawn by Plotly
 * @param {{unit?: string, subplot?: 'xy'|'scene'}} [options] - `subplot: 'scene'`: a large 3D plot (layout.scene.lod; states off, preview, full)
 * @returns {?{destroy: () => void}}
 */
export function attachGestureLod(host, { unit = 'cell', subplot = 'xy' } = {}) {
    detachGestureLod(host);
    const scene = sceneOf(host, subplot);
    const configured = subplot === 'scene' ? !!(host._fullLayout && host._fullLayout.scene && host._fullLayout.scene.lod) : !!(host._fullLayout && host._fullLayout.lod);
    if (!scene || !configured || typeof host.on !== 'function') {
        host.dataset.azLod = 'off';
        lodTag(host, null);
        return null;
    }
    const badge = lodBadge(host);
    const state = { state: 'off', stride: 0, total: 0, shown: 0, previews: 0, stales: 0, fullDraws: 0 };
    const show = (e) => {
        const next = e.state === 'preview' || e.state === 'stale' || e.state === 'full' ? e.state : 'off';
        if (next === 'preview' && state.state !== 'preview') state.previews++;
        if (next === 'stale' && state.state !== 'stale') state.stales++;
        if (next === 'full' && state.state !== 'full') state.fullDraws++;
        Object.assign(state, { state: next, stride: e.stride || 0, total: e.total || 0, shown: e.shown || 0 });
        host.dataset.azLod = next;
        const words = lodWords(state, unit, { scene: subplot === 'scene' });
        lodTag(host, words);
        if (words && words.badge) badge.show(words.badge); else badge.hide();
    };
    const onLod = (e) => { if (e && (!e.subplot ? subplot === 'xy' : e.subplot === subplot)) show(e); };
    host.on('plotly_lod', onLod);
    show(lodOf(scene, subplot));
    const handle = {
        destroy() {
            if (typeof host.removeListener === 'function') host.removeListener('plotly_lod', onLod);
            badge.destroy();
            lodTag(host, null);
            host.dataset.azLod = 'off';
            delete host.__azLod;
            host.__azLodHandle = null;
        }
    };
    host.__azLodHandle = handle;
    host.__azLod = { get state() { return state.state; }, get stride() { return state.stride; }, get total() { return state.total; },
        get shown() { return state.shown; }, get previews() { return state.previews; }, get stales() { return state.stales; },
        get fullDraws() { return state.fullDraws; },
        settle: () => { const s = sceneOf(host, subplot); const l = s && lodOf(s, subplot); if (l && typeof l.settle === 'function') l.settle(); } };
    return handle;
}

/**
 * While a continuous control (a slider) is dragged on a large plot, its edits preview at once (layout.lod.edits 'preview'), and hold
 * again once it is let go ('hold'): a held edit of tens of millions of points lands only after a full draw, too late for a slider. A
 * layout edit that draws nothing (the fork reads it at each draw), so it is set in place, without a relayout.
 * @param {HTMLElement} host
 * @param {boolean} on
 */
export function previewEdits(host, on) {
    const want = on ? 'preview' : 'hold';
    for (const lod of [host && host.layout && host.layout.lod, host && host._fullLayout && host._fullLayout.lod]) {
        if (lod && typeof lod === 'object') lod.edits = want;
    }
}

/** Unbind a plot's level of detail (it is drawn again, or leaves large mode): no tag, no badge, no listener. */
function detachGestureLod(host) {
    if (host && host.__azLodHandle) host.__azLodHandle.destroy();
    if (host && host.dataset && host.dataset.azLod) { host.dataset.azLod = 'off'; lodTag(host, null); }
}
