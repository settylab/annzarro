/**
 * A grouping colored in "Shades of <first factor>": the stored choice, each group's color (utils/grouping-colours.js), and the one
 * more request that numbers the shades while a subset is on (utils/whole-groups.js, under the real group sources and store).
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { groupingColours } = await import('../../../static/js/utils/grouping-colours.js');
const { normalizeGrouping } = await import('../../../static/js/utils/cell-grouping.js');
const { family, shadePlan } = await import('../../../static/js/utils/shades.js');
const { DEFAULT_PALETTE } = await import('../../../static/js/utils/palettes.js');
const { shadeNotes, shadesLeft } = await import('../../../static/js/panels/cell-grouping/colours.js');
const GS = await import('../../../static/js/utils/group-sources.js');
const { createGroupStore } = await import('../../../static/js/utils/group-store.js');
const { createLimiter } = await import('../../../static/js/utils/derived-store.js');
const { notFinal } = await import('../../../static/js/utils/load-scope.js');
const { workUnderWay } = await import('../../../static/js/utils/settle-bus.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const binned = (key) => obs(key, { binning: { method: 'equal_width', bins: 3 } });
const recipeOf = (parts, extra = {}) => normalizeGrouping({ version: 1, partitionings: parts, colors: { by: 'shades' }, ...extra }).recipe;
const TYPES = ['c:B', 'c:T', 'c:NK'], CONDS = ['c:ctl', 'c:trt'];
const column = (ids, extra = {}) => ({ kind: 'categorical', levels: ids, categories: ids, ...extra });
const ALL = TYPES.flatMap((t) => CONDS.map((c) => [t, c]));
const replyOf = (keys, infos = [column(TYPES), column(CONDS)]) => ({ partitionings: infos, groups: keys.map((key) => ({ key, n: 1 })) });
const byKey = (reply, got) => Object.fromEntries(reply.groups.map((g, i) => [g.key.join(' '), got.groups[i]]));

test('the choice is stored by name and needs two categorical factors', () => {
    assert.deepEqual(recipeOf([obs('t'), obs('c')]).colors, { by: 'shades' });
    assert.equal(recipeOf([obs('t')]).colors, undefined);
    assert.equal(recipeOf([obs('t'), binned('n')]).colors, undefined);
    assert.deepEqual(recipeOf([binned('n'), obs('t'), obs('c')]).colors, { by: 'shades' });
    const before = recipeOf([obs('t'), obs('c')]);
    assert.match(shadesLeft(before, recipeOf([obs('t')])), /two categorical factors/);
    assert.equal(shadesLeft(before, recipeOf([obs('c'), obs('t')])), '', 'another first factor keeps the choice');
    assert.equal(shadesLeft(before, { partitionings: before.partitionings }), '', 'chosen away by the user: nothing to say');
});

test('each group takes a shade of its first factor\'s color, the first child the color itself; sorting changes nothing', () => {
    const parts = [obs('t'), obs('c')];
    const reply = replyOf(ALL);
    const got = groupingColours(recipeOf(parts), reply);
    const table = shadePlan(DEFAULT_PALETTE.slice(0, 3), [2, 2, 2], { ours: true }).families;
    assert.deepEqual(got.groups, table.flatMap((f) => f.slice(0, 2)));
    assert.deepEqual(got.chosen, ALL.map(() => true));
    assert.deepEqual(groupingColours(recipeOf(parts, { order: { groups: [] }, visible: undefined }), reply).groups, got.groups);
    // a group's own color wins; the collected group and a reserved level have none
    const reserved = replyOf([['c:B', 'c:ctl'], ['@other', 'c:ctl'], ['@small']], [column([...TYPES, '@other']), column(CONDS)]);
    assert.deepEqual(groupingColours(recipeOf(parts), reserved).groups, [table[0][0], null, null]);
    // the first categorical factor, wherever it stands
    const second = groupingColours(recipeOf([binned('n'), ...parts]), replyOf([['b:0', 'c:T', 'c:ctl'], ['b:1', 'c:T', 'c:ctl']], [{ levels: ['b:0', 'b:1'] }, column(TYPES), column(CONDS)]));
    assert.deepEqual(second.groups, table[1].slice(0, 2));
});

test('a parent\'s color is read in every spelling before its shades are made', () => {
    const want = family('#ff66cc');
    for (const css of ['#f6c', '#F6CF', '#ff66cc', '#FF66CC80', 'rgb(255, 102, 204)', 'rgba(255,102,204,0.5)']) {
        const stored = groupingColours(recipeOf([obs('t'), obs('c')]), replyOf(ALL, [column(TYPES, { colors: { 'c:B': css, 'c:T': '#112233', 'c:NK': '#445566' } }), column(CONDS)]));
        assert.deepEqual(stored.groups.slice(0, 2), want.slice(0, 2), css);
        const byHand = groupingColours(recipeOf([obs('t', { colors: { overrides: { 'c:T': css } } }), obs('c')]), replyOf(ALL));
        assert.deepEqual(byHand.groups.slice(2, 4), want.slice(0, 2), `${css} by hand`);
        assert.deepEqual(byHand.groups.slice(0, 2), groupingColours(recipeOf([obs('t'), obs('c')]), replyOf(ALL)).groups.slice(0, 2), 'the others keep theirs');
    }
    // no color at all: the default's
    const none = groupingColours(recipeOf([obs('t'), obs('c')]), replyOf(ALL, [column(TYPES, { colors: { 'c:B': 'nosuchcolor', 'c:T': '#112233', 'c:NK': '#445566' } }), column(CONDS)]));
    assert.equal(none.groups[0], DEFAULT_PALETTE[0]);
});

test('the table only where the parents draw the first default colors in order', () => {
    const second = (part, info = column(TYPES)) => groupingColours(recipeOf([part, obs('c')]), replyOf(ALL, [info, column(CONDS)])).groups;
    const table = second(obs('t'));
    assert.notEqual(table[1], family(DEFAULT_PALETTE[0])[1], 'the table and the function differ, or this test holds nothing');
    const moved = second(obs('t', { colors: { start: 3 } }));
    assert.deepEqual(moved.slice(0, 2), family(DEFAULT_PALETTE[3]).slice(0, 2));
    const one = second(obs('t'), column(TYPES, { colors: { 'c:T': '#123456' } }));
    assert.deepEqual(one, [DEFAULT_PALETTE[0], '#123456', DEFAULT_PALETTE[2]].flatMap((c) => family(c).slice(0, 2)));
    const nine = Array.from({ length: 9 }, (_, i) => `c:${i}`);
    const many = groupingColours(recipeOf([obs('t'), obs('c')]), replyOf([['c:0', 'c:ctl'], ['c:0', 'c:trt']], [column(nine), column(CONDS)]));
    assert.equal(many.groups[1], family(DEFAULT_PALETTE[0])[1], 'nine levels, though two groups: the function');
});

test('pairs that look alike are searched for up to 64 parents, and never past them', () => {
    const plan = (n) => shadePlan(Array(n).fill('#1f77b4'), Array(n).fill(1)).alike.length;
    assert.equal(plan(64), 64 * 63 / 2);
    assert.equal(plan(65), 0);
});

// ------------------------------------------------------------------------------------------- with a subset on

const PLAIN = [obs('t'), obs('c')];
function world({ parts = PLAIN, answer = {}, upstream = () => null, limiter = createLimiter(4) } = {}) {
    const calls = [];
    const held = [];
    const ctx = { dataset: 'd.zarr', subset: null, cells: null };
    const panels = new Map([['g', { version: 1, partitionings: parts }]]);
    const api = {
        estimate: async ({ recipe }) => ({ estimate: (answer.estimate && answer.estimate(recipe, calls)) || { seconds: 0.1, tier: 'live', auto_max_s: 60, max_s: 600 } }),
        compute: (req) => new Promise((resolve, reject) => {
            calls.push(req);
            req.signal.addEventListener('abort', () => { req.aborted = true; reject(Object.assign(new Error('Aborted'), { name: 'AbortError' })); });
            const { mode, threshold } = req.recipe.small;          // the server's rule (cell_groups.py _small_groups): the small ones are named only where they are kept
            const small = (k) => mode !== 'keep' && ctx.sizes && ctx.sizes[k.join(' ')] < threshold;
            const cells = !req.subset ? ALL : ALL.filter((k) => !ctx.gone.includes(k.join(' ')));
            const keys = cells.filter((k) => !small(k)).concat(mode === 'collect' && cells.some(small) ? [['@small']] : []);
            const go = () => resolve({ header: { type: 'result', version: 1, shape: 'grouping', n_shown: 6, n_grouped: 6, small: {},
                partitionings: [TYPES, CONDS].map((ids) => ({ kind: 'categorical', categories: ids, levels: ids.map((id) => ({ id, n: 1 })) })), groups: keys.map((key) => ({ key, n: 1 })) }, values: {} });
            if (!req.subset && answer.late) held.push(go);
            else if (!req.subset && answer.fail) reject(Object.assign(new Error('Not allowed'), { status: 403 }));
            else go();
        })
    };
    const store = createGroupStore({ api, limiter });
    const sources = GS.createGroupSources({ store, context: () => ctx, liveDelayMs: 0, host: {
        source: (id) => (panels.has(id) ? { title: id, kind: 'grouping', recipe: () => panels.get(id), shape: GS.GROUPING } : null),
        upstream, cycleOf: () => null, titleOf: (id) => id, kindOf: () => 'Cell Grouping', sourceTitle: () => undefined } });
    const settle = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 1)); };
    const plot = (panelId) => {
        const seen = { draws: 0, colours: null };
        const draw = (snap) => {
            if (snap.state !== 'ready') return;
            const c = sources.coloursOf('g', snap.values.reply);
            if (c !== seen.of) { seen.of = c; seen.draws++; seen.colours = byKey(snap.values.reply, c); }
        };
        seen.handle = sources.watch('g', { consumer: { kind: 'plot', panelId }, onChange: draw });
        seen.redraw = () => draw(seen.handle.read());
        seen.redraw();
        return seen;
    };
    return { ctx, calls, held, sources, settle, plot, whole: () => calls.filter((c) => !c.subset).length,
        subset: async (name, gone) => { ctx.subset = name; ctx.gone = gone; sources.contextChanged(); await settle(); },
        choose: async (colors, partitionings = parts, extra = {}) => { panels.set('g', normalizeGrouping({ version: 1, partitionings, ...(colors ? { colors } : {}), ...extra }).recipe); sources.sourceChanged('g'); await settle(); } };
}
const SHADES = { by: 'shades' };

test('a group keeps its shade when the subset leaves out a sibling or a whole parent, and one request answers for all', async () => {
    const w = world();
    await w.choose(SHADES);
    const p = w.plot('p1');
    await w.settle();
    const full = p.colours;
    assert.equal(Object.keys(full).length, 6);
    assert.equal(w.calls.length, 1, 'no subset: nothing more is asked');
    await w.subset('s1', ['c:B c:ctl']);
    p.redraw(); await w.settle();
    assert.equal(p.colours['c:B c:trt'], full['c:B c:trt'], 'the sibling is still the second child');
    assert.deepEqual(p.colours, Object.fromEntries(Object.entries(full).filter(([k]) => k !== 'c:B c:ctl')));
    const asked = w.whole();
    await w.subset('s2', ['c:B c:ctl', 'c:B c:trt']);
    p.redraw(); await w.settle();
    assert.equal(Object.keys(p.colours).length, 4);
    for (const [k, c] of Object.entries(p.colours)) assert.equal(c, full[k], k);
    const other = w.plot('p2'); await w.settle();
    for (let i = 0; i < 5; i++) { p.redraw(); other.redraw(); }
    assert.equal(w.whole(), asked, 'another subset, a second plot and redraws ask nothing');
    await w.subset(null, []);
    p.redraw(); await w.settle();
    assert.deepEqual(p.colours, full);
});

test('while the answer is on its way: by the groups shown, said, and no image; then drawn once more', async () => {
    const w = world({ answer: { late: true } });
    await w.choose(SHADES);
    w.ctx.subset = 's1'; w.ctx.gone = ['c:B c:ctl'];
    const p = w.plot('p1');
    await w.settle();
    assert.equal(w.whole(), 1);
    assert.equal(p.colours['c:B c:trt'], DEFAULT_PALETTE[0], 'the first of the groups shown');
    assert.deepEqual(w.sources.shadesSaid(), [['g', 'reading']]);
    assert.match(notFinal(), /the shades of a grouping/);
    const reply = p.handle.read().values.reply;
    assert.deepEqual(shadeNotes(w.sources, 'g', reply), ['Shades may still change: reading all groups']);
    const draws = p.draws;
    for (let i = 0; i < 5; i++) p.redraw();
    w.held.forEach((go) => go()); await w.settle();
    assert.equal(p.draws, draws + 1, 'once');
    assert.notEqual(p.colours['c:B c:trt'], DEFAULT_PALETTE[0]);
    assert.deepEqual(w.sources.shadesSaid(), []);
    assert.equal(notFinal(), '');
    assert.equal(w.whole(), 1);
});

test('the request is stopped when the choice, the recipe or the dataset changes, or the last plot goes', async () => {
    for (const [what, change] of [
        ['the choice', (w) => w.choose(null)],
        ['the recipe', (w) => w.choose(SHADES, [obs('t'), obs('d')])],
        ['the dataset', async (w) => { w.ctx.dataset = 'other.zarr'; await w.subset(null, []); }],
        ['the plot', async (w, p) => { p.handle.release(); await w.settle(); }]]) {
        const w = world({ answer: { late: true } });
        await w.choose(SHADES);
        w.ctx.subset = 's1'; w.ctx.gone = [];
        const p = w.plot('p1');
        await w.settle();
        const first = w.calls.find((c) => !c.subset);
        assert.ok(first && !first.aborted, what);
        await change(w, p);
        if (what !== 'the plot') { p.redraw(); await w.settle(); }
        assert.ok(first.aborted, `${what}: stopped`);
        p.handle.release(); await w.settle();
        assert.equal(notFinal(), '', `${what}: nothing holds the images`);
    }
});

test('refused, asks first, or a table as a factor: by the groups shown, with its line, images allowed, not asked again', async () => {
    // the estimate is one for a recipe, with a subset or without: the user accepts the first, and the one over all cells is not started for it
    const costly = () => ({ seconds: 500, tier: 'confirm', auto_max_s: 60, max_s: 600 });
    const table = { source: { type: 'table', key: 'tab' } };
    for (const [what, options, asks] of [['refused', { answer: { fail: true } }, 1], ['asks first', { answer: { estimate: costly } }, 0],
        ['a table', { parts: [obs('t'), obs('c'), table], upstream: (s) => (s.type === 'table' ? { bitset: () => ({ flags: new Uint8Array(6), hash: 'h' }) } : null) }, 0]]) {
        const w = world(options);
        await w.choose(SHADES);
        w.ctx.subset = 's1'; w.ctx.gone = ['c:B c:ctl'];
        const p = w.plot('p1');
        await w.settle();
        if (what === 'asks first') { assert.equal(w.calls.length, 0); p.handle.compute(); }
        await w.settle();
        for (let i = 0; i < 5; i++) p.redraw();
        await w.settle();
        assert.equal(w.whole(), asks, what);
        assert.deepEqual(w.sources.shadesSaid(), [['g', 'shown']], what);
        assert.equal(p.colours['c:B c:trt'], DEFAULT_PALETTE[0], what);
        assert.equal(notFinal(), '', what);
        p.handle.release(); await w.settle();
        assert.deepEqual(w.sources.shadesSaid(), [], what);
    }
});

test('small groups keep their place: three thresholds and three modes, each group the same shade, one more request in all', async () => {
    const w = world();
    w.ctx.sizes = { 'c:B c:ctl': 5, 'c:B c:trt': 50, 'c:T c:ctl': 15, 'c:T c:trt': 60, 'c:NK c:ctl': 70, 'c:NK c:trt': 80 };
    await w.choose(SHADES);
    const p = w.plot('p1'); await w.settle();
    const full = p.colours;
    assert.equal(w.calls.length, 1);
    for (const threshold of [2, 10, 20]) for (const mode of ['keep', 'collect', 'hide']) {
        await w.choose(SHADES, PLAIN, { small: { threshold, mode } });
        p.redraw(); await w.settle(); await w.settle();
        const { '@small': gray, ...named } = p.colours;
        assert.equal(gray, mode === 'collect' && threshold > 2 ? '#969696' : undefined, `${threshold} ${mode}: the collected group has its own gray`);
        assert.equal(Object.keys(named).length, mode === 'keep' ? 6 : { 2: 6, 10: 5, 20: 4 }[threshold], `${threshold} ${mode}`);
        for (const [k, c] of Object.entries(named)) assert.equal(c, full[k], `${threshold} ${mode} ${k}`);
        assert.deepEqual(w.sources.shadesSaid(), []);
    }
    assert.ok(w.calls.filter((c) => c.recipe.small.mode === 'keep').length <= 4, 'the whole grouping once, and the three replies of Keep itself');
    p.handle.release(); await w.settle();
});

test('a plot hidden when the request began holds the images as soon as it is shown', async () => {
    const w = world({ answer: { late: true } });
    await w.choose(SHADES);
    w.ctx.subset = 's1'; w.ctx.gone = ['c:B c:ctl'];
    const front = w.plot('p1');
    await w.settle();
    w.held.length = 0;
    front.handle.release(); await w.settle();
    let onScreen = true;
    const seen = w.sources.watch('g', { consumer: { kind: 'plot', panelId: 'p2' }, visible: () => onScreen, onChange: () => {} });
    seen.read(); await w.settle();
    const reply = seen.read().values.reply;
    onScreen = false;
    w.ctx.dataset = 'd2.zarr';                            // asked anew, with no plot on screen
    await w.choose(SHADES, PLAIN, { separator: '/' });
    w.sources.coloursOf('g', reply);
    await w.settle();
    assert.deepEqual(w.sources.shadesSaid(), [['g', 'reading']]);
    assert.equal(notFinal(), '', 'nothing on screen has passing colors');
    onScreen = true;
    w.sources.visibilityChanged();                       // scrolled into sight: the page says so, and nothing is drawn or read anew
    assert.match(workUnderWay().join(), /the shades of a grouping/);
    seen.release(); await w.settle();
    assert.equal(notFinal(), '');
});

test('a request that still waits for its place holds the images only while a plot that needs it is on screen', async () => {
    const limiter = createLimiter(1);
    const w = world({ limiter });
    await w.choose(null);
    await w.subset('s1', ['c:B c:ctl']);
    const screen = { p1: true, p2: false };
    const watch = (panelId) => w.sources.watch('g', { consumer: { kind: 'plot', panelId }, visible: () => screen[panelId], onChange: () => {} });
    const [first, second] = [watch('p1'), watch('p2')];
    first.read(); second.read(); await w.settle();
    assert.ok(limiter.tryTake(), 'another plot computes, and has the only place');
    await w.choose(SHADES);
    w.sources.coloursOf('g', first.read().values.reply); await w.settle();
    assert.equal(w.whole(), 0, 'it waits for a place');
    const see = (on) => { Object.assign(screen, on); w.sources.visibilityChanged(); };
    assert.match(workUnderWay().join(), /the shades of a grouping/);
    see({ p1: false });
    assert.equal(notFinal(), '', 'scrolled away: the other plots of the page are final');
    see({ p1: true });
    assert.match(workUnderWay().join(), /the shades of a grouping/, 'and back');
    first.release(); await w.settle();
    assert.equal(notFinal(), '', 'closed, and the other plot of the grouping is off screen');
    see({ p2: true });
    assert.match(workUnderWay().join(), /the shades of a grouping/);
    limiter.release(); await w.settle();
    assert.equal(w.whole(), 1);
    assert.equal(notFinal(), '');
    second.release();
});

test('a level whose color has no hue is named only when it has two groups or more, counted over the whole grouping', () => {
    const recipe = recipeOf([obs('t', { colors: { overrides: { 'c:B': '#808080', 'c:T': '#404040', 'c:NK': '#eeeeee' } } }), obs('c')]);
    const groups = (...keys) => replyOf(keys.map((k) => k.split(' ')));
    const gray = (now, whole) => groupingColours(recipe, now, undefined, whole && whole.groups).shades.gray;
    assert.deepEqual(gray(groups('c:B c:ctl', 'c:T c:ctl', 'c:T c:trt')), ['c:T'], 'one group: not named; two: named');
    assert.deepEqual(gray(groups('c:B c:ctl', 'c:T c:ctl', 'c:NK c:ctl')), [], 'one group each: no note at all');
    assert.deepEqual(gray(groups('c:B c:ctl', 'c:B c:trt', 'c:T c:ctl', 'c:T c:trt', 'c:NK c:ctl')), ['c:B', 'c:T'], 'the count is of those with two or more');
    assert.deepEqual(gray(groups('c:B c:ctl'), groups('c:B c:ctl', 'c:B c:trt')), ['c:B'], 'in a subset the groups of all cells count');
});

test('the notes, one and several, in the names of the levels', async () => {
    const w = world();
    const notes = async (overrides) => {
        await w.choose(SHADES, [obs('t', { colors: { overrides } }), obs('c')]);
        const h = w.plot('p1'); await w.settle();
        return shadeNotes(w.sources, 'g', h.handle.read().values.reply);
    };
    assert.deepEqual(await notes({ 'c:B': '#808080' }), ["B's color has no hue, so its shades are gray."]);
    assert.deepEqual(await notes({ 'c:B': '#404040', 'c:T': '#eeeeee' }).then((n) => n[0]), '2 levels of t have colors with no hue, so their shades are gray.');
    assert.deepEqual(await notes({ 'c:B': '#1f77b4', 'c:NK': '#1f77b4' }), ['B and NK have similar colors, so their shades look alike.']);
    assert.deepEqual(await notes({ 'c:B': '#1f77b4', 'c:T': '#1f77b4', 'c:NK': '#1f77b4' }), ['B and T have similar colors, so their shades look alike. So do 2 more pairs.']);
});
