// The nearest-point grid behind hover and click in large-plot mode
// (static/js/utils/point-index.js): correct against brute force, 8 B per point,
// and fast to build and query.
//
// Run: `node --test annzarro/tests/js/point-index.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";
import { cpuMsOnce, medianCpuMs } from "./helpers/cpu-time.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const js = p => pathToFileURL(path.resolve(__dirname, "../../../static/js", p)).href;
const { buildPointIndex, buildPointIndexSliced, nearestPoint, pointOfRow, isSkipped, POINTS_PER_CELL } = await import(js("utils/point-index.js"));

function lcg(seed) { let s = seed >>> 0; return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296); }

function cloud(n, seed, { duplicates = 0, clusters = 0 } = {}) {
  const r = lcg(seed), X = new Float32Array(n), Y = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    if (clusters && r() < 0.7) {
      const c = Math.floor(r() * clusters);
      X[i] = c * 3 + (r() - 0.5) * 0.2; Y[i] = c * 2 + (r() - 0.5) * 0.2;
    } else { X[i] = r() * 100 - 50; Y[i] = r() * 40 - 20; }
  }
  for (let i = 0; i < duplicates; i++) { const a = Math.floor(r() * n), b = Math.floor(r() * n); X[a] = X[b]; Y[a] = Y[b]; }
  return { X, Y, rows: Uint32Array.from({ length: n }, (_, i) => i * 3 + 1) };
}

function brute(X, Y, cx, cy, rx, ry) {
  let best = -1, bestD = 1;
  for (let p = 0; p < X.length; p++) {
    const dx = (X[p] - cx) / rx, dy = (Y[p] - cy) / ry, d = dx * dx + dy * dy;
    if (d < bestD) { bestD = d; best = p; }
  }
  return { best, bestD };
}

function distOf(X, Y, p, cx, cy, rx, ry) { const dx = (X[p] - cx) / rx, dy = (Y[p] - cy) / ry; return dx * dx + dy * dy; }

for (const [name, opts] of [["uniform", {}], ["with duplicates", { duplicates: 400 }], ["clustered", { clusters: 6 }]]) {
  test(`nearest point equals brute force: ${name}, inside, on the edges and outside`, () => {
    const n = 5000, { X, Y, rows } = cloud(n, 7, opts), idx = buildPointIndex(X, Y, rows), r = lcg(99);
    let hits = 0;
    for (let q = 0; q < 1500; q++) {
      // inside the cloud, and well outside it (empty cells, off the grid)
      const cx = (r() * 1.6 - 0.8) * 100, cy = (r() * 1.6 - 0.8) * 40;
      const rx = 0.2 + r() * 4, ry = 0.1 + r() * 2;
      const want = brute(X, Y, cx, cy, rx, ry), got = nearestPoint(idx, cx, cy, rx, ry);
      if (want.best < 0) assert.equal(got, -1, `query ${q}`);
      else {
        hits++;
        assert.notEqual(got, -1, `query ${q}`);
        // duplicates tie: same distance, either point
        assert.equal(distOf(X, Y, got, cx, cy, rx, ry), want.bestD, `query ${q}`);
      }
    }
    assert.ok(hits > 100, `only ${hits} queries found a point`);
  });
}

test("a query on a point's own position finds it (or an identical duplicate); the extremes are reachable", () => {
  const { X, Y, rows } = cloud(2000, 3, { duplicates: 50 }), idx = buildPointIndex(X, Y, rows);
  for (let p = 0; p < X.length; p += 7) {
    const got = nearestPoint(idx, X[p], Y[p], 0.01, 0.01);
    assert.ok(got >= 0 && X[got] === X[p] && Y[got] === Y[p], `point ${p}`);
  }
  let lo = 0, hi = 0;
  for (let p = 1; p < X.length; p++) { if (X[p] < X[lo]) lo = p; if (X[p] > X[hi]) hi = p; }
  for (const p of [lo, hi]) assert.equal(X[nearestPoint(idx, X[p], Y[p], 0.01, 0.01)], X[p]);
});

test("no points, one point and all points identical", () => {
  const empty = buildPointIndex(new Float32Array(0), new Float32Array(0), new Uint32Array(0));
  assert.equal(nearestPoint(empty, 0, 0, 5, 5), -1);
  const one = buildPointIndex(Float32Array.of(2), Float32Array.of(3), Uint32Array.of(9));
  assert.equal(nearestPoint(one, 2.1, 3, 1, 1), 0);
  assert.equal(nearestPoint(one, 9, 9, 1, 1), -1);
  const same = buildPointIndex(new Float32Array(300).fill(1), new Float32Array(300).fill(1), new Uint32Array(300));
  assert.ok(nearestPoint(same, 1, 1, 0.5, 0.5) >= 0);
});

test("the pointer radius is an ellipse in data units: pixel distance, not data distance", () => {
  const idx = buildPointIndex(Float32Array.of(0, 10), Float32Array.of(0, 0), Uint32Array.of(0, 1));
  // x is stretched (1 px = 1 unit), so (10, 0) is 10 px away; y is the same
  assert.equal(nearestPoint(idx, 8, 0, 3, 3), 1);
  assert.equal(nearestPoint(idx, 5, 0, 3, 3), -1);
  assert.equal(nearestPoint(idx, 5, 0, 6, 1), 0);
});

test("memory: 8 B per point plus the cell table; rows map a point to its dataset row", () => {
  const n = 100000, { X, Y, rows } = cloud(n, 5), idx = buildPointIndex(X, Y, rows);
  const perPoint = idx.bytes / n;
  assert.ok(perPoint <= 8 + 4 / POINTS_PER_CELL * 1.2, `${perPoint} B/point`);
  assert.ok(idx.order instanceof Uint32Array && idx.offsets instanceof Uint32Array);
  const p = nearestPoint(idx, X[1234], Y[1234], 0.001, 0.001);
  assert.equal(idx.rows[p], rows[p]);
  assert.equal(pointOfRow(idx, rows[777]), 777);
  assert.equal(pointOfRow(idx, 0), -1);
});

test("build and query cost: 2M points build in about a second, a query in microseconds", () => {
  const n = 2000000, { X, Y, rows } = cloud(n, 11, { clusters: 12 });
  const { ms: build, value: idx } = cpuMsOnce(() => buildPointIndex(X, Y, rows));
  const r = lcg(1);
  const query = medianCpuMs(() => { for (let q = 0; q < 2000; q++) nearestPoint(idx, (r() - 0.5) * 100, (r() - 0.5) * 40, 0.1, 0.05); }, 5).ms / 2000;
  console.log(`  2M points: build ${build.toFixed(0)} ms (${(build / n * 1e6).toFixed(0)} ns/point), query ${query.toFixed(3)} ms`);
  assert.ok(build < 3000, `${build} ms`);
  assert.ok(query < 5, `${query} ms`);
});

test("the sliced build gives the same index, in slices, and stops when cancelled", async () => {
  const n = 600000, { X, Y, rows } = cloud(n, 21, { clusters: 5 });
  const sync = buildPointIndex(X, Y, rows);
  let turns = 0;
  const tick = setInterval(() => { turns++; }, 1);
  const sliced = await buildPointIndexSliced(X, Y, rows, { cancelled: false }, 1);
  clearInterval(tick);
  assert.deepEqual(Array.from(sliced.offsets.slice(0, 50)), Array.from(sync.offsets.slice(0, 50)));
  assert.equal(sliced.order.length, sync.order.length);
  assert.ok(sliced.order.every((v, i) => v === sync.order[i]));
  assert.ok(turns > 0, "the event loop got turns during the build");
  const job = { cancelled: false };
  const p = buildPointIndexSliced(X, Y, rows, job, 1);
  job.cancelled = true;
  assert.equal(await p, null);
});

test("several sliced builds at once all finish, in turn, and one given up or failing holds up none", async () => {
  const n = 200000, { X, Y, rows } = cloud(n, 21, { clusters: 5 });
  const sync = buildPointIndex(X, Y, rows);
  const turns = [];
  // a build reads its job once per step: the order of the slices, and a job that gives up or throws while others wait
  const job = (name, after = () => false) => { let reads = 0; return { get cancelled() { if (turns.at(-1) !== name) turns.push(name); return after(++reads); } }; };
  const builds = [
    buildPointIndexSliced(X, Y, rows, job('a'), 0),
    buildPointIndexSliced(X, Y, rows, job('given up', (k) => k > 3), 0),
    buildPointIndexSliced(X, Y, rows, job('failing', (k) => { if (k > 3) throw new Error('lost'); return false; }), 0),
    buildPointIndexSliced(X, Y, rows, job('b'), 0),
  ];
  const late = new Promise((r) => setTimeout(() => r('still waiting'), 20000).unref());
  const [a, given, failing, b] = await Promise.race([Promise.allSettled(builds), late.then((v) => Array(4).fill(v))]);
  for (const done of [a, b]) {
    assert.equal(done.status, 'fulfilled');
    assert.deepEqual(done.value.order, sync.order);
  }
  assert.equal(given.value, null);
  assert.equal(failing.reason.message, 'lost');
  assert.deepEqual(turns.slice(0, 12), ['a', 'given up', 'failing', 'b', 'a', 'given up', 'failing', 'b', 'a', 'given up', 'failing', 'b']);
});

// Ring search: the same answer as a brute-force scan, tie-break included (the smaller point number).
function bruteFirst(X, Y, cx, cy, rx, ry) {
  let best = -1, bestD = 1;
  for (let p = 0; p < X.length; p++) {
    const dx = (X[p] - cx) / rx, dy = (Y[p] - cy) / ry, d = dx * dx + dy * dy;
    if (d < bestD) { bestD = d; best = p; }
  }
  return best;
}

test("ring search equals brute force exactly: random, clustered, lattice (cell edges, ties), thin and wide ellipses", () => {
  const layouts = {
    random: cloud(6000, 11), clustered: cloud(6000, 12, { clusters: 5 }), duplicates: cloud(6000, 13, { duplicates: 800 }),
    lattice: (() => {   // integer lattice: many points exactly on cell edges and many equal distances
      const X = new Float32Array(2500), Y = new Float32Array(2500);
      for (let i = 0; i < 2500; i++) { X[i] = i % 50; Y[i] = Math.floor(i / 50); }
      return { X, Y, rows: Uint32Array.from(X, (_, i) => i) };
    })(),
    band: (() => {      // an empty band across the middle
      const r = lcg(5), X = new Float32Array(4000), Y = new Float32Array(4000);
      for (let i = 0; i < 4000; i++) { X[i] = r() * 100; Y[i] = (r() < 0.5 ? r() * 10 : 90 + r() * 10); }
      return { X, Y, rows: Uint32Array.from(X, (_, i) => i) };
    })(),
    single: { X: Float32Array.of(3), Y: Float32Array.of(4), rows: Uint32Array.of(0) },
  };
  for (const [name, { X, Y, rows }] of Object.entries(layouts)) {
    const idx = buildPointIndex(X, Y, rows), r = lcg(77);
    let found = 0;
    for (let q = 0; q < 3000; q++) {
      let cx, cy;
      if (name === "lattice" && q % 2) { cx = Math.round(r() * 50) + (r() < 0.5 ? 0 : 0.5); cy = Math.round(r() * 50) + (r() < 0.5 ? 0 : 0.5); }
      else if (q % 3 === 0) { const p = Math.floor(r() * X.length); cx = X[p]; cy = Y[p]; }       // on a point
      else { cx = (r() * 1.4 - 0.2) * (name === "lattice" ? 50 : 100); cy = (r() * 1.4 - 0.2) * (name === "lattice" ? 50 : name === "band" ? 100 : 40); }
      const shape = q % 4;
      const rx = shape === 0 ? 0.3 + r() * 6 : shape === 1 ? 0.05 + r() * 0.2 : shape === 2 ? 20 : 0.5 + r() * 3;
      const ry = shape === 0 ? 0.3 + r() * 6 : shape === 1 ? 5 + r() * 10 : shape === 2 ? 0.1 : 0.5 + r() * 3;
      const want = bruteFirst(X, Y, cx, cy, rx, ry), got = nearestPoint(idx, cx, cy, rx, ry);
      if (want >= 0) found++;
      assert.equal(got, want, `${name} query ${q} (${cx}, ${cy}, ${rx}, ${ry})`);
    }
    assert.ok(name === "single" || found > 300, `${name}: only ${found} queries found a point`);
  }
});

test("skipped point ranges (categories hidden with the legend) never answer a lookup; the nearest visible point does", () => {
  const { X, Y, rows } = cloud(6000, 21, { clusters: 4 }), idx = buildPointIndex(X, Y, rows), r = lcg(5);
  // a few disjoint ranges, including one at the very start and one at the very end
  const skip = Uint32Array.of(0, 300, 1000, 1001, 2500, 3900, 5990, 6000);
  const hidden = (p) => skip.some((v, i) => i % 2 === 0 && p >= v && p < skip[i + 1]);
  for (const p of [0, 299, 300, 999, 1000, 1001, 2499, 2500, 3899, 3900, 5989, 5990, 5999]) assert.equal(isSkipped(skip, p), hidden(p), `p ${p}`);
  let moved = 0;
  for (let q = 0; q < 2000; q++) {
    const p = Math.floor(r() * 6000), cx = X[p], cy = Y[p], rx = 0.2 + r() * 3, ry = 0.2 + r() * 3;
    let want = -1, bestD = 1;
    for (let k = 0; k < 6000; k++) {
      if (hidden(k)) continue;
      const dx = (X[k] - cx) / rx, dy = (Y[k] - cy) / ry, d = dx * dx + dy * dy;
      if (d < bestD) { bestD = d; want = k; }
    }
    const got = nearestPoint(idx, cx, cy, rx, ry, skip);
    assert.equal(got, want, `query ${q}`);
    if (hidden(p) && got !== -1) moved++;
  }
  assert.ok(moved > 20, `only ${moved} queries moved off a hidden point to a visible one`);
  assert.equal(nearestPoint(idx, X[10], Y[10], 1e-3, 1e-3, Uint32Array.of(0, 6000)), -1);   // everything hidden
});
