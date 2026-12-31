// "Every dataset I can open" in the agent's row (static/js/agents/every-dataset.js).
//
// Run: `node --test annzarro/tests/js/agents-every-dataset.test.mjs` (node >= 18).
import test, { beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { install } from './agents-minidom.mjs';
const { everyLines } = await import('../../../static/js/agents/every-dataset.js');

const text = (nodes) => nodes.map((n) => n.textContent).join('|');
const settle = () => new Promise((resolve) => setImmediate(resolve));
const grant = (over = {}) => ({ id: 'a1', name: 'Agent', way: 'encrypted', datasets: [], version: '1', every: null, ...over });
const later = new Date(Date.now() + 3 * 24 * 60 * 60 * 1000);      // another day than today, whenever this runs: of today the row says the time alone
const lines = (over, policy = { every_dataset: true }) => text(everyLines(grant(over), { act() {}, policy, names: {} }, null));

beforeEach(() => { install(); });
afterEach(() => { delete globalThis.document; });

test('the row says until when, what stays out and what was used, and offers it to no agent that came by a one-time code', () => {
    assert.equal(lines({ way: undefined }), '');
    assert.equal(lines({}, {}), '');
    assert.match(lines({}), /Every dataset I can open/);
    assert.match(lines({}), /Keep datasets out/, 'also before the rule is set');
    const read = ['/d/x.zarr'];
    const on = lines({ every: { until: later.toISOString(), begun: true, out: 2, used: 7, read } });
    assert.match(on, new RegExp(`Can read every dataset you can open, until ${later.getDate()} ${later.toLocaleString('en-US', { month: 'short' })} .*Renew for 7 days.*Only the ones I name.*Kept out: 2 datasets.*Used: x\\.zarr.*Take away this dataset.*Show all 7 it used`));
    const crossed = lines({ every: { until: later.toISOString(), begun: true, out: 0, used: 1, read }, agent_calls: { [read[0]]: 'lab/x.zarr' } });
    assert.match(crossed, /Used: x\.zarr.*The agent calls it .?lab\/x\.zarr.?\..*Take away/);
    const over = lines({ every: { until: null, begun: true, out: 1, used: 1, read } });
    assert.match(over, /No longer reads every dataset you can open\..*Kept out: 1 dataset/);
    assert.doesNotMatch(over, /Renew|Used|Only the ones/);
    const before = lines({ every: { until: null, begun: false, out: 1, used: 0, read: [] } });
    assert.match(before, /Every dataset I can open.*Kept out: 1 dataset/);
    assert.doesNotMatch(before, /No longer reads|Can read/);
});

test('the question says that what the agent may do without asking counts there too, for an agent that has such a level', async () => {
    for (const [level, said] of [['ask', false], ['add', true], ['change', true]]) {
        const card = globalThis.document.createElement('div');
        const nodes = everyLines(grant({ level }), { act() {}, policy: { every_dataset: true }, names: {}, everyFound: async () => ({ count: 2, complete: true, left_out: false }) }, card);
        [...nodes[0].querySelectorAll('button')].find((b) => b.textContent.startsWith('Every dataset I can open')).listeners.click[0]({ stopPropagation() {} });
        await settle();
        assert.match(card.textContent, /read every dataset you can open here, now and later\?/);
        assert.equal(card.textContent.includes('What it may do without asking counts for these datasets too, while one is open.'), said, level);
    }
    const card = globalThis.document.createElement('div');
    const nodes = everyLines(grant({ level: 'add', images: { now: { datasets: {}, others: null, ruled: 'level' }, lifted: true } }), { act() {}, policy: { every_dataset: true }, names: {}, everyFound: async () => ({ count: 2, complete: true, left_out: false }) }, card);
    [...nodes[0].querySelectorAll('button')].find((b) => b.textContent.startsWith('Every dataset I can open')).listeners.click[0]({ stopPropagation() {} });
    await settle();
    assert.match(card.textContent, /counts for these datasets too: their images are drawn without asking\./);
    assert.doesNotMatch(card.textContent, /Images ask each time/);
});

test('while the rule holds, one choice of Images is there for all of them, within what the administrator allows', async () => {
    const sent = [];
    const select = (images, policy, until = later.toISOString()) => {
        const ctx = { policy: { every_dataset: true, ...policy }, names: {}, act: (id, call) => call({ everyImages: (...a) => sent.push(a) }) };
        const nodes = everyLines(grant({ every: { until, begun: true, out: 0, used: 0, read: [], images } }), ctx, null);
        return [nodes[0].querySelector('select'), text(nodes), nodes];
    };
    const options = (node) => [...node.querySelectorAll('option')].map((o) => [o.attrs.value, o.attrs.selected !== undefined]);
    const [all, words, nodes] = select('ask', { images: 'on' });
    assert.deepEqual(options(all), [['off', false], ['ask', false], ['follow', true], ['on', false]]);
    assert.match(words, /Images of all of them.*Off.*Ask each time.*Always.*Images can show the names of groups, numbers and the values of single cells\..*Also datasets that are added later/);
    all.value = 'on';
    all.listeners.change[0]();
    assert.deepEqual(sent, [], 'Always asks first');
    nodes.map((n) => n.querySelector('.session-card-ask')).find(Boolean).all().find((n) => n.tagName === 'BUTTON').click();
    await new Promise((r) => setImmediate(r));
    assert.deepEqual(sent, [['a1', 'on', '1']]);
    assert.deepEqual(options(select('on', { images: 'ask' })[0]), [['off', false], ['ask', true]]);
    assert.ok(!select('on', { images: 'off' })[0] && !select('on', { images: 'on' }, null)[0]);
});

test('the way back says what it does while the rule holds', async () => {
    for (const [until, words] of [[later.toISOString(), 'Let the agent read it'], [null, 'No longer keep out']]) {
        const sent = [];
        const ctx = { policy: { every_dataset: true }, names: {}, everyLists: async () => ({ out: ['/d/y.zarr'], used: [], dataset_names: { '/d/y.zarr': 'lab/y.zarr' }, marks: { '/d/y.zarr': 'a1' } }),
            act: (id, call) => call({ letBack: (...a) => sent.push(a) }) };
        const [row] = everyLines(grant({ id: `g${words.length}`, every: { until, begun: true, out: 1, used: 0, read: [] } }), ctx, null);
        const list = row.querySelector('details');
        assert.doesNotMatch(row.textContent, /y\.zarr/, 'asked for when it is opened');
        list.open = true;
        list.listeners.toggle[0]();
        await settle();
        assert.match(list.textContent, new RegExp(`lab/y\\.zarr.*${words}`));
        list.querySelector('button').listeners.click[0]();
        assert.deepEqual(sent[0].slice(1), [['a1'], '1']);
    }
});

test('the first question says that every picture and every change asks, and offers nothing wider', async () => {
    const { allowChoices, asksWords } = await import('../../../static/js/agents/allow-choices.js');
    for (const images of ['on', 'ask', 'off']) {
        const policy = { images, every_dataset: true };
        const { nodes, none } = allowChoices({ datasets: [{ path: 'a.zarr', label: 'a.zarr' }], policy, more() {} });
        assert.equal(asksWords(policy).textContent, images === 'off' ? 'It gets no pictures: images are switched off here. It asks you before every change.' : 'It asks you before every picture and every change.');
        assert.equal(text(nodes).includes('every picture leave'), images !== 'off');
        assert.deepEqual(nodes.flatMap((n) => [...n.querySelectorAll('input'), ...n.querySelectorAll('select')]).map((n) => n.attrs.id), ['agents-allow-ds-0', 'agents-allow-view']);
        assert.equal(none, false);
    }
});

test('with no dataset open there is nothing to allow, and the question says how to name one', async () => {
    const { allowChoices } = await import('../../../static/js/agents/allow-choices.js');
    const { nodes, none } = allowChoices({ datasets: [], policy: { every_dataset: true }, more() {} });
    assert.equal(none, true);
    assert.match(text(nodes), /Open a dataset first, or choose some: an agent can only read the datasets you name here\..*Choose datasets/);
});

test('the question in the row says how many datasets it reaches before it is answered, and all users where that is so', async () => {
    const answers = [[async () => ({ count: 1, complete: true, left_out: false }), /AnnZarro found 1 dataset\.$/],
        [async () => ({ count: 3, complete: false, left_out: true }), /AnnZarro found 3 datasets; the search stopped at its limit, others are not included\. .*by name\.$/],
        [async () => { throw new Error('no answer'); }, /AnnZarro could not say how many there are\.$/]];
    for (const [everyFound, words] of answers) {
        const card = globalThis.document.createElement('div'), sent = [];
        const policy = { every_dataset: true, every_of_all_users: true };
        const rows = everyLines(grant(), { act: (...a) => sent.push(a), policy, names: {}, everyFound }, card);
        const press = rows.flatMap((n) => [...n.querySelectorAll('button')]).find((b) => b.textContent.startsWith('Every dataset I can open'));
        press.listeners.click[0]();
        const said = () => card.querySelector('span').textContent;
        assert.match(said(), /You are an administrator: these are the datasets of all users\. AnnZarro is counting your datasets…$/);
        await settle();
        assert.match(said(), words);
        assert.equal(sent.length, 0);
    }
});
