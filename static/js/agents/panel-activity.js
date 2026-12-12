/** The Activity section (amendment 1 item 4): the user's own records, newest first, filtered by agent, "Show all" pages back. Record text is shown as text. */
import { h, button, clock, repaint } from './dom.js';
import { oneLine } from './connect-prompt.js';

/**
 * @param {{api: object, getState: () => object}} env
 * @returns {{el: HTMLElement, refresh: () => void}}
 */
export function createActivitySection(env) {
    const el = h('section', { class: 'agents-activity', attrs: { 'aria-label': 'Activity' } });
    let filter = '';
    let older = [];
    let exhausted = false;
    let failed = false;
    let cursor = null;                 // `before` of the last answer: sent back as it came (ids are text to the page)

    let known = [];                    // every tail record seen, newest first: the tail is the newest 20 and a record that falls out of it must not leave a gap
    let expanded = false;              // Show all was used: until then the list is the newest TAIL_SHOWN, as the server's tail is
    let filling = false;
    let gapBelow = null;               // the oldest id of a tail that shared nothing with what was seen: what lies before it is fetched once
    const KNOWN_MAX = 500;             // chosen: a long-open page stays small
    const TAIL_SHOWN = 20;
    const records = () => {
        const tail = (env.getState() || {}).activity_tail || [];
        const inTail = new Set(tail.map((r) => r.id));
        if (tail.length && known.length && !known.some((r) => inTail.has(r.id))) gapBelow = tail[tail.length - 1].id;    // nothing in common: records between were missed
        known = [...tail, ...known.filter((r) => !inTail.has(r.id))].slice(0, KNOWN_MAX);
        const seen = new Set(known.map((r) => r.id));
        const all = [...(expanded ? known : known.slice(0, TAIL_SHOWN)), ...older.filter((r) => !seen.has(r.id))];
        return all.filter((r) => !filter || r.grant === filter);
    };

    /** A new tail that shares no record with what was seen (a hidden tab polls rarely) leaves a hole: fetch what lies between once, from the new tail's oldest id. */
    async function fillGap() {
        if (filling || gapBelow === null) return;
        const before = gapBelow;
        filling = true;
        try {
            const page = await env.api.activity({ before });
            const got = (page && page.records) || [];
            const have = new Set(known.map((r) => r.id));
            const fresh = got.filter((r) => !have.has(r.id));
            const at = known.findIndex((r) => r.id === before);       // the oldest record of the new tail: what was fetched goes right after it
            known = [...known.slice(0, at + 1), ...fresh, ...known.slice(at + 1)].slice(0, KNOWN_MAX);
            gapBelow = null;
        } catch { /* gapBelow stays: the next answer tries again */ }
        filling = false;
        render();
    }

    async function more() {
        const all = records();
        const last = all.length ? all[all.length - 1] : null;
        try {
            const page = await env.api.activity({ agent: filter || undefined, before: cursor || (last ? last.id : undefined) });
            const got = (page && page.records) || [];
            expanded = true;
            older = [...older, ...got];
            cursor = page && typeof page.before === 'string' ? page.before : null;
            exhausted = cursor === null;       // `null`: nothing older exists (contract 3b)
            failed = false;
        } catch { failed = true; }
        render();
    }

    function render() {
        const state = env.getState() || {};
        const names = (state.grants || []).map((g) => ({ id: g.id, name: oneLine(g.name, 40) }));
        const select = h('select', { class: 'form-select form-select-sm w-auto', attrs: { 'aria-label': 'Show activity of' }, data: { focusKey: 'activity-filter' } },
            h('option', { text: 'All agents', attrs: { value: '' } }), ...names.map((n) => h('option', { text: n.name, attrs: { value: n.id, selected: filter === n.id } })));
        select.addEventListener('change', () => { filter = select.value; older = []; exhausted = false; cursor = null; render(); });
        const rows = records();
        repaint(el, () => [
            h('div', { class: 'd-flex align-items-center gap-2' }, h('h3', { class: 'agents-heading mb-0', text: 'Activity' }), names.length > 1 ? select : null),
            rows.length ? h('ul', { class: 'agents-activity-list list-unstyled small' }, ...rows.map((r) => h('li', { text: `${clock(r.at)} ${oneLine(r.agent, 40)} ${oneLine(r.text, 200)}` }))) : h('p', { class: 'small text-muted', text: 'Nothing yet.' }),
            exhausted ? null : button('Show all', more, { kind: 'link', focusKey: 'activity-more' }),
            failed ? h('div', { class: 'small text-danger', text: 'Could not load more.', attrs: { role: 'alert' } }) : null].filter(Boolean));
    }
    return { el, refresh() { render(); fillGap(); } };
}
