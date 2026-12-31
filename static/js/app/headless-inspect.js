/**
 * What an agent (or a test) may read about each open tile of a page that has settled: `annzarroHeadless.inspect(ids)`.
 *
 * One record per tile, read from the page's own state and never from its words:
 *
 *   {panel, type, title, state, message, rect: [x, y, w, h],
 *    coverage: {shown, total, unit, role, complete, headline, lines, gaps} | null,
 *    notices: [{kind, level, text, origin: 'source'|'tag'|'gap', reason?}],
 *    drawn: {points, traces, mode, legend_entries, x_range, y_range, color_range} | null,
 *    inputs: [{label, value, missing?}], problems: [{field, reason}]}
 *
 * `state`/`message` are the verdict of utils/headless-ready.js (`ready`, `error`, `refused`, `question`, `cancelled`, `nodata`; a panel
 * that is not final yet is `pending` and says what it waits for). `rect` is the tile in page pixels, whole numbers, so a screenshot
 * clipped to it has exactly that size. `coverage` is the status strip's own value (utils/panel-surface.js `stripStateOf`): Coverage.toJSON()
 * plus `complete`, and the `headline` and `lines` the strip says; for a tile that shows a placeholder instead of a graph, the coverage the
 * placeholder was drawn from. `notices` lists, by kind: the source's state (utils/source-notices.js: `refused`, `ask`, `failed`...) with
 * its `reason` when it has one (`too_many_levels`), the strip's tags by their key, and the coverage's gaps by their kind or reason
 * (utils/coverage-kinds.js). `drawn` is read from the plot's own layout and data. `inputs` is `summarizeConfig`; `problems` is what the
 * configuration's normaliser reports (the five normalised types: Cell Count, Cell-Gene, Cell Grouping, Gene Signature, Gene Set; a type with no normaliser has none).
 *
 * Nothing here changes the page or answers a question.
 */
import { PanelManager } from '../panel-manager.js';
import { settledVerdict } from '../utils/headless-ready.js';
import { stripStateOf } from '../utils/panel-surface.js';
import { summarizeConfig } from '../utils/panel-summary.js';
import '../panels/registrations.js';
import { normalizeCountPlot } from '../utils/count-plot-model.js';
import { normalizeCellGene } from '../panels/cell-gene/sections.js';
import { normalizeGrouping } from '../utils/cell-grouping.js';
import { normalizeRecipe } from '../utils/gene-signature.js';
import { normalizeConfig } from '../panels/gene-set-utilities/state.js';
import { allAdapters } from '../panels/gene-set-utilities/registry.js';

/** The level a gap's reason is shown at (the strip's colours: utils/coverage.js SEVERITY_CLASS). */
const GAP_LEVEL = Object.freeze({ filtered: 'notice', outside: 'notice', unfocused: 'notice', sampled: 'notice', empty: 'warning',
    unavailable: 'warning', capped: 'warning', failed: 'error', unreported: 'error' });

const asProblem = (p) => (typeof p === 'string' ? { field: '', reason: p } : { field: p.field || '', reason: p.reason || '' });

/**
 * The normaliser of each of the five panel types that have one (Cell Count, Cell-Gene, Cell Grouping, Gene Signature, Gene Set): config in,
 * `problems` out as {field, reason}. A normaliser that reports sentences (Cell-Gene, Gene Signature, Gene Set) gives them as the reason.
 */
const NORMALISERS = Object.freeze({
    'cell-count': (config) => normalizeCountPlot(config).problems.map(asProblem),
    'cell-gene': (config) => normalizeCellGene(config).problems.map(asProblem),
    'cell-grouping': (config) => normalizeGrouping(config).problems.map(asProblem),
    'gene-signature': (config) => normalizeRecipe(config).notes.map(asProblem),
    'gene-set': (config) => { const said = []; normalizeConfig(config, allAdapters(), (message) => said.push(message)); return said.map(asProblem); }
});

/** What the page's normaliser of a panel type objects to in a configuration; [] for a type with none. */
// export-unused-ok: pure; held by the Node tests (headless-problems.test.mjs)
export function problemsOf(type, config) {
    return NORMALISERS[type] ? NORMALISERS[type](config || {}) : [];
}

const round = (n) => (typeof n === 'number' && Number.isFinite(n) ? Math.round(n * 1e4) / 1e4 : null);
const range = (axis) => (axis && Array.isArray(axis.range) && axis.range.length === 2 ? axis.range.map(round) : null);
const text = (el) => (el && el.textContent ? el.textContent.trim() : '');
const lengthOf = (v) => (v && typeof v.length === 'number' ? v.length : 0);

/** The point-like traces of a graph: scatter in 2D or 3D, WebGL or not. */
const isPoints = (t) => t && typeof t.type === 'string' && t.type.startsWith('scatter');

/** [min, max] of a numeric array, or null for anything else (names of categories, one colour, nothing). Bounded by one pass. */
function spanOf(values) {
    if (!values || typeof values.length !== 'number' || typeof values === 'string' || !values.length) return null;
    let low = Infinity;
    let high = -Infinity;
    for (let i = 0; i < values.length; i++) {
        const v = values[i];
        if (typeof v !== 'number') return null;
        if (v < low) low = v;
        if (v > high) high = v;
    }
    return Number.isFinite(low) && Number.isFinite(high) ? [low, high] : null;
}

/**
 * What a graph holds, read from its own layout and data: the number of points drawn, traces, legend entries, the axes' ranges and the
 * range of a numeric colour. `mode` is the plot's draw path: `large` (utils/draw-mode.js's large-plot mode) or `normal`.
 * @param {HTMLElement} gd
 */
// export-unused-ok: the Node test holds the keys it makes to panels/schema/inspect-record.js
export function drawnFacts(gd) {
    if (!gd || !gd._fullLayout) return null;
    const layout = gd._fullLayout;
    const traces = Array.isArray(gd.data) ? gd.data : [];
    const full = Array.isArray(gd._fullData) ? gd._fullData : [];
    const scene = layout.scene || null;
    const points = traces.filter(isPoints);
    let colour = null;
    for (const t of points) {
        const marker = t.marker || {};
        if (typeof marker.cmin === 'number' && typeof marker.cmax === 'number') { colour = [marker.cmin, marker.cmax]; break; }
        colour = spanOf(marker.color);
        if (colour) break;
    }
    return {
        points: points.length ? points.reduce((n, t) => n + lengthOf(t.x), 0) : null,
        traces: traces.length,
        mode: gd.__isLarge ? 'large' : 'normal',
        // the "+ k more" line of a shortened legend (utils/legend-shorten.js, plot-style.js) stands for no entry
        legend_entries: layout.showlegend === false ? 0 : full.filter((t, i) => t.showlegend !== false && (t.visible === true || t.visible === 'legendonly')
            && !(traces[t.index ?? i] && traces[t.index ?? i].azMore)).length,
        x_range: range(layout.xaxis || (scene && scene.xaxis)),
        y_range: range(layout.yaxis || (scene && scene.yaxis)),
        color_range: colour ? colour.map(round) : null
    };
}

/** The coverage a tile states: the strip's value, or the placeholder's when the graph was replaced by one. */
function coverageOf(state, placeholder) {
    const shown = placeholder && state && state.placeholder ? state.placeholder : null;
    // a placeholder that says a state instead of a coverage (no cell passes a filter): nothing is shown, in the placeholder's words
    if (shown && shown.say) return { shown: 0, total: null, unit: '', role: 'restricts', gaps: [], complete: false, headline: shown.say.headline || '', lines: shown.say.lines || [] };
    const cov = shown ? shown.coverage : (state && state.coverage) || null;
    if (!cov) return null;
    const verb = (state && state.verb) || 'shown';
    return { ...cov.toJSON(), gaps: cov.gaps.map((g) => ({ ...g, names: g.names ? [...g.names] : null })), complete: !!cov.isComplete,
        headline: cov.headline().replace(/ shown$/, ` ${verb}`), lines: cov.lines() };
}

/** The notices a tile states, by kind (see the module's header). `host` carries the source's state in its dataset. */
function noticesOf(host, state, coverage) {
    const out = [];
    const tags = state && state.tags ? [...state.tags] : [];
    const source = host && host.dataset ? host.dataset.sourceState : '';
    if (source) {
        const score = tags.find(([kind]) => kind === 'score');
        out.push({ kind: source, level: score && score[1].severity === 'error' ? 'error' : 'warning', origin: 'source',
            text: score && score[1].pop ? score[1].pop.text : '', ...(host.dataset.sourceReason ? { reason: host.dataset.sourceReason } : {}) });
    }
    for (const [kind, tag] of tags) {
        if (kind === 'score' && source) continue;
        out.push({ kind, level: tag.severity || 'notice', text: tag.pop && tag.pop.text ? tag.pop.text : tag.text || '', origin: 'tag' });
    }
    for (const gap of (coverage && coverage.gaps) || []) {
        out.push({ kind: gap.kind || gap.reason, level: GAP_LEVEL[gap.reason] || 'notice', text: gap.detail || '', origin: 'gap', reason: gap.reason });
    }
    return out;
}

/**
 * @param {Object} deps
 * @param {Function} deps.facts - app/headless.js `facts(ids)`: what `settled` reads
 * @param {Function} deps.tileIds - the open tiles' ids, in layout order
 * @returns {Function} inspect(ids)
 */
export function createInspect({ facts, tileIds }) {
    return function inspect(ids = null) {
        const list = ids && ids.length ? [...ids] : tileIds();
        // a reader answers nothing: a computation that waits for a go-ahead is a `question`, not work to wait for
        const verdict = settledVerdict(facts(list, { asks: true }));
        const waiting = new Map(verdict.waiting.filter((w) => w.panel).map((w) => [w.panel, w.why]));
        const out = {};
        for (const id of list) {
            const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`);
            if (!tile) { out[id] = { panel: id, state: 'missing', message: 'This tile is not open on the page.' }; continue; }
            const panel = PanelManager.getPanel(id);
            const type = panel && panel.getType ? panel.getType() : '';
            const config = (panel && panel.getConfig && panel.getConfig()) || {};
            const gd = tile.querySelector('.js-plotly-plot');
            const placeholder = tile.querySelector('.coverage-placeholder');
            const said = verdict.panels[id] || { state: 'pending', message: waiting.get(id) || '' };
            const host = gd || (placeholder && placeholder.parentElement) || tile;
            const state = stripStateOf(host) || stripStateOf(tile.querySelector('[data-coverage-for]') && tile.querySelector('[data-coverage-for]')._host) || null;
            const coverage = coverageOf(state, !!placeholder);
            const box = tile.getBoundingClientRect();
            const x = Math.floor(box.left + window.scrollX);
            const y = Math.floor(box.top + window.scrollY);
            const summary = summarizeConfig(type, config, { titleOf: (pid) => { const p = PanelManager.getPanel(pid); return p && p.getTitle ? p.getTitle() : null; } });
            out[id] = {
                panel: id, type, title: panel && panel.getTitle ? panel.getTitle() : text(tile.querySelector('.tile-title')),
                state: said.state, message: said.message || '',
                rect: [x, y, Math.ceil(box.right + window.scrollX) - x, Math.ceil(box.bottom + window.scrollY) - y],
                coverage, notices: noticesOf(host, state, coverage),
                drawn: placeholder || said.state === 'question' ? null : drawnFacts(gd),      // a plot drawn without what it asks for is not the figure
                inputs: summary.inputs.map((r) => ({ label: r.label, value: String(r.value), missing: !!r.missing })),
                problems: problemsOf(type, config)
            };
        }
        return out;
    };
}

/**
 * Bring a tile into the window (a tile below the fold of a scrolling layout cannot be cut from the page) and say which part of it is
 * in view now: `[x, y, w, h]` in page pixels, whole numbers, the tile's own rectangle cut to the window. With no id, scroll every
 * scrolling ancestor of the open tiles back to the top, as the page was opened.
 * @param {string|null} id
 * @returns {number[]|null}
 */
export function reveal(id = null) {
    if (!id) {
        for (const tile of document.querySelectorAll('.tile[data-tile-id]')) {
            for (let el = tile.parentElement; el; el = el.parentElement) if (el.scrollTop) el.scrollTop = 0;
        }
        return null;
    }
    const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`);
    if (!tile) return null;
    tile.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    const box = tile.getBoundingClientRect();
    const x = Math.max(0, Math.floor(box.left));
    const y = Math.max(0, Math.floor(box.top));
    const w = Math.min(window.innerWidth, Math.ceil(box.right)) - x;
    const h = Math.min(window.innerHeight, Math.ceil(box.bottom)) - y;
    return w > 0 && h > 0 ? [x, y, w, h] : null;
}
