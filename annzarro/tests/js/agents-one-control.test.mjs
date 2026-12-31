// The agent's row: what it may do without asking, what is held back, and the one control that changes it.
// The words on each dataset's images come from `grant.images`, the server's own answer; test_agent_level_images.py holds that to real requests.
// Run: `node --test annzarro/tests/js/agents-one-control.test.mjs`.
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));
const PAGE = 'a'.repeat(16);
const OTHER = 'b'.repeat(16);
const [A, B, C, D, E] = ['a', 'b', 'c', 'd', 'e'].map((n) => `/data/${n}.zarr`);
const CELLS = 'which cells are shown';
const UNTIL = 'Until this tab is closed or reloaded.';
const READS = 'It then reads column, gene and group names, which can be sample or patient ids, group sizes and ranges.';

beforeEach(() => { install(); });
afterEach(() => { delete globalThis.document; });

const stand = (words, others = null, added = 'ask', ruled = added) => ({ datasets: Object.fromEntries(words.map((word, i) => [[A, B, C, D, E][i], word])), others, added, ruled });

/** A row as the server gives it, `added` for a dataset it gets next: `now` and `level` are words for the datasets a, b, … in turn. */
function grantOf({ now, others = null, byLevel = now.map((w) => (w === 'ask' ? 'level' : w)), othersByLevel = others === 'ask' ? 'level' : others, added = now.includes('level') ? 'level' : 'ask', ...over }) {
    const datasets = now.map((_, i) => [A, B, C, D, E][i]);
    const level = over.level ?? 'ask';
    return { id: 'g1', name: 'Claude', version: 'v1', datasets, level, level_page: level === 'ask' ? null : PAGE, max_level: 'change', see_view: true, page: 'here',
        scopes: Object.fromEntries(datasets.map((d) => [d, { images: 'ask', values: true }])),
        images: { now: stand(now, others, added), by_level: stand(byLevel, othersByLevel), lifted: now.includes('level') || others === 'level' }, ...over };
}
const context = (over = {}) => ({ pageId: PAGE, openPath: null, names: {}, policy: { images: 'on', values: true }, ownsSettings: false, everyFound: async () => ({ count: 14, complete: true }), ...over });

async function glance(grant, ctx = {}) {
    const { host } = await drawn(grant, ctx);
    const lines = host.childNodes.filter((n) => n.className === 'small agents-reach').map((n) => n.textContent);
    for (const n of host.querySelector('.agents-glance').childNodes) if (n.tagName === 'DT') lines.push(n.textContent); else lines[lines.length - 1] += ` ${n.textContent}`;
    return lines;
}
async function drawn(grant, ctx = {}, lines = 'levelLines') {
    const draw = (await load('agents/panel-levels.js'))[lines];
    const host = globalThis.document.createElement('div');
    host.append(...draw(grant, context(ctx), host));
    const buttons = () => host.all().filter((n) => n.tagName === 'BUTTON');
    return { host, buttons, press: async (text) => { buttons().find((b) => b.textContent.startsWith(text)).click(); await new Promise((r) => setImmediate(r)); },
        choices: () => buttons().filter((b) => b.dataset.level).map((b) => [b.textContent, b.getAttribute('aria-pressed') === 'true', !!b.disabled]) };
}

const adding = (grant, ctx) => drawn(grant, ctx, 'addLine');

// state -> [the row, the context, the lines]. The same names stand in the trial of permissions.
const ALWAYS = (what) => `Always: images of ${what}, also after this tab is closed. Take back`;
const STILL = 'After “Take back” they may still be drawn, by the choice above.';
const TABLE = {
    'nothing chosen': [{ now: ['ask', 'ask'] }, {}, [`Asks: images of all 2 datasets, panels it adds, changes to your view, ${CELLS}`]],
    'a level to add, here': [{ now: ['level', 'level'], level: 'add' }, {}, [`Images: all 2 datasets. ${UNTIL}`, `Asks: changes to your view, ${CELLS}`]],
    'a level to change, here': [{ now: ['level', 'level'], level: 'change' }, {}, [`Images: all 2 datasets. ${UNTIL}`, `Asks: ${CELLS}`]],
    'a level in another tab': [{ now: ['level'], level: 'change', level_page: OTHER }, {}, ['Images: its one dataset. Until the other tab is closed or reloaded.', `Asks: ${CELLS}`]],
    'a level and an Always together': [{ now: ['level', 'level', 'always'], level: 'change' }, {}, [`Images: “a.zarr” and “b.zarr”. ${UNTIL}`, `${ALWAYS('“c.zarr”')}${STILL}`, `Asks: ${CELLS}`]],
    'a level, one set apart, one off': [{ now: ['level', 'level', 'ask', 'off'], level: 'add' }, {},
        [`Images: “a.zarr” and “b.zarr”. ${UNTIL}`, `Asks: images of “c.zarr”, changes to your view, ${CELLS}`, 'Off: images of “d.zarr”']],
    'Always alone, no level': [{ now: ['always', 'ask'] }, {}, [ALWAYS('“a.zarr”'), `Asks: images of “b.zarr”, panels it adds, changes to your view, ${CELLS}`]],
    'every dataset, a level': [{ now: ['level', 'level'], others: 'level', level: 'change' }, {}, [`Images: every dataset you can open, and new ones. ${UNTIL}`, `Asks: ${CELLS}`]],
    'every dataset, a level, one off': [{ now: ['level', 'off'], others: 'level', level: 'change' }, {},
        [`Images: every dataset you can open but one you set apart, and new ones. ${UNTIL}`, `Asks: ${CELLS}`, 'Off: images of “b.zarr”']],
    'every dataset set apart, one Always': [{ now: ['always', 'ask'], others: 'ask', level: 'add' }, {},
        [UNTIL, ALWAYS('“a.zarr”'), `Asks: images of “b.zarr” and every other dataset it can read, changes to your view, ${CELLS}`]],
    'a level whose question did not name the images': [{ now: ['ask'], level: 'add', level_page: OTHER }, {}, ['Until the other tab is closed or reloaded.', `Asks: images of “a.zarr”, changes to your view, ${CELLS}`]],
    'more than three set apart': [{ now: ['level', 'ask', 'ask', 'ask', 'ask'], level: 'change' }, {}, [`Images: “a.zarr”. ${UNTIL}`, `Asks: images of “b.zarr”, “c.zarr”, “d.zarr” and 1 more, ${CELLS}`]],
    'Values and the view held back': [{ now: ['level', 'level'], level: 'change', see_view: false, scopes: { [A]: { images: 'ask', values: false }, [B]: { images: 'ask', values: true } } }, {},
        [`Images: all 2 datasets. ${UNTIL}`, `Asks: ${CELLS}`, 'Off: Values of 1 dataset']],
    'the administrator lets it add': [{ now: ['level'], level: 'add', max_level: 'add' }, {}, [`Images: its one dataset. ${UNTIL}`, `Asks: ${CELLS}`, 'Limited: by your administrator: changing your view asks']],
    'the administrator lets it do nothing': [{ now: ['ask'], max_level: 'ask' }, {}, [`Asks: images of “a.zarr”, ${CELLS}`, 'Limited: by your administrator: adding panels and changing your view ask']],
    'the administrator has images ask': [{ now: ['ask'], level: 'add' }, { policy: { images: 'ask', values: true } }, [UNTIL, `Asks: changes to your view, ${CELLS}`, 'Limited: by your administrator: images ask each time']],
    'no images on this site, for who sets it': [{ now: ['off'], level: 'change' }, { policy: { images: 'off', values: false }, ownsSettings: true },
        [UNTIL, `Asks: ${CELLS}`, 'Limited: by this AnnZarro’s settings: no images (agent.images), no Values (agent.values)']],
};

for (const [state, [row, ctx, lines]] of Object.entries(TABLE)) {
    test(`at one glance: ${state}`, async () => assert.deepEqual(await glance(grantOf(row), ctx), lines));
}

test('the choices under the cap: the one that holds is pressed and says so, also of another tab, and none is given by an arrow key', async () => {
    const at = async (row, ctx) => (await drawn(grantOf({ now: ['ask'], ...row }), ctx)).choices();
    assert.deepEqual(await at({}), [['nothing · now', true, false], ['draw images and add panels', false, false], ['draw images and change my view', false, false]]);
    assert.deepEqual(await at({ level: 'add', now: ['level'], max_level: 'add' }), [['nothing', false, false], ['draw images and add panels · now', true, false]]);
    assert.deepEqual(await at({ max_level: 'ask' }), [['nothing · now', true, false]]);
    assert.deepEqual(await at({ now: ['always'] }), [['nothing else · now', true, false], ['add panels', false, false], ['change my view', false, false]], 'images are drawn always already');
    assert.deepEqual((await at({}, { policy: { images: 'ask' } })).map((c) => c[0]), ['nothing · now', 'add panels', 'change my view']);
    assert.deepEqual((await at({ level: 'change', level_page: OTHER, now: ['level'] })).map((c) => c[0]), ['nothing', 'draw images and add panels', 'draw images and change my view · in another tab']);
    assert.deepEqual((await at({ level: 'add', level_page: OTHER })).map((c) => c[0]), ['nothing', 'add panels · in another tab', 'draw images and change my view'], 'its question did not name the images');
    assert.ok((await at({ paused: true })).every((c) => c[2]));
    const { host } = await drawn(grantOf({ now: ['ask'] }));
    assert.ok(!host.all().some((n) => n.tagName === 'INPUT' || /radio/.test(n.getAttribute('role') || '')));
});

/** The question's lines in front, and what is under More. */
const asked = (host) => { const box = host.querySelector('.agents-may-question'); const more = box.querySelector('details'); return [box.childNodes.filter((n) => n !== more).map((n) => n.textContent), more.textContent]; };
const LEAVES = 'They go to the company that runs its model and cannot be called back. They can show values of single cells, also where Values are off.';
const ENDS = 'This ends when the tab closes or reloads, or when you take it back.';

test('a wider choice is asked once; in front stands how far it reaches, where images go, what it does with the view and when it ends; Cancel sends nothing', async () => {
    const sent = [];
    const ctx = { chooseLevel: async (grant, level, images) => sent.push([level, images]) };
    const { host, press } = await drawn(grantOf({ now: ['ask', 'ask', 'ask', 'off'], byLevel: ['level', 'level', 'ask', 'off'], others: 'ask' }), ctx);
    await press('draw images and add panels');
    await new Promise((r) => setImmediate(r));
    const [front, more] = asked(host);
    assert.deepEqual(front, ['Let agent“Claude” do this?', 'It may draw images of every dataset you can open but 2 you set apart (AnnZarro found 14), and of new ones, without asking: of anything in them, not only what you see now.',
        LEAVES, 'It may add panels, closed, without asking.', ENDS]);
    for (const part of ['It still asks: images of “c.zarr”, which cells are shown, names and colors in use.', 'Off: images of “d.zarr”.', 'pause or revoke the agent, or lock AnnZarro', 'is not given any more']) assert.ok(more.includes(part), `${part}\n${more}`);
    await press('Cancel');
    assert.deepEqual(sent, []);
    await press('draw images and change my view');
    assert.equal(asked(host)[0][3], 'It may change your view at once, without asking.');
    await press('Allow until this tab closes');
    assert.deepEqual(sent, [['change', true]]);
    await press('nothing');
    assert.deepEqual(sent.slice(1), [['ask', false]], 'the one that is shown is sent too: it takes back a wider one still on its way');
});

test('the question counts only what a level reaches, and says what goes on after it', async () => {
    const front = async (row) => { const { host, press } = await drawn(grantOf(row)); await press(row.byLevel ? 'add panels' : 'draw images and add panels'); return asked(host)[0]; };
    const named = await front({ now: ['ask', 'ask', 'always'] });
    assert.match(named[1], /^It may draw images of “a\.zarr” and “b\.zarr” without asking: /);
    assert.equal(named[4], `${ENDS} Images of “c.zarr” go on: Always.`);
    assert.match((await front({ now: ['ask', 'ask'] }))[1], /^It may draw images of all 2 datasets without asking: /);
    assert.deepEqual((await front({ now: ['ask'], byLevel: ['ask'] })).slice(1), ['It draws no more images without asking: you chose otherwise for each dataset.', 'It may add panels, closed, without asking.', ENDS]);
});

test('the press sends the state its question was written from, not a newer one', async () => {
    const sent = [];
    const { press } = await drawn(grantOf({ now: ['ask'] }), { chooseLevel: async (grant) => sent.push(grant.version) });
    await press('draw images and add panels');
    await drawn({ ...grantOf({ now: ['ask', 'ask'] }), version: 'v2' });
    await press('Allow until this tab closes');
    assert.deepEqual(sent, ['v1']);
});

test('where a level lets no images through the question names none and says so to the server', async () => {
    const sent = [];
    for (const images of ['ask', 'off']) {
        const { host, press } = await drawn(grantOf({ now: ['ask'] }), { policy: { images }, chooseLevel: async (grant, level, named) => sent.push([level, named]) });
        await press('add panels');
        assert.ok(!/image/i.test(host.querySelector('.agents-may-question').textContent));
        await press('Allow until this tab closes');
    }
    assert.deepEqual(sent, [['add', false], ['add', false]]);
});

test('from another tab the question says that it moves here; Stop and nothing end it with no question', async () => {
    const sent = [];
    const { host, press } = await drawn(grantOf({ now: ['level'], level: 'add', level_page: OTHER }), { chooseLevel: async (grant, level) => sent.push(level) });
    assert.match(host.textContent, /Set in another tab: panels are added there, not here\. Stop/);
    await press('draw images and add panels');
    assert.match(host.querySelector('.session-card-ask').textContent, /This moves it from the other tab to this one\./);
    await press('Allow until this tab closes');
    await press('Stop');
    await press('nothing');
    assert.deepEqual(sent, ['add', 'ask', 'ask']);
});

test('an agent of another page has no choices here, and a level of it can be stopped', async () => {
    for (const [page, words] of [['open', /works in another tab\. Choose there/], ['closed', /No open page of AnnZarro is this agent’s/], ['none', /No open page/]]) {
        const { host, choices } = await drawn(grantOf({ now: ['level'], level: 'add', level_page: OTHER, page }));
        assert.deepEqual(choices(), []);
        assert.match(host.textContent, words);
        assert.match(host.textContent, /Stop/);
        const { host: unseen, buttons } = await drawn(grantOf({ now: ['ask'], see_view: false, page }));
        assert.ok(/Off:seeing your view/.test(unseen.textContent) && !buttons().some((b) => b.textContent === 'seeing your view'), 'no link where there is no tick');
    }
});

test('what is Always has its way back in its line; under a level the row says that images may go on', async () => {
    const calls = [];
    const api = { scope: (id, body) => calls.push(body), everyImages: (id, images, version) => calls.push({ every: images, version }) };
    const ctx = { act: (id, run) => run(api) };
    const one = await drawn(grantOf({ now: ['always', 'ask'], others: 'always' }), ctx);
    assert.match(one.host.textContent, /images of every dataset it can read, also ones added later, also after this tab is closed\. Take back/);
    assert.ok(!/may still be drawn/.test(one.host.textContent));
    const [all, a] = one.buttons().filter((b) => b.textContent === 'Take back');
    assert.equal(a.getAttribute('aria-label'), 'Take back: images of a.zarr always, for “Claude”');
    all.click();
    a.click();
    assert.deepEqual(calls, [{ every: 'follow', version: 'v1' }, { dataset: A, images: 'follow', version: 'v1' }]);
    const many = await drawn(grantOf({ now: ['always', 'always', 'always', 'always', 'always'] }), ctx);
    assert.equal(many.host.querySelector('summary').textContent, 'and 2 more');
});

test('Add this dataset stands only outside of the grant, and its question says what then holds for the images', async () => {
    const asks = async (row, ctx = {}) => {
        const { host, press } = await adding(grantOf({ now: ['ask'], ...row }), { openPath: B, ...ctx });
        await press('Add this dataset');
        return host.querySelector('.session-card-ask').textContent;
    };
    assert.match(await asks({}), /Images ask each time\./);
    assert.match(await asks({ now: ['level'], level: 'add' }), /Images are drawn without asking while the tab that allows it is open\./);
    assert.match(await asks({ now: ['level'], added: 'ask', level: 'add' }), /Images ask each time\./);
    assert.ok(!/[Ii]mages/.test(await asks({}, { policy: { images: 'off' } })));
    const there = async (over, open) => /Add this dataset/.test((await adding({ ...grantOf({ now: ['ask'] }), ...over }, { openPath: open })).host.textContent);
    const held = { is_open: true, held_against: A };
    assert.equal(await there(held, A), false);
    assert.equal(await there(held, B), true, 'an answer about another open dataset says nothing of this one');
    assert.equal(await there({ datasets: ['x.zarr'] }, '/more/x.zarr'), true, 'another dataset of the same name');
    assert.equal(await there({}, null), false);
});

test('a dataset’s own choice: with no word of the user it is as chosen for the agent, and the way back to that is offered only where it counts', async () => {
    const { imagesSelect } = await load('agents/images-select.js');
    const at = (chosen, apart, policy = { images: 'on' }) => {
        const select = imagesSelect({ id: 'x', label: 'x', chosen, apart, policy, set: () => {} });
        const options = select.all().filter((n) => n.tagName === 'OPTION');
        return [options.map((o) => o.getAttribute('value')), options.filter((o) => o.getAttribute('selected') !== null).map((o) => o.textContent)];
    };
    const all = ['off', 'ask', 'follow', 'on'];
    assert.deepEqual(at('ask', false), [all, ['As above']]);
    assert.deepEqual(at('ask', true), [all, ['Ask each time']]);
    assert.deepEqual(at('off', true), [all, ['Off']]);
    assert.deepEqual(at('on', true), [all, ['Always']]);
    assert.deepEqual(at('on', true, { images: 'ask' }), [['off', 'ask'], ['Ask each time']]);
});

test('every dataset is said with what the user set apart and what they took away', async () => {
    const every = { until: 1, out: 2, read: [], used: 0, images: 'ask' };
    const row = grantOf({ now: ['level', 'ask'], others: 'level', level: 'add', every });
    assert.equal((await glance(row))[0], `Images: every dataset you can open but one you set apart and 2 you took away, and new ones. ${UNTIL}`);
    const { host, press } = await drawn(grantOf({ now: ['ask'], others: 'ask', every: { ...every, out: 1 } }));
    await press('draw images and add panels');
    assert.match(host.querySelector('.agents-may-question').textContent, /images of every dataset you can open but one you took away \(AnnZarro found 14\), and of new ones, without asking/);
});

/** The whole section with every control of a row, and what each of them sends. */
async function section(row, policy = {}) {
    const { agentsSection } = await load('agents/panel-agents.js'), { createPauseButtons } = await load('agents/pause-button.js');
    const sent = [], tell = (name, args) => { sent.push([name, args]); return Promise.resolve(); };
    const api = new Proxy({}, { get: (_, name) => (...args) => tell(name, args) });
    const host = globalThis.document.createElement('div');
    host.append(...agentsSection({ grants: [row], policy: { images: 'on', values: true, every_dataset: true, ...policy }, login: false }, { ...context(), pauseButton: createPauseButtons(() => {}).make, places: { stopped() {} }, openPath: C, act: (_, call) => call(api),
        chooseLevel: (grant, level, images) => tell('level', [grant.id, level, { version: grant.version, images }]), addDataset: (grant, dataset) => tell('addDataset', [grant.id, dataset, grant.version]),
        followAndDraw: (grant, send) => { tell('followAndDraw', [grant.id, grant.version]); return send(api); }, chooseFor: (grant) => tell('chooseFor', [grant.id, grant.version]), keepOut: (grant) => tell('keepOut', [grant.id, grant.version]), usePage: (grant) => tell('usePage', [grant.id, grant.version]),
        everyLists: async () => ({ out: [C], used: [B], dataset_names: {}, marks: { [B]: 'mb', [C]: 'mc' } }) }));
    for (const list of host.all().filter((n) => n.tagName === 'DETAILS' && !n.open)) { list.open = true; for (const f of list.listeners.toggle || []) f(); }
    await new Promise((r) => setImmediate(r));
    return { host, sent, settle: () => new Promise((r) => setImmediate(r)) };
}
const full = (over = {}) => ({ ...grantOf({ now: ['level', 'ask', 'always'], others: 'always', level: 'add', every: { until: 1, out: 1, read: [B], used: 1, images: 'on' } }), status: 'allowed', way: 'key', created: '2026-01-01T00:00:00Z',
    marks: { [A]: 'ma', [B]: 'mb', [C]: 'mc' }, ...over });

test('whatever is pressed in a row is sent with the version of the state its words were written from', async () => {
    const kinds = new Set();
    let controls = 0;
    for (const row of [full(), full({ paused: true }), full({ level: 'ask', level_page: null, every: null }), full({ page: 'open' })]) {
        const count = (await section(row)).host.all().filter((n) => ['BUTTON', 'SELECT', 'INPUT'].includes(n.tagName)).length;
        for (let i = 0; i < count; i += 1) {
            const { host, sent, settle } = await section(row);
            const control = host.all().filter((n) => ['BUTTON', 'SELECT', 'INPUT'].includes(n.tagName))[i];
            if (control.disabled) continue;
            if (control.tagName === 'BUTTON') control.click();
            else { control.value = 'follow'; control.checked = !control.checked; for (const f of control.listeners.change || []) f(); }
            await settle();
            const yes = host.querySelector('.session-card-ask');
            if (yes) { yes.all().find((n) => n.tagName === 'BUTTON').click(); await settle(); }
            controls += 1;
            for (const [name, args] of sent) {
                kinds.add(name);
                if (!['pause', 'revoke'].includes(name)) assert.match(JSON.stringify(args), /"v1"/, `${name} says which state it was chosen from`);
            }
        }
    }
    assert.deepEqual([...kinds].sort(), ['addDataset', 'chooseFor', 'everyDataset', 'everyImages', 'keepOut', 'letBack', 'level', 'pause', 'resume', 'revoke', 'scope', 'seeView', 'takeAway', 'usePage'], `${controls} controls`);
});

/** What a press of each control of a row does for the agent. One that is in none of these is new: say here which it is, and mark it with `data-stops` if it only takes away. */
const TAKES = ['level-ask', 'stop', 'take-back', 'take', 'revoke', 'every-off'];
const WAITS = ['level-add', 'level-change', 'choose', 'add-dataset', 'every-on', 'every-out', 'every-renew', 'back', 'page', 'to'];
const TURNS = ['pause'];           // Pause takes away; where it says Resume it gives

test('every control of a row either only takes away, and is marked to count at once, or waits its time', async () => {
    const met = new Set(), ticks = {}, wrong = [];
    const kindOf = (key) => [...TAKES, ...WAITS, ...TURNS].filter((k) => key.startsWith(`${k}-`)).sort((x, y) => y.length - x.length)[0];
    const stops = (n) => 'stops' in n.dataset || n.getAttribute('data-stops') !== null;          // one thing in a browser
    const isControl = (n) => ['BUTTON', 'INPUT'].includes(n.tagName);          // a menu asks where it gives
    for (const row of [full(), full({ paused: true }), full({ level: 'ask', level_page: null, every: null }), full({ page: 'open' }), full({ level_page: 'another' }),
        full({ images: grantOf({ now: ['off', 'ask', 'ask'], others: 'ask', level: 'add' }).images })]) {
        const count = (await section(row)).host.all().filter(isControl).length;
        for (let i = 0; i < count; i += 1) {
            const { host, sent, settle } = await section(row);
            const control = host.all().filter(isControl)[i], key = control.dataset.focusKey || '', marked = stops(control);
            if (control.tagName === 'INPUT') {
                if (marked) wrong.push(`${key}: a tick is asked at the press`);
                control.checked = true;
                for (const f of control.listeners.change || []) f();
                await settle();
                ticks[key.split('-').pop() === 'values' ? 'values' : key.split('-')[0]] = JSON.stringify(sent);
                continue;
            }
            const kind = kindOf(key);
            met.add(kind);
            if (!kind) { wrong.push(`${key || control.textContent}: in neither list`); continue; }
            const takes = TAKES.includes(kind) || (TURNS.includes(kind) && control.textContent !== 'Resume');
            if (marked !== takes) wrong.push(`${key}: ${marked ? '' : 'not '}marked`);
            if (control.disabled) continue;
            control.click();
            await settle();
            const asked = host.querySelector('.session-card-ask');
            if (!asked) continue;
            const [yes, cancel] = asked.all().filter((n) => n.tagName === 'BUTTON');
            if (stops(yes) !== TAKES.includes(kind)) wrong.push(`${key}, its question's ${yes.textContent}`);
            if (!stops(cancel)) wrong.push(`${key}, its question's Cancel`);
        }
    }
    assert.deepEqual(wrong, []);
    assert.deepEqual([...met].sort(), [...TAKES, ...WAITS, ...TURNS].sort(), 'each of them is in one of these rows');
    // ticked gives, so unticked takes away: the guard goes by that for every tick
    assert.deepEqual(Object.keys(ticks).sort(), ['values', 'view']);
    assert.match(ticks.values, /"values":true/);
    assert.match(ticks.view, /true/);
});

test('"As above" asks once where images are then drawn at once, and only there', async () => {
    const choose = async (row, dataset, answer) => {
        const { host, sent, settle } = await section(row);
        const select = host.all().find((n) => n.tagName === 'SELECT' && n.getAttribute('id').endsWith(`${dataset}_zarr-images`));
        const before = select.value = select.shown;
        select.value = 'follow';
        for (const f of select.listeners.change) f();
        await settle();
        const asked = host.querySelector('.session-card-ask');
        if (asked) { asked.all().filter((n) => n.tagName === 'BUTTON')[answer ? 0 : 1].click(); await settle(); }
        return { asked: asked && asked.textContent, sent: sent.map(([name]) => name), back: select.value === before };
    };
    const held = full({ every: null });
    held.images.follow_one = { [B]: { [B]: 'level' } };
    const yes = await choose(held, 'b', true);
    const twins = await choose({ ...held, images: { ...held.images, now: stand(['ask', 'ask', 'always'], 'always'), follow_one: { [B]: { [A]: 'level', [B]: 'level' } } } }, 'b', true);
    assert.match(twins.asked, /Images of “a\.zarr” and “b\.zarr” are then drawn/, 'two names of one file');
    assert.deepEqual(await choose({ ...held, images: { ...held.images, follow_one: {} } }, 'b', true).then(({ asked, sent }) => [asked, sent]), [null, ['scope']], 'the server says that nothing is gained');
    assert.match(yes.asked, /Images of “b\.zarr” are then drawn without asking too, while the choice above holds: of anything in them, not only what you see now\. They go to the company .* cannot be called back\./);
    assert.deepEqual(yes.sent, ['scope']);
    assert.deepEqual(await choose(held, 'b', false).then(({ sent, back }) => [sent, back]), [[], true], 'Cancel leaves the menu as it stands');
    const none = await choose({ ...grantOf({ now: ['ask', 'ask', 'always'] }), status: 'allowed', created: '2026-01-01T00:00:00Z' }, 'b', true);
    assert.deepEqual([none.asked, none.sent], [null, ['scope']], 'no choice holds: nothing is drawn by it now');
});

test('"Choose datasets" says what holds for the images, and after a refusal says it anew for the next press', async () => {
    const { offerChoosing } = await load('utils/dataset-choosing.js'), { chooseForAgent } = await load('agents/choose-datasets.js');
    let several;
    offerChoosing({ open: async (given) => { several = given; }, close: () => {} });
    const { imagesOfNew } = await load('agents/panel-levels.js'), policy = { images: 'on' };
    await chooseForAgent(grantOf({ now: ['ask'] }), { images: imagesOfNew(grantOf({ now: ['ask'] }), { policy }), names: {},
        add: async () => ({ message: 'moved', images: imagesOfNew(grantOf({ now: ['level'], level: 'add' }), { policy }) }) });
    assert.match(several.note, /Images ask each time\./);
    assert.ok(several.note.startsWith(READS));
    const answer = await several.accept([B]);
    assert.match(answer.note, /Images are drawn without asking while the tab that allows it is open\. Nothing is opened here\./);
    assert.equal(answer.message, 'moved');
});

test('the choice is sent with images only where its question named them, and is called by what it holds', async () => {
    const press = async (over, words) => {
        const sent = [];
        const { host, press: click, choices } = await drawn(grantOf(over), { chooseLevel: (_, level, images) => sent.push([level, images]) });
        const shown = choices().map(([text]) => text);
        await click(words);
        const named = /draw images of/.test(host.querySelector('.agents-may-question').textContent);
        await host.querySelector('.session-card-ask').all().find((n) => n.tagName === 'BUTTON').click();
        await new Promise((r) => setImmediate(r));
        return { shown, named, sent };
    };
    assert.deepEqual(await press({ now: ['ask', 'ask'] }, 'draw images and add'), { shown: ['nothing \u00b7 now', 'draw images and add panels', 'draw images and change my view'], named: true, sent: [['add', true]] });
    assert.deepEqual(await press({ now: ['ask', 'off'], byLevel: ['ask', 'off'] }, 'add panels'), { shown: ['nothing \u00b7 now', 'add panels', 'change my view'], named: false, sent: [['add', false]] }, 'all set apart');
    assert.deepEqual(await press({ now: ['ask'], byLevel: ['level'], level: 'add' }, 'draw images and change'), { shown: ['nothing', 'add panels \u00b7 now', 'draw images and change my view'], named: true, sent: [['change', true]] },
        'the one that holds draws none, so it is not called so');
    assert.deepEqual((await press({ now: ['ask'], byLevel: ['ask'], level: 'add' }, 'change my view')).sent, [['change', false]], 'a wider one takes the images away where all are set apart by now');
});

test('"As above" under a choice that draws no images asks that choice\u2019s question anew, with the images in it', async () => {
    const row = { ...full({ every: null }), images: { now: stand(['ask', 'ask', 'always']), by_level: stand(['ask', 'ask', 'always']), follow_one: { [B]: { [B]: 'level' } }, lifted: false } };
    for (const [name, page, asked, sent] of [['here', PAGE, true, ['followAndDraw', 'scope']], ['in another tab', OTHER, false, ['scope']]]) {
        const it = await section({ ...row, level_page: page });
        const select = it.host.all().find((n) => n.tagName === 'SELECT' && n.getAttribute('id').endsWith('b_zarr-images'));
        select.value = 'follow';
        for (const f of select.listeners.change) f();
        await it.settle();
        const question = it.host.querySelector('.session-card-ask');
        assert.equal(!!question, asked, name);
        if (question) {
            assert.match(question.textContent, /It may draw images of “b\.zarr” without asking: .*cannot be called back.*It may add panels, closed, without asking\..*This ends when the tab closes/);
            question.all().find((n) => n.tagName === 'BUTTON').click();
            await it.settle();
        }
        assert.deepEqual(it.sent.map(([what]) => what), sent, name);
    }
});

// What each press by which an agent gains a dataset says before it, for each word the server can tell of it; what a real request then
// meets is that word: test_agent_level_images.py test_what_is_said_before_a_press_is_what_a_request_meets_after_it.
const SAYS = { level: /[Ii]mages are drawn without asking/, ask: /Images ask each time/, always: /Images are always drawn without asking/, off: /Images are off/ };
test('every press by which an agent gains a dataset says how its images then stand', async () => {
    const { offerChoosing } = await load('utils/dataset-choosing.js'), { chooseForAgent } = await load('agents/choose-datasets.js'), { imagesOfNew } = await load('agents/panel-levels.js');
    const { everyLines } = await load('agents/every-dataset.js');
    const row = (over) => ({ ...grantOf({ now: ['ask'], level: 'add' }), way: 'key', every: null, marks: {}, ...over });
    const images = (told) => ({ now: { ...stand(['ask']), ...told }, by_level: stand(['level']), lifted: Object.values(told).includes('level') });
    const lines = async (grant, press) => {
        const host = globalThis.document.createElement('div');
        host.append(...everyLines(grant, { ...context({ policy: { images: 'on', values: true, every_dataset: true } }), act: () => {}, keepOut: () => {}, everyLists: async () => ({ out: [B], used: [], dataset_names: {}, marks: { [B]: 'm' } }) }, host));
        return press(host);
    };
    const presses = {
        'Add this dataset': [['level', 'ask', 'off'], async (word) => { const { host, press } = await adding(row({ images: images({ added: word }) }), { openPath: B }); await press('Add this dataset'); return host.textContent; }],
        'Choose datasets': [['level', 'ask', 'off'], async (word) => {
            let note;
            offerChoosing({ open: async (several) => { note = several.note; }, close: () => {} });
            const grant = row({ images: images({ added: word }) });
            await chooseForAgent(grant, { images: imagesOfNew(grant, context()), names: {}, add: async () => null });
            return note;
        }],
        'Every dataset': [['level', 'ask'], (word) => lines(row({ images: images({ ruled: word }) }), async (host) => {
            host.all().find((n) => n.tagName === 'BUTTON' && n.textContent.startsWith('Every dataset')).click();
            return host.querySelector('.session-card-ask').textContent;
        })],
        'Let the agent read it': [['level', 'ask', 'always', 'off'], (word) => lines(row({ images: images({ others: word }), every: { until: 1, out: 1, read: [], used: 0, images: 'ask' } }), async (host) => {
            const list = host.all().find((n) => n.tagName === 'DETAILS' && /Kept out/.test(n.textContent));
            list.open = true;
            for (const f of list.listeners.toggle) f();
            await new Promise((r) => setImmediate(r));
            assert.match(list.textContent, /Let the agent read it/);
            return list.textContent;
        })],
    };
    for (const [press, [words, said]] of Object.entries(presses)) {
        for (const word of words) for (const [other, sentence] of Object.entries(SAYS)) assert.equal(sentence.test(await said(word)), other === word, `${press}, ${word}: ${await said(word)}`);
    }
});

test('"As above" for every dataset asks as the one for one dataset does, and names all of them and the new ones', async () => {
    const every = { until: 1, out: 0, read: [], used: 0, images: 'ask', apart: true };
    const held = { ...full({ every }), images: { now: stand(['ask', 'ask'], 'ask'), by_level: stand(['ask', 'ask'], 'ask'), follow: stand(['level', 'ask'], 'level'), lifted: false }, scopes: { [A]: { images: 'ask', values: false }, [B]: { images: 'ask', apart: true, values: false } }, datasets: [A, B] };
    const choose = async (row, button) => {
        const { host, sent, settle } = await section(row);
        const select = host.all().find((n) => n.tagName === 'SELECT' && /every|all/.test(n.getAttribute('id')));
        select.value = 'follow';
        for (const f of select.listeners.change) f();
        await settle();
        const question = host.querySelector('.session-card-ask'), said = question && question.textContent;
        if (question) { question.all().filter((n) => n.tagName === 'BUTTON')[button].click(); await settle(); }
        return { said, sent: sent.map(([name]) => name), shown: select.value };
    };
    const lifted = { ...held, images: { ...held.images, lifted: true } };
    const one = await choose(lifted, 0);
    assert.match(one.said, /Images of every dataset you can open but one you set apart, and of new ones, are then drawn without asking too, while the choice above holds: of anything in them, .* cannot be called back\./);
    assert.deepEqual(one.sent, ['everyImages']);
    assert.deepEqual(await choose(lifted, 1).then(({ sent, shown }) => [sent, shown]), [[], 'ask'], 'Cancel leaves it as it stands');
    const anew = await choose(held, 0);
    assert.match(anew.said, /It may draw images of every dataset you can open but one you set apart \(AnnZarro found 14\), and of new ones, without asking: .*cannot be called back.*This ends when the tab closes/);
    assert.match(anew.said, /It still asks: images of “b\.zarr”, which cells are shown/, 'the list under More is of the same word');
    assert.deepEqual(anew.sent, ['followAndDraw', 'everyImages']);
    const nothing = await choose({ ...held, level: 'ask', level_page: null }, 0);
    assert.deepEqual([nothing.said, nothing.sent], [null, ['everyImages']], 'nothing holds: nothing is drawn by it now');
    const { host, sent, settle } = await section({ ...held, images: { ...held.images, follow: stand(['ask', 'ask'], 'ask') } }, { images: 'ask' });
    const select = host.all().find((n) => n.tagName === 'SELECT' && /every|all/.test(n.getAttribute('id')));
    select.value = 'follow';
    for (const f of select.listeners.change) f();
    await settle();
    assert.deepEqual([host.querySelector('.session-card-ask'), sent.map(([name]) => name)], [null, ['everyImages']], 'no image can be allowed here');
});

test('Always asks first, for one and for all, by what the server says it changes, and says that it outlives the tab', async () => {
    const LEAVES = 'also after this tab is closed, until you take it back: of anything in them, not only what you see now. They go to the company that runs its model and cannot be called back. They can show values of single cells, also where Values are off.';
    const choose = async (row, which, button) => {
        const { host, sent, settle } = await section(row);
        const select = host.all().find((n) => n.tagName === 'SELECT' && which.test(n.getAttribute('id')));
        const before = select.shown;
        select.value = 'on';
        for (const f of select.listeners.change) f();
        await settle();
        const question = host.querySelector('.session-card-ask'), said = question.querySelector('span').textContent, early = sent.length;
        question.all().filter((n) => n.tagName === 'BUTTON')[button].click();
        await settle();
        return { said, early, sent: sent.map(([name, args]) => [name, JSON.stringify(args).includes('"on"')]), back: select.value === before };
    };
    const every = { until: 1, out: 1, read: [], used: 0, images: 'ask', apart: true };
    const row = full({ every, datasets: [A, B] });
    row.scopes = { [A]: { images: 'ask', values: false }, [B]: { images: 'ask', apart: true, values: false } };
    row.images = { now: stand(['ask', 'ask'], 'ask'), by_level: stand(['ask', 'ask'], 'ask'), lifted: true, always_one: { [B]: { [B]: 'always' } }, always: stand(['level', 'ask'], 'always') };
    const one = await choose(row, /b_zarr-images$/, 0);
    assert.equal(one.said, `Images of “b.zarr” are then always drawn without asking, ${LEAVES}`);
    assert.deepEqual([one.early, one.sent], [0, [['scope', true]]]);
    const all = await choose(row, /every/, 0);
    assert.equal(all.said, `Images of every dataset you can open but 2 you gave by name and one you took away, and of new ones, are then always drawn without asking, ${LEAVES} Images of “a.zarr” are then drawn without asking too, while the choice above holds.`);
    assert.deepEqual([all.early, all.sent], [0, [['everyImages', true]]]);
    for (const which of [/b_zarr-images$/, /every/]) assert.deepEqual(await choose(row, which, 1).then(({ sent, back }) => [sent, back]), [[], true], 'Cancel');
    row.images.always_one = { [B]: { [A]: 'always', [B]: 'always' } };
    assert.match((await choose(row, /b_zarr-images$/, 0)).said, /^Images of “b\.zarr” and “a\.zarr” are then always/, 'two names of one file');
});

test('up to three datasets of several are named where a choice reaches them, more are counted, and their names are one press away', async () => {
    const some = (n, word) => [...Array(n).fill(word), 'ask'];
    const said = async (n) => {
        const { host, press } = await drawn(grantOf({ now: some(n, 'ask'), byLevel: some(n, 'level') }));
        await press('draw images and add panels');
        const { host: held } = await drawn(grantOf({ now: some(n, 'level'), level: 'add' }));
        return [asked(host)[0][1], host.querySelector('.agents-may-which')?.textContent, held.querySelector('.agents-reach').textContent];
    };
    const [front, more, line] = await said(3);
    assert.match(front, /^It may draw images of “a\.zarr”, “b\.zarr” and “c\.zarr” without asking/);
    assert.deepEqual([more, line], [undefined, `Images: “a.zarr”, “b.zarr” and “c.zarr”. ${UNTIL}`]);
    const [many, which, short] = await said(4);
    assert.match(many, /^It may draw images of 4 of 5 datasets without asking/);
    assert.deepEqual([which, short], ['It may draw images of “a.zarr”, “b.zarr”, “c.zarr” and “d.zarr”.', `Images: 4 of 5 datasets. ${UNTIL}Which“a.zarr”, “b.zarr”, “c.zarr” and “d.zarr”`]);
});

test('the presses that give an agent many datasets say what it then reads', async () => {
    const { host } = await section(full({ every: { until: null, out: 0, read: [], used: 0 } }));
    host.all().find((n) => n.tagName === 'BUTTON' && n.textContent.startsWith('Every dataset I can open')).click();
    assert.ok(host.querySelector('.session-card-ask').textContent.includes(READS));
    assert.ok(host.querySelector('.agents-about-datasets').textContent.includes('Of each dataset it can read'));
});

// The same rows as test_agent_level_images.py has for two names of one file: what "As above" does is told, and the page asks by that alone, also from Always.
test('"As above" asks wherever the server says that more is then drawn, also from Always, and nowhere else', async () => {
    const { gainsBy } = await load('agents/panel-levels.js');
    const row = (now, followOne, over = {}) => ({ images: { now: stand(now, over.others ?? null), by_level: stand(now), follow_one: { [A]: followOne }, follow: stand(over.follow ?? now, over.followOthers ?? null), lifted: true } });
    const rows = [
        [row(['always', 'level'], { [A]: 'level' }), A, [], false, 'Always taken back'],
        [row(['ask', 'ask'], { [A]: 'level', [B]: 'level' }), A, [A, B], false, 'Always taken back, which the other name had held back'],
        [row(['ask', 'level'], { [A]: 'level' }), A, [A], false, 'from the user\u2019s own Ask'],
        [row(['off', 'ask'], {}), A, [], false, 'another name still asks'],
        [row(['always', 'level'], {}, { others: 'always', follow: ['always', 'level'], followOthers: 'level' }), null, [], false, 'Always for all taken back'],
        [row(['always', 'ask'], {}, { others: 'ask', follow: ['always', 'level'], followOthers: 'level' }), null, [B], true, 'for all, from Ask'],
    ];
    for (const [grant, dataset, names, others, why] of rows) assert.deepEqual(gainsBy(grant, dataset), { names, others }, why);
});

test('from Always to "As above" the menu asks where the other name of the file had held it back, and says when Always changes nothing', async () => {
    const at = async (images, was, chosen) => {
        const row = full({ every: null, datasets: [A, B], level: 'add', level_page: PAGE });
        row.scopes = { [A]: { images: was, apart: true, values: false }, [B]: { images: 'ask', values: false } };
        row.images = { by_level: images.now, lifted: true, ...images };
        const { host, sent, settle } = await section(row);
        const select = host.all().find((n) => n.tagName === 'SELECT' && /a_zarr-images$/.test(n.getAttribute('id')));
        select.value = chosen;
        for (const f of select.listeners.change) f();
        await settle();
        return [host.querySelector('.session-card-ask')?.querySelector('span').textContent, sent.length];
    };
    const [said, early] = await at({ now: stand(['ask', 'ask']), follow_one: { [A]: { [A]: 'level', [B]: 'level' } } }, 'on', 'follow');
    assert.match(said, /^Images of “a\.zarr” and “b\.zarr” are then drawn without asking too, while the choice above holds/);
    assert.equal(early, 0);
    assert.deepEqual(await at({ now: stand(['always', 'level']), follow_one: { [A]: { [A]: 'level' } } }, 'on', 'follow'), [undefined, 1], 'taken back at once');
    const [held, sent] = await at({ now: stand(['ask', 'ask']), always_one: {} }, 'ask', 'on');
    assert.match(held, /^Images of “a\.zarr” are not drawn without asking by this alone: this list has the same file under another name/);
    assert.equal(sent, 0);
});
