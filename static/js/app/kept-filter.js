/**
 * "What will change" on the cards that open a view here (Open link…, Load): the view on screen against what would open, and what the user's kept
 * filter holds for other datasets (design-0100-filter-intent, F3: a view with a filter of its own replaces it, and the card says so).
 */
import { DataManager } from '../data-manager.js';
import { Config } from '../config.js';
import { findDormant, datasetOf } from '../subset-levels.js';
import { changesFor, settledDiff } from '../ui/change-card.js';
import { sameDatasetPath } from '../utils/deeplink.js';
import { storableSessionStyles, isStyleOnly } from '../utils/session-style.js';
import { builtinStyle } from '../panels/plot-utilities/plot-aesthetics-menu.js';
import { fillFromDataset } from '../panels/plot-utilities/dataset-fill.js';
import { givenByHand } from '../utils/view-diff.js';
import { givenThing } from '../utils/names-given.js';
import { groupSources } from '../utils/group-host.js';
import { blockedAxisKeys } from '../panels/plot-utilities/large-plot-controls.js';

/** The obs columns of the open dataset as the subset dialog lists them (`_index` is not a column of the filter). */
async function columnsOfOpen() {
    const structure = await DataManager.getDatasetStructure(DataManager.getCurrentDataset());
    const info = (structure.obs && structure.obs.columns_info) || {};
    return ((structure.obs && structure.obs.columns) || []).filter(name => name !== '_index')
        .map(name => ({ name, nCategories: info[name] && typeof info[name].n_categories === 'number' ? info[name].n_categories : null }));
}

let _sourceOrder = () => undefined;

/** The page tells how to list the tables and signatures in the order it registered them (a capture does not keep it): gene tables, signatures, cell tables. */
export function registerSourceOrder(fn) { _sourceOrder = fn; }

/** What `intentAfterProposal` asks of the open dataset about the columns and levels the kept filter `where` names. */
export async function openDatasetFacts(where) {
    return datasetOf(where || [], await columnsOfOpen());
}

/**
 * @param {string} datasetPath - the dataset the view opens
 * @param {?Object} view - the view that would open
 * @param {Array} [panels] - the panels of a set with no layout
 * @param {?Object[]} keptWhere - the kept filter's conditions (the intent's `where`)
 * @param {{captureView: Function}} sessionManager - the session manager (given, so that this module loads without the page)
 * @param {'view'|'proposal'} [origin] - who the view comes from: it decides what the card says of the kept filter
 * @returns {DocumentFragment}
 */
export function changesOnScreen(datasetPath, view, panels, keptWhere, sessionManager, origin = 'view') {
    return changesFor(...sides(datasetPath, view, panels, keptWhere, sessionManager, origin));
}

/** The diff the block of `changesOnScreen` shows, once its late answers are in; null when nothing is open. */
export function diffOnScreen(datasetPath, view, panels, keptWhere, sessionManager, origin = 'view') {
    return settledDiff(...sides(datasetPath, view, panels, keptWhere, sessionManager, origin));
}

/** The colours the groups of a grouping (`{id, config}`) and the levels of its factors have on screen, by the thing they are of; null where they are not drawn. */
function shownColours({ id, config }) {
    const { sources } = groupSources();
    const reply = sources.handlesOf(id).map((h) => h.read()).map((s) => s && s.values && s.values.reply).find(Boolean);
    if (!reply || !Array.isArray(reply.groups) || !Array.isArray(config.partitionings)) return null;
    const { groups, factors } = sources.coloursOf(id, reply), nth = new Map();
    return new Map([...reply.groups.map((g, i) => [givenThing.group(g.key), groups[i]]),
        ...config.partitionings.flatMap((factor, i) => {
            const of = givenThing.source(factor), n = nth.get(of) || 0;
            nth.set(of, n + 1);
            return [...(factors[i] || [])].map(([level, colour]) => [givenThing.level(of, n, level), colour]);
        })]);
}

/**
 * Whether opening `view` (or, with `adds`, having its panels too) gives, changes or takes away a name given by hand, or gives a group a colour that another one of its
 * grouping has or had: what an agent never does without a press.
 */
export function asksForNames(view, sessionManager, { adds = false } = {}) {
    const before = { view: sessionManager.captureView(), ...(adds ? { adds } : { shown: shownColours }) };
    return [...givenByHand(before, { view }).values()].some((given) => given.asks);
}

/** The names and colours given by hand that a set of panels to add beside `view` brings: `Map id -> {names, colours}`, in sentences. */
export const namesInSet = (panels, view) => givenByHand({ view, adds: true }, { panels });

/** The two sides `changesFor` compares. */
function sides(datasetPath, view, panels, keptWhere, sessionManager, origin) {
    const open = DataManager.getCurrentDataset();
    const dormant = Array.isArray(keptWhere) && keptWhere.length ? async () => findDormant(keptWhere, await columnsOfOpen()) : undefined;
    // what the dataset fills into a plot that omits its axes: the page's own rule, from the open dataset's structure (cached: every open panel was built from it),
    // and only when the incoming view is for that dataset
    const fill = open && sameDatasetPath(open, datasetPath)
        ? async () => { const structure = await DataManager.getDatasetStructure(open); return (type, config) => { const plotType = type === 'gene-plot' ? 'genes' : 'cells'; return fillFromDataset(plotType, config, structure, blockedAxisKeys(plotType, structure, (DataManager.getCells() || []).length, Config.DEFAULTS)); }; }
        : undefined;
    return [open ? { dataset: open, view: sessionManager.captureView(), shown: shownColours, dormant, fill, sessionStyles: storableSessionStyles() || {}, siteStyle: builtinStyle(), sourceOrder: _sourceOrder() } : null,
        { dataset: datasetPath, view, origin, panels: view && view.layout ? undefined : panels, styleOnly: isStyleOnly({ view }) }];
}
