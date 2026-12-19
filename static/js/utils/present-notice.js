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

/** host -> {id, since, said, pressed, timer, now}: what the last look found */
const HOSTS = new WeakMap();

/** The element of a tile that the painter writes on: its plot, or its table. */
const hostOf = (tile) => tile.querySelector('.js-plotly-plot') || tile.querySelector('[id^="table-container-"]');

/** What a panel says, or null. */
function noticeOf(now) {
    const text = now.kind === 'working' ? `Showing the previous numbers. '${now.title}' is being updated.`
        : now.kind === 'checking' ? `Showing the previous numbers. A change in '${now.title}' is being checked.`
            : `Showing the previous numbers. A change in '${now.title}' is not applied.${Number.isFinite(now.seconds) ? ` ${durationText(now.seconds).replace(/^about/, 'About')}.` : ''}`;
    return { state: now.kind === 'held' ? 'held' : 'updating', severity: 'notice', tag: { text: 'Previous numbers', title: text }, headline: text, text: '',
        actions: now.update ? [['score-update', 'Update']] : [], blocksAxis: false, tagOnly: now.kind !== 'held' };
}

function look(host, id) {
    const was = HOSTS.get(host);
    let now = panelStanding(id);
    if (!now) setStatusTag(host, SAVE_TAG, null);          // what was refused would be saved now
    if (!now && !was) return;
    const st = was || { id, since: 0, said: '', pressed: false, timer: null, now: null };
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
    st.now = now && !now.own && !masked && wait <= 0 ? now : null;
    const said = st.now ? JSON.stringify(noticeOf(st.now)) : '';
    if (said === st.said) return;
    st.said = said;
    painter.paint(host);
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

painter.register({
    id: PROVIDER,
    entries: (host) => { const st = shown(host); return st ? [{ role: 'panel', snap: { state: 'held' }, notice: noticeOf(st.now) }] : []; }
});

actions.register({
    id: PROVIDER,
    owns: (host) => !!shown(host),
    actions: { 'score-update': { target: (host) => { const st = shown(host); return st && st.now.update ? st : null; },
        run: (st) => { st.pressed = true; st.now.update(); } } }
});

/** Start looking (main.js, once). */
export function installPresentNotice() {
    onSettleChange(lookSoon);
    document.addEventListener('annzarro:table-filtered', lookSoon);
}
