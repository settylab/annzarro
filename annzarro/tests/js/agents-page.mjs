/**
 * A page for the tests of what a notice and Review say of an agent's changes: the page's own code (proposal-auto.js) with real views; only what is around it is a
 * stand-in. A view is kept as the page keeps it, without the values the page works out itself.
 */
import { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

export const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));
const tick = () => new Promise((resolve) => setImmediate(resolve));
const PAGE = 'a'.repeat(16);
export const view = ({ subset, ...configs }) => ({ ...(subset ? { subset } : {}), layout: { hierarchy: Object.keys(configs).filter((id) => !configs[id]._closed).map((id) => ({ type: 'tile', id })), panelConfigs: configs } });
export const quote = (f) => f && f.criteria && f.criteria.length ? f.criteria.map((c) => `${c.data} ${c.condition} ${c.value}`).join(' and ') : null;
const searched = (c) => (c && c.searchText ? `${JSON.stringify(c.searchText)}${c.searchRegex ? ' as a pattern' : ''}` : null);

export let mods;
/** The page's modules on the small DOM, for each test of the file that calls this. */
export function useMiniDom() {
    beforeEach(async () => {
        install();
        await load('panels/registrations.js');
        mods = { ...await load('utils/view-diff.js'), ...await load('agents/proposal-check.js'), ...await load('agents/proposal-auto.js'), ...await load('agents/view-watch.js'), ...await load('utils/url-history.js'), diffViews: (await load('utils/view-diff.js')).diffViews };
    });
    afterEach(() => { delete globalThis.document; delete globalThis.bootstrap; });
}

/** A page that applies what `agent` brings, one view after the other. */
export function page(first) {
    const w = { view: view(first), position: 1, asked: [], dialogs: [], steps: [] };
    const compare = async (from, to) => { if (from && w.fails) throw new Error('not compared'); return mods.diffViews({ view: from || w.view }, { view: to, origin: 'proposal' }); };
    const host = {
        dataset: () => 'a.zarr', position: () => w.position, recorded: () => true, turning: () => false, seen: () => ({ view: mods.withoutFilledIn(`a.zarr\n${JSON.stringify(w.view)}`), position: w.position, still: true }), onStep: (fn) => { w.steps.push(fn); },
        notify: () => {}, written: async () => {}, back: async () => {}, panelIds: () => Object.keys(w.view.layout.panelConfigs), removePanels: () => {},
        ask: (title, message, choices, options) => new Promise((resolve) => {
            const notice = { message, detail: options.detail, open: true, answer: (key) => { notice.open = false; resolve(key); } };
            options.handle.cancel = () => notice.answer(null);
            w.asked.push(notice);
        }),
    };
    const names = { One: 'g1', Two: 'g2' };
    const auto = mods.createAutoApply({
        api: { proposal: async (id) => ({ agent: id, description: 'd', reason: 'r' }) }, page: PAGE, holder: { holds: () => 'change', choose: async () => {} }, gate: { whenIdle: async () => true },
        state: () => ({ paused: false, grants: Object.values(names).map((id) => ({ id, level: 'change', level_page: PAGE, paused: false })), proposals: w.proposals }), host: () => host,
        visible: () => true, blocked: () => false, guiding: () => false, changed: () => {}, noted: () => {}, setTimer: (fn) => setImmediate(fn), watch: mods.createViewWatch({ target: new EventTarget(), view: () => host.seen() }), compare,
        accept: async () => {
            const [was, will] = [w.view, view(w.next)];
            const said = Object.keys(w.next).filter((id) => id !== 'subset').map((id) => ({ panel: id, filter: ['old', 'new'].map((_, i) => quote([was, will][i].layout.panelConfigs[id]?.searchBuilderConfig)), search: ['old', 'new'].map((_, i) => searched([was, will][i].layout.panelConfigs[id])) })).map((row) => ({ ...row, ...Object.fromEntries(['filter', 'search'].filter((part) => row[part][0] === row[part][1]).map((part) => [part, null])) })).filter((row) => row.filter || row.search);
            const told = mods.changeTold(mods.diffViews({ view: was }, { view: will, origin: 'proposal' }), said, { view: was }, { view: will });
            w.view = will;
            w.position += 1;
            for (const fn of w.steps) fn({ said: '' });
            return { status: 'accepted', position: w.position, told, said };
        },
    });
    let nth = 0;
    w.agent = async (configs, agent = 'One') => {
        w.next = configs;
        const proposal = { id: `p${nth += 1}`, grant: names[agent], agent, description: `change ${nth}`, mode: 'replace', dataset: 'a.zarr', is_open: true, held_against: 'a.zarr' };
        w.proposals = [proposal];
        auto.arrived(proposal);
        await auto.settled();
        for (let i = 0; i < 5; i += 1) await tick();
    };
    w.user = async (configs) => { w.view = view(configs); w.position += 1; for (const fn of w.steps) fn({ said: '' }); for (let i = 0; i < 5; i += 1) await tick(); };
    const items = (el) => (el ? el.querySelectorAll('li').map((li) => li.textContent) : []);
    const notice = (agent) => w.asked.filter((n) => n.open && n.message.includes(`“${agent}”`)).at(-1);
    w.notice = (agent = 'One') => items(notice(agent)?.detail);
    w.words = (agent = 'One') => notice(agent).detail.textContent;
    w.review = async (agent = 'One') => {
        notice(agent).answer('review');
        for (let i = 0; i < 8; i += 1) await tick();
        return items(globalThis.document.body.querySelectorAll('.modal').at(-1));
    };
    return w;
}
