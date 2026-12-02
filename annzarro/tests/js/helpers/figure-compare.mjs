/**
 * How the frozen default figures are kept and compared (figure-defaults.test.mjs, figure-compare.test.mjs).
 *
 * WHY A TOLERANCE: the same code gives figures that differ by about 2e-12 relative between Linux and macOS (the
 * platform's libm, fused multiply-add), so a text or hash comparison of the numbers fails on one of them with no
 * figure having moved. Numbers agree when |a-b| <= RTOL * max(|a|, |b|), RTOL = 1e-10. The only absolute floor is
 * ATOL = 1e-300: every number of a figure is a measured quantity, an exact zero has to stay an exact zero, and a
 * larger floor would hide a real change of a small value.
 *
 * A number array, or an array of number arrays, of more than BIG numbers (a density's grid) is kept as a digest that
 * survives that noise but not a real change: {length, sum, sumSq, wsum, min, max, nulls}, with wsum the sum of
 * value * (flat index + 1), so a moved element, a swapped pair, or a changed extreme shows. length and nulls are
 * compared exactly, the rest with the tolerance. Sensitivity, measured on the 256 x 256 density grids: the peak cell moved
 * by 1e-6 relative is caught (through sumSq); a typical cell needs about 1e-5 to 1e-3; below that is float noise. Strings, booleans, nulls, keys and array lengths match exactly.
 * Fixtures keep numbers at 17 significant digits, so the tolerance acts on full-precision values.
 */
const RTOL = 1e-10;
const ATOL = 1e-300;
const BIG = 1000;
export const DIGITS = 17;

const isNum = (x) => typeof x === 'number' || x === null;

/** How many numbers an array holds, nested arrays included; -1 when it holds anything else (then it is kept whole). */
function numbers(a) {
    let n = 0;
    for (const x of a) {
        if (isNum(x)) n++;
        else if (Array.isArray(x) && x.every(isNum)) n += x.length;
        else return -1;
    }
    return n;
}

/** The digest of a long number array (nested arrays flattened). */
export function digestOf(a) {
    const flat = a.flat();
    let sum = 0, sumSq = 0, wsum = 0, min = Infinity, max = -Infinity, nulls = 0;
    flat.forEach((v, i) => {
        if (v === null) { nulls++; return; }
        sum += v; sumSq += v * v; wsum += v * (i + 1);
        if (v < min) min = v;
        if (v > max) max = v;
    });
    return { length: flat.length, sum, sumSq, wsum, min, max, nulls };
}

/** The figure as the fixture keeps it: parsed from its 17-digit serialization, long number arrays as digests. */
export function freeze(text) {
    return JSON.parse(text, function digest(k, v) {
        return Array.isArray(v) && numbers(v) > BIG ? digestOf(v) : v;
    });
}

const close = (a, b) => a === b || Math.abs(a - b) <= RTOL * Math.max(Math.abs(a), Math.abs(b)) + ATOL;
const isDigest = (v) => v && typeof v === 'object' && !Array.isArray(v) && 'wsum' in v && 'nulls' in v;
const show = (v) => (JSON.stringify(v) ?? 'undefined').slice(0, 120);

/** The first path at which `fixture` and `now` differ beyond the rule above, as a message with both values; null if none. */
export function firstDifference(fixture, now, path = '') {
    const miss = () => `${path || '.'}: fixture ${show(fixture)} vs now ${show(now)}`;
    if (typeof fixture === 'number' && typeof now === 'number') return close(fixture, now) ? null : miss();
    if (Array.isArray(fixture) && Array.isArray(now)) {
        if (fixture.length !== now.length) return `${path}.length: fixture ${fixture.length} vs now ${now.length}`;
        for (let i = 0; i < fixture.length; i++) {
            const d = firstDifference(fixture[i], now[i], `${path}.${i}`);
            if (d) return d;
        }
        return null;
    }
    if (fixture && now && typeof fixture === 'object' && typeof now === 'object' && !Array.isArray(fixture) && !Array.isArray(now)) {
        const digest = isDigest(fixture) && isDigest(now);
        for (const k of new Set([...Object.keys(fixture), ...Object.keys(now)])) {
            if (!(k in fixture) || !(k in now)) return `${path}.${k}: fixture ${show(fixture[k])} vs now ${show(now[k])}`;
            const exact = digest && (k === 'length' || k === 'nulls');
            const d = exact ? (fixture[k] === now[k] ? null : `${path}.${k}: fixture ${fixture[k]} vs now ${now[k]}`)
                : firstDifference(fixture[k], now[k], `${path}.${k}`);
            if (d) return d;
        }
        return null;
    }
    return fixture === now ? null : miss();
}
