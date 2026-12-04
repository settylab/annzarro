/**
 * The level of detail of a large plot, in words (fork-perf-083 proposal B, the Plotly fork's annzarro/perf-083): above
 * Config.LOD_MIN_POINTS a large 2D plot opens, drags, zooms and resizes with a preview of every k-th point and then draws the full
 * picture in GPU-paced parts; a one-off edit of a fully drawn plot holds the old full picture until the new one lands (stale). The
 * fork owns the draw, the stride and the clock (layout.lod) and reports each state (`plotly_lod`); the app owns the words. Pure: the
 * layout.lod the app passes and what the strip and the badge say; the page's side is panels/plot-utilities/gesture-lod-host.js.
 */
import { compactCount } from './coverage.js';

/**
 * The layout.lod of a large 2D plot from Config (config.js LOD_*; the lead re-measures them on the real GPU), or null when the level of
 * detail is off (LOD_MIN_POINTS 0, an administrator's switch). `edits` is 'hold' (an edit of a fully drawn plot keeps its old picture
 * until the new one is drawn); a continuous control sets 'preview' while it is dragged.
 * @param {Object} defaults - Config.DEFAULTS
 * @returns {?{minpoints: number, budget: number, maxstride: number, settle: number, edits: string}}
 */
export function lodLayout(defaults) {
    const d = defaults || {};
    const min = Number(d.LOD_MIN_POINTS) || 0;
    if (!(min > 0)) return null;
    return { minpoints: min, budget: Number(d.LOD_BUDGET) || 2500000, maxstride: Number(d.LOD_MAX_STRIDE) || 64,
        settle: Number.isFinite(Number(d.LOD_SETTLE_MS)) ? Number(d.LOD_SETTLE_MS) : 150, edits: 'hold' };
}

/**
 * The scene.lod of a large 3D plot (the fork's rotation preview, design-next/large-3d-083.md 3.2) from Config (LOD3D_*), or null when it
 * is off for the kind of plot (a minimum of 0). Opaque points are previewed from LOD3D_MIN_POINTS; translucent ones (depth blending, much
 * dearer a point) from the lower LOD3D_MIN_POINTS_TRANSLUCENT, with a smaller budget and a larger stride cap. No `edits`: a 3D scene has
 * no hold state, and an edit draws in full.
 * @param {Object} defaults - Config.DEFAULTS
 * @param {boolean} translucent - the points are drawn with an opacity below 1
 * @returns {?{minpoints: number, budget: number, maxstride: number, settle: number}}
 */
export function lod3dLayout(defaults, translucent) {
    const d = defaults || {};
    const min = Number(translucent ? d.LOD3D_MIN_POINTS_TRANSLUCENT : d.LOD3D_MIN_POINTS) || 0;
    if (!(min > 0)) return null;
    return { minpoints: min,
        budget: Number(translucent ? d.LOD3D_BUDGET_TRANSLUCENT : d.LOD3D_BUDGET) || 2500000,
        maxstride: Number(translucent ? d.LOD3D_MAX_STRIDE_TRANSLUCENT : d.LOD3D_MAX_STRIDE) || 64,
        settle: Number.isFinite(Number(d.LOD_SETTLE_MS)) ? Number(d.LOD_SETTLE_MS) : 150 };
}

/** 2nd, 4th, 8th, 16th, 32nd, 64th. */
function ordinal(k) {
    const last = k % 10;
    const suffix = k % 100 >= 11 && k % 100 <= 13 ? 'th' : last === 1 ? 'st' : last === 2 ? 'nd' : last === 3 ? 'rd' : 'th';
    return `${k}${suffix}`;
}

/**
 * What the plot says in a state of `plotly_lod`, in its own unit: the strip tag, its title and the badge over the plot; null when it
 * says nothing (the full picture, or no level of detail). `total` is the visible points (hidden groups count for nothing).
 * @param {{state: string, stride: number, total: number}} lod
 * @param {string} unit - 'cell' (the plot's own word)
 * @param {{scene?: boolean}} [options] - `scene`: a 3D plot, which turns or zooms (it never opens, moves or is resized in a preview)
 * @returns {?{tag: string, title: string, badge: ?string}}
 */
export function lodWords({ state, stride, total }, unit, { scene = false } = {}) {
    if (state === 'preview' && stride > 1) {
        const every = `every ${ordinal(stride)} ${unit}`;
        const what = scene ? 'turns or zooms' : 'opens, moves or is resized';
        return {
            tag: 'Drawing all points…',
            title: `${every[0].toUpperCase()}${every.slice(1)} is shown while the plot ${what}; all ${compactCount(total)} ${unit}s are drawn as soon as it is still.`,
            badge: `Preview: ${every}`
        };
    }
    if (state === 'stale') {
        return {
            tag: 'Updating…',
            title: `The last full picture stays on screen until all ${compactCount(total)} ${unit}s are drawn with the change.`,
            badge: null
        };
    }
    return null;
}
