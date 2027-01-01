/**
 * The focused cell, gene and species that the page set by itself: the first name where the old one is gone, those of a link, a species
 * read from the names. They are no step of the user's: they belong to the history entry that stands, and count as written there.
 */
const PARTS = { focusedGeneChanged: ['focusedGene'], focusedCellChanged: ['focusedCell', 'cellRows'], taxonomyIdChanged: ['taxonomyId', 'taxonomySource'] };

export function createPageFocus() {
    const own = new Set();
    return {
        /** Whether `event` says that a focus was set. */
        signals: (event) => !!event && event.type in PARTS,
        /** Notes who set the focus that `event` names; gives back whether it was the page. */
        note({ type, detail }) {
            const byPage = !!detail && (detail.byPage === true || detail.source === 'inferred');
            PARTS[type].forEach((part) => (byPage ? own.add(part) : own.delete(part)));
            return byPage;
        },
        parts: () => [...own],
        /** `held`, the key of a view (`path\nviewJson`), with the parts of the focus the page set as `live` has them. */
        over(held, live, parts = [...own]) {
            const [path, json] = held.split('\n'), [at, now] = live.split('\n');
            if (!parts.length || !json || !now || path !== at) return held;
            const view = JSON.parse(json), was = view.constants || {}, is = JSON.parse(now).constants || {};
            const names = [...new Set([...Object.keys(is), ...Object.keys(was)])];      // in the order of the view on screen: the keys are compared as text
            const constants = Object.fromEntries(names.map((name) => [name, (parts.includes(name) ? is : was)[name]]).filter(([, value]) => value !== undefined));
            return `${path}\n${JSON.stringify({ ...view, constants })}`;
        }
    };
}
