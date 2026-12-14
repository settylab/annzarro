/**
 * The requests of one showing of the dataset browser. Nothing here is reached by `abortAllLoads`: the dialog
 * owns them (utils/load-scope.js `uiController`), and closing it aborts every one.
 *
 * A kind is one request at a time: asking for a kind again gives up the older request of that kind.
 */
import { abortError, isAbort, readJson, uiController } from './load-scope.js';

const TIMED_OUT = 'Timed out';

/** Whether `signal` was aborted by its cap (`capped`), not by a newer request or by the dialog closing. */
// export-unused-ok: the chooser of the click (C3) reads it
export function timedOut(signal) {
    return !!signal && signal.aborted && isAbort(signal.reason) && signal.reason.message === TIMED_OUT;
}

/**
 * @returns {{signal: (kind: string) => AbortSignal, capped: (kind: string, ms: number) => AbortSignal,
 *   end: (kind: string, signal?: AbortSignal) => void, abort: (kind: string, why?: string) => void,
 *   abortAll: (why?: string) => void}}
 *   `signal(kind)`: the signal of `kind`, replacing (aborting) an older one of the same kind.
 *   `capped(kind, ms)`: the same, also aborted after `ms` with the reason 'Timed out' (`timedOut` tells the two apart).
 *   `end(kind, signal)`: forget the request of `kind` without aborting it (it finished); a newer one is left alone.
 *   `abort(kind)`: give up the request of `kind`.
 *   `abortAll(why)`: abort every kind; the scope is dead afterwards (a signal asked for later is born aborted).
 */
export function createRequestScope() {
    const live = new Map();           // kind -> {controller, timer}
    let dead = null;

    const forget = (kind, why) => {
        const held = live.get(kind);
        if (!held) return;
        live.delete(kind);
        clearTimeout(held.timer);
        if (why) held.controller.abort(abortError(why));
    };

    function begin(kind, ms) {
        forget(kind, 'Superseded');
        const controller = uiController();
        if (dead) { controller.abort(abortError(dead)); return controller.signal; }
        const held = { controller, timer: null };
        if (ms) held.timer = setTimeout(() => { live.delete(kind); controller.abort(abortError(TIMED_OUT)); }, ms);
        live.set(kind, held);
        return controller.signal;
    }

    return {
        signal: kind => begin(kind, 0),
        capped: (kind, ms) => begin(kind, ms),
        end(kind, signal) {
            const held = live.get(kind);
            if (held && (!signal || held.controller.signal === signal)) forget(kind);
        },
        abort: (kind, why = 'Given up') => forget(kind, why),
        abortAll(why = 'Dataset browser closed') {
            dead = why;
            for (const kind of [...live.keys()]) forget(kind, why);
        }
    };
}

/** GET `url` as JSON: `{ok, status, body}`. An unreadable body is an empty one; a read given up (the request aborted) is not an answer at all. */
export async function getJson(url, signal) {
    const response = await fetch(url, { signal });
    const body = await readJson(response, { fallback: {}, signal });
    return { ok: response.ok, status: response.status, body };
}
