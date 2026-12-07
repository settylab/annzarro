// Heavy draws take turns (utils/memory-guard.js isHeavyDraw): the queue of the turns, a leaf apart from load-scope.js.
import { abortOf } from './load-scope.js';

/** A turn held longer than this lets the next draw go (a stalled read must not hold every other panel). */
const TURN_MAX_MS = 180000;

/**
 * Heavy draws, one at a time and in the order they asked. Panels drawn at
 * once (a restored panel set, a dataset switch, a subset change) were each
 * checked before any of them held its buffers: every check passed, the
 * allocation probe of each found the memory free, and together they ran the
 * tab out of memory (four 95.6M-cell plots: two drawn, two failed in
 * Float64Array.from, and a smaller browser loses the tab). Drawn in turn,
 * each check and probe sees what the plots before it hold, so the later
 * ones are refused before they start.
 */
export class DrawTurns {
    constructor({ now = () => Date.now(), maxMs = TURN_MAX_MS } = {}) {
        this._now = now;
        this._maxMs = maxMs;
        this._queue = [];      // waiting: {ticket, grant}
        this._holder = null;   // {ticket, since}
        this._seq = 0;
    }

    /** The ticket holding the turn, or null (an expired one counts as none). */
    holder() {
        if (this._holder && this._now() - this._holder.since > this._maxMs) this._holder = null;
        return this._holder ? this._holder.ticket : null;
    }

    /** Tickets waiting, in order. */
    waiting() { return this._queue.map(w => w.ticket); }

    /**
     * Wait for the turn. Resolves to a ticket; pass it to release() once the
     * draw is done (drawn, refused, failed or aborted).
     * @param {*} [label] - what the ticket is for (a panel id), kept on it
     * @param {AbortSignal|null} [signal] - a load that is abandoned while it waits leaves the queue and rejects
     *   with abortOf(signal); an aborted signal never queues. A ticket already granted is not touched by it: its
     *   holder releases it.
     */
    take(label = null, signal = null) {
        if (signal && signal.aborted) return Promise.reject(abortOf(signal));
        const ticket = { n: ++this._seq, label };
        return new Promise((resolve, reject) => {
            let onAbort = null;
            const entry = {
                ticket,
                grant: () => { if (onAbort) signal.removeEventListener('abort', onAbort); resolve(ticket); }
            };
            if (signal) {
                onAbort = () => {
                    const at = this._queue.indexOf(entry);
                    if (at < 0) return;           // granted already
                    this._queue.splice(at, 1);
                    reject(abortOf(signal));
                };
                signal.addEventListener('abort', onAbort, { once: true });
            }
            this._queue.push(entry);
            this._next();
        });
    }

    /** The draw holding `ticket` is done, or a waiting one is no longer wanted; the next one goes. */
    release(ticket) {
        if (!ticket) return;
        if (this._holder && this._holder.ticket === ticket) this._holder = null;
        else this._queue = this._queue.filter(w => w.ticket !== ticket);
        this._next();
    }

    _next() {
        if (this.holder() || !this._queue.length) {
            // an expired holder is noticed when the next draw asks; check again when it would expire
            if (this._holder && this._queue.length && !this._timer) {
                this._timer = setTimeout(() => { this._timer = null; this._next(); },
                    Math.max(0, this._maxMs - (this._now() - this._holder.since)) + 1);
                if (this._timer && typeof this._timer.unref === 'function') this._timer.unref();
            }
            return;
        }
        const w = this._queue.shift();
        this._holder = { ticket: w.ticket, since: this._now() };
        w.grant();
    }
}
