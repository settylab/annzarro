/**
 * Browser memory: what an action will cost before it runs, what the open
 * panels hold, and whether the action fits. Pure (no DOM, no fetch), so Node
 * tests cover it; the page's glue is utils/memory-guard-ui.js.
 *
 * Why it exists: a tab that runs out of memory does not fail politely. Chrome
 * kills the renderer ("Aw, Snap!") and every panel, filter and focus is gone;
 * with autosave on, reloading restores the set that crashed. The limit that
 * bites is the V8 heap: 4.40 GB under pointer compression, whatever the
 * flags, and the tab dies at about 4.03 GB used (the paper's benchmark,
 * annzarro-paper benchmark/scale/NOTES.md). Large-plot mode drew 175M points
 * and crashed at 182M until v0.4.1, which keeps its positions outside that
 * heap (utils/scattergl-calc.js; 200M then drew with 35 MB of heap); the
 * regular path stops near 5M.
 *
 * The browser cannot be asked how close it is. `performance.memory`
 * counts ArrayBuffers in usedJSHeapSize (so it is not comparable with
 * jsHeapSizeLimit) and, without --enable-precise-memory-info, is bucketed and
 * rarely refreshed; Firefox and Safari have no API at all. So the guard keeps
 * its own LEDGER of what each open panel holds, from cost models fitted per
 * action (fixed + bytes per point, separately for the V8 heap, memory outside
 * it and the GPU), and corrects the total with a measured one when the
 * browser offers it (measureUserAgentSpecificMemory, only under cross-origin
 * isolation). Headroom = ceiling - ledger; an action is checked against it.
 *
 * Every number marked `provisional` comes from reading the code or from
 * run maxima of the benchmark, not from a fit of that action; the
 * measurement plan replaces them (see the docs, Browser memory).
 */
import { getSource } from './source-registry.js';
import { abortOf } from './load-scope.js';

/** GB here are 10^9 bytes, as in the benchmark notes and Chrome's jsHeapSizeLimit (4,395,630,592 = 4.40 GB). */
export const GB = 1e9;
export const MB = 1e6;

/** What the guard does when an action does not fit (ui.memory.enforce). */
export const ENFORCE = ['off', 'warn', 'block'];

/** Defaults of ui.memory (annzarro/config/base.yaml). */
export const DEFAULT_SETTINGS = Object.freeze({
    enforce: 'block',
    heapGb: null,      // null: the browser's own limit (Chrome reports it), else FALLBACK_HEAP_GB
    totalGb: null,     // null: no limit, except on small devices (navigator.deviceMemory)
    buffersGb: null,   // null: this browser engine's own (BUFFER_CEILING_GB)
    margin: 0.2
});

/**
 * The V8 heap a tab may fill, as a share of jsHeapSizeLimit: the benchmark's
 * tab crashed with 4,027,182,277 bytes used and a limit of 4,395,630,592
 * (benchmark/scale/results/heapcap_rerun.jsonl).
 */
export const HEAP_USABLE_SHARE = 4027182277 / 4395630592;
/** The heap ceiling where the browser reports none (Firefox, Safari): Chrome's, which is the tightest known. */
export const FALLBACK_HEAP_GB = 4.40;
/**
 * Total budget where ui.memory.total_gb is not set (GB). The guard cannot
 * see the computer's memory: Chrome reports at most 8 GB (navigator.deviceMemory).
 * - Browser on the server's computer (the server reports its RAM, see
 *   routes/core.py): that RAM less a reserve for the system and the browser,
 *   HOST_RESERVE_SHARE of it and at least HOST_RESERVE_MIN_GB.
 * - Browser on another computer: REMOTE_TOTAL_GB, a budget a 32 GB computer
 *   can give a tab; with the margin it binds just above 200M large-plot
 *   points (13.6 GB of renderer memory measured at 200M).
 * ui.memory.total_gb (server-wide) replaces either.
 */
export const HOST_RESERVE_SHARE = 0.25;
export const HOST_RESERVE_MIN_GB = 4;
export const REMOTE_TOTAL_GB = 16;
/**
 * The largest large plot drawn in a test (synthetic 200M-cell store, every
 * cell, v0.4.1, Chrome on an M3 Max with 128 GB: 13.6 GB renderer, 35 MB of
 * V8 heap). Information only: it refuses nothing. What a browser can hold
 * above it is found by asking it (utils/alloc-probe.js: the draw allocates
 * its buffers before it requests any data); at 250M and up the same
 * machine's tab ran out of array buffers at 15.4 to 17.4 GB.
 */
export const LARGEST_TESTED_POINTS = 200000000;
/**
 * The largest 3D Cell Plot tested, in cells: every cell of the 95.6M-cell real store, opaque and translucent, DPR 1 and 2 (the breaking-point
 * series of 2026-12-04, plan-083.md). The try-anyway prompt cites it (utils/try-anyway.js), never an administrator's three_d_max_points.
 */
export const LARGEST_TESTED_3D_POINTS = 95624334;
/**
 * Seconds to draw a normal (regular-path) Cell Plot of n cells above the large-plot threshold, by G4 (1M to 5M cells, real store):
 * 1.1 s + 0.93 us a cell, 1.6 s + 1.5 us a cell with a numeric colour.
 */
export const NORMAL_DRAW_SECONDS = Object.freeze({ fixed: 1.1, perPoint: 0.93e-6, numericFixed: 1.6, numericPerPoint: 1.5e-6 });
/** The estimate of a normal plot's draw time. */
export function normalDrawSeconds(n, colour = 'none') {
    const m = NORMAL_DRAW_SECONDS;
    return colour === 'numeric' ? m.numericFixed + m.numericPerPoint * n : m.fixed + m.perPoint * n;
}
/** The machine the sizes below were tested on, as the try-anyway prompt says it: one constant, to change in one place. */
export const TESTED_MACHINE = 'Chrome, Apple M3 Max';
/** The largest real data drawn on it, and the largest synthetic plots (breaking-point runs of 2026-12-04, guard off): 3D drew 350M points, 2D 700M. */
export const LARGEST_TESTED_REAL_POINTS = 95624334;
export const LARGEST_TESTED_SYNTHETIC_3D_POINTS = 350000000;
export const LARGEST_TESTED_SYNTHETIC_POINTS = 700000000;
/**
 * ArrayBuffer bytes one tab can hold in all, all plots together (GB), per
 * browser engine where ui.memory.buffers_gb is not set. The RAM budget
 * (total) protects the computer; this is the tab's own ceiling, which a
 * computer with 128 GB reaches long before its RAM: six Cell Plots of
 * 95.6M cells hold 8 to 9 GB each (heldPerPoint), which the RAM budget lets through.
 * - v8 (Chrome, Edge, the desktop app): 16.6 GB, measured: a fresh tab
 *   gives 31 blocks of 512 MiB, the 32nd fails with `RangeError: Array
 *   buffer allocation failed` (Chrome 130 and the Chromium of the tests,
 *   on an M3 Max with 128 GB; the same with 256 MiB blocks).
 * - webkit (Safari): no ArrayBuffer ceiling a page can find (64 GB of
 *   untouched blocks are given; the allocation probe always passes), but the
 *   system ends the page's process once its memory passes WebKit's limit
 *   for an active page: 15 GiB on a computer with more than 16 GiB, 7 GiB
 *   below, plus 1 GiB a tab (WTF/wtf/MemoryPressureHandler.cpp,
 *   thresholdForMemoryKillOfActiveProcess). That limit counts all the
 *   process's memory, so 15 and 7 GB of buffers are an upper bound.
 *   Provisional: not measured. Where the guard cannot see the computer's
 *   memory, the smaller one.
 * - other engines (Firefox): v8's, the one measured.
 */
export const BUFFER_CEILING_GB = Object.freeze({ v8: 16.6, webkitLarge: 15, webkitSmall: 7, other: 16.6 });
/** Above this much memory (GB) WebKit gives a page the larger limit. */
export const WEBKIT_LARGE_RAM_GB = 16;

/**
 * The JavaScript engine of `navigator` from its user agent: 'v8' (Chrome,
 * Edge, Electron, Opera), 'webkit' (Safari, every browser on iOS), 'gecko'
 * (Firefox) or null.
 */
export function browserEngine(nav) {
    const ua = String((nav && nav.userAgent) || '');
    if (!ua) return null;
    if (/\bFirefox\//.test(ua) && !/\bSeamonkey\//.test(ua)) return 'gecko';
    if (/\b(?:CriOS|FxiOS|EdgiOS)\//.test(ua)) return 'webkit';
    if (/\b(?:Chrome|Chromium|Edg|Electron|HeadlessChrome)\//.test(ua)) return 'v8';
    if (/AppleWebKit\//.test(ua)) return 'webkit';
    return null;
}

/** navigator.deviceMemory at or below this (GB) sets a total budget of half of it. */
export const SMALL_DEVICE_GB = 4;
/**
 * Live WebGL contexts a page may hold before the browser drops the oldest
 * (Chrome and Safari: 16). `test_webgl_contexts.py` proves one context per 2D, large and 3D plot at this version (the fork leaves
 * the focus layer without one); an export's off-screen plot holds one more while it runs. The ledger counts contexts only for Cell and
 * Gene Plots, so Cell-Gene 3D, Count 3D and the density points layer hold contexts it does not see, and Safari counts a released
 * context until it is collected: the second context charged per plot is the only reserve for those. Counting every WebGL panel and then
 * charging 1 each is for a later version.
 */
export const MAX_WEBGL_CONTEXTS = 16;
export const CONTEXTS_PER_PLOT = 2;
/** Above this share of the ceiling, an action leaves a crash marker until it finishes. */
export const RISKY_SHARE = 0.7;

/**
 * Bytes per point and fixed bytes, per path. `heap` is the V8 heap, `off`
 * ArrayBuffers and other memory outside it, `gpu` buffers in the GPU process.
 * `resident` is what a drawn plot keeps; `peak` what it needs while drawing.
 *
 * Sources (annzarro-paper benchmark/scale/NOTES.md, Chrome on an M3 Max):
 * - app: 0.17 GB heap, 0.04 GB ArrayBuffers with a 100k-cell plot open
 *   (measured).
 * - large, heap: 0.1 B/point resident, 0.2 peak. Plotly's scattergl calc
 *   keeps positions and point ids as plain Arrays (20.1 B/point of heap,
 *   1.94 GB at 95.6M, 3.53 GB at 175M, a V8 out-of-memory at 200M);
 *   utils/scattergl-calc.js moves them into typed arrays in large-plot
 *   mode. Measured after a forced GC on synthetic stores: 12.3 MB at
 *   2.5M and 12.9 MB at 10M points (0.08 B/point; before the move 62.2 and
 *   212.9 MB, 20.1 B/point); peak 35 MB of V8 heap drawing 200M points.
 * - large, off: 65 B/point beyond the 1 GB client cache: 45 B/point
 *   (5.28 GB at 95.6M, 7.41 GB at 175M; run maxima, the split provisional)
 *   plus the 20 B/point the typed arrays moved there (ArrayBuffers 36.0 ->
 *   56.0 B/point between 2.5M and 10M, measured). Renderer RSS for
 *   comparison: 76 B/point between 2.5M and 10M, 13.56 GB at 200M.
 * - large, gpu: 19 B/point (GPU-process RSS 2.02 GB at 95.6M; 17.0 B/point
 *   between 2.5M and 10M, 3.65 GB at 200M; measured).
 * - regular, colour by gene: 640 B/point heap peak (3.36 GB at 5M, run
 *   maximum); resident 560 (provisional). Categorical and uncoloured plots
 *   are lighter (provisional, from large-plot.js's 400-900 B/point).
 * - regular, off 160 B/point (0.84 GB at 5M) and gpu 56 B/point (0.50 GB
 *   GPU RSS at 5M), run maxima.
 */
export const DEFAULT_MODEL = {
    app: { heap: 0.17 * GB, off: 0.04 * GB },
    panelFixed: { heap: 5 * MB, off: 1 * MB },
    regular: {
        // G4, 2026-12-04, 95.6M store at 77c93f86 (plan-083.md): peak = the heap slope after the draw, 1M to 5M, x 1.14, rounded; resident is
        // the same ratio to the peak as the measured slope (numeric 575/660, categorical 120/140, none 460/530). Plain arrays hold the
        // categorical colour as references, so it is the lightest.
        numeric: { resident: 575, peak: 660, provisional: ['resident'] },
        categorical: { resident: 120, peak: 140, provisional: ['resident', 'peak'] },
        none: { resident: 460, peak: 530, provisional: ['resident', 'peak'] },
        off: 160, gpu: 56,
        // a 3D plot (scatter3d) at or below the large-plot threshold, as a factor on the 2D costs, by colour. none: measured 2026-12-04
        // at 77c93f86 on the 95.6M store (1M, 2M, 5M points, no colour: 0.31, 0.62, 1.36 GB of heap after the draw; the 2D model at
        // factor 1.0 gives 0.48, 0.78, 1.68 GB). categorical and numeric: not measured in 3D, provisional. Above the threshold a 3D
        // plot is large3d below.
        threeD: { none: 1.0, categorical: 1.3, numeric: 1.3 }
    },
    large: {
        resident: 0.1, peak: 0.2,
        // renderer memory: 65 B plot + 8 B point index (utils/point-index.js:
        // row and cell order, 4 B each, typed arrays); its build holds 4 B per
        // point more for about a second. A different quantity from
        // arrayBuffers below, which is the tab's ArrayBuffer-limit figure.
        off: 73, gpu: 19,
        /**
         * ArrayBuffer bytes per point a large plot holds at its peak, the
         * quantity the allocation probe tests (utils/alloc-probe.js). Not
         * `off` (renderer memory): a tab can hold only so many ArrayBuffer
         * bytes in all (16.6 GB on the benchmark laptop, found by
         * allocating 512 MiB blocks until RangeError: 31 fit, the 32nd did
         * not), and the draw fails when it needs more. Counted by wrapping
         * the typed-array constructors in a 20M-point draw (with the
         * Plotly 2.20 vendored then; the bundle is now 2.35.3 plus the fork, and this count was not repeated on it): Plotly's calc and scatter2d position arrays 31.8
         * (two Float64Array copies of x and y, 16 B each) + 15.9 (one more
         * Float64Array.from), the response bodies 11.7, the colour decode
         * 4.0, and the build buffers the probe keeps 10 (key 2, X 4, Y 4):
         * 73.4. Drew at 225M (16.5 GB), failed at 240M and 250M
         * (`RangeError` in scatter2d's `new Float64Array`), as 73 B/point
         * against that limit says. A recolour that regroups positions holds
         * the old plot's buffers beside the new draw's (large-plot.js
         * probeOrRelease). Plus the point index built after the draw
         * (utils/point-index.js: Uint32 order and rows, 8 B a point): 73 + 8
         * = 81. The sum is an upper bound, not a measurement: the index is
         * built after the response bodies are freed, so the peak with the
         * index may be nearer 73 + 4 (its build buffer). Not yet re-measured
         * at 200M+. `off` above holds the same 8 B as renderer memory; the
         * two are different quantities (renderer RSS, tab ArrayBuffer limit)
         * and no code adds them.
         */
        // G6, 2026-12-04 at 77c93f86 (plan-083.md): measured 40 B/pt at the peak, down from the 73 + 8 of 0.6.0 (the fork holds no copy of
        // the positions any more); the comment above is the 0.6.0 derivation, kept for the method.
        arrayBuffers: 40,
        /**
         * ArrayBuffer bytes per point a redraw adds while the plot it
         * replaces is still held: the build buffers (key, X, Y: 10) and the
         * new colour's response body (4). The probe tests this beside the
         * old plot (large-plot.js probeOrRelease).
         */
        redrawBeside: 14,
        /**
         * ArrayBuffer bytes per point a drawn plot holds, its point index
         * included, beside the client cache (Ledger.buffers adds that);
         * freed when its replacement draws. Measured on tahoe (95,624,334
         * points, every cell, 0.6.0, M3 Max with 128 GB) as the drop in
         * what a tab gives in 256 MiB blocks (Chromium) or the rise in the
         * WebContent process's phys_footprint (WebKit), less the cache:
         * Chromium 7.29 GB (76 B a point, the default colour), 8.09 GB
         * (85 B, coloured by total_counts) and 8.13 GB (85 B, a plot moved
         * from another dataset); WebKit 7.29 GB (76 B, default colour, the
         * same as Chromium). 85 + 3 for the 256 MiB step of the
         * measurement: 88, so 95.6M points and the 0.77 to 1.0 GB cache
         * come to 9.2 to 9.4 GB, at or above the 9.13 GB measured. Earlier
         * 61 + 8 (12.9 GB at 210M, plot and index) was short at this size.
         * Also the credit a redraw beside the old plot counts on
         * (large-plot.js probeDraw).
         */
        // G6: 34 B/pt held, down from 88 (same reason as arrayBuffers).
        heldPerPoint: 34
    },
    /**
     * A large 3D plot (scatter3d on the fork's typed path, design-next/large-3d-083.md 5). ALL PROVISIONAL, derived from the code and
     * the fork team's synthetic runs (large-3d-fork-facts.md), not yet measured on a real store:
     * - heap: the fork holds about 0.05 B/pt for a typed trace; taken as large 2D's.
     * - heldPerPoint 44: X, Y, Z (12), the row of each point (4), Plotly's flat copy kept for hover (12), and the series the
     *   draw read where the client cache does not hold them (x, y, z, colour: 16).
     * - arrayBuffers 54: that, plus the group keys (2), the log copy of a log colour (4) and the pick ids on their way to the GPU (4).
     * - redrawBeside 22: keys (2), X, Y, Z (12), rows (4) and the new colour (4), built while the old plot is still held.
     * - gpu 18: positions 12 and pick ids 4 (fork: 1.6 GB at 100M), plus the preview's index buffer (4 / stride, at most 2).
     * - off 54: renderer memory outside the heap, taken as the ArrayBuffer peak.
     */
    large3d: { resident: 0.1, peak: 0.2, off: 54, gpu: 18, arrayBuffers: 54, redrawBeside: 22, heldPerPoint: 44 },
    /** Depth blending of translucent 3D points: render targets per device pixel of the plot (fork: 19 MB at 800x600, 590 MB at 5120x2880). */
    oit: { perPixel: 40 },
    /**
     * Transient costs on top of what the panel holds.
     * - export: a full-resolution export draws the plot again off screen:
     *   Plotly's calc (large: 20 B/point, as typed arrays outside the heap
     *   like the panel's; regular calc, the hover index and per-point
     *   colours, 100 B/point), new GPU buffers, and float32 copies of the
     *   positions on their way to the GPU (16 B/point).
     *   Code-derived, provisional. Its canvas: 4 bytes per pixel, three
     *   copies (canvas, image, encoded file).
     * - recolour: the benchmark recoloured 175M points in large-plot mode
     *   without growing the heap (3.53 GB max); regular 80 B/point. Provisional.
     */
    export: {
        large: { heap: 0.2, off: 36, gpu: 19 },
        regular: { heap: 100, off: 20, gpu: 56 },
        pixelCopies: 3
    },
    recolour: { large: 2, regular: 80 },
    /**
     * Hover labels of a categorical column (a colour of many categories, or
     * a hover column): per point its label's reference and hover text, per
     * distinct label its string, plus while loading the reply's JSON blob.
     * Measured at 1M points (Chromium, heap after GC, hover on minus off):
     * 999,998 barcodes of 21.9 characters +114.1 MB, 65,000 labels of 8
     * characters +37.9 MB, which give 34 B per point and 59 B + 1 B per
     * character per label; the blob adds 3 B + 1 B per character per label.
     */
    hoverLabels: { perPoint: 34, perLabel: 62, perChar: 2 },
    /**
     * A cell table row (DataTables with deferRender): its data array and row object.
     * Measured (Chromium, JS heap after GC, table shown minus before, 100,000 rows, step 0a):
     * 388 B a row with 1 column, 460 B with 2, 652 B with 6, so about 330 B plus 54 B a
     * column. The guard does not know the column count, so it takes the six-column
     * figure (the default table is 6 or fewer columns). The peak while loading, read
     * with uncollected garbage, was 969, 1,143 and 1,960 B a row; the heap is
     * collected before it can run out, so the resident figure is the model. It
     * was 300 before: a table of six columns was 2.2 times what the guard thought.
     */
    tableRow: { heap: 650 },
    /** Numbers still to be measured (listed by the docs and the report). */
    provisional: [
        'large.off split from the client cache', 'regular resident (all colours)', 'regular categorical/none peak',
        'regular 3D factor (categorical, numeric)', 'normal plots above 1M: recolor, hover read and subset change not measured', 'large 3D (every number)', '3D depth-blending targets', 'export transient (both paths)', 'recolour transient (both paths)', 'table row peak'
    ]
};

// -- settings and limits -----------------------------------------------------

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v)) ? Number(v) : null));

/**
 * ui.memory from /api/v1/config, checked: unknown or malformed values fall
 * back to the defaults rather than disabling the guard.
 * @param {Object} [memory] - the server's ui.memory
 */
export function memorySettings(memory) {
    const m = memory && typeof memory === 'object' ? memory : {};
    // YAML 1.1 reads an unquoted `enforce: off` as false (and `on` as true)
    const e = m.enforce === false ? 'off' : m.enforce === true ? 'block' : String(m.enforce).toLowerCase();
    const enforce = ENFORCE.includes(e) ? e : DEFAULT_SETTINGS.enforce;
    const heapGb = num(m.heap_gb);
    const totalGb = num(m.total_gb);
    const margin = num(m.margin);
    // the server's RAM, which it reports only to a browser on its own computer
    const hostBytes = num(m.host_memory_bytes);
    const buffersGb = num(m.buffers_gb);
    return {
        enforce,
        heapGb: heapGb !== null && heapGb > 0 ? heapGb : null,
        totalGb: totalGb !== null && totalGb > 0 ? totalGb : null,
        buffersGb: buffersGb !== null && buffersGb > 0 ? buffersGb : null,
        hostBytes: hostBytes !== null && hostBytes > 0 ? hostBytes : null,
        margin: margin !== null && margin >= 0 && margin <= 5 ? margin : DEFAULT_SETTINGS.margin
    };
}

/**
 * The ceilings this browser gives, and where each came from.
 * @param {Object} env - { performance, navigator } (window's, or stubs)
 * @param {Object} settings - memorySettings()
 * @returns {{heap: {bytes: number, source: string}, total: {bytes: number|null, source: string},
 *            buffers: {bytes: number, source: string}, contexts: number, browserLimit: boolean}}
 *   heap.bytes is what may be FILLED (the crash point), not the nominal limit.
 *   settings.crashedBuffers (bytes, learnedFor()) lowers buffers to
 *   what a page held when this browser ended it.
 */
export function readLimits(env = {}, settings = DEFAULT_SETTINGS) {
    const perf = env.performance;
    const nav = env.navigator;
    const reported = perf && perf.memory && Number(perf.memory.jsHeapSizeLimit) > 0
        ? Number(perf.memory.jsHeapSizeLimit) : null;
    let heap;
    if (settings.heapGb) {
        heap = { bytes: settings.heapGb * GB * HEAP_USABLE_SHARE, source: `ui.memory.heap_gb (${settings.heapGb} GB)` };
    } else if (reported) {
        heap = { bytes: reported * HEAP_USABLE_SHARE, source: `this browser's JS heap limit (${formatGB(reported)})` };
    } else {
        heap = { bytes: FALLBACK_HEAP_GB * GB * HEAP_USABLE_SHARE, source: `Chrome's JS heap limit (${FALLBACK_HEAP_GB} GB); this browser reports none` };
    }
    let total;
    const device = nav && Number(nav.deviceMemory) > 0 ? Number(nav.deviceMemory) : null;
    if (settings.totalGb) {
        total = { bytes: settings.totalGb * GB, source: `ui.memory.total_gb (${settings.totalGb} GB)` };
    } else if (settings.hostBytes) {
        const reserve = Math.max(HOST_RESERVE_SHARE * settings.hostBytes, HOST_RESERVE_MIN_GB * GB);
        total = { bytes: Math.max(0, settings.hostBytes - reserve),
            source: `this computer's ${formatGB(settings.hostBytes)} less ${formatGB(reserve)} for the system and the browser` };
    } else {
        total = { bytes: REMOTE_TOTAL_GB * GB,
            source: `${REMOTE_TOTAL_GB} GB for a browser on another computer than the server (ui.memory.total_gb)` };
    }
    if (device !== null && device <= SMALL_DEVICE_GB && !settings.totalGb && device * GB / 2 < total.bytes) {
        total = { bytes: device * GB / 2, source: `half of this device's ${device} GB` };
    }
    let buffers;
    if (settings.buffersGb) {
        buffers = { bytes: settings.buffersGb * GB, source: `ui.memory.buffers_gb (${settings.buffersGb} GB)` };
    } else {
        const engine = browserEngine(nav);
        if (engine === 'webkit') {
            const ram = settings.hostBytes || (device !== null ? device * GB : null);
            const large = ram !== null && ram > WEBKIT_LARGE_RAM_GB * GB;
            const gb = large ? BUFFER_CEILING_GB.webkitLarge : BUFFER_CEILING_GB.webkitSmall;
            buffers = { bytes: gb * GB, source: `Safari's limit for a page (${gb} GB${large ? '' : ', or more on a computer with more than 16 GB'})` };
        } else {
            const gb = engine === 'v8' ? BUFFER_CEILING_GB.v8 : BUFFER_CEILING_GB.other;
            buffers = { bytes: gb * GB, source: engine === 'v8'
                ? `this browser's limit for a tab's buffers (${gb} GB)`
                : `Chrome's limit for a tab's buffers (${gb} GB); this browser's is not known` };
        }
    }
    const crashed = Number(settings.crashedBuffers);
    if (crashed > 0 && crashed < buffers.bytes) {
        buffers = { bytes: crashed, source: `the ${formatGB(crashed)} of buffers at which this browser ended a page` };
    }
    return { heap, total, buffers, contexts: MAX_WEBGL_CONTEXTS, browserLimit: !!reported && !settings.heapGb };
}

// -- cost models ---------------------------------------------------------------

/**
 * Colour kind of a Cell Plot's settings for the regular model: 'numeric'
 * (a gene, a numeric obs column, an embedding), 'categorical' or 'none'.
 * @param {Object} settings - panel settings
 * @param {Object} [structure] - the dataset structure (obs.columns_info)
 */
export function colourKind(settings, structure) {
    const c = settings && settings.color;
    if (!c || !c.type || c.type === 'none') return 'none';
    // a provider's series (utils/source-registry.js) says what it is
    const provider = getSource(c.type);
    if (provider) return provider.valueType === 'categorical' ? 'categorical' : 'numeric';
    if (c.type === 'obs') {
        const info = structure && structure.obs && structure.obs.columns_info && structure.obs.columns_info[c.key];
        if (info && /categor|bool|str|object/i.test(String(info.type))) return 'categorical';
    }
    return 'numeric';
}

/** Zero cost. */
export function zero() {
    return { heap: 0, off: 0, gpu: 0, contexts: 0 };
}

export function addCost(a, b, k = 1) {
    return { heap: a.heap + k * b.heap, off: a.off + k * b.off, gpu: a.gpu + k * b.gpu, contexts: a.contexts + k * b.contexts };
}

/**
 * Whether a redraw of a drawn plot REPLACES it rather than adding to it: a
 * large-plot-mode plot redrawn in large-plot mode (a recolour, a part step,
 * any change there redraws). Measured at 95.6M points: 1.94 GB on the heap
 * before, during (peak 1.96 GB) and after, so the old and the new plot never
 * coexist. The regular path is not measured that way and stays old + new.
 */
export function replacesInPlace(old, large) {
    return !!(old && old.large && large);
}

/**
 * What a draw adds on top of what is held, when `old` is what the panel holds
 * now (null for a new plot): the whole peak, or for a plot replaced in place
 * its growth beyond the old plot, with the margin on the NEW plot's peak:
 * check() multiplies the need by (1 + margin), so the need returned is
 * max(0, peak - old / (1 + margin)), and the check charges
 * max(0, (1 + margin) * peak - old). A same-size redraw is thus still
 * charged margin x its peak (a short spike while V8 frees the old arrays,
 * which a sampled peak can miss); a larger redraw (a subset step up) the
 * whole growth with the margin.
 */
export function drawNeed(peak, old, large, margin = DEFAULT_SETTINGS.margin) {
    if (!replacesInPlace(old, large)) return peak;
    const r = old.resident;
    const k = 1 + margin;
    return { heap: Math.max(0, peak.heap - r.heap / k), off: Math.max(0, peak.off - r.off / k),
        gpu: Math.max(0, peak.gpu - r.gpu / k), contexts: 0 };
}

/**
 * What a plot or table panel holds once drawn (`resident`) and needs while
 * it is drawn (`peak`, which includes the resident part).
 * @param {Object} p
 * @param {string} p.kind - 'cell-plot' | 'gene-plot' | 'cell-table' | 'gene-table' | other
 * @param {number} p.n - points (plots) or rows (tables)
 * @param {boolean} [p.large] - large-plot mode (Cell Plots above the threshold; a 3D one is the model's large3d)
 * @param {boolean} [p.translucent] - a 3D plot drawn with an opacity below 1 (depth blending)
 * @param {number} [p.pixels] - the plot's device pixels (its depth-blending targets cost `oit.perPixel` bytes each)
 * @param {string} [p.colour] - colourKind()
 * @param {boolean} [p.threeD]
 * @param {Object} [model]
 * @returns {{resident: Object, peak: Object}}
 */
export function panelCost({ kind, n, large = false, colour = 'numeric', threeD = false, translucent = false, pixels = 0 }, model = DEFAULT_MODEL) {
    const pts = Math.max(0, Number(n) || 0);
    const fixed = { heap: model.panelFixed.heap, off: model.panelFixed.off, gpu: 0, contexts: 0 };
    if (kind === 'cell-table' || kind === 'gene-table') {
        const c = addCost(fixed, { heap: model.tableRow.heap * pts, off: 0, gpu: 0, contexts: 0 });
        return { resident: c, peak: c };
    }
    if (kind !== 'cell-plot' && kind !== 'gene-plot') {
        return { resident: fixed, peak: fixed };
    }
    // the depth-blending render targets of translucent 3D points, by device pixel of the plot, whatever the point count
    const blend = threeD && translucent ? (model.oit ? model.oit.perPixel : 0) * Math.max(0, Number(pixels) || 0) : 0;
    if (large) {
        const L = threeD && model.large3d ? model.large3d : model.large;
        const base = { heap: 0, off: L.off * pts, gpu: L.gpu * pts + blend, contexts: CONTEXTS_PER_PLOT };
        return {
            resident: addCost(fixed, { ...base, heap: L.resident * pts }),
            peak: addCost(fixed, { ...base, heap: L.peak * pts })
        };
    }
    const R = model.regular;
    const c = R[colour] || R.numeric;
    const f = threeD ? (R.threeD[colour] ?? R.threeD.numeric) : 1;
    const base = { heap: 0, off: R.off * pts * f, gpu: R.gpu * pts * f + blend, contexts: CONTEXTS_PER_PLOT };
    return {
        resident: addCost(fixed, { ...base, heap: c.resident * pts * f }),
        peak: addCost(fixed, { ...base, heap: c.peak * pts * f })
    };
}

/**
 * ArrayBuffer bytes a plot panel holds once drawn (`resident`) and at the
 * peak of its draw (`peak`), against the tab's buffer ceiling
 * (readLimits().buffers): large-plot mode large.heldPerPoint and
 * large.arrayBuffers a point; a regular plot its memory outside the heap
 * (regular.off, an upper bound: not all of it is ArrayBuffers). Tables and
 * other panels hold rows on the JS heap: 0. The client cache's typed
 * arrays are buffers too; Ledger.buffers() adds them (at every cell of
 * 95.6M a drawn plot and the cache held 9.1 GB, 95 B a point, of which the
 * cache about 1 GB).
 * @param {{kind: string, n: number, large?: boolean, threeD?: boolean}} p
 * @returns {{resident: number, peak: number}}
 */
export function panelBuffers({ kind, n, large = false, threeD = false }, model = DEFAULT_MODEL) {
    const pts = Math.max(0, Number(n) || 0);
    if (kind !== 'cell-plot' && kind !== 'gene-plot') return { resident: 0, peak: 0 };
    // the peak is at least what the drawn plot then holds
    if (large) {
        const L = threeD && model.large3d ? model.large3d : model.large;
        return { resident: L.heldPerPoint * pts, peak: Math.max(L.arrayBuffers, L.heldPerPoint) * pts };
    }
    const off = model.regular.off * pts * (threeD ? Object.values(model.regular.threeD).reduce((a, b) => (b > a ? b : a), 1) : 1);
    return { resident: off, peak: off };
}

/**
 * The buffers a redraw of a drawn plot adds while it runs, when `old` (a
 * ledger entry, or null for a new plot) is what the panel holds: a large
 * plot redrawn large frees its old buffers step by step and needs
 * large.redrawBeside a point beside them, plus any growth (large-plot.js
 * probeOrRelease); any other draw its whole peak beside the old plot.
 */
export function bufferDrawNeed(p, old, model = DEFAULT_MODEL) {
    const c = panelBuffers(p, model);
    if (!replacesInPlace(old, !!p.large)) return c.peak;
    const held = old.buffers ? old.buffers.resident : panelBuffers(old, model).resident;
    const L = p.threeD && model.large3d ? model.large3d : model.large;
    return L.redrawBeside * Math.max(0, Number(p.n) || 0) + Math.max(0, c.resident - held);
}

/**
 * What a full-resolution image export needs while it runs, on top of what
 * the panel holds. Its cost is the points, not the pixels: a smaller or
 * lower-scale image needs nearly as much.
 * @param {Object} p - { n, large, width, height, scale }
 */
export function exportCost({ n, large = false, width = 1200, height = 800, scale = 1 }, model = DEFAULT_MODEL) {
    const pts = Math.max(0, Number(n) || 0);
    const e = large ? model.export.large : model.export.regular;
    const pixels = Math.max(1, width) * Math.max(1, height) * Math.max(1, scale) ** 2;
    return {
        heap: e.heap * pts + 4 * pixels,
        off: e.off * pts + 4 * pixels * model.export.pixelCopies,
        gpu: e.gpu * pts,
        contexts: CONTEXTS_PER_PLOT
    };
}

/** What an export "as shown" needs: the drawn canvases and one image, never the points. */
export function snapshotCost({ width = 1200, height = 800, ratio = 2 }, model = DEFAULT_MODEL) {
    const pixels = Math.max(1, width) * Math.max(1, height) * Math.max(1, ratio) ** 2;
    return { heap: 4 * pixels, off: 4 * pixels * model.export.pixelCopies, gpu: 0, contexts: 0 };
}

/**
 * What reading the hover labels of a categorical column needs: `labels`
 * distinct labels of `chars` characters on average, over `points` points.
 */
export function labelCost({ points, labels, chars }, model = DEFAULT_MODEL) {
    const m = model.hoverLabels;
    const n = Math.max(0, Number(labels) || 0);
    const heap = Math.max(0, Number(points) || 0) * m.perPoint + n * (m.perLabel + m.perChar * Math.max(0, Number(chars) || 0));
    return { heap, off: 0, gpu: 0, contexts: 0 };
}

/** The extra a recolour of a drawn plot needs while it runs. */
export function recolourCost({ n, large = false }, model = DEFAULT_MODEL) {
    const pts = Math.max(0, Number(n) || 0);
    return { heap: (large ? model.recolour.large : model.recolour.regular) * pts, off: 0, gpu: 0, contexts: 0 };
}

// -- the ledger ------------------------------------------------------------------

/**
 * What each open panel holds. A panel is RESERVED when its draw starts
 * (so panels drawn at the same time, a restored panel set or a subset
 * change, see each other) and COMMITTED when it is drawn; a closed panel
 * is removed. Totals add the app's own baseline and the client cache.
 */
export class Ledger {
    constructor(model = DEFAULT_MODEL) {
        this.model = model;
        this.entries = new Map();     // id -> {kind, n, large, colour, threeD, resident, peak, title}
        this.pending = new Map();     // id -> same, while drawing (the panel's latest draw)
        this._drawing = new Map();    // token -> entry, every draw not yet settled
        this._seq = 0;
        this.cacheBytes = 0;
        this.holdings = new Map();    // name -> {bytes, pinned, evict}: held outside the panels (a grouping's codes, CAT-4)
        this.observed = null;         // {bytes, at, source}: a measured total, when the browser gives one
        this._listeners = new Set();
    }

    onChange(fn) { this._listeners.add(fn); return () => this._listeners.delete(fn); }
    _changed() { for (const fn of this._listeners) { try { fn(this); } catch { /* a listener's problem */ } } }

    _entry(id, p) {
        const c = panelCost(p, this.model);
        return { id, kind: p.kind, n: p.n, large: !!p.large, normal: !!p.normal, colour: p.colour, threeD: !!p.threeD, translucent: !!p.translucent,
            pixels: Number(p.pixels) || 0, title: p.title || id,
            resident: c.resident, peak: c.peak, buffers: panelBuffers(p, this.model) };
    }

    /**
     * A draw of panel `id` starts; until commit or cancel it counts at its
     * peak. Returns the draw's token: a panel can start a second draw before
     * the first one ends (init and the dataset's arrival both draw), and
     * the first one's end must not settle the second one's reservation.
     */
    reserve(id, p) {
        const token = ++this._seq;
        const e = { ...this._entry(id, p), token };
        this.pending.set(id, e);
        this._drawing.set(token, e);
        this._changed();
        return token;
    }

    /**
     * The draw finished: the panel now holds its resident cost. With a
     * token, that draw's reservation; with `p`, that cost; else the
     * panel's current reservation.
     */
    commit(id, p = null, token = null) {
        const e = p ? this._entry(id, p) : (token ? this._drawing.get(token) : this.pending.get(id));
        if (token) this._drawing.delete(token);
        const cur = this.pending.get(id);
        if (cur && (!token || cur.token === token)) this.pending.delete(id);
        if (e) this.entries.set(id, e);
        this._changed();
    }

    /** The draw did not happen (aborted, refused, failed): what was held before stays. */
    cancel(id, token = null) {
        if (token) this._drawing.delete(token);
        const cur = this.pending.get(id);
        if (cur && (!token || cur.token === token)) {
            this.pending.delete(id);
            this._changed();
        }
    }

    /** The panel was closed or emptied. */
    remove(id) {
        const a = this.entries.delete(id);
        const b = this.pending.delete(id);
        for (const [t, e] of this._drawing) if (e.id === id) this._drawing.delete(t);
        if (a || b) this._changed();
    }

    setCacheBytes(bytes) {
        const b = Math.max(0, Number(bytes) || 0);
        if (b !== this.cacheBytes) { this.cacheBytes = b; this._changed(); }
    }

    /**
     * Bytes held outside the panels under a name (a grouping's codes, CAT-4), counted outside the heap and as
     * buffers. A PINNED holding stays until it is released; an unpinned one may be evicted (`evict`), and its
     * `evict` is then called, after it has left the ledger. Holding a name again replaces it.
     * @param {string} name
     * @param {number} bytes
     * @param {{pinned?: boolean, evict?: (() => void)|null}} [opts]
     */
    hold(name, bytes, { pinned = true, evict = null } = {}) {
        this.holdings.delete(name);
        this.holdings.set(name, { bytes: Math.max(0, Number(bytes) || 0), pinned: !!pinned, evict });
        this._changed();
    }

    /** Pin a holding (a consumer on screen holds it), or unpin it (only hidden ones do). */
    pin(name, pinned) {
        const h = this.holdings.get(name);
        if (!h || h.pinned === !!pinned) return;
        h.pinned = !!pinned;
        this._changed();
    }

    release(name) {
        if (this.holdings.delete(name)) this._changed();
    }

    /** Bytes of every holding, pinned or not. */
    heldBytes() {
        let b = 0;
        for (const h of this.holdings.values()) b += h.bytes;
        return b;
    }

    /** Bytes that evict() could free. */
    evictable() {
        let b = 0;
        for (const h of this.holdings.values()) if (!h.pinned) b += h.bytes;
        return b;
    }

    /**
     * Evict unpinned holdings, oldest first, until at least `bytes` are free (all of them by default); each owner is
     * told. Returns the bytes freed.
     */
    evict(bytes = Infinity) {
        let freed = 0;
        const gone = [];
        for (const [name, h] of [...this.holdings]) {
            if (freed >= bytes) break;
            if (h.pinned) continue;
            this.holdings.delete(name);
            freed += h.bytes;
            gone.push(h);
        }
        if (!gone.length) return 0;
        this._changed();
        for (const h of gone) {
            try { if (h.evict) h.evict(); } catch (error) { console.error('Ledger eviction:', error); }
        }
        return freed;
    }

    /** A measured total (bytes of the page, heap and ArrayBuffers), e.g. measureUserAgentSpecificMemory. */
    observe(bytes, source) {
        if (!(bytes > 0)) return;
        this.observed = { bytes: Number(bytes), at: Date.now(), source };
        this._changed();
    }

    get(id) { return this.entries.get(id) || null; }

    /** Panels holding memory now (committed, or reserved and drawing). */
    panels() {
        const out = new Map(this.entries);
        for (const [id, e] of this.pending) out.set(id, e);
        return [...out.values()];
    }

    /**
     * The total held, excluding `exclude` (ids whose cost the caller
     * accounts for itself). A drawing panel counts at its peak, plus what it
     * held before (the old plot stays until the new one replaces it).
     */
    totals({ exclude = [] } = {}) {
        const skip = new Set(exclude);
        let t = { heap: this.model.app.heap, off: this.model.app.off + this.cacheBytes + this.heldBytes(), gpu: 0, contexts: 0 };
        for (const [id, e] of this.entries) if (!skip.has(id)) t = addCost(t, e.resident);
        for (const [id, e] of this.pending) if (!skip.has(id)) t = addCost(t, e.peak);
        return t;
    }

    /**
     * ArrayBuffer bytes held (panelBuffers) and the client cache's, excluding
     * `exclude`: as totals(), a drawing panel at its peak beside what it held before.
     */
    buffers({ exclude = [] } = {}) {
        const skip = new Set(exclude);
        let b = this.cacheBytes + this.heldBytes();
        for (const [id, e] of this.entries) if (!skip.has(id)) b += e.buffers ? e.buffers.resident : 0;
        for (const [id, e] of this.pending) if (!skip.has(id)) b += e.buffers ? e.buffers.peak : 0;
        return b;
    }

    /** Cell Plots counted (committed or drawing), for "with N panels open". */
    plotCount() {
        return this.panels().filter(e => e.kind === 'cell-plot' || e.kind === 'gene-plot').length;
    }
}

// -- heavy draws, one at a time ------------------------------------------------------

/**
 * A draw that needs at least this share of a ceiling at its peak is HEAVY,
 * and so is every large-plot draw: heavy draws take turns (DrawTurns).
 */
export const HEAVY_SHARE = 0.05;
/** A turn held longer than this lets the next draw go (a stalled read must not hold every other panel). */
export const TURN_MAX_MS = 180000;

/**
 * Whether a draw of `peak` is heavy against `limits` (readLimits).
 * @param {Object} peak - {heap, off}: what the draw needs at its peak
 * @param {Object} limits
 * @param {boolean} [large] - large-plot mode
 */
export function isHeavyDraw(peak, limits, large = false) {
    if (large) return true;
    if (!peak || !limits) return false;
    if (peak.heap >= HEAVY_SHARE * limits.heap.bytes) return true;
    return limits.total.bytes !== null && peak.heap + peak.off >= HEAVY_SHARE * limits.total.bytes;
}

/**
 * Heavy draws, one at a time and in the order they asked. Panels drawn at
 * once (a restored panel set, a dataset switch, a subset change) were each
 * checked before any of them held its buffers: every check passed, the
 * allocation probe of each found the memory free, and together they ran the
 * tab out of memory (four 95.6M-cell plots: two drawn, two failed in
 * Float64Array.from, and a smaller browser loses the tab). Drawn in turn,
 * each check and probe sees what the plots before it hold, so the later
 * ones are refused before they start.
 */
export class DrawTurns {
    constructor({ now = () => Date.now(), maxMs = TURN_MAX_MS } = {}) {
        this._now = now;
        this._maxMs = maxMs;
        this._queue = [];      // waiting: {ticket, grant}
        this._holder = null;   // {ticket, since}
        this._seq = 0;
    }

    /** The ticket holding the turn, or null (an expired one counts as none). */
    holder() {
        if (this._holder && this._now() - this._holder.since > this._maxMs) this._holder = null;
        return this._holder ? this._holder.ticket : null;
    }

    /** Tickets waiting, in order. */
    waiting() { return this._queue.map(w => w.ticket); }

    /**
     * Wait for the turn. Resolves to a ticket; pass it to release() once the
     * draw is done (drawn, refused, failed or aborted).
     * @param {*} [label] - what the ticket is for (a panel id), kept on it
     * @param {AbortSignal|null} [signal] - a load that is abandoned while it waits leaves the queue and rejects
     *   with abortOf(signal); an aborted signal never queues. A ticket already granted is not touched by it: its
     *   holder releases it.
     */
    take(label = null, signal = null) {
        if (signal && signal.aborted) return Promise.reject(abortOf(signal));
        const ticket = { n: ++this._seq, label };
        return new Promise((resolve, reject) => {
            let onAbort = null;
            const entry = {
                ticket,
                grant: () => { if (onAbort) signal.removeEventListener('abort', onAbort); resolve(ticket); }
            };
            if (signal) {
                onAbort = () => {
                    const at = this._queue.indexOf(entry);
                    if (at < 0) return;           // granted already
                    this._queue.splice(at, 1);
                    reject(abortOf(signal));
                };
                signal.addEventListener('abort', onAbort, { once: true });
            }
            this._queue.push(entry);
            this._next();
        });
    }

    /** The draw holding `ticket` is done, or a waiting one is no longer wanted; the next one goes. */
    release(ticket) {
        if (!ticket) return;
        if (this._holder && this._holder.ticket === ticket) this._holder = null;
        else this._queue = this._queue.filter(w => w.ticket !== ticket);
        this._next();
    }

    _next() {
        if (this.holder() || !this._queue.length) {
            // an expired holder is noticed when the next draw asks; check again when it would expire
            if (this._holder && this._queue.length && !this._timer) {
                this._timer = setTimeout(() => { this._timer = null; this._next(); },
                    Math.max(0, this._maxMs - (this._now() - this._holder.since)) + 1);
                if (this._timer && typeof this._timer.unref === 'function') this._timer.unref();
            }
            return;
        }
        const w = this._queue.shift();
        this._holder = { ticket: w.ticket, since: this._now() };
        w.grant();
    }
}

// -- the check ---------------------------------------------------------------------

/**
 * Free memory against each ceiling, after `held`.
 * @returns {{heap: number, total: number|null, contexts: number}}
 */
export function headroom(held, limits) {
    return {
        heap: limits.heap.bytes - held.heap,
        total: limits.total.bytes === null ? null : limits.total.bytes - (held.heap + held.off),
        contexts: limits.contexts - held.contexts
    };
}

/**
 * Whether an action that needs `need` (on top of `held`) fits, and the
 * sentence that says why not.
 * @param {Object} need - {heap, off, gpu, contexts}: what the action adds at its peak
 * @param {Object} held - Ledger.totals() for everything else
 * @param {Object} limits - readLimits()
 * @param {Object} settings - memorySettings()
 * @param {Object} [opts]
 * @param {number} [opts.observed] - a measured total of held memory (bytes); the larger of it and the estimate counts
 * @param {number} [opts.panels] - plot panels open (for the sentence)
 * @param {{need: number, held: number}} [opts.buffers] - ArrayBuffer bytes the
 *   action adds at its peak and those held, against limits.buffers (all plots together)
 * @returns {{verdict: 'ok'|'warn'|'block', fits: boolean, risky: boolean, binding: string|null,
 *            needBytes: number, freeBytes: number, limitBytes: number, measured: boolean, why: string,
 *            hopeless: boolean, doomed: boolean}}
 *   hopeless: the need (with the margin) exceeds a ceiling itself, so closing panels cannot help; doomed: the estimate without the margin does, too (drawing it anyway cannot work)
 */
export function check(need, held, limits, settings = DEFAULT_SETTINGS, opts = {}) {
    const k = 1 + settings.margin;
    let held2 = held;
    const measured = opts.observed > 0 && opts.observed > held.heap + held.off;
    if (measured) {
        // the measured total says more is held than the ledger knows: the
        // difference is charged to the heap, the binding ceiling
        held2 = { ...held, heap: held.heap + (opts.observed - (held.heap + held.off)) };
    }
    const free = headroom(held2, limits);
    const checks = [];
    checks.push({ name: 'heap', need: need.heap * k, free: free.heap, limit: limits.heap.bytes });
    if (free.total !== null) checks.push({ name: 'total', need: (need.heap + need.off) * k, free: free.total, limit: limits.total.bytes });
    const buf = opts.buffers && limits.buffers ? opts.buffers : null;
    if (buf) checks.push({ name: 'buffers', need: buf.need * k, free: limits.buffers.bytes - buf.held, limit: limits.buffers.bytes });
    let binding = null;
    for (const c of checks) {
        if (c.need > c.free && (!binding || c.need - c.free > binding.need - binding.free)) binding = c;
    }
    // against the whole ceiling, as if nothing else were held: a need above it cannot be helped by closing panels
    let empty = null;
    for (const c of checks) {
        if (c.need > c.limit && (!empty || c.need - c.limit > empty.need - empty.limit)) empty = c;
    }
    const doomed = !!empty && empty.need / k > empty.limit;
    const contextsShort = need.contexts > 0 && need.contexts > free.contexts;
    const fits = !binding && !contextsShort;
    const main = checks[0];
    const shown = binding || main;
    const risky = fits && ((held2.heap + need.heap * k) > RISKY_SHARE * limits.heap.bytes
        || (!!buf && buf.held + buf.need * k > RISKY_SHARE * limits.buffers.bytes));
    let why = '';
    if (binding) {
        const word = binding.name === 'heap' ? 'JS memory' : binding.name === 'buffers' ? 'buffers' : 'memory';
        why = `needs ~${formatGB(binding.need)} of browser ${word}; ${formatGB(Math.max(0, binding.free))} free`
            + (opts.panels ? ` with ${opts.panels} plot${opts.panels === 1 ? '' : 's'} open` : '')
            + ` (of ${formatGB(binding.limit)}${measured ? ', measured' : ', estimated'})`;
    } else if (contextsShort) {
        why = `the browser keeps at most ${limits.contexts} WebGL canvases; ${limits.contexts - free.contexts} are in use`
            + ' and the oldest plot would go blank';
    }
    const verdict = fits || settings.enforce === 'off' ? 'ok' : settings.enforce === 'warn' ? 'warn' : 'block';
    return {
        verdict, fits, risky, binding: binding ? binding.name : (contextsShort ? 'contexts' : null),
        needBytes: shown.need, freeBytes: Math.max(0, shown.free), limitBytes: shown.limit, measured, why,
        hopeless: !!empty, doomed, emptyName: empty ? empty.name : null,
        emptyNeedBytes: empty ? empty.need : 0, emptyLimitBytes: empty ? empty.limit : 0,
        // the buffers held once the action has its peak, without the margin (the crash marker keeps it)
        buffersPeakBytes: buf ? buf.held + buf.need : 0
    };
}

/**
 * The ceiling a refusal names, in two or three words (the panel's headline,
 * a create tile's note): 'heap' the JS heap, 'total' the RAM budget,
 * 'buffers' and 'alloc' (the allocation probe) the tab's ArrayBuffers,
 * 'contexts' the page's WebGL canvases.
 */
export function bindingLabel(binding) {
    switch (binding) {
        case 'heap': return 'JS memory';
        case 'buffers': case 'alloc': return 'browser buffers';
        case 'contexts': return 'WebGL canvases';
        default: return 'browser memory';
    }
}

/** "Not drawn: not enough JS memory", "Not drawn: too many WebGL canvases". */
export function refusalHeadline(binding, verb = 'Not drawn') {
    return binding === 'contexts' ? `${verb}: too many WebGL canvases` : `${verb}: not enough ${bindingLabel(binding)}`;
}

/**
 * The largest n in [lo, hi] for which `fits(n)` holds, assuming it is
 * monotone (more points never cost less); `lo - 1` when none does.
 */
export function largestFitting(fits, lo, hi) {
    let a = Math.max(0, Math.floor(lo)), b = Math.floor(hi);
    if (b < a) return a - 1;
    if (fits(b)) return b;
    if (!fits(a)) return a - 1;
    while (b - a > 1) {
        const mid = Math.floor((a + b) / 2);
        if (fits(mid)) a = mid; else b = mid;
    }
    return a;
}

/**
 * What changing the subset to `n` cells costs: every open Cell Plot and
 * cell table is redrawn at once (notifyEach), each plot keeping its old
 * points until the new ones replace them. Gene panels do not change.
 * @param {number} n - cells after the change
 * @param {Array} panels - Ledger.panels() (or {kind, n, large, colour, threeD} for open panels)
 * @param {number} threshold - large-plot mode above this many points
 * @returns {{peak: Object, after: Object, changed: number}} peak and after
 *   include the unchanged panels; the caller adds app and cache (Ledger.totals of nothing)
 */
export function predictSubsetChange(n, panels, threshold, model = DEFAULT_MODEL, canLarge = () => true,
    margin = DEFAULT_SETTINGS.margin) {
    let peak = zero(), after = zero(), changed = 0;
    for (const p of panels) {
        const old = p.resident || panelCost(p, model).resident;
        if (p.kind === 'cell-plot' || p.kind === 'cell-table') {
            const large = p.kind === 'cell-plot' && n > threshold && canLarge(p);
            const c = panelCost({ ...p, n, large }, model);
            // a large plot redrawn large replaces itself; anything else keeps
            // its old points until the new ones are drawn
            peak = addCost(peak, replacesInPlace(p, large) ? addCost(old, drawNeed(c.peak, p, large, margin)) : addCost(old, c.peak));
            after = addCost(after, c.resident);
            changed++;
        } else {
            peak = addCost(peak, old);
            after = addCost(after, old);
        }
    }
    return { peak, after, changed };
}

/**
 * The ArrayBuffers of a subset change to `n` cells, all plots together:
 * regular redraws run at once (each beside its old plot); large ones take
 * turns (DrawTurns), so while one draws, the plots before it hold their new
 * buffers and the plots after it their old ones.
 * @param {number} n - cells after the change
 * @param {Array} panels - Ledger.panels()
 * @param {number} threshold - large-plot mode above this many points
 * @returns {{peak: number, after: number, before: number}} bytes
 */
export function predictSubsetBuffers(n, panels, threshold, model = DEFAULT_MODEL, canLarge = () => true) {
    const held = (p) => (p.buffers ? p.buffers.resident : panelBuffers(p, model).resident);
    const before = panels.reduce((a, p) => a + held(p), 0);
    let cur = before, regular = 0;
    const turns = [];
    for (const p of panels) {
        if (p.kind !== 'cell-plot') continue;
        const large = n > threshold && canLarge(p);
        const next = { ...p, n, large };
        const c = panelBuffers(next, model);
        if (large) {
            turns.push({ old: held(p), during: bufferDrawNeed(next, p, model), after: c.resident });
        } else {
            regular += c.peak;
            cur += c.resident - held(p);
        }
    }
    let peak = before + regular;
    for (const t of turns) {
        peak = Math.max(peak, cur + t.during);
        cur += t.after - t.old;
    }
    return { peak: Math.max(peak, cur), after: cur, before };
}

// -- words -----------------------------------------------------------------------

/** What the guard advises when an action needs more memory than the browser has. */
export const MEMORY_ADVICE = 'Close a plot, or show fewer cells (a smaller subset).';

/**
 * The one line of numbers a refused panel shows, from check()'s `why`:
 * "Needs ~7 MB; 4 MB free with 3 plots open." The ceiling and whether it
 * was measured are left to the tooltip, and the advice to the panel's
 * action buttons. A JS-heap refusal keeps "of JS memory": that ceiling is
 * not the computer's memory.
 */
export function shortWhy(why) {
    const s = String(why || 'not enough browser memory')
        .replace(/ of browser JS memory/, ' of JS memory')
        .replace(/ of browser memory/, '')
        .replace(/ \(of [^)]*\)\s*$/, '')
        .replace(/\.$/, '');
    return `${s.charAt(0).toUpperCase()}${s.slice(1)}.`;
}

/**
 * The line of a refusal that no closing of panels can help (check()'s `hopeless`):
 * "95.6M rows need ~34 GB; this browser gives a page at most 4.0 GB of JS memory."
 * @param {Object} result - from check()
 * @param {string} count - the size, as it is said ("95.6M rows")
 */
export function emptyPageWhy(result, count) {
    const word = result.emptyName === 'total' ? 'memory' : result.emptyName === 'buffers' ? 'buffers' : 'JS memory';
    return `${count} need ~${formatGB(result.emptyNeedBytes)}; this browser gives a page at most ${formatGB(result.emptyLimitBytes)} of ${word}.`;
}

/** The number `n` rounded down to three significant digits (a size to offer: it fits when n does). */
export function roundDownNice(n) {
    const v = Math.max(0, Math.floor(Number(n) || 0));
    if (v < 1000) return v;
    const step = 10 ** (String(v).length - 3);
    return Math.floor(v / step) * step;
}

/** What "Draw anyway" risks, said beside it. */
export const DRAW_ANYWAY_RISK = 'Draw anyway may run the tab out of memory; the browser then closes it, with every panel.';

/** The same, after a read or a draw already ran out: the action is worth trying again. */
export const OUT_OF_MEMORY_ADVICE = 'Close a plot, or show fewer cells (a smaller subset), and try again.';

// What the engines throw when an allocation does not fit: V8 (Chrome, Edge,
// the desktop app), SpiderMonkey (Firefox) and JavaScriptCore (Safari).
const OUT_OF_MEMORY_MESSAGES = [
    /array buffer allocation failed/i,           // V8: new ArrayBuffer / typed array
    /invalid (typed )?array length/i,            // V8: new Array(n), new Float32Array(n) too large
    /\bout of memory\b/i,                        // SpiderMonkey "out of memory", JSC "Out of memory"
    /allocation size overflow/i,                 // SpiderMonkey
    /array size is not a small enough positive integer/i,   // JSC
    /cannot allocate/i,
    /failed to allocate/i
];

/**
 * Did `error` (an Error, or its message) come from the browser running out of
 * memory? Only the messages engines use for a failed allocation count: a
 * RangeError of another kind (a bad argument) is not one.
 */
export function isOutOfMemory(error) {
    if (!error) return false;
    const message = typeof error === 'string' ? error : String(error.message || '');
    if (typeof error === 'object' && error.name === 'InternalError' && /memory/i.test(message)) return true;
    return OUT_OF_MEMORY_MESSAGES.some(re => re.test(message));
}

// What fetch() rejects with when the request never got an answer: WebKit
// (Safari) "Load failed", Chrome "Failed to fetch", Firefox "NetworkError when
// attempting to fetch resource.". None says why. A server that answered, even
// with an error, sets a status on our error (data-manager.js), so it is not one.
const NETWORK_FAILURE_MESSAGES = [
    /^load failed$/i,
    /^failed to fetch$/i,
    /^networkerror when attempting to fetch resource/i,
    /^network request failed$/i,
    /^the network connection was lost\.?$/i
];

/**
 * Did `error` come from a request that got no answer (see above)? A large
 * plot's point buffers are the likeliest cause: the browser ends or refuses
 * a request when it has no memory left to receive the body.
 */
export function isNetworkFailure(error) {
    if (!error || typeof error !== 'object' || error.status || error.data) return false;
    if (error.name === 'AbortError') return false;
    return error.name === 'TypeError' && NETWORK_FAILURE_MESSAGES.some(re => re.test(String(error.message || '').trim()));
}

/**
 * The words for a large plot whose data request got no answer.
 * @param {number} points - cells of the plot
 * @param {number} others - other plots open
 * @returns {{headline: string, lines: string[]}}
 */
export function loadFailureText(points, others = 0) {
    const n = Number(points) || 0;
    const count = n >= 1e6 ? `${(n / 1e6) >= 100 ? Math.round(n / 1e6) : (n / 1e6).toFixed(1).replace(/\.0$/, '')} million` : n.toLocaleString('en-US');
    const open = others > 0 ? ` with ${others} other plot${others === 1 ? '' : 's'} open` : '';
    return {
        headline: `Could not load the ${count} points for this plot`,
        lines: [`The browser probably ran out of memory${open}, or lost the connection to the server.`,
            'Close other plots, or plot a subset of cells, then try again.']
    };
}

/** "0.8 GB", "120 MB": rounded, so it does not look more precise than it is. */
export function formatGB(bytes) {
    const b = Math.max(0, Number(bytes) || 0);
    if (b >= GB) {
        const g = b / GB;
        return `${g >= 10 ? Math.round(g) : g.toFixed(1)} GB`;
    }
    const m = b / MB;
    return `${m >= 100 ? Math.round(m / 10) * 10 : Math.max(1, Math.round(m))} MB`;
}

/** The one-line headroom statement (subset dialog footer, status strip popovers). */
export function headroomLine(held, limits, { panels = 0, measured = false } = {}) {
    const free = headroom(held, limits);
    const parts = [`Browser memory: ${formatGB(Math.max(0, free.heap))} of ${formatGB(limits.heap.bytes)} JS memory free`];
    if (free.total !== null) parts.push(`${formatGB(Math.max(0, free.total))} of ${formatGB(limits.total.bytes)} in total`);
    return `${parts.join(', ')} with ${panels} plot${panels === 1 ? '' : 's'} open (${measured ? 'measured' : 'estimated'})`;
}

// -- crash marker ------------------------------------------------------------------

export const CRASH_KEY = 'annzarro_memory_pending';

/**
 * Before an action that comes close to the ceiling: note it, so that if
 * the tab dies the next load knows which panel did it. `storage` is
 * localStorage (or a stub); failures to write are ignored.
 */
export function markPending(storage, action) {
    try {
        storage.setItem(CRASH_KEY, JSON.stringify({ ...action, at: Date.now() }));
    } catch { /* private window, quota: no marker */ }
}

export function clearPending(storage) {
    try { storage.removeItem(CRASH_KEY); } catch { /* nothing to clear */ }
}

/**
 * What this browser learned from a tab that ended during a marked action
 * (a crash), kept in localStorage under LEARNED_MARGIN_KEY as
 * {v: 2, margin, buffers, n, at}:
 * - margin: extra margin, 0.25 a crash, at most MAX_LEARNED_MARGIN;
 * - buffers: the ArrayBuffers the page held at its peak (the marker's), a
 *   lower buffer ceiling, never below MIN_LEARNED_BUFFERS;
 * - n: the points of the smallest action that crashed.
 * It is SCOPED: it applies to actions of at least LEARNED_SCOPE x n points
 * (a 100,000-cell plot is not held to what a 95.6M-cell one taught). It is
 * FORGOTTEN after LEARNED_DAYS, when an action of n points or more succeeds,
 * with "Reset" (forgetLearned) and with everything the site stored. A value
 * of the unscoped form before it (a bare number) is dropped: it held every
 * plot to the margin of the largest crash, however small the plot.
 */
export const LEARNED_MARGIN_KEY = 'annzarro_memory_margin';
export const MAX_LEARNED_MARGIN = 1;
export const LEARNED_SCOPE = 0.5;
export const LEARNED_DAYS = 7;
/** A learned buffer ceiling is never below this (bytes): one odd crash must not refuse every large plot. */
export const MIN_LEARNED_BUFFERS = 2 * GB;

/** The learned entry, or null (none, expired, unreadable or of the old unscoped form, which is removed). */
export function readLearned(storage, now = Date.now()) {
    let raw;
    try { raw = storage.getItem(LEARNED_MARGIN_KEY); } catch { return null; }
    if (raw === null || raw === undefined) return null;
    let e;
    try { e = JSON.parse(raw); } catch { e = null; }
    const ok = e && typeof e === 'object' && e.v === 2 && Number(e.margin) > 0 && Number(e.n) > 0
        && now - Number(e.at) < LEARNED_DAYS * 24 * 3600 * 1000;
    if (!ok) { forgetLearned(storage); return null; }
    return { margin: Math.min(MAX_LEARNED_MARGIN, Number(e.margin)),
        buffers: Number(e.buffers) > 0 ? Math.max(MIN_LEARNED_BUFFERS, Number(e.buffers)) : null,
        n: Number(e.n), at: Number(e.at) };
}

/**
 * What the learned entry asks of an action of `n` points: {margin, buffers}
 * (0 and null outside its scope, or without an entry). `n` unknown (null):
 * not applied.
 */
export function learnedFor(entry, n) {
    if (!entry || !(Number(n) >= LEARNED_SCOPE * entry.n)) return { margin: 0, buffers: null };
    return { margin: entry.margin, buffers: entry.buffers };
}

/** The page died during `crashed` (takeCrashed's marker): learn from it. Returns the entry. */
export function learnFromCrash(storage, crashed = {}, now = Date.now()) {
    const seen = readLearned(storage, now);
    const n = Number(crashed.n) > 0 ? Number(crashed.n) : (seen ? seen.n : 1);
    const b = Number(crashed.buffers) > 0 ? Number(crashed.buffers) : null;
    const entry = {
        v: 2,
        margin: Math.min(MAX_LEARNED_MARGIN, (seen ? seen.margin : 0) + 0.25),
        buffers: seen && seen.buffers && b ? Math.min(seen.buffers, b) : (b || (seen ? seen.buffers : null)),
        n: seen ? Math.min(seen.n, n) : n,
        at: now
    };
    if (entry.buffers) entry.buffers = Math.round(Math.max(MIN_LEARNED_BUFFERS, entry.buffers));
    try { storage.setItem(LEARNED_MARGIN_KEY, JSON.stringify(entry)); } catch { /* not kept */ }
    return readLearned(storage, now);
}

/**
 * What this browser drew or failed to draw when the user tried a size nobody had tested (design-next/large-3d-083-amendment-1.md 4),
 * kept under TRIED_KEY as {v: 1, '2d': {ok, ended}, '3d': {ok, ended}}, each entry {n, at} or null. Nothing is sent anywhere. `ok` is
 * the largest Cell Plot of those dimensions this browser drew; `ended` the smallest the tab ended on while it was tried. Invariant on
 * every write: ok.n < ended.n (a success at or above ended.n deletes `ended`, an end at or below ok.n deletes `ok`). An entry is
 * ignored after TRIED_DAYS; Reset the margin removes the key.
 */
export const TRIED_KEY = 'annzarro_memory_tried';
export const TRIED_DAYS = 30;
/** A tried draw keeps its crash marker until this long after its first full frame (a tab that dies in the first frames still counts). */
export const TRIED_SETTLE_MS = 10000;

const _noTried = () => ({ v: 1, '2d': { ok: null, ended: null }, '3d': { ok: null, ended: null } });

/** The tried record, entries older than TRIED_DAYS dropped; never null. */
export function readTried(storage, now = Date.now()) {
    const out = _noTried();
    const e = (() => { try { return JSON.parse(storage.getItem(TRIED_KEY)); } catch { return null; } })();
    if (!e || typeof e !== 'object' || e.v !== 1) return out;
    for (const dim of ['2d', '3d']) {
        for (const k of ['ok', 'ended']) {
            const v = e[dim] && e[dim][k];
            if (v && Number(v.n) > 0 && now - Number(v.at) < TRIED_DAYS * 24 * 3600 * 1000) out[dim][k] = { n: Number(v.n), at: Number(v.at) };
        }
    }
    return out;
}

/**
 * Note a tried size: `ok` (a large Cell Plot of n cells was drawn) keeps only a new maximum; not `ok` (the tab ended on it, or its
 * context was lost) keeps the smallest. Returns the record.
 */
export function recordTried(storage, { n, threeD = false, ok }, now = Date.now()) {
    const rec = readTried(storage, now);
    const dim = threeD ? '3d' : '2d';
    const size = Number(n);
    if (!(size > 0)) return rec;
    const d = rec[dim];
    if (ok) {
        if (!d.ok || size > d.ok.n) d.ok = { n: size, at: now };
        if (d.ended && d.ok.n >= d.ended.n) d.ended = null;
    } else {
        if (!d.ended || size < d.ended.n) d.ended = { n: size, at: now };
        if (d.ok && d.ok.n >= d.ended.n) d.ok = null;
    }
    try { storage.setItem(TRIED_KEY, JSON.stringify(rec)); } catch { /* not kept */ }
    return rec;
}

/** Forget every tried size (Reset the margin). */
export function forgetTried(storage) {
    try { storage.removeItem(TRIED_KEY); } catch { /* nothing kept */ }
}

/** Forget what was learned (Reset, or an action as large as the crash succeeded). */
export function forgetLearned(storage) {
    try { storage.removeItem(LEARNED_MARGIN_KEY); } catch { /* nothing kept */ }
}

/** An action of `n` points succeeded: an entry it covers (n at least the crash's) is forgotten. True when it was. */
export function learnedSucceeded(storage, n, now = Date.now()) {
    const e = readLearned(storage, now);
    if (!e || !(Number(n) >= e.n)) return false;
    forgetLearned(storage);
    return true;
}

/**
 * The action the previous page was running when it died, or null; reading
 * it clears it. Markers older than a day are ignored (a stale tab).
 */
export function takeCrashed(storage, now = Date.now()) {
    let raw;
    try { raw = storage.getItem(CRASH_KEY); } catch { return null; }
    clearPending(storage);
    if (!raw) return null;
    try {
        const a = JSON.parse(raw);
        return a && typeof a === 'object' && now - Number(a.at) < 24 * 3600 * 1000 ? a : null;
    } catch {
        return null;
    }
}
