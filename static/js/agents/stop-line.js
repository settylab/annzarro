/**
 * What the page is doing for a stop the user pressed, until the server has answered: the word at once in the panel's head, where it moves nothing, and after
 * a while that it is not known whether it came about, and what stops an agent for sure. One line for all stops: api.js begins it for each as it asks the server.
 */
import { h } from './dom.js';

const LATE_MS = 2000;       // chosen: an answer takes some hundredths of a second as a rule
/** A stop's kind -> what the page does, and what is not known without an answer: the server may have done it all the same. */
const WORDS = {
    pause: ['Pausing\u2026', 'the agent is paused'],
    pauseAll: ['Pausing\u2026', 'all agents are paused'],
    revoke: ['Revoking\u2026', 'the agent is revoked'],
    revokeAll: ['Revoking\u2026', 'all agents are revoked'],
    revokeVisitors: ['Revoking\u2026', 'the agents of visitors are revoked'],
    lock: ['Locking\u2026', 'this AnnZarro is locked'],
    deny: ['Denying\u2026', 'the request is denied'],
    decline: ['Declining\u2026', 'the request is declined'],
    cancel: ['Cancelling\u2026', 'it is cancelled'],
    take: ['Taking away\u2026', 'it is taken away'],
    alter: ['Changing\u2026', 'your choice has arrived'],
};
const ONE_AGENT = ['pause', 'revoke'];
/** Not said of Lock alone: that closes the pages, and an agent goes on reading. */
const forSure = (kinds) => (kinds.every((kind) => kind === 'lock') ? '' : ` To stop ${kinds.every((kind) => ONE_AGENT.includes(kind)) ? 'it' : 'an agent'} for sure, end the agent itself or quit AnnZarro.`);

export function createStopLine() {
    const doing = h('span', { class: 'agents-stopping small', attrs: { role: 'status' } });
    const notYet = h('div', { class: 'agents-not-yet', attrs: { role: 'alert', hidden: true } });
    const out = new Set();         // the stops without an answer: {kind, late}
    /** One is told by its own words, several by what the page is doing. */
    const say = () => {
        const all = [...out], last = all.at(-1);
        doing.textContent = last ? WORDS[last.kind][0] : '';
        const late = [...new Set(all.filter((it) => it.late).map((it) => it.kind))];
        const what = late.length === 1 ? WORDS[late[0]][1] : `this has been done: ${[...new Set(late.map((kind) => WORDS[kind][0].slice(0, -1).toLowerCase()))].join(', ')}`;
        const words = late.length ? `AnnZarro has not answered, so it is not known whether ${what}.${forSure(late)}` : '';
        if (notYet.textContent !== words) notYet.textContent = words;       // the same words again are not read out again
        notYet.hidden = !words;
    };
    return {
        doing, notYet,
        /** A stop of `kind` is asked of the server; what it returns is called once an answer has come, or none can come any more. */
        begin(kind) {
            const it = { kind, late: false };
            out.add(it);
            const timer = setTimeout(() => { it.late = true; say(); }, LATE_MS);
            say();
            return () => { clearTimeout(timer); out.delete(it); say(); };
        },
    };
}
