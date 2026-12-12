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
    const KNOWN_MAX = 500;
    const records = () => {
        const tail = (env.getState() || {}).activity_tail || [];
        const inTail = new Set(tail.map((r) => r.id));
        known = [...tail, ...known.filter((r) => !inTail.has(r.id))].slice(0, KNOWN_MAX);
        const seen = new Set(known.map((r) => r.id));
        return [...known, ...older.filter((r) => !seen.has(r.id))].filter((r) => !filter || r.grant === filter);
    };

    async function more() {
        const all = records();
        const last = all.length ? all[all.length - 1] : null;
        try {
            const page = await env.api.activity({ agent: filter || undefined, before: cursor || (last ? last.id : undefined) });
            const got = (page && page.records) || [];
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
    return { el, refresh: render };
}
