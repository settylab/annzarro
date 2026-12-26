/**
 * What a level above Ask does in the page that holds it (M3 contract 8.2). A proposal that arrives is applied without a press only when
 * the server says this page holds a level that covers it, the tab is visible, the dataset is the proposal's, nothing is asking the user
 * something and the page is idle; one at a time; otherwise it waits as a card. The server decides again at the accept, and nothing is
 * applied before its yes (`acceptProposal`, the function behind the Accept button). Each change is announced at once with Undo; three
 * Undos within an hour set that agent back to Ask.
 */
import { h, button, quoted, theAgent, framedBlock } from './dom.js';
import { openDialog } from './modal.js';
import { isOfOpen } from './open-dataset.js';
import { enums, limits, ms } from './contract.js';
import { named } from './enum-names.js';

const LEVEL = named(enums.levels);
const MODE = named(enums.proposalModes);
// the outcome of an apply is the phase the page settled the proposal in (proposal-apply.js)
const PHASE = named(enums.proposalPhases);

const ACTING_MS = 3000;
/** How often the page looks whether a view on its way has come (chosen). */
const WAIT_MS = 250;
/** How many changes the notice names before "and N more" (chosen); Review has them all. */
const NAMED = 3;      // contract-value-ok: a length of the notice, not the number of Undos

/** What the page itself found changed, in an element of its own: never a sentence beside the agent's words. `null`: the comparison failed. */
function foundBlock(lines, most = Infinity) {
    if (!lines) return h('p', { class: 'agents-found small mb-1', text: 'AnnZarro could not list what changed.' });
    if (!lines.length) return h('p', { class: 'agents-found small mb-1', text: 'AnnZarro found nothing changed.' });
    const more = lines.length > most ? [h('li', { text: `and ${lines.length - most} more` })] : [];
    return h('div', { class: 'agents-found small' }, h('strong', { text: 'What AnnZarro found changed' }),
        h('ul', { class: 'mb-1 ps-3' }, ...lines.slice(0, most).map((text) => h('li', { text })), ...more));
}
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const UNDO_WINDOW_MS = ms('undoWindowS');
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const UNDOS = limits.undosMax;

/**
 * @param {object} env - {api, page, holder, gate (draw-gate.js createIdleGate), watch (view-watch.js), state(), host() (app/proposal-host.js), accept (proposal,
 *   opts), visible(), blocked(), changed(), now, setTimer}
 */
export function createAutoApply(env) {
    const { api, page, holder, gate, watch: seen, state, host, accept } = env;
    const now = env.now || Date.now;
    const setTimer = env.setTimer || ((fn, ms) => globalThis.setTimeout(fn, ms));
    const changes = [];             // {grant, position, stood, after, ids, undone}: what was applied unasked, and the view before and after it
    const undos = new Map();        // grant id -> times of the user's Undos
    let chain = Promise.resolve();
    let acting = null;
    let applying = null;            // the look before the change being applied now
    let watching = false;

    /** Whether this page may apply `proposal` without asking, as far as the page can tell. */
    function mayTry(proposal) {
        const seen = state();
        const grant = seen && (seen.grants || []).find((g) => g.id === proposal.grant);
        if (!grant || grant.paused || seen.paused || grant.level_page !== page || !holder.holds(grant.id)) return false;
        if (!(grant.level === LEVEL.change || (grant.level === LEVEL.add && proposal.mode === MODE.add))) return false;
        const open = host() && host().dataset();
        return env.visible() && !env.blocked() && isOfOpen(proposal, open);
    }
    const pending = (proposal) => ((state() && state().proposals) || []).some((p) => p.id === proposal.id);

    function undone(change) {
        change.undone = true;
        const at = [...(undos.get(change.grant) || []), now()].filter((t) => now() - t < UNDO_WINDOW_MS);
        undos.set(change.grant, at);
        if (at.length < UNDOS) return;
        undos.delete(change.grant);
        holder.choose(change.grant, LEVEL.ask).then(() => env.changed()).catch((error) => console.warn('The level was not lowered:', error));
        host().notify('Agents', `The agent ${quoted(change.name)} asks again: you undid its last ${UNDOS} changes.`, 'info');
    }

    /** A Back, the Undo button or the notice's Undo: an entry an agent wrote is no longer on screen. */
    function watch() {
        if (watching) return;
        watching = true;
        host().onStep(() => {
            for (const change of changes) if (!change.undone && change.position && host().position() < change.position) undone(change);
        });
    }

    async function undo(change) {
        if (change.undone) return;
        if (change.ids) {
            host().removePanels(change.ids);
            undone(change);
        } else if (host().position() >= change.position) {
            await host().back(change.position, null);
        }
    }

    async function review(proposal, lines) {
        let got;
        try { got = await api.proposal(proposal.id); } catch { host().notify('Agents', 'This proposal is no longer kept.', 'info'); return; }
        const dialog = openDialog({
            title: `Proposal from ${theAgent(got.agent)}`,
            body: [h('p', { class: 'small', text: 'It was applied without asking.' }), framedBlock(`${got.description}\n\nWhy: ${got.reason}`, got.agent), ...(lines === undefined ? [] : [foundBlock(lines)])],
            footer: [],
        });
        dialog.el.querySelector('.modal-footer').append(button('Close', () => dialog.hide()));
        dialog.show();
    }

    function tell(proposal, change, lines) {
        const message = proposal.mode === MODE.add
            ? `The agent ${quoted(proposal.agent)} added ${change.ids.length} panel${change.ids.length === 1 ? '' : 's'}, closed.`
            : `The agent ${quoted(proposal.agent)} changed this view: ${quoted(proposal.description, 80)}`;
        const choices = [...(change.position || change.ids ? [{ key: 'undo', label: 'Undo', primary: true }] : []), { key: 'review', label: 'Review' }];
        // no focus: a change nobody pressed for must not put the next Enter on its Undo
        host().ask('Agents', message, choices, { type: 'info', focus: '', detail: lines === undefined ? null : foundBlock(lines, NAMED) })
            .then((choice) => (choice === 'undo' ? undo(change) : choice === 'review' ? review(proposal, lines) : null))
            .catch((error) => console.warn('The notice of a change was not answered:', error));
    }

    /**
     * Whether the view is still the one `proposal` came to (`came`: the view then, and how many changes were made unasked by then), but for
     * what its own agent changed unasked since: two in a row are meant one on top of the other. Another agent's change, or one of the
     * user's (an Undo too), makes a `replace` a question.
     */
    function onItsView(proposal, came) {
        let at = came.view;
        for (const c of changes.slice(came.changes)) if (c.grant === proposal.grant && seen.same(at, c.stood)) at = c.after;
        return seen.same(at);
    }

    /** The view a proposal comes to. While a change made here is being applied or settles, that is the view before or after it. */
    function lookNow() {
        const now = seen.look();
        const last = changes[changes.length - 1];
        return applying || (!now.still && last && last.after.position === now.position && last.after.acts === now.acts ? last.after : now);
    }

    async function apply(proposal, came) {
        if (!mayTry(proposal)) return;
        const still = () => mayTry(proposal) && pending(proposal);
        const replaces = proposal.mode !== MODE.add;
        if (!(await gate.whenIdle(() => !still())) || !still()) return;
        for (; replaces && !seen.look().still; await new Promise((done) => setTimer(done, WAIT_MS))) if (!still()) return;      // something is on its way
        if (replaces && !onItsView(proposal, came)) return;
        watch();
        const stood = seen.look();
        const before = replaces ? null : new Set(host().panelIds());
        applying = stood;
        const result = await accept(proposal, { auto: true, still: () => !replaces || seen.untouched(stood) }).finally(() => { applying = null; });
        if (result.status !== PHASE.accepted) return;
        const change = { grant: proposal.grant, name: proposal.agent, position: result.position, stood, after: seen.applied(stood), undone: false,
            ids: before ? host().panelIds().filter((id) => !before.has(id)) : null };
        changes.push(change);
        acting = { name: proposal.agent, until: now() + ACTING_MS };
        env.changed();
        setTimer(() => env.changed(), ACTING_MS + 50);
        tell(proposal, change, result.lines);
    }

    return {
        /** A proposal this page sees for the first time. Judged once: what may not be applied now stays a card. */
        arrived(proposal) {
            if (!mayTry(proposal)) return;
            const came = { view: lookNow(), changes: changes.length };
            chain = chain.then(() => apply(proposal, came)).catch((error) => console.warn('A proposal was not applied:', error));
        },
        /** The name of the agent whose change the button announces now, or null. */
        acting: () => (acting && now() < acting.until ? acting.name : null),
        /** Resolves when the proposals that arrived so far are dealt with (tests). */
        settled: () => chain,
    };
}
