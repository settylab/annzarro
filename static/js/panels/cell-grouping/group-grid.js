/**
 * The group grid of a Cell Grouping (UX 2.5, GRP-6, GRP-18): a row per group with its colour, name, cells and share,
 * the small mark; a cross-table for two factors; the reasons cells are in
 * no group; the CSV. It is a `role="grid"` that draws only the rows in view, so 2,000 groups cost what 20 do
 * (utils/virtual-grid.js).
 *
 * What is drawn comes from panels/cell-grouping/group-rows.js (pure); this file holds the DOM and the requests.
 * The panel mounts it: `PARTS.groups.mount(host, ctx)` (panels/cell-grouping.js).
 */
import { DataManager } from '../../data-manager.js';
import { makeDom } from '../gene-set-utilities/dom.js';
import { createVirtualGrid, columnRange } from '../../utils/virtual-grid.js';
import { groupSources, sourceTitleOf } from '../../utils/group-host.js';
import { codesRefusal, cellGroupType } from '../../utils/cell-group-source.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { inlineRename } from '../../ui/inline-rename.js';
import { createPopover } from '../../ui/popover.js';
import { linkKb, LIST_NOTICE_KEYS } from '../../utils/link-size.js';
import { setOrder, setManual, clearAnchors, reverseOrder, moveInOrder, dropGroup, dropMissing, unsavedParts, freezeGroup, setGroupOff, showOnly, turnAllOn, keyText } from '../../utils/grouping-order.js';
import { createAddGroup } from './add-group.js';
import { createBulkMenu } from './bulk-actions.js';
import { NO_COLOUR } from '../../utils/grouping-colours.js';
import { cellExportEntry } from './cell-export.js';
import { refuseFile } from '../../utils/load-scope.js';
import { paintFoot as paintFootOf } from './group-foot.js';
import { ringPieEntry } from './ring-pie-link.js';
import { PanelManager } from '../../panel-manager.js';
import { sourceName } from '../../utils/cell-grouping.js';
import { toHex, withGroupColor, withGroupLabel } from './colours.js';
import { noGroupReasons } from './status.js';
import { smallOf } from './settings.js';
import { orderedRows, missingRows, rowDecor, eyeState, moveTarget, dropSlot, shareText, filterRows, reasonRows, crossTable, crossColumnWidth, listColumns, listCsv, crossCsv } from './group-rows.js';

const fmt = (n) => Number(n).toLocaleString('en-US');
const ROW_HEIGHT = 28;
/** The cross-table's first column, in px; each further column is as wide as its longest name needs (crossColumnWidth). */
const LABEL_WIDTH = 160;
/** The list's columns: name, cells, share. */
const LIST_COLUMNS = 'minmax(9rem, 1fr) 4.5rem 4rem';
const SMALL_TITLE = 'Under 10 cells: statistics are unreliable';
const O = VOCABULARY.order;
/** The classes a row's decor sets (`rowDecor`); a class not named here is the grid's own. */
const ROW_CLASSES = ['cgg-row--empty', 'cgg-row--off', 'cgg-row--dragging', 'cgg-row--moved'];

/**
 * Hand a text to the user as a file.
 * @param {string} name
 * @param {string|string[]} text - the text, or its parts
 */
function download(name, text) {
    const url = URL.createObjectURL(new Blob(Array.isArray(text) ? text : [text], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    link.hidden = true;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * @param {HTMLElement} host - `.cgrp-groups`
 * @param {{panelId: string, read: () => ?Object, recipe: () => Object, shown: () => ?Object, noGroup?: () => boolean}} ctx
 * @returns {{update: () => void, destroy: () => void}}
 */
function mount(host, ctx) {
    const D = makeDom(document);
    const { el } = D;

    let view = 'list';                  // the user's choice: list or cross
    let search = '';
    let grid = null;                    // the virtual grid and the view it draws
    let gridView = null;
    let model = null;                   // what the reply and the recipe say, made once per reply and recipe
    let alive = true;

    // ---------------------------------------------------------------------------------- the bar and the frame

    const title = el('span', { class: 'cgg__title', id: `cgg-count-${ctx.panelId}`, aria: { live: 'polite' } });
    const searchBox = el('input', { type: 'search', class: 'form-control form-control-sm cgg__search', placeholder: 'Search groups',
        aria: { label: 'Search groups', describedby: `cgg-count-${ctx.panelId}` }, autocomplete: 'off', spellcheck: 'false' });
    const viewButtons = {
        list: el('button', { type: 'button', class: 'btn btn-sm cgg__viewbtn', role: 'radio', data: { view: 'list' } }, 'List'),
        cross: el('button', { type: 'button', class: 'btn btn-sm cgg__viewbtn', role: 'radio', data: { view: 'cross' } }, 'Cross-table')
    };
    const viewGroup = el('div', { class: 'cgg__view', role: 'radiogroup', aria: { label: 'Show the groups as' } }, viewButtons.list, viewButtons.cross);
    const exportButton = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgg__export',
        title: 'Download the groups as CSV' }, 'Export CSV');
    const cellsExport = cellExportEntry({
        id: ctx.panelId, words: VOCABULARY.cellExport, download,
        deps: { cells: () => (DataManager.getCells() || []).length, names: () => DataManager.allCellNames(), sources: groupSources().sources,
            refusal: (id) => codesRefusal(id, ctx.panelId), panelId: ctx.panelId, host }
    });
    const ringPie = ringPieEntry({ el, panelId: ctx.panelId, deps: {
        panels: () => PanelManager.getActivePanels().map((p) => ({ id: p.getId(), type: p.getType(), config: p.getConfig() })),
        reveal: (id) => PanelManager.revealPanel(id), open: (config) => PanelManager.createPanelNextTo('cell-count', ctx.panelId, config) } });
    const busyLabel = el('span', { class: 'cgg__busy', role: 'status', hidden: true, text: 'Updating…' });
    // the one indicator of the grouping's order (UX 2.1): its text is the state, its menu holds the sorts
    const orderButton = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgg__order', data: { state: 'default' } });
    // Add group makes a custom group with 0 cells; All groups ▾ holds every action on all groups, and asks in the line under the bar
    const addButton = el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary cgg__add', title: O.add.buttonTitle, hidden: true }, O.add.button);
    const allButton = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgg__all', title: O.bulk.buttonTitle, hidden: true }, `${O.bulk.button} ${O.caret}`);
    const confirmLine = el('div', { class: 'cgg__confirm', hidden: true });
    const bar = el('div', { class: 'cgg__bar' }, title, busyLabel, searchBox, orderButton, addButton, allButton, viewGroup, exportButton, cellsExport.button, cellsExport.note, ringPie.button, confirmLine);
    const gridHost = el('div', { class: 'cgg__gridhost' });
    const foot = el('div', { class: 'cgg__foot', hidden: true });
    const footnote = el('div', { class: 'cgg__footnote', hidden: true });
    const root = el('div', { class: 'cgg', hidden: true }, bar, gridHost, foot, footnote);
    host.appendChild(root);

    searchBox.addEventListener('input', () => {
        search = searchBox.value;
        if (model) update();
    });
    for (const [name, button] of Object.entries(viewButtons)) {
        button.addEventListener('click', () => { if (!button.disabled) setView(name); });
    }
    viewGroup.addEventListener('keydown', (e) => {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
        const to = view === 'list' ? 'cross' : 'list';
        if (viewButtons[to].disabled) return;
        e.preventDefault();
        setView(to);
        viewButtons[to].focus();
    });
    exportButton.addEventListener('click', exportCsv);

    function setView(next) {
        if (view === next) return;
        view = next;
        update();
    }

    // ---------------------------------------------------------------------------------- the model

    /** The rows, names, colours and cross-table of the reply shown; made again only when the reply or the recipe is another. */
    function makeModel(recipe) {
        const s = ctx.shown();
        if (!s) return null;
        const reply = s.reply;
        const names = groupSources().sources.namesOf(ctx.panelId, reply);
        // the colours the recipe has now (a colour change asks for nothing), the same in every panel that draws the groups
        const got = groupSources().sources.coloursOf(ctx.panelId, reply);
        const colors = got.groups;
        // the rows are in the grouping's display order, the groups with 0 cells among them; names, colours and codes stay
        // indexed by the reply
        const ord = groupSources().sources.orderOf(ctx.panelId, reply);
        const rows = orderedRows({ reply, names, colors, small: smallOf(s.made), generated: got.generated, ord, grey: NO_COLOUR });
        // the parts of each group still automatic (name, color, position): what Freeze would save
        for (const r of rows) r.unsaved = r.collected ? [] : unsavedParts(ord.all[r.position], ord);
        const levelName = (j, id) => {
            const k = s.index.indexOf(j);
            const live = k >= 0 ? recipe.partitionings[k] : null;
            return (live && live.labels && live.labels[id]) || (s.defaults[j] && s.defaults[j].get(id)) || id;
        };
        const cross = crossTable({ reply, levelName, levelOrder: ord.levels });
        const factor = (i) => (s.made.partitionings[i] ? sourceName(s.made.partitionings[i].source, sourceTitleOf) : '');
        const reasons = () => reasonRows(noGroupReasons(s.made, reply, factor));
                return { recipe, reply, rows, cross, factor, reasons, total: rows.filter((r) => !r.empty && !r.off).length, reasonList: null, generated: got.generated, namesRef: names, coloursRef: got, ord, orderRef: ord };
    }

    // ---------------------------------------------------------------------------------- the list

    let head = null;
    let headCells = null;

    /** The list's header: the group's own columns. */
    function buildHeader() {
        D.clear(head);
        headCells = {
            name: el('div', { class: 'cgg-headcell', role: 'columnheader' }, 'Name'),
            cells: el('div', { class: 'cgg-headcell cgg-num cgg-cells cgg-narrow-hide', role: 'columnheader' }, 'Cells')
        };
        head.append(headCells.name, headCells.cells,
            el('div', { class: 'cgg-headcell cgg-num cgg-narrow-hide', role: 'columnheader' }, 'Share'));
        grid.element.style.setProperty('--cgg-cols', LIST_COLUMNS);
        grid.element.setAttribute('aria-colcount', '3');
        paintSortMarks();
    }

    /** Under a rule the sorted column's header says so (UX 2.5): `aria-sort` and a small arrow, which carries no meaning alone. */
    function paintSortMarks() {
        if (!headCells || !model || !model.ord) return;
        const { state, reverse } = model.ord.status;
        const mark = (cell, label, direction) => {
            for (const m of cell.querySelectorAll('.cgg-sortmark')) m.remove();
            cell.textContent = label;
            if (direction) {
                cell.setAttribute('aria-sort', direction);
                cell.append(el('span', { class: 'cgg-sortmark', aria: { hidden: 'true' } }, direction === 'descending' ? '\u25BC' : '\u25B2'));
            } else {
                cell.removeAttribute('aria-sort');
            }
        };
        mark(headCells.name, 'Name', state === 'name' ? (reverse ? 'descending' : 'ascending') : '');
        mark(headCells.cells, 'Cells', state === 'size' ? (reverse ? 'ascending' : 'descending') : '');
    }

    /** The row menu buttons made so far: destroyed with the grid. */
    let rowPops = [];

    function listParts(row) {
        // a click on the swatch opens the browser's color picker: the group's own color, one undo step. It is not a tab stop
        // (the grid keeps its one, the row): Enter or Space on a focused row opens it (openPicker)
        const input = el('input', { type: 'color', class: 'cgg-swatch-input', tabindex: '-1' });
        const swatch = el('span', { class: 'cgg-swatch' }, input);
        const name = el('span', { class: 'cgg-name' });
        // the grip is the pointer's way to move a group; the keyboard and the row menu are the others
        const grip = el('span', { class: 'cgg-grip', aria: { hidden: 'true' } });
        const origin = el('span', { class: 'cgg-origin', hidden: true });
        // the eye: turns the group off and on (group-eye-toggle-082.md); a real button but, like its neighbours, not a tab stop
        const eyeIcon = el('i', { class: 'fas fa-eye', aria: { hidden: 'true' } });
        const eye = el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-rowbtn cgg-eye', tabindex: '-1', draggable: 'false', hidden: true }, eyeIcon);
        // ✎ and Reset: shown on hover and focus, never tab stops (the row is the grid's one): F2 on a row renames it. Their glyphs are
        // CSS content, so a cell's text stays the group's name
        const renameBtn = el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-rowbtn cgg-rename', tabindex: '-1' });
        const resetBtn = el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-rowbtn cgg-reset', tabindex: '-1', hidden: true });
        const moreBtn = el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-rowbtn cgg-more', tabindex: '-1' });
        const first = el('div', { class: 'cgg-cell cgg-cell--name', role: 'gridcell' }, grip, swatch, name, origin, eye, renameBtn, resetBtn, moreBtn);
        const cells = el('div', { class: 'cgg-cell cgg-num cgg-cells cgg-narrow-hide', role: 'gridcell' });
        const share = el('div', { class: 'cgg-cell cgg-num cgg-share cgg-narrow-hide', role: 'gridcell' });
        row.append(first, cells, share);
        const rowOf = () => shownRows[Number(row.dataset.shownIndex)];
        let chosen = null;
        const pop = createPopover({ anchor: moreBtn, name: 'group-row', title: O.row.more(''), menu: true,
            render: (body) => { chosen = null; renderRowMenu(body, rowOf(), row, (act) => { chosen = act; }); },
            // the action runs once the menu has closed and given the focus back, so an editor it opens keeps the focus
            onClose: (reason) => { const act = chosen; chosen = null; if (reason === 'select' && act) act(); } });
        rowPops.push(pop);
        input.addEventListener('change', () => pickColor(row, input.value));
        row.addEventListener('keydown', (e) => {
            if (e.target !== row) return;
            if (e.altKey && !e.ctrlKey && !e.metaKey) {
                const how = { ArrowUp: 'up', ArrowDown: 'down', Home: 'top', End: 'bottom' }[e.key];
                const r = rowOf();
                if (how && r && r.key && r.key.length && !r.collected && gridView === 'list') { e.preventDefault(); keyMove(r, how); }
                return;
            }
            if ((e.key === 'F10' && e.shiftKey) || e.key === 'ContextMenu') {
                if (gridView === 'list') { e.preventDefault(); pop.open(); }
                return;
            }
            if ((e.key === 'e' || e.key === 'E') && !e.ctrlKey && !e.metaKey && !e.altKey) {
                const r = rowOf();
                // E turns the group off or on; Shift+E shows only this group (or, on the one that is on, shows all)
                if (r && gridView === 'list' && !dragging && eyeState(r)) { e.preventDefault(); e.stopPropagation(); if (e.shiftKey) useOnly(r, 'row'); else useEye(r, 'row'); }
                return;
            }
            if (e.key === 'F2' && !e.ctrlKey && !e.metaKey) {
                const r = rowOf();
                if (r && r.generated) { e.preventDefault(); startRename(r); }
                return;
            }
            if ((e.key !== 'Enter' && e.key !== ' ') || e.ctrlKey || e.metaKey) return;
            if (openPicker(row)) e.preventDefault();
        });
        name.addEventListener('dblclick', () => { const r = rowOf(); if (r && r.generated) startRename(r); });
        eye.addEventListener('click', (e) => { const r = rowOf(); if (r) { if (e.altKey) useOnly(r, 'eye'); else useEye(r, 'eye'); } });
        renameBtn.addEventListener('click', () => { const r = rowOf(); if (r && r.generated) startRename(r); });
        resetBtn.addEventListener('click', () => { const r = rowOf(); if (r && r.generated) resetGroup(r); });
        grip.addEventListener('dragstart', (e) => {
            const r = rowOf();
            if (!r || search.trim() || r.collected || !r.key || !r.key.length) { e.preventDefault(); return; }
            dragging = { keyText: r.keyText, key: r.key, name: r.name };
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', r.name);
            // the ghost starts exactly over its row and the pointer keeps its place in it
            const rr = row.getBoundingClientRect();
            e.dataTransfer.setDragImage(row, e.clientX - rr.left, e.clientY - rr.top);
            document.addEventListener('dragenter', onDragOver, true);
            document.addEventListener('dragover', onDragOver, true);
            document.addEventListener('drop', onDrop, true);
            row.classList.add('cgg-row--dragging');
        });
        grip.addEventListener('dragend', () => endDrag());
        return { first, swatch, input, name, cells, share, pill: null, renameBtn, resetBtn, moreBtn, grip, origin, eye, eyeIcon, pop };
    }

    const parts = new WeakMap();

    /** The name a group's entry is saved under: the entry it has (it keeps the name it was made with), else its generated name. */
    const entryName = (r) => (r.entry ? r.entry.name : r.generated);

    /** The user chose a color for the group of a row: it is the group's override. */
    function pickColor(row, css) {
        const r = shownRows[Number(row.dataset.shownIndex)];
        if (r) setGroupColor(r, css);
    }

    /** One group's own color, one undo step; keyed by the group's generated name (decision 38), so it holds while a group of that name exists. */
    function setGroupColor(r, css) {
        if (!r || !r.key || typeof r.generated !== 'string' || typeof ctx.set !== 'function') return;
        ctx.set({ groupOverrides: withGroupColor(ctx.recipe(), entryName(r), css, r.key) }, `color group ${r.name}`);
    }

    /** Open the color picker of a row's group from the keyboard; false when the row's group takes no color (a reason). */
    function openPicker(row) {
        const p = parts.get(row);
        if (!p || p.swatch.hidden || p.input.disabled) return false;
        if (typeof p.input.showPicker === 'function') {
            try { p.input.showPicker(); return true; } catch { /* not allowed here: a click opens it */ }
        }
        p.input.click();
        return true;
    }

    function buildListRow(row) {
        row.classList.add('cgg-row');
        parts.set(row, listParts(row));
    }

    /** The rows now shown: the groups matching the search, or the reasons. */
    let shownRows = [];

    function fillListRow(row, i) {
        const p = parts.get(row);
        const r = shownRows[i];
        const reasons = gridView === 'reasons';
        row.classList.toggle('cgg-row--reason', reasons);
        p.name.textContent = r.name;
        p.name.title = r.name;
        row.dataset.shownIndex = String(i);
        const editing = !reasons && !!renaming && r.generated === renaming.name;
        placeEditor(p, r, editing);
        const moving = !reasons && !!positioning && r.keyText === positioning.keyText;
        placePositionEditor(p, r, moving);
        const open = editing || moving;
        const fixed = reasons || !!r.collected;
        const custom = !reasons && r.origin !== 'derived' && !!r.origin;
        p.renameBtn.hidden = reasons || !r.generated || open;
        p.renameBtn.setAttribute('aria-label', `Rename ${r.name}`);
        p.renameBtn.title = `Rename ${r.name} (F2)`;
        p.resetBtn.hidden = !custom || open;
        p.resetBtn.dataset.kind = r.empty ? 'drop' : 'reset';
        p.resetBtn.setAttribute('aria-label', r.empty ? `Drop ${r.name}` : `Reset the name and color of ${r.name}`);
        p.resetBtn.title = r.empty ? O.row.dropTitle : O.row.resetTitle;
        p.moreBtn.hidden = reasons || open;
        p.moreBtn.setAttribute('aria-label', O.row.more(r.name));
        p.moreBtn.setAttribute('aria-haspopup', 'menu');
        // the grip: the pointer's way to move; not for the collected small group, off while the search filters the list
        const searching = !!search.trim();
        p.grip.hidden = fixed || open;
        p.grip.draggable = !searching;
        p.grip.classList.toggle('is-disabled', searching);
        if (searching) p.grip.setAttribute('aria-disabled', 'true'); else p.grip.removeAttribute('aria-disabled');
        p.grip.title = searching ? O.row.gripSearch : O.row.grip;
        const decor = reasons ? null : rowDecor(r, { total: model.rows.length, shown: shareText, dragging: dragging && dragging.keyText, moved });
        for (const name of ROW_CLASSES) row.classList.toggle(name, !!decor && !!decor.classes[name]);
        // the mark after the name: ● custom, nothing for automatic
        const mark = decor ? decor.mark : null;
        D.clear(p.origin);
        p.origin.hidden = !mark || open;
        if (mark) {
            p.origin.setAttribute('role', 'img');
            p.origin.setAttribute('aria-label', O.row.markCustom);
            p.origin.dataset.saved = mark.saved;
        }
        // the eye: the state of the group's switch, one function for the button, the menu item and the E key
        const eyeS = reasons ? null : eyeState(r);
        p.eye.hidden = !eyeS || open;
        if (eyeS) {
            p.eyeIcon.className = `fas fa-${eyeS.icon}`;
            p.eye.setAttribute('aria-pressed', eyeS.pressed ? 'true' : 'false');
            p.eye.setAttribute('aria-label', O.off.eye.label(r.name));
            if (eyeS.enabled) p.eye.removeAttribute('aria-disabled'); else p.eye.setAttribute('aria-disabled', 'true');
            p.eye.title = eyeTitle(r, eyeS);
        }
        p.swatch.style.backgroundColor = r.color || 'transparent';
        p.swatch.hidden = !r.color || open;
        const input = p.input;
        input.setAttribute('aria-label', `Color of ${r.name}`);
        input.title = `Set the color of ${r.name}`;
        input.value = toHex(r.color);
        input.disabled = reasons || !r.key;
        // the row says its keys: Enter or Space opens its group's color picker; the grouping's order moves it
        if (reasons || input.disabled || !r.color) row.removeAttribute('aria-keyshortcuts');
        else row.setAttribute('aria-keyshortcuts', fixed ? 'Enter Space F2 E Shift+F10' : 'Enter Space F2 E Alt+ArrowUp Alt+ArrowDown Alt+Home Alt+End Shift+F10');
        if (p.pill) p.pill.hidden = open;
        if (r.small && !p.pill) {
            p.pill = el('span', { class: 'cgg-small', title: SMALL_TITLE }, 'small');
            p.first.append(' ', p.pill);
        } else if (!r.small && p.pill) {
            p.pill.previousSibling.remove();
            p.pill.remove();
            p.pill = null;
        }
        p.cells.textContent = r.n === null ? '' : fmt(r.n);
        p.share.textContent = r.share === null ? (r.empty ? '\u2014' : '') : shareText(r.share);
        if (decor) row.title = decor.title;
    }

    // ---------------------------------------------------------------------------------- moving a group (UX 2.3)

    let dragging = null;                // {keyText, key, name} while a grip is dragged
    let moved = null;                   // keyText of the row just moved, tinted for a moment
    let movedTimer = 0;
    let positioning = null;             // {keyText, name, fresh}: the "Move to position" editor
    let posEditor = null;
    let dropline = null;
    let lastScroll = 0;

    /** What the order was before a first move turned it into a list, in the words of the message. */
    function wasOf(state) {
        if (state === 'reversed') return O.say.was.reverse;
        return O.say.was[state] || O.say.was.default;
    }

    /**
     * Move a group: one step of the grouping's recipe, a message with its place, the row tinted and kept in view and in focus.
     * @param {Object} r - the row
     * @param {'up'|'down'|'top'|'bottom'|number} how
     */
    function moveGroup(r, how) {
        // a move made before the list heard the last one is made on top of it: the model is brought to the recipe as it is now
        if (model && model.recipe !== ctx.recipe()) update();
        if (r && model) r = model.rows.find((x) => x.keyText === r.keyText) || r;
        if (!model || !model.ord || typeof ctx.set !== 'function') return false;
        const t = moveTarget(model.ord.all, r.key, how);
        const out = t ? moveInOrder(model.recipe, model.ord, r.key, t.before) : null;
        if (!out) return false;
        // every place is in use: nothing changes (no step, no repaint), the message says what frees one, the row keeps the focus
        if (out.refused) {
            if (typeof ctx.say === 'function') ctx.say(O.say.moveCap(r.name, out.cap, out.held));
            const at = shownRows.findIndex((x) => x.keyText === r.keyText);
            if (at >= 0 && grid) { grid.refresh(); grid.focusRow(at); }
            return false;
        }
        const state = model.ord.status.state;
        const before = (model.ord.order.anchors || []).length;
        // under a rule the move starts a manual order, and says what the order was and what went (group-order-anchors-082.md 2)
        const said = out.from === 'manual' ? O.say.moved(r.name, t.to, t.of)
            : O.say.movedManual(r.name, t.to, t.of, wasOf(state)) + (out.dropped ? ` ${O.say.droppedPlaces(out.dropped)}` : '');
        moved = r.keyText;
        clearTimeout(movedTimer);
        movedTimer = setTimeout(() => { moved = null; if (alive && grid) grid.refresh(); }, 1200);
        ctx.set(out.patch, O.undo.move(r.name), { said });
        // the list is drawn again: the moved row keeps the focus, wherever it landed
        const at = shownRows.findIndex((x) => x.keyText === r.keyText);
        if (at >= 0 && grid) grid.focusRow(at);
        const anchors = out.patch.order && out.patch.order.anchors ? out.patch.order.anchors : [];
        if (anchors.length > LIST_NOTICE_KEYS && before <= LIST_NOTICE_KEYS && typeof ctx.amend === 'function') {
            linkKb(anchors).then((kb) => { if (alive) ctx.amend(said, O.say.listSize(anchors.length, kb)); });
        }
        return true;
    }

    /** A step from the keyboard: not while the search holds text, since a place among filtered rows has no clear meaning. */
    function keyMove(r, how) {
        if (search.trim()) {
            if (typeof ctx.say === 'function') ctx.say(O.say.clearSearch);
            return;
        }
        moveGroup(r, how);
    }

    /**
     * The items of a row's menu as descriptors, in order: `{id, label, key, enabled, title, run}` or `{sep: true}`. The menu draws
     * this list and nothing else, so an item a later release adds (a per-group switch) is one more descriptor here.
     */
    function rowMenuItems(r, rowEl) {
        if (!r || !model || !model.ord) return [];
        const searching = !!search.trim();
        const out = [];
        const add = (id, label, key, { enabled = true, title = '', run }) => out.push({ id, label, key, enabled, title, run });
        const sep = () => out.push({ sep: true });
        if (!r.collected) {
            const stuck = (how) => !moveTarget(model.ord.all, r.key, how);
            add('up', O.row.up, O.row.keys.up, { enabled: !(searching || stuck('up')), title: searching ? O.row.gripSearch : '', run: () => moveGroup(r, 'up') });
            add('down', O.row.down, O.row.keys.down, { enabled: !(searching || stuck('down')), title: searching ? O.row.gripSearch : '', run: () => moveGroup(r, 'down') });
            add('top', O.row.top, O.row.keys.top, { enabled: !stuck('top'), run: () => moveGroup(r, 'top') });
            add('bottom', O.row.bottom, O.row.keys.bottom, { enabled: !stuck('bottom'), run: () => moveGroup(r, 'bottom') });
            add('position', O.row.position, '', { run: () => startPosition(r) });
            sep();
        }
        add('rename', O.row.rename, O.row.keys.rename, { enabled: !!r.generated, run: () => startRename(r) });
        add('color', O.row.color, O.row.keys.color, { enabled: !!r.color, run: () => { if (rowEl.isConnected) openPicker(rowEl); } });
        // turn the group off or on: a display fact in its entry, no request; Freeze makes an automatic group custom; Reset (cells) and Drop (0 cells) take what is saved away
        const saved = r.origin !== 'derived';
        // every row but the collected small group is offered Freeze; it is enabled while a part (name, color, position) is still automatic
        const canFreeze = !r.collected;
        const freezeOff = !(r.unsaved && r.unsaved.length);
        sep();
        const eyeS = eyeState(r);
        add('off', r.off ? O.off.turnOn : O.off.turnOff, O.row.keys.off, {
            enabled: !!eyeS && eyeS.enabled,
            title: eyeS && eyeS.kind === 'collected' ? O.off.collectedTitle : (eyeS && eyeS.kind === 'inherited' ? O.off.offIn(eyeS.by) : (r.off ? O.off.turnOnTitle : O.off.turnOffTitle)),
            run: () => useEye(r, 'menu') });
        const onlyOn = isOnlyOn(r);
        add('only', onlyOn ? O.off.only.itemAll : O.off.only.item, O.row.keys.only, {
            enabled: !!eyeS && eyeS.enabled,
            title: eyeS && eyeS.kind === 'collected' ? O.off.collectedTitle : (eyeS && eyeS.kind === 'inherited' ? O.off.offIn(eyeS.by) : (onlyOn ? O.off.only.titleAll : O.off.only.title)),
            run: () => useOnly(r, 'menu') });
        if (canFreeze) add('freeze', O.freeze.item, '', { enabled: !freezeOff, title: freezeOff ? O.freeze.done : O.freeze.itemTitle, run: () => freezeRow(r) });
        if (saved) add(r.empty ? 'drop' : 'reset', r.empty ? O.freeze.drop : O.freeze.reset, '', { title: r.empty ? O.row.dropTitle : O.row.resetTitle, run: () => resetGroup(r) });
        return out;
    }

    /** Draw the descriptors of `rowMenuItems`; `pick(fn)` hands the chosen action to run once the menu has closed. */
    function renderRowMenu(body, r, rowEl, pick) {
        for (const d of rowMenuItems(r, rowEl)) {
            if (d.sep) { body.append(el('div', { class: 'az-menu-sep', role: 'presentation' })); continue; }
            const b = el('button', { type: 'button', role: 'menuitem', class: 'cgg-row-item', data: { item: d.id }, title: d.title || undefined,
                aria: d.enabled ? {} : { disabled: 'true' } }, el('span', { class: 'cgg-order-item__text' }, d.label), d.key ? el('span', { class: 'az-menu-sub' }, d.key) : null);
            b.addEventListener('click', () => { if (d.enabled) pick(d.run); });
            body.append(b);
        }
    }

    /** The title of an eye: the action it does, or why it does nothing. */
    function eyeTitle(r, st) {
        if (st.kind === 'collected') return O.off.collectedTitle;
        if (st.kind === 'inherited') return O.off.offIn(st.by);
        return st.kind === 'on' ? O.off.eye.titleOn(r.name) : O.off.eye.titleOff(r.name);
    }

    /**
     * The eye, the E key and the menu item (group-eye-toggle-082.md 5): toggle an enabled one, or say why a disabled one cannot.
     * `from` is 'eye' (the button), 'row' (E) or 'menu'.
     */
    function useEye(r, from) {
        const st = eyeState(r);
        if (!st) return;
        if (!st.enabled) {
            if (typeof ctx.say === 'function') ctx.say(st.kind === 'collected' ? O.off.collectedTitle : O.off.offIn(st.by));
            return;
        }
        toggleOff(r, st.next, from);
    }

    /** Turn a group off or on: one undo step, a message with its cells, no request (it is a display fact). */
    function toggleOff(r, off, from = 'menu') {
        if (!model || !model.ord || typeof ctx.set !== 'function') return;
        const out = setGroupOff(model.recipe, model.ord, r.key, off);
        if (!out) return;
        const said = off ? (r.n === 0 ? O.off.said.offEmpty(r.name) : O.off.said.off(r.name, r.n))
            : ((r.offBy || []).length ? O.off.said.onStill(r.name, r.offBy) : O.off.said.on(r.name));
        ctx.set(out.patch, off ? O.off.undo.off(r.name) : O.off.undo.on(r.name), { said: said + modeSaid(out) });
        keepFocus(r, from);
    }

    /** What a click that changed the stored list says about where a new group starts, and what it dropped to keep to the limit. */
    function modeSaid(out) {
        let text = '';
        if (out.flipped === 'only') text += O.off.said.flipOnly;
        else if (out.flipped === 'except') text += O.off.said.flipExcept;
        if (out.lost) text += O.off.said.lost(out.lost);
        return text;
    }

    /** Whether `r` is the one group that is on (the rows that have a switch; one off through an inner grouping is off). */
    function isOnlyOn(r) {
        if (!model || !model.ord || r.off || r.collected) return false;
        return model.ord.all.filter((g) => !g.small && !g.off).length === 1;
    }

    /**
     * Show only this group (Alt+click on the eye, Shift+E, the row menu): every other group is off, and a group that appears later
     * starts off. On the one group that is on it shows all groups instead. A disabled eye says why, with or without Alt.
     */
    function useOnly(r, from) {
        const st = eyeState(r);
        if (!st) return;
        if (!st.enabled) { useEye(r, from); return; }
        if (!model || !model.ord || typeof ctx.set !== 'function') return;
        if (isOnlyOn(r)) {
            const all = turnAllOn(model.recipe, model.ord);
            if (all) { ctx.set(all.patch, O.off.undo.all, { said: O.off.said.all(all.count) }); keepFocus(r, from); }
            return;
        }
        const out = showOnly(model.recipe, model.ord, r.key);
        if (!out) return;
        const others = model.ord.all.filter((g) => !g.small && keyText(g.key) !== keyText(r.key)).length;
        let said = (r.offBy || []).length ? O.off.said.onlyStill(r.name, r.offBy) : O.off.said.only(r.name, others);
        if (model.ord.all.some((g) => g.small)) said += O.off.said.onlyCollected;
        // under `only` the sentence above says where a new group starts; a change back to `except` is told
        if (out.flipped === 'except') said += O.off.said.flipExcept;
        if (out.lost) said += O.off.said.lost(out.lost);
        ctx.set(out.patch, O.off.undo.only(r.name), { said });
        keepFocus(r, from);
    }

    // the list is drawn again after a toggle, its row elements made anew: the row keeps the focus, and the eye when it was the eye that was
    // used. The wish stays until the next repaint (or a moment), since the repaint may come after the call
    let pendingFocus = null;
    let pendingTimer = 0;
    function keepFocus(r, from) {
        pendingFocus = { keyText: r.keyText, eye: from === 'eye' };
        clearTimeout(pendingTimer);
        pendingTimer = setTimeout(() => { pendingFocus = null; }, 500);
        applyPendingFocus(false);
    }
    function applyPendingFocus(done = true) {
        if (!pendingFocus || !grid || gridView !== 'list' || root.hidden) return;
        // the focus went to something else (the person moved on): the wish is off. Lost to the page is what it is for
        const active = document.activeElement;
        if (active && active !== document.body && !grid.element.contains(active)) { pendingFocus = null; return; }
        const { keyText, eye } = pendingFocus;
        if (done) pendingFocus = null;
        const at = shownRows.findIndex((x) => x.keyText === keyText);
        if (at < 0) return;
        grid.focusRow(at);
        if (eye) {
            const rowEl = grid.rowElement(at);
            const p = rowEl && parts.get(rowEl);
            if (p && !p.eye.hidden) p.eye.focus({ preventScroll: true });
        }
    }

    /** What a Freeze under a rule adds to its message: the order is manual now, and what of the earlier manual order went. */
    function manualNote(out) {
        if (!out || out.from !== 'rule') return '';
        return ` ${O.say.manualNow(wasOf(model.ord.status.state))}${out.dropped ? ` ${O.say.droppedPlaces(out.dropped)}` : ''}`;
    }

    /** Freeze: an automatic group made custom, with its name, color and place saved, so it stays when the data changes (also with 0 cells). */
    function freezeRow(r) {
        if (!model || !model.ord || typeof ctx.set !== 'function') return;
        const out = freezeGroup(model.recipe, model.ord, r.key);
        if (out && out.refused) {
            if (typeof ctx.say === 'function') ctx.say(O.say.freezeOneCap(r.name, out.cap, out.held));
            return;
        }
        if (out) ctx.set(out.patch, O.freeze.undo(r.name), { said: O.freeze.said(r.name) + manualNote(out) });
    }

    // "Move to position…": the name cell turns into an editor, "Position [ 2 ] of 1,912 ✓ ✕" (the rename's rules)
    function ensurePositionEditor() {
        if (posEditor) return posEditor;
        const rename = inlineRename({ el, classes: { input: 'form-control form-control-sm cgg-edit__name cgg-edit__position', ok: 'btn btn-sm btn-outline-success cgg-edit__ok', cancel: 'btn btn-sm btn-outline-secondary cgg-edit__cancel' },
            labels: { field: O.row.positionLabel('', 0), ok: O.row.positionSave, cancel: 'Cancel moving the group', hint: O.row.positionHint },
            onSave: (text) => leavePosition(true, text), onCancel: () => leavePosition(false) });
        rename.input.setAttribute('inputmode', 'numeric');
        const prefix = el('span', { class: 'cgg-edit__label' }, O.row.positionPrefix);
        const suffix = el('span', { class: 'cgg-edit__label' });
        const box = el('span', { class: 'cgg-edit', role: 'group' }, prefix, rename.input, suffix, rename.ok, rename.cancel);
        posEditor = { box, input: rename.input, suffix, rearm: rename.rearm, hold: rename.hold };
        rename.attach(box);
        return posEditor;
    }

    function placePositionEditor(p, r, editing) {
        if (!editing) {
            if (posEditor && posEditor.box.parentNode === p.first) {
                posEditor.box.remove();
                if (!p.first.querySelector('.cgg-edit')) { p.first.classList.remove('is-editing'); p.name.hidden = false; }
            }
            return;
        }
        p.first.classList.add('is-editing');
        p.name.hidden = true;
        const e = ensurePositionEditor();
        if (e.box.parentNode !== p.first) {
            e.input.value = String(r.position + 1);
            e.suffix.textContent = O.row.positionOf(model.rows.length);
            e.input.setAttribute('aria-label', O.row.positionLabel(r.name, model.rows.length));
            p.first.append(e.box);
        }
        if (positioning.fresh) {
            positioning.fresh = false;
            e.rearm();
            setTimeout(() => { if (e.input.isConnected) { e.input.focus(); e.input.select(); } }, 0);
        }
    }

    function startPosition(r) {
        if (!r || r.collected || gridView !== 'list') return;
        positioning = { keyText: r.keyText, key: r.key, name: r.name, fresh: true };
        grid.refresh();
    }

    function leavePosition(keep, text = '') {
        if (!positioning) return;
        const cur = positioning;
        positioning = null;
        const r = model && model.rows.find((x) => x.keyText === cur.keyText);
        const number = Number(String(text).trim());
        let did = false;
        if (keep && r && Number.isFinite(number) && String(text).trim() !== '') did = moveGroup(r, Math.trunc(number));
        if (!did && grid) grid.refresh();
        // the row keeps the focus: after a move the moved row has it already; after a cancel it comes back
        setTimeout(() => {
            const at = shownRows.findIndex((x) => x.keyText === cur.keyText);
            if (at >= 0 && grid && !did) grid.focusRow(at);
        }, 0);
    }

    // dragging a grip: a drop line marks the edge of the row under the pointer that the dragged row will take (a drop puts it at that
    // row's position); the grid scrolls near its edges; Escape and a drop out of reach cancel. The line and the drop share one
    // computation: the drop uses the target the last dragover worked out and drew. Heard on the document (capture), so the margin of
    // two rows above and below the grid works and the line is hidden once the pointer is out of reach.
    let dropTarget = null;              // {to, line} the last dragover drew, or null: a release does nothing
    function onDragOver(e) {
        if (!dragging || gridView !== 'list' || !grid) return;
        const g = grid.element;
        const gr = g.getBoundingClientRect();
        const reach = e.clientX >= gr.left && e.clientX <= gr.right && e.clientY >= gr.top - 2 * ROW_HEIGHT && e.clientY <= gr.bottom + 2 * ROW_HEIGHT;
        if (!reach) {
            dropTarget = null;
            if (dropline) dropline.hidden = true;
            return;
        }
        const now = Date.now();
        const top = gr.top + g.clientTop + (head ? head.offsetHeight : 0);           // the first px of the rows' viewport
        const bottom = gr.top + g.clientTop + g.clientHeight;                         // one past its last px
        if (now - lastScroll > 50) {
            if (e.clientY < top + ROW_HEIGHT) { g.scrollTop -= ROW_HEIGHT; lastScroll = now; }
            else if (e.clientY > bottom - ROW_HEIGHT) { g.scrollTop += ROW_HEIGHT; lastScroll = now; }
        }
        const sizer = g.querySelector('.cgg-grid__sizer');
        const y = Math.min(bottom - 1, Math.max(top, e.clientY)) - sizer.getBoundingClientRect().top;
        const movable = shownRows.filter((x) => !x.collected).length;
        const from = shownRows.findIndex((x) => x.keyText === dragging.keyText);
        const slot = dropSlot({ y, rowHeight: ROW_HEIGHT, count: movable, from });
        // the row the dragged one takes the place of is named by its key too: the drop finds that row's place in the list as it is
        // then, so a redraw or an edit between the last dragover and the release cannot turn the index into another row
        const over = slot ? shownRows.filter((x) => !x.collected)[slot.to] : null;
        dropTarget = slot && over ? { ...slot, over: over.keyText } : null;
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';
        if (dropline) {
            dropline.hidden = !dropTarget;
            if (dropTarget) dropline.style.transform = `translateY(${dropTarget.line * ROW_HEIGHT}px)`;
        }
    }

    function onDrop(e) {
        if (!dragging) return;
        const t = dropTarget;
        const r = model.rows.find((x) => x.keyText === dragging.keyText);
        if (t) e.preventDefault();
        endDrag();
        if (!r || !t) return;
        const to = shownRows.filter((x) => !x.collected).findIndex((x) => x.keyText === t.over);
        if (to >= 0) moveGroup(r, to + 1);
    }

    function endDrag() {
        dragging = null;
        dropTarget = null;
        document.removeEventListener('dragenter', onDragOver, true);
        document.removeEventListener('dragover', onDragOver, true);
        document.removeEventListener('drop', onDrop, true);
        if (dropline) dropline.hidden = true;
        if (grid) grid.refresh();
    }

    // ---------------------------------------------------------------------------------- naming a group

    /**
     * The name editor of a group (decision 38): the group's own color beside the field, ✓ and ✕. It is one element moved into
     * the row that shows the group being edited, so a redraw of the rows never takes the field a user types in. The rules
     * are the level rename's: Enter or ✓ or a click elsewhere saves, Escape or ✕ cancels, Tab saves and edits the next group.
     * Nothing asks the server: a group's name is a label, keyed by its generated name.
     */
    let renaming = null;                // {name: generated name, draft?: string, fresh: boolean}
    let editor = null;
    let focusRowAfter = null;           // generated name of the row that takes the focus after the next redraw

    function ensureEditor() {
        if (editor) return editor;
        const hint = 'Enter saves, Escape cancels, Tab saves and moves to the next group.';
        const color = el('input', { type: 'color', class: 'cgg-edit__color', title: 'Color of this group (Alt+C)',
            aria: { label: 'Color of this group', keyshortcuts: 'Alt+C' } });
        const rename = inlineRename({ el, swatch: color, onInput: (text) => { if (renaming) renaming.draft = text; },
            classes: { input: 'form-control form-control-sm cgg-edit__name', ok: 'btn btn-sm btn-outline-success cgg-edit__ok', cancel: 'btn btn-sm btn-outline-secondary cgg-edit__cancel' },
            labels: { field: 'New name of the group', ok: 'Save the new name of the group', cancel: 'Cancel renaming the group', hint },
            onSave: (text, move) => leaveRename(true, move), onCancel: () => leaveRename(false) });
        const { input, ok, cancel } = rename;
        const box = el('span', { class: 'cgg-edit', role: 'group', aria: { label: 'Rename the group' } }, color, input, ok, cancel);
        editor = { box, input, color, ok, cancel, rearm: rename.rearm, hold: rename.hold };
        color.addEventListener('change', () => {
            const r = renaming && model && model.rows.find((x) => x.generated === renaming.name);
            if (r) setGroupColor(r, color.value);
        });
        rename.attach(box);
        return editor;
    }

    /** Show the editor in the row of the group being renamed, and the group's name in every other row. */
    function placeEditor(p, r, editing) {
        p.first.classList.toggle('is-editing', editing);
        p.name.hidden = editing;
        if (!editing) {
            if (editor && editor.box.parentNode === p.first) editor.box.remove();
            return;
        }
        const e = ensureEditor();
        if (e.box.parentNode !== p.first) {
            e.input.value = renaming.draft !== undefined ? renaming.draft : r.name;
            p.first.append(e.box);
        }
        e.color.value = toHex(r.color);
        if (renaming.fresh) {
            renaming.fresh = false;
            e.rearm();
            setTimeout(() => { if (e.input.isConnected) { e.input.focus(); e.input.select(); } }, 0);
        }
    }

    function startRename(r) {
        if (!r || !r.generated || gridView !== 'list') return;
        renaming = { name: r.generated, draft: undefined, fresh: true };
        grid.refresh();
    }

    /** Leave the field: `keep` saves it; `move` (1 or -1) goes on to the next or the previous group in the list. */
    function leaveRename(keep, move = 0) {
        if (!renaming) return;
        const cur = renaming;
        renaming = null;
        const at = shownRows.findIndex((x) => x.generated === cur.name);
        const r = shownRows[at];
        const text = editor ? editor.input.value.trim() : '';
        const target = move && shownRows[at + move] && shownRows[at + move].generated ? shownRows[at + move] : null;
        if (target) renaming = { name: target.generated, draft: undefined, fresh: true };
        else focusRowAfter = cur.name;
        if (keep && r && typeof ctx.set === 'function' && text !== r.name) {
            // the generated name is what a group is called without a label: typing it back is Reset for the name
            ctx.set({ groupOverrides: withGroupLabel(ctx.recipe(), entryName(r), text === cur.name ? '' : text, r.key) }, `rename group ${r.name}`);
        }
        if (model) grid.refresh();
        if (!target) {
            setTimeout(() => {
                const idx = shownRows.findIndex((x) => x.generated === cur.name);
                const row = grid && idx >= 0 ? grid.element.querySelector(`.cgg-row[data-shown-index="${idx}"]`) : null;
                if (row && focusRowAfter === cur.name) row.focus({ preventScroll: true });
                focusRowAfter = null;
            }, 0);
        }
    }

    /** Reset (a group with cells) or Drop (0 cells), one operation: what is saved for the group goes, its place in a manual order too. */
    function resetGroup(r) {
        if (typeof ctx.set !== 'function' || !model || !model.ord) return;
        const out = dropGroup(model.recipe, model.ord, r.key);
        if (!out) return;
        ctx.set(out.patch, `${r.empty ? 'drop' : 'reset'} group ${r.name}`, { said: r.empty ? O.freeze.dropSaid(r.name) : O.freeze.resetSaid(r.name) });
        // the group is back in its natural place: the focus follows it (its Reset button, or the menu that ran this, is gone or is another row's now)
        const at = shownRows.findIndex((x) => x.keyText === r.keyText);
        if (at >= 0 && grid) grid.focusRow(at);
    }

    // ---------------------------------------------------------------------------------- overrides no group has now

    const inactiveBox = el('div', { class: 'cgg__inactive', hidden: true, role: 'region', aria: { label: O.row.missingRegion } });
    root.appendChild(inactiveBox);

    /**
     * What is saved for a group no row has (order-only-custom-082.md): an entry (a name, a color, off), a place, or both, one row per
     * saved group: a factor changed, a level was unticked, a dataset switched. Kept, listed here muted with what it holds, and
     * removed only by Drop, as a whole. It applies again when its group is back.
     */
    let inactiveKey = null;
    /** The most rows drawn; the rest is one line, and Drop all covers every one. */
    const MISSING_SHOWN = 20;

    function paintInactive() {
        const ord = model.ord;
        const nameOfKey = (key) => {
            const text = JSON.stringify(key);
            const row = ord && ord.all.find((g) => JSON.stringify(g.key) === text);
            return row ? row.name : key.map((id) => id.replace(/^[a-z]+:/, '')).join(ctx.recipe().separator === undefined ? ' | ' : ctx.recipe().separator);
        };
        const total = ord && ord.missing ? ord.missing.length : 0;
        const rows = ord ? missingRows(ord, { nameOfKey }, { limit: MISSING_SHOWN }) : [];
        const key = JSON.stringify([rows, total]);
        if (key === inactiveKey) return;           // drawn again only when it changed, so a Drop button keeps its focus
        inactiveKey = key;
        D.clear(inactiveBox);
        inactiveBox.hidden = !total;
        if (!total) return;
        inactiveBox.append(el('div', { class: 'cgg__inactive-head' },
            el('span', { class: 'cgg__inactive-title', text: O.row.missingTitle, title: O.row.missingTip }),
            el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-dropall', aria: { label: O.row.dropAllLabel(total) }, title: O.row.dropAllTitle,
                on: { click: () => bulk.dropAll() } }, O.row.dropAll)));
        for (const o of rows) {
            inactiveBox.append(el('div', { class: 'cgg-inactive-row', data: { name: o.name, saved: o.saved } },
                el('span', { class: 'cgg-swatch', style: o.color ? `background-color:${o.color}` : '', hidden: !o.color, aria: { hidden: 'true' } }),
                el('span', { class: 'cgg-inactive-name', text: o.label ? `${o.name} → ${o.label}` : o.name }),
                el('span', { class: 'cgg-inactive-saved', text: o.saved }),
                el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-drop', aria: { label: O.row.dropSavedLabel(o.name) },
                    on: { click: () => {
                        const out = dropMissing(ctx.recipe(), model.ord, new Set([o.id]));
                        if (out) ctx.set(out.patch, `drop settings of ${o.name}`, { said: O.freeze.dropSaid(o.name) });
                    } } }, 'Drop')));
        }
        if (total > rows.length) inactiveBox.append(el('div', { class: 'cgg-inactive-more', text: O.row.moreMissing(total - rows.length) }));
    }

    // ---------------------------------------------------------------------------------- the order of the groups (UX 2.1, 2.2)

    /** The button's `data-state` and text key for the order's status. */
    function orderState(status) {
        const reverse = !!status.reverse;
        switch (status.state) {
            case 'reversed': return { state: 'reverse', text: 'reverse' };
            case 'size': return { state: 'size', text: reverse ? 'sizeReverse' : 'size' };
            case 'name': return { state: 'name', text: reverse ? 'nameReverse' : 'name' };
            case 'manual': return { state: 'manual', text: 'manual' };
            default: return { state: 'default', text: 'default' };
        }
    }

    /** The words of the rule under a manual order, or of the rule alone: what the unmoved groups follow. */
    const ruleWords = (st) => {
        const r = st.state === 'manual' ? st.base : st.state;
        if (r === 'size') return st.reverse ? O.menu.ruleWords.sizeReverse : O.menu.ruleWords.size;
        if (r === 'name') return st.reverse ? O.menu.ruleWords.nameReverse : O.menu.ruleWords.name;
        if (r === 'reversed') return O.menu.ruleWords.reverse;
        return O.menu.ruleWords.default;
    };

    /** The anchors stored, whether they apply or not: what Put moved groups back removes. */
    const storedCount = () => (model && model.ord ? (model.ord.order.anchors || []).length : 0);

    /** One order action: the patch of an edit of the grouping's order as one undo step, with what it says. */
    function applyOrder(result, label, said) {
        if (!result || typeof ctx.set !== 'function') return false;
        ctx.set(result.patch, label, { said });
        return true;
    }

    /** A rule chosen in the menu: the anchors stay stored and stop applying (3); the message says so. */
    function chooseRule(rule, key) {
        const kept = storedCount();
        applyOrder(setOrder(model.recipe, 'groups', rule), O.undo[key], O.say[key] + (kept ? ` ${O.say.kept(kept)}` : ''));
    }

    function chooseDefault() {
        const kept = storedCount();
        applyOrder(setOrder(model.recipe, 'groups', null), O.undo.default, O.say.default + (kept ? ` ${O.say.kept(kept)}` : ''));
    }

    /** Manual in the menu: the stored anchors apply again over the rule that is active now. */
    function chooseManual() {
        const out = setManual(model.recipe);
        applyOrder(out, O.undo.manual, out ? O.say.manualAgain(out.count) : '');
    }

    function doReverse() {
        applyOrder(reverseOrder(model.recipe, 'groups', model.ord), O.undo.reverse, O.say.reversed);
    }

    /** Put moved groups back: every anchor out, active or not. */
    function doPutBack() {
        const out = clearAnchors(model.recipe, model.ord);
        applyOrder(out, O.undo.putBack, out ? O.say.putBack(out.count) : '');
    }

    /** A row of the Order menu: a radio with a muted note, or an action. */
    function menuRow(role, text, { sub = '', checked = false, title = '', onPick = null, data = {}, disabled = false } = {}) {
        const item = el('button', { type: 'button', role, class: 'cgg-order-item', data, title: title || undefined,
            aria: role === 'menuitem' ? (disabled ? { disabled: 'true' } : {}) : { checked: String(checked), ...(disabled ? { disabled: 'true' } : {}) } });
        if (role !== 'menuitem') item.append(el('span', { class: 'az-menu-check', aria: { hidden: 'true' } }, checked ? '\u2713' : ''));
        item.append(el('span', { class: 'cgg-order-item__text' }, text));
        if (sub) item.append(el('span', { class: 'az-menu-sub' }, sub));
        if (role !== 'menuitem' && checked) item.setAttribute('tabindex', '0');
        item.addEventListener('click', () => { if (onPick && !checked && !disabled) onPick(); });
        return item;
    }

    const orderPopover = createPopover({
        anchor: orderButton, name: 'order', title: O.menuTitle, menu: true,
        render: (body) => {
            if (!model || !model.ord) return;
            const st = model.ord.status;
            const reversed = !!st.reverse;
            const kind = orderState(st).state;
            const stored = storedCount();
            // Manual's note: what the unmoved groups follow (it is the rule), or that the saved places wait
            const manualSub = kind === 'manual' ? O.menu.manualSub(st.moved + st.dormant, ruleWords(st)) : (stored ? O.menu.manualKept(stored) : '');
            // in Manual the rule is the base of the unmoved groups: no rule radio is checked, as the radios are exclusive
            body.append(el('div', { class: 'az-menu-title', role: 'presentation' }, O.menuTitle));
            const inManual = kind === 'manual';
            const ruleKind = inManual ? ({ reversed: 'reverse', size: 'size', name: 'name' }[st.base] || 'default') : kind;
            body.append(
                menuRow('menuitemradio', O.menu.default, { checked: !inManual && (ruleKind === 'default' || ruleKind === 'reverse'), data: { order: 'default' },
                    sub: ruleKind === 'reverse' ? O.menu.defaultSubReverse : O.menu.defaultSub, onPick: chooseDefault }),
                menuRow('menuitemradio', O.menu.size, { checked: !inManual && ruleKind === 'size', data: { order: 'size' },
                    sub: ruleKind === 'size' && reversed ? O.menu.sizeSubReverse : O.menu.sizeSub, onPick: () => chooseRule({ by: 'size' }, 'size') }),
                menuRow('menuitemradio', O.menu.name, { checked: !inManual && ruleKind === 'name', data: { order: 'name' },
                    sub: ruleKind === 'name' && reversed ? O.menu.nameSubReverse : O.menu.nameSub, onPick: () => chooseRule({ by: 'name' }, 'name') }),
                menuRow('menuitemradio', O.menu.manual, { checked: inManual, data: { order: 'manual' }, disabled: !stored || !!st.held,
                    sub: st.held ? O.menu.manualHeld(st.held) : (stored ? manualSub : O.menu.manualOff),
                    title: st.held ? O.menu.manualHeld(st.held) : (stored ? '' : O.menu.manualOff), onPick: chooseManual }));
            body.append(el('div', { class: 'az-menu-sep', role: 'presentation' }),
                menuRow('menuitem', O.menu.reverse, { title: O.menu.reverseTitle, data: { order: 'reverse' }, onPick: doReverse }));
            body.append(el('div', { class: 'az-menu-sep', role: 'presentation' }),
                menuRow('menuitem', O.menu.putBack(stored), { title: stored ? (inManual ? O.menu.putBackTitle : O.menu.putBackTitleRule(stored)) : O.menu.putBackOff,
                    data: { order: 'put-back' }, disabled: !stored, onPick: doPutBack }));
        }
    });

    /** The button's text and name and `data-state`: the rule, or manual with how many groups are moved. */
    function paintOrder() {
        const ord = model && model.ord;
        const show = !!ord && gridView !== 'reasons';
        orderButton.hidden = !show;
        addButton.hidden = allButton.hidden = !show;
        if (!show) return;
        const { state, text } = orderState(ord.status);
        const st = ord.status;
        orderButton.dataset.state = state;
        if (state === 'manual') orderButton.dataset.moved = String(st.moved); else delete orderButton.dataset.moved;
        const label = state === 'manual' ? O.button.manual(st.moved) : O.button[text];
        const [head, ...rest] = label.split(': ');
        D.clear(orderButton);
        orderButton.append(head);
        if (rest.length) orderButton.append(': ', el('span', { class: 'cgg__order-state' }, rest.join(': ')));
        orderButton.append(` ${O.caret}`);
        const name = state === 'manual' ? O.buttonName.manual(st.moved, ruleWords(st)) : O.buttonName[text];
        orderButton.setAttribute('aria-label', name);
        orderButton.title = name;
        paintSortMarks();
    }

    // ---------------------------------------------------------------------------------- Add group and All groups ▾ (UX 2.6, 2.7)

    /** Go to a group's row: clear a search that hides it, scroll to it, focus it and tint it for a moment. */
    function showGroup(key) {
        if (!model) return;
        const same = (r) => JSON.stringify(r.key) === JSON.stringify(key);
        if (!shownRows.some(same) && search.trim()) {
            search = '';
            searchBox.value = '';
            update();
        }
        const at = shownRows.findIndex(same);
        if (at < 0 || !grid) return;
        moved = shownRows[at].keyText;
        clearTimeout(movedTimer);
        movedTimer = setTimeout(() => { moved = null; if (alive && grid) grid.refresh(); }, 1200);
        grid.focusRow(at);
    }

    const readModel = () => (model && model.ord ? { recipe: model.recipe, reply: model.reply, ord: model.ord } : null);
    const addGroupPop = createAddGroup({ el, anchor: addButton, model: readModel, set: (patch, label, opts) => ctx.set(patch, label, opts), show: showGroup, sourceTitle: sourceTitleOf });
    const bulk = createBulkMenu({ el, anchor: allButton, ask: confirmLine, model: readModel, set: (patch, label, opts) => ctx.set(patch, label, opts),
        kb: (list) => linkKb(list) });

    // ---------------------------------------------------------------------------------- the cross-table

    let widthOf = null;
    let widthIs = 0;

    /** One width for every column of the cross-table now shown: the longest column name decides. */
    function colWidth() {
        const cols = model.cross && model.cross.cols;
        if (!cols) return crossColumnWidth([]);
        if (widthOf !== cols) { widthOf = cols; widthIs = crossColumnWidth(cols); }
        return widthIs;
    }

    function buildCrossRow(row) {
        row.classList.add('cgg-row', 'cgg-row--cross');
        row.style.width = `${LABEL_WIDTH + model.cross.cols.length * colWidth()}px`;
        const label = el('div', { class: 'cgg-cell cgg-label', role: 'gridcell', style: `width:${LABEL_WIDTH}px` });
        row.appendChild(label);
        parts.set(row, { label, cells: [] });
    }

    function visibleColumns() {
        const g = grid.element;
        return columnRange(g.scrollLeft, (g.clientWidth || 400) - LABEL_WIDTH, colWidth(), model.cross.cols.length);
    }

    function fillCrossRow(row, i) {
        const p = parts.get(row);
        const cross = model.cross;
        p.label.textContent = cross.rows[i].label;
        p.label.title = `${cross.rows[i].label}: ${fmt(cross.rows[i].total)} cells`;
        for (const cell of p.cells) cell.remove();
        p.cells = [];
        const { start, end } = visibleColumns();
        for (let c = start; c < end; c++) {
            const n = cross.count(i, c);
            const cell = el('div', { class: `cgg-cell cgg-num cgg-count${n ? '' : ' cgg-zero'}`, role: 'gridcell',
                style: `left:${LABEL_WIDTH + c * colWidth()}px;width:${colWidth()}px`, text: fmt(n) });
            row.appendChild(cell);
            p.cells.push(cell);
        }
    }

    function paintCrossHead() {
        const cross = model.cross;
        D.clear(head);
        head.append(el('div', { class: 'cgg-headcell cgg-label', role: 'columnheader', style: `width:${LABEL_WIDTH}px`, text: model.factor(0) }));
        const { start, end } = visibleColumns();
        for (let c = start; c < end; c++) {
            head.append(el('div', { class: 'cgg-headcell cgg-num', role: 'columnheader',
                style: `left:${LABEL_WIDTH + c * colWidth()}px;width:${colWidth()}px`, title: cross.cols[c].label, text: cross.cols[c].label }));
        }
    }

    // ---------------------------------------------------------------------------------- the grid itself

    function makeGrid(kind) {
        if (grid) { grid.destroy(); grid = null; }
        for (const pop of rowPops.splice(0)) pop.destroy();
        D.clear(gridHost);
        head = el('div', { class: 'cgg-head', role: 'row' });
        const cross = kind === 'cross';
        grid = createVirtualGrid({
            doc: document, label: cross ? 'Cross-table of groups' : (kind === 'reasons' ? 'Cells in no group' : 'Groups'), rowHeight: ROW_HEIGHT, header: head,
            classes: { grid: 'cgg-grid', sizer: 'cgg-grid__sizer', rows: 'cgg-grid__rows', row: 'cgg-row' },
            buildRow: cross ? buildCrossRow : buildListRow,
            fillRow: cross ? fillCrossRow : fillListRow,
            onRender: cross ? paintCrossHead : () => {}
        });
        grid.element.dataset.view = kind;
        gridView = kind;
        if (!cross && kind === 'list') {
            dropline = el('div', { class: 'cgg-dropline', hidden: true, aria: { hidden: 'true' } });
            grid.element.querySelector('.cgg-grid__sizer').append(dropline);
        } else {
            dropline = null;
        }
        gridHost.appendChild(grid.element);
        if (cross) {
            head.classList.add('cgg-head--cross');
            grid.setWidth(LABEL_WIDTH + model.cross.cols.length * colWidth());
        } else if (kind === 'reasons') {
            D.clear(head);
            head.append(el('div', { class: 'cgg-headcell', role: 'columnheader' }, 'Cells in no group'));
            grid.element.style.setProperty('--cgg-cols', 'minmax(0, 1fr)');
            grid.element.setAttribute('aria-colcount', '1');
        } else {
            buildHeader();
        }
    }

    function paintRows({ top = false } = {}) {
        if (gridView === 'cross') {
            grid.setCount(model.cross.rows.length, { top });
            return;
        }
        if (gridView === 'reasons') {
            if (!model.reasonList) model.reasonList = model.reasons();
            shownRows = model.reasonList;
        } else {
            shownRows = filterRows(model.rows, search);
        }
        const back = [editor, posEditor].map((e) => e && e.hold()).filter(Boolean);      // the rows are made anew: an open field stays open
        grid.setCount(shownRows.length, { top });
        back.forEach((restore) => restore());
        applyPendingFocus();
    }

    function paintTitle() {
        if (gridView === 'cross') {
            title.textContent = `Groups ${fmt(model.total)}`;
            D.clear(foot);
            foot.textContent = model.cross.text;
            foot.hidden = false;
            footnote.textContent = O.row.crossFoot;
            footnote.hidden = false;
            return;
        }
        footnote.hidden = true;
        const filtered = gridView === 'list' && search.trim() && shownRows.length !== model.total;
        title.textContent = filtered ? `Groups ${fmt(shownRows.length)} of ${fmt(model.total)}` : `Groups ${fmt(model.total)}`;
        paintFoot();
    }

    const paintFoot = () => paintFootOf({ D, el, foot, rows: model.rows, list: gridView === 'list' });

    // ---------------------------------------------------------------------------------- the export

    function exportCsv() {
        if (!model || root.hidden || refuseFile()) return;     // hidden: the groups of a reply that is gone
        if (gridView === 'cross') download('groups-cross-table.csv', crossCsv(model.cross, [model.factor(0), model.factor(1)]));
        else download('groups.csv', listCsv({ rows: model.rows.filter((r) => !r.empty), columns: listColumns() }));
    }

    // ---------------------------------------------------------------------------------- update

    /** The panel painted: show what its groups say now. Cheap when nothing changed, and it never redraws rows that did not change. */
    function update() {
        if (!alive) return;
        cellsExport.refresh();
        ringPie.paint({ factors: ((ctx.recipe() || {}).partitionings || []).length, title: sourceTitleOf({ type: cellGroupType(), key: ctx.panelId }) || '', shown: model ? model.total : 0, off: model ? model.rows.filter((r) => r.off).length : 0 });
        const snap = ctx.read();
        const reply = snap && snap.values && snap.values.reply;
        const recipe = ctx.recipe();
        // a recompute that takes a moment: the groups of the last reply stay, dimmed, with "Updating…" until the next result
        const busy = !!reply && typeof ctx.busy === 'function' && ctx.busy();
        root.classList.toggle('cgg--busy', busy);
        root.setAttribute('aria-busy', String(busy));
        busyLabel.hidden = !busy;
        if (!reply) {
            root.hidden = true;
            return;
        }
        root.hidden = false;
        // the names and colours are made once per reading of the reply: another grouping this one is built on may have been renamed
        // or recoloured with nothing in this recipe or reply changing
        const named = groupSources().sources.namesOf(ctx.panelId, reply);
        if (!model || model.reply !== reply || model.recipe !== recipe || model.namesRef !== named
            || model.coloursRef !== groupSources().sources.coloursOf(ctx.panelId, reply)
            || model.orderRef !== groupSources().sources.orderOf(ctx.panelId, reply)) {
            model = makeModel(recipe);
            if (!model) { root.hidden = true; return; }
        }
        const open = typeof ctx.noGroup === 'function' && ctx.noGroup();
        const canCross = !!model.cross;
        if (view === 'cross' && !canCross) view = 'list';
        viewButtons.cross.disabled = !canCross;
        const want = open ? 'reasons' : view;
        for (const [name, button] of Object.entries(viewButtons)) button.setAttribute('aria-checked', String(name === view && !open));
        const remake = want !== gridView || (want === 'cross' && gridModel !== model);
        if (remake) {
            makeGrid(want);
            gridModel = model;
        }
        searchBox.disabled = want !== 'list';
        const rowsKey = `${want}\u0001${search}`;
        if (remake || rowsFor.model !== model || rowsFor.key !== rowsKey) {
            const top = remake || rowsFor.key !== rowsKey;
            rowsFor = { model, key: rowsKey };
            paintRows({ top });
        }
        paintTitle();
        paintOrder();
        paintInactive();
        paintInactive();
        flushFocus();
        applyPendingFocus(false);
    }

    // ---------------------------------------------------------------------------------- go to the list (focusGroupList)

    /** Asked to focus the first row before the rows were there (the panel was just reopened, its groups are computing). */
    let focusWhenDrawn = false;

    /** Focus row 1 once there is a drawn row to take it; until then the wish stays. */
    function flushFocus() {
        if (!focusWhenDrawn || !grid || root.hidden || grid.drawnCount() === 0) return;
        focusWhenDrawn = false;
        grid.element.scrollTop = 0;
        grid.focusRow(0);
    }

    /** The list's first row takes the focus, now or as soon as the groups are drawn. */
    function focusFirstRow() {
        focusWhenDrawn = true;
        flushFocus();
    }
    let gridModel = null;
    let rowsFor = { model: null, key: null };

    // ---------------------------------------------------------------------------------- life

    return {
        update,
        focusFirstRow,
        destroy() {
            alive = false;
            orderPopover.destroy();
            addGroupPop.destroy();
            bulk.popover.destroy();
            clearTimeout(movedTimer);
            document.removeEventListener('dragenter', onDragOver, true);
            document.removeEventListener('dragover', onDragOver, true);
            document.removeEventListener('drop', onDrop, true);
            for (const pop of rowPops.splice(0)) pop.destroy();
            if (grid) grid.destroy();
            root.remove();
        }
    };
}

/** The part of the panel that draws the groups: `PARTS.groups` (panels/cell-grouping.js). */
export const GROUP_GRID = Object.freeze({ mount });
