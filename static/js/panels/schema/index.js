/**
 * The one index of the panel descriptors: every panel type that panels/panel-types.json lists (reserved ones aside), its descriptor, and
 * the questions a reader asks of the descriptors by attribute (design-0100-one-source.md section 4). The opened form and its key classes,
 * the kind names of the Agents panel, the plot-tile floors of the drawing lane and the schema generator read this, and none keeps a
 * list of types or of key names of its own. A test holds the index to panel-types.json.
 * Pure: no DOM.
 */
import panelTypes from '../panel-types.json' with { type: 'json' };
import { descriptor as cellPlot } from './cell-plot.js';
import { descriptor as genePlot } from './gene-plot.js';
import { descriptor as cellTable } from './cell-table.js';
import { descriptor as geneTable } from './gene-table.js';
import { descriptor as geneSignature } from './gene-signature.js';
import { descriptor as geneSet } from './gene-set.js';
import { descriptor as cellGrouping } from './cell-grouping.js';
import { descriptor as cellGene } from './cell-gene.js';
import { descriptor as cellCount } from './cell-count.js';
import { documentGrammar } from './document.js';
import { AUTO } from '../../utils/panel-summary.js';

const BY_TYPE = new Map([cellPlot, genePlot, cellTable, geneTable, geneSignature, geneSet, cellGrouping, cellGene, cellCount].map((d) => [d.type, d]));

/** The panel types a user can open, in the order of panels/panel-types.json (the registry). */
export const TYPES = Object.freeze(panelTypes.filter((t) => !t.reserved).map((t) => t.type));

/** The panel types the registry lists and nothing builds yet. */
// export-unused-ok: the schema generator reads it
export const RESERVED_TYPES = Object.freeze(panelTypes.filter((t) => t.reserved).map((t) => t.type));

/** The descriptors by type, in registry order; a registry type without one is an error at import (it would read as "no such type"). */
export const DESCRIPTORS = Object.freeze(Object.fromEntries(TYPES.map((type) => {
    const d = BY_TYPE.get(type);
    if (!d) throw new Error(`schema/index.js: panel-types.json lists '${type}' and no descriptor is registered for it`);
    return [type, d];
})));

/** The descriptor of a type (null for a type that has none). */
export const descriptorOf = (type) => (Object.hasOwn(DESCRIPTORS, type) ? DESCRIPTORS[type] : null);

/** The panel types that draw a graph with an image export (`plot` in panels/panel-types.json). */
// export-unused-ok: the Node tests hold it to the registry
export const PLOT_TYPES = Object.freeze(panelTypes.filter((t) => t.plot === true).map((t) => t.type));

/** The `entity` of a type, or null: which axis of the dataset the panel works along: 'cells' (what it draws, lists, counts, groups or scores is cells, so a layer reference's `column` names a gene) or 'genes' (the reverse: `column` names a cell). */
// export-unused-ok: the schema tests read it
export const entityOf = (type) => (descriptorOf(type) || {}).entity || null;

/** The title a panel of the type opens with when its configuration names none, or null. */
export const defaultTitle = (type) => (descriptorOf(type) || {}).defaultTitle || null;

/** The least height of a plot tile of the type, px (measured), or null. */
export const tileMinHeightOf = (type) => (descriptorOf(type) || {}).tileMinHeight || null;

/** Whether the type has a large-plot mode (it draws more cells than the page's line as large points). */
export const hasLargeMode = (type) => (descriptorOf(type) || {}).largeMode === true;

/** The spec of one top-level key of a type, or null. */
// export-unused-ok: the schema tests read it
export const keySpec = (type, key) => {
    const d = descriptorOf(type);
    return d && Object.hasOwn(d.keys, key) ? d.keys[key] : null;
};

/** The words of a key as a card or a table names it: its `label`, else the key. */
export const labelOf = (type, key) => (keySpec(type, key) || {}).label || key;

const OWN_SUBSET = ['subsettedCells', 'subsettedGenes', 'hideNonSubset'];

/**
 * Whether a setting leaves cells, genes or groups out of what is drawn: Hide NaN and Hide outliers, a table's filter and search and which table a panel
 * follows, a plot's own subset, the least and the most of the intersections, the groups a grouping shows, its small groups while a side hides them, the colour range while a side hides outliers, and a colour with levels hidden in the legend (`forms`: both sides).
 */
export function leavesOut(type, key, forms = []) {
    const { rule, via, param } = keySpec(type, key) || {};
    const rules = [].concat(rule || []);
    if (OWN_SUBSET.includes(key) || rules.includes('sets.regions')) return true;
    return rule === 'points.drop' || rules.includes('table.filter') || via === 'filter' || (type === 'cell-grouping' && param === 'visible')
        || (type === 'cell-grouping' && param === 'small' && forms.some((form) => form.small && form.small.mode === 'hide'))
        || (rules.includes('points.drop') && forms.some((form) => form.hideOutliers))
        || forms.some((form) => Array.isArray(form[key]?.hiddenLevels) && form[key].hiddenLevels.length > 0);
}

/** The top-level keys of a type whose spec carries the attribute (`holds`, `zoom`, `filledAtOpen`, ...), in declaration order. */
export function keysWith(type, attribute) {
    const d = descriptorOf(type);
    return d ? Object.keys(d.keys).filter((k) => d.keys[k][attribute] !== undefined && d.keys[k][attribute] !== false) : [];
}

/**
 * The keys of a type that follow a switch, `{ pointSize: 'autoPointSize' }`, and the switches themselves.
 * @returns {{follows: Object<string, string>, switches: string[]}}
 */
export function switchesOf(type) {
    const follows = {};
    for (const k of keysWith(type, 'followsSwitch')) follows[k] = descriptorOf(type).keys[k].followsSwitch;
    return { follows, switches: [...new Set(Object.values(follows))] };
}

/**
 * The settings of a type that a switch puts out of force while it is on, `{ pointSize: { by: 'autoPointSize', word: 'auto' } }`: what is stored is then not
 * what is on screen. `word`: what is, in one word.
 */
export const switchedBy = (type) => Object.fromEntries([['followsSwitch', AUTO], ['offSwitch', 'off']]
    .flatMap(([attribute, word]) => keysWith(type, attribute).map((k) => [k, { by: descriptorOf(type).keys[k][attribute], word }])));

/** `{ pointSize: 'autoPointSize', ... }` over every type: the keys that follow a switch, by name, for a reader that sees a configuration without its type. */
export const followsOfAll = () => Object.assign({}, ...TYPES.map((t) => switchesOf(t).follows));

/** The key names (over every type) that carry the attribute: for a reader that classes a key of a type it has no descriptor for. */
export const keyNamesWith = (attribute) => [...new Set(TYPES.flatMap((t) => keysWith(t, attribute)))];

/** The panel types a reference with `via` may name (`filter` for a table filter): the union over every type's keys. */
// export-unused-ok: the schema tests read it
export function typesNamedVia(via) {
    const out = new Set();
    const walk = (s) => {
        if (!s || typeof s !== 'object') return;
        if (s.kind === 'panelRef' && s.via === via) s.panelTypes.forEach((t) => out.add(t));
        if (s.items) walk(s.items);
        if (s.keys) Object.values(s.keys).forEach(walk);
    };
    for (const t of TYPES) Object.values(DESCRIPTORS[t].keys).forEach(walk);
    return [...out];
}

let _keyNames = null;
/** Whether some setting of AnnZarro, at any depth, has this name. */
export function isKeyName(name) {
    if (!_keyNames) {
        _keyNames = new Set();
        const walk = (s) => {
            if (!s || typeof s !== 'object') return;
            (s.extraFields || []).forEach((k) => _keyNames.add(k));
            for (const [k, v] of Object.entries(s.keys || {})) { _keyNames.add(k); walk(v); }
            if (s.items) walk(s.items);
        };
        TYPES.forEach((t) => walk(DESCRIPTORS[t]));
    }
    return _keyNames.has(name);
}

/** The words of a key of the view or of its focus (`subset`, `focusedGene`, ...): its `label`. */
export function viewKeyLabel(key, grammar = documentGrammar) {
    const view = grammar.view.keys;
    const found = view[key] || view.constants.keys[key];
    return (found && found.label) || key;
}

/** The keys of the view's `constants` an author writes (the focus rows of the card), in declaration order. */
export const focusKeys = (grammar = documentGrammar) => Object.keys(grammar.view.keys.constants.keys).filter((k) => !grammar.view.keys.constants.keys[k].transient);

/** What the page fills a type's omitted references from ('cells' or 'genes'): the entity of a type with `filledAtOpen` keys, else null. */
export const fillKindOf = (type) => (keysWith(type, 'filledAtOpen').length ? entityOf(type) : null);

/** The panel types a table filter may name (a plot's or a Gene Set's table): every `via: 'filter'` reference. */
export const tableSourceTypes = () => typesNamedVia('filter');
