/**
 * A panel's `_settings` defaults, built from its descriptor: the Cell Plot, the Gene Plot and the two tables use this
 * instead of a literal, so the descriptor is the code (the schema file is generated from the same descriptor).
 *
 * A descriptor may name `initial`: the keys the panel starts with. A key with a `default` that is not listed there is
 * documentation only (the panel assumes it when the key is absent, but does not put it into its settings, so a saved
 * config stays short). Without `initial`, every key that has a `default` is started with. `initialLook` names the
 * Plot Options fields (by id) the panel also starts with, at the kind's default (`descriptor.look`).
 */
import { defaultOf } from './vocabulary.js';
import { fieldOf, defaultOf as lookDefaultOf } from '../plot-utilities/options-schema.js';

/**
 * @param {{keys: Object, initial?: string[], look?: string|null, initialLook?: string[]}} descriptor
 * @returns {Object} a fresh object, sharing nothing with the descriptor
 */
export function settingsOf(descriptor) {
    const out = {};
    const names = descriptor.initial || Object.keys(descriptor.keys).filter((k) => 'default' in descriptor.keys[k]);
    for (const key of names) {
        const spec = descriptor.keys[key];
        if (!spec || !('default' in spec)) throw new Error(`${descriptor.type}: initial key "${key}" has no default`);
        out[key] = defaultOf(spec);
    }
    for (const id of descriptor.initialLook || []) {
        const field = fieldOf(descriptor.look, id);
        if (!field) throw new Error(`${descriptor.type}: initialLook "${id}" is not a Plot Options field of ${descriptor.look}`);
        out[field.path] = lookDefaultOf(field, descriptor.look, {});
    }
    return out;
}
