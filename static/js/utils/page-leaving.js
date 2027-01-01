/**
 * When the page last began to go (a reload, a link, a closed tab). Firefox and Safari end its reads at that moment, and it lives on until the server answers.
 * A user may also stay (a download, a dialog refused): what is begun after that is judged as ever.
 */
let _went = -Infinity;
globalThis.window?.addEventListener?.('beforeunload', () => { _went = performance.now(); });

/** Whether the page began to go since `started` (performance.now()): a read of then that got no answer was ended with it. */
export const leftSince = (started) => started <= _went;

/** The same since the user acted at `at` (Date.now()), counted back from now: a computer that slept may have stopped one of the two clocks. */
export const leftSinceAct = (at) => leftSince(performance.now() - (Date.now() - at));
