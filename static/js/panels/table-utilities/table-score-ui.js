/**
 * The open Cell Table's side of its source columns (a gene score, or any provider with a table half): fill a column in place when its score
 * arrives, say what state it is in (header, cells, a notice over the table, the strip tag), hold
 * the rows while the filter reads a score that is not ready, and keep export honest.
 *
 * The table is built at once with the column in the state the score is in; nothing rebuilds it
 * when the score arrives. A change touches only the column: its cached sort and filter data are
 * dropped, the cells already built are rewritten, and one `draw(false)` re-sorts and re-filters
 * with the page position held, where the user is (sort order, page, search and scroll stay). Utils/score-column.js holds the
 * wording; panels/table-utilities/table-columns.js the handles.
 */
import { exchangeFilter } from '../../utils/search-builder.js';
import { actions } from '../../utils/source-actions.js';
import { painter } from '../../utils/host-binding.js';
import { standsAsWritten } from '../../utils/saved-names.js';
import { describeHeldRows, dropConditions, usedColumns, isScoreColumn } from '../../utils/score-column.js';
import { createWidths, nameTexts, widestTexts } from './table-widths.js';
import { getColumnKey } from '../../utils/column-key.js';
import { wait } from '../../utils/wait.js';
import { WAIT } from '../../utils/wait-words.js';
import { isAbort } from '../../utils/load-scope.js';
import { renderCoverageNotice } from '../../utils/panel-surface.js';
import { retype } from './table-definitions.js';
import { referencedKeys } from '../../utils/line-select.js';
import { tableHalfOf } from '../../utils/table-source.js';
import { getColumnDisplayName } from './column-read.js';
import { TableColumns } from './table-columns.js';
import { filterBarOf } from './table-filter-bar.js';
import { NO_TABLE } from './table-ui-make.js';

/** The class of a header whose column a new condition cannot name in this table (a loop: operator decision 15). */
const FILTER_OFF = 'az-filter-off';

/** SearchBuilder's `columns`: a selector of the header cells of the columns a new condition can name. */
export const FILTER_COLUMNS = `:not(.${FILTER_OFF})`;

/** Milliseconds a burst of progress frames waits before the notice is drawn again. */
const NOTICE_MS = 120;

/** Milliseconds without an edit after which the table is built again although the focus is still in a field of its filter. */
const PAUSE_MS = 5000;
/** Milliseconds after an edit in which the filter library may not have passed the typed text on (it waits 100). */
const PASSED_MS = 250;
const EDITING = 'Rows appear when you stop editing the filter.';

/** The tables' provider: its notices on the page's painter and its actions in the registry. */
const TABLE_PROVIDER = 'table-score';

/** container -> the table id whose score columns it states, while the table is bound */
const BOUND = new WeakMap();
/** container -> its DataTable, while the table is bound (Remove this filter rebuilds its conditions) */
const TABLES = new WeakMap();

// what a table container has to say: one entry per score column, as the column states it (the painter shows the
// worst of every provider's notices on the container, with its progress bar)
painter.register({
    id: TABLE_PROVIDER,
    entries(container) {
        const id = BOUND.get(container);
        if (!id) return [];
        return TableColumns.entries(id).map(entry => {
            const notice = TableColumns.noticeOf(entry);
            // the table is drawn: no box over its rows. The header, the column's card and menu and the bottom bar say it
            return { role: 'column', snap: entry.snap, rec: entry, notice: notice && { ...notice, noCard: true } };
        });
    }
});

function panelOf(id) {
    return window.PanelManager && window.PanelManager.getPanel ? window.PanelManager.getPanel(id) : null;
}

/** Retry of one column, or of all. Where the table's rows are of other cells than the page's, a value alone has no row: the cells change once more. */
export function retryColumns(id, entry = null) {
    if (!TableColumns.ofOtherCells(id)) return entry ? entry.handle.retry() : TableColumns.retry(id);
    panelOf(id)?.refreshTable().catch(() => {});
    return true;
}

function tellPanels(id, type) {
    const pm = window.PanelManager;
    if (pm && pm.notifyPanels) pm.notifyPanels('tableFiltered', { id, type }).catch(() => {});
}

/**
 * Show the states of a table's columns and keep them up to date. Called when a table is built and again after its rows were
 * replaced in place.
 * @param {Object} dataTable - DataTables API instance
 * @param {Object} settings - the panel's settings
 * @param {HTMLElement} container - the table container
 * @param {{rebuild?: function(): void, entityType?: string}} [how] - `rebuild`: builds the table again from the settings (a column the
 *   filter names arrived: the filter is built again with its values)
 */
export function bindColumns(dataTable, settings, container, { rebuild = null, entityType = 'cells' } = {}) {
    const id = settings.id;
    if (!id) return;
    const st = dataTable.settings()[0];
    // bound already (the rows were replaced in place): state the columns as they are now
    if (typeof st._azScoreSync === 'function') {
        st._azScoreSync();
        return;
    }
    const indexOf = (entry) => st.aoColumns.findIndex(c => c.mData === entry.key);
    let noticeTimer = null;
    let lastHold = '';
    let heldWords = '';           // what stands over the table while its rows are held
    let adjustTimer = null;
    let rebuildTimer = null;
    let owed = false;              // the values the filter waited for are there: the table is to be built again
    let turnedOver = false;           // the rows are not of the columns as they are now: held until the build that is owed
    let edited = false;            // something was typed or chosen in the filter
    const listening = [];          // how to take off the handlers on the table's own elements: they close over its settings
    const listen = (el, type, fn) => { el.addEventListener(type, fn, true); listening.push(() => el.removeEventListener(type, fn, true)); };

    // the header is its own scroll box: a browser scrolls it to a focused or revealed header (DataTables only has it follow the
    // rows), so the rows follow it too, or values stand under another column's name
    const head = container.querySelector('.dataTables_scrollHead');
    const body = container.querySelector('.dataTables_scrollBody');
    if (head && body) {
        listen(head, 'scroll', () => {
            const following = Math.min(body.scrollLeft, head.scrollWidth - head.clientWidth);       // the header following the rows
            if (Math.abs(head.scrollLeft - following) > 1) body.scrollLeft = head.scrollLeft;
        });
        // a sideways wheel moves the rows, and the header follows them: were the header to glide first, following the rows would stop it
        listen(head, 'wheel', (e) => {
            if (e.ctrlKey || Math.abs(e.deltaX) <= Math.abs(e.deltaY)) return;
            e.preventDefault();
            body.scrollLeft += e.deltaMode === 1 ? e.deltaX * 16 : e.deltaX;
        });
    }

    const adjust = () => {
        clearTimeout(adjustTimer);
        adjustTimer = setTimeout(() => {
            try { if (container.isConnected) dataTable.columns.adjust(); } catch { /* destroyed meanwhile */ }
        }, 40);
    };

    // one width per column, set once its values are in (table-widths.js): the first column's names, then each column's
    const setWidth = createWidths(dataTable, container);
    const fitNames = () => { if (setWidth(0, () => nameTexts(dataTable), 'name')) adjust(); };
    st._azFitNames = fitNames;          // names read for the page on screen arrive after the draw (table-data.js)

    /** The header cell: the name, then the state in brackets (none while the column is being read). */
    const decorate = (entry) => {
        const idx = indexOf(entry);
        if (idx < 0) return;
        let th;
        try { th = dataTable.column(idx).header(); } catch { return; }
        if (!th) return;
        const view = entry.reader.view;
        // the column's menu (table-view.js): after the name and its state, out of the tab order (Alt+Down on the header opens it); its sign is CSS, so a header's text is the name
        let more = th.querySelector('.az-col-more');
        if (!more) {
            more = Object.assign(document.createElement('button'), { type: 'button', className: 'az-col-more', tabIndex: -1 });
            more.setAttribute('aria-disabled', 'false');       // the header may be disabled for sorting; its menu is not (Retry is in it)
            th.appendChild(more);
        }
        more.setAttribute('aria-label', `${entry.title}${view.suffix ? `, ${view.suffix.replace(/[()]/g, '')}` : ''}: column menu`);
        let span = th.querySelector('.az-score-state');
        if (view.suffix) {
            if (!span) {
                span = document.createElement('span');
                span.className = 'az-score-state';
                th.insertBefore(span, more);
            }
            const text = ` ${view.suffix}`;
            span.title = view.state === 'failed' || view.state === 'refused' ? entry.snap?.message || '' : '';
            if (span.textContent !== text) {
                span.textContent = text;
                adjust();
            }
        } else if (span) {
            span.remove();
            adjust();
        }
        if ((entry.reader.vec || entry.reader.codes) && setWidth(idx, () => widestTexts(entry.reader), entry.reader.codes ? 'text' : 'number')) adjust();
        th.dataset.exportTitle = TableColumns.fullLabelOf(entry);
        th.classList.toggle('az-sort-off', !view.sortable);
        th.setAttribute('aria-disabled', view.sortable ? 'false' : 'true');
        th.setAttribute('aria-busy', view.kind === 'pending' ? 'true' : 'false');
        th.dataset.scoreState = view.state;
        if (!entry.guarded) {
            // a column with no values cannot be sorted: DataTables binds its click and key handlers
            // when the table is made, so the column stays orderable and the way in is closed here
            entry.guarded = true;
            const stop = (e) => {
                if (e.type === 'keypress' && e.which !== 13 && e.key !== 'Enter') return;
                if (!entry.reader.view.sortable) {
                    e.stopImmediatePropagation();
                    e.preventDefault();
                }
            };
            listen(th, 'click', stop);
            listen(th, 'keypress', stop);
        }
    };

    /**
     * The cached sort and filter data of the column, and the cells already built. Only this column's
     * slot of each row's caches is touched (the other columns' stay): the sort data is dropped, to
     * be read again if the table is sorted, and the filter text is written in place, so the draw
     * that follows does not read every column of every row again. A million rows is a loop of a
     * million small steps.
     */
    const invalidate = (entry) => {
        const idx = indexOf(entry);
        if (idx < 0) return;
        const rows = st.aoData;
        const reader = entry.reader;
        for (let r = 0; r < rows.length; r++) {
            const row = rows[r];
            const sortData = row._aSortData;
            if (sortData && sortData.length > idx) sortData[idx] = null;
            const filterData = row._aFilterData;
            if (filterData && filterData.length > idx) {
                filterData[idx] = String(reader.render('filter', r));
                row._sFilterRow = filterData.join('  ');
            }
            const cells = row.anCells;
            if (cells && cells[idx]) cells[idx].innerHTML = reader.render('display', r);
        }
        // a column of the dataset was typed empty: its type is looked at again, with the values
        if (entry.reader.view.hasValues) retype(dataTable, idx, entry, settings.searchBuilderConfig);
    };

    const config = () => ({ columns: settings.columns, searchBuilderConfig: settings.searchBuilderConfig, searchText: settings.searchText });
    const gate = () => TableColumns.gateOf(id, config(), { own: true });

    /** The columns the filter names that had no values when the table was built: they hold the rows until the table is built again. */
    const named = () => usedColumns(settings.columns, settings.searchBuilderConfig, getColumnKey, getColumnDisplayName);
    const waitedFor = new Set(named().filter((column) => { const e = TableColumns.entry(id, column); return e && !e.reader.view.hasValues; }).map(getColumnKey));
    const arrivedNamed = () => [...waitedFor].some((key) => {
        const e = TableColumns.entries(id).find((x) => x.key === key);
        return !!e && e.reader.view.hasValues;
    });

    // of those the filter names now: a grouping of this table whose condition was taken off waits for the table itself
    const stillRead = () => named().some((column) => { const e = waitedFor.has(getColumnKey(column)) && TableColumns.entry(id, column); return !!e && e.reader.view.kind === 'pending'; });

    /** The key of the rows on screen: kept after a draw, unless a column that filter waited for has arrived since (the rows are not its). */
    const keepKey = () => {
        if (!turnedOver && !arrivedNamed()) TableColumns.setShown(id, TableColumns.keyOf(id, config()));
    };

    /** The rows are held while the filter reads a column that cannot be read, or the table is built again for one that arrived. */
    const hold = () => {
        const g = gate();
        const wrapper = container.querySelector('.dataTables_wrapper');
        container.classList.toggle('az-score-held', !!g);
        let note = container.querySelector('.az-score-held-note');
        if (g) {
            const words = describeHeldRows(g);
            if (owed && edited && filterBarOf(id)?.editing()) words.text = EDITING;
            heldWords = `${words.headline} ${words.text}`;
            if (!note && wrapper) {
                note = document.createElement('div');
                note.className = 'az-score-held-note alert alert-secondary';
                note.setAttribute('role', 'status');
                const after = wrapper.querySelector('.az-sb-row');      // above the table
                if (after) after.after(note); else wrapper.appendChild(note);
            }
            if (note) {
                note.dataset.state = g.state;
                note.innerHTML = '';
                const strong = document.createElement('strong');
                strong.textContent = words.headline;
                note.append(strong, ' ', words.text);
            }
        } else if (note) {
            note.remove();
        }
        const key = g ? `${g.state}|${g.scoreState}|${g.title}|${g.state === 'refused' ? g.detail : ''}` : '';
        const moved = key !== lastHold;
        lastHold = key;
        return moved;
    };

    /** Export is off while any column cannot give its values, and while the rows are held. */
    const exportState = (gone = '') => {
        const button = document.getElementById(`export-csv-${id}`);
        if (!button) return;
        const held = gone ? null : gate();
        const note = gone || TableColumns.entries(id).find(e => !e.reader.view.exportable)?.reader.view.exportNote
            || (held?.state === 'refused' && held.detail) || (held && heldWords);
        button.disabled = !!note;
        if (note) button.title = note;
        else button.removeAttribute('title');
    };

    /** The table, said once for all its columns: "Updating… 3 of 14 columns", and the way to stop them (the badge in the bottom line). */
    const sayColumns = () => {
        const entries = TableColumns.entries(id).filter((e) => !isScoreColumn(e.column));
        const pending = entries.filter((e) => e.reader.view.kind === 'pending').length;
        wait(container, pending ? { text: WAIT.columns(pending), count: `${entries.length - pending} of ${entries.length} columns`,
            done: entries.length - pending, total: entries.length, cancel: () => { TableColumns.cancel(id); },
            also: [['Show columns', () => { const b = document.getElementById(`columns-btn-${id}`); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); }]] } : null, 'columns');
    };

    /** The merged coverage of the columns over the table: what is not in the dataset or could not be read, as the plot says it. */
    const sayCoverage = () => {
        const rows = st.aoData.length;
        renderCoverageNotice(container, TableColumns.coverageOf(id, settings.columns || [], rows, entityType), entityType);
    };

    /**
     * Keep out of the condition builder the columns a provider says cannot be filtered on in this table, unless a
     * condition names one already (a link): asked when the table is bound and again as a condition is about to be
     * made, so it follows a grouping's recipe and the table's references as they are then. A column still being read is left out too.
     */
    const markFilterable = () => {
        let keys = null;
        for (const entry of TableColumns.entries(id)) {
            const half = tableHalfOf(entry.column);
            const idx = indexOf(entry);
            if (idx < 0) continue;
            let th;
            try { th = dataTable.column(idx).header(); } catch { continue; }
            if (!th) continue;
            if (!keys) keys = new Set(named().map(getColumnKey));
            // a column of the dataset: out of the builder while it has no values, in once it has (unless a condition names it already)
            if (!half) th.classList.toggle(FILTER_OFF, !entry.reader.view.filterable && !keys.has(entry.key));
            else if (half.filterable) th.classList.toggle(FILTER_OFF, !half.filterable(entry.column, id) && !keys.has(entry.key));
        }
    };
    // before SearchBuilder's own handler makes the condition (and lists the columns it can name)
    // (the builder's own box: it is in the Filter pop-over while that is open)
    const builderBox = dataTable.searchBuilder?.container?.();
    listen(builderBox ? builderBox[0] || builderBox : container, 'click', (e) => {
        if (e.target && e.target.closest && e.target.closest('.dtsb-add')) markFilterable();
    });

    /** The worst notice among the columns (and any other provider's on the container): an overlay and a strip tag, never a resize. */
    BOUND.set(container, id);
    TABLES.set(container, dataTable);
    const paint = () => painter.paint(container);

    const schedulePaint = () => {
        if (noticeTimer) return;
        noticeTimer = setTimeout(() => {
            noticeTimer = null;
            if (container.isConnected) paint();
        }, NOTICE_MS);
    };

    /**
     * The table is built again from its settings, once, when every column the filter waited for has arrived. A field being
     * edited is not taken from under the user: the build waits until the focus leaves the fields, or for a pause.
     */
    const askRebuild = () => {
        if (!owed || !rebuild) return;
        clearTimeout(rebuildTimer);
        const editing = edited && !!filterBarOf(id)?.editing();
        rebuildTimer = setTimeout(() => {
            owed = false;
            filterBarOf(id)?.keepFocus();
            Promise.resolve(rebuild()).catch((error) => { if (!isAbort(error)) throw error; });      // a newer build of the table ends this one
        }, editing ? PAUSE_MS : edited ? PASSED_MS : 0);
        filterBarOf(id)?.note(editing ? EDITING : '');
        hold();
        exportState();
    };
    // the filter's fields are in its pop-over, which is outside the tile
    const inFilter = (e) => !!e.target.closest?.(`[data-popover="table-filter"][data-table="${CSS.escape(id)}"]`);
    listen(document, 'input', (e) => { if (inFilter(e)) { edited = true; askRebuild(); } });
    listen(document, 'focusin', askRebuild);
    listen(document, 'focusout', () => queueMicrotask(askRebuild));          // once the focus has arrived where it goes

    /** Whether the order or the set of the rows can depend on this column: it is sorted on, searched or in a condition. And the
     * first arrivals after a draw that left the conditions unrun (`_azHeld`: set by a draw, for the next one) draw to clear that. */
    const takesPart = (entry) => !!st._azHeld || !!dataTable.search() || dataTable.order().some(([i]) => i === indexOf(entry))
        || usedColumns(settings.columns, settings.searchBuilderConfig, getColumnKey, getColumnDisplayName).some((c) => getColumnKey(c) === entry.key);

    const sink = (entry, changed) => {
        if (!container.isConnected) return;
        if (changed) {
            decorate(entry);
            // other names or another kind: a condition can mean something else than what the table was built with
            const turned = entry.reader.view.hasValues && !standsAsWritten(dataTable.searchBuilder?.getDetails(), settings.searchBuilderConfig, TableColumns.namesOf(id, settings.columns));
            if (turned) { turnedOver = true; TableColumns.setShown(id, ''); }          // the rows are held until it is built again
            if (turned || (waitedFor.has(entry.key) && entry.reader.view.hasValues)) {
                // never filled in place: the filter was built over an empty column, and is built again with the values
                owed = !stillRead();
                hold();
                exportState();
                sayColumns();
                askRebuild();
                return;
            }
            invalidate(entry);           // its cells on the page are written, and what a sort or a search reads of it
            markFilterable();            // the builder lists it from now on
            st._azFilling = true;          // a column filling in is not the user's change of the filter (watchDerivedColumns)
            try {
                // the rows are sorted and filtered again (every one of them) only when the column takes part in either; else the
                // header is set to the cells and the rows stand as the filter's, as a draw would record them
                if (takesPart(entry)) dataTable.draw(false);       // false: where the user is; 'page' alone would draw the old order
                else { keepKey(); dataTable.columns.adjust(); }
            } catch { /* destroyed meanwhile */ } finally { st._azFilling = false; }
            hold();
            exportState();
            sayColumns();
            sayCoverage();
            // plots filtered by this table ask again: the rows they may use changed
            tellPanels(id, entityType);
            // the notice says the state the cells now show, in the same frame: a column filled while its notice still
            // says "Computing" for another NOTICE_MS (seconds on a busy page) is a contradiction on screen
            clearTimeout(noticeTimer);
            noticeTimer = null;
            paint();
            return;
        }
        // progress frames (the same state, a new fraction) are throttled
        schedulePaint();
    };

    TableColumns.setSink(id, sink);
    dataTable.on('destroy.dt', () => {
        for (const off of listening) off();
        TableColumns.clearSink(id, sink);
        clearTimeout(noticeTimer);
        clearTimeout(adjustTimer);
        clearTimeout(rebuildTimer);
        owed = false;                    // the focus that leaves with the table asks after this: a closed table is not built again
        wait(container, null, 'columns');
        const note = container.querySelector('.az-score-held-note');
        if (note) note.remove();
        container.classList.remove('az-score-held');
        exportState(NO_TABLE);
        BOUND.delete(container);
        TABLES.delete(container);
        painter.paint(container);
    });
    // a condition added or removed in the filter changes whether the rows are held
    st._azHoldAgain = () => { if (hold()) { exportState(); tellPanels(id, entityType); } };
    dataTable.on('draw.dt', () => {
        keepKey();
        st._azHoldAgain();
        if (arrivedNamed()) { owed = !stillRead(); askRebuild(); }       // the condition of the last column waited for was taken off
    });
    const syncAll = () => {
        fitNames();
        for (const entry of TableColumns.entries(id)) decorate(entry);
        markFilterable();
        keepKey();
        hold();
        exportState();
        sayColumns();
        paint();
        if (arrivedNamed()) { owed = !stillRead(); turnedOver = true; askRebuild(); }      // it came with the rows exchanged in place, and no sink was told of it
        dataTable.columns.adjust();      // the header menus just added take room: the widths are set for them at once, not a moment later
    };
    st._azScoreSync = syncAll;
    syncAll();
}

// ---------------------------------------------------------------------------
// the notice's actions, for the table container as a host (utils/source-actions.js)

function tableIdOf(host) {
    const m = host && typeof host.id === 'string' ? /^table-container-(.+)$/.exec(host.id) : null;
    return m ? m[1] : null;
}

/**
 * The tables' provider of the notice actions. Every dependency is given, so a Node test can hold every state of a host
 * against every action. A table has no other source to choose, so it has no "Choose another": it removes the column.
 * @param {Object} deps
 */
export function createTableActions({ tableIdOf: idOf, hasColumns, worstOf, compute, cancel, retry, panelOf: panel,
    openSource, filtersOn = () => false, unfilter = () => {} }) {
    const table = (host) => { const id = idOf(host); return id && hasColumns(id) ? id : null; };
    const all = (run) => ({ target: table, run: (id) => { run(id); } });
    const worst = (test) => (host) => { const w = table(host) && worstOf(host); return w && test(w, host) ? w : null; };
    return {
        id: TABLE_PROVIDER,
        owns: (host) => !!table(host),
        actions: {
            'score-compute': all(compute),
            'score-cancel': all(cancel),
            'score-retry': all(retry),
            'score-open': { target: worst((w) => !!panel(w.column.key)), run: (w, host) => { openSource(w.column.key, idOf(host), w.column); } },
            // the conditions on the column go, and the column stays (a loop through the filter ends: decision 18)
            'score-unfilter': { target: worst((w, host) => filtersOn(host, w)), run: (w, host) => { unfilter(host, w); } },
            // the group a column reads has changed: keep it as it is now (a provider that can says so)
            'group-keep': { target: worst((w) => { const half = tableHalfOf(w.column); return !!half && !!half.keep && !!w.snap && !!w.snap.raw && !!w.snap.raw.group && w.snap.raw.group.state === 'changed'; }),
                run: (w, host) => { const half = tableHalfOf(w.column); if (half.keep(w.column)) { const p = panel(idOf(host)); if (p && typeof p.refreshTable === 'function') p.refreshTable(); } } },
            'score-remove': { target: worst((w, host) => { const p = panel(idOf(host)); return !!p && typeof p.removeColumn === 'function'; }),
                run: (w, host) => { panel(idOf(host)).removeColumn(w.column); } }
        }
    };
}

const ACTION_DEPS = {
    tableIdOf,
    hasColumns: (id) => TableColumns.entries(id).length > 0,
    worstOf: (host) => { const shown = painter.shownOf(host); return shown && shown.provider === TABLE_PROVIDER ? shown.rec : null; },
    compute: (id) => TableColumns.compute(id),
    cancel: (id) => TableColumns.cancel(id),
    retry: (id) => retryColumns(id),
    panelOf,
    openSource: (key, hostId, column) => TableColumns.open(column, hostId),
    filtersOn: (host, entry) => { const dt = TABLES.get(host); return !!dt && referencedKeys(dt.searchBuilder.getDetails()).has(entry.key); },
    unfilter: (host, entry) => { const dt = TABLES.get(host); if (dt) exchangeFilter(dt, dropConditions(dt.searchBuilder.getDetails(), entry.key)); }
};
actions.register(createTableActions(ACTION_DEPS));

/**
 * What one column's header menu and card offer of its notice's actions, beside their own Retry, Compute, Stop and Remove:
 * no box lies over a drawn table, so these are reached from the column.
 * @param {?HTMLElement} host - the table container
 * @param {string} key - the column's
 * @returns {Array<{op: string, label: string, run: () => void}>}
 */
export function columnWays(host, key) {
    const id = host && tableIdOf(host);
    const entry = id ? TableColumns.entries(id).find((e) => e.key === key) : null;
    const notice = entry && TableColumns.noticeOf(entry);
    if (!notice) return [];
    const { actions: made } = createTableActions({ ...ACTION_DEPS, worstOf: () => entry });
    return notice.actions.filter(([name]) => ['score-open', 'score-unfilter', 'group-keep'].includes(name)).flatMap(([name, label]) => {
        const target = made[name].target(host);
        return target ? [{ op: name, label, run: () => made[name].run(target, host) }] : [];
    });
}
