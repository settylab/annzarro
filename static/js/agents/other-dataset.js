/**
 * What an agent drew or proposed for one dataset, made ready for the other one the user has open ("Add to this dataset"). Columns, genes and
 * groups go by name, as in a panel set opened over another dataset. What means something only where it was made is left out, and said: a cell
 * by its name (the same barcode is another cell there), a bin whose edges come from the data (the third quarter is another range there), the
 * species, and the rows a table noted for itself. Zoom and fixed ranges stay, and are said too.
 * Pure: no DOM.
 */
const NOTED = ['filteredCells', 'filteredGenes', 'currentEntries', 'closedSelection', 'subsettedCells', 'subsettedGenes'];
const ZOOM = ['viewport2D', 'viewport3D', 'camera'];
const LEVELS = ['ticked', 'unticked', 'levels', 'fixed'];
const GONE = Symbol('gone');

const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
const isBin = (id) => typeof id === 'string' && /^bin:\d+$/.test(id);

/** Whether `text` names a bin: a level id, or the key of a group (`g:[level ids]`). */
function namesBin(text) {
    if (isBin(text)) return true;
    if (typeof text !== 'string' || !text.startsWith('g:[')) return false;
    try { return JSON.parse(text.slice(2)).some(isBin); } catch { return false; }
}

function* objectsIn(value) {
    if (!value || typeof value !== 'object') return;
    if (isObject(value)) yield value;
    for (const v of Object.values(value)) yield* objectsIn(v);
}

/** Whether every bin of `configs` has edges written by hand: then the third bin is the same range in any dataset. */
function edgesByHand(configs) {
    return [...objectsIn(configs)].every((o) => (isObject(o.binning) ? ['manual', 'categories'].includes(o.binning.method)
        : !LEVELS.some((key) => Array.isArray(o[key]) && o[key].some(isBin))));
}

/** `value` without what names a bin, or GONE where nothing of it stands without the bin. */
function withoutBins(value, note) {
    if (namesBin(value)) { note(); return GONE; }
    if (Array.isArray(value)) {
        const kept = value.map((v) => withoutBins(v, note));
        // a list of texts with a bin in it is one group: it goes as a whole
        return value.some((v, i) => typeof v === 'string' && kept[i] === GONE) ? GONE : kept.filter((v) => v !== GONE);
    }
    if (!isObject(value)) return value;
    const out = { ...value };
    if (LEVELS.some((key) => Array.isArray(out[key]) && out[key].some(isBin))) {
        note();
        for (const key of LEVELS) delete out[key];      // every level is on then
    }
    if (isObject(out.visible) && Array.isArray(out.visible.keys) && out.visible.keys.some((key) => withoutBins(key, () => {}) === GONE)) {
        note();
        delete out.visible;                             // every group is on then
    }
    for (const [key, v] of Object.entries(out)) {
        const kept = isBin(key) ? GONE : withoutBins(v, note);
        if (kept !== GONE) out[key] = kept;
        else if (['key', 'after', 'column', 'source'].includes(key)) return GONE;      // the entry is about that group
        else if (key === 'color') out.color = { type: 'none' };
        else delete out[key];
    }
    return out;
}

/** Whether `ref` reads the row of one cell: of a cell-by-cell matrix, or of a layer in a panel of genes. */
const readsCell = (ref, ofGenes) => isObject(ref) && !!ref.column && (ref.type === 'obsp' || (ref.type === 'layer' && ofGenes));

/** The references of `config` to one cell, fixed or following the focus, with the cell taken out; a table's column of one cell goes. */
function withoutCells(value, ofGenes, note) {
    if (Array.isArray(value)) return value.map((v) => withoutCells(v, ofGenes, note));
    if (!isObject(value)) return value;
    const out = Object.fromEntries(Object.entries(value).map(([key, v]) => {
        if (key !== 'columns' || !Array.isArray(v)) return [key, withoutCells(v, ofGenes, note)];
        const kept = v.filter((column) => !readsCell(column, ofGenes));
        if (kept.length < v.length) note();
        return [key, kept.map((column) => withoutCells(column, ofGenes, note))];
    }));
    if (readsCell(out, ofGenes)) {
        if (out.locked) note();
        out.column = '';
        delete out.locked;
    }
    if (readsCell(value.source, ofGenes) && value.locked) { note(); delete out.locked; }
    return out;
}

const list = (words) => (words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`);

/** What `configs` keep of the dataset they were made for: `{zoom, colors, sizes, hides}`, each whether there is one. */
function keptOf(configs) {
    const has = (c, ...keys) => keys.some((key) => c[key] !== undefined && c[key] !== null);
    const count = (c) => isObject(c.color) && has(c.color, 'min', 'max');
    const distribution = (c) => ['box', 'violin', 'swarm'].includes(c.mode) && has(c, 'limits');
    return {
        zoom: configs.some((c) => has(c, ...ZOOM)),
        colors: configs.some((c) => has(c, 'colorMin', 'colorMax') || (has(c, 'limits') && !distribution(c)) || count(c)),
        sizes: configs.some((c) => has(c, 'dotMin', 'dotMax')),
        axis: configs.some((c) => distribution(c) || has(c, 'heightLimits')),
        hides: configs.some((c) => distribution(c) || (c.hideOutliers === true && has(c, 'colorMin', 'colorMax'))),
    };
}

/**
 * @param {object} document - a panel set's document
 * @returns {{document: object, left: string[], kept: object, byName: boolean}} a copy to open over another dataset; `left`: what was left
 *   out, in words; `kept`: see `keptOf`; `byName`: groups are chosen in it, and matched by their names
 */
export function forAnother(document) {
    const copy = structuredClone(document);
    const view = copy.view || {};
    const left = new Set();
    if (view.constants) {
        if (view.constants.focusedCell) left.add('the focused cell');
        if (view.constants.taxonomyId) left.add('the species');
        for (const key of ['focusedCell', 'cellRows', 'taxonomyId', 'taxonomySource']) delete view.constants[key];
    }
    const configs = (view.layout && view.layout.panelConfigs) || {};
    const bins = !edgesByHand(configs);
    for (const [id, config] of Object.entries(configs)) {
        let made = { ...config };
        for (const key of NOTED) delete made[key];
        made = withoutCells(made, id.startsWith('gene-'), () => left.add('cells that a plot, a column or a group was fixed to'));
        if (bins) made = withoutBins(made, () => left.add('choices of bins'));
        configs[id] = made;
    }
    const byName = [...objectsIn(view)].some((o) => LEVELS.some((key) => Array.isArray(o[key]) && o[key].length) || (isObject(o.visible) && !!o.visible.keys)
        || (Array.isArray(o.values) && !!o.col));
    return { document: copy, left: [...left], kept: keptOf(Object.values(configs)), byName };
}

/**
 * The sentences about what `forAnother` found: `made` and `open` are the names of the dataset it was made for and of the one it shows now.
 * `empty`: the titles of the plots whose kept zoom shows no point there.
 */
export function anotherWords({ left, kept, byName }, { made, open, empty = [] }) {
    const ranges = [kept.zoom && 'zoom', kept.colors && 'color range', kept.sizes && 'dot sizes', kept.axis && 'value axis'].filter(Boolean);
    const named = list(ranges);
    return [`It shows ${open} now, not ${made}.`,
        left.length ? `Left out, because they mean something else here: ${list(left)}.` : '',
        ranges.length ? `${named[0].toUpperCase()}${named.slice(1)} ${ranges.length > 1 || kept.sizes ? 'are' : 'is'} as set for ${made}${kept.hides ? '; cells outside the range are not shown' : ''}.` : '',
        empty.length ? `Nothing is in sight at that zoom in ${list(empty)}. Zoom out to see it.` : '',
        byName ? 'Groups are matched by name.' : ''].filter(Boolean);
}
