/**
 * One drawing request, claimed and drawn (the body of the lane: agents/draw-lane.js wires it to the page). Nothing here imports the page, so the
 * rules are tested with fakes: the idle gate before the frame boots and before each plot, the page's memory guard and turn before each plot,
 * a plot refused or failed uploaded as such, and the heartbeat that keeps the claim.
 */
import { uploadBody, browserName } from './draw-record.js';
import { claimKind } from './draw-pick.js';
import { every } from './beat.js';
import { composeLayout } from './check-layout.js';
import { planCheck } from './draw-plan.js';
import { named } from './enum-names.js';
import { enums, ms } from './contract.js';

const PHASE = named(enums.drawPhases);

// export-unused-ok: held to the contract by agents-contract-draw.test.mjs
export const HEARTBEAT_MS = ms('drawHeartbeatS');

/**
 * @param {object} d - {api, host, gate, guard, visible, openDataset, openCells, version, isStopped, isRefusal}
 * @returns {(render: object) => Promise<void>} draw
 */
export function createDrawer({ api, host, gate, guard, visible, openDataset, openCells, version, isStopped, isRefusal, onRefused = () => {}, onTurned = () => {}, compose = composeLayout }) {
    async function draw(render) {
        let claimed;
        try {
            claimed = await api.claim(render.id, claimKind(render, { visible: visible(), dataset: openDataset() }));
        } catch (error) {
            if (isRefusal(error)) { onRefused(render, error); return; }      // too early, someone else's turn, no consent yet: the lane looks again after the wait the server named
            throw error;
        }
        const id = render.id;
        const claim = claimed.claim;
        const limits = claimed.limits;
        const waiting = gate.immediate ? PHASE.drawing : PHASE.waiting_idle;     // the desktop app's lane host waits for no quiet moment
        let phase = waiting;
        let current = null;
        let stop = false;
        const end = () => { if (!stop) host.close(); stop = true; };      // a call that never answers would keep the frame and the lane
        const heartbeat = async () => {
            try {
                const answer = await api.heartbeat(id, claim, { phase, current });
                if (answer.stop) end();
            } catch { end(); }          // the lease or the request is gone
        };
        const quiet = every(heartbeat, HEARTBEAT_MS);
        if (claimed.pressed) gate.release(id);      // the user's Draw starts it, whichever page draws
        await heartbeat();
        onTurned();
        const ids = claimed.panels.map((p) => p.id);
        const uploaded = new Set();
        const upload = async (panel, body) => {
            if (stop || uploaded.has(panel)) return;
            uploaded.add(panel);
            try { await api.upload(id, claim, panel, body); } catch (error) {
                if (!isRefusal(error)) throw error;
                stop = true;                  // refused: the request is over or not ours any more
            }
        };
        const notDrawn = async (state, reason) => {      // the plots there are stay; the request is over, and the next one begins
            for (const panel of ids) await upload(panel, uploadBody({ panel, ok: false, state, reason }));
            if (!stop) await api.done(id, claim);
        };
        try {
            // nothing of the app boots in the frame until the page is quiet, or the user pressed Draw (draw-gate.js)
            if (!await gate.whenIdle(() => stop || isStopped(), id)) return;
            phase = PHASE.drawing;
            const frame = await host.open({ id, dataset: claimed.dataset });
            if (stop) return;
            const timeoutMs = limits.plot_s * 1000;
            const hooks = {
                before: async () => {          // checked again just before the plot is sized: input since the turn was taken ends the wait
                    phase = waiting;
                    if (!await gate.whenIdle(() => stop || isStopped(), id)) throw new Error('stopped');
                    phase = PHASE.drawing;
                },
                progress: async (record) => {
                    current = null;
                    await upload(record.panel, uploadBody(record, { browser: browserName(), version }));
                    return !(stop || isStopped());
                },
            };
            const check = claimed.purpose === 'check';
            // the set is applied once, staged: every plot waits closed and is opened one at a time. The frame never reads or writes the user's kept
            // filter (R6): the dormant parts stay where they are, and what did not apply comes back on each record as `subset` (utils/subset-record.js)
            const opened = await frame.headless().open(claimed.document, { dataset: claimed.dataset, staged: true, asSent: true, only: ids, timeoutMs, nameCells: claimed.name_cells === true });
            if (opened.status !== 'success') {
                await notDrawn(opened.status || 'error', opened.message || 'The set could not be opened.');
                return;
            }
            const plan = check ? planCheck(((claimed.document.view || {}).layout || {}).hierarchy, ids) : null;      // the rows of the layout, or 720 by 450 each
            const places = plan && plan.places;
            const cells = (opened.subset && opened.subset.n) || openCells();
            const images = {};
            const above = [];      // the plots drawn with their legend above them
            let n = 0;
            for (const panel of ids) {
                if (stop || isStopped()) break;
                n += 1;
                const at = places && places[panel];
                phase = waiting; current = { panel, index: n };
                if (!await gate.whenIdle(() => stop || isStopped(), id)) break;
                const turn = await guard.admit(panel, cells);        // the visible page's memory guard, and a place in its queue of heavy draws
                if (!turn.ok) { await upload(panel, uploadBody({ panel, ok: false, state: 'refused', reason: turn.why, subset: opened.subset }, { browser: browserName(), version })); current = null; continue; }
                phase = PHASE.drawing;
                try {
                    const size = check ? { width: at.width, height: at.height, scale: 1, transparent: false } : { width: claimed.width || undefined, height: claimed.height || undefined, scale: claimed.scale || undefined };
                    await frame.run(null, { ids: [panel], formats: claimed.formats, timeoutMs, ...size },
                        { before: hooks.before, progress: async (record) => {
                            if (check && record.ok && record.images && record.images.png) { images[panel] = record.images.png; if (record.legendAbove) above.push(panel); }
                            return hooks.progress({ ...record, subset: record.subset || opened.subset });
                        } });
                } finally { turn.release(); }
            }
            if (check && !stop && Object.keys(images).length) {
                const laid = await compose(images, places, { ...plan, above });
                await upload('layout', uploadBody({ ok: true, state: 'ready', images: { png: laid.png }, unplaced: plan.fallback ? ids.length : 0, scaled: laid.scaled, cut: laid.cut }));
            }
            if (!stop) await api.done(id, claim);
        } catch (error) {
            if (!stop && !isStopped() && error && error.message !== 'stopped') {
                console.warn('Drawing for an agent stopped:', error);
                await notDrawn('error', error.forReader ? error.message : 'The drawing broke off.').catch(() => {});      // the server does not answer: the claim lapses
            }
        } finally {
            stop = true;      // a heartbeat answered later does not close the next request's frame
            quiet();
            gate.forget(id);
            host.close();
            onTurned();
        }
    }

    return draw;
}
