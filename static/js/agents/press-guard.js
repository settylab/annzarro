/**
 * A press counts for the card the user saw. An agent can take a request back and make another at any moment, so a new card can come to stand under
 * the finger, or one can move there. A button of a card therefore counts only a press that begins STILL_MS after the button came to its place in the
 * window, whoever moved it, the user's own scrolling too, with the words its card has now. Until then a press does nothing, and the page says why. A card
 * that is only drawn again has not moved. A key aims at no place: on a button that has had the focus for STILL_MS only the time of its words counts; but
 * one that is out of sight takes no key: the page brings it into sight, and the next press counts.
 * A button that refuses an agent or takes something from it (`data-stops`) counts at once: it gives nothing, and the agent can ask again.
 *
 * In the part "Agents" every button and tick waits its time in the same way, a new one too, unless it only takes away: one with `data-stops`, or a tick
 * that is taken away. (Every tick there gives when it is set. One that meant the opposite, "keep out", would need the mark while it is empty.)
 * There a row says much that is no question, so a control's words are its own, or those of the question it answers.
 */
import { h } from './dom.js';
import { bring } from './panel-sight.js';

/** Longer than a press that was already on its way (about 400 ms at most when it was tried), shorter than reading a card. */
export const STILL_MS = 600;      // contract-value-ok: how long a card stands before a press counts, in the page alone
const GAP_MS = 200;           // chosen: no more than this is counted from one frame to the next, for nobody saw anything new. So STILL_MS are two frames painted at least, and a slow page gets there too
const AGAIN_MS = 50;          // chosen: how soon the page sees that nothing lies over a button any more, for nobody tells it
const NEAR_PX = 4;            // a line that is laid out anew by a pixel is not a move
const SAID_MS = 2500;
const AT_PLOT_MS = 6000;      // at one plot of several, where the eye is on the pictures: only while that plot stands where it was, and over no stop
const LOST_MS = 6000;         // chosen: the same for a stop that was pressed and did not count, which has to be read to its end
const MOMENT_MS = 300;      // contract-value-ok: chosen, in the page alone: a click so soon after a key came up is taken for that key's, not for a screen reader's; and one so soon after a click made here for the same press
const LATE_MS = 1000;         // chosen, in the page alone: how much later than a click made here a finger's own may still come, counted from the end of its press
const CARD_TOO_SOON = 'This card has just changed. Read it, then press again.';
const NOT_STOPPED = 'This was drawn anew under your press, so the press did not count. Press again.';
/** Where the next press there would give something (Pause has become Resume), nobody is told to press again. */
const CHANGED_UNDER = 'This changed under your press, so the press did not count. Look at how it stands now.';
const ROW_TOO_SOON = 'This has just changed. Look at it, then press again.';      // in an agent's row: a button or a tick, not a card

const CAME_OVER = 'Something came over a button just as you pressed, so nothing was pressed. Scroll down to that button, then press again.';

/** Nothing but its place is another one. (Who meant Pause and lies on Resume is not told to press again unseen.) */
const MOVED_TOO_SOON = 'This has just moved. Look at it, then press again.';
const OUT_OF_SIGHT = 'This was out of sight, so the press did not count. Look at it, then press again.';

/** A control was shown by a press on something else (`detail`: nothing): its time begins now, wherever it stood before. */
export const SHOWN = 'agents:shown';
const CONTROL = 'button, input';
const cardOf = (el) => el.closest('.agents-card');
/** What a control of the part "Agents" belongs to, and what its press is about: a question, else the control alone. */
const rowOf = (el) => el.closest('[data-grant]');
const questionOf = (el) => el.closest('.session-card-ask');
/** In a fold that is shut: a browser gives what lies there a box all the same, and nobody sees it. */
const folded = (el) => !!el.closest('details:not([open])') && !el.closest('summary');
/** The tick whose click is on: the browser has switched it already, and takes that back where the click is refused. */
let switched = null;
const isTicked = (el) => el.type === 'checkbox' && el.checked === (el !== switched);
const takesAway = (el) => 'stops' in el.dataset || isTicked(el);
const controls = (host, plain) => [...host.querySelectorAll('.agents-card button, .agents-card input'), ...plain.querySelectorAll(CONTROL)].filter((el) => !takesAway(el));
/** What a card asks. Its small grey lines (a time, an address) can change by themselves, and are no other question. */
const wordsOf = (el) => {
    if (!cardOf(el)) return (questionOf(el) || (el.labels && el.labels[0]) || el).textContent;
    const text = (node) => [...node.childNodes].map((n) => (n.nodeType === Node.TEXT_NODE ? n.data : n.classList && !n.classList.contains('text-muted') ? text(n) : '')).join('');
    return text(cardOf(el));
};
/** The control a press on `el` works: a label works its box. None where that is a menu or a field: a press on those gives nothing. */
const worked = (el) => { const label = el.closest('label'); return ((label && label.control) || el).closest(CONTROL); };
const idOf = (card) => { const { render, proposal, offer, grant, drawn } = card.dataset; return [render, proposal, offer, grant, drawn].join('|'); };
const ownerOf = (el) => (cardOf(el) ? idOf(cardOf(el)) : `row|${rowOf(el)?.dataset.grant || ''}`);
/** Two questions can be open in one row, with the same yes, and perhaps the same words: each has its own time. */
const asked = new WeakMap();      // question -> its number
let asks = 0;
const numberOf = (question) => { if (!asked.has(question)) asked.set(question, asks += 1); return asked.get(question); };
const placeOf = (el) => `${ownerOf(el)}|${questionOf(el) ? `asked|${numberOf(questionOf(el))}|` : ''}${el.dataset.focusKey || el.id || el.textContent}`;

/** Said of the panel where its lower end has come down (`detail`: {from, to}): what lies between stood there, and was out of sight. */
export const UNCOVERED = 'agents-uncovered';
/** Said of the panel where its lower end has grown (`detail`: {from, to}): it lies over what stood between. */
export const COVERED = 'agents-covered';

/** Said of the panel by who has just written a style to it because it was scrolled: room at its end, which moves nothing. */
export const ROOM = 'agents-room';

/** Watch the cards of `host` and every control of `plain`, the part "Agents"; `root` scrolls both. */
export function guardPresses(root, host, plain) {
    if (typeof MutationObserver === 'undefined') return;         // Node tests: nothing is laid out there
    let seen = new Map();        // control -> {words, left, top, since, read, unseen}: since when it stands there, since when it says this, and whether it is out of sight
    let begun = null;            // the press that is on: {el's key, by: which of the two times it goes by, time: that time of its button then, ok}
    let hidden = '';             // the control that could not be brought into sight: its very next key counts all the same
    let focus = { key: '', since: Infinity };      // the control that has the focus, and since when
    const pointers = new Map();  // pointer id -> its press, while it is down
    const said = h('div', { class: 'agents-too-soon', attrs: { role: 'status' } });
    let hide = 0;
    root.append(said);

    let lastFrame = 0;           // of those that are counted, which is only while a button is young
    const young = (since, now) => since !== Infinity && now - since < STILL_MS;
    let left = 0;                // of the time since that frame: what has been left out already
    /** The page stood still: what was young has grown older by GAP_MS at most. What reached its time by that keeps it, for a press may be on. */
    function awake(now) {
        const over = lastFrame ? now - lastFrame - GAP_MS - left : 0;
        if (over <= 0) return;
        for (const it of [...seen.values(), focus]) for (const by of ['since', 'read']) if (young(it[by] ?? Infinity, lastFrame + GAP_MS + left)) it[by] = Math.min(now, it[by] + over);
        left += over;
    }
    /** At each frame, until every button has stood its time: that begins when it can have been seen, however long the page was busy. */
    function painted() {
        const now = performance.now();
        awake(now);
        lastFrame = now;
        left = 0;
        let some = young(focus.since, now);
        for (const it of seen.values()) {
            for (const by of ['since', 'read']) if (it[by] === Infinity && it.shown) it[by] = now;      // a frame comes before it is painted: the first one shows it, the next one begins its time
            it.shown = true;
            some ||= it.since === Infinity || it.read === Infinity || young(it.since, now) || young(it.read, now);
        }
        if (some) requestAnimationFrame(painted); else lastFrame = 0;
    }

    const count = () => { if (!lastFrame) { lastFrame = performance.now(); requestAnimationFrame(painted); } };

    let due = 0;
    let covered = [];            // the buttons under something that is not the panel's: a menu, a notice, the page's own picture while its plots move
    let again = 0;
    /** Until they are free, and while a button is young: else its time would begin at the very press that asks for it. In a frame, so it rests while the tab is hidden. */
    function lookAgain() {
        clearTimeout(again);
        const now = () => { if (lastFrame || covered.some(inSight)) look(); else lookAgain(); };
        again = covered.length || lastFrame ? setTimeout(() => requestAnimationFrame(now), AGAIN_MS) : 0;
    }
    /** Under something outside the panel: what its own head and foot cover, a scroll or its new size tells of. */
    const under = (x, y, { left, right, top, bottom }) => x > left && x < right && y > top && y < bottom && !root.contains(document.elementFromPoint(x, y));
    /**
     * Where every button stands now in the window. A button that is off or not there while its card is being filled again keeps what was known of it,
     * and is held against that when it is back.
     */
    function look() {
        awake(performance.now());
        cancelAnimationFrame(due);
        due = 0;
        if (atPlot && (!stands(atPlot) || overStop())) { atPlot = null; said.textContent = ''; }
        if (focus.key !== focusedKey()) focus = { key: '', since: Infinity };       // a drawing puts the focus back before this
        const next = new Map(), panel = root.getBoundingClientRect(), cards = new Set([...host.querySelectorAll('.agents-card')].filter((card) => card.getClientRects().length).map(idOf));
        for (const [key, was] of seen) if (cards.has(was.card)) next.set(key, was);
        covered = [];
        for (const el of controls(host, plain)) {
            const box = el.getBoundingClientRect();
            if (el.disabled && box.width && !cardOf(el) && seen.has(placeOf(el))) next.set(placeOf(el), seen.get(placeOf(el)));      // a row is always there, so only what is off keeps its time
            if (!box.width || el.disabled || folded(el)) continue;             // in a part that is not shown: its time begins when it is
            const now = { card: ownerOf(el), words: wordsOf(el), left: box.left, top: box.top, since: Infinity, read: Infinity };
            const x = box.left + box.width / 2, y = box.top + box.height / 2;      // outside the window nothing has to be asked: a long list is scrolled at each frame
            const was = seen.get(placeOf(el)), unseen = now.unseen = x < 0 || y < 0 || x > innerWidth || y > innerHeight || !inSight(el), came = was && was.unseen && !unseen;
            if (unseen && under(x, y, panel)) covered.push(el);
            const same = was && was.words === now.words;
            // what comes into sight is new to the eye, whoever scrolled and whatever lay over it: its time begins now, and that of the focus on it
            if (came) { was.since = Infinity; was.shown = false; count(); if (focus.key === placeOf(el)) focus.since = performance.now(); }
            if (was) was.unseen = unseen;
            // small moves add up: it is held against the place where its time began
            if (same && Math.abs(was.left - now.left) < NEAR_PX && Math.abs(was.top - now.top) < NEAR_PX) {
                next.set(placeOf(el), was);
            } else {
                next.set(placeOf(el), now);
                if (same) now.read = was.read;
                count();
            }
        }
        seen = next;
        lookAgain();
    }
    // what stood there for less than a frame nobody saw: a card that is built anew and filled at once has not changed
    const lookSoon = () => { if (!due) due = requestAnimationFrame(() => look()); };
    const afresh = () => { seen = new Map(); look(); };
    const stood = (key, time, by = 'since') => { const it = seen.get(key); return !!it && time - it[by] >= STILL_MS; };

    /** Whether what the page says lies on it. A press goes through that, for a stop there counts at once; what gives waits until it is in sight again. */
    const lain = (el) => { const a = said.getBoundingClientRect(), b = el.getBoundingClientRect(); return !!said.textContent && a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top; };
    /** Whether its middle can be seen: not scrolled away, nor under the panel's head or foot, nor under what the page says. */
    const inSight = (el) => { const { left, top, width, height } = el.getBoundingClientRect(), at = document.elementFromPoint(left + width / 2, top + height / 2); return !!at && worked(at) === el && !lain(el); };

    let atPlot = null;           // {key, left, top}: the button at a plot that what is said stands at, and where that was
    const overStop = () => [...root.querySelectorAll(CONTROL)].some((el) => takesAway(el) && el.getClientRects().length && lain(el));
    const stands = ({ key, left, top }) => { const box = standing(key)?.getBoundingClientRect(); return !!box && Math.abs(box.left - left) < NEAR_PX && Math.abs(box.top - top) < NEAR_PX; };
    const clear = (ms) => { clearTimeout(hide); hide = setTimeout(() => { said.textContent = ''; look(); }, ms); };
    /** `stays`: the card is as the user read it, so the line may lie on it, and the page scrolls nothing for it: who brings the button to its place before each press would never meet it standing.
     * Nor does it for the list of agents: the stops of the others would move. There the line stands above what was pressed, or above the question it answers.
     * Nor for one plot of a drawing, whose card holds several: it stands at that plot's buttons, or a second press at the same place would be for another plot. */
    function tell(el, words, stays = false) {
        const lay = lain(el);
        atPlot = null;
        said.textContent = words;
        const plot = el.closest('.agents-drawn-plot') && el.parentElement;
        const about = plot || cardOf(el) || questionOf(el) || el.closest('.form-check') || el, still = stays || !!plot || !cardOf(el);
        const { width, height } = said.getBoundingClientRect(), under = () => about.getBoundingClientRect().bottom + 2;
        const missing = under() + height + 4 - Math.min(innerHeight, root.querySelector('.agents-below').getBoundingClientRect().top);
        // under the card, never over what it asks, for that is to be read now; the panel's lower padding, above its foot, leaves room for it under the last one
        if (missing > 0 && !still) { root.scrollTop += missing; look(); }      // every card's time begins anew, and the next press finds the room there
        said.style.left = `${Math.max(4, Math.min(about.getBoundingClientRect().left, innerWidth - width - 4))}px`;
        said.style.top = `${missing > 0 && still ? Math.max(4, (stays ? el : about).getBoundingClientRect().top - height - 4) : under()}px`;
        look();
        const { left, top } = el.getBoundingClientRect();
        atPlot = plot && !overStop() ? { key: placeOf(el), left, top } : null;
        if (!lay || !lain(el)) clear(atPlot ? AT_PLOT_MS : SAID_MS);      // where there is no other place for it, its time runs on, or who presses again and again would keep it there
    }

    const target = (event) => {
        const at = event.target;
        switched = event.type === 'click' && at.type === 'checkbox' ? at : null;
        const el = at.closest && (plain.contains(at) || (host.contains(at) && at.closest('.agents-card'))) ? worked(at) : null;
        return el && !takesAway(el) ? el : null;
    };
    root.addEventListener('pointerdown', (event) => {
        const el = target(event);
        look();
        begun = el ? noted(el, event.timeStamp) : { ok: false, at: event.timeStamp };      // what it went down on may give something by the time it comes up
        pointers.set(event.pointerId, begun);
    }, true);
    // two fingers: a click is the end of the press whose finger went up, not of the one that went down last
    addEventListener('pointerup', (event) => {
        if (pointers.has(event.pointerId)) begun = pointers.get(event.pointerId);
        pointers.delete(event.pointerId);
    }, true);
    addEventListener('pointercancel', (event) => { pointers.delete(event.pointerId); }, true);
    root.addEventListener('click', (event) => {
        const el = target(event);
        if (el) judge(event, el);
        switched = null;
    }, true);
    function judge(event, el) {
        look();
        const key = placeOf(el);
        // a screen reader presses without a pointer or a key: its press begins and ends here
        const start = event.detail ? begun : acting || [...keys.values()].at(-1);
        if (!event.detail) acting = null;
        const ok = !held && !lain(el) && (start ? start.ok && start.key === key && start.time === seen.get(key)?.[start.by] : stood(key, event.timeStamp));
        if (ok) { if (atPlot) clear(0); return; }      // the user goes on
        event.preventDefault();
        event.stopPropagation();
        if (!event.detail && (held || start?.again)) return;      // the first press of a held key has said it
        if (start?.unseen) {
            bring(el);
            look();
            focus = { key, since: performance.now() };
            count();             // its time begins now: who scrolls on with the space bar presses it several times
        }
        const at = start ? start.at : event.timeStamp, moved = stood(key, at, 'read');      // as it was when the press began
        const unseen = start?.unseen || start?.lain || lain(el) || (seen.get(key)?.freed && !stood(key, at));
        tell(el, unseen ? OUT_OF_SIGHT : moved ? MOVED_TOO_SOON : cardOf(el) ? CARD_TOO_SOON : ROW_TOO_SOON, moved || unseen);
        if (start?.unseen) hidden = inSight(el) ? '' : key;
    }
    // What gives gets no click made here: where its button went under the press, the user is told.
    // What takes something from an agent never waits, and no drawing takes its press: where the browser gives no click, for the button was built
    // anew, taken out and put back, or slid away meanwhile, the one at the same place gets it: the same agent's or card's, with the same key, wherever it
    // stands now, if it still takes away. The user slid off, and means no, where the press ends outside the box the button had as it went down.
    const stops = new Map();     // pointer id, or ' ' for the space bar -> {el, key, box, gives}: the stop its press went down on, or what gives, with what it said then, and where that stood
    let ended = null;            // {key, at, ok, done}: the last such press that ended, whether it counts, and whether a click was made for it here
    const stopOf = (at) => { const el = at && at.closest && root.contains(at) ? worked(at) : null; return el && !el.disabled && takesAway(el) ? el : null; };
    const givesOf = (at) => { const el = at && at.closest && (host.contains(at) || plain.contains(at)) ? worked(at) : null; return el && !el.disabled && !takesAway(el) ? el : null; };
    function stopBegins(id, at) {
        const stop = stopOf(at), el = stop || givesOf(at);
        if (el) stops.set(id, { el, key: placeOf(el), box: (at.closest('label') || el).getBoundingClientRect(), gives: stop ? null : wordsOf(el) }); else stops.delete(id);
    }
    /** The control that stands at the place `key` now. */
    const standing = (key) => [...root.querySelectorAll(CONTROL)].find((it) => it.getClientRects().length && placeOf(it) === key);
    function notCounted(key, at, gives = null) {
        const near = standing(key), about = near || (at && root.contains(at) ? at : null);
        if (!about) return;
        const stop = !!near && takesAway(near), same = gives === null ? stop : !!near && !stop && wordsOf(near) === gives;
        tell(about, same ? NOT_STOPPED : CHANGED_UNDER, same && !!cardOf(near));      // a stop keeps its place, for it is pressed again
        atPlot = null;
        clear(SAID_MS);      // its full time in any case, whatever moves: who misses it takes the agent for stopped
    }
    function stopEnds(id, at, { clientX: x, clientY: y } = {}) {
        const press = stops.get(id);
        stops.delete(id);
        if (!press) return;
        const under = stopOf(at), { left, right, top, bottom } = press.box;
        const stayed = id === ' ' ? !root.contains(press.el) : x >= left && x <= right && y >= top && y <= bottom;      // a key's focus goes with its button
        if (press.gives !== null) {
            if (!stayed || root.contains(press.el)) return;
            ended = { key: press.key, at: performance.now(), ok: false, done: false };      // a finger's click would still come to what lies there now: what is said holds
            notCounted(press.key, at, press.gives);
            return;
        }
        const el = under && placeOf(under) === press.key ? under : stayed ? stopOf(standing(press.key)) : null;
        const end = ended = { key: press.key, at: performance.now(), ok: !!el, done: false };
        if (!el) {
            if (root.contains(press.el) && !stayed) return;
            notCounted(press.key, at);
            return;
        }
        let own = false;
        const heard = () => { own = true; };
        el.addEventListener('click', heard, true);
        setTimeout(() => {           // a mouse's or a key's own click has come by now
            el.removeEventListener('click', heard, true);
            if (own) return;
            const it = root.contains(el) ? el : standing(press.key);      // drawn anew once more since
            if (!it || it.disabled || !takesAway(it)) { notCounted(press.key, at); return; }
            end.done = true;
            it.click();
        }, 0);
    }
    for (const type of ['pointerdown', 'keydown']) addEventListener(type, () => { ended = null; }, true);      // a new press, wherever it is
    root.addEventListener('pointerdown', (event) => { if (event.button === 0) stopBegins(event.pointerId, event.target); }, true);
    addEventListener('pointerup', (event) => stopEnds(event.pointerId, document.elementFromPoint(event.clientX, event.clientY), event), true);
    addEventListener('pointercancel', (event) => { stops.delete(event.pointerId); }, true);
    root.addEventListener('keydown', (event) => { if (nameOf(event) === ' ' && !event.repeat) stopBegins(' ', event.target); }, true);
    addEventListener('keyup', (event) => { if (nameOf(event) === ' ') stopEnds(' ', document.activeElement); }, true);
    addEventListener('blur', (event) => { if (event.target === window) stops.clear(); }, true);
    addEventListener('click', (event) => {
        // the browser's own click for that press: a finger's goes to what lies there now, which may be another agent's, and may come after the one made here
        if (!event.isTrusted || !ended) return;
        const { key, at, ok, done } = ended, on = event.target.closest && root.contains(event.target) ? worked(event.target) : null;
        ended = null;
        if (performance.now() - at > (event.detail ? LATE_MS : MOMENT_MS) || (ok && !done && on && placeOf(on) === key)) return;
        event.preventDefault();
        event.stopPropagation();
    }, true);
    // a press for a stop that the panel's lower end came over in the same moment meets that instead: it is told, for a user who hears nothing takes the agent
    // for stopped. Which stop was meant is not guessed, and a button of what came does nothing for it, a stop neither.
    let cover = null, lost = null;            // {from, to, since}: where the lower end came last; the press that met it so, until its click or, where none comes, for a while after its end
    const fresh = (time) => !!cover && time - cover.since < STILL_MS;
    root.addEventListener(COVERED, ({ detail: { from, to } }) => {
        const now = cover = { from, to: fresh(performance.now()) ? Math.max(to, cover.to) : to, since: Infinity };
        requestAnimationFrame(() => requestAnimationFrame(() => { now.since = performance.now(); }));
    });
    root.addEventListener('pointerdown', ({ target: at, clientX: x, clientY: y, button, pointerId, timeStamp }) => {
        lost = null;
        const below = at.closest('.agents-below');
        if (!below || button !== 0 || !fresh(timeStamp) || y < cover.from || y >= cover.to) return;
        if (!document.elementsFromPoint(x, y).some((el) => !below.contains(el) && stopOf(el))) return;
        lost = {};
        stops.delete(pointerId);      // else a click is made for it as it ends (stopEnds)
        atPlot = null;
        said.textContent = CAME_OVER;
        const { width, height } = said.getBoundingClientRect(), { left, top } = below.getBoundingClientRect();
        said.style.left = `${Math.max(4, Math.min(left + 16, innerWidth - width - 4))}px`;
        said.style.top = `${Math.max(4, top - height - 4)}px`;      // above what came, which is to be read too; it takes no press
        look();
        clear(LOST_MS);
    }, true);
    for (const type of ['pointerup', 'pointercancel']) {
        addEventListener(type, () => { const press = lost; if (press) setTimeout(() => { if (lost === press) lost = null; }, LATE_MS); }, true);
    }
    root.addEventListener('click', (event) => {
        if (!lost || !event.detail) return;      // a key's own press counts
        lost = null;
        event.preventDefault();
        event.stopPropagation();
    }, true);
    // a key that is held down presses again and again: only its first press is the user's
    let held = '';               // Space or Enter, while it repeats: no other key presses anything
    const keys = new Map();      // Space or Enter, while it is down -> its press: only its own end takes it away, whatever else ends or loses the focus meanwhile
    /** The space bar gives another character with some keys held, and presses all the same. */
    const nameOf = (event) => (event.code === 'Space' ? ' ' : event.key);
    /** The press of the key that just pressed or came up, until its click: one with no pointer is its doing. With none, and no key down, it is a screen reader's. */
    let acting = null;
    const acts = (key) => {
        const press = acting = { ok: false, ...keys.get(key) };      // one whose beginning nobody saw does not count
        setTimeout(() => { if (acting === press) acting = null; }, MOMENT_MS);
    };
    const noted = (el, time, by = 'since') => { const key = el && placeOf(el); return { key, by, at: time, time: seen.get(key)?.[by], ok: !!el && !lain(el) && stood(key, time, by), lain: !!el && lain(el) }; };
    const focusedKey = () => { const el = document.activeElement, on = el && root.contains(el) && worked(el); return on ? placeOf(on) : ''; };
    addEventListener('focusin', (event) => { const key = focusedKey(); if (key !== focus.key) { focus = { key, since: event.timeStamp }; count(); } }, true);
    addEventListener('focusout', lookSoon, true);
    root.addEventListener('keydown', (event) => {
        const { repeat } = event, key = nameOf(event);
        held = repeat && (key === ' ' || key === 'Enter') ? key : '';
        // what counts at once is outside this guard, but there too a key that is held is one press
        if (held && key === 'Enter' && event.target.closest('[data-stops]')) event.preventDefault();
        if (key !== ' ' && key !== 'Enter') return;
        if (!repeat) {
            look();
            const el = target(event), rests = el && focus.key === placeOf(el) && event.timeStamp - focus.since >= STILL_MS;
            const press = noted(el, event.timeStamp, rests ? 'read' : 'since');
            if (el && !inSight(el) && hidden !== press.key) Object.assign(press, { ok: false, unseen: true });
            hidden = '';
            keys.set(key, press);
        } else if (key === 'Enter') keys.set(key, { ok: false, again: true });
        if (key === 'Enter') acts(key);
    }, true);
    // Enter presses as it goes down, in an event of its own after that; Space as it comes up
    addEventListener('keypress', (event) => { if (event.key === 'Enter') acts('Enter'); }, true);
    addEventListener('keyup', (event) => {
        const key = nameOf(event);
        if (held === key) held = '';
        if (key === ' ') acts(' ');
        keys.delete(key);
        if (key === 'Meta') { held = ''; keys.clear(); }      // a Mac tells of no key that was let go while Cmd was down
    }, true);
    addEventListener('blur', (event) => {
        for (const press of keys.values()) press.ok = false;
        if (event.target !== window) return;
        held = '';
        keys.clear();            // their ends are told elsewhere; should one come here after all, nobody saw it begin
    }, true);
    document.addEventListener('visibilitychange', afresh);      // nobody read what came while the tab was hidden
    document.addEventListener('hidden.bs.modal', afresh);       // or while a dialog lay over it
    root.addEventListener('scroll', look, { passive: true, capture: true });      // what scrolls within it too
    root.addEventListener(UNCOVERED, ({ detail: { from, to } }) => {
        const freed = controls(host, plain).filter((el) => { const { top, bottom } = el.getBoundingClientRect(); const middle = (top + bottom) / 2; return middle >= from && middle < to; }).map(placeOf);      // as in inSight()
        for (const key of freed) seen.delete(key);
        look();
        for (const key of freed) if (seen.has(key)) seen.get(key).freed = true;
    });
    root.addEventListener(SHOWN, (event) => { seen.delete(placeOf(event.target)); look(); });
    addEventListener('resize', lookSoon);
    const heard = (changes) => { if (changes.some((c) => c.target !== said && c.target.parentNode !== said)) lookSoon(); }, changed = new MutationObserver(heard);
    changed.observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'open', 'class', 'style'] });      // enum-scan-ok: the HTML attribute, not a word of the contract
    // what was told since the last listener ended is that write: no style of the panel, of what holds the two parts or of the first part is looked at for it; all else is
    root.addEventListener(ROOM, () => heard(changed.takeRecords().filter((c) => c.attributeName !== 'style' || !c.target.contains(host))));
    if (typeof ResizeObserver !== 'undefined') { const sized = new ResizeObserver(lookSoon); for (const part of [...root.children].filter((el) => !el.contains(host)).concat(host, plain)) sized.observe(part); }      // not what holds the two: its empty end goes as the user scrolls
}
