/**
 * The Sets row of a count plot in Venn and UpSet mode (UX 4.6, UX 2.8; CNT-5, CNT-11 to CNT-13, SHR-38), and the
 * drawing of those two modes.
 *
 * `installSets(PARTS)` fills panels/cell-count.js's seams: `PARTS.sets` (`mount(host, ctx)` draws the set list in the
 * Sets row; `memberFor(set)` is a set's member on the wire) and `PARTS.draw.venn` / `.upset` (the figure: the SetPlot of
 * utils/set-plot-model.js, drawn by draw-sets.js `buildFigure`).
 *
 * The list: one compact line per set, as the Cell Grouping panel lists its groups: a color swatch (a native color
 * picker), the letter (a button that opens the pop-over with the kind's definition, UX 4.6), the name (a double click or
 * the pencil renames it in place, as a grouping's level), its cells, its share of the cells shown and Remove. The cells
 * without a value ("312 without a value, counted as out") and the tag ("Group changed") are a muted second line of the
 * row only when there is one, and in the name's title. Add set offers the five kinds and stops at 16. Every edit is one
 * undoable step through the panel's `commit`; a color pick and a rename ask the server for nothing.
 *
 * A group set names one group of a grouping (utils/group-reference.js). The grouping is watched through the page's
 * group sources as a plot (consumer kind 'plot', role 'set'), which shares its request with everything else that reads
 * it; its groups by key with their default labels (group-sources.js `labelsOf`) say where each group set stands:
 * "Group changed" with the sentence once and Keep / Choose another; one line with Keep all / Review for several; "no
 * longer a group". After Keep a set follows its key, and its stored labels are updated through the panel's `silent`
 * (no history step). Menus that pick a panel mark a choice that would close a loop (decision 15).
 *
 * Nothing here runs per paint of the plot: the list is drawn again only when what it shows changes.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { DataManager } from '../../data-manager.js';
import { makeDom } from '../gene-set-utilities/dom.js';
import {
    SET_KINDS, setKind, setText, neighborsSet, memberOnWire, setStates, setPlotModel,
    canAddSet, panelChoices, groupingOfSet, universeLine, setCounts, setColours
} from '../../utils/set-plot-model.js';
import { setOrderOf, displayOrder, lettersOf } from '../../utils/set-order.js';
import { nextSetColour, pinSetColours } from '../../utils/set-colours.js';
import { createOrderMenu, createOrderActions, setRowMoves } from './set-order-ui.js';
import { createUpsetLine } from './upset-line.js';
import { sourceLineOf } from './set-source-line.js';
import { keepGroup, referToGroup } from '../../utils/group-reference.js';
import { attachFilter } from '../../utils/group-picker.js';
import { canonKey } from '../../utils/level-id.js';
import { GROUPING_LIMITS } from '../../utils/cell-grouping.js';
import { buildFigure } from './draw-sets.js';
import { settingOf, sourceFromSetting, isNumericSource } from './controls-model.js';
import { getSource } from '../../utils/source-registry.js';
import { isAggregate, displayType, clearSetting, applyAfter, decodeSet, encodeSet, startSet, startItem } from '../../utils/axis-aggregate.js';
import { setupAxisSelector } from '../plot-utilities/panel-ui-update.js';
import { groupSources, panelOf, typeOf, structureRead, sourceTitleOf, titleOfPanel } from '../../utils/group-host.js';
import { TABLE_SOURCE, GROUP_SOURCE, obspKeys } from '../cell-grouping/factors.js';
import { shareText } from '../cell-grouping/group-rows.js';
import { toHex } from '../cell-grouping/colours.js';
import { createPopover } from '../../ui/popover.js';
import { inlineRename } from '../../ui/inline-rename.js';
import { createAddMenu } from '../../ui/add-menu.js';
import { createSetGeneSearch } from './set-gene-search.js';
import { categoriesOf, obsColumns, settleCondition } from './set-categories.js';

const W = VOCABULARY.countSets;
const C = VOCABULARY.countPlot;
const SET_MODES = Object.freeze(['venn', 'upset']);
const OPS = Object.freeze(['>', '>=', '<', '<=']);
/** The panel types whose panels a set can name, by the source type that names them. */
const PANEL_TYPES = Object.freeze({ [TABLE_SOURCE]: 'cell-table', [GROUP_SOURCE]: 'cell-grouping' });
/** The consumer whose providers a condition's selects list: the cell plot's, as the count plot's other selects. */
const MENU_CONSUMER = 'cell-plot';

/** panel id -> its mounted set list */
const instances = new Map();

/** The panels of a type, as a menu lists them. */
function panelsOfType(type) {
    const pm = globalThis.PanelManager;
    if (!pm) return [];
    return pm.getAllPanels().filter((p) => typeOf(p) === type).map((p) => ({ id: p.getId(), title: p.getTitle() }));
}

/** Two sets are the same request: the same source and the same member on the wire (a stored name or Keep aside). */
const wireOf = (set) => JSON.stringify([set.source, memberOnWire(set) || null]);

// ================================================================================================ the drawing

/** The Venn and UpSet figure (cell-count.js `PARTS.draw[mode].figure`). */
function figure(config, table, opts) {
    const inst = instances.get(opts.panelId);
    const sets = config.sets || [];
    const names = sets.map((set) => setText(set, inst ? inst.textContext() : { titleOf: sourceTitleOf, structure: structureRead() }));
    const states = inst ? inst.statesOf(sets).rows.map((r) => r.state) : [];
    const plot = setPlotModel(config, table, { names, states, words: { ...(opts.words || C), measureSource: opts.measureSource } });
    if (inst) inst.drew(sets, plot, states);
    const venn = (opts.options && opts.options.venn) || {};
    const fig = buildFigure(plot, opts.theme, {
        width: inst ? inst.width() : undefined, height: inst ? inst.height() : undefined, colorscale: opts.options && opts.options.colorscale, colour: opts.options && opts.options.colour,
        ...(config.mode === 'venn' ? { labels: venn.labels, names: venn.names, proportional: venn.proportional } : {})
    });
    return { data: fig.data, layout: fig.layout, ...(fig.fit ? { fit: fig.fit } : {}) };
}

/**
 * Fill the count plot's seams for sets.
 * @param {{sets: ?Object, draw: Object}} parts - panels/cell-count.js `PARTS`
 */
export function installSets(parts) {
    parts.sets = { mount, memberFor: memberOnWire };
    const part = Object.freeze({ figure });
    for (const mode of SET_MODES) parts.draw[mode] = part;
}

// ================================================================================================ the list

/**
 * Draw the set list into the Sets row.
 * @param {HTMLElement} host - the Sets row (controls.js `setsElement`)
 * @param {{panelId: string, config: () => Object, commit: (config: Object, label: string) => void,
 *   silent: (config: Object) => void, visible: () => boolean, redraw: () => void}} ctx
 * @returns {{paint: () => void, destroy: () => void}}
 */
function mount(host, ctx) {
    const D = makeDom(document);
    const { el } = D;
    const id = ctx.panelId;
    /** grouping id -> its handle, while a group set or an open menu reads it */
    const watches = new Map();
    /** grouping id -> the session's memory of the changes said (group-reference.js `seen`) */
    const seen = new Map();
    /** grouping id -> the state and reply last heard, so a progress frame redraws nothing */
    const heard = new Map();
    let drawn = { sets: null, plot: null };
    let drawnStates = '';
    /** the set whose definition pop-over is open (an index, or 'draft'), else -1; kept across the redraws a commit makes */
    let popAt = -1;
    /** the pop-overs of the rows drawn (set index or 'draft' -> pop-over) */
    const pops = new Map();
    /** set index -> what its open row holds before it is committed (a grouping chosen, a condition's selects) */
    const holders = new Map();
    let draft = null;
    let reviewing = false;
    let renaming = -1;
    /** what the name field of the row being renamed holds, kept across a redraw */
    let renameDraft;
    /** leaves the name field being edited, saving it (set while one is open) */
    let pendingLeave = null;
    let paintedFrom = null;
    let groupsVersion = 0;
    let pendingSilent = false;
    /** the control to focus once the rows are drawn again after a move: the set's new place and the `data-ctl` that had the focus */
    let pendingFocus = null;
    /** the moves of the rows drawn (a ⋯ menu each), released when the rows are drawn again */
    let rowMoves = [];
    let alive = true;

    // Add set is the grouping's Add factor: one button, one menu, each kind with where it reads from (ui/add-menu.js)
    const addMenu = createAddMenu({ D, id: `${id}-sets`, label: `${W.add} ▾`, className: 'ccnt-sets__add',
        entries: () => SET_KINDS.map((k) => ({ value: k, label: W.kinds[k], source: W.kindSources[k] })),
        onPick: (kind) => { draft = { kind, history: {} }; popAt = 'draft'; paint(true); } });
    // what a move or an order says, for a screen reader: "Cd3 moved to position 2 of 5."
    const live = el('div', { class: 'visually-hidden', role: 'status', 'aria-live': 'polite', data: { setsLive: '' } });
    const order = createOrderActions({ ctx, live, shown: (config) => shownNow(config), follow: (placeOf, focus) => followMove(placeOf, focus) });
    const orderMenu = createOrderMenu({ D, onRule: order.chooseRule, onReverse: order.reverse });
    const head = el('div', { class: 'ctl-row ccnt-sets__head' }, el('span', { class: 'ctl-label', text: C.rows.sets }),
        el('div', { class: 'ccnt-sets__head-controls' }, addMenu.element, orderMenu.element));
    const summary = el('div', { class: 'ccnt-sets__summary', role: 'status', hidden: true }, el('p', { class: 'ccnt-sets__summary-text' }),
        el('span', { class: 'ccnt-sets__summary-actions' }));
    const list = el('ol', { class: 'ccnt-sets__list' });
    const universe = el('div', { class: 'ccnt-sets__universe', hidden: true });
    const upsetLine = createUpsetLine({ D, ctx, repaint: () => paint(true) });
    host.append(head, live, summary, list, universe, ...upsetLine.elements);
    instances.set(id, api());

    // ---------------------------------------------------------------- the groupings read

    function labelledOf(gid) {
        const h = watches.get(gid);
        const snap = h ? h.read() : null;
        return snap && snap.state === 'ready' && snap.values && snap.values.reply ? groupSources().sources.labelsOf(gid, snap.values.reply) : null;
    }

    /** The groups of a grouping as its menu lists them: key and name, or null while they are computed. */
    function groupsOf(gid) {
        const h = watches.get(gid);
        const snap = h ? h.read() : null;
        if (!snap || snap.state !== 'ready' || !snap.values || !snap.values.reply) return null;
        const reply = snap.values.reply;
        const names = groupSources().sources.namesOf(gid, reply);
        const generated = groupSources().sources.coloursOf(gid, reply).generated;
        // a group that is turned off is no group to choose (its cells are left out of every plot that uses the grouping)
        const off = offOf(gid);
        return reply.groups.map((g, i) => ({ key: g.key, name: names[i], alt: generated[i] })).filter((g) => !off.has(canonKey(g.key)));
    }

    /** The keys of the groups of grouping `gid` that are turned off, as `canonKey` text. */
    function offOf(gid) {
        const h = watches.get(gid);
        const snap = h ? h.read() : null;
        const reply = snap && snap.state === 'ready' && snap.values && snap.values.reply ? snap.values.reply : null;
        const ord = reply ? groupSources().sources.orderOf(gid, reply) : null;
        return new Set(ord ? ord.all.filter((g) => g.off).map((g) => canonKey(g.key)) : []);
    }

    function seenOf(gid) {
        if (!seen.has(gid)) seen.set(gid, new Map());
        return seen.get(gid);
    }

    const statesCtx = {
        exists: (pid) => !!panelOf(pid),
        labelledOf,
        offOf,
        seenOf,
        titleOf: (gid) => titleOfPanel(gid)
    };

    /** Watch every grouping a group set or the open menu names; release the others. */
    function syncWatches(config) {
        const want = new Set();
        if (SET_MODES.includes(config.mode)) {
            for (const set of config.sets || []) { const g = groupingOfSet(set); if (g && panelOf(g)) want.add(g); }
            for (const h of [draft, ...[...holders.values()].map((x) => x.holder)]) if (h && h.grouping && panelOf(h.grouping)) want.add(h.grouping);
        }
        for (const [gid, h] of watches) if (!want.has(gid)) { h.release(); watches.delete(gid); heard.delete(gid); }
        for (const gid of want) {
            if (watches.has(gid)) continue;
            watches.set(gid, groupSources().sources.watch(gid, {
                consumer: { kind: 'plot', role: 'set', panelId: id }, option: {}, visible: ctx.visible,
                onChange: (snap) => {
                    // a progress frame changes nothing the list shows: only a new state or a new reply does
                    const now = `${snap && snap.state}`;
                    const reply = snap && snap.values ? snap.values.reply : null;
                    const was = heard.get(gid);
                    if (was && was.state === now && was.reply === reply) return;
                    heard.set(gid, { state: now, reply });
                    groupsVersion++;
                    if (alive) groupsChanged();
                }
            }));
        }
    }

    /** A grouping's groups arrived or moved: the list says it, and the drawing when a set's state changed. */
    function groupsChanged() {
        paint();
        const now = JSON.stringify(setStates(drawn.sets || [], statesCtx).rows.map((r) => r.state));
        if (drawn.plot && now !== drawnStates) ctx.redraw();
    }

    /** What the open row of set `i` holds: the set itself until the row changes something not yet committed. */
    function holderOf(i, set) {
        const sig = JSON.stringify(set);
        const was = holders.get(i);
        if (was && was.sig === sig) return was.holder;
        const holder = { source: set.source, member: set.member, history: {} };
        holders.set(i, { sig, holder });
        return holder;
    }

    // ---------------------------------------------------------------- texts

    function textContext() {
        return {
            titleOf: sourceTitleOf, structure: structureRead(),
            separatorOf: (gid) => { const l = labelledOf(gid); return l ? l.separator : ' | '; }
        };
    }

    /** The drawn set of a set of the config now, by its request: its size and cells without a value. */
    function drawnSetOf(set) {
        if (!drawn.plot) return null;
        const at = drawn.sets.findIndex((s) => wireOf(s) === wireOf(set));
        // a set that is left out of the plot (its group is off) has no drawn set: sets carry their place in the config
        return at >= 0 ? drawn.plot.sets.find((s) => s.index === at) || null : null;
    }

    // ---------------------------------------------------------------- commits

    function commitSets(sets, label) {
        ctx.commit({ ...ctx.config(), sets }, label);
    }

    function replaceSet(i, next, label) {
        const sets = [...(ctx.config().sets || [])];
        sets[i] = next;
        commitSets(sets, label);
    }

    /** A set made or edited in a row: the draft is added (and its row stays open for levels), a set is replaced. */
    function apply(at, set) {
        const name = setText(set, textContext());
        if (at === 'draft') {
            // the draft's input may report a change once more as its row goes (a blur after Enter)
            if (!draft) return;
            const before = ctx.config().sets || [];
            // a set gets its colour when it is added, so it keeps it when sets are moved or removed (set order 3.1)
            const sets = [...before, { ...set, color: nextSetColour(before) }];
            const kind = draft.kind;
            draft = null;
            // a levels set is made by ticking: its pop-over stays open, now on the set
            popAt = kind === 'levels' ? sets.length - 1 : -1;
            commitSets(sets, `add ${VOCABULARY.word.set} ${name}`);
            return;
        }
        const was = ctx.config().sets[at];
        replaceSet(at, was.name ? { ...set, name: was.name } : set, `${VOCABULARY.word.set} ${name}`);
    }

    function remove(i) {
        // every colour shown is stored first, so no set after the one that goes changes colour
        const sets = pinSetColours(ctx.config().sets || []);
        const [gone] = sets.splice(i, 1);
        popAt = -1;
        holders.clear();
        renaming = -1;
        commitSets(sets, `remove ${VOCABULARY.word.set} ${setText(gone, textContext())}`);
    }

    // ---------------------------------------------------------------- the order of the sets

    /** The order shown now: the display order of the sets (utils/set-order.js) with the sizes drawn, the texts and states it reads. */
    function shownNow(config = ctx.config()) {
        const sets = config.sets || [];
        const rows = setStates(sets, statesCtx).rows;
        const texts = sets.map((set) => setText(set, textContext()));
        const sizes = sets.map((set) => { const d = drawnSetOf(set); return d ? d.size : NaN; });
        const states = rows.map((r) => r.state);
        const order = displayOrder(config, { names: texts, states, sizes });
        return { sets, rows, texts, order, letters: lettersOf(order, states) };
    }

    /** A move carries what belongs to a set (its open pop-over, a rename, an edit under way) to its new place, and the focus to its new row. */
    function followMove(placeOf, focus) {
        if (typeof popAt === 'number' && popAt >= 0) popAt = placeOf(popAt);
        if (renaming >= 0) renaming = placeOf(renaming);
        const kept = [...holders].map(([at, h]) => [placeOf(at), h]);
        holders.clear();
        for (const [at, h] of kept) holders.set(at, h);
        pendingFocus = focus;
    }

    function keep(i) {
        const set = ctx.config().sets[i];
        const labelled = labelledOf(groupingOfSet(set));
        if (!labelled) return;
        replaceSet(i, { ...set, member: keepGroup(set.member, labelled) }, `keep ${VOCABULARY.word.group} ${setText(set, textContext())}`);
    }

    function keepAll(rows) {
        const sets = (ctx.config().sets || []).map((set, i) => {
            if (rows[i].state !== 'changed') return set;
            const labelled = labelledOf(groupingOfSet(set));
            return labelled ? { ...set, member: keepGroup(set.member, labelled) } : set;
        });
        reviewing = false;
        commitSets(sets, `keep ${VOCABULARY.plural.group}`);
    }

    /** Choose another: the definition's pop-over opens on the set, its first control focused. */
    function chooseAnother(i) {
        popAt = i;
        paint(true);
    }

    /** Following sets whose labels moved: their new labels, stored with no history step (UX 2.8). */
    function storeFollowed(rows) {
        if (pendingSilent || !rows.some((r) => r.update)) return;
        pendingSilent = true;
        queueMicrotask(() => {
            pendingSilent = false;
            if (!alive) return;
            const config = ctx.config();
            const now = setStates(config.sets || [], statesCtx).rows;
            if (!now.some((r) => r.update)) return;
            ctx.silent({ ...config, sets: config.sets.map((set, i) => (now[i] && now[i].update ? { ...set, member: now[i].update } : set)) });
        });
    }

    // ---------------------------------------------------------------- the inline row of each kind

    function option(value, text, extra = {}) {
        const o = el('option', { value, text });
        if (extra.disabled) { o.disabled = true; o.title = extra.title || ''; }
        if (extra.selected) o.selected = true;
        if (extra.alt && extra.alt !== text) o.dataset.alt = extra.alt;     // the generated name of a group a user renamed
        return o;
    }

    /** A select of panels (tables or groupings), with a choice that would close a loop unavailable and why. */
    function panelSelect(field, type, chosen, onPick) {
        const choices = panelChoices(panelsOfType(type), id);
        const select = el('select', { class: 'form-select form-select-sm', data: { field }, aria: { label: W.kinds[field === 'table' ? 'table' : 'group'] },
            on: { change: () => { if (select.value) onPick(select.value); } } },
        option('', W.choose, { selected: !chosen }),
        ...choices.map((c) => option(c.value, c.label, { disabled: c.disabled, title: c.title, selected: c.value === chosen })));
        return select;
    }

    /** The editor of one set (`at` its index) or of the draft: what the kind's inline row of UX 4.6 holds. */
    function editor(at, kind, holder) {
        const structure = structureRead();
        const row = el('div', { class: 'ctl-row ccnt-set__editor', data: { kind } });
        const problemEl = el('div', { class: 'ccnt-set__problem az-pop-error', role: 'alert', hidden: !holder.problem }, holder.problem || '');
        switch (kind) {
            case 'table':
                row.append(panelSelect('table', PANEL_TYPES[TABLE_SOURCE], holder.source && holder.source.key,
                    (key) => apply(at, { source: { type: TABLE_SOURCE, key } })));
                break;
            case 'boolean': {
                const chosen = holder.source && holder.source.key;
                const select = el('select', { class: 'form-select form-select-sm', data: { field: 'column' }, aria: { label: W.kinds.boolean },
                    on: { change: () => { if (select.value) apply(at, { source: { type: 'obs', key: select.value }, member: { levels: ['c:true'] } }); } } },
                option('', W.choose, { selected: !chosen }), ...obsColumns(structure, 'boolean').map((c) => option(c, c, { selected: c === chosen })));
                row.append(select);
                break;
            }
            case 'levels': row.append(...levelsEditor(at, holder, structure)); break;
            case 'condition': row.append(...conditionEditor(at, holder, structure)); break;
            case 'neighbors': row.append(...neighborsEditor(at, holder, structure)); break;
            default: row.append(...groupEditor(at, holder));
        }
        return [row, problemEl];
    }

    function levelsEditor(at, holder, structure) {
        const column = holder.source && holder.source.key;
        const chosen = (holder.member && holder.member.levels) || [];
        const select = el('select', { class: 'form-select form-select-sm', data: { field: 'column' }, aria: { label: W.kinds.levels },
            on: { change: () => {
                if (!select.value) return;
                holder.source = { type: 'obs', key: select.value };
                holder.member = { levels: [] };
                paint(true);
            } } },
        option('', W.choose, { selected: !column }), ...obsColumns(structure, 'levels').map((c) => option(c, c, { selected: c === column })));
        const box = el('div', { class: 'ccnt-set__levels' });
        if (column && structure) {
            const cats = categoriesOf(structure, column, () => { if (alive) paint(true); });
            if (!cats) box.textContent = '…';
            else if (cats.tooMany) box.textContent = W.tooManyCategories(cats.tooMany, GROUPING_LIMITS.levels);
            else {
                cats.ids.forEach((lid, i) => {
                    const input = el('input', { type: 'checkbox', class: 'form-check-input', value: lid, checked: chosen.includes(lid),
                        on: { change: () => {
                            const next = input.checked ? [...chosen, lid] : chosen.filter((x) => x !== lid);
                            if (!next.length) return;
                            apply(at, { source: { type: 'obs', key: column }, member: { levels: next } });
                        } } });
                    box.append(el('label', { class: 'form-check form-check-inline az-pop-check' }, input, ` ${cats.labels[i]}`));
                });
            }
        }
        return [select, box];
    }

    function conditionEditor(at, holder, structure) {
        if (!holder.setting) holder.setting = settingOf(holder.source ? { source: holder.source } : null, holder.history || (holder.history = {}));
        const s = holder.setting;
        const axis = `set-${at}`;
        const type = el('select', { class: 'form-select form-select-sm axis-type-select', data: { axis }, aria: { label: W.kinds.condition } });
        const key = el('select', { class: 'form-select form-select-sm axis-key-select', data: { axis }, disabled: true });
        const column = el('select', { class: 'form-select form-select-sm axis-column-select', data: { axis }, disabled: true });
        const selector = el('div', { class: 'axis-selector' }, type, key, column);
        // a gene of a layer is searched among every gene: a row's own list holds the focused one and the sets
        const search = createSetGeneSearch({ el, setting: s, layer: () => key.value, pick: () => { setup(); settle(); } });
        const op = el('select', { class: 'form-select form-select-sm', data: { field: 'op' }, aria: { label: C.rows.above } },
            ...OPS.map((o) => option(o, W.ops[o], { selected: (holder.member ? holder.member.op : '>') === o })));
        const value = el('input', { type: 'text', inputmode: 'decimal', class: 'form-control form-control-sm ccnt-sets__number', data: { field: 'value' },
            value: holder.member && Number.isFinite(holder.member.value) ? String(holder.member.value) : '' });
        const setup = () => { if (structure) setupAxisSelector(selector, axis, s, 'cells', structure, { consumer: MENU_CONSUMER, roles: ['x'], aggregate: true, numeric: true }); search.sync(); };
        const settle = () => settleCondition(s, value, structure, take);   // a new source is stored at once, with the number the set has
        const take = () => {
            const source = sourceFromSetting(s);
            const v = Number(String(value.value).trim());
            const say = (text) => { holder.problem = text; const p = selector.closest('.ccnt-set__pop').querySelector('.ccnt-set__problem'); p.textContent = text; p.hidden = !text; };
            if (!source || !isNumericSource(source, structure)) { say(W.needsNumber); return; }
            if (String(value.value).trim() === '' || !Number.isFinite(v)) { say(W.needsValue); return; }
            holder.problem = '';
            apply(at, { source, member: { op: op.value, value: v } });
        };
        // a condition is a number: a signature or gene table is picked under layer (a grouping is no number: its own set kind says "in a group")
        type.addEventListener('change', () => {
            if (displayType(s) === type.value) return;
            if (isAggregate(s)) clearSetting(s);
            s.type = type.value; s.key = ''; s.column = ''; setup();
        });
        key.addEventListener('change', () => {
            if (column.__aggregate && isAggregate(s)) applyAfter(s, 'layer', key.value); else s.key = key.value;
            setup(); settle();
        });
        column.addEventListener('change', () => {
            const touched = column.__touched;
            column.__touched = null;
            const picked = column.value;
            if (column.__aggregate && (touched === 'agg' || isAggregate(s) || decodeSet(picked))) {
                const layer = key.value;
                if (touched === 'agg') applyAfter(s, 'method', column.__aggValue);
                else if (decodeSet(picked)) {
                    const d = decodeSet(picked);
                    const maker = getSource(d.type).newEntity;
                    let made = picked;
                    if (maker && d.entry === maker.value) { const m = maker.run(id); made = m ? encodeSet(d.type, m.getId()) : ''; }
                    if (made) startSet(s, made, layer);
                } else startItem(s, layer, picked);
                setup(); settle();
                return;
            }
            s.column = column.value; settle();
        });
        op.addEventListener('change', () => { if (value.value.trim() !== '') take(); });
        value.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); take(); } });
        value.addEventListener('change', take);
        queueMicrotask(setup);
        return [selector, search.element, op, value];
    }

    /** Neighbors of a cell: the grouping's Add factor picker (an obsp matrix and a cell), Enter or leaving the cell takes it. */
    function neighborsEditor(at, holder, structure) {
        const N = W.neighbors;
        const keys = [...obspKeys(structure)];
        const chosen = holder.source && holder.source.type === 'obsp' ? holder.source.key : keys[0] || '';
        const key = el('select', { class: 'form-select form-select-sm', data: { field: 'matrix' }, aria: { label: N.matrix } },
            ...keys.map((k) => option(k, k, { selected: k === chosen })));
        const cell = el('input', { type: 'text', class: 'form-control form-control-sm ccnt-sets__cell', data: { field: 'cell' }, placeholder: N.cell,
            autocomplete: 'off', spellcheck: 'false', aria: { label: N.cell }, value: (holder.source && holder.source.column) || '' });
        const take = () => {
            const name = cell.value.trim();
            const why = !key.value ? N.needsMatrix : !name ? N.needsCell : '';
            holder.problem = why;
            const p = cell.closest('.ccnt-set__pop') && cell.closest('.ccnt-set__pop').querySelector('.ccnt-set__problem');
            if (p) { p.textContent = why; p.hidden = !why; }
            if (!why) apply(at, neighborsSet(key.value, name));
        };
        key.addEventListener('change', () => { if (cell.value.trim()) take(); });
        cell.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); take(); } });
        cell.addEventListener('change', take);
        const focused = DataManager.getFocusedCell && DataManager.getFocusedCell();
        const focusedName = typeof focused === 'string' ? focused : (focused && focused.name) || '';
        const use = focusedName ? [el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary ccnt-sets__focused',
            on: { click: () => { cell.value = focusedName; take(); } } }, N.useFocused)] : [];
        return [key, cell, ...use];
    }

    function groupEditor(at, holder) {
        const gid = holder.grouping || (holder.source && holder.source.key) || '';
        const pick = panelSelect('grouping', PANEL_TYPES[GROUP_SOURCE], gid, (next) => {
            holder.grouping = next;
            paint(true);
        });
        if (!gid) return [pick];
        const groups = groupsOf(gid);
        const chosen = holder.member && holder.source && holder.source.key === gid ? canonKey(holder.member.group) : '';
        const select = el('select', { class: 'form-select form-select-sm', data: { field: 'group' }, aria: { label: W.kinds.group },
            on: { change: () => {
                const labelled = labelledOf(gid);
                const ref = labelled && select.value ? referToGroup(labelled, JSON.parse(select.value)) : null;
                if (ref) apply(at, { source: { type: GROUP_SOURCE, key: gid }, member: ref });
            } } },
        option('', groups ? (groups.length ? W.choose : W.noGroups) : W.computingGroups, { selected: !chosen }),
        ...(groups || []).map((g) => option(canonKey(g.key), g.name, { selected: canonKey(g.key) === chosen, alt: g.alt })));
        // a grouping can have thousands of groups: a long list also has a filter field, a short one is this select alone
        queueMicrotask(() => { if (select.isConnected) attachFilter(select, { label: W.kinds.group }); });
        return [pick, select];
    }

    // ---------------------------------------------------------------- rows

    function noteBox(note, show, i) {
        const box = el('div', { class: 'ccnt-set__note', role: 'status', hidden: !show });
        box.append(el('p', { text: show ? note.text : '' }));
        if (show) for (const a of note.actions) box.append(actionButton(a, i));
        return box;
    }

    function actionButton(action, i) {
        return el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary ccnt-set__action', data: { setAction: action.id },
            on: { click: () => (action.id === 'keep' ? keep(i) : chooseAnother(i)) } }, action.label);
    }

    /** The letter of a row: a button that opens the pop-over with the set's definition (what the kind's editor holds). */
    function letterButton(at, letter, kind, row) {
        const chip = el('button', { type: 'button', class: 'ccnt-set__letter', data: { ctl: 'letter' }, title: W.buttons.definition, aria: { label: `${W.buttons.definition}: ${letter}` } }, letter);
        const pop = createPopover({
            anchor: chip, name: 'set-definition', title: W.setTitle(letter), wide: true,
            render: (body) => {
                const wrap = el('div', { class: 'ccnt-set__pop az-pop-options', data: { kind } });
                const section = el('div', { class: 'az-pop-section__body' });
                wrap.append(el('details', { class: 'az-pop-section', open: true }, el('summary', { class: 'az-pop-section__title', text: 'Definition' }), section));
                const current = at === 'draft' ? draft : ctx.config().sets[at];
                if (!current) return;
                section.append(...editor(at, kind, at === 'draft' ? draft : holderOf(at, current)));
                if (row && row.state === 'changed' && row.note) {
                    const keepAction = row.note.actions.find((a) => a.id === 'keep');
                    if (keepAction) section.append(el('div', { class: 'ctl-row ccnt-set__actions az-pop-buttons' }, actionButton(keepAction, at)));
                }
                body.append(wrap);
            },
            onClose: (reason) => { if (reason !== 'api' && popAt === at) popAt = -1; }
        });
        chip.addEventListener('click', () => { popAt = pop.isOpen() ? at : -1; });
        pops.set(at, pop);
        return chip;
    }

    /** Start renaming set `i` in place; a name being edited elsewhere is saved first. */
    function startRename(i) {
        if (pendingLeave) pendingLeave();
        renaming = i;
        renameDraft = undefined;
        paint(true);
    }

    function swatchOf(set, i, colour, name) {
        const input = el('input', { type: 'color', class: 'ccnt-set__swatch', data: { ctl: 'swatch' }, value: toHex(colour), title: W.buttons.colour(name), aria: { label: W.buttons.colour(name) } });
        input.addEventListener('change', () => {
            if (input.value === toHex(colour)) return;
            replaceSet(i, { ...ctx.config().sets[i], color: input.value }, `color ${name}`);
        });
        return input;
    }

    /**
     * The name of a row being edited, as a grouping's level is: a field with ✓ and ✕ in the row's own height. Enter and ✓ save,
     * Escape and ✕ cancel, leaving the field by a click saves it once the click has landed (a redraw between its press and
     * release would take the control it pressed from under it).
     */
    function renameCell(set, i, li, cell, name, shown) {
        const mine = i;
        let finished = false;
        /** Leave the field: `save` keeps the text; `move` (1 or -1) goes on to the next or the previous set's name. */
        const leave = (save, text, move = 0) => {
            if (finished) return;
            finished = true;
            pendingLeave = null;
            const target = i + move;
            const goes = move && target >= 0 && target < (ctx.config().sets || []).length;
            if (renaming === mine) renaming = goes ? target : -1;
            renameDraft = undefined;
            const trimmed = text.trim();
            const next = { ...set };
            if (trimmed && trimmed !== shown) next.name = trimmed; else delete next.name;
            if (!save || (next.name || '') === (set.name || '')) { paint(true); return; }
            replaceSet(i, next, `rename ${VOCABULARY.word.set} ${next.name || shown}`);
        };
        // the shared editor (ui/inline-rename.js) owns the field, ✓ and ✕ and every way out
        const rename = inlineRename({ el, value: renameDraft !== undefined ? renameDraft : (set.name || shown), onInput: (text) => { renameDraft = text; },
            classes: { input: 'form-control form-control-sm ccnt-set__name', ok: 'ccnt-set__btn ccnt-set__ok', cancel: 'ccnt-set__btn ccnt-set__cancel' },
            labels: { field: W.renameLabel, ok: `${W.buttons.saveName}: ${name}`, cancel: `${W.buttons.cancel}: ${name}`, hint: W.renameHint },
            onSave: (text, move) => leave(true, text, move), onCancel: () => leave(false, '') });
        const { input, ok, cancel } = rename;
        ok.title = W.buttons.saveName;
        cancel.title = W.buttons.cancel;
        pendingLeave = () => rename.save();
        rename.attach(li);
        cell.append(input, ok, cancel);
        setTimeout(() => { if (input.isConnected) { input.focus(); input.select(); } }, 0);
    }

    function setRow(set, i, place, count, row, showNotes, texts, colours, letter) {
        const kind = setKind(set, structureRead());
        const drawnSet = drawnSetOf(set);
        const counts = drawnSet ? setCounts(drawnSet) : { cells: '', noValue: '' };
        const following = kind === 'group' && set.member.follow === true && row.state === 'ok';
        const shown = texts[i];
        const name = shown + (following ? ` ${W.follows}` : '');
        const tag = row.state === 'deleted' ? W.deleted : (row.note ? row.note.tag : '');
        const share = drawnSet && drawn.plot ? shareText(drawnSet.size / (drawn.plot.universe || 1)) : '';
        const extra = [tag, counts.noValue].filter(Boolean).join('; ');
        const li = el('li', { class: `ccnt-set${renaming === i ? ' ccnt-set--editing' : ''}`, data: { setIndex: i, place, state: row.state, kind } });
        const cell = el('div', { class: 'ccnt-set__namecell' });
        if (renaming === i) renameCell(set, i, li, cell, name, shown);
        else {
            cell.append(
                el('span', { class: 'ccnt-set__name', title: `${name}${extra ? ` (${extra})` : ''}\n${W.renameHint}`, on: { dblclick: () => startRename(i) } }, name),
                el('button', { type: 'button', class: 'ccnt-set__btn ccnt-set__rename', data: { ctl: 'rename' }, title: W.buttons.rename, aria: { label: `${W.buttons.rename}: ${name}` },
                    on: { click: () => startRename(i) } }, '✎'));
        }
        const remove_ = el('button', { type: 'button', class: 'ccnt-set__btn ccnt-set__remove', title: W.buttons.remove, data: { setAction: 'remove', ctl: 'remove' },
            aria: { label: `${W.buttons.remove}: ${name}` }, on: { click: () => remove(i) } }, '×');
        const moves = setRowMoves({ D, li, dragType: `az-set-${id}`, place, count, name: shown, onMove: order.moveRow,
            onRename: () => startRename(i), onEdit: () => chooseAnother(i), onRemove: () => remove(i) });
        rowMoves.push(moves);
        li.append(el('div', { class: 'ccnt-set__line' }, moves.grip, swatchOf(set, i, colours[i], name), letterButton(i, letter || '\u2013', kind, row), cell,
            el('span', { class: 'ccnt-set__count', title: counts.cells, text: drawnSet ? drawnSet.size.toLocaleString('en-US') : '' }),
            el('span', { class: 'ccnt-set__share', title: W.shareTitle, text: share }), moves.more, remove_));
        // what the row has to say beyond its line: a tag, the cells without a value, and for a deleted set Choose another
        const sub = el('div', { class: 'ccnt-set__sub', hidden: !(tag || counts.noValue) },
            el('span', { class: 'ccnt-set__tag', text: tag }), el('span', { class: 'ccnt-set__novalue', text: counts.noValue }));
        // what the set comes from: the source's type and name, under the set's own name (which may say something else)
        const from = sourceLineOf(set);
        li.append(el('div', { class: 'ccnt-set__source', title: W.sourceTitle, text: from }));
        if (row.state === 'deleted' || row.state === 'off') sub.append(actionButton({ id: 'chooseAnother', label: W.buttons.chooseAnother }, i));
        li.append(sub);
        const show = !!row.note && !!row.note.text && (showNotes || row.state === 'gone' || row.state === 'off');
        li.append(noteBox(row.note || { text: '', actions: [] }, show, i));
        return li;
    }

    function draftRow() {
        const at = (ctx.config().sets || []).length;
        const li = el('li', { class: 'ccnt-set ccnt-set--draft', data: { kind: draft.kind } });
        li.append(el('div', { class: 'ccnt-set__line' }, el('span', { class: 'ccnt-set__grip-gap' }), el('span', { class: 'ccnt-set__swatch-gap' }), letterButton('draft', 'ABCDEFGHIJKLMNOP'[at], draft.kind, null),
            el('span', { class: 'ccnt-set__kind', text: W.kinds[draft.kind] }),
            el('button', { type: 'button', class: 'ccnt-set__btn ccnt-set__remove', title: W.buttons.remove, data: { setAction: 'cancel' }, aria: { label: W.buttons.remove },
                on: { click: () => { draft = null; popAt = -1; paint(true); } } }, '×')));
        return li;
    }

    // ---------------------------------------------------------------- paint

    /** Which control of an open pop-over has the focus: its field name (or a level's value) and kind. */
    function focusOf(surface) {
        const a = document.activeElement;
        if (!surface || !a || !surface.contains(a)) return null;
        return { field: a.dataset ? a.dataset.field || a.dataset.axis || '' : '', value: a.value, tag: a.tagName, type: a.type };
    }

    function refocus(surface, at) {
        const all = [...surface.querySelectorAll(at.tag.toLowerCase())].filter((e) => e.type === at.type);
        const hit = all.find((e) => (e.dataset.field || e.dataset.axis || '') === at.field && (at.tag === 'INPUT' && at.type === 'checkbox' ? e.value === at.value : true));
        if (hit) hit.focus({ preventScroll: true });
    }

    function paint(force = false) {
        if (!alive) return;
        const config = ctx.config();
        syncWatches(config);
        if (!SET_MODES.includes(config.mode)) return;
        const sets = config.sets || [];
        const states = setStates(sets, statesCtx);
        storeFollowed(states.rows);
        const texts = sets.map((set) => setText(set, textContext()));
        const shownOrder = shownNow(config);
        const add = canAddSet(config);
        const from = JSON.stringify([config, states, texts, groupsVersion, [...holders.values()].map((x) => x.holder), drawn.plot && drawn.plot.universe, drawn.plot && drawn.plot.inNone,
            drawn.plot && drawn.plot.sets.map((s) => s.size), shownOrder.order, popAt, draft, reviewing, renaming, upsetLine.problem()]);
        if (!force && from === paintedFrom) return;
        paintedFrom = from;

        // Add set
        addMenu.setDisabled(!add.ok, add.reason);
        if (!add.ok) addMenu.close();

        // one line for several changes
        const many = states.summary;
        summary.hidden = !many;
        D.clear(summary.querySelector('.ccnt-sets__summary-actions'));
        if (many) {
            summary.querySelector('p').textContent = many.text;
            for (const a of many.actions) {
                summary.querySelector('.ccnt-sets__summary-actions').append(el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary', data: { setAction: a.id },
                    on: { click: () => { if (a.id === 'keepAll') keepAll(states.rows); else { reviewing = true; paint(true); } } } }, a.label));
            }
        } else reviewing = false;

        // the rows are drawn again, so the open definition goes with its letter and comes back on the new one, its focus kept
        const open = popAt !== -1 && pops.get(popAt) && pops.get(popAt).isOpen() ? pops.get(popAt) : null;
        const focus = open ? focusOf(open.surface) : null;
        for (const pop of pops.values()) pop.destroy();
        pops.clear();
        for (const m of rowMoves) m.destroy();
        rowMoves = [];
        orderMenu.paint(setOrderOf(config), sets.length);
        if (pendingLeave && renaming === -1) pendingLeave = null;
        D.clear(list);
        const colours = setColours(sets);
        shownOrder.order.forEach((i, place) => list.append(setRow(sets[i], i, place, sets.length, states.rows[i], !many || reviewing, texts, colours, shownOrder.letters[i])));
        if (draft) list.append(draftRow());
        if (popAt !== -1) {
            const pop = pops.get(popAt);
            if (!pop) popAt = -1;
            else {
                pop.open();
                if (focus && pop.surface) refocus(pop.surface, focus);
            }
        }
        if (pendingFocus && popAt === -1) {
            const f = pendingFocus;
            pendingFocus = null;
            const row = list.querySelector(`[data-set-index="${f.at}"]`);
            const target = row && (row.querySelector(`[data-ctl="${f.ctl}"]`) || row.querySelector('[data-ctl="more"]'));
            if (target) target.focus({ preventScroll: true });
        }
        universe.hidden = !drawn.plot;
        universe.textContent = drawn.plot ? universeLine(drawn.plot) : '';
        upsetLine.paint(config);
    }

    function api() {
        return {
            textContext,
            statesOf: (sets) => setStates(sets, statesCtx),
            /** The drawing of these sets was made: their sizes go in the rows. */
            drew(sets, plot, rowStates) {
                drawn = { sets, plot };
                drawnStates = JSON.stringify(rowStates);
                queueMicrotask(() => paint());
            },
            /** The plot's width in pixels: an UpSet moves its set sizes under the matrix when it is narrow. */
            width() {
                const plot = host.closest('.ccnt-panel') && host.closest('.ccnt-panel').querySelector('.ccnt-plot');
                return plot && plot.clientWidth ? plot.clientWidth : undefined;
            },
            /** The plot's height in pixels: a Venn's labels fit its region at the plot's size, both ways. */
            height() {
                const plot = host.closest('.ccnt-panel') && host.closest('.ccnt-panel').querySelector('.ccnt-plot');
                return plot && plot.clientHeight ? plot.clientHeight : undefined;
            }
        };
    }

    function destroy() {
        alive = false;
        addMenu.destroy();
        orderMenu.destroy();
        for (const m of rowMoves) m.destroy();
        for (const h of watches.values()) h.release();
        watches.clear();
        instances.delete(id);
        D.clear(host);
    }

    return { paint: () => paint(), destroy };
}
