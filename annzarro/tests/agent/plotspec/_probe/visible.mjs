// review probe: the page's normalizeVisible / normalizeGrouping / groupingOrder on chosen inputs
import fs from 'node:fs';
const { normalizeVisible, ownOffOf } = await import('../../../../../static/js/utils/group-visible.js');
const { normalizeGrouping } = await import('../../../../../static/js/utils/cell-grouping.js');
const { groupingOrder } = await import('../../../../../static/js/utils/grouping-order.js');
const { offIndexes } = await import('../../../../../static/js/utils/group-shown-codes.js');
const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const out = {};
for (const [name, raw] of Object.entries(cases.visible)) {
  out[name] = normalizeVisible(raw, () => {});
}
const grp = {};
for (const [name, c] of Object.entries(cases.grouping)) {
  const { recipe } = normalizeGrouping({ version: 1, ...c.raw });
  const reply = { partitionings: c.levels.map((lv) => ({ kind: 'categorical', levels: lv.map(([id, n]) => ({ id, n })) })),
                  groups: c.groups.map(([key, n]) => ({ key, n })) };
  let off = null, err = null;
  try { const ord = groupingOrder(recipe, reply); off = offIndexes(ord); } catch (e) { err = String(e); }
  grp[name] = { visible: recipe.visible ?? null, off, err };
}
console.log(JSON.stringify({ visible: out, grouping: grp }));
