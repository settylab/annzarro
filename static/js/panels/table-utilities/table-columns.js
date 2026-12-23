/**
 * The columns of a table: one entry per (table, column), shared by the open table (which draws them and fills them in place,
 * table-score-ui.js) and by the table resolver (which needs the columns a CLOSED table's filter reads before it can build that
 * filter, table-background.js). A column is a source of the dataset (obs, obsm, obsp, layer, var, varm, varp), a derived one (the
 * line tool), or a provider's with a table half (a gene score, a group statistic, utils/table-source.js). Each is read by itself: the
 * table is drawn at once and the column fills in when it is there. A provider's values live in its own store as a Float32Array;
 * a column of the dataset is read here (one request, four at a time), as a Float64Array or as codes over its texts; this module holds
 * a reference to the series, never a copy.
 *
 * What a table's render functions read is a `reader`: `{vec, view, render(type, row)}`. DataTables
 * keeps a row as an object with one property per column, which is what makes a 1M-row table
 * heavy; a score column does not add a property to a million rows. Its column has no value in
 * the row object at all, and its render function reads `vec[row]` (the row index DataTables
 * hands every render function), so the table holds exactly one Float32Array per score and the
 * per-row cost is DataTables' own caches for the column when it is sorted or filtered.
 */
import { DataManager } from '../../data-manager.js';
import { NO_VALUE_CELL } from '../../utils/search-builder.js';
import { getColumnKey } from '../../utils/column-key.js';
import { usersOf } from '../../utils/panel-references.js';
import { everythingSeen } from '../../utils/host-binding.js';
import { tableHalfOf, rowsOf } from '../../utils/table-source.js';
import { isScoreColumn, columnView, describeColumn, usedColumns, rowsKey, filterGate, seriesOf, sameScoreColumn, subOf } from '../../utils/score-column.js';
import { Coverage } from '../../utils/coverage.js';
import { abortError, wasCancelled } from '../../utils/load-scope.js';
import { COLUMN_HALF } from './column-half.js';
import { getColumnDisplayName } from './column-read.js';
import { FORMULA_HALF } from './column-formula.js';
import { isFormula } from '../../utils/line-select.js';

/** tableId -> Map(columnKey -> entry) */
const TABLES = new Map();
/** tableId -> 'cells' | 'genes': what the table's rows are */
const ROWS = new Map();
/** tableId -> the key (utils/score-column.js rowsKey) of the rows the open table shows */
const SHOWN = new Map();

/** The table half of a column: its provider's, or the one for a column of the dataset. */
const halfOf = (column) => tableHalfOf(column) || (isFormula(column) ? FORMULA_HALF : COLUMN_HALF);
/** tableId -> fn(entry, changed): the open table's way to fill a column in place */
const SINKS = new Map();
/** fn(tableId, entry, changed): the resolver's way to hear of a score changing */
const LISTENERS = new Set();

const tileOf = (id) => document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`);

/** Whether a table's tile is in view: a score is computed for a table nobody can see only when nothing else is waiting. */
export function tileOnScreen(id) {
    if (typeof document === 'undefined') return false;
    const tile = tileOf(id);
    if (!tile) return false;
    const r = tile.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0
        && r.top < window.innerHeight && r.left < window.innerWidth;
}

/** The panels computed from `id`, at any distance. */
function dependantsOf(id, found = new Set()) {
    for (const { panelId } of usersOf(id)) if (!found.has(panelId)) { found.add(panelId); dependantsOf(panelId, found); }
    return found;
}

/**
 * Whether a score of an open table is wanted now. One its filter reads decides which rows the table has, so it is wanted for every
 * plot on screen that depends on the table, wherever the table itself is scrolled to, and always in a headless export.
 */
function isWanted(entry) {
    return tileOnScreen(entry.tableId) || (!!entry.filters && (everythingSeen() || [...dependantsOf(entry.tableId)].some(tileOnScreen)));
}

/** tableId -> {observer, tile, tries, timer}: what tells the scores of a table that its tile came on screen. */
const WATCHED = new Map();

/**
 * A score a table shows is computed only for a table on screen (`visible`), which is asked when the job is pumped:
 * nothing started it when the table later came into view (scrolled to, a panel above it closed, the tile resized),
 * so its column said "Computing" for good. One observer per table tile pokes the scores' stores when it comes or goes.
 */
function watchTile(tableId) {
    if (WATCHED.has(tableId) || typeof IntersectionObserver === 'undefined') return;
    const watch = { observer: null, tile: null, tries: 0, timer: null };
    WATCHED.set(tableId, watch);
    const attach = () => {
        watch.timer = null;
        if (WATCHED.get(tableId) !== watch) return;
        const tile = tileOf(tableId);
        if (!tile) {
            // the tile is not built yet (the panel is still being made): look again a few times
            if (++watch.tries < 40) watch.timer = setTimeout(attach, 250);
            return;
        }
        watch.tile = tile;
        watch.observer = new IntersectionObserver(() => {
            const map = TABLES.get(tableId);
            if (!map) return;
            for (const entry of map.values()) {
                const half = halfOf(entry.column);
                if (half.visibilityChanged) half.visibilityChanged();
            }
        });
        watch.observer.observe(tile);
        watchDependants(tableId);
    };
    attach();
}

/** A plot that waits for the table may come on screen before the table does: its tile is watched too, and the score is started then. */
function watchDependants(tableId) {
    const watch = WATCHED.get(tableId);
    if (!watch || !watch.observer) return;                 // asked again once the table's own tile is there
    for (const id of dependantsOf(tableId)) {
        const tile = tileOf(id);
        if (tile) watch.observer.observe(tile);
    }
}

function unwatchTile(tableId) {
    const watch = WATCHED.get(tableId);
    if (!watch) return;
    WATCHED.delete(tableId);
    if (watch.timer) clearTimeout(watch.timer);
    if (watch.observer) watch.observer.disconnect();
}

/** A label as the text of a cell. */
function escapeText(text) {
    return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** The text of a number in a cell, as the other numeric columns show it. */
export function displayNumber(v) {
    return v.toFixed(4).replace(/\.?0+$/, '');
}

/** What a table is of: 'cells' or 'genes' (what the page said for a table of the dataset's columns, else what its provider says). */
const rowsFor = (tableId, column) => (tableHalfOf(column) ? rowsOf(column) : ROWS.get(tableId) || 'cells');

/** How many rows a column is one value of now: the cells of a cell table, or the genes of a gene table. */
function rowsShown(tableId, column) {
    const rows = rowsFor(tableId, column) === 'genes' ? DataManager.getGenes() : DataManager.getCells();
    return rows ? Number(rows.length) || 0 : 0;
}

function makeReader() {
    const reader = {
        vec: null,
        exact: false,           // the values are the dataset's own numbers (a column of the dataset), not a float32 shown at the precision it has
        codes: null,
        categories: null,
        MISSING: null,
        rank: null,
        missing: null,
        view: columnView(null),
        /** Hold the series the rows are shown from (or none). */
        hold(series, snap) {
            reader.exact = !!(snap && snap.exact);
            reader.vec = series && series.kind === 'numerical' ? series.held : null;
            reader.codes = series && series.kind === 'categorical' ? series.held : null;
            reader.categories = reader.codes ? snap.categories : null;
            reader.MISSING = reader.codes ? snap.MISSING : null;
            reader.rank = reader.codes && Array.isArray(snap.rank) ? snap.rank : null;
            // what a row of no category says, when its provider names it ('Not in any group'); "no value" otherwise
            reader.missing = reader.codes && typeof snap.missingLabel === 'string' ? snap.missingLabel : null;
        },
        /**
         * One cell. DataTables asks for it by type: 'display' (HTML), 'sort' (a number, or for a category the text of its
         * place in the order), and 'filter', 'export' and the rest (a number at the precision a float32 has, or the
         * category's label).
         * @param {string} type
         * @param {number} i - the row, as DataTables numbers it (the position in the rows it was given)
         */
        render(type, i) {
            const series = reader.codes || reader.vec;
            if (!series || !(i < series.length)) {
                const why = reader.view.why ? ` title="${escapeText(reader.view.why)}"` : '';
                return type === 'display' ? `<span class="text-muted az-score-wait"${why}>${escapeText(reader.view.cell || '')}</span>` : '';
            }
            if (reader.codes) {
                const code = reader.codes[i];
                if (code === reader.MISSING || reader.categories[code] === undefined) {
                    if (type === 'display') return reader.missing === null ? NO_VALUE_CELL : `<span class="text-muted">${escapeText(reader.missing)}</span>`;
                    // a named missing row is found by its name, and sorts after every category
                    if (reader.missing === null) return '';
                    return type === 'sort' ? (reader.rank ? '~' : `\uffff${reader.missing}`) : reader.missing;
                }
                if (type === 'display') return escapeText(reader.categories[code]);
                if (type === 'sort' && reader.rank) return String(reader.rank[code]).padStart(8, '0');
                return reader.categories[code];
            }
            const v = reader.vec[i];
            if (v !== v) return type === 'display' ? NO_VALUE_CELL : '';
            if (type === 'display') return displayNumber(v);
            if (type === 'sort') return v;
            return reader.exact ? v : Number(v.toPrecision(7));
        }
    };
    return reader;
}

/** `used` with the columns of the table that its formulas read, at any depth. */
function withOperands(columns, used) {
    const out = [...used];
    for (let i = 0; i < out.length; i++) {
        for (const ref of (isFormula(out[i]) ? out[i].formula.of : [])) {
            const operand = ref.col && columns.find((c) => getColumnKey(c) === ref.col);
            if (operand && !out.includes(operand)) out.push(operand);
        }
    }
    return out;
}

const fullNameOf = (entry) => entry.column.name || halfOf(entry.column).fullLabel(entry.column);

function update(entry, snap, silent = false) {
    // the cells of the table are changing: the new values wait for the rows that go with them (adopt)
    if (entry.deferred && !silent) {
        entry.waiting = snap;
        for (const fn of [...LISTENERS]) {
            try { fn(entry.tableId, entry, false); } catch (error) { console.error('Table column listener:', error); }
        }
        return;
    }
    const previous = entry.reader.codes || entry.reader.vec;
    entry.snap = snap;
    entry.title = entry.column.name || halfOf(entry.column).label(entry.column);
    // sources.read() already states a score of another length as failed (or asks again): the values
    // here are the rows' own. A last look, in case the cells changed between that read and now.
    const series = seriesOf(snap);
    const fits = !!series && series.length === rowsShown(entry.tableId, entry.column);
    entry.reader.hold(fits ? series : null, snap);
    entry.reader.view = columnView(fits || !series ? snap
        : { ...snap, state: 'failed', values: null, codes: null, message: 'the score is for other cells' }, entry.title);
    // the export's reason names Retry where the column's card has it
    const view = entry.reader.view;
    if (view.kind === 'none' && entry.handle && TableColumns.noticeOf(entry)?.actions.some(([a]) => a === 'score-retry')) {
        view.exportNote = view.exportNote.replace(': remove the column', ': retry it, or remove the column');
    }
    // the full label is the header's export name: a renamed grouping changes it, and nothing else of the column
    const sig = [snap && snap.state, fits ? 1 : 0, entry.title, fullNameOf(entry)].join('|');
    const changed = sig !== entry.sig || previous !== (entry.reader.codes || entry.reader.vec);
    entry.sig = sig;
    if (silent) return;
    const sink = SINKS.get(entry.tableId);
    if (sink) {
        try { sink(entry, changed); } catch (error) { console.error('Table score sink:', error); }
    }
    for (const fn of [...LISTENERS]) {
        try { fn(entry.tableId, entry, changed); } catch (error) { console.error('Table score listener:', error); }
    }
}

function tableMap(tableId) {
    let map = TABLES.get(tableId);
    if (!map) {
        map = new Map();
        TABLES.set(tableId, map);
    }
    return map;
}

/**
 * The entry for one score column of a table, made (and its score asked for) when it is not
 * there yet.
 * @param {string} tableId
 * @param {Object} column - `{type, key, column, label}` of a provider with a table half
 * @param {() => boolean} [visible]
 * @param {{building?: boolean}} [how] - `building`: the rows are being made from what is read here
 */
function ensure(tableId, column, visible = null, { building = false } = {}) {
    const key = getColumnKey(column);
    const map = tableMap(tableId);
    let entry = map.get(key);
    if (entry && ((isScoreColumn(column) && !sameScoreColumn(entry.column, column))
        || JSON.stringify(entry.column.formula) !== JSON.stringify(column.formula))) {
        release(tableId, key);
        entry = null;
    }
    if (!entry) {
        entry = { tableId, key, column, sub: isScoreColumn(column) ? subOf(column) : '', handle: null, snap: null, title: '', sig: '',
            reader: makeReader(), filters: false, visible: null, deferred: false, waiting: null };
        entry.visible = visible || (() => isWanted(entry));
        entry.handle = halfOf(column).watch(column, { host: tableId, rows: () => ROWS.get(tableId) || 'cells', visible: () => entry.visible(), onChange: (snap) => update(entry, snap),
            peer: (other) => TABLES.get(tableId)?.get(other) || null, onPeers: (fn) => TableColumns.on((table, e) => { if (table === tableId) fn(e); }) });
        map.set(key, entry);
        if (!visible && isScoreColumn(column)) watchTile(tableId);
        update(entry, entry.handle.read(), true);
    } else if (entry.deferred) {
        return entry;           // its cells are being changed: the values it shows stay until adopt
    } else {
        entry.column = column;
        if (visible && entry.visible !== visible) {
            entry.visible = visible;
            const half = halfOf(column);
            if (half.visibilityChanged) half.visibilityChanged();
        }
        // the cells may have changed since the table last built its rows: read where the score stands now. New values are not taken here
        // from under an open table: it filters by them when it is told of them (its sink), and until then its rows are not theirs
        const snap = entry.handle.read();
        const series = seriesOf(snap);
        if (building || !SINKS.has(tableId) || !series || series.held === (entry.reader.codes || entry.reader.vec)) update(entry, snap, true);
    }
    return entry;
}

function release(tableId, key) {
    const map = TABLES.get(tableId);
    const entry = map && map.get(key);
    if (!entry) return;
    entry.handle.release();
    map.delete(key);
    if (!map.size) { TABLES.delete(tableId); unwatchTile(tableId); }
}

export const TableColumns = {
    /** What the table's rows are ('cells' or 'genes'): said before its columns are asked for. */
    use(tableId, rows) {
        ROWS.set(tableId, rows);
    },

    /** 'cells' or 'genes', as `use` said, or null. */
    rowsOf(tableId) {
        return ROWS.get(tableId) || null;
    },

    /** The reader a table's column renders from (made, and the column asked for, when needed). */
    readerOf(tableId, column) {
        return ensure(tableId, column, null, { building: true }).reader;
    },

    entry(tableId, column) {
        const map = TABLES.get(tableId);
        return (map && map.get(getColumnKey(column))) || null;
    },

    /** The entries of a table, in no particular order. */
    entries(tableId) {
        const map = TABLES.get(tableId);
        return map ? [...map.values()] : [];
    },

    /** Keep only the entries for these columns; the others stop wanting their values. */
    prune(tableId, columns) {
        const keep = new Set((columns || []).map(getColumnKey));
        const map = TABLES.get(tableId);
        if (!map) return;
        for (const key of [...map.keys()]) if (!keep.has(key)) release(tableId, key);
        for (const entry of this.entries(tableId)) if (entry.handle.refresh) entry.handle.refresh();       // a formula whose operand went
    },

    /** The table is gone (or closed and frozen): none of its columns is wanted. */
    release(tableId) {
        const map = TABLES.get(tableId);
        if (map) for (const key of [...map.keys()]) release(tableId, key);
        SINKS.delete(tableId);
        ROWS.delete(tableId);
        SHOWN.delete(tableId);
    },

    /** The open table fills its columns in place through this. */
    setSink(tableId, fn) {
        if (fn) SINKS.set(tableId, fn); else SINKS.delete(tableId);
    },
    clearSink(tableId, fn) {
        if (SINKS.get(tableId) === fn) SINKS.delete(tableId);
    },

    /** `fn(tableId, entry, changed)` on every change of any table's column. Returns the way to stop. */
    on(fn) {
        LISTENERS.add(fn);
        return () => LISTENERS.delete(fn);
    },

    /** The key of the rows the open table shows now (utils/score-column.js rowsKey), or null for a table with none. */
    setShown(tableId, key) {
        if (key === null) SHOWN.delete(tableId); else SHOWN.set(tableId, key);
    },

    /** The key the settings and the entries give now. */
    keyOf(tableId, config) {
        const columns = config.columns || [];
        return rowsKey(config, columns, (column) => { const entry = this.entry(tableId, column); return !!entry && entry.reader.view.hasValues; }, getColumnKey, getColumnDisplayName);
    },

    /**
     * Asks for these columns and waits until each has ended its read: it has values, or it says why not.
     * @param {string} tableId
     * @param {Object[]} columns
     * @param {string} rows - 'cells' or 'genes'
     * @param {AbortSignal} [signal]
     */
    settle(tableId, columns, rows, signal = null) {
        ROWS.set(tableId, rows);
        const entries = columns.filter((column) => !isScoreColumn(column)).map((column) => ensure(tableId, column, null, { building: true }));
        // a provider's column is not waited for: the filter's gate does that, and its values come with its own store
        const pending = (e) => (e.deferred ? e.waiting === null : e.reader.view.kind === 'pending');
        return new Promise((resolve, reject) => {
            let off = () => {};
            const check = () => {
                if (signal && signal.aborted) { off(); reject(abortError()); return; }
                if (entries.some(pending)) return;
                off();
                resolve();
            };
            off = this.on((id) => { if (id === tableId) check(); });
            if (signal) signal.addEventListener('abort', check, { once: true });
            check();
        });
    },

    /**
     * The cells of the table changed: every column asks again, and what each shows now stays until `adopt` (the rows keep their
     * values while the new ones are read; `settle` says when they are there).
     */
    refill(tableId, columns, rows) {
        ROWS.set(tableId, rows);
        for (const column of columns) {
            if (isScoreColumn(column)) continue;
            const entry = ensure(tableId, column, null, { building: true });
            entry.deferred = true;
            entry.waiting = null;
            if (entry.handle.reread) entry.handle.reread();
        }
    },

    /** The new values of a `refill` take the place of the old (silent: the caller redraws the rows). */
    adopt(tableId) {
        for (const entry of this.entries(tableId)) {
            if (!entry.deferred) continue;
            entry.deferred = false;
            update(entry, entry.waiting || entry.handle.read(), true);
            entry.waiting = null;
        }
    },

    /** The cells changed: every column asks again, and the rows keep what they show until the new values are there, then take them. */
    async swap(tableId, columns, rows, signal) {
        this.refill(tableId, columns, rows);
        try {
            await this.settle(tableId, columns, rows, signal);
        } catch (error) {
            if (wasCancelled(signal)) this.undefer(tableId);          // a newer change has its own refill: only the user's Cancel ends this one
            throw error;
        }
        this.adopt(tableId);
    },

    /** A `refill` that ended without `adopt` (cancelled): the columns go back to what they showed, and stop asking. */
    undefer(tableId) {
        for (const entry of this.entries(tableId)) {
            if (!entry.deferred) continue;
            entry.deferred = false;
            entry.waiting = null;
            if (entry.handle.halt) entry.handle.halt();
        }
    },

    /** Stop one column's read; it stays as it is, stopped, with Retry. */
    stop(tableId, column) {
        const entry = this.entry(tableId, column);
        return !!entry && entry.handle.cancel();
    },

    /** The coverage of the table's columns together: what each says of its values, a column still being read counted as whole. */
    coverageOf(tableId, columns, rows, unit) {
        const list = columns.map((column) => {
            const entry = this.entry(tableId, column);
            const snap = entry && entry.snap;
            return snap && snap.coverage ? snap.coverage : Coverage.complete(rows, unit);
        });
        return Coverage.merge(list.length ? list : [Coverage.complete(rows, unit)], unit);
    },

    /**
     * What stands between a table's filter and its rows, or null: the worst state of the columns the filter has a condition on
     * (with search text also the columns being read), or the rows on screen not being what the columns now give
     * (utils/score-column.js filterGate, rowsKey).
     * @param {string} tableId
     * @param {{columns?: Object[], searchBuilderConfig?: Object, searchText?: string}} config
     * @param {{visible?: () => boolean}} [opts] - for a closed table: who needs the columns
     */
    gateOf(tableId, config, { visible = null } = {}) {
        if (!config) return null;
        const columns = config.columns || [];
        let used = usedColumns(columns, config.searchBuilderConfig, getColumnKey, getColumnDisplayName);
        // a closed table: its build reads the columns of the dataset itself, only a provider's score is waited for
        used = withOperands(columns, used);          // a formula the filter reads is as ready as what it reads
        if (visible) used = used.filter((column) => tableHalfOf(column));
        if (config.searchText && !visible) {
            // the search spans every shown column that has values: one still being read holds the rows (one at rest without values adds no text)
            const named = new Set(used.map(getColumnKey));
            for (const column of columns) {
                const entry = this.entry(tableId, column);
                if (entry && entry.reader.view.kind === 'pending' && !named.has(getColumnKey(column))) used = [...used, column];
            }
        }
        for (const entry of this.entries(tableId)) entry.filters = entry.filters && used.some((column) => getColumnKey(column) === entry.key);
        const items = used.map((column) => {
            const entry = ensure(tableId, column, visible);
            const half = halfOf(column);
            if (!entry.filters) {
                entry.filters = true;             // it may be wanted from here on: its store looks again
                if (half.visibilityChanged) half.visibilityChanged();
            }
            return { title: entry.title, view: entry.reader.view, snap: entry.snap,
                describe: half.describe ? (snap) => half.describe(snap, { sharers: 1 }) : undefined };
        });
        const gate = filterGate(items);
        if (gate && !visible) watchDependants(tableId);
        if (gate || visible || !SHOWN.has(tableId)) return gate;
        // the columns are as the filter needs them, but the rows were made when they were not: held until the table is built again
        if (SHOWN.get(tableId) === this.keyOf(tableId, config)) return null;
        const arrived = used.length ? used[used.length - 1] : null;
        const entry = arrived && this.entry(tableId, arrived);
        return { state: 'waiting', reason: 'score', title: entry ? entry.title : 'the filter', scoreState: 'reading', detail: '', columns: used.length,
            words: { the: 'the column', none: 'no values', ready: 'the column is read' } };
    },

    /** `gateOf` for a panel's settings (its columns, its filter and its search text). */
    gateFor(tableId, settings, opts = {}) {
        return this.gateOf(tableId, { columns: settings.columns, searchBuilderConfig: settings.searchBuilderConfig, searchText: settings.searchText }, opts);
    },

    /** The commands of the notices, for every column of a table. */
    compute(tableId) { return this.entries(tableId).some(e => e.handle.compute()); },
    retry(tableId) { return this.entries(tableId).map(e => e.handle.retry()).some(Boolean); },
    cancel(tableId) { return this.entries(tableId).map(e => e.handle.cancel()).some(Boolean); },

    /** The notice of a column, from its provider (the score's own words when it has none): null when it has nothing to say. */
    noticeOf(entry) {
        const half = halfOf(entry.column);
        const snap = { ...entry.snap, source: entry.snap && entry.snap.title, title: entry.title };
        const sharers = entry.handle.sharers();
        return half.describe ? half.describe(snap, { sharers }) : describeColumn(snap, { sharers });
    },

    /** A column's name in an export's header. */
    fullLabelOf(entry) { return fullNameOf(entry); },

    /** The same column under another name: its values and request stay, what shows the name is told. */
    rename(tableId, column) {
        const entry = this.entry(tableId, column);
        if (!entry) return;
        entry.column = column;
        if (entry.snap) update(entry, entry.snap);
    },

    /** Open the entity a column reads beside its table, when its provider can. */
    open(column, hostId) {
        const half = tableHalfOf(column);
        return half && half.open ? half.open(column, hostId) : null;
    },

    /** The handle count, for tests. */
    get tables() { return TABLES.size; }
};
