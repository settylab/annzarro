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
 *   section list of UX 3.2 sits in the What group (`createSectionList`). Toggle controls hides the grid
 *   (`data-panel-controls`).
 *
 * Cluster ▾ and Plot options are X5's (panels/cell-gene/options.js), on the shared plot toolbar; `createControls`
 * leaves `layoutSlot`, at the end of the grid, for a panel with no toolbar.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { normalizeGrouping } from '../../utils/cell-grouping.js';
import { CELL_COUNT, STATISTIC_INFO, statisticChoices, statisticLayerChoices, statisticPairAfter } from '../../utils/group-statistics.js';
import { MODE_INFO, BOX_ARRANGEMENTS, DEFAULT_BOXES, isDistributionMode, channelLabelOf, modeShowsChannel, scalingGrade } from '../../utils/cell-gene-model.js';
import { cellsKind } from './box-config.js';
import { SWARM_WORDS } from '../../utils/vocabulary-swarm.js';
import { loopReason } from '../../utils/panel-references.js';
import { createAggregationButton } from '../../ui/aggregation-button.js';
import { createCellScoreButton } from './cell-score.js';
import { menuOptions, SAME_AS_COLOR_TEXT } from '../../utils/definitions.js';
import { thresholdFields, openMethodsOf } from '../../utils/threshold-line.js';
import { createPopover } from '../../ui/popover.js';
import { MEASURE_SYMBOLS } from '../../utils/aggregation-symbols.js';
import { GROUP_AXIS, SAME_AS_COLOR, needsThreshold } from './sections.js';
import { ENTRY_WORDS } from './entry-words.js';

const CG = VOCABULARY.cellGene;

/** "New grouping…" in the Groups key list. */
const ALL_CELLS = '__all';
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
 * the group sources normalise it once. Over the level limit (Amendment 3d) the factor holds the `levels` asked for, the ticked ones, and the cells of the others are left out (no group of the rest, so the cap holds for the ticked levels alone).
 * @param {?Object} axis
 * @param {?string[]} [levels] - the kept levels, over the limit only
 */
export function axisRecipe(axis, levels = null) {
    const key = axis && axis.type === 'obs' ? axis.key : '';
    const id = levels ? `${key}\u0000${JSON.stringify(levels)}` : key;
    if (!_axisRecipes.has(id)) {
        _axisRecipes.set(id, normalizeGrouping(key ? { partitionings: [{ source: { type: 'obs', key }, ...(levels ? { levels, rest: 'exclude' } : {}) }] } : {}).recipe);
    }
    return _axisRecipes.get(id);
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
 * @param {Object} opts.on - axis(axis), newGrouping(), mode(mode), stat(which, value), layer(which, value), cellScore(method),
 *   above(which, text), scale(value), swap(on)
 * @param {HTMLElement} opts.sections - the section list's element, in the What group
 * @param {HTMLElement} opts.addGenes - Add genes, in the What group
 * @param {{element: HTMLElement, paint: (shown: boolean) => void}} [opts.levels] - Choose levels, after the Groups selects (levels-ui.js)
 */
export function createControls({ D, model, on, sections, addGenes, levels }) {
    const { el } = D;
    const field = (label, control, cls) => el('label', { class: `cgene-field ${cls || ''}` }, el('span', { class: 'cgene-field__label', text: label }), control);
    let typeShown = null;          // the type select's value while no key of it is chosen yet

    const axisType = el('select', { class: 'form-select form-select-sm cgene-axis-type', aria: { label: 'Groups: source type' },
        on: { change: () => { if (axisType.value === ALL_CELLS) { on.cells(true); return; } typeShown = axisType.value; paintKeys(); } } });
    const axisTypes = [{ value: 'obs', label: 'obs' }, { value: GROUP_AXIS, label: VOCABULARY.aggregation.groupingEntry.entry }];
    options(D, axisType, axisTypes);
    const axisKey = el('select', { class: 'form-select form-select-sm cgene-axis-key', aria: { label: `Groups: column or ${VOCABULARY.word.grouping}` },
        on: { change: onKey } });

    const mode = el('select', { class: 'form-select form-select-sm cgene-mode', data: { guide: 'cellgene.mode' }, aria: { label: 'Mode' }, on: { change: () => on.mode(mode.value) } });
    options(D, mode, MODE_INFO.map((m) => ({ value: m.value, label: m.label })));

    // One box per (Box and Violin, design A.3): what a box holds; shown in those two modes only, right after Mode
    const arrangement = el('select', { class: 'form-select form-select-sm cgene-boxes', aria: { label: CG.box.arrangement.aria }, on: { change: () => on.boxes(arrangement.value) } });
    const arrangementLabel = el('span', { class: 'cgene-field__label', text: CG.box.arrangement.label.box });
    const arrangementField = el('label', { class: 'cgene-field cgene-field--boxes' }, arrangementLabel, arrangement);
    arrangementField.hidden = true;
    for (const a of BOX_ARRANGEMENTS) arrangement.appendChild(el('option', { value: a.value, text: CG.box.arrangement.entries[a.value] }));
    const color = measureRow(D, 'color', 'Color', on);
    // over cells the statistic is hidden and this takes its slot: the score method of the One-row sections (cell-score.js)
    const cellScore = createCellScoreButton({ on: (method) => on.cellScore(method), parts: color.element.querySelector('.cgene-measure__parts') });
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
    const groupsField = field('Groups', el('span', { class: 'cgene-axis' }, axisType, axisKey, ...(levels ? [levels.element] : [])), 'cgene-field--groups');
    const head = el('div', { class: 'cgene-group cgene-group--head', role: 'group', aria: { label: 'Plot setup' } },
        el('div', { class: 'cgene-row' }, groupsField, field('Mode', mode), arrangementField,
            color.element, size.element, field('Scale', scaleMenu.button), height.element, addGenes));
    const genes = el('div', { class: 'cgene-genes' }, sections);
    for (const [part, name] of [[groupsField, 'cellgene.groups'], [color.element, 'cellgene.color'], [size.element, 'cellgene.size'], [scaleMenu.button, 'cellgene.scale']]) part.dataset.guide = name;
    // Swap axes is a panel action of the shared plot toolbar (panels/cell-gene.js puts it there, after 3D; operator,
    // 2026-11-23: in a group of its own it was often pushed onto a line by itself); the slot is options.js's fallback
    const element = el('div', { class: 'cgene-controls ctl-bar', 'data-panel-controls': '' }, head, genes, layoutSlot);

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
        // Gene, over cells may use no groups at all: the first choice of the type select (design 2.2)
        const noGroups = m.mode !== undefined && isDistributionMode(m.mode) && m.boxes === 'gene_cells';
        options(D, axisType, noGroups ? [{ value: ALL_CELLS, label: SWARM_WORDS.allCells }, ...axisTypes] : axisTypes);
        axisType.value = cellsKind(m) === 'all' && !typeShown ? ALL_CELLS : type;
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
            const word = { violin: 'violin', swarm: 'swarm' }[m.mode] || 'box';
            arrangementLabel.textContent = CG.box.arrangement.label[m.mode];
            arrangementField.title = CG.box.arrangement.title(word) + (cellsKind(m) ? ` ${CG.box.cells.stat}` : '');
            arrangement.value = m.boxes || DEFAULT_BOXES;
            for (const o of arrangement.options) {
                // over cells needs the server's `boxes` shape (slice A6); one group per cell needs Groups chosen first
                o.disabled = (o.value === 'gene_cells' && !m.boxesOverCells) || (o.value === 'group_cells' && !m.axis);
                o.title = o.value === 'group_cells' && !m.axis ? SWARM_WORDS.chooseGroups : o.disabled ? CG.box.arrangement.needsServer : '';
            }
        }
        const kind = cellsKind(m);          // 'all' cells in one box per gene, 'groups' one per gene in each group, or null
        const over = kind !== null;
        color.label.textContent = channelLabelOf(m.mode, 'color', 'Color');
        color.paint(m.color);
        size.paint(m.size);
        size.element.hidden = !modeShowsChannel(m.mode, 'size');
        if (m.height) height.paint(m.height);
        height.element.hidden = !m.height || !m.view3d;
        paintScale(m.color.stat, m.scale, over);
        // Gene, over cells: the groups and the group statistic are not used (kept, and back with another entry), said where they are
        axisKey.disabled = kind === 'all' && !typeShown;
        if (levels) levels.paint(!!m.axis && kind !== 'all');        // Choose levels: with groups chosen, and not under All cells (no groups)
        cellScore.paint(m.cellScore || { shown: false });
        color.button.hidden = over;        // single cells have no statistic: the control is not drawn at all (its reason is in One box per's tooltip)
        groupsField.title = kind === 'all' ? CG.box.cells.groups : '';
        color.element.title = !over && m.serverBoxes ? CG.box.cells.serverValue : '';      // the two z-scores are disabled under a z-score mean Color, with the reason
        swap.setAttribute('aria-pressed', m.swap ? 'true' : 'false');
        swap.classList.toggle('active', !!m.swap);
    }

    return { element, layoutSlot, swap, paint, boxes: arrangement };
}

// ================================================================================================ the section list

/**
 * Add genes ▾ (UX 3.2): the focused gene as a single gene first, then the signatures and gene tables under their headings, then New signature….
 * @param {{D: Object, sources: () => Array<{heading: string, items: Array<{id: string, title: string}>}>,
 *   focused: () => ?string, canAdd: (gene: ?string) => {ok: boolean, reason?: string},
 *   on: {add: (id: string) => void, addGene: (gene: string) => void, newSignature: () => void}}} opts
 */
export function createAddGenes({ D, sources, focused, canAdd, on }) {
    const { el } = D;
    const button = el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary cgene-add', data: { guide: 'cellgene.add-genes' } }, 'Add genes ▾');
    const element = el('div', { class: 'cgene-add-wrap' }, button);

    // a body-level pop-over (ui/popover.js), as the other menus are: the panel's scrolling controls cannot clip it
    const pop = createPopover({ anchor: button, name: 'add-genes', title: 'Add genes', menu: true,
        render: (body) => {
            const item = (text, run) => el('button', { type: 'button', role: 'menuitem', class: 'cgene-add-item', on: { click: () => run() } }, text);
            // the gene in focused gene, as a row of its own: its label names it, a state that cannot be taken says why under the label
            const gene = focused();
            const verdict = canAdd(gene);
            const label = gene ? ENTRY_WORDS.add.label(gene) : ENTRY_WORDS.add.noGene;
            body.appendChild(el('div', { role: 'group', class: 'cgene-add-group', aria: { label: ENTRY_WORDS.add.heading } },
                el('div', { class: 'az-menu-title', aria: { hidden: 'true' }, text: ENTRY_WORDS.add.heading }),
                el('button', { type: 'button', role: 'menuitem', class: 'cgene-add-item cgene-add-focused', aria: { disabled: verdict.ok ? 'false' : 'true',
                    label: verdict.ok ? ENTRY_WORDS.add.name(gene) : `${label}. ${verdict.reason}` },
                on: { click: () => { if (verdict.ok) on.addGene(gene); } } },
                el('span', { text: label }), verdict.ok ? null : el('small', { class: 'cgene-add-why', text: verdict.reason }))));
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
