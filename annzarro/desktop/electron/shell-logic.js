/**
 * The desktop shell's decisions as pure functions (no Electron, no disk), so
 * annzarro/tests/js/desktop-shell.test.mjs can test them. main.js, windows.js
 * and dataset-open.js do the I/O around them.
 *
 *   - samePath        whether two dataset paths name the same place
 *   - routeOpen       which window a dataset from outside opens in
 *   - opensLast       whether a starting window reopens the dataset opened last
 *   - cascadePosition where a new window goes, beside the one it was made from
 *   - menuTemplate    the application menu per platform, with the enabled state of each item
 *   - enabledById     the enabled flag of every item that has an id (to update a built menu in place)
 *   - panelMenuTypes  the Panel menu's types from the server's registry and policy
 *   - dockTemplate    the macOS Dock menu
 *   - popupPosition / isMenuKey   the menu popped up under the page's menu button, and the F10 key
 *
 *   - afterAllClosed / needsQuitPrompt / trayShown / trayTemplate / normaliseShellSettings   the lifecycle and the tray
 *
 *   - headersWithToken / viewTarget / enterUrl   the token header and the Open in Browser address
 */
'use strict';

const { recentLabels } = require('./dataset-open-logic');
const navLogic = require('./nav-logic');

/** Pixels a new window sits right of and below the window it was made from. */
const CASCADE_OFFSET_PX = 24; // contract-value-ok: a cascade step in pixels, not limits.unaskedPanels

/**
 * A comparable form of a local path: one separator, no trailing separator (the root keeps its own),
 * and lower case on Windows, whose file names ignore case. macOS volumes can be case-sensitive, so
 * there a different case is a different dataset: a wrong "same" would focus the wrong window.
 */
function normalisePath(p, platform) {
    let s = String(p || '');
    if (platform === 'win32') s = s.replace(/\\/g, '/').toLowerCase();
    if (s.length > 1) s = s.replace(/\/+$/, '') || '/';
    return s;
}

/** Whether two dataset paths (or addresses) name the same place. */
function samePath(a, b, platform) {
    if (!a || !b) return false;
    return normalisePath(a, platform) === normalisePath(b, platform);
}

/**
 * Where a dataset that comes from outside (a double click, argv, a second launch, Open Recent, the Dock's
 * recent list) opens. In order:
 *   1. a window that already has this dataset: focus it;
 *   2. else the target window if it shows no dataset (Welcome): open it there;
 *   3. else a new window.
 * `windows` is [{id, dataset}] (dataset: the path or address the window shows, or a falsy value for
 * Welcome); `targetId` the window menu commands act on, if any. Resolves to
 * {action: 'focus' | 'use', id} or {action: 'new'}.
 * File > Open and a drop do not come here: they replace the dataset of their own window.
 */
function routeOpen({ windows, targetId, path, platform }) {
    const list = Array.isArray(windows) ? windows : [];
    const has = list.find((w) => w && w.dataset && samePath(w.dataset, path, platform));
    if (has) return { action: 'focus', id: has.id };
    const target = list.find((w) => w && w.id === targetId);
    if (target && !target.dataset) return { action: 'use', id: target.id };
    return { action: 'new' };
}

/**
 * Whether the window `id` may open the dataset opened last by itself when its page starts: only the app's one
 * window does, and only when no dataset from outside is on its way there (a claim, which `windows`, as in
 * routeOpen, counts as its dataset). Any other window starts on Welcome; a dataset opened in it unasked would
 * also be what its back button offers after the user's first choice.
 */
function opensLast({ windows, id }) {
    const list = Array.isArray(windows) ? windows : [];
    return list.length === 1 && list[0].id === id && !list[0].dataset;
}

/**
 * The top left corner of a new window made from one at `from` ({x, y} or null for the first window).
 * It sits CASCADE_OFFSET_PX right and below; a window that would run past the work area of its screen
 * (`area` {x, y, width, height}, `size` {width, height}) starts again at the area's corner. Resolves to
 * {x, y}, or {} when there is nothing to offset from (the system places the window).
 */
function cascadePosition(from, area, size) {
    if (!from || !Number.isFinite(from.x) || !Number.isFinite(from.y)) return {};
    let x = from.x + CASCADE_OFFSET_PX;
    let y = from.y + CASCADE_OFFSET_PX;
    if (area && size) {
        if (x + size.width > area.x + area.width || y + size.height > area.y + area.height) {
            x = area.x + CASCADE_OFFSET_PX;
            y = area.y + CASCADE_OFFSET_PX;
        }
    }
    return { x, y };
}


const KEEP_RUNNING_LABEL = 'Keep Running When the Window Is Closed';

/** Settings...: the window of the app's own settings (settings-window.js). Cmd+, on macOS, Ctrl+, elsewhere. */
const settingsItem = (id, extra = {}) => ({ id, label: 'Settings...', accelerator: 'CmdOrCtrl+,', action: 'open-settings', ...extra });

/** About AnnZarro: the About window (about-window.js), a small window of its own that needs no app window. */
const aboutItem = (id) => ({ id, label: 'About AnnZarro', action: 'open-about' });

// ── Menus ────────────────────────────────────────────────────────────────

const DOCS_URL = 'https://annzarro.readthedocs.io/en/stable/';

/**
 * The docs of the installed version, so the Help links describe what the app has: Read the Docs builds each release tag
 * as /en/v<version>/. A development build (not packaged, or a version that is not a plain release) gets the stable docs;
 * /en/latest/ is unreleased main and is never linked.
 */
function docsBase(version, packaged) {
    return packaged && /^\d+\.\d+\.\d+$/.test(String(version || ''))
        ? `https://annzarro.readthedocs.io/en/v${version}/` : DOCS_URL;
}
const RELEASES_URL = 'https://github.com/settylab/annzarro/releases';
const ISSUES_URL = 'https://github.com/settylab/annzarro/issues/new';

/**
 * Help > topics: the label and the page of the user guide (docs/user-guide/<slug>.md) each opens in the
 * browser. A test checks every slug against the folder.
 */
const HELP_TOPICS = [
    { label: 'Cell and Gene Plots', slug: 'cell-and-gene-plots' },
    { label: 'Cell-Gene Plot', slug: 'cell-gene-plot' },
    { label: 'Cell Count Plot', slug: 'cell-count-plot' },
    { label: 'Cell Grouping', slug: 'cell-grouping' },
    { label: 'Gene Set Analysis', slug: 'gene-set' },
    { label: 'Gene Signature', slug: 'gene-signature' },
    { label: 'Tables and Filters', slug: 'tables-and-filters' },
    { label: 'Subsets', slug: 'subsets' },
    { label: 'Focus and Lock', slug: 'focus-and-lock' },
    { label: 'Colour Scales', slug: 'colour-scales' },
    { label: 'Export', slug: 'export' },
    { label: 'Panel Sets and Share Links', slug: 'panel-sets' },
];

const helpUrl = (slug, base = DOCS_URL) => `${base}user-guide/${slug}.html`;

/**
 * The Panel menu's types: the registry's entries (static/js/panels/panel-types.json) that a user may open,
 * as the page's chooser decides it (static/js/config.js PANEL_TYPES: not reserved, not "released": false)
 * and the server's policy allows (`panel.<type>.enabled` in GET /api/v1/policy/effective; not false).
 * `registry` is the parsed JSON, `policyValues` the policy's `values` (null: no policy, every type).
 */
function panelMenuTypes(registry, policyValues) {
    const values = policyValues && typeof policyValues === 'object' ? policyValues : {};
    return (Array.isArray(registry) ? registry : [])
        .filter((e) => e && typeof e.type === 'string' && e.label && !e.reserved && e.released !== false)
        .filter((e) => values[`panel.${e.type}.enabled`] !== false)
        .map((e) => ({ type: e.type, label: String(e.label) }));
}

/** An item that runs `command` in the page (window.annzarro.run); `opens`: it opens a window first when there is none. */
const page = (id, label, command, extra = {}) => ({ id, label, action: 'run', command, ...extra });

/**
 * The File menu's dataset items. macOS has one dialog for a file or a folder; Windows and Linux cannot
 * show one, so they get an item each. Opening items work with no window (`opens`): they make one.
 */
function fileMenuItems({ platform, hasWindow, hasDataset, recents, canRefresh, keepRunning, agents = false }) {
    const mac = platform === 'darwin';
    const w = hasWindow;
    const wd = hasWindow && hasDataset;
    const items = [
        { id: 'new-window', label: 'New Window', accelerator: 'CmdOrCtrl+N', action: 'new-window' },
        { type: 'separator' },
        { id: 'open-dataset', label: 'Open Dataset...', accelerator: 'CmdOrCtrl+O', action: 'open-browser', opens: true },
    ];
    if (mac) {
        items.push({ id: 'open-path', label: 'Open File or Folder...', accelerator: 'CmdOrCtrl+Shift+O', action: 'open-path', opens: true });
    } else {
        items.push({ id: 'open-h5ad', label: 'Open .h5ad File...', accelerator: 'CmdOrCtrl+Shift+O', action: 'open-h5ad', opens: true });
        items.push({ id: 'open-zarr', label: 'Open .zarr Folder...', action: 'open-zarr', opens: true });
    }
    // a link from any server or app, pasted: the page's Open link dialog (Cmd/Ctrl+L, the address-bar key, which the page does not use)
    items.push({ id: 'open-link', label: 'Open Link...', accelerator: 'CmdOrCtrl+L', action: 'open-link', opens: true });
    const labelled = recentLabels(recents || []);
    const recentItems = labelled.length
        ? labelled.map((r) => ({ label: r.label, toolTip: r.path, action: 'open-recent', path: r.path }))
        : [{ label: 'No Recent Datasets', enabled: false }];
    recentItems.push({ type: 'separator' });
    recentItems.push({ id: 'clear-recent', label: 'Clear Menu', action: 'clear-recent', enabled: labelled.length > 0 });
    items.push({ id: 'open-recent', label: 'Open Recent', submenu: recentItems });
    items.push({ type: 'separator' });
    // only when the server has agent connections on (agents-main.js asks it): the page opens its Agents panel
    if (agents) {
        items.push({ id: 'agents', label: 'Agents…', action: 'open-agents', opens: true });
        items.push({ type: 'separator' });
    }
    // left out (with the separator before it) when the app's configuration turns Refresh off (dataset.refresh)
    if (canRefresh) {
        items.push({ id: 'refresh-dataset', label: 'Refresh Dataset', action: 'refresh', enabled: wd });
        items.push({ type: 'separator' });
    }
    // Cmd/Ctrl+S and Cmd/Ctrl+Shift+L belong to the menu here, which calls the page; the page's own handlers stay for browsers
    items.push(page('save-panel-set', 'Save Panel Set...', 'save-panel-set', { accelerator: 'CmdOrCtrl+S', enabled: wd }));
    items.push(page('load-panel-set', 'Load Panel Set...', 'load-panel-set', { accelerator: 'CmdOrCtrl+Shift+L', opens: true }));
    items.push(page('share-link', 'Copy Share Link', 'share-link', { accelerator: 'CmdOrCtrl+Shift+C', enabled: wd }));
    items.push({ type: 'separator' });
    items.push({ id: 'open-in-browser', label: 'Open in Browser', accelerator: 'CmdOrCtrl+Shift+B', action: 'open-in-browser' });
    items.push({ type: 'separator' });
    if (mac) {
        items.push({ id: 'close-window', role: 'close', enabled: w });
    } else {
        // Ctrl+, in File (no app menu on these platforms); always enabled, it needs no window
        items.push(settingsItem('settings'));
        // Off by default; on, closing the last window leaves the server and a tray icon (macOS always stays: no setting)
        items.push({ id: 'keep-running', label: KEEP_RUNNING_LABEL, type: 'checkbox', checked: Boolean(keepRunning), action: 'toggle-keep-running' });
        items.push({ id: 'quit', role: 'quit' });
    }
    return items;
}

/**
 * The Edit menu. Undo, Redo and Copy ask the page first (Copy: the current panel's plot, static/js/app/copy-controls.js): the view's own Undo and Redo take them outside text fields and dialogs
 * (static/js/app/undo-controls.js), and what it does not take is the text undo of the field (the main process's webContents.undo).
 * The rest is the standard Edit menu. All of it needs a window.
 */
function editMenuItems({ platform, hasWindow }) {
    const mac = platform === 'darwin';
    const enabled = hasWindow;
    return [
        { id: 'edit-undo', label: 'Undo', accelerator: 'CmdOrCtrl+Z', action: 'edit-undo', enabled },
        { id: 'edit-redo', label: 'Redo', accelerator: mac ? 'Shift+Cmd+Z' : 'Ctrl+Y', action: 'edit-redo', enabled },
        { type: 'separator' },
        { id: 'edit-cut', role: 'cut', enabled },
        { id: 'edit-copy', label: 'Copy', accelerator: 'CmdOrCtrl+C', action: 'edit-copy', enabled },
        { id: 'edit-paste', role: 'paste', enabled },
        ...(mac ? [{ id: 'edit-paste-match', role: 'pasteAndMatchStyle', enabled }] : []),
        { id: 'edit-delete', role: 'delete', enabled },
        { id: 'edit-select-all', role: 'selectAll', enabled },
    ];
}

/** The Panel menu: one Add item per panel type the server offers, and Close All Panels. */
function panelMenuItems({ hasWindow, hasDataset, panelTypes }) {
    const items = (panelTypes || []).map((t) => page(`add-panel-${t.type}`, `Add ${t.label}`, 'add-panel',
        { arg: t.type, enabled: hasWindow && hasDataset }));
    if (items.length) items.push({ type: 'separator' });
    items.push(page('close-all-panels', 'Close All Panels', 'close-all-panels', { enabled: hasWindow }));
    return items;
}

/** The View menu: Back and Forward (nav-logic.js), then the standard items, which act on a window. */
function viewMenuItems({ platform, hasWindow, canBack = false, canForward = false }) {
    const enabled = hasWindow;
    return [
        ...navLogic.goItems(platform, { canBack: hasWindow && canBack, canForward: hasWindow && canForward }),
        { id: 'view-reload', role: 'reload', enabled },
        { id: 'view-actual-size', role: 'resetZoom', enabled },
        { id: 'view-zoom-in', role: 'zoomIn', enabled },
        { id: 'view-zoom-out', role: 'zoomOut', enabled },
        { type: 'separator' },
        { id: 'view-full-screen', role: 'togglefullscreen', enabled },
        { id: 'view-devtools', role: 'toggleDevTools', enabled },
    ];
}

/** Help: the shortcuts, the user guide and its topics, the release notes and the issue page; About on Windows and Linux. */
function helpMenuItems({ platform, docs = DOCS_URL }) {
    const mac = platform === 'darwin';
    const url = (id, label, target) => ({ id, label, action: 'open-url', url: target });
    return [
        ...(mac ? [] : [aboutItem('about'), { type: 'separator' }]),
        page('shortcuts', 'Keyboard Shortcuts', 'shortcuts', { accelerator: mac ? 'Cmd+/' : 'F1', opens: true }),
        { type: 'separator' },
        url('help-user-guide', 'AnnZarro User Guide', `${docs}user-guide/index.html`),
        ...HELP_TOPICS.map((t) => url(`help-${t.slug}`, t.label, helpUrl(t.slug, docs))),
        { type: 'separator' },
        url('help-release-notes', 'Release Notes', RELEASES_URL),
        url('help-report-issue', 'Report an Issue', ISSUES_URL),
    ];
}

/**
 * The application menu, as plain descriptors: {id, label, accelerator, action, command, arg, url, opens,
 * enabled, submenu, role, ...} (`action` names what menu.js runs). The state: `hasWindow` (any window
 * is open) and `hasDataset` (the target window shows a dataset). Items marked `opens` stay enabled with
 * no window, and make one first. The updater adds its items to the app menu (macOS) or Help
 * (elsewhere) after this (updates.js installMenu). No item uses role 'about': About opens its own window (about-window.js), with the page's dialog content.
 */
function menuTemplate({ platform, hasWindow = false, hasDataset = false, canBack = false, canForward = false, recents = [], canRefresh = true, panelTypes = [], keepRunning = false, docs = DOCS_URL, agents = false }) {
    const mac = platform === 'darwin';
    const state = { platform, hasWindow, hasDataset, canBack, canForward, recents, canRefresh, panelTypes, keepRunning, docs, agents };
    return [
        ...(mac ? [{
            label: 'AnnZarro',
            submenu: [
                aboutItem('about'),
                { type: 'separator' },
                settingsItem('settings'),
                { type: 'separator' },
                { role: 'services' },
                { type: 'separator' },
                { role: 'hide' },
                { role: 'hideOthers' },
                { role: 'unhide' },
                { type: 'separator' },
                { role: 'quit' },
            ],
        }] : []),
        { label: 'File', submenu: fileMenuItems(state) },
        { label: 'Edit', submenu: editMenuItems(state) },
        { label: 'Panel', submenu: panelMenuItems(state) },
        { label: 'View', submenu: viewMenuItems(state) },
        { role: 'windowMenu' },
        { label: 'Help', role: 'help', submenu: helpMenuItems(state) },
    ];
}

/** Every item with an id, as {id: enabled}, through the submenus. An item that does not say is enabled. */
function enabledById(items, out = {}) {
    for (const item of items || []) {
        if (item.id) out[item.id] = item.enabled !== false;
        if (item.submenu) enabledById(item.submenu, out);
    }
    return out;
}

/**
 * Where the application menu pops up: under the page's menu button, from its box `rect` in window coordinates
 * ({left, bottom}, or {x, y, width, height}). With no usable box, the top left of the window, below the header.
 */
function popupPosition(rect) {
    const fallback = { x: 8, y: 40 }; // contract-value-ok: a window position in pixels, not limits.nameChars
    if (!rect || typeof rect !== 'object') return fallback;
    const x = Number.isFinite(rect.left) ? rect.left : rect.x;
    const bottom = Number.isFinite(rect.bottom) ? rect.bottom : (Number.isFinite(rect.y) ? rect.y + (Number.isFinite(rect.height) ? rect.height : 0) : NaN);
    if (!Number.isFinite(x) || !Number.isFinite(bottom) || x < 0 || bottom < 0 || x > 20000 || bottom > 20000) return fallback;
    return { x: Math.round(x), y: Math.round(bottom) };
}

/** F10 alone opens the application menu on Windows and Linux (the menu bar key); Shift+F10 is the context menu key. */
function isMenuKey(input, platform) {
    return platform !== 'darwin' && Boolean(input) && input.type === 'keyDown' && input.key === 'F10'
        && !input.shift && !input.control && !input.alt && !input.meta;
}

/** The macOS Dock menu (the system adds the recent datasets and Quit). */
function dockTemplate() {
    return [
        { id: 'dock-new-window', label: 'New Window', action: 'new-window' },
        { id: 'dock-open-dataset', label: 'Open Dataset...', action: 'open-browser', opens: true },
        { id: 'dock-open-in-browser', label: 'Open in Browser', action: 'open-in-browser' },
        // no accelerator: the Cmd+, of the application menu is the shortcut
        { id: 'dock-settings', label: 'Settings...', action: 'open-settings' },
    ];
}

// ── Lifecycle and tray ───────────────────────────────────────────────────

const SHELL_SETTINGS_FILE = 'shell-settings.json';

/** The version of shell-settings.json that is written. 1 had keepRunning and keepRunningNotice; 2 adds dataDir. */
const SHELL_SETTINGS_VERSION = 2;

/**
 * The shell settings file's content with every field valid, as version 2 (a version 1 file reads unchanged: its fields
 * are the same and the new one is empty). keepRunning is a Windows and Linux setting: on macOS
 * the app always stays in the Dock after the last window closes, so the setting does not exist there.
 * keepRunningNotice 'off' is "Don't show again" on the first-close message. dataDir is the chosen data folder (an absolute
 * path) or null for the default.
 */
function normaliseShellSettings(raw, platform) {
    const r = raw && typeof raw === 'object' ? raw : {};
    const abs = (p) => typeof p === 'string' && p.length > 0 && p.length < 4096 && !p.includes('\0') // contract-value-ok: a character no path holds, not the handshake's field separator
        && (p.startsWith('/') || /^[A-Za-z]:[\\/]/.test(p) || p.startsWith('\\\\'));
    return {
        version: SHELL_SETTINGS_VERSION,
        keepRunning: platform !== 'darwin' && r.keepRunning === true,
        keepRunningNotice: r.keepRunningNotice === 'off' ? 'off' : 'show',
        dataDir: abs(r.dataDir) ? r.dataDir : null,
    };
}

/**
 * What the app does when the last window has closed: 'stay' (the server keeps running, the Dock icon or the
 * tray is the way back) or 'quit'. macOS stays; Windows and Linux quit unless the user turned keep-running on.
 * A smoke run exits by itself.
 */
function afterAllClosed({ platform, keepRunning, smoke }) {
    if (smoke) return 'quit';
    if (platform === 'darwin') return 'stay';
    return keepRunning ? 'stay' : 'quit';
}

/** Whether the tray icon shows: Windows and Linux with keep-running on, for the whole run. */
function trayShown({ platform, keepRunning }) {
    return platform !== 'darwin' && Boolean(keepRunning);
}

/** The icon file (in icons/) of the tray: 16 px on Windows, 24 px on Linux panels. */
function trayIconFile(platform) {
    return platform === 'win32' ? '16x16.png' : '24x24.png';
}

/** The tray's menu, as descriptors for tray.js: Open Window, Open in Browser, Keep Running, Quit. */
function trayTemplate({ keepRunning }) {
    return [
        { id: 'tray-open-window', label: 'Open Window', action: 'open-window' },
        { id: 'tray-open-in-browser', label: 'Open in Browser', action: 'open-in-browser' },
        { id: 'tray-settings', label: 'Settings...', action: 'open-settings' },
        { id: 'tray-keep-running', label: KEEP_RUNNING_LABEL, type: 'checkbox', checked: Boolean(keepRunning), action: 'toggle-keep-running' },
        { type: 'separator' },
        { id: 'tray-quit', label: 'Quit AnnZarro', action: 'quit' },
    ];
}

/**
 * Whether ending the app asks first: only when a browser was given access during this run (Open in Browser), because the
 * view open there stops working. `via` is 'quit' (Quit, Cmd+Q, the tray) or 'close' (a window's close button), which ends
 * the app only for the last window on Windows and Linux with keep-running off.
 */
/**
 * Test switch ANNZARRO_DESKTOP_DIALOG=print: a prompt the app would show is printed as
 * "ANNZARRO_DESKTOP_DIALOG <name>" and answered with its going-on button, so a driver need not click a native dialog.
 * Returns that line, or null (the dialog is shown) with the variable unset or any other value.
 */
function printedDialog(env, name) {
    return env && env.ANNZARRO_DESKTOP_DIALOG === 'print' ? `ANNZARRO_DESKTOP_DIALOG ${name}` : null;
}

function needsQuitPrompt({ platform, keepRunning, browserUsed, windowsOpen, via }) {
    if (!browserUsed) return false;
    if (via === 'quit') return true;
    return platform !== 'darwin' && !keepRunning && windowsOpen <= 1;
}

const QUIT_PROMPT = {
    message: 'Quit AnnZarro?',
    detail: 'The view open in your browser will stop working.',
    buttons: ['Quit', 'Cancel'],
};

const KEEP_RUNNING_NOTICE = {
    message: 'AnnZarro keeps running.',
    detail: 'Open a window from the tray icon or by starting AnnZarro again; Quit is in the menu.',
    checkbox: "Don't show again",
};

// ── The token and Open in Browser ────────────────────────────────────────

const TOKEN_HEADER = 'X-AnnZarro-Token'; // contract-value-ok: the desktop request token of v0.9.6, not a header of the agent contract
const SETTINGS_HEADER = 'X-AnnZarro-Settings'; // contract-value-ok: the Settings window's second secret, not a header of the agent contract
const TICKET_PATH = '/api/v1/desktop/browser-ticket'; // contract-value-ok: the browser-ticket route of the desktop shell, not the agent interface
const ENTER_PATH = '/desktop/enter';

/**
 * The headers of a request from one of the app's windows: the same, plus the server's token when (and only when) the request
 * goes to the app's own server, by origin; with the Settings secret too when `fromSettings` (the request is the Settings window's). Any other request is returned as it is, so the token never leaves for another host.
 */
function headersWithToken(url, serverUrl, token, headers, settingsToken, fromSettings) {
    const out = { ...(headers || {}) };
    if (!token || !serverUrl) return out;
    try {
        if (new URL(url).origin === new URL(serverUrl).origin) {
            out[TOKEN_HEADER] = token;
            // the second secret, for the Settings window's requests only: it is what lets a request change a setting
            if (settingsToken && fromSettings) out[SETTINGS_HEADER] = settingsToken;
        }
    } catch (err) {
        // not a URL: not ours
    }
    return out;
}

/**
 * What of a view's address goes to the browser: the path and query as `next` (one leading slash, no backslash: the server
 * refuses anything else) and the fragment (the view travels in it). An address of another server, or none, gives the bare
 * address of the app.
 */
function viewTarget(href, serverUrl) {
    const bare = { next: '/', hash: '' };
    try {
        const url = new URL(href);
        if (url.origin !== new URL(serverUrl).origin) return bare;
        const path = url.pathname.startsWith('/') && !url.pathname.startsWith('//') ? url.pathname : '/';
        return { next: (path + url.search).replace(/\\/g, '%5C'), hash: url.hash.replace(/^#/, '') };
    } catch (err) {
        return bare;
    }
}

/**
 * The address the browser is sent to: the server trades the one-time ticket for its cookie and redirects to `next`; the
 * fragment carries over the redirect by itself.
 */
function enterUrl({ serverUrl, ticket, href }) {
    const { next, hash } = viewTarget(href, serverUrl);
    const origin = new URL(serverUrl).origin;
    return `${origin}${ENTER_PATH}?t=${encodeURIComponent(ticket)}&next=${encodeURIComponent(next)}${hash ? `#${hash}` : ''}`;
}

/**
 * Whether a log file lies inside a test profile. electron-log 4 ignores resolvePathFn (it is
 * resolvePath there), so a launch against an old electron-log would write to the user's own log.
 */
function logInsideProfile(profileDir, logFile) {
    const norm = (p) => String(p || '').replace(/\\/g, '/').replace(/\/+$/, '');
    const root = norm(profileDir);
    return Boolean(root) && norm(logFile).startsWith(`${root}/`);
}

/**
 * What an explicit reopen does: a double click on the app icon while it runs (macOS `activate`), or a second
 * launch (`second-instance`, Windows and Linux). A reopen is never a no-op: the user asked for the app, and a
 * window that has the focus may still be out of sight (another Space or display), so raising it is idempotent.
 *
 * `windows` are the app's windows, last used first, as [{id, minimised, visible, focused}]; `auxFocused` is
 * 'settings' or 'about' while that window has the focus, else null; `dialogOpen` says a native dialog waits;
 * `dialogParentId` is the window that dialog is a sheet of, if any. Resolves to
 *   {action: 'new'}                                    no window is open: make one
 *   {action: 'raise', id, restore, steal: true}        bring this app window to the front (restore it first if minimised)
 *   {action: 'aux', which, steal: true}                bring the Settings or About window to the front; the app windows stay as they are
 *   {action: 'app', steal: true, id}                   bring the app forward and change no window's focus (a dialog waits); id is the dialog's parent window, or null
 * With a dialog up, the app windows keep their focus; only when none is on screen, or the dialog is a sheet of
 * a minimised window, is a window restored (the parent, else the last used), because the dialog could not be
 * reached otherwise. A window the user minimised on purpose is not brought back while another one is visible.
 * `steal` is always true: the user asked for the app, so it may take the focus from another app.
 */
function reopenAction({ windows, auxFocused = null, dialogOpen = false, dialogParentId = null }) {
    const list = Array.isArray(windows) ? windows : [];
    const raise = (w) => ({ action: 'raise', id: w.id, restore: Boolean(w.minimised), steal: true });
    const onScreen = list.find((w) => w.visible && !w.minimised);
    if (dialogOpen) {
        const parent = list.find((w) => w.id === dialogParentId);
        if (parent && parent.minimised) return raise(parent);
        if (!onScreen && list.length) return raise(list[0]);
        return { action: 'app', steal: true, id: parent ? parent.id : null };
    }
    if (auxFocused) return { action: 'aux', which: auxFocused, steal: true };
    if (!list.length) return { action: 'new' };
    const focused = list.find((w) => w.focused);
    return raise(focused || onScreen || list[0]);
}

/**
 * What to do for the focus after a reopen has shown its window, per platform. `app.focus()` is no
 * "bring the app forward" everywhere: on macOS it activates the app (with `steal`, over other apps), but on
 * Windows and Linux it focuses the app's FIRST window, which would undo the win.focus() of the window just
 * raised (Settings, or the last used one). So the app-level call is for macOS only. Resolves to
 *   {appFocus: 'steal' | 'plain' | null, windowId}
 * 'steal' = app.focus({steal: true}); 'plain' = app.focus(); windowId = a window to focus instead (or null).
 * With a dialog waiting on Windows and Linux, nothing is raised, so the dialog's parent is focused (the
 * operating system hands the focus on to the modal dialog that belongs to it); without a known parent
 * the plain app.focus() goes to the first window, which is the one that owns the dialog in a one-window app.
 */
function reopenFocus({ platform, decision }) {
    if (platform === 'darwin') return { appFocus: 'steal', windowId: null };
    if (decision.action !== 'app') return { appFocus: null, windowId: null };
    if (decision.id !== null && decision.id !== undefined) return { appFocus: null, windowId: decision.id };
    return { appFocus: 'plain', windowId: null };
}

/**
 * The folder that stands for the user's home in a test profile: with a profile set and the home still the
 * account's real one, the profile (so a test launch never makes ~/annzarro-data in the real home); a test
 * that sets its own scratch HOME or USERPROFILE keeps it. `realHome` is os.userInfo().homedir (the account
 * database on macOS and Linux, the profile directory of the token on Windows, never the HOME or
 * USERPROFILE variable), or null when it cannot be told.
 */
function profileHome({ profileDir, home, realHome, platform }) {
    if (!profileDir || !realHome) return home;
    const norm = (p) => {
        const t = String(p || '').replace(/[\\/]+$/, '');
        return platform === 'win32' ? t.replace(/\//g, '\\').toLowerCase() : t;
    };
    return norm(home) === norm(realHome) ? profileDir : home;
}

module.exports = {
    reopenFocus, profileHome, reopenAction, logInsideProfile,
    TOKEN_HEADER, SETTINGS_HEADER, TICKET_PATH, ENTER_PATH, headersWithToken, viewTarget, enterUrl,
    KEEP_RUNNING_LABEL, SHELL_SETTINGS_FILE, QUIT_PROMPT, KEEP_RUNNING_NOTICE,
    SHELL_SETTINGS_VERSION, normaliseShellSettings, afterAllClosed, trayShown, trayIconFile, trayTemplate, needsQuitPrompt, printedDialog,
    CASCADE_OFFSET_PX, DOCS_URL, RELEASES_URL, ISSUES_URL, HELP_TOPICS,
    normalisePath, samePath, routeOpen, opensLast, cascadePosition,
    docsBase, helpUrl, panelMenuTypes, menuTemplate, fileMenuItems, editMenuItems, enabledById, dockTemplate, popupPosition, isMenuKey,
};
