/**
 * A set can hold lists of thousands, and the page compares them while the user waits: twice as many entries may be about twice the work, never four times.
 * Counted, not timed: how often the engine ran each function and block of AnnZarro's own files.
 */
import assert from 'node:assert/strict';
import { Session } from 'node:inspector/promises';
import test from 'node:test';

// from before the code is loaded: what runs optimised by then is not counted
const session = new Session();
session.connect();
await session.post('Profiler.enable');
await session.post('Profiler.startPreciseCoverage', { callCount: true, detailed: true });

const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));
await load('panels/registrations.js');
const { diffViews } = await load('utils/view-diff.js');
const { changeTold } = await load('agents/proposal-check.js');
const { changesSince } = await load('agents/changes-since.js');

/** How often anything of static/js ran in `run`. */
async function work(run) {
    await session.post('Profiler.takePreciseCoverage');          // from here on
    await run();
    const { result } = await session.post('Profiler.takePreciseCoverage');
    return result.filter(({ url }) => url.includes('/static/js/')).flatMap(({ functions }) => functions.flatMap(({ ranges }) => ranges)).reduce((sum, { count }) => sum + count, 0);
}

const MANY = 3000;
const K = { type: 'obs', key: 'k', column: '' };
const list = (n, of) => Array.from({ length: n }, (_, i) => of(i));
const view = (configs) => ({ layout: { hierarchy: Object.keys(configs).map((id) => ({ type: 'tile', id })), panelConfigs: configs } });
const grouping = (more) => view({ 'cell-grouping-g': { title: 'G', partitionings: [{ source: K }], ...more } });
const hex = (i) => `#${(i * 5003 % 0xffffff).toString(16).padStart(6, '0')}`;
/** The same `n` numbers, in another order for each `p`. */
const turned = (n, p) => (i) => (p === 'B' ? n - 1 - i : i);
/** Each kind of list: a view with `n` entries, all of them others, or in other places, for another `p`. */
const KINDS = {
    'hidden levels': (n, p) => view({ 'cell-grouping-g': { title: 'G', partitionings: [{ source: K, unticked: list(n, (i) => `c:${p}${i}`) }] } }),
    'names of groups': (n, p) => grouping({ groupOverrides: list(n, (i) => ({ name: `${p}${i}`, key: [`c:${p}${i}`], label: `${p}${i} x` })) }),
    'names that change places': (n, p) => grouping({ groupOverrides: list(n, (i) => ({ name: `g${i}`, key: [`c:${p}${i}`], label: `n${turned(n, p)(i)}` })) }),
    'names of groups over one long list': (n, p) => view({ 'cell-grouping-g': { title: 'G', partitionings: [{ source: K, ticked: list(n, (i) => `c:${p}${i}`) }],
        groupOverrides: list(n, (i) => ({ name: `g${i}`, key: [`@${i}`], label: `n${i}` })) } }),
    'colors of groups': (n, p) => grouping({ groupOverrides: list(n, (i) => ({ name: `${p}${i}`, key: [`c:${p}${i}`], color: '#ff0000' })) }),
    'colors that all differ': (n, p) => grouping({ groupOverrides: list(n, (i) => ({ name: `g${i}`, key: [`c:${i}`], color: hex(i + (p.charCodeAt(0) - 65) * n) })) }),
    genes: (n, p) => view({ 'gene-signature-s': { title: 'Mine', genes: list(n, (i) => `${p}${i}`) } }),
    conditions: (n, p) => view({ 'cell-table-t': { title: 'T', columns: [], searchBuilderConfig: { logic: 'OR',
        criteria: list(n, (i) => ({ data: 'k', origData: 'obs_k_main', type: 'string', condition: '=', value: [`${p}${i}`] })) } } }),
    columns: (n, p) => view({ 'cell-table-t': { title: 'T', columns: list(n, (i) => ({ type: 'obs', key: `${p}${i}`, column: '' })) } }),
    'columns with another layer': (n, p) => view({ 'gene-table-t': { title: 'T', columns: list(n, (i) => ({ type: 'gene', key: `g${i}`, column: '', layer: p })) } }),
    'columns that also grew': (n, p) => view({ 'gene-table-t': { title: 'T', columns: list(n + p.charCodeAt(0) - 65, (i) => ({ type: 'gene', key: `g${i}`, column: '', layer: p })) } }),
    sections: (n, p) => view({ 'cell-gene-c': { title: 'C', sections: list(n, (i) => ({ gene: `${p}${i}` })) } }),
    'sections with a title': (n, p) => view({ 'cell-gene-c': { title: 'C', sections: list(n, (i) => ({ title: `s${i}`, gene: `${p}${i}` })) } }),
    'sections of one title': (n, p) => view({ 'cell-gene-c': { title: 'C', sections: list(n, (i) => ({ title: 's', gene: `g${turned(n, p)(i) + (p === 'C' ? 1 : 0)}` })) } }),
};

for (const [kind, make] of Object.entries(KINDS)) {
    test(`twice as many entries are not four times the work: ${kind}`, async () => {
        const shown = new Map(list(MANY, (i) => [`group ["c:${i}"]`, hex(i)]));
        const compare = async (from, to) => diffViews({ view: from, shown: () => shown }, { view: to, origin: 'proposal' });
        const all = (n) => work(async () => {
            const [a, b, c] = ['A', 'B', 'C'].map((p) => make(n, p));
            const step = async (grant, before, after) => ({ grant, name: grant, said: [], before, after, told: changeTold(await compare(before, after), [], { view: before }, { view: after }, []) });
            const [other, mine] = [await step('Two', a, b), await step('One', b, c)];
            assert.ok(mine.told.filters.length + mine.told.others.length, 'something is told');
            await changesSince({ changes: [other, mine], shown: [mine], now: make(n, 'C'), compare });
        });
        await all(10);          // what is worked out once for a page is not counted
        const [half, whole] = [await all(MANY / 2), await all(MANY)];
        assert.ok(whole < 2.5 * half, `${MANY / 2} entries: ${half}, ${MANY}: ${whole}, ${(whole / half).toFixed(1)} times`);
    });
}
