/**
 * A page comes and goes (contract 0.10.0, 3.3): it says goodbye when it is left, and asks the server at once when it is shown again, so
 * that a page that comes back by Back, or wakes, is heard of before its goodbye counts.
 *
 * `count` says how many-th goodbye of this load it is: a page that came back and is left again says a new one, and the same one arriving
 * twice changes nothing. The goodbye is a `fetch` with `keepalive`: `sendBeacon` cannot carry the page's proof.
 */

/**
 * @param {object} env
 * @param {{id: () => string, load: string, wake: () => Promise<boolean>, rest: () => void}} env.identity
 * @param {(page: string, load: string, count: number) => Promise<any>} env.bye
 * @param {() => Promise<any>} env.ask - ask the server for the state now; done when it answered
 * @param {() => boolean} env.known - whether the page has a proof to speak with (it is not locked)
 * @param {EventTarget} env.win
 * @param {Document} env.doc
 */
export function createPageLife({ identity, bye, ask, known, win, doc }) {
    let count = 0;
    let away = false;
    let asked = Promise.resolve();
    const goodbye = (page) => { count += 1; Promise.resolve(bye(page, identity.load, count)).catch(() => {}); };
    const back = () => {
        away = false;
        if (known()) asked = Promise.resolve(ask()).catch(() => {});
        // another tab has this page's id by now: this one is a new page and says so
        identity.wake().then((moved) => { if (moved && known()) ask(); });
    };
    win.addEventListener('pagehide', () => {
        if (away) return;
        away = true;
        if (known()) goodbye(identity.id());
        identity.rest();
    });
    win.addEventListener('pageshow', (event) => { if (event.persisted) back(); });
    doc.addEventListener('visibilitychange', () => { if (doc.visibilityState === 'visible' && !away) back(); }); // enum-scan-ok: the DOM visibility state, not a claim kind
    doc.addEventListener('resume', () => { if (!away) back(); });       // Chromium: the tab was frozen
    return {
        /** This load is no load of the page `old` any more. */
        // after the question that still named it: a word of a page that comes after its goodbye would take the goodbye back
        left: (old) => asked.then(() => { if (known()) goodbye(old); }),
    };
}
