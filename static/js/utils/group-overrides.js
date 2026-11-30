/**
 * Which `groupOverrides` entry a group has (decision 38, with the 0.8.2 rule: an entry with a key belongs to the group of that key). Its own module,
 * with no import but level-id.js, so the colour module and the figures that read it load nothing of the page.
 *
 * Pure, so Node tests cover it.
 */
import { RESERVED, canonKey } from './level-id.js';

const isCollected = (key) => Array.isArray(key) && key.length === 1 && key[0] === RESERVED.small;

/**
 * The `groupOverrides` entry each group of a reply has now, or null (decision 38, with the 0.8.2 rule): an entry that
 * has a `key` belongs to the group of that key, whatever the group is called; one with no key (written by 0.8.0 or 0.8.1)
 * belongs to the group of its generated name. The collected small group is matched by name only.
 * @param {Object} recipe
 * @param {{key: string[]}[]} groups - the groups of the reply
 * @param {string[]} generated - the generated name of each group (`generatedGroupNames`)
 * @returns {(Object|null)[]} one per group, in the reply's order
 */
export function groupOverridesOf(recipe, groups, generated) {
    const list = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    if (!list.length) return groups.map(() => null);
    const byName = new Map();
    const byKey = new Map();
    for (const o of list) {
        if (Array.isArray(o.key)) byKey.set(canonKey(o.key), o);
        else byName.set(o.name, o);
    }
    return groups.map((g, i) => {
        if (byKey.size && !isCollected(g.key) && byKey.has(canonKey(g.key))) return byKey.get(canonKey(g.key));
        return byName.get(generated[i]) || null;
    });
}

