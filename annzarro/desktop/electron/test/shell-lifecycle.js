#!/usr/bin/env node
/**
 * The desktop shell of a built AnnZarro app: windows, menu commands, the token and Open in Browser.
 *
 *   node test/shell-lifecycle.js <app executable>
 *
 * 1. The server refuses a request without the token (a page and an API call), and answers the window.
 * 2. File > New Window opens a second window; both show the app.
 * 3. A menu command (Help > Keyboard Shortcuts) reaches the focused window and only that one.
 * 4. The menu button (Windows and Linux; ANNZARRO_DESKTOP_MENU=print) asks for the application menu, and F10 does the
 *    same; on macOS the button is not shown.
 * 4b. View > Back and Forward follow the window's history (a pushState makes an entry); Back at the first entry, which
 *    has only the loading page before it, does nothing.
 * 5. File > Open in Browser (ANNZARRO_DESKTOP_BROWSER=print): the printed address, followed from Node with a cookie
 *    jar, redirects (303) to the view; the page and the API then answer; the same ticket a second time is refused;
 *    the cookie on another host name is refused; the cookie never opens the ticket route.
 * 6. Closing one window leaves the other and the server.
 * 6b. A reopen (macOS `activate`, elsewhere `second-instance`) brings a minimised window back and visible, leaves the focus
 *    with the Settings window, and (macOS) opens a window when none is open. The test emits the event inside the main process, which
 *    proves the handler and the decision; it does not prove that Finder or the Dock send `activate`, or that the window comes
 *    in front of another app's windows (that needs a packaged app and a person at the screen).
 * 7. Quitting after Open in Browser asks (ANNZARRO_DESKTOP_DIALOG=print prints the prompt and answers Quit) and the app exits.
 *
 * The test needs no token: the one thing it learns about the server is its address, from the window. The token
 * is never exposed outside the app, so every request made here from Node is tokenless or uses the cookie of step 5,
 * the way a browser would. Uses playwright-core's Electron driver; on Linux CI, run under xvfb-run.
 */
const { _electron: electron } = require('playwright-core');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

const STEP_TIMEOUT = 90000;
const MAC = process.platform === 'darwin';

const problems = [];
const t0 = Date.now();
const log = (msg) => console.log(`[${((Date.now() - t0) / 1000).toFixed(1)}s] ${msg}`);
const check = (ok, what) => {
    log(`${ok ? 'ok  ' : 'FAIL'} ${what}`);
    if (!ok) problems.push(what);
};

async function until(what, fn, ms = STEP_TIMEOUT) {
    const end = Date.now() + ms;
    for (;;) {
        const value = await fn();
        if (value) return value;
        if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
        await new Promise((r) => setTimeout(r, 150));
    }
}

/** One request from Node, never following a redirect. `host` overrides the Host header (fetch cannot). */
function request(url, { method = 'GET', headers = {}, host = null } = {}) {
    return new Promise((resolve, reject) => {
        const u = new URL(url);
        const req = http.request({
            hostname: u.hostname, port: u.port, path: u.pathname + u.search, method,
            headers: { Accept: 'text/html,application/json', ...headers, ...(host ? { Host: host } : {}) },
        }, (res) => {
            const chunks = [];
            res.on('data', (c) => chunks.push(c));
            res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(chunks).toString('utf8') }));
        });
        req.setTimeout(30000, () => req.destroy(new Error(`${method} ${url} timed out`)));
        req.on('error', reject);
        req.end();
    });
}

async function menuClick(app, id) {
    return app.evaluate(({ Menu }, itemId) => {
        const item = Menu.getApplicationMenu().getMenuItemById(itemId);
        if (!item) return false;
        item.click();
        return true;
    }, id);
}

/** Make a window the focused one (an X server without a window manager may not focus it: then say so to the registry). */
async function focus(app, page) {
    const handle = await app.browserWindow(page);
    await handle.evaluate((w) => {
        w.focus();
        if (!w.isFocused()) w.emit('focus');
    });
}

async function appReady(page) {
    await page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\//);
    await page.waitForFunction(() => window.annzarro && typeof window.annzarro.run === 'function');
}

async function main() {
    setTimeout(() => { console.error('shell lifecycle test timed out'); process.exit(1); }, 600000).unref();
    const exe = process.argv[2];
    if (!exe) {
        console.error('usage: shell-lifecycle.js <app executable>');
        process.exit(2);
    }
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'annzarro-shell-'));
    const args = process.platform === 'linux' ? ['--no-sandbox'] : [];
    const app = await electron.launch({
        executablePath: path.resolve(exe),
        args,
        env: {
            ...process.env,
            ANNZARRO_DESKTOP_DATA_DIR: path.join(tmp, 'data'),
            ANNZARRO_DESKTOP_USER_DATA: path.join(tmp, 'profile'),
            ANNZARRO_DESKTOP_BROWSER: 'print',
            ANNZARRO_DESKTOP_MENU: 'print',
            ANNZARRO_DESKTOP_DIALOG: 'print',
        },
    });
    const printed = [];
    // taken once: app.process() throws once the app has exited (seen on Windows), so every later check uses this handle
    const proc = app.process();
    proc.stdout.on('data', (chunk) => {
        for (const line of String(chunk).split(/\r?\n/)) if (line.startsWith('ANNZARRO_DESKTOP_')) printed.push(line);
    });
    const exited = new Promise((resolve) => proc.once('exit', resolve));
    const printedLine = (prefix) => printed.find((l) => l.startsWith(prefix));
    process.on('unhandledRejection', () => {});

    try {
        const pageA = await app.firstWindow();
        pageA.setDefaultTimeout(STEP_TIMEOUT);
        await appReady(pageA);
        const base = new URL(pageA.url()).origin;
        log(`window A loaded from ${base}`);

        // 1. No token, no answer (a page and an API call); the window, which carries the token, is served
        const apiNo = await request(`${base}/api/v1/datasets`);
        check(apiNo.status === 403, `a tokenless API request is refused (${apiNo.status})`);
        const pageNo = await request(`${base}/`);
        check(pageNo.status === 403 && /Open in Browser/.test(pageNo.body), `a tokenless page request is refused and says to use Open in Browser (${pageNo.status})`);
        const viaWindow = await pageA.evaluate(async () => (await fetch('/api/v1/datasets')).status);
        check(viaWindow === 200, `the window's own request is answered (${viaWindow})`);

        // 2. Two windows
        check(await menuClick(app, 'new-window'), 'File > New Window exists');
        await until('a second window', () => app.windows().length >= 2);
        const pageB = app.windows().find((p) => p !== pageA);
        pageB.setDefaultTimeout(STEP_TIMEOUT);
        await appReady(pageB);
        check(app.windows().length === 2, `two windows are open (${app.windows().length})`);
        check(new URL(pageB.url()).origin === base, 'both windows show the one server');
        const answerB = await pageB.evaluate(async () => (await fetch('/api/v1/datasets')).status);
        check(answerB === 200, `window B is served (${answerB})`);

        // 3. A menu command reaches the focused window and only that one
        const shortcutsShown = (page) => page.evaluate(() => {
            const el = document.getElementById('keyboard-shortcuts-modal');
            return !!el && el.classList.contains('show');
        });
        // Close it with its own button: a key press needs the keyboard focus inside the dialog, and a window on a CI machine
        // may not have the operating system's focus, so the key would go nowhere (Esc is tested in a browser, test_page_bridge.py)
        const closeShortcuts = async (page) => {
            // a hide is ignored while the dialog fades in, so click again until it is gone
            await until('the dialog closing', async () => {
                if (!(await shortcutsShown(page))) return true;
                await page.locator('#keyboard-shortcuts-modal .modal-footer button').click({ timeout: 5000 }).catch(() => {});
                await new Promise((r) => setTimeout(r, 400));
                return !(await shortcutsShown(page));
            });
        };
        await focus(app, pageB);
        check(await menuClick(app, 'shortcuts'), 'Help > Keyboard Shortcuts exists');
        await until('Keyboard Shortcuts in window B', () => shortcutsShown(pageB));
        check(!(await shortcutsShown(pageA)), 'the focused window B took the command; window A did not');
        await closeShortcuts(pageB);
        check(!(await shortcutsShown(pageB)), 'the dialog closes with its button');
        await focus(app, pageA);
        await menuClick(app, 'shortcuts');
        await until('Keyboard Shortcuts in window A', () => shortcutsShown(pageA));
        check(!(await shortcutsShown(pageB)), 'then the focused window A took it; window B did not');
        await closeShortcuts(pageA);

        // 4. The menu button: the native menu pops up under it on Windows and Linux; macOS has a menu bar
        const button = pageA.locator('#btn-app-menu');
        if (MAC) {
            check(!(await button.isVisible()), 'the menu button is not shown on macOS');
        } else {
            await until('the menu button', () => button.isVisible());
            await button.click();
            await until('the menu popup (button)', () => printedLine('ANNZARRO_DESKTOP_MENU popup'));
            check(true, `the menu button asks for the application menu (${printedLine('ANNZARRO_DESKTOP_MENU popup')})`);
            const before = printed.filter((l) => l.startsWith('ANNZARRO_DESKTOP_MENU popup')).length;
            // the page's own key handler, reached without depending on which window the system focuses
            await pageA.evaluate(() => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'F10', bubbles: true, cancelable: true })));
            await until('the menu popup (F10)', () => printed.filter((l) => l.startsWith('ANNZARRO_DESKTOP_MENU popup')).length > before);
            check(true, 'F10 asks for it too');
        }

        // 4b. Back and Forward act on the window's own history, inside the app: the page's pushState makes an entry, the View menu's
        //     items are enabled by it, and Back at the first entry does nothing (before it are the loading page, never a place to go)
        await focus(app, pageA);
        const itemEnabled = (id) => app.evaluate(({ Menu }, itemId) => {
            const item = Menu.getApplicationMenu().getMenuItemById(itemId);
            return item ? item.enabled : null;
        }, id);
        const here = () => new URL(pageA.url()).pathname + new URL(pageA.url()).search;
        check(await itemEnabled('go-back') === false && await itemEnabled('go-forward') === false, 'Back and Forward are disabled at the first entry');
        check(await pageA.evaluate((n) => window.api.navState(n).then((r) => r.canBack), await pageA.evaluate(() => history.length)) === false, 'the page is told there is no earlier entry');
        await menuClick(app, 'go-back');
        await new Promise((r) => setTimeout(r, 500));
        check(pageA.url().startsWith(base), `Back at the first entry stays in the app (${pageA.url()})`);
        await pageA.evaluate(() => history.pushState({}, '', '/?navtest=1'));
        await until('Back enabled after a pushState', async () => (await itemEnabled('go-back')) === true);
        check(await pageA.evaluate(() => window.api.navState(history.length).then((r) => r.canBack)) === true, 'the page is told Back has somewhere to go');
        check(await menuClick(app, 'go-back'), 'View > Back exists');
        await until('Back to the first entry', () => here() === '/');
        await until('Forward enabled', async () => (await itemEnabled('go-forward')) === true && (await itemEnabled('go-back')) === false);
        await menuClick(app, 'go-forward');
        await until('Forward to the second entry', () => here() === '/?navtest=1');
        await menuClick(app, 'go-back');
        await until('Back again', () => here() === '/');
        await menuClick(app, 'go-back');
        await new Promise((r) => setTimeout(r, 500));
        check(here() === '/' && pageA.url().startsWith(base), 'a second Back does not leave the app');
        await pageA.evaluate(() => history.replaceState({}, '', '/'));

        // 5. Open in Browser: the printed address, followed as a browser would
        await focus(app, pageA);
        check(await menuClick(app, 'open-in-browser'), 'File > Open in Browser exists');
        const line = await until('the printed browser address', () => printedLine('ANNZARRO_DESKTOP_BROWSER '));
        const url = line.slice('ANNZARRO_DESKTOP_BROWSER '.length).trim();
        check(url.startsWith(`${base}/desktop/enter?`), `the browser is sent to the app's own /desktop/enter on ${base}`);
        const entered = await request(url);
        check(entered.status === 303, `the ticket is traded for a redirect (${entered.status})`);
        check(entered.headers['referrer-policy'] === 'no-referrer', 'the redirect says no-referrer');
        const cookies = [].concat(entered.headers['set-cookie'] || []);
        check(cookies.length === 1 && /HttpOnly/i.test(cookies[0]) && /SameSite=Strict/i.test(cookies[0]), `one HttpOnly SameSite=Strict cookie is set`);
        const jar = cookies.map((c) => c.split(';')[0]).join('; ');
        const next = new URL(entered.headers.location || '/', base).href;
        const viewPage = await request(next, { headers: { Cookie: jar } });
        check(viewPage.status === 200 && /<html/i.test(viewPage.body), `the cookie reaches the page (${viewPage.status})`);
        const viewApi = await request(`${base}/api/v1/datasets`, { headers: { Cookie: jar } });
        check(viewApi.status === 200, `the cookie reaches the API (${viewApi.status})`);
        const again = await request(url);
        check(again.status === 403 && !(again.headers['set-cookie'] || []).length, `the same ticket a second time is refused (${again.status})`);
        const otherHost = await request(`${base}/api/v1/datasets`, { headers: { Cookie: jar }, host: `localhost:${new URL(base).port}` });
        check(otherHost.status === 403, `the cookie on another host name is refused (${otherHost.status})`);
        const mint = await request(`${base}/api/v1/desktop/browser-ticket`, { method: 'POST', headers: { Cookie: jar } });
        check(mint.status === 403, `the cookie cannot ask for more tickets (${mint.status})`);

        // 6. Closing one window leaves the other and the server
        const closed = new Promise((resolve) => pageB.once('close', resolve));
        const handleB = await app.browserWindow(pageB);
        await handleB.evaluate((w) => w.close());
        await Promise.race([closed, new Promise((_, rej) => setTimeout(() => rej(new Error('window B did not close')), 20000))]);
        await until('one window left', () => app.windows().length === 1);
        check(app.windows()[0] === pageA, 'window A is the one left');
        check((await pageA.evaluate(() => 1 + 1)) === 2, 'window A still responds');
        const afterClose = await pageA.evaluate(async () => (await fetch('/api/v1/datasets')).status);
        check(afterClose === 200, `the server still answers window A (${afterClose})`);
        const stillRefusing = await request(`${base}/api/v1/datasets`);
        check(stillRefusing.status === 403, `and still refuses a tokenless request (${stillRefusing.status})`);

        // 6b. A reopen of the running app
        const reopen = () => app.evaluate(({ app: electronApp }) => {
            if (process.platform === 'darwin') electronApp.emit('activate', {}, false);
            else electronApp.emit('second-instance', {}, [process.execPath]);
        });
        const stateOf = (handle) => handle.evaluate((w) => ({ minimised: w.isMinimized(), visible: w.isVisible() }));
        const handleA = await app.browserWindow(pageA);
        await handleA.evaluate((w) => w.minimize());
        const minimised = await until('window A minimised', async () => (await stateOf(handleA)).minimised, 5000).catch(() => false);
        if (minimised) {
            await reopen();
            const back = await until('window A back', async () => { const st = await stateOf(handleA); return !st.minimised && st.visible; }, 10000).catch(() => false);
            check(!!back, 'a reopen restores a minimised window and shows it');
        } else {
            log('skip a reopen of a minimised window: this display cannot minimise (no window manager)');
        }
        // Settings has the focus: a reopen leaves it there and does not touch window A
        check(await menuClick(app, 'settings'), 'the Settings item exists');
        const settingsPage = await until('the Settings window', () => app.windows().find((p) => /\/desktop\/settings/.test(p.url())));
        const settingsHandle = await app.browserWindow(settingsPage);
        await settingsHandle.evaluate((w) => { w.focus(); if (!w.isFocused()) w.emit('focus'); });
        const settingsFocused = await settingsHandle.evaluate((w) => w.isFocused());
        await handleA.evaluate((w) => { w.__focusCalls = 0; const f = w.focus.bind(w); w.focus = () => { w.__focusCalls += 1; f(); }; });
        await reopen();
        if (settingsFocused) {
            check(await settingsHandle.evaluate((w) => w.isFocused()), 'a reopen keeps the focus in the Settings window');
        } else {
            log('skip the focus check: this display gave the Settings window no real focus');
        }
        check((await handleA.evaluate((w) => w.__focusCalls)) === 0, 'and does not raise window A over it');
        await settingsHandle.evaluate((w) => w.destroy());
        await until('Settings closed', () => app.windows().length === 1);
        // A dialog is up (aborted by the test itself, so it cannot hang): a reopen leaves a visible window's focus alone, and with
        // every window minimised it brings one back, or the dialog could not be reached
        const dialogUp = () => app.evaluate(({ dialog, BrowserWindow }) => {
            const ctl = new AbortController();
            global.__testDialog = ctl;
            setTimeout(() => ctl.abort(), 20000);
            // a sheet of window A: window-modal, so the main process stays free to answer
            const parent = BrowserWindow.getAllWindows().find((w) => w.webContents.getURL().includes('127.0.0.1') && !w.webContents.getURL().includes('/desktop/'));
            dialog.showMessageBox(parent, { message: 'AnnZarro test dialog', signal: ctl.signal }).catch(() => {});
        });
        const dialogDown = () => app.evaluate(() => { if (global.__testDialog) global.__testDialog.abort(); });
        await handleA.evaluate((w) => { w.__focusCalls = 0; });
        await dialogUp();
        await reopen();
        // macOS brings the app forward and touches no window; elsewhere the dialog is reached through its parent, window A (shell-logic.reopenFocus)
        const focusCalls = await handleA.evaluate((w) => w.__focusCalls);
        if (MAC) check(focusCalls === 0, 'a reopen with a dialog up does not change the focus of a visible window');
        else check(focusCalls === 1, `a reopen with a dialog up focuses the window the dialog belongs to, once (${focusCalls})`);
        await handleA.evaluate((w) => w.minimize());
        if (await until('window A minimised again', async () => (await stateOf(handleA)).minimised, 5000).catch(() => false)) {
            await reopen();
            const reached = await until('window A back for the dialog', async () => { const st = await stateOf(handleA); return !st.minimised && st.visible; }, 10000).catch(() => false);
            check(!!reached, 'with every window minimised and a dialog up, a reopen brings a window back');
        } else {
            log('skip the minimised-with-dialog check: this display cannot minimise (no window manager)');
        }
        await dialogDown();
        if (MAC) {
            // no window open: a reopen opens one (only macOS keeps the app running without a window)
            const closedA = new Promise((resolve) => pageA.once('close', resolve));
            await handleA.evaluate((w) => w.close());
            await closedA;
            await until('no window', () => app.windows().length === 0);
            await reopen();
            await until('a window after the reopen', () => app.windows().length === 1);
            check(true, 'a reopen with no window open opens one');
        }

        // 7. Quit: a browser was given access, so the app asks first; the switch answers Quit
        await app.evaluate(({ app: electronApp }) => { setTimeout(() => electronApp.quit(), 0); }).catch(() => {});
        await Promise.race([exited, new Promise((_, rej) => setTimeout(() => rej(new Error('the app did not exit after Quit')), 30000))]);
        check(!!printedLine('ANNZARRO_DESKTOP_DIALOG quit-browser-prompt'), 'quitting after Open in Browser asks first');
        check(true, 'the app exits after the prompt is answered');
    } catch (err) {
        problems.push(String(err && err.message || err).split('\n').slice(0, 3).join(' '));
        console.error(err);
    } finally {
        if (proc.exitCode === null && proc.signalCode === null) {
            await Promise.race([app.close().catch(() => {}), new Promise((r) => setTimeout(r, 15000))]);
            if (proc.exitCode === null && proc.signalCode === null) proc.kill();
        }
        fs.rmSync(tmp, { recursive: true, force: true });
    }

    if (problems.length) {
        console.log(`shell lifecycle test FAILED:\n  ${problems.join('\n  ')}`);
        process.exit(1);
    }
    console.log('shell lifecycle test passed');
}

main().catch((err) => {
    console.error(String(err).split('\n').slice(0, 3).join('\n'));
    process.exit(1);
});
