/**
 * The page side of a headless export (`annzarro export`, annzarro/export.py): one entry point instead of a link to navigate to.
 * The Python side opens `/?dataset_path=<store>` in a browser it drives, waits for `window.annzarroHeadless`, and calls:
 *
 *   open(doc, {dataset, allowOtherStore, answerYes, browser, timeoutMs})   apply the panel set document `doc` onto `dataset`, as the Load dialog's
 *                                          Upload file path does (no question about the store: the caller chose it); `timeoutMs` ends a load that never answers:
 *                                          {status: 'timeout', waiting: [{panel, why}]}
 *   settled(ids, {timeoutMs})              wait until the figures of `ids` are final (utils/headless-ready.js)
 *   status(ids)                            what `settled` would say right now, without waiting
 *   reopen(id)                             open a closed panel again, as the closed list's button does
 *   stage(id), unstage(id)                 with open(.., {staged}): open one plot from the closed list; close it again and wait until
 *                                          the page is quiet. `clearCache()` empties the data cache before a refusal is accepted
 *   exportPanel(id, {formats, width, height, scale, transparent})   the panel's images, as its Export button makes them
 *   plots(), plotState()                   the open plots' tile ids, and a signature of what is drawn (the older hooks)
 *
 * Nothing here answers for the user. A question the page asks (the growth guard: "Load all N cells?") is handed to the caller with the
 * app's own words, unless `answerYes` is set (Python's --yes), which presses its "Load all" button and no other.
 *
 * The figures a run makes carry the browser that drew them in their recipe (`browser`), as `open` was told it.
 */
import { Config } from '../config.js';
import { DataManager } from '../data-manager.js';
import { PanelManager } from '../panel-manager.js';
import { panelSetToView, collectTileIds } from '../utils/deeplink.js';
import { savedStoreOf, compareStores, describeComparison } from '../utils/view-store.js';
import { probeStore } from '../utils/store-identity.js';
import { isStoreOf, namesFor } from '../utils/names-of-dataset.js';
import { exportOptions } from '../panels/plot-utilities/plot-options.js';
import { exportSettings } from '../panels/plot-utilities/plot-style.js';
import { resolveStyle } from '../panels/plot-utilities/options-schema.js';
import { exportImageData, hasGraphics, CanvasGuard } from '../utils/plot-export.js';
import { stagedImage, StageGuard } from '../utils/staged-image.js';
import { pathFor, classOfPlot } from '../utils/export-path.js';
import { panelImage, imageOptions } from '../utils/panel-image.js';
import { settled as settleFigures, settledVerdict, noticeEnd } from '../utils/headless-ready.js';
import { onSettleChange, notifySettle, workUnderWay, openQuestions } from '../utils/settle-bus.js';
import { fontsReady } from '../utils/fonts.js';
import { loadsInFlight, notFinal } from '../utils/load-scope.js';
import { fetchNameMatches } from '../utils/name-picker.js';
import { partUnread } from '../utils/panel-surface.js';
import { durationText } from '../utils/source-notices.js';
import { stagePlan, OPEN_TITLES } from '../utils/stage-plan.js';
import { CacheManager } from '../cache-manager.js';
import { seeEverything } from '../utils/host-binding.js';

const FORMATS = ['png', 'svg', 'jpeg', 'webp'];
/** A frame that is never painted (a hidden page) must not hold a run: the longest a frame is waited for, in ms. */
const FRAME_GUARD_MS = 250;

let _browser = '';

/** The browser a headless run was told it draws in ("Chrome/131.0.6778.86"), '' outside a run. The recipe records it. */
export function figureBrowser() {
    return _browser;
}

const tileOf = (id) => document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`);
const plotOf = (id) => { const tile = tileOf(id); return tile ? tile.querySelector('.js-plotly-plot') : null; };
const text = (el) => (el && el.textContent ? el.textContent.trim() : '');

/** The questions the page is asking now (utils: main.js _askNotification): their words and their buttons. */
function questions() {
    return [...document.querySelectorAll('.notification-ask')].map((el) => ({
        title: text(el.querySelector('.notification-title')),
        message: text(el.querySelector('.notification-message')),
        actions: [...el.querySelectorAll('.notification-actions button')].map((b) => ({ key: b.dataset.action, label: text(b) }))
    }));
}

const sentence = (q) => [q.title, q.message].filter(Boolean).join(': ');

/**
 * A plot that says in its own place, not in a placeholder, why it draws nothing: a Count Plot without an axis or with a setting it cannot
 * draw, a Cell-Gene Plot that asks for its groups, its genes or fewer levels. No work will draw it, so nothing is waited for.
 */
function asksFor(tile) {
    const count = tile && tile.querySelector('.ccnt-state:not([hidden])');
    if (count && text(count)) return { state: noticeEnd(count.dataset.state) || 'nodata', message: text(count) };
    const empty = tile && tile.querySelector('.cgene-area--empty');
    if (!empty) return null;
    const steps = [...empty.querySelectorAll('.az-steps li[data-done="false"] .az-steps__text')].map(text);
    const levels = text(empty.querySelector('.cgene-inactive:not([hidden]) .cgene-inactive__text'));
    if (!steps.length && !levels) return null;
    return { state: 'nodata', message: steps.length ? `${empty.querySelector('.az-steps__list').getAttribute('aria-label')}: ${steps.join(', ')}.` : levels };
}

/**
 * A panel that shows a placeholder instead of a graph: `{state, message}` when it stays (utils/headless-ready.js noticeEnd, by the
 * notice's kind: a source's state on the placeholder or its notice card, else the placeholder's own `data-kind`), or `{pending}` while
 * work that will draw it is queued or under way ("Counting 200 cells…").
 */
function placeholderOf(tile) {
    // the loading display (utils/wait.js): work on its way, or a question the page asks (--yes does not start a computation)
    const display = tile && tile.querySelector('.az-wait');
    if (display) {
        const message = text(display.querySelector('.az-wait__text'));
        return display.dataset.state === 'ask' ? { state: noticeEnd('awaiting'), message, noYes: true } : { pending: message };
    }
    const el = tile && tile.querySelector('.coverage-placeholder');
    if (!el) return asksFor(tile);
    const card = el.closest('.filter-notice');
    const kind = el.dataset.scoreState || (card && card.dataset.work === 'building' ? 'building' : card && card.dataset.work === 'waiting' ? 'waiting' : card && card.dataset.state) || el.dataset.kind || '';
    const lines = [...el.querySelectorAll('li, .filter-notice__text')].map(text).filter(Boolean);
    const message = [text(el.querySelector('.coverage-placeholder__headline')), ...lines].filter(Boolean).join(' ');
    if (el.querySelector('[data-ps-action="try-anyway"]')) return { state: 'refused', message };
    const state = noticeEnd(kind);
    return state === null ? { pending: message } : { state, message, ...(kind === 'awaiting' ? { noYes: true } : {}) };     // --yes does not start a computation
}

/**
 * A plot's own Export settings, for its stage and for its image. The Count Plot and the Cell-Gene Plot keep them under `look`. There is no
 * size on screen here: a side that is not set is the default's.
 */
function ownExport(panel) {
    const settings = (panel && panel.getConfig && panel.getConfig()) || {};
    const kind = panel && panel.getType && panel.getType();
    return exportOptions(kind === 'cell-count' || kind === 'cell-gene' ? exportSettings(resolveStyle(settings, kind)) : settings);
}

/** WebGL2 as this browser has it: the figures of 3D and large plots need it. */
function webglInfo() {
    try {
        const gl = document.createElement('canvas').getContext('webgl2');
        if (!gl) return { ok: false, renderer: '', maxTexture: 0 };
        const info = gl.getExtension('WEBGL_debug_renderer_info');
        return { ok: true, renderer: String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)), maxTexture: gl.getParameter(gl.MAX_TEXTURE_SIZE) };
    } catch {
        return { ok: false, renderer: '', maxTexture: 0 };
    }
}

/** The plot being exported did not become final in time; the message is what it waits for. */
class NotFinal extends Error {}
const notYet = (why) => `The plot does not show the present state yet (${why}), so nothing was exported.`;

const nextFrame = () => new Promise((resolve) => {
    const guard = setTimeout(resolve, FRAME_GUARD_MS);
    requestAnimationFrame(() => { clearTimeout(guard); resolve(); });
});

/**
 * @param {Object} host - what the main.js closure holds
 * @param {Function} host.applyPanelSet - (plan, panelSet, {onDataset}) => Promise<{status, message}>
 * @param {Function} host.isLoadingDataset
 * @param {Function} host.noDataView - a layout is shown without data
 * @returns {Object} the window.annzarroHeadless API
 */
export function createHeadless({ applyPanelSet, isLoadingDataset, noDataView }) {
    let fonts = false;
    let answerYes = false;
    let graphics = true;       // whether the page could draw points when the set was opened
    let observing = false;
    let stagedPlots = [];       // the plots of a staged run: {id, type, open, uses}
    let notThere = new Map();       // what namesNotThere() found, by panel

    /** Press "Load all" on a growth question when the caller said yes; tell the waiters about any question. */
    function onQuestion() {
        // a run never exports a thinned picture: a plot in its open preview draws in full at once, as an export would make it (settle())
        for (const gd of document.querySelectorAll('.js-plotly-plot[data-az-lod="preview"]')) {
            if (gd.__azLod && typeof gd.__azLod.settle === 'function') gd.__azLod.settle();
        }
        if (answerYes) {
            const button = document.querySelector('.notification-ask .notification-actions button[data-action="all"]:not([disabled])');
            if (button) button.click();
        }
        notifySettle();
    }

    function observeQuestions() {
        if (observing) return;
        observing = true;
        // elements coming and going (a draw, a question) and a plot's level of detail changing (data-az-lod: preview, stale, full)
        new MutationObserver((records) => {
            if (records.some((r) => r.type === 'attributes' || [...r.addedNodes, ...r.removedNodes].some((n) => n.nodeType === 1))) onQuestion();
        }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-az-lod'] });
    }

    function facts(ids) {
        const asking = questions();
        const loads = loadsInFlight();
        const work = workUnderWay();
        // a computation upstream that asks first (a score a table's filter reads): with nothing else under way, nothing will draw
        // a drawn plot keeps its drawing while it asks, without what it asks for (no colour, say): it is not final, whatever else is under way
        const open = openQuestions();
        const cost = (id, drawn) => (drawn || (!loads && !work.length) ? open.find((q) => q.panelId === id) : undefined);
        const panels = {};
        for (const id of ids) {
            const tile = tileOf(id);
            const gd = plotOf(id);
            const placeholder = placeholderOf(tile);
            const drawn = !!(gd && gd._fullLayout) && !placeholder;
            const computing = placeholder && placeholder.pending ? placeholder.pending : '';
            const styling = !!(gd && ((gd.__azFollowView && gd.__azFollowView.pending && gd.__azFollowView.pending()) || gd.__azRestyling > 0));
            // a large plot that still shows its open preview (every 4th point) or holds the full picture for an edit is not final
            const lod = gd && gd.dataset ? gd.dataset.azLod : '';
            const thinned = lod === 'preview' || lod === 'stale';
            const own = workUnderWay(gd).filter((why) => !work.includes(why));      // what holds back this plot alone
            const pending = styling || thinned || own.length > 0;
            let terminal = null;
            const panel = PanelManager.getPanel(id);
            const missing = notThere.get(id) || (drawn && panel && panel.missingInFigure ? panel.missingInFigure() : drawn ? partUnread(gd) : '');     // a part of the figure that failed to load
            const unfiltered = drawn && gd.parentElement.querySelector(':scope > .plot-status .ps-tag[data-tag="table-large"]');       // the plot of all cells, under the name of a filter
            if (missing) terminal = { state: 'error', message: missing };
            else if (unfiltered) terminal = { state: 'refused', message: unfiltered.title };
            else if (!drawn && placeholder && !computing) terminal = placeholder;
            else if (!drawn && asking.length) terminal = { state: 'question', message: asking.map(sentence).join(' ') };
            else if (cost(id, drawn)) {          // a question in this panel's own chain
                const q = cost(id, drawn);
                terminal = { state: 'question', noYes: true, message: q.detail || `It waits for '${q.scoreTitle || q.title}', which asks first: it will take ${durationText(q.estimate && q.estimate.seconds)}.` };
            }
            panels[id] = { drawn, pending, terminal, ...(computing ? { note: computing } : {}), ...(thinned ? { why: `drawing all points (${lod})` } : own.length ? { why: own[0] } : {}) };
        }
        return { opened: true, loadingDataset: !!isLoadingDataset(), noData: !!noDataView(), loads, work, asking: asking.length, fonts, panels };
    }

    const reply = (verdict) => ({ panels: verdict.panels, waiting: verdict.waiting, questions: questions() });

    /** Whether a store differs in cells or genes from the one the set was saved on: the sentence, or null. */
    async function otherStore(plan, dataset) {
        const saved = savedStoreOf(plan.view, dataset);
        if (!saved || !saved.fp) return null;
        const probe = await probeStore(dataset, { wait: 1 });
        if (!probe.ok) return null;
        const said = describeComparison(compareStores(saved.fp, probe.fingerprint), dataset);
        return said && said.strong ? said.message : null;
    }

    /**
     * The genes and cells that plots of the set name and the dataset does not have, by panel, where the set names no focus: the page follows
     * the focus there, so it draws the dataset's first one. Nobody sees that in a run: no image is made of such a plot.
     */
    async function namesNotThere(view) {
        const lacking = new Map(), datasetPath = DataManager.getCurrentDataset(), focus = view?.constants || {};
        for (const [id, config] of Object.entries(view?.layout?.panelConfigs || {})) {
            const [ofGene, ofCell] = id.startsWith('cell-plot') ? ['layer', 'obsp'] : id.startsWith('gene-plot') ? ['varp', 'layer'] : [];
            for (const spec of ofGene ? [config?.x, config?.y, config?.z, config?.color] : []) {
                const gene = spec?.type === ofGene, name = spec?.column;
                if (!name || spec.locked || !(gene || spec.type === ofCell) || (gene ? focus.focusedGene : focus.focusedCell)) continue;
                if ((gene ? DataManager.getGeneIndex(name) : DataManager.getCellIndex(name)) >= 0) continue;
                const what = `the ${gene ? 'gene' : 'cell'} "${name}"`;
                try {
                    const found = await fetchNameMatches(Config.API.NAMES, { datasetPath, entity: gene ? 'genes' : 'cells', query: name, mode: 'exact', limit: 1 });
                    if (found.matches?.[0]?.name === name) continue;
                    if (found.partial || !found.matches) throw new Error('its names were not read to the end');
                    lacking.set(id, `The view asks for something that is not there: ${what} is not in this dataset. Choose another ${gene ? 'gene' : 'cell'}.`);
                } catch (error) {
                    lacking.set(id, `It is not known whether the dataset has ${what}, which the view asks for: ${error.message.replace(/\.$/, '')}. Try again.`);
                }
            }
        }
        return lacking;
    }

    /** The tile ids a plan opens, in layout order. */
    const planIds = (plan) => collectTileIds(plan.view && plan.view.layout ? plan.view.layout.hierarchy : []);

    /** Does the set bring names or colors given to groups by hand that the page keeps aside, as another dataset's (names-of-dataset.js)? */
    async function bringsOthersNames({ view, closedPanels }, dataset) {
        if (isStoreOf(savedStoreOf(view, dataset), dataset, (await probeStore(dataset)).relPath)) return false;
        const configs = [...Object.values((view.layout && view.layout.panelConfigs) || {}), ...[...(view.panels || []), ...closedPanels].map((p) => p.config)];
        return configs.some((config) => config && namesFor({ ...config, namesOf: undefined }, 'a', 'b').namesOf);
    }

    async function open(doc, { dataset = null, allowOtherStore = false, answerYes: yes = false, browser = '', timeoutMs = 0, staged = false } = {}) {
        _browser = String(browser || '');
        answerYes = !!yes;
        graphics = hasGraphics();      // before the set is drawn at the size of its files
        fonts = false;
        observeQuestions();
        seeEverything(true);       // every panel of the set computes, inside the window or not, and a table filter off screen too
        // the page's own start-up (the dataset in the address opens its default panels) ends first: it would supersede this set
        if (window.annzarro && window.annzarro.ready) await window.annzarro.ready;
        const whole = Array.isArray(doc) ? null : panelSetToView(doc);
        if (!whole) return { status: 'error', message: 'This is not a panel set that AnnZarro can read.', webgl: webglInfo() };
        // a choice of cells that cannot be read is dropped (utils/subset.js normalizeViewSubset): null and 'all' are every cell, and stay
        if (doc.view && doc.view.subset !== undefined && whole.view.subset === undefined) return { status: 'error', message: 'This version of AnnZarro cannot read which cells the panel set names.', webgl: webglInfo() };
        // staged: every plot waits on the closed list, to be opened one at a time; the other panels are as the set saved them
        const sp = staged ? stagePlan(whole) : null;
        stagedPlots = sp ? sp.plots : [];
        const plan = sp ? sp.plan : whole;
        const store = dataset ? await otherStore(plan, dataset) : null;
        if (store && !allowOtherStore) return { status: 'other-store', message: store, webgl: webglInfo() };
        const namesAside = !!dataset && await bringsOthersNames(whole, dataset);
        const named = structuredClone(whole.view);     // an open plot writes the name it follows into the set's own settings
        const applied = Promise.resolve(applyPanelSet(plan, doc, { onDataset: dataset, unasked: true })).then(async (result) => { notThere = await namesNotThere(named); return { ...result, store, namesAside }; });
        const asked = new Promise((resolve) => {
            // a question nobody may answer ends the call: the caller reads it (the run stays blocked on it otherwise)
            const stop = onSettleChange(() => {
                const asking = questions();
                if (asking.length && !answerYes) { stop(); resolve({ status: 'question', message: asking.map(sentence).join(' '), questions: asking }); }
            });
            applied.then(stop, stop);
        });
        // its own deadline: a load that never answers must not leave the caller with a dead page and no panel's name
        let timer = null;
        const late = timeoutMs > 0 ? new Promise((resolve) => {
            timer = setTimeout(() => resolve({ status: 'timeout', message: 'The panel set was not applied in time.', waiting: status(planIds(plan)).waiting, store }), timeoutMs);
        }) : null;
        const result = await Promise.race([applied, asked, ...(late ? [late] : [])]);
        if (timer !== null) clearTimeout(timer);
        notifySettle();
        return { ...result, ...(sp ? { plots: stagedPlots } : {}), webgl: webglInfo() };
    }

    async function settled(ids, { timeoutMs = 0 } = {}) {
        const list = [...ids];
        if (!fonts) { await fontsReady(); fonts = true; }
        let timer = null;
        const deadline = timeoutMs > 0 ? new Promise((resolve) => { timer = setTimeout(resolve, timeoutMs); }) : null;
        try {
            const panels = await settleFigures(list, { facts, subscribe: onSettleChange, frame: nextFrame, deadline });
            return { ok: true, ...reply({ panels, waiting: [] }) };
        } catch (error) {
            if (error && error.late) return { ok: false, ...reply({ panels: {}, waiting: error.waiting || [] }) };
            throw error;
        } finally {
            if (timer !== null) clearTimeout(timer);
        }
    }

    function status(ids) {
        return reply(settledVerdict(facts([...ids])));
    }

    function reopen(id) {
        const panel = PanelManager.reopenClosedPanel(id);
        notifySettle();
        return panel ? { status: 'success' } : { status: 'error', message: `Panel ${id} is not a closed panel.` };
    }

    /**
     * The size a staged plot is exported at: its own Export settings (as the Export button reads them) with the caller's overrides.
     * Read from the closed panel's saved configuration, so the driver can size its window before the plot is opened.
     */
    function sizeOf(id, { width, height, scale, transparent } = {}) {
        const panel = PanelManager.getPanel(id);
        if (!panel) return { error: `Panel ${id} is not in this set` };
        const o = imageOptions(ownExport(panel), 'png', { width, height, scale, transparent });
        return { width: o.width, height: o.height, scale: o.scale };
    }

    /**
     * Open one plot of a staged run from the closed list. It is the only plot on the page. With a size, the element it draws into is
     * exactly that many CSS pixels, so its first draw is already at the export's size (styles.css `body.az-stage`).
     */
    function stage(id, { width = 0, height = 0, scale = 1 } = {}) {
        if (width > 0 && height > 0) {
            // the graph's WebGL canvases are made at the ratio a FULL export draws its copy with (utils/plot-export.js fullImage: glRatio, the
            // Scale), so the staged points are the points of that copy
            Plotly.setPlotConfig({ plotGlPixelRatio: scale > 0 ? scale : 1 });
            document.body.classList.add('az-stage');
            document.body.style.setProperty('--az-stage-w', `${width}px`);
            document.body.style.setProperty('--az-stage-h', `${height}px`);
        }
        const panel = PanelManager.reopenClosedPanel(id);
        // a plot the set gave no title: the closed list named it ("Cell Plot 1"), the layout would have left its own default
        const plot = stagedPlots.find((p) => p.id === id);
        if (panel && plot && !plot.titled && OPEN_TITLES[plot.type] && panel.setTitle) panel.setTitle(OPEN_TITLES[plot.type]);
        notifySettle();
        return panel ? { status: 'success' } : { status: 'error', message: `Panel ${id} is not a closed panel.` };
    }

    /** Close a staged plot, which releases its graph, and wait until nothing it started is still loading. */
    async function unstage(id, { timeoutMs = 60000 } = {}) {
        PanelManager.closePanel(id);
        // back on the closed list as the set applied it: what the plot's own draw resolved (automatic size, the axes' history) is not kept
        const plot = stagedPlots.find((p) => p.id === id);
        if (plot) PanelManager.restoreClosedPanels([{ id, type: plot.type, config: JSON.parse(JSON.stringify(plot.config)) }]);
        document.body.classList.remove('az-stage');
        document.body.style.removeProperty('--az-stage-w');
        document.body.style.removeProperty('--az-stage-h');
        notifySettle();
        const quiet = await settled([], { timeoutMs });
        return { status: quiet.ok ? 'success' : 'timeout', waiting: quiet.waiting || [] };
    }

    /** Empty the data cache (what earlier plots left); a plot refused only because of it is tried again. */
    function clearCache() {
        const before = CacheManager.bytes();
        CacheManager.clear();
        return { before, after: CacheManager.bytes() };
    }

    /**
     * A plot in a preview or a held edit draws in full now, and is held to it until the page's plot has really come to rest. `settle()` only asks
     * the scene for ONE full frame, and a camera that was just moved is still gliding (the camera lags its target by a few frames): the next frame
     * sees the matrix change and puts the plot back in its preview, for the whole settle clock. So the scene is asked again every 50 ms, and the
     * plot counts as drawn in full only after it has stayed full for 300 ms (the glide ends within about 150 ms), however slowly the frames come.
     * Bounded: resolves true when the plot is in full, false when it never got there (the export then refuses the panel; a thinned picture is
     * never passed off as final). `window.__azDrawnInFullMs` is the test hook for the bound.
     * @returns {Promise<boolean>}
     */
    function drawnInFull(gd, timeoutMs = window.__azDrawnInFullMs || 30000) {
        const thinned = () => !!gd.dataset && (gd.dataset.azLod === 'preview' || gd.dataset.azLod === 'stale');
        const ask = () => { if (gd.__azLod && typeof gd.__azLod.settle === 'function') gd.__azLod.settle(); };
        if (!gd.__azLod) return Promise.resolve(true);
        const began = performance.now();
        let fullSince = null;
        return new Promise((resolve) => {
            const step = () => {
                ask();
                const now = performance.now();
                if (thinned()) fullSince = null;
                else if (fullSince === null) fullSince = now;
                if (fullSince !== null && now - fullSince >= 300) return resolve(true);
                if (now - began > timeoutMs) return resolve(false);
                setTimeout(step, 50);
            };
            step();
        });
    }

    async function exportPanel(id, { formats = ['png'], width, height, scale, transparent, waitMs = 10000, stagedWaitMs = 120000 } = {}) {
        const there = plotOf(id);
        if (!there || !there._fullLayout) return { error: `Panel ${id} has no plot` };
        if (!(await drawnInFull(there))) return { refused: 'The plot did not finish drawing in full, so nothing was exported: a thinned picture is not the plot.' };
        // something began since the plot was final (a resized window paints its notices again): it ends first
        const due = workUnderWay(there).length || notFinal(there) ? (await settled([id], { timeoutMs: waitMs })).waiting : [];
        if (due.length) return { refused: notYet(due.map((w) => w.why).join(', ')) };
        const gd = plotOf(id);
        if (!gd || !gd._fullLayout) return { error: `Panel ${id} has no plot` };
        const unlike = notFinal(gd);      // what the page's own Export asks; here, once what was under way has ended
        if (unlike) return { refused: `${unlike} Nothing was exported.` };
        const panel = PanelManager.getPanel(id);
        const missing = notThere.get(id) || (panel && panel.missingInFigure ? panel.missingInFigure(true) : partUnread(gd));     // a part of the figure that is not there
        if (missing) return { refused: `A part of the plot is missing, so nothing was exported. ${missing}` };
        const options = ownExport(panel);
        const overrides = { width, height, scale, transparent };
        const way = pathFor(classOfPlot(panel && panel.getType && panel.getType(), gd), window.__azExportPath || '');
        const out = {};
        let drawn = way.drawn;
        let why = way.why || '';
        // one drawing at a time: the memory of one off-screen plot
        for (const format of formats) {
            if (!FORMATS.includes(format)) return { error: `Unknown format ${format}` };
            if (drawn === 'once') {
                // the plot holds its points already: the check is for the image's pixels (utils/memory-guard-ui.js stagedExportCheck), and a
                // plot is refused only if that is too much on its own (the driver empties the cache and asks once more)
                try {
                    const made = await panelImage(gd, format, { options, overrides, panel: id, how: 'staged',
                        make: (opts) => exportImageData(gd, 'full', { format, graphics, ...opts, draw: (o) => stagedImage(gd, { ...o, settle: async () => {
                            const end = await settled([id], { timeoutMs: stagedWaitMs });
                            if (!end.ok) throw new NotFinal(end.waiting.map((w) => w.why).join(', '));
                        } }) }) });
                    if (made.refused) return { refused: made.refused.text };
                    out[format] = made.value;
                    continue;
                } catch (error) {
                    if (error instanceof NotFinal) return { refused: notYet(error.message) };
                    if (error instanceof CanvasGuard) return { refused: error.message };
                    if (!(error instanceof StageGuard)) throw error;
                    drawn = 'twice';
                    why = error.message;
                }
            }
            const made = await panelImage(gd, format, { options, overrides, panel: id,
                make: (opts) => exportImageData(gd, 'full', { format, graphics, ...opts }) })
                .catch((error) => { if (error instanceof CanvasGuard) return { refused: { text: error.message } }; throw error; });
            if (made.refused) return { refused: made.refused.text };
            out[format] = made.value;
        }
        return { ...out, drawn, ...(why ? { why } : {}) };
    }

    function plots() {
        return [...document.querySelectorAll('.tile-container .tile[data-tile-id]')]
            .filter((t) => t.querySelector('.js-plotly-plot')).map((t) => t.dataset.tileId);
    }

    function plotState() {
        let pending = 0;
        const all = plots().map((id) => {
            const gd = plotOf(id);
            const fl = gd && gd._fullLayout;
            const panel = PanelManager.getPanel(id);
            const cfg = (panel && panel.getConfig && panel.getConfig()) || {};
            // an automatic size or opacity still to be settled: waiting out its delay, or being applied
            if (gd && ((gd.__azFollowView && gd.__azFollowView.pending && gd.__azFollowView.pending()) || gd.__azRestyling > 0)) pending += 1;
            return [id, !!fl, ((gd && gd.data) || []).map((t) => [t.type, (t.x || []).length, t.marker && t.marker.color && t.marker.color.length]),
                fl ? [fl.width, fl.height, JSON.stringify(fl.annotations || []).length] : null,
                [cfg.pointSize, cfg.pointOpacity]];       // the resolved automatic values, which the figure carries
        });
        return JSON.stringify({ loading: !!isLoadingDataset(), noData: !!noDataView(), pending, plots: all });
    }

    return { open, settled, status, reopen, sizeOf, stage, unstage, clearCache, exportPanel, plots, plotState };
}
