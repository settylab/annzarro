#!/usr/bin/env node
/**
 * The About window of a built AnnZarro app.
 *
 *   node test/about-window.js <app executable>
 *
 * Driven like settings-window.js (playwright-core's Electron driver; on Linux CI under xvfb-run), with its own profile, state
 * folder and home folder; nothing of the real user's is read or written. ANNZARRO_DESKTOP_DIALOG=print makes the native
 * fallback print a line instead of showing a dialog.
 *
 * Launch 1 (profile A)
 *   1. About AnnZarro (the menu item) opens one About window on /desktop/about, apart from the app windows (none is added),
 *      with the running version and the About text, no dataset UI, every link marked to leave the window
 *   2. a second About raises the one that is open and opens no other
 *   3. closing it leaves the app and its app window as they were; About opens again
 *   4. killing the server closes it and About then prints the native fallback (the error page stays in the app window)
 * Launch 2 (profile B)
 *   5. with the last app window closed: macOS keeps the app, About opens with no app window and closing it keeps the app;
 *      Windows and Linux: closing the last app window with About open ends the app
 */
const { _electron: electron } = require('playwright-core');
const fs = require('fs');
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
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function until(what, fn, ms = STEP_TIMEOUT) {
    const end = Date.now() + ms;
    for (;;) {
        let value = null;
        try {
            value = await fn();
        } catch (err) {
            if (!/context|navigat|closed|detached/i.test(String(err && err.message))) throw err;
        }
        if (value) return value;
        if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
        await sleep(150);
    }
}

let scratch = null;

function dirsFor(name) {
    const dir = path.join(scratch.root, name);
    const out = { profile: path.join(dir, 'profile'), annzarroHome: path.join(dir, 'state'), home: path.join(dir, 'home') };
    for (const d of Object.values(out)) fs.mkdirSync(d, { recursive: true });
    return out;
}

/** Start the app: {app, proc, page, printed, exited}; `page` is the first app window, loaded. */
async function launch(dirs) {
    const app = await electron.launch({
        executablePath: path.resolve(scratch.exe),
        args: [...(process.env.ANNZARRO_TEST_APP_DIR ? [process.env.ANNZARRO_TEST_APP_DIR] : []), ...(process.platform === 'linux' ? ['--no-sandbox'] : [])],
        env: {
            ...process.env,
            HOME: dirs.home, USERPROFILE: dirs.home,
            ANNZARRO_DESKTOP_USER_DATA: dirs.profile, ANNZARRO_HOME: dirs.annzarroHome,
            ANNZARRO_DESKTOP_BROWSER: 'print', ANNZARRO_DESKTOP_MENU: 'print', ANNZARRO_DESKTOP_DIALOG: 'print',
        },
    });
    const printed = [];
    const proc = app.process();
    proc.stdout.on('data', (chunk) => {
        for (const line of String(chunk).split(/\r?\n/)) if (line.startsWith('ANNZARRO_DESKTOP_')) printed.push(line);
    });
    const exited = new Promise((resolve) => proc.once('exit', resolve));
    const page = await app.firstWindow();
    page.setDefaultTimeout(STEP_TIMEOUT);
    await page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\//);
    await page.waitForFunction(() => window.annzarro && typeof window.annzarro.run === 'function');
    return { app, proc, page, printed, exited };
}

const isAlive = (run) => run.proc.exitCode === null && run.proc.signalCode === null;

async function finish(run) {
    if (isAlive(run)) {
        await run.app.evaluate(({ app }) => { setTimeout(() => app.quit(), 0); }).catch(() => {});
        await Promise.race([run.exited, sleep(30000)]);
    }
    if (isAlive(run)) {
        try { run.proc.kill(); } catch (err) { /* it ended meanwhile */ }
    }
}

const isAboutPage = (page) => /\/desktop\/about(#.*)?$/.test(page.url());
const aboutPages = (run) => run.app.windows().filter(isAboutPage);
const appPages = (run) => run.app.windows().filter((p) => !isAboutPage(p));

const menuClick = (app, id) => app.evaluate(({ Menu }, itemId) => {
    const item = Menu.getApplicationMenu().getMenuItemById(itemId);
    if (!item) return false;
    item.click();
    return true;
}, id);

async function closeWindow(run, page) {
    const handle = await run.app.browserWindow(page);
    await handle.evaluate((w) => w.close());
}

/** About AnnZarro from the menu, then the loaded page. */
async function openAbout(run) {
    check(await menuClick(run.app, 'about'), 'the About AnnZarro menu item exists');
    const page = await until('the About window', () => aboutPages(run)[0]);
    page.setDefaultTimeout(STEP_TIMEOUT);
    await page.waitForSelector('#about-version');
    return page;
}

async function windowAndFallback(run) {
    const { app, page: appPage } = run;
    const before = appPages(run).length;
    const version = await appPage.evaluate(() => fetch('/api/v1/config').then((r) => r.json()).then((c) => c.annzarro_version));

    const about = await openAbout(run);
    check(aboutPages(run).length === 1, 'About opens one About window');
    check(appPages(run).length === before, 'and adds no app window');
    await until('the version', async () => (await about.locator('#about-version').innerText()).includes(version));
    check(true, `the window shows the running version (${version})`);
    check((await about.locator('body').innerText()).includes('Setty Lab'), 'it has the About text');
    check(await about.locator('#about-desktop-privacy').isVisible(), 'and the desktop privacy statement');
    check((await about.locator('.app-header, #dataset-select, #about-modal').count()) === 0, 'no dataset UI is in it');
    check((await about.locator('a:not([target="_blank"])').count()) === 0, 'every link leaves the window');
    // the window fits its content: nothing scrolls (the content is far below the height limit)
    await until('the window fitted to the content', async () => {
        await sleep(600);
        return about.evaluate(() => document.documentElement.scrollHeight <= window.innerHeight);
    });
    check(await about.evaluate(() => document.documentElement.scrollHeight <= window.innerHeight), 'the page has no vertical overflow (no scrollbar)');
    const handle = await app.browserWindow(about);
    check(await handle.evaluate((w) => w.getTitle()) === 'About AnnZarro', 'the window is titled About AnnZarro');
    const width = await handle.evaluate((w) => w.getContentSize()[0]);
    check(Math.abs(width - 480) <= 2, `and about 480 wide (${width})`);

    // 2. a second About raises the one that is open
    check(await menuClick(app, 'about'), 'About a second time');
    await sleep(1000);
    check(aboutPages(run).length === 1, 'a second About opens no second window');
    check(await handle.evaluate((w) => w.isVisible() && !w.isMinimized()), 'the one window is shown, not minimised');

    // 3. closing it changes nothing else
    await closeWindow(run, about);
    await until('the About window gone', () => aboutPages(run).length === 0);
    check(isAlive(run) && appPages(run).length === before, 'closing About leaves the app and its window');
    const again = await openAbout(run);
    check(aboutPages(run).length === 1 && Boolean(again), 'About opens again');

    // 4. the server dies: About closes, and About says the version natively
    const pid = await appPage.evaluate(async () => {
        const reply = await fetch('/api/v1/admin/health');
        return reply.ok ? ((await reply.json()).workers || [])[0].pid : null;
    });
    check(Boolean(pid), 'the server process id is known');
    const closed = again.waitForEvent('close', { timeout: STEP_TIMEOUT });
    process.kill(pid);
    await closed;
    check(aboutPages(run).length === 0, 'killing the server closes the About window');
    await until('the error page', async () => /stopped unexpectedly/.test(await appPage.locator('#errorMessage').innerText()));
    const seen = run.printed.length;
    check(await menuClick(app, 'about'), 'About with the server down');
    await until('the native fallback', () => run.printed.slice(seen).some((l) => l.startsWith('ANNZARRO_DESKTOP_DIALOG about-fallback')));
    check(aboutPages(run).length === 0 && appPages(run).length === before, 'prints the fallback and opens no window');
}

async function lastWindow(dirs) {
    // the first-close notice is a native dialog: say it was seen, so it does not hold the close
    fs.writeFileSync(path.join(dirs.profile, 'shell-settings.json'), JSON.stringify({ version: 2, keepRunning: false, keepRunningNotice: 'off' }));
    const run = await launch(dirs);
    try {
        const about = await openAbout(run);
        await closeWindow(run, run.page);
        if (MAC) {
            await until('the app window gone', () => appPages(run).length === 0);
            await sleep(1500);
            check(isAlive(run) && aboutPages(run).length === 1, 'macOS: closing the last app window leaves the app and About');
            await closeWindow(run, about);
            await until('About gone', () => aboutPages(run).length === 0);
            await sleep(1000);
            check(isAlive(run), 'macOS: closing About leaves the app (the Dock)');
            const reopened = await openAbout(run);
            check(appPages(run).length === 0 && Boolean(reopened), 'macOS: About opens with no app window open');
            await sleep(500);
            check(appPages(run).length === 0, 'and makes no app window');
        } else {
            await Promise.race([run.exited, sleep(30000)]);
            check(!isAlive(run), 'closing the last app window with About open ends the app');
        }
    } finally {
        await finish(run);
    }
}

async function section(name, fn) {
    log(`-- ${name}`);
    try {
        await fn();
    } catch (err) {
        problems.push(`${name}: ${String(err && err.message || err).split('\n').slice(0, 3).join(' ')}`);
        console.error(err);
    }
}

async function main() {
    setTimeout(() => { console.error('about window test timed out'); process.exit(1); }, 900000).unref();
    const [exe] = process.argv.slice(2);
    if (!exe) {
        console.error('usage: about-window.js <app executable>');
        process.exit(2);
    }
    process.on('unhandledRejection', () => {});
    scratch = { exe, root: fs.mkdtempSync(path.join(os.tmpdir(), 'annzarro-about-')) };
    try {
        await section('launch 1: the window, a second About, closing, the server gone', async () => {
            const run = await launch(dirsFor('profile-a'));
            try {
                await windowAndFallback(run);
            } finally {
                await finish(run);
            }
        });
        await section('launch 2: the last app window', () => lastWindow(dirsFor('profile-b')));
    } finally {
        fs.rmSync(scratch.root, { recursive: true, force: true });
    }
    if (problems.length) {
        console.log(`about window test FAILED:\n  ${problems.join('\n  ')}`);
        process.exit(1);
    }
    console.log('about window test passed');
}

main().catch((err) => {
    console.error(String(err).split('\n').slice(0, 3).join('\n'));
    process.exit(1);
});
