/**
 * Keep the zoom of a plot with two axes that is not a Cell Plot or a Gene Plot (the Cell-Gene Plot, the Cell Count
 * Plot). Those two keep `viewport2D` in their settings (plot-make-helper.js attachViewportTracking); these panels
 * draw their figure afresh from their configuration on every change, so the zoom is kept here, in one place:
 *
 * - The zoom is `{axes, xrange?, yrange?}` in the units of the axes, as the axes run (a reversed axis keeps its
 *   high end first). It is saved in the panel's configuration under the same name, `viewport2D`: a link, a panel set,
 *   a history entry and the header's Refresh carry it, and a configuration without it is fitted, as before.
 * - `axes` says what the ranges were made on: a key the panel gives for the plane drawn (for a categorical axis, its
 *   categories in order; for a number axis, its title). A zoom is applied only to a drawing with the same key. A
 *   redraw with other categories, other fields, the other way round, is drawn fitted, and the zoom is kept for the
 *   day the key is the same again, as the Cell Plot does.
 * - Positions on a categorical axis are the same for the same categories, so the same set in the same order is the
 *   only case a range means something; any other is not guessed.
 * - Reset axes and a double click (Plotly sends the fitted ranges or autorange) drop the zoom, also a zoom that was restored from a link or an
 *   undo: Plotly is told the fitted view is the one the graph was first drawn with (`homeIsFitted`).
 * - It is not a setting: no undo step, no redraw. The panel keeps the value here, not in its configuration
 *   object, so a zoom is never a change that redraws or that Undo takes back.
 */
import { roundedRange } from './view-rounding.js';

/** The graph's afterplot listener that keeps Plotly's record of the first ranges at the fitted ones. */
const HOME = new WeakMap();

const isRange = (r) => Array.isArray(r) && r.length === 2 && r.every((v) => typeof v === 'number' && Number.isFinite(v));

/** A stored zoom as it is kept: `{axes, xrange?, yrange?}` or null. */
function cleanZoom(raw) {
    if (!raw || typeof raw !== 'object' || typeof raw.axes !== 'string' || !raw.axes) return null;
    const out = { axes: raw.axes };
    if (isRange(raw.xrange)) out.xrange = [raw.xrange[0], raw.xrange[1]];
    if (isRange(raw.yrange)) out.yrange = [raw.yrange[0], raw.yrange[1]];
    return out.xrange || out.yrange ? out : null;
}

/** A short key for what an axis pair shows: the same parts always give the same key. */
export function planeKey(...parts) {
    const text = JSON.stringify(parts);
    let h = 5381;
    for (let i = 0; i < text.length; i++) h = ((h * 33) ^ text.charCodeAt(i)) >>> 0;
    return `${h.toString(36)}.${text.length}`;
}

const titleOf = (axis) => (axis && axis.title && typeof axis.title === 'object' ? axis.title.text : axis && axis.title) || '';

/**
 * The key of the plane a figure's layout draws: for each axis its type, title and direction, and its categories when
 * they are given as ticks. For a panel whose ticks are not the whole of its categories this is not the key to use.
 */
function layoutPlaneKey(layout) {
    const part = (a) => (a ? [a.type || '', titleOf(a), a.autorange === 'reversed' ? 1 : 0, a.tickmode === 'array' ? [a.tickvals, a.ticktext] : 0] : 0);
    return planeKey(part(layout.xaxis), part(layout.yaxis));
}

/** Whether a layout has a plane a user can zoom: two shown axes that are not fixed, and no 3D scene. */
function zoomable(layout) {
    const x = layout && layout.xaxis, y = layout && layout.yaxis;
    return !!x && !!y && !layout.scene && !x.fixedrange && !y.fixedrange && x.visible !== false && y.visible !== false;
}

const sameRange = (a, b) => isRange(a) && isRange(b)
    && Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) <= 1e-6 * (Math.abs(b[1] - b[0]) || 1);

/**
 * One panel's zoom. `onChange` is told when the user's own zoom changed the value (the panel tells its session).
 * @param {{onChange?: Function}} [options]
 */
export function createPlaneZoom({ onChange } = {}) {
    let value = null;
    let applying = false;
    /** what the figure drawn last is: its key, and the ranges and autorange it is fitted at */
    let drawn = { key: null, fitted: { x: null, y: null }, auto: { x: true, y: true } };

    const eventRange = (e, axis) => {
        if (isRange(e[`${axis}.range`])) return [e[`${axis}.range`][0], e[`${axis}.range`][1]];
        const a = e[`${axis}.range[0]`], b = e[`${axis}.range[1]`];
        return typeof a === 'number' && typeof b === 'number' ? [a, b] : null;
    };

    function write(next) {
        if (JSON.stringify(next) === JSON.stringify(value)) return;
        value = next;
        if (onChange) onChange(value);
    }

    /** The axes drawn at ranges of their own go back to those, not to what Plotly would fit to the points. */
    function backToFitted(gd) {
        const update = {};
        for (const axis of ['x', 'y']) if (drawn.fitted[axis]) update[`${axis}axis.range`] = [...drawn.fitted[axis]];
        if (!Object.keys(update).length || typeof Plotly === 'undefined') return;
        applying = true;
        Promise.resolve(Plotly.relayout(gd, update)).catch(() => {}).then(() => { applying = false; });
    }

    /** Plotly's record of the ranges the graph was first drawn with (what Reset axes returns to): the fitted ranges, else none. */
    function homeIsFitted(gd) {
        const fl = gd && gd._fullLayout;
        if (!fl || !drawn.key) return;
        for (const axis of ['x', 'y']) {
            const a = fl[`${axis}axis`];
            if (!a) continue;
            const fitted = drawn.fitted[axis];
            // _rangeInitial is Plotly 2.20's record; 2.26 and later keep one per end
            if (fitted) { a._rangeInitial = [fitted[0], fitted[1]]; a._rangeInitial0 = fitted[0]; a._rangeInitial1 = fitted[1]; }
            else { delete a._rangeInitial; delete a._rangeInitial0; delete a._rangeInitial1; }
        }
    }

    function onRelayout(e, gd) {
        if (applying || !e || !drawn.key) return;
        if (e['xaxis.autorange'] || e['yaxis.autorange']) {
            write(null);
            backToFitted(gd);
            return;
        }
        const xr = eventRange(e, 'xaxis'), yr = eventRange(e, 'yaxis');
        if (!xr && !yr) return;
        // the axis not in the event stays as it was: the zoom's, else the fitted
        const keep = (axis, now) => now || (value && value.axes === drawn.key ? value[`${axis}range`] : null) || null;
        const x = keep('x', xr), y = keep('y', yr);
        // Plotly resets an axis it drew at explicit ranges to those ranges: the zoom is gone, not a zoom to the fitted view
        if ([[x, drawn.fitted.x], [y, drawn.fitted.y]].every(([r, f]) => !r || sameRange(r, f))) {
            write(null);
            return;
        }
        const next = { axes: drawn.key };
        if (x) next.xrange = roundedRange(x);
        if (y) next.yrange = roundedRange(y);
        write(next);
    }

    const controller = {
        /** The zoom, or null. */
        get value() { return value; },
        /** Take a zoom from a saved configuration (no `onChange`). Whether it changed. */
        load(raw) {
            const next = cleanZoom(raw);
            const changed = JSON.stringify(next) !== JSON.stringify(value);
            value = next;
            return changed;
        },
        /**
         * The layout to draw for the plane `key`: the zoom's ranges on it when the zoom was made on this plane.
         * Records what the figure is, for the zoom the user makes next and for a reset. A layout with no plane to
         * zoom (a pie, a Venn diagram, a 3D scene) is returned as it is.
         */
        forLayout(layout, key = layoutPlaneKey(layout)) {
            drawn = { key: null, fitted: { x: null, y: null }, auto: { x: true, y: true } };
            if (!zoomable(layout) || !key) return layout;
            const explicit = (a) => (isRange(a.range) && a.autorange !== true && a.autorange !== 'reversed' ? [a.range[0], a.range[1]] : null);
            drawn = { key, fitted: { x: explicit(layout.xaxis), y: explicit(layout.yaxis) },
                auto: { x: layout.xaxis.autorange === undefined ? true : layout.xaxis.autorange, y: layout.yaxis.autorange === undefined ? true : layout.yaxis.autorange } };
            if (!value || value.axes !== key) return layout;
            const out = { ...layout, xaxis: { ...layout.xaxis }, yaxis: { ...layout.yaxis } };
            for (const axis of ['x', 'y']) {
                const range = value[`${axis}range`];
                if (!range) continue;
                out[`${axis}axis`].range = [range[0], range[1]];
                out[`${axis}axis`].autorange = false;
            }
            // axes that follow the main ones (bands beside the matrix) hold the same range
            for (const name of Object.keys(layout)) {
                const m = /^([xy])axis\d+$/.exec(name);
                const follows = m && layout[name] && layout[name].matches;
                const range = follows && value[`${follows}range`];
                if (range && (follows === 'x' || follows === 'y')) out[name] = { ...layout[name], range: [range[0], range[1]] };
            }
            return out;
        },
        /** Listen to the zoom of a graph drawn (again) with `forLayout`. Safe to call after every draw. */
        attach(gd) {
            if (!gd || typeof gd.on !== 'function') return;
            if (gd.__azPlaneZoomHandler && typeof gd.removeListener === 'function') gd.removeListener('plotly_relayout', gd.__azPlaneZoomHandler);
            gd.__azPlaneZoomHandler = (e) => onRelayout(e, gd);
            gd.on('plotly_relayout', gd.__azPlaneZoomHandler);
            // Reset axes goes back to what the graph first drew: a restored zoom is drawn as the axis's own range, so Plotly would make that the
            // "home". The record is the fitted view instead (the range the layout was made with, or none: Plotly then autoranges).
            if (HOME.has(gd) && typeof gd.removeListener === 'function') gd.removeListener('plotly_afterplot', HOME.get(gd));
            HOME.set(gd, () => homeIsFitted(gd));
            gd.on('plotly_afterplot', HOME.get(gd));
            homeIsFitted(gd);
            // what PanelManager.applyViewport moves a drawn graph with (Back, Forward, a panel set, the header's Refresh)
            gd.__azPlaneZoom = { apply: (raw) => controller.apply(gd, raw) };
        },
        /**
         * Put the drawn graph at the zoom `raw` (null: fitted), with one relayout. False when the graph cannot take it
         * (nothing drawn there): the caller draws the panel again.
         */
        async apply(gd, raw) {
            controller.load(raw);
            if (!gd || !gd._fullLayout || !drawn.key || typeof Plotly === 'undefined') return false;
            const update = {};
            const zoomed = value && value.axes === drawn.key ? value : null;
            for (const axis of ['x', 'y']) {
                const range = zoomed && zoomed[`${axis}range`];
                if (range) update[`${axis}axis.range`] = [range[0], range[1]];
                else if (drawn.fitted[axis]) update[`${axis}axis.range`] = [...drawn.fitted[axis]];
                else update[`${axis}axis.autorange`] = drawn.auto[axis] === false ? true : drawn.auto[axis];
            }
            applying = true;
            try { await Plotly.relayout(gd, update); } finally { applying = false; }
            return true;
        }
    };
    return controller;
}
