/**
 * The Columns button of a table and the one surface it opens: on top what can be added (a field, the sources as chips, the source's own
 * line, a tick list), under it what is in the table, one card per column with its state and the one thing to do about it. A tick is a
 * column at once; the surface stays open (table-view.js applies the edits).
 */
import { DataManager } from '../../data-manager.js';
import { createPopover } from '../../ui/popover.js';
import { mountTickList } from '../../ui/tick-list.js';
import { createCardRedraw, createEntityCard } from '../../ui/entity-card.js';
import { makeDom } from '../gene-set-utilities/dom.js';
import { getColumnKey } from '../../utils/column-key.js';
import { tableHalfOf } from '../../utils/table-source.js';
import { isDerived, isFormula } from '../../utils/line-select.js';
import { getColumnDisplayName } from './column-read.js';
import { TableColumns } from './table-columns.js';
import { createTableView, stateOf, OP_LABELS } from './table-view.js';
import { shortColumnName } from './table-ui-make.js';
import { cellTableSources, geneTableSources, sameTableColumn, groupsOf, matricesOf, providerColumn } from './column-sources.js';
import { providerLine, optionOf } from './provider-line.js';
import { formulaEditor, formulaOf } from './table-formula-ui.js';
import { watchColumnNames } from './kept-names.js';

/** panel id -> {source, matrix: {layer, obsp}, line: {provider: kept}}: what the surface showed last (this session only). */
const MEMORY = new Map();
const ALL = { id: 'all', label: 'All', title: 'Every source in one list' };
const FORMULA = { id: 'formula', label: '\u0192 Formula', title: 'Computed from other columns' };
/** The page's events after which what can be added has changed. */
const OFFER_EVENTS = ['annzarro:panels-changed', 'fixedEntitiesChanged', 'focusedCellChanged', 'focusedGeneChanged'];

/**
 * @param {Object} o
 * @param {string} o.id - the panel
 * @param {'cells'|'genes'} o.rows - what the table is of
 * @param {Object} o.view - table-view.js
 * @param {HTMLElement} o.button - the Columns button
 * @returns {{dispose: function(): void}}
 */
function createColumnsSurface({ id, rows, view, button }) {
    const memory = MEMORY.get(id) || { source: null, matrix: {}, line: {}, formula: { key: null, name: '', text: '' } };
    MEMORY.set(id, memory);
    const sources = () => (rows === 'cells' ? cellTableSources() : geneTableSources());
    const count = button.querySelector('.az-columns-count');
    let pop = null;

    const paintCount = () => {
        const n = view.columns().length;
        count.textContent = String(n);
        button.setAttribute('aria-label', `Columns: ${n}. Add and remove`);
    };
    const offCount = view.on(paintCount);
    paintCount();
    let naming = null;                // {key, text}: the card whose name is being written, kept over redraws

    function render(body, ctl) {
        let structure = null;
        let list = null;
        let refs = new Map();             // a row's id -> the column it stands for
        let cards = [];
        let timer = null;
        let closed = false;
        const listBox = document.createElement('div');
        listBox.className = 'az-col-add';
        const cardList = document.createElement('ul');
        cardList.className = 'az-cards az-col-cards';
        cardList.setAttribute('aria-label', 'Columns in the table');
        body.classList.add('az-col-surface');
        body.append(listBox, cardList);

        const all = () => [ALL, ...sources(), FORMULA];
        let editor = null;
        const current = () => all().find((s) => s.id === memory.source) || all()[1];
        const chips = document.createElement('div');
        chips.className = 'az-col-chips';
        chips.setAttribute('role', 'radiogroup');
        chips.setAttribute('aria-label', 'Source of a new column');
        const lineBox = document.createElement('div');
        lineBox.className = 'az-col-source';

        const held = (column) => view.columns().find((c) => sameTableColumn(c, column));
        const ref = (rowId) => refs.get(rowId);
        const rowFor = (column, text, note, symbol) => {
            const rowId = JSON.stringify([column.type, column.key, column.column, column.layer || '', column.stat || '']);
            refs.set(rowId, { column });
            return { id: rowId, text, note, symbol };
        };

        function choose(source) {
            if (source !== 'formula' && memory.formula.key) Object.assign(memory.formula, { key: null, name: '', text: '' });
            memory.source = source;
            draw();
        }

        function paintChips() {
            const on = current().id;
            chips.replaceChildren(...all().map((source) => {
                const chip = Object.assign(document.createElement('button'), { type: 'button', className: 'az-col-chip', textContent: source.label, title: source.title });
                chip.setAttribute('role', 'radio');
                chip.setAttribute('aria-checked', String(source.id === on));
                chip.tabIndex = source.id === on ? 0 : -1;
                chip.dataset.source = source.id;
                chip.addEventListener('click', () => { choose(source.id); chips.querySelector(`[data-source="${source.id}"]`).focus(); });
                return chip;
            }));
        }
        chips.addEventListener('keydown', (e) => {
            const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
            if (!step) return;
            e.preventDefault();
            const ids = all().map((s) => s.id);
            const next = ids[(ids.indexOf(current().id) + step + ids.length) % ids.length];
            choose(next);
            chips.querySelector(`[data-source="${next}"]`).focus();
        });

        /** The matrix or layer select of a pairwise or layer source. */
        function matrixSelect(source) {
            const keys = matricesOf(rows, source, structure, view.columns());
            if (!keys.length) return null;
            if (!keys.includes(memory.matrix[source])) memory.matrix[source] = keys[0];
            const label = document.createElement('label');
            label.className = 'az-col-line';
            const select = document.createElement('select');
            select.className = 'form-select form-select-sm az-col-matrix';
            for (const key of keys) select.appendChild(optionOf(key, key));
            select.value = memory.matrix[source];
            select.addEventListener('change', () => { memory.matrix[source] = select.value; list.setGroups(groups()); });
            label.append(source === 'layer' ? 'Layer ' : 'Matrix ', select);
            return label;
        }

        /** What the line shows: while it is the same, an open select and a half-made choice stay (the page says "panels changed" often). */
        function lineSignature(source) {
            if (source.id === 'formula') return JSON.stringify([source.id, memory.formula.key]);
            if (!source.provider) return JSON.stringify([source.id, ['layer', 'obsp', 'varp'].map((name) => matricesOf(rows, name, structure, view.columns()))]);
            const chooser = source.provider.table.chooser;
            const group = chooser.add && chooser.add.group;
            return JSON.stringify([source.id, memory.line[source.id]?.entity, source.provider.entities().map((e) => [e.id, e.title, !!e.open,
                chooser.entityNote ? chooser.entityNote(e, id) : '',
                group ? group.menu(e).options.map((o) => [o.value, o.text, !!o.disabled]) : null])]);
        }

        let painted = null;
        function paintLine() {
            const source = current();
            if (source.provider && source.provider.table.chooser.note) source.provider.table.chooser.note(structure);
            const signature = lineSignature(source);
            if (signature === painted) return;
            editor?.destroy();
            editor = null;
            lineBox.replaceChildren();
            listBox.classList.toggle('az-col-formula', source.id === 'formula');
            if (source.id === 'formula') {
                editor = formulaEditor({ id, rows, view, structure, draft: memory.formula, onSaved: () => {
                    painted = null;              // Add empties it for the next one
                    paintLine();
                    editor.focus();
                    ctl.update();
                } });
                lineBox.appendChild(editor.element);
                painted = lineSignature(source);
                return;
            }
            if (source.provider) {
                const kept = memory.line[source.id] || (memory.line[source.id] = {});
                const line = providerLine({ provider: source.provider, tableId: id, kept, onAdd: (column) => view.add([column]),
                    onEntity: () => { draw(); lineBox.querySelector('.az-col-entity')?.focus(); } });
                lineBox.appendChild(line.element);
                painted = lineSignature(source);      // the line has chosen its entity
                return;
            }
            painted = signature;
            const names = source.id === 'all' ? ['layer', sources()[2].id] : [source.id];
            for (const name of names) {
                if (!['layer', 'obsp', 'varp'].includes(name)) continue;
                const select = matrixSelect(name);
                if (select) lineBox.appendChild(select);
            }
        }

        const builtIn = (source) => groupsOf(source, { rows, structure, columns: view.columns(), matrix: memory.matrix[source] })
            .map((g) => ({ ...g, items: g.items.map((it) => rowFor(it.ref, it.text, it.note)) }));

        /** A provider's rows: with a line of its own, the columns the table has of the entity chosen; without, one column per entity. */
        function providerGroups(source) {
            const { provider } = source;
            const { chooser } = provider.table;
            let entities = provider.entities();
            if (chooser.add && entities.length) entities = [entities.find((e) => e.id === memory.line[provider.type]?.entity) || entities[0]];
            const ticked = view.columns().filter((c) => c.type === provider.type);
            const items = entities.flatMap((entity) => chooser.options(entity, ticked, id).map((sub) => {
                const column = providerColumn(provider, entity, sub);
                return rowFor(held(column) || column, sub.text, sub.note || (entity.open ? '' : 'closed'), sub.symbol);
            }));
            return [{ heading: chooser.add && entities.length ? chooser.entityLabel(entities[0]) : source.label, items }];
        }

        function groups() {
            refs = new Map();
            const source = current();
            if (source.id === 'formula') return [];
            if (source.provider) return providerGroups(source);
            if (source.id !== 'all') return builtIn(source.id);
            const out = [];
            for (const one of sources()) {
                if (!one.provider) { out.push(...builtIn(one.id)); continue; }
                if (!one.provider.table.chooser.add) { out.push(...providerGroups(one)); continue; }
                // where an entity has a line of its own, it is a row that opens it
                const items = one.provider.entities().map((entity) => {
                    const rowId = `open:${one.id}:${entity.id}`;
                    refs.set(rowId, { open: { source: one.id, entity: entity.id } });
                    return { id: rowId, text: one.provider.table.chooser.entityLabel(entity), note: 'choose what to add' };
                });
                if (items.length) out.push({ heading: one.label, items });
            }
            return out;
        }

        const isOn = (rowId) => { const r = ref(rowId); return !!(r && r.column && held(r.column)); };

        function toggle(rowId) {
            const r = ref(rowId);
            if (!r) return;
            if (r.open) {
                (memory.line[r.open.source] || (memory.line[r.open.source] = {})).entity = r.open.entity;
                choose(r.open.source);
                lineBox.querySelector('select, button')?.focus();
                return;
            }
            const have = held(r.column);
            if (have) view.remove([have]); else view.add([r.column]);
        }

        function toggleMany(ids, on) {
            const wanted = ids.map(ref).filter((r) => r && r.column).map((r) => r.column);
            if (on) view.add(wanted); else view.remove(wanted.map(held).filter(Boolean));
        }

        /** The list is drawn anew for another source or other names; a tick only repaints it (the active row stays). */
        function draw() {
            paintChips();
            paintLine();
            listed = listedOfProvider();
            list.setGroups(groups());
            ctl.update();
        }

        const typeWord = (column) => {
            if (isDerived(column) || isFormula(column)) return 'formula';
            const half = tableHalfOf(column);
            const source = sources().find((s) => s.id === column.type);
            return half && source ? source.label.toLowerCase() : column.type;
        };

        const redraw = createCardRedraw({ cards: () => cards, draw: drawCards,
            menus: () => view.columns().map((c) => [getColumnKey(c), view.itemsOf(c, { list: true }).filter((i) => !i.note)]) });
        const paintCards = redraw.paint;

        function drawCards() {
            // the control that had the focus keeps it, or its card's head does when the control is gone
            const at = cardList.contains(document.activeElement) ? document.activeElement : null;
            const atKey = at && at.closest('.az-card').dataset.key;
            const atClass = at && ['az-col-op', 'az-card__more', 'az-card__head'].find((c) => at.classList.contains(c));
            for (const card of cards) card.destroy();
            const el = makeDom(document).el;
            cards = view.columns().map((column, index) => {
                const key = getColumnKey(column);
                const name = getColumnDisplayName(column);
                const state = stateOf(TableColumns.entry(id, column));
                const controls = [];
                if (state.op) {
                    controls.push(el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-col-op', data: { op: state.op },
                        aria: { label: `${OP_LABELS[state.op]} ${name}` }, on: { click: () => view.run(state.op, column) } }, OP_LABELS[state.op]));
                }
                const card = createEntityCard({ el, index, title: shortColumnName(name), headTitle: state.why ? `${name}: ${state.why}` : name, onMove: (from, to) => view.move(getColumnKey(view.columns()[from]), to),
                    rename: { label: name, active: naming && naming.key === key ? naming.text : null, onSave: (text) => view.rename(key, text),
                        onDraft: (text) => { naming = text === null ? null : { key, text }; } }, missing: !!state.failed || state.op === 'remove',
                    summary: [typeWord(column), state.text].filter(Boolean).join(' \u00b7 '), dragType: `az-column-${id}`, controls,
                    menu: { items: view.itemsOf(column, { list: true }).filter((i) => i.op !== 'rename'), label: `${name}: column menu`, onOp: (op) => view.run(op, column) }, onMenuClose: redraw.menuClosed });
                card.element.dataset.key = key;
                if (state.fraction !== null && state.fraction !== undefined) {
                    card.element.classList.add('az-col-progress');
                    card.element.style.setProperty('--az-col-done', `${Math.round(100 * state.fraction)}%`);
                }
                return card;
            });
            cardList.replaceChildren(...cards.map((c) => c.element));
            if (atKey) {
                const card = cardList.querySelector(`.az-card[data-key="${CSS.escape(atKey)}"]`);
                if (card) (card.querySelector(`.${atClass}`) || card.querySelector('.az-card__head')).focus({ preventScroll: true });
                else list.field.focus({ preventScroll: true });
            }
        }

        /** A provider's list is the columns the table has of it, so it is made anew when they change (the other lists only tick). */
        const listedOfProvider = () => (current().provider ? JSON.stringify(view.columns().filter((c) => c.type === current().id).map(getColumnKey)) : null);
        let had = view.columns().length;
        let listed = null;
        const repaint = () => {
            timer = null;
            if (closed || !list) return;
            paintCards();
            if (listed !== listedOfProvider()) { listed = listedOfProvider(); list.setGroups(groups()); } else list.refresh();
            const n = view.columns().length;
            if (n > had) cardList.lastElementChild?.scrollIntoView({ block: 'nearest' });
            had = n;
            ctl.update();
        };
        const later = () => { if (!timer) timer = setTimeout(repaint, 30); };
        const offView = view.on(repaint);
        const offStore = TableColumns.on((tableId) => { if (tableId === id) later(); });
        const offered = () => { if (!closed && list) { paintLine(); list.setGroups(groups()); paintCards(); } };
        const onOffer = () => setTimeout(offered, 0);
        for (const type of OFFER_EVENTS) document.addEventListener(type, onOffer);

        DataManager.getDatasetStructure(DataManager.getCurrentDataset()).then((read) => {
            if (closed || !read) return;
            structure = read;
            if (!memory.source) memory.source = sources()[0].id;
            // the matrices are chosen before the list asks for its rows
            for (const source of ['layer', 'obsp', 'varp']) if (!memory.matrix[source]) memory.matrix[source] = matricesOf(rows, source, structure, view.columns())[0];
            list = mountTickList(listBox, {
                groups: groups(), isOn, toggle, toggleMany, label: 'Columns', fieldLabel: 'Add a column: type a name',
                placeholder: 'Add a column: type a name', rows: 7.5, foot: () => `${view.columns().length} in the table`,
                stateOf: (rowId) => { const r = ref(rowId); const have = r && r.column && held(r.column); return have ? stateOf(TableColumns.entry(id, have)).text : ''; },
                onResize: () => ctl.update()
            });
            listBox.querySelector('.az-sf-head').after(chips, lineBox);
            paintChips();
            paintLine();
            paintCards();
            ctl.update();
            if (editor) editor.focus(); else list.field.focus({ preventScroll: true });
        });

        return () => {
            closed = true;
            clearTimeout(timer);
            for (const type of OFFER_EVENTS) document.removeEventListener(type, onOffer);
            offView();
            offStore();
            redraw.destroy();
            editor?.destroy();
            if (list) list.destroy();
        };
    }

    pop = createPopover({ anchor: button, name: 'columns', title: 'Columns', wide: true, render, within: () => button.closest('.modal') });

    view.onRename((key) => {
        const column = view.columns().find((c) => getColumnKey(c) === key);
        naming = { key, text: getColumnDisplayName(column) };
        reopen();
    });
    /** From a header, or from here: the list opens with the field in place. */
    function reopen() {
        if (pop.isOpen()) pop.close();
        pop.open();
    }
    view.onEdit((key) => {
        const column = view.columns().find((c) => getColumnKey(c) === key);
        Object.assign(memory.formula, { key, name: column.name || '', text: formulaOf(column, view.columns()).text });
        memory.source = 'formula';
        reopen();
    });

    return {
        dispose() {
            offCount();
            pop.destroy();
        }
    };
}

/**
 * A table panel's columns: the edits and header menus (table-view.js) and the Columns button's list, as one.
 * @param {Object} o - table-view.js's, with `rows` and `button`
 * @returns {Object} the view, whose `dispose` lets the list go too
 */
export function mountColumns({ rows, button, ...o }) {
    const view = createTableView(o);
    const surface = createColumnsSurface({ id: o.id, rows, view, button });
    const stop = rows === 'genes' ? watchColumnNames({ id: o.id, settings: o.settings, retitle: view.retitle, on: view.on }) : () => {};
    return { ...view, dispose() { stop(); surface.dispose(); view.dispose(); } };
}
