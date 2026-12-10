/**
 * The entries of a Cell-Gene Plot's list (UX 3.2): the pure operations on `config.sections` (add, duplicate, remove, move, show as
 * Genes / One row, rename), moved out of sections.js so that file has room. No DOM, and no import of sections.js (it re-exports these).
 */

const ROWS = Object.freeze(['genes', 'set']);

const withSections = (config, sections) => ({ ...config, sections });

/** Add genes: a section of `source` shown as its genes (UX 3.2). */
export function addSection(config, source) {
    return withSections(config, [...config.sections, { source, rows: 'genes' }]);
}

/**
 * ⋯ Duplicate: an independent copy after it, titled "<name> (copy)" when the section's name is given, so the two are
 * told apart in the list, on the brackets and on a one-row section's label (operator, 2026-11-23: identical, the copy
 * looked like it was not drawn).
 * @param {Object} config
 * @param {number} i
 * @param {string} [name] - the section's title as shown
 */
export function duplicateSection(config, i, name) {
    if (!config.sections[i]) return config;
    const list = [...config.sections];
    const copy = JSON.parse(JSON.stringify(list[i]));
    if (name) copy.title = `${name} (copy)`;
    list.splice(i + 1, 0, copy);
    return withSections(config, list);
}

/** ⋯ Remove. */
export function removeSection(config, i) {
    if (!config.sections[i]) return config;
    return withSections(config, config.sections.filter((_, k) => k !== i));
}

/** ⋯ Move up / Move down, Alt+Up / Alt+Down, a drag: out of range, the same configuration. */
export function moveSection(config, from, to) {
    const n = config.sections.length;
    if (from < 0 || from >= n || to < 0 || to >= n || from === to) return config;
    const list = [...config.sections];
    const [item] = list.splice(from, 1);
    list.splice(to, 0, item);
    return withSections(config, list);
}

function editSection(config, i, edit) {
    if (!config.sections[i]) return config;
    const list = [...config.sections];
    list[i] = edit({ ...list[i] });
    return withSections(config, list);
}

/** Genes / One row. A one-row section's gene steps stay, so switching back and forth loses nothing. */
export function setSectionRows(config, i, rows) {
    if (!ROWS.includes(rows)) return config;
    return editSection(config, i, (s) => ({ ...s, rows }));
}

/** The title, edited in place; empty is the source's title again. */
export function setSectionTitle(config, i, title) {
    const text = String(title || '').trim();
    return editSection(config, i, (s) => {
        if (text) s.title = text; else delete s.title;
        return s;
    });
}

