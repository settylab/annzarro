// Layout cost of the beeswarm (static/js/utils/swarm-layout.js), the measurement that sets BEESWARM_MAX_POINTS
// (design 0.9.1 swarm, section 1.3). The rule: one swarm at the cap lays out in at most 2 ms, and a whole plot's
// beeswarms together in at most 8 ms (half a 16 ms frame), on the reference machine. Reported, never asserted:
// run it through `run-timed`, never beside other work.
// Usage: node scripts/bench_swarm_layout.mjs
import { swarmOffsets } from '../static/js/utils/swarm-layout.js';

const SIZES = [250, 500, 1000, 2000, 4000, 8000];
const ONE_SWARM_MS = 2, PLOT_MS = 8, PLOT_POINTS = 20000, REPEATS = 15;

// a seeded generator, so every run lays out the same values
const rng = (seed) => () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
const normal = (r) => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());
const MAKE = {
  uniform: (n, r) => Float64Array.from({ length: n }, () => r()),
  normal: (n, r) => Float64Array.from({ length: n }, () => normal(r)),
  'zero-heavy': (n, r) => Float64Array.from({ length: n }, () => (r() < 0.6 ? 0 : Math.abs(normal(r)))),
};
// a plot's slot: 64 px wide for 4 px points (halfWidth 8 diameters), 600 px of value axis (150 diameters): what a swarm of a normal tile has to fit in.
// Whether it fits or not is part of the cost: a crowded swarm stops at the first point past the edge, a swarm that passes the row check lays out in full.
const options = (values) => {
  let hi = -Infinity, lo = Infinity;
  for (const v of values) { hi = Math.max(hi, v); lo = Math.min(lo, v); }
  const span = hi - lo || 1;
  return { dValue: span / 150, dSlot: 1, halfWidth: 8, maxPoints: Infinity };
};
const median = (xs) => xs.sort((a, b) => a - b)[xs.length >> 1];
function time(fn) {
  fn();                                                  // warm up
  const ts = [];
  for (let i = 0; i < REPEATS; i++) { const t = performance.now(); fn(); ts.push(performance.now() - t); }
  return median(ts);
}

const worst = new Map();
const slow = new Set();
console.log('points per swarm, median ms of one swarm');
for (const [name, make] of Object.entries(MAKE)) {
  for (const n of SIZES) {
    const values = make(n, rng(n));
    const opts = options(values);
    if (slow.has(name)) continue;                          // a kind that took 100 ms at a smaller size is not run larger
    const ms = time(() => swarmOffsets(values, opts));
    const out = swarmOffsets(values, opts);
    if (ms > 100) slow.add(name);
    worst.set(n, Math.max(worst.get(n) ?? 0, ms));
    console.log(`${name.padEnd(11)} ${String(n).padStart(5)}  ${ms.toFixed(3)} ms  ${out.beeswarm ? 'beeswarm' : `jitter (${out.reason})`}`);
  }
}
const swarms = Array.from({ length: PLOT_POINTS / 400 }, (_, i) => MAKE.uniform(400, rng(i + 1)));
const plot = time(() => { for (const v of swarms) swarmOffsets(v, options(v)); });
console.log(`a ${PLOT_POINTS} point plot of ${swarms.length} swarms of 400: ${plot.toFixed(3)} ms (limit ${PLOT_MS} ms)`);
const fit = SIZES.filter((n) => worst.get(n) <= ONE_SWARM_MS);
const largest = fit.length ? Math.max(...fit) : 0;
const round = largest >= 1000 ? Math.floor(largest / 500) * 500 : Math.floor(largest / 250) * 250;
console.log(`largest size within ${ONE_SWARM_MS} ms for every kind of values: ${largest}; BEESWARM_MAX_POINTS ${round}` +
  (plot <= PLOT_MS ? '' : `; THE PLOT TOTAL IS OVER ${PLOT_MS} ms`));
