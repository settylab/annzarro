/**
 * The page's side of the stage frame (design 0.10.0, amendment 3): a hidden second copy of the app inside the user's page, in which an
 * agent's drawing is made. One host, one frame at a time.
 *
 *   const host = createStageHost({ appUrl, headers });
 *   const frame = await host.open({ id, dataset });      // the frame is up and its `annzarroHeadless` is there
 *   const result = await frame.run(doc, options, { progress });   // app/headless.js `run`, resize sets the frame's size
 *   host.close();                                       // the frame is removed; nothing it held is kept, and a call under way ends with an error
 *
 * The frame draws; it never persists (static/js/stage/stage-mode.js switches storage, the address and saving requests off in the frame
 * itself and refuses to run unless this host says it holds a claim and made that very frame: `window.annzarroAgentStage.accepts`).
 * It is out of sight but really laid out (off-screen, not `display: none`, which a browser does not paint), and inert for the user.
 *
 * Loading: with sign-in the frame's own navigation carries the session cookie, so it loads the stage address. Without sign-in the document
 * needs the owner's header, which a frame navigation cannot send, so this page fetches the document with it and hands it over as the
 * frame's content, under a `<base>` of the app's address (stage-mode.js reads no address, the dataset is given to `run`).
 */

import { documents } from './contract.js';

/** The longest the frame may take until its app has started, ms: it lists the datasets first, which a slow disk makes long. */
const START_MS = 60000;

/** `call`, or an error whose words are for the reader (`forReader`) after `ms`. No number in them: an agent without Values is told no sentence that holds one. */
function within(call, ms, words, win) {
    let timer = null;
    const late = new Promise((_, reject) => { timer = win.setTimeout(() => reject(Object.assign(new Error(words), { forReader: true })), ms); });
    return Promise.race([call, late]).finally(() => win.clearTimeout(timer));
}

/** A hidden tab does not run animation frames: the longest a wait for one lasts, ms. */
const STEP_MS = 100;

const STAGE = documents.stage;

/** The policy tag the server writes into the document, 'self' as it stands there, and an address a policy can name: http or https, a name or an IPv4 address, a port. */
const POLICY_TAG = /<meta http-equiv="Content-Security-Policy"[^>]*>/, SELF = /&#39;self&#39;/g, NAMEABLE = /^https?:\/\/[a-z0-9.-]+(:\d+)?$/;

/**
 * The document with this page's own address written beside 'self' in its policy tag. That is what 'self' means in a frame this page fills, but Firefox
 * holds it against no address there and refuses the app's own files. It is the address the browser has the page from, and nothing that was sent; one a
 * policy cannot name (IPv6) is left out: 'self' stands alone.
 */
const withOwnAddress = (text, { origin }) => (NAMEABLE.test(origin) ? text.replace(POLICY_TAG, (tag) => tag.replace(SELF, (self) => `${self} ${origin}`)) : text);

/** The next animation frame, or `STEP_MS` later where the browser has paused frames (a tab in the background): a timer is the fallback. */
function tick(win) {
    return new Promise((resolve) => {
        const timer = win.setTimeout(resolve, STEP_MS);
        win.requestAnimationFrame(() => { win.clearTimeout(timer); resolve(); });
    });
}

/** Wait for `test()` to return something, checked at every tick (a frame, or the timer where frames are paused), while `wanted()`. */
function until(test, wanted, win) {
    return new Promise((resolve, reject) => {
        const look = () => {
            const found = (() => { try { return test(); } catch { return null; } })();
            if (found) return resolve(found);
            if (!wanted()) return reject(new Error('The drawing frame was closed.'));
            return tick(win).then(look);
        };
        look();
    });
}

/**
 * @param {Object} deps
 * @param {Function} deps.appUrl - (path) => the app's URL for `path`, under its mount point
 * @param {Function} [deps.headers] - () => {header: value} the owner's header when login is off; empty with sign-in
 * @param {Window} [deps.win]
 * @param {Function} [deps.fetchFn]
 * @param {number} [deps.startMs]
 */
// export-unused-ok: consumed by the page lane's drawing queue (M2 step 3)
export function createStageHost({ appUrl, headers = () => ({}), win = window, fetchFn = (...a) => window.fetch(...a), startMs = START_MS }) {
    let frame = null;
    let claimed = false;
    let cut = null;      // ends the calls under way with an error: what runs in a removed frame never answers

    function close() {
        if (cut) cut(new Error('The drawing frame was closed.'));
        cut = null;
        claimed = false;
        if (frame) frame.remove();
        frame = null;
        delete win.annzarroAgentStage;
    }

    function size(width, height) {
        frame.style.width = `${Math.max(1, Math.round(width))}px`;
        frame.style.height = `${Math.max(1, Math.round(height))}px`;
        return tick(win).then(() => tick(win));
    }

    /** Make the frame for a claimed drawing and wait until the app in it is ready. `claim`: {id, dataset}. */
    async function open(claim) {
        if (frame) close();
        const doc = win.document;
        const closed = new Promise((_, reject) => { cut = reject; });
        closed.catch(() => {});      // nothing may be under way when it closes
        const orClosed = (call) => Promise.race([call, closed]);
        frame = doc.createElement('iframe');
        frame.setAttribute('aria-hidden', 'true');
        frame.setAttribute('tabindex', '-1');
        frame.setAttribute('title', 'AnnZarro drawing frame');
        frame.setAttribute('inert', '');
        frame.dataset.azStage = String(claim.id);
        frame.style.cssText = 'position:fixed;left:-30000px;top:0;width:1440px;height:900px;border:0;opacity:0;pointer-events:none;';
        claimed = true;
        win.annzarroAgentStage = { accepts: (w) => claimed && !!frame && w === frame.contentWindow };
        const there = frame;
        const address = appUrl(`${STAGE}?dataset_path=${encodeURIComponent(claim.dataset)}`);
        const extra = headers() || {};
        const start = async () => {
            if (Object.keys(extra).length) {
                const response = await fetchFn(address, { headers: extra, credentials: 'same-origin' });
                if (!response.ok) throw new Error(`The drawing frame was refused (${response.status}).`);
                const base = `<base href="${new URL(appUrl('/'), win.location.href).href}">`;
                const text = await response.text();
                if (frame !== there) return;      // given up meanwhile: a later frame is not this one's
                there.srcdoc = withOwnAddress(text, win.location).replace('<head>', `<head>${base}`);
            } else {
                there.src = address;
            }
            doc.body.appendChild(there);
            const app = await until(() => there.contentWindow && there.contentWindow.annzarroHeadless && there.contentWindow.annzarro, () => frame === there, win);
            await app.ready;
        };
        try {
            await within(orClosed(start()), startMs, 'The drawing did not start: the hidden page AnnZarro draws in was not ready in time.', win);
        } catch (error) {
            if (frame === there) close();
            throw error;
        }
        return {
            window: () => there.contentWindow,
            /** The frame's page API (app/headless.js), for the lane's own opening of a set. It reads the dataset's facts before the set's limit begins: hence the longer one here. */
            headless: () => { const api = there.contentWindow.annzarroHeadless; return { ...api, open: (set, options = {}) => within(orClosed(api.open(set, options)), (options.timeoutMs || 0) + startMs, 'The panel set was not opened in time.', win) }; },
            size,
            /** app/headless.js `run` in the frame; its `resize` is the frame's size. */
            run: (document, options = {}, { before = null, ...hooks } = {}) => {
                // `before` runs ahead of each plot (the lane's idle gate); the frame is then sized for it
                const resize = async (width, height) => { if (before) await before(); await size(width, height); };
                return orClosed(there.contentWindow.annzarroHeadless.run(document, options, { ...hooks, resize }));
            },
            close
        };
    }

    return { open, close };
}
