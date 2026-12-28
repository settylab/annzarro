/**
 * What the page is doing for a stop the user pressed, until the server has answered: the word at once in the panel's head, where it moves nothing, with
 * "no answer yet" after a while, and then at its lower end that it is not known whether it came about, and what stops an agent for sure. One line for all stops: api.js begins it for each as it asks the server.
 */
import { afterAwake } from './awake.js';
import { h } from './dom.js';
import { stack } from './proposal-notice.js';

const LATE_MS = 2000;       // chosen: an answer takes some hundredths of a second as a rule
/** A stop's kind -> what the page does, and what is not known without an answer: the server may have done it all the same. */
const WORDS = {
    pause: ['Pausing\u2026', 'the agent is paused'],
    pauseAll: ['Pausing\u2026', 'all your agents are paused'],
    revoke: ['Revoking\u2026', 'the agent is revoked'],
    revokeAll: ['Revoking\u2026', 'all your agents are revoked'],
    revokeVisitors: ['Revoking\u2026', 'the agents of visitors are revoked'],
    lock: ['Locking\u2026', 'this AnnZarro is locked'],
    deny: ['Denying\u2026', 'the request is denied'],
    decline: ['Declining\u2026', 'the request is declined'],
    cancel: ['Canceling\u2026', 'it is canceled'],
    newKey: ['Making a new key\u2026', 'there is a new key and every agent is disconnected'],
    take: ['Taking away\u2026', 'it is taken away'],
    alter: ['Changing\u2026', 'your choice has arrived'],
};
/** Not said of Lock alone: that closes the pages, and an agent goes on reading. A visitor's agent is not the owner's to end where it runs. */
// export-unused-ok: asked by its Node test (agents-stop-told.test.mjs)
export const forSure = (kinds) => (kinds.every((kind) => kind === 'lock') ? '' : kinds.includes('revokeVisitors')
    ? ' To stop them for sure, quit AnnZarro, and look here again after you start it.'
    : ` To stop ${kinds.length === 1 && ['pause', 'revoke'].includes(kinds[0]) ? 'it' : 'an agent'} for sure, quit AnnZarro, and end the agent before you start it again.`);

/**
 * @param {(words: string) => void} [told] - what the line says now, for a page whose panel is shut
 * @param {() => void} [turned] - a stop has no answer for long, or has ended: what else tells of it is drawn anew
 * @param {(paint: () => void) => void} [shown] - has `paint` change the line where it stands
 */
export function createStopLine(told = () => {}, turned = () => {}, shown = (paint) => paint()) {
    const doing = h('span', { class: 'agents-stopping', attrs: { role: 'status' } });
    const notYet = h('div', { class: 'agents-not-yet', attrs: { role: 'alert', hidden: true } });
    const out = new Set();         // the stops without an answer: {kind, late}
    /** One is told by its own words, several by what the page is doing. */
    const say = () => {
        const all = [...out], last = all.at(-1);
        const late = all.filter((it) => it.late).map((it) => it.kind);
        doing.textContent = last ? `${WORDS[last.kind][0]}${late.includes(last.kind) ? ' no answer yet' : ''}` : '';
        const what = late.length === 1 ? WORDS[late[0]][1] : `this has been done: ${[...new Set(late.map((kind) => WORDS[kind][0].slice(0, -1).toLowerCase()))].join(', ')}`;
        const words = late.length ? `AnnZarro has not answered, so it is not known whether ${what}.${forSure(late)}` : '';
        if (notYet.textContent === words) return;      // the same words again are not read out again
        shown(() => { notYet.textContent = words; notYet.hidden = !words; });
        told(words);
    };
    return {
        doing, notYet,
        /** A stop of `kind` is asked of the server; what it returns is called once an answer has come, or none can come any more. */
        begin(kind) {
            const it = { kind, late: false };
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
