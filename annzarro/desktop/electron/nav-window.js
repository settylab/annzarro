/**
 * Back and Forward of the desktop windows: reads each window's own navigation history (webContents.navigationHistory),
 * moves it only where nav-logic allows, and listens for the ways to ask: the View menu (menu.js), the mouse's back and forward
 * buttons (Windows: app-command; macOS, Linux: the page's buttons 3 and 4, preload.js), the macOS swipe.
 *
 *   createNav({registry, getServerUrl, log, onChange})
 *   attach(entry)               listen on a window (createWindow)
 *   state(entry)                {canBack, canForward} of that window; false, false without one
 *   go(entry, dir)              Back (-1) or Forward (1); resolves whether it moved
 *   settle(entry, length)       resolves once the history holds `length` entries, or after a short wait (a pushState in flight)
 */
'use strict';

const logic = require('./nav-logic');

const SETTLE_MS = 300; // contract-value-ok: milliseconds to wait for a history entry, not limits.unlockKeyS

function createNav({ registry, getServerUrl, log, onChange }) {
    const history = (entry) => (entry && entry.webContents && !entry.webContents.isDestroyed() ? entry.webContents.navigationHistory : null);

    function state(entry) {
        const h = history(entry);
        if (!h) return { canBack: false, canForward: false };
        return logic.navState(h.getAllEntries(), h.getActiveIndex(), getServerUrl());
    }

    function go(entry, dir) {
        const h = history(entry);
        if (!h || entry.win.isDestroyed()) return false;
        if (!logic.canStep(h.getAllEntries(), h.getActiveIndex(), dir, getServerUrl())) return false;
        h.goToIndex(h.getActiveIndex() + dir);
        return true;
    }

    async function settle(entry, length) {
        const h = history(entry);
        const end = Date.now() + SETTLE_MS;
        while (h && Number.isInteger(length) && h.length() < length && Date.now() < end) {
            await new Promise((resolve) => setTimeout(resolve, 20));
        }
        return state(entry);
    }

    function attach(entry) {
        const { win, webContents } = entry;
        const changed = () => { if (onChange) onChange(); };
        webContents.on('did-navigate', changed);
        webContents.on('did-navigate-in-page', changed);
        webContents.on('did-finish-load', changed);
        // Windows: the mouse's back and forward buttons, the keyboard's browser keys
        win.on('app-command', (event, command) => {
            if (command === 'browser-backward') go(entry, logic.BACK);
            else if (command === 'browser-forward') go(entry, logic.FORWARD);
        });
        // macOS: the swipe; Electron reports the direction as NSEvent does, where a 'left' swipe is Back
        win.on('swipe', (event, direction) => {
            if (direction === 'left') go(entry, logic.BACK);
            else if (direction === 'right') go(entry, logic.FORWARD);
        });
        if (log) log.debug(`navigation listening on window ${entry.id}`);
    }

    return { attach, state, go, settle, target: () => registry.target() };
}

module.exports = { createNav, SETTLE_MS };
