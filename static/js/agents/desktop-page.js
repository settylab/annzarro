/**
 * The page's side of the desktop app (M3-CONTRACT 10.3): the app draws in a window of its own (agents/lane-host.js), so the main
 * window's page tells it when one is wanted and leaves the drawing to it. Pure: the app's preload is passed in.
 */

/** Whether a hidden drawing window is wanted: the user has an allowed agent that is not paused. */
function laneWanted(state) {
    if (!state || state.paused) return false;
    return (state.grants || []).some((g) => g.status === 'allowed' && !g.paused);
}

/** @param {{agentLane?: (wanted: boolean) => void}|undefined} app - the preload's `window.api`; a browser page has none */
export function createLaneReporter(app) {
    let told = null;
    return (state) => {
        if (!app || typeof app.agentLane !== 'function') return;
        const wanted = laneWanted(state);
        if (wanted === told) return;
        told = wanted;
        app.agentLane(wanted);
    };
}

/** The idle gate of the lane host: nobody types in a window nobody sees, so nothing is waited for ("Draw now" has no use). */
export function createNoWaitGate() {
    return { immediate: true, idle: () => true, whenIdle: async (stopped = () => false) => !stopped(), release() {}, forget() {}, close() {} };
}
