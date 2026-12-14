/**
 * A factor's levels in the one level-state model (design-091-cgene-levels.md, Amendments 3, 3b, 3c): `unticked`, `ticked` and `fixed` on a factor,
 * the operations of the Cell Grouping's editor over them, the legacy `levels` read as a fixed list, the wire and the hash, the "Not in this dataset"
 * levels, and that no reply prunes what a grouping stores for a level the data lacks (F6). Pure; the reply is built by hand.
 *
 * Run:  node --test annzarro/tests/js/factor-levels.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const F = await import('../../../static/js/panels/cell-grouping/factors.js');
const O = await import('../../../static/js/utils/grouping-order.js');
const { normalizeGrouping, normalizePartitioning, groupNames, generatedGroupNames, groupingHasher, serverRequest } =
    await import('../../../static/js/utils/cell-grouping.js');
const { groupingColours } = await import('../../../static/js/utils/grouping-colours.js');
const { levelState } = await import('../../../static/js/utils/plot-levels.js');

const c = (name) => `c:${name}`;
const TYPES = ['B', 'T', 'NK', 'Mono'];
const INFO = { levels: [...TYPES.map(c), '@na'], categories: TYPES.map(c), counts: [50, 40, 30, 20, 5] };
const base = { source: { type: 'obs', key: 'cell_type' } };
const recipeOf = (raw) => normalizeGrouping({ version: 1, ...raw }).recipe;
const ids = (...names) => names.map(c);

// ================================================================================================ ticks write the remembered sets

test('ticks write unticked and ticked, never a kept list; a level new to the data starts ticked', () => {
    const off = F.tickLevel(base, INFO, c('T'), false);
    assert.deepEqual(off.unticked, ids('T'));
    assert.equal(off.levels, undefined);
    assert.equal(off.fixed, undefined, 'a default factor stays default');
    const back = F.tickLevel(off, INFO, c('T'), true);
    assert.deepEqual([back.unticked, back.ticked], [undefined, ids('T')], 'the latest manual state of a level wins and a level is in one set');
    assert.deepEqual(F.tickAll(off, INFO).ticked, ids(...TYPES));
    assert.deepEqual(F.tickNone(base, INFO).unticked, ids(...TYPES), 'Tick none writes every category present');
    // a new category (Plasma) appears: not in either set, so ticked by default
    const grown = { ...INFO, categories: [...INFO.categories, c('Plasma')], levels: [...INFO.levels, c('Plasma')] };
    const rows = F.levelRows(off, grown, new Map());
    assert.equal(rows.find((r) => r.id === c('Plasma')).ticked, true);
    assert.equal(rows.find((r) => r.id === c('T')).ticked, false);
});

test('a re-ticked level returns to its place in the column order, not to the end', () => {
    const off = F.tickLevel(base, INFO, c('B'), false);
    const back = F.tickLevel(off, INFO, c('B'), true);
    assert.deepEqual(F.levelRows(back, INFO, new Map()).filter((r) => r.ticked).map((r) => r.id), ids(...TYPES));
});

test('Tick all and Tick none leave the levels the dataset lacks alone', () => {
    const p = { ...base, unticked: ids('Gone'), ticked: ids('Away') };
    const all = F.tickAll(p, INFO);
    assert.ok(all.unticked.includes(c('Gone')) && all.ticked.includes(c('Away')), 'absent ids keep their state');
    const none = F.tickNone(p, INFO);
    assert.ok(none.unticked.includes(c('Gone')) && none.ticked.includes(c('Away')));
});

// ================================================================================================ legacy `levels`, the mode, the swap

test('an older factor with levels reads as a fixed list, is not rewritten on open, and is replaced by the three keys on the first change', () => {
    const legacy = recipeOf({ partitionings: [{ ...base, levels: ids('T', 'B') }] }).partitionings[0];
    assert.deepEqual(legacy.levels, ids('T', 'B'), 'kept as stored');
    assert.deepEqual(levelState(legacy), { unticked: [], ticked: ids('T', 'B'), fixed: true });
    assert.deepEqual(F.levelRows(legacy, INFO, new Map()).filter((r) => r.ticked).map((r) => r.id), ids('T', 'B'), 'its own order');
    assert.match(F.factorSummary(legacy, INFO), /fixed list/);
    const next = F.tickLevel(legacy, INFO, c('NK'), true);
    assert.equal(next.levels, undefined);
    assert.deepEqual([next.ticked, next.fixed], [ids('T', 'B', 'NK'), true], 'a re-ticked level goes last in a fixed list');
});

test('the normaliser: ticked beats levels, an id in both sets stays unticked, empty sets and a false fixed are not written', () => {
    const n = (raw) => normalizePartitioning({ ...base, ...raw });
    assert.deepEqual(n({ levels: ids('B'), ticked: ids('T') }).partitioning.levels, undefined);
    const both = n({ unticked: ids('B', 'T'), ticked: ids('T', 'NK') }).partitioning;
    assert.deepEqual([both.unticked, both.ticked], [ids('B', 'T'), ids('NK')]);
    const empty = n({ unticked: [], ticked: [], fixed: false }).partitioning;
    assert.deepEqual(Object.keys(empty), ['source']);
    assert.deepEqual(n({ unticked: 'x' }).problems, [{ field: 'unticked', reason: 'bad_levels' }]);
    assert.deepEqual(n({ fixed: 'yes' }).problems, [{ field: 'fixed', reason: 'bad_levels' }]);
});

test('the operator\'s example (H5): untick A and B, swap, tick B, swap back; every present level looks the same across each swap', () => {
    const info = { levels: ids('A', 'B', 'C', 'D', 'E'), categories: ids('A', 'B', 'C', 'D', 'E'), counts: [1, 2, 3, 4, 5] };
    const shown = (p) => F.levelRows(p, info, new Map()).map((r) => [r.id, r.ticked]).sort();
    let p = F.tickLevel(F.tickLevel({ source: base.source }, info, c('A'), false), info, c('B'), false);
    assert.deepEqual(p.unticked, ids('A', 'B'));
    const before = shown(p);
    const swapped = F.swapFactorMode(p, info, true);
    assert.deepEqual(shown(swapped.p), before, 'the picture is kept');
    assert.deepEqual([swapped.p.fixed, swapped.p.ticked, swapped.p.unticked], [true, ids('C', 'D', 'E'), ids('A', 'B')], 'the untouched levels are recorded, the unticked set stays');
    p = F.tickLevel(swapped.p, info, c('B'), true);
    assert.deepEqual([p.ticked, p.unticked], [ids('C', 'D', 'E', 'B'), ids('A')]);
    const back = F.swapFactorMode(p, info, false);
    assert.deepEqual(shown(back.p), shown(p));
    assert.equal(back.p.fixed, undefined);
    // a level F new after the swap back is ticked; after a swap forward again it is recorded then
    const grown = { levels: [...info.levels, c('F')], categories: [...info.categories, c('F')], counts: [...info.counts, 6] };
    assert.equal(F.levelRows(back.p, grown, new Map()).find((r) => r.id === c('F')).ticked, true);
    assert.equal(F.swapFactorMode(back.p, info, false).p, back.p, 'the same mode is no change');
    const again = F.swapFactorMode(back.p, grown, true);
    assert.ok(again.p.ticked.includes(c('F')));
    const twice = F.swapFactorMode(again.p, grown, false);
    assert.deepEqual(shown(twice.p), shown(again.p), 'two swaps in a row are stable');
});

test('a swap to the default of a kept list out of the column order asks for the manual order; with a rule on the factor, or in order, it does not', () => {
    const out = F.swapFactorMode({ ...base, levels: ids('T', 'B') }, INFO, false);
    assert.equal(out.order, true);
    assert.deepEqual(out.p.unticked, ids('NK', 'Mono'), 'the untouched levels are recorded as they show: unticked');
    assert.equal(F.swapFactorMode({ ...base, levels: ids('B', 'T') }, INFO, false).order, false, 'already in the column order');
    assert.equal(F.swapFactorMode({ ...base, levels: ids('T', 'B'), order: { by: 'name' } }, INFO, false).order, false, 'a rule overrides the kept list\'s order');
});

test('with the manual order written, no group moves when a kept list out of the column order goes back to the default', () => {
    const makeOrd = (raw, parts, groups) => {
        const recipe = recipeOf(raw);
        const rd = { partitionings: parts, groups: groups.map(([key, n]) => ({ key, n })) };
        const generated = generatedGroupNames(recipe, rd);
        const got = groupingColours(recipe, rd, generated);
        return { recipe, ord: O.groupingOrder(recipe, rd, groupNames(recipe, rd), { generated, colours: { factors: got.factors, groups: got.groups } }) };
    };
    const legacy = { partitionings: [{ ...base, levels: ids('T', 'B') }] };
    const first = makeOrd(legacy, [{ levels: ids('T', 'B'), categories: ids(...TYPES), counts: [40, 50] }], [[[c('T')], 40], [[c('B')], 50]]);
    const display = first.ord.all.filter((g) => g.index >= 0 && !g.small).map((g) => g.key[0]);
    assert.deepEqual(display, ids('T', 'B'));
    const out = F.swapFactorMode(first.recipe.partitionings[0], { levels: ids('T', 'B'), categories: ids(...TYPES), counts: [40, 50] }, false);
    assert.equal(out.order, true);
    const made = O.orderFromPlot(first.recipe, { ...first.ord, baseUnder: () => [] }, display.map((id) => [id]));      // the default order of the next recipe is not known yet: anchor every group
    assert.ok(made && made.patch.order, 'the groups\' present order becomes the manual order');
    const next = normalizeGrouping(O.applyPatch({ ...first.recipe, partitionings: [out.p] }, made.patch)).recipe;
    // the same dataset in the default mode: the reply lists the levels in the column order, and nothing is unticked that was ticked
    const second = makeOrd(next, [{ levels: ids('B', 'T'), categories: ids(...TYPES), counts: [50, 40] }], [[[c('B')], 50], [[c('T')], 40]]);
    assert.deepEqual(second.ord.all.filter((g) => g.index >= 0 && !g.small).map((g) => g.key[0]), display, 'no group moved');
});

// ================================================================================================ the wire and the hash

test('the wire carries the effective list: unticked in a default factor, levels in a fixed list, never both, never ticked or fixed', () => {
    const body = (p) => serverRequest(recipeOf({ partitionings: [p] }), {}, { codes: false }).partitionings[0];
    assert.deepEqual(body({ ...base, unticked: ids('T') }).unticked, ids('T'));
    assert.equal(body({ ...base, unticked: ids('T') }).levels, undefined);
    const fixed = body({ ...base, ticked: ids('B', 'T'), unticked: ids('NK'), fixed: true });
    assert.deepEqual([fixed.levels, fixed.unticked, fixed.ticked, fixed.fixed], [ids('B', 'T'), undefined, undefined, undefined]);
    assert.deepEqual(body({ ...base, levels: ids('T', 'B') }).levels, ids('T', 'B'), 'an older link sends its kept list, as before');
    assert.deepEqual(body({ ...base, ticked: ids('B'), fixed: true, levels: undefined }).levels, ids('B'));
    assert.deepEqual(body({ ...base, fixed: true }).levels, [], 'a fixed list with nothing ticked sends an empty list');
    const none = body({ ...base });
    assert.deepEqual([none.levels, none.unticked], [undefined, undefined]);
});

test('an inert set changes neither the hash nor the request: a request is made only when what is drawn changes', () => {
    const hash = (p) => { const r = recipeOf({ partitionings: [p] }); return groupingHasher(r)(r); };
    assert.equal(hash({ ...base, ticked: ids('B') }), hash({ ...base }), 'in a default factor the ticked set is remembered, not sent');
    assert.equal(hash({ ...base, fixed: true, ticked: ids('B'), unticked: ids('T') }), hash({ ...base, fixed: true, ticked: ids('B'), unticked: ids('NK') }),
        'in a fixed list the unticked set is remembered, not sent');
    assert.notEqual(hash({ ...base, unticked: ids('B') }), hash({ ...base }));
    assert.equal(hash({ ...base, levels: ids('B', 'T') }), hash({ ...base, fixed: true, ticked: ids('B', 'T') }), 'an older link and its new form compute the same groups');
});

// ================================================================================================ levels the dataset lacks

test('the levels the dataset lacks: rows with their remembered state, greyed, in either mode', () => {
    const p = { ...base, unticked: ids('Plasma', 'pDC'), ticked: ids('Doublet'), labels: { [c('pDC')]: 'pDCs renamed' } };
    const rows = F.absentRows(p, INFO, new Map([[c('pDC'), 'pDC']]));
    assert.deepEqual(rows.map((r) => [r.id, r.label, r.was, r.ticked]), [[c('Plasma'), 'Plasma', null, false], [c('pDC'), 'pDCs renamed', 'pDC', false], [c('Doublet'), 'Doublet', null, true]]);
    assert.deepEqual(F.absentCounts(p, INFO), { unticked: 2, ticked: 1 });
    assert.equal(F.absentCounts(base, INFO), null);
    const swapped = F.swapFactorMode(p, INFO, true).p;
    assert.deepEqual(F.absentRows(swapped, INFO, new Map()).map((r) => [r.id, r.ticked]).sort(), rows.map((r) => [r.id, r.ticked]).sort(), 'the same block in the other mode (H6)');
    assert.match(F.factorSummary(p, INFO), /2 unticked not in this dataset/);
    assert.match(F.factorSummary(p, INFO), /1 ticked not in this dataset/);
    for (const row of F.levelRows(p, INFO, new Map())) assert.ok(![c('Plasma'), c('pDC'), c('Doublet')].includes(row.id), 'an absent level is no row of the list');
});

test('Forget removes the level from either set with its rename and color, and nothing else; Forget all does it for every row', () => {
    const p = { ...base, unticked: ids('Plasma', 'T'), ticked: ids('Doublet'), labels: { [c('Plasma')]: 'Pl', [c('T')]: 'T lymph' },
        colors: { palette: 'tab10', overrides: { [c('Plasma')]: '#112233', [c('T')]: '#445566' } }, rest: 'exclude' };
    const one = F.forgetLevels(p, [c('Plasma')]);
    assert.deepEqual(one.unticked, ids('T'));
    assert.deepEqual(one.labels, { [c('T')]: 'T lymph' });
    assert.deepEqual(one.colors, { palette: 'tab10', overrides: { [c('T')]: '#445566' } });
    assert.equal(one.rest, 'exclude');
    const gone = F.forgetLevels(p, [c('Plasma'), c('Doublet')]);
    assert.deepEqual([gone.unticked, gone.ticked], [ids('T'), undefined]);
    const lastOne = F.forgetLevels({ ...base, labels: { [c('X')]: 'x' }, colors: { overrides: { [c('X')]: '#000000' } }, unticked: ids('X') }, [c('X')]);
    assert.deepEqual(Object.keys(lastOne), ['source'], 'empty fields are not written');
});

// ================================================================================================ the factor carried to another place

test('a factor copied, made a grouping of its own, or saved from a Count Plot input carries the remembered sets and the mode', () => {
    const p = { ...base, unticked: ids('T'), ticked: ids('B'), fixed: true };
    // the copy is a factor added: it carries the sets and the mode, and gets its own default colours (it starts after its twin's 10, design 12c)
    assert.deepEqual(F.duplicateFactor([p], 0)[1], { ...p, colors: { start: 10 } });
    assert.deepEqual(F.groupingOfFactor(p).partitionings[0], p);
});

// ================================================================================================ F6: a reply never prunes what is stored for an absent level

const ABSENT = c('Gone');

function worldWith(raw, present) {
    const recipe = recipeOf({ partitionings: [{ ...base }], ...raw });
    const levels = present.map(c);
    const rd = { partitionings: [{ levels, categories: levels, counts: levels.map(() => 10) }], groups: levels.map((id) => ({ key: [id], n: 10 })) };
    const generated = generatedGroupNames(recipe, rd);
    const got = groupingColours(recipe, rd, generated);
    return { recipe, rd, ord: O.groupingOrder(recipe, rd, groupNames(recipe, rd), { generated, colours: { factors: got.factors, groups: got.groups } }) };
}

test('F6, the factor\'s own store: its remembered sets, renames and colors for an absent level survive every operation of the editor', () => {
    const p = { ...base, unticked: [ABSENT], ticked: ids('Away'), labels: { [ABSENT]: 'Gone name' }, colors: { overrides: { [ABSENT]: '#abcdef' } } };
    const ops = [F.tickLevel(p, INFO, c('T'), false), F.tickAll(p, INFO), F.tickNone(p, INFO), F.setRest(p, 'exclude'), F.renameLevel(p, c('T'), 'tee'),
        F.swapFactorMode(p, INFO, true).p, F.swapFactorMode(F.swapFactorMode(p, INFO, true).p, INFO, false).p,
        recipeOf({ partitionings: [p] }).partitionings[0]];
    for (const q of ops) {
        assert.ok(levelState(q).unticked.includes(ABSENT) && levelState(q).ticked.includes(c('Away')), 'the remembered state stays');
        assert.equal(q.labels[ABSENT], 'Gone name');
        assert.equal(q.colors.overrides[ABSENT], '#abcdef');
    }
});

test('F6, the grouping\'s order: anchors, names, colors and the eye of an absent group survive the replies that lack it', () => {
    const raw = { order: { anchors: [{ key: [ABSENT], after: [c('A')] }] },
        groupOverrides: [{ name: 'Gone name', key: [ABSENT], label: 'Gone label', color: '#123456' }],
        visible: { mode: 'except', keys: [[ABSENT]] } };
    const { recipe, ord } = worldWith(raw, ['A', 'B']);
    const kept = (r) => ({ anchors: (r.order || {}).anchors, overrides: r.groupOverrides, visible: r.visible });
    const before = JSON.stringify(kept(recipe));
    assert.ok(before.includes('Gone'), 'the recipe holds the entries');
    // the operations that run on a reply: the settle of stored anchors, the inert-entry drop, the legacy key conversion, a plain normalise
    const settled = O.settleStoredOrder(recipe, ord);
    const afterSettle = settled ? normalizeGrouping(O.applyPatch(recipe, settled.patch)).recipe : recipe;
    assert.ok(JSON.stringify(kept(afterSettle)).includes('Gone'), 'settling the anchors keeps the absent group\'s entries');
    const pruned = O.withoutInertEntries(recipe, ord);
    assert.ok(JSON.stringify(kept(pruned)).includes('Gone name') && JSON.stringify(kept(pruned)).includes('#123456'), 'an entry that sets a name and a color is not inert');
    assert.deepEqual(kept(normalizeGrouping(JSON.parse(JSON.stringify(recipe))).recipe), kept(recipe), 'normalising again changes nothing');
    const legacy = O.convertKeys(recipe, ord);
    assert.ok(!legacy, 'a current order has nothing to convert');
});

test('F6, a returning level: its name, color and place are there again; a level never stored is new', () => {
    const raw = { partitionings: [{ ...base, labels: { [ABSENT]: 'Gone name', [c('A')]: 'Alpha' }, colors: { overrides: { [ABSENT]: '#abcdef' } }, unticked: [ABSENT] }] };
    const away = worldWith(raw, ['A', 'B']);
    const back = worldWith(raw, ['A', 'B', 'Gone']);
    const nameOf = (w, id) => w.ord.all.find((g) => g.key[0] === id);
    assert.equal(nameOf(away, ABSENT), undefined, 'absent: no group');
    // unticked, so not a group when it returns either, but its rename is in the list (levelRows)
    const rows = F.levelRows(back.recipe.partitionings[0], { levels: ids('A', 'B', 'Gone'), categories: ids('A', 'B', 'Gone'), counts: [1, 1, 1] }, new Map());
    const gone = rows.find((r) => r.id === ABSENT);
    assert.deepEqual([gone.label, gone.ticked], ['Gone name', false], 'the returning level is still unticked and has its name');
    assert.equal(back.recipe.partitionings[0].colors.overrides[ABSENT], '#abcdef', 'and its color');
    const fresh = F.levelRows(back.recipe.partitionings[0], { levels: ids('A', 'B', 'Gone', 'New'), categories: ids('A', 'B', 'Gone', 'New'), counts: [1, 1, 1, 1] }, new Map());
    assert.equal(fresh.find((r) => r.id === c('New')).ticked, true, 'a never-stored level is new: ticked');
});

test('a grouping inlined into another sends its factors\' effective lists too (the nested recipe), and its hash takes them', () => {
    const inner = recipeOf({ partitionings: [{ ...base, unticked: ids('T') }, { source: { type: 'obs', key: 'batch' }, fixed: true, ticked: ['c:1'] }] });
    const outer = recipeOf({ partitionings: [{ source: { type: 'cell-group', key: 'cell-grouping-X' } }] });
    const ctx = { inlineRecipe: (src) => (src.type === 'cell-group' ? { grouping: inner } : null) };
    const sent = serverRequest(outer, ctx, { codes: false }).partitionings[0].source.recipe.partitionings;
    assert.deepEqual(sent[0].unticked, ids('T'));
    assert.deepEqual([sent[1].levels, sent[1].unticked, sent[1].ticked, sent[1].fixed], [['c:1'], undefined, undefined, undefined]);
    const hash = (r) => groupingHasher(outer, (src) => (src.key === 'cell-grouping-X' ? groupingHasher(r)(r) : null))(outer);
    const other = recipeOf({ partitionings: [{ ...base, unticked: ids('B') }, { source: { type: 'obs', key: 'batch' }, fixed: true, ticked: ['c:1'] }] });
    assert.notEqual(hash(inner), hash(other), 'the upstream grouping\'s lists are in the outer grouping\'s hash');
    const inert = recipeOf({ partitionings: [{ ...base, unticked: ids('T'), ticked: ids('B') }, { source: { type: 'obs', key: 'batch' }, fixed: true, ticked: ['c:1'], unticked: ['c:2'] }] });
    assert.equal(hash(inner), hash(inert), 'an inert set does not change it');
});

// ================================================================================================ over the level limit (Amendment 3d)

const { computeRecipe, needsLevels, factorLimit, needsGate } = await import('../../../static/js/utils/factor-limit.js');
const { change, diffOf } = await import('../../../static/js/utils/plot-levels.js');
const told = (count) => () => ({ count, cap: 2000 });                  // what the server's too_many_levels refusal told (utils/factor-limit.js `known`)
const OVER = told(5000);
const UNDER = () => null;                                              // nothing told: under the limit, however many categories are declared

test('a categorical column over the limit is over; a column under it, a bin and a table are not', () => {
    assert.deepEqual(factorLimit(base, OVER), { over: true, count: 5000, cap: 2000 });
    assert.equal(factorLimit(base, UNDER).over, false, 'a column with 5,000 declared categories but fewer holding a cell is never refused, so it is never over');
    assert.equal(factorLimit({ ...base, binning: { method: 'equal_count' } }, OVER).over, false);
    assert.equal(factorLimit({ source: { type: 'table', key: 'cell-table-X' } }, OVER).over, false);
    assert.equal(factorLimit(base, undefined).over, false);
});

test('over the limit only ticked applies: the recipe a request is made from carries it as a kept list; the stored keys are not touched', () => {
    const stored = recipeOf({ partitionings: [{ ...base, unticked: ids('B'), ticked: ids('T', 'NK'), fixed: false }] });
    const sent = computeRecipe(stored, OVER);
    assert.deepEqual(sent.partitionings[0].levels, ids('T', 'NK'), 'levels = the ticked set');
    for (const key of ['ticked', 'unticked', 'fixed']) assert.equal(sent.partitionings[0][key], undefined, `${key} does not go to the server`);
    assert.deepEqual(stored.partitionings[0].unticked, ids('B'), 'the stored recipe still has all three (crossing the limit writes nothing)');
    assert.equal(sent.partitionings[0].rest, 'exclude', 'no rest group: N ticked levels plus an other group would be N + 1 groups, over a cap of N');
    const full = recipeOf({ partitionings: [{ ...base, ticked: Array.from({ length: 2000 }, (_, i) => c(`x${i}`)) }] });
    const body = serverRequest(computeRecipe(full, OVER), {}, { codes: false }).partitionings[0];
    assert.equal(body.levels.length, 2000);
    assert.equal(body.rest, 'exclude', 'a request for a kept list at the cap leaves the rest out, so it cannot exceed the cap');
    assert.equal(computeRecipe(stored, UNDER), stored, 'under the limit it is the same object: the stored mode applies again (I4)');
});

test('a factor over the limit with no level ticked, or too many ticked, makes the grouping wait; with a subset it does not', () => {
    const none = recipeOf({ partitionings: [{ ...base, unticked: ids('B') }] });
    assert.deepEqual(needsLevels(none, OVER), { index: 0, count: 5000, cap: 2000, ticked: 0, tooMany: false });
    assert.equal(needsLevels(none, UNDER), null, 'under the limit nothing waits');
    const some = recipeOf({ partitionings: [{ ...base, ticked: ids('B', 'T') }] });
    assert.equal(needsLevels(some, OVER), null);
    const many = recipeOf({ partitionings: [{ ...base, ticked: Array.from({ length: 2001 }, (_, i) => c(`x${i}`)) }] });
    assert.equal(needsLevels(many, OVER).tooMany, true);
    const gate = needsGate(needsLevels(none, OVER));
    assert.deepEqual([gate.state, gate.reason, gate.message], ['refused', 'too_many_levels', 'needs levels']);
});

test('the one grouping that is over waits even beside factors that are fine, and the first factor over names itself', () => {
    const r = recipeOf({ partitionings: [{ source: { type: 'obs', key: 'condition' } }, { ...base }] });
    const known = (p) => (p.source.key === 'cell_type' ? { count: 5000, cap: 2000 } : null);
    assert.equal(needsLevels(r, known).index, 1);
});

test('a tick over the limit is an ordinary tick into ticked: it never writes fixed or fills unticked, and stops at the cap', () => {
    const lim = { over: true, count: 5000, cap: 2 };
    const present = ids('A', 'B', 'C', 'D');
    let state = levelState(base);
    state = change(state, present, diffOf(state, present, ids('A'), lim), lim);
    assert.deepEqual(state, { fixed: false, ticked: ids('A'), unticked: [] }, 'no fixed over the limit, and no unticked');
    state = change(state, present, diffOf(state, present, ids('A', 'B', 'C'), lim), lim);
    assert.deepEqual(state.ticked, ids('A', 'B'), 'the cap is two');
    state = change(state, present, { off: present }, lim);
    assert.deepEqual([state.ticked, state.unticked], [[], []], 'Tick none writes nothing to unticked, so it never writes thousands of ids');
});

// ------------------------------------------------------------------------------------------- I4: over to under, said once

const { createOverKnowledge } = await import('../../../static/js/utils/factor-limit.js');
const { describeStatus } = await import('../../../static/js/panels/cell-grouping/status.js');

test('a factor that was over in the last dataset and is not now is said once the grouping is ready, for as long as the recipe stands', () => {
    const r = recipeOf({ partitionings: [{ ...base }] });
    const lim = createOverKnowledge();
    lim.learn({ reason: 'too_many_levels', partitioning: 0, count: 5000, limit: 2000 }, r);
    assert.deepEqual(lim.underAgain(r, true), [], 'still over: nothing to say');
    lim.clear();
    assert.deepEqual(lim.underAgain(r, false), [], 'not before the grouping is ready');
    assert.deepEqual(lim.underAgain(r, true), [{ index: 0, fixed: false }]);
    assert.deepEqual(lim.underAgain(r, true), [{ index: 0, fixed: false }], 'the same line while the recipe is the same');
    assert.deepEqual(lim.underAgain(recipeOf({ partitionings: [{ ...base }] }), true), [], 'an edit ends it');
    const text = describeStatus({ recipe: r, snap: { state: 'ready', values: { reply: { n_shown: 5, n_grouped: 5, groups: [{ key: [], n: 5 }] } } },
        cells: 5, nameOf: () => 'cell_type', missing: [], under: [{ index: 0, fixed: false }] }).text;
    assert.equal(text, 'cell_type is under the limit again: new levels start ticked. 1 group · 5 of 5 cells in a group');
});

test('a factor the next dataset is over again is not said to be under, and a fixed list says "unticked"', () => {
    const r = recipeOf({ partitionings: [{ ...base, fixed: true, ticked: ids('B') }] });
    const lim = createOverKnowledge();
    const refusal = { reason: 'too_many_levels', partitioning: 0, count: 5000, limit: 2000 };
    lim.learn(refusal, r);
    lim.clear();
    lim.learn(refusal, r);
    assert.deepEqual(lim.underAgain(r, true), []);
    lim.clear();
    assert.deepEqual(lim.underAgain(r, true), [{ index: 0, fixed: true }]);
});

test('waitsToLearn: a dependant says nothing of an obs column refused for its levels until the upstream grouping has learned it', async () => {
    const { waitsToLearn } = await import('../../../static/js/utils/factor-limit.js');
    const up = (...types) => ({ shape: { sources: () => types.map((type) => ({ type })) } });
    const recipeOf = () => ({});
    const refused = { state: 'refused', reason: 'too_many_levels' };
    assert.equal(waitsToLearn(refused, up('obs'), recipeOf), true);
    assert.equal(waitsToLearn({ ...refused, message: 'needs levels' }, up('obs'), recipeOf), false, 'the gate itself is the sentence');
    assert.equal(waitsToLearn(refused, up('table'), recipeOf), false, 'a factor that is not a column never learns, so the refusal is said');
    assert.equal(waitsToLearn({ state: 'refused', reason: 'too_many_groups' }, up('obs'), recipeOf), false);
    assert.equal(waitsToLearn({ state: 'computing', reason: 'too_many_levels' }, up('obs'), recipeOf), false);
    assert.equal(waitsToLearn(refused, null, recipeOf), false);
});

test('needsFromRefusal: the server refusal of an obs column for its levels is the gate that waits for levels, with the column named; other refusals are as they were', async () => {
    const { needsFromRefusal } = await import('../../../static/js/utils/factor-limit.js');
    const recipe = { partitionings: [{ source: { type: 'obs', key: 'cell_type' } }, { source: { type: 'obs', key: 'age' }, binning: { bins: 4 } }, { source: { type: 'table' } }] };
    const refused = (partitioning, reason = 'too_many_levels') => ({ state: 'refused', refused: { reason, count: 6, limit: 5, partitioning } });
    const made = needsFromRefusal(refused(0), recipe);
    assert.deepEqual([made.message, made.name, made.count, made.limit, made.partitioning, made.tooMany], ['needs levels', 'cell_type', 6, 5, 0, false]);
    assert.equal(needsFromRefusal(refused(1), recipe).message, undefined, 'a binned number is refused for its bins, with its own ways out');
    assert.equal(needsFromRefusal(refused(2), recipe).message, undefined, 'a factor that is not a column is a refusal');
    assert.equal(needsFromRefusal(refused(0, 'too_many_groups'), recipe).message, undefined);
    assert.equal(needsFromRefusal({ state: 'refused' }, recipe).message, undefined);
});
