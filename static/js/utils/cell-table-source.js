/**
 * A cell table as a Cell Plot's colour, x, y or z: two levels, "in <table>" and "not in <table>" (grouping-top-level-082.md 6, T5).
 *
 * The stored source is `{type: 'table', key: <the table's panel id>, label}`, the Count Plot's form. The series is read in the
 * browser, from the rows the table passes among the cells shown (utils/group-host.js `tableMembership`, the answer a grouping's
 * table factor gets): no request. Two fixed ids, `in` and `out`, in that order, so a legend entry is known by its id and keeps its
 * meaning when the table is renamed. A table that cannot give its rows (still building, asks first, too large, a cycle, deleted)
 * throws `SourceUnavailable`: a colour falls back to neutral points and the notice says why, with the way out.
 *
 * The plot draws again when the table's rows change (panels/cell-plot.js `tableFiltered`). A table's rows change nothing in the
 * request a plot makes, so nothing is asked of the server.
 */
import { hw } from './host-words.js';
import { Coverage, GAP } from './coverage.js';
import { describeSource, sentenceOf, drawSourcePlaceholder } from './source-notices.js';
import { actions } from './source-actions.js';
import { painter, panelIdOf } from './host-binding.js';
import { registerSource, SourceUnavailable } from './source-registry.js';
import { registerPanelSourceType } from './panel-references.js';
import { tableMembership } from './group-host.js';
import { TableResolver } from './table-resolver.js';
import { PanelManager } from '../panel-manager.js';
import { VOCABULARY } from './vocabulary.js';
import { generateDiscreteColors } from '../panels/plot-utilities/colors.js';
import { plotColour } from './plot-theme.js';
import { reportWaiting } from './settle-bus.js';
import { DataManager } from '../data-manager.js';
import { Config } from '../config.js';
import { largeThreshold } from '../panels/plot-utilities/large-plot-controls.js';

const TYPE = 'table';
const PHRASE = VOCABULARY.phrase;
/** The two levels' ids and the place of each: `in` first in the legend, drawn last (on top). */
const IN = 'in';
const OUT = 'out';
const NO_VALUE = 255;

registerPanelSourceType(TYPE);

/** What a plot's notice calls a table. */
const VOCAB = Object.freeze({
    thing: 'cell table', source: 'cell table', result: 'table color', Computing: 'Reading', found: 'rows', act: { to: 'color by', ing: 'coloring by' },
    off: `Cell Table is turned off${hw.offSuffix}.`,
    states: {
        notcells(snap, f) { return f.out('notcells', 'notice', 'Not a cell source', 'A cell table is a cell source; not available in a Gene Plot.', '', []); },
        unset(snap, f) { return f.out('unset', 'notice', 'No cell table', 'No cell table is chosen.', '', [f.choose]); },
        largeplot(snap, f) { return f.out('largeplot', 'warning', 'Not in a large plot', `'${snap.title}' is not available in a large plot.`, snap.message || '', [f.choose]); }
    }
});

/** host -> Map(role -> {snap, setting}): what each plot's table sources say now, for the painter. */
const HOSTS = new WeakMap();
const PROVIDER = 'plot-table';

function remember(host, role, snap, setting) {
    if (!host) return;
    let map = HOSTS.get(host);
    if (!map) { map = new Map(); HOSTS.set(host, map); }
    if (snap) map.set(role, { snap, setting }); else map.delete(role);
}

const noticeOf = (snap, role) => describeSource(snap, { role: role === 'color' ? 'colour' : role }, VOCAB);

painter.register({
    id: PROVIDER,
    entries: (host) => {
        const map = HOSTS.get(host);
        return map ? [...map].map(([role, { snap }]) => ({ role, snap, notice: noticeOf(snap, role) })) : [];
    },
    placeholder: (host, notice) => drawTablePlaceholder(host, notice)
});

function drawTablePlaceholder(host, notice) {
    drawSourcePlaceholder(host, notice, { unit: 'cells', source: 'cell table', kind: 'stopped' });
}

/** The snapshot a table that cannot give its rows is in, from the gate `tableUpstream` returned. */
function snapOf(id, title, gate) {
    if (!gate) return { state: 'deleted', title };
    if (gate.state === 'failed' && gate.reason === 'upstream_gone') return { state: 'deleted', title };
    return { ...gate, title, table: id, state: gate.state, message: gate.message };
}

const tableTitleOf = (setting) => {
    const panel = setting.key && PanelManager.getPanel(setting.key);
    return (panel && panel.getTitle && panel.getTitle()) || setting.label || setting.key || '';
};

/** The two legend names: "in Table 1" and "not in Table 1". */
// export-unused-ok: pure; held by the Node test
export const levelNames = (title) => [PHRASE.inTable(title), PHRASE.notInTable(title)];

/**
 * The series of a table's membership: codes 0 for a cell in the table, 1 for one that is not.
 * @param {Uint8Array} flags - 1 for a cell in the table
 * @param {string} title
 */
// export-unused-ok: pure; held by the Node test
export function tableSeries(flags, title, grey = plotColour(null, 'notInTableColor')) {
    const n = flags.length;
    // the codes are the only per-cell array this makes (the table's own flags are the table's, kept by group-host.js): a large plot of
    // tens of millions of cells holds one byte a cell more for the colour, and `cost` says so to the memory guard
    const codes = new Uint8Array(n);
    for (let i = 0; i < n; i++) codes[i] = flags[i] ? 0 : 1;
    // "in" takes the default palette's first colour, "not in" the neutral grey of the plot's theme; a palette picked on the plot takes its first two
    const [first] = generateDiscreteColors(2, 'default');
    return { type: 'categorical', codes, MISSING: NO_VALUE, categories: levelNames(title), colours: [first, grey], rankOf: null,
        ranked: false, groupNames: null, missingLabel: null, ids: [IN, OUT], legendRank: [0, 1], coverage: Coverage.complete(n, 'cells') };
}

/** The "not in" grey the plot asked for: its own setting when it has one, else the app theme's. */
const greyOf = (host) => {
    const panel = hostPanel(host);
    return plotColour(panel && typeof panel.getConfig === 'function' ? panel.getConfig() : null, 'notInTableColor');
};

/** Whether any of a Cell Plot's colour and axes reads table `id` as its source (the plot draws again when its rows change). */
export function readsTableSource(settings, id) {
    return !!settings && ['color', 'x', 'y', 'z'].some((role) => isTableSetting(settings[role]) && (!id || settings[role].key === id));
}

/** Whether a setting holds a table source. */
export const isTableSetting = (setting) => !!setting && setting.type === TYPE;

function read(setting, { host, role, unit = 'cells' }) {
    const title = tableTitleOf(setting);
    const fail = (snap) => {
        remember(host, role, snap, setting);
        painter.paint(host);
        const notice = noticeOf(snap, role);
        const cov = Coverage.missing(GAP.UNAVAILABLE, notice ? sentenceOf(notice) : 'The table is not available.', { source: `cell table ${title}`, unit, total: null, kind: 'stopped' });
        return new SourceUnavailable(notice ? notice.headline : 'Not available', notice, cov, snap.state, TYPE);
    };
    if (unit === 'genes') throw fail({ state: 'notcells', title });
    if (!setting.key) throw fail({ state: 'unset', title });
    const panel = PanelManager.getPanel(setting.key);
    if (!panel || panel.getType() !== 'cell-table') throw fail({ state: 'deleted', title });
    const found = tableMembership(setting.key, panelIdOf(host) || '');
    if (found.gate) {
        const snap = snapOf(setting.key, title, found.gate);
        // a cell table lists its cells only in a regular plot (it has no rows to give above the large-plot threshold): say that, not the
        // table's "names are not loaded", which a subset of this size does not mend
        const limit = largeThreshold(Config.DEFAULTS);
        const cells = (DataManager.getCells() || []).length;
        if (snap.state === 'failed' && cells > limit) {
            throw fail({ state: 'largeplot', title, table: setting.key, cells, limit,
                message: `A cell table lists its cells only below ${limit.toLocaleString('en-US')} cells shown, and this plot shows ${cells.toLocaleString('en-US')}: use a subset of up to ${limit.toLocaleString('en-US')} cells to color by it.` });
        }
        throw fail(snap);
    }
    remember(host, role, null, setting);
    painter.paint(host);
    return tableSeries(found.flags, title, greyOf(host));
}

/** The panel that a plot's `host` belongs to (the plot asks, the resolver keeps who waits). */
const hostPanel = (host) => PanelManager.getPanel(panelIdOf(host) || '');

/** The table behind a notice shown on a host: the first record that has a gate. */
function shownTable(host) {
    const map = HOSTS.get(host);
    if (!map) return null;
    for (const { snap } of map.values()) if (snap && snap.table) return snap.table;
    return null;
}

// a table on its way leaves every cell without a group: nothing is saved of the plot until then. What it read counts only while it still reads
// that table: a color chosen meanwhile waits for nothing.
reportWaiting((host) => {
    const settings = HOSTS.has(host) && hostPanel(host)?.getConfig?.();
    return settings && [...HOSTS.get(host)].find(([role, { snap }]) => snap.state === 'building' && isTableSetting(settings[role]) && settings[role].key === snap.table)?.[1].snap.title;
});

actions.register({
    id: PROVIDER,
    owns: (host) => HOSTS.has(host) && HOSTS.get(host).size > 0,
    actions: {
        'score-compute': { target: (host) => shownTable(host), run: (id) => { TableResolver.accept(id); } },
        'score-cancel': { target: (host) => shownTable(host), run: (id) => { TableResolver.cancel(id); } },
        'score-retry': { target: (host) => shownTable(host), run: (id) => { TableResolver.retry(id); } },
        'score-open': { target: (host) => { const id = shownTable(host); return id && PanelManager.getPanel(id) ? id : null; },
            run: (id, host) => {
                const panel = PanelManager.getPanel(id);
                if (PanelManager.getActivePanels().includes(panel)) {
                    const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`);
                    if (tile && tile.scrollIntoView) tile.scrollIntoView({ block: 'nearest' });
                } else PanelManager.reopenClosedPanel(id, { nextTo: panelIdOf(host) });
            } },
        'score-choose': { target: (host) => { const p = hostPanel(host); return p ? host : null; },
            run: (host) => {
                const tile = host.closest ? host.closest('.tile') : null;
                const select = tile && tile.querySelector('.axis-key-select[data-axis="color"], .axis-key-select');
                if (select) { if (select.scrollIntoView) select.scrollIntoView({ block: 'nearest' }); select.focus(); }
            } }
    }
});

registerSource({
    type: TYPE,
    valueType: 'categorical',
    entity: 'cells',
    consumers: ['cell-plot'],
    axes: ['x', 'y', 'z', 'color'],
    // a large plot draws a table as colour, never as an axis, as it draws a grouping (the points of an axis are numbers)
    largeAxes: ['color'],
    largeAxesReason: 'A large plot draws a cell table as its color, not as an axis.',
    defaultSub: '',
    entities: () => [],
    keyEntries: () => [],
    subKeys: () => [],
    paletteLabel: 'Table colors',
    load: (setting, opts) => Promise.resolve().then(() => read(setting, opts)),
    // the same codes, in a large plot's form: typed arrays only (read() makes one Uint8Array of the cells shown)
    loadLarge: (setting, opts) => Promise.resolve().then(() => {
        const s = read(setting, opts);
        return { type: 'categorical', codes: s.codes, MISSING: s.MISSING, categories: s.categories, colours: s.colours, ids: s.ids,
            legendRank: s.legendRank, missingLabel: null };
    }),
    cost: ({ cells }) => ({ bytes: Math.max(0, Number(cells) || 0) }),
    titleOf: (setting) => `cell table ${tableTitleOf(setting)}`,
    placeholder: drawTablePlaceholder,
    releaseHost: (host) => { HOSTS.delete(host); },
    vocabulary: { result: 'table color' }
});
