/**
 * The desktop app's hidden drawing window (M3-CONTRACT 10.3; templates/agent_lane.html): M2's drawing lane and nothing else. It asks for
 * the agents' state, claims a queued drawing at once, frames the stage and uploads, as a browser tab does; consent, Cancel, Pause and the
 * limits are the server's. The page holds no token: the app adds the owner header to its requests.
 */
import { appUrl } from '../utils/app-url.js';
import { createAgentApi } from './api.js';
import { createPoller } from './polling.js';
import { createStageHost } from './stage-host.js';
import { startDrawLane } from './draw-lane.js';
import { createNoWaitGate } from './desktop-page.js';

/** Locked (the app has not yet added a token, or is replacing one): ask again after this long, ms (chosen). */
const RETRY_MS = 2000;

let latest = null;
const api = createAgentApi();
const poller = createPoller({
    read: (etag) => api.state(etag),
    onState: (state) => { latest = state; },
    onLocked: () => { latest = null; globalThis.setTimeout(() => poller.kick(), RETRY_MS); },
    context: () => ({ panelOpen: true }),      // the window exists only while an agent is allowed: the panel's cadence
});

// the frame of the drawing in hand: the cells it shows are what the memory guard is asked about (this window opens no dataset of its own)
let frame = null;
const stage = createStageHost({ appUrl });
const host = { open: async (claim) => { frame = await stage.open(claim); return frame; }, close: () => { frame = null; stage.close(); } };
const cells = () => {
    try { return frame.headless().subset().n || 0; } catch { return 0; }
};

poller.kick();
startDrawLane({ state: () => latest, owner: null }, { lane: true, host, cells, gate: createNoWaitGate(), visible: () => true, dataset: () => '' });
