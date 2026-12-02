/**
 * The pure path of a drag in the Cell Grouping list, for the tests of the drop's placement (0.8.2, drag-placement-fix-082.md):
 * a reading of the levels of one grouping, the order it gives, the move of one row (`dropSlot` -> `moveTarget` -> `moveInOrder`
 * -> `applyPatch` -> `groupingOrder`), and every anchor state a three or four row list can be in.
 */
const U = '../../../../static/js/';
export const O = await import(U + 'utils/grouping-order.js');
const { normalizeGrouping, groupNames, generatedGroupNames } = await import(U + 'utils/cell-grouping.js');
const { groupingColours } = await import(U + 'utils/grouping-colours.js');
export const { moveTarget, dropSlot } = await import(U + 'panels/cell-grouping/group-rows.js');

export const ROW = 28;

/** The recipe and reading of a grouping by one column whose levels are `levelNames`, in that base order. */
export function make(levelNames, order, extra = {}) {
    const levels = levelNames.map((n) => `c:${n}`);
    const raw = { version: 1, partitionings: [{ source: { type: 'obs', key: 'Direction' } }], ...(order ? { order } : {}), ...extra };
    const norm = normalizeGrouping(raw);
    const rd = { partitionings: [{ levels, counts: levels.map((_, i) => 50 - i) }], groups: levels.map((id, i) => ({ key: [id], n: 50 - i })) };
    return { recipe: norm.recipe, rd };
}
export function ordOf(recipe, rd) {
    const generated = generatedGroupNames(recipe, rd);
    const names = groupNames(recipe, rd);
    const got = groupingColours(recipe, rd, generated);
    return O.groupingOrder(recipe, rd, names, { generated, colours: { factors: got.factors, groups: got.groups } });
}

/**
 * A reader of the order of recipes that differ in their `order` only, for the sweeps that make millions of reads: the generated names,
 * the names and the colours do not depend on the order (colours and names never change with the order: grouping-order.test.mjs), so
 * they are made once, from `recipe`, and `read(recipe2)` is the order alone. Every read of a recipe with another setting needs `ordOf`.
 */
export function orderReader(recipe, rd) {
    const generated = generatedGroupNames(recipe, rd);
    const names = groupNames(recipe, rd);
    const got = groupingColours(recipe, rd, generated);
    const colours = { factors: got.factors, groups: got.groups };
    return (r) => O.groupingOrder(r, rd, names, { generated, colours });
}
/** The names of the rows as shown, the collected small group left out. */
export const seq = (ord) => ord.all.filter((g) => !g.small).map((g) => g.key[0].slice(2));
export const expectMove = (list, from, to) => { const r = list.filter((_, i) => i !== from); r.splice(to, 0, list[from]); return r; };

/** Move the row at `from` to end at index `to` (0-based), the way the grid's drop does it. `read`: the order of `recipe` when the caller has it. */
export function move(recipe, rd, from, to, read = null) {
    const ord = read || ordOf(recipe, rd);
    const key = ord.all[from].key;
    const t = moveTarget(ord.all, key, to + 1);
    const out = t ? O.moveInOrder(recipe, ord, key, t.before) : null;
    if (!out) return { recipe, moved: false };
    return { recipe: O.applyPatch(recipe, out.patch), moved: true };
}

const perms = (a) => (a.length <= 1 ? [a] : a.flatMap((x, i) => perms(a.filter((_, j) => j !== i)).map((p) => [x, ...p])));

/** Every anchor combination of `names`: each row has none, first, last or after another; pinned or not; in every stored order. */
export function* anchorStates(names) {
    const opts = (g) => [null, { after: null }, { last: true }, ...names.filter((x) => x !== g).map((x) => ({ after: [`c:${x}`] }))];
    const rec = function* (i, acc) {
        if (i === names.length) { yield acc; return; }
        for (const o of opts(names[i])) for (const pin of o ? [false, true] : [false]) yield* rec(i + 1, o ? [...acc, { key: [`c:${names[i]}`], ...o, ...(pin ? { pin: true } : {}) }] : acc);
    };
    for (const set of rec(0, [])) for (const p of perms(set)) yield p;
}
export { perms };

/** The states the tests walk: 3 and 4 rows, three rules; the 4-row states with 4 anchors and a pin are left out for time. */
export function* states() {
    for (const names of [['a', 'b', 'c'], ['a', 'b', 'c', 'd']]) {
        for (const rule of [{}, { by: 'size' }, { by: 'name', reverse: true }]) {
            for (const anchors of anchorStates(names)) {
                if (names.length === 4 && anchors.length > 3 && anchors.some((a) => a.pin)) continue;
                const order = anchors.length ? { ...rule, mode: 'manual', anchors } : (Object.keys(rule).length ? rule : null);
                yield { names, rule, anchors, ...make(names, order) };
            }
        }
    }
}
