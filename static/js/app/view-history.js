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
import { ownNavigation, addressUnseen, hasWritten } from '../utils/own-navigation.js'; import { PAGE_ID } from '../utils/page-id.js'; import { leftSinceAct } from '../utils/page-leaving.js';
import { createHistoryPolicy, unrecordedChange, openingEntry, viewJson, sameButFilledIn } from '../utils/url-history.js';
import { encodeViewPayload, syncedLocation } from '../utils/deeplink.js';
import { describeFrom } from '../utils/step-label.js';
import { createHistoryApplier } from './history-apply.js';
import { createAskedView, hasPanels as withPanels, withCellsShown } from './asked-view.js';
import { createStepLedger, createStepReturn } from './step-ledger.js';
import { createActionKeys } from './action-keys.js';
import { createPageFocus } from './page-focus.js';
import { setBeyond } from '../utils/autosave-document.js'; import { hashString } from '../utils/last-sessions.js';
import { watchLinkNavigation } from './link-navigation.js';
import { createUndoControls } from './undo-controls.js';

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
 * @param {Function} host.supersedeLoads - abort the loads in flight (why); true: a view was cut off whose panels were on the screen already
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
    // The view the page opened with, kept when the user acts before the address first follows the view (400 ms after the first draws are done):
    // that view is the tab's first history entry, and the change made meanwhile the second ({path, json}, utils/url-history.js openingEntry)
    let _openingSnap = null;
    let _bootTarget = null;     // the link's own view, until the page shows it
    /** The view the page was asked to open: the link's. After a reload, what the user changed last and the address did not have yet (this window's autosave says so) is opened, over it. */
    function _noteBootTarget(deepLink, navigation) {
        const kept = navigation ? SessionManager.getAutosaveSession() : null, path = deepLink && deepLink.view ? host.labelOf(deepLink.datasetPath) : null;
        const over = path && !SessionManager.startHeldBack(kept) ? _keptOver(deepLink, navigation) : null; _marked = !!over;
        if (over) { _openingSnap = { path, json: viewJson(deepLink.view) }; deepLink.view = over; } else if (kept && kept.beyond) _unmark();
        _bootTarget = path ? { path, json: JSON.stringify(deepLink.view), raw: true } : null;
        if (!path && history.state && history.state.azHeld) { _notOpened = true; _openingSnap = history.state.azHeld; }      // the start screen, reloaded
    }
    /** After a reload: the view with what the user changed last, where this window's autosave says that the address did not have it yet; else null. */
    function _keptOver(link, navigation) {
        const kept = navigation === 'reload' ? SessionManager.getAutosaveSession() : null;
        return kept && kept.view && (kept.beyond || '').split(' ').includes(_here()) && host.labelOf(kept.dataset) === host.labelOf(link.datasetPath) ? kept.view : null;
    }
    // from the page's first moment: a page left before its first view stands still holds what the address does not have
    setBeyond(() => { if (_urlSyncOn || !_marked) _marked = !_left && !_historyBusy && _unrecorded(_held()); return _marked && !_left ? _here() + (_older ? ` ${_older}` : '') : null; });
    // `_marked`: the autosave says that it goes beyond this address: until the address is written, unless the page is going. `_older`: what this entry's address was before its last rewrite: a browser may reload that
    let _marked = false, _leaving = false, _older = null;
    const _here = () => `${window.location.href.length}.${hashString(window.location.href)}`;      // short: the address holds the whole view
    function _unmark() { _marked = false; SessionManager.forgetBeyond(); }
    let _actionsWatched = false;
    const _historyPolicy = createHistoryPolicy();
    let _historyBusy = false;       // a history entry is being applied
    let _historyAgain = false, _cellsCame = false;      // another step came meanwhile; other cells the user asked for are on screen, and took no entry
    const position = () => (history.state && history.state.azIdx) || 0, _asked = createAskedView(position);
    let _begun = false;             // a long change's entry was pushed at its start and the write after it has not landed: a load in flight, no unrecorded change
    // The action a change belongs to (utils/url-history.js): one key per control taking repeated input, a new one for every discrete action
    let _actionKey = null, _actionAt = 0;       // that key, and when the user last acted
    const _actions = createActionKeys(), _pageFocus = createPageFocus();
    let _landedAt = 0, _steppedAt = 0;      // when a history entry was last applied, and when the last step landed on one
    // whether the page began to go since the user last acted: a dataset without an answer did not fail, and the address stays as it is, with nothing on screen to write over it
    const _goes = () => { if (!leftSinceAct(Math.max(_actionAt, _steppedAt))) return false; _historyBusy = _begun = false; try { _urlSyncView = _liveViewKey(); } catch { /* bookkeeping only */ } return true; };
    let _ahead = null;              // what begin() made an entry for has not come yet: the view of the entry before it, and since when a change is the user's own
    let _historyIndex = 0;          // the position of the entry on screen among the entries this page wrote
    const stepReturn = createStepReturn();     // a step whose dataset does not open goes back to the entry on screen
    let _historyEpoch = 0;          // counts Back and Forward steps; a write started before one is dropped
    let _revertGate = null;         // open while a revert's forward step is on its way: a write in flight waits
    let _revertOpen = null;
    let _revertEpoch = -1;          // the epoch the revert's Back made: a write begun before it is still wanted
    let _revertedBack = false;      // the Back just taken was turned into a revert of an unrecorded change
    let _notOpened = false;      // the address was asked for a view that was not opened (its question canceled, or its page ended while it drew it): nothing is written until something is opened
    const applier = createHistoryApplier({ ...host, again: () => _historyAgain });
    const ledger = createStepLedger();
    let _entryBase;                 // the key (dataset and view) of the entry before the one on screen, when this page pushed the one on screen; undefined after a step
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
    /**
     * Every history write of this module goes through here. A push is one entry further (azIdx + 1), a replace rewrites the one on screen.
     * The entry carries the name of the step that made it (`azDid`, A3 of the design): a label, null for none (the tab's first entry),
     * undefined to keep the one the entry has.
     * @param {'push'|'replace'} mode
     * @param {string} url
     * @param {{label?: ?string, asks?: boolean}} [options] - asks: see asks() below; it goes with the next write of the entry
     */
    function _writeEntry(mode, url, { label, asks } = {}) {
        if (addressUnseen()) return;
        // an entry without our mark is a fragment somebody opened that is no link: it takes this view, one step after the page's own; the tab's first stays the first
        const foreign = !(history.state && history.state.azPage), old = { ...history.state, azAsks: asks, azHeld: undefined, azPage: PAGE_ID, ...(foreign && hasWritten() ? { azIdx: _historyIndex + 1 } : {}) };
        if (foreign) mode = 'replace'; if (mode === 'push' || (foreign && hasWritten())) _older = null; else if (url !== window.location.href) _older = _here(); const named = label !== undefined ? label : (mode === 'replace' ? old.azDid : undefined);
        const did = typeof named === 'string' && named.length > 60 ? named.slice(0, 59) + '\u2026' : named;
        if (mode === 'push') {
            _historyIndex = (old.azIdx || 0) + 1;
            ownNavigation(() => history.pushState({ ...old, azIdx: _historyIndex, azDid: did }, '', url));
            ledger.pushed(_historyIndex, did);
        } else {
            ownNavigation(() => history.replaceState({ ...old, azDid: did }, '', url));
            if (foreign) ledger.pushed(_historyIndex = old.azIdx || 0, did); else ledger.replaced(old.azIdx || 0, did);
        }
        ledger.stamp(did);
        if (_marked && !_leaving && !leftSinceAct(_actionAt)) _unmark();      // a page about to go keeps it: the browser may open the address of before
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
        // before the first write: the view as it was before this action is the opening view (these listeners run before the control's own)
        // (the focus signals come after the change they name: no opening view to take from them)
        const signal = _pageFocus.signals(event);
        if (signal && (!_urlSyncOn || _historyBusy)) return;      // a step sets the focus of its entry by itself
        if (signal && _pageFocus.note(event)) return _syncUrlSoon();      // the page's own: into the entry that stands
        // a snapshot of the link as asked for (before the panels were built) gives way to the view once they are
        if ((_openingSnap === null || _openingSnap.raw) && !_historyPolicy.seen() && !_historyBusy) {
            try { _openingSnap = _captureOpening() || _openingSnap; } catch { /* the link's own view stays */ }
        }
        if (!_urlSyncOn) {
            _actionKey = _actions.of(event);
            _actionAt = Date.now();
            return;
        }
        const key = _actions.of(event);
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
     * The view the page opened with, as the first history entry holds it: what is on screen when a dataset is open (or opening) with panels
     * and no restore running, else the link the page was asked to open; null when neither can be named. @returns {{path: string, json: string}|null}
     */
    function _captureOpening() {
        const current = _currentPath();
        // Panels still being built (their axis rows are held) are not yet the view the page opened with. Once their controls are live it is the one
        // the link asked for, though the first loads may still be reading: that is when a user can act, and what they did is the change after it.
        const building = !!document.querySelector('[data-axis-controls="loading"]');
        if (current && !host.noDataView() && !building) {
            const view = SessionManager.captureView();
            if (Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0) {
                return { path: current, json: viewJson(view) };
            }
        }
        return _bootTarget ? { ..._bootTarget } : null;
    }
    function _startUrlSync() {
        if (_urlSyncOn || _left) return;
        if (_keeps && _place() < _began) { setTimeout(() => { _keeps = false; _startUrlSync(); }, 2000); return; }      // on its way back onto the entry of a change made just before Back: the landing starts it (below), or the clock where none comes
        _urlSyncOn = true;
        // the page starts with the entry it was opened on: its own name goes into the Navigation API's state, which the writes of page start dropped
        stepReturn.shown();
        ledger.reset((history.state && history.state.azIdx) || 0);
        ledger.stamp(history.state && history.state.azDid);
        window.addEventListener('pageshow', (event) => { _leaving = false; if (event.persisted) ledger.reset((history.state && history.state.azIdx) || 0); });
        // what the address holds before the first write: the opening view when the user already changed something
        try { _openedViewKey = _openingSnap && !_openingSnap.held ? `${_openingSnap.path}\n${_openingSnap.json}` : _liveViewKey(); } catch { _openedViewKey = null; }
        // Back and Forward step through the views the address recorded
        window.addEventListener('popstate', (event) => {
            // only the entries this page wrote (a fragment someone typed has no state: hashchange reloads for it)
            if (!event.state || !event.state.azPage) return;
            const index = event.state.azIdx || 0, from = _historyIndex;
            _historyIndex = index; _older = null;
            // back from a step whose dataset did not open: the screen already shows this entry's view
            if (stepReturn.arrived(index)) {
                _historyBusy = _begun = _labelFixed = false; _entryBase = undefined;
                // what this entry holds is written; what else is on screen is the user's where they acted since, else a trace of what did not come
                if (_ahead && _actionAt > _ahead.since) { _urlSyncView = _ahead.before; _syncUrlSoon(); } else try { _urlSyncView = _liveViewKey(); } catch { /* the next sync takes it */ }
                _ahead = null;
                try { _historyPolicy.landed({ now: Date.now(), path: _urlSyncView.split('\n')[0] }); } catch { /* the next sync takes what is on screen */ }
                ledger.wentBack(index, from);
                ledger.landed(index);
                _releaseStep();
                _emit();
                return;
            }
            // the second step of a revert (below) is no new step of the user's: it lands on the entry just left
            const landing = _revertedBack;
            // Every write waiting or on its way belongs to the view before this step: none may land after it
            if (!landing) {
                _historyEpoch++;
                _actions.released();
            }
            _urlSyncTimer = clearTimeout(_urlSyncTimer);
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
                if (go !== 0) { history.go(go); return; }
            }
            // A change not written yet is no entry to go back to: Back shows the last recorded view,
            // which is the entry just ahead of this one
            if (back && !_historyBusy && !landing && _unrecorded(_held())) {
                _revertedBack = true;
                // A write already on its way holds the view before the change Back undoes (it was taken at its
                // start): it waits for the revert to land and is then written on that entry, so Back shows it.
                // Dropping it showed the entry before, under load.
                _revertEpoch = _historyEpoch;
                _revertGate = new Promise(resolve => { _revertOpen = resolve; });
                // never left shut: if the forward step does not come, the write goes on
                setTimeout(() => { if (_revertOpen) _revertOpen(); }, 2000);
                history.forward();
                return;
            }
            _ahead = null; _begun = false;     // a step ends the load's standing as the entry still to be written
            _labelFixed = false;
            _entryBase = undefined;
            ledger.landed(index);
            _revertedBack = false;
            _releaseStep();
            _emit();
            if (landing) {
                const open = _revertOpen;
                _revertGate = _revertOpen = null;
                if (open) open();
                _syncTail.then(_keepThenBack);      // the write that waited is written (on this entry) before the entry is shown
                return;
            }
            _onHistoryStep();
        });
        SessionManager.onViewMayHaveChanged(_syncUrlSoon);
        _watchActions();
        // leaving the page: what is pending is written, not lost
        const flushPending = () => { if (_urlSyncTimer) api.flush(); };
        window.addEventListener('pagehide', () => { _leaving = true; flushPending(); });      // that write may end too late for a reload; before the first write the address holds the opening view
        document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') flushPending(); });
        // a new or reset session default is in the address at once: a reload before the delay must not read the old one
        onSessionStyleChange(() => _syncUrlNow({ key: _actionKey }));
        _syncUrlSoon();
        createUndoControls({ history: api }).start();
    }
    // from the page's start: a link put in the address while the first view still opens reloads too, or that view would write over it
    watchLinkNavigation({ behind: () => !_urlSyncOn || _notOpened || _addressBehindView(),      // (still opening, or its question was canceled: not there)
        stop: () => { _left = true; _urlSyncOn = false; _urlSyncTimer = clearTimeout(_urlSyncTimer); _unmark(); }, leave: () => SessionManager.leaveOnPurpose() });
    /** Back over a change that no entry holds, on the entry it was made on: the change is written as an entry of its own, and left: Redo has it. @private */
    async function _keepThenBack() {
        const at = _historyIndex = position();
        try {
            if (_unrecorded(_held())) await api.writeNow({ key: _actions.next('back'), force: true });      // also while the first plots still draw
            if (position() > at && await step(-1)) return;
        } catch (error) { console.error('The change before Back was not written:', error); _releaseStep(); }
        _onHistoryStep();
    }
    // a step before the first view stands: the entry it landed on is opened as the page starts with it; a change made meanwhile is written first, as for a Back later on
    let _keeps = false; const _place = () => window.navigation?.currentEntry?.index ?? position(), _began = _place();
    window.addEventListener('popstate', (event) => {
        if (_urlSyncOn || _left || !event.state || !event.state.azPage) return;
        const away = _place() - _began;
        if (away < 0 && _unrecorded(_held())) { _keeps = true; history.go(-away); return; }
        if (!away && _keeps) { _keeps = false; _startUrlSync(); _keepThenBack(); return; }
        _left = true;
        SessionManager.leaveOnPurpose();
        window.location.reload();
    });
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
    function _liveViewKey() {
        const view = SessionManager.captureView();
        const hasPanels = Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0;
        const path = _currentPath();
        return `${path}\n${hasPanels ? viewJson(view) : ''}`;
    }
    /** What the address holds: the view last written, or the link the page opened with before the first write. */
    const _held = () => _urlSyncView ?? _openedViewKey ?? (_openingSnap && !_openingSnap.raw && !_openingSnap.held ? `${_openingSnap.path}\n${_openingSnap.json}` : null);
    /** Whether the view on screen differs from what the address holds, a write pending or not. @private */
    function _addressBehindView() {
        // a layout shown without data is not written to the address: it holds the link that opened it
        if (host.noDataView()) return false;
        const held = _held();      // a write still pending is no reason by itself: only a view that differs from it is
        if (held === null) return false;
        try { return _liveViewKey() !== held; } catch { return false; }
    }
    /** Whether the view on screen differs from the last one written by more than a settling panel would: a change no entry holds yet. @private */
    function _changedSinceWrite(held = _urlSyncView) {
        try {
            const now = _liveViewKey(), live = now.split('\n');
            const [path, json] = _pageFocus.over(held, now).split('\n');
            if (live[0] !== path) return true;
            if (!json) return live.slice(1).join('\n') !== '';
            return unrecordedChange(SessionManager.captureView(), JSON.parse(json));
        } catch { return false; }
    }
    /** Whether the view on screen has a change no history entry holds yet. One on its way to being written counts, as the view written last lacks it; a write of what a control only notes for itself does not. @private */
    function _unrecorded(held = _urlSyncView) {
        if (host.noDataView() || host.isLoadingDataset() || _begun || held === null) return false;
        return _changedSinceWrite(held);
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
        const epoch = _historyEpoch;
        // An entry of the history being applied (Back, Forward) is not a change to record
        if (_historyBusy) return;
        // A load in flight, a restore drawing its panels, or a layout shown without data is not a view to keep (`force`: Close all, whose empty view is settled)
        if (host.noDataView()) return;
        const marker = SessionManager.restoreMarker();
        if (!force && (host.isLoadingDataset() || (marker && marker.hold > 0))) return _syncUrlSoon();
        try {
            const view = SessionManager.captureView(), pages = _pageFocus.parts();
            const hasPanels = Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0;
            const json = hasPanels ? viewJson(view) : '';
            // as the data directory names it (bm_aging.zarr), the form a link is opened by
            const path = _currentPath();
            const key = `${path}\n${json}`;
            // a view that was not opened keeps its entry until something is opened
            if (_notOpened) { if (!path && !hasPanels) return; _notOpened = false; }
            if (key === _urlSyncView) { _begun = false; _labelFixed = false; return; }
            const payload = hasPanels ? await encodeViewPayload(view) : null;
            // a change the user made before the first write: the view the page opened with is the entry before it
            const opening = openingEntry({ written: _historyPolicy.seen(), snap: _openingSnap?.held ? { ..._openingSnap, path: host.labelOf(_openingSnap.path) } : _openingSnap, path, view });   // held before the datasets were listed: named as they are now
            const openingPayload = opening && opening.json ? await encodeViewPayload(JSON.parse(opening.json)) : null;
            await before;
            // a Back or Forward came meanwhile: this view is not the one to write
            if (_revertGate) await _revertGate;
            if (_historyBusy || !_urlSyncOn) return;
            if (epoch !== _historyEpoch && !(epoch + 1 === _historyEpoch && _revertEpoch === _historyEpoch)) return;
            if (key === _urlSyncView) return;
            const next = syncedLocation(window.location.href, path, payload);
            // Changed while encoding, or a link was opened that the page is about to be told of: the next tick takes it
            if (host.isLoadingDataset() || addressUnseen()) return _syncUrlSoon();
            if (next && new URL(next, window.location.href).href === window.location.href) {
                // the address holds this view already: an entry for it would be a Back that does nothing
                _historyPolicy.baseline({ path });
            } else if (next && _urlSyncView !== null && sameButFilledIn(key, _pageFocus.over(_urlSyncView, key, pages))) {
                _writeEntry('replace', next);      // the store's fingerprint came, an automatic size, a focus the page set: the address takes it, no entry of its own
            } else if (next) {
                // A settled change starts a history entry, or rewrites the one it continues (utils/url-history.js)
                const now = Date.now();
                const openingUrl = opening ? syncedLocation(window.location.href, opening.path, openingPayload) : null;
                if (openingUrl) {
                    // both history calls are one synchronous stretch: no popstate falls between them
                    _writeEntry('replace', openingUrl);
                    _historyPolicy.written({ now, path: opening.path, key: null });
                }
                // what the user changes while a long change's load runs is part of its entry: the write after the load rewrites it
                if (!_begun && _historyPolicy.decide({ now, path, key: action, acted: _actionAt > _landedAt }) === 'push') {
                    // named from the view the address held until now; the changes of the same action rewrite the name from there
                    _entryBase = _urlSyncView !== null ? _urlSyncView : opening ? `${opening.path}\n${opening.json}` : _openedViewKey;
                    _writeEntry('push', next, { label: describeFrom(_entryBase, view, path) });
                } else {
                    // a step's panels settling must not rename it: after a step the base is unknown and the name stays
                    _writeEntry('replace', next, _entryBase !== undefined && !_labelFixed ? { label: describeFrom(_entryBase, view, path) } : {});
                }
                _historyPolicy.written({ now, path, key: valueEvent ? _actionKey : action, capped });   // a select's value is already set when its input event flushes the key before: the view written holds the change of the action now current
            } else {
                _historyPolicy.baseline({ path });
            }
            _urlSyncView = key;
            _begun = false;
            _labelFixed = false;
            if (_historyPolicy.seen()) _openingSnap = null;
        } catch (e) {
            // replaceState can throw in sandboxed iframes; never fatal
            console.debug('URL sync skipped:', e);
        }
    }

    /**
     * Back or Forward landed on an entry this page wrote: show that view. A second step while one is applied is taken after it, from the address
     * then. Nothing is recorded while it runs (_syncUrlNow); afterwards the view on screen is the one the address holds, or one to record.
     * @private
     */
    async function _onHistoryStep() {
        _steppedAt = Date.now(); if (_historyBusy) { _historyAgain = true; host.leaveQuestion(); return; }
        _historyBusy = true;
        let left = null;        // the entry, when the user opened something else before its view stood
        try {
            // a load in flight is the user's to leave: it is aborted, and the entry is opened as a link opens it
            const marker = SessionManager.restoreMarker();
            const anew = (host.isLoadingDataset() || (marker && marker.hold > 0)) && host.supersedeLoads('History step');
            do {
                _historyAgain = _cellsCame = false;
                left = await applier.apply(anew);
            } while (_historyAgain);
        } catch (error) {
            console.error('Applying the history entry failed:', error);
            host.notify('View not restored', error.message || 'Could not show that view.', 'error');
        } finally {
            const failed = !!(left && left.failed);      // the dataset of the entry did not open: the screen is the view before the step
            if (failed) { left = null; _said = null; _begun = false; }
            if (!(failed && _goes()) && (!failed || !stepReturn.back(() => { _historyBusy = false; }))) _endStep(left, failed);
        }
    }
    /** The step's view stands: what is on screen is what the address holds, or one to record. @private */
    function _endStep(left, failed) {
        let own = null;
        stepReturn.shown();
        try {
            // what is on screen is the entry's view now: later settling is no change to push. What the user changed in it while it loaded is one
            own = !left && !failed && _actionAt > _steppedAt ? applier.changed(_cellsCame) : null;
            _urlSyncView = own || (left ? `${left.datasetPath}\n${left.view ? viewJson(left.view) : ''}` : _liveViewKey());
            _landedAt = own ? _steppedAt : Date.now();
            _historyPolicy[left ? 'written' : 'landed']({ now: _landedAt, path: _urlSyncView.split('\n')[0] });
        } catch { /* bookkeeping only: the next sync takes what is on screen */ }
        _historyBusy = false; if (failed) { _urlSyncView = null; _begun = true; }      // the entry of a dataset that did not open, and none to go back to: it takes the view on screen
        if (left || own || failed) _syncUrlSoon();      // what was opened instead, or changed, is an entry of its own
        const said = _said;
        _said = null; _emit({ said });
    }

    /**
     * A long change starts and its target view is known: its entry exists from now, not once the load has settled, so a Back
     * pressed meanwhile returns to the view before it. The change pending on the view on screen is written first, as its own
     * entry; the target is then pushed, and the write after the load replaces it (policy `capped`). Call it BEFORE the caller
     * touches the screen. Best effort: false means the ordinary write after the load makes the entry.
     * @param {{path: string, view: Object, label?: string}} target - path: the dataset's label ('' writes nothing); label: the name of the step, when the caller knows it better than the difference of the views does
     *   asked: what `askedOver` gave, when `view` was made from it; came: its cells are on screen already, so a step under way writes them at its end
     * @returns {Promise<boolean|string|null>} whether an entry was pushed ('cells kept': with the part of the cells on screen, for `view` names none); null when the user stepped meanwhile (the caller stops: the step won)
     */
    async function begin({ path, view, label = null, asked = null, came = false }) {
        if (_historyBusy && came) _cellsCame = true;
        if (!_urlSyncOn || _historyBusy || (came && _begun) || host.noDataView()) return false;      // cells that came late: a later choice has its entry already
        const epoch = _historyEpoch, given = view;
        if (path && path === _currentPath() && !host.isLoadingDataset()) view = withCellsShown(view);
        clearTimeout(_urlSyncTimer);
        _urlSyncTimer = null;
        let hasPanels = withPanels(view), payload = (await Promise.all([_syncUrlNow({ key: _actionKey }), hasPanels ? encodeViewPayload(view) : null]))[1];
        // a new action: the view this makes is a history entry of its own, not a change of the one before
        _actionKey = _actions.next('begin');
        _actionAt = Date.now();
        // the user stepped (Back, Undo) while the pending change was written: the change they asked for is over, the caller stops
        if (epoch !== _historyEpoch || _historyBusy) return null;
        if (asked && asked.at !== position()) hasPanels = payload = null;      // `asked` was of the entry that was on screen at the press
        // the first view of a tab stays one entry (Back from it leaves the app)
        if (!path) return false;
        if (_historyPolicy.decide({ now: _actionAt, path, key: _actionKey, acted: true }) !== 'push') return false;
        const next = syncedLocation(window.location.href, path, payload);
        if (!next || addressUnseen()) return false;
        const before = _held(), late = _changedSinceWrite(before);      // a change whose write was put off
        _entryBase = before;
        _labelFixed = !!label;
        _writeEntry('push', next, { label: label || describeFrom(_entryBase, view, path) });
        _historyPolicy.written({ now: Date.now(), path, key: _actionKey, capped: true });
        _urlSyncView = `${path}\n${hasPanels ? viewJson(view) : ''}`;
        _asked.note(path, hasPanels ? view : null); _begun = true; _ahead = { before, since: late ? 0 : _actionAt };
        return view === given ? true : 'cells kept';
    }

    /** The dataset of the view begin() made an entry for (at the position `at`) did not open: back to the entry on screen, whose view still stands. */
    function takeBack(pushed, at) {
        if (pushed && position() > at) _syncUrlSoon();      // the user's own stands above it by now
        else if (pushed && position() === at && !_goes()) _historyBusy = stepReturn.back(() => { _historyBusy = false; }, -1);
    }

    /** Whether the user's choice of `datasetPath` leaves a dataset that is open for another. */
    function isSwitch(datasetPath) {
        return DatasetState.get().status === 'open' && host.labelOf(datasetPath) !== host.labelOf(host.openPath());
    }
    /**
     * `begin` for a switch of dataset: the panels on screen, retargeted (not the store or the cells of the dataset it leaves). The caller does not wait
     * for it: the pending change and the view on screen are taken in the synchronous part, before the load; the entry follows within a few milliseconds.
     */
    function beginSwitch(datasetPath) {
        const view = { ...SessionManager.captureView() };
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
        _stepPending = true;
        clearTimeout(_stepTimer);
        _stepTimer = null;      // no clock while the pending change is written: that can take as long as a busy page takes
        clearTimeout(_urlSyncTimer);
        _urlSyncTimer = null;
        await _syncUrlNow({ key: _actionKey });
        const now = status();
        const way = direction < 0 ? now.undo : now.redo;
        if (!way.n) { _releaseStep(); return false; }
        _said = `${direction < 0 ? 'Undone' : 'Redone'}${way.label ? `: ${way.label}` : ''}`;
        if (direction < 0) history.back(); else history.forward();
        // The landing frees the next press (popstate). A step that never lands frees it after this long: the clock runs from the browser's own
        // step, never from the press, so a slow step (a busy computer) is not mistaken for one that was lost and a second press queues behind it.
        _stepTimer = setTimeout(_releaseStep, 5000);
        return true;
    }

    const api = {
        watchActions: _watchActions,
        noteBootTarget: _noteBootTarget, keptOver: _keptOver,
        holdAddress(link) { _notOpened = true; return link ? _openingSnap = { path: host.labelOf(link.datasetPath), json: viewJson(link.view), held: true } : undefined; },      // nothing was opened for it; `link`: the view it was asked for stays the entry before whatever else is opened
        start: _startUrlSync,
        soon: _syncUrlSoon,
        /** The address follows the view now, a pending write dropped. `key`: the action it belongs to, one of the user's; none for what the page does by itself. */
        writeNow(options = {}) {
            clearTimeout(_urlSyncTimer);
            _urlSyncTimer = null;
            return _syncUrlNow(options);
        },
        /** What the user did last is written, as when the page is left. */
        flush: () => api.writeNow({ key: _actionKey }),
        begin, takeBack, status, step,
        /** Mark the entry on screen: whether to open its view, saved on another dataset than the one at its place, was asked and not answered with "Open anyway". The entry's own, so it outlasts a reload. */
        asks(on) { try { if (!!(history.state && history.state.azAsks) !== on) _writeEntry('replace', window.location.href, { asks: on }); } catch { /* a sandboxed frame */ } },
        /** Call `fn({said})` when the steps, their names or the entry on screen change; returns what stops it. */
        subscribe(fn) { _listeners.add(fn); return () => _listeners.delete(fn); },
        isSwitch,
        beginSwitch,
        /** How many steps of the user's (Back, Forward) this page took: a caller that began compares it to know it was left. */
        steps: () => _historyEpoch, applying: () => _historyBusy, leadsElsewhere: () => isSwitch(new URLSearchParams(location.search).get('dataset_path') || ''), position, askedOver: (own) => (_begun ? _asked.over(own, _currentPath()) : null)
    };
    return api;
}
