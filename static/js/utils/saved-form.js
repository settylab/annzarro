/**
 * The registry of each panel type's saved form (design D1 of the review decisions): a function that takes a panel's configuration and gives
 * what a saved view would keep of it, by the schema's own account: the declared keys, without those the schema marks `transient` (runtime
 * state a live panel carries and a saved one does not) and without the values at their schema default. view-diff.js compares two saved
 * forms when the panel summaries agree, so "Unchanged" is never said of a setting no summary shows.
 * Registered by panels/saved-forms.js, imported beside panels/summaries/index.js; a type with none has no saved form (nothing is claimed of it).
 */
const registry = new Map();

/** @param {string} type @param {(config: Object) => Object} savedForm */
export function registerSavedForm(type, savedForm) {
    registry.set(type, savedForm);
}

/** The saved form of a configuration, or null for a type that has none registered. */
export function savedFormOf(type, config) {
    const fn = registry.get(type);
    if (!fn) return null;
    try {
        return fn(config && typeof config === 'object' ? config : {});
    } catch {
        return null;
    }
}
