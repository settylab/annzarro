/**
 * The one driver of a headless run (app/headless.js `run`): the plots of an applied panel set, one at a time, each sized, staged,
 * settled, exported and unstaged. `annzarro export` calls it from Python; a page that renders in a frame of its own calls it with a
 * `resize` that sizes the frame.
 *
 *   run(doc, options, {resize, progress})
 *     doc       the panel set document to apply first (with `options.open`, as `open()` takes them; staged is forced), or null when
 *               `open()` has already applied it, which is what the command does: it checks the answer before anything is drawn
 *     options   {ids, formats, timeoutMs, open, width, height, scale, transparent}; the last four override each plot's own Export
 *               settings. `ids` default to the plots of the applied set, in layout order
 *     resize    async (width, height): make the window or frame at least this large before the plot is opened; may be absent
 *     progress  async (record) => false to stop: called once for each plot when it is finished and closed again
 *
 *   record: {panel, ok, state, message, reason, coverage, notices, rect, drawn, inputs, problems, subset, images, exportDraws, why, seconds}, `legendAbove` where the legend drawn stands above the plot, and `noYes` where the question is a computation that `--yes` does not start;
 *   `subset` is `{requested, applied, n, n_total}` (utils/subset-record.js): what the set asked of the cells shown and what the page applied; the
 *   facts from `coverage` to `problems` are `inspect([id])[id]`'s, read while the plot is open (app/headless-inspect.js; `drawn` is its facts object);
 *   `exportDraws` is how often the export drew the plot ('once'|'twice'); `reason` is why a plot that is not `ok` has no image, in the app's words. With `progress` the images are handed over there and not kept in the result.
 *   result: {status: 'success'|'timeout'|<open's status>, panels: [record], timeout: {phase, panel, waiting}, opened}
 *
 * Nothing here answers for the user: a plot that waits on a question ends as `state: 'question'` with the app's words.
 * A plot refused only because earlier plots left data in the cache is tried once more after the cache is emptied, and so is an
 * export refused for the same reason.
 */

/**
 * @param {Object} api - the functions of app/headless.js this loop is made of
 * @returns {Function} run(doc, options, hooks)
 */
export function createRun({ open, settled, sizeOf, stage, unstage, clearCache, exportPanel, inspect }) {
    return async function run(doc, options = {}, { resize = null, progress = null } = {}) {
        const { ids = null, formats = ['png'], timeoutMs = 0, open: openOptions = {}, ...overrides } = options;
        let opened = null;
        if (doc) {
            opened = await open(doc, { ...openOptions, staged: true, timeoutMs });
            if (opened.status !== 'success') return { status: opened.status, message: opened.message || '', opened, panels: [] };
        }
        const wanted = ids || ((opened && opened.plots) || []).map((p) => p.id);
        const panels = [];
        let ended = null;

        for (const id of wanted) {
            const began = performance.now();
            const record = { panel: id, ok: false, state: '', message: '', reason: '', coverage: null, notices: null, rect: null, drawn: null, inputs: null, problems: null, images: null, exportDraws: null, subset: (opened && opened.subset) || null, why: null, seconds: 0 };
            let timeout = null;
            const size = sizeOf(id, overrides);
            if (size.width && resize && !size.refused) await resize(size.width, size.height);
            const staged = size.refused ? { status: 'refused', message: size.refused } : stage(id, size.width ? { width: size.width, height: size.height, scale: size.scale || 1 } : {});
            if (staged.status !== 'success') {
                record.reason = String(staged.message || 'the panel could not be opened');
                if (size.refused) Object.assign(record, { state: 'refused', message: size.numbers || '' });
            } else {
                try {
                    let done = await settled([id], { timeoutMs });
                    if (!done.ok) timeout = { phase: 'settle', panel: id, waiting: done.waiting || [] };
                    let state = (done.panels || {})[id] || {};
                    if (!timeout && state.state === 'refused') {
                        // refused only if it is too much on its own: what earlier plots left in the cache must not count
                        const quiet = await unstage(id, { timeoutMs: timeoutMs || 60000 });
                        if (quiet.status === 'timeout') timeout = { phase: 'unstage', panel: id, waiting: quiet.waiting || [] };
                        clearCache();
                        stage(id);
                        done = await settled([id], { timeoutMs });
                        if (!done.ok) timeout = { phase: 'settle', panel: id, waiting: done.waiting || [] };
                        state = (done.panels || {})[id] || {};
                    }
                    record.state = state.state || '';
                    record.message = state.message || '';
                    if (state.noYes) record.noYes = true;
                    // what the strip under the plot states (shown of total, and why not): the plot's own value, read while it is open
                    const facts = inspect ? (inspect([id])[id] || {}) : {};
                    record.coverage = state.coverage !== undefined ? state.coverage : facts.coverage || null;
                    for (const key of ['notices', 'rect', 'drawn', 'inputs', 'problems']) record[key] = facts[key] !== undefined ? facts[key] : null;
                    if (!timeout) {
                        if (state.state !== 'ready') {
                            record.reason = String(state.message || state.state || 'not drawn');
                        } else {
                            let images = await exportPanel(id, { formats, ...overrides });
                            if (images.refused) {
                                clearCache();
                                images = await exportPanel(id, { formats, ...overrides });
                            }
                            if (images.refused || images.error) {
                                record.reason = String(images.refused || images.error);
                            } else {
                                record.ok = true;
                                record.images = Object.fromEntries(formats.filter((f) => f in images).map((f) => [f, images[f]]));
                                record.exportDraws = images.drawn || null;
                                record.why = images.why || null;
                                if (images.legendAbove) record.legendAbove = true;
                            }
                        }
                    }
                } finally {
                    const quiet = await unstage(id, { timeoutMs: timeoutMs || 60000 });
                    if (quiet.status === 'timeout') timeout = { phase: 'unstage', panel: id, waiting: quiet.waiting || [] };
                }
            }
            record.seconds = Math.round((performance.now() - began) / 10) / 100;
            if (timeout) {
                ended = timeout;
                panels.push({ ...record, images: null });
                break;
            }
            let more = true;
            if (progress) {
                more = (await progress(record)) !== false;
                record.images = null;      // handed over: the result does not hold every image of the run
            }
            panels.push(record);
            if (!more) break;
        }
        return { status: ended ? 'timeout' : 'success', panels, ...(ended ? { timeout: ended } : {}), ...(opened ? { opened } : {}) };
    };
}
