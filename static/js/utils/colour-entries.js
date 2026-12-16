/**
 * The colour entries of a colour column with more categories than colours (design-many-colour-categories A2.2).
 *
 * Up to MAX_ENTRIES (64) used categories every category is its own entry and nothing is said. Past that, ONE table
 * maps each category's column-wide rank to an entry, at most 64 of them, by one of three choices (`colorsPast`):
 *
 *  - `similar`: entries are joined while there are more than 64, each time the two whose joining moves the cells'
 *    colours least (Ward's criterion with cells as weights: n_a n_b / (n_a + n_b) d^2, d the OKLab distance), ties by
 *    rank. Identical colours cost nothing and join first; between equally similar pairs the one with the small member
 *    goes first, so two large, deliberately related types are not fused while a tiny one keeps an entry. A lone
 *    member keeps its stored colour exactly; a joined entry is the cell-weighted OKLab mean (identical colours: that
 *    colour). Needs the dataset's stored colours and at most SIMILAR_MAX_USED used categories.
 *  - `other`: ranks 0 to 62 alone, the rest one grey entry.
 *  - `repeat`: rank mod 64, today's picture.
 *
 * The table is the COLUMN's: it takes the column's counts and codes, never the cells a plot draws, so a category has
 * the same colour in every panel, subset and zoom. Pure, so Node tests cover it.
 */
import { GROUP_COLOURS, colourGroupKey } from './categories.js';
import { oklabOfLinear } from './palettes.js';
import { usableUnsPalette } from './uns-palette.js';
import { COLOUR_ENTRY_WORDS } from './vocabulary-colour-entries.js';

/** Most entries (colours, traces, legend entries) of one colour column, other included. */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export const MAX_ENTRIES = GROUP_COLOURS;

/** Most used categories `similar` is offered for; above it the smallest are drawn together as other. */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export const SIMILAR_MAX_USED = 2048;

/** The choices of `colorsPast`. */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export const PAST_CHOICES = Object.freeze(['similar', 'other', 'repeat']);

/** The stored choice, or undefined when it is absent or not one of PAST_CHOICES (it then reads as the default). */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export function readPast(value) {
    return PAST_CHOICES.includes(value) ? value : undefined;
}

/**
 * The choice a column takes when none is stored: `similar` when Dataset colors is the palette, the stored colours fit
 * and at most SIMILAR_MAX_USED categories are used; otherwise `other`.
 * @param {Object} q
 * @param {string} [q.palette]  the plot's palette key ('uns' is Dataset colors)
 * @param {*} [q.stored]  the stored colours (`uns/<column>_colors`)
 * @param {number} q.nCategories  the column's categories
 * @param {number} q.used  the categories with cells
 */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export function defaultPast({ palette, stored, nCategories, used }) {
    return palette === 'uns' && used <= SIMILAR_MAX_USED && usableUnsPalette(stored, nCategories) ? 'similar' : 'other';
}

// ---------------------------------------------------------------------------------------------------- colour maths

const linear = (v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
const encode = (v) => {
    const c = Math.max(0, Math.min(1, v));
    return Math.round(255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055));
};

/** [r, g, b] (0..255) of a #rgb, #rrggbb, #rgba, #rrggbbaa or rgb()/rgba() colour; null for anything else (a name, hsl()). */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export function parseColour(value) {
    const s = String(value).trim().toLowerCase();
    let m = /^#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/.exec(s);
    if (m) {
        let h = m[1];
        if (h.length <= 4) h = h.split('').map((c) => c + c).join('');
        return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
    }
    m = /^rgba?\(\s*([\d.]+)(%?)\s*[, ]\s*([\d.]+)(%?)\s*[, ]\s*([\d.]+)(%?)\s*(?:[,/]\s*[\d.]+%?\s*)?\)$/.exec(s);
    if (!m) return null;
    const out = [1, 3, 5].map((i) => { const v = Number(m[i]); return m[i + 1] ? v * 2.55 : v; });
    return out.every((v) => Number.isFinite(v)) ? out.map((v) => Math.max(0, Math.min(255, Math.round(v)))) : null;
}

const labOf = (rgb) => oklabOfLinear(rgb.map(linear));

/** #rrggbb of an OKLab colour (clipped to the sRGB gamut). */
function hexOfLab([L, a, b]) {
    const l = Math.pow(L + 0.3963377774 * a + 0.2158037573 * b, 3);
    const m = Math.pow(L - 0.1055613458 * a - 0.0638541728 * b, 3);
    const s = Math.pow(L - 0.0894841775 * a - 1.291485548 * b, 3);
    const rgb = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
    return '#' + rgb.map((v) => encode(v).toString(16).padStart(2, '0')).join('');
}

// -------------------------------------------------------------------------------------------------------- the joins

/**
 * Joins the used categories into at most `target` groups by Ward's criterion. Index = rank, so a group's leader is its
 * lowest rank and ties go to the lower ranks.
 * @param {Float64Array[]} lab  OKLab of each category
 * @param {number[]} weight  cells of each category
 * @param {number} target
 * @returns {number[][]}  the members (ranks, ascending) of each group left, by leader rank
 */
function joinSimilar(lab, weight, target) {
    const n = lab.length;
    const L = lab.map((v) => Float64Array.from(v));
    const w = Float64Array.from(weight);
    const alive = new Uint8Array(n).fill(1);
    const members = Array.from({ length: n }, (_, i) => [i]);
    const cost = new Float64Array(n * n);
    const costOf = (i, j) => {
        const d0 = L[i][0] - L[j][0], d1 = L[i][1] - L[j][1], d2 = L[i][2] - L[j][2];
        return (w[i] + w[j] === 0 ? 0 : w[i] * w[j] / (w[i] + w[j])) * (d0 * d0 + d1 * d1 + d2 * d2);
    };
    const best = new Int32Array(n).fill(-1);
    const rescan = (i) => {                                     // the cheapest partner of i, the lower rank on a tie
        let bj = -1, bc = Infinity;
        for (let j = 0; j < n; j++) {
            if (j === i || !alive[j]) continue;
            const c = cost[i * n + j];
            if (c < bc) { bc = c; bj = j; }
        }
        best[i] = bj;
    };
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) { const c = costOf(i, j); cost[i * n + j] = c; cost[j * n + i] = c; }
    for (let i = 0; i < n; i++) rescan(i);
    for (let left = n; left > target; left--) {
        let lo = -1, hi = -1, bc = Infinity;
        for (let i = 0; i < n; i++) {
            if (!alive[i] || best[i] < 0) continue;
            const j = best[i], c = cost[i * n + j];
            const a = Math.min(i, j), b = Math.max(i, j);
            if (c < bc || (c === bc && (a < lo || (a === lo && b < hi)))) { bc = c; lo = a; hi = b; }
        }
        const total = w[lo] + w[hi];
        for (let k = 0; k < 3; k++) L[lo][k] = (L[lo][k] * w[lo] + L[hi][k] * w[hi]) / total;
        w[lo] = total;
        members[lo] = members[lo].concat(members[hi]).sort((x, y) => x - y);
        alive[hi] = 0;
        for (let k = 0; k < n; k++) {
            if (!alive[k] || k === lo) continue;
            const c = costOf(lo, k);
            cost[lo * n + k] = c; cost[k * n + lo] = c;
        }
        rescan(lo);
        for (let k = 0; k < n; k++) {
            if (!alive[k] || k === lo) continue;
            if (best[k] === lo || best[k] === hi) rescan(k);
            else if (cost[k * n + lo] < cost[k * n + best[k]] || (cost[k * n + lo] === cost[k * n + best[k]] && lo < best[k])) best[k] = lo;
        }
    }
    return members.filter((_, i) => alive[i]);
}

// ------------------------------------------------------------------------------------------------------- the table

/**
 * @typedef {Object} ColourEntry
 * @property {number} index  the entry's place in `entries`, ordered by its leading (lowest) rank
 * @property {string} key  its identity for the legend (a hidden entry stays hidden by it)
 * @property {string} colour
 * @property {number[]} members  the ranks it draws, ascending
 * @property {number|null} cells  their cells over the whole column (null when the counts are unknown)
 * @property {'own'|'identical'|'blend'|'other'|'repeat'} kind
 */

/**
 * The table rank -> entry of a column's used categories.
 * @param {Object} q
 * @param {string} [q.past]  the stored `colorsPast`, any value
 * @param {string} [q.palette]  the plot's palette key ('uns' is Dataset colors)
 * @param {*} [q.stored]  `uns/<column>_colors`
 * @param {number} q.nCategories  the column's categories
 * @param {ArrayLike<number>|null} q.counts  cells of the category at each rank (the server's `counts`), or null
 * @param {ArrayLike<number>} q.codes  stored code of the category at each rank (the server's `codes`)
 * @param {string[]} q.colours  the palette's colours, at least MAX_ENTRIES, by rank
 * @param {string} q.otherColour  the grey of other
 * @returns {{requested: string, choice: 'none'|'similar'|'other'|'repeat', reason: string|null,
 *            entryOf: Int32Array, entries: ColourEntry[], memberColour: (rank: number) => string|null,
 *            kinds: {own: number, identical: number, blend: number, other: number}}}
 *   `choice` is what is drawn (`none`: nothing combined, 64 used categories or fewer); `reason` says why a choice
 *   asked for was not drawn ('no-stored', 'palette', 'too-many', 'no-counts', 'unparseable'), else null; `kinds`
 *   counts CATEGORIES by how they are drawn.
 */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export function colourEntries({ past, palette, stored, nCategories, counts, codes, colours, otherColour }) {
    const used = codes.length;
    const keep = palette === 'uns' && usableUnsPalette(stored, nCategories) ? stored : null;
    const storedOf = (r) => (keep ? keep[codes[r]] : undefined);
    const requested = readPast(past) || defaultPast({ palette, stored, nCategories, used });
    const cellsOf = (ms) => (counts ? ms.reduce((a, r) => a + counts[r], 0) : null);
    const make = (member, kind, colour, i) => ({
        index: i, key: kind === 'repeat' ? colourGroupKey(i) : kind === 'other' ? 'az-colour-other' : `az-colour-entry-${i}`,
        colour, members: member, cells: cellsOf(member), kind
    });
    const finish = (choice, reason, entries) => {
        const entryOf = new Int32Array(used);
        const kinds = { own: 0, identical: 0, blend: 0, other: 0 };
        entries.forEach((e, i) => {
            e.index = i;
            for (const r of e.members) entryOf[r] = i;
            if (e.kind === 'own' || e.kind === 'identical' || e.kind === 'blend' || e.kind === 'other') kinds[e.kind] += e.members.length;
            else if (e.kind === 'repeat') kinds[e.members.length === 1 ? 'own' : 'blend'] += e.members.length;
        });
        return { requested, choice, reason, entryOf, entries, kinds, memberColour: (r) => storedOf(r) ?? null };
    };
    const alone = (r, i) => make([r], 'own', storedOf(r) ?? colours[r % colours.length], i);

    if (used <= MAX_ENTRIES) return finish('none', null, Array.from({ length: used }, (_, r) => alone(r, r)));

    let choice = requested, reason = null;
    let parsed = null;
    if (choice === 'similar') {
        if (palette !== 'uns') reason = 'palette';
        else if (!keep) reason = 'no-stored';
        else if (used > SIMILAR_MAX_USED) reason = 'too-many';
        else if (!counts) reason = 'no-counts';
        else {
            parsed = Array.from({ length: used }, (_, r) => parseColour(keep[codes[r]]));
            if (parsed.some((c) => !c)) reason = 'unparseable';
        }
        if (reason) choice = 'other';
    }

    if (choice === 'repeat') {
        const entries = Array.from({ length: MAX_ENTRIES }, (_, g) => make([], 'repeat', colours[g % colours.length], g));
        for (let r = 0; r < used; r++) entries[r % MAX_ENTRIES].members.push(r);
        entries.forEach((e) => { e.cells = cellsOf(e.members); });
        return finish('repeat', null, entries);
    }
    if (choice === 'other') {
        const entries = Array.from({ length: MAX_ENTRIES - 1 }, (_, r) => alone(r, r));
        const rest = Array.from({ length: used - (MAX_ENTRIES - 1) }, (_, k) => k + MAX_ENTRIES - 1);
        entries.push(make(rest, 'other', otherColour, MAX_ENTRIES - 1));
        return finish('other', reason, entries);
    }
    // similar
    const groups = joinSimilar(parsed.map(labOf), Array.from({ length: used }, (_, r) => counts[r]), MAX_ENTRIES);
    const entries = groups.map((ms, i) => {
        if (ms.length === 1) return make(ms, 'own', keep[codes[ms[0]]], i);
        const key = (r) => parsed[r].join(',');
        if (ms.every((r) => key(r) === key(ms[0]))) return make(ms, 'identical', keep[codes[ms[0]]], i);
        const lab = [0, 0, 0];
        let total = 0;
        for (const r of ms) { const l = labOf(parsed[r]); for (let k = 0; k < 3; k++) lab[k] += l[k] * counts[r]; total += counts[r]; }
        return make(ms, 'blend', hexOfLab(lab.map((v) => v / total)), i);
    });
    return finish('similar', null, entries);
}

// ------------------------------------------------------------------------------------------------------ the words

/**
 * The legend name of an entry: the members present, largest first, "S1, S7, S12 +18 more"; the grey entry reads
 * "other (212 categories)".
 * @param {ColourEntry} entry
 * @param {string[]} shown  the labels of its members present, in rank order (the first few are enough)
 * @param {number} present  how many of its members are present
 */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export function entryLegendName(entry, shown, present) {
    if (entry.kind === 'other') return COLOUR_ENTRY_WORDS.other(present);
    const names = shown.slice(0, 3).map(String);
    const more = present - names.length;
    return more > 0 ? `${names.join(', ')} +${more.toLocaleString('en-US')} more` : names.join(', ');
}

/** The strip's tag of a table, or null when nothing is combined. */
// export-unused-ok: the draw paths of steps C and D (and the Node test) consume it
export function entriesTag(table, used) {
    return table.choice === 'none' ? null : COLOUR_ENTRY_WORDS.tag(table.choice, used, table.entries.length);
}
