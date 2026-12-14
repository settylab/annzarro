/**
 * Cell Grouping panel (UX 2, GRP-1 to GRP-4, GRP-7, GRP-8, GRP-10, GRP-11, GRP-13 to GRP-16, SHR-12, PER-1, PER-5).
 *
 * A grouping is a named recipe of factors that outlives its panel, as a signature does: it is its panel, open or
 * closed, and a link, a panel set and a history entry carry it as configuration only (PER-1). The recipe is
 * utils/cell-grouping.js `normalizeGrouping`'s; the panel's configuration is its title and the recipe's fields.
 *
 * Zones, top to bottom (UX 2.1): the status (panels/cell-grouping/status.js), the toolbar (Add factor, Methods, Settings,
 * Undo), the factors (factors.js), the groups (G9c). Nothing in the panel expands: a factor's levels or binning, Methods
 * and Settings open in pop-overs (ui/popover.js), so editing moves no box (FB-2 decision h). A grouping offers no
 * statistics (decision 31): a plot lists every statistic and layer itself, and a recipe's retired `offered` and `layers`
 * are kept as stored until the next edit drops them. Methods ▾ (cell-grouping/methods.js, decision 34) sets the
 * parameters of the statistics over a group's cells, today Expressed above (`detect_above`, outside the grouping's hash):
 * the plots that read the grouping follow it unless a measure holds its own. Every edit is one
 * undoable step. The panel watches its own
 * groups as a viewer (consumer kind `inspect`, so it is never counted as a user), through the page's group sources.
 *
 * THE PAGE'S GROUP SOURCES are utils/group-host.js `groupSources()`: one group store and one set of group sources for
 * the page, shared with every other consumer of groups.
 *
 * SEAMS for the steps after this one:
 *   G9b  the binning control (partition-options/binning-control.js) mounts in the Edit pop-over of a binned factor.
 *   G9c  PARTS.groups: `mount(host, ctx)` draws the group grid in `.cgrp-groups`; `ctx.read()` is the panel's snapshot
 *        and `ctx.filterNoGroup` whether "in no group" is open.
 *
 * It touches no DOM until init(): a closed grouping restored from a link or a panel set is constructed and never
 * initialized (PanelManager.registerClosedPanel), and is computed only when a dependant on screen needs it (PER-5).
 */
import { PanelManager } from '../panel-manager.js';
import { createPopover } from '../ui/popover.js';
import { inlineRename } from '../ui/inline-rename.js';
import { createEntityCard } from '../ui/entity-card.js';
import { DataManager } from '../data-manager.js';
import { makeDom } from './gene-set-utilities/dom.js';
import { noDatasetScreenHtml } from '../utils/no-dataset-screen.js';
import { syncControlsWithDataset } from '../utils/controls-visibility.js';
import { UndoStack } from '../utils/gene-signature.js';
import { normalizeGrouping, defaultLabelMaps, sourceName } from '../utils/cell-grouping.js';
import { factorBody } from '../utils/factor-levels.js';
import { createOverKnowledge, needsLevels, factorLimit } from '../utils/factor-limit.js';
import { storedOrder, orderFromPlot, convertKeys, settleStoredOrder, withoutInertEntries } from '../utils/grouping-order.js';
import { visibleWithoutFactors } from '../utils/group-visible.js';
import { sourceList as scoreSources, noteDatasetLayers, scorePairMenus, scorePairAfter, scoreStartPair } from '../utils/score-source.js';
import { bindPairSelects } from '../utils/pair-selects.js';
import { createMethodMenu } from '../ui/method-menu.js';
import { createAddMenu } from '../ui/add-menu.js';
import { gradedOptions } from '../utils/definitions.js';
import {
    groupSources, panelOf, typeOf, isOpen, titleOfPanel, cycleIds, hasGene, loadStructure, structureNow, structureRead, resetStructure,
    sourceTitleOf
} from '../utils/group-host.js';
import { registerReferences, usersOf } from '../utils/panel-references.js';
import { stableStringify } from '../utils/url-history.js';
import { linkKb, LIST_NOTICE_KEYS } from '../utils/link-size.js';
import { VOCABULARY } from '../utils/vocabulary.js';
import { RESERVED } from '../utils/level-id.js';
import {
    groupingReferences, missingFactors, obsmWidth, obsmKeys, obspKeys, layerList, factorKind, columnFactor, geneFactor,
    scoreFactor, tableFactor, groupingFactor, neighborsFactor, addFactorRefusal, referenceChoices, moveFactor,
    duplicateFactor, removeFactor, factorTitle, factorSummary, levelPreview, tickLevel, tickAll, tickNone,
    renameLevel, setRest, levelRows, withFactorRule, canSwitchToGrouping, groupingOfFactor, useGroupingFor,
    switchRefusal, SCORE_SOURCE, GROUP_SOURCE, TABLE_SOURCE
} from './cell-grouping/factors.js';
import { levelParts, swappedList, groupsOrderPatch, createOverEditor, overLink } from './cell-grouping/level-editor.js';
import { orderField as orderFieldOf } from './cell-grouping/order-field.js';
import { describeStatus, smallLine, noGroupReasons } from './cell-grouping/status.js';
import { progressBar, paintProgress, barAfterS } from '../utils/source-notices.js';
import { GROUP_GRID } from './cell-grouping/group-grid.js';
import { factorColorsSection, levelSwatch, groupColorsSection, withOverride } from './cell-grouping/colours.js';
import { factorColours, withDefaultColours } from '../utils/grouping-colours.js';
import { mountBinningControl } from './partition-options/binning-control.js';
import { usedByText } from '../utils/panel-users.js'; import { createDrawFailure } from '../utils/draw-failure.js';
import { createCellMethods } from './cell-grouping/methods.js';
import { methodsUsedBy } from '../utils/group-statistics.js';
import {
    settingsSummary, thresholdProblem, separatorProblem, smallOf, separatorOf, storedSeparator, storedSmall, smallModeWord
} from './cell-grouping/settings.js';

const TYPE = 'cell-grouping';
const DEFAULT_TITLE = 'Grouping 1';
/** Keys of a configuration that are the panel's own, not the recipe's. */
const PANEL_KEYS = ['id', 'title', 'controlsVisible', '_closed', 'active'];
/** Recipe fields decision 31 retired: read as stored, dropped by the next edit. */
const RETIRED_FIELDS = Object.freeze(['offered', 'layers']);

registerReferences(TYPE, groupingReferences);

/**
 * The parts later steps draw into the panel: `{mount(host, ctx) -> {update(), destroy()}}` or null.
 * @type {{groups: ?Object}}
 */
// export-unused-ok: G9c mounts the group grid here
export const PARTS = { groups: null };
PARTS.groups = GROUP_GRID;

/**
 * Go to a grouping's list: open its panel beside `nextTo` when it is closed (the same id, so everything that names it keeps
 * meaning it), scroll it into view and focus the first row of its groups. The cards of a factor and both plots use it (UX 5.2:
 * Edit names and order…, Open grouping).
 * @param {string} panelId - the grouping's panel id
 * @param {string|null} [nextTo] - the panel the request came from, for a reopened panel's place
 * @returns {boolean} false when there is no such grouping
 */
// export-unused-ok: the factor editor (C3) and the Count and Cell-Gene plots (D, E) call it
export function focusGroupList(panelId, nextTo = null) {
    const found = panelId ? PanelManager.getPanel(panelId) : null;
    if (!found || found.getType() !== TYPE) return false;
    const panel = PanelManager.getActivePanels().includes(found) ? found : PanelManager.reopenClosedPanel(panelId, { nextTo });
    if (!panel || typeof panel.focusGroupList !== 'function') return false;
    panel.focusGroupList();
    return true;
}

// ================================================================================================ the views

const W = VOCABULARY.word;
const FO = VOCABULARY.factorOrder;
const fmt = (n) => Number(n).toLocaleString('en-US');

/** The job states of a grouping on its way to a result (utils/source-notices.js ON_ITS_WAY). */
const ON_ITS_WAY = Object.freeze(['estimating', 'queued', 'computing', 'updating']);
/** A recompute shorter than this shows nothing: the groups are not dimmed and no "Updating…" flashes. */
const BUSY_AFTER_MS = 300;

const ADD_ENTRIES = Object.freeze([
    { entry: 'column', label: 'Column…', source: 'obs, obsm' },
    { entry: 'gene', label: 'Gene…', source: 'layer' },
    { entry: 'score', label: 'Score…', source: 'layer' },
    { entry: 'table', label: 'Cell table…', source: 'table' },
    { entry: 'neighbors', label: 'Neighbors of a cell…', source: 'obsp' }
]);

/**
 * The factors zone: Add factor, its inline row, and one card per factor.
 * @param {Object} opts
 * @param {Object} opts.D - the DOM builder
 * @param {string} opts.id - the panel id (unique element ids)
 * @param {() => Object} opts.model - what to draw: {recipe, infos, labels: Map[], missing: Set, structure, cells,
 *   titleOf, choices: {groupings, tables, scores}, focusedGene, focusedCell, notes: Map(index -> text), refusal}
 * @param {Object} opts.on - what the user did: commit(partitionings, label), add(partitioning, label), announce(text)
 */
function createFactors({ D, id, model, on }) {
    const { el } = D;
    const fresh = new Set();            // sources of factors added in this session that have had no preview yet (SHR-15)
    const expanded = new Set();         // indexes of the factors whose Edit pop-over is open (by position, as the recipe is)
    const editors = new Map();          // index -> {btn, pop, name, body, ctl, mounts}: an Edit button and its pop-over outlive a redraw
    const openNew = new Set();          // indexes of binned factors just added: their editor opens once they are drawn (SHR-15)
    const showAll = new Set();          // cards whose long level list is shown whole
    const _over = createOverEditor({ el, DataManager, redraw: (k) => fillEditor(k), open: () => expanded, commitFactor, nameOf: (q) => factorTitle(q, model().titleOf) });      // over the level limit (3d)
    let adding = null;                  // the entry whose inline row is open
    let renaming = null;                // {index, id, draft?} of the level being renamed (draft: the text typed so far)
    let pendingLeave = null;            // leaves the field being edited, saving it: run when its pop-over closes
    let staleNow = new Set();           // the factors whose editor shows counts of an earlier reply (set when an editor is drawn)
    let focusRow = null;                // {index, id}: the level row whose rename button takes the focus after the next redraw
    const menus = [];                   // the method menus of the inline add row, destroyed when it is drawn again

    const addMenu = createAddMenu({ D, id, label: 'Add factor ▾', entries: () => ADD_ENTRIES.map(({ entry, label, source }) => ({ value: entry, label, source })),
        onPick: (entry) => openRow(entry) });
    const addBtn = addMenu.button;
    const addWrap = addMenu.element;
    const addRow = el('div', { class: 'cgrp-addrow', hidden: true });
    const list = el('ul', { class: 'az-cards', role: 'list', aria: { label: VOCABULARY.plural.factor } });
    const addElement = el('div', { class: 'cgrp-addzone' }, addWrap, addRow);
    const closeMenu = () => addMenu.close();

    // ------------------------------------------------------------------ the inline row of an entry

    function option(value, text, extra = {}) {
        const o = el('option', { value, text });
        if (extra.disabled) { o.disabled = true; o.title = extra.title || ''; }
        return o;
    }

    function select(cls, label, options) {
        return el('select', { class: `form-select form-select-sm ${cls}`, aria: { label } }, options);
    }

    function openRow(entry) {
        closeMenu();
        adding = entry;
        paintRow();
    }

    function closeRow() {
        adding = null;
        paintRow();
        addBtn.focus();
    }

    function paintRow() {
        for (const old of menus.splice(0)) old.destroy();       // the row's method menus (their pop-overs) go with it
        D.clear(addRow);
        addRow.hidden = !adding;
        if (!adding) return;
        const m = model();
        const s = m.structure || {};
        const note = el('div', { class: 'cgrp-addrow__note', role: 'status' });
        const ok = el('button', { type: 'button', class: 'btn btn-sm btn-primary cgrp-addrow__ok' }, 'Add');
        const cancel = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgrp-addrow__cancel', on: { click: closeRow } }, 'Cancel');
        const parts = [];
        let make = null;
        let validate = () => null;
        if (adding === 'column') {
            const type = select('cgrp-addrow__type', 'Source type', [option('obs', 'obs'), option('obsm', 'obsm')]);
            const key = select('cgrp-addrow__key', 'Column', []);
            const column = select('cgrp-addrow__column', 'Dimension', []);
            const fill = () => {
                D.clear(key);
                if (type.value === 'obs') {
                    const index = (s.obs && s.obs.index) || '_index';
                    for (const c of ((s.obs && s.obs.columns) || []).filter((c) => c !== '_index' && c !== index)) key.appendChild(option(c, c));
                    key.appendChild(option(index, `${index} (cell names)`));      // one group per cell, as the cell-name column of a subset of at most 2,000 cells
                    const groupings = referenceChoices(m.self, m.choices.groupings);
                    if (groupings.length) {
                        const og = el('optgroup', { label: 'Groupings' });
                        for (const g of groupings) og.appendChild(option(`${GROUP_SOURCE}:${g.id}`, g.title, { disabled: g.disabled, title: g.reason }));
                        key.appendChild(og);
                    }
                } else {
                    for (const k of obsmKeys(s)) key.appendChild(option(k, k));
                }
                fillColumn();
            };
            const fillColumn = () => {
                D.clear(column);
                column.hidden = type.value !== 'obsm';
                if (type.value !== 'obsm') return;
                const width = obsmWidth(s, key.value) || 0;
                for (let i = 0; i < width; i++) column.appendChild(option(String(i), String(i)));
            };
            type.addEventListener('change', fill);
            key.addEventListener('change', fillColumn);
            fill();
            parts.push(type, key, column);
            make = () => {
                if (key.value.startsWith(`${GROUP_SOURCE}:`)) {
                    const pid = key.value.slice(GROUP_SOURCE.length + 1);
                    return { p: groupingFactor(pid), label: `add factor ${m.titleOf({ type: GROUP_SOURCE, key: pid }) || pid}` };
                }
                const p = columnFactor(s, type.value, key.value, column.value);
                return { p, label: `add factor ${factorTitle(p, m.titleOf)}` };
            };
            validate = () => (key.value ? null : 'Choose a column.');
        } else if (adding === 'gene') {
            const layer = select('cgrp-addrow__key', 'Layer', ['X', ...layerList(s)].map((l) => option(l, l)));
            const gene = el('input', { type: 'text', class: 'form-control form-control-sm cgrp-addrow__gene', placeholder: 'Gene',
                autocomplete: 'off', spellcheck: 'false', aria: { label: 'Gene' } });
            parts.push(layer, gene);
            if (m.focusedGene) {
                parts.push(el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgrp-addrow__focused',
                    on: { click: () => { gene.value = m.focusedGene; } } }, `Use focused gene ${m.focusedGene}`));
            }
            make = () => ({ p: geneFactor(layer.value, gene.value.trim()), label: `add factor ${gene.value.trim()}` });
            validate = () => (!gene.value.trim() ? 'Type a gene.' : m.hasGene(gene.value.trim()) ? null : `${gene.value.trim()} is not in this dataset.`);
        } else if (adding === 'score') {
            const scores = referenceChoices(m.self, m.choices.scores);
            const src = select('cgrp-addrow__key', 'Score', scores.map((c) => option(c.id, c.title, { disabled: c.disabled, title: c.reason })));
            // decision 31: the method, then the layer, each listing every entry; an impossible pair is disabled with its reason
            // the method is the shared method menu (ui/method-menu.js), its list the score family's, graded for the pair held
            let pair = null;
            const method = createMethodMenu({ label: 'Method', axis: 'add-factor',
                methods: () => (pair ? gradedOptions('score', scorePairMenus(src.value, pair.value()).methods, pair.value().method) : null),
                onPick: (value) => pair.pick('method', value) });
            method.button.className += ' cgrp-addrow__column cgrp-addrow__method';
            menus.push(method);
            const layer = select('cgrp-addrow__layer', 'Layer', []);
            const first = scores.find((c) => !c.disabled);
            if (first) src.value = first.id;
            noteDatasetLayers(['X', ...layerList(s)]);
            pair = bindPairSelects({
                layer, note, onPaint: () => method.update(),
                start: () => scoreStartPair(src.value),
                menus: (p) => scorePairMenus(src.value, p),
                after: (changed, value, p) => scorePairAfter(src.value, changed, value, p)
            });
            src.addEventListener('change', () => pair.reset());
            method.update();       // the first paint came before the pair existed
            parts.push(src, method.button, layer);
            make = () => {
                const p = pair.value();
                return { p: scoreFactor(src.value, p.method, p.layer), label: `add factor ${m.titleOf({ type: SCORE_SOURCE, key: src.value }) || src.value}` };
            };
            validate = () => (!scores.length ? 'There is no gene signature or gene table to score.'
                : !src.value || (src.selectedOptions[0] && src.selectedOptions[0].disabled) ? 'Choose a score.' : null);
        } else if (adding === 'table') {
            const tables = referenceChoices(m.self, m.choices.tables);
            const src = select('cgrp-addrow__key', 'Cell table', tables.map((c) => option(c.id, c.title, { disabled: c.disabled, title: c.reason })));
            const first = tables.find((c) => !c.disabled);
            if (first) src.value = first.id;
            parts.push(src);
            make = () => ({ p: tableFactor(src.value), label: `add factor in ${m.titleOf({ type: TABLE_SOURCE, key: src.value }) || src.value}` });
            validate = () => (!tables.length ? 'There is no cell table.'
                : !src.value || (src.selectedOptions[0] && src.selectedOptions[0].disabled) ? 'Choose a table.' : null);
        } else if (adding === 'neighbors') {
            const key = select('cgrp-addrow__key', 'Matrix', [...obspKeys(s)].map((k) => option(k, k)));
            const cell = el('input', { type: 'text', class: 'form-control form-control-sm cgrp-addrow__gene', placeholder: 'Cell',
                autocomplete: 'off', spellcheck: 'false', aria: { label: 'Cell' } });
            parts.push(key, cell);
            if (m.focusedCell) {
                parts.push(el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgrp-addrow__focused',
                    on: { click: () => { cell.value = m.focusedCell; } } }, 'Use focused cell'));
            }
            make = () => ({ p: neighborsFactor(key.value, cell.value.trim()), label: `add factor neighbors of ${cell.value.trim()}` });
            validate = () => (!key.value ? 'This dataset has no obsp matrix.' : !cell.value.trim() ? 'Type a cell.' : null);
        }
        const refusal = addFactorRefusal(m.recipe);
        ok.addEventListener('click', () => {
            const why = refusal || validate();
            note.textContent = why || '';
            if (why) return;
            const { p, label } = make();
            if (p.binning) { openNew.add(m.recipe.partitionings.length); fresh.add(stableStringify(p.source)); }
            adding = null;
            paintRow();
            on.add(p, label);
        });
        addRow.append(el('div', { class: 'cgrp-addrow__controls' }, ...parts, ok, cancel), note);
        addRow.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); closeRow(); } });
        const firstControl = addRow.querySelector('select, input');
        if (firstControl) firstControl.focus();
    }

    // ------------------------------------------------------------------ the cards

    function commitFactor(i, p, label) {
        const list = [...model().recipe.partitionings];
        list[i] = p;
        on.commit(list, label);
    }

    /** New levels [Start ticked | Start unticked]: one undo step, the picture kept (utils/plot-levels.js `swapTo`; level-editor.js). */
    function swapMode(i, fixed) {
        const m = model();
        const made = swappedList(m.recipe.partitionings, m.infos[i], i, fixed);
        if (made) on.commit(made.list, made.label, made.opts);
    }

    function moveTo(i, j, name) {
        const n = model().recipe.partitionings.length;
        if (j < 0 || j >= n) return;
        closeEditors();
        on.commit(moveFactor(model().recipe.partitionings, i, j), `move factor ${name}`);
        on.announce(`${name} moved to position ${j + 1} of ${n}`);
        const head = list.querySelector(`.az-card[data-index="${j}"] .az-card__head`);
        if (head) head.focus();
    }

    /** The card button of a factor that is a grouping (UX 3.2): it goes to that grouping's groups. */
    function openButton(p) {
        const title = model().titleOf(p.source) || p.source.key;
        return el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-card__open', title: FO.openGroupingHelp(title),
            on: { click: () => on.openGrouping(p.source.key) } }, FO.openGrouping);
    }

    /** The items of a factor's ⋯ menu (the entity card draws it). */
    function cardMenuItems(i, n, kind, missing = false) {
        return [
            ...(kind === 'grouping' && !missing ? [{ op: 'open-grouping', label: FO.openGrouping, disabled: false }] : []),
            { op: 'up', label: 'Move up', disabled: i === 0 }, { op: 'down', label: 'Move down', disabled: i === n - 1 },
            { op: 'duplicate', label: 'Duplicate', disabled: !!addFactorRefusal(model().recipe) },
            ...(kind === 'categorical' || kind === 'table' ? [{ op: 'rename', label: 'Rename levels…', disabled: false }] : []), { op: 'remove', label: 'Remove', disabled: false }
        ];
    }

    function runOp(op, i, name) {
        const ps = model().recipe.partitionings;
        if (op === 'open-grouping') on.openGrouping(ps[i].source.key);
        else if (op === 'up') moveTo(i, i - 1, name);
        else if (op === 'down') moveTo(i, i + 1, name);
        else if (op === 'duplicate') { closeEditors(); on.commit(duplicateFactor(ps, i, model().structure), `duplicate factor ${name}`); }
        else if (op === 'remove') {
            closeEditors();
            on.commit(removeFactor(ps, i), `remove factor ${name}`, { said: `Removed ${W.factor} ${name}.` });
        } else if (op === 'rename') {
            const entry = editors.get(i);
            if (!entry) return;
            // opened after the click that asked for it has finished: a click the pop-over's own anchor does not take is outside it
            setTimeout(() => {
                if (!entry.pop.isOpen()) entry.pop.open();
                const first = entry.body && entry.body.querySelector('.cgrp-level__rename');
                if (first) first.focus();
            }, 0);
        }
    }

    function levelList(i, p, info, defaults) {
        const rows = levelRows(p, info, defaults);
        const total = rows.length;
        const LONG = 50;
        const cut = !showAll.has(i) && total > LONG;
        const ul = el('ul', { class: 'cgrp-levels', role: 'list', aria: { label: VOCABULARY.plural.level } });
        for (const r of cut ? rows.slice(0, LONG) : rows) ul.appendChild(levelRow(i, p, info, r));
        const out = [ul];
        if (cut) {
            out.push(el('button', { type: 'button', class: 'btn btn-sm btn-link cgrp-levels__more',
                on: { click: () => { showAll.add(i); paint(); } } }, `… ${fmt(total - LONG)} more`));
        }
        return out;
    }

    /** Whether a level row has a rename button. */
    function canRename(p, r) {
        return r.tickable || r.id === RESERVED.other || r.id === RESERVED.na || factorKind(p) === 'table' || factorKind(p) === 'binned';
    }

    const RENAME_HINT = 'Enter saves, Escape cancels, Tab saves and moves to the next level.';

    /**
     * The row whose name is being edited. Every way out is a rule: Enter saves and leaves the field; Escape cancels and leaves
     * it (the pop-over's own Escape stands aside for a field marked `data-az-own-escape`, so a second Escape closes the pop-over);
     * Tab saves and edits the next level's name (Shift+Tab the previous); leaving the field by a click or by closing saves.
     * After a way out the focus is on the row's rename button, never in a new edit.
     */
    function editedRow(i, p, info, r, li, count) {
        const mine = renaming;
        let finished = false;
        /** Leave the field: `keep` saves it, `move` (a level id) starts the next edit, else the focus goes to the row's button. */
        const leave = (keep, text, move = null) => {
            if (finished) return;
            finished = true;
            pendingLeave = null;
            const started = renaming === mine;          // a click on another level's ✎ may have started its edit already
            if (started) renaming = move ? { index: i, id: move } : null;
            if (!move && started) focusRow = { index: i, id: r.id };
            const next = renameLevel(p, r.id, text, defaultsOf(i).get(r.id));
            if (keep && JSON.stringify(next) !== JSON.stringify(p)) commitFactor(i, next, `rename level ${r.was || r.label}`);
            else paint();
        };
        const neighbour = (by) => {
            const rows = levelRows(p, info, defaultsOf(i)).filter((x) => canRename(p, x));
            const at = rows.findIndex((x) => x.id === r.id);
            return rows[at + by] ? rows[at + by].id : null;
        };
        // the level's own color beside its name (the same picker and the same override as the swatch of its row): naming and coloring in one place
        const colour = colorsOf(i).get(r.id);
        const swatch = colour ? levelSwatch({ D, id: r.id, label: r.label, colour, pick: (css) => commitFactor(i, withOverride(p, r.id, css), `color level ${r.label}`) }) : null;
        if (swatch) {
            swatch.title = `Color of ${r.label} (Alt+C)`;
            swatch.setAttribute('aria-keyshortcuts', 'Alt+C');
        }
        // the shared editor (ui/inline-rename.js) owns the field, ✓ and ✕ and every way out; this decides what saving does
        const rename = inlineRename({ el, swatch, value: mine.draft !== undefined ? mine.draft : r.label, onInput: (text) => { mine.draft = text; },
            classes: { input: 'form-control form-control-sm cgrp-level__name', ok: 'btn btn-sm btn-outline-success cgrp-level__ok', cancel: 'btn btn-sm btn-outline-secondary cgrp-level__cancel' },
            labels: { field: `New name for ${r.label}`, ok: `Save the new name for ${r.label}`, cancel: `Cancel renaming ${r.label}`, hint: RENAME_HINT },
            onSave: (text, move) => leave(true, text, move ? neighbour(move) : null), onCancel: () => leave(false, '') });
        const { input, ok, cancel } = rename;
        pendingLeave = () => rename.save();
        rename.attach(li);
        li.classList.add('cgrp-level--editing');
        li.append(...(swatch ? [swatch] : []), input, ok, cancel, count);
        setTimeout(() => { if (input.isConnected) { input.focus(); input.select(); } }, 0);
        return li;
    }

    function levelRow(i, p, info, r) {
        const count = el('span', { class: `cgrp-level__n${staleNow.has(i) ? ' is-stale' : ''}`, text: r.n === null ? '' : fmt(r.n),
            title: staleNow.has(i) ? 'Counts as last computed; they update when the groups are ready.' : undefined });
        const label = el('span', { class: 'cgrp-level__label', text: r.label, title: r.was ? `Was: ${r.was}` : undefined });
        const li = el('li', { class: 'cgrp-level', data: { id: r.id } });
        if (renaming && renaming.index === i && renaming.id === r.id) return editedRow(i, p, info, r, li, count);
        if (r.tickable) {
            const box = el('input', { type: 'checkbox', checked: r.ticked, aria: { label: r.label } });
            box.addEventListener('change', () => commitFactor(i, tickLevel(p, info, r.id, box.checked), `${box.checked ? 'tick' : 'untick'} ${r.label}`));
            li.append(el('label', { class: 'cgrp-level__tick' }, box, label));
        } else {
            li.append(label);
        }
        li.append(count);
        // the level's color (utils/grouping-colours.js): a swatch that opens the browser's color picker
        const colour = colorsOf(i).get(r.id);
        if (colour) li.append(levelSwatch({ D, id: r.id, label: r.label, colour, pick: (css) => commitFactor(i, withOverride(p, r.id, css), `color level ${r.label}`) }));
        if (canRename(p, r)) {
            li.append(el('button', { type: 'button', class: 'btn btn-sm btn-link cgrp-level__rename', title: `Rename ${r.label}`,
                aria: { label: `Rename ${r.label}` }, on: { click: () => { renaming = { index: i, id: r.id }; paint(); } } }, '✎'));
        }
        return li;
    }

    function defaultsOf(i) {
        return model().labels[i] || new Map();
    }

    /** Factor i's colors as the recipe has them now: level id to colour (no reserved level, no level not drawn). */
    function colorsOf(i) {
        const p = model().recipe.partitionings[i];
        const info = model().infos[i];
        return p && info ? factorColours(p, info, info.levels) : new Map();
    }

    function categoricalBody(i, p, info) {
        const defaults = defaultsOf(i);
        const lim = factorKind(p) === 'categorical' ? factorLimit(p, model().overKnown) : null;
        if (lim && lim.over) return _over.body(i, p, lim);          // over the level limit (3d): the column's names are read alone, there is no reply to list them from
        if (!info) return [el('div', { class: 'az-card__wait', text: 'Levels follow once the groups are computed.' })];
        const name = factorTitle(p, model().titleOf);
        const restName = `cgrp-rest-${id}-${i}`;
        const rest = (value, text) => el('label', { class: 'cgrp-rest-opt az-pop-check' },
            el('input', { type: 'radio', class: 'cgrp-rest', name: restName, value, checked: (p.rest === 'exclude') === (value === 'exclude'),
                on: { change: () => commitFactor(i, setRest(p, value), value === 'exclude' ? 'leave unticked levels out' : 'group unticked levels') } }), ` ${text}`);
        const lv = levelParts({ el, i, p, info, defaults, commitFactor, swapMode });
        return [
            ...orderField(i, p, factorKind(p)),
            el('div', { class: 'cgrp-levels__head az-pop-help' }, el('span', { text: 'Levels' }), el('span', { class: 'cgrp-levels__cells', text: 'cells' })),
            ...lv.top,
            ...levelList(i, p, info, defaults),
            ...lv.absent,
            el('div', { class: 'cgrp-rest-row az-pop-field az-pop-field--block', role: 'radiogroup', aria: { label: 'Unticked levels' } },
                el('span', { class: 'az-pop-field__label', text: 'Unticked levels' }),
                el('span', { class: 'az-pop-field__control az-pop-field__control--stack' },
                    rest('other', `Group as '${VOCABULARY.phrase.other(name)}'`), rest('exclude', 'Leave out of all groups'))),
            el('div', { class: 'cgrp-levels__actions az-pop-buttons' },
                el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', on: { click: () => commitFactor(i, tickAll(p, info), 'tick all levels') } }, 'Tick all'),
                el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', on: { click: () => commitFactor(i, tickNone(p, info), 'tick no level') } }, 'Tick none')),
            ...lv.mode
        ];
    }

    // ------------------------------------------------------------------ a factor's order (UX 3.1)

    /** Write a rule of factor i as one undo step; no group is recomputed and nothing is requested. */
    function writeRule(i, rule, toggled = false) {
        const made = withFactorRule(model().recipe, i, rule, { toggled });
        if (made) on.commit(made.partitionings, made.label);
    }

    const orderField = (i, p, kind) => orderFieldOf({ el, id, model, writeRule }, i, p, kind);

    /** Edit names and order…, with its help, at the foot of the Levels section: offered for a categorical column of 2+ factors. */
    function switchFoot(i, p) {
        const m = model();
        if (!canSwitchToGrouping(m.recipe, i)) return null;
        const name = factorTitle(p, m.titleOf);
        const refusal = on.switchRefusal(i);
        const help = el('div', { class: 'cgrp-tograp-help az-pop-help', id: `cgrp-tograp-${id}-${i}`, text: refusal || FO.linkHelp(name) });
        const link = el('button', { type: 'button', class: 'btn btn-sm btn-link cgrp-tograp', disabled: !!refusal, title: refusal || FO.linkHelp(name),
            aria: { describedby: help.id }, on: { click: () => { closeEditors(); on.switchToGrouping(i); } } }, FO.link);
        return el('div', { class: 'az-pop-section__foot cgrp-tograp-foot' }, link, help);
    }

    function tableBody(i, p, info) {
        const m = model();
        const title = m.titleOf(p.source) || p.source.key;
        const defaults = defaultsOf(i);
        const rows = info ? levelRows(p, info, defaults) : [];
        const keep = el('input', { type: 'checkbox', class: 'cgrp-keepout', checked: p.rest !== 'exclude',
            on: { change: () => commitFactor(i, setRest(p, keep.checked ? 'other' : 'exclude'), keep.checked ? 'keep cells not in the table' : 'leave cells not in the table out') } });
        return [
            el('ul', { class: 'cgrp-levels', role: 'list' }, rows.map((r) => levelRow(i, p, info, r))),
            el('label', { class: 'cgrp-keepout-row az-pop-check' }, keep, ` Keep cells ${VOCABULARY.phrase.notInTable(title)} as a ${W.level}`),
            el('div', { class: 'az-card__follows az-pop-help' }, `Follows the table's filter. `,
                el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgrp-open', on: { click: () => on.open(p.source.key) } }, 'Open table'))
        ];
    }

    function binnedBody(i, p, info, entry) {
        const host = el('div', { class: 'cgrp-binning' });
        const defaults = defaultsOf(i);
        const rows = info ? levelRows(p, info, defaults) : [];
        const levels = el('ul', { class: `cgrp-levels cgrp-bins${staleNow.has(i) ? ' is-stale' : ''}`, role: 'list' }, rows.map((r) => levelRow(i, p, info, r)));
        const mark = stableStringify(p.source);
        entry.mounts.push(mountBinningControl(host, { partitioning: p, info, levels, fresh: fresh.has(mark), settled: () => fresh.delete(mark),
            titleOf: model().titleOf, cells: model().cells, commit: (next, label) => commitFactor(i, next, label),
            position: i, aboveLeaves: model().recipe.partitionings.slice(0, i).some((q) => q.rest === 'exclude') }));
        return [host];
    }

    // ------------------------------------------------------------------ the Edit pop-over of a factor

    /** The pop-over's content for factor i, now: its levels, its bins, or a table's two levels. */
    function editorBody(i, entry) {
        const m = model();
        staleNow = m.stale;
        const p = m.recipe.partitionings[i];
        if (!p) return [];
        const info = m.infos[i] || null;
        const kind = factorKind(p);
        const body = kind === 'categorical' || kind === 'grouping' ? categoricalBody(i, p, info)
            : kind === 'table' ? tableBody(i, p, info) : binnedBody(i, p, info, entry);
        const levelsSection = el('details', { class: 'az-pop-section', data: { section: 'levels' }, open: true },
            el('summary', { class: 'az-pop-section__title', text: kind === 'binned' ? 'Bins' : 'Levels' }),
            el('div', { class: 'az-pop-section__body' }, ...body),
            ...(kind === 'categorical' && info ? [switchFoot(i, p)].filter(Boolean) : []));
        const sections = [levelsSection];
        if (info) {
            sections.push(factorColorsSection({ D, p, info, kind, name: factorTitle(p, m.titleOf), commit: (next, label) => commitFactor(i, next, label) }));
        }
        return [el('div', { class: 'az-pop-options cgrp-editor' }, ...sections)];
    }

    /** Draw the open pop-over of factor i again from the recipe now (every edit does), the focus kept on its place. */
    function fillEditor(i) {
        const entry = editors.get(i);
        if (!entry || !entry.body) return;
        const body = entry.body;
        const focusables = () => [...body.querySelectorAll('input, button, select')].filter((e) => !e.disabled);
        const at = focusables().indexOf(document.activeElement);
        for (const mounted of entry.mounts.splice(0)) if (mounted && mounted.destroy) mounted.destroy();
        D.clear(body);
        const nodes = editorBody(i, entry);
        if (!nodes.length) { entry.ctl.close(); return; }
        body.append(...nodes);
        if (focusRow && focusRow.index === i) {
            const button = body.querySelector(`.cgrp-level[data-id="${CSS.escape(focusRow.id)}"] .cgrp-level__rename`);
            focusRow = null;
            if (button) button.focus({ preventScroll: true });
        } else if (at >= 0) { const again = focusables()[at]; if (again) again.focus({ preventScroll: true }); }
        entry.ctl.update();
    }

    /** The Edit button of factor i and its pop-over, made once and kept while the factor's kind stays. */
    function editorOf(i, kind, name) {
        const popName = kind === 'binned' ? 'binning' : 'levels';
        let entry = editors.get(i);
        if (entry && entry.name !== popName) { entry.pop.destroy(); editors.delete(i); entry = null; }
        if (entry) return entry;
        const btn = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-card__edit', data: { index: i } },
            'Edit ', el('span', { aria: { hidden: 'true' }, text: '▾' }));
        entry = { btn, name: popName, body: null, ctl: null, mounts: [], pop: null };
        entry.pop = createPopover({
            anchor: btn, name: popName, title: `${kind === 'binned' ? 'Bins of' : 'Levels of'} ${name}`, wide: true,
            render: (body, ctl) => {
                entry.body = body;
                entry.ctl = ctl;
                expanded.add(i);
                fillEditor(i);
                if (on.wants) on.wants();
                return () => {
                    if (pendingLeave) pendingLeave();          // a name being edited is saved by closing
                    renaming = null;
                    focusRow = null;
                    for (const mounted of entry.mounts.splice(0)) if (mounted && mounted.destroy) mounted.destroy();
                    entry.body = entry.ctl = null;
                    expanded.delete(i);
                };
            }
        });
        editors.set(i, entry);
        return entry;
    }

    function closeEditors() {
        for (const entry of editors.values()) if (entry.pop.isOpen()) entry.pop.close('api');
    }

    const cards = [];       // the entity cards on the page now: their menus are destroyed when the list is drawn again

    function card(i, p, n) {
        const m = model();
        const info = m.infos[i] || null;
        const missing = m.missing.has(i);
        const kind = factorKind(p);
        const name = factorTitle(p, m.titleOf);
        const edit = editorOf(i, kind, name);
        const open = kind === 'grouping' && !missing ? openButton(p) : null;
        edit.btn.setAttribute('aria-label', `Edit ${name}`);
        edit.btn.className = 'btn btn-sm btn-outline-secondary az-card__edit';
        const note = m.notes.get(i) || (missing ? 'Replace or remove it: nothing is computed until then.' : '');
        const made = createEntityCard({ el, index: i, kind, missing, note, dragType: 'text/x-cgrp-factor',
            title: factorTitle(p, m.titleOf, missing), summary: factorSummary(p, info), preview: levelPreview(info, mergedLabels(p, i)),
            controls: [open, overLink({ el, p, known: m.overKnown, open: () => edit.btn.click() }), edit.btn].filter(Boolean), onOpen: () => edit.btn.click(),
            onMove: (from, to) => moveTo(from, to, factorTitle(model().recipe.partitionings[from], model().titleOf)),
            menu: { label: `More for ${name}`, items: cardMenuItems(i, n, kind, missing), onOp: (op) => runOp(op, i, name) } });
        cards.push(made);
        return made.element;
    }

    /** The labels a card shows: the user's renames over the defaults. */
    function mergedLabels(p, i) {
        const out = new Map(defaultsOf(i));
        for (const [k, v] of Object.entries(p.labels || {})) out.set(k, v);
        return out;
    }

    function paint() {
        const m = model();
        const n = m.recipe.partitionings.length;
        for (const k of [...editors.keys()]) {
            if (k < n) continue;
            editors.get(k).pop.destroy();
            editors.delete(k);
        }
        const refusal = addFactorRefusal(m.recipe);
        addBtn.disabled = !!refusal;
        addBtn.title = refusal || '';
        // a card's own buttons keep the focus across the redraw (Escape from its pop-over leaves it on Edit)
        const had = list.contains(document.activeElement) ? document.activeElement : null;
        const hadAt = had ? { card: had.closest('.az-card'), cls: ['az-card__head', 'az-card__more'].find((c) => had.classList.contains(c)) } : null;
        const hadIndex = hadAt && hadAt.card ? hadAt.card.dataset.index : null;
        for (const old of cards.splice(0)) old.destroy();
        D.clear(list);
        m.recipe.partitionings.forEach((p, i) => list.appendChild(card(i, p, n)));
        list.hidden = !n;
        if (had && had.isConnected) had.focus({ preventScroll: true });
        else if (hadAt && hadAt.cls && hadIndex !== null) {
            const again = list.querySelector(`.az-card[data-index="${hadIndex}"] .${hadAt.cls}`);
            if (again) again.focus({ preventScroll: true });
        }
        if (addMenu.isOpen()) addMenu.paint();
        // an open pop-over shows the recipe now; a factor just added opens its own
        for (const [i, entry] of editors) if (entry.pop.isOpen()) fillEditor(i);
        for (const i of [...openNew]) {
            const entry = editors.get(i);
            if (!entry) continue;
            openNew.delete(i);
            setTimeout(() => { if (!entry.pop.isOpen() && entry.btn.isConnected) entry.pop.open(); }, 0);
        }
        if (on.wants) on.wants();
    }

    /**
     * The positions of the binned factors being edited: they ask the server for their histogram (SHR-18).
     */
    function wanted() {
        const ps = model().recipe.partitionings;
        return [...expanded].filter((k) => ps[k] && ps[k].binning).sort((a, b) => a - b);
    }

    return {
        /** Add factor and its inline row: hidden with the controls. */
        addElement,
        /** The cards: they stay, one line each, when the controls are hidden. */
        listElement: list,
        wanted,
        paint,
        /** Open a factor's editor (a status action: "Choose levels of sample"). */
        expand(i) {
            const entry = editors.get(i);
            // after the click on the status action has finished: that click is outside the pop-over, which would close it
            if (entry) setTimeout(() => { if (!entry.pop.isOpen()) entry.pop.open(); }, 0);
        },
        closeMenus() {
            closeMenu();
        },
        destroy() {
            addMenu.destroy();
            for (const old of cards.splice(0)) old.destroy();
            for (const entry of editors.values()) {
                entry.pop.destroy();
                for (const mounted of entry.mounts.splice(0)) if (mounted && mounted.destroy) mounted.destroy();
            }
            editors.clear();
        }
    };
}

/**
 * @param {{D: Object, id: string, on: {action: (id: string) => void}}} opts
 */
function createStatus({ D, id, on }) {
    const { el } = D;
    const text = el('span', { class: 'cgrp-status__text' });
    const noGroup = el('button', { type: 'button', class: 'btn btn-sm btn-link cgrp-nogroup', hidden: true,
        aria: { expanded: 'false', controls: `cgrp-reasons-${id}` }, on: { click: toggleReasons } });
    const actions = el('span', { class: 'cgrp-status__actions' });
    const usedBy = el('span', { class: 'cgrp-usedby', hidden: true });
    const small = el('div', { class: 'cgrp-small', hidden: true });
    // a saved order of groups with no reply to place it on (a refused grouping, a factor this dataset lacks): it is said here, and can be dropped
    const savedOrder = el('div', { class: 'cgrp-small cgrp-savedorder', role: 'status', hidden: true });
    const reasons = el('ul', { class: 'cgrp-reasons', id: `cgrp-reasons-${id}`, hidden: true });
    const element = el('div', { class: 'cgrp-status', role: 'region', aria: { label: 'Groups', live: 'polite' } },
        el('div', { class: 'cgrp-status__row' }, text, noGroup, actions, usedBy), small, savedOrder, reasons);
    let lastReasons = [];

    // With the group grid mounted the grid is the one place the reasons show; the list stays filled (and readable) but hidden
    let reasonsOpen = false;

    function toggleReasons() {
        const open = !reasonsOpen;
        reasonsOpen = open;
        reasons.hidden = !open || !!PARTS.groups;
        noGroup.setAttribute('aria-expanded', String(open));
        if (on.toggled) on.toggled(open);
    }

    /**
     * @param {ReturnType<typeof describeStatus>} desc
     * @param {{small?: ?string, reasons?: string[], usedBy?: string, off?: ?{groups: number, cells: number, every: boolean}}} extra
     */
    function paint(desc, extra = {}) {
        element.dataset.state = desc.state;
        text.textContent = extra.off && desc.state === 'ready'
            ? `${desc.text} \u00B7 ${extra.off.every ? VOCABULARY.order.off.allOff : VOCABULARY.order.off.status(extra.off.groups, extra.off.cells)}${extra.off.only ? ` \u00B7 ${VOCABULARY.order.off.newOff}` : ''}` : desc.text;
        D.clear(actions);
        for (const a of desc.actions) {
            actions.appendChild(el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary cgrp-action', data: { action: a.id },
                on: { click: () => on.action(a.id) } }, a.label));
        }
        const n = desc.noGroup || 0;
        noGroup.hidden = !n;
        if (n) noGroup.textContent = `${fmt(n)} in no ${W.group}`;
        if (!n) { reasons.hidden = true; reasonsOpen = false; noGroup.setAttribute('aria-expanded', 'false'); }
        lastReasons = extra.reasons || [];
        D.clear(reasons);
        for (const r of lastReasons) reasons.appendChild(el('li', { text: r }));
        small.hidden = !extra.small;
        small.textContent = extra.small || '';
        usedBy.hidden = !extra.usedBy;
        usedBy.textContent = extra.usedBy || '';
        D.clear(savedOrder);
        savedOrder.hidden = !extra.savedOrder;
        if (extra.savedOrder) {
            const note = VOCABULARY.order.note;
            savedOrder.append(extra.savedOrder.kind === 'manual' ? note.noReply(extra.savedOrder.count) : note.noReplyList(extra.savedOrder.count), ' ',
                el('button', { type: 'button', class: 'btn btn-sm btn-link cgrp-savedorder__drop', aria: { label: note.dropName },
                    on: { click: () => on.dropOrder() } }, note.dropLabel));
        }
    }

    return { element, paint, isOpen: () => reasonsOpen };
}

/**
 * Settings: a toolbar button whose pop-over holds the separator, the small-group threshold and what happens to small
 * groups. The button's text names it; its title (and a hidden span) say what is set, as the folded row used to.
 * @param {{D: Object, id: string, recipe: () => Object, set: (patch: Object, label: string) => void, names: () => string[]}} opts
 *   `set` takes `{separator}`, `{small}` or `{colors}` with the defaults left out (the recipe's normaliser drops them);
 *   `names` the title of each factor, for "Color groups by"
 */
function createSettings({ D, id, recipe, set, names, preview, endPreview, factor, groups }) {
    const { el } = D;
    const summary = el('span', { class: 'cgrp-settings__summary visually-hidden' });
    const head = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgrp-settings-btn' },
        el('i', { class: 'fas fa-cog', aria: { hidden: 'true' } }), ' Settings', summary);
    const problem = el('div', { class: 'cgrp-settings__problem az-pop-error', role: 'status' });
    const separator = el('input', { type: 'text', class: 'form-control form-control-sm az-pop-text cgrp-separator', id: `cgrp-sep-${id}`,
        autocomplete: 'off', spellcheck: 'false', size: '4' });
    const threshold = el('input', { type: 'text', inputmode: 'numeric', class: 'form-control form-control-sm az-pop-num cgrp-threshold', id: `cgrp-thr-${id}`,
        autocomplete: 'off', size: '4' });
    const modeName = `cgrp-small-${id}`;
    const modes = {};
    const radio = (value) => (modes[value] = el('input', { type: 'radio', class: 'cgrp-smallmode', name: modeName, value,
        on: { change: () => setSmall({ mode: value }, `small groups ${smallModeWord(value)}`) } }));
    const collectText = el('span');
    const colors = groupColorsSection({ D, id, recipe, names, set, preview, endPreview, factor, groups });
    const field = (label, control, ...extra) => el('div', { class: 'az-pop-field' },
        el('label', { class: 'az-pop-field__label', for: control.id, text: label }), el('span', { class: 'az-pop-field__control' }, control), ...extra);
    const mode = (value, text) => el('label', { class: 'az-pop-check cgrp-smallmode-opt' }, radio(value), ` ${text}`);
    const body = el('div', { class: 'az-pop-options cgrp-settings__body', id: `cgrp-settings-${id}` },
        el('details', { class: 'az-pop-section', open: true },
            el('summary', { class: 'az-pop-section__title', text: 'Groups' }),
            el('div', { class: 'az-pop-section__body' },
                field('Separator', separator),
                field('Small groups under (cells)', threshold),
                el('div', { class: 'az-pop-field az-pop-field--block', role: 'radiogroup', aria: { label: 'Small groups' } },
                    el('span', { class: 'az-pop-field__label', text: 'Small groups' }),
                    el('span', { class: 'az-pop-field__control az-pop-field__control--stack' },
                        mode('keep', 'Keep'),
                        el('label', { class: 'az-pop-check cgrp-smallmode-opt' }, radio('collect'), ' Collect into ', collectText),
                        mode('hide', 'Hide')),
                    el('small', { class: 'az-pop-help', text: `Hide: their cells go in no ${VOCABULARY.word.group}.` })),
                problem)),
        colors.element);
    const pop = createPopover({ anchor: head, name: 'settings', title: 'Settings',
        render: (host) => { host.append(body); paint(); return () => body.remove(); } });

    function setSmall(patch, label) {
        set({ small: storedSmall({ ...smallOf(recipe()), ...patch }) }, label);
    }

    function commitThreshold() {
        const why = thresholdProblem(threshold.value);
        problem.textContent = why || '';
        if (why) { threshold.value = String(smallOf(recipe()).threshold); return; }
        const n = Number(threshold.value.trim());
        if (n !== smallOf(recipe()).threshold) setSmall({ threshold: n }, `small groups under ${n} cells`);
    }

    function commitSeparator() {
        const why = separatorProblem(separator.value);
        problem.textContent = why || '';
        const now = separatorOf(recipe());
        if (why) { separator.value = now; return; }
        if (separator.value !== now) set({ separator: storedSeparator(separator.value) }, 'change the separator');
    }

    const onKey = (commit) => (e) => { if (e.key === 'Enter') { e.preventDefault(); commit(); } };
    threshold.addEventListener('keydown', onKey(commitThreshold));
    threshold.addEventListener('change', commitThreshold);
    separator.addEventListener('keydown', onKey(commitSeparator));
    separator.addEventListener('change', commitSeparator);

    function paint() {
        const r = recipe();
        const small = smallOf(r);
        summary.textContent = settingsSummary(r);
        head.title = summary.textContent;
        if (document.activeElement !== separator) separator.value = separatorOf(r);
        if (document.activeElement !== threshold) threshold.value = String(small.threshold);
        collectText.textContent = `"${VOCABULARY.phrase.smallGroups(small.threshold)}"`;
        for (const [value, input] of Object.entries(modes)) input.checked = value === small.mode;
        colors.paint();
    }

    return { element: head, paint, destroy: () => pop.destroy() };
}

// ================================================================================================ the panel

(function () {
    /**
     * @param {HTMLElement} container
     * @param {Object} options - a saved configuration
     */
    function CellGroupingPanel(container, options = {}) {
        const _id = options.id || `${TYPE}-${Date.now()}`;
        let _title = options.title || DEFAULT_TITLE;
        let _recipe = recipeFrom(options);
        const _undo = new UndoStack();

        // derived, never saved
        let _initialized = false;
        let _dom = null;
        let D = null;
        let _handle = null;
        let _snap = null;
        let _wait = { since: 0, key: null };    // since when the page has seen the job on its way (for "Updating…" and the bar)
        let _waitTimer = null;
        let _visible = true;
        let _observer = null;
        let _missing = [];
        let _message = { text: '', undo: false };
        /** store key -> the recipe that made its groups (the applied one when the key was first read) */
        const _made = new Map();
        let _lastKey = null;
        /** What the cards were last drawn from: they are drawn again only when one of these changes, never per frame */
        let _drawn = null;
        let _usedBy = '';
        let _usedTimer = null;
        let _factors = null;
        const _lastFactor = new Map();      // a factor's source -> the last partitioning of a reply it had, for its editor while the next reply is on its way
        let _asked = [];                    // the histograms the handle asks for: the expanded binned cards
        let _status = null;
        let _settings = null;
        let _methods = null;
        const _parts = [];
        const _listeners = [];

        function recipeFrom(raw) {
            const fields = {};
            for (const [k, v] of Object.entries(raw || {})) if (!PANEL_KEYS.includes(k)) fields[k] = v;
            return normalizeGrouping(fields).recipe;
        }

        // ---------------------------------------------------------------- life cycle

        function init() {
            D = makeDom(document);
            _initialized = true;
            buildDom();
            listen(document, 'click', (e) => { if (_dom && !e.target.closest(`.tile[data-tile-id="${CSS.escape(_id)}"]`)) _factors.closeMenus(); });
            // a table's filter column or a plot's grouping chosen somewhere: who uses this grouping may have changed
            listen(document, 'change', (e) => { if (e.target && e.target.tagName === 'SELECT') laterUsedBy(); });
            const loaded = DataManager.isDatasetLoaded();
            _dom.noData.style.display = loaded ? 'none' : 'flex';
            syncControlsWithDataset(_dom.controls, loaded);
            if (typeof IntersectionObserver !== 'undefined') {
                _observer = new IntersectionObserver((entries) => {
                    const now = !!entries[entries.length - 1].isIntersecting;
                    if (now === _visible) return;
                    _visible = now;
                    groupSources().sources.visibilityChanged();
                });
                _observer.observe(_dom.root);
            }
            repaint();
            return loaded ? datasetReady() : undefined;
        }

        async function datasetReady() {
            try { await loadStructure(); } catch (error) { console.error(`Cell grouping ${_id}:`, error); }
            if (!_initialized) return;
            checkMissing();
            if (!_initialized) return;
            watch();
            groupSources().sources.recheck();
            refresh();
        }

        /** Read the handle again (a gate that changed without a store event: the structure came) and paint. */
        function refresh() {
            if (_handle) { _snap = _handle.read(); noteKey(_snap); }
            paint();
        }

        function listen(target, type, fn) {
            target.addEventListener(type, fn);
            _listeners.push([target, type, fn]);
        }

        /** Drop the DOM, the listeners and the handle. The recipe stays: a closed grouping is still a grouping. */
        function cleanup() {
            for (const [target, type, fn] of _listeners.splice(0)) target.removeEventListener(type, fn);
            clearTimeout(_usedTimer);
            clearTimeout(_waitTimer);
            release();
            if (_observer) _observer.disconnect();
            _observer = null;
            for (const part of _parts.splice(0)) if (part && part.destroy) part.destroy();
            if (_factors) _factors.destroy();
            if (_settings) _settings.destroy();
            if (_methods) _methods.destroy();
            _factors = _status = _settings = _methods = null;
            _initialized = false;
            _dom = null;
            container.innerHTML = '';
        }

        // ---------------------------------------------------------------- the groups

        /** Watch the grouping's own groups while it has a factor; an empty grouping asks for nothing. */
        function watch() {
            if (!_initialized || !DataManager.isDatasetLoaded()) return;
            if (!_recipe.partitionings.length) { release(); return; }
            if (_handle) return;
            _asked = _factors ? _factors.wanted() : [];
            _handle = groupSources().sources.watch(_id, {
                consumer: { kind: 'inspect', panelId: _id, role: 'panel' }, option: { histograms: _asked },
                visible: () => _visible && !!_dom && _dom.root.isConnected,
                onChange: (snap) => { _snap = snap; noteKey(snap); convertLegacyOrder(); paint(); syncHistograms(); }, onError: (error) => _fail.fail(error)
            });
            _snap = _handle.read();
            noteKey(_snap);
            convertLegacyOrder();
        }

        /**
         * An order of a link or session from a test build holds `order.keys` (a full list of group keys). Once the grouping has a reply
         * the list becomes anchors, the fewest that give the same order (group-order-anchors-082.md 5): no undo step, no message and
         * no request, since the order on screen does not change. A grouping with no reply keeps its keys until it has one.
         */
        function convertLegacyOrder() {
            if (!_recipe.order) return;
            const s = shown();
            const ord = s ? groupSources().sources.orderOf(_id, s.reply) : null;
            // a list of keys becomes anchors; anchors with several first or last, or two after one group, are settled (same list)
            const out = !ord ? null : (Array.isArray(_recipe.order.keys) ? convertKeys(_recipe, ord) : settleStoredOrder(_recipe, ord));
            if (!out) return;
            const next = { ..._recipe };
            for (const [k, v] of Object.entries(out.patch)) { if (v === undefined) delete next[k]; else next[k] = v; }
            _recipe = normalizeGrouping(next).recipe;
            changed();
        }

        /**
         * Ask for the histograms of the cards now expanded (or stop asking). Only once the groups are ready: an option
         * changed while the first request is on its way strands it.
         */
        function syncHistograms() {
            if (!_handle || !_snap || _snap.state !== 'ready' || !_factors) return;
            // only ever more: a card collapsed keeps the histogram it has and asks for nothing
            // positions of the recipe now; a request for an older recipe leaves out the ones it lacks (serverRequest)
            const ps = _recipe.partitionings;
            const now = [...new Set([..._asked.filter((k) => ps[k] && ps[k].binning), ..._factors.wanted()])].sort((a, b) => a - b);
            if (now.join() === _asked.join()) return;
            _asked = now;
            _handle.setOption({ histograms: now });
        }

        function release() {
            if (_handle) _handle.release();
            _handle = null;
            _snap = null;
            _lastKey = null;
        }

        /**
         * A key first read is the applied recipe's: the derived sources apply an edit and tell the handle at once, so
         * the recipe now is the one that made it, unless edits are waiting (a new subset, read with the old recipe).
         */
        function noteKey(snap) {
            const key = snap && (snap.shownKey || snap.key);
            if (!key || key === _lastKey) return;
            if (!_made.has(key)) {
                const st = groupSources().sources.status(_id);
                _made.set(key, (st.held || st.checking) && _lastKey && _made.has(_lastKey) ? _made.get(_lastKey) : _recipe);
                if (_made.size > 20) _made.delete(_made.keys().next().value);
            }
            _lastKey = key;
        }

        /** The reply shown, the recipe that made it, and for each factor of the recipe now its partitioning of the reply. */
        function shown() {
            const snap = _snap;
            const reply = snap && snap.values && snap.values.reply;
            if (!reply) return null;
            const made = _made.get(snap.shownKey || snap.key) || _recipe;
            const reading = groupSources().sources.replyOf(_id, reply);
            const named = { ...made, partitionings: made.partitionings.map((p) => {
                const live = _recipe.partitionings.find((q) => factorBody(q) === factorBody(p));
                return live && live.labels ? { ...p, labels: live.labels } : p;
            }) };
            const defaults = defaultLabelMaps(named, reading, sourceTitle);
            const used = new Set();
            const index = _recipe.partitionings.map((p) => {
                const j = made.partitionings.findIndex((q, k) => !used.has(k) && factorBody(q) === factorBody(p));
                if (j >= 0) used.add(j);
                return j;
            });
            return { reply, reading, made, index, defaults };
        }

        const sourceTitle = sourceTitleOf;

        function nameOf(i) {
            const p = _recipe.partitionings[i];
            return p ? sourceName(p.source, sourceTitle) : '';
        }

        // ---------------------------------------------------------------- the recipe

        function getRecipe() { return _recipe; }
        const _lim = createOverKnowledge();       // the columns the server refused for their levels (3d): a request is made of their ticked subset
        /** The factor that makes this grouping wait for levels (over the limit, none ticked), or null. */
        function getNeedsLevels() { const n = needsLevels(_recipe, _lim.known); return n && { ...n, name: nameOf(n.index) }; }

        /** The saved configuration: the title, the recipe and the panel's own page state. */
        function getConfig() {
            const cfg = { title: _title, ..._recipe };
            return cfg;
        }

        /**
         * One undoable step: the recipe becomes `next`. A step that closes a loop is marked, so the cycle state offers
         * Undo (operator decision 16).
         */
        function commit(next, label, { said = '' } = {}) {
            const before = _recipe;
            const looped = !!cycleIds(_id);
            _undo.push(label, [JSON.stringify(before)]);
            // a change of the factors clears a "show only" selection (no key of it matches the new groups), said, and undone with the step
            const factors = visibleWithoutFactors(before, withoutInert(dropRetired(next)));
            if (factors.cleared) said = `${said ? `${said} ` : ''}${VOCABULARY.order.off.said.factorsCleared}`;
            _recipe = normalizeGrouping(factors.recipe).recipe;
            const step = _undo.peek();
            if (step) step.closesLoop = !looped && !!cycleIds(_id);
            _message = { text: said, undo: !!said };
            changed();
        }

        /**
         * The recipe of an edit without the entries that hold nothing (a 0.8.2 entry that only kept a switch, on a group that exists
         * without it): they set nothing, yet count as saved groups against the limit and travel in every link. Dropped with the next
         * edit, once the data is loaded to say which groups exist; Undo brings them back with the rest of the step.
         */
        function withoutInert(next) {
            if (!Array.isArray(next.groupOverrides) || !next.groupOverrides.length) return next;
            const s = shown();
            const ord = s ? groupSources().sources.orderOf(_id, s.reply) : null;
            return ord ? withoutInertEntries(next, ord) : next;
        }

        /**
         * The recipe of an edit without the fields decision 31 retired (`offered`, `layers`): they gate nothing any more.
         * `detect_above` stays (decision 34). Undo brings the fields back with the rest of the recipe.
         */
        function dropRetired(next) {
            if (!RETIRED_FIELDS.some((k) => k in next)) return next;
            const out = { ...next };
            for (const k of RETIRED_FIELDS) delete out[k];
            return out;
        }

        /**
         * Show a palette on every reader of the grouping while the list is walked (Settings): the recipe with `patch`, no undo step,
         * nothing saved. `endPreview` puts the recipe back; a choice ends it first, so its step is made from the recipe as it was.
         */
        let _before = null;
        let _pending = null;        // the latest preview not yet painted; keys that arrive together paint once, the last one
        let _pendingFrame = 0;
        function previewFields(patch) {
            if (!_before) _before = _recipe;
            _pending = patch;
            if (_pendingFrame) return;                          // one redraw in flight at most: this key only replaces what it will paint
            _pendingFrame = requestAnimationFrame(() => {
                _pendingFrame = 0;
                const latest = _pending;
                _pending = null;
                if (!latest || !_before) return;
                const next = { ..._before };
                for (const [k, v] of Object.entries(latest)) { if (v === undefined) delete next[k]; else next[k] = v; }
                _recipe = normalizeGrouping(next).recipe;
                changed();
            });
        }
        function endPreview() {
            _pending = null;                                    // a preview that was not painted yet never will be
            if (_pendingFrame) { cancelAnimationFrame(_pendingFrame); _pendingFrame = 0; }
            if (!_before) return;
            _recipe = _before;
            _before = null;
            changed();
        }

        /** Set fields of the recipe (Settings) as one step. */
        function setFields(patch, label, { said = '' } = {}) {
            const next = { ..._recipe };
            for (const [k, v] of Object.entries(patch)) { if (v === undefined) delete next[k]; else next[k] = v; }
            commit(next, label, { said });
        }

        function undo() {
            const step = _undo.pop();
            if (!step) return false;
            _recipe = normalizeGrouping(JSON.parse(step.before[0])).recipe;
            _message = { text: `Undone: ${step.label}.`, undo: false };
            changed();
            return true;
        }

        /** The recipe changed: its consumers, its own groups, the saved state and the history hear it. */
        function changed() {
            checkMissing();
            watch();
            groupSources().sources.sourceChanged(_id);
            paint();
            if (window.sessionManager && typeof window.sessionManager.notifyPanelUpdate === 'function') window.sessionManager.notifyPanelUpdate();
        }

        /** Add a factor as one step (Add factor, and the panel's API). */
        function addFactor(partitioning, label) {
            const p = normalizeGrouping({ partitionings: [partitioning] }).recipe.partitionings[0];
            if (!p) return false;
            // the factor's default colours are chosen here, once, in the same commit (utils/grouping-colours.js withDefaultColours)
            commit(withDefaultColours({ ..._recipe, partitionings: [..._recipe.partitionings, p] }, _recipe.partitionings.length, structureNow()), label || `add factor ${sourceName(p.source, sourceTitle)}`);
            return true;
        }

        function updateConfig(config) {
            if (!config) return;
            if (config.title && config.title !== _title) { _title = config.title; groupSources().sources.sourceChanged(_id); paint(); }
            const keys = Object.keys(config).filter((k) => !PANEL_KEYS.includes(k));
            if (!keys.length) return;
            // Back and Forward give a whole configuration (it has the version); a remap gives the fields it rewrote.
            // Either way the recipe as saved, with no undo step
            _recipe = recipeFrom('version' in config ? config : { ..._recipe, ...config });
            if (_initialized) changed();
        }

        function checkMissing() {
            const structure = structureNow();
            _missing = structure ? missingFactors(_recipe, structure, { hasGene, hasPanel: (id) => !!panelOf(id) }) : [];
        }

        // ---------------------------------------------------------------- DOM

        function buildDom() {
            const { el } = D;
            const root = el('div', { class: 'cgrp-panel', data: { panelId: _id } });
            root.insertAdjacentHTML('afterbegin', noDatasetScreenHtml(_id));
            _status = createStatus({ D, id: _id, on: { action: onAction, dropOrder: () => setFields({ order: undefined }, VOCABULARY.order.undo.drop, { said: VOCABULARY.order.say.dropped }), toggled: () => { for (const part of _parts) if (part && part.update) part.update(); } } });
            _factors = createFactors({ D, id: _id, model: factorsModel, on: {
                commit: (list, label, opts = {}) => {
                    const sh = opts.keepOrder ? shown() : null;
                    commit({ ..._recipe, partitionings: list, ...groupsOrderPatch(_recipe, sh ? groupSources().sources.orderOf(_id, sh.reply) : null) }, label, opts);
                },
                add: (p, label) => addFactor(p, label),
                wants: () => syncHistograms(),
                announce: (text) => say(text),
                open: openPanel,
                openGrouping: (pid) => focusGroupList(pid, _id),
                switchRefusal: (i) => switchRefusalOf(i),
                switchToGrouping: (i) => switchToGrouping(i)
            } });
            _settings = createSettings({ D, id: _id, recipe: () => _recipe, set: setFields, preview: previewFields, endPreview,
                factor: (i) => ({ info: factorsModel().infos[i] || null, kind: factorKind(_recipe.partitionings[i]) }),
                groups: () => { const s = shown(); return s ? groupSources().sources.coloursOf(_id, s.reply).groups.length : 0; },
                names: () => _recipe.partitionings.map((p) => factorTitle(p, sourceTitleOf)) });
            // Methods ▾ (decision 34): each parameter edit is one step through setFields; the readers follow as for any edit
            _methods = createCellMethods({ D, id: _id, getFields: () => _recipe, apply: setFields,
                usedBy: () => methodsUsedBy(groupSources().sources.consumersOf(_id), titleOfPanel) });
            const undoBtn = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgrp-undo', disabled: true, on: { click: () => undo() } }, 'Undo');
            const empty = el('div', { class: 'cgrp-empty', hidden: true },
                el('p', { class: 'cgrp-empty__lead', text: `Add a ${VOCABULARY.word.factor} to divide the cells into ${VOCABULARY.plural.group}.` }),
                el('p', { class: 'cgrp-empty__help', text: `A ${VOCABULARY.word.factor} is a column, a gene in bins, a score in bins or a cell table. `
                    + `${VOCABULARY.plural.group[0].toUpperCase()}${VOCABULARY.plural.group.slice(1)} are the combinations of its ${VOCABULARY.plural.level}.` }));
            const messageText = el('span', { class: 'cgrp-message__text' });
            const messageUndo = el('button', { type: 'button', class: 'btn btn-sm btn-link cgrp-message__undo', hidden: true, on: { click: () => undo() } }, 'Undo');
            const message = el('div', { class: 'cgrp-message', role: 'status', aria: { live: 'polite' } }, messageText, messageUndo);
            // the toolbar: Add factor, Methods, Settings and Undo; its forms are pop-overs
            const controls = el('div', { class: 'cgrp-controls', 'data-panel-controls': '' }, _factors.addElement, _methods.element, _settings.element, undoBtn);
            const groups = el('div', { class: 'cgrp-groups' });
            root.append(_status.element, empty, controls, message, _factors.listElement, groups);
            container.innerHTML = '';
            container.appendChild(root);
            _dom = { root, controls, undoBtn, empty, message, messageText, messageUndo, groups,
                noData: root.querySelector(`#loading-screen-${_id}`) };
            mountParts();
        }

        /** Asked to focus the list's first row; given to the groups part, which holds it until its rows are drawn. */
        let _wantListFocus = false;
        function flushListFocus() {
            if (!_wantListFocus || !_parts.length) return;
            _wantListFocus = false;
            for (const part of _parts) if (part && part.focusFirstRow) part.focusFirstRow();
        }

        function mountParts() {
            const ctx = { panelId: _id, read: () => _snap, recipe: () => _recipe, set: setFields, say, amend, shown, noGroup: () => !!_status && _status.isOpen(), busy: () => _busy };
            if (PARTS.groups) _parts.push(PARTS.groups.mount(_dom.groups, ctx));
            flushListFocus();
        }

        function factorsModel() {
            const s = shown();
            // A factor edited has no partitioning in the reply on screen until the next reply lands (the reply was made for the
            // recipe before): its editor keeps the last one it had, its counts marked stale, and never goes blank.
            const infos = [];
            const labels = [];
            const stale = new Set();
            _recipe.partitionings.forEach((p, i) => {
                const mark = stableStringify(p.source);
                if (s && s.index[i] >= 0) {
                    const info = s.reading.partitionings[s.index[i]];
                    infos.push(info);
                    labels.push(s.defaults[s.index[i]]);
                    _lastFactor.delete(mark);
                    _lastFactor.set(mark, { info, labels: s.defaults[s.index[i]] });
                    if (_lastFactor.size > 40) _lastFactor.delete(_lastFactor.keys().next().value);
                    return;
                }
                const kept = _lastFactor.get(mark);
                infos.push(kept ? kept.info : null);
                labels.push(kept ? kept.labels : new Map());
                if (kept) stale.add(i);
            });
            const notes = cardNotes(currentStatus());
            const all = PanelManager.getAllPanels();
            const ofType = (type) => all.filter((p) => typeOf(p) === type).map((p) => ({ id: p.getId(), title: p.getTitle() }));
            const cells = DataManager.getCells();
            return {
                self: _id, recipe: _recipe, infos, labels, stale, missing: new Set(_missing), notes,
                structure: structureRead(), overKnown: _lim.known, cells: cells ? cells.length : 0, titleOf: sourceTitle, hasGene,
                focusedGene: DataManager.getFocusedGene(), focusedCell: focusedCellName(),
                choices: { groupings: ofType(TYPE), tables: ofType('cell-table'), scores: scoreChoices() }
            };
        }

        /**
         * What a card says of its own state (UX 2.6): a factor refused for its levels, a table (or a score's gene
         * table) whose filter is being built, waits for a click or is refused, a table factor above 1M cells shown.
         * @returns {Map<number, string>} factor index -> its sentence
         */
        function cardNotes(desc) {
            const notes = new Map();
            if (desc.card) notes.set(desc.card.index, desc.card.text);
            const snap = _snap;
            if (snap && snap.table && ['building', 'ask', 'refused', 'failed'].includes(desc.state)) {
                const i = _recipe.partitionings.findIndex((p) => p.source.key === snap.table);
                if (i >= 0) notes.set(i, desc.text);
            }
            if (snap && snap.reason === 'table_too_many_cells') {
                _recipe.partitionings.forEach((p, i) => { if (p.source.type === TABLE_SOURCE) notes.set(i, desc.text); });
            }
            return notes;
        }

        function focusedCellName() {
            const c = DataManager.getFocusedCell && DataManager.getFocusedCell();
            return typeof c === 'string' ? c : (c && c.name) || null;
        }

        function scoreChoices() {
            try {
                return scoreSources().map((s) => ({ id: s.id, title: s.title }));
            } catch (error) {
                console.error(`Cell grouping ${_id}:`, error);
                return [];
            }
        }

        function currentStatus() {
            const snap = _snap;
            const header = snap && snap.state === 'refused' && snap.key ? groupSources().store.snapshot(snap.key).header : null;
            if (_lim.learn(header && header.refused, _recipe)) queueMicrotask(() => groupSources().sources.sourceChanged(_id));
            const step = _undo.peek();
            return describeStatus({
                recipe: _recipe, snap, header, cells: (DataManager.getCells() || []).length, nameOf, missing: _missing,
                cycleIds: snap && snap.state === 'cycle' ? cycleIds(_id) || [] : [], self: _id,
                loopUndo: !!(step && step.closesLoop), under: _lim.underAgain(_recipe, !!snap && snap.state === 'ready'),
                obsmWidth: (key) => obsmWidth(structureRead(), key),
                tableTitle: titleOfPanel, gateTable: snap && snap.table ? snap.table : null
            });
        }

        let _busy = false;

        /**
         * The wait of a recompute made by the user's edit: the clock starts when the job is seen on its way and ends with its
         * result, error or cancel. `_busy` (the grid dims, "Updating…") is true after BUSY_AFTER_MS; the progress bar of the
         * shared painter comes at the server's progress_bar_s, as in the other panels. A held job (the user has not asked) is no wait.
         */
        function trackWait() {
            const snap = _snap;
            const waiting = !!snap && ON_ITS_WAY.includes(snap.state) && !snap.held && !snap.gate;
            clearTimeout(_waitTimer);
            _waitTimer = null;
            if (!waiting) { _wait = { since: 0, key: null }; _busy = false; return 0; }
            const t = performance.now();
            if (!_wait.since) _wait = { since: t, key: snap.key };
            const ms = t - _wait.since;
            _busy = ms >= BUSY_AFTER_MS;
            const left = _busy ? barAfterS() * 1000 - ms : BUSY_AFTER_MS - ms;
            if (left > 0) _waitTimer = setTimeout(() => { _waitTimer = null; paint(); }, Math.ceil(left) + 5);
            return ms / 1000;
        }

        /** The groups turned off, for the status line: how many have cells, those cells, and whether every group with cells is off. */
        function offSummary(reply) {
            const ord = reply ? groupSources().sources.orderOf(_id, reply) : null;
            if (!ord || !ord.status.offGroups) return null;
            return { groups: ord.status.offGroups, cells: ord.status.offCells, every: !ord.all.some((g) => g.index >= 0 && !g.off && !g.small),
                only: !!(ord.status.visible && ord.status.visible.mode === 'only') };
        }

        const _fail = createDrawFailure({ what: 'The grouping', id: _id, show: () => _status.paint(_fail.say(), { small: null, reasons: [], usedBy: _usedBy, off: null, savedOrder: null }) });
        function paint() { _fail.guard(paintNow); }      // a paint that throws ends "computing": the status says so, the console has the details
        function paintNow() {
            if (!_dom) return;
            const waited = trackWait();
            const desc = _fail.say() || currentStatus();
            const s = shown();
            const reply = s ? s.reply : null;
            _status.paint(desc, {
                small: desc.state === 'ready' && reply ? smallLine(reply) : null,
                reasons: reply ? noGroupReasons(s.made, reply, (i) => sourceName(s.made.partitionings[i].source, sourceTitle)) : [],
                usedBy: _usedBy,
                off: offSummary(reply),
                savedOrder: !reply && storedOrder(_recipe) && ['list', 'manual'].includes(storedOrder(_recipe).kind) ? storedOrder(_recipe) : null
            });
            paintProgress(_status.element, progressBar(_snap, waited), desc.text);
            _dom.root.classList.toggle('cgrp-busy', _busy);
            _dom.empty.hidden = desc.state !== 'empty';
            const drawn = [_recipe, reply, _missing.join(','), JSON.stringify([...cardNotes(desc)]), structureRead()];
            if (!_drawn || drawn.some((x, i) => x !== _drawn[i])) { _drawn = drawn; _factors.paint(); }
            _settings.paint();
            _methods.paint();
            const step = _undo.peek();
            _dom.undoBtn.disabled = !step;
            _dom.undoBtn.title = step ? `Undo: ${step.label}` : 'Nothing to undo';
            _dom.undoBtn.setAttribute('aria-label', step ? `Undo: ${step.label}` : 'Undo');
            _dom.messageText.textContent = _message.text;
            _dom.messageUndo.hidden = !(_message.undo && step);
            for (const part of _parts) if (part && part.update) part.update();
        }

        /** "Used by": the panels whose configuration names this grouping (one pass over the page's panels). */
        function refreshUsedBy() {
            _usedBy = usedByText(usersOf(_id));
        }

        function laterUsedBy() {
            clearTimeout(_usedTimer);
            _usedTimer = setTimeout(() => { refreshUsedBy(); paint(); }, 0);
        }

        /** Everything is drawn again: the cards too (panel titles, the menus' lists may have changed). */
        function repaint() {
            _drawn = null;
            refreshUsedBy();
            paint();
        }

        /** Add a sentence to the message just said, when it is still the one on screen (a size that is measured a moment later). */
        function amend(was, extra) {
            if (_message.text !== was) return;
            _message = { ..._message, text: `${was} ${extra}` };
            if (_dom) _dom.messageText.textContent = _message.text;
        }

        function say(text) {
            _message = { text, undo: false };
            if (_dom) { _dom.messageText.textContent = text; _dom.messageUndo.hidden = true; }
        }

        function onAction(action) {
            const h = _handle;
            if (action === 'update') groupSources().sources.update(_id);
            else if (action === 'compute') { if (h) h.compute(); }
            else if (action === 'cancel') { if (h) h.cancel(); }
            else if (action === 'retry') { if (h) h.retry(); }
            else if (action === 'undo') undo();
            else if (action === 'binfewer') {
                const i = _recipe.partitionings.findIndex((p) => !!p.binning);
                if (i >= 0) _factors.expand(i);
            } else if (action.startsWith('levels:')) _factors.expand(Number(action.slice('levels:'.length)));
            else if (action.startsWith('open:')) openPanel(action.slice('open:'.length));
        }

        /** The groupings that use this one, longest chain: how far above it the switch would put it. */
        function chainAbove(pid, seen = new Set([pid])) {
            let best = 0;
            for (const user of usersOf(pid)) {
                if (typeOf(panelOf(user.panelId)) !== TYPE || seen.has(user.panelId)) continue;
                best = Math.max(best, 1 + chainAbove(user.panelId, new Set([...seen, user.panelId])));
            }
            return best;
        }

        /** The groupings in the chain below a grouping, itself included. */
        function chainBelow(pid, seen = new Set([pid])) {
            const panel = pid === _id ? { getRecipe } : panelOf(pid);
            const recipe = panel && panel.getRecipe ? panel.getRecipe() : null;
            let best = 1;
            for (const p of (recipe && recipe.partitionings) || []) {
                if (p.source.type !== GROUP_SOURCE || seen.has(p.source.key)) continue;
                best = Math.max(best, 1 + chainBelow(p.source.key, new Set([...seen, p.source.key])));
            }
            return best;
        }

        function switchRefusalOf() {
            return switchRefusal(chainAbove(_id), chainBelow(_id));
        }

        /**
         * Edit names and order… (UX 3.2, model 5.2): the factor becomes a Cell Grouping of its own beside this one, as one undo
         * step of this grouping; names, colors, levels and its rule go with it. Focus goes to the new grouping's first group.
         */
        function switchToGrouping(i) {
            const p = _recipe.partitionings[i];
            if (!p || !canSwitchToGrouping(_recipe, i) || switchRefusalOf()) return;
            const name = factorTitle(p, sourceTitle);
            const panel = PanelManager.createPanelNextTo(TYPE, _id, { title: name, ...groupingOfFactor(p) });
            if (!panel) return;
            const made = typeof panel.getTitle === 'function' ? panel.getTitle() : name;
            commit(useGroupingFor(_recipe, i, panel.getId()), FO.undo.use(made, name), { said: FO.switched(name, made) });
            focusGroupList(panel.getId(), _id);
        }

        /** Show a panel this grouping names: an open one is scrolled to, a closed one reopens beside this one. */
        function openPanel(pid) {
            const p = panelOf(pid);
            if (!p) return;
            if (isOpen(p)) {
                const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(pid)}"]`);
                if (tile) { tile.scrollIntoView({ block: 'nearest' }); const t = tile.querySelector('.tile-title'); if (t) t.focus(); }
                return;
            }
            PanelManager.reopenClosedPanel(pid, { nextTo: _id });
        }

        // ---------------------------------------------------------------- events from the page

        function onDataUpdate(updateType) {
            if (!_initialized) return undefined;
            if (updateType === 'datasetChanged') {
                _dom.noData.style.display = 'none';
                syncControlsWithDataset(_dom.controls, true);
                resetStructure();
                _lim.clear();
                groupSources().sources.contextChanged();
                return datasetReady();
            }
            if (updateType === 'subsetChanged' || updateType === 'partChanged') {
                groupSources().sources.contextChanged();
                paint();
            }
            return undefined;
        }

        /** Panels were added, closed, reopened or renamed: who uses this one, and its menus, may have changed. */
        function onPanelsChanged() {
            if (!_initialized) return;
            checkMissing();
            groupSources().sources.recheck();
            repaint();
        }

        function _debugState() {
            const snap = _snap;
            const reply = snap && snap.values && snap.values.reply;
            return JSON.parse(JSON.stringify({
                recipe: _recipe, state: snap ? snap.state : null, held: snap ? snap.held : null, undo: _undo.size,
                groups: reply ? reply.groups.length : null, missing: _missing, visible: _visible, status: currentStatus()
            }));
        }

        return {
            init,
            cleanup,
            destroy: cleanup,
            onDataUpdate,
            onPanelsChanged,
            getId: () => _id,
            getTitle: () => _title,
            setTitle(title) { _title = title; groupSources().sources.sourceChanged(_id); paint(); },
            getType: () => TYPE,
            getConfig,
            updateConfig,
            setConfig: updateConfig,
            // for the steps after this one, and the tests
            getRecipe,
            getComputeRecipe: () => _lim.computeFor(_recipe),
            getNeedsLevels,
            getNoGroupReasons() { const s = shown(); return s && s.reply ? noGroupReasons(s.made, s.reply, (i) => sourceName(s.made.partitionings[i].source, sourceTitle)) : null; },
            /** Open the list of the factor that makes this grouping wait (the way out of a plot's notice). */
            chooseLevels() { const n = getNeedsLevels(); if (n) _factors.expand(n.index); },
            addFactor,
            undo,
            /** Focus Add factor: where "New grouping…" from a plot leaves the user, as an empty grouping groups nothing. */
            focusAddFactor() {
                // "New grouping…" from a plot: an empty grouping groups nothing, and the next step is to add a factor
                const button = _factors && _factors.addElement ? _factors.addElement.querySelector('button') : null;
                if (button) button.focus();
                return !!button;
            },
            /**
             * Go to this grouping's list (U0): the panel scrolled into view and the first row of its group grid focused, at
             * once when the groups are drawn, else as soon as they are. Opening a closed panel is `focusGroupList(id)`.
             */
            focusGroupList() {
                const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(_id)}"]`);
                if (tile && tile.scrollIntoView) tile.scrollIntoView({ block: 'nearest' });
                _wantListFocus = true;           // kept for a panel whose parts are not mounted yet (just reopened)
                flushListFocus();
            },
            /**
             * "Use this order in the grouping" (step 2): a plot's drawn order of this grouping's groups becomes its manual order, as the
             * fewest anchors over the default order, written once and never followed (PER-2), as one undo step of this panel.
             * @param {string[][]} keys - the group keys in the plot's order
             * @param {string} plotTitle
             * @returns {boolean|string} whether an order was written; the sentence when every place of the grouping is in use (nothing is written)
             */
            setOrderFromPlot(keys, plotTitle) {
                const s = Array.isArray(keys) && keys.length ? shown() : null;
                const ord = s ? groupSources().sources.orderOf(_id, s.reply) : null;
                const out = ord ? orderFromPlot(_recipe, ord, keys) : null;
                if (!out) return false;
                const V = VOCABULARY.order;
                // every place is in use: nothing is written; the plot gets the sentence (it is not this panel's message that the user is reading)
                if (out.refused) {
                    const text = V.say.pushCap(out.cap, out.held);
                    say(text);
                    return text;
                }
                const had = (ord.order.anchors || []).length;
                const said = V.push.grouping(plotTitle, out.moved);
                setFields(out.patch, V.push.undo(_title), { said });
                if (out.anchors.length > LIST_NOTICE_KEYS && had <= LIST_NOTICE_KEYS) {
                    linkKb(out.anchors).then((kb) => amend(said, V.say.listSize(out.anchors.length, kb)));
                }
                return true;
            },
            /** Undo this panel's last step (a plot's message offers it after "Use this order in the grouping"). */
            undoLast: () => undo(),
            /** Open Methods ▾ (where a plot's "Grouping's setting" leads); false while the panel or its toolbar is not shown. */
            revealMethods() {
                if (!_methods) return false;
                _methods.reveal();
                return true;
            },
            _debugState
        };
    }

    PanelManager.registerPanelType('cell-grouping', CellGroupingPanel);
})();
