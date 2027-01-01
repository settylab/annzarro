/**
 * Cell Plots with millions of points.
 *
 * The regular path (plot-make.js) turns every series into plain JS arrays,
 * builds boolean masks, per-point name arrays and a permuted copy for the
 * colour sort, and hands Plotly per-point colours. Measured in Chromium on an
 * M3 Max that is 400-900 B of V8 heap per point; a tab's V8 heap is capped
 * near 4 GB whatever the flags (pointer compression), so it stops between
 * 5M (gene colour) and 20M (categorical) cells.
 *
 * This path keeps every per-point series in typed arrays (ArrayBuffers live
 * outside that heap) and gives Plotly only single-colour scattergl traces:
 *
 *   - categorical colour: one trace per category (or colour group), drawn
 *     in the legend's order, its top entry last (on top), as the regular
 *     path draws them;
 *   - numeric colour: COLOR_BINS traces, one per colour step over
 *     [cmin, cmax], drawn in order of |value| (the regular path's colour
 *     sort), with a one-point trace carrying the colour bar;
 *   - every trace is a view (subarray) of one Float32 X and one Y. The
 *     Plotly fork (annzarro/perf-a) uploads them as they are, keyed by
 *     buffer range: no calc positions, and a reorder, a colour edit or a
 *     group hidden uploads nothing. With hover off it builds no spatial
 *     index, so a trace is not cut below 100,000 points any more (before
 *     the fork, scattergl built one per trace of 100,000 points and more,
 *     about 50 B of heap per point). X and Y are filled once per draw and
 *     never refilled in place: a refill would need layout.datarevision
 *     raised, as the fork tells a changed buffer range by it.
 *
 * A 3D plot (settings.z) above largePlotPoints() is drawn here too, up to threeDMaxPoints(): scatter3d traces on the Plotly fork's typed
 * path (Float32 x, y and z, one colour and one size a trace, no outline, a trace cut at 16,777,215 points so every point can be picked),
 * with hover and click from Plotly's own pick (large-interact.js) and the rotation preview of scene.lod. Design: design-next/large-3d-083.md.
 *
 * In 2D, Plotly's own hover is off (hovermode false; there are no per-point names on
 * the traces). Hover, click and the focused-cell highlight come from a point
 * index over the drawn positions (utils/point-index.js, 8 B per point in typed
 * arrays; large-interact.js). What it gives up: table filters (not applied, not refused: a cell
 * table cannot list this many cells, so there is nothing to filter by), the
 * Hover picker's extra columns, and incremental updates (any change redraws). It is
 * used above largePlotPoints() (default 1M, so several regular plots fit side
 * by side). The panel says so (a status-strip tag), the controls it cannot
 * honour are disabled (large-plot-controls.js), and settings it cannot draw
 * are refused with a message (largePlotRefusal): far above the threshold the
 * regular path would close the tab.
 */
import { sweepStaleRecords } from '../../utils/host-binding.js';
import { DEFAULT_FONT } from '../../utils/fonts.js';
import { strongOnTopKey, plotlyColorscale } from '../../utils/color-scales.js';
import { DataManager } from '../../data-manager.js';
import { plotColour, noneColour, GAP_COLOUR, MODEBAR_REMOVE } from '../../utils/plot-theme.js';
import { Config } from '../../config.js';
import { attachGestureLod } from './gesture-lod-host.js';
import { lodLayout, lod3dLayout } from '../../utils/gesture-lod.js';
import { buildPlotLayout, knownMissingSource, sayLargeFilter, seriesSource, withSubsetCoverage, showsThisDataset } from './plot-make.js';
import { getPositioningByLocation } from './plot-aesthetics-menu.js';
import { colourBar } from './colour-bar.js';
import { focusMarker } from '../../utils/focus-style.js';
import { large3dOpacity as look3dOpacity, large3dPointSize as look3dPointSize, opaqueColour, large3dLookTags, clearLarge3dLookTags, applyPointLook } from '../../utils/large-3d-look.js';
import { runDiscCanary, discCanaryLimit } from '../../utils/disc-canary.js';
import { logColorbarTicks } from '../../utils/array-stats.js';
import { colourRange } from './color-bound.js';
import { LEGEND_PROXY, LEGEND_POINTS, COLOUR_BAR, attachViewportTracking, isSceneFlipped } from './plot-make-helper.js';
import { applySceneFlat } from './axis-fit.js';
import { drawPlot, drawReady, drawPlaceholder, clearForDraw, fitToContainer, setStatusTag, resolveColorscale, Coverage, GAP } from '../../utils/panel-surface.js';
import { colourKind, DEFAULT_MODEL, normalDrawSeconds } from '../../utils/memory-guard.js';
import { probeForDraw, niceFloor, probeMessage } from '../../utils/alloc-probe.js';
import { ledger, threeDAskAbove, noteLost, triedFor, triedRecord } from '../../utils/memory-guard-ui.js';
import { tryLines } from '../../utils/try-anyway.js';
import { estimateLoad } from '../../utils/subset-presets.js';
import { releasePlot } from '../../utils/release-plot.js';
import { noteRestored } from '../../utils/webgl-blocked.js';
import { classifyError, classifyFilterStats, compactCount, exactCount } from '../../utils/coverage.js';
import { columnsParam } from '../../utils/column-param.js';
import { formatPoints, largeThreshold, threeDMax, normalMax, drawPathFor } from './large-plot-controls.js';
import { getSource, isProviderType, largeAccepts } from '../../utils/source-registry.js';
import { buildPointIndexSliced } from '../../utils/point-index.js';
import { attachLargeInteraction, attachLarge3dInteraction, detachLargeInteraction, highlightLargeFocus, applyPendingClick, cellsNow, focusedPoint3d } from './large-interact.js';
import { updateColorControlsVisibility, updateColorSliderUI } from './panel-ui-update.js';
import { colourTitle } from '../../utils/plot-titles.js'; import { noteSources, sourcesAsked, sourcesRead } from '../../utils/drawn-sources.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { proxyMarkerSize, legendOptionsIntoLayout, legendTitleFontSize } from '../../utils/legend-options.js';
import { unsPaletteTag, UNS_PALETTE_TAG } from '../../utils/uns-palette.js';
import { categoricalColours } from '../../utils/categorical-colours.js';
import { loadIndexSeries } from './large-index-series.js';
import { notePaletteSource } from '../../ui/palette-select.js';
import { GROUP_COLOURS, grouped, groupOf, categoryCount, colourGroupKey } from '../../utils/categories.js';
import { loadTable, loadStored, legendNames, noteOf } from './large-colour-entries.js';
import { COLOUR_ENTRIES_TAG, entriesStatusTag } from '../../utils/colour-entries-table.js';
import { abortError, abortOf, check, commitOrStop, isAbort, newController, nextTask } from '../../utils/load-scope.js';
import { beginWork } from '../../utils/settle-bus.js';

/** Points above which a Cell Plot uses this mode (Config, server ui.defaults.large_plot_points). */
export function largePlotPoints() {
  return largeThreshold(Config.DEFAULTS);
}
/** The most cells a Cell Plot set to Normal plot is drawn as one (Config, server ui.defaults.normal_plot_max_points). Never below the large-plot threshold. */
export function normalPlotMax() {
  return normalMax(Config.DEFAULTS);
}

/**
 * Which way a Cell Plot of n cells is drawn: `{large, held}` (large-plot-controls.js drawPathFor, over Config). The one place the
 * large/regular decision is made for a panel: above the large-plot threshold a plot is large unless its panel says `drawMode: 'normal'`.
 * @param {{drawMode?: string}|null} settings
 * @param {number} n
 */
export function drawPath(settings, n) {
  return drawPathFor(Config.DEFAULTS, settings, n);
}

/** The most cells a 3D Cell Plot draws (Config, server ui.defaults.three_d_max_points). Never below the large-plot threshold. */
export function threeDMaxPoints() {
  return threeDMax(Config.DEFAULTS);
}
const COLOR_BINS = 64;
const NA_COLOR = 'rgba(200, 200, 200, 1)';
/** The grey of a colour that could not be read (plot-make.js draws the same). */
const FALLBACK_COLOR = GAP_COLOUR;

const _an = (w) => (/^[aeiou]/i.test(w) ? 'an' : 'a');

/**
 * Null when large-plot mode can draw these settings, otherwise the sentence
 * the panel shows instead of a plot: what is not available at this size and
 * the two ways out. Only meaningful above largePlotPoints().
 * @param {Object} settings  cell plot settings
 * @param {number} n  points in the plot
 */
export function largePlotRefusal(settings, n, { granted = false } = {}) {
  const at = `is not available for ${formatPoints(n)} points: turn on a subset`;
  // above the line a 3D plot is drawn only on request (amendment 1): the user's grant for this plot lets it through
  if (settings.z && !granted && n > threeDAskAbove()) return threeDRefusal(n);
  // a table filter is not refused: the plot is drawn whole and the setting is kept, so the filter applies
  // again once the plot leaves this mode (largePlotTag says so)
  for (const axis of ['x', 'y', 'z', 'color']) {
    if (axis === 'z' && !settings.z) continue;
    const t = settings[axis] && settings[axis].type;
    if (largeAccepts(t, axis)) continue;
    return axis === 'color'
      ? `Color by ${_an(t)} ${t} column ${at}, or choose an obs column or a gene`
      : `${axis === 'x' ? 'An x' : axis === 'y' ? 'A y' : 'A z'} axis from ${t} ${at}, or choose an embedding (obsm), an obs column or a gene`;
  }
  return null;
}

/** The sentence of a 3D plot above the ceiling (the gate offers a subset and turning 3D off beside it). */
export function threeDRefusal(n) {
  const max = formatPoints(threeDMaxPoints());
  return `3D plots above ${max} cells are drawn only on request, and this plot has ${formatPoints(n)}: show up to ${max} cells, turn 3D off, or try it anyway`;
}

/** Whether this plot is a 3D Cell Plot above the line (the ceiling, or the largest this browser drew): drawn only on request. */
export function aboveThreeDCeiling(settings, n) {
  return !!settings.z && n > threeDAskAbove();
}

/**
 * Null when this panel uses the large path, otherwise why not (below the
 * threshold, or settings the mode cannot draw).
 */
export function largePlotReason(settings, n) {
  if (!(n > largePlotPoints())) return `${n} cells (large path above ${largePlotPoints()})`;
  return largePlotRefusal(settings, n);
}

export async function loadSeries(s, datasetPath, structure, signal, { axis = null, host = null, role = 'x' } = {}) {
  if (s.type === 'none') return null;
  if (isProviderType(s.type)) {
    // a provider's series in this path's form (utils/source-registry.js loadLarge): the vector or the codes it
    // holds, nothing copied; one that cannot be drawn yet throws SourceUnavailable (a colour is drawn neutral,
    // an axis is the provider's placeholder)
    const got = await getSource(s.type).loadLarge(s, { host, role, axis, expected: (DataManager.getCells() || []).length,
      unit: 'cells', signal });
    return got.type === 'categorical' ? providerCategories(got) : { values: got.vector };
  }
  if (s.type === 'obsp') return loadObspSeries(s, datasetPath, signal, role);
  if (s.type === 'obsm') {
    const v = await DataManager.loadVector(`${Config.API.OBSM}/${s.key}`,
      { dataset_path: datasetPath, column_name: String(s.column) }, signal);
    if (!v) throw new Error(`obsm.${s.key}.${s.column} is not numeric`);
    return { values: v };
  }
  if (s.type === 'layer') {
    const gi = DataManager.getGeneIndex(s.column);
    if (gi < 0) throw new Error(`gene ${s.column} is not in this dataset`);
    const v = await DataManager.loadVector(`${Config.API.LAYER}/${s.key}`,
      { dataset_path: datasetPath, cols: String(gi) }, signal);
    if (!v) throw new Error(`layer ${s.key} is not numeric`);
    return { values: v };
  }
  // obs: categorical columns as codes, anything else must be numeric
  const info = structure && structure.obs && structure.obs.columns_info
    && structure.obs.columns_info[s.key];
  if (info && info.type === 'categorical') {
    // an axis is drawn from numbers; a column of labels would arrive as codes with no `values`
    if (axis) {
      throw new Error(`obs.${s.key} is a categorical column and cannot be the ${axis} axis of a plot of this size: `
        + 'turn on a subset, or choose a numeric column');
    }
    // past GROUP_COLOURS categories: codes ranked by the server and the
    // legend's few labels, never the column's label list
    return DataManager.loadCategoryCodes(datasetPath, s.key,
      { ranked: grouped(categoryCount(structure, 'obs', s.key) ?? 0), signal });
  }
  if (s.key === '_index' && role === 'color') return loadIndexSeries(signal);
  const v = await DataManager.loadVector(Config.API.OBS, { dataset_path: datasetPath, columns: columnsParam(s.key) }, signal);
  if (!v) throw new Error(`obs.${s.key} is neither categorical nor numeric`);
  return { values: v };
}

/**
 * The colour of an obsp row: the row of the cell clicked, read as the cells that have a value (the server's
 * `format=sparse`) and spread over one number per cell, NaN where there is none. `have` says how many there are.
 * Thrown with a coverage when no cell is clicked yet, or the cell cannot be read.
 */
async function loadObspSeries(s, datasetPath, signal, role) {
  const total = (DataManager.getCells() || []).length;
  const source = seriesSource(s);
  const stop = (reason, detail) => Object.assign(new Error(detail), {
    coverage: Coverage.missing(reason, detail, { source, unit: 'cells', total }) });
  if (!s.key) throw stop(GAP.UNAVAILABLE, 'this dataset has no obsp matrices');
  if (!s.column) throw stop(GAP.UNFOCUSED, VOCABULARY.obspRow.needsClick(role));
  const cell = await DataManager.locateCell(s.column);
  if (!DataManager.cellRowParams(cell)) throw stop(GAP.UNAVAILABLE, `the cell "${s.column}" cannot be read`);
  const row = await DataManager.loadObspRow({ datasetPath, obspKey: s.key, cell, signal });
  if (row.n !== total) throw new Error(`obsp.${s.key} has ${row.n} cells shown, the plot ${total}`);
  return { ...expandObspRow(row), cell: s.column };
}

/**
 * A sparse obsp row (`{n, columns, data}`, the server's `format=sparse`) as one number per cell, NaN where the matrix
 * has no entry; `have` is how many cells have one.
 */
export function expandObspRow(row) {
  const values = new Float32Array(row.n).fill(NaN);
  const { columns, data } = row;
  for (let i = 0; i < columns.length; i++) {
    const v = data[i];
    values[columns[i]] = v === null || v === undefined ? NaN : v;
  }
  return { values, have: columns.length };
}

/**
 * A provider's categorical series in the form the colour below draws, the obs codes' form: past GROUP_COLOURS
 * categories it is drawn in colour groups (`ranked`), each code by its category's rank over every cell (`rankOf`;
 * a category it does not rank comes after every ranked one, as in the regular path), or the codes are ranks already
 * (the provider's `ranked`) and its `groupNames` name the legend. O(categories): the codes are not copied.
 * @param {Object} got - what loadLarge returned
 */
function providerCategories(got) {
  const { codes, MISSING } = got;
  if (got.ranked) {
    const info = got.rankInfo || null;     // a grouping past 64 groups: its own colours and cells (utils/grouping-rank-info.js)
    return { codes, MISSING, categories: info ? got.categories : [], ranked: true, used: info ? info.used : GROUP_COLOURS, rankOfCode: null,
      groupNames: got.groupNames || null, rankInfo: info, labelOfRank: new Map(info ? info.labels.map((l, r) => [r, l]) : []), colours: null, missingLabel: got.missingLabel || null, hide: got.hide || null, hideInfo: got.hideInfo || null };
  }
  const categories = got.categories;
  if (!grouped(categories.length)) {
    return { codes, MISSING, categories, ranked: false, rankOfCode: null, groupNames: null, labelOfRank: null, colours: got.colours || null,
      legendRank: Array.isArray(got.legendRank) && got.legendRank.length === categories.length ? got.legendRank : null,
      ids: Array.isArray(got.ids) && got.ids.length === categories.length ? got.ids : null,
      missingLabel: got.missingLabel || null, hide: got.hide || null, hideInfo: got.hideInfo || null };
  }
  const rankOfCode = new Uint32Array(categories.length);
  const labelOfRank = new Map();
  let unranked = categories.length;
  categories.forEach((label, k) => {
    const known = got.rankOf ? got.rankOf.get(label) : k;
    const r = known === undefined ? unranked++ : known;
    rankOfCode[k] = r;
    labelOfRank.set(r, label);
  });
  return { codes, MISSING, categories, ranked: true, used: unranked, rankOfCode, groupNames: null, labelOfRank, colours: null,
    missingLabel: got.missingLabel || null, hide: got.hide || null, hideInfo: got.hideInfo || null };
}

/**
 * A cell's colour value, for the tooltip (large-interact.js), when this plot holds it: a provider's series (its
 * vector, or its category's name), read where it is drawn from. Null when the colour is not a provider's: the
 * tooltip asks the server for that one row.
 * @param {Object|null} cs - the colour series drawn
 * @param {Object} colour - the colour setting
 * @returns {null|((row: number) => (number|string|null))}
 */
function heldColour(cs, colour) {
  if (!cs || !isProviderType(colour.type)) return null;
  if (cs.codes) return (row) => { const c = cs.codes[row]; return c === undefined || c === cs.MISSING ? null : cs.categories[c] ?? null; };
  return (row) => { const v = cs.values[row]; return v === undefined || v !== v ? null : v; };
}

function _parseColor(c) {
  if (typeof c !== 'string') return [0, 0, 0];
  if (c[0] === '#') {
    const h = c.length === 4 ? c.slice(1).split('').map(d => d + d).join('') : c.slice(1, 7);
    return [0, 2, 4].map(k => parseInt(h.slice(k, k + 2), 16));
  }
  const m = c.match(/[\d.]+/g);
  return m ? m.slice(0, 3).map(Number) : [0, 0, 0];
}

/** `n` colours along a Plotly colour scale (name or [[t, colour], ...]). */
async function sampleColorscale(scale, reverse, n) {
  let stops;
  try {
    stops = await resolveColorscale(scale);
    if (reverse) stops = stops.map(([t, c]) => [1 - t, c]).reverse();
  } catch {
    stops = null;
  }
  if (!Array.isArray(stops) || stops.length < 2) {
    stops = [[0, '#440154'], [0.25, '#3b528b'], [0.5, '#21918c'], [0.75, '#5ec962'], [1, '#fde725']];
  }
  const rgb = stops.map(([t, c]) => [t, _parseColor(c)]);
  const out = [];
  for (let i = 0; i < n; i++) {
    const t = n === 1 ? 0.5 : i / (n - 1);
    let k = 1;
    while (k < rgb.length - 1 && rgb[k][0] < t) k++;
    const [t0, c0] = rgb[k - 1], [t1, c1] = rgb[k];
    const f = t1 > t0 ? Math.min(1, Math.max(0, (t - t0) / (t1 - t0))) : 0;
    const c = c0.map((v, j) => Math.round(v + f * (c1[j] - v)));
    out.push(`rgb(${c[0]},${c[1]},${c[2]})`);
  }
  return out;
}

/**
 * Group points by key with one counting sort: x/y permuted into contiguous
 * runs per key, as typed arrays (and z too, in 3D: Z), and the row of each (R). key[i] === drop leaves point i out. `pre` ({X, Y, Z})
 * are buffers allocated earlier (probeDraw) to be filled; they may be longer than `kept`.
 */
function groupByKey(x, y, key, nkeys, drop, pre = null, z = null) {
  const n = x.length;
  const start = new Float64Array(nkeys + 1);
  for (let i = 0; i < n; i++) { const k = key[i]; if (k !== drop) start[k + 1]++; }
  for (let k = 0; k < nkeys; k++) start[k + 1] += start[k];
  const kept = start[nkeys];
  const fill = start.slice(0, nkeys);
  // the probe's buffers (probeDraw), when big enough: filled, not copied
  const X = pre && pre.X && pre.X.length >= kept ? pre.X : new Float32Array(kept);
  const Y = pre && pre.Y && pre.Y.length >= kept ? pre.Y : new Float32Array(kept);
  // a 3D plot's third coordinate, in the same order (large-3d-083.md 1.2)
  const Z = z ? (pre && pre.Z && pre.Z.length >= kept ? pre.Z : new Float32Array(kept)) : null;
  const R = new Uint32Array(kept);           // the row of each point, for hover and click
  if (Z) {
    for (let i = 0; i < n; i++) {
      const k = key[i];
      if (k === drop) continue;
      const p = fill[k]++;
      X[p] = x[i];
      Y[p] = y[i];
      Z[p] = z[i];
      R[p] = i;
    }
  } else {
    for (let i = 0; i < n; i++) {
      const k = key[i];
      if (k === drop) continue;
      const p = fill[k]++;
      X[p] = x[i];
      Y[p] = y[i];
      R[p] = i;
    }
  }
  return { X, Y, Z, R, start, kept };
}

/**
 * The single-colour scattergl trace of points [a, b), without a legend entry; none when the range is empty. `rank`: its
 * group's legendrank, which a reorder in place restyles on the points and the entry alike (grouping-look.js).
 */
function pointTraces(X, Y, a, b, name, color, group = name, rank = undefined) {
  if (!(b > a)) return [];
  return [{
    type: 'scattergl', mode: 'markers', name, legendgroup: group, showlegend: false, meta: LEGEND_POINTS,
    ...(rank === undefined ? {} : { legendrank: rank }),
    x: X.subarray(a, b), y: Y.subarray(a, b),
    hoverinfo: 'skip',
    marker: { color }      // size and opacity: applyPointLook
  }];
}

/**
 * The legend entry of one category: a trace with no points, at full opacity,
 * in the category's legend group (clicking it toggles its points). The
 * point traces carry the panel's opacity; Plotly would draw their legend
 * symbols just as pale. `group` is the entry's identity (a colour group's
 * names change with the cells drawn; utils/legend-entries.js keeps hidden
 * entries by it).
 */
function legendTrace(name, color, settings, rank, group = name) {
  return { type: 'scattergl', mode: 'markers', name, legendgroup: group, showlegend: true, meta: LEGEND_PROXY,
    legendrank: rank, x: [null], y: [null], hoverinfo: 'skip',
    marker: { size: proxyMarkerSize(settings), opacity: 1, color } };
}

/**
 * Most points of one scatter3d trace that can still be picked: gl3d writes the point number into 24 bits (fork convert.js
 * maxPickPoints). Config LARGE_3D_TRACE_POINTS, a browser test lowers it.
 */
export function tracePoints3d(defaults = Config.DEFAULTS) {
  return Number(defaults.LARGE_3D_TRACE_POINTS) || 16777215;
}

/** The largest marker a large 3D plot draws (px): Config LARGE_3D_MAX_POINT_SIZE, and what the browser's canary allows (`limit`). */
export function large3dPointSize(settings, defaults = Config.DEFAULTS, limit = Infinity) {
  return look3dPointSize(settings, defaults, limit);
}

/** The opacity a large 3D plot of n points draws: the setting, or 1 above the translucency cap (Config LARGE_3D_TRANSLUCENT_MAX_POINTS; 0: no cap). */
export function large3dOpacity(settings, n, defaults = Config.DEFAULTS) {
  return look3dOpacity(settings, n, defaults);
}

export { opaqueColour };

let _drawSeq = 0;

/**
 * The single-colour scatter3d traces of points [a, b) of the drawn buffers `P` ({X, Y, Z}), as views of them: Float32 x, y and z,
 * one colour and one size, no outline, so the fork's typed path takes them (large-3d-083.md 1.3; every attribute here is a
 * fallback condition of the fork if it differs). A run longer than tracePoints3d() is cut into equal parts, every point of which
 * can then be picked. `look` is {uid, size, opacity, pick}. A uid is a CSS class token (Plotly selects '.cb' + uid on a purge): no colons.
 */
export function pointTraces3d(P, a, b, name, color, group = name, rank = undefined, look = {}, limit = tracePoints3d()) {
  if (!(b > a)) return [];
  const parts = Math.ceil((b - a) / limit);
  const size = Math.ceil((b - a) / parts);
  const out = [];
  for (let s = a; s < b; s += size) {
    const e = Math.min(b, s + size);
    out.push({
      type: 'scatter3d', mode: 'markers', uid: `${look.uid}-${out.length}-${a}`, name, legendgroup: group, showlegend: false, meta: LEGEND_POINTS,
      ...(rank === undefined ? {} : { legendrank: rank }),
      x: P.X.subarray(s, e), y: P.Y.subarray(s, e), z: P.Z.subarray(s, e),
      hoverinfo: look.pick ? 'none' : 'skip',
      marker: { symbol: 'circle', size: look.size, opacity: look.opacity, color: opaqueColour(color), line: { width: 0 } }
    });
  }
  return out;
}

/** The legend entry of a large 3D plot's category: a scatter3d trace with no points (a scattergl one would make a 2D subplot). */
function legendTrace3d(name, color, settings, rank, group = name) {
  return { type: 'scatter3d', mode: 'markers', name, legendgroup: group, showlegend: true, meta: LEGEND_PROXY, legendrank: rank,
    x: [null], y: [null], z: [null], hoverinfo: 'skip',
    marker: { size: proxyMarkerSize(settings), opacity: 1, color: opaqueColour(color), line: { width: 0 } } };
}

/**
 * The trace of a large 3D plot's focused cell: always present and last, with no position until a cell is focused (large-3d-083.md
 * 3.5). `alwaysontop` draws it over the cloud without a depth test, as the regular 3D path's highlight is.
 */
export function focusTrace3d(settings, look, at = null) {
  return { type: 'scatter3d', mode: 'markers', uid: `${look.uid}-focus`, name: 'Focused cell', showlegend: false, hoverinfo: 'skip',
    alwaysontop: true, x: [at ? at[0] : null], y: [at ? at[1] : null], z: [at ? at[2] : null], marker: focusMarker(settings) };
}

function titleFont(settings) {
  return { size: legendTitleFontSize(settings),
    family: settings.fontFamily || DEFAULT_FONT, color: plotColour(settings, 'textColor') };
}

/**
 * The status-strip tag a panel carries while in this mode, from its first
 * draw: the limit is visible before anyone clicks. Its popover says why and
 * offers the subset that lifts it.
 * @param {number} n - points drawn
 */
export function largePlotTag(n, settings = null, { held = null, why = '', defaults = Config.DEFAULTS } = {}) {
  const limit = largePlotPoints();
  // a large 3D plot above LARGE_3D_HOVER_MAX_POINTS draws no pick pass: no hover, no click (large-3d-083.md 2.4)
  const hoverMax = Number(defaults && defaults.LARGE_3D_HOVER_MAX_POINTS) || 0;
  const noPick = !!(settings && settings.z) && hoverMax > 0 && n > hoverMax;
  const usual = `This plot shows ${compactCount(n)} cells, more than the ${compactCount(limit)} that table filters and `
    + `extra hover columns can handle. Make a subset of up to ${compactCount(limit)} cells to use them.`
    + (noPick ? ` Hover and click are off in 3D above ${formatPoints(hoverMax)} cells.` : '');
  const subset = ['subset-regular', `Subset to \u2264${compactCount(limit)} for table filters`];
  const M = normalMax(defaults);
  // the choice of a normal plot is offered where it can be honoured: the server allows it, and the plot is within the ceiling
  const canNormal = M > largeThreshold(defaults) && n <= M && !held;
  if (held === 'ceiling') {
    const text = `Normal plots are drawn up to ${compactCount(M)} cells, and this plot has ${compactCount(n)}: it is drawn in large-plot mode. `
      + `The choice is kept and applies again at or below ${compactCount(M)} cells. ${usual}`;
    return { text: `Large plot (normal up to ${formatPoints(M)})`, title: text, pop: { text, actions: [subset] } };
  }
  if (held === 'memory') {
    // this tag is the one gate of trying the normal plot anyway: it says what a try risks, and Try normal anyway asks nothing more
    const risk = tryLines({ n, normal: true, estimate: { seconds: normalDrawSeconds(n, settings ? colourKind(settings, null) : 'none') }, autosave: Config.AUTOSAVE.ENABLED !== false }).join(' ');
    const text = `Drawn in large-plot mode: as a normal plot it ${why}. ${usual} ${risk}`;
    return { text: 'Large plot (normal does not fit)', severity: 'warning', title: text,
      pop: { text, actions: [['try-normal', 'Try normal anyway'], subset] } };
  }
  return {
    text: 'Large plot',
    title: usual,
    pop: {
      text: usual,
      actions: [...(canNormal ? [['draw-normal', 'Draw as normal plot']] : []), subset]
    }
  };
}

/** The strip tag of a Cell Plot of n cells drawn as a normal plot above the large-plot threshold (Plot options, Drawing mode). */
export function normalPlotTag(n) {
  const limit = largePlotPoints();
  const text = `This plot draws ${compactCount(n)} cells as a normal plot, as set in Plot options. It takes more memory and time than large-plot mode. `
    + `Table filters are not applied above ${compactCount(limit)} cells.`;
  return { text: 'Normal plot', severity: 'notice', title: text,
    pop: { text, actions: [['draw-large', 'Use large-plot mode'], ['subset-regular', `Subset to \u2264${compactCount(limit)} for table filters`]] } };
}

/** The probe's group-key buffer when it is the right size, else a new one. */
function keyBuffer(pre, n) {
  return pre && pre.key && pre.key.length === n ? pre.key : new Uint16Array(n);
}

/**
 * The allocation probe of a draw (utils/alloc-probe.js): allocate what the
 * plot will need, now, before positions and colours are requested. Returns
 * the buffers the draw fills ({key, X, Y, logged?}). When the browser
 * refuses, throws an AllocationProbeError whose message offers a subset;
 * plot-make.js shows it (showProbeFailure) and no data request has gone out.
 * @param {Object} settings
 * @param {Object} structure
 */
function probeDraw(settings, structure, suggest = true, bytesPerPoint = null, held = false, tried = false) {
  const n = (DataManager.getCells() || []).length;
  const threeD = !!settings.z;
  const L = threeD ? DEFAULT_MODEL.large3d : DEFAULT_MODEL.large;
  if (bytesPerPoint === null) bytesPerPoint = L.arrayBuffers;
  // a plot the user chose to try: the modelled transient peak is skipped, and only the buffers the draw really fills are asked of the browser
  if (tried) bytesPerPoint = 0;
  const credit = held ? L.heldPerPoint * n : 0;
  return probeForDraw({ n, log: !!(settings.color && settings.color.log) && colourKind(settings, structure) === 'numeric',
    bytesPerPoint, credit, threeD, suggestBytesPerPoint: L.arrayBuffers,
    eligible: n + (Number(DataManager.getCellsNotInSubset()) || 0), suggest });
}

/**
 * The probe of a redraw. The plot being replaced stays until the new points
 * are built, so the browser still holds its buffers (about 61 B a point at
 * 210M) when the new draw's first allocations come: on v0.4.1 a recolour of
 * a drawn gene plot to a category failed in groupByKey at 225M points
 * though a first plot of 225M draws, and drew at 190M and 210M. So beside a
 * drawn plot the probe asks for what that first step adds, the build buffers
 * and the new colour's body (model large.redrawBeside, 14 B a point), and
 * the browser's answer includes what the old plot holds. The plot stays when
 * the probe fails. The step after the old plot is released (the 73 B a point
 * of the draw itself) is not tested: it can still fail for sizes within 5%
 * above the edge, in the graceful placeholder.
 */
function probeOrRelease(plotContainer, settings, structure) {
  // only a drawn LARGE plot holds the buffers a redraw replaces step by step;
  // a regular plot (a switch from a smaller dataset or subset) holds none of
  // them, and the draw needs its own in full while the other plots hold theirs
  const old = ledger.get(plotContainer.__azPanelId);
  const live = !!(plotContainer._fullLayout && old && old.large);
  const L = settings.z ? DEFAULT_MODEL.large3d : DEFAULT_MODEL.large;
  const n = (DataManager.getCells() || []).length;
  const tried = !!plotContainer.__azPanelId && triedFor(plotContainer.__azPanelId, n, !!settings.z);
  return probeDraw(settings, structure, true, live ? L.redrawBeside : L.arrayBuffers, live, tried);
}


/**
 * The lines a refusal of a plot that can be tried carries on the panel (the panel is the one gate: its Try anyway asks nothing more): what was
 * tested, what this browser drew or lost, the draw time, and what a try risks. `memory`: add the guard's own reading (`result`) too, when the
 * sentence above does not say it.
 * @param {number} n - the cells
 * @param {Object} settings - the panel's
 * @param {Object} [more] - { result, memory } of tryLines
 */
export function panelTryLines(n, settings, more = {}) {
  const threeD = !!settings.z;
  return tryLines({ n, threeD, estimate: estimateLoad(n, { nTotal: n, threshold: largePlotPoints() }), record: triedRecord(),
    cap: Number(Config.DEFAULTS.LARGE_3D_TRANSLUCENT_MAX_POINTS) || 0, ceiling: threeD ? threeDMaxPoints() : 0,
    autosave: Config.AUTOSAVE.ENABLED !== false, memory: false, ...more });
}


/**
 * Show that a plot could not be held: on a plot already drawn, a warning
 * tag in its strip (the plot stays); otherwise a placeholder with the
 * message and the way out (a subset).
 * @param {HTMLElement} plotContainer
 * @param {{message: string, n?: number}} error
 * @param {string} [source] - what ran out: 'browser buffers' (the probe) or 'WebGL'
 */
export function showProbeFailure(plotContainer, error, source = 'browser buffers') {
  // a plot of the open dataset stays; one of the dataset before a switch does not
  const live = showsThisDataset(plotContainer);
  const actions = [['subset-half', 'Half the cells'], ['subset', 'Subset…'], ['close-others', 'Close other plots']];
  // the browser refused the buffers: that is an estimate-free answer for the modelled peak, and the user may try the real ones (amendment 1,
  // changed 2026-12-04). A try that fails says what the browser said, and offers no second try of the same size.
  const id = plotContainer.__azPanelId;
  const tried = !!id && source === 'browser buffers' && Number(error.n) > 0 && triedFor(id, error.n, false);
  if (source === 'browser buffers' && !tried) actions.push(['try-anyway', 'Try anyway']);
  const reason = tried && error.cause && error.cause.message ? ` The browser said: ${error.cause.message}.` : '';
  const text = `${error.message}${reason}`;
  // the panel is the one gate: what a try would risk is said here, and Try anyway asks nothing more
  const lines = [text, ...(actions.some(a => a[0] === 'try-anyway') ? panelTryLines(Number(error.n), { z: error.threeD ? 1 : null }) : [])];
  if (live) {
    setStatusTag(plotContainer, 'memory', { text: `Not drawn: ${source}`, severity: 'warning',
      title: text, pop: { text: lines.join(' '), actions } });
    return;
  }
  setStatusTag(plotContainer, 'memory', null);
  drawPlaceholder(plotContainer, null, 'cells', { actions,
    say: { severity: 'warning', headline: `Not drawn: not enough ${source}`, lines } });
}

/**
 * Whether a large 3D plot can be drawn in this browser (the disc canary, utils/disc-canary.js), run once per page before the first draw.
 * When it cannot, the panel says so with the fork's own blocker: a plot on screen stays with a tag in its strip, otherwise a placeholder.
 * @returns {Promise<boolean>} true when the plot may be drawn
 */
export async function large3dAvailable(plotContainer, n) {
  const canary = await runDiscCanary();
  if (canary.ok) return true;
  const limit = formatPoints(largePlotPoints());
  const headline = 'Not drawn: 3D is not available for this many cells in this browser';
  const line = `This browser's graphics cannot draw ${formatPoints(n)} points in 3D (${canary.blocker}). Show up to ${limit} cells, or turn 3D off.`;
  const actions = [['subset-regular', `Subset to \u2264${limit}`], ['3d-off', 'Turn 3D off']];
  if (showsThisDataset(plotContainer)) {
    plotContainer.__azRefused = true;
    setStatusTag(plotContainer, 'refused', { text: 'Not drawn: see why', severity: 'warning', title: line, pop: { text: line, actions } });
  } else {
    drawPlaceholder(plotContainer, null, 'cells', { actions, say: { severity: 'warning', headline, lines: [line] } });
  }
  return false;
}

/**
 * What a drawn large 3D plot reports about itself, read from the scene's trace objects: how many of its visible point traces are on the
 * fork's typed path (`flat`), those that are not and why (`blocked`: a disc the GPU's point size limit refuses, or a shader that did
 * not compile), the position uploads kept instead of repeated (`kept`, summed), and the point traces whose positions were uploaded
 * since the last call (`fresh`; `peek` leaves that count alone). Tests and the harness read it; after every draw the plot checks itself
 * with it.
 * @param {HTMLElement} gd
 * @param {{peek?: boolean}} [options]
 * @returns {{points: number, traces: number, blocked: string[], flat: number, kept: number, fresh: number}}
 */
export function large3dStatus(gd, { peek = false } = {}) {
  const out = { points: 0, traces: 0, blocked: [], flat: 0, kept: 0, fresh: 0 };
  const scene = gd && gd._fullLayout && gd._fullLayout.scene && gd._fullLayout.scene._scene;
  if (!scene) return out;
  const seen = gd.__azFlatSeen || (gd.__azFlatSeen = new WeakSet());
  (gd._fullData || []).forEach((t) => {
    if (!t || t.meta !== LEGEND_POINTS) return;
    // a trace hidden with the legend is released by the fork (its positions come back when it is shown): it is not on the typed path
    // to be judged, and not a point drawn
    if (t.visible === 'legendonly' || t.visible === false) return;
    out.traces++;
    out.points += t.x ? t.x.length : 0;
    const obj = scene.traces && scene.traces[t.uid];
    const plot = obj && obj.scatterPlot;
    if (!plot) { out.blocked.push(`${t.name}: no scatter object`); return; }
    if (plot.discBlocker) out.blocked.push(`${t.name}: ${plot.discBlocker}`);
    const fs = plot.flatState;
    if (fs && typeof fs === 'object') {
      out.flat++;
      out.kept += fs.kept || 0;
      if (!seen.has(fs)) { if (!peek) seen.add(fs); out.fresh++; }
    } else if (!plot.discBlocker) {
      out.blocked.push(`${t.name}: not on the typed path`);
    }
  });
  return out;
}

/**
 * A lost WebGL context (the GPU ran out of memory, or the driver reset) ends
 * the plot: release it, say so in the words of a failed probe, offer a
 * subset and Redraw. The context is told it may come back (preventDefault);
 * when it does, the message says Redraw will work.
 */
function watchGpu(plotContainer, n, threeD = false) {
  if (plotContainer.__gpuWatch) { plotContainer.__gpuWatch.n = n; plotContainer.__gpuWatch.threeD = threeD; return; }
  const state = { n, threeD };
  plotContainer.__gpuWatch = state;
  // capture: the event does not bubble from the canvas
  plotContainer.addEventListener('webglcontextlost', (e) => {
    // a plot of ours that is up; releasePlot loses its contexts on purpose, after the plot is gone
    if (!plotContainer.__isLarge || !plotContainer._fullLayout || !e.target || !plotContainer.contains(e.target)) return;
    e.preventDefault();
    noteLost(state.n, state.threeD);       // this size ended this browser's plot (memory-guard.js readTried)
    const canvas = e.target;
    const eligible = state.n + (Number(DataManager.getCellsNotInSubset()) || 0);
    const message = probeMessage(state.n, niceFloor(state.n / 2), eligible);
    plotContainer.__isLarge = false;
    cancelIndexBuild(plotContainer);
    drawPlaceholder(plotContainer, Coverage.missing(GAP.UNAVAILABLE, message,
      { source: 'WebGL', unit: 'cells', total: state.n }), 'cells',
      { actions: [['subset', 'Subset…'], ['redraw', 'Redraw']] });
    canvas.addEventListener('webglcontextrestored', () => noteRestored(plotContainer, state), { once: true });
  }, true);
}

// The draw in flight per panel. A panel's first load is usually asked for
// twice (the table-filter update finds no plot yet and refreshes); at these
// sizes a second concurrent load doubles the memory and the server's work.
// Each caller brings its own abort signal; the draw stops when all of its
// callers have gone. A caller that supersedes another (same settings) gets
// the draw already running, so the download is not thrown away and restarted.
const _inflight = new WeakMap();
// how long a draw whose callers all left waits for a new one to join it
const JOIN_GRACE_MS = 300;
/** A change of the plot's options that comes too late for the drawing that runs, its options read, ends it: whether there was one. */
export const dropLargeDrawWithout = (host) => !!_inflight.get(host)?.read && host.__dropLargeDraw();

/**
 * Stop an unfinished point-index build of the panel and drop its index (the
 * panel closes). Hover and click in large-plot mode are off from then on.
 * @param {HTMLElement} plotContainer
 */
export function cancelIndexBuild(plotContainer) {
  if (plotContainer.__indexBuild) plotContainer.__indexBuild.cancelled = true;
  detachLargeInteraction(plotContainer);
}

/**
 * Load the series and draw the panel. Fills `data` with what the panel's
 * other code reads (`large`, `entities`, `generation`, `coverage`). A call
 * with the same settings while a draw is in flight joins that draw. The
 * requests and the decoding stop when `signal` aborts (the Plotly draw
 * itself, once it has begun, runs to its end: it is one synchronous call).
 */
export function createLargePlot(plotContainer, settings, data, container = null, id = null, signal = null) {
  const { sig } = drawSignature(settings);
  // a new colour scale, Reverse or categorical palette on a drawn large 3D plot is a restyle of the colours: the positions stay on
  // the GPU. Anything unexpected draws the plot as usual (large-3d-083.md 3.6)
  const recolouring = _inflight.get(plotContainer) ? null : recolour3d(plotContainer, settings);
  if (recolouring) {
    return recolouring.then((done) => (done ? undefined : createLargePlot3dFull(plotContainer, settings, data, container, id, signal)));
  }
  return createLargePlot3dFull(plotContainer, settings, data, container, id, signal, sig);
}

/**
 * What a draw is the same as: `sig` is the whole signature, `rest` the signature without the settings that only choose colours (the
 * colour scale, its direction and the categorical palette), which a drawn large 3D plot changes in place.
 */
function drawSignature(settings) {
  // the size and opacity are marker restyles of a 3D plot, not what its points are made of: an automatic size follows the view, so it differs
  // between a draw and the edit after it, and must not make that edit a full draw (`style`, restyled in place by recolour3d)
  const parts = [DataManager.getDatasetGeneration(), settings.x, settings.y, settings.z, settings.showHoverInfo, settings.color,
    settings.hideNaN, settings.hideOutliers, settings.colorMin, settings.colorMax];
  const style = [settings.pointSize, settings.pointOpacity];
  const looks = [settings.colorScale, settings.colorReversed, settings.categoryPalette, settings.colorsPast];
  return { sig: JSON.stringify([...parts, ...style, ...looks]), rest: JSON.stringify(parts), style: JSON.stringify(style), looks: JSON.stringify(looks) };
}

/**
 * A colour scale, its direction or the categorical palette of a drawn large 3D plot changed (and nothing else that the draw is made of):
 * the colours of its traces are restyled and the plot is not drawn again; the fork keeps every position on the GPU for a colour edit
 * (fork: 9 ms at 20M points, 11 ms at 50M, against a full draw of seconds). Null when this is not such a change; else a promise of
 * whether it was made (false: draw the plot as usual).
 */
function recolour3d(gd, settings) {
  const look = gd.__large3dLook;
  const sig = drawSignature(settings);
  if (!settings.z || !look || !gd.__isLarge || !gd._fullLayout || !gd.__largeState || gd.__largeState.kind !== '3d'
      || look.looks === sig.looks) return null;
  if (look.rest !== sig.rest) {
    // something the points are made of changed too: drawn anew (said, so a slow edit can be told from a wrong fall-through)
    console.info('Large 3D colours: drawing the plot anew, a setting other than the colours changed');
    return null;
  }
  return (async () => {
    try {
      // the size and opacity that came with it: one restyle of the point traces, the fork keeps their positions
      if (look.style !== sig.style) {
        const at = []; gd.data.forEach((t, i) => { if (t.meta === LEGEND_POINTS) at.push(i); });
        const n = Number(gd._pointCount) || 0;
        if (at.length) {
          await Plotly.restyle(gd, { 'marker.size': large3dPointSize(settings, Config.DEFAULTS, discCanaryLimit()),
            'marker.opacity': large3dOpacity(settings, n, Config.DEFAULTS) }, at);
        }
        look.style = sig.style;
      }
      const indexes = (match) => { const out = []; gd.data.forEach((t, i) => { if (match(t)) out.push(i); }); return out; };
      if (look.kind === 'numeric') {
        const colors = await sampleColorscale(settings.colorScale, settings.colorReversed, COLOR_BINS);
        const at = []; const color = [];
        for (const run of look.runs) {
          for (const i of indexes((t) => t.meta === LEGEND_POINTS && t.name === run.name)) { at.push(i); color.push(opaqueColour(colors[run.bin])); }
        }
        const bar = indexes((t) => t.meta === COLOUR_BAR);
        if (!at.length || bar.length !== 1) return false;
        await Plotly.restyle(gd, { 'marker.color': color }, at);
        await Plotly.restyle(gd, { 'marker.colorscale': [plotlyColorscale(settings.colorScale)], 'marker.reversescale': [!!settings.colorReversed] }, bar);
      } else if (look.kind === 'categorical') {
        // the dataset's own colours were read whichever palette the draw used (`stored`), so 'uns' is a restyle too
        // a table's entries are what the traces are made of: another choice, or a palette that regroups, draws the plot anew
        const table = look.table ? await look.tableFor(settings) : null;
        if (look.table && (!table || table.choice !== look.table.choice || table.entries.length !== look.table.entries.length)) return false;
        const resolved = categoricalColours({ palette: settings.categoryPalette, n: look.table ? look.table.nCategories : look.nc, stored: look.stored, many: look.many, entries: table });
        const palette = resolved.colours;
        const at = []; const color = [];
        for (const run of look.runs) {
          const c = opaqueColour(palette[run.k % palette.length]);
          for (const i of indexes((t) => (t.meta === LEGEND_POINTS || t.meta === LEGEND_PROXY) && t.legendgroup === run.group)) { at.push(i); color.push(c); }
        }
        if (!at.length) return false;
        await Plotly.restyle(gd, { 'marker.color': color }, at);
        notePaletteSource(gd, resolved.source, resolved.available, look.table ? entriesStatusTag(table) : undefined);
        if (look.table) look.table = table;
        setStatusTag(gd, UNS_PALETTE_TAG, settings.categoryPalette === 'uns' && !look.many ? unsPaletteTag(look.stored, look.nc) : null);
        look.paletteWas = settings.categoryPalette;
      } else {
        return false;
      }
      look.looks = sig.looks;
      return true;
    } catch (error) {
      console.warn('Large 3D colours not changed in place; drawing the plot:', error && error.message);
      return false;
    }
  })();
}

/** A new load of the panel takes its turn: a draw in flight for other settings can never be joined again, so it stops now and frees the turn (the grace stays for the same settings). */
export function dropStaleLargeDraw(plotContainer, settings) {
  const entry = _inflight.get(plotContainer);
  if (!entry || entry.sig === drawSignature(settings).sig) return false;
  entry.controller.abort(abortError('Superseded by a newer draw'));
  return true;
}

function createLargePlot3dFull(plotContainer, settings, data, container = null, id = null, signal = null, sigNow = null) {
  const sig = sigNow || drawSignature(settings).sig;
  let entry = _inflight.get(plotContainer);
  if (!entry || entry.sig !== sig || entry.controller.signal.aborted) {      // an aborted draw is never joined
    // A draw of other settings can never be joined again (the grace period below is for a caller that comes back to the
    // same settings): it stops now, and what both draws read (an axis that did not change) stays through the data
    // manager's own count of who wants a request.
    if (entry) entry.controller.abort(abortError('Plot creation aborted'));
    const controller = newController();
    entry = { sig, controller, waiters: 0, promise: null, grace: null };
    const mine = entry;
    entry.promise = _drawLargePlot(plotContainer, settings, data, container, id, controller.signal).finally(() => {
      controller.release();
      if (_inflight.get(plotContainer) === mine) _inflight.delete(plotContainer);
    });
    // a change of what the draw read (a grouping's look: utils/cell-group-source.js) drops it, so the next call draws anew
    // rather than joining a draw of the old look
    plotContainer.__dropLargeDraw = () => {
      if (_inflight.get(plotContainer) !== mine) return false;
      _inflight.delete(plotContainer);
      mine.controller.abort(abortError('Plot creation aborted'));
      return true;
    };
    entry.promise.catch(() => {});
    _inflight.set(plotContainer, entry);
  }
  const joined = entry;
  if (!signal) return joined.promise;
  if (signal.aborted) return Promise.reject(abortOf(signal));
  joined.waiters += 1;
  clearTimeout(joined.grace);      // the grace runs from the LAST caller to leave, not from an earlier one
  return new Promise((resolve, reject) => {
    const onAbort = () => {
      joined.waiters -= 1;
      if (!joined.waiters) joined.grace = setTimeout(() => { if (!joined.waiters) joined.controller.abort(abortError('Plot creation aborted')); }, JOIN_GRACE_MS);
      reject(abortOf(signal));
    };
    signal.addEventListener('abort', onAbort, { once: true });
    joined.promise.then(
      v => { signal.removeEventListener('abort', onAbort); resolve(v); },
      e => { signal.removeEventListener('abort', onAbort); reject(e); });
  });
}

async function _drawLargePlot(plotContainer, settings, data, container, id, signal) {
  // A draw for settings that were changed again while it read is not drawn, whatever order the replies came in: a draw
  // that was replaced is aborted at once (createLargePlot3dFull), so the signal says whether this draw is still wanted;
  // what it writes into the panel it writes in a commit (utils/load-scope.js).
  const t0 = performance.now();
  sweepStaleRecords(plotContainer);
  const datasetPath = DataManager.getCurrentDataset();
  const structure = await DataManager.getDatasetStructure();
  const generation = DataManager.getDatasetGeneration(), cells = cellsNow(), asked = sourcesAsked(settings, datasetPath);
  commitOrStop(signal, () => { Object.keys(data).forEach(k => delete data[k]); data.generation = null; data.entities = 'cells'; });
  // Before any request: the buffers this plot will need, allocated now. If the
  // browser cannot give them, nothing is requested (utils/alloc-probe.js).
  const pre = probeOrRelease(plotContainer, settings, structure);
  // A colour that cannot be read does not destroy the plot, as in the regular
  // path (plot-make.js, loadPlotData): the points are drawn grey and the
  // panel says why. A missing axis is still an error: there is nothing to draw.
  let colourGap = null;
  let look3d = null;          // what a colour edit of a drawn large 3D plot needs to know (recolour3d)
  const colour = async () => {
    const known = settings.color.type !== 'none' && knownMissingSource(structure, settings.color,
      { unit: 'cells', total: (DataManager.getCells() || []).length });
    if (known) {
      colourGap = known.asDescribing();
      return null;
    }
    try {
      return await loadSeries(settings.color, datasetPath, structure, signal, { host: plotContainer, role: 'color' });
    } catch (err) {
      if (isAbort(err) || (err && err.name === 'AllocationProbeError')) throw err;
      console.warn('Colour data unavailable; plotting uncoloured:', err);
      colourGap = (err.coverage || classifyError(err, {
        unit: 'cells', total: (DataManager.getCells() || []).length, source: seriesSource(settings.color)
      })).asDescribing();
      return null;
    }
  };
  const threeD = !!settings.z;
  const [xs, ys, zs, cs] = await Promise.all([
    loadSeries(settings.x, datasetPath, structure, signal, { axis: 'x', host: plotContainer, role: 'x' }),
    loadSeries(settings.y, datasetPath, structure, signal, { axis: 'y', host: plotContainer, role: 'y' }),
    threeD ? loadSeries(settings.z, datasetPath, structure, signal, { axis: 'z', host: plotContainer, role: 'z' }) : null,
    colour()
  ]);
  check(signal);
  // a test holds the draw here, its series read, to change the look while it is in flight (as __annzarroHoldIndex below)
  if (typeof window !== 'undefined' && window.__annzarroHoldLargeDraw) {
    window.__annzarroLargeDrawsHeld = (window.__annzarroLargeDrawsHeld || 0) + 1;
    await window.__annzarroHoldLargeDraw;
  }
  await nextTask(signal);      // F8: one task turn, so edits queued meanwhile replace this draw before it releases the old plot (checks the signal)
  if (DataManager.getDatasetGeneration() !== generation) {
    throw abortError('Plot data is from a previous dataset');
  }
  // the previous draw's index goes before the new one is built: never both; a build
  // still running for it is stopped
  commitOrStop(signal, () => { if (plotContainer.__indexBuild) plotContainer.__indexBuild.cancelled = true; if (plotContainer.__largeState) plotContainer.__largeState.index = null; });
  _inflight.get(plotContainer).read = true; const t1 = performance.now();      // from here on the options are read
  const x = xs.values, y = ys.values, n = x.length;
  const z = threeD ? zs.values : null;
  const traces = [];
  let pts;                       // the drawn points {X, Y, Z, R}: what the point index is built over
  // How the points are drawn. 2D: scattergl traces, Plotly's own hover off (the point index below does it). 3D: scatter3d on the
  // fork's typed path (Float32 positions, one colour and one size a trace, no outline); hover and click are Plotly's pick, on
  // demand (large-interact.js), so the scene keeps the hover mode buildPlotLayout gave it (false when Hover info is off)
  const look = threeD ? { uid: `az3d-${generation}-${++_drawSeq}`,
    pick: !(Number(Config.DEFAULTS.LARGE_3D_HOVER_MAX_POINTS) > 0 && n > Number(Config.DEFAULTS.LARGE_3D_HOVER_MAX_POINTS)) } : null;
  const points = (a, b, name, color, group = name, rank = undefined) => (threeD
    ? pointTraces3d(pts, a, b, name, color, group, rank, look)
    : pointTraces(pts.X, pts.Y, a, b, name, color, group, rank));
  const proxy = (name, color, rank, group = name) => (threeD ? legendTrace3d(name, color, settings, rank, group)
    : legendTrace(name, color, settings, rank, group));
  // a point with no position (NaN on any axis) is not drawn
  const noPlace = (i) => x[i] !== x[i] || y[i] !== y[i] || (z !== null && z[i] !== z[i]);
  let filtered;
  let colourTable = null;     // the colour table of a column with many categories (the hover says how a cell is drawn)
  // why each dropped point is not drawn, the first reason that applies
  const only = { coords: 0, table: 0, nan: 0, outliers: 0, off: 0 };

  if (!(cs && cs.codes)) setStatusTag(plotContainer, COLOUR_ENTRIES_TAG, null);
  if (cs && cs.codes) {
    // categorical: key = category, missing values last-but-drawn-first.
    // Ranked codes (more than GROUP_COLOURS categories): each cell's
    // category's rank over the whole column; key = colour group, rank mod
    // 64, one legend entry per group (utils/categories.js).
    const many = !!cs.ranked;
    const ncAll = many ? cs.used : cs.categories.length;
    // a column's ranks go through the colour table (colour-entries-table.js); a provider's groups (a grouping) keep their own rule
    const tabled = many && settings.color.type !== 'none' && (!!cs.rankInfo || (!cs.rankOfCode && !cs.groupNames && !cs.labelOfRank && !cs.colours));
    const slot = settings.color.type === 'var' ? 'var' : 'obs';
    const { table, stored: tableStored, tableFor } = tabled ? await loadTable({ datasetPath, slot, key: settings.color.key, used: ncAll, settings, signal, provider: cs.rankInfo || null })
      : { table: null, stored: null, tableFor: null };
    let stored = tableStored;
    const nc = table ? table.entries.length : many ? Math.min(ncAll, GROUP_COLOURS) : ncAll;
    const entryOfRank = table ? table.entryIndex : groupOf;
    colourTable = table;
    // a provider's colour groups: each code's rank (providerCategories); the obs codes are ranks themselves
    const rankOfCode = cs.rankOfCode || null;
    const key = keyBuffer(pre, n);
    const NA = nc, DROP = nc + 1;
    for (let i = 0; i < n; i++) {
      const c = cs.codes[i];
      if (noPlace(i)) { key[i] = DROP; only.coords++; }
      // the cells of a group that is turned off in the grouping are not drawn (not even as cells in no group)
      else if (cs.hide && cs.hide[i]) { key[i] = DROP; only.off++; }
      else if (c === cs.MISSING) {
        key[i] = settings.hideNaN ? DROP : NA;
        if (settings.hideNaN) only.nan++;
      } else key[i] = many ? entryOfRank(rankOfCode ? rankOfCode[c] : c) : c;
    }
    const { X, Y, Z, R, start, kept } = groupByKey(x, y, key, nc + 1, DROP, pre, z);
    pts = { X, Y, Z, R };
    filtered = n - kept;
    // Colour groups: per group, the distinct ranks drawn (a bit set over the
    // ranks) and the three lowest, whose labels the legend names
    let groupNames = cs.groupNames || null;
    if (many && !groupNames) groupNames = await legendNames({ cs, key, n, nc, ncAll, entryOfRank, table, datasetPath, color: settings.color, signal });
    check(signal);      // a draw the next one stopped while its labels were read goes no further: it would write its tags after the draw that replaced it
    // The same rule as the regular path (utils/categorical-colours.js): the colours stored in uns.<key>_colors when the
    // palette is 'uns' and they fit, else the palette the plot names, else the default
    // read whichever palette is chosen: the menu offers Dataset colors while the column has some
    if (tabled) {
      setStatusTag(plotContainer, UNS_PALETTE_TAG, null);
    } else if (!many && cs.colours) {
      // a provider's colours are its own (a grouping's): nothing is read from uns, and no note about it
      stored = cs.colours;
      setStatusTag(plotContainer, UNS_PALETTE_TAG, null);
    } else if (!many && settings.color.type === 'obs') {
      stored = await loadStored(datasetPath, settings.color.key, signal);
      check(signal);
      setStatusTag(plotContainer, UNS_PALETTE_TAG, settings.categoryPalette === 'uns' ? unsPaletteTag(stored, nc) : null);
    } else {
      setStatusTag(plotContainer, UNS_PALETTE_TAG, null);
    }
    const resolved = categoricalColours({ palette: settings.categoryPalette, n: table ? table.nCategories : nc, stored, many, entries: table });
    const palette = resolved.colours;
    if (threeD) look3d = { kind: 'categorical', many, nc, stored, table, tableFor, paletteWas: settings.categoryPalette, runs: [] };
    notePaletteSource(plotContainer, resolved.source, resolved.available, table ? entriesStatusTag(table) : null);
    // blank values at the bottom, then the categories in the legend's order; legend
    // entries in category order with NA last, as the regular path lists them
    // what the legend calls them: a provider's own words ('Not in any group'), else 'NA'
    const missingName = cs.missingLabel || 'NA';
    traces.push(...points(start[NA], start[NA + 1], missingName, NA_COLOR));
    const groups = [];
    for (let k = 0; k < nc; k++) {
      const name = many ? groupNames[k] : String(cs.categories[k]);
      const group = table ? table.entries[k].key : many ? colourGroupKey(k) : (cs.ids ? cs.ids[k] : name);
      const color = palette[k % palette.length];
      if (start[k + 1] > start[k]) {
        const rank = !many && cs.legendRank ? cs.legendRank[k] : k;
        groups.push({ rank, traces: points(start[k], start[k + 1], name, color, group, rank + 1) });
        if (look3d) look3d.runs.push({ group, k });
        traces.push(proxy(name, color, rank + 1, group));
      }
    }
    if (start[NA + 1] > start[NA]) traces.push(proxy(missingName, NA_COLOR, 1001));
    // drawn in the legend's order, its top entry last (on top), whole groups from the bottom one up: a grouping's order is the
    // drawing order (operator, 0.8.2), and the regular path draws every other colour the same way (plot-make-helper.js
    // processCategories). The cells with no value are drawn first, under every group
    groups.sort((p, q) => q.rank - p.rank);
    for (const g of groups) traces.push(...g.traces);
  } else if (cs && cs.values) {
    // numeric: COLOR_BINS steps over [cmin, cmax]
    let v = cs.values;
    if (settings.color.log) {
      let floor = settings.color.logFloor;
      if (!(floor > 0)) { floor = Infinity; for (let i = 0; i < n; i++) if (v[i] > 0 && v[i] < floor) floor = v[i]; }
      const lv = pre && pre.logged && pre.logged.length === n ? pre.logged : new Float32Array(n), lf = Math.log10(floor);
      for (let i = 0; i < n; i++) lv[i] = !Number.isFinite(v[i]) ? NaN : (v[i] > floor ? Math.log10(v[i]) : lf);
      v = lv;
    }
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < n; i++) { const c = v[i]; if (!noPlace(i) && Number.isFinite(c)) { if (c < lo) lo = c; if (c > hi) hi = c; } }
    if (lo > hi) lo = hi = 0;                       // no value at all (an obsp row of a cell with no entries)
    // the range of the points drawn; the colour range sliders move over percentiles of a sample of v
    const [cmin, cmax] = colourRange(settings, [lo, hi]);
    if (container && id !== null) updateColorSliderUI(container, null, settings, id, { colours: v, range: [cmin, cmax] });
    const width = (cmax - cmin) / COLOR_BINS || 1;
    // draw order: the colour bar's top end last (|value| on a centred or
    // diverging map, else position on the bar: utils/color-scales.js strongOnTopKey)
    const strong = strongOnTopKey({ scale: settings.colorScale, centred: !!settings.centeringActive,
      min: cmin, max: cmax });
    const order = [...Array(COLOR_BINS).keys()]
      .sort((a, b) => strong(cmin + (a + 0.5) * width) - strong(cmin + (b + 0.5) * width) || a - b);
    const rank = new Uint16Array(COLOR_BINS);
    order.forEach((bin, r) => { rank[bin] = r + 1; });       // 0 = no value
    const DROP = COLOR_BINS + 1;
    const key = keyBuffer(pre, n);
    for (let i = 0; i < n; i++) {
      const c = v[i];
      if (noPlace(i)) { key[i] = DROP; only.coords++; continue; }
      if (!Number.isFinite(c)) { key[i] = settings.hideNaN ? DROP : 0; if (settings.hideNaN) only.nan++; continue; }
      if (settings.hideOutliers && (c < cmin || c > cmax)) { key[i] = DROP; only.outliers++; continue; }
      const bin = Math.min(COLOR_BINS - 1, Math.max(0, Math.floor((c - cmin) / width)));
      key[i] = rank[bin];
    }
    const { X, Y, Z, R, start, kept } = groupByKey(x, y, key, COLOR_BINS + 1, DROP, pre, z);
    pts = { X, Y, Z, R };
    filtered = n - kept;
    const colors = await sampleColorscale(settings.colorScale, settings.colorReversed, COLOR_BINS);
    check(signal);
    traces.push(...points(start[0], start[1], 'no value', NA_COLOR));
    order.forEach((bin, r) => {
      traces.push(...points(start[r + 1], start[r + 2], `bin ${bin}`, colors[bin]));
    });
    // the colour bar: one invisible point carrying the scale
    const bar = colourBar(settings, colourTitle(settings.color));
    if (settings.color.log) {
      // labelled in original units over the drawn range, as applyLogColorbar does
      const ticks = logColorbarTicks(cmin, cmax);
      if (ticks) Object.assign(bar, { tickvals: ticks.tickvals, ticktext: ticks.ticktext });
    }
    if (threeD) look3d = { kind: 'numeric', runs: [...order.map((bin) => ({ name: `bin ${bin}`, bin }))] };
    const barMarker = { color: [cmin], cmin, cmax, colorscale: plotlyColorscale(settings.colorScale),
      reversescale: !!settings.colorReversed, showscale: settings.showLegend !== false, colorbar: bar };
    // 3D: opacity 1, not 0: a translucent marker anywhere in a scene turns depth blending on for the whole scene. No point is
    // drawn, as the position is null
    traces.push(threeD
      ? { type: 'scatter3d', mode: 'markers', x: [null], y: [null], z: [null], hoverinfo: 'skip', showlegend: false, meta: COLOUR_BAR,
        marker: { size: 1, opacity: 1, ...barMarker } }
      : { type: 'scattergl', mode: 'markers', x: [X[0]], y: [Y[0]], hoverinfo: 'skip', showlegend: false, meta: COLOUR_BAR,
        marker: { size: 0.1, opacity: 0, ...barMarker } });
  } else {
    const key = keyBuffer(pre, n);
    for (let i = 0; i < n; i++) key[i] = noPlace(i) ? 1 : 0;
    const { X, Y, Z, R, start, kept } = groupByKey(x, y, key, 1, 1, pre, z);
    pts = { X, Y, Z, R };
    filtered = n - kept;
    only.coords = filtered;
    traces.push(...points(start[0], start[1], 'cells', colourGap ? FALLBACK_COLOR : noneColour(settings)));
  }
  // the focused cell's trace: last in a 3D figure, always present (large-3d-083.md 3.5); on the focused cell when it is known now, so
  // the plot is drawn once
  const found = threeD ? await focusedPoint3d({ points: pts.X, Y: pts.Y, Z: pts.Z, rows: pts.R, kept: pts.R.length, cells,
    lastFocus: plotContainer.__largeState?.cells === cells ? plotContainer.__largeState.lastFocus : null }, settings).catch(() => null) : null;
  const t2 = performance.now();
  check(signal);

  // every series here is whole or threw, so the gaps are the points dropped. A cell with no entry in an obsp row has no
  // position on that axis: its own coverage says why (the row, the cell), so the filter's coordinate line does not count
  // those cells again (classifyFilterStats, axisCoverage)
  const nanOf = (series) => (series && typeof series.have === 'number' ? n - series.have
    : ([xs, ys, zs].some(a => a && typeof a.have === 'number') ? 0 : only.coords));
  const axisCoverage = {};
  for (const [axis, series] of [['x', xs], ['y', ys], ['z', zs]]) {
    if (!series || typeof series.have !== 'number' || series.have >= n) continue;
    axisCoverage[axis] = Coverage.partial(series.have, n, GAP.EMPTY,
      `not drawn: no value in obsp.${settings[axis].key} for ${series.cell}`,
      { source: seriesSource(settings[axis]), unit: 'cells' });
  }
  const drawn = classifyFilterStats({
    total: n, filtered, exclusive: only, xNaN: nanOf(xs), yNaN: nanOf(ys), zNaN: threeD ? nanOf(zs) : 0,
    hideNaNActive: !!settings.hideNaN, hideOutliersActive: !!settings.hideOutliers, tableFilterActive: false,
    offInfo: cs && cs.hide ? cs.hideInfo || null : null
  }, 'cells', { axisCoverage });
  // an obsp row colors the cells it has a value for: how many that is, whatever Hide NaN does with the rest
  const haveGap = cs && typeof cs.have === 'number' && cs.have < n
    ? Coverage.partial(cs.have, n, GAP.EMPTY, VOCABULARY.obspRow.colors(exactCount(cs.have), compactCount(n)),
      { source: seriesSource(settings.color), unit: 'cells' }).asDescribing() : null;
  const parts = [drawn, ...Object.values(axisCoverage), colourGap, haveGap].filter(Boolean);
  const coverage = withSubsetCoverage(parts.length > 1 ? Coverage.merge(parts, 'cells') : drawn);
  await drawReady();
  check(signal);
  // Nothing is waited for from here to the draw: what the traces and the layout take from the settings is read now, so an option
  // changed meanwhile is in both
  const marker = applyPointLook(traces, settings, n, Config.DEFAULTS, discCanaryLimit());
  if (threeD) traces.push(focusTrace3d(settings, look, found ? found.at : null));
  const sigNow = drawSignature(settings);
  // the regular path's layout, so both modes look the same
  const layout = buildPlotLayout(settings, null, plotContainer, { x: xs, y: ys });
  if (threeD) {   // no series has an axis kind: a flat axis of the scene is given its range, anchors and aspect here (axis-fit.js)
    applySceneFlat(layout.scene, { x: xs, y: ys, z: zs }, ['x', 'y', 'z'].map(k => isSceneFlipped(settings, k)), !!settings.equalAspect);
    // a legend entry hidden keeps every other trace's positions (large-3d-083.md 1.6)
    layout.scene.datascale = 'all';
    // the rotation preview (the fork's scene.lod): opaque points from LOD3D_MIN_POINTS, translucent ones from the lower minimum
    const lod3 = lod3dLayout(Config.DEFAULTS, marker.opacity < 1);
    if (lod3) layout.scene.lod = lod3;
  } else {
    layout.hovermode = false;
    // the fork's level of detail (utils/gesture-lod.js): above LOD_MIN_POINTS the open, a drag, a zoom and a resize preview every k-th
    // point and then draw the full picture in GPU-paced parts; an edit of the full picture holds it until the new one lands
    const lod = lodLayout(Config.DEFAULTS);
    if (lod) layout.lod = lod;
  }
  layout.showlegend = !!(cs && cs.codes) && settings.showLegend !== false;     // Show Legend off: none
  if (cs && cs.codes) {   // legend as the regular path draws it (plot-make.js, categorical branch)
    const pos = getPositioningByLocation(settings.legendPosition || 'right');
    layout.legend = { ...(layout.legend || {}), title: { text: colourTitle(settings.color), font: titleFont(settings) },
      orientation: pos.legendOrientation, x: pos.legendX, y: pos.legendY,
      xanchor: pos.legendXanchor, yanchor: pos.legendYanchor };
    legendOptionsIntoLayout(layout, settings);
  }
  // Drawn from nothing, not into the graph shown: a Plotly.react into the
  // drawn large plot kept the old plot's calc and scene beside the new one
  // for good (1.93 -> 3.46 GB of JS heap at 95.6M points after a recolour,
  // a crashed tab at 150M). The view is kept in the settings, not the graph.
  // the colour controls for this colour before the draw (the categorical ones are taller than the numeric ones): shown after it,
  // they shrank the plot, and the resize drew every point again (seconds of GPU work at tens of millions of points)
  commitOrStop(signal, () => {
    if (plotContainer._fullLayout) releasePlot(plotContainer);
    clearForDraw(plotContainer); data.sources = sourcesRead(asked, settings); noteSources(plotContainer, data);
    if (container && id !== null) updateColorControlsVisibility(container, cs && cs.codes ? 'categorical' : cs ? 'numerical' : 'constant', id);
    sayLargeFilter(plotContainer, settings);      // with the figure: the load may end before what follows it
  });
  await drawPlot(plotContainer, traces, layout,
    { responsive: false, displayModeBar: true, displaylogo: false,
      modeBarButtonsToRemove: [...MODEBAR_REMOVE] },
    coverage, 'cells', { legendFirst: true });
  check(signal);      // what follows is one synchronous stretch
  // a plot of a panel that says normal is large here only when it is above the normal ceiling or the memory guard held it back (plot-make.js)
  setStatusTag(plotContainer, 'large', largePlotTag(n, settings, { held: drawPath(settings, n).held || plotContainer.__azNormalHeld || null,
    why: plotContainer.__azNormalWhy || '' }));
  setStatusTag(plotContainer, 'normal', null);
  // what a large 3D plot draws less than was asked (the opacity above the cap, a size above what this browser draws): said in the strip
  if (threeD) large3dLookTags(plotContainer, settings, n, Config.DEFAULTS, discCanaryLimit());
  else clearLarge3dLookTags(plotContainer);
  plotContainer.__isLarge = true;
  // the preview, the refinement and the held frame of the fork's level of detail, said in the strip and a badge (utils/gesture-lod.js)
  attachGestureLod(plotContainer, threeD ? { subplot: 'scene' } : {});
  watchGpu(plotContainer, n, threeD);
  fitToContainer(plotContainer);
  // Plotly has no click handler here, but a zoom is kept like in the regular plot
  attachViewportTracking(plotContainer, settings);
  // the server's cell-name index, for a later focus by name (remote-names.js)
  DataManager.prewarmCellNames();
  const t3 = performance.now();
  // hover, click and the focus highlight: the index over the drawn points, built after the
  // plot is visible and in slices of the main thread, so input stays responsive; until it is
  // ready hover shows nothing and a click waits for it
  // (the probe's buffers may be longer than the points kept)
  const kept = n - filtered;
  if (threeD) {
    // no point index in 3D: hover and click are Plotly's pick, on demand (large-interact.js attachLarge3dInteraction)
    plotContainer.__indexBuild = null;
    attachLarge3dInteraction(plotContainer, settings, pts, kept, cells, heldColour(cs, settings.color), noteOf(colourTable, cs));
    plotContainer.__azLarge3d = () => large3dStatus(plotContainer);
    plotContainer.__large3dLook = { ...(look3d || { kind: 'none', runs: [] }), rest: sigNow.rest, style: sigNow.style, looks: sigNow.looks };
    const status = large3dStatus(plotContainer, { peek: true });
    if (status.blocked.length) console.error(`Large 3D plot left the typed path: ${status.blocked.join('; ')}`);
    commitOrStop(signal, () => {
      data.large = { n, traces: traces.length, filtered, load_ms: t1 - t0, build_ms: t2 - t1, draw_ms: t3 - t2, index_ms: null };
      data.coverage = coverage; data.generation = generation;
    });
    console.info(`Large cell plot: ${n} points in ${traces.length} traces (3D); `
      + `load ${(t1 - t0).toFixed(0)} ms, build ${(t2 - t1).toFixed(0)} ms, draw ${(t3 - t2).toFixed(0)} ms`);
    return;
  }
  plotContainer.__azLarge3d = undefined;
  plotContainer.__large3dLook = null;
  check(signal);
  const job = { cancelled: false };
  plotContainer.__indexBuild = job;
  // the index build belongs to this draw's load scope: when the load is aborted
  // (a newer load, the Cancel button, the panel closing) an unfinished build stops
  if (signal.aborted) job.cancelled = true;
  else signal.addEventListener('abort', () => { job.cancelled = true; }, { once: true });
  const st = attachLargeInteraction(plotContainer, settings, null, cells, heldColour(cs, settings.color), noteOf(colourTable, cs));
  // the drawn points' buffer: each point trace is a view of it, which says what points it draws, so hover and click can leave
  // out a category hidden with the legend (large-interact.js hiddenRanges), wherever a reorder moved the trace
  st.points = pts.X;
  const large = { n, traces: traces.length, filtered,
    load_ms: t1 - t0, build_ms: t2 - t1, draw_ms: t3 - t2, index_ms: null };
  commitOrStop(signal, () => { data.large = large; });
  // the mark of the focused cell is placed by the index, so a figure with one is not final before
  const marked = DataManager.getFocusedCell() && settings.highlightFocusedCell ? beginWork('the focused cell') : () => {};
  buildPointIndexSliced(pts.X.subarray(0, kept), pts.Y.subarray(0, kept), pts.R, job).then(async (index) => {
    // a test holds the index back (a promise), as a build over millions of points does for seconds
    if (index && typeof window !== 'undefined' && window.__annzarroHoldIndex) await window.__annzarroHoldIndex;
    if (!index || job.cancelled || plotContainer.__largeState !== st) return;
    st.index = index;
    large.index_ms = performance.now() - t3;
    large.index_bytes = index.bytes;
    console.info(`Point index ready ${large.index_ms.toFixed(0)} ms after the draw (hover and click)`);
    const mark = highlightLargeFocus(plotContainer, settings);
    applyPendingClick(plotContainer);
    await mark;
  }).catch((err) => {
    console.warn('Point index not built:', err && err.message);
    // a click that waited for it is not left waiting
    if (plotContainer.__largeState === st) applyPendingClick(plotContainer);
  }).finally(marked);
  // the closures of this draw (the abort listener, the point index's callbacks) share one scope with `pts`: a long-lived one would keep the
  // drawn positions after the plot is released, so the scope lets go of them (the 3D path hands them to its interaction and keeps them)
  pts = null;
  commitOrStop(signal, () => { data.coverage = coverage; data.generation = generation; });
  console.info(`Large cell plot: ${n} points in ${traces.length} traces; `
    + `load ${(t1 - t0).toFixed(0)} ms, build ${(t2 - t1).toFixed(0)} ms, draw ${(t3 - t2).toFixed(0)} ms`);
}
