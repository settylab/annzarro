/**
 * The scaling guard of the timing tests: how fast the CPU time of a build grows with its size, as the exponent of the least-squares line
 * through (log n, log time). Linear work is 1, quadratic work is 2; the tests require it under 1.5. It replaces "1M costs under 15 times
 * 100k", whose two points measured the garbage collector at the larger size (a linear build read 19x under load) as much as the work:
 * three sizes and a slope are not moved by one noisy point the way one ratio is.
 */

/** The bound on the exponent: between linear (1) and quadratic (2). */
export const MAX_EXPONENT = 1.5;

/**
 * The least-squares slope of log(time) on log(n).
 * @param {{n: number, ms: number}[]} points - at least two sizes
 */
export function growthExponent(points) {
    const xs = points.map((p) => Math.log(p.n));
    const ys = points.map((p) => Math.log(Math.max(p.ms, 1e-3)));
    const mean = (a) => a.reduce((s, v) => s + v, 0) / a.length;
    const mx = mean(xs), my = mean(ys);
    let num = 0, den = 0;
    for (let i = 0; i < xs.length; i++) { num += (xs[i] - mx) * (ys[i] - my); den += (xs[i] - mx) ** 2; }
    return num / den;
}

/** CPU milliseconds (user and system of the process) that `fn` took: not the wall clock, which a loaded machine stretches. */
export async function cpuMs(fn) {
    const t = process.cpuUsage();
    await fn();
    const used = process.cpuUsage(t);
    return (used.user + used.system) / 1000;
}

/**
 * Measure `run(n)` at each size, the quickest of `runs` runs each, and the exponent of the growth.
 * @param {number[]} sizes
 * @param {(n: number) => Promise<number>|number} run - one run at size n, its CPU ms
 * @param {number} [runs]
 * @returns {Promise<{points: {n: number, ms: number}[], exponent: number}>}
 */
export async function measureGrowth(sizes, run, runs = 3) {
    const points = [];
    for (const n of sizes) {
        let best = Infinity;
        for (let k = 0; k < runs; k++) best = Math.min(best, await run(n));
        points.push({ n, ms: best });
    }
    return { points, exponent: growthExponent(points) };
}

/** `exponent` as the log line and the assertion text show it. */
export const say = ({ points, exponent }) => `${points.map((p) => `${p.n} ${p.ms.toFixed(1)} ms`).join(', ')}; exponent ${exponent.toFixed(2)} (bound ${MAX_EXPONENT})`;
