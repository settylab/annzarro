/**
 * How the frozen default figures are kept and compared (figure-defaults.test.mjs, figure-compare.test.mjs).
 *
 * WHY A TOLERANCE: the same code gives figures that differ by about 2e-12 relative between Linux and macOS (the
 * platform's libm, fused multiply-add), so a text or hash comparison of the numbers fails on one of them with no
 * figure having moved. A lone number (outside any number array) agrees when |a-b| <= RTOL * max(|a|, |b|) + ATOL,
 * RTOL = 1e-10, ATOL = 1e-300: it is a measured quantity and an exact zero has to stay an exact zero.
 *
 * INSIDE A NUMBER ARRAY the tolerance scales with the array: a number matches when
 * |a-b| <= RTOL * max(|a|, |b|, S), S the largest |value| of that array in the FIXTURE (for nested arrays, of the
 * whole outer array). Why: the noise of a computed curve is absolute at the scale of its largest values, not relative
 * to each element, so a tail value near 1e-18 on a curve peaking at 1e-5 differs by 3e-18 between platforms, which is
 * 3e-13 of the scale yet 3 times the value. A tail moving by 1e-12 (1e-7 of the scale) still fails.
 * The digest fields below scale the same way, by what one element at scale S contributes: S for sum, min and max,
 * S^2 for sumSq, S * length for wsum (its weights run up to length).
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

const close = (a, b, S = 0) => a === b || Math.abs(a - b) <= RTOL * Math.max(Math.abs(a), Math.abs(b), S) + ATOL;
const DIGEST_SCALE = { sum: (S) => S, min: (S) => S, max: (S) => S, sumSq: (S) => S * S };
const isDigest = (v) => v && typeof v === 'object' && !Array.isArray(v) && 'wsum' in v && 'nulls' in v;
const show = (v) => (JSON.stringify(v) ?? 'undefined').slice(0, 120);

/** The largest |value| of a number array, nested arrays included (null skipped). */
const scaleOf = (a) => a.flat().reduce((m, v) => (v === null ? m : Math.max(m, Math.abs(v))), 0);

/**
 * The first path at which `fixture` and `now` differ beyond the rule above, as a message with both values; null if none.
 * `S` is the scale of the number array being walked (set on entering the outermost one); `D` the digest's scale.
 */
export function firstDifference(fixture, now, path = '', S = undefined, D = undefined) {
    const miss = () => `${path || '.'}: fixture ${show(fixture)} vs now ${show(now)}`;
    if (typeof fixture === 'number' && typeof now === 'number') return close(fixture, now, D ?? S ?? 0) ? null : miss();
    if (Array.isArray(fixture) && Array.isArray(now)) {
        if (fixture.length !== now.length) return `${path}.length: fixture ${fixture.length} vs now ${now.length}`;
        const scale = S ?? (numbers(fixture) > 0 ? scaleOf(fixture) : undefined);
        for (let i = 0; i < fixture.length; i++) {
            const d = firstDifference(fixture[i], now[i], `${path}.${i}`, scale);
            if (d) return d;
        }
        return null;
    }
    if (fixture && now && typeof fixture === 'object' && typeof now === 'object' && !Array.isArray(fixture) && !Array.isArray(now)) {
        const digest = isDigest(fixture) && isDigest(now);
        const top = digest ? Math.max(Math.abs(fixture.min), Math.abs(fixture.max)) : 0;
        for (const k of new Set([...Object.keys(fixture), ...Object.keys(now)])) {
            if (!(k in fixture) || !(k in now)) return `${path}.${k}: fixture ${show(fixture[k])} vs now ${show(now[k])}`;
            const exact = digest && (k === 'length' || k === 'nulls');
            const floor = digest ? (k === 'wsum' ? top * fixture.length : DIGEST_SCALE[k]?.(top)) : undefined;
            const d = exact ? (fixture[k] === now[k] ? null : `${path}.${k}: fixture ${fixture[k]} vs now ${now[k]}`)
                : firstDifference(fixture[k], now[k], `${path}.${k}`, undefined, floor);
            if (d) return d;
        }
        return null;
    }
    return fixture === now ? null : miss();
}
