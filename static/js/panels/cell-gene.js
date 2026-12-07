/**
 * Cell-Gene Plot panel (0.8.0 step X3a; CXG-1 to CXG-8, CXG-11, CXG-18, PER; UX 3.1, 3.2 and 7).
 *
 * The dot plot and the group heatmap of scanpy: groups of cells on one axis (a grouping, or an obs column treated as a
 * grouping of one factor with no panel, CXG-2), genes on the other in SECTIONS, each a signature's or a gene table's
 * genes, shown one row per gene or as one aggregated row (CXG-3). Its configuration (plan 1.6, `cell-gene` version 1;
 * panels/cell-gene/sections.js) is all that a link, a panel set and a history entry carry (PER-1); every edit is one
 * undoable step.
 *
 * ONE REQUEST. The plot is one consumer (kind `plot`) of the page's group sources (utils/group-host.js): it watches its
 * cell axis with the features it draws as its option, and changes the option when they change. The group store holds
 * the groups and each feature apart, so a feature held is never asked for again: adding a gene asks for that gene
 * alone, and a change of statistic, scaling, order or style asks for nothing (CXG-18). The features are named by
 * sections.js `planFeatures`, which asks for a section's genes once however many rows and aggregations read them (OD
 * 15) and for a score only when a one-row section reads one (CXG-9). The option also declares the statistics it reads
 * (`statistics`), so a grouping counts this plot among its users.
 *
 * NOTICES go through the page's painter (utils/host-binding.js), with this panel's records and its action provider,
 * so a computing, refused or failed plot says so over the plot as every source does, with its progress bar.
 *
 * SEAMS for the steps after this one:
 *   X3b  panels/cell-gene/states.js: the states of UX 3.5 (the plot's notices, worded from what the plot knows by
 *        `plotFacts()`; the matrix limit, decided in `sync()` before any request; the checklist; the strip's tags and
 *        the heatmap hint of a drawn plot). `_debugState().state` is what the tests read.
 *   X4b  draw-annotations.js adds brackets, strips, totals and dendrograms to the figure `drawFigure` builds; the rows
 *        carry their section ({index, title}), and order()'s blocks are kept in `_shown.order` for the dendrograms.
 *   X5   options.js mounts Cluster ▾ and Plot Options in the control grid's `layoutSlot` (`PARTS.options`), sets the
 *        style fields with `ctx.set(patch, label)`, and says what they add to the figure (`figureExtras`,
 *        `barSettings`). A section added while the others are drawn shows placeholder rows until its genes are read
 *        (CXG-18, `pendingRows`).
 *
 * 3D (UX 6b, WP-12). `view: '3d'` draws the matrix as bars (draw.js figure3d), the height a third measure: "Same as
 * Color" (no `height` stored) or a statistic of its own, read in the same request (`planFeatures` adds a feature only
 * for a layer or threshold Color and Size do not read). Over the bar cap the plot is drawn in 2D and the strip says why.
 * The camera is kept in the configuration as the user turns it, without an undo step; Reset camera clears it.
 *
 * It touches no DOM until init(): a closed plot restored from a link or a panel set is constructed and never
 * initialised, and computes nothing (PER-5).
 */
import { makeEmptyGrouping, announceMade, settleMade } from '../utils/new-grouping.js';
import { legacyFont } from '../utils/fonts.js';
import { PanelManager } from '../panel-manager.js';
import { DataManager } from '../data-manager.js';
import { makeDom } from './gene-set-utilities/dom.js';
import { drawnGroups, narrowMoments, narrowGroups } from '../utils/drawn-groups.js';
import { noDatasetScreenHtml } from '../utils/no-dataset-screen.js';
import { setControlsVisible, syncControlsWithDataset } from '../utils/controls-visibility.js';
import { setStatusTag, clearCoverageNotice } from '../utils/panel-surface.js';
import { UndoStack, serverRecipe } from '../utils/gene-signature.js';
import { createTransactions } from '../utils/config-transaction.js';
import { AXIS_PREFIX, groupSources, panelOf, typeOf, isOpen, titleOfPanel, hasGene, loadStructure, structureRead, resetStructure, sourceTitleOf } from '../utils/group-host.js';
import { registerReferences, wouldLoop, dependsOn } from '../utils/panel-references.js';
import { createHostBinding, isVisible } from '../utils/host-binding.js';
import { GROUPING } from '../utils/group-sources.js';
import { actions } from '../utils/source-actions.js';
import { sourceList, openSignature, onSourceStatus } from '../utils/score-source.js';
import { createSourceAdapter, KIND_HEADING } from '../utils/score-source-panels.js';
import { TableResolver, findCycle } from '../utils/table-resolver.js';
import { KIND_CLIENT } from './score-options/score-options.js';
import { layerKeys } from '../utils/structure-keys.js';
import {
    statisticGrade, negativeValuesSentence, defaultMeasures, clipOf
} from '../utils/group-statistics.js';
import { withoutLegacy } from '../utils/options-model.js';
import { parseThresholdText } from '../utils/options-model.js';
import { geneReads, scalingGrade, matrixWaysOut, boxWaysOut, oneRowReadsNoGenes, isDistributionMode, DEFAULT_BOXES } from '../utils/cell-gene-model.js';
import { boxesOf } from '../utils/box-summary.js';
import { planBoxFeatures, boxesRecipe, boxesShape, readBoxes, scaleBox } from '../utils/box-cells.js';
import { groupBoxesRequest } from '../utils/box-groups.js';
import { offIndexes } from '../utils/group-shown-codes.js';
import { boxPositions, lowestOf } from './cell-gene/draw-box.js';
import { createCellGeneOrder } from '../utils/cell-gene-order.js';
import { isAbort } from '../utils/load-scope.js';
import { isSmallKey } from '../utils/grouping-order.js';
import { buildFigure, colourBars, colourLines } from './cell-gene/draw.js';
import { mountSceneHost } from './plot-utilities/scene-host.js';
import { view3dOptions } from './plot-utilities/option-groups.js';
import { createPlaneZoom, planeKey } from '../utils/plane-zoom.js';
import { exportPlot, copyPlotToClipboard } from './plot-utilities/plot-aesthetics-menu.js';
import { createPlotToolbar } from '../ui/plot-toolbar.js';
import { PLOT_PALETTES, GAP_COLOUR } from '../utils/plot-theme.js';
import { resolveStyle } from './plot-utilities/options-schema.js';
import { applyPlotStyle, styleTheme, cellGeneLegend } from './plot-utilities/plot-style.js';
import { drawPlot, fitToContainer } from '../utils/panel-surface.js';
import { Coverage } from '../utils/coverage.js';
import { currentTheme, THEME_EVENT } from '../utils/theme.js';
import { VOCABULARY } from '../utils/vocabulary.js';
import {
    normalizeCellGene, cellGeneReferences, addSection, duplicateSection, removeSection, moveSection, setSectionRows,
    setSectionTitle, rowReading, sectionTitle, sectionGenes, sectionLine, tooManyGenesText,
    planFeatures, buildMatrix, heightOf, withGroupingThreshold, SAME_AS_COLOR, GROUP_AXIS
} from './cell-gene/sections.js';
import {
    measureModel, pickLayer, axisChoices, axisSourceId, axisRecipe, createControls, createAddGenes,
    createSectionList
} from './cell-gene/controls.js';
import {
    gateMatrix, describePlot, ownJobAhead, plotState, matrixTag, oneCellPerGroup, createChecklist, vsRestNotes
} from './cell-gene/states.js';
import { OPTIONS_PART, figureExtras, barSettings, view3dGate } from './cell-gene/options.js';
import { CLICKS_PART } from './cell-gene/clicks.js';
import { effectiveSmall, normalizeGrouping } from '../utils/cell-grouping.js';
import { RESERVED } from '../utils/level-id.js';

const TYPE = 'cell-gene';
const GROUPING_TYPE = 'cell-grouping';
const DEFAULT_TITLE = 'Cell-Gene Plot 1';
/** Keys of a saved configuration that are the panel's own, not the plot's. */
const PANEL_KEYS = ['id', 'title', 'controlsVisible', '_closed', 'active'];
/** The provider id of this panel's notices and their buttons (utils/host-binding.js, utils/source-actions.js). */
const PROVIDER = 'cell-gene';
const ROLE = 'axis';

registerReferences(TYPE, cellGeneReferences);

/**
 * The parts drawn into the panel: `{mount(slot, ctx) -> {update(), destroy()}}`. Cluster ▾ and Plot Options go in the
 * Layout group (panels/cell-gene/options.js); the clicks on the plot (CXG-15) in its area (panels/cell-gene/clicks.js).
 */
const PARTS = Object.freeze({ options: OPTIONS_PART, clicks: CLICKS_PART });

const W = VOCABULARY.word;
const STATES = VOCABULARY.cellGene.states;
const W3 = VOCABULARY.cellGene.view3d;
/** What a section's source is, in its card's summary. */
const KIND_WORD = Object.freeze({ signature: 'signature', table: 'gene table' });
const CGV = VOCABULARY.cellGene;

/** What a notice calls things (utils/source-notices.js): the plot waits on its groups. */
const NOTICE_WORDS = Object.freeze({
    thing: W.grouping, source: W.grouping, result: 'plot', Computing: 'Computing',
    progressUnit: 'values', found: 'cells', act: { to: 'group', ing: W.grouping },
    tags: { computing: 'Computing…' }, cycleKind: W.grouping,
    off: 'Cell Grouping is turned off on this server.'
});

// ================================================================================================ the page's records

/** The panel of a plot host, for the binding's hooks. */
const panelOfHost = (host) => (host && host.__azPanelId ? panelOf(host.__azPanelId) : null);

const BOXES_SHAPE = boxesShape();

const binding = createHostBinding({
    id: PROVIDER,
    open: (host, role, setting, onChange) => {
        const consumer = { kind: 'plot', role, panelId: host.__azPanelId, host };
        const handle = groupSources().sources.watch(setting.axisId, {
            consumer, option: setting.option,
            visible: () => isVisible(host),
            onChange: (snap) => { onChange(snap); const p = panelOfHost(host); if (p) p.snapshotChanged(snap); }
        });
        return { axisId: setting.axisId, handle, optionKey: setting.optionKey, host, consumer };
    },
    matches: (rec, setting) => rec.axisId === setting.axisId,
    // the plot's own words (UX 3.5) from what its panel knows; the generic notice for every other state
    describe: (snap, ctx) => { const p = ctx && ctx.consumer ? panelOf(ctx.consumer.panelId) : null; return describePlot(snap, ctx, p ? p.plotFacts() : null, NOTICE_WORDS); },
    stillUsed: (rec) => { const p = panelOfHost(rec.host); return !p || p.axisId() === rec.axisId; },
    refresh: (host) => { const p = panelOfHost(host); if (p) p.redraw(); },
    visibilityChanged: () => groupSources().sources.visibilityChanged()
});

/** The way out of this kind that the plot's matrix limit offers now, or null. */
function matrixWay(host, kind) {
    const panel = panelOfHost(host);
    const ways = panel && panel.matrixWays ? panel.matrixWays() : [];
    return ways.find((w) => w.kind === kind) || null;
}

actions.register({
    id: PROVIDER,
    owns: (host) => !!(host && host.__azCellGene),
    actions: {
        'score-compute': { target: (host) => binding.shownRecord(host), run: (rec) => { rec.handle.compute(); } },
        'score-cancel': { target: (host) => binding.shownRecord(host), run: (rec) => { rec.handle.cancel(); } },
        'score-retry': { target: (host) => binding.shownRecord(host), run: (rec) => { rec.handle.retry(); } },
        'score-update': { target: (host) => binding.shownRecord(host), run: (rec) => { groupSources().sources.update(rec.axisId); } },
        'score-open': { target: (host) => { const rec = binding.shownRecord(host); return rec && typeOf(panelOf(rec.axisId)) === GROUPING_TYPE ? rec : null; },
            run: (rec, host) => { openPanel(rec.axisId, host.__azPanelId); } },
        'score-choose': { target: (host) => (host.__azChooser ? host.__azChooser : null), run: (select) => { select.focus(); } },
        // Asks first (UX 3.5): Fewer genes opens the section list
        'fewer-genes': { target: (host) => (binding.shownRecord(host) ? panelOfHost(host) : null), run: (panel) => { panel.fewerGenes(); } },
        // the ways out of a matrix over its limit: each one edit of the plot, offered only when it would draw (matrixWaysOut)
        'cgene-way-one-row': { target: (host) => matrixWay(host, 'one_row'), run: (way, host) => { panelOfHost(host).takeMatrixWay(way); } },
        'cgene-way-remove': { target: (host) => matrixWay(host, 'remove'), run: (way, host) => { panelOfHost(host).takeMatrixWay(way); } }
    }
});

/** Show a panel: an open one is scrolled to, a closed one reopens beside `nextTo` with the same id. */
function openPanel(id, nextTo) {
    const p = panelOf(id);
    if (!p) return;
    if (isOpen(p)) {
        const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`);
        if (tile) tile.scrollIntoView({ block: 'nearest' });
        return;
    }
    PanelManager.reopenClosedPanel(id, { nextTo });
}

/** The signatures and gene tables, as the score machinery reads them (score-source-panels.js), tables through the resolver. */
const sourceAdapter = createSourceAdapter({
    panel: panelOf, active: isOpen, geneNames: () => DataManager.getGenes(),
    resolver: {
        need: (id, dependant) => TableResolver.need(id, dependant),
        accept: (id) => TableResolver.accept(id),
        cancel: (id) => TableResolver.cancel(id),
        retry: (id) => TableResolver.retry(id),
        cycleOf: (id) => findCycle(id, dependsOn) || null
    }
});

const isNumber = (v) => typeof v === 'number' && Number.isFinite(v);

(function () {
    /**
     * @param {HTMLElement} container
     * @param {Object} options - a saved configuration
     */
    function CellGenePanel(container, options = {}) {
        const _id = options.id || `${TYPE}-${Date.now()}`;
        let _title = options.title || DEFAULT_TITLE;
        let _controlsVisible = options.controlsVisible;
        /** a link's one-row sections read from before decision 40 whose values changed: said once (configFrom) */
        let _loadNotices = [];
        /** The zoom of the matrix (`viewport2D` in the saved configuration): a view, not a setting, so no undo step and no redraw */
        const _zoom = createPlaneZoom({ onChange: () => { if (window.sessionManager && typeof window.sessionManager.notifyPanelUpdate === 'function') window.sessionManager.notifyPanelUpdate(); } });
        // a plot saved when Arial was the default has no font of its own: it keeps drawing in Arial (utils/fonts.js)
        let _config = configFrom(legacyFont({ ...options }, true));
        const _undo = new UndoStack();
        /**
         * A gesture of many changes that is one step (a slider being dragged; utils/config-transaction.js): `preview` draws each
         * without a step, a notice or a session note, `commit` makes the one step, `cancel` goes back. A preview is for a style
         * field (a color limit, a dot size, a height range), which asks for nothing new from the sources. Cancelled by anything else
         * that changes the configuration.
         */
        const _tx = createTransactions({
            get: () => _config, set: (config) => { _config = config; },
            normalize: (next, before) => normalizeCellGene(prepare(next, before)).config,
            push: (label, before) => { _undo.push(label, [JSON.stringify(before)]); _message = ''; },
            draw: () => { paint(); return redraw(); },
            finish: ({ drawn }) => changed({ drawn })
        });
        const transaction = (label, opts) => _tx.begin(label, opts);
        /** A new plot whose Color and Size the user has not chosen: they follow matrix kind (decision 24) */
        let _fresh = !options || (!('color' in options) && !('size' in options));

        // derived, never saved
        let _initialized = false;
        let D = null;
        let _dom = null;
        let _scene = null;                   // the 3D scene's host (plot-utilities/scene-host.js): camera, labels, Reset camera, tag
        let _controls = null;
        /** The shared plot toolbar of the grid (ui/plot-toolbar.js). */
        let _toolbar = null;
        let _sections = null;
        let _addGenes = null;
        let _checklist = null;
        const _parts = [];
        const _listeners = [];
        let _message = '';
        let _kinds = {};
        let _kindsOf = null;
        /** layers whose kind is still being asked for */
        let _kindsPending = 0;
        /** section source id -> {recipe key, genes, missing, total, ...}: read when a source changes, never per paint */
        const _resolved = new Map();
        /** source id -> stop listening */
        const _watching = new Map();
        /** source id -> the status it last said, to tell an edit from a progress frame */
        const _lastStatus = new Map();
        let _plan = null;
        /** values of the store -> the plan they were asked with (a value shown while another computes keeps its own) */
        const _planOf = new WeakMap();
        const _order = createCellGeneOrder();
        /** what the plot last drew from, so a repaint with the same inputs draws nothing */
        let _shown = null;
        /** The sentences of the last drawing's Mean difference vs. rest (strip tags, the button's note); null when it is not drawn. */
        let _vsRest = null;
        /** A drawing Plotly threw on: {key} of the values it was of, until a drawing succeeds. */
        let _drawFailed = null;
        let _drawToken = 0;
        let _state = 'empty';
        let _resize = null;
        let _refit = null;
        /** A redraw building the figure once more at the plot's settled size (redraw's end): no third build from it. */
        let _settling = false;
        /** gateMatrix's decision for the plan it was made for (CXG-17): what the plot asks of the server now */
        let _gate = { ask: 'all', tooLarge: null, planKey: null, axis: null, groupsOf: null };
        /** the cell axis's applied recipe as last seen: the recipe its groups are of while edits wait or are checked */
        let _applied = null;
        /** the obs column's recipe the page's group sources were last told of for this plot's own cell axis */
        let _axisRecipeSaid = null;
        /** pendingRows's answer for the plan last looked at (CXG-18): {now, held, rows} */
        let _pending = { now: null, held: null, rows: null };

        function configFrom(raw) {
            const fields = {};
            for (const [k, v] of Object.entries(raw || {})) if (!PANEL_KEYS.includes(k)) fields[k] = v;
            // the zoom is the panel's view, not a field of the configuration
            if ('viewport2D' in fields) _zoom.load(fields.viewport2D);
            delete fields.viewport2D;
            const read = normalizeCellGene(fields);
            _loadNotices = read.notices;
            return read.config;
        }

        /** What a link changed in the Scale, in words, once (a z Scale under z-score mean). Empty when nothing did. Clears what it said. */
        /** How many dots the first size legend on screen has (Plotly's own data of the plot), or null with none drawn. */
        function drawnSizeDots() {
            const data = _dom && _dom.plot && Array.isArray(_dom.plot.data) ? _dom.plot.data : [];
            const legend = data.find((t) => t && t.name === 'size legend');
            return legend && Array.isArray(legend.text) ? legend.text.length : null;
        }

        function takeLoadNotices() {
            const said = _loadNotices.map((n) => (n.scale ? CGV.scaleMoved(CGV.scaling[n.was] || n.was) : '')).filter(Boolean);
            _loadNotices = [];
            return said.join(' ');
        }

        // ---------------------------------------------------------------- life cycle

        function init() {
            D = makeDom(document);
            _initialized = true;
            _message = takeLoadNotices();
            buildDom();
            listen(document, 'click', (e) => {
                const tile = `.tile[data-tile-id="${CSS.escape(_id)}"]`;
                if (!_dom || e.target.closest(`${tile} .az-card__more, ${tile} .cgene-checklist__go, [data-popover="card-menu"]`)) return;
                _sections.closeMenus();
            });
            listen(window, THEME_EVENT, () => { _shown = null; redraw(); });
            // a gene table's filter changed: the genes of its sections may have
            listen(document, 'annzarro:table-filtered', (e) => { if (e.detail && _config.sections.some((s) => s.source === e.detail.id)) sourceEdited(e.detail.id); });
            // a grouping was made, renamed, closed or deleted: the Groups list says so (a gone one by the title it had)
            listen(document, 'annzarro:panels-changed', () => { if (_dom && _controls) _controls.paint(); });
            const loaded = DataManager.isDatasetLoaded();
            _dom.noData.style.display = loaded ? 'none' : 'flex';
            syncControlsWithDataset(_dom.controls, loaded);
            paint();
            return loaded ? datasetReady() : undefined;
        }

        async function datasetReady() {
            try { await loadStructure(); } catch (error) { console.error(`Cell-Gene Plot ${_id}:`, error); }
            if (!_initialized) return;
            readKinds();
            changed({ quiet: true });
        }

        function listen(target, type, fn) {
            target.addEventListener(type, fn);
            _listeners.push([target, type, fn]);
        }

        /** Drop the DOM, the listeners, the records and the handle. The configuration stays: a closed plot is still a plot. */
        function cleanup() {
            for (const [target, type, fn] of _listeners.splice(0)) target.removeEventListener(type, fn);
            for (const stop of _watching.values()) stop();
            _watching.clear();
            if (_dom) binding.releaseHost(_dom.plot);
            if (_resize) _resize.disconnect();
            _resize = null;
            clearTimeout(_refit);
            for (const part of _parts.splice(0)) if (part && part.destroy) part.destroy();
            if (_addGenes) _addGenes.destroy();
        if (_sections) _sections.destroy();
            if (_scene) _scene.destroy();
            _scene = null;
            if (_dom && window.Plotly) window.Plotly.purge(_dom.plot);
            _initialized = false;
            _dom = null;
            _shown = null;
            container.innerHTML = '';
        }

        // ---------------------------------------------------------------- what the dataset holds

        function datasetLayers() {
            const s = structureRead();
            return s ? layerKeys(s) : ['X'];
        }

        /** What each layer holds (core/matrix_kind.py), asked once per dataset: fraction of cells cannot be read on a signed one. */
        function readKinds() {
            const dataset = DataManager.getCurrentDataset();
            if (_kindsOf === dataset) return;
            _kindsOf = dataset;
            _kinds = {};
            const layers = datasetLayers();
            _kindsPending = layers.length;
            const settled = () => {
                if (_kindsOf !== dataset) return;
                _kindsPending--;
                // the genes were held back while the layers' kinds were asked (waitingForKinds): they go now, with the defaults
                if (_kindsPending <= 0 && !freshDefaults()) changed({ quiet: true });
            };
            for (const layer of layers) {
                Promise.resolve(KIND_CLIENT.kind(dataset, layer, { suggest: false })).then((reply) => {
                    if (_kindsOf !== dataset) return;
                    if (reply && reply.kind) {
                        _kinds = { ..._kinds, [layer]: reply.kind };
                        // a new plot's measures follow the kinds (decision 24): the plan may read differently
                        _plan = null;
                        _shown = null;
                        sync();
                        paint();
                        redraw();
                    }
                    settled();
                }, settled);
            }
        }

        /**
         * A new plot's Color and Size from what the layers hold (operator ruling Q2), once every layer's kind is known:
         * the mean on the log-normalised layer and fraction of cells on the counts layer when both are identified. Not an
         * edit, so no undo step; never once the user has chosen either.
         */
        function freshDefaults() {
            if (!_fresh || _kindsPending > 0) return false;
            const next = withFreshMeasures(_config);
            if (next === _config) return false;
            _config = normalizeCellGene(next).config;
            changed();
            return true;
        }

        /**
         * A new plot's Color and Size are not known until every layer's kind is: the genes are not asked for before, or the
         * plot would draw (and report ready) on the layer it started with, then again on the one the defaults pick, and a
         * reader of its state in between gets the first.
         */
        function waitingForKinds() {
            return _fresh && (_kindsOf !== DataManager.getCurrentDataset() || _kindsPending > 0);
        }

        /**
         * `config` with a fresh plot's Color and Size (decision 24, kept by decision 32 on both axis kinds) from all the
         * dataset's layers, or `config` itself when they would not change, the user chose them, or kinds are still asked
         * for. On a grouping axis this may read two layers, as on an obs one.
         */
        function withFreshMeasures(config) {
            if (!_fresh || _kindsPending > 0) return config;
            const d = defaultMeasures(datasetLayers(), _kinds);
            const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
            if (same(d.color, config.color) && same(d.size, config.size)) return config;
            return { ...config, color: d.color, size: d.size };
        }

        /** The grouping of the cell axis, when it is one, or null (an obs column, or none). */
        /** The grouping's display order of a reply's groups (the reply's index at each position), or null for a column. */
        function groupOrderOf(reply) {
            const ord = groupSources().sources.orderOf(axisId(), reply);
            return ord ? ord.groups : null;
        }

        /**
         * The keys of the groups in the order the plot draws them (its clustering or size sort over the grouping's order), the
         * collected small group left out, and whether that differs from the grouping's own order. Null before a drawing.
         */
        function shownGroupOrder(reply, ord) {
            if (!reply || !ord || !_shown || !_shown.order || !Array.isArray(reply.groups)) return null;
            const drawn = Array.from(_shown.order.groups).filter((g) => !isSmallKey(reply.groups[g].key));
            const own = Array.from(ord.groups).filter((g) => !isSmallKey(reply.groups[g].key));
            return { keys: drawn.map((g) => reply.groups[g].key), differs: drawn.length > 0 && drawn.join() !== own.join() };
        }

        function axisGrouping() {
            const axis = _config.cellAxis;
            if (!axis || axis.type !== GROUP_AXIS) return null;
            const p = panelOf(axis.key);
            return typeOf(p) === GROUPING_TYPE ? p : null;
        }

        /**
         * The grouping's expression threshold (its method parameter, decision 34), for a measure with none of its own
         * (CXG-9). 0 on an obs axis.
         */
        function baseThreshold() {
            const g = axisGrouping();
            const r = g ? g.getRecipe() : null;
            return r && isNumber(r.detect_above) ? r.detect_above : 0;
        }

        /** The grouping's clip of its z-scores (its Methods ▾): a number, or null for none; the signature's default on an obs axis. */
        function baseClip() {
            const g = axisGrouping();
            return clipOf(g ? g.getRecipe() : null);
        }

        // ---------------------------------------------------------------- the sections' genes

        /** Watch each section's source for edits (its genes), and stop watching the ones no section names. */
        function watchSources() {
            const wanted = new Set(_config.sections.map((s) => s.source));
            for (const [id, stop] of [..._watching]) {
                if (!wanted.has(id)) { stop(); _watching.delete(id); _lastStatus.delete(id); _resolved.delete(id); }
            }
            for (const id of wanted) {
                if (_watching.has(id)) continue;
                _watching.set(id, onSourceStatus(id, (status) => {
                    // a progress frame of the source's score changes no gene: only an edit, or a source no one reads, is looked at
                    const said = `${status.exists}|${status.state}|${status.key}|${JSON.stringify(status.held)}`;
                    if (status.dependants && _lastStatus.get(id) === said) return;
                    _lastStatus.set(id, said);
                    sourceEdited(id);
                }));
            }
        }

        /** A source's genes may have changed: read them again, and ask for what is new. */
        function sourceEdited(id) {
            const was = _resolved.get(id);
            _resolved.delete(id);
            const now = resolveSource(id);
            if (was && now && was.key === now.key && was.optionsKey === now.optionsKey) { _resolved.set(id, was); paint(); return; }
            _plan = null;
            sync();
            paint();
            redraw();
        }

        /**
         * A section source as the plot reads it: its genes in the dataset, how many it has and lacks, why it has none, its
         * score recipe per method and layer. Read once per change of the source.
         */
        function resolveSource(id) {
            if (_resolved.has(id)) return _resolved.get(id);
            const src = sourceAdapter.get(id);
            let out;
            if (!src) {
                out = { key: 'gone', kind: null, title: titleOfPanel(id), genes: [], total: 0, missing: 0, recipe: null,
                    empty: 'Its signature or gene table is gone.' };
            } else {
                const gate = src.gate(_id);
                if (gate) {
                    out = { key: `gate|${gate.state}`, kind: src.kind, title: src.title, genes: [], total: 0, missing: 0, recipe: null,
                        empty: gate.message || `Waiting for ${src.title}.` };
                } else {
                    const recipe = src.recipe();
                    const counted = sectionGenes(recipe, hasGene);
                    // a box per group holds every gene of its section: genes_per_section bounds the boxes of a box per gene, not these (A7b)
                    const over = boxPerGroup() ? null : tooManyGenesText(src.title, counted.total);
                    out = { key: JSON.stringify([recipe.genes, recipe.down, recipe.input, recipe.method]), kind: src.kind, title: src.title, recipe,
                        total: counted.total, missing: counted.missing, down: counted.down, genes: over ? [] : counted.genes, note: over,
                        // over the cap, a section drawn gene by gene shows none; as one row it may read them all (oneRowFits)
                        over: !!over, allGenes: counted.genes,
                        empty: over || (counted.genes.length ? null : `No gene of ${src.title} is in this dataset.`) };
                }
            }
            // a score parameter (clip, bins, …) changes what a score aggregation reads; the retired offer does not
            out.optionsKey = out.recipe ? JSON.stringify(withoutLegacy(out.recipe)) : '';
            const scored = new Map();
            out.scoreRecipe = (column, layer, extra = null) => {
                if (!out.recipe) return null;
                const k = `${column}\u0001${layer}\u0001${extra ? JSON.stringify(extra) : ''}`;
                if (!scored.has(k)) {
                    const base = { ...out.recipe, method: column, input: layer };
                    // "any gene" (aggregation-unify-080.md 10.1a): the up genes only (the down genes when it has no up ones), the channel's threshold
                    if (extra && extra.anyGene) {
                        const up = out.recipe.genes || [];
                        Object.assign(base, { genes: up.length ? [...up] : [...(out.recipe.down || [])], down: [], detect_above: extra.detect_above });
                    }
                    scored.set(k, serverRecipe(base));
                }
                return scored.get(k);
            };
            _resolved.set(id, out);
            return out;
        }

        // ---------------------------------------------------------------- the request

        /** Box or Violin with one box per gene over every cell shown (design A.3): no grouping is read, the server's `boxes` shape is. */
        function overCells() { return isDistributionMode(_config.mode) && _config.boxes === 'gene_cells'; }

        /** The plot's own source id when it is over cells (utils/group-host.js 'axis:<id>', read through `axisSource()`), else the cell axis's. */
        function axisId() { return overCells() ? `${AXIS_PREFIX}${_id}` : axisSourceId(_id, _config.cellAxis, AXIS_PREFIX); }

        let _boxPlan = null;
        /** What a plot over cells asks the server for: the plan's sections, one feature per gene on the Value layer. Made once per plan. */
        function boxPlan() {
            const plan = currentPlan();
            if (!_boxPlan || _boxPlan.of !== plan) {
                const made = planBoxFeatures({ sections: plan.entries, layer: (_config.color && _config.color.layer) || 'X' });
                // the same recipe object while the request is the same: the sources memoize by it, and an edit that asks nothing new is none
                const recipe = _boxPlan && _boxPlan.plan.key === made.key ? _boxPlan.recipe : boxesRecipe(made);
                _boxPlan = { of: plan, plan: made, recipe };
            }
            return _boxPlan;
        }

        /** What this plot asks of the group sources now, made once per configuration and source edit. */
        function currentPlan() {
            if (_plan) return _plan;
            const dots = _config.mode === 'dots';
            const entries = _config.sections.map((section) => {
                const r = resolveSource(section.source);
                const through = section.rows === 'set' && r.over && oneRowFits(r);
                return { section, genes: through ? r.allGenes : r.genes, through, down: r.down || 0, title: sectionTitle(section, () => r.title), empty: r.empty, scoreRecipe: r.scoreRecipe };
            });
            const threshold = baseThreshold();
            const features = planFeatures({ sections: entries, color: _config.color, size: dots && sizeDrawn() ? _config.size : null,
                height: heightOf(_config), threshold, clip: baseClip() });
            const rowsOf = new Array(entries.length).fill(0);
            for (const row of features.rows) rowsOf[row.section]++;
            const wires = features.features.map((f) => f.wire);
            _plan = { ...features, threshold, clip: baseClip(), entries, reads: geneReads(wires), featureCount: wires.length, option: { features: features.features.map((f) => f.wire), statistics: features.statistics },
                optionKey: features.features.map((f) => f.key).join('\u0003') + JSON.stringify(features.statistics),
                // what the matrix limit and the notices read: each section's rows and genes, the genes read
                shape: entries.map((e, i) => ({ rows: rowsOf[i], genes: e.through ? 0 : e.genes.length })),
                geneCount: new Set(features.features.filter((f) => f.wire.kind === 'gene').map((f) => f.wire.name)).size };
            return _plan;
        }

        /** The request of a Box or Violin the server makes (utils/box-groups.js): the plan's features and rows for Color, the arrangement and Scale. */
        function groupBoxesOf(plan, id) {
            const known = knownGroups(id);
            const off = known && known.reply ? offIndexes(groupSources().sources.orderOf(id, known.reply)).map((i) => known.reply.groups[i].key) : [];
            return groupBoxesRequest({ plan, color: _config.color, threshold: plan.threshold, clip: plan.clip, boxes: _config.boxes || DEFAULT_BOXES,
                scaling: _config.scale || 'none', off });
        }

        /** A Box or Violin with a box per group: its sections hold as many genes as they have. */
        const boxPerGroup = () => isDistributionMode(_config.mode) && _config.boxes === 'group_genes';
        /** What `boxPerGroup` was when the sources were last resolved: a change reads them again. */
        let _resolvedFor = false;
        /** The groups that were off when the server's boxes were last asked for (JSON of their indexes), null before any are known. */
        let _offSaid = null;

        /** Box or Violin over the groups, made by the server (above the matrix limit) and not from a matrix of ours. */
        const serverTier = () => isDistributionMode(_config.mode) && _config.boxes !== 'gene_cells' && _gate.ask === 'all' && _gate.tier === 'server';

        /** Whether a section over `genes_per_section` can be shown as one row: the channels read it as a score, not gene by gene. */
        function oneRowFits(r) {
            const dots = _config.mode === 'dots';
            return oneRowReadsNoGenes({ color: _config.color, size: dots && sizeDrawn() ? _config.size : null, height: heightOf(_config), down: r.down || 0 });
        }

        /** Whether Size can be read on its layer (SHR-27): a size the layer cannot give is drawn as one size, said so. */
        function sizeProblem() {
            const s = _config.size;
            if (!s || s.stat === 'count') return null;
            const g = statisticGrade(s.stat, s.layer, _kinds[s.layer]);
            return g.grade === 'cannot' ? negativeValuesSentence(s.stat, s.layer) : null;
        }
        const sizeDrawn = () => !sizeProblem();

        /** Watch the cell axis with what the plot draws, or stop: nothing is asked with no groups or no genes (CXG-2). */
        function sync() {
            if (!_dom) return;
            const host = _dom.plot;
            const id = axisId();
            if (!id || !_config.sections.length || !DataManager.isDatasetLoaded()) {
                binding.releaseHost(host);
                _gate = { ask: 'all', tooLarge: null, planKey: null, axis: null, groupsOf: null };
                return;
            }
            axisRecipeChanged();
            if (overCells()) {
                // single cells: the boxes of the genes, asked in one request; the matrix limit does not apply (a count of cells is no limit)
                const boxes = boxPlan();
                _gate = { ask: 'all', tooLarge: null, planKey: null, axis: id, groupsOf: null };
                const key = `boxes\u0001${boxes.plan.key}`;
                const rec = binding.recordFor(host, ROLE, { axisId: id, option: {}, optionKey: key });
                rec.plan = null;
                if (rec.optionKey !== key) {
                    rec.optionKey = key;
                    rec.handle.setOption({});
                }
                binding.schedulePaint(host);
                return;
            }
            const plan = currentPlan();
            const gate = gateFor(plan, id);
            // above the limit, or while the groups that decide it are not known, the groups alone (CXG-17)
            // above the matrix limit a Box or Violin is made by the server: the plot's rows go in the request, not its features' moments
            const server = gate.ask === 'all' && gate.tier === 'server';
            const boxes = server ? groupBoxesOf(plan, id) : null;
            const option = server ? { boxes } : gate.ask === 'all' ? plan.option : { features: [], statistics: plan.option.statistics };
            const optionKey = server ? `\u0006${boxes.key}` : gate.ask === 'all' ? plan.optionKey : `\u0004${JSON.stringify(plan.option.statistics)}`;
            const rec = binding.recordFor(host, ROLE, { axisId: id, option, optionKey });
            // the plan first: a value ready at once (every feature held) is read with the plan that asked for it
            rec.plan = plan;
            if (rec.optionKey !== optionKey) {
                rec.optionKey = optionKey;
                rec.handle.setOption(option);
            }
            binding.schedulePaint(host);
        }

        /**
         * The matrix limit for a plan (CXG-17), decided before its genes are asked for: from the groups a ready reply of
         * the cell axis says, when the rows could exceed the limit. A plan let through stays let through while its own
         * request computes (its groups are pending then, not unknown).
         */
        function gateFor(plan, id) {
            // the rows count too: sections that share their genes share their features, so the key alone would let a plot with
            // another number of rows through on the answer given for the one before (Undo of a removed section)
            const box = isDistributionMode(_config.mode) ? { arrangement: _config.boxes || DEFAULT_BOXES, scaling: _config.scale || 'none' } : null;
            if (waitingForKinds()) {
                _gate = { ask: 'groups', tooLarge: null, planKey: null, axis: id, groupsOf: null };
                return _gate;
            }
            const shapeKey = JSON.stringify([plan.shape, box]);
            if (_gate.planKey === plan.optionKey && _gate.shapeKey === shapeKey && _gate.axis === id && _gate.ask === 'all') return _gate;
            const known = knownGroups(id);
            _gate = { ...gateMatrix({ sections: plan.shape, groups: known ? known.count : null, features: plan.featureCount, reads: plan.reads, box }), planKey: plan.optionKey, shapeKey, axis: id,
                groupsOf: known ? known.groupsOf : null };
            return _gate;
        }

        /**
         * The groups of the cell axis as a ready reply of its current groups says them (this plot's, or another
         * consumer's, such as the grouping panel's), with the groups they are of; null while no ready reply has them.
         */
        function knownGroups(id) {
            for (const h of groupSources().sources.handlesOf(id)) {
                const snap = h.read();
                const reply = snap.state === 'ready' && snap.values ? snap.values.reply : null;
                if (reply && Array.isArray(reply.groups)) {
                    // a Box or Violin leaves the groups that are off out of every statistic and of the limits' counts (the server does the same)
                    const off = isDistributionMode(_config.mode) ? offIndexes(groupSources().sources.orderOf(id, reply)).length : 0;
                    return { count: reply.groups.length - off, groupsOf: groupsIdentity(id), reply };
                }
            }
            return null;
        }

        /**
         * What the cell axis's groups are of now: the recipe its consumers show (the stored one, unless edits wait for
         * Update or for their estimate, when it is the one last applied) and the cells shown. A count is good while
         * this stays the same.
         */
        function groupsIdentity(id) {
            const st = groupSources().sources.status(id);
            if (!_applied || _applied.id !== id || (!st.held && !st.checking)) {
                const g = axisGrouping();
                _applied = { id, recipe: g ? g.getRecipe() : axisRecipe(_config.cellAxis) };
            }
            return { recipe: _applied.recipe, subset: DataManager.getSubsetParam() || '' };
        }

        const sameGroups = (a, b) => !!a && !!b && a.recipe === b.recipe && a.subset === b.subset;

        /** Decide the limit again (the groups became known, or changed). */
        function regate() {
            _gate = { ..._gate, planKey: null };
            sync();
        }


        function record() {
            return _dom ? binding.recordsOf(_dom.plot).get(ROLE) || null : null;
        }

        // ---------------------------------------------------------------- the configuration

        /** The saved configuration: the title, the plot's fields and the panel's own page state. */
        function getConfig() {
            syncAxisLabel();          // the kept title of the axis grouping is the one it has now, wherever the config is read from
            const cfg = { title: _title, ..._config };
            if (_zoom.value) cfg.viewport2D = _zoom.value;
            if (_controlsVisible !== undefined) cfg.controlsVisible = _controlsVisible;
            return cfg;
        }

        /** `obj` without `key` (a copy). */
        function withoutKey(obj, key) {
            const out = { ...obj };
            delete out[key];
            return out;
        }

        /** `next` as a commit makes it, from the configuration `base`. */
        function prepare(next, base) {
            // Side Fixed (Plot Options ▸ Axes, in 3D) keeps the edges the labels are on now: read from the camera on screen
            const l3 = next && next.labels3d;
            if (l3 && l3.side === 'fixed' && !l3.edges) next = { ...next, labels3d: { ...l3, edges: (_scene ? _scene.currentEdges() : { x: 'min', y: 'max' }) } };
            // a link from before keeps its px dot range (`dotSizes`) until Largest dot (Plot Options) is moved: then the
            // largest dot is a share of its cell, as the slider says (its smallest is already Smallest dot, sections.js)
            if (base.dotSizes !== undefined && next.dotScale !== base.dotScale) next = withoutKey(next, 'dotSizes');
            return next;
        }

        /** One undoable step: the configuration becomes `next`. */
        function commit(next, label, { said = '' } = {}) {
            _tx.cancel();
            next = prepare(next, _config);
            if (JSON.stringify(next) === JSON.stringify(_config)) return;
            _undo.push(label, [JSON.stringify(_config)]);
            _config = normalizeCellGene(next).config;
            _message = said;
            changed();
        }

        function undo() {
            _tx.cancel();
            const step = _undo.pop();
            if (!step) return false;
            _config = normalizeCellGene(JSON.parse(step.before[0])).config;
            _message = `Undone: ${step.label}.`;
            changed();
            settleMade(_id, _config);          // a grouping this plot made, that the config no longer names, closes while it is untouched
            return true;
        }

        /** The configuration changed: what is asked, what is drawn, the saved state and the history follow. */
        function changed({ quiet = false, drawn = false } = {}) {
            if (_resolvedFor !== boxPerGroup()) { _resolvedFor = boxPerGroup(); _resolved.clear(); }
            _plan = null;
            axisRecipeChanged();
            watchSources();
            sync();
            paint();
            if (!drawn) redraw();      // a transaction's last preview drew this configuration already
            if (!quiet && window.sessionManager && typeof window.sessionManager.notifyPanelUpdate === 'function') window.sessionManager.notifyPanelUpdate();
        }

        /**
         * An obs cell axis is this plot's own source ('axis:<id>', group-host.js), read through `axisSource()`: a new
         * column is a new recipe under the same id, which the group sources hear of only when told. Untold, the plot
         * kept drawing the groups of the column it had (an edit, Undo, Back or Forward of Groups), while a link of the
         * same configuration drew the new ones.
         */
        function axisRecipeChanged() {
            const axis = _config.cellAxis;
            const recipe = overCells() ? boxPlan().recipe : axis && axis.type === 'obs' ? axisRecipe(axis) : null;
            if (!recipe || recipe === _axisRecipeSaid) return;
            const had = _axisRecipeSaid;
            _axisRecipeSaid = recipe;
            if (had && _initialized) groupSources().sources.sourceChanged(axisId());
        }

        function updateConfig(config) {
            if (!config) return;
            _tx.cancel();
            if (config.title && config.title !== _title) { _title = config.title; paint(); }
            if (config.controlsVisible !== undefined) {
                _controlsVisible = config.controlsVisible;
                showControls();
            }
            const keys = Object.keys(config).filter((k) => !PANEL_KEYS.includes(k));
            if (!keys.length) return;
            if (keys.includes('color') || keys.includes('size')) _fresh = false;
            // Back and Forward give a whole configuration (it has the version); a remap gives the fields it rewrote.
            // Either way the configuration as saved, with no undo step
            // a whole configuration without a zoom is a fitted plot
            const zoomMoved = 'version' in config && _zoom.load(config.viewport2D);
            _config = configFrom('version' in config ? config : { ..._config, ...config });
            _resolved.clear();
            const notices = takeLoadNotices();
            if (notices) _message = notices;
            if (_initialized) changed({ quiet: true });
            if (zoomMoved && _dom && _dom.plot) _zoom.apply(_dom.plot, _zoom.value).catch(() => {});
        }

        // ---------------------------------------------------------------- edits

        const sectionName = (i) => sectionTitle(_config.sections[i], titleOfPanel);

        function setAxis(axis) {
            // a fresh plot's Color and Size follow the layers' kinds (decision 24), in the same step
            // a grouping is kept with the title it had, so a deleted one is still named (as a Cell Plot's cell-group setting keeps `label`)
            if (axis.type !== 'obs' && panelOf(axis.key)) axis = { ...axis, label: titleOfPanel(axis.key) };
            commit(withFreshMeasures({ ..._config, cellAxis: axis }), `groups ${axis.type === 'obs' ? axis.key : titleOfPanel(axis.key)}`);
        }

        /**
         * Edit names and order… of a column on the Groups row (UX 4.4 step 2): a Cell Grouping of that one column is made beside the
         * plot and the row switches to it, in one undo step; the groups, names and colours stay as they were, since a one-factor
         * grouping takes the column's own. The new list's first group takes the focus.
         */
        function makeGrouping() {
            const axis = _config.cellAxis;
            if (!axis || axis.type !== 'obs') return;
            const { recipe } = normalizeGrouping({ partitionings: [{ source: { type: 'obs', key: axis.key } }] });
            const panel = PanelManager.createPanelNextTo(GROUPING_TYPE, _id, { ...recipe, title: axis.key });
            if (!panel) return;
            setAxis({ type: GROUP_AXIS, key: panel.getId() });
            if (typeof panel.focusGroupList === 'function') panel.focusGroupList();
        }

        function newGrouping() {
            const panel = makeEmptyGrouping(_id);
            if (!panel) return;
            setAxis({ type: GROUP_AXIS, key: panel.getId() });
            announceMade(_id, () => undo());
        }

        function addGenesFrom(id) {
            commit(addSection(_config, id), `add genes of ${titleOfPanel(id)}`);
        }

        function newSignature() {
            const panel = PanelManager.createPanelNextTo('gene-signature', _id);
            if (panel) addGenesFrom(panel.getId());
        }

        function sectionOp(i, op) {
            const name = sectionName(i);
            const n = _config.sections.length;
            if (op === 'duplicate') commit(duplicateSection(_config, i, name), `duplicate ${name}`);
            else if (op === 'remove') commit(removeSection(_config, i), `remove ${name}`, { said: `Removed ${name}.` });
            else if (op === 'open') openSignature(_config.sections[i].source, _id);
            else if (op === 'up' && i > 0) move(i, i - 1);
            else if (op === 'down' && i < n - 1) move(i, i + 1);
        }

        function move(from, to) {
            const name = sectionName(from);
            commit(moveSection(_config, from, to), `move ${name}`, { said: `${name} moved to position ${to + 1} of ${_config.sections.length}` });
            _sections.focus(to);
        }

        // ---------------------------------------------------------------- DOM

        function buildDom() {
            const { el } = D;
            const root = el('div', { class: 'cgene-panel', data: { panelId: _id, state: 'empty' } });
            root.insertAdjacentHTML('afterbegin', noDatasetScreenHtml(_id));
            _addGenes = createAddGenes({ D, sources: addSources, on: { add: addGenesFrom, newSignature } });
            _sections = createSectionList({ D, model: sectionsModel, on: {
                rows: (i, rows) => commit(setSectionRows(_config, i, rows), `${sectionName(i)} as ${rows === 'set' ? 'one row' : 'genes'}`),
                title: (i, text) => commit(setSectionTitle(_config, i, text), `rename ${sectionName(i)}`),
                op: sectionOp, move
            } });
            _controls = createControls({ D, model: controlsModel, sections: _sections.element, addGenes: _addGenes.element, on: {
                axis: setAxis, newGrouping,
                mode: (mode) => commit({ ..._config, mode }, VOCABULARY.cellGene.box.undo[mode] || 'change the mode'),
                boxes: (boxes) => commit({ ..._config, boxes }, VOCABULARY.cellGene.box.undo[boxes] || 'change what a box holds'),
                stat: setStat, layer: setLayer, above: setThreshold,
                scale: (value) => commit({ ..._config, scale: value }, 'scale'),
                swap: (on) => commit({ ..._config, swap: on }, 'swap axes')
            } });
            const undoBtn = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgene-undo', disabled: true, on: { click: () => undo() } }, 'Undo');
            const message = el('div', { class: 'cgene-message', role: 'status', aria: { live: 'polite' } });
            _checklist = createChecklist({ D, on: {
                groups: () => { revealControls(); _dom.controls.querySelector('.cgene-axis-type').focus(); },
                // opened after this click has finished bubbling: the pop-over's click-away would take it for a click outside
                genes: () => { revealControls(); setTimeout(() => { if (_dom && _addGenes) _addGenes.open(); }, 0); }
            } });
            const checklist = _checklist.element;
            // One cell per group (CXG-27): the size can only be 0 or 100, so a heatmap says more
            const hint = el('div', { class: 'cgene-hint', role: 'status', hidden: true },
                el('span', { text: STATES.oneCell }), ' ',
                el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgene-hint__do',
                    on: { click: () => commit({ ..._config, mode: 'heatmap' }, 'show as a heatmap') } }, STATES.buttons.heatmap));
            const alloffText = el('span', { class: 'cgene-alloff__text' });
            const alloff = el('div', { class: 'cgene-alloff', role: 'status', hidden: true }, alloffText, ' ',
                el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgene-alloff__open',
                    on: { click: () => { const g = axisGrouping(); if (g) openGroupingPanel(g.getId()); } } }, VOCABULARY.cellGene.openGrouping));
            const plot = el('div', { class: 'cgene-plot', role: 'img', aria: { label: _title } });
            plot.__azPanelId = _id;
            plot.__azCellGene = true;
            plot.__azChooser = null;
            const area = el('div', { class: 'cgene-area' }, plot, el('div', { class: 'cgene-empty' }, checklist));
            // Cluster ▾, Values ▾ and Plot Options are pop-overs (cell-gene/options.js), out of the panel's flow
            // the shared plot toolbar (ui/plot-toolbar.js): [3D] [Swap axes] [Cluster ▾] [Values ▾] ... [Undo] [Plot Options], as in every plot
            _toolbar = createPlotToolbar({ className: 'cgene-toolbar', undo: undoBtn });
            _controls.element.append(_toolbar.element);
            root.append(_controls.element, message, hint, alloff, area);
            root.addEventListener('keydown', onKey);
            container.innerHTML = '';
            container.appendChild(root);
            plot.__azChooser = root.querySelector('.cgene-axis-key');
            _dom = { root, controls: _controls.element, undoBtn, message, checklist, hint, alloff, alloffText, plot, area,
                noData: root.querySelector(`#loading-screen-${_id}`) };
            _scene = mountSceneHost(plot, {
                cameraOf: () => _config.camera, tagKey: 'cgene-3d', words: { ...VOCABULARY.view3d, leftOut: W3.leftOut },
                labelSpec: () => (_shown && _shown.model && _shown.model.view === '3d' ? {} : null),
                // the camera into the configuration: a view, like Cell Plot's zoom, so no undo step and no redraw
                storeView: ({ camera }) => {
                    if (_config.view !== '3d') return;
                    const next = { ..._config };
                    if (camera === undefined) delete next.camera; else next.camera = camera;
                    if (JSON.stringify(next) === JSON.stringify(_config)) return;
                    _config = normalizeCellGene(next).config;
                    if (window.sessionManager && typeof window.sessionManager.notifyPanelUpdate === 'function') window.sessionManager.notifyPanelUpdate();
                }
            });
            if (typeof ResizeObserver !== 'undefined') {
                _resize = new ResizeObserver(() => {
                    if (!_dom || !_dom.plot._fullLayout) return;
                    fitToContainer(_dom.plot);
                    // the figure is laid out in px (labels that fit, legend lines, dots that fill their cells): a new
                    // size, once it settles, builds it again (no request; the values are the same)
                    clearTimeout(_refit);
                    _refit = setTimeout(refit, 150);
                });
                _resize.observe(area);
                // the plot itself too: the status strip under it takes height from it inside the same area
                _resize.observe(plot);
            }
            showControls();
            mountParts();
        }

        /** A statistic setting keeps its own threshold across a change of statistic or layer (CXG-9). */
        const withThreshold = (spec) => (isNumber(spec.detect_above) ? { detect_above: spec.detect_above } : {});
        const measureName = (which) => which;

        /** A measure's statistic (WP-4, decision 31): its layer stays when it can give the statistic, else the first that can, said once. */
        function setStat(which, stat) {
            if (which === 'height') { setHeightStat(stat); return; }
            _fresh = false;
            const spec = _config[which];
            if (stat === 'count') {
                commit({ ..._config, [which]: { ...withThreshold(spec), stat } }, `${measureName(which)} statistic`);
                return;
            }
            const { layer, say } = pickLayer({ datasetLayers: datasetLayers(), kinds: _kinds, stat, preferred: spec.layer });
            let config = { ..._config, [which]: { ...withThreshold(spec), stat, layer } };
            const said = say;
            // under z-score mean the colour is a z-score already: a z Scale moves to None in this same step, said once (2.2)
            let scaleSaid = '';
            if (config.scale && !scalingGrade(config.scale, config.color.stat).ok) {
                scaleSaid = CGV.scaleMoved(CGV.scaling[config.scale]);
                config = { ...config };
                delete config.scale;
            }
            commit(config, `${measureName(which)} statistic`, { said: [said, scaleSaid].filter(Boolean).join(' ') });
        }

        /**
         * Height's statistic (UX 6b): Same as Color stores none; a statistic of its own starts from Color's layer and
         * threshold, so the bars read what the colors read until a layer is chosen.
         */
        function setHeightStat(stat) {
            if (stat === SAME_AS_COLOR) {
                const next = { ..._config };
                delete next.height;
                commit(next, 'height same as color');
                return;
            }
            const spec = _config.height || _config.color;
            if (stat === 'count') {
                commit({ ..._config, height: { ...withThreshold(spec), stat } }, 'height statistic');
                return;
            }
            const { layer, say } = pickLayer({ datasetLayers: datasetLayers(), kinds: _kinds, stat, preferred: spec.layer || _config.color.layer });
            commit({ ..._config, height: { ...withThreshold(spec), stat, layer } }, 'height statistic', { said: say });
        }

        /** A measure's layer (WP-4): Color and Size may read different layers; each gene is then read on both. */
        function setLayer(which, layer) {
            if (which !== 'height') _fresh = false;
            commit({ ..._config, [which]: { ..._config[which], layer } }, `${measureName(which)} layer`);
        }

        /**
         * A measure's expression threshold, beside it (WP-4): a number from 0 up, else the box shows the one in force. On a
         * grouping axis the box is an override of the grouping's Expressed above (decision 35): emptied, the measure follows
         * the grouping again.
         */
        function setThreshold(which, text) {
            const spec = _config[which];
            if (axisGrouping() && String(text).trim() === '') {
                if (!spec || !isNumber(spec.detect_above)) { paint(); return; }
                if (which !== 'height') _fresh = false;
                const next = { ...spec };
                delete next.detect_above;
                commit({ ..._config, [which]: next }, `${measureName(which)} threshold follows the grouping`);
                return;
            }
            const p = parseThresholdText(text);
            if (!p.ok) { paint(); return; }
            // on an obs axis there is no grouping to follow: 0 is the default, so the box says what the plot does and the button
            // has no `>0` suffix; a grouping axis keeps 0 as an override of the grouping's own threshold
            if (!axisGrouping() && p.value === baseThreshold() && spec && isNumber(spec.detect_above)) {
                if (which !== 'height') _fresh = false;
                const next = { ...spec };
                delete next.detect_above;
                commit({ ..._config, [which]: next }, `${measureName(which)} threshold`);
                return;
            }
            if (!axisGrouping() && p.value === baseThreshold() && !(spec && isNumber(spec.detect_above))) { paint(); return; }
            if (spec && spec.detect_above === p.value) { paint(); return; }
            if (which !== 'height') _fresh = false;
            commit({ ..._config, [which]: { ...spec, detect_above: p.value } }, `${measureName(which)} threshold`);
        }

        /** Show a grouping's panel (reopened beside this one when closed), its list focused. */
        function openGroupingPanel(gid) {
            const g = panelOf(gid);
            if (!g) return;
            const open = isOpen(g);
            const panel = open ? g : PanelManager.reopenClosedPanel(gid, { nextTo: _id });
            if (panel && typeof panel.focusGroupList === 'function') panel.focusGroupList();
        }

        function mountParts() {
            const ctx = {
                panelId: _id, D, config: () => _config, set: (patch, label) => commit({ ..._config, ...patch }, label), transaction, undo,
                // the drawing as last drawn, for the clustering's sentences and Download CSV
                drawn: () => (_shown && _shown.model ? { model: _shown.model, order: _shown.order } : null),
                // the recipe the cell axis's groups are of, for "Within <first factor>"
                recipe: shownRecipe, titleOf: sourceTitleOf,
                // the grouping on the Groups row, with the state of its order, for the Order of the groups section (UX 4.4)
                grouping: () => {
                    const g = axisGrouping();
                    if (!g) return null;
                    const reply = _shown && _shown.inputs && _shown.inputs[0] && _shown.inputs[0].reply;
                    const ord = reply ? groupSources().sources.orderOf(axisId(), reply) : null;
                    return { id: g.getId(), title: titleOfPanel(g.getId()), status: ord ? ord.status : null, shown: shownGroupOrder(reply, ord) };
                },
                // "Use this order in the grouping": the order drawn becomes the grouping's list, one step of the grouping
                groupsColumn: () => (_config.cellAxis && _config.cellAxis.type === 'obs' ? _config.cellAxis.key : null),
                makeGrouping,
                pushOrder: () => {
                    const g = axisGrouping();
                    const reply = _shown && _shown.inputs && _shown.inputs[0] && _shown.inputs[0].reply;
                    const shown = reply ? shownGroupOrder(reply, groupSources().sources.orderOf(axisId(), reply)) : null;
                    if (!g || !shown || !shown.differs || typeof g.setOrderFromPlot !== 'function') return null;
                    const pushed = g.setOrderFromPlot(shown.keys, _title);
                    // every place of the grouping is in use: nothing was written, and the sentence says what frees one
                    if (typeof pushed === 'string') return { refused: pushed };
                    if (!pushed) return null;
                    return { title: titleOfPanel(g.getId()), undo: () => g.undoLast() };
                },
                // Edit names and order…: the grouping's list, opened if closed, its first group focused
                openGrouping: (gid) => openGroupingPanel(gid),
                title: () => _title,
                // the matrix drawn, for the 3D cap; the image export of Plot Options
                shape: () => (_shown ? { rows: _shown.rows, groups: _shown.groups } : null),
                exportOff: (format) => (_scene ? _scene.exportOff(format) : ''),
                // what is drawn: a stored 3D over the bar cap is drawn in 2D, and the controls follow the view on screen
                // and the size legend's dots drawn now (Size legend dots' placeholder), read from the plot itself
                facts: () => ({ ...(_shown && _shown.model ? { drawn3d: _shown.model.view === '3d', sizeDots: drawnSizeDots() } : {}), serverBoxes: serverTier() || undefined }),
                exportImage: (format, settings = {}) => { if (_dom && _shown) exportPlot(_dom.plot, format, settings, 'full'); },
                copyImage: (settings) => { if (_dom && _shown) copyPlotToClipboard(_dom.plot, settings); },
                // the shared Plot Options (WP-5a): a whole configuration as one undoable step, or (the session default
                // followed) without one; the plot's size on screen, for an export of the size shown
                commit: (next, label) => commit(next, label),
                replace: (next) => { _tx.cancel(); _config = normalizeCellGene(next).config; changed(); },
                plotSize: () => (_dom ? { width: _dom.plot.clientWidth, height: _dom.plot.clientHeight } : {}),
                plot: () => (_dom ? _dom.plot : null),
                toolbar: _toolbar,
                // a tag of the plot's status strip (the clustering's sentences)
                tag: (kind, tag) => { if (_dom) setStatusTag(_dom.plot, kind, tag); }
            };
            _parts.push(PARTS.options.mount(_controls.layoutSlot, ctx));
            // [3D] [Swap axes] [Cluster ▾] [Values ▾] … [Undo] [⚙ Plot Options] (decision 39): Swap axes after 3D, both views
            if (_toolbar) _toolbar.add({ actions: [_controls.swap] });
            // a gene clicked is focused; a group's label offers Open grouping when the groups are a grouping's (CXG-15)
            _parts.push(PARTS.clicks.mount(_dom.area, {
                D, plot: _dom.plot, drawn: () => (_shown ? _shown.model : null),
                grouping: () => { const g = axisGrouping(); return g ? g.getId() : null; },
                open: (id) => openPanel(id, _id),
                focus: (gene) => DataManager.setFocusedGene(gene), focused: () => DataManager.getFocusedGene()
            }));
        }

        /** The grouping recipe the cell axis's groups are of: the one last applied, or the stored one. */
        function shownRecipe() {
            const id = axisId();
            return id ? groupsIdentity(id).recipe : null;
        }

        /** Toggle Controls: the control grid hides, the plot stays. */
        function showControls() {
            if (!_dom) return;
            const visible = _controlsVisible !== false;
            if (!visible || _dom.controls.dataset.controlsHidden === 'true') setControlsVisible(_dom.controls, visible);
        }

        function onKey(e) {
            const typing = e.target && (e.target.tagName === 'INPUT' && (e.target.type === 'text' || e.target.type === 'number'));
            if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z' && !typing) {
                if (undo()) e.preventDefault();
            }
        }

        // ---------------------------------------------------------------- models of the controls

        function addSources() {
            const list = sourceList();
            return ['signature', 'table'].map((kind) => ({ heading: KIND_HEADING[kind], items: list.filter((s) => s.kind === kind) }));
        }

        function measure(spec, consumer) {
            const g = axisGrouping();
            return measureModel({ spec, datasetLayers: datasetLayers(), kinds: _kinds, threshold: isNumber(spec.detect_above) ? spec.detect_above : baseThreshold(),
                grouping: g ? { title: g.getTitle(), value: baseThreshold(), id: g.getId() } : null, consumer,
                // what the rest is, said on the statistic's button when a grouping of several factors is drawn (A5 P1)
                note: spec.stat === 'mean_vs_rest' && _vsRest ? _vsRest.rest || '' : '' });
        }

        /** Height's row: its own measure, or Same as Color (Color's statistics listed after it, no layer, no threshold). */
        function heightModel() {
            const own = _config.height;
            const m = measure(own || _config.color, 'height');
            const stats = [{ value: SAME_AS_COLOR, label: W3.sameAsColor }, ...m.stats];
            return own ? { ...m, stats } : { ...m, stat: SAME_AS_COLOR, layer: undefined, stats, layers: [], threshold: null };
        }

        /** The axis grouping's title as last seen is kept in the config (`label`), without a step: a rename follows, a deleted grouping is still named. */
        function syncAxisLabel() {
            const axis = _config.cellAxis;
            const panel = axis && axis.type !== 'obs' ? panelOf(axis.key) : null;
            // only a title already kept follows: a link made before has none, and opens unchanged
            if (panel && axis.label && axis.label !== panel.getTitle()) axis.label = panel.getTitle();
        }

        function controlsModel() {
            syncAxisLabel();
            const open = new Set(PanelManager.getActivePanels().map((p) => p.getId()));
            const all = PanelManager.getAllPanels().filter((p) => typeOf(p) === GROUPING_TYPE).map((p) => ({ id: p.getId(), title: p.getTitle(), open: open.has(p.getId()) }));
            return {
                axis: _config.cellAxis || null,
                choices: axisChoices({ structure: structureRead(), self: _id, groupings: all, loops: wouldLoop }),
                mode: _config.mode,
                boxes: _config.boxes || DEFAULT_BOXES,
                // Gene, over cells needs the server's `boxes` shape (slice A6)
                boxesOverCells: true,
                // above the matrix limit the server makes the boxes: the Value row says a change reads again
                serverBoxes: serverTier(),
                // each measure: statistic, layer (all of them, graded: SHR-27, decision 31) and its threshold (WP-4)
                color: measure(_config.color, 'color'),
                size: measure(_config.size, 'size'),
                // 3D's Height (UX 6b): Same as Color first; shown while 3D is on, kept while it is off
                height: heightModel(),
                view3d: _config.view === '3d',
                scale: _config.scale || 'none',
                swap: !!_config.swap
            };
        }

        /** The sections' rows: title, source, count and, for a one-row section, the rule in force as its tooltip. */
        function sectionsModel() {
            return {
                sections: _config.sections.map((section) => {
                    const r = resolveSource(section.source);
                    const title = sectionTitle(section, () => r.title);
                    return {
                        title, rows: section.rows,
                        // `signature · 8 genes`, or `signature Source · 8 genes` when the title is the user's own; the first genes after it
                        summary: r.kind ? `${KIND_WORD[r.kind] || r.kind}${title !== r.title ? ` ${r.title}` : ''} · ${sectionLine(r)}` : r.empty,
                        preview: r.genes && r.genes.length ? `${r.genes.slice(0, 6).join(', ')}${r.genes.length > 6 ? ', \u2026' : ''}` : '',
                        note: r.kind && r.empty ? r.empty : null,
                        // a section over the genes a section draws, whose channels need no gene one by one: one row is a way out
                        way: r.over && section.rows !== 'set' && oneRowFits(r) ? { rows: 'set', label: 'Show as one row' } : null,
                        rule: section.rows === 'set' ? rowReading({ color: withGroupingThreshold(_config, baseThreshold()).color, size: _config.mode === 'dots' && sizeDrawn() ? withGroupingThreshold(_config, baseThreshold()).size : null }, r.down || 0) : null
                    };
                })
            };
        }

        // ---------------------------------------------------------------- painting

        /** The plot's state in one word (data-state), for the styles and the tests (states.js plotState). */
        function stateOf() {
            if (!DataManager.isDatasetLoaded()) return 'nodata';
            if ((!_config.cellAxis && !overCells()) || !_config.sections.length) return 'empty';
            const rec = record();
            if (!rec) return 'empty';
            const snap = rec.handle.read();
            if (_shown && _shown.allOff && snap.state === 'ready' && _shown.key === (snap.shownKey || snap.key)) return 'alloff';
            const state = plotState(snap, { tooLarge: !!_gate.tooLarge, drawn: !!_shown && _shown.key === (snap.shownKey || snap.key) });
            // the values came but Plotly threw drawing them: failed, not "drawing" for good
            return state === 'drawing' && _drawFailed && _drawFailed.key === (snap.shownKey || snap.key) ? 'failed' : state;
        }

        /** What the plot's notices are worded from (states.js describePlot): counts made once per plan, nothing per gene. */
        function plotFacts() {
            const plan = _plan;
            const cells = DataManager.getCells();
            return {
                genes: plan ? plan.geneCount : 0,
                // each gene read once per layer and threshold (WP-4): the notices count both layers
                reads: plan ? plan.reads : null,
                cells: cells && Number.isFinite(Number(cells.length)) ? Number(cells.length) : null,
                layer: (_config.color && _config.color.layer) || null,
                tooLarge: _gate.tooLarge,
                ways: matrixWays(),
                ownJobAhead: () => ownJobAhead(PanelManager.getActivePanels()
                    .filter((p) => typeOf(p) === TYPE && p.getId() !== _id && typeof p.axisSnapshot === 'function')
                    .map((p) => ({ title: p.getTitle(), snap: p.axisSnapshot() })))
            };
        }

        /**
         * The ways out of a matrix over `matrix_values` that would draw (cell-gene-model.js matrixWaysOut), each with its
         * section's title for the button. Empty unless the plot is refused for the size of its matrix.
         */
        function matrixWays() {
            const t = _gate.tooLarge;
            if (!t || (t.reason && t.reason !== 'box_values') || !_plan) return [];
            const sections = _plan.shape.map((s, i) => ({ ...s, oneRow: _config.sections[i] && _config.sections[i].rows === 'set' }));
            if (t.reason === 'box_values') {
                return boxWaysOut({ groups: t.groups, sections, arrangement: _config.boxes || DEFAULT_BOXES, scaling: _config.scale || 'none' })
                    .map((w) => ({ ...w, title: _plan.entries[w.section].title }));
            }
            return matrixWaysOut({ groups: t.groups, sections, features: _plan.featureCount })
                .map((w) => ({ ...w, title: _plan.entries[w.section].title }));
        }

        /** A way out of the matrix limit: one undoable step (the section as one row, or removed). */
        function takeMatrixWay(way) {
            if (!way || !_config.sections[way.section]) return;
            if (way.kind === 'one_row') commit(setSectionRows(_config, way.section, 'set'), `${way.title} as one row`, { said: `${way.title} is shown as one row.` });
            else if (way.kind === 'remove') commit(removeSection(_config, way.section), `remove ${way.title}`, { said: `${way.title} was removed.` });
        }

        /** The controls, shown when Toggle Controls hid them: a notice's or the checklist's button goes to one. */
        function revealControls() {
            if (_controlsVisible === false) { _controlsVisible = true; showControls(); }
        }

        /** Asks first, Fewer genes (UX 3.5): the section list, at its first section. */
        function fewerGenes() {
            if (!_dom) return;
            revealControls();
            if (_config.sections.length) _sections.focus(0);
            else _dom.controls.querySelector('.cgene-add').focus();
        }

        /**
         * The store said something of the cell axis: the state word follows, and groups ready that are not drawn yet are
         * drawn (a progress frame costs a read of the handle and nothing else).
         */
        function snapshotChanged(snap) {
            if (!_dom) return;
            // over cells there are no groups to count and no matrix to limit: the values drawn, or the state word
            if (overCells()) {
                if (snap.state === 'ready' && snap.values && (!_shown || _shown.key !== (snap.shownKey || snap.key))) { redraw(); return; }
                _state = stateOf();
                _dom.root.dataset.state = _state;
                return;
            }
            // the grouping's Expressed above was edited (Methods ▾, decision 34): it is outside the grouping's hash, so the
            // groups stay; the measures that follow it are read again at the new threshold
            if (_plan && (_plan.threshold !== baseThreshold() || _plan.clip !== baseClip())) {
                _plan = null;
                sync();
                paint();
                redraw();
                return;
            }
            // a group turned off or on changes the groups the boxes of a Box or Violin are made of: the server's request names them (A7b)
            if (isDistributionMode(_config.mode)) {
                const known = knownGroups(axisId());
                const sig = known && known.reply ? JSON.stringify(offIndexes(groupSources().sources.orderOf(axisId(), known.reply))) : null;
                if (_offSaid !== null && sig !== null && sig !== _offSaid) { _offSaid = sig; regate(); paint(); redraw(); return; }
                if (sig !== null) _offSaid = sig;
            }
            // the groups changed since they were counted (the grouping was edited): unknown again, so with rows that could
            // exceed the limit the groups go first, before any gene (CXG-17, Q4)
            if (_gate.ask === 'all' && _gate.groupsOf && !sameGroups(groupsIdentity(axisId()), _gate.groupsOf)) {
                regate();
                paint();
                redraw();
                return;
            }
            // the groups the limit waits for are known, or the groups changed: decide again (CXG-17)
            if (snap.state === 'ready' && snap.values && snap.values.reply && Array.isArray(snap.values.reply.groups)) {
                const grown = _plan && gateMatrix({ sections: _plan.shape, groups: snap.values.reply.groups.length, features: _plan.featureCount,
                    reads: _plan.reads }).ask !== 'all';
                if (_gate.ask !== 'all' || grown) {
                    regate();
                    paint();
                    redraw();
                    return;
                }
            }
            if (snap.state === 'ready' && snap.values && (!_shown || _shown.key !== (snap.shownKey || snap.key))) { redraw(); return; }
            // the plan changed to one whose features are all held in these values (the request key moved, nothing to fetch):
            // the same values are drawn again under the new plan
            if (snap.state === 'ready' && snap.values && _shown && _planOf.has(snap.values)
                && _shown.inputs[1] !== heldPlan(_planOf.get(snap.values))) { redraw(); return; }
            // a color changed in the grouping: the strips and their legend are drawn again, with nothing asked of the server
            if (snap.state === 'ready' && snap.values && snap.values.reply && _shown && _shown.colours
                && groupSources().sources.coloursOf(axisId(), snap.values.reply).factors !== _shown.colours) { redraw(); return; }
            // the grouping's order changed (a move, a sort): the rows and strips are ordered again, nothing asked of the server
            if (snap.state === 'ready' && snap.values && snap.values.reply && _shown && _shown.inputs[6] !== undefined
                && groupSources().sources.orderOf(axisId(), snap.values.reply) !== _shown.inputs[6]) { redraw(); return; }
            // a section added while the others are drawn: its placeholder rows, once per plan, not per progress frame (CXG-18)
            if (snap.state === 'updating' && snap.values && _plan && _pending.now !== _plan && _planOf.has(snap.values) && _planOf.get(snap.values) !== _plan) {
                redraw();
                return;
            }
            _state = stateOf();
            _dom.root.dataset.state = _state;
        }

        function paint() {
            if (!_dom) return;
            _controls.paint();
            _sections.paint();
            _state = stateOf();
            _dom.root.dataset.state = _state;
            _checklist.paint({ groups: !!_config.cellAxis || overCells(), genes: !!_config.sections.length });
            // No size (SHR-27): the dots at one size, said in the strip
            const noSize = _config.mode === 'dots' && _state !== 'empty' ? sizeProblem() : null;
            setStatusTag(_dom.plot, 'cgene-nosize', noSize ? { text: STATES.tags.noSize, title: noSize, severity: 'warning', pop: { text: noSize } } : null);
            _dom.hint.hidden = !(_shown && _shown.oneCell && _config.mode === 'dots');
            _dom.alloff.hidden = !(_shown && _shown.allOff);
            if (_shown && _shown.allOff) _dom.alloffText.textContent = VOCABULARY.cellGene.allOff(_shown.allOff.title);
            _dom.area.classList.toggle('cgene-area--empty', _state === 'empty');
            const step = _undo.peek();
            _dom.undoBtn.disabled = !step;
            _dom.undoBtn.title = step ? `Undo: ${step.label}` : 'Nothing to undo';
            _dom.undoBtn.setAttribute('aria-label', step ? `Undo: ${step.label}` : 'Undo');
            _dom.message.textContent = _message;
            _dom.plot.setAttribute('aria-label', _title);
            for (const part of _parts) if (part && part.update) part.update();
        }

        // ---------------------------------------------------------------- drawing

        /**
         * The plan to draw `asked`'s values under: the current plan when every feature it needs is one `asked` asked for (a
         * switch that changes what the rows are, or the statistics listed, with nothing new to fetch), else `asked`. The values
         * are read through `asked`'s features; only the rows come from the plan drawn.
         */
        function heldPlan(asked) {
            if (!_plan || _plan === asked) return asked;
            const keys = new Set(asked.features.map((f) => f.key));
            return _plan.features.every((f) => keys.has(f.key)) ? _plan : asked;
        }

        /** Draw what the store holds for the cell axis (the figure of panels/cell-gene/draw.js). Never asks for anything. */
        async function redraw() {
            if (!_dom) return;
            const token = ++_drawToken;
            const rec = record();
            const snap = rec ? rec.handle.read() : null;
            if (snap && snap.state === 'ready' && snap.values && !_planOf.has(snap.values)) _planOf.set(snap.values, rec.plan || currentPlan());
            if (overCells()) { await redrawCells(token, rec, snap); return; }
            // above the matrix limit the server makes a Box or Violin's boxes over the groups (A7b)
            if (serverTier()) { await redrawCells(token, rec, snap, 'server'); return; }
            // the values of a plot over cells or of the server's boxes are not moments: while another entry computes, the drawing stays as it is
            const values = snap && snap.values && !snap.values.boxes ? snap.values : null;
            let plan = values ? _planOf.get(values) : null;
            // a newer plan asking for the same features reads these values as well, and may read them differently: a
            // Height of its own on Color's layer adds no feature but gives each row its height (UX 6b)
            if (plan && snap.state === 'ready' && _plan && _plan !== plan && _plan.optionKey === plan.optionKey) {
                plan = _plan;
                _planOf.set(values, plan);
            }
            // the genes were not asked for (above the limit, or the groups first): there is nothing to draw
            if (_gate.ask !== 'all' && snap && snap.state === 'ready') { clearPlot(); paint(); return; }
            if (!values || !plan || !values.reply) {
                if (!rec || !snap || !snap.values) clearPlot();
                paint();
                return;
            }
            const key = snap.shownKey || snap.key;
            // while other features compute, the drawing stays as it is (it was made with the settings of its own request),
            // except that a section added meanwhile is drawn with placeholder rows (CXG-18)
            let shownPlan = snap.state === 'ready' ? heldPlan(plan) : plan;
            let pending = null;
            if (snap.state !== 'ready') {
                const now = currentPlan();
                pending = snap.state === 'updating' && now !== plan ? pendingRows(now, plan) : null;
                if (pending) shownPlan = now;
            }
            // only rows added to a drawing: a quiet recompute, said by the placeholder rows and, past 10 s, the strip's bar,
            // never an overlay (decision 21); a first draw or an edit that changes the drawing keeps its notice
            if (rec.quiet !== !!pending) {
                rec.quiet = !!pending;
                binding.paint(_dom.plot);
            }
            if (snap.state !== 'ready' && !pending && _shown) { paint(); return; }
            // the colors of the groups are an input: a color changed in the grouping draws the strips again, asking nothing
            // and so is their order: a move in the grouping redraws the rows with no request
            const inputs = [values, shownPlan, _config, _kinds, currentTheme(), groupSources().sources.coloursOf(axisId(), values.reply).factors,
                groupSources().sources.orderOf(axisId(), values.reply)];
            if (_shown && _shown.inputs.every((x, i) => x === inputs[i])) { paint(); return; }
            let figure;
            let order;
            let model;
            let colours;
            let drawn;
            let allOff;
            try {
                ({ figure, order, model, colours, drawn, allOff } = await drawFigure(values, plan, shownPlan, pending));
            } catch (error) {
                // a newer order withdrew this one: silence, not a failure
                if (!isAbort(error)) console.error(`Cell-Gene Plot ${_id}:`, error);
                return;
            }
            if (token !== _drawToken || !_dom || !window.Plotly) return;
            if (allOff) {
                // every group is turned off: nothing to draw, said with a way to the grouping; kept as the drawing so a toggle redraws
                clearPlot();
                _shown = { key, inputs, order: null, model: null, rows: 0, groups: 0, oneCell: false, colours: null, allOff };
                rec.drawnKey = key;
                binding.paint(_dom.plot);
                paint();
                return;
            }
            // every group the reply has is drawn: the cells shown are covered; the matrix's own count is a tag of the strip
            try {
                // the zoom the user made on these groups and genes stays through every redraw (utils/plane-zoom.js)
                await drawPlot(_dom.plot, figure.data, _zoom.forLayout(figure.layout, figure.zoomKey), figure.config, Coverage.complete(values.reply.n_shown || 0, 'cells'), 'cells');
                _zoom.attach(_dom.plot);
            } catch (error) {
                // Plotly threw part-way: the div holds half a figure, and the next Plotly.react, diffed against it,
                // redrew only part of the next one (operator, 2026-11-23: a heatmap whose annotations changed over the
                // dots). Start clean and say so; the next change draws afresh
                console.error(`Cell-Gene Plot ${_id}: the drawing failed`, error);
                if (token !== _drawToken || !_dom) return;
                window.Plotly.purge(_dom.plot);
                _shown = null;
                _drawFailed = { key };
                const why = String((error && error.message) || error).replace(/[.\s]+$/, '');
                setStatusTag(_dom.plot, 'cgene-notdrawn', { text: STATES.tags.notDrawn, title: STATES.notDrawn(why), severity: 'error' });
                paint();
                return;
            }
            if (token !== _drawToken || !_dom) return;
            if (_drawFailed) {
                _drawFailed = null;
                setStatusTag(_dom.plot, 'cgene-notdrawn', null);
            }
            setStatusTag(_dom.plot, 'cgene-matrix', matrixTag(figure.groups, figure.rows, figure.missing));
            // Mean difference vs. rest: the counts of each side, said as the strip's tags (A5 P1)
            const vsRecipe = shownRecipe() || {};
            const vsGroup = axisGrouping();
            // the groups that are on (the plot's own width, utils/drawn-groups.js): a group that is off is in no rest
            const vsOrd = groupSources().sources.orderOf(axisId(), values.reply);
            const vsMap = drawnGroups(vsOrd, values.reply.groups);
            _vsRest = vsRestNotes({ stats: [_config.color.stat, _config.height ? _config.height.stat : null], groups: drawn,
                names: narrowGroups(groupSources().sources.namesOf(axisId(), values.reply), vsMap),
                off: vsMap && vsOrd ? { groups: vsOrd.status.offGroups, cells: vsOrd.status.offCells } : null,
                threshold: effectiveSmall(vsRecipe).threshold, factors: (vsRecipe.partitionings || []).length,
                title: vsGroup ? vsGroup.getTitle() : ((vsRecipe.partitionings || [])[0] || { source: {} }).source.key || '' });
            setStatusTag(_dom.plot, 'cgene-fewcells', _vsRest.few);
            setStatusTag(_dom.plot, 'cgene-norest', _vsRest.noRest);
            // what a narrow width gave up so the matrix stays readable (draw.js fitMatrix)
            // Box and Violin: outliers beyond the 20,000 a plot draws are counted, not drawn (design A.4)
            const cap = figure.outliersNotDrawn > 0 ? VOCABULARY.cellGene.box.cappedNote(figure.outliersNotDrawn) : '';
            setStatusTag(_dom.plot, 'cgene-capped', cap ? { text: VOCABULARY.cellGene.box.cappedTag, title: cap, severity: 'notice', pop: { text: cap } } : null);
            const gaveUp = (figure.hidden || []).map((part) => VOCABULARY.cellGene.narrow[part]).join(' ');
            setStatusTag(_dom.plot, 'cgene-narrow', gaveUp ? { text: VOCABULARY.cellGene.narrow.tag, title: gaveUp } : null);
            // 3D: what it leaves out; over the cap, why the plot is in 2D (UX 6b)
            const want3d = _config.view === '3d';
            _scene.statusTag(model.view === '3d', want3d ? figure.refused3d : '');
            _scene.afterDraw(model.view === '3d' ? figure : null);
            const oneCell = oneCellPerGroup({ mode: _config.mode, size: _config.size, sized: sizeDrawn(), groups: drawn });
            _shown = { key, inputs, order, model, rows: figure.rows, groups: figure.groups, oneCell, colours };
            rec.drawnKey = key;
            // the figure is laid out in px for the plot's size when it was built; the drawing's notice and status strip
            // can take height from it since. Build it once more at the size it has now, before the panel says it is
            // drawn, so nothing redraws it later at idle (a menu opened on a label would lose its anchor)
            if (!_settling && sizeMoved(model.pixels)) {
                _settling = true;
                _shown = null;
                try { await redraw(); } finally { _settling = false; }
                return;
            }
            binding.paint(_dom.plot);
            paint();
        }

        /** values of the store -> the plan they were asked with, for a plot over cells */
        const _boxPlanOf = new WeakMap();

        /**
         * Draw a plot over cells (design A.6): the boxes the server computed, with Scale applied here. Never asks for anything. The
         * order is the plan's: nothing is clustered or sorted, a box holds no groups.
         */
        async function redrawCells(token, rec, snap, kind = 'cells') {
            const values = snap && snap.values;
            const mine = values && values.reply && values.boxes && (kind === 'server' ? values.reply.over === 'groups' : values.reply.over !== 'groups');
            if (!rec || !snap || !mine) {
                // groups' values (an entry just left) are not boxes: the drawing stays as it is until the boxes come
                if (!rec || !snap || !snap.values) clearPlot();
                paint();
                return;
            }
            const server = kind === 'server';
            if (!server && snap.state === 'ready' && !_boxPlanOf.has(values)) _boxPlanOf.set(values, boxPlan().plan);
            const plan = server ? (_planOf.get(values) || currentPlan()) : (_boxPlanOf.get(values) || boxPlan().plan);
            const key = snap.shownKey || snap.key;
            if (snap.state !== 'ready' && _shown) { paint(); return; }
            // the groups' colours and order are inputs of the server's boxes (a colour or a move in the grouping draws them again, asking nothing)
            const inputs = [values, plan, _config, _kinds, currentTheme(),
                ...(server ? [groupSources().sources.coloursOf(axisId(), values.reply).groups, groupSources().sources.orderOf(axisId(), values.reply)] : [])];
            if (_shown && _shown.inputs.length === inputs.length && _shown.inputs.every((x, i) => x === inputs[i])) { paint(); return; }
            let made;
            try {
                made = server ? serverBoxesFigure(values, plan) : cellsFigure(values, plan);
            } catch (error) {
                console.error(`Cell-Gene Plot ${_id}:`, error);
                return;
            }
            if (token !== _drawToken || !_dom || !window.Plotly) return;
            const { figure, model } = made;
            try {
                await drawPlot(_dom.plot, figure.data, _zoom.forLayout(figure.layout, figure.zoomKey), figure.config, Coverage.complete(values.reply.n_shown || 0, 'cells'), 'cells');
                _zoom.attach(_dom.plot);
            } catch (error) {
                console.error(`Cell-Gene Plot ${_id}: the drawing failed`, error);
                if (token !== _drawToken || !_dom) return;
                window.Plotly.purge(_dom.plot);
                _shown = null;
                _drawFailed = { key };
                const why = String((error && error.message) || error).replace(/[.\s]+$/, '');
                setStatusTag(_dom.plot, 'cgene-notdrawn', { text: STATES.tags.notDrawn, title: STATES.notDrawn(why), severity: 'error' });
                paint();
                return;
            }
            if (token !== _drawToken || !_dom) return;
            if (_drawFailed) {
                _drawFailed = null;
                setStatusTag(_dom.plot, 'cgene-notdrawn', null);
            }
            setStatusTag(_dom.plot, 'cgene-matrix', null);
            setStatusTag(_dom.plot, 'cgene-narrow', null);
            const cap = figure.outliersNotDrawn > 0 ? VOCABULARY.cellGene.box.cappedNote(figure.outliersNotDrawn) : '';
            setStatusTag(_dom.plot, 'cgene-capped', cap ? { text: VOCABULARY.cellGene.box.cappedTag, title: cap, severity: 'notice', pop: { text: cap } } : null);
            _scene.statusTag(false, '');
            _shown = { key, inputs, order: null, model, rows: model.rows.length, groups: 0, oneCell: false, colours: null };
            rec.drawnKey = key;
            if (!_settling && sizeMoved(model.pixels)) {
                _settling = true;
                _shown = null;
                try { await redraw(); } finally { _settling = false; }
                return;
            }
            binding.paint(_dom.plot);
            paint();
        }

        /**
         * The figure of boxes made outside the matrix (single cells, or the server's boxes over the groups) and the model Plot Options, clicks
         * and the CSV read.
         * @param {Object[]} items - draw-box.js items; `row` indexes `rows`
         * @param {Object[]} rows - `{kind, label, section}` of the rows a click can find
         * @param {{arrangement: string, valueTitle: string, labels: boolean, groupLegend?: Object}} what
         */
        function boxesFigure(items, rows, { arrangement, valueTitle, labels, groupLegend }) {
            const look = _config.box || {};
            const style = figureExtras(_config);
            let lo = Infinity;
            let hi = -Infinity;
            for (const item of items) if (item.record.n > 0) { lo = Math.min(lo, item.record.min); hi = Math.max(hi, item.record.max); }
            const range = barSettings(_config);
            const view = { mode: _config.mode, boxes: arrangement, swap: !!_config.swap, items, box: look, gap: style.gap,
                labels, sectionTitles: style.annotations.brackets.titles !== false,
                valueRange: { min: range.min, max: range.max }, valueScale: _config.mode === 'box' && _config.valueScale === 'log' ? 'log' : undefined, refLine: Number.isFinite(_config.valueRef) ? _config.valueRef : undefined, printMedians: _config.printMedians === true,
                valueTitle: _config.titles && typeof _config.titles.value === 'string' && _config.titles.value.trim() ? _config.titles.value.trim() : valueTitle,
                plotTitle: style.plotTitle, pixels: { width: _dom.plot.clientWidth || 900, height: _dom.plot.clientHeight || 600 },
                legendLayout: cellGeneLegend(resolveStyle(_config, TYPE)) };
            if (groupLegend) view.groupLegend = groupLegend;
            view.positions = boxPositions(items, style.gap).pos;
            const th = resolveStyle(_config, TYPE);
            const figure = applyPlotStyle(buildFigure(view, styleTheme(th, PLOT_PALETTES[currentTheme() === 'dark' ? 'dark' : 'light'])), th, TYPE);
            figure.zoomKey = `box:${planeKey(!!_config.swap, items.map((i) => i.label), items.map((i) => [i.label, i.section ? i.section.index : 0, 0]))}`;
            // `valueRange` of the view is the axis's own Min and Max; the model's is the range drawn
            const model = { ...view, rows, groups: [], boxView: { arrangement, positions: view.positions, items },
                color: { values: Float64Array.from(Number.isFinite(lo) ? [lo, hi] : []) }, valueRange: Number.isFinite(lo) ? [lo, hi] : null, valueLowest: Number.isFinite(lo) ? lo : null };
            return { figure, model };
        }

        /** The figure of a plot over cells. */
        function cellsFigure(values, plan) {
            const records = readBoxes(values.reply, values.boxes);
            const indexOf = new Map(plan.features.map((f, i) => [f.key, i]));
            const scaling = _config.scale || 'none';
            const shown = Number(values.reply.n_shown) || 0;
            const items = [];
            const rows = [];
            for (const row of plan.rows) {
                if (row.kind === 'empty') continue;
                const record = scaleBox(records[indexOf.get(row.key)], scaling);
                const section = { index: row.section, title: row.title };
                items.push({ label: row.label, section, row: rows.length, group: null, count: shown, record, unit: 'cells' });
                rows.push({ kind: row.kind, label: row.label, section });
            }
            const layer = (_config.color && _config.color.layer) || 'X';
            const scaled = VOCABULARY.cellGene.box.cellsScaled[scaling];
            const labels = figureExtras(_config).annotations.labels || {};
            return boxesFigure(items, rows, { arrangement: 'gene_cells', labels: labels.genes !== false,
                valueTitle: [`${VOCABULARY.cellGene.box.valueTitle} \u00b7 ${layer}`, ...(scaled ? [scaled] : [])].join(' \u00b7 ') });
        }

        /**
         * The figure of the boxes the server made over the groups (above the matrix limit): the reply's boxes in the order of the rows
         * and, within a section, of the groups as the grouping orders them. Scale was applied there.
         */
        function serverBoxesFigure(values, plan) {
            const { reply } = values;
            const records = readBoxes(reply, values.boxes);
            const sources = groupSources().sources;
            const ord = sources.orderOf(axisId(), reply);
            const names = sources.namesOf(axisId(), reply);
            const colours = sources.coloursOf(axisId(), reply).groups;
            const byGroup = 'group' in (reply.boxes[0] || {});
            const arrangement = byGroup ? 'group_genes' : 'gene_groups';
            // a group is drawn where the grouping puts it; the sizes of the groups sort them when Plot Options says so
            const rank = new Map((ord && ord.groups ? Array.from(ord.groups) : reply.groups.map((_, g) => g)).map((g, k) => [g, k]));
            if (_config.sortGroups === true) {
                const bySize = reply.groups.map((g, k) => k).sort((a, b) => reply.groups[b].n - reply.groups[a].n || a - b);
                bySize.forEach((g, k) => rank.set(g, k));
            }
            const off = new Set(reply.groups_off || []);
            const titleOf = (section) => (plan.entries[section] ? plan.entries[section].title : '');
            const items = [];
            const rows = [];
            reply.boxes.forEach((b, i) => {
                const section = { index: b.section, title: titleOf(b.section) };
                if (byGroup) {
                    items.push({ label: names[b.group] || '', section, row: null, group: b.group, count: b.count, record: records[i],
                        unit: 'genes', colour: colours[b.group] || undefined });
                } else {
                    const row = plan.rows[b.row];
                    items.push({ label: row.label, section, row: rows.length, group: null, count: b.count, record: records[i], unit: 'groups' });
                    rows.push({ kind: row.kind, label: row.label, section });
                }
            });
            if (byGroup) {
                // the boxes of a section are in the grouping's order; sections stay in the order the rows name them
                const order = [...new Set(items.map((it) => it.section.index))];
                items.sort((a, b) => order.indexOf(a.section.index) - order.indexOf(b.section.index) || rank.get(a.group) - rank.get(b.group));
            }
            const settings = { stat: _config.color.stat, layer: _config.color.layer, detectAbove: plan.threshold, scaling: _config.scale || 'none', ...barSettings(_config) };
            const labels = figureExtras(_config).annotations.labels || {};
            const legend = figureExtras(_config).legend;
            const groupLegend = byGroup && legend && legend.groups === true
                ? { title: _config.cellAxis ? (_config.cellAxis.label || _config.cellAxis.key) : '',
                    entries: Array.from(rank.keys()).filter((g) => !off.has(g)).sort((a, b) => rank.get(a) - rank.get(b)).map((g) => ({ label: names[g] || '', colour: colours[g] || GAP_COLOUR })) }
                : null;
            return boxesFigure(items, rows, { arrangement, labels: byGroup ? labels.groups !== false : labels.genes !== false,
                valueTitle: colourLines(settings).join(' \u00b7 '), groupLegend });
        }

        /** Whether the plot's size differs from `px` (the size a figure was built for) by more than a pixel. */
        function sizeMoved(px) {
            return !!(px && _dom && (Math.abs(_dom.plot.clientWidth - px.width) > 1 || Math.abs(_dom.plot.clientHeight - px.height) > 1));
        }

        /** Draw again when the plot's size differs from the size its figure was built for. */
        function refit() {
            if (_shown && _shown.model && sizeMoved(_shown.model.pixels)) {
                _shown = null;
                redraw();
            }
        }

        function clearPlot() {
            if (_shown && _dom && window.Plotly) window.Plotly.purge(_dom.plot);
            if (_dom) { setStatusTag(_dom.plot, 'cgene-matrix', null); setStatusTag(_dom.plot, 'cgene-narrow', null); setStatusTag(_dom.plot, 'cgene-capped', null); _scene.clearTag(); }
            // the strip counts what the plot DRAWS: with the drawing gone it says no count (its tags speak), not the old drawing's cells
            if (_shown && _dom) clearCoverageNotice(_dom.plot);
            _shown = null;
        }

        /**
         * The rows of `now` whose features `held` (the plan the shown values were asked with) lacks, when they are whole
         * sections added while the others are drawn (CXG-18); null otherwise (an edit that changes every row keeps the
         * drawing as it is until its values come).
         */
        function pendingRows(now, held) {
            if (_pending.now === now && _pending.held === held) return _pending.rows;
            _pending = { now, held, rows: placeholderRows(now, held) };
            return _pending.rows;
        }

        function placeholderRows(now, held) {
            const have = new Set(held.features.map((f) => f.key));
            const keysOf = (part) => (!part ? [] : typeof part === 'string' ? [part] : part.key !== undefined ? [part.key] : part.keys || []);
            const missing = now.rows.map((row) => [...keysOf(row.color), ...keysOf(row.size)].some((k) => k && !have.has(k)));
            const partly = new Set();
            const whole = new Set();
            now.rows.forEach((row, r) => { (missing[r] ? whole : partly).add(row.section); });
            for (const section of whole) if (partly.has(section)) return null;
            return whole.size && partly.size ? missing : null;
        }

        /**
         * The figure of the values `asked` (the plan they were asked with) holds, in the order of cell-gene-order.js: `plan`
         * is the plan whose rows are drawn (the values' own, or a newer one whose `pending` rows are placeholders while
         * their genes are read).
         */
        async function drawFigure(values, asked, plan = asked, pending = null) {
            const reply = values.reply;
            // the groups that are turned off do not exist for this plot (group-off-rev3-082.md 3): the reply is narrowed once,
            // here, and everything below (the matrix, its scales, the order, the strips) is of the groups that are on
            const ord = groupSources().sources.orderOf(axisId(), reply);
            const map = drawnGroups(ord, reply.groups);
            if (map && map.count === 0) return { allOff: { title: titleOfPanel(axisGrouping() ? axisGrouping().getId() : '') } };
            const groups = narrowGroups(reply.groups || [], map);
            const byKey = new Map(asked.features.map((f, i) => [f.key, values.features[i]]));
            const momentsOf = (key) => {
                const f = byKey.get(key);
                return f && f.moments && !(f.status && ['missing', 'constant'].includes(f.status.status)) ? narrowMoments(f.moments, map) : null;
            };
            // a z-scored gene with no spread over the dataset has no value; the hover says why (design 2.5)
            const constantOf = (key) => { const f = byKey.get(key); return !!(f && f.status && f.status.status === 'constant'); };
            const titles = plan.entries.map((e) => e.title);
            const matrix = buildMatrix(plan, momentsOf, groups, withGroupingThreshold(_config, baseThreshold()), {
                titleOf: (i) => titles[i], constantOf
            });
            const G = groups.length;
            const R = matrix.rows.length;
            const colorSettings = colourSettings(matrix.color);
            const style = figureExtras(_config);
            const bars = colourBars({ values: matrix.color.values, rows: R, groups: G }, barSections(matrix.rows), colorSettings);
            const orderSections = [];
            plan.rows.forEach((row) => {
                const last = orderSections[orderSections.length - 1];
                if (row.kind === 'gene' && last && last.kind === 'genes' && last.index === row.section) last.genes.push(row.label);
                else orderSections.push(row.kind === 'gene' ? { kind: 'genes', index: row.section, genes: [row.label] } : { kind: 'set' });
            });
            const parts = Array.isArray(reply.partitionings) ? reply.partitionings.length : 1;
            const order = await _order.order({ values: matrix.color.values, sections: orderSections, bars, groups, partitionings: parts,
                cluster: style.cluster, sortBySize: style.sortBySize, base: map ? map.base : groupOrderOf(reply) });
            const names = narrowGroups(groupSources().sources.namesOf(axisId(), reply), map);
            const permute = (arr) => (arr ? reorder(arr, order.rows, order.groups, G) : arr);
            const coloured = groupSources().sources.coloursOf(axisId(), reply);
            const colours = coloured.factors;
            // each group's own colour and names, for the Group band (Color strips: Group; decision 38)
            const extras = figureExtras(_config, { reply: map ? { ...reply, groups } : reply, recipe: shownRecipe(), order, titleOf: sourceTitleOf, colors: colours,
                groups: { colours: narrowGroups(coloured.groups, map), names } });
            const look = resolveStyle(_config, TYPE);
            const rows = Array.from(order.rows, (r, k) => {
                const row = matrix.rows[r];
                const prev = k > 0 ? matrix.rows[order.rows[k - 1]] : null;
                return { kind: row.kind, label: row.label, section: row.section, own: row.own, pending: !!(pending && pending[r]),
                    gapBefore: prev && prev.section.index !== row.section.index ? extras.gap : 0 };
            });
            const sizeNone = sizeProblem();
            // a small group kept as it is gets "small" after its label (CXG-14, SHR-12); the collected one is named so already
            const smallRule = effectiveSmall(shownRecipe() || {});
            const isSmall = (group) => smallRule.mode === 'keep' && group.n < smallRule.threshold
                && !(group.key.length === 1 && group.key[0] === RESERVED.small);
            const model = {
                mode: _config.mode, swap: !!_config.swap,
                pixels: { width: _dom.plot.clientWidth || 900, height: _dom.plot.clientHeight || 600 },
                groups: Array.from(order.groups, (g) => ({ label: names[g] || '', n: groups[g].n, small: isSmall(groups[g]) })),
                rows,
                color: { ...colorSettings, ...extras.color, values: permute(matrix.color.values), raw: permute(matrix.color.raw),
                    noExpressing: permute(matrix.color.noExpressing), constant: permute(matrix.color.constant) },
                size: _config.mode !== 'dots' ? { none: '' } : sizeNone ? { none: sizeNone }
                    : { id: matrix.size.id, stat: matrix.size.stat, layer: matrix.size.layer, detectAbove: matrix.size.detectAbove,
                        ...extras.size, values: permute(matrix.size.values) },
                legend: extras.legend, plotTitle: extras.plotTitle, labels3d: extras.labels3d, annotations: extras.annotations, outline: extras.outline,
                dotOpacity: extras.dotOpacity,
                // the shared Plot Options' legend column: space, columns, cap (WP-5a)
                legendLayout: cellGeneLegend(look),
                // Plot Options' 3D section and Ticks per axis (draw.js figure3d)
                view3d: view3dOptions(look),
                pendingText: pending ? pendingText(plan, pending) : ''
            };
            // 3D (UX 6b): within the bar cap; above it the plot is drawn in 2D and the strip says why
            const gate3d = _config.view === '3d' ? view3dGate({ rows: R, groups: G }) : null;
            if (gate3d && gate3d.ok && matrix.height) {
                model.view = '3d';
                model.height = { ...(matrix.height.same ? { same: true, values: model.color.values } : { ...matrix.height, values: permute(matrix.height.values) }), ...extras.height };
                if (_config.camera) model.camera = _config.camera;
            }
            // Box and Violin (A3): the boxes of the matrix just built, in the order its rows and groups are drawn in; the drawing is
            // draw-box.js's, which has no color bar, size legend, strips, totals or dendrograms (first version)
            const drawn = isDistributionMode(_config.mode) ? boxModelOf(model, rows, bars, extras, coloured, map, order) : model;
            // what clicks and the CSV read of a box drawing: its arrangement, the position of each box and the boxes
            if (drawn !== model) model.boxView = { arrangement: drawn.boxes, positions: drawn.positions, items: drawn.items };
            if (drawn !== model) model.valueLowest = drawn.valueLowest;
            // the shared Plot Options (WP-5a): the font and colours the builder measures with, then the rest of the look
            const figure = applyPlotStyle(buildFigure(drawn, styleTheme(look, PLOT_PALETTES[currentTheme() === 'dark' ? 'dark' : 'light'])), look, TYPE);
            // what a zoom of the matrix is a zoom of: the groups and the genes in their places, and which way round
            figure.zoomKey = isDistributionMode(_config.mode) ? `box:${planeKey(model.swap, drawn.items.map((i) => i.label), drawn.items.map((i) => [i.label, i.section ? i.section.index : 0, 0]))}`
                : planeKey(model.swap, model.groups.map((g) => g.label), model.rows.map((r) => [r.label, r.section ? r.section.index : 0, r.gapBefore]));
            if (gate3d && !gate3d.ok) figure.refused3d = gate3d.text;
            if (model.view === '3d') _scene.modebar(figure.config);
            // the cells of the matrix with no value, for the strip (CXG-16): once per drawing; placeholders are not missing
            let missing = 0;
            for (let r = 0; r < R; r++) {
                if (pending && pending[r]) continue;
                for (let i = r * G, end = i + G; i < end; i++) if (Number.isNaN(matrix.color.values[i])) missing++;
            }
            return { figure: { ...figure, rows: rows.length, groups: model.groups.length, missing }, order, model, colours, drawn: groups };
        }

        /**
         * The model of a Box or Violin figure (draw-box.js): one box per row, or per group and section, from the matrix as it is
         * drawn (scaled and in the order of the rows and groups on screen). `Group, over genes` colours each box by its group.
         */
        function boxModelOf(model, rows, bars, extras, coloured, map, order) {
            const arrangement = _config.boxes === 'group_genes' ? 'group_genes' : 'gene_groups';
            const look = _config.box || {};
            const matrix = { values: model.color.values, rows: rows.length, groups: model.groups.length };
            const items = boxesOf(matrix, rows.map((r) => ({ label: r.label, section: r.section })), model.groups, arrangement,
                // every value is kept as an extreme (a box holds at most one value per group or row, within the matrix limit), so the plot-wide
                // outlier cap, not the box, decides what is drawn
                { whisker: look.whiskers === 'range' ? 'range' : 1.5, extremes: Math.max(rows.length, model.groups.length, 20) });
            const own = narrowGroups(coloured.groups, map);
            for (const item of items) {
                item.unit = arrangement === 'group_genes' ? 'genes' : 'groups';
                if (arrangement === 'group_genes' && item.group !== null) item.colour = own[order.groups[item.group]] || undefined;
            }
            // Plot Options' Gene labels and Group labels act on the category axis when it is theirs (A.6), Values ▾ Min and Max on the value axis
            const labels = extras.annotations.labels || {};
            const range = barSettings(_config);
            const view = { mode: _config.mode, boxes: arrangement, swap: !!_config.swap, items, box: look, gap: extras.gap,
                labels: arrangement === 'group_genes' ? labels.groups !== false : labels.genes !== false,
                sectionTitles: extras.annotations.brackets.titles !== false,
                valueRange: { min: range.min, max: range.max }, valueScale: _config.mode === 'box' && _config.valueScale === 'log' ? 'log' : undefined, refLine: Number.isFinite(_config.valueRef) ? _config.valueRef : undefined, printMedians: _config.printMedians === true,
                valueTitle: _config.titles && typeof _config.titles.value === 'string' && _config.titles.value.trim() ? _config.titles.value.trim() : (bars.length ? bars[0].lines.join(' · ') : ''),
                plotTitle: model.plotTitle, pixels: model.pixels, legendLayout: model.legendLayout };
            // Group legend (Group, over genes only): the groups in the order drawn, in their colours, by the strip legend's drawer
            if (arrangement === 'group_genes' && extras.legend && extras.legend.groups === true) {
                const axis = _config.cellAxis;
                view.groupLegend = { title: axis ? (axis.label || axis.key) : '',
                    entries: model.groups.map((g, j) => ({ label: g.label, colour: own[order.groups[j]] || GAP_COLOUR })) };
            }
            // what a click finds under it (clicks.js): the item at each position
            view.positions = boxPositions(items, extras.gap).pos;
            view.valueLowest = lowestOf(items);
            return view;
        }

        /** "Reading 12 genes": what the placeholder rows of a plan say (CXG-18), from the genes of their sections. */
        function pendingText(plan, pending) {
            const genes = new Set();
            plan.rows.forEach((row, r) => { if (pending[r]) for (const g of plan.entries[row.section].genes) genes.add(g); });
            return STATES.reading(STATES.genes(genes.size), 0, 0);
        }

        /** The color bar's settings: the quantity, its scaling, and Plot Options' Min, Max, Center and title (draw.js colourBars). */
        function colourSettings(color) {
            return { id: color.id, stat: color.stat, layer: color.layer, detectAbove: color.detectAbove, scaling: color.scaling,
                ...barSettings(_config) };
        }

        /** The rows as colourBars reads them: a one-row section with a quantity of its own apart, every other row together. */
        function barSections(rows) {
            const out = [];
            let genes = null;
            rows.forEach((row, r) => {
                if (row.own && row.own.color) {
                    out.push({ title: row.section.title, rows: [r], own: row.own.color });
                } else {
                    if (!genes) { genes = { title: '', rows: [] }; out.push(genes); }
                    genes.rows.push(r);
                }
            });
            return out;
        }

        function reorder(arr, rows, groups, G) {
            const out = new arr.constructor(arr.length);
            for (let k = 0; k < rows.length; k++) {
                const from = rows[k] * G;
                for (let j = 0; j < G; j++) out[k * G + j] = arr[from + groups[j]];
            }
            return out;
        }

        // ---------------------------------------------------------------- events from the page

        function onDataUpdate(updateType, updateData) {
            if (!_initialized) return undefined;
            if (updateType === 'datasetChanged') {
                // another dataset's groups are not these: the zoom does not apply; a Refresh of the same dataset keeps it
                if (!(updateData && updateData.refresh)) _zoom.load(null);
                _dom.noData.style.display = 'none';
                syncControlsWithDataset(_dom.controls, true);
                resetStructure();
                _resolved.clear();
                _kindsOf = null;
                groupSources().sources.contextChanged();
                return datasetReady();
            }
            if (updateType === 'subsetChanged' || updateType === 'partChanged') {
                groupSources().sources.contextChanged();
                paint();
            }
            return undefined;
        }

        /** Panels were added, closed, reopened or renamed: the sources, the menus and the titles may have changed. */
        function onPanelsChanged() {
            if (!_initialized) return;
            _resolved.clear();
            _plan = null;
            watchSources();
            sync();
            paint();
            _shown = null;
            redraw();
        }

        function _debugState() {
            const rec = record();
            const snap = rec ? rec.handle.read() : null;
            return JSON.parse(JSON.stringify({
                config: _config, state: _state, snap: snap ? snap.state : null, undo: _undo.size, ask: _gate.ask,
                groups: _shown ? _shown.groups : null, rows: _shown ? _shown.rows : null,
                features: _plan ? _plan.features.length : null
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
            setTitle(title) { _title = title; paint(); },
            getType: () => TYPE,
            getConfig,
            updateConfig,
            setConfig: updateConfig,
            transaction,
            /** The page's group sources read an obs cell axis through this (utils/group-host.js, 'axis:<id>'). */
            axisSource: () => (overCells() ? { title: _title, kind: 'plot', recipe: () => boxPlan().recipe, shape: BOXES_SHAPE }
                : _config.cellAxis && _config.cellAxis.type === 'obs'
                    ? { title: _config.cellAxis.key, kind: 'grouping', recipe: () => axisRecipe(_config.cellAxis), shape: GROUPING } : null),
            axisId,
            /** The cell axis's snapshot as this plot reads it, or null: another plot names this one as the job ahead. */
            axisSnapshot: () => { const rec = record(); return rec ? rec.handle.read() : null; },
            plotFacts,
            fewerGenes,
            matrixWays,
            takeMatrixWay,
            redraw,
            snapshotChanged,
            undo,
            _debugState
        };
    }

    PanelManager.registerPanelType('cell-gene', CellGenePanel);
})();
