/**
 * The application menu and the Dock menu: the template is shell-logic.menuTemplate (pure); this module
 * turns it into Electron menus, runs its actions against the window the menu acts on (the registry's
 * target), keeps the enabled state in step with the windows, and pops the same menu up under the page's
 * menu button on Windows and Linux (`popup`).
 *
 * Dependencies are passed in, as updates.js does:
 *   Menu, shell, app, log
 *   registry          the window registry (windows.js)
 *   opener            the dataset opener (dataset-open.js): dialogs, recent list, the page bridge
 *   newWindow()       open a window on Welcome beside the target and return its entry
 *   openInBrowser()   File > Open in Browser
 *   setKeepRunning(on) the "Keep Running When the Window Is Closed" checkbox (Windows and Linux)
 *   openAbout()       About AnnZarro (menu): the About window, or a native dialog while the server is down
 *   openSettings()    Settings... (menu, Dock): the Settings window, or an app window with the error page while the server is down
 *   nav               the window navigation (nav-window.js): Back and Forward, and whether each can go
 *   onBuilt()         called after the application menu was replaced (the updater adds its items to the new one)
 *   platform, env     process.platform and process.env (tests)
 *
 * Environment switch for tests: ANNZARRO_DESKTOP_MENU=print makes `popup` print
 * "ANNZARRO_DESKTOP_MENU popup {"x":..,"y":..}" instead of showing the menu, since a driver cannot see a native menu.
 */
'use strict';

const shellLogic = require('./shell-logic');

function createAppMenu(deps) {
    const { Menu, shell, app, log, registry, opener, newWindow, openInBrowser, setKeepRunning, openSettings, openAbout, onBuilt, nav } = deps;
    const platform = deps.platform || process.platform;
    const env = deps.env || process.env;
    // From the server once it runs: the Refresh item and the Panel menu's types
    let canRefresh = true;
    let panelTypes = [];
    let keepRunning = Boolean(deps.keepRunning);
    // File > Agents...: while the server has agent connections on (agents-main.js)
    let agents = false;

    function state() {
        const target = registry.target();
        const { canBack, canForward } = nav && target ? nav.state(target) : {};
        return { hasWindow: registry.size > 0, hasDataset: Boolean(target && target.dataset), canBack: Boolean(canBack), canForward: Boolean(canForward) };
    }

    function template() {
        return shellLogic.menuTemplate({ platform, ...state(), recents: opener.recents, canRefresh, panelTypes, keepRunning, agents, docs: shellLogic.docsBase(app.getVersion(), app.isPackaged) });
    }

    /** A window for an item that opens one: the target once its page is up, else a new one. Resolves to its entry. */
    async function ensureWindow() {
        let entry = registry.target();
        if (!entry) entry = newWindow();
        opener.focusWindow(entry.win);
        await registry.whenReady(entry);
        await opener.waitForPage(entry.win);
        return entry;
    }

    async function dispatch(item, menuItem) {
        const target = registry.target();
        switch (item.action) {
            case 'new-window': {
                const entry = newWindow();
                opener.focusWindow(entry.win);
                return undefined;
            }
            case 'open-browser': return opener.openBrowser(null, (await ensureWindow()).win);
            case 'open-link': return opener.openLinkDialog((await ensureWindow()).win);
            case 'open-agents': await ensureWindow(); return opener.openAgents();
            case 'open-path': return opener.openDialog(undefined, (await ensureWindow()).win);
            case 'open-h5ad': return opener.openDialog('h5ad', (await ensureWindow()).win);
            case 'open-zarr': return opener.openDialog('zarr', (await ensureWindow()).win);
            case 'open-recent': return opener.openFromOs(item.path);
            case 'clear-recent': return opener.clearRecents();
            case 'refresh': return opener.refreshDataset(target && target.win);
            case 'nav-back': return target && nav ? nav.go(target, -1) : false;
            case 'nav-forward': return target && nav ? nav.go(target, 1) : false;
            case 'edit-undo': return opener.editStep('undo');
            case 'edit-redo': return opener.editStep('redo');
            case 'edit-copy': return opener.editCopy();
            case 'run': {
                const entry = item.opens ? await ensureWindow() : target;
                return entry ? opener.run(item.command, item.arg, entry.win) : false;
            }
            case 'open-url': return shell.openExternal(item.url);
            case 'open-in-browser': return openInBrowser();
            case 'open-settings': return openSettings();
            case 'open-about': return openAbout();
            case 'toggle-keep-running': return setKeepRunning(Boolean(menuItem && menuItem.checked));
            default: throw new Error(`no action ${item.action}`);
        }
    }

    /** Descriptors from shell-logic become Electron menu items. */
    function toElectron(items) {
        return items.map((item) => {
            const out = { ...item };
            if (item.submenu) out.submenu = toElectron(item.submenu);
            if (item.action) {
                out.click = (menuItem) => {
                    Promise.resolve(dispatch(item, menuItem)).catch((err) => log.error(`${item.action} failed: ${err.message}`));
                };
                delete out.action;
            }
            return out;
        });
    }

    /** Replace the application menu (the recent list, the Refresh setting or the panel types changed). */
    function build() {
        Menu.setApplicationMenu(Menu.buildFromTemplate(toElectron(template())));
        if (onBuilt) onBuilt();
    }

    /** A window opened, closed, took focus or changed its dataset: set the enabled flags of the built menu in place. */
    function update() {
        const menu = Menu.getApplicationMenu();
        if (!menu) return;
        const flags = shellLogic.enabledById(template());
        for (const [id, enabled] of Object.entries(flags)) {
            const item = menu.getMenuItemById(id);
            if (item && item.enabled !== enabled) item.enabled = enabled;
        }
    }

    function buildDock() {
        if (platform !== 'darwin' || !app.dock) return;
        app.dock.setMenu(Menu.buildFromTemplate(toElectron(shellLogic.dockTemplate())));
    }

    /**
     * Pop the application menu up under the page's menu button, on Windows and Linux (`rect` is the button's box in
     * window coordinates; with none, the top left of the window). Resolves to whether it was shown.
     */
    function popup(win, rect) {
        if (platform === 'darwin' || !win || win.isDestroyed()) return false;
        const position = shellLogic.popupPosition(rect);
        if (env.ANNZARRO_DESKTOP_MENU === 'print') {
            console.log(`ANNZARRO_DESKTOP_MENU popup ${JSON.stringify(position)}`);
            return true;
        }
        const menu = Menu.getApplicationMenu();
        if (!menu) return false;
        menu.popup({ window: win, x: position.x, y: position.y });
        return true;
    }

    function start() {
        build();
        buildDock();
    }

    return {
        start, build, update, popup, template,
        setCanRefresh(value) {
            const next = value !== false;
            if (next === canRefresh) return;
            canRefresh = next;
            build();
        },
        /** The setting changed (the tray's checkbox, or the menu's own): show it in the File menu. */
        setKeepRunning(on) {
            const next = Boolean(on);
            if (next === keepRunning) return;
            keepRunning = next;
            build();
        },
        /** File > Agents... is there while the server has agent connections on. */
        setAgents(value) {
            const next = Boolean(value);
            if (next === agents) return;
            agents = next;
            build();
        },
        setPanelTypes(types) {
            panelTypes = Array.isArray(types) ? types : [];
            build();
        },
    };
}

module.exports = { createAppMenu };
