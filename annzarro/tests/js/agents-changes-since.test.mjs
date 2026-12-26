/**
 * What the notice and Review say of an agent's changes once there are several: one comparison with what the user had, part by part. Each case goes through the
 * page's own code (proposal-auto.js) with real views; only the page around it is a stand-in.
 */
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));
const tick = () => new Promise((resolve) => setImmediate(resolve));
const PAGE = 'a'.repeat(16);
const A = { type: 'obs', key: 'A', column: '' }, B = { type: 'obs', key: 'B', column: '' };
const S = { type: 'obs', key: 'cluster', column: '' };
const G = 'cell-grouping-g', P = 'cell-plot-p', C = 'cell-count-c', T = 'cell-table-t';
const view = ({ subset, ...configs }) => ({ ...(subset ? { subset } : {}), layout: { hierarchy: Object.keys(configs).filter((id) => !configs[id]._closed).map((id) => ({ type: 'tile', id })), panelConfigs: configs } });
const quote = (f) => f && f.criteria && f.criteria.length ? f.criteria.map((c) => `${c.data} ${c.condition} ${c.value}`).join(' and ') : null;
const searched = (c) => (c && c.searchText ? `${JSON.stringify(c.searchText)}${c.searchRegex ? ' as a pattern' : ''}` : null);

let mods;
beforeEach(async () => {
    install();
    await load('panels/registrations.js');
    mods = { ...await load('utils/view-diff.js'), ...await load('agents/proposal-check.js'), ...await load('agents/proposal-auto.js'), ...await load('agents/view-watch.js') };
});
afterEach(() => { delete globalThis.document; delete globalThis.bootstrap; });

/** A page that applies what `agent` brings, one view after the other. */
function page(first) {
    const w = { view: view(first), position: 1, asked: [], dialogs: [], steps: [] };
    const compare = async (from, to) => { if (from && w.fails) throw new Error('not compared'); return mods.diffViews({ view: from || w.view }, { view: to, origin: 'proposal' }); };
    const host = {
        dataset: () => 'a.zarr', position: () => w.position, seen: () => ({ view: `a.zarr\n${JSON.stringify(w.view)}`, position: w.position, still: true }), onStep: (fn) => { w.steps.push(fn); },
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
        visible: () => true, blocked: () => false, changed: () => {}, setTimer: (fn) => setImmediate(fn), watch: mods.createViewWatch({ target: new EventTarget(), view: () => host.seen() }), compare,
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
const f = (x) => ({ [G]: { title: 'Mine', partitionings: [{ source: S, ...x }] } });
const plot = (more) => ({ [P]: { title: 'Mine', x: A, y: B, color: S, ...more } });
const count = (x) => ({ [C]: { title: 'Mine', x: { source: S, ...x } } });
const table = (value) => ({ [T]: { title: 'Cells', columns: [A], searchBuilderConfig: value === null ? {} : { logic: 'AND', criteria: [{ data: 'A', condition: '>', value: [value], type: 'num' }] } } });

for (const [name, one, two, three, says] of [
    ['a group hidden, then the order turned', f({}), f({ unticked: ['c:Tumor'] }), f({ unticked: ['c:Tumor'], order: { by: 'size', reverse: true } }), /now hidden: “Tumor”/],
    ['a group hidden, then another', f({}), f({ unticked: ['c:Tumor'] }), f({ unticked: ['c:Tumor', 'c:Stroma'] }), /now hidden: “Tumor, Stroma”/],
    ['a level taken out, then a color', f({ levels: ['c:a', 'c:b', 'c:Tumor'] }), f({ levels: ['c:a', 'c:b'] }), f({ levels: ['c:a', 'c:b'], order: { by: 'size' } }), /levels: “a, b, Tumor” → “a, b”/],
    ['levels of a count plot, then their order', count({ levels: ['c:a', 'c:Tumor'] }), count({ levels: ['c:a'] }), count({ levels: ['c:a'], order: { by: 'size' } }), /levels: “a, Tumor” → “a”/],
    ['a level hidden in the legend, then the scale', plot({}), plot({ color: { ...S, hiddenLevels: ['c:Tumor'] } }), plot({ color: { ...S, hiddenLevels: ['c:Tumor'], log: true } }), /Color by, now hidden: “Tumor”/],
    ['a color range, then half a step more', plot({ colorMin: 0, colorMax: 100 }), plot({ colorMin: 5, colorMax: 30 }), plot({ colorMin: 5, colorMax: 30.5 }), /Color range: “0 to 100” → “5 to 30\.5”/],
    ['a filter, then nearly the same', table(1), table(500), table(501), /^Filter of “Cells”: A > 501\. Before: A > 1\.$/],
    ['bin edges, then nearly the same', f({ binning: { method: 'manual', thresholds: [1, 9] } }), f({ binning: { method: 'manual', thresholds: [4, 5] } }), f({ binning: { method: 'manual', thresholds: [4, 5.1] } }), /thresholds: “1, 9” → “4, 5\.1”/],
    ['a zoom, then nearly the same', plot({}), plot({ viewport2D: { xrange: [0, 1], yrange: [0, 1] } }), plot({ viewport2D: { xrange: [0, 1.1], yrange: [0, 1] } }), /xrange: “the whole plot” → “0, 1\.1”/],
]) {
    test(`two steps of an agent are told against what the user had, in the notice and in Review: ${name}`, async () => {
        const w = page(one);
        await w.agent(two);
        await w.agent(three);
        assert.ok(w.notice().some((l) => says.test(l)), w.notice().join(' | '));
        const all = await w.review();
        assert.ok(all.some((l) => says.test(l)), all.join(' | '));
    });
}

test('what the user did in between is the user\'s, by the part: the rest of the same setting is still the agent\'s', async () => {
    const w = page({ ...f({ unticked: ['c:Mine'] }), ...plot({ pointSize: 3, autoPointSize: false }) });
    await w.agent({ ...f({ unticked: ['c:Mine', 'c:Tumor'] }), ...plot({ pointSize: 9, autoPointSize: false }) });
    await w.user({ ...f({ unticked: ['c:Mine', 'c:Tumor', 'c:Theirs'] }), ...plot({ pointSize: 5, autoPointSize: false }) });
    await w.agent({ ...f({ unticked: ['c:Mine', 'c:Tumor', 'c:Theirs'], order: { by: 'size' } }), ...plot({ pointSize: 6, autoPointSize: false }) });
    const said = w.notice().join(' | ');
    assert.match(said, /now hidden: “Tumor”/);
    assert.doesNotMatch(said, /Theirs|“Mine, /, 'what the user hid is not told as the agent\'s');
    assert.match(said, /Point size: 5 → 6/, 'the user had 5');
});

test('another agent\'s value is not taken for the user\'s', async () => {
    const size = (n, unticked = []) => ({ ...plot({ pointSize: n, autoPointSize: false }), ...f({ unticked }) });
    const w = page(size(3));
    await w.agent(size(9, ['c:x']), 'One');
    await w.agent(size(8, ['c:x', 'c:y']), 'Two');
    const two = w.notice('Two');
    assert.ok(two.includes('“Mine” Point size: 9 (by “One”) → 8, yours was 3'), two.join(' | '));
    assert.ok(two.some((l) => l.endsWith('now hidden: “y”')), 'and only what it hid itself');
    const one = w.notice('One');
    assert.ok(one.includes('“Mine” Point size: 3 → 9, changed again since'), one.join(' | '));
    assert.ok(one.some((l) => l.endsWith('now hidden: “x”')), one.join(' | '));
    await w.agent(size(3, ['c:x', 'c:y']), 'Two');
    assert.ok(w.notice('Two').some((l) => l === '“Mine” Point size: 9 (by “One”) → 3, as you had it'), w.notice('Two').join(' | '));
    const t = page(table(1));
    await t.agent(table(5), 'One');
    await t.agent(table(6), 'Two');
    assert.deepEqual(t.notice('Two').slice(0, 1), ['Filter of “Cells”: A > 6. Before: A > 5 (by “One”). Yours: A > 1.']);
});

test('a step back to what the user had says so; three steps in a row are one; a new panel is new, and what is hidden in it later is said', async () => {
    const size = (n) => plot({ pointSize: n, autoPointSize: false });
    const w = page(size(3));
    await w.agent(size(9));
    await w.agent(size(8));
    await w.agent(size(7));
    assert.deepEqual(w.notice(), ['“Mine” Point size: 3 → 7']);
    await w.agent(size(3));
    assert.deepEqual(w.notice(), ['“Mine” Point size: 7 → 3, as it was before']);
    const n = page(size(3));
    await n.agent({ ...size(3), ...f({}) });
    await n.agent({ ...size(3), ...f({ unticked: ['c:Tumor'] }) });
    assert.ok(n.notice().some((l) => /now hidden: “Tumor”/.test(l)), n.notice().join(' | '));
    const all = await n.review();
    assert.ok(all.includes('“Mine” is new'), all.join(' | '));
});

test('the notice cuts, Review does not: every level and every value is there', async () => {
    const many = [...'abcdefghijklmnopqrstuvwxyz'].map((x) => `c:Level-${x}`), w = page(f({ levels: ['c:z', ...many] }));
    await w.agent(f({ levels: ['c:z'] }));
    const all = await w.review();
    for (const id of many) assert.ok(all.join(' ').includes(id.slice(2)), id);
});

test('where the views cannot be compared, every step is told as it was', async () => {
    const w = page(plot({ pointSize: 3, autoPointSize: false }));
    await w.agent(plot({ pointSize: 9, autoPointSize: false }));
    w.fails = true;
    await w.agent(plot({ pointSize: 8, autoPointSize: false }));
    assert.ok(w.notice().includes('“Mine” Point size: 9 → 8') && w.notice().length === 2, w.notice().join(' | '));
    assert.match(w.words(), /The last step/);
    assert.match(w.words(), /What you had before could not be told\./);
    const one = page(plot({ pointSize: 3, autoPointSize: false }));
    await one.agent(plot({ pointSize: 9, autoPointSize: false }));
    assert.doesNotMatch(one.words(), /last step|could not be told/, 'one step alone is told against what the user had');
});

test('of an earlier change only what still stands is named, and what leaves something out before the rest', async () => {
    const at = (value, size, more = {}) => ({ ...table(value), [P]: { title: 'One', tableFilter: T, removeNonTableEntries: true, x: A, y: B, color: A, pointSize: size, autoPointSize: false, ...more } });
    const small = { opacity: 0.4, autoOpacity: false };
    const after = async (then) => { const w = page(at(null, 3)); await w.agent(at(5, 9)); if (then) await w.user(then); await w.agent({ ...(then || at(5, 9)), [P]: { ...(then || at(5, 9))[P], ...small } }); return w; };
    const stands = await after();
    assert.ok(stands.notice().includes('Filter of “Cells”: A > 5.') && stands.notice().at(-1).endsWith(': Review'), stands.notice().join(' | '));
    assert.ok((await stands.review()).includes('“One” Point size: 3 → 9'), 'nothing is counted away');
    const gone = (await (await after(at(null, 9))).review()).join(' | ');
    assert.doesNotMatch(gone, /Filter of/, 'the user took the filter away');
    assert.match(gone, /Point size: 3 → 9/);
    const written = at(5, 9);          // as the table writes it back
    written[T].searchBuilderConfig = { logic: 'AND', criteria: [{ condition: '>', data: 'A', origData: 'obs_A_main', type: 'num', value: ['5'] }] };
    written[T].searchText = '';
    assert.ok((await after(written)).notice().includes('Filter of “Cells”: A > 5.'), 'the same filter in another form stands');
    assert.doesNotMatch((await (await after(at(5, 4))).review()).join(' | '), /Point size/, 'the size is the user\'s now');
});

/** Every part that leaves something out, then every other part of the same setting, by the agent and by the user. */
const FACTOR = {
    unticked: { unticked: ['c:Tumor'] }, levels: { levels: ['c:a', 'c:b'] }, rest: { levels: ['c:a', 'c:Tumor', 'c:b'], rest: 'exclude' }, binning: { binning: { method: 'manual', thresholds: [4, 5] } },
    order: { order: { by: 'size', reverse: true } }, colors: { colors: { overrides: { 'c:a': '#123456' } } }, labels: { labels: { 'c:a': 'Mine' } },
};
const COLOR = { hiddenLevels: { hiddenLevels: ['c:Tumor'] }, log: { log: true }, abs: { abs: true }, transform: { transform: 'log1p' } };
const SET = { member: { member: { op: '>', value: 7 } }, name: { name: 'Mine' }, color: { color: '#123456' } };
const HIDES = { unticked: /Tumor/, levels: /levels/, rest: /exclude/, binning: /4, 5/, hiddenLevels: /Tumor/, member: /7/ };
for (const [name, parts, base, make] of [
    ['a factor of a grouping', FACTOR, { levels: ['c:a', 'c:b', 'c:Tumor'] }, f],
    ['a second factor', FACTOR, { levels: ['c:a', 'c:b', 'c:Tumor'] }, (x) => ({ [G]: { title: 'Mine', partitionings: [{ source: A }, { source: S, ...x }] } })],
    ['the bars of a count plot', FACTOR, { levels: ['c:a', 'c:b', 'c:Tumor'] }, count],
    ['the color of a plot', COLOR, {}, (x) => plot({ color: { ...S, ...x } })],
    ['a set', SET, { member: { op: '>', value: 1 } }, (x) => ({ [C]: { title: 'Mine', mode: 'venn', sets: [{ source: A, member: { levels: ['c:a'] } }, { source: B, ...x }] } })],
]) {
    test(`a part that leaves something out is still said after any other part of the same setting changed: ${name}`, async () => {
        const { viewWithout } = await load('agents/view-without.js');
        const lines = (now, steps) => mods.changeLines(mods.diffViews({ view: viewWithout(now, steps).view }, { view: now, origin: 'proposal' }));
        for (const hides of Object.keys(parts).filter((k) => HIDES[k])) {
            for (const other of Object.keys(parts).filter((k) => k !== hides && !(hides in parts[k]) && !(k in parts[hides]))) {
                const [one, two, three] = [base, { ...base, ...parts[hides] }, { ...base, ...parts[hides], ...parts[other] }].map((x) => view(make(x)));
                const both = lines(three, [{ before: two, after: three }, { before: one, after: two }]), alone = lines(three, [{ before: one, after: two }]);
                assert.ok(both.some((l) => HIDES[hides].test(l)), `${hides}, then ${other}: ${both.join(' | ')}`);
                assert.ok(alone.some((l) => HIDES[hides].test(l)), `${hides}, then ${other} by the user: ${alone.join(' | ')}`);
                if (!HIDES[other]) assert.deepEqual(alone.filter((l) => !l.startsWith('“Mine”: ')), lines(two, [{ before: one, after: two }]), `${other} is the user's; that a name or a color of theirs is on other cells is said`);
            }
        }
    });
}

test('what the user changed after the agent is not told as brought back by it', async () => {
    const size = (n) => plot({ pointSize: n, autoPointSize: false });
    for (const own of [5, 3]) {
        const w = page(size(3));
        await w.agent(size(9));
        await w.user(size(own));
        assert.deepEqual(w.notice(), ['“Mine” Point size: 3 → 9, changed again since'], `the user set ${own}`);
    }
    const w = page(table(1));
    await w.agent(table(5));
    await w.user(table(null));
    assert.deepEqual(w.notice(), ['Filter of “Cells”: A > 5. Before: A > 1. Changed again since.']);
});

const PLACES = {
    'a factor': [(a, b) => ({ [G]: { title: 'Mine', partitionings: [a, b] } }), { source: S }, { source: S, unticked: ['c:Tumor'] }, { source: A }, /now hidden: “Tumor”/],
    'one of two factors of one source': [(a, b) => ({ [G]: { title: 'Mine', partitionings: [a, b] } }), { source: S }, { source: S, unticked: ['c:Tumor'] }, { source: S, order: { by: 'size' } }, /now hidden: “Tumor”/],
    'a set': [(a, b) => ({ [C]: { title: 'Mine', mode: 'venn', sets: [a, b] } }), { source: B, member: { op: '>', value: 1 } }, { source: B, member: { op: '>', value: 7 } }, { source: A, member: { levels: ['c:a'] } }, /value: 1 → 7/],
    'a section': [(a, b) => ({ 'cell-gene-e': { title: 'Mine', cellAxis: S, sections: [a, b] } }), { source: 'gene-signature-1', rows: 'genes' }, { source: 'gene-signature-1', rows: 'set' }, { gene: 'CD3E' }, /rows: “genes” → “set”/],
    'a column': [(a, b) => ({ [T]: { title: 'Cells', columns: [a, b] } }), { type: 'gene', key: 'CD3E', column: '' }, { type: 'gene', key: 'CD3E', column: '', layer: 'counts' }, A, /layer: (none|default) → “counts”/],
};
for (const [name, [make, was, will, beside, says]] of Object.entries(PLACES)) {
    test(`what an agent changed in one of a list is said after the list was put in another order: ${name}`, async () => {
        for (const mover of ['user', 'Two']) {
            const move = (w, configs) => (mover === 'user' ? w.user(configs) : w.agent(configs, mover)), side = (more) => plot({ pointSize: 3, autoPointSize: false, ...more });
            const w = page({ ...make(was, beside), ...side() });
            await w.agent({ ...make(will, beside), ...side() });
            await move(w, { ...make(beside, will), ...side() });
            const first = w.notice().join(' | ');
            assert.match(first, says, mover);
            assert.doesNotMatch(first, /as it was before|since/, mover);
            await w.agent({ ...make(beside, will), ...side({ hideOutliers: true }) });
            // what leaves nothing out is counted in the notice, with the way to Review
            if (['a factor', 'one of two factors of one source', 'a set'].includes(name)) assert.match(w.notice().join(' | '), says, `${mover}, and one more step`);
            assert.match((await w.review()).join(' | '), says);
        }
    });
}

test('one of a list that was moved and changed by somebody else is said as the step it was', async () => {
    const sets = (...of) => ({ [C]: { title: 'Mine', mode: 'venn', sets: of } }), over = (value) => ({ source: B, member: { op: '>', value } }), [x, y] = ['a', 'b'].map((l) => ({ source: A, member: { levels: [`c:${l}`] } }));
    const w = page(sets(over(1), x, y));
    await w.agent(sets(over(7), x, y));
    await w.user(sets(y, over(8), x));
    assert.match(w.notice().join(' | '), /value: 1 → 7 \(one step; what you had before could not be told\)/);
    const gone = page(sets(over(1), x, y));
    await gone.agent(sets(over(7), x, y));
    await gone.user(sets(y, x));
    assert.match(gone.notice().join(' | '), /changed again since/, 'the user took it out');
});

test('a list as long as a set can hold is compared in one pass, in the card, the notice and Review', async () => {
    const many = 130000;            // levels of five digits in the 1 MiB an agent's request may have
    const ids = (from) => Array.from({ length: many }, (_, i) => `c:${10000 + from + i}`), hidden = (list) => plot({ color: { ...S, hiddenLevels: list } });
    // every comparison reads the text of a value: so many for each entry, whatever its length; one more than that ends the test at once
    const { stringify } = JSON;
    const counted = async (what, run) => {
        let texts = 0;
        JSON.stringify = (...given) => { texts += 1; if (texts > 60 * many) throw new Error(`${what}: more than 60 texts for each entry`); return stringify(...given); };
        try { return await run(); } finally { JSON.stringify = stringify; }
    };
    const w = page(hidden(ids(0)));
    await counted('the card and the notice', () => w.agent(hidden(ids(many))));
    assert.match(w.notice().join(' '), /now hidden: “140000, /);
    await counted('the notice after a change of the user\'s', () => w.user(hidden([...ids(many), 'c:mine'])));
    assert.doesNotMatch(w.notice().join(' '), /mine|could not be told/);
    const all = (await counted('Review', () => w.review())).join(' ');
    assert.ok(all.includes('140000, ') && all.includes(String(10000 + 2 * many - 1)) && !all.includes('mine'), 'whole, and only the agent\'s');

    const columns = (layer) => ({ [T]: { title: 'Genes', columns: Array.from({ length: 5000 }, (_, i) => ({ type: 'gene', key: `g${i}`, column: '', ...(layer ? { layer } : {}) })) } });
    const { viewWithout } = await load('agents/view-without.js');
    const [before, after, now] = [columns(), columns('counts'), columns('counts')].map(view);
    now.layout.panelConfigs[T].columns.reverse();
    const found = await counted('things in a list, moved', async () => viewWithout(now, [{ before, after }]));
    assert.deepEqual([found.clashes.length, found.view.layout.panelConfigs[T].columns.some((c) => c.layer)], [0, false]);
});

test('what the user had is never read from a line of another panel, whatever its id', () => {
    const line = (panel, label, old, of) => ({ panel, head: '“M” ', row: { label, old, new: '9' }, old, new: '9', of });
    const none = { filters: [], reach: [], losses: [] }, told = { ...none, others: [line('p', 'Size', '8', ['pointSize'])] };
    // the ids and settings below, joined with a sign between them, read like the panel, the title and the label of the line above
    for (const other of [line('p|“M”', 'Size', '7', ['|Size']), line('p|“M” ', '', '7', ['Size']), { ...line('p|“M” |Size', '', '7', ['x']), head: '' }]) {
        const [{ text }] = mods.withOther(told, { ...none, others: [other] }, 'by “Two”').others;
        assert.equal(text, '“M” Size: 8 (by “Two”) → 9, as you had it', JSON.stringify(other));
    }
});
test('each list told in full ends with a full stop', async () => {
    const table = (from) => view({ [T]: { title: 'T', columns: [], searchBuilderConfig: { logic: 'AND', criteria: Array.from({ length: 8 }, (_, i) => ({ data: 'grp', origData: 'obs_grp_main', type: 'num', condition: '<', value: [String(from + i)] })) } } });
    const [a, b] = [table(10), table(50)], said = (v) => quote(v.layout.panelConfigs[T].searchBuilderConfig);
    const diff = await mods.diffViews({ view: a }, { view: b, origin: 'proposal' });
    const text = `${said(b).split(' and ').slice(0, 4).join(' and ')} and 4 more conditions`;
    const [line] = mods.linesOf(mods.changeTold(diff, [{ panel: T, filter: [text, text] }], { view: a }, { view: b }));
    const parts = line.whole.split(' In full: ');
    assert.ok(parts.length > 2 && parts.every((part) => part.endsWith('.')), line.whole);
});

/** For each entry of the list: the user's, what One makes of it, and what Two makes of that by a part of it alone; `never`: what nobody ever had. */
const between = (a, b) => ({ [T]: { title: 'Cells', columns: [A], searchBuilderConfig: { logic: 'AND', criteria: [{ data: 'A', origData: 'obs_A_main', condition: 'between', value: [a, b], type: 'num' }] } } });
const search = (more) => ({ [T]: { title: 'Cells', columns: [A], ...more } });
const cells = (subset) => ({ ...plot({}), subset });
const where = (values) => [{ col: 'k', op: 'in', values }];
const TWO_AGENTS = {
    'config.range': [plot({}), plot({ colorMin: 5, colorMax: 30 }), plot({ colorMin: 5, colorMax: 30.5 }), /auto to 30/, [/default → “5 to 30”, changed again since/, /“5 to 30” \(by “One”\) → “5 to 30\.5”, yours was default/]],
    'config.search': [search({}), search({ searchText: 'a.b' }), search({ searchText: 'a.b', searchRegex: true }), /One”?\. .*as a pattern\. Changed/, [/"a\.b"\. Changed again since/, /"a\.b" as a pattern\. Before: "a\.b" \(by “One”\)\. Yours: none/]],
    'colors.palette': [f({ colors: { palette: 'Set1' } }), f({ colors: { palette: 'Dark2', start: 2 } }), f({ colors: { palette: 'Dark2', start: 4 } }), /Set1” from color [35]/, [/Set1.*Dark2” from color 3.*changed again since/, /Dark2” from color 3.*Dark2” from color 5/]],
    'color.palette': [plot({ color: { ...S, palette: 'Set1' } }), plot({ color: { ...S, palette: 'Dark2', start: 2 } }), plot({ color: { ...S, palette: 'Dark2', start: 4 } }), /Set1” from color [35]/, [/Set1.*Dark2” from color 3.*changed again since/, /Dark2” from color 3.*Dark2” from color 5/]],
    'criteria.condition': [between('1', '9'), between('5', '30'), between('5', '30.5'), /30\.5, 1|1, ?30|, 9, |30\.5, ?9/, [/A between 5,30\. Before: A between 1,9\. Changed again since/, /A between 5,30\.5\. Before: A between 5,30 \(by “One”\)\. Yours: A between 1,9\./]],
    'view.cells': [cells({ n: 100, where: where(['a']) }), cells({ n: 200, where: where(['b']) }), cells({ n: 300, where: where(['b']) }), /300 cells, filtered by k in \{a|200 cells, filtered by k in \{a|100 cells, filtered by k in \{b/, [/100 cells.*200 cells.*changed again since/, /200 cells.*300 cells/]],
};
test('what one line tells as one value is taken as one: each entry of the list has its case', async () => {
    const { TOLD_TOGETHER } = await load('utils/panel-summary.js');
    assert.deepEqual(Object.keys(TWO_AGENTS).sort(), Object.entries(TOLD_TOGETHER).flatMap(([of, groups]) => Object.keys(groups).map((name) => `${of}.${name}`)).sort());
});
for (const [name, [user, one, two, never, says]] of Object.entries(TWO_AGENTS)) {
    test(`two agents, one line of several settings: nothing is told that nobody had (${name})`, async () => {
        const w = page(user);
        await w.agent(one, 'One');
        await w.agent(two, 'Two');
        for (const [i, agent] of ['One', 'Two'].entries()) {
            const lines = [...w.notice(agent), ...await w.review(agent)].join(' | ');
            assert.doesNotMatch(lines, never, agent);
            assert.match(lines, says[i], agent);
        }
    });
}
test('a setting AnnZarro does not know is told as one text, and taken as one', async () => {
    const w = page(plot({ mystery: { a: 1, b: 1 } }));
    await w.agent(plot({ mystery: { a: 2, b: 2 } }), 'One');
    await w.agent(plot({ mystery: { a: 2, b: 3 } }), 'Two');
    const said = {};
    for (const agent of ['One', 'Two']) said[agent] = [...w.notice(agent), ...await w.review(agent)].join(' | ');
    for (const text of Object.values(said)) assert.doesNotMatch(text, /a 1, b 3/);
    assert.match(said.One, /“mystery: a 1, b 1” → “mystery: a 2, b 2”, changed again since/);
});

/* What several hands make of one value, step by step: the user's view, then each view with who brought it (null: the user). */
const R = (a, b, more = {}) => plot({ ...(a === undefined ? {} : { colorMin: a }), ...(b === undefined ? {} : { colorMax: b }), ...more });
const F = (a, b, more = {}) => ({ [T]: { title: 'Cells', columns: [A], ...more, searchBuilderConfig: { logic: 'AND', criteria: [{ data: 'A', origData: 'obs_A_main', condition: 'between', value: [a, b], type: 'num' }] } } });
const Q = (more = {}) => ({ [T]: { title: 'Cells', columns: [A], ...more } });
const N = (n, values, more = {}) => ({ ...plot(more), subset: { n, ...(values ? { where: [{ col: 'k', op: 'in', values }] } : {}) } });
const O = { hideOutliers: true }, L = { pageLength: 25 }, U = null, LOG = { color: { type: 'obs', key: 'n', column: '', log: true } };
const SEQUENCES = {
    'range': [R(), [R(5, 30, O), 'One'], [R(5, 100, O), U], [R(5, 100, { ...O, pointSize: 4 }), 'One'], [R(6, 100, { ...O, pointSize: 4 }), 'One']],
    'range, the user had 1 to 9': [R(1, 9), [R(5, 30), 'One'], [R(7, 30), U], [R(7, 30.5), 'One']],
    'condition': [Q(), [F('5', '30'), 'One'], [F('5', '100'), U], [F('5', '100', L), 'One'], [F('6', '100', L), 'One']],
    'condition, the user had 1 to 200': [F('1', '200'), [F('5', '30'), 'One'], [F('5', '100'), U], [F('5', '100', L), 'One'], [F('6', '100', L), 'One']],
    'cells': [plot({}), [N(100, ['a']), 'One'], [N(200, ['a']), U], [N(200, ['a'], { pointSize: 4 }), 'One'], [N(190, ['a'], { pointSize: 4 }), 'One']],
    'cells, the user had 500': [N(500), [N(100, ['a']), 'One'], [N(200, ['a']), U], [N(200, ['a'], { pointSize: 4 }), 'One'], [N(190, ['a'], { pointSize: 4 }), 'One']],
    'two agents, range': [R(), [R(5, 30), 'One'], [R(5, 30.5), 'Two']],
    'two agents, condition': [F('1', '9'), [F('5', '30'), 'One'], [F('5', '30.5'), 'Two']],
    'two agents, search': [Q(), [Q({ searchText: 'a.b' }), 'One'], [Q({ searchText: 'a.b', searchRegex: true }), 'Two']],
    'two agents, cells': [N(100, ['a']), [N(200, ['b']), 'One'], [N(300, ['b']), 'Two']],
    'two agents, a setting nobody knows': [plot({ mystery: { a: 1, b: 1 } }), [plot({ mystery: { a: 2, b: 2 } }), 'One'], [plot({ mystery: { a: 2, b: 3 } }), 'Two']],
    'two agents, the units of a range': [R(5, 30, LOG), [R(5, 40, LOG), 'One'], [R(5, 40, { ...LOG, colorRangeUnits: 'data' }), 'Two']],
    'size, one step': [plot({ autoPointSize: true, pointSize: 3 }), [plot({ autoPointSize: false, pointSize: 9 }), 'One']],
};
// and with a second agent where the user was
for (const [name, [first, ...steps]] of Object.entries(SEQUENCES)) if (steps.some(([, by]) => by === U)) SEQUENCES[`${name}; Two for the user`] = [first, ...steps.map(([v, by]) => [v, by || 'Two'])];
SEQUENCES['range, the user, then Two'] = [R(), [R(5, 30, O), 'One'], [R(5, 100, O), U], [R(6, 100, O), 'Two']];

/** What the notice and Review say after the first `n` steps; Review closes the notice, so each look has a page of its own. */
async function after(name, n) {
    const [user, ...steps] = SEQUENCES[name], out = {};
    for (const who of new Set(steps.slice(0, n).map(([, by]) => by).filter(Boolean))) {
        const w = page(user);
        for (const [v, by] of steps.slice(0, n)) await (by ? w.agent(v, by) : w.user(v));
        out[who] = [w.notice(who).join(' | ')];
        out[who].push((await w.review(who)).join(' | '));
    }
    return out;
}

/** The value a line gives as the one before, of the settings told as one. */
const beforeIn = (line) => (line.match(/(?:Color range|Cells shown|does not know): (.+?) (?:\(by “\w+”\) )?→/) || line.match(/Before: (.+?)\.(?: |$)/) || [])[1];
for (const [name, [, ...steps]] of Object.entries(SEQUENCES)) {
    test(`an agent's part is never told as the user's, and never dropped while it stands: ${name}`, async () => {
        // what the user had, in the words of the agent's first step on it
        const had = beforeIn((await after(name, 1)).One[1]);
        for (let n = 1; n <= steps.length; n += 1) {
            if (steps[n - 1][1] === U) continue;
            for (const [who, texts] of Object.entries(await after(name, n))) {
                for (const text of texts) {
                    const at = `${who} after step ${n}: ${text}`, lines = text.split(' | ');
                    const words = /^size/.test(name) ? /Point size/ : /Color range|Filter of|· criteria|Search of|Cells shown|does not know/;
                    assert.ok(lines.some((line) => words.test(line)), `named: ${at}`);
                    for (const line of lines) {
                        const before = beforeIn(line);
                        // the notice cuts a long value
                        const isTheirs = before === undefined || (had !== undefined && (before === had || (before.endsWith('…”') && had.startsWith(before.slice(0, -2)))));
                        assert.ok(isTheirs || /\(by “|could not be told/.test(line), `not the user's: ${line} (${at})`);
                    }
                }
            }
        }
    });
}
test('the first step stands beside a small one that came after the user, in the notice and in Review', async () => {
    for (const [name, first] of [['range', /Color range: default → “5 to 30”, changed again since/], ['range, the user had 1 to 9', /Color range: “1 to 9” → “5 to 30”, changed again since/],
        ['condition, the user had 1 to 200', /A between 5,30\. Before: A between 1,200\. Changed again since\./], ['cells', /“the default” → “100 cells, [^|]*, changed again since/], ['cells, the user had 500', /“500 cells” → “100 cells, [^|]*, changed again since/]]) {
        const said = (await after(name, SEQUENCES[name].length - 1)).One;
        for (const text of said) { assert.match(text, first); assert.match(text, /\(one step; what you had before could not be told\)/); }
    }
});

test('an entry of a list that also grew or shrank is told by the part of it that differs, and another agent\'s part never stands in it', async () => {
    const factors = (...partitionings) => ({ [G]: { title: 'Mine', partitionings } }), D = { type: 'obs', key: 'donor', column: '' };
    const w = page(factors({ source: S }));
    await w.agent(factors({ source: S, order: { by: 'size' } }, { source: D }), 'One');
    await w.agent(factors({ source: S, order: { by: 'size' }, unticked: ['c:a'] }, { source: D }), 'Two');
    assert.deepEqual(w.notice('One'), ['“Mine” Factors 1 · order · by: default → “size”', '“Mine” Factors, added: “source donor”']);
    assert.deepEqual(w.notice('Two'), ['“Mine” Factors 1, now hidden: “a”']);
    const both = page(factors({ source: S }));
    await both.agent(factors({ source: S, order: { by: 'size' } }), 'One');
    await both.agent(factors({ source: S, order: { by: 'size' }, unticked: ['c:a'] }, { source: D }), 'Two');
    assert.deepEqual(both.notice('Two'), ['“Mine” Factors 1, now hidden: “a”', '“Mine” Factors, added: “source donor”']);
    const less = page(factors({ source: D }, { source: S }));
    await less.agent(factors({ source: S, unticked: ['c:a'] }), 'One');
    assert.deepEqual(less.notice('One'), ['“Mine” Factors, “cluster”, now hidden: “a”', '“Mine” Factors, taken out: “source donor”']);
    const user = page(factors({ source: S }));
    await user.agent(factors({ source: S, order: { by: 'size' } }, { source: D }), 'One');
    await user.user(factors({ source: S, order: { by: 'size' }, unticked: ['c:a'] }, { source: D }));
    assert.deepEqual(user.notice('One'), ['“Mine” Factors 1 · order · by: default → “size”', '“Mine” Factors, added: “source donor”']);
    const moved = page(factors({ source: S }, { source: D }));
    await moved.agent(factors({ source: D, order: { by: 'size' } }, { source: S, unticked: ['c:a'] }), 'One');
    assert.deepEqual(moved.notice('One'), ['“Mine” Factors, “cluster”, now hidden: “a”', '“Mine” Factors, “donor” · order · by: default → “size”', '“Mine” Factors · order: “cluster, donor” → “donor, cluster”']);
    // two of one source: which is not known, so both are told whole
    const twins = page(factors({ source: S, order: { by: 'size' } }, { source: S }));
    await twins.agent(factors({ source: S, unticked: ['c:a'] }), 'One');
    assert.match(twins.notice('One').join(' | '), /taken out: .*order by size/);
    const column = (key, more = {}) => ({ type: 'gene', key, column: '', ...more }), genes = (...columns) => ({ 'gene-table-t': { title: 'Genes', columns } });
    const c = page(genes(column('g1')));
    await c.agent(genes(column('g1', { layer: 'counts' }), column('h')), 'One');
    assert.deepEqual(c.notice('One'), ['“Genes” Extra columns 1 · layer: default → “counts”', '“Genes” Extra columns, added: “h”']);
});

test('an entry that stands in another place now is told by what it is, not by a number, and an order by the names', async () => {
    const factors = (...partitionings) => ({ [G]: { title: 'Mine', partitionings } }), [D, E] = ['donor', 'site'].map((key) => ({ type: 'obs', key, column: '' }));
    const s = { source: S }, d = { source: D }, e = { source: E }, hid = { source: S, unticked: ['c:a'] };
    const set = (name, more) => ({ name, source: S, member: { levels: [name] }, ...more }), sets = (...list) => ({ 'cell-count-c': { title: 'Mine', x: { source: S }, sets: list } });
    const genes = (...columns) => ({ 'gene-table-t': { title: 'Genes', columns } }), column = (key, more) => ({ type: 'gene', key, column: '', ...more });
    for (const [user, next, lines] of [
        [factors(s), factors(d, hid), ['“Mine” Factors, “cluster”, now hidden: “a”', '“Mine” Factors, added: “source donor”']],
        [factors(s, d, e), factors(s, { source: E, unticked: ['c:a'] }), ['“Mine” Factors, “site”, now hidden: “a”', '“Mine” Factors, taken out: “source donor”']],
        [factors(s, d, e), factors(e, hid, d), ['“Mine” Factors, “cluster”, now hidden: “a”', '“Mine” Factors · order: “cluster, donor, site” → “site, cluster, donor”']],
        [factors(s, d), factors(d, s, e), ['“Mine” Factors · order: “cluster, donor” → “donor, cluster”', '“Mine” Factors, added: “source site”']],
        [factors(s, d), factors(s, { source: D, unticked: ['c:a'] }, e), ['“Mine” Factors 2, now hidden: “a”', '“Mine” Factors, added: “source site”']],
        // two of one name: the kind says which
        [factors(s, { source: { ...S, type: 'gene' } }), factors(d, s, { source: { ...S, type: 'gene' }, unticked: ['c:a'] }), ['“Mine” Factors, “cluster (gene)”, now hidden: “a”', '“Mine” Factors, added: “source donor”']],
        [genes(column('g1')), genes(column('h'), column('g1', { layer: 'counts' })), ['“Genes” Extra columns, “g1” · layer: default → “counts”', '“Genes” Extra columns, added: “h”']],
    ]) {
        const w = page(user);
        await w.agent(next);
        assert.deepEqual(w.notice(), lines);
    }
    // a name the user gave says it, unless two have it
    const w = page(sets(set('Mine one'), set('Other')));
    await w.agent(sets(set('New'), set('Mine one', { shade: 1 }), set('Other')));
    assert.match(w.notice().join(' | '), /Sets, “Mine one” · “shade”/);
});
