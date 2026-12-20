/**
 * Which page this is (contract 0.10.0, 3.3). A page is one browser tab, or one window of the app, from its first load until it is closed:
 * its id, 16 hex characters, is kept in the tab's own storage under the instance id, so a reload and Back keep it. It is no secret and
 * gives no right. The `load` is one load of the page, the id that views and levels carry.
 *
 * A browser copies the tab's storage into a duplicated tab, and a duplicate is a new page. So a load that finds an id asks on a channel of
 * this instance whether another tab holds it, waits `ANSWER_MS` for a yes, and then makes a new id. A page that wakes asks again: it may
 * have slept through the question of a duplicate, which then has the id by right. Without `BroadcastChannel` both tabs keep the id, and
 * the server sees one page with two loads.
 *
 * Messages: `{ask: id, load, woke}` and, from a tab that holds it, `{held: id, to: load}`. Of two that ask at once, the one that had the id
 * before keeps it, else the smaller load.
 */
import { pattern } from './contract.js';
import { newPageId } from './view-upload.js';

const PREFIX = 'annzarro-agent-page:';
const CHANNEL = 'annzarro-agent-page:';
const ANSWER_MS = 300; // contract-value-ok: the wait for another tab's answer (3.3), not limits.unlockKeyS
const ID = pattern('page');

/**
 * @param {object} env
 * @param {Storage|null} env.storage - the tab's own storage; without one the id lasts for this load
 * @param {string} env.instance
 * @param {string} [env.load]
 * @param {typeof BroadcastChannel} [env.Channel]
 * @param {(old: string) => void} [env.onChange] - the page took a new id while it was open (it slept, and a duplicate has the old one)
 */
export function createPageIdentity({ storage, instance, load = newPageId(), Channel = globalThis.BroadcastChannel, onChange = () => {},
    setTimer = (fn, ms) => globalThis.setTimeout(fn, ms), clearTimer = (t) => globalThis.clearTimeout(t), make = newPageId }) {
    const name = PREFIX + instance;
    const read = () => { try { const kept = storage && storage.getItem(name); return ID.test(kept || '') ? kept : null; } catch { return null; } };
    const keep = () => { try { if (storage) storage.setItem(name, id); } catch { /* for this load only */ } };
    let id = read();
    let settled = false;        // this tab holds the id and says so
    let asking = null;          // `{yield, promise}` while an answer may come
    let channel = null;

    function hear({ data }) {
        if (!data || data.load === load) return;
        if (data.held === id && data.to === load && asking) asking.yield();
        if (data.ask !== id) return;
        const first = data.woke === settled ? data.load < load : data.woke;
        if (asking && first) asking.yield();
        else if (settled || asking) channel.postMessage({ held: id, to: data.load, load });
    }

    function listen() {
        if (channel || typeof Channel !== 'function') return;
        try { channel = new Channel(CHANNEL + instance); channel.onmessage = hear; } catch { channel = null; }
    }

    function take() {
        const old = id;
        id = make();
        keep();
        return old;
    }

    /** Ask whether another tab holds this id. Resolves to whether one did (and this page has a new id). */
    function ask() {
        if (asking) return asking.promise;
        if (!channel) return Promise.resolve(false);
        const wait = {};
        wait.promise = new Promise((resolve) => {
            const end = (yielded) => {
                clearTimer(timer);
                asking = null;
                const old = yielded ? take() : null;
                const woke = settled;
                settled = true;
                if (old && woke) onChange(old);
                resolve(yielded);
            };
            const timer = setTimer(() => end(false), ANSWER_MS);
            wait.yield = () => end(true);
        });
        asking = wait;
        channel.postMessage({ ask: id, load, woke: settled });
        return wait.promise;
    }

    return {
        load,
        id: () => id,
        /** The page's id is settled: a new one at once, a kept one after the other tabs had time to claim it. */
        async settle() {
            listen();
            if (!id) { take(); settled = true; return id; }
            await ask();
            settled = true;
            return id;
        },
        /** The page is shown again after it was hidden, frozen or left by Back. */
        wake() { listen(); if (settled) return ask(); return Promise.resolve(false); },
        /** The page is left: the channel is closed, so that the browser can keep the page for Back. */
        rest() { if (channel) { channel.close(); channel = null; } },
    };
}
