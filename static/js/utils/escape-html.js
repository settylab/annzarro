/**
 * Escaping for text that reaches markup. Panel, group and column names, dataset and
 * panel-set names, and values in a dataset come from share links, panel sets and files
 * other people made, so none of them is trusted as HTML. Prefer textContent or DOM
 * construction; where a template string is unavoidable, every interpolated value that
 * is not a constant goes through escapeHtml (element text and quoted attributes alike).
 *
 * Pure, no DOM, so it runs under `node --test`.
 */

/**
 * @param {*} value
 * @returns {string} the value as text that is safe in element content and in a quoted attribute
 */
export function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

/**
 * The text that markup this app wrote shows: its tags dropped, and the five entities escapeHtml
 * writes read back. Pure string work, so nothing is parsed as a document and nothing can run.
 * Set the result with textContent (or jQuery .text()), never as markup.
 * @param {*} html
 * @returns {string}
 */
export function htmlToText(html) {
    return String(html ?? '')
        .replace(/<[^>]*>/g, '')
        .replace(/&(amp|lt|gt|quot|#39);/g, (m, name) => ({ amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'" }[name]));
}

/**
 * A panel id as it may enter the page: it becomes part of element ids, attributes and
 * selectors, so only letters, digits, underscore and hyphen are kept.
 * @param {*} id
 * @returns {boolean}
 */
export function isSafeId(id) {
    return typeof id === 'string' && /^[A-Za-z0-9_-]{1,120}$/.test(id);
}

/**
 * A layout (as a share link or a panel set carries it) whose panel ids are all safe: an id with
 * any other character is renamed, everywhere the layout names it (the hierarchy, the panel
 * configs, the control state, and a setting that holds another panel's id). A layout whose ids
 * are all safe is returned as it is. The panels the app saves have ids of letters, digits and "-"
 * only, so a rename means the layout was written by hand.
 * @param {Object} layout
 * @returns {Object}
 */
export function layoutWithSafeIds(layout) {
    if (!layout || typeof layout !== 'object') return layout;
    const ids = new Set();
    const walk = (node) => {
        if (!node || typeof node !== 'object') return;
        if (node.type === 'tile' && typeof node.id === 'string') ids.add(node.id);
        if (Array.isArray(node.children)) node.children.forEach(walk);
    };
    if (Array.isArray(layout.hierarchy)) layout.hierarchy.forEach(walk);
    for (const key of Object.keys(layout.panelConfigs || {})) ids.add(key);
    for (const key of Object.keys(layout.controlState || {})) ids.add(key);
    const bad = [...ids].filter(id => !isSafeId(id));
    if (!bad.length) return layout;
    const taken = new Set(ids);
    const rename = new Map();
    for (const id of bad) {
        const base = id.replace(/[^A-Za-z0-9_-]/g, '_').slice(0, 100) || 'panel';
        let name = base;
        for (let n = 2; taken.has(name); n++) name = `${base}-${n}`;
        taken.add(name);
        rename.set(id, name);
    }
    const swap = (value) => {
        if (typeof value === 'string') return rename.has(value) ? rename.get(value) : value;
        if (Array.isArray(value)) return value.map(swap);
        if (value && typeof value === 'object') {
            const out = {};
            for (const [k, v] of Object.entries(value)) out[rename.has(k) ? rename.get(k) : k] = swap(v);
            return out;
        }
        return value;
    };
    return swap(layout);
}

/**
 * A name as text in a Plotly figure. Plotly draws `<b>`, `<i>`, `<br>` and `<a href>` in the text of a trace
 * name, a tick, a title, an annotation and a hover box, reads `&...;` entities, and fills `%{...}` in a legend
 * entry and a hover template. A name from a dataset, a link or a panel set must show as typed: `&` and `<`
 * are written as entities (a lone `>` is plain text to Plotly), and a `%{` gets a zero-width space between its characters so it is not a template.
 * So does the `&` of a name that itself reads as an entity (`&amp;`): Plotly reads the entities of an image once more as it is saved.
 * The app's own markup (its `<br>` and `<b>`) is added around escaped names, never passed through this.
 * @param {*} value
 * @returns {string}
 */
export function plotlyText(value) {
    return String(value ?? '')
        .replace(/&(?=#?\w+;)/g, '&\u200b').replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/%\{/g, '%\u200b{');
}

/** What plotlyText wrote, as the name it was. */
export const fromPlotlyText = (text) => String(text ?? '').replace(/&lt;/g, '<').replace(/&amp;/g, '&').replace(/([&%])\u200b/g, '$1');

/**
 * A list of names as Plotly text (plotlyText of each). The list itself comes back when no name needs it,
 * so the usual case costs one pass and no copy.
 * @param {ArrayLike<*>} list
 * @returns {ArrayLike<string>}
 */
export function plotlyTexts(list) {
    const needs = /[&<]|%\{/;
    let first = -1;
    for (let i = 0; i < list.length; i++) {
        if (typeof list[i] === 'string' && needs.test(list[i])) { first = i; break; }
    }
    if (first < 0) return list;
    const out = Array.from(list);
    for (let i = first; i < out.length; i++) if (typeof out[i] === 'string') out[i] = plotlyText(out[i]);
    return out;
}

/** Stands in a table's filter for the value of a refused condition (saved-names.js): its last sign, which is not seen, makes it no name and nothing typed. */
export const CHOOSE_AGAIN = 'choose again\u2063';
