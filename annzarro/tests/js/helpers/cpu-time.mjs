/**
 * CPU time of this thread for the timing guards of the Node suites (design: layered testing, 2026-12-02).
 *
 * A guard that reads the wall clock fails on a loaded machine for work that did not slow down: a process that is not
 * scheduled for 40 ms "took" 40 ms more (group-table-column read 48 ms against a 20 ms floor, cell-group-source
 * 364 ms against 300 ms, at load 40). CPU time does not count the time the process waits to run; the median of several
 * rounds does not count the one round in which a garbage collection ran. The bounds of the guards are unchanged.
 * `process.threadCpuUsage` (Node 23.9+) counts this thread only, not the helper threads of the collector; older Node
 * falls back to the process's CPU time.
 */
const usage = typeof process.threadCpuUsage === 'function' ? (from) => process.threadCpuUsage(from) : (from) => process.cpuUsage(from);

const toMs = (u) => (u.user + u.system) / 1000;

/** CPU ms of one run of `fn`, and what it returned. */
export function cpuMsOnce(fn) {
    const t = usage();
    const value = fn();
    return { ms: toMs(usage(t)), value };
}

/** CPU ms of one run of the async `fn`, and what it resolved to (the thread's CPU, so awaiting costs nothing). */
export async function cpuMsOnceAsync(fn) {
    const t = usage();
    const value = await fn();
    return { ms: toMs(usage(t)), value };
}

const median = (xs) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];

/** The median CPU ms of `rounds` runs of `fn` (it must be repeatable), and the last value it returned. */
export function medianCpuMs(fn, rounds = 5) {
    const ms = [];
    let value;
    for (let i = 0; i < rounds; i++) ({ ms: ms[i], value } = cpuMsOnce(fn));
    return { ms: median(ms), value };
}

/** As `medianCpuMs` for an async `fn`. */
export async function medianCpuMsAsync(fn, rounds = 5) {
    const ms = [];
    let value;
    for (let i = 0; i < rounds; i++) ({ ms: ms[i], value } = await cpuMsOnceAsync(fn));
    return { ms: median(ms), value };
}
