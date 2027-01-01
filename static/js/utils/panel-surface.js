/**
 * panel-surface -- the ONLY place a panel is allowed to paint.
 *
 * Every plot, every table and every empty state goes through one of the three
 * functions here, and each of them takes a `Coverage` (see
 * `static/js/utils/coverage.js`). That is what makes "say what is missing and
 * why" structural rather than a convention someone remembers to follow:
 *
 *   - `drawPlot()`      draws (Plotly.react: into the graph already there, else a
 *                       new one) and states the coverage in the status strip
 *                       under it;
 *   - `drawPlaceholder()` replaces the old `innerHTML = '<div class="alert">'`
 *                       empty states, which said "Insufficient data" and never
 *                       said why;
 *   - `renderCoverageNotice()` states it under a table, or any container.
 *
 * ## One strip per panel
 *
 * Everything a panel does not show, and why, is in ONE place: its status
 * strip, a fixed-height line under the plot ("28 of 200 cells shown · 150 not
 * in part 2 of 4 · 21 table filter") that opens on click into every reason,
 * with counts that add up and the action that undoes each. A mode that limits
 * the panel (large-plot mode) is a tag in the same strip (`setStatusTag`).
 * A plot's strip is always there, so the plot never moves when it changes.
 *
 * ## The default is loud
 *
 * A caller that passes no coverage gets `Coverage.unreported()`, which renders
 * a visible magenta "this panel does not report what it is missing" strip --
 * on screen AND in the exported image. A contributor who adds a render path and
 * forgets to describe its gaps therefore sees a defect immediately instead of
 * shipping a clean plot that lies by omission. There is no code path through
 * this module that draws silently.
 *
 * `annzarro/tests/static/test_no_silent_gap.py` keeps `Plotly.newPlot` and the
 * alert-innerHTML idiom from reappearing outside this module, so the chokepoint
 * cannot be routed around without the guard going red.
 */

import { tagHtml, tagPopHtml } from './status-tag-pop.js';
import { copyText } from './clipboard.js';
import { makeStrip } from './status-strip-element.js';
import { repaint } from './repaint.js';
import { oitTag } from './oit-status.js';
import { plotlyColorscale } from './color-scales.js';
import { Coverage, GAP, breakdown, compactCount, exactCount } from './coverage.js';
import { keepTitlesFitted } from './plot-titles.js';
import { releasePlot } from './release-plot.js';
import { forget } from './memory-guard-ui.js';
import { withShownCamera, withHomeCamera } from './scene-camera.js'; import { withClearedDepth } from './scene-clear.js'; import { withScenePoints } from './scene-points.js';
import { hoverLabel } from './plot-theme.js';
import { installGlColors } from './scattergl-calc.js';
import { withLegendInvariant, withLegendState, traceUid } from './legend-entries.js';
import { watchModebarAnchor } from './modebar-anchor.js';
import { watchBelowLegend } from './legend-below.js';
import { syncLegendColumns, watchLegendColumns, withLegendColumns } from './legend-options.js';
import { duringWork } from './settle-bus.js'; import { coverageMarginFor, fitNotice, forImage } from './notice-lines.js'; import { abortError, drawInTurn } from './load-scope.js';

/** Class of the status strip; styled in static/css/styles.css. */
const STRIP_CLASS = 'plot-status';
/** What the strip's room is called until the first draw states something: not `plot-status`, which is a strip with its text in it. */
const RESERVE_CLASS = 'plot-status-reserve';

/** Annotation colours, matched to the CSS severity palette. */
const ANNOTATION_COLOR = Object.freeze({
    notice: '#31708f',
    warning: '#8a6d3b',
    error: '#a94442',
    unreported: '#8b1d8b'
});

/** How many reason lines the exported caption carries before eliding. */
const MAX_ANNOTATION_LINES = 3;

/** Reason chips the strip shows before "details"; the rest are in the popover. */
const MAX_CHIPS = 3;

/** What undoes each kind of hidden point: [action, label]. See registerStatusActions. */
const KIND_ACTIONS = Object.freeze({
    outside: [['next-part', 'Next part'], ['subset', 'Subset…']],
    table: [['stop-table', 'Stop filtering']],
    nan: [['show-nan', 'Show NaN']], outliers: [['show-outliers', 'Show outliers']],
    'no-group': [['count-open-grouping', 'Open grouping']],
    absent: [['choose-missing', 'Choose another']],      // offered where a chooser still holds what the dataset lacks
    memory: [['subset-half', 'Half the cells'], ['subset', 'Subset\u2026'], ['close-others', 'Close other plots']]
});

function coerce(coverage, unit) {
    // The load-bearing line of this module: no coverage means "nobody said",
    // and "nobody said" is displayed, never treated as "nothing to say".
    return (coverage instanceof Coverage) ? coverage : Coverage.unreported(unit || 'values');
}

/**
 * The coverage with the cells the Color row's hidden legend entries leave undrawn. `host.__azLevelsGap` is a function returning
 * `{count, detail}` or null (plot-utilities/legend-levels.js): asked at every paint, so it is never older than the list it reads. The gap
 * is a reason of its own (`levels`); nothing is read again.
 */
function withLevelsGap(host, base) {
    const ask = host && host.__azLevelsGap;
    const gap = typeof ask === 'function' ? ask() : null;
    if (!gap || !(gap.count > 0) || typeof base.shown !== 'number' || typeof base.total !== 'number') return base;
    return new Coverage({ shown: base.shown - gap.count, total: base.total, unit: base.unit, role: base.role,
        gaps: [...base.gaps, { reason: GAP.FILTERED, detail: gap.detail, source: 'levels', count: gap.count, kind: 'levels' }] });
}

/** Paint the strip again from the coverage it holds, with the Color row's hidden legend entries counted now. */
export function restateLevelsGap(host, ask) {
    if (!host) return;
    if (ask !== undefined) host.__azLevelsGap = ask;
    if (!stripAnchor(host)) return;
    const s = stateOf(host);
    if (!s.baseCoverage) return;
    s.coverage = withLevelsGap(host, s.baseCoverage);
    paint(host);
}

function escapeHtml(s) {
    return String(s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/**
 * The strip lives AFTER `host`, as its next sibling: for a plot the host is
 * the Plotly target itself (whose children Plotly owns and wipes), so the
 * strip survives every re-render.
 */
function stripAnchor(host) {
    return (host && host.parentNode) ? host : null;
}

function stripKey(anchor) {
    return `${STRIP_CLASS}-for-${(anchor && anchor.id) || 'panel'}`;
}

/**
 * Find this panel's strip among its parent's children.
 *
 * A direct scan rather than `querySelector(':scope > ...')`: `:scope` is not
 * available in every browser this tool is opened in, and a selector that
 * silently matches nothing would leave strips stacking on every re-render
 * -- a silent failure inside the mechanism built to end silent failures.
 */
function findStrip(anchor) {
    const parent = anchor && anchor.parentNode;
    if (!parent || !parent.children) return null;
    const key = stripKey(anchor);
    for (const child of Array.from(parent.children)) {
        if (child.dataset && child.dataset.coverageFor === key) return child;
    }
    return null;
}

/** What each host's strip states: {coverage, unit, persistent, tags, open}. */
const _state = new WeakMap();

function stateOf(host) {
    let s = _state.get(host);
    if (!s) {
        s = { coverage: null, unit: 'values', persistent: false, verb: 'shown', tags: new Map(), open: null, noCount: false };
        _state.set(host, s);
    }
    return s;
}

/** Undo actions, supplied by the app (main.js); see registerStatusActions. */
let _actions = { available: () => false, run: () => {} };

/**
 * Let the app run the strip's undo actions: `available(action, host)` says
 * whether to offer one ('next-part', 'subset', 'subset-regular', 'stop-table',
 * 'show-nan', 'show-outliers', 'focus-part'), `run(action, host)` does it.
 * @param {{available: Function, run: Function}} actions
 */
export function registerStatusActions(actions) {
    _actions = actions;
    for (const strip of (typeof document !== 'undefined' && document.querySelectorAll
        ? document.querySelectorAll(`.${STRIP_CLASS}`) : [])) {
        if (strip._host) paint(strip._host);
    }
}

function actionButtons(list, host) {
    return (list || [])
        .filter(([action, , own]) => own || _actions.available(action, host))      // `own`: a button with its own function (utils/wait.js)
        .map(([action, label]) => `<button type="button" class="ps-action" data-ps-action="${escapeHtml(action)}">${escapeHtml(label)}</button>`)
        .join('');
}

/** Lists longer than this get a search box. */
const NAMES_SEARCH_AT = 50;

/**
 * Every name a gap is about (the genes a service did not know): all of them,
 * in a scrolling list, with Copy (one per line) and, when long, a search.
 */
function namesHtml(names) {
    const search = names.length > NAMES_SEARCH_AT
        ? `<input type="search" class="ps-names-find" placeholder="Search" aria-label="Find a name in the list">` : '';
    return `<div class="ps-names" data-count="${names.length}">`
        + `<div class="ps-names-tools"><button type="button" class="ps-action" data-ps-copy="1">Copy ${exactCount(names.length)}</button>`
        + `${search}<span class="ps-names-said" role="status"></span></div>`
        + `<ul class="ps-names-list">${names.map(n => `<li>${escapeHtml(n)}</li>`).join('')}</ul></div>`;
}

/** The tick "Don't ask again for this panel" (utils/ask-policy.js): `level` is what it skips, `ticked` whether it is set. */
function tickHtml(tick, ticked) {
    return `<label class="ps-tick"><input type="checkbox" data-ps-tick="${escapeHtml(tick)}"${ticked ? ' checked' : ''}> `
        + 'Don\'t ask again for this panel</label>';
}

/** What a strip with no count shows: nothing in the summary (its tags still say the state). */
const NO_COUNT = Object.freeze({ unit: '', headline: '', headlineExact: '', rows: [], notes: [], hidden: 0, total: 0 });

function stripHtml(host, s) {
    const cov = coerce(s.coverage, s.unit);
    const b = s.noCount ? NO_COUNT : breakdown(cov, { verb: s.verb });
    const unitWord = escapeHtml(b.unit);
    const verb = escapeHtml(s.verb);
    const headline = escapeHtml(b.headline).replace(` ${unitWord} ${verb}`, ` <span class="ps-unit">${unitWord} </span>${verb}`);
    const chips = [
        ...b.rows.map(r => `${compactCount(r.count)} ${r.chip}`),
        ...b.notes.map(n => n.short)
    ];
    const chipHtml = chips.slice(0, MAX_CHIPS)
        .map(c => `<span class="ps-chip">${escapeHtml(c)}</span>`).join('');
    const rows = b.rows.map(r =>
        `<tr data-kind="${escapeHtml(r.kind)}"><td class="ps-why">${escapeHtml(r.label)}${r.notes && r.notes.length ? `<ul class="ps-row-notes">${r.notes.map(n => `<li>${escapeHtml(n)}</li>`).join('')}</ul>` : ''}</td>`
        + `<td class="ps-n">${exactCount(r.count)}</td>`
        + `<td class="ps-do">${actionButtons(KIND_ACTIONS[r.kind], host)}</td></tr>`
        + (r.names && r.names.length ? `<tr class="ps-names-row"><td colspan="3">${namesHtml(r.names)}</td></tr>` : '')).join('');
    const total = b.rows.length
        ? `<tr class="ps-total"><td>Not ${verb}</td><td class="ps-n">${exactCount(b.hidden)}</td><td></td></tr>` : '';
    const notes = b.notes.length
        ? `<ul class="ps-notes">${b.notes.map(n => `<li data-reason="${escapeHtml(n.reason)}">${escapeHtml(n.label)}`
            + `${n.kind === 'memory' || n.reason === GAP.UNAVAILABLE ? ` <span class="ps-do">${actionButtons(KIND_ACTIONS[n.kind === 'memory' ? 'memory' : 'absent'], host)}</span>` : ''}</li>`).join('')}</ul>` : '';
    const title = b.hidden
        ? `Why ${exactCount(b.hidden)} of ${exactCount(b.total)} ${b.unit} are not ${s.verb}`
        : b.headlineExact;
    const hasDetail = b.rows.length || b.notes.length;
    const mainPop = hasDetail
        ? `<div class="ps-pop" data-pop="main" role="dialog" aria-label="${escapeHtml(title)}"${s.open === 'main' ? '' : ' hidden'}>`
            + `<div class="ps-pop-title">${escapeHtml(title)}</div>`
            + (rows ? `<table class="ps-rows">${rows}${total}</table>` : '')
            + notes
            + (b.rows.length > 1 ? '<div class="ps-foot">Each cell is counted once, under the first reason that applies.</div>' : '')
            + '</div>'
        : '';
    let tags = '';
    let tagPops = '';
    // the panel's own tick "Runs without asking" sits first, beside the count
    for (const [kind, tag] of [...s.tags].sort((a, b) => (b[0] === 'unasked') - (a[0] === 'unasked'))) {
        const sev = escapeHtml(tag.severity || 'notice');
        tags += tagHtml({ kind, tag, sev, open: s.open === kind, esc: escapeHtml });
        if (tag.pop) {
            tagPops += tagPopHtml({ kind, tag, open: s.open === kind, esc: escapeHtml, buttons: actionButtons(tag.pop.actions, host),
                tick: tag.pop.tick ? tickHtml(tag.pop.tick, !!tag.pop.ticked) : '' });
        }
    }
    return `<button type="button" class="ps-summary" aria-haspopup="dialog" aria-expanded="${s.open === 'main'}"`
        + `${hasDetail ? '' : ' disabled'}>`
        + `<span class="ps-text"><b class="ps-headline">${headline}</b>`
        + `<span class="ps-chips">${chipHtml}</span></span>`
        + (hasDetail ? '<span class="ps-details">details</span>' : '')
        + '</button>'
        + `<span class="ps-tags">${tags}</span>`
        + mainPop + tagPops;
}

/**
 * What the strip's live region says: the count and its reasons and the tags, as one line. A quiet tag (`quiet: true`,
 * a state that comes and goes with every pan: a large plot's preview and hold) is shown in the strip but not said.
 */
function saidText(s) {
    const cov = coerce(s.coverage, s.unit);
    const b = s.noCount ? NO_COUNT : breakdown(cov, { verb: s.verb });
    const parts = [b.headline, ...b.rows.map(r => `${compactCount(r.count)} ${r.chip}`)];
    for (const tag of s.tags.values()) if (!tag.quiet) parts.push(tag.text);
    return parts.filter(Boolean).join('. ');
}

/** Draw (or remove) the strip of `host` from its state. */
function paint(host) {
    const anchor = stripAnchor(host);
    if (!anchor) return null;
    const s = stateOf(host);
    let el = findStrip(anchor);
    const cov = coerce(s.coverage, s.unit);
    if (!s.coverage && !s.persistent) {
        if (s.reserved || (el && el.classList.contains(RESERVE_CLASS))) {
            // the room of the line, empty and out of sight, until the first draw states something (reserveStatusStrip)
            if (!el || !el._body) el = makeStrip(anchor, stripKey(anchor), el);
            el._host = host;
            el.className = RESERVE_CLASS;
            return el;
        }
        if (el) el.remove();
        return null;
    }
    if (!s.persistent && cov.isComplete && s.tags.size === 0) {
        if (el) el.remove();
        return null;
    }
    if (!el || !el._body) el = makeStrip(anchor, stripKey(anchor), el);
    el._host = host;
    const severity = cov.isComplete ? 'ok' : cov.severity;
    el.className = `${STRIP_CLASS} ${STRIP_CLASS}--${severity}`;
    el.dataset.reason = cov.isComplete ? 'ok' : cov.worstReason;
    // compared with what was written, not with innerHTML, which the browser normalises
    const html = stripHtml(host, s);
    if (el._html !== html) {
        repaint(el._body, html);
        el._html = html;
    }
    const said = saidText(s);
    if (el._said && el._said.textContent !== said) el._said.textContent = said;
    // the whole statement as text, one reason per line (for tests, logs and
    // copy); not a title: nothing about the strip pops up on hover
    el.setAttribute('data-summary', [cov.headline().replace(/ shown$/, ` ${s.verb}`), ...cov.lines()].filter(Boolean).join('\n'));
    return el;
}

/**
 * State the coverage of `host` in its status strip: one line under the plot
 * (or table) that says how many entities are shown, the main reasons for the
 * rest, and, on click, every reason with its count and what undoes it.
 *
 * Idempotent: repeated calls update the same element rather than stacking.
 * A persistent strip (a plot's) is always there, so its plot never moves when
 * the text changes; another (a table's) is removed when nothing is missing.
 *
 * @param {HTMLElement} host  The plot or table container.
 * @param {Coverage} coverage
 * @param {string} [unit]  Fallback unit when coverage is absent.
 * @param {{persistent?: boolean, verb?: string}} [opts] - `verb`: the word after the count, 'shown' unless a panel
 *   counts something else (a gene signature: "5 of 3,000 genes selected")
 * @returns {HTMLElement|null} The strip, or null when there is none.
 */
/** Make the strip's room now, empty and unseen, until the first draw states something (a plot's strip is added by it, a line late). */
export function reserveStatusStrip(host) {
    if (!stripAnchor(host)) return;
    stateOf(host).reserved = true;
    paint(host);
}

export function renderCoverageNotice(host, coverage, unit, { persistent, verb } = {}) {
    if (!stripAnchor(host)) return null;
    const s = stateOf(host);
    s.noCount = false; s.baseCoverage = coerce(coverage, unit);
    s.coverage = withLevelsGap(host, s.baseCoverage);
    s.unit = unit || s.coverage.unit;
    if (persistent !== undefined) s.persistent = persistent; if (verb) s.verb = verb;
    return paint(host);
}

/**
 * A strip with no drawing to count (a plot whose drawing was replaced by a notice or a read in progress) says no count:
 * the summary is blank and only its tags (Computing…, Refused, …) speak, until `renderCoverageNotice` states a drawing's.
 * Not "0 cells", which reads as a plot that found none.
 * @param {HTMLElement} host
 */
export function clearCoverageNotice(host) {
    if (!stripAnchor(host)) return null;
    stateOf(host).noCount = true;
    return paint(host);
}
/** What the view asks for and the drawing of `host` lacks (its color: the points are gray then), because it could not be read or the dataset does not have it, else ''. A column that is there and blank is
 * read; names that are fewer than the points are no part of the drawing. `annzarro export` makes no image of it; in the page the image says it. */
export const partUnread = (host) => { const s = stateOf(host), gap = !s.noCount && s.baseCoverage?.gaps.find((one) => (one.reason === GAP.FAILED || (one.reason === GAP.UNAVAILABLE && one.kind !== 'unmapped')) && one.source !== `${s.unit} names`); return !gap ? '' : gap.reason === GAP.FAILED ? `Some of its data could not be read. ${gap.detail || ''}`.trim() : gap.kind === 'mode' ? gap.detail : `The view asks for something that is not there: ${(gap.detail || gap.source).replace(/\.$/, '')}.${gap.hides ? '' : ' Choose another color, or none.'}`; };

/**
 * Put (or with `tag` null take away) a tag at the right of the strip: a
 * state of the panel that changes what the user can do with it, e.g.
 * large-plot mode with hover and click off. A tag with `pop` opens a popover
 * when clicked, with `pop.text` and `pop.actions` ([action, label] pairs).
 *
 * @param {HTMLElement} host
 * @param {string} kind  e.g. 'large', 'focus', 'refused'
 * @param {{text: string, title?: string, severity?: string, quiet?: boolean,
 *   pop?: {text: string, actions?: Array}}|null} tag - `quiet`: shown, but not said by the strip's live region (a state that
 *   changes on every pan)
 */
export function setStatusTag(host, kind, tag) {
    if (!stripAnchor(host)) return null;
    const s = stateOf(host);
    const before = s.tags.get(kind);
    if (!tag && !before) return findStrip(stripAnchor(host));
    if (tag && before && JSON.stringify(tag) === JSON.stringify(before)) return findStrip(stripAnchor(host));
    if (tag) s.tags.set(kind, tag); else s.tags.delete(kind);
    if (!tag && s.open === kind) s.open = null;
    return paint(host);
}

/** Tag popovers already opened by a nudge, `${panel}:${kind}`: once per session. */
const _nudged = new Set();

/**
 * The user tried something a tag says is off (a click on a large plot):
 * pulse the tag, and the first time per panel in this session also open its
 * popover. Never a toast, and never a popover on its own after the first.
 * @param {HTMLElement} host
 * @param {string} kind
 * @returns {boolean} whether the popover was opened
 */
export function nudgeStatusTag(host, kind) {
    const anchor = stripAnchor(host);
    const strip = anchor && findStrip(anchor);
    const s = _state.get(host);
    if (!strip || !s || !s.tags.has(kind)) return false;
    strip.dataset.pulses = String(Number(strip.dataset.pulses || 0) + 1);
    const tag = strip.querySelector && strip.querySelector(`.ps-tag[data-tag="${kind}"]`);
    if (tag) {
        tag.classList.remove('ps-tag--pulse');
        void tag.offsetWidth;       // restart the animation
        tag.classList.add('ps-tag--pulse');
        setTimeout(() => tag.classList.remove('ps-tag--pulse'), 700);
    }
    const key = `${anchor.id || 'panel'}:${kind}`;
    if (_nudged.has(key) || !s.tags.get(kind).pop) return false;
    _nudged.add(key);
    s.open = kind;
    paint(host);
    return true;
}

function setOpen(host, which) {
    const s = _state.get(host);
    if (!s || s.open === which) return;
    s.open = which;
    paint(host);
}

function closeAll(except = null) {
    for (const strip of document.querySelectorAll(`.${STRIP_CLASS}`)) {
        if (strip !== except && strip._host) setOpen(strip._host, null);
    }
}

/** One delegated listener for every strip: open, close, run an action. */
function wireStrips() {
    if (typeof document === 'undefined' || typeof document.addEventListener !== 'function'
        || document.__plotStatusWired) return;
    document.__plotStatusWired = true;
    // A press outside a strip closes its popovers: a press, not a click, so
    // the click a nudge opens a popover with (nudgeStatusTag) keeps it open
    document.addEventListener('pointerdown', (e) => {
        const strip = e.target.closest && e.target.closest(`.${STRIP_CLASS}`);
        closeAll(strip && strip._host ? strip : null);
    }, true);
    document.addEventListener('click', (e) => {
        // an action offered by a placeholder (drawPlaceholder's actions)
        const placeholder = e.target.closest && (e.target.closest('.filter-notice') || e.target.closest('.coverage-placeholder'));
        const placed = placeholder && e.target.closest('[data-ps-action]');
        if (placed && placeholder.parentNode) {
            _actions.run(placed.dataset.psAction, placeholder.parentNode);
            return;
        }
        const strip = e.target.closest && e.target.closest(`.${STRIP_CLASS}`);
        if (!strip || !strip._host) return;
        const host = strip._host;
        const s = stateOf(host);
        const copy = e.target.closest('[data-ps-copy]');
        if (copy) {
            const box = copy.closest('.ps-names');
            const names = [...box.querySelectorAll('.ps-names-list li')].map(li => li.textContent);
            const said = box.querySelector('.ps-names-said');
            const done = (text) => { if (said) said.textContent = text; };
            copyText(names.join('\n'))
                .then((ok) => done(ok ? `Copied ${exactCount(names.length)}` : 'Copying is not allowed here'));
            return;
        }
        const action = e.target.closest('[data-ps-action]');
        if (action) {
            setOpen(host, null);
            _actions.run(action.dataset.psAction, host);
            return;
        }
        const tag = e.target.closest('button.ps-tag');
        if (tag) { setOpen(host, s.open === tag.dataset.tag ? null : tag.dataset.tag); return; }
        if (e.target.closest('.ps-summary')) setOpen(host, s.open === 'main' ? null : 'main');
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeAll();
    });
    // the tick "Don't ask again for this panel", in a strip's pop-over or on a notice over the plot
    document.addEventListener('change', (e) => {
        const box = e.target.closest && e.target.closest('[data-ps-tick]');
        if (!box) return;
        const strip = box.closest(`.${STRIP_CLASS}`);
        const card = box.closest('.filter-notice, .az-wait');
        const host = strip && strip._host ? strip._host : (card && card.parentNode) || null;
        if (host) _actions.run(box.checked ? `ask-tick:${box.dataset.psTick}` : 'ask-again', host);
    });
    // the search of a long list of names (namesHtml)
    document.addEventListener('input', (e) => {
        const find = e.target.closest && e.target.closest('.ps-names-find');
        if (!find) return;
        const q = find.value.trim().toLowerCase();
        for (const li of find.closest('.ps-names').querySelectorAll('.ps-names-list li')) {
            li.hidden = !!q && !li.textContent.toLowerCase().includes(q);
        }
    });
}
wireStrips();

/**
 * A throwaway plot in a detached or hidden `div`, drawn to ask the graphics library something (utils/disc-canary.js): it is not a panel
 * and states no Coverage; the caller reads what it needs, then releases it (utils/release-plot.js) and removes the div.
 * @param {HTMLElement} div
 * @param {Array} traces
 * @param {Object} layout
 * @returns {Promise<Object>}
 */
export function drawScratchPlot(div, traces, layout) {
    return Plotly.newPlot(div, traces, withScenePoints(layout), { staticPlot: false });
}

/**
 * Plotly's scattergl trace module, for utils/scattergl-calc.js: Plotly exports no
 * trace modules, so a detached graph with one invisible scattergl trace is
 * drawn, read and purged. It is not a panel and states no Coverage.
 * @returns {Promise<Object>}
 */
export async function scatterglModule() {
    const div = document.createElement('div');
    try {
        await Plotly.newPlot(div, [{ type: 'scattergl', visible: false }]);
        return div._fullData && div._fullData[0] && div._fullData[0]._module;
    } finally {
        Plotly.purge(div);
    }
}

/**
 * The stops ([[t, colour], ...]) Plotly draws for a colour scale given by name
 * ('Portland') or as stops. Plotly resolves names only while it draws, so this
 * draws a one-point plot off screen and reads them back. That plot is not a
 * panel and states no Coverage, which is why it lives here and not beside its
 * caller (large-plot.js, which colours its traces with these stops).
 * @param {string|Array} scale
 * @returns {Promise<Array>}
 */
export async function resolveColorscale(scale) {
    const div = document.createElement('div');
    div.style.cssText = 'position:absolute;left:-9999px;width:40px;height:40px';
    document.body.appendChild(div);
    try {
        await Plotly.newPlot(div, [{ type: 'scatter', x: [0], y: [0], marker: { color: [0], colorscale: plotlyColorscale(scale) } }],
            { width: 40, height: 40 }, { staticPlot: true });
        return div._fullData[0].marker.colorscale;
    } finally {
        Plotly.purge(div);
        div.remove();
    }
}

/**
 * Build the Plotly layout annotation that carries the gap into EXPORTED images.
 *
 * A PNG saved from a panel must not be cleaner than the panel was: the DOM
 * notice is not captured by `Plotly.toImage`, so the same statement is placed
 * in the plot's own coordinate space as well.
 *
 * @param {Coverage} coverage
 * @returns {Object|null} A Plotly annotation, or null when nothing to say.
 */
export function coverageAnnotation(coverage) {
    const cov = coerce(coverage);
    if (cov.isComplete) return null;

    // The strip's breakdown, in the strip's words: "28 of 200 cells shown",
    // then one line per reason with its exact count
    const { severity } = cov.describe();
    const b = breakdown(cov);
    const said = [...b.rows.map(r => [r, `${exactCount(r.count)} ${r.chip}`]), ...b.notes.filter(n => n.kind !== 'points').map(n => [n, n.label])];
    // what could not be read or is not there, then what the drawing leaves out, then what the headline counts already: a small image has room for the first alone
    const wrong = ([gap]) => gap.reason === GAP.FAILED || gap.reason === GAP.UNAVAILABLE;
    const inWords = (list) => list.map(([, text]) => escapeHtml(forImage(text))), bad = inWords(said.filter(wrong)), rest = inWords(said.filter(one => !wrong(one)).sort(([a], [b]) => (b.reason === GAP.SAMPLED) - (a.reason === GAP.SAMPLED))), lines = [...bad, ...rest];
    const head = `<b>${escapeHtml(b.headlineExact)}</b>`, points = inWords(b.notes.filter(n => n.kind === 'points').map(n => [n, n.label]));
    const shown = lines.slice(0, MAX_ANNOTATION_LINES), elided = lines.length - shown.length;
    if (elided > 0) shown.push(`...and ${elided} more`);

    const text = [head, ...shown, ...points].filter(Boolean).join('<br>');

    return {
        // Tagged so the plot code can find and replace its own annotation
        // without disturbing any annotation a future feature may add.
        name: 'coverage-notice',
        text,
        // for an image too low for all of it: nothing else says the points left out, the headline has the cells
        ...(points.length && { low: [head, ...bad, ...points, ...rest].join('<br>') }),
        // Hidden on screen, where the status strip under the plot says it
        // (a box over the plot covered points), and
        // shown only while an image is exported (exportWithCoverage). Placed
        // above the plotting area, right-aligned, in the top margin.
        visible: false,
        xref: 'paper', yref: 'paper',
        x: 1, y: 1,
        xanchor: 'right', yanchor: 'bottom',
        yshift: 4,
        showarrow: false,
        align: 'left',
        font: { size: 11, color: ANNOTATION_COLOR[severity] || '#8a6d3b' },
        bgcolor: 'rgba(255,255,255,0.82)',
        bordercolor: ANNOTATION_COLOR[severity] || '#8a6d3b',
        borderwidth: 1,
        borderpad: 4
    };
}

/**
 * Fold the coverage annotation into a Plotly layout, replacing any previous one.
 * Exported so incremental-update paths (`Plotly.relayout`) can restate the gap
 * without going through a full re-plot.
 */
export function withCoverageAnnotation(layout, coverage) {
    const next = { ...(layout || {}) };
    const kept = (next.annotations || []).filter(a => !a || a.name !== 'coverage-notice');
    const ann = coverageAnnotation(coverage);
    next.annotations = ann ? [...kept, ann] : kept;
    return next;
}

/**
 * A large plot in a gesture preview draws in full now: a preview frame is never read into an image
 * (panels/plot-utilities/gesture-lod-host.js). Every reader of a plot's canvases calls this first.
 * @param {HTMLElement} gd
 */
export function settleGesturePreview(gd) {
    if (gd && gd.__azLod && typeof gd.__azLod.settle === 'function') gd.__azLod.settle();
}

/**
 * Run an image export with the coverage annotation shown (and room made for
 * it above the plot), then hide it again: an exported PNG must not be
 * cleaner than the panel, but on screen the banner already says it.
 * @param {HTMLElement} gd
 * @param {() => Promise<*>} exportFn - e.g. () => Plotly.downloadImage(gd, opts)
 */
export async function exportWithCoverage(gd, exportFn) {
    settleGesturePreview(gd);
    const place = () => ((gd && gd.layout && gd.layout.annotations) || []).findIndex(a => a && a.name === 'coverage-notice');
    const i = place();
    if (i < 0 || typeof Plotly === 'undefined') return exportFn();
    const { t, own: top = t } = gd.layout.margin || {}, prevTop = top ?? undefined, full = gd._fullLayout || {}, own = gd.layout.annotations[i].whole || gd.layout.annotations[i].text;     // another image under way has its marks there
    const notice = fitNotice(gd.layout.annotations[i], full.width || 1200, full.margin && full.margin.r, full.height || 800), needed = coverageMarginFor(notice);
    const show = { [`annotations[${i}].visible`]: true, [`annotations[${i}].text`]: notice.text };
    if (!(prevTop >= needed)) show['margin.t'] = needed;
    await Plotly.relayout(gd, show);
    const shown = gd.layout.annotations[place()], margin = gd.layout.margin;       // an image of another size fits the notice anew (plot-export.js)
    if (shown && margin) { shown.whole = own; margin.own = prevTop ?? null; }
    try {
        return await exportFn();
    } finally {
        // the plot may have been closed (no layout) or drawn anew meanwhile: only what was set here goes back
        const now = place(); if (now >= 0) delete gd.layout.annotations[now].whole; if (gd.layout && gd.layout.margin) delete gd.layout.margin.own;
        const hide = now < 0 ? {} : { [`annotations[${now}].visible`]: false, ...(notice.text !== own && gd.layout.annotations[now].text === notice.text && { [`annotations[${now}].text`]: own }) };
        if ('margin.t' in show && gd.layout && gd.layout.margin && gd.layout.margin.t === needed) hide['margin.t'] = prevTop === undefined ? null : prevTop;
        if (Object.keys(hide).length) await Plotly.relayout(gd, hide);
    }
}

/**
 * The modebar camera button, exporting with the coverage annotation shown.
 * @param {Object} config - Plotly config passed to newPlot
 * @returns {Object} config with the stock toImage button replaced
 */
export function withCoverageExportButton(config) {
    const cfg = { ...(config || {}) };
    if (cfg.displayModeBar === false || typeof Plotly === 'undefined' || !Plotly.Icons) return cfg;
    const remove = new Set(cfg.modeBarButtonsToRemove || []);
    if (remove.has('toImage')) return cfg;
    remove.add('toImage');
    cfg.modeBarButtonsToRemove = [...remove];
    cfg.modeBarButtonsToAdd = [...(cfg.modeBarButtonsToAdd || []), {
        name: 'toImageWithCoverage',
        title: 'Download plot as a png',
        icon: Plotly.Icons.camera,
        click: cameraClick
    }];
    return cfg;
}

/** One function for every draw: Plotly.react compares the configs, and rebuilds the whole graph (a new WebGL context, every point uploaded again) for a new one. */
const cameraClick = (gd) => _cameraExport(gd, { format: 'png' });

/** What the modebar camera does; the plot menu installs the memory-checked export (registerCameraExport). */
let _cameraExport = (gd, opts) => exportWithCoverage(gd, () => Plotly.downloadImage(gd, opts));

/** @param {(gd: HTMLElement, opts: Object) => *} fn */
export function registerCameraExport(fn) {
    _cameraExport = fn;
}

/** The panel id of a plot container (`plot-container-<id>`). */
function panelIdOf(host) {
    return host && typeof host.id === 'string' && host.id.startsWith('plot-container-')
        ? host.id.slice('plot-container-'.length) : null;
}

/** Per graph, the listener that says so when the browser drops its WebGL context. */
const _lossHandlers = new WeakMap();

/**
 * Say so in the strip when the browser drops the plot's WebGL context (too
 * many plots open, or the GPU out of memory): the plot goes blank without
 * an error otherwise.
 */
function watchContextLoss(gd) {
    if (!gd || typeof gd.on !== 'function') return;
    let handler = _lossHandlers.get(gd);
    if (handler && typeof gd.removeListener === 'function') gd.removeListener('plotly_webglcontextlost', handler);
    handler = (ev) => {
        // releasePlot loses the old plot's contexts on purpose, and the event
        // arrives after the new plot is drawn: a canvas no longer in the graph
        // is not the plot going blank
        const canvas = ev && ev.event && ev.event.target;
        if (canvas && typeof gd.contains === 'function' && !gd.contains(canvas)) return;
        setStatusTag(gd, 'webgl', {
            text: 'Plot went blank', severity: 'warning',
            title: 'The browser dropped this plot\'s WebGL canvas',
            pop: { text: 'The browser dropped this plot\'s WebGL canvas: too many plots are open, or the graphics '
                + 'memory ran out. Close a plot, then redraw this one.', actions: [['redraw', 'Redraw']] }
        });
    };
    _lossHandlers.set(gd, handler);
    gd.on('plotly_webglcontextlost', handler);
}

const _oitHandlers = new WeakMap();

/**
 * A 3D plot whose translucent points are blended in draw order, because the browser cannot blend them by depth, says
 * so in its strip (utils/oit-status.js). Follows the scene's `plotly_oitstatus` events and reads the status now.
 */
function watchOIT(gd) {
    if (!gd || typeof gd.on !== 'function') return;
    // Plotly.purge drops a graph's listeners: attached again at every draw, once
    let handler = _oitHandlers.get(gd);
    if (handler && typeof gd.removeListener === 'function') gd.removeListener('plotly_oitstatus', handler);
    handler = (status) => setStatusTag(gd, 'oit', oitTag(status));
    _oitHandlers.set(gd, handler);
    gd.on('plotly_oitstatus', handler);
    const scene = gd._fullLayout && gd._fullLayout.scene && gd._fullLayout.scene._scene;
    handler(scene && typeof scene.getOITStatus === 'function' ? scene.getOITStatus() : null);
}

/**
 * THE plot chokepoint. Draws traces and then states the coverage, in one call
 * that cannot do the first without the second.
 *
 * @param {HTMLElement} plotContainer
 * @param {Array} traces
 * @param {Object} layout
 * @param {Object} config
 * @param {Coverage} coverage  Required in spirit; a missing one renders loudly.
 * @param {string} [unit]
 * A graph already drawn in `plotContainer` is updated in place, not rebuilt:
 * the div, its listeners and whatever the user changed in it stay, and there
 * is no blank frame between the old points and the new. Callers clear the
 * container with `clearForDraw`, which keeps a live graph.
 *
 * @returns {Promise<*>} Whatever `Plotly.react` resolves to.
 */
export const drawReady = async () => { if (typeof Plotly !== 'undefined' && typeof Plotly.newPlot === 'function') await installGlColors(scatterglModule); };   // once per page
export const drawPlot = (...args) => duringWork('a plot being drawn', () => drawInTurn(args[0], !!(args[6] && args[6].legendFirst), (replaced) => drawNow(args[0], args[1], args[2], args[3], args[4], args[5], { ...args[6], replaced })), args[0]);      // legendFirst: a large plot, whose drawing waits between two steps
async function drawNow(plotContainer, traces, layout, config, coverage, unit, { legendFirst = false, replaced } = {}) {
    const cov = coerce(coverage, unit);
    // The notice and status strip first: it takes height from the graph, and
    // drawn after the graph it made a second, full render once the graph was
    // fitted to the smaller space (0.8 s at 95.6M points).
    renderCoverageNotice(plotContainer, cov, unit, { persistent: true });
    // a fresh draw clears a lost-context tag; before the draw, for the same reason
    setStatusTag(plotContainer, 'webgl', null);
    await drawReady();
    // a large plot a subset made regular is freed here, after the last await before the draw:
    // released earlier, the panel showed no plot for as long as the new one took to load
    if (plotContainer.__releaseBeforeDraw) {
        plotContainer.__releaseBeforeDraw = false;
        if (plotContainer._fullLayout) releasePlot(plotContainer);
    }
    // no legend entry without a name, no legend without an entry (legend-entries.js)
    withLegendInvariant(traces, layout);
    // categories hidden with the legend stay hidden by name, each trace with a uid from what it is (legend-entries.js withLegendState)
    withLegendState(plotContainer, traces, layout);
    // a legend in columns: the entries dealt into legend groups, one per column (legend-options.js)
    withLegendColumns(traces, layout);
    // a graph redrawn in place keeps the camera the user turned it to; the
    // camera saved in the settings is for a new graph
    let drawnLayout = withScenePoints(withHomeCamera({ ...withShownCamera(plotContainer, withCoverageAnnotation(layout, cov)), hoverlabel: hoverLabel() }));
    if (legendFirst && drawnLayout.showlegend !== false) {
        // a large plot: the legend is drawn and placed first, on its own (its column's width and the plot's margin come from
        // the drawn legend: legend-options.js syncLegendColumns), so the points are drawn once, into the settled layout. Placed
        // after the points, it drew every point a second time: seconds of GPU work at tens of millions of points
        await withClearedDepth(plotContainer, Plotly.react(plotContainer, traces.filter(t => t.showlegend !== false), drawnLayout, withCoverageExportButton(config)));
        await syncLegendColumns(plotContainer);
        if (replaced()) throw abortError('Superseded by a newer draw');      // nothing of this one is painted over that one
        drawnLayout = plotContainer.layout;
    }
    const result = await withClearedDepth(plotContainer, Plotly.react(plotContainer, traces, drawnLayout, withCoverageExportButton(config)));
    watchContextLoss(plotContainer);
    watchOIT(plotContainer);
    watchBelowLegend(plotContainer);
    watchLegendColumns(plotContainer);
    watchModebarAnchor(plotContainer);
    // long axis / colour-bar titles: shortened to fit, full text on hover
    keepTitlesFitted(plotContainer);
    fitToContainer(plotContainer);
    return result;
}

/**
 * Size a graph to its container again. A graph drawn into in place keeps the
 * size it had; a notice added or removed above it since changes the space.
 * @param {HTMLElement} gd
 */
export function fitToContainer(gd) {
    const fl = gd && gd._fullLayout;
    if (!fl || typeof Plotly === 'undefined' || !Plotly.Plots || !Plotly.Plots.resize) return;
    const style = window.getComputedStyle(gd);
    const w = parseFloat(style.width), h = parseFloat(style.height);
    if (Math.abs(w - fl.width) > 1 || Math.abs(h - fl.height) > 1) {
        // a plot's automatic point style for the new size first, so this resize is the one fit
        // (plot-make.js __azPreFit)
        if (typeof gd.__azPreFit === 'function') { gd.__azPreFit(w, h); }
        Plotly.Plots.resize(gd).catch(() => {});
    }
}

/**
 * Empty `plotContainer` for the next `drawPlot`, but keep a graph that is
 * drawn there: drawPlot reacts into it. Anything else (a placeholder) goes;
 * a graph whose DOM is gone is purged first, so react
 * does not diff against a figure that is no longer on screen.
 * @param {HTMLElement} plotContainer
 */
export function clearForDraw(plotContainer) {
    if (!plotContainer) return;
    const live = plotContainer._fullLayout && plotContainer.querySelector(':scope > .plot-container');
    if (live) {
        for (const child of Array.from(plotContainer.children)) {
            if (!child.classList.contains('plot-container') && !child.classList.contains('az-wait')
                && !child.classList.contains('filter-notice')) child.remove();
        }
        return;
    }
    // the WebGL side too: Plotly.purge leaves it to the garbage collector
    if (plotContainer._fullLayout) releasePlot(plotContainer);
    // the notice over the plot (setFilterNotice) and the loading display outlive the drawing under it
    const kept = Array.from(plotContainer.children).filter(c => c.classList && (c.classList.contains('filter-notice') || c.classList.contains('az-wait')));
    plotContainer.innerHTML = '';
    for (const el of kept) plotContainer.appendChild(el);
}

/**
 * A notice laid OVER the plot area, with the actions that end it (a table
 * filter that is not applied yet). It is a layer inside `host`, so the plot
 * beneath keeps its size and its place: nothing moves when the notice comes
 * or goes. Idempotent: the same notice again changes nothing; `null` takes it
 * away. The actions are the strip's ([action, label] pairs, registerStatusActions).
 * @param {HTMLElement} host - the plot container
 * @param {{state: string, headline: string, text?: string, actions?: Array}|null} notice
 */
export function setFilterNotice(host, notice) {
    if (!host || typeof host.querySelector !== 'function') return;
    const old = Array.from(host.children).find(c => c.classList && c.classList.contains('filter-notice')
        && !c.classList.contains('score-notice')) || null;
    if (!notice) {
        if (old) old.remove();
        return;
    }
    putNotice(host, old, notice, '');
}

/**
 * The notice of a gene-signature score (computing, asks first, refused,
 * failed, out of date, deleted): the same layer as setFilterNotice, in a
 * slot of its own so the two never remove each other. It lies over the plot
 * area; the plot keeps its size.
 * @param {HTMLElement} host - the plot container
 * @param {{state: string, headline: string, text?: string, actions?: Array}|null} notice
 */
export function setScoreNotice(host, notice) {
    if (!host || typeof host.querySelector !== 'function') return;
    const old = Array.from(host.children).find(c => c.classList && c.classList.contains('score-notice')) || null;
    if (!notice) {
        if (old) old.remove();
        return;
    }
    putNotice(host, old, notice, ' score-notice');
}

function putNotice(host, old, notice, extraClass) {
    const html = `<div class="filter-notice__card coverage-placeholder coverage-placeholder--warning">`
        + `<div class="coverage-placeholder__headline">${escapeHtml(notice.headline)}</div>`
        + (notice.text ? `<div class="filter-notice__text">${escapeHtml(notice.text)}</div>` : '')
        + (notice.actions && notice.actions.length
            ? `<div class="coverage-placeholder__do">${actionButtons(notice.actions, host)}</div>` : '')
        + (notice.tick ? tickHtml(notice.tick, !!notice.ticked) : '')
        + `</div>`;
    if (old && old._html === html && old.dataset.state === notice.state && old.dataset.work === (notice.work || undefined)) return;
    const el = old || document.createElement('div');
    el.className = `filter-notice${extraClass}`;
    el.dataset.state = notice.state; if (notice.work) el.dataset.work = notice.work; else delete el.dataset.work;      // work: for a headless export (headless.js placeholderOf)
    el.setAttribute('role', 'status');
    el._html = html;
    repaint(el, html);
    if (!old) {
        if (typeof getComputedStyle === 'function' && getComputedStyle(host).position === 'static') host.style.position = 'relative';
        host.appendChild(el);
    }
}

/** A trace uid that is a valid CSS id fragment (legend-entries.js, where the uids are given). */
export { traceUid };

/**
 * THE empty-state chokepoint. Replaces the family of
 * `plotContainer.innerHTML = '<div class="alert alert-warning">...'` calls,
 * every one of which stated a symptom ("Insufficient data for plotting")
 * without a cause.
 *
 * Refuses to render a bare message: the reason is a required argument, so
 * "nothing here" and "why nothing is here" cannot be separated.
 *
 * @param {HTMLElement} host
 * @param {Coverage} coverage
 * @param {string} [unit]
 */
export function drawPlaceholder(host, coverage, unit, { actions, say } = {}) {
    if (!host) return;
    const cov = coerce(coverage, unit);
    if (!actions) actions = cov.gaps.some(g => g.kind === 'memory') ? KIND_ACTIONS.memory : cov.gaps[0]?.kind === 'outside' ? KIND_ACTIONS.outside : KIND_ACTIONS.absent;      // out of memory: fewer cells
    // `say`: {severity, headline, lines} for a state that is not a coverage (a load that was cancelled)
    const { severity, headline, lines } = say || cov.describe();

    // the plot it replaces holds nothing any more (memory-guard-ui.js)
    if (host._fullLayout) releasePlot(host);
    const panel = panelIdOf(host);
    if (panel) forget(panel);

    const body = lines.length
        ? `<ul class="coverage-placeholder__reasons">${lines.map(l => `<li>${escapeHtml(l)}</li>`).join('')}</ul>`
        : '';
    // what undoes it, as the strip offers it ([action, label] pairs, see registerStatusActions)
    const todo = actions && actions.length ? actionButtons(actions, host) : '';
    host.innerHTML =
        `<div class="coverage-placeholder coverage-placeholder--${severity}" data-kind="${escapeHtml((say && say.kind) || severity)}" role="status">`
        + `<div class="coverage-placeholder__headline">${escapeHtml(headline || 'Nothing to show')}</div>`
        + body
        + (todo ? `<div class="coverage-placeholder__do">${todo}</div>` : '')
        + `</div>`;

    // The placeholder IS the statement here -- it occupies the whole panel
    // body. Drop the strip left over from a previous successful render so
    // the gap is stated once, not twice.
    if (stripAnchor(host)) {
        const s = stateOf(host);
        s.coverage = null;
        s.persistent = false;
        s.open = null;
        paint(host);
    }
}

/**
 * The panel after the user stopped its loading (the overlay's Cancel). What
 * was shown stays, with a tag that says the load did not finish; with nothing
 * shown there is a placeholder. Either way Load reads the data again.
 * @param {HTMLElement} host - the plot or table container
 * @param {string} unit
 * @param {boolean} kept - whether the panel still shows its previous content
 */
export function showCancelled(host, unit, kept) {
    const actions = [['redraw', 'Load']];
    if (kept) {
        const text = 'The load was canceled, so what is shown may not match the settings or the cells chosen. Load reads the data again.';
        setStatusTag(host, 'cancelled', { text: 'Loading canceled', severity: 'warning', title: text, pop: { text, actions } });
    } else {
        drawPlaceholder(host, null, unit, { actions, say: { severity: 'notice', kind: 'cancelled', headline: 'Loading canceled',
            lines: ['Load reads the data again.'] } });
    }
}

export { Coverage, GAP, coverageMarginFor };
