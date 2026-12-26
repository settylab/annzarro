/**
 * What a guide draws (design 0.10.0, F5, sketch 5): a ring round the real control and a box beside it. AnnZarro's own words say what is pointed
 * at; the agent's stand below them, in the frame of agent text, as text. The ring takes no press. Both lie below pop-overs and dialogs.
 */
import { h, button, framedBlock, quoted } from './dom.js';
import { CONTROLS, NOTICES } from './guide-find.js';

const TITLE_MAX = 40;          // contract-value-ok: a cut of its own, chosen: of a panel's title, which a dataset's maker or an agent may have written
const GAP = 12;
const PAD = 5;          // between the control and the ring
const EDGE = 8;
const AFTER_MS = 400;          // chosen: longer than the pause within a double press

const PLACE = { header: 'At the top of the page. ', chooser: 'In the list of new panels. ', split: 'In the empty place among your panels. ', bottom: 'At the bottom of your panels. ' };
const PRESS = 'You press it. AnnZarro and the agent never do.';
const ALONE = 'Nothing else is part of this step.';
const WHY = {
    unknown: 'AnnZarro does not know this control.',
    'no-panel': 'No open panel has it now.',
    which: 'More than one open panel has it, and the agent did not say which. Nothing is ringed.',
    absent: 'It is not on the page now.',
    twice: 'It is on the page more than once, so nothing is ringed.',
    folded: 'The controls of this panel are hidden. Press the ringed button to show them.',
    away: 'It is out of sight. Scroll to it.',
    covered: 'Something lies over it now.',
    busy: 'The view is still changing. Wait a moment.',
};

const MADE = { panel: 'The new panel is here.', place: 'The new place is here.', filled: 'The new place has its panel.' };

/** AnnZarro's line of where the control is, and that the step is this control alone. */
// export-unused-ok: held by agents-guide.test.mjs
export function whereWords(name, panel, chooser = null) {
    const place = panel ? `In the ${panel.kind} ${quoted(panel.title, TITLE_MAX)}. ` : PLACE[chooser || CONTROLS[name]?.place] || '';
    return place + ALONE;
}

const apart = (a, b) => a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;

/**
 * Where the box goes: beside the ringed control, on none of `keep` (the control, open pop-overs, the Agents button), inside the window. Where
 * nothing is free it leaves the control and the button alone, and of a large thing (a new panel on a phone) it may cover up to half: Pause is behind the button.
 */
// export-unused-ok: held by agents-guide.test.mjs
export function placeBox(target, size, view, keep = [], button = null) {
    const at = (left, top) => ({ left, top, right: left + size.width, bottom: top + size.height });
    const maxLeft = Math.max(EDGE, view.width - size.width - EDGE), maxTop = Math.max(EDGE, view.height - size.height - EDGE);
    const x = (v) => Math.min(Math.max(v, EDGE), maxLeft), y = (v) => Math.min(Math.max(v, EDGE), maxTop);
    const beside = target ? [at(x(target.left), y(target.bottom + GAP)), at(x(target.left), y(target.top - GAP - size.height)),
        at(x(target.left - GAP - size.width), y(target.top)), at(x(target.right + GAP), y(target.top))] : [];
    const above = keep.map((k) => at(x(k.left), y(k.top - GAP - size.height)));          // on a phone a notice takes the whole width
    const spots = [...beside, at(EDGE, maxTop), at(maxLeft, maxTop), at(EDGE, EDGE), at(maxLeft, EDGE), ...above];
    const free = spots.find((s) => keep.every((k) => apart(s, k)));
    const clear = (s) => !button || apart(s, button);
    const covered = (s) => (apart(s, target) ? 0 : (Math.min(s.right, target.right) - Math.max(s.left, target.left)) * (Math.min(s.bottom, target.bottom) - Math.max(s.top, target.top)));
    const half = target ? (target.right - target.left) * (target.bottom - target.top) / 2 : 0;
    return free || spots.find((s) => clear(s) && (!target || apart(s, target))) || spots.find((s) => clear(s) && covered(s) <= half)
        || spots.find((s) => !target || apart(s, target)) || spots[0];
}

/**
 * The second press of a double press on something that goes with the first one would fall on what lies beneath, and add a panel or change a
 * choice. So for a moment after such a press none counts in that place. The page is watched and nothing is laid over it: what is ringed there
 * stays in reach of the look (guide-find.js). Without a press on the thing itself, and after one of the keyboard, every press counts.
 */
export function createPresses(doc) {
    const win = doc.defaultView, now = () => win.performance.now();
    const types = ['pointerdown', 'mousedown', 'click', 'dblclick'];
    let last = -Infinity;           // when the user last pressed the box or Start guide
    let places = [];                // {rect, until, box}: `box`: whether a press on the guide's box counts there
    let begun = false;              // a press began that does not count, so its end does not either, however late

    const inside = (e) => places.some(({ rect, until, box }) => now() < until && e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom
        && !(box && e.target.closest && e.target.closest('#agents-guide')));
    function ignore(e) {
        const ends = e.type === 'click' || e.type === 'dblclick';
        if (e.type === 'click' && !e.detail) return;           // the keyboard's
        const within = inside(e);
        if (e.type === 'pointerdown') begun = within;
        if (within || (ends && begun)) {
            e.preventDefault();
            e.stopImmediatePropagation();
        }
        if (ends && begun) win.setTimeout(() => { begun = false; rest(); });           // a dblclick comes right after its click
        else rest();
    }
    function rest() {
        places = places.filter((p) => now() < p.until);
        if (!places.length && !begun) for (const type of types) win.removeEventListener(type, ignore, true);
    }

    return {
        /** The user pressed (a pointerdown or a click). */
        note(e) { if (e && (e.type !== 'click' || e.detail)) last = now(); },
        /** What stood at `rect` moves or goes. */
        left(rect, { box = false } = {}) {
            if (!rect.width || now() - last >= AFTER_MS) return;
            places.push({ rect, until: now() + AFTER_MS, box });
            for (const type of types) win.addEventListener(type, ignore, true);
            win.setTimeout(rest, AFTER_MS + 1);
        },
    };
}

/** @param {{agent: string, on: {back: () => void, next: () => void, end: () => void}, presses: ReturnType<typeof createPresses>, doc?: Document}} opts */
export function createCallout({ agent, on, presses, doc = document }) {
    const ring = h('div', { class: 'agents-guide-ring', attrs: { 'aria-hidden': 'true', hidden: true } });
    const what = h('h2', { class: 'agents-guide-what', attrs: { id: 'agents-guide-what' } });
    const where = h('p', { class: 'agents-guide-where' });
    const state = h('p', { class: 'agents-guide-state' });
    const own = h('div', { attrs: { 'aria-live': 'polite', 'aria-atomic': 'true' } }, what, where, state);
    const words = h('div');
    const count = h('span', { class: 'agents-guide-count' });
    const back = button('Back', () => { if (back.getAttribute('aria-disabled') !== 'true') on.back(); });
    const next = button('Next', () => on.next(), { kind: 'primary' });
    const box = h('section', { class: 'agents-guide', attrs: { id: 'agents-guide', role: 'region', 'aria-label': 'Guide', tabindex: '-1' },
        on: { keydown: (e) => { if (e.key === 'Escape') { e.stopPropagation(); on.end(); } } } },
    own, words, h('p', { class: 'agents-guide-press', text: PRESS }),
    h('div', { class: 'agents-guide-foot' }, count, back, next, button('End guide', () => on.end())));
    for (const type of ['pointerdown', 'click']) box.addEventListener(type, presses.note, true);
    doc.body.append(ring, box);
    let shownStep = null, placed = '', at0 = '';
    const say = (el, text) => { if (el.textContent !== text) el.textContent = text; };      // the same words again are not read out again

    return {
        /** Draw step `at` of `steps` as `found` (guide-find.js) says it is now. */
        show(steps, at, found) {
            const step = steps[at];
            if (shownStep !== at) {
                shownStep = at;
                say(what, `This step points at: ${CONTROLS[step.control]?.words || 'nothing'}`);
                words.replaceChildren(framedBlock(step.text, agent));
                say(count, `Step ${at + 1} of ${steps.length}`);
                say(next, at + 1 < steps.length ? 'Next' : 'Done');
                back.setAttribute('aria-disabled', String(at === 0));
            }
            say(where, found.made ? ALONE : whereWords(step.control, found.panel, found.chooser));
            say(state, found.why ? WHY[found.why] : found.made ? MADE[found.made] : found.off ? 'It is off now, so pressing it does nothing.' : '');
            box.hidden = false;
            const r = found.el ? found.el.getBoundingClientRect() : null;
            // while the control moves (the panels take their new places) nothing is ringed: the ring comes where it stands still
            const spotNow = r ? [r.left, r.top, r.width, r.height].join() : '';
            const still = spotNow === at0;
            at0 = spotNow;
            ring.hidden = !r || !still;
            if (r) Object.assign(ring.style, { left: `${r.left - PAD}px`, top: `${r.top - PAD}px`, width: `${r.width + 2 * PAD}px`, height: `${r.height + 2 * PAD}px` });
            const agents = doc.getElementById('btn-agents'), button = agents && agents.getClientRects().length ? agents.getBoundingClientRect() : null;
            const keep = [...(r ? [r] : []), ...(button ? [button] : []), ...[...doc.querySelectorAll(`#az-popover-layer > *, ${NOTICES} .notification`)].filter((n) => n.getClientRects().length).map((n) => n.getBoundingClientRect())];
            const size = { width: box.offsetWidth, height: box.offsetHeight };
            const view = { width: doc.documentElement.clientWidth, height: doc.documentElement.clientHeight };
            const key = JSON.stringify([at, size, view, keep.map((k) => [k.left, k.top, k.right, k.bottom].map(Math.round))]);
            if (key === placed || (r && !still)) return;
            if (placed) presses.left(box.getBoundingClientRect(), { box: true });
            placed = key;
            const spot = placeBox(r, size, view, keep, button);
            Object.assign(box.style, { left: `${spot.left}px`, top: `${spot.top}px` });
        },
        /** Nothing of the guide stands on the page: something asks the user for a decision. */
        hide() { ring.hidden = true; box.hidden = true; at0 = ''; },
        focus: () => box.focus({ preventScroll: true }),
        hasFocus: () => box.contains(doc.activeElement),
        remove() { presses.left(box.getBoundingClientRect(), { box: true }); ring.remove(); box.remove(); },
    };
}
