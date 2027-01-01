/**
 * "Shades of <first factor>": the colors of a grouping's groups as shades of their first factor's color. A level of the first
 * factor (a parent) has a family of 15 colors, the first its own; its groups (children) take them in the grouping's order,
 * repeating past 15. Up to 8 parents in the default colors take the table: the 8 shades each hue has among the 64
 * (palettes.js), then 7 in between. Every other parent takes `family`, which sees no color but its own.
 * Pure. Held bit for bit by annzarro/tests/js/fixtures/shades-vectors.json.
 */
import { DEFAULT_PALETTE, deltaE, oklab } from './palettes.js';

/** `colors.by` of a grouping colored in shades of its first factor. */
export const SHADES = 'shades';
/** The factor a grouping's shades are of: its first categorical one, and -1 with fewer than two of them (no shades then). */
export function shadesFactor(parts) {
    const plain = (Array.isArray(parts) ? parts : []).flatMap((p, i) => (p.binning ? [] : [i]));
    return plain.length > 1 ? plain[0] : -1;
}

/** Colors in a family. */
export const FAMILY = 15;
const LO = 0.40, HI = 0.86, STEP = 0.0575, MUTE = 0.6, CFLOOR = 0.06;
/** Under this chroma (OKLCH) a color counts as gray: its shades are grays, and the note says so. */
const GRAY = 0.03;
/** Two shades of different parents closer than this (OKLab x 100) make the two parents "alike" for the note. */
const ALIKE = 2;
/** Up to this many parents in the default colors take the table. */
export const TABLE_PARENTS = 8;
/** Past this many parents the pairs that look alike are not searched for (25 ms at 64, 60 at 100, over 1 s at 500). */
const ALIKE_PARENTS = 64;
const EPS = 1e-9;

/** The 7 shades between the 8 of each hue of the default palette, in its order of hues. */
const BETWEEN = [
    ['#2a4f92', '#88b1f3', '#3b63aa', '#5a83d2', '#4078b4', '#6195ef', '#206abd'],
    ['#bf905c', '#9c703e', '#7a572c', '#e2ac57', '#f6bb72', '#daa244', '#e9b568'],
    ['#396e52', '#77d096', '#6bbd78', '#59b369', '#329069', '#79efad', '#44a272'],
    ['#ec91ca', '#9f3d84', '#7e3767', '#b8529d', '#df78b2', '#722b57', '#c96ca3'],
    ['#297885', '#51c0e4', '#3c9aa8', '#6cd0e7', '#59a9bf', '#61b2d6', '#78ddee'],
    ['#da6d50', '#f48a74', '#8a2323', '#9b3f43', '#c95a38', '#a85552', '#e87966'],
    ['#62632d', '#b8af4e', '#9c8e32', '#ecdc63', '#827e39', '#cbcf5a', '#ddd766'],
    ['#6c5cc5', '#4b4281', '#8b6cda', '#a396db', '#9980db', '#654298', '#6847ac']
];
const TABLE = BETWEEN.map((between, p) => [...Array.from({ length: 8 }, (_, k) => DEFAULT_PALETTE[p + 8 * k]), ...between]);

const toSrgb = (v) => { const c = Math.min(1, Math.max(0, v)); return 255 * (c <= 0.0031308 ? c * 12.92 : 1.055 * Math.pow(c, 1 / 2.4) - 0.055); };

/** Linear sRGB of an OKLCH color (h in radians); out of gamut when a channel leaves 0..1. */
function linearOf(L, C, h) {
    const a = C * Math.cos(h), b = C * Math.sin(h);
    const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
}

/** The largest chroma in gamut at a lightness and hue: 24 halvings of 0..0.4, a channel may leave 0..1 by 1e-4. */
function maxChroma(L, h) {
    let lo = 0, hi = 0.4;
    for (let i = 0; i < 24; i++) {
        const mid = (lo + hi) / 2;
        if (linearOf(L, mid, h).every((v) => v >= -1e-4 && v <= 1 + 1e-4)) lo = mid; else hi = mid;
    }
    return lo;
}

/** Channels are clipped to 0..1 in linear light, then rounded to the nearest of 0..255 (Math.round). */
const hexOf = (L, C, h) => '#' + linearOf(L, C, h).map((v) => Math.round(toSrgb(v)).toString(16).padStart(2, '0')).join('');

/** `levels` farthest-first from `L0` and from those already taken; ties go to the one farther from L0, then to the darker. */
function farFirst(levels, L0) {
    const used = [L0], out = [], left = levels.slice();
    while (left.length) {
        let best = -1, bd = 0, bf = 0;
        left.forEach((v, i) => {
            const d = used.reduce((m, u) => Math.min(m, Math.abs(v - u)), Infinity), f = Math.abs(v - L0);
            if (best < 0 || d > bd + EPS || (Math.abs(d - bd) <= EPS && (f > bf + EPS || (Math.abs(f - bf) <= EPS && v < left[best])))) { best = i; bd = d; bf = f; }
        });
        used.push(left[best]); out.push(left[best]); left.splice(best, 1);
    }
    return out;
}

/** The lightness and chroma factor of shades 1, 2, ...: whole steps from the anchor, then half steps (muted). */
function ladder(L0) {
    const a = Math.min(Math.max(L0, LO), HI);
    const grid = (off) => { const out = []; for (let m = -9; m <= 9; m++) { const v = a + (m + off) * STEP; if (v >= LO - EPS && v <= HI + EPS) out.push(v); } return out; };
    const whole = grid(0).filter((v) => Math.abs(v - L0) > STEP - 1e-6);          // not the color's own step
    const half = grid(0.5).filter((v) => Math.abs(v - L0) > STEP / 2 - 1e-6);
    return farFirst(whole, L0).map((v) => [v, 1]).concat(farFirst(half, L0).map((v) => [v, MUTE]));
}

/** The chroma (OKLCH) of a #rrggbb color. */
function chroma(hex) { const [, a, b] = oklab(hex); return Math.hypot(a, b); }

/**
 * The 15 colors of the family of `hex` (#rrggbb): itself, then 14 that keep its hue and its share of the gamut's chroma and
 * move in lightness only (OKLCH), on a ladder from its own lightness. A color with almost no chroma gives grays.
 */
// export-unused-ok: the Node test (shades.test.mjs) holds it
export function family(hex) {
    const [L0, a0, b0] = oklab(hex), C0 = Math.hypot(a0, b0), h = Math.atan2(b0, a0);
    const share = C0 / Math.max(maxChroma(Math.min(Math.max(L0, 0.05), 0.97), h), 1e-6);
    const out = [hex.toLowerCase()];
    for (const [L, mute] of ladder(L0).slice(0, FAMILY - 1)) {
        const top = maxChroma(L, h);
        const C = C0 < GRAY ? C0 : Math.min(Math.max(share * top * mute, Math.min(CFLOOR, C0, top)), top);
        out.push(hexOf(L, C, h));
    }
    return out;
}

/**
 * The families of "Shades of <first factor>" and what its notes say. Counted over ALL levels of the first factor and all
 * groups of the grouping, never over what is shown, so hiding or filtering groups changes nothing here.
 * @param {string[]} colors - the color the first factor draws for each level (#rrggbb)
 * @param {number[]} counts - how many groups each level has
 * @param {Object} [q]
 * @param {boolean} [q.ours] - the colors are the default palette's first ones, in order (no stored colors, no other palette)
 * @param {Object<number, string>} [q.overrides] - level index -> the color set by hand (#rrggbb): its family goes by the function
 * @returns {{families: string[][], gray: number[], repeat: number[], alike: number[][]}} level indexes: colors with no hue, more
 *   than 15 groups, and pairs whose shades look alike, the closest first (none past ALIKE_PARENTS levels with a group)
 */
export function shadePlan(colors, counts, { ours = false, overrides = {} } = {}) {
    const hand = (p) => Object.prototype.hasOwnProperty.call(overrides, p);
    const own = colors.map((c, p) => (hand(p) ? overrides[p] : c));
    const fromTable = (p) => ours && own.length <= TABLE_PARENTS && !hand(p);
    const families = own.map((c, p) => (fromTable(p) ? TABLE[p].slice() : family(c)));
    const used = families.map((f, p) => f.slice(0, Math.min(counts[p], FAMILY)).map(oklab));
    const pairs = [];
    const search = used.filter((u) => u.length).length <= ALIKE_PARENTS;
    for (let p = 0; search && p < used.length; p++) {
        for (let q = p + 1; q < used.length; q++) {
            let least = Infinity;
            for (const x of used[p]) for (const y of used[q]) least = Math.min(least, deltaE(x, y));
            if (least < ALIKE) pairs.push([least, p, q]);
        }
    }
    pairs.sort((x, y) => x[0] - y[0] || x[1] - y[1] || x[2] - y[2]);
    const levels = (test) => own.map((_, p) => p).filter(test);
    return { families, gray: levels((p) => !fromTable(p) && chroma(own[p]) < GRAY), repeat: levels((p) => counts[p] > FAMILY), alike: pairs.map(([, p, q]) => [p, q]) };
}
