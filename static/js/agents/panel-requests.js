/**
 * What the panel says of agents that connect by a request code (contract 0.10.0, 6.3 and 6.7): the codes the user pasted, while they wait
 * and when they ended; the line that tells who came; and whose page an agent belongs to. What was dismissed is in `ctx.told`.
 */
import { h, button, clock } from './dom.js';
import { agentName } from './frame.js';
import { fromWords, sameNameAs, otherWords } from './allow-facts.js';
import { askInCard } from '../ui/card-dialog.js';
import { agentCalls, datasetElement } from './dataset-name.js';
import { WAITING, CAME_ALREADY, REQUEST_ENDED, connectedWords, allowedWords, changedWayWords, closedPageWords, otherPageWords, waitsElsewhereWords, moveQuestion } from './connect-words.js';

const endedLine = (request) => `${request.id} ended`;
export const cameLine = (grant) => `${grant.id} ${grant.connected.at}`;

/** The pasted requests that have something to say here: the ones that wait, and the ended ones until they are dismissed. */
function openRequests(state, told) {
    return (state.requests || []).filter((r) => r.ended === null || (REQUEST_ENDED[r.ended] && !told.request.has(endedLine(r))));
}

/** The agents of this page whose coming, or whose change to a way others can read, the user has not answered. */
export function arrivals(state, told) {
    return (state.grants || []).filter((g) => g.status === 'allowed' && g.page === 'here' && g.connected && g.connected.what !== 'allowed' && g.way && !told.agent.has(cameLine(g)));
}

/** How many lines wait for the user's word: the button's badge counts them. */
export const messageCount = (state, told) => arrivals(state, told).length + openRequests(state, told).filter((r) => r.ended !== null).length;

function requestCard(request, ctx) {
    const card = (...parts) => h('div', { class: 'agents-card', attrs: { tabindex: '-1' }, data: { grant: request.id } }, ...parts);
    const code = h('div', { class: 'agents-code small', text: request.request });
    if (request.ended !== null) {
        return card(h('div', { class: 'small', text: REQUEST_ENDED[request.ended] }), code,
            button('Dismiss', () => { ctx.told.request.add(endedLine(request)); ctx.repaint(request.id); }, { focusKey: `dismiss-${request.id}` }));
    }
    if (request.came) {        // the same code once more, from another tab: its agent is in its row
        return card(h('div', { class: 'small', text: CAME_ALREADY }), code, button('Dismiss', () => ctx.act(request.id, (api) => api.deny(request.id)), { focusKey: `dismiss-${request.id}`, attrs: { 'data-stops': '' } }));
    }
    return card(h('div', { class: 'small', text: WAITING }), code,
        h('div', { class: 'small text-muted', text: `Until ${clock(request.expires)}${request.here ? '' : ' \u00b7 pasted in another page of yours'}` }),
        button('Deny', () => ctx.act(request.id, (api) => api.deny(request.id)), { focusKey: `deny-r-${request.id}`, attrs: { 'data-stops': '' } }));
}

/** "Codes you pasted": nothing at all while there is none. */
export function requestsSection(state, ctx) {
    const shown = openRequests(state, ctx.told);
    if (!shown.length) return [];
    return [h('h3', { class: 'agents-heading', text: 'Codes you pasted', attrs: { tabindex: '-1' } }), ...shown.map((r) => requestCard(r, ctx))];
}

const removeButton = (grant, ctx) => button('Remove', () => ctx.act(grant.id, (api) => api.revoke(grant.id)), { kind: 'danger', focusKey: `remove-${grant.id}`, attrs: { 'data-stops': '' } });

/** One card for each agent of this page that came, until the user says that it is theirs or removes it. */
export function arrivalCards(state, ctx, keep = (grant, make) => make()) {
    return arrivals(state, ctx.told).map((grant) => {
        const { what, address } = grant.connected;
        const from = fromWords(address) || 'an address that was not recorded';
        const other = sameNameAs(grant, state.grants);
        const dismiss = () => { ctx.told.agent.add(cameLine(grant)); ctx.repaint(grant.id); };
        const came = what === 'connected';
        const calls = (grant.datasets || []).filter((d) => agentCalls(grant, d));
        return keep(grant, () => h('div', { class: 'agents-card', attrs: { tabindex: '-1' }, data: { grant: grant.id } },
            h('div', { class: 'small', attrs: { role: 'status' } }, ...(came ? connectedWords(grant.name, from, grant.way) : changedWayWords(grant.name, grant.way))),
            other ? h('div', { class: 'small fw-semibold' }, 'You already have an agent named ', agentName(other.name || grant.name), `${otherWords(other)}. This is another one.`) : null,
            ...calls.map((d) => h('div', { class: 'small agents-calls' }, 'The agent calls ', datasetElement(d, ctx.names), ` ${agentCalls(grant, d)}.`)),
            h('div', { class: 'd-flex gap-2 mt-1' }, button(came ? 'Yes' : 'OK', dismiss, { kind: 'primary', focusKey: `came-${grant.id}` }),
                removeButton(grant, ctx))), other && [other, otherWords(other)]);
    });
}

/** One line for each agent of this page that was just allowed by all it is known by: nothing to answer. It stands until a request of it is answered. */
export const allowedLines = (state, ctx) => (state.grants || []).filter((g) => g.status === 'allowed' && g.page === 'here' && g.connected?.what === 'allowed')
    .map((grant) => h('div', { class: 'agents-card', attrs: { tabindex: '-1' }, data: { grant: grant.id } },
        h('div', { class: 'small', attrs: { role: 'status' } }, ...allowedWords(grant.name)), h('div', { class: 'd-flex gap-2 mt-1' }, removeButton(grant, ctx))));

/** The agents that belong to another page than this one, or to none that is open. */
export const elsewhere = (state) => (state.grants || []).filter((g) => g.status === 'allowed' && g.page !== undefined && g.page !== 'here');

/** Where the agent's page is, if it is not this one, with the press that moves the agent here. `waits`: said of what it asks, under "For you". */
export function pageLine(grant, ctx, card, waits = false) {
    if (grant.page === undefined || grant.page === 'here') return null;
    const other = grant.page === 'open';
    const words = waits ? waitsElsewhereWords(grant.name, grant.page) : other ? otherPageWords(grant.name) : closedPageWords(grant.name);
    const press = button(other ? 'Move here' : 'Use here', async () => {
        if (other && !(await askInCard(card, moveQuestion(grant.name), 'Move'))) return;
        await ctx.usePage(grant);
    }, { focusKey: `page-${waits ? 'w-' : ''}${grant.id}` });
    return h('div', { class: 'small agents-page-line' }, ...words, ' ', press);
}

/** One line under "For you" for each of them. */
export const elsewhereLines = (state, ctx) => elsewhere(state).map((grant) => {
    const box = h('div', { class: 'agents-elsewhere mb-2', attrs: { tabindex: '-1' }, data: { grant: grant.id } });
    box.append(pageLine(grant, ctx, box, true));
    return box;
});
