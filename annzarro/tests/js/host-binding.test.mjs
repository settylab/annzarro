/**
 * One painter per host and one binding per provider (static/js/utils/host-binding.js, FX-H: browser review H3 and
 * O2, operator decision 21).
 *
 * - The painter collects the notices of EVERY provider on a host and shows the worst; a second provider's event never
 *   wipes the first one's notice, and a notice's buttons go to the provider whose notice it is.
 * - Work on its way and a question are said by the loading display (utils/wait.js): the sentence and its amount, Cancel, the
 *   count where the source has one (from stored entries, else the frame's), a band in a queue; every other state is a card.
 * - A binding keeps one record per (host, role), remakes it when the setting changes, releases it with the host, and
 *   waits for a pending value without leaving abort listeners behind.
 *
 * Run:  node --test annzarro/tests/js/host-binding.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const HB = await import('../../../static/js/utils/host-binding.js');
const SN = await import('../../../static/js/utils/source-notices.js');
const { workUnderWay } = await import('../../../static/js/utils/settle-bus.js');
/** Whether the page counts a plot as being drawn again (the work list of utils/settle-bus.js). */
const drawing = () => workUnderWay().includes('a plot to draw again');
const A = await import('../../../static/js/utils/source-actions.js');

/** The page's registry, with one provider that answers every button of a notice and records what ran. */
const ran = [];
A.actions.register({ id: 'test-all', owns: () => true, actions: Object.fromEntries(['score-cancel', 'score-compute', 'score-choose']
    .map((name) => [name, { target: (h) => h, run: () => ran.push(name) }])) });

const GROUPING = { thing: 'grouping', source: 'grouping', result: 'grouping', Computing: 'Computing', found: 'cells',
    act: { to: 'group', ing: 'grouping' } };
const SCORE = { thing: 'signature', source: 'source', result: 'score', Computing: 'Computing', progressUnit: 'genes' };

/** A fake clock and timer queue: `advance(ms)` runs what falls due. */
function fakeTime() {
    let t = 0;
    let seq = 0;
    const timers = new Map();
    return {
        now: () => t,
        setTimer: (fn, ms) => { const id = ++seq; timers.set(id, { fn, at: t + ms }); return id; },
        clearTimer: (id) => { timers.delete(id); },
        pending: () => timers.size,
        advance(ms) {
            const until = t + ms;
            for (;;) {
                const next = [...timers.entries()].sort((a, b) => a[1].at - b[1].at)[0];
                if (!next || next[1].at > until) break;
                timers.delete(next[0]);
                t = next[1].at;
                next[1].fn();
            }
            t = until;
        }
    };
}

/** A painter whose paints and says are recorded: host -> [{notice, overlay}], and what the loading display was told. */
function recordedPainter(time = fakeTime()) {
    const painted = [];
    const says = [];
    const p = HB.createPainter({ paint: (host, notice, opts) => painted.push({ host, notice, overlay: opts.overlay }),
        say: (host, say, key) => says.push({ host, say, key }) });
    return { p, painted, says, time, last: () => painted[painted.length - 1], lastSay: () => says[says.length - 1].say };
}

/** A notice source whose entries the test sets. */
function source(p, id, vocabulary) {
    const on = new Map();
    p.register({ id, entries: (host) => (on.get(host) || []).map(([role, snap]) => ({ role, snap,
        notice: SN.withTry(snap, SN.describeSource(snap, { role: role === 'color' ? 'colour' : role }, vocabulary)) })) });
    return { set: (host, list) => on.set(host, list) };
}

const host = (name = 'plot') => ({ name, isConnected: true, id: `plot-container-${name}` });

// ---------------------------------------------------------------- one painter per host (H3)

test("two providers on one host: the worst notice shows, and the other provider's event does not wipe it", () => {
    const { p, last } = recordedPainter();
    const score = source(p, 'plot-score', SCORE);
    const group = source(p, 'plot-group', GROUPING);
    const h = host();
    score.set(h, [['x', { state: 'ready', title: 'Sig', key: 'k1', values: [1] }]]);
    group.set(h, [['color', { state: 'awaiting', title: 'G1', key: 'g1', estimate: { seconds: 120 } }]]);
    p.paint(h);
    assert.equal(last().notice.state, 'awaiting');
    assert.match(last().notice.headline, /^'G1' will take about 2 minutes\./);
    assert.deepEqual(p.shownOf(h), { provider: 'plot-group', role: 'color', rec: null });
    // a score event (its handle changed, still ready): the painter paints the host again, and the grouping's notice stays
    score.set(h, [['x', { state: 'ready', title: 'Sig', key: 'k2', values: [2] }]]);
    p.paint(h);
    assert.equal(last().notice.state, 'awaiting', "a score's repaint keeps the grouping's notice");
    // the score becomes worse than the grouping: it shows, and owns the buttons
    score.set(h, [['x', { state: 'failed', title: 'Sig', key: 'k2', message: 'Gone' }]]);
    p.paint(h);
    assert.equal(last().notice.state, 'failed');
    assert.equal(p.shownOf(h).provider, 'plot-score');
    assert.equal(last().overlay, false, 'a failed x axis is said by its placeholder');
    // nothing left to say on the host: cleared
    score.set(h, []);
    group.set(h, []);
    p.paint(h);
    assert.equal(last().notice, null);
    assert.equal(p.shownOf(h), null);
});

test("a notice's button goes to the provider whose notice it is, not to the first that owns the host", () => {
    const { p } = recordedPainter();
    const score = source(p, 'plot-score', SCORE);
    const group = source(p, 'plot-group', GROUPING);
    const registry = A.actions.fresh();
    registry.routeBy((h) => { const s = p.shownOf(h); return s ? s.provider : null; });
    const ran = [];
    const provider = (id) => ({ id, owns: () => true, actions: { 'score-compute': { target: (h) => h, run: () => { ran.push(id); } } } });
    registry.register(provider('plot-score'));     // registered first: it used to answer every button
    registry.register(provider('plot-group'));
    const h = host();
    score.set(h, [['x', { state: 'ready', title: 'Sig', key: 'k', values: [1] }]]);
    group.set(h, [['color', { state: 'awaiting', title: 'G1', key: 'g', estimate: { seconds: 120 } }]]);
    p.paint(h);
    assert.equal(registry.run('score-compute', h), true);
    assert.deepEqual(ran, ['plot-group'], "the grouping's Compute computes the grouping");
    // no notice shown: the first owner answers, as before
    score.set(h, []);
    group.set(h, []);
    p.paint(h);
    registry.run('score-compute', h);
    assert.deepEqual(ran, ['plot-group', 'plot-score']);
});

test('a shown provider that does not own the host gets no button; a source id is registered once', () => {
    const { p } = recordedPainter();
    const group = source(p, 'plot-group', GROUPING);
    const registry = A.actions.fresh();
    registry.routeBy((h) => { const s = p.shownOf(h); return s ? s.provider : null; });
    registry.register({ id: 'plot-score', owns: () => true, actions: { 'score-compute': { target: (h) => h, run() {} } } });
    registry.register({ id: 'plot-group', owns: () => false, actions: { 'score-compute': { target: (h) => h, run() {} } } });
    const h = host();
    group.set(h, [['color', { state: 'awaiting', title: 'G1', key: 'g', estimate: { seconds: 120 } }]]);
    p.paint(h);
    assert.equal(registry.available('score-compute', h), false, "another provider never answers a notice that is not its own");
    assert.throws(() => p.register({ id: 'plot-group', entries: () => [] }), /already registered/);
});

// ---------------------------------------------------------------- the loading display

test('work on its way is said at once, with its amount and Cancel, and no card over the plot', () => {
    const { p, last, lastSay, says } = recordedPainter();
    const score = source(p, 'plot-score', SCORE);
    const h = host();
    score.set(h, [['color', { state: 'computing', title: 'Sig', key: 'k', estimate: { seconds: 3 }, progress: { done: 1, total: 4 } }]]);
    p.paint(h);
    assert.equal(last().overlay, false, 'the display says it, not a card');
    assert.equal(says[0].key, 'painter');
    assert.equal(lastSay().text, "Computing 'Sig'…");
    assert.equal(lastSay().detail, '1 of 4 genes');
    assert.deepEqual([lastSay().done, lastSay().total], [1, 4], 'from the count when the frame has no entries');
    assert.equal(lastSay().cancelLabel, 'Cancel');
    ran.length = 0;
    lastSay().cancel();
    assert.deepEqual(ran, ['score-cancel']);
    score.set(h, [['color', { state: 'ready', title: 'Sig', key: 'k', values: [1] }]]);
    p.paint(h);
    assert.equal(lastSay(), null, 'ready: nothing is waited for');
});

test("the stored entries win over the genes counted; a phase that counts nothing has no count, so the band moves", () => {
    const { p, lastSay } = recordedPainter();
    const score = source(p, 'plot-score', SCORE);
    const h = host();
    score.set(h, [['color', { state: 'computing', title: 'Sig', key: 'k', estimate: { seconds: 2 },
        progress: { done: 61, total: 200, entries_done: 300, entries_total: 1200, running_s: 10 } }]]);
    p.paint(h);
    assert.deepEqual([lastSay().done, lastSay().total], [300, 1200]);
    score.set(h, [['color', { state: 'computing', title: 'Sig', key: 'k', progress: { done: 0, total: 0, running_s: 12, stage: 'groups' } }]]);
    p.paint(h);
    assert.equal(lastSay().total, undefined, 'never 0% of nothing');
});

test('a place in the server\'s line is said in words with no count and no percentage', () => {
    const { p, last, lastSay } = recordedPainter();
    const score = source(p, 'plot-score', SCORE);
    const h = host();
    score.set(h, [['color', { state: 'computing', title: 'Sig', key: 'k', estimate: { seconds: 30 },
        progress: { done: 0, total: 200, entries_done: 0, entries_total: 1200, running_s: 0, queue: { ahead: 2, sharing: 0 } } }]]);
    p.paint(h);
    assert.equal(last().notice.state, 'queued');
    assert.equal(last().notice.headline, 'Waiting for the server: 2 computations ahead. This plot has no color.', 'the card\'s words are as they were');
    assert.equal(lastSay().text, 'Waiting for the server…');
    assert.equal(lastSay().detail, '2 computations ahead');
    assert.equal(lastSay().total, undefined);
    // the page's own limiter queue: the same, with the sentence of the job
    score.set(h, [['color', { state: 'queued', title: 'Sig', key: 'k2' }]]);
    p.paint(h);
    assert.equal(lastSay().text, "'Sig' is waiting for another score to finish…");
    assert.equal(lastSay().total, undefined);
});

test('a question is the same line: its buttons, the first one filled, and nothing that counts', () => {
    const { p, lastSay } = recordedPainter();
    const group = source(p, 'plot-group', GROUPING);
    ran.length = 0;
    const h = host();
    group.set(h, [['color', { state: 'awaiting', title: 'G1', key: 'g', estimate: { seconds: 120 } }]]);
    p.paint(h);
    assert.equal(lastSay().text, "'G1' will take about 2 minutes.");
    assert.deepEqual(lastSay().ask.map((w) => [w[0], !!w[2]]), [['Compute', true], ['Choose another', false]]);
    assert.equal(lastSay().cancel, undefined);
    assert.deepEqual(lastSay().tick, { id: 'confirm', ticked: false }, "the box that skips the question is beside it");
    lastSay().ask[0][1]();
    assert.deepEqual(ran, ['score-compute'], 'the button runs the action of the notice');
});

test('a job that waits for the page (not on screen, not started) is a line with no button, and no Cancel that would do nothing', () => {
    const { p, lastSay } = recordedPainter();
    const score = source(p, 'plot-score', SCORE);
    const h = host();
    score.set(h, [['color', { state: 'estimating', notStarted: true, title: 'Sig', key: 'k' }]]);
    p.paint(h);
    assert.deepEqual(lastSay().ask, []);
    assert.equal(lastSay().text, "'Sig' starts when it is on screen.");
});

test('a refusal or a failure is a card, not the display, and the display goes', () => {
    const { p, last, lastSay } = recordedPainter();
    const score = source(p, 'plot-score', SCORE);
    const h = host();
    score.set(h, [['color', { state: 'computing', title: 'Sig', key: 'k' }]]);
    p.paint(h);
    assert.ok(lastSay());
    score.set(h, [['color', { state: 'failed', title: 'Sig', key: 'k', message: 'Gone' }]]);
    p.paint(h);
    assert.equal(lastSay(), null);
    assert.equal(last().notice.state, 'failed');
    assert.equal(last().overlay, true, 'a card over the plot (an x or y axis has its placeholder)');
});

// ---------------------------------------------------------------- one binding per provider (O2)

/** A fake handle: its snapshot is set by the test; onChange is the binding's. */
function fakeSources() {
    const handles = [];
    return {
        handles,
        open(hostEl, role, setting, onChange) {
            const handle = { snap: { state: 'computing', title: setting.key, key: `${setting.key}:1`, progress: { done: 0, total: 0 } },
                released: false, read() { return this.snap; }, release() { this.released = true; }, sharers: () => 1,
                set(snap) { this.snap = snap; onChange(snap); } };
            handles.push(handle);
            return { sourceId: setting.key, handle };
        }
    };
}

function binding(over = {}) {
    const { p, painted, time, last } = recordedPainter();
    const src = fakeSources();
    const refreshed = [];
    const b = HB.createHostBinding({
        id: 'plot-fake', open: src.open, matches: (rec, setting) => rec.sourceId === setting.key,
        describe: (snap, ctx) => SN.describeSource(snap, ctx, GROUPING), painter: p, paintMs: 100, setTimer: time.setTimer,
        refresh: (h) => refreshed.push(h), ...over
    });
    return { b, p, painted, time, last, src, refreshed };
}

test('a binding keeps one record per (host, role), remakes it for another setting and releases it with the host', () => {
    const { b, src, p, last } = binding();
    const h = host();
    const r1 = b.recordFor(h, 'color', { key: 'G1' });
    assert.equal(b.recordFor(h, 'color', { key: 'G1' }), r1, 'the same setting: the same record');
    assert.equal(r1.panelId, 'plot');
    const r2 = b.recordFor(h, 'color', { key: 'G2' });
    assert.notEqual(r2, r1);
    assert.equal(src.handles[0].released, true, 'the old handle is released when the setting moves');
    b.recordFor(h, 'x', { key: 'G3' });
    assert.deepEqual(b.hosts(), [h]);
    b.paint(h);
    assert.equal(last().notice.state, 'computing');
    assert.equal(p.shownOf(h).provider, 'plot-fake');
    assert.equal(b.shownRecord(h).role, p.shownOf(h).role);
    b.releaseHost(h);
    assert.ok(src.handles.every(x => x.released));
    assert.deepEqual(b.hosts(), []);
    assert.equal(last().notice, null, 'the last record gone: the host says nothing');
});

test("a burst of changes is painted once; a changed value redraws the panel; a hover role says nothing over the plot", () => {
    const { b, src, painted, time, refreshed } = binding();
    const h = host();
    const rec = b.recordFor(h, 'color', { key: 'G1' });
    b.recordFor(h, 'hover:G9:mean', { key: 'G9' });
    rec.drawnKey = 'G1:0';
    const before = painted.length;
    // an edit computes while the previous groups are still shown: frames repaint the notice, the plot is not redrawn
    for (let i = 0; i < 5; i++) {
        src.handles[0].set({ state: 'updating', title: 'G1', key: 'G1:1', values: [0], shownKey: 'G1:0', progress: { done: i, total: 5 } });
    }
    time.advance(150);
    assert.equal(painted.length, before + 1, 'five frames, one paint');
    assert.equal(painted[painted.length - 1].notice.headline, "Showing the previous 'G1'. Updating.");
    assert.deepEqual(refreshed, []);
    src.handles[0].set({ state: 'ready', title: 'G1', key: 'G1:1', values: [1] });
    time.advance(50);
    assert.deepEqual(refreshed, [h], 'the plot draws the new values');
    b.paint(h);
    assert.equal(painted[painted.length - 1].notice, null, 'ready, and the hover role (computing) is not stated');
});

test('a plot whose values changed counts as being worked on until it is drawn again', () => {
    const { b, src, time, refreshed } = binding();
    const h = host();
    b.recordFor(h, 'color', { key: 'G1' }).drawnKey = 'G1:0';
    assert.equal(drawing(), false);
    src.handles[0].set({ state: 'ready', title: 'G1', key: 'G1:1', values: [1] });
    assert.deepEqual([drawing(), refreshed], [true, []], 'the values are there and the figure is still the earlier one');
    time.advance(50);
    assert.deepEqual([drawing(), refreshed], [false, [h]]);
});

test('a plot drawn without a value is drawn again when what its strip says changes, and only then', () => {
    const { b, src, time, refreshed } = binding({ stale: (rec, snap) => rec.drawnKey === null && rec.drawnKind !== SN.coverageKindOf(snap) });
    const h = host();
    const rec = b.recordFor(h, 'color', { key: 'G1' });
    rec.drawnKey = null;
    rec.drawnKind = 'pending';
    src.handles[0].set({ state: 'computing', title: 'G1', key: 'G1:1', progress: { done: 1, total: 2 } });
    time.advance(50);
    assert.deepEqual(refreshed, [], 'still on its way: the strip says the same');
    src.handles[0].set({ state: 'refused', title: 'G1', key: 'G1:1' });
    time.advance(50);
    assert.deepEqual(refreshed, [h], 'refused: "not ready yet" would be false now');
});

test('a record the host no longer reads goes at its next change', () => {
    let used = true;
    const { b, src } = binding({ stillUsed: () => used });
    const h = host();
    b.recordFor(h, 'color', { key: 'G1' });
    used = false;
    src.handles[0].set({ state: 'ready', title: 'G1', key: 'G1:1', values: [1] });
    assert.equal(src.handles[0].released, true);
    assert.equal(b.recordsOf(h).size, 0);
});

test('loadWhenReady waits on a pending value while a drawing is kept, and an abort leaves no listener behind', async () => {
    const { b, src } = binding();
    const h = { ...host(), _fullLayout: {}, data: [{}], querySelector: () => null };
    let attempts = 0;
    const load = async (quiet) => {
        attempts++;
        const rec = b.recordFor(h, 'color', { key: 'G1' });
        rec.quiet = quiet;
        const snap = rec.handle.read();
        if (snap.values) return snap.values;
        throw Object.assign(new Error('pending'), { name: 'SourceUnavailable', state: snap.state });
    };
    const got = b.loadWhenReady(load, { host: h, role: 'color' });
    await new Promise(r => setTimeout(r, 0));
    assert.equal(attempts, 1);
    src.handles[0].set({ state: 'ready', title: 'G1', key: 'G1:1', values: [7] });
    assert.deepEqual(await got, [7]);
    assert.equal(b.recordsOf(h).get('color').quiet, false);

    // an abort while waiting: rejected, and the signal holds no listener of the wait
    src.handles[0].snap = { state: 'computing', title: 'G1', key: 'G1:2' };
    const controller = new AbortController();
    let listeners = 0;
    const signal = controller.signal;
    const add = signal.addEventListener.bind(signal);
    const remove = signal.removeEventListener.bind(signal);
    signal.addEventListener = (...a) => { listeners++; add(...a); };
    signal.removeEventListener = (...a) => { listeners--; remove(...a); };
    const waiting = b.loadWhenReady(load, { host: h, role: 'color' }, signal);
    await new Promise(r => setTimeout(r, 0));
    src.handles[0].set({ state: 'computing', title: 'G1', key: 'G1:2', progress: { done: 1, total: 2 } });
    await new Promise(r => setTimeout(r, 0));
    assert.equal(listeners, 1, 'a wake removed its listener; only the current wait holds one');
    controller.abort();
    await assert.rejects(waiting, { name: 'AbortError' });
});

test('a lasting state is said at once, with no drawing to keep', async () => {
    const { b, painted } = binding();
    const h = { ...host(), querySelector: () => null };
    const load = async () => {
        const rec = b.recordFor(h, 'color', { key: 'G1' });
        rec.handle.snap = { state: 'failed', title: 'G1', key: 'G1:1', reason: 'read_busy' };
        throw Object.assign(new Error('failed'), { name: 'SourceUnavailable', state: 'failed' });
    };
    await assert.rejects(b.loadWhenReady(load, { host: h, role: 'color' }), { message: 'failed' });
    const shown = painted[painted.length - 1].notice;
    assert.equal(shown.state, 'failed');
    assert.equal(shown.text, 'The server was busy with other computations and could not start this one in time. Try again in a moment.');
    assert.deepEqual(shown.actions.map(a => a[0]), ['score-retry', 'score-open']);
});

test("the page's painter routes the page's action registry", () => {
    const h = host('routed');
    const off = HB.painter.register({ id: 'test-route', entries: (x) => (x === h ? [{ role: 'color', snap: { state: 'failed' },
        notice: SN.describeSource({ state: 'failed', title: 'R' }, {}, GROUPING) }] : []) });
    try {
        HB.painter.paint(h);
        assert.equal(HB.painter.shownOf(h).provider, 'test-route');
        assert.equal(A.actions.available('score-retry', h), false, 'no registered provider has the id: nobody else answers');
    } finally {
        off();
        HB.painter.paint(h);
    }
});

// ---------------------------------------------------------------- no release and reopen loop

/** A binding whose records notify as soon as they are opened, as a real source does (the first snapshot). */
function notifyingBinding(over = {}) {
    const inner = fakeSources();
    const open = (hostEl, role, setting, onChange) => {
        const made = inner.open(hostEl, role, setting, onChange);
        const handle = inner.handles[inner.handles.length - 1];
        queueMicrotask(() => { if (!handle.released) handle.set({ state: 'computing', title: setting.key, key: `${setting.key}:1`, progress: { done: 1, total: 2 } }); });
        return made;
    };
    return { ...binding({ open, ...over }), inner };
}

/** A load as a plot makes it: one attempt opens the record and throws while its value is pending; it gives up when it runs away. */
function pendingLoad(b, h, key) {
    const run = { attempts: 0 };
    run.load = async (quiet) => {
        if (++run.attempts > 40) throw new Error('runaway: the record was reopened over and over');
        const rec = b.recordFor(h, 'color', { key });
        rec.quiet = quiet;
        throw Object.assign(new Error('pending'), { name: 'SourceUnavailable', state: rec.handle.read().state });
    };
    return run;
}

test('a host whose config does not hold the role releases the record once, and the waiting load ends instead of reopening it', async () => {
    const { b, inner } = notifyingBinding({ stillUsed: () => false });
    const h = { ...host(), _fullLayout: {}, data: [{}], querySelector: () => null };
    const run = pendingLoad(b, h, 'G1');
    await assert.rejects(b.loadWhenReady(run.load, { host: h, role: 'color' }), { name: 'AbortError' });
    assert.ok(run.attempts <= 2, `attempts: ${run.attempts}`);
    assert.equal(inner.handles.length, run.attempts, 'one handle per attempt, none reopened by the release');
    assert.ok(inner.handles.every((x) => x.released));
    assert.equal(b.recordsOf(h).size, 0);
});

test('a host that has gone ends the waiting load with no new record', async () => {
    const { b, inner } = notifyingBinding();
    const h = { ...host(), _fullLayout: {}, data: [{}], querySelector: () => null };
    const run = pendingLoad(b, h, 'G1');
    const waiting = b.loadWhenReady(run.load, { host: h, role: 'color' });
    await new Promise((r) => setTimeout(r, 0));
    h.isConnected = false;
    inner.handles[0].set({ state: 'computing', title: 'G1', key: 'G1:2', progress: { done: 1, total: 2 } });
    await assert.rejects(waiting, { name: 'AbortError' });
    assert.ok(run.attempts <= 2, `attempts: ${run.attempts}`);
    assert.equal(b.recordsOf(h).size, 0);
});

test('a setting that moves while a load waits ends that load; only the new one reads the new record', async () => {
    const { b } = notifyingBinding();
    const h = { ...host(), _fullLayout: {}, data: [{}], querySelector: () => null };
    const first = pendingLoad(b, h, 'G1');
    const waiting = b.loadWhenReady(first.load, { host: h, role: 'color' });
    await new Promise((r) => setTimeout(r, 0));
    const second = pendingLoad(b, h, 'G2');
    const next = b.loadWhenReady(second.load, { host: h, role: 'color' });
    await assert.rejects(waiting, { name: 'AbortError' });
    assert.ok(first.attempts <= 2, `the old load: ${first.attempts}`);
    await new Promise((r) => setTimeout(r, 0));
    assert.equal(b.recordsOf(h).get('color').setting.key, 'G2');
    b.releaseHost(h);
    await assert.rejects(next, { name: 'AbortError' });
    assert.ok(second.attempts <= 3, `the new load: ${second.attempts}`);
});

test('a figure made from other values than its source has now is an earlier one, whoever drew it', () => {
    const { b, src } = binding();
    const h = { ...host(), id: 'plot-container-P' };
    const rec = b.recordFor(h, 'color', { key: 'G1' });
    const is = (want, why) => assert.equal(b.drawnFromEarlier(h), want, why);
    const value = (n) => ({ state: 'ready', title: 'G1', key: `G1:${n}`, values: [n] });
    src.handles[0].snap = value(1);
    is(false, 'nothing is drawn of it yet');
    rec.drawnKey = 'G1:1';
    is(false);
    src.handles[0].snap = value(2);
    is(true, 'the source has a newer version');
    assert.equal(b.drawnFromEarlier({ ...host(), id: 'plot-container-Q' }), false, 'another panel');
    src.handles[0].snap = { ...value(1), state: 'updating', key: 'G1:2', shownKey: 'G1:1' };
    is(false, 'on its way: the source says so itself');
    src.handles[0].snap = value(2);
    rec.drawnKey = 'G1:2';
    is(false, 'drawn');
    rec.figureKey = 'G1:1';
    is(true, 'a plot that draws its record by itself says what it drew');
});

test('a plot is said to be off screen only once its observer has reported that', (t) => {
    const saved = globalThis.IntersectionObserver;
    let report = null;
    globalThis.IntersectionObserver = class {
        constructor(fn) { report = (isIntersecting) => fn([{ isIntersecting }]); }
        observe() {}
        disconnect() {}
    };
    t.after(() => { globalThis.IntersectionObserver = saved; });
    const { p, last, time } = recordedPainter();
    const snap = { state: 'queued', title: 'Sig', key: 'k1' };
    const b = HB.createHostBinding({ id: 'plot-score', painter: p, setTimer: time.setTimer, matches: () => true,
        open: () => ({ handle: { read: () => snap, release() {}, sharers: () => 1 } }),
        describe: (now, ctx) => SN.describeSource(now, ctx, SCORE) });
    const h = host();
    b.recordFor(h, 'color', {});
    const tag = () => { const { notice } = last(); return notice && notice.tag && notice.tag.text; };
    p.paint(h);
    assert.ok(last().notice, 'the wait is said');
    assert.notEqual(tag(), 'Not on screen', 'nothing is known yet');
    report(false);
    time.advance(500);
    assert.equal(tag(), 'Not on screen', 'the first report says so, and the plot is painted again');
    report(true);
    time.advance(500);
    assert.notEqual(tag(), 'Not on screen');
});

test('a plot off screen that is not drawn from what its source has says so when it is asked for itself, and holds nobody else', () => {
    const seen = new Map(), was = globalThis.IntersectionObserver;
    globalThis.IntersectionObserver = class { constructor(fn) { this.fn = fn; } observe(h) { seen.set(h, (on) => this.fn([{ isIntersecting: on }])); } disconnect() {} };
    try {
        const { b, src } = binding(), h = host('hidden'), other = host('other');
        b.recordFor(h, 'color', { key: 'G1' }).drawnKey = 'G1:1';
        const now = { state: 'ready', title: 'G1', key: 'G1:1', values: [1] }, waits = (of) => workUnderWay(of).filter((why) => why.includes('once this plot is on screen')).length;
        src.handles[0].snap = now;
        seen.get(h)(false);
        assert.equal(waits(h), 0, 'off screen, and drawn from what its source has');
        src.handles[0].snap = { ...now, key: 'G1:2', values: [2] };
        assert.deepEqual([waits(h), waits(other), waits(null)], [1, 0, 0], 'its source has newer values, not drawn yet');
        b.recordsOf(h).get('color').drawnKey = 'G1:2';
        assert.equal(waits(h), 0, 'drawn');
        src.handles[0].snap = now;
        seen.get(h)(true);
        assert.equal(waits(h), 0, 'on screen it is the page that says it');
        b.releaseHost(h);
    } finally { globalThis.IntersectionObserver = was; }
});
