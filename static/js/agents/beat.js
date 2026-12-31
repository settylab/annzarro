const beatWorker = () => new Worker(new URL('./beat-worker.js', import.meta.url), { type: 'module' });

/**
 * A steady beat. The timers of a tab that is hidden for more than five minutes run once a minute (Chrome), and a page that draws would lose its
 * claim: the server waits 35 seconds for a word. A worker's timers keep their time. Where no worker starts, the page's own timer beats.
 * @param {Function} fn
 * @param {number} ms
 * @param {() => Worker} [make] - replaceable for a test
 * @returns {Function} stop
 */
export function every(fn, ms, make = beatWorker) {
    let worker = null;
    let timer = null;
    const own = () => { if (worker) worker.terminate(); worker = null; if (timer === null) timer = globalThis.setInterval(fn, ms); };
    const stop = () => { if (worker) worker.terminate(); worker = null; globalThis.clearInterval(timer); };
    try {
        worker = make();
        worker.onmessage = () => { if (worker) fn(); };
        worker.onerror = () => { if (worker) own(); };
        worker.postMessage(ms);
    } catch { own(); }
    return stop;
}
