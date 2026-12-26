/**
 * Opening datasets from the desktop app: the File menu, the native dialogs,
 * drag and drop, "Open With" / double click (macOS open-file, argv elsewhere),
 * the Open Recent list. The decisions are in dataset-open-logic.js; this file
 * does the I/O. The page opens a dataset when asked through
 * `window.annzarro.openDataset(path)` (static/js/utils/dataset-state.js, the
 * desktop contract); this module never reads a dataset itself.
 *
 * Dependencies are passed in, as updates.js does:
 *   app, dialog, log
 *   registry        the window registry (windows.js): which window a call acts on is the one it names
 *                   (`win`), else the registry's target
 *   newWindow()     open a window on Welcome and return its registry entry
 *   userDataDir     where recent-datasets.json lives
 *   platform        process.platform (tests)
 *   onRecentsChanged  called when the recent list changed (the Open Recent menu is rebuilt)
 */
'use strict';

const fs = require('fs');
const path = require('path');
const logic = require('./dataset-open-logic');
const shell = require('./shell-logic');

const RECENT_FILE = 'recent-datasets.json';
// How long a call waits for the page to install window.annzarro.openDataset.
const PAGE_WAIT_MS = 30 * 1000; // contract-value-ok: how long the dataset page may take to load, not limits.levelRenewS

function createDatasetOpener(deps) {
    const { app, dialog, log, registry, newWindow, userDataDir, onRecentsChanged } = deps;
    const recentsChanged = () => { if (onRecentsChanged) onRecentsChanged(); };
    const platform = deps.platform || process.platform;
    const recentFile = path.join(userDataDir, RECENT_FILE);
    let recents = [];

    /** The window a call acts on: the one it names, else the target; null when there is none. */
    const winOf = (win) => {
        if (win && !win.isDestroyed()) return win;
        const t = registry.target();
        return t && !t.win.isDestroyed() ? t.win : null;
    };
    const entryOf = (win) => (win ? registry.fromSender(win.webContents) : null);

    /** The paths a window's queue releases once its page can open them. */
    function flushQueued(entry, paths) {
        const { path: first, extra } = logic.pickOpenTarget(paths);
        if (!entry.win || entry.win.isDestroyed()) return;
        openFirst(first, extra, entry.win)
            .catch((err) => log.error(`Opening ${first} failed: ${err.message}`))
            .finally(() => { if (entry.claim === first) entry.claim = null; });
    }

    function focusWindow(win) {
        if (!win || win.isDestroyed()) return;
        if (win.isMinimized()) win.restore();
        win.show();
        win.focus();
    }

    // ── Recent list ──────────────────────────────────────────────────────

    function loadRecents() {
        try {
            recents = logic.parseRecents(fs.readFileSync(recentFile, 'utf8'));
        } catch (err) {
            recents = [];
        }
    }

    function saveRecents() {
        try {
            fs.mkdirSync(path.dirname(recentFile), { recursive: true });
            fs.writeFileSync(recentFile, logic.serializeRecents(recents));
        } catch (err) {
            log.warn(`Could not save the recent datasets: ${err.message}`);
        }
    }

    function noteOpened(p) {
        // The dialog's own open and the page's report of it (datasetOpened) both land here
        if (recents[0] === p) return;
        recents = logic.addRecent(recents, p);
        saveRecents();
        app.addRecentDocument(p);
        recentsChanged();
    }

    /**
     * The page reports the dataset it has open (opened from the page itself, a
     * restored session ...): a local dataset joins the recent list and the
     * proxy icon; a remote one or none clears the icon. Validated here as for
     * the dialog. Returns whether the path was recorded.
     */
    function datasetOpened(p, win) {
        const entry = entryOf(win);
        if (entry) registry.setDataset(entry.id, p);
        if (typeof p !== 'string' || !p || /^[a-z][a-z0-9+.-]*:\/\//i.test(p)) {
            setRepresented(null, win);
            return false;
        }
        const cls = logic.classifyPath(p, fs, path.join);
        if (!logic.isRecordable(cls)) {
            setRepresented(null, win);
            return false;
        }
        noteOpened(cls.path);
        setRepresented(cls.path, win);
        return true;
    }

    function forget(p) {
        recents = logic.removeRecent(recents, p);
        saveRecents();
        recentsChanged();
    }

    function clearRecents() {
        recents = [];
        saveRecents();
        app.clearRecentDocuments();
        recentsChanged();
    }

    // ── Talking to the page ──────────────────────────────────────────────

    /** Run `window.annzarro.openDataset(path)` in the page; it never rejects. */
    async function openInPage(p, window) {
        const win = winOf(window);
        if (!win) return { ok: false, error: 'There is no window to open it in.' };
        const code = `(async () => {
            const t = Date.now();
            while (!(window.annzarro && window.annzarro.openDataset)) {
                if (Date.now() - t > ${PAGE_WAIT_MS}) return { ok: false, error: 'The page did not start.' };
                await new Promise((r) => setTimeout(r, 100));
            }
            return window.annzarro.openDataset(${JSON.stringify(p)});
        })()`;
        try {
            return await win.webContents.executeJavaScript(code);
        } catch (err) {
            return { ok: false, error: err.message };
        }
    }

    /**
     * Ask the page to open its dataset browser, optionally on a folder. Both
     * ways the page can listen: the IPC event behind window.api.onMenuOpenDataset
     * and the DOM event 'annzarro:open-dataset-browser' (cancelable; detail.path
     * is the folder). Resolves to whether a page listener took the event.
     */
    async function openBrowser(folder = null, window = null) {
        const win = winOf(window);
        if (!win) return false;
        win.webContents.send('app:menu-open-dataset', folder);
        const detail = JSON.stringify({ path: folder });
        try {
            return await win.webContents.executeJavaScript(`(() => {
                const e = new CustomEvent('annzarro:open-dataset-browser', { detail: ${detail}, cancelable: true });
                document.dispatchEvent(e);
                return e.defaultPrevented;
            })()`);
        } catch (err) {
            return false;
        }
    }

    /**
     * Run a command of the page's menu bridge, `window.annzarro.run(command, arg)` (static/js/main.js), and resolve to whether
     * the page took it. The script runs as from a user gesture, so a clipboard write or a file dialog is allowed; it waits for a
     * page that is still loading to install the bridge. Never rejects.
     */
    async function run(command, arg = null, window = null) {
        const win = winOf(window);
        if (!win) return false;
        const code = `(async () => {
            const t = Date.now();
            while (!(window.annzarro && window.annzarro.run)) {
                if (Date.now() - t > ${PAGE_WAIT_MS}) return false;
                await new Promise((r) => setTimeout(r, 100));
            }
            return window.annzarro.run(${JSON.stringify(command)}, ${JSON.stringify(arg === undefined ? null : arg)});
        })()`;
        try {
            return Boolean(await win.webContents.executeJavaScript(code, true));
        } catch (err) {
            log.warn(`The page did not take ${command}: ${err.message}`);
            return false;
        }
    }

    /** Resolve once the page of a window has installed its desktop contract (openDataset, openLink ...); false after PAGE_WAIT_MS. */
    async function waitForPage(window = null) {
        const win = winOf(window);
        if (!win) return false;
        try {
            return Boolean(await win.webContents.executeJavaScript(`(async () => {
                const t = Date.now();
                while (!(window.annzarro && window.annzarro.openDataset)) {
                    if (Date.now() - t > ${PAGE_WAIT_MS}) return false;
                    await new Promise((r) => setTimeout(r, 100));
                }
                return true;
            })()`));
        } catch (err) {
            return false;
        }
    }

    /** Ask the page to show its Open link dialog (File > Open Link...). Resolves to whether the page had one to show. */
    async function openLinkDialog(window = null) {
        const win = winOf(window);
        if (!win) return false;
        try {
            return await win.webContents.executeJavaScript(`(() => {
                if (!(window.annzarro && window.annzarro.openLink)) return false;
                window.annzarro.openLink();
                return true;
            })()`);
        } catch (err) {
            return false;
        }
    }

    /**
     * Ask the page to take an Edit menu item (a cancelable DOM event, `name`, with `detail`); true when it did. When it does not,
     * `fallback` is the native command of the focused field or selection, as the standard Edit menu did. The script runs as from a user
     * gesture, since the menu click is one (the clipboard write of a plot copy needs it).
     */
    async function editAsk(name, detail, fallback) {
        const win = winOf(null);
        if (!win) return false;
        let took = false;
        try {
            took = await win.webContents.executeJavaScript(`(() => {
                const e = new CustomEvent(${JSON.stringify(name)}, { detail: ${JSON.stringify(detail)}, cancelable: true });
                document.dispatchEvent(e);
                return e.defaultPrevented;
            })()`, true);
        } catch (err) {
            took = false;
        }
        if (!took) fallback(win.webContents);
        return took;
    }

    /** Edit > Undo or Redo: the view's (the page's 'annzarro:edit-step', static/js/app/undo-controls.js) else the field's own. */
    const editStep = (which) => editAsk('annzarro:edit-step', which, (web) => (which === 'undo' ? web.undo() : web.redo()));
    /** Edit > Copy: the current panel's plot (the page's 'annzarro:edit-copy', static/js/app/copy-controls.js) else the native copy. */
    const editCopy = () => editAsk('annzarro:edit-copy', null, (web) => web.copy());
    /** File > Agents...: the page opens its Agents panel (the page's 'annzarro:open-agents', static/js/agents/boot.js). */
    const openAgents = () => editAsk('annzarro:open-agents', null, () => {});

    /** Say something to the user: a toast in the page if it has window.annzarro.notify, else a message box. */
    async function tell(message, window = null) {
        const win = winOf(window);
        log.info(`Told the user: ${message}`);
        if (win) {
            try {
                if (await win.webContents.executeJavaScript(logic.notifyScript(message))) return;
            } catch (err) {
                // fall through to the message box
            }
        }
        const options = { type: 'info', message, buttons: ['OK'] };
        const shown = win ? dialog.showMessageBox(win, options) : dialog.showMessageBox(options);
        shown.catch(() => {});
    }

    function setRepresented(p, window = null) {
        const win = winOf(window);
        if (platform !== 'darwin' || !win) return;
        win.setRepresentedFilename(p || '');
    }

    // ── Opening ──────────────────────────────────────────────────────────

    /**
     * Validate a local path and have the page open it. Returns
     * {path, kind, result} (result: what the page answered) or, for a path
     * that is refused, {path, kind, error}. A plain folder goes to the
     * browser as a place when the page supports that.
     *   opts.allowFolder  a plain folder is a place to browse (the dialog),
     *                     not a mistake (a drop)
     *   opts.win          the window that opens it (default: the target); it replaces that window's dataset
     */
    async function open(p, opts = {}) {
        const win = winOf(opts.win);
        const cls = logic.classifyPath(p, fs, path.join);
        if (cls.kind === 'missing') forget(cls.path);
        if (cls.kind === 'folder' && opts.allowFolder) {
            const handled = await openBrowser(cls.path, win);
            if (handled) return { path: cls.path, kind: 'folder', result: { ok: true, path: null, status: 'browsing', error: null } };
        }
        const error = logic.refusal(cls) || (cls.kind === 'folder' ? `${logic.baseName(cls.path)} is not a zarr store. ${logic.NOT_A_DATASET}` : null);
        if (error) {
            await tell(error, win);
            return { path: cls.path, kind: cls.kind, error };
        }
        const result = await openInPage(cls.path, win);
        if (result && result.ok) {
            noteOpened(cls.path);
            setRepresented(cls.path, win);
            const entry = entryOf(win);
            if (entry) registry.setDataset(entry.id, cls.path);
        }
        return { path: cls.path, kind: cls.kind, result };
    }

    async function openFirst(first, extra, win = null) {
        const note = logic.extraNotice(first, extra);
        if (note) await tell(note, win);
        return open(first, { win });
    }

    /** One native dialog: `which` is 'h5ad', 'zarr' or undefined (macOS: either). */
    async function openDialog(which, window = null) {
        const win = winOf(window);
        const options = logic.dialogOptions(which, platform);
        const picked = win
            ? await dialog.showOpenDialog(win, options)
            : await dialog.showOpenDialog(options);
        if (picked.canceled || !picked.filePaths.length) return null;
        return open(picked.filePaths[0], { allowFolder: true, win });
    }

    /** Items dropped on the window: the first openable one; say if there were more. */
    async function openDropped(paths, win = null) {
        const list = (paths || []).filter((p) => typeof p === 'string' && p);
        if (!list.length) return null;
        const openable = list.find((p) => ['zarr', 'h5ad'].includes(logic.classifyPath(p, fs, path.join).kind));
        const first = openable || list[0];
        return openFirst(first, list.length - 1, win);
    }

    /**
     * Paths from outside (open-file, argv, a second launch, Open Recent): the window they open in comes
     * from shell-logic.routeOpen. The window may be new or still loading; its queue holds the paths until
     * its page can open them. Several paths at once go to one window (the first opens, the rest are noted).
     */
    function openFromOs(paths) {
        const list = [].concat(paths).filter(Boolean);
        const { path: first } = logic.pickOpenTarget(list);
        if (!first) return;
        const target = registry.target();
        const route = shell.routeOpen({
            windows: registry.routing(),
            targetId: target ? target.id : null,
            path: first,
            platform,
        });
        if (route.action === 'focus') {
            const entry = registry.get(route.id);
            if (entry) focusWindow(entry.win);
            return;
        }
        const entry = route.action === 'use' ? registry.get(route.id) : newWindow();
        if (!entry) return;
        entry.claim = first;
        focusWindow(entry.win);
        entry.queue.push(list);
    }

    /** Re-read the open dataset through the page's own refresh control. */
    async function refreshDataset(window = null) {
        const win = winOf(window);
        if (!win) return;
        await win.webContents.executeJavaScript(
            "(() => { const b = document.getElementById('refresh-dataset'); if (b) b.click(); })()").catch(() => {});
    }

    function start() {
        loadRecents();
    }

    return {
        start,
        open,
        openDialog,
        openDropped,
        openFromOs,
        datasetOpened,
        openBrowser,
        refreshDataset,
        setRepresented,
        flushQueued,
        focusWindow,
        openLinkDialog,
        editStep,
        editCopy,
        openAgents,
        clearRecents,
        run,
        waitForPage,
        markPageReady: (entry) => {
            registry.setReady(entry, true);
            entry.queue.markReady();
        },
        markPageBusy: (entry) => {
            registry.setReady(entry, false);
            entry.queue.markBusy();
            registry.setDataset(entry.id, null);
            setRepresented(null, entry.win);
        },
        get recents() { return recents.slice(); },
    };
}

module.exports = { createDatasetOpener, RECENT_FILE };
