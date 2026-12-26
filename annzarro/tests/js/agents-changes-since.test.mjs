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
const view = (configs) => ({ layout: { hierarchy: Object.keys(configs).filter((id) => !configs[id]._closed).map((id) => ({ type: 'tile', id })), panelConfigs: configs } });
const quote = (f) => f && f.criteria && f.criteria.length ? f.criteria.map((c) => `${c.data} ${c.condition} ${c.value}`).join(' and ') : null;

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
            const said = Object.keys(w.next).map((id) => ({ panel: id, filter: ['old', 'new'].map((_, i) => quote([was, will][i].layout.panelConfigs[id]?.searchBuilderConfig)), search: null })).filter(({ filter: [a, b] }) => a !== b);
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
    assert.ok(!one.some((l) => l.includes('Point size: ')) || one.some((l) => l.includes('as it was before')), `its size does not stand any more: ${one.join(' | ')}`);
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
        const { viewWithout } = await load('utils/view-without.js');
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
