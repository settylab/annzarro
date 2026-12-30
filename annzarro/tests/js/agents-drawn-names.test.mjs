// The names an agent's plot gives, before it is drawn and before it is added (static/js/agents/drawn-names.js).
// Run: `node --test annzarro/tests/js/agents-drawn-names.test.mjs`.
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));
beforeEach(() => { install(); });
afterEach(() => { delete globalThis.document; });

const factor = (labels) => ({ source: { type: 'obs', key: 'condition' }, labels });
const setOf = (configs) => ({ view: { layout: { hierarchy: Object.keys(configs).map((id) => ({ type: 'tile', id })), panelConfigs: configs } } });
const COUNT = { id: 'cell-count-A', type: 'cell-count', title: 'Counts' };
const count = (config) => setOf({ [COUNT.id]: { title: 'Counts', ...config } });
const names = async (document, panel = COUNT) => { await load('panels/registrations.js'); return (await load('agents/drawn-names.js')).namesOfPlot(document, panel).map(([line]) => line); };

for (const [at, config] of [['x', { x: factor({ 'c:Control': 'Treated' }) }], ['y', { y: factor({ 'c:Control': 'Treated' }) }], ['split', { split: factor({ 'c:Control': 'Treated' }) }],
    ['value', { value: { kind: 'top_level', factor: factor({ 'c:Control': 'Treated' }) } }]]) {
    test(`a group renamed in ${at} of a Cell Count is named`, async () => {
        assert.deepEqual(await names(count(config)), ['“Control” is called “Treated” here']);
    });
}

test('the names of a grouping the plot reads are said with its title', async () => {
    const plot = { id: 'cell-plot-A', type: 'cell-plot' };
    const document = setOf({ 'cell-plot-A': { title: 'UMAP', color: { type: 'cell-group', key: 'cell-grouping-A', column: '' } },
        'cell-grouping-A': { title: 'Groups', partitionings: [factor({ 'c:Control': 'Treated' })] } });
    assert.deepEqual(await names(document, plot), ['“Groups”: “Control” is called “Treated” here']);
});

test('groups that change names come first, and one shown without a name is told', async () => {
    const lines = await names(count({ x: factor({ ...Object.fromEntries(Array.from({ length: 9 }, (_, i) => [`c:g${i}`, `n${i}`])), 'c:Blank': ' ', 'c:Control': 'Treated', 'c:Treated': 'Control' }) }));
    assert.deepEqual(lines.slice(0, 2), ['“Control” is called “Treated” here', '“Treated” is called “Control” here']);
    assert.ok(lines.includes('“Blank” is shown without a name here'));
    assert.equal(lines.length, 12);
});

const LONG = Object.fromEntries(Array.from({ length: 9 }, (_, i) => [`c:g${i}`, `n${i}`]));
const settle = async () => { for (let i = 0; i < 8; i += 1) await null; };

/** One look at a drawing: `look(id, read)` fills a new line beside a new button. */
async function looks() {
    await load('panels/registrations.js');
    const { fillNames } = await load('agents/drawn-names.js');
    const { h } = await load('agents/dom.js');
    return (id, read, { plots = [COUNT], off = false } = {}) => {
        const mount = h('div'), button = h('button');
        button.disabled = off;
        fillNames(mount, { drawing: { id, panels: plots }, plots, buttons: [button], read });
        return { mount, button };
    };
}

test('the button is shut until the names are known, and the drawing is asked for once however often its card is drawn', async () => {
    const look = await looks();
    let asked = 0;
    const read = async () => { asked += 1; return count({ x: factor(LONG) }); };
    const first = look('d-long', read), meanwhile = look('d-long', read);
    assert.ok(first.button.disabled && meanwhile.button.disabled);
    await settle();
    for (const { mount, button } of [first, meanwhile, look('d-long', read)]) {
        assert.ok(!button.disabled);
        assert.match(mount.textContent, /“g3” is called “n3” here.*and 5 more/s);
    }
    assert.equal(asked, 1);
});

test('names that cannot be read are told, the button stays open at the next drawing of the card, and after half a minute it is asked again', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const look = await looks();
    let asked = 0;
    const read = async () => { asked += 1; if (asked === 1) throw new Error('gone'); return count({ x: factor({ 'c:Control': 'Treated' }) }); };
    const first = look('d-gone', read);
    assert.ok(first.button.disabled, 'shut at first');
    await settle();
    assert.ok(!first.button.disabled);
    assert.match(first.mount.textContent, /could not be read/);
    const second = look('d-gone', read);
    assert.ok(!second.button.disabled);
    assert.match(second.mount.textContent, /could not be read/);
    assert.equal(asked, 1);
    t.mock.timers.tick(30000);
    const third = look('d-gone', read);
    assert.ok(!third.button.disabled, 'it is open already');
    await settle();
    assert.equal(asked, 2);
    assert.match(third.mount.textContent, /“Control” is called “Treated” here/);
    assert.doesNotMatch(third.mount.textContent, /could not be read/);
});

test('settings the sentences cannot be made of are told at every drawing of the card, which stands', async () => {
    const look = await looks();
    const odd = { get view() { throw new Error('odd'); } };
    for (let i = 0; i < 2; i += 1) {
        const { mount, button } = look('d-odd', async () => odd);
        await settle();
        assert.match(mount.textContent, /could not be read/);
        assert.ok(!button.disabled);
    }
});

for (const [what, document] of [['the plot is not in its settings', setOf({})], ['the table that filters it is not', count({ x: factor({ 'c:Control': 'Treated' }), tableFilter: 'cell-table-gone' })]]) {
    test(`where ${what}, that is told`, async () => {
        const { mount, button } = (await looks())(`d-${what}`, async () => document);
        await settle();
        assert.match(mount.textContent, /could not be read/);
        assert.ok(!button.disabled);
    });
}

test('an answer that does not come is told after five seconds, a late one still shows the names, and a button off for another reason stays off', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const look = await looks();
    let answer;
    const answered = new Promise((done) => { answer = done; });
    const { mount, button } = look('d-late', () => answered), other = look('d-late', () => answered, { off: true });
    t.mock.timers.tick(4999);
    assert.ok(button.disabled);
    t.mock.timers.tick(1);
    assert.ok(!button.disabled && other.button.disabled);
    assert.match(mount.textContent, /could not be read/);
    answer(count({ x: factor({ 'c:Control': 'Treated' }) }));
    await settle();
    assert.doesNotMatch(mount.textContent, /could not be read/);
    assert.match(mount.textContent, /“Control” is called “Treated” here/);
    assert.ok(other.button.disabled);
});

test('two groups that trade names stay in sight, however many names another plot gives', async () => {
    const look = await looks(), second = { id: 'cell-count-B', type: 'cell-count', title: 'Second' };
    const document = setOf({ [COUNT.id]: { title: 'Counts', x: factor(LONG) }, [second.id]: { title: 'Second', x: factor({ 'c:Control': 'Treated', 'c:Treated': 'Control' }) } });
    const { mount } = look('d-two', async () => document, { plots: [COUNT, second] });
    await settle();
    const [first, next] = mount.querySelectorAll('li');
    assert.equal(first.textContent, '“Second”: “Control” is called “Treated” here');
    assert.equal(next.textContent, '“Second”: “Treated” is called “Control” here');
    assert.match(mount.textContent, /and 7 more/);
});

test('a drawing that names no plot, or has no settings, is told as not read', async () => {
    const look = await looks();
    for (const [id, document, plots] of [['d-none', count({}), []], ['d-empty', null, [COUNT]]]) {
        const { mount, button } = look(id, async () => document, { plots });
        await settle();
        assert.match(mount.textContent, /could not be read/);
        assert.ok(!button.disabled);
    }
});

test('a page full of drawings, painted again and again, asks for each once', async () => {
    const look = await looks(), asked = [];
    for (let i = 0; i < 3; i += 1) {
        for (let n = 0; n < 60; n += 1) look(`d-full-${n}`, async (id) => { asked.push(id); return count({}); });
        await settle();
    }
    assert.equal(asked.length, 60);
    assert.equal(new Set(asked).size, 60);
});
