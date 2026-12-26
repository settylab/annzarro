/**
 * The guide this page shows, one at a time (design 0.10.0, F5). The user starts it and presses Back, Next and End; AnnZarro points. Nothing here
 * presses, types, chooses or changes the view: the page is read, scrolled to the ringed control once a step, and drawn over.
 *
 * What is on the page is looked at before every frame, so a dialog that opens finds no ring beside it, and a control that went or came twice
 * is not ringed. Where a step's control makes a panel or an empty place and that is there, the step points at what was made.
 *
 * The guide ends when the server's state no longer holds it (its agent was paused or revoked, or lost the dataset; another file lies at the
 * dataset's place; its time ran out), when another dataset opens than was open at the start, and when the page is locked. Whether that one is the
 * guide's own the server judges at the start; over another one it starts only where the user pressed Start here.
 */
import { asking, locate, locateMade, madeBy, standing } from './guide-find.js';
import { createCallout, createPresses } from './guide-callout.js';

const GONE = 'The guide ended: its agent was paused, its access ended, its dataset was replaced, or its time ran out.';
const OTHER = 'The guide ended: another dataset was opened.';
const NOT_OPENED = 'The dataset did not open, so the guide did not start.';
const NOT_STARTED = 'The guide did not start. It may have ended.';

/**
 * @param {object} env
 * @param {object} env.api - startGuide, declineGuide, endGuide
 * @param {string} env.page - this load of the page
 * @param {() => string|null} env.dataset - the dataset on screen
 * @param {(path: string) => Promise<object|null>} env.switchTo - open a dataset as the user does; null where it did not open (proposal-host.js)
 * @param {() => void} env.closePanel - close the Agents panel, so that nothing lies over the view
 * @param {() => Promise<void>} env.declined - the card goes, and the focus to the next one
 * @param {() => void} env.changed - ask the server for the state, and draw the cards again
 * @param {(text: string) => void} env.say - a notice of AnnZarro's
 * @param {(fn: Function) => any} [env.frame]
 */
export function createGuides(env) {
    const doc = env.doc || globalThis.document;
    const frame = env.frame || ((fn) => globalThis.requestAnimationFrame(fn));
    let run = null;             // {id, openThen, steps, at, sought, stood, made, since, callout}; openThen: what the page had open at the start; stood, made, since: `find`
    const presses = createPresses(doc);
    let starting = false;
    let stops = 0;              // how often the page was locked

    /** Take the guide off the page. `why`: words for the user, where they did not end it themselves. */
    function close(why) {
        const { callout } = run;
        const held = callout.hasFocus();
        run = null;
        callout.remove();
        const button = doc.getElementById('btn-agents');
        if (held && button) button.focus({ preventScroll: true });          // a place to go on from, not a control of the guide
        if (why) env.say(why);
    }

    function finish(done) {
        const { id } = run;
        close();
        env.api.endGuide(id, { page: env.page, done }).catch((error) => console.warn('The end of a guide was not told:', error)).then(env.changed);
    }

    /** What step `at` points at now. What it made is its own: a later step of the same control makes another one. */
    function find() {
        const { steps, at, stood, made, since } = run;
        const now = madeBy(steps[at].control, { stood, others: made.filter((id, i) => id && i !== at), had: made[at], since: since[at] }, doc);
        if (now && now.id !== made[at]) { made[at] = now.id; since[at] = standing(doc); }
        return now ? locateMade(now, doc) : locate(steps[at], doc);
    }

    function look() {
        if (env.dataset() !== run.openThen) { const { id } = run; close(OTHER); env.api.endGuide(id, { page: env.page, done: false }).catch(() => {}).then(env.changed); return; }
        if (asking(doc)) { run.callout.hide(); return; }
        const found = find();
        const key = `${run.at}|${found.way}|${found.made}`;
        if (found.why === 'away' && run.sought !== key) {
            run.sought = key;            // once: the user may scroll away again
            found.seek.scrollIntoView({ block: 'nearest', inline: 'nearest' });
            return;
        }
        run.callout.show(run.steps, run.at, found);
    }

    function loop(mine) {
        if (run !== mine) return;
        look();
        if (run === mine) frame(() => loop(mine));
    }

    function step(by) {
        run.at = Math.min(Math.max(run.at + by, 0), run.steps.length - 1);
        run.sought = null;
        look();
    }

    const guides = {
        /** What runs, or is about to: one at a time. */
        running: () => (run ? run.id : starting ? 'starting' : null),
        /** The user pressed "Open ... and start". The panel is drawn anew while the dataset changes, so what went wrong is said in a notice. */
        async openAndStart(guide, press) {
            presses.note(press);
            if (run || starting) return;
            starting = true;
            const at = stops;
            let opened = null;
            env.changed();
            try { opened = await env.switchTo(guide.dataset); } catch (error) { console.warn('The dataset of a guide did not open:', error); } finally { starting = false; }
            if (at !== stops) return;
            if (!opened) env.say(NOT_OPENED);
            else await guides.start(guide).catch((error) => env.say((error.data && error.data.next) || NOT_STARTED));
            if (!run) env.changed();
        },
        /** The user pressed Start guide, or Start here (`here`); `press`: the event. Rejects where the server refuses. */
        async start(guide, press, here = false) {
            presses.note(press);
            if (run || starting) return;
            starting = true;
            const at = stops, on = env.dataset();
            try { await env.api.startGuide(guide.id, { page: env.page, dataset: on, ...(here ? { here } : {}) }); } finally { starting = false; }
            if (at !== stops) return;            // locked meanwhile: onState ends it at the server once the page is unlocked
            const panel = doc.getElementById('agents-panel'), stood = panel && panel.getBoundingClientRect();
            env.closePanel();
            if (stood) presses.left(stood);
            run = { id: guide.id, openThen: on, steps: guide.steps, at: 0, sought: null, stood: standing(doc), made: [], since: [] };
            const mine = run;
            run.callout = createCallout({ agent: guide.agent, doc, presses, on: {
                back: () => step(-1), next: () => { if (run.at + 1 < run.steps.length) step(1); else finish(true); }, end: () => finish(false) } });
            env.changed();
            loop(mine);
            if (run === mine) run.callout.focus();
        },
        async decline(guide) { await env.api.declineGuide(guide.id); await env.declined(); },
        /** Every state the server answers. */
        onState(state) {
            const held = state.guides || [];
            // one this page ran (a row has a page from its start on) and shows no more: it was locked meanwhile, and could not say so
            const left = starting ? [] : held.filter((g) => g.page === env.page && g.id !== (run && run.id));
            for (const g of left) env.api.endGuide(g.id, { page: env.page, done: false }).catch(() => {});
            if (run && !held.some((g) => g.id === run.id)) { close(GONE); env.changed(); }
        },
        /** The page is locked, or shows another user's agents. */
        stop() { stops += 1; if (run) close(); },
        /** The page closes. */
        leave() { if (run) env.api.endGuide(run.id, { page: env.page, done: false }, true).catch(() => {}); },
    };
    return guides;
}
