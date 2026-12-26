/**
 * What a panel is, read from its saved settings alone: no data is loaded and nothing is fetched.
 *
 * One pure summarizer per panel type (panels/summaries/<type>.js, registered in panels/summaries/index.js) turns a
 * panel's configuration into
 *
 *   { short,                 the row's second line, at most about 40 characters
 *     inputs:   [{ label, value, missing? }],   X, Y, Color by, Factors, Genes, Table ...
 *     settings: [{ label, value }],             only those that differ from the default
 *     size:     [{ label, value }] }            only what the settings alone can say
 *
 * `ctx` is what the page already holds, never what it would have to ask for:
 *   { titleOf(panelId) -> string|null }
 * A summarizer never throws for a configuration it does not understand (an old link, a newer version): an unknown
 * field is skipped, and a section it cannot read says "Not readable in this version.". No summarizer imports the
 * data manager or calls fetch (tests/js/panel-summary.test.mjs checks the imports).
 */

const registry = new Map();

/**
 * The settings one line tells as one value, by what holds them. The lines (view-diff.js, names-given.js, summaries/plot.js) and the comparison of the changes of
 * several agents (agents/view-without.js) both read this list: taken one by one, the lower limit of the user's range and the upper one of an agent's would
 * read like a range somebody had.
 */
export const TOLD_TOGETHER = {
    view: { cells: ['subset'] },
    config: { range: ['colorMin', 'colorMax', 'colorRangeUnits'], search: ['searchText', 'searchRegex', 'searchSmart', 'searchCaseInsensitive'],
        // a setting and the switch that puts it out of force (`followsSwitch`, `offSwitch` of the schema)
        size: ['autoPointSize', 'pointSize'], opacity: ['autoPointOpacity', 'pointOpacity'], reference: ['valueRefOff', 'valueRef'] },
    colors: { palette: ['palette', 'start'] },
    color: { palette: ['palette', 'start'] },
    criteria: { condition: ['data', 'origData', 'type', 'condition', 'value', 'value1', 'value2'] },
};

/** What a value is called that the page works out itself: the word of the boxes and of the user guide. */
export const AUTO = 'auto';

/** Not readable: what a section says when its fields are not what this version writes. */
// export-unused-ok: pure; held by the Node tests
export const NOT_READABLE = 'Not readable in this version.';

/**
 * @param {string} type a panel type
 * @param {function(Object, Object): {short: string, inputs: Array, settings: Array, size: Array}} summarize
 */
export function registerPanelSummary(type, summarize) {
    registry.set(type, summarize);
}

function generic(config) {
    return { short: '', inputs: [], settings: [], size: [], note: 'No summary for this panel type.', config };
}

/**
 * The summary of one configuration: the type's summarizer, or the generic one when there is none or it fails.
 * @param {string} type
 * @param {Object} config
 * @param {{titleOf?: function(string): ?string}} [ctx]
 */
// export-unused-ok: pure; held by the Node tests
export function summarizeConfig(type, config, ctx = {}) {
    const context = { titleOf: () => null, ...ctx };
    const summarize = registry.get(type);
    const cfg = config && typeof config === 'object' ? config : {};
    if (!summarize) return normalize(generic(cfg));
    try {
        return normalize(summarize(cfg, context));
    } catch (error) {
        return normalize({ short: '', note: NOT_READABLE, error: String(error && error.message || error) });
    }
}

function normalize(s) {
    const rows = (list) => (Array.isArray(list) ? list.filter(r => r && r.label) : []);      // a row's optional `keys` stays (design 0100-view-diff 11.3)
    return {
        short: String(s.short || ''), inputs: rows(s.inputs), settings: rows(s.settings), size: rows(s.size),
        note: s.note || '',
    };
}

/**
 * What a row and its details read: the type's summary plus the facts every panel has.
 * @param {{id: string, type: string, title: string, config: Object, open: boolean, from?: ?{set: string, otherDataset?: ?string},
 *   uses?: string[], usedBy?: string[]}} panel
 * @param {{titleOf?: function(string): ?string}} [ctx]
 */
export function summaryOf(panel, ctx = {}) {
    return {
        id: panel.id, type: panel.type, title: panel.title, open: !!panel.open, from: panel.from || null,
        uses: panel.uses || [], usedBy: panel.usedBy || [],
        ...summarizeConfig(panel.type, panel.config, ctx),
    };
}

/**
 * `titleOf` for the panels of a saved set: an id the set holds gives its title, any other gives null (the summarizer's fallback).
 * @param {Array<{id: string, title?: string}>} panels
 * @returns {function(string): ?string}
 */
// export-unused-ok: pure; held by the Node tests
export function setTitleOf(panels) {
    const titles = new Map(panels.map(p => [p.id, p.title || p.id]));
    return (id) => (titles.has(id) ? titles.get(id) : null);
}

/**
 * The summaries of the panels of a saved set, read from the saved settings alone. A panel is open in the set unless its
 * configuration says it was closed (`_closed`, or `active === false`).
 * @param {Array<{id: string, type: string, title?: string, config?: Object}>} panels
 * @param {{uses: Map<string, string[]>, usedBy: Map<string, string[]>}} refs - panel-references.js `referencesWithin`
 * @returns {Array<Object>} what `summaryOf` returns, in the set's order
 */
export function savedSummaries(panels, refs) {
    const titleOf = setTitleOf(panels);
    const names = (ids) => (ids || []).map(titleOf).filter(Boolean);
    return panels.map(p => {
        const config = p.config && typeof p.config === 'object' ? p.config : {};
        return summaryOf({
            id: p.id, type: p.type, title: p.title || p.id, config,
            open: !(config._closed || config.active === false),
            uses: names(refs && refs.uses.get(p.id)), usedBy: names(refs && refs.usedBy.get(p.id)),
        }, { titleOf });
    });
}
