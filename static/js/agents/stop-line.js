/**
 * What the page is doing for a stop the user pressed, until the server has answered: the word at once in the panel's head, where it moves nothing, with
 * "no answer yet" after a while, and then at its lower end that it is not known whether it came about, and what stops an agent. One line for all stops: api.js begins it for each as it asks the server.
 */
import { afterAwake } from './awake.js';
import { h } from './dom.js';
import { stack } from './proposal-notice.js';

const LATE_MS = 2000;       // chosen: an answer takes some hundredths of a second as a rule
/** A stop's kind -> what the page does, and what is not known without an answer: the server may have done it all the same. */
// export-unused-ok: asked by its Node test (agents-stop-told.test.mjs)
export const WORDS = {
    pause: ['Pausing\u2026', 'the agent is paused'],
    pauseAll: ['Pausing\u2026', 'all your agents are paused'],
    revoke: ['Revoking\u2026', 'the agent is revoked'],
    revokeAll: ['Revoking\u2026', 'all your agents are revoked'],
    revokeVisitors: ['Revoking\u2026', 'the agents of visitors are revoked'],
    lock: ['Locking\u2026', 'this AnnZarro is locked'],
    deny: ['Denying\u2026', 'the request is denied'],
    decline: ['Declining\u2026', 'the request is declined'],
    cancel: ['Canceling\u2026', 'it is canceled'],
    cancelPairing: ['Canceling\u2026', 'it is canceled'],
    newKey: ['Making a new key\u2026', 'there is a new key and every agent is disconnected'],
    take: ['Taking away\u2026', 'it is taken away'],
    alter: ['Changing\u2026', 'your choice has arrived'],
};
/** The stops of what was never allowed: there is nothing to revoke. */
const NEVER_ALLOWED = ['deny', 'cancelPairing'];

/**
 * What to do where a stop has no answer. Not said of Lock alone: that closes the pages, and an agent goes on reading. A visitor's agent is not the owner's
 * to end where it runs.
 * @param {string[]} all - the kinds of the stops without an answer
 * @param {boolean} own - whether who reads it has started this AnnZarro, and so can quit it
 */
export function whatStops(all, own) {
    const stops = all.filter((kind) => kind !== 'lock'), kinds = stops.filter((kind) => !NEVER_ALLOWED.includes(kind));
    if (!kinds.length) {
        return stops.length ? ` Press ${stops.length === 1 ? 'the same button' : 'them'} again.` : '';
    }
    if (kinds.includes('revokeVisitors')) return ' To stop them, quit AnnZarro, and look here again after you start it.';
    const one = stops.length === 1 && !['pauseAll', 'revokeAll', 'newKey'].includes(kinds[0]);
    const [press, it, can] = one ? [kinds[0] === 'cancel' ? 'Cancel again, or Revoke' : 'Revoke', 'it', 'it can'] : [stops.length === 1 && kinds[0] === 'newKey' ? 'the same button' : 'Revoke all', 'them', 'they can'];
    const again = stops.length === 1 && ['revoke', 'revokeAll', 'newKey'].includes(kinds[0]) ? ' again' : '';
    return ` Press ${press}${again}. If AnnZarro does not answer: end ${one ? 'the agent where it runs' : 'the agents where they run'}, ${own
        ? `and quit AnnZarro. After a new start, revoke ${it}: until then`
        : `or ask whoever runs this AnnZarro. Until you revoke ${it},`} ${can} still ${own ? 'read and draw' : 'do'} what you allowed.`;          // a start ends every level
}

/**
 * @param {(words: string) => void} [told] - what the line says now, for a page whose panel is shut
 * @param {() => void} [turned] - a stop has no answer for long, or has ended: what else tells of it is drawn anew
 * @param {(paint: () => void) => void} [shown] - has `paint` change the line where it stands
 */
export function createStopLine(told = () => {}, turned = () => {}, shown = (paint) => paint()) {
    const doing = h('span', { class: 'agents-stopping', attrs: { role: 'status' } });
    const notYet = h('div', { class: 'agents-not-yet', attrs: { role: 'alert', hidden: true } });
    const out = new Set();         // the stops without an answer: {kind, own, about, late}
    /** One is told by its own words, several by what the page is doing. */
    const say = () => {
        const all = [...out].filter((it, i, every) => !it.about || i === every.findLastIndex((one) => one.about === it.about)), last = all.at(-1);
        const isLate = (it) => it.late || (!!it.about && [...out].some((one) => one.about === it.about && one.late));
        const late = all.filter(isLate).map((it) => it.kind);
        doing.textContent = last ? `${WORDS[last.kind][0]}${all.some((it) => it.late && it.kind === last.kind) ? ' no answer yet' : ''}` : '';
        const what = late.length === 1 ? WORDS[late[0]][1] : `this has been done: ${[...new Set(late.map((kind) => WORDS[kind][0].slice(0, -1).toLowerCase()))].join(', ')}`;
        const words = late.length ? `No answer yet: it is not known whether ${what}.${whatStops(late, all.every((it) => it.own))}` : '';
        if (notYet.textContent === words) return;      // the same words again are not read out again
        shown(() => { notYet.textContent = words; notYet.hidden = !words; });
        told(words);
    };
    return {
        doing, notYet,
        /**
         * A stop of `kind` is asked of the server (`own`: as of whatStops); what it returns is called once an answer has come, or none can come any more.
         * Pressed again for the same thing (`about`) the two are told of as one stop, and what is said of it stands meanwhile.
         */
        begin(kind, own = false, about = null) {
            const it = { kind, own, about, late: false };
            out.add(it);
            const cancel = afterAwake(LATE_MS, () => { it.late = true; say(); turned(); });
            say();
            return () => { cancel(); out.delete(it); say(); turned(); };
        },
    };
}

/**
 * The same words while the panel is shut, in a notice until the answer or until the panel is open. It stands in the agents' stack, which leaves the button
 * free that leads to the stops, and is seen where that hides its others (`data-stranger`, agents.css).
 * @returns {(words?: string) => void} - told what the line says now, or, without words, that the panel was opened or shut
 */
export function createStopNotice({ notify, isOpen }) {
    let said = '', id = null;
    return (words = said) => {
        if (id) document.getElementById(id)?.remove();
        said = words;
        id = words && !isOpen() ? notify('Agents', words, 'warning', 0) : null;
        const notice = id && document.getElementById(id);
        if (!notice) return;
        notice.dataset.stranger = '';
        stack().append(notice);
    };
}
