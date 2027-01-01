/**
 * What the Cell Table and the Gene Table do with their columns once one is there: every edit goes through `commit` (the settings change,
 * one Undo step, then one rebuild of the table), a rebuild keeps where the user was (sort, page, scroll, selected rows), and a column's
 * header and its card in the Columns list share one menu (`itemsOf`, `run`).
 */
import { notify } from '../../utils/notify.js';
import { isAbort } from '../../utils/load-scope.js';
import { createPopover } from '../../ui/popover.js';
import { dropConditions, sameScoreColumn, isScoreColumn } from '../../utils/score-column.js';
import { referencedKeys, isDerived, isFormula } from '../../utils/line-select.js';
import { columnWays, retryColumns } from './table-score-ui.js';
import { followNames } from './table-formula-ui.js';
import { getColumnKey } from '../../utils/column-key.js';
import { exchangeFilter } from '../../utils/search-builder.js';
import { getColumnDisplayName } from './column-read.js';
import { escapeAttr } from './table-definitions.js';
import { TableColumns } from './table-columns.js';

/** An edit builds the table at once; edits that follow one within BURST_MS are gathered and built once, after the last. */
const BURST_MS = 250;
/** Long enough for the tick or the menu that made the edit to be painted before the build takes the page. */
const PAINT_MS = 30;

/**
 * The state of a column in words, and the one thing to do about it: `{text, op, fraction, failed}` (empty text while it is there).
 * @param {Object|null} entry - table-columns.js; null for a column the table has not been built with yet
 */
export function stateOf(entry) {
    if (!entry) return { text: 'reading…', op: 'stop' };
    const view = entry.reader.view;
    const snap = entry.snap || {};
    if (view.kind === 'ready') return { text: '', op: null };
    if (view.state === 'reading') return { text: 'reading…', op: 'stop' };
    const notice = TableColumns.noticeOf(entry);
    const actions = notice ? notice.actions.map(([a]) => a) : [];
    const has = (action) => actions.includes(action);
    if (view.state === 'absent') return { text: 'not in this dataset', op: 'remove' };
    if (view.state === 'deleted') return { text: notice && notice.headline ? `deleted: ${notice.headline}` : 'deleted', op: 'remove' };
    if (view.state === 'stopped' || view.state === 'cancelled') return { text: 'stopped', op: 'retry' };
    if (view.state === 'failed' || view.state === 'refused') return { text: 'failed', why: snap.message || (notice && notice.headline) || 'no values', op: has('score-retry') ? 'retry' : null, failed: true };
    if (has('score-compute')) return { text: `not computed${notice.text ? ` · ${notice.text}` : ''}`, op: 'compute' };
    if (view.kind === 'updating') return { text: 'updating…', op: has('score-cancel') ? 'stop' : null };
    if (view.kind === 'pending') {
        const fraction = snap.progress && snap.progress.total ? snap.progress.done / snap.progress.total : null;
        const count = snap.progress && snap.progress.total ? ` ${snap.progress.done} of ${snap.progress.total}` : '';
        return { text: `computing…${count}`, op: has('score-cancel') ? 'stop' : null, fraction };
    }
    return { text: notice ? notice.headline : view.suffix, op: has('score-retry') ? 'retry' : null };
}

const OPS = { stop: 'Stop', retry: 'Retry', compute: 'Compute', rename: 'Rename', edit: 'Edit formula\u2026', up: 'Move up', down: 'Move down', left: 'Move left', right: 'Move right', remove: 'Remove' };
const STEP = { up: -1, down: 1, left: -1, right: 1 };
export const OP_LABELS = Object.freeze(OPS);

/**
 * @param {Object} o
 * @param {string} o.id - the panel
 * @param {() => Object} o.settings
 * @param {() => ?HTMLElement} o.container - the table container
 * @param {() => ?Object} o.dataTable
 * @param {() => Promise<void>} o.rebuild - builds the table from the settings (the panel's refreshTable)
 * @param {() => ?Object} o.undo - the panel's Undo (ui/panel-undo.js)
 */
export function createTableView({ id, settings, container, dataTable, rebuild, undo }) {
    let timer = null;
    let lastEdit = -Infinity;
    let disposed = false;
    let menu = null;
    let renamer = null;               // fn(key): opens the name field of a column's card (columns-surface.js)
    let editor = null;                // fn(key): opens a column's formula in the Columns surface
    let focusKey = null;              // the header that keeps the focus over a rebuild
    const changes = new Set();        // fn(): the columns of the settings changed

    const columns = () => (Array.isArray(settings().columns) ? settings().columns : []);
    const keyOf = (column) => getColumnKey(column);
    const find = (key) => columns().find((c) => keyOf(c) === key) || null;
    const changed = () => { for (const fn of [...changes]) fn(); };

    /** Where the user is, in terms that survive a rebuild. */
    function viewOf(dt) {
        const st = dt.settings()[0];
        const body = dt.table().container().querySelector('.dataTables_scrollBody');
        return {
            order: dt.order().map(([i, dir]) => [st.aoColumns[i] && st.aoColumns[i].mData, dir]).filter(([key]) => key),
            start: dt.page.info().start,
            top: body ? body.scrollTop : 0,
            left: body ? body.scrollLeft : 0,
            selected: dt.rows({ selected: true }).data().toArray().map((row) => row._index)
        };
    }

    function giveViewBack(dt, was) {
        const st = dt.settings()[0];
        const order = was.order.map(([key, dir]) => [st.aoColumns.findIndex((c) => c.mData === key), dir]).filter(([i]) => i >= 0);
        const sorted = order.length > 0 && String(order) !== String(dt.order().map(([i, dir]) => [i, dir]));
        if (sorted) dt.order(order);
        const selected = new Set(was.selected);
        if (selected.size) dt.rows((i, row) => selected.has(row._index)).select();       // by name: a number is another cell's after a change of cells
        const { recordsDisplay, length } = dt.page.info();
        st._iDisplayStart = was.start < recordsDisplay ? was.start - (length > 0 ? was.start % length : 0) : 0;
        dt.draw(sorted ? false : 'page');       // built in this order: the rows are not filtered a second time
        if (focusKey !== null) headerOf(dt, focusKey)?.focus({ preventScroll: true });
        focusKey = null;
        const body = dt.table().container().querySelector('.dataTables_scrollBody');
        if (body) { body.scrollTop = was.top; body.scrollLeft = was.left; }
    }

    /** A condition the user is in the middle of writing is not taken from under them: the build waits until the focus leaves the builder. */
    const writing = () => {
        const box = container();
        const at = document.activeElement;
        const here = !!(box && at && (box.contains(at) || at.closest(`[data-popover="table-filter"][data-table="${CSS.escape(id)}"]`)));
        return here && !!at.closest('.dtsb-searchBuilder') && at.matches('input, select');
    };

    async function build() {
        timer = null;
        if (disposed) return;
        if (writing()) { timer = setTimeout(build, BURST_MS); return; }
        const before = dataTable();
        const was = before ? viewOf(before) : null;
        try {
            await rebuild();
        } catch (error) {
            if (!isAbort(error)) console.error(`Table ${id}: building it again failed:`, error);
            return;
        }
        const after = dataTable();
        if (!disposed && was && after && after !== before) giveViewBack(after, was);
        if (!timer) container()?.removeAttribute('data-az-pending');
        changed();
    }

    function ask(now) {
        container()?.setAttribute('data-az-pending', '');       // the table shown is not yet the one the settings describe
        clearTimeout(timer);
        const follows = performance.now() - lastEdit < BURST_MS;
        lastEdit = performance.now();
        timer = setTimeout(build, now ? 0 : follows ? BURST_MS : PAINT_MS);
    }

    /**
     * One edit of the columns: `change()` writes the settings, Undo gets one step named `label`, the table is built once for a burst
     * (at once when the edit changes the filter).
     */
    function commit(label, change, { now = false, build: rebuilds = true } = {}) {
        change();
        const steps = undo();
        if (steps) steps.observe(label);
        changed();
        if (rebuilds) ask(now);
    }

    function add(wanted) {
        const have = new Set(columns().map(keyOf));
        const fresh = wanted.filter((c) => !have.has(keyOf(c)));
        if (!fresh.length) return;
        commit(fresh.length === 1 ? `add ${getColumnDisplayName(fresh[0])}` : `add ${fresh.length} columns`,
            () => { settings().columns = [...columns(), ...fresh]; });
    }

    /** A column's definition changes under its key: the conditions on it stay, the table is built again. */
    function replace(column, next) {
        commit(`edit ${getColumnDisplayName(column)}`, () => { settings().columns = columns().map((c) => (c === column ? next : c)); }, { now: true });
    }

    /** The column goes, and with it the conditions on it, in the same step. */
    function remove(wanted) {
        const gone = columns().filter((c) => wanted.some((w) => keyOf(w) === keyOf(c) || (isScoreColumn(w) && sameScoreColumn(c, w))));
        if (!gone.length) return;
        const dt = dataTable();
        const keys = gone.map(keyOf);
        let details = dt && dt.searchBuilder ? dt.searchBuilder.getDetails() : null;
        const named = details ? keys.filter((key) => referencedKeys(details).has(key)) : [];
        const label = gone.length === 1 ? `remove ${getColumnDisplayName(gone[0])}` : `remove ${gone.length} columns`;
        commit(label, () => {
            settings().columns = columns().filter((c) => !gone.includes(c));
            if (named.length) {
                const count = (node) => (node.criteria ? node.criteria.reduce((n, c) => n + count(c), 0) : 1);
                const was = count(details);
                for (const key of named) details = dropConditions(details, key);
                exchangeFilter(dt, details);
                const dropped = was - (details && details.criteria ? count(details) : 0);
                notify(`Removed ${gone.map(getColumnDisplayName).join(', ')}`, `and ${dropped} ${dropped === 1 ? 'condition' : 'conditions'} on it. Undo brings them back.`, 'info');
            }
        }, { now: named.length > 0 });
    }

    function move(key, to) {
        const from = columns().findIndex((c) => keyOf(c) === key);
        if (from < 0 || to < 0 || to >= columns().length || to === from) return;
        commit(`move ${getColumnDisplayName(columns()[from])}`, () => {
            const next = [...columns()];
            next.splice(to, 0, ...next.splice(from, 1));
            settings().columns = next;
        });
    }

    const headerIndex = (dt, key) => dt.settings()[0].aoColumns.findIndex((c) => c.mData === key);
    const headerOf = (dt, key) => { const i = headerIndex(dt, key); return i < 0 ? null : dt.column(i).header(); };

    /** The header's words change where they stand: no rebuild, so the rows, the sort and the scroll are not touched. */
    function paintName(key, name) {
        const dt = dataTable();
        const i = dt ? headerIndex(dt, key) : -1;
        if (i < 0) return;
        const column = dt.settings()[0].aoColumns[i];
        column.sTitle = escapeAttr(name);
        column.searchBuilderTitle = name;
        const text = dt.column(i).header().firstChild;
        if (text && text.nodeType === Node.TEXT_NODE) text.nodeValue = name;
        // the builder lists the columns by name: it is made again with the new one
        const details = dt.searchBuilder ? dt.searchBuilder.getDetails() : null;
        if (details && details.criteria && details.criteria.length) {
            const named = (node) => (node.criteria ? { ...node, criteria: node.criteria.map(named) } : node.origData === key ? { ...node, data: name } : node);
            exchangeFilter(dt, named(details));
        }
        dt.columns.adjust();
    }

    /** The same columns under other names: one step, and the header's words change. */
    function retitle(label, now) {
        const was = columns();
        commit(label, () => {
            settings().columns = now;
            for (const [i, column] of now.entries()) {
                if (column === was[i]) continue;
                TableColumns.rename(id, column);
                paintName(keyOf(column), getColumnDisplayName(column));
            }
        }, { build: false });
    }

    /** The user's own name for a column; empty (or the source's own) gives the source's name back. */
    function rename(key, text) {
        const column = find(key);
        if (!column) return;
        const next = { ...column };
        delete next.name;
        const wanted = text.trim();
        if (wanted && wanted !== getColumnDisplayName(next)) next.name = wanted;
        if (next.name === column.name) return;
        const was = columns();
        retitle(`rename to ${getColumnDisplayName(next)}`, followNames(was, was.map((c) => (c === column ? next : c))));
    }

    /**
     * What a column's menu offers: what its state asks for, Rename, the two moves (up and down in the list, left and right on a
     * header), Remove.
     */
    function itemsOf(column, { list = false } = {}) {
        const { op, why } = stateOf(TableColumns.entry(id, column));
        const ways = waysOf(column).map(({ op: name, label }) => ({ op: name, label, disabled: false }));
        const at = columns().findIndex((c) => keyOf(c) === keyOf(column));
        const item = (name, disabled = false) => ({ op: name, label: OPS[name], disabled });
        return [...(why ? [{ op: 'why', label: why, note: true }] : []), ...(op && op !== 'remove' ? [item(op)] : []), ...ways, item('rename'), ...(isDerived(column) || isFormula(column) ? [item('edit')] : []),
            item(list ? 'up' : 'left', at <= 0), item(list ? 'down' : 'right', at >= columns().length - 1), item('remove')];
    }

    /** The ways out that only the column's notice knows (open its source, keep a changed group, take its conditions off). */
    const waysOf = (column) => columnWays(container(), keyOf(column));

    function run(op, column) {
        const entry = TableColumns.entry(id, column);
        if (op === 'remove') remove([column]);
        else if (op.includes('-')) waysOf(column).find((way) => way.op === op)?.run();
        else if (op === 'rename' || op === 'edit') {
            // the header's menu goes first and the click ends, or the list takes it for a click outside
            if (menu) menu.destroy();
            menu = null;
            setTimeout(() => { if (!disposed) (op === 'edit' ? editor : renamer)(keyOf(column)); }, 0);
        }
        else if (op in STEP) move(keyOf(column), columns().findIndex((c) => keyOf(c) === keyOf(column)) + STEP[op]);
        else if (op === 'stop') TableColumns.stop(id, column);
        else if (entry && op === 'retry') retryColumns(id, entry);
        else if (entry && op === 'compute') entry.handle.compute();
        changed();
    }

    /** The menu of a header's button. */
    function openMenu(button, key) {
        const column = find(key);
        if (!column) return;
        if (menu) menu.destroy();
        menu = createPopover({
            anchor: button, name: 'column-menu', title: `${getColumnDisplayName(column)}: column menu`, menu: true, trigger: 'manual',
            render: (body) => {
                for (const { op, label, disabled, note } of itemsOf(column)) {
                    if (note) { body.appendChild(Object.assign(document.createElement('div'), { className: 'az-card__why', textContent: label })); continue; }
                    const item = body.appendChild(document.createElement('button'));
                    Object.assign(item, { type: 'button', className: 'az-card__op', textContent: label, disabled });
                    item.setAttribute('role', 'menuitem');
                    item.dataset.op = op;
                    item.addEventListener('click', () => run(op, column));
                }
            }
        });
        menu.open();
    }

    // The header's ⋯ sits in a cell DataTables sorts by on a click or Enter: what happens on it is taken on the way down, so it never sorts.
    const headerButton = (e) => e.target && e.target.closest && e.target.closest('.az-col-more');
    const keyOfHeader = (th) => {
        const dt = dataTable();
        if (!dt || !th) return null;
        const i = dt.column(th).index();
        return i === undefined ? null : dt.settings()[0].aoColumns[i].mData;
    };
    const onHeader = (e) => {
        const button = headerButton(e);
        if (e.type === 'keydown') {
            const th = e.target.closest && e.target.closest('th');
            if (th && th.querySelector('.az-col-more') && e.altKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
                e.preventDefault();          // Alt+Left is the browser's Back
                e.stopPropagation();
                const key = keyOfHeader(th);
                const at = columns().findIndex((c) => keyOf(c) === key);
                focusKey = key;
                move(key, at + (e.key === 'ArrowLeft' ? -1 : 1));
                return;
            }
            if (!th || !th.querySelector('.az-col-more') || !((e.altKey && e.key === 'ArrowDown') || e.key === 'ContextMenu')) {
                if (button) e.stopPropagation();
                return;
            }
            e.preventDefault();
            e.stopPropagation();
            openMenu(th.querySelector('.az-col-more'), keyOfHeader(th));
            return;
        }
        if (!button) return;
        e.stopPropagation();
        if (e.type === 'click') openMenu(button, keyOfHeader(button.closest('th')));
    };
    const EVENTS = ['click', 'keydown', 'keypress'];
    let listening = null;
    let carried = null;               // where the user was in a table that is built again

    return {
        commit, add, remove, replace, move, rename, retitle, itemsOf, run,
        onEdit(fn) { editor = fn; },
        /** The list's name field is where Rename is written, wherever it was asked for. */
        onRename(fn) { renamer = fn; },
        columns,
        /** `fn()` after every change of the columns. Returns the way to stop. */
        on(fn) { changes.add(fn); return () => changes.delete(fn); },
        /** The next build keeps the order and the place; its rows can be other cells, so none is selected (as where rows are put in place). */
        carry() { if (dataTable()) carried = { ...viewOf(dataTable()), selected: [] }; },
        /** Called after each build of the table: the header buttons listen, and the count and lists are painted again. */
        built() {
            const box = container();
            if (box && listening !== box) {
                listening = box;
                for (const type of EVENTS) box.addEventListener(type, onHeader, true);
            }
            const was = carried;
            carried = null;
            if (was && dataTable()) giveViewBack(dataTable(), was);
            changed();
        },
        dispose() {
            disposed = true;
            clearTimeout(timer);
            if (listening) for (const type of EVENTS) listening.removeEventListener(type, onHeader, true);
            listening = null;
            changes.clear();
            if (menu) menu.destroy();
        }
    };
}
