/**
 * A grouping's factors as a consumer draws them (the Cell-Gene Plot's colour strips, the Count Plot's rings): pure
 * functions of a recipe, the reply that has the groups and the upstream names, colours and order of the seam
 * (utils/group-sources.js). No DOM, no page state.
 */
import { groupLevelId } from './level-id.js';
import { NO_COLOUR } from './grouping-colours.js';

/**
 * @type {WeakMap<Object, {names: Object, generatedNames: Object, colors: Object, order: string[], off: string[]}>} an upstream grouping's
 * order -> its groups as the levels of a factor: `g:<key>` to the name, the generated name and the colour, and the ids in
 * the upstream's display order. The empty groups are in them (no cell shown has them), the collected one too.
 */
const levelMaps = new WeakMap();

/**
 * The groups of an upstream grouping (its `groupingOrder`) as the levels of a factor of a part that uses it.
 * @param {{all: Object[]}} ord
 */
export function groupsAsLevels(ord) {
    let out = levelMaps.get(ord);
    if (!out) {
        out = { names: {}, generatedNames: {}, colors: {}, order: [], off: [] };
        for (const g of ord.all) {
            const id = groupLevelId(g.key);
            if (g.off) out.off.push(id);
            out.names[id] = g.name;
            out.generatedNames[id] = g.generated;
            out.colors[id] = g.colour || NO_COLOUR;
            out.order.push(id);
        }
        levelMaps.set(ord, out);
    }
    return out;
}
