/** The Activity section (amendment 1 item 4): the user's own records, newest first, filtered by agent, "Show all" pages back. Record text is shown as text. */
import { limits } from './contract.js';
import { h, button, clock, repaint, framed, quoted } from './dom.js';
import { oneLine } from './connect-prompt.js';
import { datasetElement } from './dataset-name.js';
import { agentHook } from './hooks.js';

/**
 * @param {{api: object, getState: () => object}} env
 * @returns {{el: HTMLElement, refresh: () => void}}
 */
const SENTENCE_MAX = 2000;      // chosen: a drawing's line names what its set chooses, and nothing of it is cut

/**
 * One record as nodes: the server writes an agent's name inside the sentence, in double quotes (names cannot hold one: C3), and the agent
 * field is null for the user's own records. Every quoted name goes through the framing helper; the agent field is framed only when the
 * sentence does not carry it, and a record with no agent has no agent frame at all.
 */
// export-unused-ok: unit-tested on its own
export function activityParts(record, { names, full = false } = {}) {
    // which page decided is for telling two tabs apart: in the tooltip, and in the sentence only under Show all
    const page = /^You \(page ([0-9a-f]{4})\) /.exec(record.text || '');
    let said = page && !full ? `You ${record.text.slice(page[0].length)}` : record.text;
    // the dataset as the server wrote it into the sentence becomes its name, before the sentence is cut
    const written = record.dataset_text;
    const at = written ? said.indexOf(written) : -1;
    const around = at < 0 ? [said] : [said.slice(0, at), said.slice(at + written.length)];
    const nodes = [];
    let carried = false;
    around.forEach((chunk, side) => {
        if (side) nodes.push(datasetElement(record.dataset || written, names));
        const edge = /^\s|\s$/g;
        const clean = oneLine(chunk, SENTENCE_MAX);
        const spaced = `${chunk.match(/^\s/) ? ' ' : ''}${clean.replace(edge, '')}${chunk.match(/\s$/) ? ' ' : ''}`;
        spaced.split(/"([^"]*)"/).forEach((piece, i) => {
            if (i % 2 && record.agent && piece === oneLine(record.agent, limits.nameChars)) carried = true;
            if (piece !== '') nodes.push(i % 2 ? framed(piece) : piece);
        });
    });
    return record.agent && !carried ? [framed(record.agent), ' ', ...nodes] : nodes;
}

/**
 * A line for each check whose drawing ended without a record of its own (the page that drew went away): its pictures were sent all the same.
 * Only as far back as `rows` go, for an older one may have a record that is not here yet.
 */
// export-unused-ok: unit-tested on its own
export function unrecordedChecks(drawn, rows, { told, all }) {
    const last = rows.length ? rows[rows.length - 1].at : '';
    return (drawn || []).filter((d) => d.purpose === 'check' && !told.has(d.id) && (all || d.at >= last)).map((d) => ({ id: `check-${d.id}`, at: d.at, agent: d.agent, grant: d.grant,
        dataset: d.dataset, dataset_text: d.dataset, render: d.id, text: `"${d.agent}" checked ${d.panels.length} plot${d.panels.length === 1 ? '' : 's'} of ${d.dataset} (images sent).` }));
}

export function createActivitySection(env) {
    const el = h('section', { class: 'agents-activity', attrs: { 'aria-label': 'Activity' } });
    let filter = '';
    let older = [];
    let olderNames = {};               // `dataset_names` of the pages fetched with Show all
    let exhausted = false;
    let failed = false;
    let cursor = null;                 // `before` of the last answer: sent back as it came (ids are text to the page)

    let known = [];                    // every tail record seen, newest first: the tail is the newest 20 and a record that falls out of it must not leave a gap
    let expanded = false;              // Show all was used: until then the list is the newest TAIL_SHOWN, as the server's tail is
    let filling = false;
    let gapBelow = null;               // the oldest id of a tail that shared nothing with what was seen: what lies before it is fetched once
    const pictures = new Map();        // drawing id -> its open pictures: they stay as they are when the list is drawn again
    const KNOWN_MAX = 500;             // chosen: a long-open page stays small
    const TAIL_SHOWN = 20;
    const records = () => {
        const tail = (env.getState() || {}).activity_tail || [];
        const inTail = new Set(tail.map((r) => r.id));
        if (tail.length && known.length && !known.some((r) => inTail.has(r.id))) gapBelow = tail[tail.length - 1].id;    // nothing in common: records between were missed
        known = [...tail, ...known.filter((r) => !inTail.has(r.id))].slice(0, KNOWN_MAX);
        const seen = new Set(known.map((r) => r.id));
        const all = [...(expanded ? known : known.slice(0, TAIL_SHOWN)), ...older.filter((r) => !seen.has(r.id))];
        const checks = unrecordedChecks((env.getState() || {}).drawn, all, { told: new Set([...known, ...older].map((r) => r.render)), all: exhausted || tail.length < TAIL_SHOWN });
        const rows = checks.length ? [...checks, ...all].sort((a, b) => (a.at === b.at ? 0 : a.at < b.at ? 1 : -1)) : all;
        return rows.filter((r) => !filter || r.grant === filter);
    };

    /** A new tail that shares no record with what was seen (a hidden tab polls rarely) leaves a hole: fetch what lies between once, from the new tail's oldest id. */
    async function fillGap() {
        if (filling || gapBelow === null) return;
        const before = gapBelow;
        filling = true;
        try {
            const page = await env.api.activity({ before });
            const got = (page && page.records) || [];
            olderNames = { ...olderNames, ...((page && page.dataset_names) || {}) };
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
            olderNames = { ...olderNames, ...((page && page.dataset_names) || {}) };
            cursor = page && typeof page.before === 'string' ? page.before : null;
            exhausted = cursor === null;       // `null`: nothing older exists (contract 3b)
            failed = false;
        } catch { failed = true; }
        render();
    }

    /** The pictures a check sent, under its line. */
    function picturesOf(record) {
        if (!record.render) return [];
        const open = pictures.get(record.render);
        const toggle = () => {
            if (open) pictures.delete(record.render);
            else {
                const mount = h('div', { class: 'agents-activity-pictures', attrs: { role: 'status' } }, 'Loading…');
                pictures.set(record.render, mount);
                agentHook('pictures')?.(mount, record.render);
            }
            render();
        };
        return [' ', button(open ? 'Hide pictures' : 'Show pictures', toggle, { kind: 'link', focusKey: `pictures-${record.render}`, attrs: { 'aria-expanded': String(!!open) } }), open];
    }

    function render() {
        const state = env.getState() || {};
        const names = (state.grants || []).map((g) => ({ id: g.id, name: quoted(g.name) }));
        const select = h('select', { class: 'form-select form-select-sm w-auto', attrs: { 'aria-label': 'Show activity of' }, data: { focusKey: 'activity-filter' } },
            h('option', { text: 'All agents', attrs: { value: '' } }), ...names.map((n) => h('option', { text: n.name, attrs: { value: n.id, selected: filter === n.id } })));
        select.addEventListener('change', () => { filter = select.value; older = []; exhausted = false; cursor = null; render(); });
        const rows = records();
        repaint(el, () => [
            h('div', { class: 'd-flex align-items-center gap-2' }, h('h3', { class: 'agents-heading mb-0', text: 'Activity' }), names.length > 1 ? select : null),
            rows.length ? h('ul', { class: 'agents-activity-list list-unstyled small' }, ...rows.map((r) => h('li', { attrs: { title: (/^You \(page [0-9a-f]{4}\)/.exec(r.text) || [null])[0] } },
                `${clock(r.at)} `, ...activityParts(r, { names: { ...olderNames, ...state.dataset_names }, full: expanded }), ...picturesOf(r)))) : h('p', { class: 'small text-muted', text: 'Nothing yet.' }),
            exhausted ? null : button('Show all', more, { kind: 'link', focusKey: 'activity-more' }),
            failed ? h('div', { class: 'small text-danger', text: 'Could not load more.', attrs: { role: 'alert' } }) : null].filter(Boolean));
    }
    return { el, refresh() { render(); fillGap(); } };
}
