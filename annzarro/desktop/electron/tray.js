/**
 * The tray icon of "Keep Running When the Window Is Closed" (Windows and Linux; macOS has the Dock and no setting).
 * It shows for the whole run while the setting is on and goes when it is turned off. A click on the icon opens a window;
 * the menu has Open Window, Open in Browser, Settings, the setting and Quit AnnZarro (shell-logic.trayTemplate).
 *
 * Dependencies are passed in, as updates.js does:
 *   Tray, Menu, nativeImage   Electron modules
 *   iconDir                   the folder with the icons
 *   platform, log
 *   getKeepRunning()          the setting
 *   actions                   {openWindow(), openInBrowser(), openSettings(), setKeepRunning(on), quit()}
 *   env                       process.env (tests)
 *
 * `sync()` makes the tray match the setting (create, update the checkbox, or destroy). A desktop with no tray host (GNOME
 * without an extension) shows nothing and Electron cannot tell; starting AnnZarro again always opens a window.
 *
 * Environment switch for tests: with ANNZARRO_DESKTOP_MENU=print every `sync()` prints
 * `ANNZARRO_DESKTOP_TRAY {"want":..,"shown":..,"keepRunning":..}`, since a driver cannot see a native tray icon: `want` is what the
 * setting asks for, `shown` whether an icon exists (a Linux machine without a tray host may refuse one), `keepRunning` the checkbox.
 */
'use strict';

const path = require('path');
const shellLogic = require('./shell-logic');

function createTray(deps) {
    const { Tray, Menu, nativeImage, iconDir, log, getKeepRunning, actions } = deps;
    const platform = deps.platform || process.platform;
    const env = deps.env || process.env;
    let tray = null;

    function announce(want) {
        if (env.ANNZARRO_DESKTOP_MENU !== 'print') return;
        console.log(`ANNZARRO_DESKTOP_TRAY ${JSON.stringify({ want, shown: tray !== null, keepRunning: Boolean(getKeepRunning()) })}`);
    }

    function items() {
        return shellLogic.trayTemplate({ keepRunning: getKeepRunning() }).map((item) => {
            const out = { ...item };
            if (item.action) {
                out.click = (menuItem) => {
                    Promise.resolve().then(() => {
                        switch (item.action) {
                            case 'open-window': return actions.openWindow();
                            case 'open-in-browser': return actions.openInBrowser();
                            case 'open-settings': return actions.openSettings();
                            case 'toggle-keep-running': return actions.setKeepRunning(Boolean(menuItem && menuItem.checked));
                            case 'quit': return actions.quit();
                            default: throw new Error(`no tray action ${item.action}`);
                        }
                    }).catch((err) => log.error(`Tray ${item.action} failed: ${err.message}`));
                };
                delete out.action;
            }
            return out;
        });
    }

    function sync() {
        const want = shellLogic.trayShown({ platform, keepRunning: getKeepRunning() });
        if (!want) {
            if (tray) {
                tray.destroy();
                tray = null;
            }
            announce(want);
            return;
        }
        try {
            if (!tray) {
                const image = nativeImage.createFromPath(path.join(iconDir, shellLogic.trayIconFile(platform)));
                tray = new Tray(image);
                tray.setToolTip('AnnZarro');
                // the icon itself opens a window; the menu (right click, or the platform's way) has the rest
                tray.on('click', () => {
                    Promise.resolve(actions.openWindow()).catch((err) => log.error(`Tray click failed: ${err.message}`));
                });
            }
            tray.setContextMenu(Menu.buildFromTemplate(items()));
        } catch (err) {
            log.warn(`Could not show the tray icon: ${err.message}`);
            tray = null;
        }
        announce(want);
    }

    return { sync, get shown() { return tray !== null; } };
}

module.exports = { createTray };
