/**
 * The drawing lane of the Agents interface (amendment 3): the page claims a queued drawing, draws it in a stage frame
 * (agents/stage-host.js) and uploads each plot as it finishes.
 *
 * What the lane promises the user, in code:
 *  - it takes a request only when it needs no consent, or the user gave it (the server refuses a claim otherwise);
 *  - it draws only when the page is idle (agents/draw-gate.js, checked again before every plot);
 *  - it takes the claim in the order visible tab on the same dataset, any visible tab, a hidden tab after 10 seconds (the server holds the
 *    claim to those waits); one claim, a lease renewed every 10 seconds, and a lapsed lease sends the request back to the queue;
 *  - it stops before the next plot when the request was cancelled (by the user's Cancel or by the agent) and uploads nothing more;
 *  - it never answers a question of the page: a plot that waits on one ends as that plot's state.
 * The visible state (status ring, "Drawing for…", Cancel, Drawn for you) is the panel's, from `GET state`.
 */
import { createStageHost } from './stage-host.js';
import { createIdleGate } from './draw-gate.js';
import { createDrawApi, DrawApiError } from './draw-api.js';
import { uploadBody, browserName } from './draw-record.js';
import { CHECK_WINDOW, tileSizes, composeLayout } from './check-layout.js';
import { loadsInFlight } from '../utils/load-scope.js';
import { appUrl } from '../utils/app-url.js';
import { DatasetState } from '../utils/dataset-state.js';

const HEARTBEAT_MS = 10000;
const LOOK_MS = 1000;
const CLAIMABLE = ['queued', 'waiting_for_browser'];

/** The next request this page may claim: the oldest that needs no consent. */
export function claimable(state) {
    return ((state && state.renders) || []).find((r) => CLAIMABLE.includes(r.status) && !r.consent_needed) || null;
}

/** How this page ranks for a request: a visible tab on the same dataset first, any visible tab, then a hidden one. */
export function claimKind(render, { visible, dataset }) {
    if (!visible) return 'hidden';
    const here = String(dataset || '');
    const wanted = String(render.dataset || '');
    return here && wanted && (here === wanted || here.endsWith(`/${wanted}`) || wanted.endsWith(`/${here}`)) ? 'same' : 'visible';
}

/**
 * @param {object} env - what the Agents interface passes its `stage` hook: `state()` the last state answer, `owner` the owner token or null
 * @param {object} [deps] - replaceable for a test
 * @returns {Function} stop
 */
export function startDrawLane({ state, owner }, deps = {}) {
    const api = deps.api || createDrawApi({ getOwner: () => owner });
    const host = deps.host || createStageHost({ appUrl, headers: () => (owner ? { 'X-AnnZarro-Owner': owner } : {}) });
    const gate = deps.gate || createIdleGate({ target: window, loads: loadsInFlight });
    const visible = deps.visible || (() => document.visibilityState === 'visible');
    const openDataset = deps.dataset || (() => { const d = DatasetState.get(); return d && d.path ? d.path : ''; });
    const version = deps.version || '';
    let stopped = false;
    let busy = false;
    let timer = null;

    async function draw(render) {
        let claimed;
        try {
            claimed = await api.claim(render.id, claimKind(render, { visible: visible(), dataset: openDataset() }));
        } catch (error) {
            if (error instanceof DrawApiError) return;      // too early, someone else's turn, no consent yet: the next look decides
            throw error;
        }
        const id = render.id;
        const claim = claimed.claim;
        const limits = claimed.limits;
        let phase = 'waiting_idle';
        let current = null;
        let stop = false;
        const heartbeat = async () => {
            try {
                const answer = await api.heartbeat(id, claim, { phase, current });
                if (answer.stop) stop = true;
            } catch { stop = true; }          // the lease or the request is gone
        };
        const beat = globalThis.setInterval(heartbeat, HEARTBEAT_MS);
        await heartbeat();
        try {
            const frame = await host.open({ id, dataset: claimed.dataset });
            if (stop) return;
            const ids = claimed.panels.map((p) => p.id);
            const timeoutMs = limits.plot_s * 1000;
            const uploaded = new Set();
            const upload = async (panel, body) => {
                if (stop || uploaded.has(panel)) return;
                uploaded.add(panel);
                try { await api.upload(id, claim, panel, body); } catch (error) {
                    if (!(error instanceof DrawApiError)) throw error;
                    stop = true;                  // refused: the request is over or not ours any more
                }
            };
            const hooks = {
                before: async () => {
                    phase = 'waiting_idle';
                    if (!await gate.whenIdle(() => stop || stopped)) throw new Error('stopped');
                    phase = 'drawing';
                },
                progress: async (record) => {
                    current = null;
                    await upload(record.panel, uploadBody(record, { browser: browserName(), version }));
                    return !(stop || stopped);
                },
            };
            const inspected = claimed.purpose === 'check' ? await checkSizes(frame, claimed, timeoutMs) : null;
            const index = (panel) => Math.max(0, ids.indexOf(panel)) + 1;
            const options = { ids, formats: claimed.formats, timeoutMs, scale: claimed.scale || undefined,
                ...(claimed.purpose === 'check' ? { scale: 1 } : { width: claimed.width || undefined, height: claimed.height || undefined }) };
            if (claimed.purpose === 'check') {
                const images = {};
                for (const panel of ids) {
                    const at = inspected[panel];
                    if (!at) { await upload(panel, uploadBody({ panel, ok: false, reason: 'The plot has no tile in a 1440 by 900 window.' })); continue; }
                    current = { panel, index: index(panel) };
                    await frame.run(null, { ...options, ids: [panel], width: at.width, height: at.height },
                        { before: hooks.before, progress: async (record) => { if (record.ok && record.images && record.images.png) images[panel] = record.images.png; return hooks.progress(record); } });
                    if (stop || stopped) break;
                }
                if (!stop && Object.keys(images).length) await upload('layout', uploadBody({ ok: true, state: 'ready', images: { png: await composeLayout(images, inspected) } }));
            } else {
                // each plot's index is told by its own heartbeat: the run's progress is per plot, so the current one is set before it starts
                let n = 0;
                await frame.run(claimed.document, { ...options, open: { dataset: claimed.dataset } },
                    { before: async () => { await hooks.before(); n += 1; current = { panel: ids[n - 1], index: n }; }, progress: hooks.progress });
            }
            if (!stop) await api.done(id, claim);
        } catch (error) {
            if (error && error.message !== 'stopped') console.warn('Drawing for an agent stopped:', error);
        } finally {
            globalThis.clearInterval(beat);
            host.close();
        }
    }

    /** Opens the set once, as the page would show it, to read each tile's rectangle in a 1440 by 900 window; then opens it staged for the run. */
    async function checkSizes(frame, claimed, timeoutMs) {
        await frame.size(CHECK_WINDOW[0], CHECK_WINDOW[1]);
        const headless = frame.headless();
        const opened = await headless.open(claimed.document, { dataset: claimed.dataset, timeoutMs });
        if (opened.status !== 'success') throw new Error(opened.message || 'The set could not be opened.');
        await headless.settled(claimed.panels.map((p) => p.id), { timeoutMs, asksEnd: true });
        const sizes = tileSizes(headless.inspect(), claimed.panels.map((p) => p.id));
        const staged = await headless.open(claimed.document, { dataset: claimed.dataset, staged: true, timeoutMs });
        if (staged.status !== 'success') throw new Error(staged.message || 'The set could not be opened.');
        return sizes;
    }

    async function look() {
        timer = null;
        if (stopped) return;
        if (!busy) {
            const next = claimable(state());
            if (next) {
                busy = true;
                try { await draw(next); } catch (error) { console.warn('Drawing lane:', error); } finally { busy = false; }
            }
        }
        if (!stopped) timer = globalThis.setTimeout(look, LOOK_MS);
    }
    timer = globalThis.setTimeout(look, LOOK_MS);
    return () => {
        stopped = true;
        if (timer !== null) globalThis.clearTimeout(timer);
        gate.close();
        host.close();
    };
}
