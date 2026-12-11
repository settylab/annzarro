/**
 * The level limit of a Count Plot input (design-091-cgene-levels, Amendment 3d): an obs column with more categories than the input takes in
 * this mode (X of a bar at most 200, Split of a 2D histogram at most 8, ...) cannot be drawn whole, so only the levels ticked in `ticked` apply and
 * the data never writes a set. Such an input is INACTIVE while none is ticked (or more than the cap are), and the plot waits with the one sentence. Pure,
 * so Node tests cover it.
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
 * The plan's inputs after the limit: an over-limit input with some levels ticked (at most the cap) asks for them alone; one with none ticked is asked
 * for as it is, and the server refuses it again, which the notice says; one with more ticked than the cap is refused by the plan (`tooMany`). Every
 * input waits the same: a plot drawn without the input the user chose would be read wrongly (operator, 2026-12-10).
 * @param {Array<{input: string, numeric: boolean, partitioning: Object}>} plan
 * @param {{sourceLevels?: (p: Object) => ?number}} ctx
 * @param {Object} limits - the mode's limits per input (count-plot-model.js `modeLimits`): `limits[input].levels` is the most levels it takes
 * @returns {{plan: Object[], tooMany: string[]}} `tooMany`: the inputs with more levels ticked than the cap
 */
export function limitPlan(plan, ctx, limits) {
    const tooMany = [];
    const out = plan.map((e) => {
        const cap = e.numeric || !limits[e.input] ? undefined : limits[e.input].levels;
        const lim = limitOf(cap === undefined || !ctx.sourceLevels ? null : ctx.sourceLevels(e.partitioning), cap === undefined ? null : cap);
        if (!lim.over) return e;
        const state = levelState(e.partitioning);
        const check = checkOf(state, lim, state.ticked);
        if (check.inactive && !check.tooMany) return e;
        if (check.tooMany) tooMany.push(e.input);
        return { ...e, partitioning: overWire(e.partitioning, state.ticked) };
    });
    return { plan: out, tooMany };
}
