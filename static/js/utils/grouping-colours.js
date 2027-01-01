/**
 * The one place a factor's and a grouping's colours are decided (operator decision 33). The group grid, the Cell Plot
 * (regular and large), the Cell-Gene strips and their legend, and the Count Plot's bars, slices and densities all ask
 * here, so a level or a group has one colour in every panel.
 *
 * A factor (`factorColours`), by priority:
 *   1. `partitioning.colors.overrides[levelId]`, a valid colour;
 *   2. `partitioning.colors.palette`: a named palette of plot-utilities/colors.js (discrete palettes keep their order,
 *      continuous ones are stepped through), or `default` for the app's group colours whatever the dataset stores;
 *   3. the default: an unbinned categorical or boolean factor takes the colours the reply carries (the dataset's
 *      `uns.<key>_colors`, which the server sends when there are at least as many as categories) when they are all
 *      valid; a binned factor takes viridis sampled over its bins in order; any other the app's group colours in level
 *      order (the ten largest in ten clearly different colours, then golden-angle hues, repeating past 64).
 * A reserved level (other, small, missing, zero) has no colour: the consumer draws its theme's grey. A table factor's `in`
 * and `out` are ordinary levels: palette colours in level order (in first), overridable like any level's.
 *
 * A grouping (`groupingColours`), by priority for each group:
 *   1. the `color` of the `recipe.groupOverrides` entry named as the group's generated name (cell-grouping.js
 *      `generatedGroupNames`, operator decision 38); an entry whose name no group has now applies to none and stays;
 *   2. a grouping of one factor: that factor's colour of the group's level;
 *   3. `recipe.colors.by` = factor k: the colour of the group's level of factor k; `'shades'`: a shade of the colour of its level
 *      of the first categorical factor (utils/shades.js), by its place among that level's groups;
 *   4. `recipe.colors.palette` (a named palette) or the app's group colours, by the group's place in group order,
 *      repeating by the 64 colour groups (categories.js `groupOf`).
 * The collected small group has no colour unless it is overridden.
 *
 * Pure, so Node tests cover it.
 */
import { parseLevelId, RESERVED } from './level-id.js';
import { groupOverridesOf } from './group-overrides.js';
import { isColourString } from './uns-palette.js';
import { GROUP_COLOURS, groupOf, categoryCount } from './categories.js';
import { DEFAULT_PALETTE } from './palettes.js';
import { FAMILY, SHADES, TABLE_PARENTS, shadePlan, shadesFactor } from './shades.js';
import { generateDiscreteColors, groupColours } from '../panels/plot-utilities/colors.js';

/** The grey a consumer draws for a group that has no colour of its own (the collected small group). */
export const NO_COLOUR = '#969696';

const SEQUENTIAL = 'viridis';
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const COLOURED = new Set([RESERVED.in, RESERVED.out]);
const isReserved = (id) => { const level = parseLevelId(id); return !!level && level.kind === 'reserved' && !COLOURED.has(id); };
const valid = (colour) => isColourString(colour);

/** `n` colours of a named palette, or null when the name is not one this build knows. */
function named(n, name) {
    if (typeof name !== 'string' || !name || name === 'default') return null;
    try {
        return groupColours(n, name);
    } catch {
        return null;
    }
}

/** `n` colours of a sequential map, in order, the first for one bin. */
function sequential(n, name) {
    if (n <= 0) return [];
    try {
        return n === 1 ? [generateDiscreteColors(2, name)[0]] : generateDiscreteColors(n, name);
    } catch {
        return n === 1 ? [generateDiscreteColors(2, SEQUENTIAL)[0]] : generateDiscreteColors(n, SEQUENTIAL);
    }
}

/** The colour at colour index `i`, repeating by the 64 colour groups past the palette. */
const at = (colours, i) => colours[i % colours.length];

/**
 * The colour index of each plain level (design 3.2): fixed by what the level is, never by its rank among the levels
 * shown. A table's in is 0 and out 1; a category is its position in the column's stored category list; a boolean is false
 * 0, true 1; a level with no stored list (a number split by its values, text, a grouping's group) is its place among the
 * levels the server lists. Reserved levels are not in `plain`, so they never take a step.
 * @returns {{index: Map<string, number>, total: number}} `total`: the number of colour steps the column has
 */
function levelIndexes(info, plain) {
    const cats = info && Array.isArray(info.categories) ? info.categories : null;
    const position = cats ? new Map(cats.map((id, i) => [id, i])) : null;
    const index = new Map();
    let step = 0;
    let top = 0;
    for (const id of plain) {
        let k;
        if (id === RESERVED.in) k = 0;
        else if (id === RESERVED.out) k = 1;
        else if (position && position.has(id)) k = position.get(id);
        else if (info && info.boolean && (id === 'c:false' || id === 'c:true')) k = id === 'c:true' ? 1 : 0;
        else k = (position ? cats.length : 0) + step++;
        index.set(id, k);
        top = Math.max(top, k + 1);
    }
    return { index, total: Math.max(top, cats ? cats.length : 0) };
}

/**
 * The dataset's own colours of a factor (`info.colors`) when they are used, else null: some of the plain levels have one and
 * every one given is a colour. A level without one takes the default palette's. The one condition: the drawing
 * (`factorColours`) and what a menu says of it (`factorColourSource`) both ask here.
 */
function storedColours(info, plain) {
    const dataset = info && isObject(info.colors) ? info.colors : null;
    const given = dataset ? plain.filter((id) => dataset[id] !== undefined) : [];
    return given.length > 0 && given.every((id) => valid(dataset[id])) ? dataset : null;
}

/**
 * The colour of each level of a factor.
 * @param {{binning?: Object, colors?: {palette?: string, overrides?: Object}}} partitioning - the factor, from the recipe
 * @param {{levels?: string[], colors?: Object}} info - the reply's partitioning of it: the colours a column carries
 * @param {string[]} [levels] - the ids to colour, in order (default: the reply's levels)
 * @returns {Map<string, string>} level id to colour; a reserved level is not in it
 */
export function factorColours(partitioning, info, levels) {
    const part = partitioning || {};
    const spec = isObject(part.colors) ? part.colors : {};
    const ids = Array.isArray(levels) ? levels : (info && Array.isArray(info.levels) ? info.levels : []);
    const plain = ids.filter((id) => !isReserved(id));
    const binned = !!part.binning;
    const out = new Map();
    let colours = null;
    if (binned) {
        colours = sequential(plain.length, spec.palette && spec.palette !== 'default' ? spec.palette : SEQUENTIAL);
        plain.forEach((id, i) => out.set(id, colours[i]));
    } else {
        const { index, total } = levelIndexes(info, plain);
        // a sampled palette is sampled over the column's full category count, never over the levels shown
        const steps = Math.min(Math.max(total, plain.length), GROUP_COLOURS);
        const own = named(steps, spec.palette);
        // a later factor of a grouping draws the default palette from the colour chosen when it was added (`colors.start`): the 64 colours of
        // one list, the index moved along; a palette of its own or the dataset's colours ignore it
        const start = Number.isInteger(spec.start) && spec.start > 0 && !own ? spec.start % GROUP_COLOURS : 0;
        colours = own || groupColours(start ? GROUP_COLOURS : steps);
        const dataset = spec.palette ? null : storedColours(info, plain);
        plain.forEach((id) => out.set(id, dataset && valid(dataset[id]) ? dataset[id] : at(colours, index.get(id) + start)));
    }
    if (isObject(spec.overrides)) {
        for (const id of plain) if (valid(spec.overrides[id])) out.set(id, spec.overrides[id]);
    }
    return out;
}

/**
 * Where the colours `factorColours` gives a factor come from, by its own condition (`storedColours`): 'stored' (the dataset's,
 * the default palette for a level without one), 'palette' (a binned factor's map, or a named palette) or 'default'.
 * `available`: with 'stored', the colour of each plain level, in order, before any set by hand; else null.
 * @param {Object} partitioning - as `factorColours` takes it, like `info` and `levels`
 * @returns {{source: ('stored'|'palette'|'default'), available: (string[]|null)}}
 */
// export-unused-ok: the Node tests (grouping-colours.test.mjs) hold it; countColourSource below builds on it
export function factorColourSource(partitioning, info, levels) {
    const part = partitioning || {};
    const spec = isObject(part.colors) ? part.colors : {};
    const ids = Array.isArray(levels) ? levels : (info && Array.isArray(info.levels) ? info.levels : []);
    if (part.binning || named(GROUP_COLOURS, spec.palette)) return { source: 'palette', available: null };
    if (spec.palette || !storedColours(info, ids.filter((id) => !isReserved(id)))) return { source: 'default', available: null };
    const own = factorColours({ ...part, colors: { ...spec, overrides: undefined } }, info, ids);
    return { source: 'stored', available: [...own.values()].map(asHex) };
}

/**
 * What the Level palette menu of a count plot says of the factor that is coloured (a heatmap's most frequent factor, else the
 * split, else x): `available`, the colours of its own (the dataset's, or a grouping's) that choosing no palette draws,
 * whichever palette is chosen now, so that the menu goes on offering them (as `categoricalColours` does); `first`, whose they
 * are, for the menu's first entry.
 * @param {Object} config - the count plot's config
 * @param {{axes: Object[], top: ?Object}} table - the drawn table: its axes, each with `input`, `info` and `levels`, and `top`, the
 *   levels and info of a most frequent factor, which is summed away and so is no axis
 * @param {boolean} usePalette - whether levels are coloured at all (`colorUse().palette`)
 * @param {string} groupingType - the source type of a grouping (`cellGroupType()`; importing it here would close a cycle)
 * @returns {{first: ('dataset'|'grouping'|'default'), available: (string[]|null)}}
 */
export function countColourSource(config, table, usePalette, groupingType) {
    const of = (input) => table.axes.find((a) => a.input === input);
    const axis = !usePalette ? null : config.mode === 'heatmap' ? table.top && { ...table.top, input: 'factor' } : of('split') || of('x');
    if (!axis) return { first: 'default', available: null };
    const part = axis.input === 'factor' ? config.value && config.value.factor : config[axis.input];
    const { available } = factorColourSource(part, axis.info, axis.levels);
    return { first: !available ? 'default' : part && part.source && part.source.type === groupingType ? 'grouping' : 'dataset', available };
}

/**
 * The levels of a factor whose colours were chosen, not given by position in the default palette: a binned factor's sequential map, an
 * override, a palette of its own and the dataset's stored colours (the same rules as `factorColours`).
 * @returns {Set<string>}
 */
function factorChosen(partitioning, info, levels) {
    const part = partitioning || {};
    const spec = isObject(part.colors) ? part.colors : {};
    const ids = Array.isArray(levels) ? levels : (info && Array.isArray(info.levels) ? info.levels : []);
    const plain = ids.filter((id) => !isReserved(id));
    const chosen = new Set();
    const stored = !spec.palette && !part.binning && !!storedColours(info, plain);
    const all = !!part.binning || !!named(GROUP_COLOURS, spec.palette) || stored;
    for (const id of plain) if (all || (isObject(spec.overrides) && valid(spec.overrides[id]))) chosen.add(id);
    return chosen;
}

/** The colours a factor takes of the default palette when its column's size is not known (the palette's hand-picked run). */
const DEFAULT_COLOUR_BLOCK = 10;
const BINNED_MAPS = ['viridis', 'magma', 'cividis', 'plasma'];
const hasPalette = (p) => !!(p.colors && typeof p.colors.palette === 'string' && p.colors.palette && p.colors.palette !== 'default');
const plainFactor = (p) => p.source.type === 'obs' || p.source.type === 'table';
const startOf = (p) => (p.colors && Number.isInteger(p.colors.start) ? p.colors.start : 0);

/** How many default colours a categorical factor takes: a table or a boolean column 2, the column's stored category count, else the default block. */
function sizeOf(p, structure) {
    if (p.source.type === 'table') return 2;
    const info = structure && structure.obs && structure.obs.columns_info && p.source.type === 'obs' ? structure.obs.columns_info[p.source.key] : null;
    if (info && /^bool/i.test(String(info.type || ''))) return 2;
    const n = p.source.type === 'obs' ? categoryCount(structure, 'obs', p.source.key) : null;
    return n === null ? DEFAULT_COLOUR_BLOCK : Math.min(n, GROUP_COLOURS);
}

/**
 * Factor `i` of a recipe with the default colours it gets as a factor ADDED to its grouping (design 12c): a later categorical factor starts
 * the default palette where the earlier ones end (`colors.start`), a later binned factor takes the first sequential map no other binned factor
 * draws (`colors.palette`). Done once, by whoever adds the factor, inside the same commit; never by the normaliser (it cannot tell an old recipe
 * from a new one), so a grouping made before keeps its colours. A first factor, a factor with a palette or a start of its own, and a factor that
 * is another grouping are left as they are.
 * @param {Object} recipe - from normalizeGrouping, with the factor already in it
 * @param {number} i - the factor's place
 * @param {Object} [structure] - the dataset's structure, for the size of a column
 * @returns {Object} the recipe (the same one when nothing is chosen)
 */
export function withDefaultColours(recipe, i, structure) {
    const parts = recipe.partitionings;
    const p = parts[i];
    // categorical factors that take the default palette are columns and tables; another grouping used as a factor brings its own colours
    if (!p || hasPalette(p) || startOf(p) || (!p.binning && !plainFactor(p))) return recipe;
    const others = parts.filter((_, j) => j !== i);
    let colors = null;
    if (p.binning) {
        const taken = others.filter((q) => q.binning).map((q) => (hasPalette(q) ? q.colors.palette : 'viridis'));
        const pick = BINNED_MAPS.find((m) => !taken.includes(m)) || [...BINNED_MAPS].sort((a, b) => taken.filter((m) => m === a).length - taken.filter((m) => m === b).length)[0];
        if (pick !== 'viridis' && others.some((q) => q.binning)) colors = { palette: pick };
    } else {
        const ends = others.filter((q) => !q.binning && plainFactor(q) && !hasPalette(q)).map((q) => startOf(q) + sizeOf(q, structure));
        const k = ends.reduce((a, b) => Math.max(a, b), 0) % GROUP_COLOURS;
        if (k > 0) colors = { start: k };
    }
    if (!colors) return recipe;
    const next = parts.map((q, j) => (j === i ? { ...q, colors: { ...(q.colors || {}), ...colors } } : q));
    return { ...recipe, partitionings: next };
}

/** The partitionings with the copy at `i` given its own default colours: its twin's start is not kept (a palette and overrides are). */
export function withCopyColours(parts, i, structure) {
    const copy = { ...parts[i], colors: { ...parts[i].colors } };
    delete copy.colors.start;
    if (!Object.keys(copy.colors).length) delete copy.colors;
    return withDefaultColours({ partitionings: parts.map((p, j) => (j === i ? copy : p)) }, i, structure).partitionings;
}

/**
 * A grouping's own settings of single groups (`groupOverrides`, decision 38), split by whether a group has its name now.
 * @param {Object} recipe
 * @param {string[]} generated - the generated name of each group of the reply (cell-grouping.js `generatedGroupNames`)
 * @param {string[][]} [keys] - the key of each group; with them an entry that has a key is active when a group has that key
 * @returns {{active: Object[], inactive: Object[]}} the entries, in stored order
 */
// export-unused-ok: unit-tested helper; the list "Not in these groups" is drawn from the rows now
export function groupOverrideState(recipe, generated, keys) {
    const list = recipe && Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    const names = new Set(Array.isArray(generated) ? generated : []);
    const held = new Set(Array.isArray(keys) ? keys.map((k) => JSON.stringify(k)) : []);
    const on = (o) => (Array.isArray(o.key) && Array.isArray(keys) ? held.has(JSON.stringify(o.key)) : names.has(o.name));
    return { active: list.filter(on), inactive: list.filter((o) => !on(o)) };
}

/** A colour as #rrggbb, or null for one that cannot be read as that. */
const hexOf = (css) => { const hex = valid(css) ? asHex(css) : null; return /^#[0-9a-f]{6}$/.test(hex || '') ? hex : null; };

/**
 * The shades of a grouping's groups (design "Shades of <first factor>"): of the colour factor `k` draws for the group's level, by the
 * group's place among that level's groups in the reply's order, which is the stored order of the levels: sorting, moving or hiding
 * groups changes nothing. `whole`: the groups over all cells when the reply is of a subset (utils/whole-groups.js); they are numbered
 * first, so a group that has no cell now keeps its place.
 * @returns {{factor: number, of: (key: string[]) => (string|null), gray: string[], repeat: string[], alike: string[][]}} `gray`, `repeat`
 *   and `alike`: level ids, for the notes
 */
function groupShades(part, info, k, groups, whole) {
    const children = new Map();
    const place = new Map();
    for (const { key } of [...(whole || []), ...groups]) {
        const text = JSON.stringify(key);
        if (isCollected(key) || isReserved(key[k]) || place.has(text)) continue;
        const n = children.get(key[k]) || 0;
        place.set(text, n);
        children.set(key[k], n + 1);
    }
    // the parents are all levels of the factor, with cells or without; past the table only those with groups are worked out
    const all = [...new Set([...(info.categories || []), ...(info.levels || []), ...children.keys()])].filter((id) => !isReserved(id));
    const ids = all.length > TABLE_PARENTS ? all.filter((id) => children.has(id)) : all;
    const spec = isObject(part.colors) ? part.colors : {};
    const drawn = factorColours({ ...part, colors: { ...spec, overrides: undefined } }, info, ids);
    const colors = ids.map((id) => hexOf(drawn.get(id)) || DEFAULT_PALETTE[all.indexOf(id) % DEFAULT_PALETTE.length]);
    const overrides = {};
    ids.forEach((id, p) => { const own = isObject(spec.overrides) ? hexOf(spec.overrides[id]) : null; if (own) overrides[p] = own; });
    const ours = all.length <= TABLE_PARENTS && colors.every((c, p) => c === DEFAULT_PALETTE[p]);
    const plan = shadePlan(colors, ids.map((id) => children.get(id) || 0), { ours, overrides });
    const at = new Map(ids.map((id, p) => [id, p]));
    const named = (list) => list.map((p) => ids[p]);
    return {
        factor: k, gray: named(plan.gray.filter((p) => children.get(ids[p]) > 1)), repeat: named(plan.repeat), alike: plan.alike.map(named),
        of: (key) => { const j = place.get(JSON.stringify(key)); return j === undefined ? null : plan.families[at.get(key[k])][j % FAMILY]; }
    };
}

const isCollected = (key) => Array.isArray(key) && key.length === 1 && key[0] === RESERVED.small;

/**
 * The colour of each group of a reply, and of each factor's levels.
 * @param {Object} recipe - the grouping's recipe (from normalizeGrouping), the one the reply is of
 * @param {Object} reply - the server's reply: `partitionings[i].{levels, colors}` and `groups[].key`
 * @param {string[]} [generated] - the generated name of each group (cell-grouping.js `generatedGroupNames`); without it no
 *   group's own colour applies
 * @param {{key: string[]}[]|null} [whole] - the groups over all cells, when the reply is of a subset (for shades only)
 * @returns {{groups: (string|null)[], factors: Map<string, string>[], chosen: boolean[], shades?: Object}} `groups` has one entry per group of the reply,
 *   null for a group with no colour (the collected small group); `chosen` says per group whether its colour was chosen (the dataset's,
 *   an override, a palette of the grouping's or its factor's) and not just the default palette by position
 */
export function groupingColours(recipe, reply, generated, whole = null) {
    const parts = recipe && Array.isArray(recipe.partitionings) ? recipe.partitionings : [];
    const infos = reply && Array.isArray(reply.partitionings) ? reply.partitionings : [];
    const groups = reply && Array.isArray(reply.groups) ? reply.groups : [];
    const factors = parts.map((p, i) => factorColours(p, infos[i] || {}, infos[i] && infos[i].levels));
    const spec = recipe && isObject(recipe.colors) ? recipe.colors : {};
    const entries = Array.isArray(generated) ? groupOverridesOf(recipe, groups, generated) : [];
    const by = Number.isInteger(spec.by) && spec.by >= 0 && spec.by < parts.length ? spec.by : null;
    const k = spec.by === SHADES ? shadesFactor(parts) : -1;
    const shades = k < 0 ? null : groupShades(parts[k], infos[k] || {}, k, groups, whole);
    const own = named(GROUP_COLOURS, spec.palette) || groupColours(GROUP_COLOURS);
    const of = (factor, key) => (factors[factor] && factors[factor].get(key[factor])) || null;
    const picked = parts.map((p, i) => factorChosen(p, infos[i] || {}, infos[i] && infos[i].levels));
    const chose = (factor, key) => !!picked[factor] && picked[factor].has(key[factor]);
    return {
        factors, ...(shades ? { shades } : {}),
        chosen: groups.map((g, i) => valid(entries[i] ? entries[i].color : undefined)
            || (!isCollected(g.key) && (shades ? !!shades.of(g.key) : parts.length === 1 ? chose(0, g.key) : by !== null ? chose(by, g.key) : !!named(GROUP_COLOURS, spec.palette)))),
        groups: groups.map((g, i) => {
            const mine = entries[i] ? entries[i].color : undefined;
            if (valid(mine)) return mine;
            if (isCollected(g.key)) return null;
            if (shades) return shades.of(g.key);
            if (parts.length === 1) return of(0, g.key);
            if (by !== null) return of(by, g.key);
            return own[groupOf(i)];
        })
    };
}

/** Whether a level id is a group of a grouping whose key holds only reserved ids: the group of unticked levels, or of no value. */
function isReservedGroupLevel(id) {
    const l = typeof id === 'string' && id.startsWith('g:') ? parseLevelId(id) : null;
    return !!l && l.kind === 'group' && l.key.length > 0 && l.key.every((x) => isReserved(x));
}

/**
 * A count plot's factor as its levels are coloured: with the plot's own level palette (WP-6a, `config.color.palette`),
 * that palette replaces the factor's colours, as another palette in a Cell Plot's menu does; without one, the factor's.
 * @param {Object} config - the count plot's config
 * @param {Object|null} part - the input's partitioning
 * @returns {Object|null}
 */
export function plotPaletteOf(config, part) {
    const palette = config && isObject(config.color) && typeof config.color.palette === 'string' ? config.color.palette : '';
    return palette ? { ...(part || {}), colors: { palette } } : part;
}

/**
 * A colour as `#rrggbb` where it can be read as one: `#rgb`, `#rgba`, `#rrggbbaa` (the alpha dropped), `rgb()`/`rgba()`,
 * and in a browser any CSS colour (a dataset's `uns` may store `red`); anything else unchanged. A count plot draws its
 * levels with an alpha of its own (layers, densities, points), which needs the six hex digits.
 * @param {string} css
 * @returns {string}
 */
export function asHex(css) {
    if (typeof css !== 'string') return css;
    const s = css.trim().toLowerCase();
    let m = /^#([0-9a-f]{3,4})$/.exec(s);
    if (m) return `#${m[1].slice(0, 3).split('').map((c) => c + c).join('')}`;
    m = /^#([0-9a-f]{6})([0-9a-f]{2})?$/.exec(s);
    if (m) return `#${m[1]}`;
    m = /^rgba?\(\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*(?:[,/]\s*[\d.]+%?\s*)?\)$/.exec(s);
    if (m) return `#${m.slice(1, 4).map((v) => Math.min(255, Number(v)).toString(16).padStart(2, '0')).join('')}`;
    if (typeof document !== 'undefined' && typeof document.createElement === 'function') {
        const canvas = document.createElement('canvas');
        const probe = canvas && canvas.getContext ? canvas.getContext('2d') : null;
        if (probe) {
            probe.fillStyle = '#000001';
            probe.fillStyle = s;
            const out = String(probe.fillStyle);
            if (/^#[0-9a-f]{6}$/i.test(out) && out !== '#000001') return out.toLowerCase();
        }
    }
    return css;
}

/** @type {WeakMap<Object, {part: Object, palette: string, map: Map<string, string>}>} a count table's axis -> its levels' colours */
const AXES = new WeakMap();

/**
 * The colour of level `i` of axis `a` of a count plot's table (panels/cell-count): the colour of the input's factor
 * (a column's own, a palette, an override; for an input that is a grouping, that grouping's colours of its groups, which
 * the reply carries as `colors`), or the plot's own level palette when it names one (`plotPaletteOf`). A reserved
 * level, or one with no colour, takes `grey`. A colour comes as `#rrggbb` where it can be read as one (`asHex`).
 * @param {Object} config - the count plot's config; its inputs are partitionings
 * @param {{axes: {input: string, levels: string[], info: Object}[]}} table - from count-plot-model.js `countTable`
 * @param {number} a - the axis
 * @param {number} i - the level's place on the axis
 * @param {string} grey - the theme's colour of a level that has none
 * @returns {string}
 */
export function tableLevelColour(config, table, a, i, grey) {
    const axis = table.axes[a];
    // other and no value of a grouping's axis are `g:["@other"]`, `g:["@na"]`: reserved, the theme's grey, never a palette step
    if (isReservedGroupLevel(axis.levels[i])) return grey;
    const part = (axis.input === 'factor' ? config.value && config.value.factor : config[axis.input]) || null;
    const palette = config && isObject(config.color) && typeof config.color.palette === 'string' ? config.color.palette : '';
    let found = AXES.get(axis);
    if (!found || found.part !== part || found.palette !== palette) {
        found = { part, palette, map: factorColours(plotPaletteOf(config, part), axis.info, axis.levels.filter((id) => !isReservedGroupLevel(id))) };
        AXES.set(axis, found);
    }
    const colour = found.map.get(axis.levels[i]);
    return colour ? asHex(colour) : grey;
}

/** The reply indexes of the groups drawn, ascending, out of `count` groups: a legend lists the groups drawn only (a group that is off, unticked or empty is not). */
export function drawnIndexes(count, groupOrder) {
    const drawn = new Set(groupOrder);
    return Array.from({ length: count }, (_, g) => g).filter((g) => drawn.has(g));
}

/** The ids of a strip's `levels` (factor `i` of the grouping) that some drawn group has, in the levels' order and so with the colours they have. */
// export-unused-ok: kept for its test (drawn-legend); the strips read levelsPresent (utils/grouping-factors.js)
export function levelsDrawn(reply, groupOrder, i, levels) {
    const present = new Set();
    for (const g of groupOrder) { const key = reply.groups[g] && reply.groups[g].key; if (key && key[i] !== undefined) present.add(key[i]); }
    return levels.filter((id) => present.has(id));
}
