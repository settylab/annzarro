/**
 * A grouping's factors as a consumer draws them (the Cell-Gene Plot's colour strips, the Count Plot's rings): pure
 * functions of a recipe, the reply that has the groups and the upstream names, colours and order of the seam
 * (utils/group-sources.js). No DOM, no page state.
 */
import { groupLevelId, parseLevelId, RESERVED } from './level-id.js';
import { NO_COLOUR, groupingColours, factorColours, defaultSteps } from './grouping-colours.js';
import { defaultLabelMaps, sourceName } from './cell-grouping.js';

/**
 * @type {WeakMap<Object, {names: Object, generatedNames: Object, colors: Object, order: string[], off: string[]}>} an upstream grouping's
 * order -> its groups as the levels of a factor: `g:<key>` to the name, the generated name and the colour, and the ids in
 * the upstream's display order. The empty groups are in them (no cell shown has them), the collected one too.
 */
const levelMaps = new WeakMap();

/**
 * The groups of an upstream grouping (its `groupingOrder`) as the levels of a factor of a part that uses it.
 * @param {{all: Object[]}} ord
 */
export function groupsAsLevels(ord) {
    let out = levelMaps.get(ord);
    if (!out) {
        out = { names: {}, generatedNames: {}, colors: {}, order: [], off: [] };
        for (const g of ord.all) {
            const id = groupLevelId(g.key);
            if (g.off) out.off.push(id);
            out.names[id] = g.name;
            out.generatedNames[id] = g.generated;
            out.colors[id] = g.colour || NO_COLOUR;
            out.order.push(id);
        }
        levelMaps.set(ord, out);
    }
    return out;
}

/**
 * @typedef {Object} FactorView
 * @property {number} index - the factor's place in the grouping
 * @property {Object} source - what the factor is made of
 * @property {string} title - its name (the title of its panel, else its column)
 * @property {string[]} levels - the reply's level ids, in the engine's order
 * @property {string[]} ordered - the ids in the factor's display order (the grouping's rule for it, the tail last); `levels` when no order is given
 * @property {(id: string) => string} labelOf - a rename, else the default label
 * @property {(id: string) => (string|null)} colourOf - the factor's colour of a level, null when it has none (a reserved level)
 * @property {number} defaultSteps - the colour steps it takes of the default palette (0 when it has colours of its own)
 * @property {(offset: number) => Map<string, string>} coloursFrom - its colours with the default palette started `offset` steps along
 */

/**
 * The factors of a grouping as a consumer draws them: one view per factor, with its levels, labels and colours.
 * @param {Object} recipe - the grouping recipe the reading is of (its `partitionings`)
 * @param {Object} reading - the reply (with the upstream names of a factor that is a grouping): `partitionings[i].levels`
 * @param {{colours?: Map<string, string>[], order?: {levels: string[][]}|null, titleOf?: Function}} [extra] - each factor's colours
 *   as the recipe has them now (the seam's `coloursOf().factors`; left out, the recipe's own), the grouping's order and the title of a panel
 * @returns {FactorView[]}
 */
export function factorViews(recipe, reading, { colours, order, titleOf } = {}) {
    const parts = recipe && Array.isArray(recipe.partitionings) ? recipe.partitionings : [];
    if (!reading || !Array.isArray(reading.partitionings)) return [];
    const maps = defaultLabelMaps(recipe, reading, titleOf);
    const factors = colours || groupingColours(recipe, reading).factors;
    return parts.map((p, i) => {
        const info = reading.partitionings[i] || {};
        const levels = Array.isArray(info.levels) ? info.levels : [];
        const sorted = order && Array.isArray(order.levels) && Array.isArray(order.levels[i]) ? order.levels[i] : levels;
        return {
            index: i, source: p.source, title: sourceName(p.source, titleOf), levels, ordered: sorted,
            // the colour steps the factor takes of the default palette, and its colours with the palette started `offset` steps along (the pie's rings)
            defaultSteps: defaultSteps(p, info, levels), coloursFrom: (offset) => factorColours(p, info, levels, { offset }),
            labelOf: (id) => (p.labels && p.labels[id]) || maps[i].get(id) || id,
            colourOf: (id) => (factors[i] && factors[i].get(id)) || null
        };
    });
}

/**
 * A group's key from its level id (`g:<key>`) or from a key; null for an id that is no group's (a reserved id, a category).
 * @param {string|string[]} idOrKey
 * @returns {string[]|null}
 */
export function keyOf(idOrKey) {
    if (Array.isArray(idOrKey)) return idOrKey;
    const level = parseLevelId(idOrKey);
    return level && level.kind === 'group' ? level.key : null;
}

const isReservedId = (id) => id === RESERVED.small || id === RESERVED.other || id === RESERVED.na;

/**
 * Whether a key is a path through the factors: one level per factor. The collected small group (`['@small']`), the plot's own
 * other and the cells with no group (one element) are not; a factor's own `@na` or `@other` inside a full key is.
 * @param {string[]|null} key
 * @param {FactorView[]} views
 */
export function isPath(key, views) {
    if (!Array.isArray(key) || key.length !== views.length || !key.length) return false;
    return !(key.length === 1 && isReservedId(key[0]));
}

/**
 * The levels of a factor that some key has, in the engine's order (or the factor's display order with `ordered`).
 * @param {FactorView} view
 * @param {(string[]|null)[]} keys
 * @param {{ordered?: boolean}} [how]
 */
// export-unused-ok: the Node tests read it; legendOf is its caller
export function levelsPresent(view, keys, { ordered = false } = {}) {
    const present = new Set();
    for (const key of keys) if (key && key[view.index] !== undefined) present.add(key[view.index]);
    return (ordered ? view.ordered : view.levels).filter((id) => present.has(id));
}

/**
 * The legend entries of a factor: its levels that some key has, each with its label and colour (`grey` for a level with none).
 * @returns {{id: string, label: string, colour: string}[]}
 */
export function legendOf(view, keys, grey, how) {
    return levelsPresent(view, keys, how).map((id) => ({ id, label: view.labelOf(id), colour: view.colourOf(id) || grey }));
}

/**
 * The Cell-Gene Plot's strips: one per factor, the colour and the level name of each drawn group (the collected small group and a
 * group with no key take `grey` and no name), and the strip's legend.
 * @param {FactorView[]} views
 * @param {(string[]|null)[]} keys - the key of each drawn group, in drawing order
 * @param {string} grey
 * @returns {{title: string, colours: string[], levels: string[], legend: {label: string, colour: string}[]}[]}
 */
export function stripsOf(views, keys, grey) {
    return views.map((view) => {
        const colours = [];
        const names = [];
        for (const key of keys) {
            if (!key || (key.length === 1 && key[0] === RESERVED.small) || key[view.index] === undefined) {
                colours.push(grey);
                names.push('');
            } else {
                colours.push(view.colourOf(key[view.index]) || grey);
                names.push(view.labelOf(key[view.index]));
            }
        }
        return { title: view.title, colours, levels: names, legend: legendOf(view, keys, grey).map(({ label, colour }) => ({ label, colour })) };
    });
}

/**
 * The colours of the rings of a pie, one map for each factor ring in ring order, and where the default palette stands after them. Going
 * outwards, a ring on the default palette starts where the ring inside it stopped, so no two neighbours share a default colour; a ring with
 * colours of its own keeps them and takes no steps. The figure's slices and its legend read these maps and no other.
 * @param {FactorView[]} views - the grouping's factors
 * @param {number[]} path - the factors that are rings, in ring order
 * @returns {{maps: Map<string, string>[], next: number}} `next`: the first default step no ring has taken (the groups ring's)
 */
export function ringColours(views, path) {
    let next = 0;
    const maps = path.map((i) => {
        const view = views[i];
        if (!view.defaultSteps) return new Map(view.levels.map((id) => [id, view.colourOf(id)]).filter(([, c]) => c));
        const map = view.coloursFrom(next);
        next += view.defaultSteps;
        return map;
    });
    return { maps, next };
}

/**
 * How each group is coloured where a pie of rings must read it again (utils/grouping-colours.js `rules`), by the group's level id: only the
 * groups that follow the default palette by their place, or a factor. Attached to a part that is a grouping, as `groupRules`.
 */
export function groupRulesOf(groups, rules) {
    const out = {};
    groups.forEach((g, i) => { if (rules[i]) out[groupLevelId(g.key)] = rules[i]; });
    return out;
}
