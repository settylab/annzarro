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
 *     TODO(design gap 2, view-diff 4.K7): the incoming view's own look has no representation yet; without `sessionStyle` the look keys of a
 *     plot on Default are left out of its form, and both sides are on the same (unknown) look.
 *   - `fill` answers the axes (and Equal aspect) the panel chooses from the dataset when the configuration omits them.
 *     TODO(design gap 1, view-diff 4.K4): who fetches the dataset structure for the card is not decided; without `fill` an omitted axis is
 *     the mark CHOSEN ("chosen when it opens").
 *
 * Pure: no DOM, no fetch, no data manager.
 */
import { settingsOf } from './settings.js';
import { descriptor as cellPlot } from './cell-plot.js';
import { descriptor as genePlot } from './gene-plot.js';
import { descriptor as cellTable } from './cell-table.js';
import { descriptor as geneTable } from './gene-table.js';
import { descriptor as geneSignature } from './gene-signature.js';
import { descriptor as geneSet } from './gene-set.js';
import { descriptor as cellGrouping } from './cell-grouping.js';
import { descriptor as cellGene } from './cell-gene.js';
import { descriptor as cellCount } from './cell-count.js';
import { defaultOf } from './vocabulary.js';
import { restoreColorRange } from '../../utils/array-stats.js';
import { legacyFont } from '../../utils/fonts.js';
import { initAutoPointStyle } from '../../utils/point-style.js';
import { cleanMethods } from '../../utils/group-statistics.js';
import { normalizeRecipe } from '../../utils/gene-signature.js';
import { normalizeGrouping } from '../../utils/cell-grouping.js';
import { normalizeCountPlot } from '../../utils/count-plot-model.js';
import { shownHoverInfo } from '../plot-utilities/hover-columns.js';
import { STYLE_KEYS, adoptStyle } from '../plot-utilities/plot-options.js';
import { effectiveStyleOf, followLookOf, LOOK_TYPES } from '../../utils/session-style.js';
import { normalizeConfig, settleSource } from '../gene-set-utilities/state.js';
import { settlePlotSource } from '../plot-utilities/dataset-fill.js';
import { enabledAdapters } from '../gene-set-utilities/registry.js';
import { normalizeCellGene } from '../cell-gene/sections.js';

/** The mark of a value the page decides when it opens (an axis it chooses from the dataset): equal only to itself. */
// export-unused-ok: held by the Node tests
export const CHOSEN = Object.freeze({ chosenWhenItOpens: true });

/** The keys of a configuration that belong to the tile, not to the panel's settings. */
const PANEL_KEYS = ['id', 'title', 'controlsVisible', '_closed', 'active'];

const DESCRIPTORS = Object.freeze({
    'cell-plot': cellPlot, 'gene-plot': genePlot, 'cell-table': cellTable, 'gene-table': geneTable, 'gene-signature': geneSignature,
    'gene-set': geneSet, 'cell-grouping': cellGrouping, 'cell-gene': cellGene, 'cell-count': cellCount
});

/** The panel types this module opens. */
// export-unused-ok: held by the Node tests
export const OPENED_TYPES = Object.freeze(Object.keys(DESCRIPTORS));

/** The title a panel of each type has when its configuration names none (each panel's own `options.title ||` fallback). */
const DEFAULT_TITLES = Object.freeze({
    'cell-plot': 'Cell Plot', 'gene-plot': 'Gene Plot', 'cell-table': 'Cell Table', 'gene-table': 'Gene Table', 'gene-set': 'Gene Set Analysis',
    'gene-signature': 'Gene Signature', 'cell-grouping': 'Grouping 1', 'cell-gene': 'Cell-Gene Plot 1', 'cell-count': 'Cell Count Plot 1'
});

/** The title a panel opens with: the one its configuration writes, else its type's default. */
export const defaultTitle = (type) => DEFAULT_TITLES[type] || null;

/** The descriptor of a type (null for a type that has none). */
// export-unused-ok: held by the Node tests
export const descriptorOf = (type) => DESCRIPTORS[type] || null;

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

// TODO(gap C, view-diff): a Gene Set picks its input table (`tableFilter`) from the open panels when it is built and the card reads an omitted one as 'none'; awaiting the design's class for it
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
    for (const k of ZOOM_KEYS) if (config && config[k] !== undefined && form[k] === undefined) form[k] = config[k];
    if (env && env.card === true && (type === 'cell-plot' || type === 'gene-plot')) markChosen(type, form, config || {}, env || {});
    if (env && Array.isArray(env.sources)) settleTable(type, form, env);
    return form;
}

/**
 * A reference to a panel is settled against the panels there are once the view is open (design 12.3): `env.sources` is `[{id, type, open, survivor?}]` in the
 * page's registration order. A Gene Set takes the first open gene table (else signature) when its own is missing; a plot's table that does not exist is `none`.
 * When the survivors' order is unknown (`env.survivorsUnordered`) and the pick would fall on one of several, the answer is the mark CHOSEN.
 */
function settleTable(type, form, env) {
    const of = (types) => env.sources.filter(s => types.includes(s.type));
    if (type === 'gene-set') {
        const sources = [...of(['gene-table']), ...of(['gene-signature'])];
        const pick = settleSource(form.tableFilter, sources);
        const entry = sources.find(s => s.id === pick);
        form.tableFilter = entry && entry.survivor && env.survivorsUnordered && sources.filter(s => s.survivor).length > 1 && pick !== form.tableFilter ? CHOSEN : pick;
    } else if (type === 'cell-plot' || type === 'gene-plot') {
        form.tableFilter = settlePlotSource(form.tableFilter, of(type === 'cell-plot' ? ['cell-table'] : ['gene-table', 'gene-signature']).map(s => s.id));
    }
}

/**
 * What the page chooses from the dataset (axes, Equal aspect, colour) is K4: the answer of `env.fill(type, config)` (panel-ui-update.js
 * fillFromDataset) when the page has the structure, else the mark CHOSEN ("chosen when it opens"). A key `fill` does not set is a real value.
 */
function markChosen(type, form, config, env) {
    const filled = typeof env.fill === 'function' ? env.fill(type, config) : null;
    for (const k of ['x', 'y', 'z', 'color']) {
        const missing = k === 'color' ? (!config.color || config.color.type === 'none' || (config.color.auto && filled === null)) : config[k] === undefined && form[k] === undefined;
        const typeless = (k === 'x' || k === 'y') && (!form[k] || !form[k].type);
        if (!missing && !typeless) continue;
        // with a cells row (the subset will differ) the count may cross the large-plot threshold, so a Cell Plot axis taken from obs is chosen when it opens (design 12.2)
        if (filled && k in filled && !(env.cellsRow && type === 'cell-plot' && filled[k] && filled[k].type === 'obs')) form[k] = filled[k];
        else if (filled && !(k === 'x' || k === 'y')) { if (k === 'color' && config.color && config.color.auto) delete form.color; }
        else form[k] = CHOSEN;       // never unset for an axis: a gap can only read "chosen when it opens"
    }
    if (type === 'cell-plot' && config.equalAspect === undefined && (!config.x || !config.x.type) && (!config.y || !config.y.type)) {
        if (filled) { if ('equalAspect' in filled) form.equalAspect = filled.equalAspect; }
        else form.equalAspect = CHOSEN;
    }
}

// ---------------------------------------------------------------------------------------------------------------------- the key classes

/** The classes of design-0100-view-diff.md section 4 (K1 to K12). */
// export-unused-ok: held by the Node tests
export const CLASSES = Object.freeze(['K1', 'K2', 'K3', 'K4', 'K5', 'K6', 'K7', 'K8', 'K9', 'K10', 'K11', 'K12']);

const K3_KEYS = Object.freeze({ pointSize: 'autoPointSize', pointOpacity: 'autoPointOpacity' });
const K4_KEYS = Object.freeze(['x', 'y', 'z', 'color', 'equalAspect']);
const K6_KEYS = Object.freeze(['searchBuilderConfig', 'colorMin', 'colorMax', 'colorRangeUnits']);
const K2_KEYS = Object.freeze(['colorScale', 'categoryPalette']);
const SWITCHES = Object.freeze(Object.values(K3_KEYS));
const ZOOM_KEYS = Object.freeze(['viewport2D', 'viewport3D']);
const K10_KEYS = Object.freeze(['id', 'history', 'filteredCells', 'filteredGenes', 'currentEntries', 'closedSelection', 'colourModel', 'signedColourDefault', 'bare',
    'tickDensity', 'fontModel', 'colorLockedLimits', 'consent', 'camera']);

/**
 * The class of one key of one type: the descriptor's attributes where it has them (`transient`, kind `dataRef` / `panelRef`), else the short tables
 * above. A key the descriptor does not declare is K12.
 * @returns {string} 'K1'..'K12'
 */
export function classOf(type, key) {
    const descriptor = DESCRIPTORS[type];
    const spec = descriptor && descriptor.keys[key];
    if (!spec) return 'K12';
    if (ZOOM_KEYS.includes(key)) return 'K9';
    if (key === 'controlsVisible') return 'K11';
    if (K10_KEYS.includes(key) || spec.transient) return 'K10';
    if (key in K3_KEYS || SWITCHES.includes(key)) return 'K3';
    if ((type === 'cell-plot' || type === 'gene-plot') && K4_KEYS.includes(key)) return 'K4';
    if (spec.kind === 'dataRef' || (spec.kind === 'list' && spec.items && spec.items.kind === 'dataRef')) return 'K5';
    if (K6_KEYS.includes(key)) return 'K6';
    if (key === 'styleDefault' || ((type === 'cell-plot' || type === 'gene-plot') && STYLE_KEYS.includes(key))) return 'K7';
    if (spec.kind === 'panelRef') return 'K8';
    return K2_KEYS.includes(key) ? 'K2' : 'K1';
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
        if (key in K3_KEYS) return form[K3_KEYS[key]] === false ? value : undefined;
        return value === false ? false : true;
    case 'K4':
    case 'K5':
        return Array.isArray(value) ? value.map(referenceForm) : referenceForm(value);
    case 'K6':
        if (key === 'searchBuilderConfig') return filterForm(value, spec);
        return value;
    case 'K7': {
        if (key === 'styleDefault') return value === true;
        // under the Default look the written look keys are not read: the session's look is, the same on both sides (TODO(design gap 2))
        return form.styleDefault === true && !ADOPTED.has(form) ? undefined : value;
    }
    default:
        return value === undefined && spec && 'default' in spec ? defaultOf(spec) : value;
    }
}

/**
 * The keys at which two opened forms of one type differ, by class (design 4). K10 and K11 are never compared; K9 is one row ("Zoom"); a key
 * the open panel alone has and the descriptor does not declare (K12) is never compared.
 * @param {string} type
 * @param {Object} live - `openedForm` of the open panel's captured configuration
 * @param {Object} incoming - `openedForm` of the incoming configuration
 * @returns {{keys: string[], chosen: string[], zoom: ?string}} `chosen`: keys whose new side is decided when the page opens
 */
export function compareOpened(type, live, incoming) {
    const descriptor = DESCRIPTORS[type];
    const keys = [], chosen = [];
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
        if (cls === 'K12' && !(key in incoming)) continue;
        const spec = descriptor && descriptor.keys[key];
        const a = valueFor(type, key, cls, live, spec);
        const b = valueFor(type, key, cls, incoming, spec);
        if (a === CHOSEN || b === CHOSEN) {
            if (a !== b) { keys.push(key); chosen.push(key); }
            continue;
        }
        if (!same(a, b)) keys.push(key);
    }
    return { keys, chosen, zoom };
}
