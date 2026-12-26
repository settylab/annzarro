// Review round 2 (grids): the page's groupingOrder over normalizeGrouping(raw) for RAW stored configs; writes annzarro/tests/data/review2_grouping_cases.json.
// Run: node annzarro/tests/js/review2-grouping-cases.mjs
const { groupingOrder } = await import('../../../static/js/utils/grouping-order.js');
const { normalizeGrouping } = await import('../../../static/js/utils/cell-grouping.js');
const { groupLevelId } = await import('../../../static/js/utils/level-id.js');
const c = (n) => `c:${n}`;
const part = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const reply = (factors, groups) => ({
    partitionings: factors.map((levels) => ({ kind: 'categorical', levels: levels.map(([id, n]) => ({ id, n })) })),
    groups: groups.map(([key, n]) => ({ key, n })) });
const reading = (r) => ({ ...r, partitionings: r.partitionings.map((p) => ({ ...p, levels: p.levels.map((l) => l.id), counts: p.levels.map((l) => l.n) })) });
// reply order deliberately not the level order; ties of size; an empty level in the middle; @na with cells
const L = [[c('t3'), 7], [c('t1'), 9], [c('t0'), 0], [c('t2'), 7], ['@na', 2]];
const G = [[[c('t2')], 7], [[c('t1')], 9], [[c('t3')], 7], [['@na'], 2]];
const R1 = reply([L], G);
const RS = reply([[[c('u'), 50], [c('v'), 4], [c('w'), 3], [c('x'), 0]]], [[[c('u')], 50], [['@small'], 7]]);
const R2 = reply([[[c('p'), 6], [c('q'), 6]], [['y', 6], ['z', 6]]], [[[c('q'), 'z'], 3], [[c('p'), 'y'], 3], [[c('q'), 'y'], 3], [[c('p'), 'z'], 3]]);
const RU = reply([[[c('é'), 3], [c('Z'), 3], [c('a\u0001'), 3], [c('😀'), 3]]], [[[c('😀')], 3], [[c('é')], 3], [[c('Z')], 3], [[c('a\u0001')], 3]]);
const P = { partitionings: [part('p')] };
const CASES = [
  ['legacy 0.8.2 entry off', { ...P, groupOverrides: [{ name: 't1', key: [c('t1')], off: true }] }, R1],
  ['legacy entry off plus visible except', { ...P, visible: { mode: 'except', keys: [[c('t3')]] }, groupOverrides: [{ name: 't1', key: [c('t1')], off: true }] }, R1],
  ['only with no keys field', { ...P, visible: { mode: 'only' } }, R1],
  ['only with keys not a list', { ...P, visible: { mode: 'only', keys: 'x' } }, R1],
  ['only with a numeric key and a good key', { ...P, visible: { mode: 'only', keys: [[1], [c('t2')]] } }, R1],
  ['except with numeric keys only', { ...P, visible: { mode: 'except', keys: [[3], ['']] } }, R1],
  ['unknown by with reverse', { ...P, order: { by: 'count', reverse: true } }, R1],
  ['capitalised Size with reverse', { ...P, order: { by: 'Size', reverse: true } }, R1],
  ['reverse as a string', { ...P, order: { reverse: 'true' } }, R1],
  ['by size ties, reply order not level order', { ...P, order: { by: 'size' } }, R1],
  ['by size reversed ties', { ...P, order: { by: 'size', reverse: true } }, R1],
  ['default with empty in middle', { ...P }, R1],
  ['reverse with empty in middle', { ...P, order: { reverse: true } }, R1],
  ['anchors without manual mode', { ...P, order: { by: 'size', anchors: [{ key: [c('t3')], after: null }] } }, R1],
  ['small group, only on u', { ...P, small: { threshold: 5 }, visible: { mode: 'only', keys: [[c('u')]] } }, RS],
  ['small group named in except', { ...P, small: { threshold: 5 }, visible: { mode: 'except', keys: [['@small'], [c('x')]] } }, RS],
  ['two factors by size ties reply order shuffled', { partitionings: [part('p'), part('q')], order: { by: 'size' } }, R2],
  ['two factors reversed, one off', { partitionings: [part('p'), part('q')], order: { reverse: true }, visible: { mode: 'except', keys: [[c('p'), 'z']] } }, R2],
  ['unicode keys default', { ...P }, RU],
  ['unicode keys except emoji', { ...P, visible: { mode: 'except', keys: [[c('😀')], [c('a\u0001')]] } }, RU],
  ['a key list in the order, alone', { ...P, order: { keys: [[c('t3')], [c('t2')], [c('t1')]] } }, R1],
  ['a key list in the order beside a rule', { ...P, order: { keys: [[c('t3')], [c('t2')]], by: 'size', reverse: true } }, R1],
  ['manual mode, only invalid anchors', { ...P, order: { mode: 'manual', by: 'size', anchors: [{ key: [c('t3')] }] } }, R1],
];
const out = CASES.map(([name, raw, r]) => {
  const { recipe } = normalizeGrouping({ version: 1, ...raw });
  const ord = groupingOrder(recipe, reading(r), undefined, {});
  return { name, raw: { version: 1, ...raw }, reply: r, expected: { order: ord.all.map((g) => groupLevelId(g.key)), off: ord.all.filter((g) => g.off).map((g) => groupLevelId(g.key)), groups: Array.from(ord.groups) } };
});
(await import('node:fs')).writeFileSync(new URL('../data/review2_grouping_cases.json', import.meta.url), JSON.stringify(out, null, 1) + '\n');
