/**
 * The entries of a Cell-Gene Plot's list (UX 3.2): the pure operations on `config.sections` (add, duplicate, remove, move, show as
 * Genes / One row, rename), moved out of sections.js so that file has room. No DOM, and no import of sections.js (it re-exports these).
 */

const ROWS = Object.freeze(['genes', 'set', 'both']);
const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
const isText = (v) => typeof v === 'string' && v !== '';

/** The most single genes a plot takes by adding (a client limit on the control list, not on cost: a link with more opens whole). */
// export-unused-ok: the Node test states the cap
export const MAX_SINGLE_GENES = 100;

/** A single gene: `{gene: 'CD3E'}`, a row of its own with no section title and no form. */
export const isGeneEntry = (entry) => isObject(entry) && isText(entry.gene) && !isText(entry.source);

/**
 * One entry of a link, cleaned: a section `{source, rows: 'genes'|'set'|'both', title?}` or a single gene `{gene}`. A section's
 * `genes`, `color` and `size` of an earlier build's one-row step are dropped silently; a `gene` beside a `source` is dropped (the
 * section wins); a single gene keeps nothing but its name.
 * @returns {?Object} null (with a problem line) for an entry with neither
 */
export function cleanEntry(raw, i, problems) {
    if (isGeneEntry(raw)) return { gene: raw.gene };
    if (!isObject(raw) || !isText(raw.source)) {
        problems.push(`entry ${i + 1}: no source and no gene, left out`);
        return null;
    }
    const out = { ...raw };
    if (!ROWS.includes(raw.rows)) {
        if ('rows' in raw) problems.push(`section ${i + 1}: rows ${JSON.stringify(raw.rows)} is not genes or set, genes used`);
        out.rows = 'genes';
    }
    if ('title' in raw && !isText(raw.title)) delete out.title;
    delete out.color;
    delete out.size;
    delete out.genes;
    delete out.gene;
    return out;
}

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
    if (!config.sections[i] || isGeneEntry(config.sections[i])) return config;      // a single gene has no form and no title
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


/** The index of `gene` among the single-gene entries, or -1. */
const singleAt = (config, gene) => config.sections.findIndex((e) => isGeneEntry(e) && e.gene === gene);

/**
 * Whether `gene` can be added as a single gene now: not when there is none, when it already is one (`position`, 1-based), or at the cap.
 * @returns {{ok: boolean, reason?: string, position?: number}}
 */
export function canAddGene(config, gene) {
    if (!isText(gene)) return { ok: false, reason: 'No gene is focused. Pick one in Focused Gene, or click a gene in a plot.' };
    const at = singleAt(config, gene);
    if (at >= 0) return { ok: false, position: at + 1, reason: `Already a row of its own (position ${at + 1}).` };
    if (config.sections.filter(isGeneEntry).length >= MAX_SINGLE_GENES) {
        return { ok: false, reason: `A plot holds up to ${MAX_SINGLE_GENES} single genes. Put a longer list in a signature.` };
    }
    return { ok: true };
}

/** Add genes ▾ ▸ the focused gene: a single gene as the last entry; the same configuration when it cannot be added. */
export function addGene(config, gene) {
    if (!canAddGene(config, gene).ok) return config;
    return withSections(config, [...config.sections, { gene }]);
}

/**
 * The entries the plot is planned from: each `rows: 'both'` section becomes two, its genes then one row, each marked `of` its index
 * in `sections`; any other entry is itself with its own index as `of`. Everything downstream sees ordinary sections.
 * @returns {Array<{entry: Object, of: number}>} `entry` is the section as the plan reads it (`rows` genes or set)
 */
export function planEntries(sections) {
    const out = [];
    sections.forEach((entry, of) => {
        if (isObject(entry) && entry.rows === 'both') {
            out.push({ entry: { ...entry, rows: 'genes' }, of }, { entry: { ...entry, rows: 'set' }, of });
        } else {
            out.push({ entry, of });
        }
    });
    return out;
}

/**
 * A single-gene entry as the plan reads a source: no adapter, the gene itself when the dataset has it. A gene it lacks has no row
 * (its chip says so), so `genes` is empty and `empty` says why.
 */
export function resolveGeneEntry(gene, hasGene) {
    const has = !!hasGene(gene);
    return { key: `gene|${gene}|${has}`, kind: 'gene', title: gene, genes: has ? [gene] : [], total: 1, missing: has ? 0 : 1, down: 0, recipe: null,
        scoreRecipe: () => null, empty: has ? null : `${gene} is not in this dataset; no row is drawn.` };
}

/** The genes of the single-gene entries, in the list's order, whether adjacent or not. */
export const singleGenesOf = (config) => config.sections.filter(isGeneEntry).map((e) => e.gene);

/**
 * Make a signature from these N genes: every single gene goes, and one section `{source, rows: 'genes'}` stands at the position of the
 * first of them; the sections between keep their order. The same configuration with fewer than two single genes.
 */
export function chipsToSection(config, source) {
    const first = config.sections.findIndex(isGeneEntry);
    if (config.sections.filter(isGeneEntry).length < 2) return config;
    const list = [];
    config.sections.forEach((e, i) => { if (i === first) list.push({ source, rows: 'genes' }); else if (!isGeneEntry(e)) list.push(e); });
    return withSections(config, list);
}
