// The clustering client: it moves `clusterRows` (hclust-rows.js, which has the method and its settings) off the main
// thread, into hclust-worker.js, and remembers answers.

import { abortOf } from "./load-scope.js";
import { checkBuild } from "./build-watch.js";
import { clusterRows, MAX_ROWS } from "./hclust-rows.js";

// export-unused-ok: the tests hold the client against the method, both from here
export { clusterRows, MAX_ROWS };

const MEMO_SIZE = 16;

function hashOf(values) {
  const u = new Uint32Array(values.buffer, values.byteOffset, values.length * 2);
  let h1 = 0x811c9dc5, h2 = 0x9e3779b9;
  for (let i = 0; i < u.length; i++) {
    h1 = Math.imul(h1 ^ u[i], 0x01000193);
    h2 = Math.imul(h2 + u[i], 0x85ebca6b) ^ (h2 >>> 13);
  }
  return `${(h1 >>> 0).toString(36)}.${(h2 >>> 0).toString(36)}`;
}

const spawnWorker = () => new Worker(new URL("./hclust-worker.js", import.meta.url), { type: "module" });

/**
 * A clustering client that runs `clusterRows` in a worker. It remembers the last 16 answers by a hash of the
 * input and its settings, and asks once for identical requests in flight. A failed request is not remembered.
 *
 * It keeps its own queue and posts one job at a time. A request may carry `opts.signal`: a caller whose signal aborts
 * leaves with the abort (utils/load-scope.js); a queued job whose last caller left is dropped, and the running one is
 * stopped by terminating the worker, which is made again for the next queued job. A caller without a signal never
 * leaves, so a job it waits for always runs.
 */
export function createHclustClient(makeWorker = spawnWorker) {
  let worker = null, ended = false, nextId = 1, running = null, pumpQueued = false;
  const queue = [];
  const memo = new Map();

  function open() {
    if (worker) return worker;
    const mine = makeWorker();
    worker = mine;
    mine.onmessage = ({ data }) => {
      if (worker !== mine || !running || running.id !== data.id) return;
      const job = running;
      running = null;
      if (data.error !== undefined) job.reject(new Error(data.error)); else job.resolve(data.result);
      pump();
    };
    mine.onerror = (e) => {
      if (worker !== mine) return;
      mine.terminate();      // it answers no more: the next request makes another
      worker = null;
      checkBuild();   // a worker file refused because the server was updated shows the notice (utils/build-watch.js)
      failAll(new Error(e?.message || "The clustering worker failed."));
    };
    return mine;
  }

  function failAll(err) {
    const jobs = running ? [running, ...queue] : [...queue];
    running = null;
    queue.length = 0;
    for (const job of jobs) job.reject(err);
  }

  function pump() {
    if (running || ended || !queue.length) return;
    const job = queue.shift();
    running = job;
    open().postMessage({ id: job.id, values: job.copy, rows: job.rows, cols: job.cols, linkage: job.linkage,
      distance: job.distance, maxRows: job.maxRows }, [job.copy.buffer]);
    job.copy = null;
  }

  // the last caller of `job` left: drop it if queued, stop it if running
  function withdraw(job, signal) {
    if (job.done) return;
    if (memo.get(job.key) === job) memo.delete(job.key);
    if (running === job) {
      running = null;
      worker.terminate();
      worker = null;
      // the next queued job starts after the aborts of this turn have all been seen
      if (!pumpQueued) { pumpQueued = true; queueMicrotask(() => { pumpQueued = false; pump(); }); }
    } else {
      const at = queue.indexOf(job);
      if (at >= 0) queue.splice(at, 1);
    }
    job.reject(abortOf(signal));
  }

  return {
    cluster(values, rows, cols, opts = {}) {
      if (ended) return Promise.reject(new Error("The clustering worker was terminated."));
      const signal = opts.signal || null;
      if (signal && signal.aborted) return Promise.reject(abortOf(signal));
      const linkage = opts.linkage ?? "complete", distance = opts.distance ?? "correlation";
      const maxRows = opts.maxRows ?? MAX_ROWS;
      const copy = Float64Array.from(values);
      const key = `${rows}x${cols}|${linkage}|${distance}|${maxRows}|${hashOf(copy)}`;
      let job = memo.get(key);
      if (job) {
        memo.delete(key);
        memo.set(key, job);
      } else {
        job = { key, id: nextId++, copy, rows, cols, linkage, distance, maxRows, callers: 0, done: false };
        job.promise = new Promise((resolve, reject) => {
          job.resolve = (v) => { job.done = true; resolve(v); };
          job.reject = (e) => {
            job.done = true;
            if (memo.get(key) === job) memo.delete(key);
            reject(e);
          };
        });
        job.promise.catch(() => {});
        memo.set(key, job);
        while (memo.size > MEMO_SIZE) memo.delete(memo.keys().next().value);
        queue.push(job);
        pump();
      }
      if (job.done || !signal) {
        job.callers++;      // a caller without a signal never leaves
        return job.promise;
      }
      job.callers++;
      return new Promise((resolve, reject) => {
        const onAbort = () => {
          if (job.done) return;
          reject(abortOf(signal));
          if (--job.callers <= 0) withdraw(job, signal);
        };
        signal.addEventListener("abort", onAbort, { once: true });
        job.promise.then(
          (v) => { signal.removeEventListener("abort", onAbort); resolve(v); },
          (e) => { signal.removeEventListener("abort", onAbort); reject(e); });
      });
    },
    terminate() {
      ended = true;
      if (worker) worker.terminate();
      worker = null;
      failAll(new Error("The clustering worker was terminated."));
      memo.clear();
    },
  };
}
