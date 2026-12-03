/**
 * The Cell-Gene Plot's controls (0.8.0 step X3a; UX 3.1, 3.2 and 7; CXG-2, CXG-11).
 *
 * - THE CHOICES (pure, Node-tested): what the Groups selects list (categorical obs columns; groupings, with the ones
 *   that would close a loop unavailable and why, decision 15), the cell axis as the page's group sources name it, and
 *   what Color and Size each list (WP-4, decision 31): a statistic select (all five statistics, graded on the layer the
 *   measure reads, and Cell count) and a layer select (all the dataset's layers, graded for the statistic), on a
 *   grouping axis or an obs one alike; a pair a layer cannot give is disabled with its reason, and a held
 *   one stays, marked "(not available)" (SHR-27). These are utils/group-statistics.js `statisticChoices` and
 *   `statisticLayerChoices` with the Cell-Gene Plot's words.
 * - THE CONTROL GRID (`createControls`): What (Groups, Mode), Values (Color, Scale, Size, each `statistic of layer
 *   above threshold`); Swap axes, returned as `swap`, is a button of the shared plot toolbar. The
 *   section list of UX 3.2 sits in the What group (`createSectionList`). Toggle Controls hides the grid
 *   (`data-panel-controls`).
 *
 * Cluster ▾ and Plot Options are X5's (panels/cell-gene/options.js), on the shared plot toolbar; `createControls`
 * leaves `layoutSlot`, at the end of the grid, for a panel with no toolbar.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { normalizeGrouping } from '../../utils/cell-grouping.js';
import { CELL_COUNT, STATISTIC_INFO, statisticChoices, statisticLayerChoices, statisticPairAfter } from '../../utils/group-statistics.js';
import { MODE_INFO, BOX_ARRANGEMENTS, DEFAULT_BOXES, isDistributionMode, channelLabelOf, modeShowsChannel, scalingGrade } from '../../utils/cell-gene-model.js';
import { loopReason } from '../../utils/panel-references.js';
import { createAggregationButton } from '../../ui/aggregation-button.js';
import { menuOptions, SAME_AS_COLOR_TEXT } from '../../utils/definitions.js';
import { thresholdFields, openMethodsOf } from '../../utils/threshold-line.js';
import { createPopover } from '../../ui/popover.js';
import { createEntityCard } from '../../ui/entity-card.js';
import { MEASURE_SYMBOLS } from '../../utils/aggregation-symbols.js';
import { GROUP_AXIS, SAME_AS_COLOR, needsThreshold } from './sections.js';

const CG = VOCABULARY.cellGene;

/** "New grouping…" in the Groups key list. */
const NEW_GROUPING = '__new_grouping__';
const NUMERIC = /^(u?int|float)\d*$/;

// ================================================================================================ the choices

/** The obs columns a cell axis can be: categorical ones (CXG-2), never the index. */
function categoricalColumns(structure) {
    const obs = (structure && structure.obs) || {};
    const index = obs.index || '_index';
    const info = obs.columns_info || {};
    return (obs.columns || []).filter((c) => c !== '_index' && c !== index && !NUMERIC.test(String((info[c] || {}).type || '')));
}

/**
 * What the Groups key select lists: the categorical obs columns, and the groupings, each unavailable with its reason
 * when choosing it would close a loop (operator decision 15).
 * @param {{structure: Object, self: string, groupings: Array<{id: string, title: string}>, loops: (self: string, id: string) => boolean}} opts
 * @returns {{obs: string[], groupings: Array<{id: string, title: string, disabled: boolean, reason: (string|null)}>}}
 */
export function axisChoices({ structure, self, groupings, loops }) {
    return {
        obs: categoricalColumns(structure),
        groupings: groupings.map((g) => {
            const disabled = !!loops(self, g.id);
            return { id: g.id, title: g.title, open: g.open !== false, disabled, reason: disabled ? loopReason(g.title, 'plot') : null };
        })
    };
}

/**
 * The id the page's group sources know the cell axis by: a grouping's own id, or the plot's own axis (`prefix` is
 * utils/group-host.js AXIS_PREFIX); null when none.
 */
export function axisSourceId(panelId, axis, prefix) {
    if (!axis || !axis.key) return null;
    return axis.type === 'obs' ? `${prefix}${panelId}` : axis.key;
}

const _axisRecipes = new Map();
/**
 * An obs column as a grouping of one factor with no panel (CXG-2): the same object while the column is the same, so
 * the group sources normalise it once.
 */
export function axisRecipe(axis) {
    const key = axis && axis.type === 'obs' ? axis.key : '';
    if (!_axisRecipes.has(key)) {
        _axisRecipes.set(key, normalizeGrouping(key ? { partitionings: [{ source: { type: 'obs', key } }] } : {}).recipe);
    }
    return _axisRecipes.get(key);
}

const infoOf = (stat) => STATISTIC_INFO.find((m) => m.value === stat) || null;
const nameOf = (stat) => (stat === CELL_COUNT ? CG.statistic.count : (infoOf(stat) || { label: stat }).label);
const DEFAULT_LAYER = 'X';

/** An entry of SO-1's graded lists as a select's option: the Cell-Gene Plot's own name, the reason as the title. */
function asOption(e, name) {
    const mark = e.lapsed ? / \((not available|not in this dataset)\)$/.exec(e.label) : null;
    const out = { value: e.value, label: mark ? `${name}${mark[0]}` : name };
    if (e.lapsed) out.lapsed = true;
    if (e.title) out.title = e.title;
    if (e.disabled) out.disabled = true;
    return out;
}

/**
 * What a measure's statistic select lists (decision 31, SHR-27): all five statistics, each graded on the layer the
 * measure reads (one that layer cannot give disabled with its reason, a `warn` one with its note as the title; a held
 * one that cannot be given stays, "(not available)"), then Cell count.
 * @param {{kinds: Object<string, string>, held: {stat: string, layer?: string}}} opts
 * @returns {Array<{value: string, label: string, title?: string, disabled?: boolean, lapsed?: boolean}>}
 */
// export-unused-ok: WP-12's Height measure lists the same choices; the panel reads them through measureModel
export function statisticList({ kinds, held, consumer }) {
    const layer = held.stat === CELL_COUNT ? null : held.layer || DEFAULT_LAYER;
    return statisticChoices({ layer, kinds, held: held.stat, consumer }).map((e) => asOption(e, nameOf(e.value)));
}

/**
 * What a measure's layer select lists (decision 31, SHR-27): every layer of the dataset, graded for the statistic (one
 * that cannot give it disabled with its reason, a `warn` one with its note); a held layer the dataset lacks or that
 * cannot give it stays, marked. Empty for Cell count, which reads no layer.
 * @param {{datasetLayers: string[], kinds: Object<string, string>, stat: string, held: {stat: string, layer?: string}}} opts
 */
// export-unused-ok: WP-12's Height measure lists the same choices; the panel reads them through measureModel
export function layerList({ datasetLayers, kinds, stat, held }) {
    return statisticLayerChoices({ method: stat, datasetLayers, kinds, held: held.layer || undefined }).map((e) => asOption(e, e.value));
}

/**
 * A measure after its statistic changed (decision 31): the layer it read, when that layer can give the statistic; else
 * the first that can, and `say` names the move once ("Layer changed to logged: fraction of cells cannot be computed on 'X'.").
 * @returns {{layer: string, say: string}}
 */
export function pickLayer({ datasetLayers, kinds, stat, preferred }) {
    const r = statisticPairAfter('method', stat, { layer: preferred || DEFAULT_LAYER }, { datasetLayers, kinds });
    return { layer: r.layer || preferred || DEFAULT_LAYER, say: r.say || '' };
}

// ================================================================================================ the control grid

function options(D, select, list) {
    // a repaint that changes nothing leaves the select alone: an open or hovered native select is served by the main thread, and a rebuilt one closes
    const sig = JSON.stringify(list.map((o) => [o.value, o.label, o.title || '', !!o.disabled, !!o.lapsed]));
    if (_listed.get(select) === sig) return;
    _listed.set(select, sig);
    D.clear(select);
    for (const o of list) {
        const opt = D.el('option', { value: o.value, text: o.label, title: o.title || undefined, class: o.lapsed ? 'cgene-lapsed' : undefined });
        if (o.disabled) opt.disabled = true;
        select.appendChild(opt);
    }
}
const _listed = new WeakMap();      // select -> the signature of the list it holds

/**
 * One measure's row (aggregation-unify-080.md 5.1.1): `Color [logged ▾] [x̄]`. The layer it is read on (hidden for Cell
 * count), then the aggregation button: the statistic as its symbol, the menu of every statistic graded on the layer, and
 * the threshold box (decision 35's "Expressed above") in the menu, shown on the button when the measure has one of its own.
 */
function measureRow(D, which, label, on) {
    const { el } = D;
    let held = null;                // the model last painted: the button's entries and the threshold read it
    let asking = false;             // the threshold box is open inside the menu (the action "Use a different level here…" or Change)
    const layer = el('select', { class: `form-select form-select-sm cgene-${which}-layer`, aria: { label: `${label}: layer` },
        on: { change: () => on.layer(which, layer.value) } });
    const byValue = () => new Map(held.stats.map((e) => [e.value, e]));
    const button = createAggregationButton({
        label: `${label}: aggregation`, axis: which,
        // the list comes from the group family; this row supplies the grading of the layer it reads, and Height's "Same as Color"
        methods: () => {
            if (!held) return null;
            const graded = byValue();
            const same = graded.get(SAME_AS_COLOR);
            return menuOptions('group', {
                ids: held.stats.map((e) => e.value).filter((v) => v !== SAME_AS_COLOR), chosen: held.stat,
                extras: same ? [{ value: SAME_AS_COLOR, name: same.label, symbol: MEASURE_SYMBOLS.same, definition: { short: SAME_AS_COLOR_TEXT, formula: '', notes: '' } }] : [],
                grade: (id) => { const e = graded.get(id); return { disabled: !!e.disabled, reason: e.title || '', lapsed: !!e.lapsed }; },
                nameOf: (id) => graded.get(id).label
            });
        },
        onPick: (value) => on.stat(which, value),
        // a threshold of the measure's own shows on the button: no setting hides behind a closed pop-over
        suffix: () => (held && held.threshold !== null && held.own !== null ? `>${held.own}` : ''),
        note: () => (held && held.note) || '',
        // Expressed above: a box where the plot owns it; over a grouping, the grouping's level as a line with its link, and an
        // override of this measure's own (decision 35) as a second line (aggregation-hover-082.md 7.2)
        fields: () => {
            const m = held;
            if (!m || m.threshold === null) return [];
            const g = m.grouping;
            return thresholdFields({
                label: CG.sources.above, canOverride: true, own: m.own, asking, plainValue: String(m.threshold),
                owner: g ? { title: g.title, value: g.value, open: g.id ? () => openMethodsOf(g.id) : null } : null,
                on: { ask: () => { asking = true; button.repaintFields(); }, cancel: () => { asking = false; button.repaintFields(); },
                    remove: () => { asking = false; on.above(which, ''); } }
            });
        },
        onField: (key, text) => { asking = false; on.above(which, text); button.repaintFields(); }
    });
    button.button.classList.add(`cgene-${which}`, 'cgene-agg');
    const element = el('label', { class: `cgene-field cgene-field--${which} cgene-measure` }, el('span', { class: 'cgene-field__label', text: label }),
        el('span', { class: 'cgene-measure__parts' }, layer, button.button));
    function paint(m) {
        held = m;
        options(D, layer, m.layers);
        if (layer.hidden !== !m.layers.length) layer.hidden = !m.layers.length;
        if (m.layers.length && layer.value !== m.layer) layer.value = m.layer;
        button.update();
        button.repaintFields();
    }
    return { element, paint, label: element.querySelector('.cgene-field__label'), button: button.button, layer };
}

/**
 * What a measure shows (the panel's model of it): `threshold` (the one in force) null when the statistic uses none;
 * `own` the measure's stored threshold or null; `grouping` `{title, value}` of the axis grouping, whose Expressed above a
 * measure with no threshold of its own follows (decision 35), or null on an obs axis.
 */
export function measureModel({ spec, datasetLayers, kinds, threshold, grouping = null, consumer, note = '' }) {
    const own = typeof spec.detect_above === 'number' && Number.isFinite(spec.detect_above) ? spec.detect_above : null;
    return {
        stat: spec.stat, layer: spec.layer,
        stats: statisticList({ kinds, held: spec, consumer }),
        layers: layerList({ datasetLayers, kinds, stat: spec.stat, held: spec }),
        threshold: spec.stat !== CELL_COUNT && needsThreshold(spec.stat) ? threshold : null,
        own, grouping, note
    };
}

/**
 * The control grid of UX 3.1.
 * @param {Object} opts
 * @param {Object} opts.D - the DOM builder (gene-set-utilities/dom.js)
 * @param {() => Object} opts.model - {axis, choices: {obs, groupings}, mode, color, size, height (measureModel each;
 *   height's statistics start with Same as Color), view3d, scale, swap}
 * @param {Object} opts.on - axis(axis), newGrouping(), mode(mode), stat(which, value), layer(which, value),
 *   above(which, text), scale(value), swap(on)
 * @param {HTMLElement} opts.sections - the section list's element, in the What group
 * @param {HTMLElement} opts.addGenes - Add genes, in the What group
 */
export function createControls({ D, model, on, sections, addGenes }) {
    const { el } = D;
    const field = (label, control, cls) => el('label', { class: `cgene-field ${cls || ''}` }, el('span', { class: 'cgene-field__label', text: label }), control);
    let typeShown = null;          // the type select's value while no key of it is chosen yet

    const axisType = el('select', { class: 'form-select form-select-sm cgene-axis-type', aria: { label: 'Groups: source type' },
        on: { change: () => { typeShown = axisType.value; paintKeys(); } } });
    options(D, axisType, [{ value: 'obs', label: 'obs' }, { value: GROUP_AXIS, label: VOCABULARY.aggregation.groupingEntry.entry }]);
    const axisKey = el('select', { class: 'form-select form-select-sm cgene-axis-key', aria: { label: `Groups: column or ${VOCABULARY.word.grouping}` },
        on: { change: onKey } });

    const mode = el('select', { class: 'form-select form-select-sm cgene-mode', aria: { label: 'Mode' }, on: { change: () => on.mode(mode.value) } });
    options(D, mode, MODE_INFO.map((m) => ({ value: m.value, label: m.label })));

    // One box per (Box and Violin, design A.3): what a box holds; shown in those two modes only, right after Mode
    const arrangement = el('select', { class: 'form-select form-select-sm cgene-boxes', aria: { label: CG.box.arrangement.aria }, on: { change: () => on.boxes(arrangement.value) } });
    const arrangementLabel = el('span', { class: 'cgene-field__label', text: CG.box.arrangement.label.box });
    const arrangementField = el('label', { class: 'cgene-field cgene-field--boxes' }, arrangementLabel, arrangement);
    arrangementField.hidden = true;
    for (const a of BOX_ARRANGEMENTS) arrangement.appendChild(el('option', { value: a.value, text: CG.box.arrangement.entries[a.value] }));
    const color = measureRow(D, 'color', 'Color', on);
    // Scale is the method menu of the scale family (ui/method-menu.js); this supplies the grading: the two z-scores are disabled
    // under a z-score mean Color, with the reason
    let scaleFor = 'mean';         // the Color statistic the entries are graded for
    let scaleHeld = 'none';        // the scaling in force
    let scaleCells = false;        // Gene, over cells: "0 to 1 per group" has no groups
    const scaleMenu = createAggregationButton({
        label: 'Scale', axis: 'scale', look: 'named',
        methods: () => menuOptions('scale', { chosen: scaleHeld, grade: (id) => {
            // single cells have no groups to scale across (Gene, over cells)
            if (scaleCells && id === 'group') return { disabled: true, reason: CG.box.cells.scaleGroup };
            const g = scalingGrade(id, scaleFor);
            return { disabled: !g.ok, reason: g.ok ? '' : g.reason };
        } }),
        onPick: (value) => on.scale(value)
    });
    scaleMenu.button.classList.add('cgene-scale');
    const paintScale = (colorStat, scaling, cells = false) => {
        scaleFor = colorStat;
        scaleCells = cells;
        scaleHeld = scaling;
        scaleMenu.update();
    };
    const size = measureRow(D, 'size', 'Size', on);
    // the 3D bars' height (UX 6b, WP-12): its statistic select starts with Same as Color; shown while 3D is on
    const height = measureRow(D, 'height', CG.view3d.height, on);
    height.element.title = CG.view3d.heightHelp;
    const swap = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgene-swap', aria: { pressed: 'false' },
        on: { click: () => on.swap(swap.getAttribute('aria-pressed') !== 'true') } }, 'Swap axes');
    const layoutSlot = el('div', { class: 'cgene-layout-slot' });

    // one packed block (aggregation-unify-080.md 5.2): Groups, Mode, Color, Size, Scale (Height in 3D) and Add genes wrap
    // together, then the section list, one line to a section
    const groupsField = field('Groups', el('span', { class: 'cgene-axis' }, axisType, axisKey), 'cgene-field--groups');
    const head = el('div', { class: 'cgene-group cgene-group--head', role: 'group', aria: { label: 'Plot setup' } },
        el('div', { class: 'cgene-row' }, groupsField, field('Mode', mode), arrangementField,
            color.element, size.element, field('Scale', scaleMenu.button), height.element, addGenes));
    const genes = el('div', { class: 'cgene-genes' }, sections);
    // Swap axes is a panel action of the shared plot toolbar (panels/cell-gene.js puts it there, after 3D; operator,
    // 2026-11-23: in a group of its own it was often pushed onto a line by itself); the slot is options.js's fallback
    const element = el('div', { class: 'cgene-controls', 'data-panel-controls': '' }, head, genes, layoutSlot);

    function onKey() {
        const v = axisKey.value;
        if (!v) return;
        if (v === NEW_GROUPING) { on.newGrouping(); return; }
        typeShown = null;
        on.axis({ type: axisType.value, key: v });
    }

    function paintKeys() {
        const m = model();
        const type = typeShown || (m.axis ? m.axis.type : 'obs');
        axisType.value = type;
        const chosen = m.axis && m.axis.type === type ? m.axis.key : '';
        const list = [];
        if (!chosen) list.push({ value: '', label: 'Choose…' });
        if (type === 'obs') {
            for (const c of m.choices.obs) list.push({ value: c, label: c });
        } else {
            for (const g of m.choices.groupings) {
                list.push({ value: g.id, label: g.open === false ? VOCABULARY.aggregation.groupingEntry.closed(g.title) : g.title, title: g.reason || '', disabled: !!g.disabled });
            }
            list.push({ value: NEW_GROUPING, label: VOCABULARY.aggregation.groupingEntry.newGrouping });
        }
        if (chosen && !list.some((o) => o.value === chosen)) {
            // a grouping that is gone is named by the title it had; a column the dataset lacks keeps its own words
            const held = type === 'obs' ? `${chosen} (not in this dataset)` : VOCABULARY.aggregation.groupingEntry.deleted((m.axis && m.axis.label) || chosen);
            list.unshift({ value: chosen, label: held });
        }
        options(D, axisKey, list);
        if (axisKey.value !== chosen) axisKey.value = chosen;
    }

    function paint() {
        const m = model();
        paintKeys();
        if (mode.value !== m.mode) mode.value = m.mode;
        // Box and Violin: what a box holds, and Color is the Value (the same stored `color`)
        const distribution = isDistributionMode(m.mode);
        arrangementField.hidden = !distribution;
        if (distribution) {
            const word = m.mode === 'violin' ? 'violin' : 'box';
            arrangementLabel.textContent = CG.box.arrangement.label[m.mode];
            arrangementField.title = CG.box.arrangement.title(word);
            arrangement.value = m.boxes || DEFAULT_BOXES;
            for (const o of arrangement.options) {
                // over cells needs the server's `boxes` shape (slice A6): listed, and disabled until then
                o.disabled = o.value === 'gene_cells' && !m.boxesOverCells;
                o.title = o.disabled ? CG.box.arrangement.needsServer : '';
            }
        }
        const over = distribution && (m.boxes || DEFAULT_BOXES) === 'gene_cells';
        color.label.textContent = channelLabelOf(m.mode, 'color', 'Color');
        color.paint(m.color);
        size.paint(m.size);
        size.element.hidden = !modeShowsChannel(m.mode, 'size');
        if (m.height) height.paint(m.height);
        height.element.hidden = !m.height || !m.view3d;
        paintScale(m.color.stat, m.scale, over);
        // Gene, over cells: the groups and the group statistic are not used (kept, and back with another entry), said where they are
        for (const control of [axisType, axisKey, color.button]) control.disabled = over;
        groupsField.title = over ? CG.box.cells.groups : '';
        color.element.title = over ? CG.box.cells.stat : m.serverBoxes ? CG.box.cells.serverValue : '';      // the two z-scores are disabled under a z-score mean Color, with the reason
        swap.setAttribute('aria-pressed', m.swap ? 'true' : 'false');
        swap.classList.toggle('active', !!m.swap);
    }

    return { element, layoutSlot, swap, paint, boxes: arrangement };
}

// ================================================================================================ the section list

/**
 * Add genes ▾ (UX 3.2): the signatures and gene tables under their headings, then New signature….
 * @param {{D: Object, sources: () => Array<{heading: string, items: Array<{id: string, title: string}>}>,
 *   on: {add: (id: string) => void, newSignature: () => void}}} opts
 */
export function createAddGenes({ D, sources, on }) {
    const { el } = D;
    const button = el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary cgene-add' }, 'Add genes ▾');
    const element = el('div', { class: 'cgene-add-wrap' }, button);

    // a body-level pop-over (ui/popover.js), as the other menus are: the panel's scrolling controls cannot clip it
    const pop = createPopover({ anchor: button, name: 'add-genes', title: 'Add genes', menu: true,
        render: (body) => {
            const item = (text, run) => el('button', { type: 'button', role: 'menuitem', class: 'cgene-add-item', on: { click: () => run() } }, text);
            for (const group of sources()) {
                if (!group.items.length) continue;
                body.appendChild(el('div', { role: 'group', class: 'cgene-add-group', aria: { label: group.heading } },
                    el('div', { class: 'az-menu-title', aria: { hidden: 'true' }, text: group.heading }),
                    group.items.map((s) => item(s.title, () => on.add(s.id)))));
            }
            body.appendChild(item('New signature…', () => on.newSignature()));
        } });

    return { element, open: () => pop.open(), destroy: () => pop.destroy() };
}

const SECTION_OPS = Object.freeze([
    { op: 'duplicate', label: 'Duplicate' },
    { op: 'remove', label: 'Remove' },
    { op: 'open', label: 'Open source' },
    { op: 'up', label: 'Move up' },
    { op: 'down', label: 'Move down' }
]);

/**
 * The section list of UX 3.2: one row per section with its title (edited in place), its source when the title is its
 * own, its gene count, Genes / One row, for a one-row section its one gene-step button, and ⋯. Reordered by ⋯, by Alt+Up
 * and Alt+Down on the focused row, and by drag (UX 7). A one-row section has no setting: its tooltip says the rule each
 * channel shows it by.
 * @param {Object} opts
 * @param {Object} opts.D
 * @param {() => {sections: Object[]}} opts.model - each section: {title, source (shown when it differs), line, note, rows,
 *   step: {step, pressed, name, label, reading, entries}|null}: the one-row section's gene step, whether it is off the
 *   default, the button's accessible name and tooltip, and the menu's entries (symbol, name, heading, reason)
 * @param {Object} opts.on - rows(i, rows), title(i, text), op(i, op), move(from, to), genes(i, step)
 */
export function createSectionList({ D, model, on }) {
    const { el } = D;
    const list = el('ul', { class: 'cgene-sections az-cards', role: 'list', aria: { label: 'Gene sections' } });
    let drawnKey = null;
    let renaming = null;          // {index, draft}: the title being renamed, kept across the list's redraws
    const cards = [];             // the entity cards on the page now: their menus are destroyed when the list is drawn again

    function rowsSelect(i, rows) {
        const select = el('select', { class: 'form-select form-select-sm cgene-section__rows az-card__select', aria: { label: 'Show as' },
            on: { change: () => on.rows(i, select.value) } },
            el('option', { value: 'genes', text: 'Genes' }), el('option', { value: 'set', text: 'One row' }));
        select.value = rows;
        return select;
    }

    /** A section is an entity card (ui/entity-card.js), as a Cell Grouping's factor is: Genes / One row is its one control. */
    function row(s, i, n) {
        const made = createEntityCard({ el, index: i, kind: s.rows, className: 'cgene-section', dragType: 'text/x-cgene-section',
            title: s.title, summary: s.summary, preview: s.preview, note: s.note,
            headLabel: `Open ${s.title}`, headTitle: s.rule || undefined,
            controls: [rowsSelect(i, s.rows)],
            rename: { label: 'Section title', onSave: (text) => on.title(i, text),
                active: renaming && renaming.index === i ? renaming.draft : null,
                onDraft: (text) => { renaming = text === null ? null : { index: i, draft: text }; } },
            onOpen: () => on.op(i, 'open'), onMove: (from, to) => on.move(from, to),
            menu: { label: `More for ${s.title}`, onOp: (op) => on.op(i, op),
                items: SECTION_OPS.map(({ op, label }) => ({ op, label, disabled: (op === 'up' && i === 0) || (op === 'down' && i === n - 1) })) } });
        if (s.way) {
            // the note's way out: one undoable edit (Genes / One row), shown only when the section would then draw
            const note = made.element.querySelector('.az-card__note');
            if (note) note.append(' ', el('button', { type: 'button', class: 'btn btn-sm btn-link cgene-section__way', data: { rows: s.way.rows },
                on: { click: () => on.rows(i, s.way.rows) } }, s.way.label));
        }
        cards.push(made);
        return made.element;
    }

    /** Draw the list again, keeping the focus on the same control of the same section. */
    function repaint() {
        const m = model();
        const active = document.activeElement;
        const at = active && list.contains(active) ? active.closest('.cgene-section') : null;
        const cls = at ? ['az-card__head', 'az-card__more', 'cgene-section__rows'].find((c) => active.classList.contains(c)) : null;
        const focus = at ? { index: at.dataset.index, cls } : null;
        for (const old of cards.splice(0)) old.destroy();
        D.clear(list);
        m.sections.forEach((s, i) => list.appendChild(row(s, i, m.sections.length)));
        if (!focus || !focus.cls) return;
        const target = list.querySelector(`.cgene-section[data-index="${focus.index}"] .${focus.cls}`);
        if (target) target.focus();
    }

    /** Paint when what the list shows changed (never per frame). */
    function paint() {
        const key = JSON.stringify(model(), (k, v) => (typeof v === 'function' ? undefined : v));
        if (key === drawnKey) return;
        repaint();
        drawnKey = key;
    }

    /** The ⋯ menus are pop-overs: they close themselves on a click elsewhere and on Escape. */
    function closeMenus() {}

    /** Focus a section's head (after a move, Alt+Up keeps it under the cursor). */
    function focus(i) {
        const head = list.querySelector(`.cgene-section[data-index="${i}"] .az-card__head`);
        if (head) head.focus();
    }

    return { element: list, paint, closeMenus, focus, destroy() { for (const old of cards.splice(0)) old.destroy(); } };
}
