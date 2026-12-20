/**
 * A panel that shows numbers from before a change says so itself, also when the change is in a panel it only reads through others
 * (utils/present-state.js). One more source of notices for the page's painter (utils/host-binding.js): a change that waits for a
 * press is said over the plot with the button Update, one under way in the panel's status strip.
 *
 * An ordinary edit is checked and drawn within a moment, so what passes by itself is said only once it has lasted SAID_AFTER_MS; a
 * change that waits for a press is said at once. A headless export says nothing here: a strip would change the size of its plots.
 */
import { painter } from './host-binding.js';
import { actions } from './source-actions.js';
import { durationText } from './source-notices.js';
import { isUnattended, onSettleChange } from './settle-bus.js';
import { panelStanding } from './present-state.js';
import { SAVE_TAG } from './save-guard.js';
import { setStatusTag } from './panel-surface.js';

const PROVIDER = 'present-state';
const SAID_AFTER_MS = 1000;      // chosen: shorter and a notice flickers at every edit
const LOOK_MS = 60;              // chosen: a burst of changes is looked at once

/** host -> {line, since, said, pressed, timer, now}: what the last look found */
const HOSTS = new WeakMap();

/** The element of a tile that the painter writes on: its plot, its table, or the status line of a panel that draws neither. */
const LINES = '.cgrp-status, .gs-bar';
const hostOf = (tile) => tile.querySelector('.js-plotly-plot') || tile.querySelector('[id^="table-container-"]') || tile.querySelector(LINES);

/** What a panel says. */
function noticeOf(now) {
    const where = now.self ? 'this panel' : `'${now.title}'`;
    const text = now.kind === 'working' ? `Showing the previous numbers. ${now.self ? 'This panel' : where} is being updated.`
        : now.kind === 'checking' ? `Showing the previous numbers. A change in ${where} is being checked.`
            : `Showing the previous numbers. A change in ${where} is not applied.${Number.isFinite(now.seconds) ? ` ${durationText(now.seconds).replace(/^about/, 'About')}.` : ''}`;
    return { state: now.kind === 'held' ? 'held' : 'updating', severity: 'notice', tag: { text: 'Previous numbers', title: text }, headline: text, text: '',
        actions: now.update ? [['score-update', 'Update']] : [], blocksAxis: false, tagOnly: now.kind !== 'held' };
}

/** A panel without a plot has no cover and no strip: the sentence and its button stand in a line of their own under its status. */
function sayUnder(host, st) {
    if (st.under) st.under.remove();
    st.under = null;
    if (!st.now) return;
    const button = document.createElement('button');
    Object.assign(button, { type: 'button', className: 'btn btn-sm btn-outline-secondary', textContent: 'Update' });
    button.addEventListener('click', () => press(st));
    st.under = document.createElement('div');
    st.under.className = 'present-line';
    st.under.setAttribute('role', 'status');
    st.under.append(noticeOf(st.now).headline, ' ', button);
    host.after(st.under);
}

const press = (st) => { st.pressed = true; if (st.now) st.now.update(); };

function look(host, id) {
    const was = HOSTS.get(host);
    let now = panelStanding(id);
    if (!now) setStatusTag(host, SAVE_TAG, null);          // what was refused would be saved now
    if (!now && !was) return;
    const st = was || { line: host.matches(LINES), since: 0, said: '', pressed: false, timer: null, now: null, under: null };
    HOSTS.set(host, st);
    clearTimeout(st.timer);
    if (!now) { st.since = 0; st.pressed = false; }
    // a press means the whole chain: what it makes the panels below ask about is applied too
    if (now && st.pressed && now.kind === 'held') { now.update(); now = panelStanding(id); }
    if (now && !st.since) st.since = Date.now();
    const wait = now && now.kind !== 'held' ? st.since + SAID_AFTER_MS - Date.now() : 0;
    if (wait > 0) st.timer = setTimeout(() => look(host, id), wait + 5);
    // a table the plot is masked by has a notice of its own there while it waits for its score
    const masked = now && now.kind === 'working' && !!host.querySelector(':scope > .filter-notice:not(.score-notice)');
    // a status line tells of work under way by itself
    const told = now && st.line && !now.update;
    // of work under way the panel speaks itself when it is its own; a change that waits is said here in any case: not every panel that
    // reads one says so (a Venn of a grouping's groups), and where one does, its words win (`installPresentNotice`)
    const own = now && now.own && (st.line || now.kind !== 'held');
    st.now = now && !own && !masked && !told && wait <= 0 ? now : null;
    const said = st.now ? JSON.stringify(noticeOf(st.now)) : '';
    if (said === st.said) return;
    st.said = said;
    if (st.line) sayUnder(host, st); else painter.paint(host);
}

let due = null;
function lookSoon() {
    if (due !== null || isUnattended()) return;
    due = setTimeout(() => {
        due = null;
        for (const tile of document.querySelectorAll('.tile[data-tile-id]')) {
            const host = hostOf(tile);
            if (host) look(host, tile.dataset.tileId);
        }
    }, LOOK_MS);
}

const shown = (host) => { const st = HOSTS.get(host); return st && st.now ? st : null; };

actions.register({
    id: PROVIDER,
    owns: (host) => !!shown(host),
    actions: { 'score-update': { target: (host) => { const st = shown(host); return st && st.now.update ? st : null; },
        run: press } }
});

/** Start looking (main.js, once). Registered after every other source of notices: of two that say `held` the painter shows the first. */
export function installPresentNotice() {
    painter.register({
        id: PROVIDER,
        entries: (host) => { const st = shown(host); return st ? [{ role: 'panel', snap: { state: 'held' }, notice: noticeOf(st.now) }] : []; }
    });
    onSettleChange(lookSoon);
    document.addEventListener('annzarro:table-filtered', lookSoon);
}
