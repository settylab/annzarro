/**
 * The view history: the address bar follows the view, and Back and Forward step through the views it recorded.
 * The state and the write side of it (the block that lived in main.js between the view-history markers), plus the
 * entry a long change writes when it starts (`begin`). Showing an entry is app/history-apply.js.
 *
 * Rules of the policy (when a settled change starts an entry, when it rewrites one) are utils/url-history.js, pure.
 * What lives in the main.js closure reaches this module through `host`.
 */
import { SessionManager } from '../session-manager.js';
import { DatasetState } from '../utils/dataset-state.js';
import { onSessionStyleChange } from '../utils/session-style.js';
import { ownNavigation } from '../utils/own-navigation.js';
import { createHistoryPolicy, unrecordedChange, openingEntry, viewJson, sameButFilledIn, heldAfter } from '../utils/url-history.js';
import { encodeViewPayload, syncedLocation } from '../utils/deeplink.js';
import { describeFrom } from '../utils/step-label.js';
import * as LayoutMotion from '../utils/layout-motion.js';
import { createActionKeys } from './action-key.js';
import { createHistoryApplier } from './history-apply.js';
import { createAskedView, hasPanels as withPanels } from './asked-view.js';
import { createStepLedger, createStepReturn } from './step-ledger.js';
import { watchLinkNavigation } from './link-navigation.js';
import { createUndoControls } from './undo-controls.js';
import { stateFor, noted, needsOwnEntry, previewEnding, proposalGone, notToBeWritten, viewIsOf, stepMissed, stepOutAwaited, steppingOut } from './preview-entry.js';

/**
 * @param {Object} host - what the main.js closure holds
 * @param {Function} host.labelOf - how the interface names a dataset path
 * @param {Function} host.openPath - the path of the dataset on screen (raw)
 * @param {Function} host.isLoadingDataset
 * @param {Function} host.noDataView - a layout is shown without data
 * @param {Function} host.parseLink - the link in the address, parsed
 * @param {Function} host.applyLink - open a parsed link
 * @param {Function} host.adoptStyle - take the session styles of a view
 * @param {Function} host.reconcileClosed - put the closed panels a view lists on the page
 * @param {Function} host.applyConstants - set the focus a view holds
 * @param {Function} host.notify - (title, message, type)
 * @param {Function} host.supersedeLoads - abort the loads in flight (why)
 */
export function createViewHistory(host) {
    const URL_SYNC_DELAY_MS = 400;
    const URL_SYNC_MAX_MS = 3000;
    let _urlSyncTimer = null;
    let _urlSyncSince = 0;      // when the update pending was first asked for
    let _urlSyncOn = false;
    let _left = false;          // a link was put in the address: the page reloads to show it
    let _openedViewKey = null;  // the view the page showed when the address began to follow it (the link it opened with)
    let _urlSyncView = null;    // the dataset and JSON of the view the bar holds
    // The view the page opened with, kept when the user acts before the address first follows the view (the first write is
    // 400 ms after the view settles, and the boot does not even start the sync until the first draws are done): that view is
    // the tab's first history entry, and the change made meanwhile the second ({path, json}, utils/url-history.js openingEntry)
    let _openingSnap = null;
    let _bootTarget = null;     // the link's own view, until the page shows it
    function _noteBootTarget(deepLink) { _bootTarget = deepLink && deepLink.view ? { path: host.labelOf(deepLink.datasetPath), json: JSON.stringify(deepLink.view), raw: true } : null; }   // the view the page was asked to open: the first history entry, whatever is changed before it can be written
    let _actionsWatched = false;
    const _historyPolicy = createHistoryPolicy();
    let _historyBusy = false;       // a history entry is being applied
    let _historyAgain = false;      // another step came meanwhile
    const position = () => (history.state && history.state.azIdx) || 0, _asked = createAskedView(position), askedOver = (own) => (_begun ? _asked.over(own, _currentPath(), viewIsOf()) : null);      // for `begin`: its view, and `asked`
    let _begun = false;             // a long change's entry was pushed at its start and the write after it has not landed: a load in flight, no unrecorded change
    // The action a change belongs to (utils/url-history.js): one key per control taking repeated input,
    // a new one for every discrete action
    let _actionKey = null;
    let _actionAt = 0;              // when the user last acted
    let _landedAt = 0;              // when a history entry was last applied
    let _historyIndex = 0;          // the position of the entry on screen among the entries this page wrote
    const stepReturn = createStepReturn();     // a step whose dataset does not open goes back to the entry on screen
    let _historyEpoch = 0;          // counts Back and Forward steps; a write started before one is dropped
    let _revertGate = null;         // open while a revert's forward step is on its way: a write in flight waits
    let _revertOpen = null;
    let _revertEpoch = -1, _revertAt = 0, _revertTo = 0;      // the epoch the revert's Back made, and when: a write begun before it is still wanted; the entry Back left, the waiting write's own: a landing elsewhere is the user's
    let _revertLate = false;        // the revert's forward step did not come in time: the page stands on another entry than the view it shows
    let _revertedBack = false;      // the Back just taken was turned into a revert of an unrecorded change
    const _keys = createActionKeys();
    let _cancelledLink = null;      // the link a cancelled question left in the address: it stays there until something is opened
    const applier = createHistoryApplier({ ...host, again: () => _historyAgain });
    const ledger = createStepLedger();
    let _entryBase;                 // the key (dataset and view) of the entry before the one on screen, when this page pushed the one on screen; undefined after a step
    let _shown = false;             // the view of that entry is on screen, and only its panels draw
    let _stepPending = false;       // a step of the user's (a button, a key) is on its way: more presses queue behind it
    let _queued = 0;                // the presses made meanwhile, signed (Undo -1, Redo +1): the landing takes them in one history.go
    let _stepTimer = null;
    let _said = null;               // what the step on its way says when it has landed ("Undone: close Cell Plot 2")
    const _listeners = new Set();   // what repaints when the steps or the names change (undo-controls.js)
    const _emit = (detail = {}) => _listeners.forEach(fn => fn(detail));
    let _labelFixed = false;        // a caller named the begun entry's step: the write after the load keeps that name
    /** The dataset on screen as the interface names it, '' with none. */
    function _currentPath() {
        const current = DatasetState.get().status === 'none' ? null : host.openPath();
        return current ? host.labelOf(current) : '';
    }
    const _replace = (state, url) => ownNavigation(() => history.replaceState(state, '', url));
    /**
     * Every history write of this module goes through here. A push is one entry further (azIdx + 1), a replace rewrites the one on screen.
     * The entry carries the name of the step that made it (`azDid`, A3 of the design): a label, null for none (the tab's first entry),
     * undefined to keep the one the entry has.
     * @param {'push'|'replace'} mode
     * @param {string} url
     * @param {{label?: ?string}} [options]
     */
    function _writeEntry(mode, url, { label, of = null } = {}) {
        const old = history.state || {};
        if (needsOwnEntry(old, of)) mode = 'push';
        const named = label !== undefined ? label : (mode === 'replace' ? old.azDid : undefined);
        const did = typeof named === 'string' && named.length > 60 ? named.slice(0, 59) + '\u2026' : named;
        if (mode === 'push') {
            _historyIndex = (old.azIdx || 0) + 1;
            ownNavigation(() => history.pushState(noted({ ...stateFor(old, url, of), azIdx: _historyIndex, azDid: did }, url), '', url));
            ledger.pushed(_historyIndex, did);
        } else {
            _replace(noted({ ...stateFor(old, url, of), azDid: did }, url), url);
            ledger.replaced(old.azIdx || 0, did);
        }
        ledger.stamp(did);
        stepReturn.shown();
        _emit();
    }
    /**
     * The user acted. A pending change belongs to the action before: it is written now, as its own entry,
     * before this one starts (these listeners run before the control's own).
     * @param {Event} event
     * @param {{flush?: boolean}} [options] - flush: false for a signal that comes after the change it names
     */
    function _noteAction(event, { flush = true } = {}) {
        // before the first write: the view as it was before this action is the opening view (these listeners run in
        // the capture phase, before the control's own handler, so the page still shows it)
        // (the focus signals come after the change they name, and the page sets a focus itself while it opens: no opening
        // view to take from them)
        const signal = !!event && ['focusedGeneChanged', 'focusedCellChanged', 'taxonomyIdChanged'].includes(event.type);
        if (signal && !_urlSyncOn) return;
        // a snapshot of the link as asked for (before the panels were built) gives way to the view once they are
        if ((_openingSnap === null || _openingSnap.raw) && !_historyPolicy.seen() && !_historyBusy) {
            try { _openingSnap = _captureOpening() || _openingSnap; } catch { /* the link's own view stays */ }
        }
        if (!_urlSyncOn) {
            _actionKey = _keys.of(event, _actionKey, _actionAt);
            _actionAt = Date.now();
            return;
        }
        const key = _keys.of(event, _actionKey, _actionAt);
        if (flush && key !== _actionKey && _urlSyncTimer) {
            clearTimeout(_urlSyncTimer);
            _urlSyncTimer = null;
            _syncUrlNow({ key: _actionKey, valueEvent: !!event && (event.type === 'input' || event.type === 'change') && event.target instanceof HTMLSelectElement });
        }
        _actionKey = key;
        _actionAt = Date.now();
        _syncUrlSoon();
    }
    /** The listeners that tell the address sync what the user did (once, from the start of the boot). @private */
    function _watchActions() {
        if (_actionsWatched) return;
        _actionsWatched = true;
        // The autosave tick alone would notice an option changed up to its interval later, and fold
        // several changes into one history entry: a control used, or a focus set, says so at once
        for (const type of ['input', 'change', 'click', 'pointerup', 'pointerdown', 'keydown', 'paste', 'wheel']) {
            document.addEventListener(type, _noteAction, true);
        }
        // a focus set is a discrete action, signalled after the change: it ends no earlier one
        for (const type of ['focusedGeneChanged', 'focusedCellChanged', 'taxonomyIdChanged']) {
            document.addEventListener(type, (event) => _noteAction(event, { flush: false }));
        }
    }
    /**
     * The view the page opened with, as the first history entry holds it: what is on screen when a dataset is open (or
     * opening) with panels and no restore running, and is the user's, else the link the page was asked to open; null when neither can be named.
     * @returns {{path: string, json: string}|null}
     * @private
     */
    function _captureOpening() {
        const current = _currentPath();
        // Panels still being built (their axis rows are held) are not yet the view the page opened with. Once their controls
        // are live the view is the one the link asked for, though the first loads may still be reading: that is when a
        // user can act, and what they did is the change after it.
        const building = !!document.querySelector('[data-axis-controls="loading"]');
        if (current && !host.noDataView() && !building && !viewIsOf()) {
            const view = SessionManager.captureView();
            if (Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0) {
                return { path: current, json: viewJson(view) };
            }
        }
        return _bootTarget ? { ..._bootTarget } : null;
    }
    function _startUrlSync() {
        if (_urlSyncOn || _left) return;
        _urlSyncOn = true;
        // the page starts with the entry it was opened on: its own name goes into the Navigation API's state, which the writes of page start dropped
        stepReturn.shown();
        ledger.reset((history.state && history.state.azIdx) || 0);
        ledger.stamp(history.state && history.state.azDid);
        window.addEventListener('pageshow', (event) => { if (event.persisted) ledger.reset((history.state && history.state.azIdx) || 0); });
        // what the address holds before the first write: the opening view when the user already changed something
        try { _openedViewKey = _openingSnap ? `${_openingSnap.path}\n${_openingSnap.json}` : _liveViewKey(); } catch { _openedViewKey = null; }
        // Back and Forward step through the views the address recorded
        window.addEventListener('popstate', (event) => {
            // only the entries this page wrote (a fragment someone typed has no state: hashchange reloads for it)
            if (!event.state || !event.state.azPage) return;
            const index = event.state.azIdx || 0;
            const from = _historyIndex;
            _historyIndex = index;
            _revertLate = false;
            // back from a step whose dataset did not open: the screen already shows this entry's view
            if (stepReturn.arrived(index)) {
                _historyBusy = _begun = _labelFixed = false;
                try { _urlSyncView = _entryBase ?? null; if (!_changedSinceWrite()) _urlSyncView = _liveViewKey(); _entryBase = undefined; _syncUrlSoon();      // what the user changed while it opened is still to be written
                      _historyPolicy.landed({ now: Date.now(), path: _urlSyncView.split('\n')[0] }); } catch { /* the next sync takes what is on screen */ }
                ledger.wentBack(index, from);
                ledger.landed(index);
                _releaseStep();
                _emit({ said: null, failed: true });
                return;
            }
            // the second step of a revert (below) is no new step of the user's: it lands on the entry just left. One that lands elsewhere meanwhile is
            // theirs, and the write that waits is dropped with the epoch
            const turned = _revertedBack, landing = turned && index === _revertTo;
            if (turned) { _revertedBack = false; _revertGate = null; _revertOpen(); }
            // Every write waiting or on its way belongs to the view before this step: none may land after it
            if (!landing) {
                _historyEpoch++;
                _keys.noPress();
            }
            clearTimeout(_urlSyncTimer);
            _urlSyncTimer = null;
            _actionKey = null;
            const back = ledger.wentBack(index, from);
            // presses made while a step was on its way: the entry passed over is not shown, the one the presses reach is
            if (_queued !== 0 && !landing) {
                const reach = status();
                const go = Math.max(-reach.undo.n, Math.min(reach.redo.n, _queued));
                _queued = 0;
                _begun = false;
                _entryBase = undefined;
                ledger.landed(index);
                if (go !== 0) { history.go(ledger.over(index, go)); return; }
            }
            // A change not written yet is no entry to go back to: Back shows the last recorded view,
            // which is the entry just ahead of this one
            if (back && !_historyBusy && !turned && !previewEnding() && _unrecorded()) {
                _revertedBack = true; _revertTo = from;
                // A write already on its way holds the view before the change Back undoes (it was taken at its
                // start): it waits for the revert to land and is then written on that entry, so Back shows it.
                // Dropping it showed the entry before, under load.
                _revertEpoch = _historyEpoch; _revertAt = Date.now();
                const gate = _revertGate = new Promise(resolve => { _revertOpen = resolve; });
                // never left shut: if the forward step does not come, the write goes on, into an entry of its own
                setTimeout(() => { if (_revertGate === gate) { _revertLate = true; _revertedBack = false; _revertGate = null; _revertOpen(); } }, 2000);
                const past = ledger.over(index, 1); if (past > 1) history.go(past); else history.forward();      // the entry just left can stand behind a discarded preview
                return;
            }
            _begun = false;     // a step ends the load's standing as the entry still to be written
            _labelFixed = false;
            _entryBase = undefined;
            ledger.landed(index);
            _releaseStep();
            _emit();
            if (landing) {
                // the write that waited is written (on this entry) before the entry is shown
                _syncTail.then(() => {
                    _historyIndex = (history.state && history.state.azIdx) || 0;
                    _onHistoryStep();
                });
                return;
            }
            _onHistoryStep();
        });
        SessionManager.onViewMayHaveChanged(_syncUrlSoon);
        // The autosave tick alone would notice an option changed up to its interval later, and fold
        // several changes into one history entry: a control used, or a focus set, says so at once
        _watchActions();
        // leaving the page: what is pending is written, not lost
        const flushPending = () => {
            if (!_urlSyncTimer) return;
            clearTimeout(_urlSyncTimer);
            _urlSyncTimer = null;
            _syncUrlNow({ key: _actionKey });
        };
        window.addEventListener('pagehide', flushPending);
        document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') flushPending(); });
        // a new or reset session default is in the address at once: a reload before the delay must not read the old one
        onSessionStyleChange(() => _syncUrlNow());
        _syncUrlSoon();
        if (stepMissed()) _onHistoryStep();      // a step that landed while the page opened: its view is not on screen
        createUndoControls({ history: api }).start();
    }
    // from the page's start: a link put in the address while the first view still opens reloads too, or that view would write over it
    watchLinkNavigation({ behind: () => !_urlSyncOn || _addressBehindView(),      // (still opening: not known to be there)
        stop: () => { _left = true; _urlSyncOn = false; _urlSyncTimer = clearTimeout(_urlSyncTimer); }, leave: () => SessionManager.leaveOnPurpose() });
    function _syncUrlSoon() {
        if (!_urlSyncOn) return;
        const now = Date.now();
        if (!_urlSyncTimer) _urlSyncSince = now;
        clearTimeout(_urlSyncTimer);
        const wait = Math.max(0, Math.min(URL_SYNC_DELAY_MS, _urlSyncSince + URL_SYNC_MAX_MS - now));
        const capped = wait < URL_SYNC_DELAY_MS;
        _urlSyncTimer = setTimeout(() => {
            _urlSyncTimer = null;
            // written because the view kept changing, not because it went quiet: the same gesture goes on
            _syncUrlNow({ capped, key: _actionKey });
        }, wait);
        _emit();
    }
    /** The key of the view on screen, as _urlSyncView holds it. @private */
    function _liveViewKey(view = SessionManager.captureView()) {
        const hasPanels = Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0;
        const path = _currentPath();
        return `${path}\n${hasPanels ? viewJson(view) : ''}`;
    }
    /** Whether the view on screen differs from what the address holds, a write pending or not. @private */
    function _addressBehindView() {
        // a layout shown without data is not written to the address: it holds the link that opened it
        if (host.noDataView()) return false;
        // what the address holds: the view last written, or the link the page opened with before the first write.
        // A write still pending is no reason by itself: only a view that differs from it is
        const held = _urlSyncView !== null ? _urlSyncView : _openedViewKey;
        if (held === null) return false;
        try { return _liveViewKey() !== held; } catch { return false; }
    }
    /** Whether the view on screen differs from the last one written by more than a settling panel would: a change no entry holds yet. @private */
    function _changedSinceWrite(held = _urlSyncView, view = SessionManager.captureView()) {
        try {
            const [path, ...rest] = held.split('\n');
            const json = rest.join('\n');
            const live = _liveViewKey(view).split('\n');
            if (live[0] !== path) return true;
            if (!json) return live.slice(1).join('\n') !== '';
            return unrecordedChange(view, JSON.parse(json));
        } catch { return false; }
    }
    /** Whether the view on screen has a change no history entry holds yet. One on its way to being written counts, as the view written last lacks it; a write of what a control only notes for itself does not. @private */
    function _unrecorded() {
        if (host.noDataView() || host.isLoadingDataset() || _begun || _urlSyncView === null) return false;
        return _changedSinceWrite();
    }
    let _syncTail = Promise.resolve();     // the write before: writes to the history keep their order
    async function _syncUrlNow(options = {}) {
        const before = _syncTail;
        let done;
        _syncTail = new Promise(resolve => { done = resolve; });
        try {
            return await _syncUrlWrite(options, before);
        } finally {
            done();
        }
    }
    async function _syncUrlWrite({ force = false, capped = false, key: action = null, valueEvent = false } = {}, before = Promise.resolve()) {
        if (!_urlSyncOn) return;
        const epoch = _historyEpoch, from = viewIsOf(), undone = !!_revertGate && _actionAt <= _revertAt;      // `undone`: begun after a Back that is being turned, by no act of the user's since: it holds what that Back takes away
        // An entry of the history being applied (Back, Forward) is not a change to record
        if (_historyBusy) return;
        // A load in flight, a restore drawing its panels, or a layout shown without data is not a view to keep (`force`: Close all, whose empty view is settled)
        if (host.noDataView()) return;
        const marker = SessionManager.restoreMarker();
        if (!force && (host.isLoadingDataset() || (marker && marker.hold > 0))) return _syncUrlSoon();
        try {
            const view = SessionManager.captureView();
            const hasPanels = Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0;
            const json = hasPanels ? viewJson(view) : '';
            // as the data directory names it (bm_aging.zarr), the form a link is opened by
            const path = _currentPath();
            const key = `${path}\n${json}`;
            // a link that was asked about and cancelled stays in the address until something is opened
            if (_cancelledLink) { if (!path && !hasPanels) return; _cancelledLink = null; }
            if (key === _urlSyncView) { _begun = false; _labelFixed = false; return; }
            const payload = hasPanels ? await encodeViewPayload(view) : null;
            // a change the user made before the first write: the view the page opened with is the entry before it
            const opening = openingEntry({ written: _historyPolicy.seen(), snap: _openingSnap, path, view });
            const openingPayload = opening && opening.json ? await encodeViewPayload(JSON.parse(opening.json)) : null;
            await before; if (_revertGate) await _revertGate;
            // a Back or Forward came meanwhile: this view is not the one to write
            if (undone && !(_revertLate && epoch === _revertEpoch)) return;      // asked of the write, not of the gate: one that waited behind another finds it gone. Where that step stayed out, the change stands
            if (_historyBusy || !_urlSyncOn) return;
            if (epoch !== _historyEpoch && !(epoch + 1 === _historyEpoch && _revertEpoch === _historyEpoch)) return;
            // taken from a proposal that has gone since, or of the user's under the entry of one that opens: the next tick takes what is on screen then (and a revert that waited for its step is over)
            if (notToBeWritten(from)) { if (_revertLate) { _revertLate = false; _emit({ said: null, failed: true }); } return _syncUrlSoon(); }
            if (key === _urlSyncView) return;
            const next = syncedLocation(window.location.href, path, payload);
            if (host.isLoadingDataset()) return _syncUrlSoon();      // changed while encoding: the next tick takes it
            if (next && new URL(next, window.location.href).href === window.location.href) {
                // the address holds this view already: an entry for it would be a Back that does nothing
                _historyPolicy.baseline({ path });
            } else if (next && !_revertLate && _urlSyncView !== null && sameButFilledIn(key, _urlSyncView)) {
                _writeEntry('replace', next, { of: from });      // the store's fingerprint came, or an automatic size: the address takes it, no entry of its own
            } else if (next) {
                // A settled change starts a history entry, or rewrites the one it continues (utils/url-history.js)
                const now = Date.now();
                const openingUrl = opening ? syncedLocation(window.location.href, opening.path, openingPayload) : null;
                if (openingUrl) {
                    // both history calls are one synchronous stretch: no popstate falls between them
                    _writeEntry('replace', openingUrl);      // the user's, whatever is on screen by now
                    _historyPolicy.written({ now, path: opening.path, key: null });
                }
                // what the user changes while a long change's load runs is part of its entry: the write after the load rewrites it
                if (_revertLate || !_begun && _historyPolicy.decide({ now, path, key: action, acted: _actionAt > _landedAt }) === 'push') {
                    // named from the view the address held until now; the changes of the same action rewrite the name from there
                    _entryBase = _urlSyncView !== null ? _urlSyncView : _openedViewKey;
                    _writeEntry('push', next, { of: from, label: describeFrom(_entryBase, view, path) });
                } else {
                    // a step's panels settling must not rename it: after a step the base is unknown and the name stays
                    _writeEntry('replace', next, { of: from, ...(_entryBase !== undefined && !_labelFixed ? { label: describeFrom(_entryBase, view, path) } : {}) });
                }
                _historyPolicy.written({ now, path, key: valueEvent ? _actionKey : action, capped });   // a select's value is already set when its input event flushes the key before: the view written holds the change of the action now current
            } else {
                _historyPolicy.baseline({ path });
            }
            _urlSyncView = key; _begun = _labelFixed = false;
            if (_historyPolicy.seen()) _openingSnap = null;
            if (_revertLate) { _revertLate = false; _emit({ said: null, failed: true }); }      // the entry that step was to reach is gone: it is over, its view not on screen
        } catch (e) {
            // replaceState can throw in sandboxed iframes; never fatal
            console.debug('URL sync skipped:', e);
        }
    }

    /**
     * Back or Forward landed on an entry this page wrote: show that view. A second step while one is applied does not wait for its cells: it is taken
     * at once, from the address then. Nothing is recorded while it runs (_syncUrlNow); afterwards the view on screen is the one the address holds, or one to record.
     * @private
     */
    async function _onHistoryStep() {
        if (_historyBusy) { _historyAgain = true; applier.overtake(); return; }
        _historyBusy = true;
        let failed = false;
        let left = null;        // the entry, when the user opened something else before its view stood
        try {
            // a load in flight is the user's to leave: it is aborted, and the entry is opened as a link opens it
            const marker = SessionManager.restoreMarker();
            if (host.isLoadingDataset() || (marker && marker.hold > 0)) host.supersedeLoads('History step');
            do {
                _historyAgain = false;
                if (steppingOut()) break;      // asked in the turn in which the address is read
                left = await applier.apply();
            } while (_historyAgain);
        } catch (error) {
            failed = true;
            console.error('Applying the history entry failed:', error);
            host.notify('View not restored', error.message || 'Could not show that view.', 'error');
        } finally {
            // the dataset of the entry did not open: the screen is the view before the step. The browser goes back to that view's entry, but not
            // onto a proposal that Discard or Back is leaving: a step onto it is stepped out of (app/preview-entry.js)
            if (left && left.failed) { failed = true; left = null; _said = null; _begun = false; }
            if (!failed || previewEnding() || steppingOut() || !stepReturn.back(() => { _historyBusy = false; })) _endStep(left, failed);
        }
    }
    /** The step's view stands: what is on screen is what the address holds, or one to record. @private */
    function _endStep(left, failed = false) {
        const out = steppingOut();      // the browser is on an entry nobody is shown
        if (!out) stepReturn.shown();
        try {
            // what is on screen is the entry's view now: later settling is no change to push
            _urlSyncView = left ? `${left.datasetPath}\n${left.view ? viewJson(left.view) : ''}` : _liveViewKey();
            _landedAt = Date.now();
            _historyPolicy[left ? 'written' : 'landed']({ now: _landedAt, path: _urlSyncView.split('\n')[0] });
        } catch { /* bookkeeping only: the next sync takes what is on screen */ }
        _historyBusy = false;
        if (left) _syncUrlSoon();      // what was opened instead is an entry of its own
        if (out) { _emit(); return; }
        const said = _said;
        _said = null;
        _emit({ said, failed, overtaken: !!left });
    }

    /**
     * A long change starts and its target view is known: its entry exists from now, not once the load has settled, so a Back
     * pressed meanwhile returns to the view before it. The change pending on the view on screen is written first, as its own
     * entry; the target is then pushed, and the write after the load replaces it (policy `capped`). Call it BEFORE the caller
     * touches the screen. Best effort: false means the ordinary write after the load makes the entry.
     * @param {{path: string, view: Object, label?: string}} target - path: the dataset's label ('' writes nothing); label: the name of the step, when the caller knows it better than the difference of the views does;
     *   `since`: `steps()` when the user asked for this: a step taken since, or still being applied, has won; own: the user's view, opened from a proposal that could not be left: what is on screen is not theirs and is not written first
     *   `into`: the position of an entry this same act of the user's made already (a switch of dataset): while it is on screen, the view takes its place, and both are one step; `from`: the proposal `view` was taken from, if any (`proposalOnScreen`): once it has gone the caller stops
     * @returns {Promise<boolean|string|null>} whether an entry was pushed ('joined': `into` took it); null when the user stepped meanwhile (the caller stops: the step won)
     */
    async function begin({ path, view, label = null, preview = null, own = false, into = null, from = null, since = null, still = null, asked = null }) {
        if (!_urlSyncOn || (_historyBusy && since === null) || host.noDataView()) return false;
        const epoch = since === null ? _historyEpoch : since;
        clearTimeout(_urlSyncTimer);
        _urlSyncTimer = null;
        let hasPanels = withPanels(view), payload = (await Promise.all([own ? _syncTail : _syncUrlNow({ key: _actionKey }), hasPanels ? encodeViewPayload(view) : null]))[1];
        const joined = into !== null && into === ((history.state && history.state.azIdx) || 0) && _entryBase !== undefined;
        // the user stepped (Back, Undo) while the pending change was written: the change they asked for is over, the caller stops
        if (epoch !== _historyEpoch || _historyBusy || proposalGone(from) || (still && !still())) return null;
        if (asked && asked.at !== position()) hasPanels = payload = null;      // `asked` was of the entry that was on screen at the press
        _actionKey = _keys.next('begin');       // a new action: the view this makes is a history entry of its own, not a change of the one before
        _actionAt = Date.now();
        if (!path || (!preview && !own && notToBeWritten(viewIsOf()))) return false;      // the first view of a tab stays one entry (Back from it leaves the app); and none of the user's behind the entry of a proposal that opens
        if (!joined && _historyPolicy.decide({ now: _actionAt, path, key: _actionKey, acted: true }) !== 'push') return false;
        const next = syncedLocation(window.location.href, path, payload);
        if (!next) return false;
        if (!joined) _entryBase = _urlSyncView !== null ? _urlSyncView : _openedViewKey;
        _labelFixed = !!label;
        _writeEntry(joined ? 'replace' : 'push', next, { label: label || describeFrom(_entryBase, view, path), of: preview || from });
        _historyPolicy.written({ now: Date.now(), path, key: _actionKey, capped: true });
        _urlSyncView = `${path}\n${hasPanels ? viewJson(view) : ''}`;
        _asked.note(path, hasPanels ? view : null, preview || from);
        _begun = true; _shown = false;
        return joined ? 'joined' : true;
    }

    /**
     * What the caller changes next, in the same turn, belongs to the entry at `position`, which this same act of the user's made: the next write
     * rewrites it, and one Undo takes both. Resolves false where that entry is not on screen any more: the change is then a step of its own.
     */
    async function join(position) {
        const epoch = _historyEpoch;
        clearTimeout(_urlSyncTimer);
        _urlSyncTimer = null;
        await _syncUrlNow({ key: _actionKey });
        if (epoch !== _historyEpoch || _historyBusy || _entryBase === undefined || position !== ((history.state && history.state.azIdx) || 0)) return false;
        _begun = true; _shown = false; _asked.note();      // what follows is on screen: nothing older is asked for
        _syncUrlSoon();
        return true;
    }

    /** The dataset of the view begin() made an entry for did not open: back to the entry on screen, whose view still stands. */
    function takeBack(pushed, at = null) {
        if (pushed === 'joined' || (at !== null && position() > at)) { _syncUrlSoon(); return; }      // the entry stays the switch's: it takes the view on screen again; or the user's own stands above it (`at`: its place)
        if (pushed) _historyBusy = stepReturn.back(() => { _historyBusy = false; }, -1);
    }

    /** Whether the user's choice of `datasetPath` leaves a dataset that is open for another. */
    function isSwitch(datasetPath) {
        return DatasetState.get().status === 'open' && host.labelOf(datasetPath) !== host.labelOf(host.openPath());
    }
    /**
     * `begin` for a switch of dataset: the panels on screen, retargeted (not the store or the cells of the dataset it leaves). The caller does
     * not wait for it: the pending change and the view on screen are taken in the synchronous part, before the load touches anything, and the
     * dataset is opening from the click as it always was; the entry follows within a few milliseconds. `own`: the user's view, where another is shown.
     */
    function beginSwitch(datasetPath, own = SessionManager.captureView()) {
        const view = { ...own };
        delete view.store;
        delete view.subset;
        return begin({ path: host.labelOf(datasetPath), view });
    }

    function _releaseStep() {
        _stepPending = false;
        _queued = 0;
        clearTimeout(_stepTimer);
        _stepTimer = null;
    }
    /** The steps each way and their names; a change not written yet counts as one more Undo (it is written as its own entry before the step). */
    function status() {
        if (previewEnding() && stepOutAwaited()) return { undo: { n: 0, label: null }, redo: { n: 0, label: null } };      // `step` takes none
        // not while a step is being applied: the panels are half way to the entry's view, which looks like a change nobody wrote
        const pending = !_begun && !_historyBusy && _urlSyncView !== null && !host.noDataView() && !host.isLoadingDataset() && _changedSinceWrite();
        return ledger.status((history.state && history.state.azIdx) || 0, pending);
    }
    /**
     * Undo (-1) or Redo (+1) one step: the pending change is written first (so it is a step too), then the browser steps. Presses made while a step
     * is on its way queue and are taken at its landing in one history.go. Nothing waits for a load: a step during one ends it.
     * @param {number} direction
     * @returns {Promise<boolean>} whether a step was taken or queued
     */
    async function step(direction) {
        if (_stepPending) { _queued += direction; return true; }
        if (previewEnding() && stepOutAwaited()) return false;      // Discard's step has not landed: with this one it would go too far
        _stepPending = true;
        clearTimeout(_stepTimer);
        _stepTimer = null;      // no clock while the pending change is written: that can take as long as a busy page takes
        clearTimeout(_urlSyncTimer);
        _urlSyncTimer = null;
        // a close or split the view transition has not made yet is a change to write first: the step undoes it
        await LayoutMotion.whenChanged();
        await _syncUrlNow({ key: _actionKey });
        const now = status();
        const way = direction < 0 ? now.undo : now.redo;
        if (!way.n) { _releaseStep(); return false; }
        _said = `${direction < 0 ? 'Undone' : 'Redone'}${way.label ? `: ${way.label}` : ''}`;
        if (direction < 0) history.back(); else history.go(ledger.over((history.state && history.state.azIdx) || 0, 1));
        // The landing frees the next press (popstate). A step that never lands frees it after this long: the clock runs from the browser's own
        // step, never from the press, so a slow step (a busy computer) is not mistaken for one that was lost and a second press queues behind it.
        _stepTimer = setTimeout(_releaseStep, 5000);
        return true;
    }

    const api = {
        watchActions: _watchActions, noteBootTarget: _noteBootTarget,
        holdAddress(url) { _cancelledLink = { url }; },
        start: _startUrlSync,
        soon: _syncUrlSoon, push: (url, label) => _writeEntry('push', url, { label }),
        /** The address follows the view now, a pending write dropped; `key: {}`, which no action has, makes what changed an entry of its own. */
        writeNow(options = {}) {
            clearTimeout(_urlSyncTimer);
            _urlSyncTimer = null;
            return _syncUrlNow(options);
        },
        putState: (state, url = window.location.href) => _replace(state, url),      // of a preview a reload leaves (app/preview-entry.js)
        begin, join, takeBack, status, step, isSwitch, beginSwitch, askedOver,
        setRight(act) { if (_historyBusy) act(); else _urlSyncView = heldAfter(act, _urlSyncView, () => _liveViewKey()); },      // see heldAfter(); a step under way notes its view as it ends
        /** Call `fn({said, failed})` when the steps, their names or the entry on screen change (both only of a step that ended; failed: its view is not on screen); returns what stops it. */
        subscribe(fn) { _listeners.add(fn); return () => _listeners.delete(fn); },
        changedSinceBegun: (view) => typeof _entryBase !== 'string' || _changedSinceWrite(_entryBase, view),      // whether `view` has a change that the entry under the one begun last does not hold
        /** Whether an entry begun or a step has not landed yet: the view on screen is not the one the history names. `stepAsked`: a button's or a key's step alone, until it lands; not the loading after. */
        stepAsked: () => _stepPending, underWay: () => (_begun && !_shown) || _stepPending || !!_historyBusy, turning: () => _revertedBack || _revertLate,      // `turning`: a Back took back a change not yet written, no more: the page steps forward again. Where that step stays out, too: the view on screen is not that entry's
        /** The view of the entry begun last is on screen. */
        shown: () => { _shown = true; },
        /** How many steps of the user's (Back, Forward) this page took: a caller that began compares it to know it was left. */
        steps: () => _historyEpoch, recorded: () => _historyPolicy.seen()      // `recorded`: the view this page opened with has its entry, or its address held it
    };
    return api;
}
