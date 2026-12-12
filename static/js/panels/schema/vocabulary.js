/**
 * The vocabulary of the panel descriptors (static/js/panels/schema/<type>.js): nine kinds of value, and nothing else.
 * A descriptor is the one hand-written part of the panel schema (scripts/gen-panel-schema.mjs builds panel-schema.json
 * from it, from the Plot Options registry and from the normalisers' constants); the Cell Plot, the Gene Plot and the two
 * tables build their `_settings` defaults from it (`defaultsOf`). Pure: no DOM, no Plotly.
 *
 * A spec is `{ kind, doc, ...}`; `doc` is a sentence in US spelling (it is read by people and by agents). Kinds:
 *   string     { maxLength?, default? }
 *   number     { min?, max?, integer?, default? }
 *   boolean    { default? }
 *   enum       { values: [...], default? }                   the values a normaliser accepts, from its exported constant
 *   list       { items: <spec>, maxItems?, default? }
 *   object     { keys: { name: <spec> }, open?: true, default? }   `open`: any key is kept (a section's own parameters)
 *   dataRef    { slots: ['obs', ...], role?, nullable? }    `{type, key, column?, locked?, ...}` naming data in the dataset
 *   panelRef   { panelType, nullable? }                      the id of another panel of that type in the same set
 *   factor     { ... }                                       a column the data is grouped or coloured by (a categorical or binned dataRef)
 * Any spec may carry `default` (a value, or a function for a default the page decides at run time, with `defaultNote`
 * saying what it depends on), `nullable`, `transient` (a key a panel saves but an author never writes: viewports) and
 * `since` (the first version that knows it). `default` is what the panel assumes when the key is absent.
 */

export const KINDS = Object.freeze(['string', 'number', 'boolean', 'enum', 'list', 'object', 'dataRef', 'panelRef', 'factor']);

const spec = (kind, doc, extra) => Object.freeze({ kind, doc, ...extra });

export const string = (doc, extra = {}) => spec('string', doc, extra);
export const number = (doc, extra = {}) => spec('number', doc, extra);
export const boolean = (doc, extra = {}) => spec('boolean', doc, extra);
export const enumOf = (doc, values, extra = {}) => spec('enum', doc, { values: Object.freeze([...values]), ...extra });
export const list = (doc, items, extra = {}) => spec('list', doc, { items, ...extra });
export const object = (doc, keys, extra = {}) => spec('object', doc, { keys: Object.freeze({ ...keys }), ...extra });
export const dataRef = (doc, slots, extra = {}) => spec('dataRef', doc, { slots: Object.freeze([...slots]), ...extra });
export const panelRef = (doc, panelType, extra = {}) => spec('panelRef', doc, { panelType, ...extra });
export const factor = (doc, extra = {}) => spec('factor', doc, extra);

const cloneOf = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));

/** The default of one spec: a function is called (run-time default), a value is copied; undefined when it has none. */
export function defaultOf(s) {
    if (!s || !('default' in s)) return undefined;
    return typeof s.default === 'function' ? s.default() : cloneOf(s.default);
}

/**
 * A panel's `_settings` defaults: every key whose spec has a `default`, as a fresh object (nothing shared with the
 * descriptor). A key a panel starts with and the schema leaves undefined is written `default: undefined`-free: add it
 * in the panel after this call.
 * @param {{keys: Object<string, Object>}} descriptor
 */
export function defaultsOf(descriptor) {
    const out = {};
    for (const [key, s] of Object.entries(descriptor.keys)) {
        if (!('default' in s)) continue;
        const v = defaultOf(s);
        out[key] = v;
    }
    return out;
}

/** The kinds a descriptor's specs use, recursively (the drift test holds this to KINDS). */
export function kindsUsed(descriptor) {
    const seen = new Set();
    const walk = (s) => {
        if (!s || typeof s !== 'object') return;
        seen.add(s.kind);
        if (s.items) walk(s.items);
        if (s.keys) Object.values(s.keys).forEach(walk);
    };
    Object.values(descriptor.keys).forEach(walk);
    return seen;
}

/**
 * The keys of a data reference as the panels store it, whatever the slot (`type`). `type` and `key` are always there;
 * `column` is the dimension of a matrix (obsm, varm), or the row or column name that follows the focus (obsp, varp,
 * layer). A provider (gene score, cell grouping, group statistic, table statistic) adds its own, kept as they are.
 */
export const DATA_REF_KEYS = Object.freeze({
    type: string('The slot: `obs`, `obsm`, `obsp`, `layer`, `var`, `varm`, `varp`, or a provider type; `none` for a constant colour.'),
    key: string('The key in that slot, e.g. `X_umap`, a column name, a layer name; `_index` is the index.'),
    column: string('obsm and varm: the dimension (0, 1, 2); obsp, varp and layer: the cell or gene name (the focused one when `locked` is false); a score or grouping: its sub-key. A number is accepted.', { accepts: ['number'] }),
    locked: boolean('true pins `column`: the axis keeps that cell or gene instead of following the focus.'),
    log: boolean('Draw the values on a log scale (obsp, varp).'),
    logFloor: number('The value zeros are drawn at on a log scale.', { min: 0 }),
    layer: string('A provider\'s layer.'),
    stat: string('A group statistic\'s name.'),
    label: string('A provider\'s label.'),
    labelFull: string('A provider\'s full label.'),
    groupWas: string('A group statistic: the group as named when saved.'),
    history: list('The entries the axis menu offers again; written by the app.', string('An entry.'), { transient: true, accepts: ['object'] })
});
