/**
 * What a saved view keeps of a panel's configuration, by its descriptor (utils/saved-form.js registers this per type; utils/view-diff.js
 * compares the results): the declared keys that are not `transient`, each as written or else at its schema default, so that an absent key and
 * a key at its default read the same. Keys no descriptor declares are not compared: a live panel carries state of its own under such keys.
 * A size or an opacity the page computes (`autoPointSize`, `autoPointOpacity` on, the default) is left out: it follows the window, so it
 * is not a setting (the same rule as utils/recipe-view.js).
 */
import { defaultOf } from './vocabulary.js';

/** Keys the card never lists as an "other setting": the title and the id are shown on their own, the strip is the user's. */
const NOT_SETTINGS = new Set(['id', 'title', 'controlsVisible']);

/** A value the page computes while its `auto` switch is on (default on): the key and the switch that governs it. */
const FOLLOWS_AUTO = Object.freeze({ pointSize: 'autoPointSize', pointOpacity: 'autoPointOpacity' });

/** A table's filter with no condition is the default whatever its spelling (`null`, `{}`, `{logic}`, `{criteria: []}`): the page writes it several ways. */
const NORMALISE = Object.freeze({
    searchBuilderConfig: (value, spec) => (value === null || (typeof value === 'object' && !Array.isArray(value) && !(Array.isArray(value.criteria) && value.criteria.length))
        ? defaultOf(spec) : value)
});

/**
 * @param {{keys: Object}} descriptor
 * @returns {(config: Object) => Object} the effective saved form of a configuration of that type
 */
export function savedFormOfDescriptor(descriptor) {
    return (config) => {
        const out = {};
        for (const [key, spec] of Object.entries(descriptor.keys)) {
            if (spec.transient || NOT_SETTINGS.has(key)) continue;
            if (FOLLOWS_AUTO[key] && config[FOLLOWS_AUTO[key]] !== false) continue;
            const value = config[key] !== undefined ? config[key] : ('default' in spec ? defaultOf(spec) : undefined);
            if (value !== undefined) out[key] = NORMALISE[key] ? NORMALISE[key](value, spec) : value;
        }
        return out;
    };
}
