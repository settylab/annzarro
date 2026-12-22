#!/usr/bin/env node
/**
 * What a window of a built AnnZarro app starts on.
 *
 *   node test/new-window.js <app executable> <dataset to copy>
 *
 * 1. The first window opens a dataset; File > New Window starts on Welcome, with nothing open and no way back.
 * 2. The first dataset chosen in the new window is no switch: its back button stays hidden, and the first window keeps its dataset.
 * 3. The app started again, in its one window, reopens the dataset opened last.
 *
 * Own profile and data folder; uses playwright-core's Electron driver. On Linux CI, run under xvfb-run.
 */
const { _electron: electron } = require('playwright-core');
const fs = require('fs');
const os = require('os');
const path = require('path');

const STEP_TIMEOUT = 90000;
const problems = [];
const check = (ok, what) => {
    console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`);
    if (!ok) problems.push(what);
};

async function ready(page) {
    page.setDefaultTimeout(STEP_TIMEOUT);
    await page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\//);
    await page.waitForFunction(() => window.annzarro && window.annzarro.ready && typeof window.annzarro.openDataset === 'function');
    await page.evaluate(() => window.annzarro.ready.then(() => true));
}

/** The dataset a window shows, its state, and whether its back button can be seen. */
const shown = (page) => page.evaluate(() => {
    const d = window.annzarro.getDataset();
    const back = document.getElementById('dataset-back');
    return { path: d.path || null, status: d.status, back: !!back && back.getClientRects().length > 0 };
});

async function open(page, dataset) {
    const result = await page.evaluate((p) => window.annzarro.openDataset(p), dataset);
    if (!result || result.ok !== true) throw new Error(`${path.basename(dataset)} did not open: ${JSON.stringify(result)}`);
    await page.waitForFunction((name) => {
        const d = window.annzarro.getDataset();
        return d.status === 'open' && d.path.endsWith(name);
    }, path.basename(dataset));
}

async function launch(exe, env) {
    const app = await electron.launch({
        executablePath: path.resolve(exe), args: process.platform === 'linux' ? ['--no-sandbox'] : [], env: { ...process.env, ...env },
    });
    const page = await app.firstWindow();
    await ready(page);
    return { app, page, proc: app.process() };
}

async function stop(run) {
    const ended = () => run.proc.exitCode !== null || run.proc.signalCode !== null;
    if (ended()) return;
    await Promise.race([run.app.close().catch(() => {}), new Promise((r) => setTimeout(r, 15000))]);
    if (!ended()) run.proc.kill();
}

async function main() {
    setTimeout(() => { console.error('new window test timed out'); process.exit(1); }, 400000).unref();
    const [exe, source] = process.argv.slice(2);
    if (!exe || !source) {
        console.error('usage: new-window.js <app executable> <dataset to copy>');
        process.exit(2);
    }
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'annzarro-newwin-'));
    const data = path.join(tmp, 'data');
    const [one, two] = ['one.zarr', 'two.zarr'].map((name) => path.join(data, name));
    for (const copy of [one, two]) fs.cpSync(path.resolve(source), copy, { recursive: true });
    const env = { ANNZARRO_DESKTOP_USER_DATA: path.join(tmp, 'profile'), ANNZARRO_DESKTOP_DATA_DIR: data };
    let run = null;
    try {
        run = await launch(exe, env);
        const first = run.page;
        await open(first, one);
        const opened = run.app.waitForEvent('window', { timeout: STEP_TIMEOUT });
        await run.app.evaluate(({ Menu }) => Menu.getApplicationMenu().getMenuItemById('new-window').click());
        const second = await opened;
        await ready(second);
        let state = await shown(second);
        check(!state.path && state.status !== 'open' && state.status !== 'opening', `a new window has nothing open (${JSON.stringify(state)})`);
        check(await second.locator('.welcome-open-dataset').first().isVisible(), 'it shows Welcome');
        check(!state.back, 'and no way back to the dataset of the other window');

        await open(second, two);
        state = await shown(second);
        check(!state.back, 'the first dataset chosen there offers no way back either');
        state = await shown(first);
        check(state.status === 'open' && state.path.endsWith('one.zarr'), 'the first window keeps its dataset');
        await stop(run);

        run = await launch(exe, env);
        await run.page.waitForFunction(() => window.annzarro.getDataset().status === 'open');
        state = await shown(run.page);
        check(state.path.endsWith('two.zarr'), `the app started again reopens the dataset opened last (${path.basename(state.path)})`);
    } catch (err) {
        problems.push(String((err && err.message) || err).split('\n').slice(0, 3).join(' '));
        console.error(err);
    } finally {
        if (run) await stop(run);
        fs.rmSync(tmp, { recursive: true, force: true });
    }
    if (problems.length) {
        console.log(`new window test FAILED:\n  ${problems.join('\n  ')}`);
        process.exit(1);
    }
    console.log('new window test passed');
}

main().catch((err) => {
    console.error(String(err).split('\n').slice(0, 3).join('\n'));
    process.exit(1);
});
