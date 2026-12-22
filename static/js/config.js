/**
 * Configuration module for AnnZarro
 */
import { DEFAULT_FONT } from './utils/fonts.js';
import { appUrl } from './utils/app-url.js';
import { PLOT_PALETTES } from './utils/plot-theme.js';
// the panel registry: the server declares panel.<type>.enabled for each entry (policy.js)
import panelTypes from './panels/panel-types.json' with { type: 'json' };

/**
 * The ui.* settings in /api/v1/config, nested (ui: {defaults, cache,
 * autosave, enabled_panel_types}, what the server sends) or flat (ui_max_cells,
 * ui_autosave_enabled, ... from older servers). Nested wins. Unset values are
 * null; booleans stay booleans, so false is a setting, not "unset".
 * @param {Object} server - the parsed /api/v1/config response
 * @returns {Object}
 */
export function readUiSettings(server) {
    const cfg = server || {};
    const ui = cfg.ui && typeof cfg.ui === 'object' ? cfg.ui : {};
    const d = ui.defaults || {}, c = ui.cache || {}, a = ui.autosave || {};
    const pick = (nested, flat) => (nested !== undefined && nested !== null ? nested
        : (cfg[flat] !== undefined && cfg[flat] !== null ? cfg[flat] : null));
    return {
        maxCells: pick(d.max_cells, 'ui_max_cells'),
        maxGenes: pick(d.max_genes, 'ui_max_genes'),
        pointSize: pick(d.point_size, 'ui_point_size'),
        pointOpacity: pick(d.point_opacity, 'ui_point_opacity'),
        colorScale: pick(d.color_scale, 'ui_color_scale'),
        taxonomyId: pick(d.taxonomy_id, 'ui_taxonomy_id'),
        largePlotPoints: pick(d.large_plot_points, 'ui_large_plot_points'),
        threeDMaxPoints: pick(d.three_d_max_points, 'ui_three_d_max_points'),
        normalPlotMaxPoints: pick(d.normal_plot_max_points, 'ui_normal_plot_max_points'),
        confirmLinks: pick(d.confirm_links, 'ui_confirm_links'),
        layoutMotion: pick(d.layout_motion, 'ui_layout_motion'),
        namesOnDemandAbove: pick(d.names_on_demand_above, 'ui_names_on_demand_above'),
        prefetchNextPart: pick(d.prefetch_next_part, 'ui_prefetch_next_part'),
        enabledPanelTypes: pick(ui.enabled_panel_types, 'enabled_panel_types'),
        cacheMaxEntries: pick(c.max_entries, 'ui_cache_max_entries'),
        cacheMaxSizeMb: pick(c.max_size_mb, 'ui_cache_max_size_mb'),
        autosaveEnabled: pick(a.enabled, 'ui_autosave_enabled'),
        autosaveIntervalMs: pick(a.interval_ms, 'ui_autosave_interval_ms'),
        autosaveStorageKey: pick(a.storage_key, 'ui_autosave_storage_key'),
        autosaveSessionName: pick(a.session_name, 'ui_autosave_session_name'),
        autosaveShowInList: pick(a.show_in_list, 'ui_autosave_show_in_list'),
        autosaveAutoRestore: pick(a.auto_restore, 'ui_autosave_auto_restore'),
        // the browser memory guard's settings, as sent (utils/memory-guard.js memorySettings checks them)
        memory: ui.memory && typeof ui.memory === 'object' ? ui.memory : null
    };
}
/**
 * The integrations.* settings in /api/v1/config, for the Gene Set Analysis
 * panel's external services:
 *   external_requests  ask | on | off | none: whether the panel may send gene ids to
 *                      services, asking first (ask, the default), without
 *                      asking, or never (none: and no Links either). YAML reads a bare off/on as a
 *                      boolean, so false and true mean off and on; anything
 *                      else unknown means ask.
 *   gene_set.services  adapter ids or service names allowed (null: all)
 *   gene_set.timeout_ms  per request attempt
 *   string_db          base_url and version of the STRING API
 * @param {Object} server - the parsed /api/v1/config response
 * @returns {{externalRequests: 'ask'|'on'|'off'|'none', services: string[]|null, timeoutMs: number,
 *   stringDb: {baseUrl: string|null, version: string|null}}}
 */
export function readIntegrations(server) {
    const cfg = server && server.integrations && typeof server.integrations === 'object' ? server.integrations : {};
    let ext = cfg.external_requests;
    if (ext === false) ext = 'off';
    else if (ext === true) ext = 'on';
    ext = typeof ext === 'string' ? ext.trim().toLowerCase() : 'ask';
    if (!['ask', 'on', 'off', 'none'].includes(ext)) ext = 'ask';
    const gs = cfg.gene_set && typeof cfg.gene_set === 'object' ? cfg.gene_set : {};
    const services = Array.isArray(gs.services) ? gs.services.filter(x => typeof x === 'string') : null;
    const t = Number(gs.timeout_ms);
    const sdb = cfg.string_db && typeof cfg.string_db === 'object' ? cfg.string_db : {};
    return {
        externalRequests: ext,
        services,
        timeoutMs: Number.isFinite(t) && t > 0 ? t : 20000,
        stringDb: {
            baseUrl: typeof sdb.base_url === 'string' && sdb.base_url.startsWith('https://') ? sdb.base_url : null,
            version: sdb.version !== undefined && sdb.version !== null ? String(sdb.version) : null
        }
    };
}

const Config = (function() {
    // API endpoints, under the path the app is mounted at (see utils/app-url.js)
    const API_BASE = appUrl('/api/v1');
    
    const API = {
        CONFIG: `${API_BASE}/config`,
        DATASETS: `${API_BASE}/datasets`,
        DATASET_FOLDER: `${API_BASE}/datasets/folder`,
        DATASET_SEARCH: `${API_BASE}/datasets/search`,
        DATASET_TEXT_SEARCH: `${API_BASE}/datasets/text-search`,
        DATASET_LOOKUP: `${API_BASE}/datasets/lookup`,
        DATASET_DETAILS: `${API_BASE}/datasets/details`,
        DATASET_ABOUT: `${API_BASE}/datasets/info`,
        DATASET_INFO: `${API_BASE}/data/info`,
        DATASET_STRUCTURE: `${API_BASE}/data/dataset_structure`,
        FINGERPRINT: `${API_BASE}/data/fingerprint`,
        CELLS: `${API_BASE}/data/cells`,
        GENES: `${API_BASE}/data/genes`,
        NAMES: `${API_BASE}/data/names`,
        SUBSET: `${API_BASE}/data/subset`,
        SUBSET_LOCATE: `${API_BASE}/data/subset/locate`,
        OBS: `${API_BASE}/data/obs`,
        VAR: `${API_BASE}/data/var`,
        OBSM: `${API_BASE}/data/obsm`,
        VARM: `${API_BASE}/data/varm`,
        OBSP: `${API_BASE}/data/obsp`,
        VARP: `${API_BASE}/data/varp`,
        LAYER: `${API_BASE}/data/layer`,
        X: `${API_BASE}/data/X`,
        GENE_SCORE: `${API_BASE}/data/gene_score`,
        CELL_GROUPS: `${API_BASE}/data/cell_groups`,   // E6a: POST /api/v1/data/cell_groups (SHR-29)
        MATRIX_KIND: `${API_BASE}/data/matrix_kind`,
        BY_PATH: `${API_BASE}/data/by_path`,
        UNS: `${API_BASE}/data/uns`,
        CACHE_RESET: `${API_BASE}/cache/reset`,
        DATA_REFRESH: `${API_BASE}/data/refresh`,
        SESSIONS_LIST: `${API_BASE}/sessions/list`,
        SESSIONS_SAVE: `${API_BASE}/sessions/save`,
        SESSIONS_LOAD: `${API_BASE}/sessions/load`,
        SESSIONS_DELETE: `${API_BASE}/sessions/delete`,
        SESSIONS_EXPORT: `${API_BASE}/sessions/export`,
        SESSIONS_IMPORT: `${API_BASE}/sessions/import`,
        DATASET_PANEL_SETS: `${API_BASE}/dataset/panel-sets`,
        DATASET_PANEL_SETS_LOAD: `${API_BASE}/dataset/panel-sets/load`,
        DATASET_PANEL_SETS_WRITE_CHECK: `${API_BASE}/dataset/panel-sets/write-check`,
        DATASET_PANEL_SETS_SAVE: `${API_BASE}/dataset/panel-sets/save`,
        DATASET_PANEL_SETS_DELETE: `${API_BASE}/dataset/panel-sets/delete`,
        DATASET_PANEL_SETS_DEFAULT: `${API_BASE}/dataset/panel-sets/default`,
        AUTH_ME: `${API_BASE}/auth/me`
    };
    
    // Panel types definition: panels/panel-types.json. PANEL_TYPES is what a user can open: the chooser and the
    // icons read it. A type with "released": false is registered (a link that names it keeps its settings) but
    // not offered; a "reserved" id is only kept free, and a link that names it is skipped without an error.
    const PANEL_TYPES = panelTypes.filter(entry => !entry.reserved && entry.released !== false);
    /** The registry entry of a panel type, released or not (its label and icon); undefined for a reserved or unknown id. */
    const panelTypeInfo = (type) => panelTypes.find(entry => entry.type === type && !entry.reserved);
    const isReservedPanelType = (type) => panelTypes.some(entry => entry.type === type && entry.reserved === true);
    
    // Configure Plotly.js defaults if available
    if (typeof Plotly !== 'undefined') {
        // Apply the willReadFrequently attribute to canvas elements
        // This improves performance when using getImageData
        Plotly.setPlotConfig({
            setAttributeOnPlotly: {
                plotGlPixelRatio: window.devicePixelRatio || 1,
                customBuildData: { willReadFrequently: true }
            }
        });
    }
    
    // Default settings
    const DEFAULTS = {
        MAX_CELLS: 10000,
        MAX_GENES: 10000,
        POINT_SIZE: 5,
        POINT_OPACITY: 1.0,
        // The automatic point style of crowded plots (utils/auto-opacity.js, utils/point-style.js); the site's values come from the policy (utils/display-policy.js)
        AUTO_OPACITY_LEVEL: 0.2,
        AUTO_SIZE_SCALE: 1,
        // A Cell Plot with more points than this uses the large-plot mode
        // (panels/plot-utilities/large-plot.js): no table filter or extra hover
        // columns (3D draws in it up to THREE_D_MAX_POINTS). The regular path costs 400-900 B of the tab's V8 heap per
        // point (one plot of 5M categorical points fits, a few do not); 1M
        // keeps several regular plots open at once. Server key
        // ui.defaults.large_plot_points.
        LARGE_PLOT_POINTS: 1000000,
        // ui.defaults.confirm_links: 'ask' (default) shows what a link opened from the address bar would load and asks first; 'off' does not
        // for an ordinary link (a heavy one still asks). utils/link-confirm.js
        CONFIRM_LINKS: 'ask',
        // ui.defaults.layout_motion: 'auto' | 'view-transitions' | 'basic' (utils/view-motion.js chooseMotion)
        LAYOUT_MOTION: 'auto',
        // Level of detail of a large plot (layout.lod of the Plotly fork, fork-perf-083 proposal B; utils/gesture-lod.js): from
        // LOD_MIN_POINTS visible points the open, a drag, a zoom and a resize draw every k-th point, k the smallest power of two (at most
        // LOD_MAX_STRIDE) that brings the points within LOD_BUDGET, and the full picture in GPU-paced parts LOD_SETTLE_MS after the last
        // draw request; an edit of a fully drawn plot holds it until the new one lands. 0 for LOD_MIN_POINTS turns it off. The
        // numbers are derived from section 2's measurements (20M points: 181 ms a frame in full, 22 ms at stride 8) and are
        // re-measured on the real GPU; a browser test lowers them to use a small store.
        LOD_MIN_POINTS: 4000000,
        LOD_BUDGET: 2500000,
        LOD_MAX_STRIDE: 64,
        LOD_SETTLE_MS: 150,
        // Large 3D Cell Plots (design-next/large-3d-083.md; every number below is PROVISIONAL until the breaking-point runs).
        // THREE_D_MAX_POINTS: the most cells a 3D Cell Plot draws (server ui.defaults.three_d_max_points; never below
        // LARGE_PLOT_POINTS, so 0 restores the 0.8.2 rule: 3D refused above LARGE_PLOT_POINTS).
        THREE_D_MAX_POINTS: 100000000,
        // A Cell Plot set to Normal plot in Plot options (drawMode 'normal') is drawn as a normal plot up to this many cells; above it the plot is
        // drawn in large-plot mode and says why (design-next/large-3d-083-amendment-2.md). 0 turns the choice off. Server key
        // ui.defaults.normal_plot_max_points.
        NORMAL_PLOT_MAX_POINTS: 5000000,
        // Above this many cells a large 3D plot is drawn opaque; 0 = no cap, the default: the breaking-point series of 2026-12-04 held 62 camera
        // updates a second and settled in under 190 ms with translucent points at all 95.6M cells of the real store, at DPR 1 and 2.
        LARGE_3D_TRANSLUCENT_MAX_POINTS: 0,
        // Above this many cells a large 3D plot has no hover or click (no pick pass); 0 = no limit. A lever, not a decision.
        LARGE_3D_HOVER_MAX_POINTS: 0,
        // The largest marker size (px) a large 3D plot draws; a bigger sprite than the GPU's point-size limit leaves the typed path.
        LARGE_3D_MAX_POINT_SIZE: 20,
        // Most points of one scatter3d trace that can still be picked (the fork writes the point number into 24 bits).
        LARGE_3D_TRACE_POINTS: 16777215,
        // Rotation preview of a large 3D plot (layout.scene.lod of the Plotly fork): opaque from LOD3D_MIN_POINTS, translucent
        // (depth blending, dearer per point) from LOD3D_MIN_POINTS_TRANSLUCENT; same meaning as LOD_* above.
        LOD3D_MIN_POINTS: 4000000,
        LOD3D_BUDGET: 2500000,
        LOD3D_MAX_STRIDE: 64,
        LOD3D_MIN_POINTS_TRANSLUCENT: 1500000,
        LOD3D_BUDGET_TRANSLUCENT: 500000,
        LOD3D_MAX_STRIDE_TRANSLUCENT: 256,
        // The Cell Count Plot's "Cell points" caps are the server's limits.density_points_draw and _load
        // (utils/limits.js); a browser test may set DENSITY_POINTS_DRAW or DENSITY_POINTS_LOAD here to lower one.
        // A dataset with more cells than this does not download the names of
        // the cells it shows, whatever the subset: a part or subset of cells
        // spread over such a dataset touches nearly every chunk of its name
        // column (the 100,000 cells of one part of a 1B-cell store: 477 chunk
        // reads, 20-35 s at every part step), while hover, focus and a table's
        // page need a few names. Below it a part's names are a few chunks (a
        // 5M-cell store has 5) and come with the part. Server key
        // ui.defaults.names_on_demand_above.
        NAMES_ON_DEMAND_ABOVE: 5000000,
        // After a part is shown, the next part's cells and embedding coordinates
        // are read in the background so stepping forward waits for little.
        // 'auto': on a single-user server (the laptop, the desktop app) only,
        // since a part nobody steps to costs a shared server memory and time;
        // true / false force it. Server key ui.defaults.prefetch_next_part.
        PREFETCH_NEXT_PART: 'auto',
        // Browser memory guard, server ui.memory (utils/memory-guard.js)
        MEMORY: null,
        COLOR_SCALE: 'Portland',
        COLOR_SCALES: [
            "Greys", "YlGnBu", "Greens", "YlOrRd", "Bluered", "RdBu",
            "Reds", "Blues", "Picnic", "Rainbow", "Portland", "Jet",
            "Hot", "Blackbody", "Earth", "Electric", "Viridis", "Cividis",
            "Inferno", "Magma", "Plasma"
        ],
        POINT_SHAPES: ['circle', 'square', 'diamond', 'cross', 'x'],
        TAXONOMY_ID: '9606', // Homo sapiens by default
        TAXONOMY_SPECIES: {
            '9606': 'Homo sapiens',
            '10090': 'Mus musculus',
            '10116': 'Rattus norvegicus',
            '7227': 'Drosophila melanogaster',
            '6239': 'Caenorhabditis elegans',
            '7955': 'Danio rerio',
            '559292': 'Saccharomyces cerevisiae S288C',
            '3702': 'Arabidopsis thaliana',
            '8364': 'Xenopus tropicalis',
            '9823': 'Sus scrofa',
            '9544': 'Macaca mulatta',
            '9031': 'Gallus gallus'
        },
        // Enable/disable specific panel types in the selection tile
        ENABLED_PANEL_TYPES: PANEL_TYPES.map(entry => entry.type),
        
        // Plot aesthetics defaults
        PLOT_AESTHETICS: {
            // Grid settings
            SHOW_GRID: true,
            
            // Axes settings
            SHOW_AXIS_TITLES: true,
            SHOW_AXIS_LABELS: true,
            SHOW_AXIS_LINES: true,
            SHOW_ZERO_LINES: false,
            
            // The light colours; a plot shows these in the light app theme and the
            // DARK_THEME ones in the dark, for every colour not set explicitly
            // (utils/plot-theme.js)
            BG_COLOR: PLOT_PALETTES.light.bgColor,
            GRID_COLOR: PLOT_PALETTES.light.gridColor,
            AXIS_COLOR: PLOT_PALETTES.light.axisColor,
            TEXT_COLOR: PLOT_PALETTES.light.textColor,
            ZERO_LINE_COLOR: PLOT_PALETTES.light.zeroLineColor,
            BACKDROP_COLOR: PLOT_PALETTES.light.backdropColor, // 3D backdrop color
            
            // 3D backdrop settings
            SHOW_BACKDROP: false, // Hidden by default
            
            // Line width settings
            AXIS_LINE_WIDTH: 1,
            GRID_LINE_WIDTH: 1,
            ZERO_LINE_WIDTH: 1,
            
            // Dark theme colors (the dark app theme, and the Dark colours button)
            DARK_THEME: {
                BG_COLOR: PLOT_PALETTES.dark.bgColor,
                GRID_COLOR: PLOT_PALETTES.dark.gridColor,
                AXIS_COLOR: PLOT_PALETTES.dark.axisColor,
                TEXT_COLOR: PLOT_PALETTES.dark.textColor,
                ZERO_LINE_COLOR: PLOT_PALETTES.dark.zeroLineColor,
                BACKDROP_COLOR: PLOT_PALETTES.dark.backdropColor // 3D backdrop color for dark theme
            },
            
            // Fonts
            FONT_SIZE: 12,
            FONT_FAMILY: DEFAULT_FONT,
            
            // Margins
            MARGINS: { l: 80, r: 80, t: 30, b: 60, pad: 4 },
            
            // Legend settings
            SHOW_LEGEND: true,
            LEGEND_POSITION: 'right',
            
            // Export options
            EXPORT_WIDTH: 1200,
            EXPORT_HEIGHT: 800,
            SCALE_EXPORT: true,
            
            // Interaction settings
            ENABLE_ZOOM: true,
            ENABLE_PAN: true,
            SHOW_HOVER_INFO: true
        }
    };

    // Cache constraints (for CacheManager)
    const CACHE = {
        MAX_ENTRIES: 1000, // total entries
        MAX_SIZE_BYTES: 1 * 1024 * 1024 * 1024 // ~1 GB
    };
    
    // Autosave configuration
    const AUTOSAVE = {
        ENABLED: true, // Whether autosave is enabled by default
        INTERVAL: 10000, // 10 seconds autosave interval (in milliseconds)
        STORAGE_KEY: 'annzarro_autosave', // Local Storage key for autosaved session
        SESSION_NAME: 'Autosave', // Default name for autosaved sessions
        SHOW_IN_LIST: true, // List the last sessions first, on the welcome screen and in Load panel set
        // When a page restores the autosave by itself: 'reload' (a reload of the tab), 'always', 'never'
        // (utils/last-sessions.js autoRestoreMode; true and false are 'always' and 'never')
        AUTO_RESTORE: 'reload'
    };
    
    // For StringDB API: a versioned host, so a result can be reproduced
    // and says which STRING made it (server key integrations.string_db)
    const STRING_DB = {
        BASE_URL: 'https://version-12-5.string-db.org/api',
        VERSION: '12.5'
    };

    // The Gene Set Analysis panel's external services (readIntegrations)
    const INTEGRATIONS = readIntegrations(null);
    
    // Keyboard shortcuts configuration
    const KEYBOARD_SHORTCUTS = {
        // Whether to use browser-compatible shortcuts (true) or more intuitive but potentially 
        // conflicting shortcuts (false). Set to false when running in Electron or other non-browser env.
        BROWSER_COMPATIBLE: true,
        
        // Default shortcuts that work in both browser and desktop modes
        SAVE_SESSION: { key: 's', modifiers: { ctrl: true } },
        LOAD_SESSION: { key: 'l', modifiers: { ctrl: true, shift: true } },     // where the browser lets the page have it; L is the documented key
        OPEN_DATASET: { key: 'o', modifiers: { ctrl: true } },
        REFRESH_DATASETS: { key: 'r', modifiers: { ctrl: true } },
        
        // Single-key shortcuts for when no text field is active
        NEW_PANEL: { key: 'n', modifiers: {} },
        CLOSE_PANEL: { key: 'w', modifiers: {} },
        CLOSE_PANEL_MENU: { key: 'w', modifiers: { shift: true } },
        SPLIT_HORIZONTAL: { key: 'h', modifiers: {} },
        SPLIT_VERTICAL: { key: 'v', modifiers: {} },
        TOGGLE_CONTROLS: { key: 't', modifiers: {} },
        FILTER_TABLE: { key: 'f', modifiers: {} },
        // opens Load panel set; not in a text field, not over a dialog
        LOAD_SESSION_KEY: { key: 'l', modifiers: {} },
        // copies the hover label while one shows (utils/hover-copy.js)
        COPY_HOVER: { key: 'c', modifiers: {} },
        // copies the current panel's plot as an image (app/copy-controls.js); shown in the help, matched by copyKey (utils/view-steps.js)
        COPY_PLOT: { key: 'c', modifiers: { ctrl: true } },
        
        // Undo and Redo of the view, outside text fields and dialogs (app/undo-controls.js); Ctrl+Y redoes too off macOS
        UNDO_VIEW: { key: 'z', modifiers: { ctrl: true }, description: 'Undo the last change to the view' },
        REDO_VIEW: { key: 'z', modifiers: { ctrl: true, shift: true }, description: 'Redo the change undone' },

        // Special keys that don't generally conflict
        SHOW_HELP: { key: 'F1', modifiers: {} },
        CLOSE_MODAL: { key: 'Escape', modifiers: {} }
    };
    
    // Server configuration that will be loaded at runtime
    const SERVER_CONFIG = {
        // Branding
        app_name: null,
        project_description: null,
        contact_info: {},
        
        // Panel configuration
        enabled_panel_types: null,
        
        // Cache configuration
        ui_cache_max_entries: null,
        ui_cache_max_size_mb: null,
        
        // Autosave configuration
        ui_autosave_enabled: null,
        ui_autosave_interval_ms: null,
        ui_autosave_storage_key: null,
        ui_autosave_session_name: null,
        ui_autosave_show_in_list: null,
        ui_autosave_auto_restore: null,
        
        // UI defaults
        ui_max_cells: null,
        ui_max_genes: null,
        ui_point_size: null,
        ui_point_opacity: null,
        ui_color_scale: null,
        ui_taxonomy_id: null,
        
        // Environment settings
        local_mode: false,
        // one user on this machine (server: core/remote.py hosted_reasons)
        single_user: false,
        
        // External integrations
        integrations: null
    };
    
    /**
     * Show the running version where it costs no header space: a native
     * tooltip on the app title, and a last line in the sign-in badge's
     * tooltip. The version is what this server reports (/api/v1/config), so
     * a server shows what it runs. Idempotent: safe to call again once the
     * badge has been filled.
     */
    function showVersion() {
        const version = SERVER_CONFIG.annzarro_version;
        if (!version || typeof document === 'undefined') return;
        const label = `AnnZarro ${version}`;
        const title = document.querySelector('.app-title');
        if (title) {
            const name = (title.textContent || '').trim();
            title.title = name && name !== 'AnnZarro' ? `${name} \u00b7 ${label}` : label;
        }
        const badge = document.getElementById('auth-indicator');
        if (badge && !badge.hidden) {
            if (badge.dataset.baseTitle === undefined) badge.dataset.baseTitle = badge.title || '';
            badge.title = badge.dataset.baseTitle ? `${badge.dataset.baseTitle}\n${label}` : label;
        }
    }

    // Function to load server configuration
    async function loadServerConfig() {
        try {
            const response = await fetch(API.CONFIG);
            if (response.ok) {
                const config = await response.json();
                
                // Update server config with all fields from server
                Object.keys(config).forEach(key => {
                    // Don't override server connection info
                    if (!['host', 'port', 'data_dir'].includes(key)) {
                        SERVER_CONFIG[key] = config[key];
                    }
                });
                
                // Apply the server's ui.* settings. The server sends them
                // nested (ui: {defaults, cache, autosave, enabled_panel_types},
                // as in config/base.yaml); this read only flat ui_* keys, so
                // every ui setting was ignored. readUiSettings takes either.
                const ui = readUiSettings(SERVER_CONFIG);
                if (ui.maxCells) DEFAULTS.MAX_CELLS = ui.maxCells;
                if (ui.maxGenes) DEFAULTS.MAX_GENES = ui.maxGenes;
                if (ui.pointSize) DEFAULTS.POINT_SIZE = ui.pointSize;
                if (ui.pointOpacity) DEFAULTS.POINT_OPACITY = ui.pointOpacity;
                if (ui.colorScale) DEFAULTS.COLOR_SCALE = ui.colorScale;
                if (ui.taxonomyId) DEFAULTS.TAXONOMY_ID = ui.taxonomyId;
                if (ui.largePlotPoints !== null && ui.largePlotPoints >= 0) {
                    DEFAULTS.LARGE_PLOT_POINTS = Number(ui.largePlotPoints);
                }
                if (ui.threeDMaxPoints !== null && ui.threeDMaxPoints >= 0) {
                    DEFAULTS.THREE_D_MAX_POINTS = Number(ui.threeDMaxPoints);
                }
                if (ui.normalPlotMaxPoints !== null && ui.normalPlotMaxPoints >= 0) {
                    DEFAULTS.NORMAL_PLOT_MAX_POINTS = Number(ui.normalPlotMaxPoints);
                }
                if (ui.confirmLinks !== null && ui.confirmLinks !== undefined) DEFAULTS.CONFIRM_LINKS = ui.confirmLinks;   // as sent: YAML reads an unquoted off as false (utils/link-confirm.js siteConfirmsLinks)
                if (ui.layoutMotion !== null && ui.layoutMotion !== undefined) DEFAULTS.LAYOUT_MOTION = ui.layoutMotion;
                if (ui.namesOnDemandAbove !== null && ui.namesOnDemandAbove >= 0) {
                    DEFAULTS.NAMES_ON_DEMAND_ABOVE = Number(ui.namesOnDemandAbove);
                }
                if (ui.prefetchNextPart !== null && ui.prefetchNextPart !== undefined) {
                    DEFAULTS.PREFETCH_NEXT_PART = ui.prefetchNextPart;
                }
                if (ui.enabledPanelTypes) DEFAULTS.ENABLED_PANEL_TYPES = ui.enabledPanelTypes;
                if (ui.cacheMaxEntries) CACHE.MAX_ENTRIES = ui.cacheMaxEntries;
                if (ui.cacheMaxSizeMb) CACHE.MAX_SIZE_BYTES = ui.cacheMaxSizeMb * 1024 * 1024;
                if (ui.autosaveEnabled !== null) AUTOSAVE.ENABLED = ui.autosaveEnabled;
                if (ui.autosaveIntervalMs) AUTOSAVE.INTERVAL = ui.autosaveIntervalMs;
                if (ui.autosaveStorageKey) AUTOSAVE.STORAGE_KEY = ui.autosaveStorageKey;
                if (ui.autosaveSessionName) AUTOSAVE.SESSION_NAME = ui.autosaveSessionName;
                if (ui.autosaveShowInList !== null) AUTOSAVE.SHOW_IN_LIST = ui.autosaveShowInList;
                if (ui.autosaveAutoRestore !== null) AUTOSAVE.AUTO_RESTORE = ui.autosaveAutoRestore;
                if (ui.memory) DEFAULTS.MEMORY = ui.memory;

                // External services (the gene set panel), StringDB's address
                Object.assign(INTEGRATIONS, readIntegrations(SERVER_CONFIG));
                if (INTEGRATIONS.stringDb.baseUrl) STRING_DB.BASE_URL = INTEGRATIONS.stringDb.baseUrl;
                if (INTEGRATIONS.stringDb.version) STRING_DB.VERSION = INTEGRATIONS.stringDb.version;
                
                console.log('Loaded server configuration:', SERVER_CONFIG);
                showVersion();
            } else {
                console.error('Failed to load server configuration:', response.statusText);
            }
        } catch (error) {
            console.error('Error loading server configuration:', error);
        }
    }
    
    // Load server config on module initialization. `ready` settles once it has
    // been read (or failed, or 10 s have passed): what depends on a setting
    // (whether the names of the cells are downloaded, from names_on_demand_above)
    // must not be decided before it, or a slow reply makes a page of a huge
    // dataset download every name.
    const READY_MS = 10000;
    // The timer is dropped as soon as the load settles and, under Node, never
    // keeps the process alive (a test that only imports this module must exit).
    let readyTimer = null;
    const ready = Promise.race([
        loadServerConfig(),
        new Promise(resolve => {
            readyTimer = setTimeout(resolve, READY_MS);
            if (readyTimer && typeof readyTimer.unref === 'function') readyTimer.unref();
        })
    ]).then(() => clearTimeout(readyTimer));
    
    return {
        API,
        DEFAULTS,
        CACHE,
        AUTOSAVE,
        STRING_DB,
        INTEGRATIONS,
        PANEL_TYPES,
        panelTypeInfo,
        isReservedPanelType,
        KEYBOARD_SHORTCUTS,
        SERVER_CONFIG,
        ready,
        showVersion
    };
})();

// Export the module
export { Config };