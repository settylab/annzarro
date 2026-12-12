/**
 * What a saved view keeps of a panel's configuration, by its descriptor: the declared keys that are not `transient` and not at their default
 * (utils/saved-form.js registers this per type; utils/view-diff.js compares the results). Keys no descriptor declares are not compared: a live
 * panel carries state of its own under such keys, and calling identical views Changed would teach people to ignore the card.
 */
import { defaultOf } from './vocabulary.js';

/** Keys the card never lists as an "other setting": the title and the id are shown on their own, the strip is the user's. */
const NOT_SETTINGS = new Set(['id', 'title', 'controlsVisible']);

/** JSON with sorted keys, so two values that mean the same compare equal whatever their key order. */
function canon(value) {
    if (Array.isArray(value)) return `[${value.map(canon).join(',')}]`;
    if (value && typeof value === 'object') {
        return `{${Object.keys(value).sort().filter((k) => value[k] !== undefined).map((k) => `${JSON.stringify(k)}:${canon(value[k])}`).join(',')}}`;
    }
    return JSON.stringify(value === undefined ? null : value);
}

/**
 * @param {{keys: Object}} descriptor
 * @returns {(config: Object) => Object} the saved form of a configuration of that type
 */
export function savedFormOfDescriptor(descriptor) {
    return (config) => {
        const out = {};
        for (const [key, spec] of Object.entries(descriptor.keys)) {
            if (spec.transient || NOT_SETTINGS.has(key) || config[key] === undefined) continue;
            if ('default' in spec && canon(config[key]) === canon(defaultOf(spec))) continue;
            out[key] = config[key];
        }
        return out;
    };
}
