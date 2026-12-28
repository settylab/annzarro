/**
 * Where the cards of "Waiting for you" stand while the user looks at them. A card that ends without a press in this page keeps its place and its
 * height, empty, and a new one comes under the last, whoever sends it: so nothing an agent does moves what stands. After two such ends an agent gets
 * no further card but one line, until the user moves on: another part, the panel closed, Show, or Put away. Agents that are not allowed yet count as
 * one, for each new request to connect has another id. What AnnZarro itself says of an agent ("Check that it is yours") is never held back in that line.
 */
import { h, button } from './dom.js';
import { agentName } from './frame.js';

const ENDS = 2;               // empty cards of one agent before its next request is a line
const ANSWERED_MS = 30000;    // contract-value-ok: how long after a press in this page its card may take to go
const OVER = 'This no longer waits for you: the agent took it back, its time ran out, it was answered elsewhere, or it needs no answer any more.';
const APPLIED = 'It was applied by itself, as you allowed.';
/** Who sends a request, where that agent is not allowed yet. */
export const NEWCOMERS = 'new';

export const cardKey = (card) => { const { render, proposal, offer, grant } = card.dataset; return render || proposal || offer || grant; };

/** @param {{now?: () => number}} env */
export function createPlaces({ now = () => Date.now() } = {}) {
    let row = [];                       // {key, who, name, says, over: string|null, height} or {line: who, name}
    const answered = new Map();         // key -> when the user pressed on that card
    const applied = new Set();          // the keys of changes that went through by the user's level: such an end keeps its place only for what stands below it
    const mine = (key) => answered.has(key) && now() - answered.get(key) < ANSWERED_MS;

    const empty = (it) => {
        const card = h('div', { class: 'agents-card agents-over', attrs: { tabindex: '-1' }, data: { over: it.key } }, h('div', { class: 'small text-muted' }, it.name ? agentName(it.name) : null, it.name && [OVER, APPLIED].includes(it.over) ? h('br') : null, it.over));
        card.style.height = `${it.height}px`;
        return card;
    };
    const line = (it, held, show) => {
        const n = held.filter((key) => key.who === it.line).length;
        const words = it.line !== NEWCOMERS ? [agentName(it.name), n ? ' asks again.' : ' asked again.'] : [n > 1 ? `${n} agents ask to connect.` : n ? 'Another agent asks to connect.' : 'Another agent asked to connect.'];
        return h('div', { class: 'agents-asks-again', data: { again: it.line } }, h('span', { class: 'agents-asks-again-words small' }, ...words), button('Show', show, { focusKey: `show-${it.line}` }));
    };

    return {
        /** The user pressed on the card of `key`, or allowed what applied it: its going moves nobody by surprise. */
        answered: (key) => answered.set(key, now()),
        /** The user's level lets this change through, without a press; `is` false: it did not go through after all, so its card waits like any other. */
        applied(key, is = true) {
            if (is) { applied.add(key); return; }
            applied.delete(key);
            for (const it of row) if (it.key === key && it.over === APPLIED) it.over = OVER;
        },
        /** The user pauses or revokes this agent, or all, here: what that ends goes at once and is told in a line of its own (ended.js). */
        stopped(about) { for (const it of row) if (it.key && (about === 'all' || it.who === about)) answered.set(it.key, now()); },
        /** The user moved on: the cards may stand in their own order again. */
        clear() { row = []; },
        get kept() { return row.some((it) => it.line || it.over); },
        holds: (key) => row.some((it) => it.key === key && it.over),
        /**
         * The nodes to show for `cards`. `seen`: the user has them before their eyes; `senderOf(key)`: {who, name, says: AnnZarro says it of that agent, which asks nothing}; `why(key)`: what ended it, where the
         * page knows; `heightOf(key)`: of the card that stands there now; `show`: the press that moves on.
         */
        arrange(cards, { seen, senderOf, why, heightOf, show }) {
            if (!seen) { row = []; return cards; }
            const now_ = new Map(cards.map((card) => [cardKey(card), card]));
            row = row.filter((it) => it.line || it.over || now_.has(it.key) || !mine(it.key));
            const below = (it) => row.slice(row.indexOf(it) + 1).some((other) => other.line || now_.has(other.key));
            row = row.filter((it) => it.line || it.over || now_.has(it.key) || !applied.has(it.key) || below(it));
            for (const it of row) if (!it.line && !it.over && !now_.has(it.key)) Object.assign(it, { over: applied.has(it.key) ? APPLIED : why(it.key) || OVER, height: heightOf(it.key) });
            const held = [];
            for (const key of now_.keys()) {
                const at = row.find((it) => it.key === key);
                if (at) { at.over = null; continue; }
                const { who, name, says } = senderOf(key);
                const asks = row.some((it) => it.line === who);
                if (!says && (asks || row.filter((it) => it.over && !it.says && !applied.has(it.key) && it.who === who).length >= ENDS)) {
                    held.push({ key, who });
                    if (!asks) row.push({ line: who, name });
                } else row.push({ key, who, name, says, over: null });
            }
            return row.map((it) => (it.line ? line(it, held, show) : it.over ? empty(it) : now_.get(it.key)));
        },
    };
}
