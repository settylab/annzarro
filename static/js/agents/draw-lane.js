/**
 * The drawing lane of the Agents interface (amendment 3): the page claims a queued drawing, draws it in a stage frame
 * (agents/stage-host.js) and uploads each plot as it finishes.
 *
 * What the lane promises the user, in code:
 *  - it takes a request only when it needs no consent, or the user gave it (the server refuses a claim otherwise);
 *  - it draws at once what the user pressed Draw for, and anything else when the page is idle (agents/draw-gate.js, checked again before every plot),
 *    held by the user's input for 30 seconds at most; neither is drawn while data is loading;
 *  - it takes the claim in the order visible tab on the same dataset, any visible tab, a hidden tab after 10 seconds (the server holds the
 *    claim to those waits); one claim, a lease renewed every 10 seconds, and a lapsed lease sends the request back to the queue;
 *  - it stops before the next plot when the request was cancelled (by the user's Cancel or by the agent) and uploads nothing more;
 *  - it never answers a question of the page: a plot that waits on one ends as that plot's state.
 * The visible state (status ring, "Drawing for…", Cancel, Drawn for you) is the panel's, from `GET state`.
 */
import { createStageHost } from './stage-host.js';
import { createIdleGate, LONGEST_HELD_MS } from './draw-gate.js';
import { createDrawApi, DrawApiError } from './draw-api.js';
import { claimable } from './draw-pick.js';
import { createDrawer } from './draw-run.js';
import { createPageGuard } from './draw-guard.js';
import { largeThreshold } from '../panels/plot-utilities/large-plot-controls.js';
import { takeTurn, releaseTurn, drawCheck } from '../utils/memory-guard-ui.js';
import { Config } from '../config.js';
import { proofHeaders } from './visitor.js';
import { loadsInFlight } from '../utils/load-scope.js';
import { appUrl } from '../utils/app-url.js';
import { DatasetState } from '../utils/dataset-state.js';
import { DataManager } from '../data-manager.js';

const LOOK_MS = 1000;

/**
 * @param {object} env - what the Agents interface passes its `stage` hook: `state()` the last state answer, `owner` the owner token or null, `visitor` the visitor's secret or null, `load` this load of the page, `turned` told as a drawing of this page begins and ends
 * @param {object} [deps] - replaceable for a test
 * @returns {Function & {wake: () => void}} stop; `wake`: the state is another one, so the lane looks now
 */
export function startDrawLane({ state, owner, visitor = null, load = null, turned = () => {} }, deps = {}) {
    const api = deps.api || createDrawApi({ load, getOwner: () => owner, getVisitor: () => visitor });
    const host = deps.host || createStageHost({ appUrl, headers: () => proofHeaders(owner, visitor) });
    const guard = deps.guard || createPageGuard({ takeTurn: (p) => takeTurn(p.id, p), releaseTurn, drawCheck, largeAbove: () => largeThreshold(Config.DEFAULTS) });
    const gate = deps.gate || createIdleGate({ target: window, loads: loadsInFlight, longestMs: LONGEST_HELD_MS });
    const visible = deps.visible || (() => document.visibilityState === 'visible');
    const openDataset = deps.dataset || (() => { const d = DatasetState.get(); return d && d.path ? d.path : ''; });
    const openCells = deps.cells || (() => (DataManager.getCells() || []).length);
    const version = deps.version || '';
    let stopped = false;
    let busy = false;
    const held = new Map();      // request id -> when to try again: a refused claim is not repeated every second (the server's Retry-After, else 3 s)
    let timer = null;

    const draw = createDrawer({ api, host, gate, guard, visible, openDataset, openCells, version, isStopped: () => stopped, isRefusal: (e) => e instanceof DrawApiError, onTurned: turned,
        onRefused: (render, error) => { held.set(render.id, Date.now() + 1000 * (error.retryAfter || 3)); } }); // contract-value-ok: seconds to wait when a refusal gives no retry time, not limits.undosMax

    async function look() {
        timer = null;
        if (stopped) return;
        if (!busy) {
            const next = claimable(state(), { lane: deps.lane, hold: (rid) => (held.get(rid) || 0) > Date.now() });
            if (next) {
                busy = true;
                try { await draw(next); } catch (error) { console.warn('Drawing lane:', error); } finally { busy = false; }
            }
        }
        if (!stopped) timer = globalThis.setTimeout(look, LOOK_MS);
    }
    timer = globalThis.setTimeout(look, LOOK_MS);
    const stop = () => {
        stopped = true;
        if (timer !== null) globalThis.clearTimeout(timer);
        gate.close();
        host.close();
    };
    return Object.assign(stop, { wake() { if (timer !== null && !stopped) { globalThis.clearTimeout(timer); look(); } } });      // no timer: it looks or draws already
}
