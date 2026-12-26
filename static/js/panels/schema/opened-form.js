/**
 * What a panel is once it is built from a configuration, and how two such forms compare (design-0100-view-diff.md, sections 3 and 4).
 *
 *   openedForm(type, config, env) -> the settings the panel has once it is built from `config`
 *
 * The panels build themselves with this function (their constructors call it), and the "What will change" card calls the same function for both
 * the open panel (its captured configuration, opened again) and the incoming one, so there is no second model of the open path to keep in step.
 * Opening never merges into an open panel: a panel's form depends on the incoming configuration, the dataset, the session's default look and the
 * site's defaults, and on nothing the open panel holds.
 *
 * `env` may also carry what a panel wants back from its own normaliser: `adapters` and `warn` (Gene Set), `notes` and `notices` (Gene Signature, Cell-Gene; each a function that is handed what the normaliser said).
 * `env` is `{ sessionStyle(settings, type), fill(type, config), card }`, all optional (`card: true` marks the axes the page chooses; a panel's constructor leaves it off):
 *   - `sessionStyle` puts a plot that is on Default in the session's default look (plot-aesthetics-menu.js `followSessionDefault`).
 *     Without `sessionStyle` the look keys of a plot on Default are left out of its form (both sides are on the same unknown look).
 *   - `fill` answers the axes (and Equal aspect) the panel chooses from the dataset when the configuration omits them.
 *     Without `fill` an omitted axis is the mark CHOSEN ("chosen when it opens"). `live: true` marks a capture: its colour is as captured.
 *
 * Pure: no DOM, no fetch, no data manager.
 */
import { settingsOf } from './settings.js';
import { DESCRIPTORS, TYPES, PLOT_TYPES, descriptorOf, defaultTitle, keysWith, switchesOf, hasLargeMode } from './index.js';
import { defaultOf } from './vocabulary.js';
import { restoreColorRange } from '../../utils/array-stats.js';
import { legacyFont } from '../../utils/fonts.js';
import { initAutoPointStyle } from '../../utils/point-style.js';
import { cleanMethods } from '../../utils/group-statistics.js';
import { normalizeRecipe } from '../../utils/gene-signature.js';
import { normalizeGrouping } from '../../utils/cell-grouping.js';
import { normalizeCountPlot } from '../../utils/count-plot-model.js';
import { shownHoverInfo } from '../plot-utilities/hover-columns.js';
import { STYLE_KEYS, DEFAULT_MARGINS, adoptStyle } from '../plot-utilities/plot-options.js';
import { effectiveStyleOf, followLookOf, isLookKey, LOOK_TYPES } from '../../utils/session-style.js';
import { normalizeConfig, settleSource } from '../gene-set-utilities/state.js';
import { settlePlotSource } from '../plot-utilities/dataset-fill.js';
import { enabledAdapters } from '../gene-set-utilities/registry.js';
import { normalizeCellGene } from '../cell-gene/sections.js';

/** The mark of a value the page decides when it opens (an axis it chooses from the dataset): equal only to itself. */
// export-unused-ok: held by the Node tests
export const CHOSEN = Object.freeze({ chosenWhenItOpens: true });

/** The keys of a configuration that belong to the tile, not to the panel's settings. */
const PANEL_KEYS = ['id', 'title', 'controlsVisible', '_closed', 'active'];

/** The panel types this module opens. */
// export-unused-ok: held by the Node tests
export const OPENED_TYPES = TYPES;

// the descriptors, their default titles and the key attributes are the schema index's (schema/index.js)
// export-unused-ok: the Node tests read descriptorOf here
export { defaultTitle, descriptorOf };

const isSet = (v) => v !== undefined && v !== null;
const without = (config, keys) => Object.fromEntries(Object.entries(config || {}).filter(([k]) => !keys.includes(k)));

// ---------------------------------------------------------------------------------------------------------------------- the openers

/** The forms whose look was set from a default look (env.siteDefaults given): only those have look keys worth comparing under Default. */
const ADOPTED = new WeakSet();

/** A Cell Plot or a Gene Plot: the constructor's own steps, in its order. */
function openPlot(type, config, env) {
    const descriptor = DESCRIPTORS[type];
    const options = config || {};
    const settings = type === 'gene-plot'
        // A new Gene Plot (options name no axis at all) opens in 2D; stored options that say nothing about z keep the old meaning: 3D when there is a third axis
        ? { x: undefined, y: undefined, z: (options.x === undefined && options.z === undefined) ? null : undefined, ...settingsOf(descriptor) }
        : { x: undefined, y: undefined, z: undefined, ...settingsOf(descriptor) };
    settings.color.auto = true;       // the page's own none, not one the user chose: the dataset's default takes its place (dataset-fill.js)
    Object.assign(settings, restoreColorRange(options));
    legacyFont(settings);
    if (type === 'cell-plot') settings.hoverInfo = shownHoverInfo(settings.hoverInfo, 'cells');
    // On Default: the look is the session's default, whichever session this opens in (utils/session-style.js); the built-in look is the page's (env.siteDefaults.style)
    if (settings.styleDefault === true && env && env.siteDefaults && env.siteDefaults.style) {
        ADOPTED.add(settings);
        adoptStyle(settings, effectiveStyleOf({ [type]: typeof env.sessionStyle === 'function' ? env.sessionStyle(type) : null }, type, env.siteDefaults.style));
        settings.styleDefault = true;
    }
    initAutoPointStyle(settings, options);
    return settings;
}

/** A table: the descriptor's defaults with the configuration over them; `methods` kept apart by the panel and read here. */
function openTable(type, config) {
    const settings = settingsOf(DESCRIPTORS[type]);
    Object.assign(settings, config || {});
    const methods = cleanMethods(settings.methods);
    delete settings.methods;
    if (methods && Object.keys(methods).length) settings.methods = methods;
    return settings;
}

/** A shared-Plot-Options panel on Default has the session default's look (session-style.js followLookOf); a card passes the table, a constructor none. */
function followLook(config, type, env) {
    if (!(env && typeof env.sessionStyle === 'function' && config && config.styleDefault === true && LOOK_TYPES.includes(type))) return config;
    return followLookOf({ [type]: env.sessionStyle(type) }, config, type);
}

/** The forms of the five panels that normalise their configuration: the normaliser is the open path. */
const OPENERS = {
    'cell-plot': (config, env) => openPlot('cell-plot', config, env),
    'gene-plot': (config, env) => openPlot('gene-plot', config, env),
    'cell-table': (config) => openTable('cell-table', config),
    'gene-table': (config) => openTable('gene-table', config),
    'gene-set': (config, env) => normalizeConfig(config || {}, env.adapters || enabledAdapters(null), env.warn || (() => {})),
    'gene-signature': (config, env) => {
        const { recipe, notes } = normalizeRecipe(config || {});
        if (typeof env.notes === 'function') env.notes(notes);
        return recipe;
    },
    'cell-grouping': (config) => normalizeGrouping(without(config, PANEL_KEYS)).recipe,
    'cell-gene': (config, env) => {
        const read = normalizeCellGene(without(legacyFont({ ...(config || {}) }, true), [...PANEL_KEYS, 'viewport2D']));
        if (typeof env.notices === 'function') env.notices(read.notices);
        return followLook(read.config, 'cell-gene', env);
    },
    'cell-count': (config, env) => followLook(normalizeCountPlot(without(config, [...PANEL_KEYS, 'viewport2D'])).config, 'cell-count', env)
};

/**
 * The settings a panel of `type` has once it is built from `config`, with the axes the page would choose marked CHOSEN.
 * @param {string} type
 * @param {?Object} config
 * @param {{sessionStyle?: Function, fill?: Function}} [env]
 * @returns {?Object} null for a type with no opener
 */
export function openedForm(type, config, env = {}) {
    const open = OPENERS[type];
    if (!open) return null;
    const form = open(config && typeof config === 'object' ? config : {}, env || {});
    // a panel that holds its zoom apart from its settings (Cell-Gene, Cell Count) still has it: the card compares it as one row
    for (const k of keysWith(type, 'zoom')) if (config && config[k] !== undefined && form[k] === undefined) form[k] = config[k];
    if (env && env.card === true && keysWith(type, 'filledAtOpen').length) markChosen(type, form, config || {}, env || {});
    if (env && Array.isArray(env.sources)) settleTable(type, form, env);
    return form;
}

/**
 * A reference to a panel is settled against the panels there are once the view is open (design 12.3): `env.sources` is `[{id, type, open, survivor?}]` in the
 * page's registration order. A Gene Set that names no source takes the first open gene table (else signature). A table the view names and does not hold stays
 * named, by a plot and by a Gene Set: the panel opens with that filter, draws nothing and says so (utils/closed-restore.js `carried`, `withStandIn`).
 * When the survivors' order is unknown (`env.survivorsUnordered`) and the pick would fall on one of several, the answer is the mark CHOSEN.
 */
function settleTable(type, form, env) {
    const of = (types) => env.sources.filter(s => types.includes(s.type));
    // the types a table filter may name are the descriptor's (`via: 'filter'`); a type with none settles nothing
    const ref = DESCRIPTORS[type].keys.tableFilter;
    const names = ref && ref.via === 'filter' ? ref.panelTypes : null;
    if (!names) return;
    if (!PLOT_TYPES.includes(type)) {
        const sources = names.flatMap(t => of([t]));
        const written = form.tableFilter;
        const pick = written && written !== 'none' ? written : settleSource(written, sources);
        const entry = sources.find(s => s.id === pick);
        form.tableFilter = entry && entry.survivor && env.survivorsUnordered && sources.filter(s => s.survivor).length > 1 && pick !== form.tableFilter ? CHOSEN : pick;
    } else if (!form.tableFilter || env.sources.some(s => s.id === form.tableFilter)) form.tableFilter = settlePlotSource(form.tableFilter, of(names).map(s => s.id));
}

/**
 * What the page chooses from the dataset (axes, Equal aspect, colour) is K4: the answer of `env.fill(type, config)` (panel-ui-update.js
 * fillFromDataset) when the page has the structure, else the mark CHOSEN ("chosen when it opens"). A key `fill` does not set is a real value.
 */
function markChosen(type, form, config, env) {
    const filled = typeof env.fill === 'function' ? env.fill(type, config) : null;
    const specs = DESCRIPTORS[type].keys;
    // the references the page fills (`filledAtOpen`): the axes (role `axis`), then the colour (role `any`) unless this is a capture; a required axis (not nullable) is typeless without a type
    const refs = keysWith(type, 'filledAtOpen').filter((k) => specs[k].kind === 'dataRef' && (specs[k].role === 'axis' || !env.live));
    const required = (k) => specs[k].nullable === false;
    for (const k of refs) {
        const missing = specs[k].role === 'any' ? (!config[k] || (config[k].auto && (config[k].type === 'none' || filled === null))) : config[k] === undefined && form[k] === undefined;
        const typeless = required(k) && (!form[k] || !form[k].type);
        if (!missing && !typeless) continue;
        // with a cells row (the subset will differ) the count may cross the large-plot threshold, so a Cell Plot axis taken from obs is chosen when it opens (design 12.2)
        if (filled && k in filled && !(env.cellsRow && hasLargeMode(type) && filled[k] && filled[k].type === 'obs')) form[k] = filled[k];
        else if (filled && !required(k)) { if (specs[k].role === 'any' && config[k] && config[k].auto && config[k].type !== 'none') delete form[k]; }
        else form[k] = CHOSEN;       // never unset for an axis: a gap can only read "chosen when it opens"
    }
    if (specs.equalAspect && specs.equalAspect.filledAtOpen && config.equalAspect === undefined && (!config.x || !config.x.type) && (!config.y || !config.y.type)) {
        if (filled) { if ('equalAspect' in filled) form.equalAspect = filled.equalAspect; }
        else form.equalAspect = CHOSEN;
    }
}

// ---------------------------------------------------------------------------------------------------------------------- the key classes

/** The classes of design-0100-view-diff.md section 4 (K1 to K12). */
// export-unused-ok: held by the Node tests
export const CLASSES = Object.freeze(['K1', 'K2', 'K3', 'K4', 'K5', 'K6', 'K7', 'K8', 'K9', 'K10', 'K11', 'K12']);

// the key classes come from the descriptors' attributes (`zoom`, `transient`, `followsSwitch`, `filledAtOpen`, `spellings`, kind), schema/index.js;
// the tile's own `id` and the user's `controlsVisible` strip are the opened form's own (PANEL_KEYS), and the look keys are the Plot Options registry's (STYLE_KEYS)

/** The types whose look keys are the shared Plot Options registry's (the two scatter plots): K7 applies to them. */
const PLOT_LOOK_TYPES = Object.freeze(TYPES.filter((t) => DESCRIPTORS[t].keys.styleDefault && !DESCRIPTORS[t].keys.styleDefault.transient));

/**
 * The class of one key of one type: the descriptor's attributes where it has them (`transient`, kind `dataRef` / `panelRef`), else the short tables
 * above. A key the descriptor does not declare is K12.
 * @returns {string} 'K1'..'K12'
 */
export function classOf(type, key) {
    const descriptor = descriptorOf(type);
    const spec = descriptor && descriptor.keys[key];
    if (!spec) return 'K12';
    if (spec.zoom) return 'K9';
    if (key === 'controlsVisible') return 'K11';
    if (key === 'id' || spec.transient) return 'K10';
    const { follows, switches } = switchesOf(type);
    if (key in follows || switches.includes(key)) return 'K3';
    if (spec.filledAtOpen) return 'K4';
    if (spec.kind === 'dataRef' || (spec.kind === 'list' && spec.items && spec.items.kind === 'dataRef')) return 'K5';
    if (spec.spellings) return 'K6';
    if (key === 'styleDefault' || (PLOT_LOOK_TYPES.includes(type) && STYLE_KEYS.includes(key))) return 'K7';
    if (spec.kind === 'panelRef') return 'K8';
    return typeof spec.default === 'function' ? 'K2' : 'K1';
}

// ---------------------------------------------------------------------------------------------------------------------- the compare

const canon = (value) => {
    if (Array.isArray(value)) return `[${value.map(canon).join(',')}]`;
    if (value === CHOSEN) return '"<chosen>"';
    if (value && typeof value === 'object') {
        return `{${Object.keys(value).sort().filter(k => value[k] !== undefined).map(k => `${JSON.stringify(k)}:${canon(value[k])}`).join(',')}}`;
    }
    return JSON.stringify(value === undefined ? null : value);
};

/** A value in the form a person means it: numbers as text ("0" is 0), empty text and null as absent. */
function loose(value) {
    if (Array.isArray(value)) return value.map(loose);
    if (value && typeof value === 'object' && value !== CHOSEN) {
        return Object.fromEntries(Object.entries(value).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => [k, loose(v)]));
    }
    return typeof value === 'number' ? String(value) : value;
}

const same = (a, b) => canon(loose(a)) === canon(loose(b));

/** What a data reference keeps of itself for a compare: every key but the memory and the words it was shown in (design K5). */
const REFERENCE_DROPPED = Object.freeze(['history', 'label', 'labelFull', 'groupWas', 'auto']);

/** What a data reference is: its slot, key and column, and every setting it carries (`locked`, `log`, `logFloor`, `layer`, `stat`, hidden levels); an omitted one reads as unset. */
// export-unused-ok: held by the Node tests
export function referenceForm(ref) {
    if (!ref || typeof ref !== 'object' || Array.isArray(ref) || ref === CHOSEN) return ref;
    const out = {};
    for (const [k, v] of Object.entries(ref)) {
        if (REFERENCE_DROPPED.includes(k)) continue;
        if (v === undefined || v === null || v === false || v === '' || (Array.isArray(v) && !v.length)) continue;
        out[k] = v;
    }
    return out;
}

/** An empty table filter has several spellings (`undefined`, `null`, `{}`, `{logic}`, `{criteria: []}`): one of them is the default. */
function filterForm(value, spec) {
    const empty = value === undefined || value === null || (typeof value === 'object' && !Array.isArray(value) && !(Array.isArray(value.criteria) && value.criteria.length));
    return empty ? defaultOf(spec) : value;
}

/** The form of one key for the compare, by its class; `undefined` when the key says nothing. */
function valueFor(type, key, cls, form, spec) {
    const value = form[key];
    switch (cls) {
    case 'K3':
        // a size or an opacity the page computes is no setting while its switch is on
        { const follows = switchesOf(type).follows; if (key in follows) return form[follows[key]] === false ? value : undefined; }
        return value === false ? false : true;
    case 'K4':
    case 'K5':
        return Array.isArray(value) ? value.map(referenceForm) : referenceForm(value);
    case 'K6':
        if (key === 'searchBuilderConfig') return filterForm(value, spec);
        return value;
    case 'K7': {
        if (key === 'styleDefault') return value === true;
        // under the Default look the written look keys are not read: the session's look is, the same on both sides
        return form.styleDefault === true && !ADOPTED.has(form) ? undefined : value;
    }
    default:
        // the plot fills a side or a padding its margins lack (normalizePlotOptions), after this form: here for the compare alone
        if (key === 'margins' && value && PLOT_LOOK_TYPES.includes(type)) return { ...DEFAULT_MARGINS, ...value };
        return value === undefined && spec && 'default' in spec ? defaultOf(spec) : value;
    }
}

/** Whether AnnZarro knows a setting: the name of any other can be any text, and is not repeated. */
export const isKnown = (type, key) => classOf(type, key) !== 'K12' || isLookKey(type, key);

/**
 * The keys at which two opened forms of one type differ, by class (design 4). K10 and K11 are never compared; K9 is one row ("Zoom"); a key
 * the open panel alone has and the descriptor does not declare (K12) is compared with `leaving` alone, and never a mark of the page's own (`_…`).
 * @param {string} type
 * @param {Object} live - `openedForm` of the open panel's captured configuration
 * @param {Object} incoming - `openedForm` of the incoming configuration
 * @param {?Object} [leaving] - given where a K12 key that only the open panel has counts (a view of an agent's loses it, an older one of the user's never had it):
 *   the built-in look, which a look key that goes is compared with; one it does not hold says nothing
 * @returns {{keys: string[], chosen: string[], zoom: ?string}} `chosen`: keys whose new side is decided when the page opens
 */
export function compareOpened(type, live, incoming, leaving = null) {
    const descriptor = descriptorOf(type);
    const keys = [], chosen = [], values = new Map();
    let zoom = null;
    const names = new Set([...Object.keys(incoming), ...Object.keys(live)]);
    for (const key of [...names].sort()) {
        if (PANEL_KEYS.includes(key)) continue;
        const cls = classOf(type, key);
        if (cls === 'K10' || cls === 'K11') continue;
        if (cls === 'K9') {
            if (zoom === null && isSet(incoming[key]) !== isSet(live[key])) zoom = isSet(incoming[key]) ? 'changed' : 'reset';
            else if (zoom === null && !same(live[key], incoming[key])) zoom = 'changed';
            continue;
        }
        const goes = cls === 'K12' && !(key in incoming), look = goes && isLookKey(type, key);
        if (goes && (!leaving || key.startsWith('_') || (look && (live.styleDefault === true || !(key in leaving))))) continue;
        const spec = descriptor && descriptor.keys[key];
        const a = valueFor(type, key, cls, live, spec);
        const b = valueFor(type, key, cls, look ? leaving : incoming, spec);
        if (a === CHOSEN || b === CHOSEN) {
            if (a !== b) { keys.push(key); chosen.push(key); }
            continue;
        }
        if (!same(a, b)) { keys.push(key); values.set(key, [a, b]); }
    }
    return { keys, chosen, zoom, values };
}
