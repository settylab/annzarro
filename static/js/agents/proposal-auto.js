/**
 * What a level above Ask does in the page that holds it (M3 contract 8.2). A proposal that arrives is applied without a press only when
 * the server says this page holds a level that covers it, the tab is visible, the dataset is the proposal's, nothing is asking the user
 * something and the page is idle; one at a time; otherwise it waits as a card. The server decides again at the accept, and nothing is
 * applied before its yes (`acceptProposal`, the function behind the Accept button). Each change is announced at once, in one
 * notice for each agent; three Undos within an hour set that agent back to Ask.
 */
import { h, button, quoted, theAgent, framedBlock } from './dom.js';
import { openDialog } from './modal.js';
import { isOfOpen } from './open-dataset.js';
import { enums, limits, ms } from './contract.js';
import { named } from './enum-names.js';
import { toldLines } from './proposal-check.js';
import { changesSince } from './changes-since.js';
import { changesPlace } from './proposal-notice.js';
import { CAME } from './why-waits.js';

const LEVEL = named(enums.levels);
const MODE = named(enums.proposalModes);
// the outcome of an apply is the phase the page settled the proposal in (proposal-apply.js)
const PHASE = named(enums.proposalPhases);

const ACTING_MS = 3000;
const TRYING_MS = 10000;      // contract-value-ok: chosen, not limits.drawHeartbeatS: so long a proposal that may be applied without a press is not told of as waiting
/** How often the page looks whether a view on its way has come (chosen). */
const WAIT_MS = 250;
/** The notice of a change waits this long for its Undo (chosen: the other waits of the interface). */
const STEP_WAIT_MS = 5000;
/** How many filters, how many other changes and how many lines of earlier changes the notice names (chosen); Review has them all. */
const NAMED = 3;      // contract-value-ok: a length of the notice, not the number of Undos

/** A line of a list; one too long to read at a glance (chosen) in a box of its own that scrolls, so that nothing below it is pushed away. */
const lineItem = (text) => h('li', { text, ...(text.length > 400 ? { class: 'long-line', attrs: { tabindex: '0' } } : {}) });

/** What the page itself found changed (proposal-check.js `changeTold`), in an element of its own: never a sentence beside the agent's words. */
function foundBlock(told, step, most = Infinity) {
    const lines = toldLines(told, most);
    if (!lines.length) return h('p', { class: 'agents-found small mb-1', text: 'AnnZarro found nothing changed.' });
    return h('div', { class: 'agents-found small' }, h('strong', { text: step ? 'The last step' : 'What AnnZarro found changed' }),
        h('ul', { class: 'mb-1 ps-3' }, ...lines.map((text) => lineItem(text))), ...(step ? [h('p', { class: 'mb-1', text: 'What you had before could not be told.' })] : []));
}

/** The view of a look (view-watch.js), or null where it is not known. */
function viewOf(look) {
    try { return JSON.parse(look.view.slice(look.view.indexOf('\n') + 1)); } catch { return null; }
}

/**
 * What of the changes before the newest still stands, the newest first: `lines` of all of them, or with `most` that many of those that leave something out or
 * change what a panel follows, and the number of the others with the way to them.
 */
function earlierBlock(lines, most = Infinity) {
    const named = most === Infinity ? lines : lines.filter((line) => line.first).slice(0, most);
    const left = lines.length - named.length;
    return h('div', { class: 'agents-found-earlier small' }, h('strong', { text: 'Earlier changes by this agent' }),
        h('ul', { class: 'mb-1 ps-3' }, ...[...named.map((line) => (most === Infinity ? line.whole : line.text)), ...(left ? [`${left} more change${left === 1 ? '' : 's'}: Review`] : [])].map(lineItem)));
}
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const UNDO_WINDOW_MS = ms('undoWindowS');
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const UNDOS = limits.undosMax;

/**
 * @param {object} env - {api, page, holder, gate (draw-gate.js createIdleGate), watch (view-watch.js), state(), host() (app/proposal-host.js), accept (proposal,
 *   opts), compare (from, to: views; proposal-apply.js `compareViews`), visible(), guiding(), blocked(), changed(), noted(): why a proposal waits is known, now, setTimer}
 */
export function createAutoApply(env) {
    const { api, page, holder, gate, watch: seen, state, host, accept, compare } = env;
    const now = env.now || Date.now;
    const setTimer = env.setTimer || ((fn, ms) => globalThis.setTimeout(fn, ms));
    const changes = [];             // {grant, name, proposal, told, said, position, stood, after, ids, undone, mixed}: what was applied unasked, and the view before and after it
    const notices = new Map();      // grant id -> {changes, handle, drawn}: the notice of an agent, the changes it tells of (the newest first), and what it shows
    const why = new Map();          // proposal id -> {word: why it was not applied (CAME), or that it is about to be, since}
    const undos = new Map();        // grant id -> times of the user's Undos
    let chain = Promise.resolve();
    let acting = null;
    let applying = null;            // the look before the change being applied now
    let watching = false;

    const grantOf = (proposal) => ((state() && state().grants) || []).find((g) => g.id === proposal.grant);
    /** Whether this page holds a level that covers `proposal`. */
    function covered(proposal) {
        const grant = grantOf(proposal);
        if (!grant || grant.paused || state().paused || grant.level_page !== page || !holder.holds(grant.id)) return false;
        return grant.level === LEVEL.change || (grant.level === LEVEL.add && proposal.mode === MODE.add);
    }
    const stopped = ({ grant }) => !!api.stopping?.(grant);
    /** What keeps this page from applying `proposal` without asking now (CAME), or null, as far as the page can tell. */
    function keptBy(proposal) {
        const grant = grantOf(proposal);
        // the user may well have allowed it before the pause; a stop they pressed counts from the press on, whenever the server answers
        if (!grant || grant.paused || state().paused || stopped(proposal)) return CAME.other;
        if (!covered(proposal)) return CAME.before;
        if (env.guiding()) return CAME.guide;
        if (!env.visible()) return CAME.background;
        if (env.blocked()) return CAME.asked;
        return isOfOpen(proposal, host() && host().dataset()) ? null : CAME.other;
    }
    const mayTry = (proposal) => keptBy(proposal) === null;
    /** Keep why `proposal` waits. What the page then draws decides nothing about this proposal or the next. */
    function note(proposal, word) {
        why.set(proposal.id, { word, since: now() });
        try { env.noted(); } catch (error) { console.warn('Why a proposal waits was not shown:', error); }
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
            if (!applying) drawAll();
        });
    }
    const drawAll = () => { for (const notice of [...notices.values()]) draw(notice); };

    /** Whether Undo takes back `change` and nothing else: the panels it added, or the last step of the history. */
    const isLast = (change) => !!change.ids || (!!change.position && !change.mixed && host().position() === change.position);

    async function undo(change) {
        if (change.undone || change.undoing) return;      // a second press while the step is on its way
        if (change.ids) {
            host().removePanels(change.ids);
            undone(change);
            return;
        }
        change.undoing = true;
        try {
            await host().written();       // what the user changed a moment ago is a step too
            if (isLast(change) && seen.differs(change.after)) change.mixed = true;      // the history put it into the agent's own step
            // a step the browser never takes does not keep the notice's buttons away
            const back = !isLast(change) || await Promise.race([host().undo(change.position), new Promise((resolve) => { setTimeout(resolve, STEP_WAIT_MS); })]);
            if (back === false && isLast(change)) host().notify('Agents', 'Undo did nothing: a step is still under way. Press it again.', 'info');
        } finally { change.undoing = false; }
    }

    /** What the changes of `notice` come to now, against what the user had (changes-since.js). */
    function since(notice) {
        const there = host().panelIds(), told = (c) => ({ change: c, grant: c.grant, name: c.name, told: c.told, said: c.said, before: viewOf(c.stood), after: viewOf(c.after) });
        const steps = changes.filter((c) => !c.undone).reverse().map(told);
        const shown = notice.changes.filter((c, i) => !i || !c.ids || c.ids.some((id) => there.includes(id)));
        return changesSince({ changes: steps, shown: shown.map((c) => steps.find(({ change }) => change === c)), now: viewOf(seen.look()), compare });
    }

    /** Resolves to whether the dialog stands. */
    async function review(notice) {
        const [{ proposal }] = notice.changes, { told, earlier: lines, step } = await since(notice);
        let got;
        try { got = await api.proposal(proposal.id); } catch { host().notify('Agents', 'This proposal is no longer kept.', 'info'); return false; }
        const dialog = openDialog({
            title: `Proposal from ${theAgent(got.agent)}`,
            body: [h('p', { class: 'small', text: 'It was applied without asking.' }), framedBlock(`${got.description}\n\nWhy: ${got.reason}`, got.agent), ...(told ? [foundBlock(told, step)] : []), ...(lines.length ? [earlierBlock(lines)] : [])],
            footer: [],
        });
        dialog.el.querySelector('.modal-footer').append(button('Close', () => dialog.hide()));
        dialog.show();
        return true;
    }

    /** Tell of `change`, in the notice its agent has already. */
    function tell(change) {
        const notice = notices.get(change.grant) || { grant: change.grant, changes: [], handle: null };
        notices.set(change.grant, notice);
        notice.changes.unshift(change);
        notice.drawn = null;
        return draw(notice);
    }

    /** Show `notice` as things stand: the newest change that is not undone, and what those before it did to filters. */
    function draw(notice) {
        if (notices.get(notice.grant) !== notice) return;
        notice.changes = notice.changes.filter((c) => !c.undone);
        const turn = notice.turn = {};
        const found = notice.changes.length ? since(notice) : { told: null, earlier: [] };
        if (typeof found.then !== 'function') { show(notice, found); return undefined; }
        return found.then((said) => { if (notice.turn === turn && notices.get(notice.grant) === notice) show(notice, said); });
    }

    function show(notice, { told, earlier: before, step }) {
        const [change] = notice.changes;
        const last = !!change && isLast(change);
        const drawn = `${notice.changes.length} ${last} ${JSON.stringify([told, before])}`;
        if (notice.drawn === drawn) return;
        notice.drawn = drawn;
        const old = notice.handle;
        const handle = notice.handle = {};
        if (old && old.cancel) old.cancel();
        if (!change) { notices.delete(notice.grant); return; }
        const { proposal } = change;
        const message = proposal.mode === MODE.add
            ? `The agent ${quoted(proposal.agent)} added ${change.ids.length} panel${change.ids.length === 1 ? '' : 's'}, closed.`
            : `The agent ${quoted(proposal.agent)} changed this view: ${quoted(proposal.description, 80)}`;
        const choices = [...(last ? [{ key: 'undo', label: 'Undo', primary: true }] : []), { key: 'review', label: 'Review' }];
        const detail = h('div', {}, ...(told ? [foundBlock(told, step, NAMED)] : []), ...(before.length ? [earlierBlock(before, NAMED)] : []),
            ...(change.position && !last ? [h('p', { class: 'small mb-1', text: 'The view was changed since. Undo at the top goes back step by step.' })] : []));
        // no focus: a change nobody pressed for must not put the next Enter on its Undo
        host().ask('Agents', message, choices, { type: 'info', focus: '', handle, into: changesPlace(), detail })
            .then((choice) => answered(notice, handle, choice))
            .catch((error) => console.warn('The notice of a change was not answered:', error));
    }

    async function answered(notice, handle, choice) {
        const mine = () => notice.handle === handle;
        const again = () => { if (mine()) { notice.drawn = null; draw(notice); } };
        if (!mine()) return;                        // another took its place
        if (handle.withdrawn) { document.addEventListener('hidden.bs.modal', again, { once: true }); return; }      // a dialog opened: nobody has answered
        if (choice === 'undo') {
            try { await undo(notice.changes[0]); } finally { again(); }
        } else if (choice === 'review' && !(await review(notice))) again();
        else if (mine()) notices.delete(notice.grant);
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

    /** Resolves to true once `proposal` is applied. */
    async function apply(proposal, came) {
        if (!mayTry(proposal)) return false;
        const still = () => mayTry(proposal) && pending(proposal);
        const replaces = proposal.mode !== MODE.add;
        if (!(await gate.whenIdle(() => !still())) || !still()) return false;
        for (; replaces ? !(seen.look().still && host().recorded()) : host().opens?.(); await new Promise((done) => setTimer(done, WAIT_MS))) if (!still()) return false;      // something is on its way, or Undo could not return to this view yet
        if (replaces && !onItsView(proposal, came)) return false;
        watch();
        const stood = seen.look();
        const before = replaces ? null : new Set(host().panelIds());
        applying = stood;
        let after = null;      // looked at as it stands: what the user changes while the server hears of it is theirs
        const result = await accept(proposal, { auto: true, opened: () => { after = seen.applied(stood); }, still: () => !stopped(proposal) && (!replaces || seen.untouched(stood)),
            undisturbed: () => !stopped(proposal) && (!replaces || seen.undisturbed(stood)) }).finally(() => { applying = null; });
        if (result.status !== PHASE.accepted) { drawAll(); return false; }
        const change = { grant: proposal.grant, name: proposal.agent, proposal, told: result.told, said: result.said || [], position: result.position, stood, after: after || seen.applied(stood), undone: false,
            ids: before ? host().panelIds().filter((id) => !before.has(id)) : null };
        changes.push(change);
        acting = { name: proposal.agent, until: now() + ACTING_MS };
        env.changed();
        setTimer(() => env.changed(), ACTING_MS + 50);
        await tell(change);
        drawAll();
        return true;
    }

    return {
        /** A proposal this page sees for the first time. Judged once: what may not be applied now stays a card. `waited`: it was there before this page, so
         *  before any level the page holds, and was made for a view the page never saw. */
        arrived(proposal, waited = false) {
            const kept = waited ? CAME.before : keptBy(proposal);
            note(proposal, kept || CAME.trying);
            if (kept) return;
            const came = { view: lookNow(), changes: changes.length };
            chain = chain.then(() => apply(proposal, came)).catch((error) => console.warn('A proposal was not applied:', error)).then((applied) => {
                if (applied) return;
                const kept = keptBy(proposal);      // it was allowed when it came, whatever took that back since
                if (pending(proposal)) note(proposal, !kept || kept === CAME.before ? CAME.other : kept);
                else why.delete(proposal.id);
                env.changed();      // it waits for the user from here on
            }).catch((error) => console.warn('Why a proposal waits is not known:', error));
        },
        /** Why `id` was not applied when it came (CAME), or undefined. */
        why: (id) => (why.get(id) || {}).word,
        /** Whether `id` is about to be applied without a press; what the user's hand holds up for long is told of. */
        trying: (id) => { const it = why.get(id); return !!it && it.word === CAME.trying && now() - it.since < TRYING_MS; },
        /** The name of the agent whose change the button announces now, or null. */
        acting: () => (acting && now() < acting.until ? acting.name : null),
        /** Resolves when the proposals that arrived so far are dealt with (tests). */
        settled: () => chain,
    };
}
