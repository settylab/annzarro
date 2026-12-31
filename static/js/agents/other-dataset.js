/**
 * What an agent drew or proposed for one dataset, opened over the other one the user has open ("Add to this dataset"). It behaves as a panel
 * set of another dataset does: columns, genes, cells and groups go by name, bins are cut anew. Left out are the species of the other dataset
 * and the rows a table noted for itself, which it works out again. Names, colors and places given to groups are kept and not used, as after a
 * switch (utils/names-of-dataset.js): the page says so, and one press uses them here too. Zoom and fixed ranges stay, and are said; a zoom is
 * given without its record of the axes it was made on, so that the page resets one that would show nothing (plot-make-helper.js
 * `adoptUnrecordedViewport`).
 * Pure: no DOM.
 */
import { namesFor, namesMoved, withKeptNamesOf } from '../utils/names-of-dataset.js';

const NOTED = ['filteredCells', 'filteredGenes', 'currentEntries', 'closedSelection', 'subsettedCells', 'subsettedGenes'];
const ZOOM = ['viewport2D', 'viewport3D', 'camera'];
const LEVELS = ['ticked', 'unticked', 'levels'];

const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);

function* objectsIn(value) {
    if (!value || typeof value !== 'object') return;
    if (isObject(value)) yield value;
    for (const v of Object.values(value)) yield* objectsIn(v);
}

const list = (words) => (words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`);

/** What `configs` keep of the dataset they were made for: each whether there is one; `hides`: cells outside a kept range are not drawn. */
function keptOf(configs) {
    const has = (c, ...keys) => keys.some((key) => c[key] !== undefined && c[key] !== null);
    const distribution = (c) => ['box', 'violin', 'swarm'].includes(c.mode) && has(c, 'limits');
    return {
        zoom: configs.some((c) => has(c, ...ZOOM)),
        colors: configs.some((c) => has(c, 'colorMin', 'colorMax') || (has(c, 'limits') && !distribution(c)) || (isObject(c.color) && has(c.color, 'min', 'max'))),
        sizes: configs.some((c) => has(c, 'dotMin', 'dotMax')),
        axis: configs.some((c) => distribution(c) || has(c, 'heightLimits')),
        hides: configs.some((c) => distribution(c) || (c.hideOutliers === true && has(c, 'colorMin', 'colorMax'))),
    };
}

/**
 * @param {object} document - a panel set's document
 * @param {{made: string, open: string, shown: ?object}} on - the dataset it was made for, the one on screen, and the view there where it
 *   replaces that: names the user gave on other datasets stay kept in a grouping that comes back
 * @returns {{document: object, kept: object, byName: boolean}} a copy to open over another dataset; `kept`: see `keptOf`; `byName`: groups are
 *   chosen in it, and matched by their names
 */
export function forAnother(document, { made, open, shown = null }) {
    const copy = structuredClone(document);
    const view = withKeptNamesOf(copy.view || {}, shown);      // before the move: a grouping with names of its own is not looked at after it
    copy.view = view;
    if (view.constants) for (const key of ['taxonomyId', 'taxonomySource']) delete view.constants[key];
    delete view.store;      // the page would take what it opens for that dataset's
    const panels = (view.layout && view.layout.panelConfigs) || {};
    for (const id of Object.keys(panels)) panels[id] = namesFor(namesMoved(panels[id], made), made, open);
    const configs = Object.values(panels);
    for (const config of configs) for (const key of NOTED) delete config[key];
    for (const [id, config] of Object.entries(panels)) {
        if (/^(cell|gene)-plot-/.test(id) && isObject(config.viewport2D)) delete config.viewport2D.axes;
    }
    const byName = [...objectsIn(view)].some((o) => LEVELS.some((key) => Array.isArray(o[key]) && o[key].length) || (isObject(o.visible) && !!o.visible.keys)
        || (Array.isArray(o.values) && !!o.col));
    return { document: copy, kept: keptOf(configs), byName };
}

/**
 * The sentences about what `forAnother` found: `made` and `open` are the names of the dataset it was made for and of the one it shows now.
 */
export function anotherWords({ kept, byName }, { made, open }) {
    const ranges = [kept.zoom && 'zoom', kept.colors && 'color range', kept.sizes && 'dot sizes', kept.axis && 'value axis'].filter(Boolean);
    const named = list(ranges);
    return [`It shows ${open} now, not ${made}.`,
        ranges.length ? `${named[0].toUpperCase()}${named.slice(1)} ${ranges.length > 1 || kept.sizes ? 'are' : 'is'} as set for ${made}${kept.hides ? '; cells outside the range are not shown' : ''}.` : '',
        kept.zoom ? 'A zoom that would show nothing is reset.' : '',
        byName ? 'Groups are matched by name.' : ''].filter(Boolean);
}
