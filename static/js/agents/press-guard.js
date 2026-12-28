/**
 * A press counts for the card the user saw. An agent can take a request back and make another at any moment, so a new card can come to stand under
 * the finger, or one can move there. A button of a card therefore counts only a press that begins STILL_MS after the button came to its place, with
 * the words its card has now. Until then a press does nothing, and the page says why. The user's own scrolling moves no button in this sense, nor does a
 * card that is only drawn again. A button that refuses an agent or takes something from it (`data-stops`) counts at once:
 * it gives nothing, and the agent can ask again.
 */
import { h } from './dom.js';

/** Longer than a press that was already on its way (about 400 ms at most when it was tried), shorter than reading a card. */
export const STILL_MS = 600;      // contract-value-ok: how long a card stands before a press counts, in the page alone
const NEAR_PX = 4;            // a line that is laid out anew by a pixel is not a move
const SAID_MS = 2500;
const TOO_SOON = 'This card has just changed. Read it, then press again.';

const cardOf = (el) => el.closest('.agents-card');
const controls = (host) => [...host.querySelectorAll('.agents-card button, .agents-card input')].filter((el) => !('stops' in el.dataset));
/** What a card asks. Its small grey lines (a time, an address) can change by themselves, and are no other question. */
const wordsOf = (el) => {
    const text = (node) => [...node.childNodes].map((n) => (n.nodeType === Node.TEXT_NODE ? n.data : n.classList && !n.classList.contains('text-muted') ? text(n) : '')).join('');
    return text(cardOf(el));
};
/** The control a press on `el` works: a label works its box. */
const worked = (el) => { const label = el.closest('label'); return (label && label.control) || el.closest('button, input'); };
const idOf = (card) => { const { render, proposal, offer, grant, drawn } = card.dataset; return [render, proposal, offer, grant, drawn].join('|'); };
const keyOf = (el) => `${idOf(cardOf(el))}|${el.dataset.focusKey || el.id || el.textContent}`;

/** Watch the cards of `host`, which `root` scrolls. */
export function guardPresses(root, host) {
    if (typeof MutationObserver === 'undefined') return;         // Node tests: nothing is laid out there
    let seen = new Map();        // control -> {words, left, top, at, since}
    let begun = null;            // the press that is on: {el's key, since: the time of its button then, ok}
    const said = h('div', { class: 'agents-too-soon', attrs: { role: 'status' } });
    let hide = 0;
    root.append(said);

    let due = 0;
    /**
     * Where every button stands now. `scrolled`: the user moved them all, so only a move within the content counts. A button that is off or not there
     * while its card is being filled again keeps what was known of it, and is held against that when it is back.
     */
    function look(scrolled = false) {
        cancelAnimationFrame(due);
        due = 0;
        const next = new Map(), cards = new Set([...host.querySelectorAll('.agents-card')].filter((card) => card.getClientRects().length).map(idOf));
        for (const [key, was] of seen) if (cards.has(was.card)) next.set(key, was);
        for (const el of controls(host)) {
            const box = el.getBoundingClientRect();
            if (!box.width || el.disabled) continue;             // in a part that is not shown: its time begins when it is
            const now = { card: idOf(cardOf(el)), words: wordsOf(el), left: box.left, top: box.top, at: box.top + root.scrollTop, since: Infinity };
            const was = seen.get(keyOf(el));
            const stays = was && was.words === now.words && Math.abs(was.left - now.left) < NEAR_PX && Math.abs(was.at - now.at) < NEAR_PX
                && (scrolled || Math.abs(was.top - now.top) < NEAR_PX);
            // small moves add up: it is held against the place where its time began
            if (stays) {
                if (scrolled) was.top = now.top;
                next.set(keyOf(el), was);
            } else {
                next.set(keyOf(el), now);
                requestAnimationFrame(() => { now.since = performance.now(); });       // from when it can be seen, however long the page was busy
            }
        }
        seen = next;
    }
    // what stood there for less than a frame nobody saw: a card that is built anew and filled at once has not changed
    /** At a press: its scrolling may have come in the same moment, before the page is told of it (a screen reader, a tool). It is told from a move by what else changed. */
    const lookNow = () => look(!due);
    const lookSoon = () => { if (!due) due = requestAnimationFrame(() => look()); };
    const afresh = () => { seen = new Map(); look(); };
    const stood = (key, time) => { const it = seen.get(key); return !!it && time - it.since >= STILL_MS; };

    function tell(el) {
        said.textContent = TOO_SOON;
        const { width, height } = said.getBoundingClientRect(), under = () => cardOf(el).getBoundingClientRect().bottom + 2;
        const missing = under() + height + 4 - Math.min(innerHeight, root.querySelector('.agents-below').getBoundingClientRect().top);
        // under the card, never over what it asks, for that is to be read now; the panel's lower padding, above its foot, leaves room for it under the last one
        if (missing > 0) { root.scrollTop += missing; look(); }      // that was not the user's scrolling: every card's time begins anew
        said.style.left = `${Math.max(4, Math.min(cardOf(el).getBoundingClientRect().left, innerWidth - width - 4))}px`;
        said.style.top = `${under()}px`;
        clearTimeout(hide);
        hide = setTimeout(() => { said.textContent = ''; }, SAID_MS);
    }

    const target = (event) => { const el = event.target.closest && event.target.closest('.agents-card') && host.contains(event.target) ? worked(event.target) : null; return el && cardOf(el) && !('stops' in el.dataset) ? el : null; };
    root.addEventListener('pointerdown', (event) => {
        const el = target(event);
        lookNow();
        begun = el ? noted(el, event.timeStamp) : null;
    }, true);
    root.addEventListener('click', (event) => {
        const el = target(event);
        if (!el) return;
        lookNow();
        const key = keyOf(el);
        // a screen reader presses without a pointer or a key: its press begins and ends here
        const start = event.detail ? begun : keyed;
        const ok = start ? !held && start.ok && start.key === key && start.since === seen.get(key)?.since : !held && stood(key, event.timeStamp);
        if (ok) return;
        event.preventDefault();
        event.stopPropagation();
        if (event.detail || !held) tell(el);      // the first press of a held key has said it
    }, true);
    // a key that is held down presses again and again: only its first press is the user's
    let held = false;
    let keyed = null;            // the press of a key that is on: Space presses a button when it comes up, and must begin on it as a finger does
    const noted = (el, time) => { const key = el && keyOf(el); return { key, since: seen.get(key)?.since, ok: !!el && stood(key, time) }; };
    root.addEventListener('keydown', (event) => {
        held = event.repeat;
        // what counts at once is outside this guard, but there too a key that is held is one press
        if (held && event.key === 'Enter' && event.target.closest('[data-stops]')) event.preventDefault();
        if (held || (event.key !== ' ' && event.key !== 'Enter')) return;
        lookNow();
        keyed = noted(target(event), event.timeStamp);
    }, true);
    for (const type of ['keyup', 'blur']) addEventListener(type, () => { held = false; setTimeout(() => { keyed = null; }, 0); }, true);      // its click comes right after
    document.addEventListener('visibilitychange', afresh);      // nobody read what came while the tab was hidden
    document.addEventListener('hidden.bs.modal', afresh);       // or while a dialog lay over it
    root.addEventListener('scroll', lookNow, { passive: true });      // with a change that is still to be looked at, the scrolling may be its doing
    addEventListener('resize', lookSoon);
    new MutationObserver((changes) => { if (changes.some((c) => c.target !== said && c.target.parentNode !== said)) lookSoon(); })
        .observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'open', 'class', 'style'] });      // enum-scan-ok: the HTML attribute, not a word of the contract
    if (typeof ResizeObserver !== 'undefined') { const sized = new ResizeObserver(lookSoon); for (const part of root.children) sized.observe(part); sized.observe(host); }
}
