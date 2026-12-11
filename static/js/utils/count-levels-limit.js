/**
 * The level limit of a Count Plot input (design-091-cgene-levels, Amendment 3d): an obs column with more categories than the input takes in
 * this mode (X of a bar at most 200, Split of a 2D histogram at most 8, ...) cannot be drawn whole, so only the levels ticked in `ticked` apply and
 * the data never writes a set. Such an input is INACTIVE while none is ticked (or more than the cap are). A required input (X, and Y of a heatmap)
 * then refuses the plot with the one sentence; an optional one (Split, Color by) is left out of the plot and a tag says so. Pure, so Node tests cover it.
 *
 * What is over is told by the server's `too_many_levels` refusal (the count of levels that hold a cell and the limit), never by the structure's
 * `n_categories`, which counts declared categories (utils/factor-limit.js). `ctx.sourceLevels(p)` gives what the page has learned.
 *
 * The cap counts the ticked levels only, as the server counts them (the reserved levels, "other" among them, are not levels for a limit), so
 * "Count as Other" stays a free choice over the limit: its bar is one beyond the cap.
 */
import { limitOf, levelState, checkOf } from './plot-levels.js';

/** The input as the server is asked for it over the limit: a fixed list of the ticked ids, whatever the mode stored (the sets stay in the config). */
function overWire(p, ticked) {
    const out = { ...p, levels: [...ticked] };
    delete out.ticked;
    delete out.unticked;
    delete out.fixed;
    return out;
}

/**
 * The plan's inputs after the limit: an over-limit input with some levels ticked asks for them alone; one with none ticked (or too many) is left
 * out when optional, and left as it is when required (its source count then refuses the plan, which says so).
 * @param {Array<{input: string, numeric: boolean, partitioning: Object}>} plan
 * @param {{sourceLevels?: (p: Object) => ?number}} ctx
 * @param {Object} limits - the mode's limits per input (count-plot-model.js `modeLimits`): `limits[input].levels` is the most levels it takes
 * @param {boolean} needsY - the mode needs a Y (a heatmap): X, Y and the most frequent level's factor (what the plot draws) are required, Split (Color by) is optional
 * @returns {{plan: Object[], skipped: Array<{input: string, count: number, cap: number, ticked: number, tooMany: boolean}>, tooMany: string[]}}
 *   `tooMany`: the required inputs with more levels ticked than the cap
 */
export function limitPlan(plan, ctx, limits, needsY) {
    const requiredOf = (e) => e.input === 'x' || e.input === 'factor' || (e.input === 'y' && needsY);
    const skipped = [];
    const tooMany = [];
    const out = [];
    for (const e of plan) {
        const cap = e.numeric || !limits[e.input] ? undefined : limits[e.input].levels;
        const lim = limitOf(cap === undefined || !ctx.sourceLevels ? null : ctx.sourceLevels(e.partitioning), cap === undefined ? null : cap);
        if (!lim.over) { out.push(e); continue; }
        const state = levelState(e.partitioning);
        const check = checkOf(state, lim, state.ticked);
        if (check.inactive && !requiredOf(e)) { skipped.push({ input: e.input, count: lim.count, cap: lim.cap, ticked: check.ticked, tooMany: check.tooMany }); continue; }
        if (check.inactive && !check.tooMany) { out.push(e); continue; }      // asked as it is: the server refuses it again, and its notice says so
        if (check.tooMany) tooMany.push(e.input);
        out.push({ ...e, partitioning: overWire(e.partitioning, state.ticked) });
    }
    return { plan: out, skipped, tooMany };
}
