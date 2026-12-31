/**
 * The vocabulary of the panel descriptors (static/js/panels/schema/<type>.js): nine kinds of value, and nothing else.
 * A descriptor is the one hand-written part of the panel schema (scripts/gen-panel-schema.mjs builds panel-schema.json
 * from it, from the Plot Options registry and from the normalisers' constants). Pure: no DOM, no Plotly.
 *
 * A spec is `{ kind, doc, ...}`; `doc` is a sentence in US spelling (it is read by people and by agents). Kinds:
 *   string     { maxLength?, default? }
 *   number     { min?, max?, integer?, default? }
 *   boolean    { default? }
 *   enum       { values: [...], default? }                   the values a normaliser accepts, from its exported constant
 *   list       { items: <spec>, maxItems?, default? }
 *   object     { keys: { name: <spec> }, open?: true, default? }   `open`: any key is kept (a section's own parameters)
 *   dataRef    { slots: ['obs', ...], role?, nullable? }    `{type, key, column?, locked?, ...}` naming data in the dataset
 *   panelRef   { panelTypes: [type, ...], nullable? }        the id of another panel of one of those types in the same set (always a list)
 *   factor     { ... }                                       a column the data is grouped or coloured by (a categorical or binned dataRef)
 * Any spec may carry `default` (a value, or a function for a default the page decides at run time, with `defaultNote`
 * saying what it depends on), `nullable`, `transient` (a key a panel saves but an author never writes: viewports),
 * `owner: 'user'` (a key only the user gives: it is dropped from every set an agent brings) and
 * `since` (the first version that knows it). `default` is what the panel assumes when the key is absent.
 *
 * The attributes that say what a key IS (design-0100-one-source.md section 4; each retires a hand list that a reader kept by name):
 *   label        two or three words for a card and a table heading; required on every key an author writes (not on a `transient` one)
 *   names        'obs' | 'var' | 'layer': the string is a name in the dataset, which `check` looks up
 *   holds        'names': the app writes dataset names here (row names), never kept from an agent
 *   filledAtOpen true: the page chooses the value from the dataset when the configuration omits it
 *   followsSwitch  <key>: the value is the page's own while that boolean switch is on (a point size under `autoPointSize`)
 *   offSwitch    <key>: the value is kept, and not drawn, while that boolean switch is on (a reference line under `valueRefOff`)
 *   spellings    true: one meaning has several spellings (an empty filter), so the card compares the settled form
 *   zoom         true: the saved zoom or camera of a plot (one row, "Zoom", on the card; a relayout, not a rebuild)
 *   via          how a panel reference is named (the page's own list, utils/panel-references.js VIAS)
 * The attributes that say what a key does to a plot (design 5.2; panels/schema/plots.js reads them, rules.js is where the rules are):
 *   plots   'data' | 'look' | 'none': the key changes what is computed, only how it is drawn, or neither. A reference, a factor, a
 *           `transient` key, an `owner: 'user'` key and an enumeration with a `family` are classed by their kind and say nothing; any
 *           other key must say it ('none' with `why`, 'data' with `rule`, or a data reference, a family or a factor inside it)
 *   rule    a rule id of panels/schema/rules.js (or a list of them), and `param` the name of the rule's parameter that this key is
 *           (one name for a list of rules); a `look` key may name a rule too, whose numbers the page alone knows (the automatic size)
 *   family  a key whose values are the ids of a method family (utils/definitions.js FAMILIES); each value has the rule `<prefix>.<value>`
 *   follows `{ channels: [{ key, when? }], standIn: { rule, for, whenSourceHas, except } }`: the rule of a method selector is, for each channel, the family-prefixed rule of the value of the channel's `key` (a channel with `when: { key, is }` counts only while that key has that value); `standIn.rule` replaces it when that value is in `standIn.for` and the section's source panel has a non-empty list key `whenSourceHas` after the genes in its list key `except` are taken out (an object, so not in KEY_ATTRIBUTES; rule-params-descriptors.test.mjs holds it to the page)
 *   why     one sentence: why a `none` key changes no plot
 * A type carries `entity`, `defaultTitle`, `tileMinHeight`, `largeMode`, `notCaptured` and `aspects` (see KEY_ATTRIBUTES and TYPE_ATTRIBUTES).
 * `aspects` says which rules make each part of a plot, in the order they apply: `{ color: ['color.log10'], mask: [...], colorScale: ['color.domain'], ...}` (the colour source `color` carries the reference and the log scale, the mask reads them, the domain follows the mask); an
 * entry that is a method of the user's choice is `{ family: 'score' }`.
 */

// export-unused-ok: scripts/gen-panel-schema.mjs and panel-schema.test.mjs read it
export const KINDS = Object.freeze(['string', 'number', 'boolean', 'enum', 'list', 'object', 'dataRef', 'panelRef', 'factor']);

const spec = (kind, doc, extra) => Object.freeze({ kind, doc, ...extra });

export const string = (doc, extra = {}) => spec('string', doc, extra);
export const number = (doc, extra = {}) => spec('number', doc, extra);
export const boolean = (doc, extra = {}) => spec('boolean', doc, extra);
export const enumOf = (doc, values, extra = {}) => spec('enum', doc, { values: Object.freeze([...values]), ...extra });
export const list = (doc, items, extra = {}) => spec('list', doc, { items, ...extra });
export const object = (doc, keys, extra = {}) => spec('object', doc, { keys: Object.freeze({ ...keys }), ...extra });
/** `computed` (optional): the type of a column the panel computes itself, taken beside the slots (schema/table-common.js). */
export const dataRef = (doc, slots, extra = {}) => spec('dataRef', doc, { slots: Object.freeze([...slots]), ...extra });
/** `types`: one panel type or a list of them; the spec always carries `panelTypes`, a non-empty list (the one encoding every reader uses). */
export const panelRef = (doc, types, extra = {}) => spec('panelRef', doc, { panelTypes: Object.freeze([].concat(types)), ...extra });
/** `keys` (optional): the structure of a factor, `{ name: <spec> }`, its `source` a data reference (schema/factor.js). */
export const factor = (doc, extra = {}) => spec('factor', doc, extra.keys ? { ...extra, keys: Object.freeze({ ...extra.keys }) } : extra);

/** What the new key attributes may hold (a test holds every descriptor to this). */
// export-unused-ok: the Node tests read it
export const KEY_ATTRIBUTES = Object.freeze({
    names: ['obs', 'var', 'layer'],
    holds: ['names'],
    filledAtOpen: [true],
    spellings: [true],
    zoom: [true],
    plots: ['data', 'look', 'none']
});

/**
 * `entity` of a type is which axis of the dataset the panel works along: 'cells' (what it draws, lists, counts, groups or scores is cells, so a layer reference's `column` names a gene) or 'genes' (the reverse: `column` names a cell).
 * The attributes a panel type's descriptor may carry besides `type`, `label`, `summary`, `look`, `keys` (see the index, schema/index.js). */
// export-unused-ok: the Node tests read it
export const TYPE_ATTRIBUTES = Object.freeze(['entity', 'defaultTitle', 'tileMinHeight', 'largeMode', 'notCaptured', 'aspects']);

/**
 * The data slots of the dataset a data reference's `type` may name, one row each (the one table; the page's source registry holds the
 * built-in lists `CELL_BUILT_IN_TYPES` and `GENE_BUILT_IN_TYPES`, which a test holds to it).
 *   axis       what the slot indexes: 'cells', 'genes', 'both' (a layer is cells by genes), or null
 *   column     what a reference's `column` is: 'dimension' (obsm, varm: 0, 1, 2), 'name' (the cell or gene that follows the focus), 'none'
 *   indexKey   `key: '_index'` is the index of the slot's rows
 *   implicit   keys every dataset has though no listing shows them (the layer `X`)
 *   plottable  false: a plot never draws it (the dataset's `raw`)
 */
// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const SLOTS = Object.freeze(Object.fromEntries(Object.entries({
    none: { axis: null, column: 'none', indexKey: false, implicit: [], plottable: true },
    obs: { axis: 'cells', column: 'none', indexKey: true, implicit: [], plottable: true },
    obsm: { axis: 'cells', column: 'dimension', indexKey: false, implicit: [], plottable: true },
    obsp: { axis: 'cells', column: 'name', indexKey: false, implicit: [], plottable: true },
    layer: { axis: 'both', column: 'name', indexKey: false, implicit: ['X'], plottable: true },
    var: { axis: 'genes', column: 'none', indexKey: true, implicit: [], plottable: true },
    varm: { axis: 'genes', column: 'dimension', indexKey: false, implicit: [], plottable: true },
    varp: { axis: 'genes', column: 'name', indexKey: false, implicit: [], plottable: true },
    raw: { axis: 'both', column: 'none', indexKey: false, implicit: [], plottable: false }
}).map(([k, v]) => [k, Object.freeze({ ...v, implicit: Object.freeze(v.implicit) })])));

const cloneOf = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));

/** The default of one spec: a function is called (run-time default), a value is copied; undefined when it has none. */
export function defaultOf(s) {
    if (!s || !('default' in s)) return undefined;
    return typeof s.default === 'function' ? s.default() : cloneOf(s.default);
}

/** The kinds a descriptor's specs use, recursively (the drift test holds this to KINDS). */
// export-unused-ok: panel-schema.test.mjs holds the descriptors to KINDS with it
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
// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const DATA_REF_KEYS = Object.freeze({
    type: string('The slot: `obs`, `obsm`, `obsp`, `layer`, `var`, `varm`, `varp`, or a provider type; `none` for a constant color.'),
    key: string('The key in that slot, e.g. `X_umap`, a column name, a layer name; `_index` is the index.'),
    column: string('obsm and varm: the dimension (0, 1, 2); obsp, varp and layer: the cell or gene name (the focused one when `locked` is false); a score or grouping: its sub-key. A number is accepted.', { accepts: ['number'] }),
    locked: boolean('true pins `column`: the axis keeps that cell or gene instead of following the focus.'),
    log: boolean('Draw the values on a log scale (obsp, varp).', { rule: 'color.log10', param: 'on' }),
    logFloor: number('The value zeros are drawn at on a log scale.', { min: 0, rule: 'color.log10', param: 'floor' }),
    hiddenLevels: list('Color of a Cell Plot by groups or categories: the ids of the levels that are not drawn (hidden in the legend). A level that comes later is drawn. A column level\'s id is its name, and `NA` is the cells without a value; beside a level named NA it is both, `c:NA` that level alone.', string('A level id.')),
    layer: string('A provider\'s layer.'),
    stat: string('A group statistic\'s name.'),
    label: string('A provider\'s label.'),
    labelFull: string('A provider\'s full label.'),
    groupWas: list('A group statistic: the group as named when saved, one name for each level of the grouping.', string('A level name.')),
    history: list('The entries the axis menu offers again; written by the app.', string('An entry.'), { transient: true, accepts: ['object'] })
});
