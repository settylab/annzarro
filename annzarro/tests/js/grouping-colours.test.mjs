/**
 * The one place a grouping's and a factor's colours are decided (utils/grouping-colours.js, operator decision 33):
 * the dataset's colours by default, a sequential map for bins, a named palette, per-level and per-group overrides,
 * "colour groups by factor k", and the recipe's `colors` field (stored only off its defaults, never in the hash).
 *
 * Run:  node --test annzarro/tests/js/grouping-colours.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

// imported per test, so the recipe tests below run (and show what holds today) before the module exists
const resolver = () => import('../../../static/js/utils/grouping-colours.js');
const { normalizeGrouping, normalizePartitioning, groupingHasher } = await import('../../../static/js/utils/cell-grouping.js');
const { generateDiscreteColors, groupColours } = await import('../../../static/js/panels/plot-utilities/colors.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const g = (...key) => ({ key, n: 20 });

// --- one factor ---------------------------------------------------------------------------------------------------------

test('a categorical factor takes the dataset colours the reply carries', async () => {
    const { factorColours } = await resolver();
    const info = { levels: ['c:a', 'c:b'], colors: { 'c:a': '#111111', 'c:b': '#222222' } };
    const got = factorColours(obs('x'), info, info.levels);
    assert.equal(got.get('c:a'), '#111111');
    assert.equal(got.get('c:b'), '#222222');
});

test('without dataset colours, or when they are not all valid, the default palette in level order', async () => {
    const { factorColours } = await resolver();
    const levels = ['c:a', 'c:b', 'c:c'];
    const first = groupColours(3);
    for (const info of [{ levels }, { levels, colors: { 'c:a': '#111111', 'c:b': 'not a colour!', 'c:c': '#333333' } }]) {
        const got = factorColours(obs('x'), info, levels);
        assert.deepEqual(levels.map((id) => got.get(id)), first);
    }
});

test('a boolean column takes its dataset colours too', async () => {
    const { factorColours } = await resolver();
    const info = { levels: ['c:true', 'c:false'], boolean: true, colors: { 'c:true': '#aa0000', 'c:false': '#0000aa' } };
    assert.equal(factorColours(obs('flag'), info, info.levels).get('c:false'), '#0000aa');
});

test('a binned factor is sequential over its bins, in order; the reserved levels have no colour', async () => {
    const { factorColours } = await resolver();
    const levels = ['bin:0', 'bin:1', 'bin:2', 'bin:3', '@na'];
    const got = factorColours(obs('x', { binning: { method: 'equal_count' } }), { levels, colors: { 'bin:0': '#ff0000' } }, levels);
    assert.deepEqual(levels.slice(0, 4).map((id) => got.get(id)), generateDiscreteColors(4, 'viridis'));
    assert.equal(got.has('@na'), false);
});

test('reserved levels (other, small, missing, zero) have no colour and take no palette slot', async () => {
    const { factorColours } = await resolver();
    const levels = ['c:a', '@other', 'c:b', '@small', '@na', '@zero'];
    const got = factorColours(obs('x'), { levels }, levels);
    for (const id of ['@other', '@small', '@na', '@zero']) assert.equal(got.has(id), false, id);
    assert.deepEqual([got.get('c:a'), got.get('c:b')], groupColours(2));
});

test('a table factor\'s in and out are ordinary levels: two distinct palette colours, in first', async () => {
    const { factorColours } = await resolver();
    const levels = ['@in', '@out'];
    const got = factorColours({ source: { type: 'table', key: 'cell-table-1' } }, { levels }, levels);
    assert.deepEqual([got.get('@in'), got.get('@out')], groupColours(2));
    assert.notEqual(got.get('@in'), got.get('@out'));
});

test('an override on in or out sticks; other, small, missing and zero stay colourless beside them', async () => {
    const { factorColours } = await resolver();
    const levels = ['@in', '@out', '@other', '@small', '@na', '@zero'];
    const part = { source: { type: 'table', key: 'cell-table-1' }, colors: { overrides: { '@in': '#123456', '@out': '#abcdef', '@other': '#ff0000' } } };
    const got = factorColours(part, { levels }, levels);
    assert.equal(got.get('@in'), '#123456');
    assert.equal(got.get('@out'), '#abcdef');
    for (const id of ['@other', '@small', '@na', '@zero']) assert.equal(got.has(id), false, id);
});

test('a grouping of one table factor colours its in and out groups differently (an old link, with no colors, too)', async () => {
    const { groupingColours } = await resolver();
    const recipe = { version: 1, partitionings: [{ source: { type: 'table', key: 'cell-table-1' } }] };
    const reply = { partitionings: [{ levels: ['@in', '@out'] }], groups: [g('@in'), g('@out')] };
    const got = groupingColours(recipe, reply).groups;
    assert.deepEqual(got, groupColours(2));
});

test('a named palette replaces the dataset colours; "default" is the app palette whatever the dataset says', async () => {
    const { factorColours } = await resolver();
    const info = { levels: ['c:a', 'c:b'], colors: { 'c:a': '#111111', 'c:b': '#222222' } };
    const named = factorColours(obs('x', { colors: { palette: 'Set1' } }), info, info.levels);
    assert.deepEqual(info.levels.map((id) => named.get(id)), groupColours(2, 'Set1'));
    const plain = factorColours(obs('x', { colors: { palette: 'default' } }), info, info.levels);
    assert.deepEqual(info.levels.map((id) => plain.get(id)), groupColours(2));
    const bins = ['bin:0', 'bin:1', 'bin:2'];
    const seq = factorColours(obs('x', { binning: {}, colors: { palette: 'plasma' } }), { levels: bins }, bins);
    assert.deepEqual(bins.map((id) => seq.get(id)), generateDiscreteColors(3, 'plasma'));
});

test('a level override wins over the palette and the dataset; an invalid override is ignored', async () => {
    const { factorColours } = await resolver();
    const info = { levels: ['c:a', 'c:b'], colors: { 'c:a': '#111111', 'c:b': '#222222' } };
    const got = factorColours(obs('x', { colors: { palette: 'Set1', overrides: { 'c:a': '#abcdef', 'c:b': 'nonsense!' } } }), info, info.levels);
    assert.equal(got.get('c:a'), '#abcdef');
    assert.equal(got.get('c:b'), groupColours(2, 'Set1')[1]);
});

// --- a grouping ---------------------------------------------------------------------------------------------------------

const two = () => ({
    recipe: { version: 1, partitionings: [obs('cell_type'), obs('condition')] },
    reply: {
        partitionings: [
            { levels: ['c:B', 'c:T'], colors: { 'c:B': '#b00000', 'c:T': '#00b000' } },
            { levels: ['c:ctl', 'c:trt'], colors: { 'c:ctl': '#0000b0', 'c:trt': '#b0b000' } }
        ],
        groups: [g('c:B', 'c:ctl'), g('c:B', 'c:trt'), g('c:T', 'c:ctl'), g('c:T', 'c:trt')]
    }
});

test('a grouping of several factors has its own palette in group order by default', async () => {
    const { groupingColours } = await resolver();
    const { recipe, reply } = two();
    assert.deepEqual(groupingColours(recipe, reply).groups, groupColours(4));
});

test('a grouping of one factor takes that factor\'s colours of each group', async () => {
    const { groupingColours } = await resolver();
    const { reply } = two();
    const one = { partitionings: [reply.partitionings[0]], groups: [g('c:B'), g('c:T')] };
    const got = groupingColours({ version: 1, partitionings: [obs('cell_type')] }, one);
    assert.deepEqual(got.groups, ['#b00000', '#00b000']);
    assert.equal(got.factors.length, 1);
    assert.equal(got.factors[0].get('c:T'), '#00b000');
});

test('an old recipe without colors gives today\'s colours: the column\'s own, else the app palette in group order', async () => {
    const { groupingColours } = await resolver();
    const one = { partitionings: [{ levels: ['c:a', 'c:b'] }], groups: [g('c:a'), g('c:b')] };
    assert.deepEqual(groupingColours({ version: 1, partitionings: [obs('x')] }, one).groups, groupColours(2));
});

test('"colour groups by factor k" gives each group the colour of its level of factor k', async () => {
    const { groupingColours } = await resolver();
    const { recipe, reply } = two();
    const by1 = groupingColours({ ...recipe, colors: { by: 1 } }, reply);
    assert.deepEqual(by1.groups, ['#0000b0', '#b0b000', '#0000b0', '#b0b000']);
    const by0 = groupingColours({ ...recipe, colors: { by: 0 } }, reply);
    assert.deepEqual(by0.groups, ['#b00000', '#b00000', '#00b000', '#00b000']);
    assert.deepEqual(groupingColours({ ...recipe, colors: { by: 7 } }, reply).groups, groupColours(4), 'a factor that is not there: own palette');
});

test('a grouping palette names the colours of the groups; a group\'s own colour, by its generated name, wins over everything', async () => {
    const { groupingColours } = await resolver();
    const { recipe, reply } = two();
    const named = groupingColours({ ...recipe, colors: { palette: 'Set2' } }, reply);
    assert.deepEqual(named.groups, groupColours(4, 'Set2'));
    const generated = ['B | ctl', 'B | trt', 'T | ctl', 'T | trt'];
    const coloured = { ...recipe, colors: { by: 1 }, groupOverrides: [{ name: 'B | trt', color: '#123456' }, { name: 'T | ctl', color: 'bad!' },
        { name: 'T | trt', label: 'renamed, no colour' }] };
    assert.deepEqual(groupingColours(coloured, reply, generated).groups, ['#0000b0', '#123456', '#0000b0', '#b0b000']);
    assert.deepEqual(groupingColours(coloured, reply).groups, ['#0000b0', '#b0b000', '#0000b0', '#b0b000'], 'no names given: no group\'s own colour');
});

test('a group\'s own colour applies while a group has its generated name, and stays stored, inactive, while none does', async () => {
    const { groupingColours, groupOverrideState } = await resolver();
    const { recipe, reply } = two();
    const stored = { ...recipe, groupOverrides: [{ name: 'B | trt', color: '#123456' }, { name: 'Gone | trt', color: '#654321' }] };
    const now = ['B | ctl', 'B | trt', 'T | ctl', 'T | trt'];
    assert.equal(groupingColours(stored, reply, now).groups[1], '#123456');
    assert.deepEqual(groupOverrideState(stored, now), { active: [stored.groupOverrides[0]], inactive: [stored.groupOverrides[1]] });
    // the level B renamed: its groups have other names now, and the colour applies to none of them
    const renamed = ['Bee | ctl', 'Bee | trt', 'T | ctl', 'T | trt'];
    assert.ok(!groupingColours(stored, reply, renamed).groups.includes('#123456'));
    assert.deepEqual(groupOverrideState(stored, renamed).inactive.map((o) => o.name), ['B | trt', 'Gone | trt']);
});

test('the collected small group has no colour, past 64 groups the colours repeat by colour group', async () => {
    const { groupingColours } = await resolver();
    const { recipe, reply } = two();
    const small = { ...reply, groups: [...reply.groups, { key: ['@small'], n: 3 }] };
    assert.equal(groupingColours(recipe, small).groups[4], null);
    const many = Array.from({ length: 130 }, (_, i) => g(`c:g${i}`, 'c:x'));
    const got = groupingColours(recipe, { partitionings: [{ levels: [] }, { levels: ['c:x'] }], groups: many }).groups;
    assert.equal(got.length, 130);
    assert.equal(got[64], got[0]);
    assert.equal(got[129], got[1]);
});

// --- the recipe field ---------------------------------------------------------------------------------------------------

test('colors is kept when set, dropped when invalid or at its defaults, so a default recipe stores nothing', () => {
    const raw = { version: 1, partitionings: [obs('x', { colors: { palette: 'Set1', overrides: { 'c:a': '#abcdef', 'c:b': 'bad!' } } })],
        colors: { by: 0, palette: 'tab10' },
        groupOverrides: [{ name: 'a', color: '#123456' }, { name: 'b', label: 'Bee' }, { name: 'c', color: 'bad!' }, { name: '' }, 'x',
            { name: 'a', color: '#654321', future: 1 }] };
    const { recipe, problems } = normalizeGrouping(raw);
    assert.deepEqual(recipe.partitionings[0].colors, { palette: 'Set1', overrides: { 'c:a': '#abcdef' } });
    assert.deepEqual(recipe.colors, { by: 0, palette: 'tab10' });
    assert.deepEqual(recipe.groupOverrides, [{ name: 'b', label: 'Bee' }, { name: 'a', color: '#654321', future: 1 }],
        'one entry per name, the last wins; an entry with only its name goes; unknown fields kept');
    assert.ok(problems.some((p) => p.reason === 'bad_group_overrides'));
    assert.equal(normalizeGrouping({ version: 1, partitionings: [obs('x')], groupOverrides: [] }).recipe.groupOverrides, undefined);
    const bare = normalizeGrouping({ version: 1, partitionings: [obs('x', { colors: {} })], colors: { by: 'own', palette: '' } }).recipe;
    assert.equal('colors' in bare, false);
    assert.equal('colors' in bare.partitionings[0], false);
    assert.equal(normalizePartitioning(obs('x', { colors: { overrides: { 'c:a': 'bad!' } } })).partitioning.colors, undefined);
    assert.equal(normalizeGrouping({ version: 1, partitionings: [obs('x')], colors: { by: -1 } }).recipe.colors, undefined);
});

test('a colour change never changes the hash a result is cached under', () => {
    const plain = normalizeGrouping({ version: 1, partitionings: [obs('x'), obs('y')] }).recipe;
    const coloured = normalizeGrouping({ version: 1, partitionings: [obs('x', { colors: { palette: 'Set1' } }), obs('y')],
        colors: { by: 1 }, groupOverrides: [{ name: 'a | b', color: '#123456' }] }).recipe;
    assert.equal(groupingHasher(coloured)(coloured), groupingHasher(plain)(plain));
});

// --- the Count Plot's own level palette (WP-6a) --------------------------------------------------------------------------

test("a count plot's level palette replaces its split's colours; without one the split keeps the factor's", async () => {
    const { tableLevelColour } = await resolver();
    const info = { levels: ['c:a', 'c:b'], colors: { 'c:a': '#111111', 'c:b': '#222222' } };
    const split = obs('x', { colors: { overrides: { 'c:b': '#abcdef' } } });
    const table = () => ({ axes: [{ input: 'split', levels: info.levels, info }] });
    const plain = table();
    assert.deepEqual([0, 1].map((i) => tableLevelColour({ split }, plain, 0, i, 'grey')), ['#111111', '#abcdef']);
    const config = { split, color: { palette: 'Dark2' } };
    const dark = generateDiscreteColors(2, 'Dark2');
    assert.deepEqual([0, 1].map((i) => tableLevelColour(config, plain, 0, i, 'grey')), dark, 'same axis, palette changed: not the cached colours');
    assert.deepEqual([0, 1].map((i) => tableLevelColour({ split, color: {} }, plain, 0, i, 'grey')), ['#111111', '#abcdef']);
});

test('a count plot gets its level colours as #rrggbb, which its layers and points add an alpha to', async () => {
    const { asHex, tableLevelColour } = await resolver();
    assert.equal(asHex('#ABC'), '#aabbcc');
    assert.equal(asHex('#11223380'), '#112233');
    assert.equal(asHex('rgb(17, 34, 51)'), '#112233');
    assert.equal(asHex('rgba(17,34,51,0.5)'), '#112233');
    assert.equal(asHex('red'), 'red', 'a name stays as it is outside a browser');
    const info = { levels: ['c:a', 'c:b'], colors: { 'c:a': '#ABC', 'c:b': '#11223380' } };
    const table = { axes: [{ input: 'split', levels: info.levels, info }] };
    assert.deepEqual([0, 1].map((i) => tableLevelColour({ split: obs('x') }, table, 0, i, 'grey')), ['#aabbcc', '#112233']);
});

// --- a colour follows the level, never its rank (palette unification, design 3.2) ------------------------------------------

const CATS = ['c:a', 'c:b', 'c:c', 'c:d', 'c:e'];
const infoOf = (levels, extra = {}) => ({ levels, categories: CATS, ...extra });

test('a level shown alone, or among a subset, keeps the colour of its place in the column\'s category list', async () => {
    const { factorColours } = await resolver();
    const all = factorColours(obs('x'), infoOf(CATS), CATS);
    assert.deepEqual(CATS.map((id) => all.get(id)), groupColours(5), 'the full column: the default palette in category order');
    for (const subset of [['c:b', 'c:d'], ['c:e'], ['c:a', 'c:c', 'c:e'], ['c:d', 'c:b']]) {
        const got = factorColours(obs('x'), infoOf(subset), subset);
        for (const id of subset) assert.equal(got.get(id), all.get(id), `${id} among ${subset}`);
    }
});

test('Choose levels, and levels the server lists as occupied only, give the same colours as the whole column', async () => {
    const { factorColours } = await resolver();
    const all = factorColours(obs('x'), infoOf(CATS), CATS);
    const chosen = factorColours(obs('x', { levels: ['c:c', 'c:e'] }), infoOf(['c:c', 'c:e', '@other', '@na']), ['c:c', 'c:e', '@other', '@na']);
    assert.equal(chosen.get('c:c'), all.get('c:c'));
    assert.equal(chosen.get('c:e'), all.get('c:e'));
});

test('a reserved level between two levels consumes no step when the column carries no category list', async () => {
    const { factorColours } = await resolver();
    const levels = ['c:1', '@other', 'c:2', '@na', 'c:3'];
    const got = factorColours(obs('x'), { levels }, levels);
    assert.deepEqual(['c:1', 'c:2', 'c:3'].map((id) => got.get(id)), groupColours(3));
});

test('a table\'s in is colour 0 and out colour 1, whichever of them is shown', async () => {
    const { factorColours } = await resolver();
    const table = { source: { type: 'table', key: 'cell-table-1' } };
    const both = factorColours(table, { levels: ['@in', '@out'] }, ['@in', '@out']);
    const out = factorColours(table, { levels: ['@out'] }, ['@out']);
    const flipped = factorColours(table, { levels: ['@out', '@in'] }, ['@out', '@in']);
    assert.equal(both.get('@in'), groupColours(2)[0]);
    assert.equal(both.get('@out'), groupColours(2)[1]);
    assert.equal(out.get('@out'), both.get('@out'), 'out alone is still colour 1');
    assert.equal(flipped.get('@in'), both.get('@in'), 'the order they arrive in does not matter');
});

test('a boolean is false 0, true 1, whichever level is shown first', async () => {
    const { factorColours } = await resolver();
    const a = factorColours(obs('flag'), { levels: ['c:true', 'c:false'], boolean: true }, ['c:true', 'c:false']);
    const b = factorColours(obs('flag'), { levels: ['c:true'], boolean: true }, ['c:true']);
    assert.equal(a.get('c:false'), groupColours(2)[0]);
    assert.equal(a.get('c:true'), groupColours(2)[1]);
    assert.equal(b.get('c:true'), groupColours(2)[1]);
});

test('a sampled palette is sampled over the column\'s whole category count: unticking a level moves no colour', async () => {
    const { factorColours } = await resolver();
    const spec = obs('x', { colors: { palette: 'viridis' } });
    const all = factorColours(spec, infoOf(CATS), CATS);
    const fewer = factorColours(spec, infoOf(CATS), ['c:a', 'c:c', 'c:d', 'c:e']);
    for (const id of ['c:a', 'c:c', 'c:d', 'c:e']) assert.equal(fewer.get(id), all.get(id), id);
});

test('a named discrete palette goes on with generated colours past its own, and repeats none before 64', async () => {
    const { factorColours } = await resolver();
    const ids = Array.from({ length: 12 }, (_, i) => `c:${i}`);
    const got = factorColours(obs('x', { colors: { palette: 'Set2' } }), { levels: ids, categories: ids }, ids);
    const colours = ids.map((id) => got.get(id));
    assert.deepEqual(colours.slice(0, 8), generateDiscreteColors(8, 'Set2'));
    assert.equal(new Set(colours).size, 12);
});

test('the colour of a level is the same in the grouping\'s factor as in a count plot axis of the same column', async () => {
    const { factorColours, tableLevelColour } = await resolver();
    const config = { x: obs('x') };
    const shown = ['c:b', 'c:d'];
    const info = infoOf(shown);
    const direct = factorColours(obs('x'), infoOf(CATS), CATS);
    const table = { axes: [{ input: 'x', levels: shown, info }] };
    assert.equal(tableLevelColour(config, table, 0, 0, '#999999'), direct.get('c:b'));
    assert.equal(tableLevelColour(config, table, 0, 1, '#999999'), direct.get('c:d'));
});

test('a reordered grouping keeps every group\'s colour: a group\'s place is its place in the reply, which is factor order', async () => {
    const { groupingColours } = await resolver();
    const recipe = { version: 1, partitionings: [obs('x'), obs('y')] };
    const keys = [['c:a', 'c:p'], ['c:a', 'c:q'], ['c:b', 'c:p'], ['c:b', 'c:q']];
    const reply = { partitionings: [{ levels: ['c:a', 'c:b'] }, { levels: ['c:p', 'c:q'] }], groups: keys.map((key) => ({ key, n: 1 })) };
    const base = groupingColours(recipe, reply).groups;
    assert.deepEqual(base, groupColours(4));
    const ordered = groupingColours({ ...recipe, order: { groups: [3, 1, 2, 0] } }, reply).groups;
    assert.deepEqual(ordered, base, 'a display order never reaches the colours');
});

// --- links and saved sets of 0.8.2 (palette unification: unchanged, or changed exactly as the design says) -----------------

test('a 0.8.2 link or saved set keeps every colour it stored, and only the default colours repaint', async () => {
    const { factorColours, groupingColours } = await resolver();
    const levels = ['c:a', 'c:b', 'c:c'];
    // stored by hand: unchanged
    const byHand = factorColours(obs('x', { colors: { overrides: { 'c:b': '#d62728' } } }), { levels, categories: levels }, levels);
    assert.equal(byHand.get('c:b'), '#d62728');
    // a named palette: unchanged
    const named = factorColours(obs('x', { colors: { palette: 'Set1' } }), { levels, categories: levels }, levels);
    assert.deepEqual(levels.map((id) => named.get(id)), ['#e41a1c', '#377eb8', '#4daf4a']);
    const tab = factorColours(obs('x', { colors: { palette: 'tab10' } }), { levels, categories: levels }, levels);
    assert.deepEqual(levels.map((id) => tab.get(id)), ['#1f77b4', '#ff7f0e', '#2ca02c']);
    // the dataset's colours: unchanged
    const stored = factorColours(obs('x'), { levels, categories: levels, colors: { 'c:a': '#010101', 'c:b': '#020202', 'c:c': '#030303' } }, levels);
    assert.deepEqual(levels.map((id) => stored.get(id)), ['#010101', '#020202', '#030303']);
    // binned factors: Viridis, unchanged
    const bins = ['bin:0', 'bin:1', 'bin:2'];
    const binned = factorColours(obs('x', { binning: { method: 'equal_width', bins: 3 } }), { levels: bins }, bins);
    assert.deepEqual(bins.map((id) => binned.get(id)), generateDiscreteColors(3, 'viridis'));
    // a frozen group (a hex value saved by Freeze): unchanged, whatever the default is now
    const recipe = { version: 1, partitionings: [obs('x'), obs('y')], groupOverrides: [{ name: 'a | p', key: ['c:a', 'c:p'], color: '#d62728' }] };
    const reply = { partitionings: [{ levels: ['c:a', 'c:b'] }, { levels: ['c:p', 'c:q'] }],
        groups: [['c:a', 'c:p'], ['c:a', 'c:q'], ['c:b', 'c:p'], ['c:b', 'c:q']].map((key) => ({ key, n: 1 })) };
    const colours = groupingColours(recipe, reply, ['a | p', 'a | q', 'b | p', 'b | q']).groups;
    assert.equal(colours[0], '#d62728');
    // no colours stored: the new default, as the design says (decision Q1), Classic one choice away
    const plain = factorColours(obs('x'), { levels, categories: levels }, levels);
    assert.deepEqual(levels.map((id) => plain.get(id)), ['#0072b2', '#e69f00', '#009e73']);
    const classic = factorColours(obs('x', { colors: { palette: 'classic' } }), { levels, categories: levels }, levels);
    assert.deepEqual(levels.map((id) => classic.get(id)), ['#1f77b4', '#ff7f0e', '#2ca02c']);
});

test('a palette id this build does not know is kept and drawn with the default colors', async () => {
    const { factorColours } = await resolver();
    const levels = ['c:a', 'c:b'];
    const got = factorColours(obs('x', { colors: { palette: 'from-the-future' } }), { levels, categories: levels }, levels);
    assert.deepEqual(levels.map((id) => got.get(id)), groupColours(2));
});

// --- default colours that continue from ring to ring (the pie of rings, design 12b.3) ------------------------------------------------

test('the first n default colours do not depend on n (a shifted ring reads them from one list of 64)', () => {
    for (const n of [3, 10, 23, 64]) assert.deepEqual(groupColours(n), groupColours(64).slice(0, n), `n = ${n}`);
});

test('defaultSteps: the colour steps a factor on the default consumes, and 0 for one that is not on it', async () => {
    const { defaultSteps } = await resolver();
    const info = (extra = {}) => ({ levels: ['c:a', 'c:b', 'c:c'], categories: ['c:a', 'c:b', 'c:c', 'c:d'], ...extra });
    assert.equal(defaultSteps(obs('x'), info(), info().levels), 4, 'the column\'s full category count, not the levels shown');
    assert.equal(defaultSteps(obs('x'), info({ categories: undefined }), ['c:a', 'c:b']), 2);
    assert.equal(defaultSteps(obs('x', { colors: { palette: 'default' } }), info(), info().levels), 4, 'the explicit default is the default');
    assert.equal(defaultSteps(obs('x', { colors: { palette: 'Set1' } }), info(), info().levels), 0, 'a palette of its own');
    assert.equal(defaultSteps(obs('x'), info({ colors: { 'c:a': '#111111', 'c:b': '#222222', 'c:c': '#333333' } }), info().levels), 0, 'the dataset\'s colours');
    assert.equal(defaultSteps(obs('x', { binning: { method: 'equal_width', bins: 3 } }), info(), info().levels), 0, 'bins take a stepped map');
    assert.equal(defaultSteps(obs('x'), info({ categories: Array.from({ length: 100 }, (_, i) => `c:${i}`) }), info().levels), 64, 'at most the 64 colours');
});

test('factorColours with an offset starts the default palette further along, and an override or another palette ignores it', async () => {
    const { factorColours } = await resolver();
    const info = { levels: ['c:a', 'c:b', 'c:c'], categories: ['c:a', 'c:b', 'c:c'] };
    const base = groupColours(64);
    const shifted = factorColours(obs('x'), info, info.levels, { offset: 3 });
    assert.deepEqual(info.levels.map((id) => shifted.get(id)), [base[3], base[4], base[5]]);
    assert.deepEqual(info.levels.map((id) => factorColours(obs('x'), info, info.levels).get(id)), base.slice(0, 3), 'no offset: today\'s colours');
    const over = factorColours(obs('x', { colors: { overrides: { 'c:b': '#abcdef' } } }), info, info.levels, { offset: 3 });
    assert.equal(over.get('c:b'), '#abcdef');
    assert.equal(over.get('c:a'), base[3]);
    const palette = factorColours(obs('x', { colors: { palette: 'Set1' } }), info, info.levels, { offset: 3 });
    assert.deepEqual([...palette.values()], [...factorColours(obs('x', { colors: { palette: 'Set1' } }), info, info.levels).values()]);
    const wrapped = factorColours(obs('x'), info, info.levels, { offset: 63 });
    assert.deepEqual(info.levels.map((id) => wrapped.get(id)), [base[63], base[0], base[1]], 'past the 64 the palette repeats');
});

test('groupingColours says which groups are on the default by their place, and which follow a factor', async () => {
    const { groupingColours } = await resolver();
    const recipe = normalizeGrouping({ partitionings: [obs('a'), obs('b')] }).recipe;
    const reply = { partitionings: [{ levels: ['c:x', 'c:y'] }, { levels: ['c:p', 'c:q'] }], groups: [g('c:x', 'c:p'), g('c:x', 'c:q'), g('c:y', 'c:p'), { key: ['@small'], n: 1 }] };
    assert.deepEqual(groupingColours(recipe, reply, []).rules, [{ place: 0 }, { place: 1 }, { place: 2 }, null]);
    const by = normalizeGrouping({ partitionings: [obs('a'), obs('b')], colors: { by: 1 } }).recipe;
    assert.deepEqual(groupingColours(by, reply, []).rules.slice(0, 3), [{ by: 1 }, { by: 1 }, { by: 1 }]);
    const named = normalizeGrouping({ partitionings: [obs('a'), obs('b')], colors: { palette: 'Set1' } }).recipe;
    assert.deepEqual(groupingColours(named, reply, []).rules, [null, null, null, null], 'a palette of the grouping\'s own is as set');
});
