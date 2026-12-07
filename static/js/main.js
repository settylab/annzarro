/**
 * Main Application Module for AnnZarro
 */
import { fontsReady } from './utils/fonts.js';
import { copyText } from './utils/clipboard.js';
import { askPolicy } from './utils/ask-policy.js';
import { PanelManager } from './panel-manager.js';
import { abortAllLoads } from './utils/load-scope.js';
import { Config } from './config.js';
import { Policy } from './policy.js';
import { DataManager } from './data-manager.js';
import { SessionManager } from './session-manager.js';
import {
    VIEW_SCHEMA_VERSION, encodeViewPayload, decodeViewPayload, normalizeView, newerViewMessage,
    parseDeepLinkLocation, buildDeepLinkUrl, syncedLocation, collectTileIds, panelSetToView, closePlanPanels, panelsToAdd,
    sameDatasetPath
} from './utils/deeplink.js';
import { escapeHtml, canModify, lockReason, failureLine, authIndicator, refreshPlan, partialRefreshNotice, staleLayersNotice, signOut } from './utils/session-permissions.js';
import { accountLinks } from './utils/account-links.js';
import { mountNamePicker, fetchNameMatches, fetchNameIndexState, mergeScopedMatches, datasetNamesScanned } from './utils/name-picker.js';
import { NOTIFY_EVENT } from './utils/notify.js';
import { installHoverCopy } from './utils/hover-copy.js';
import { readView, trackPointerPanel } from './utils/view-copy.js';
import { planView, viewMessage, describeTarget, applyPlan } from './utils/view-descriptor.js';
import { installPanelTarget } from './utils/panel-target.js';
import { noticeDuration, planReplacement, joinNotices, focusOutsideSubsetNotice, fingerprintPendingNotice } from './utils/notice-rules.js';
import { installSessionExpiryHandler } from './utils/session-expiry.js';
import { appRoot } from './utils/app-url.js';
import { clearSiteStorage, clearSiteStorageNow, bareUrl } from './utils/site-storage.js';
import { shouldAutoRestore, navigationType, cameFromOwnPage } from './utils/last-sessions.js';
import { lastSessionElement } from './utils/last-session-card.js';
import { sameSubset, describeParts, partSpec } from './utils/subset.js';
import { countNoun } from './utils/coverage.js';
import { SubsetControl } from './subset-dialog.js';
import { showSubsetLoading, hideSubsetLoading, handOverToPanels } from './utils/subset-loading.js';
import { registerStatusActions, setStatusTag, drawPlaceholder } from './utils/panel-surface.js';
import './utils/score-source.js';
import './utils/cell-group-source.js';
import './utils/cell-table-source.js';
import './utils/group-stat-source.js';
import { forgetGroupResults } from './utils/group-host.js';
import './utils/table-stat-source.js';
import { actions as sourceActions } from './utils/source-actions.js';
import { TableScores } from './panels/table-utilities/table-scores.js';
import { canSnapshot, exportImage, exportImageData, setRecipeProvider } from './utils/plot-export.js';
import { exportOptions } from './panels/plot-utilities/plot-aesthetics-menu.js';
import { overrideOnce, maxSubsetCells, resetLearned, subsetCheck, refusalText, threeDGrowth,
    grantTry, clearCrashed, grantLoad, endLoadGrant } from './utils/memory-guard-ui.js';
import { riskLines } from './utils/try-anyway.js';
import { colourKind } from './utils/memory-guard.js';
import { DEFAULT_LARGE_PLOT_POINTS, estimateLoad } from './utils/subset-presets.js';
import { ASK_ABOVE_CELLS, growthVerdict, subsampleSize, primaryChoice, loadAllTries, growthLines, growthWords, heavyLink } from './utils/growth-guard.js';
import { linkConfirmTicked, setLinkConfirm, siteConfirmsLinks, shouldConfirmLink, linkSize, sizeText, withSubsetSize } from './utils/link-confirm.js';
import { carriedRequest, intentAfterChoice, loadSubsetIntent, saveSubsetIntent, preflightSpec, requestFromPreflight, noticeContext, carryNotice, lossSentences, dropSubsetSizes, halfSubset, subsetOfSize } from './utils/subset-carry.js';
import { getFixedCells } from './panels/table-utilities/panel-tracker.js';
import { NOT_SHOWN } from './panels/plot-utilities/panel-ui-update.js';
import {
    compareStores, describeComparison, versionNotice, orderCandidates, automaticCandidate,
    savedStoreOf, storeName, hasDataTier
} from './utils/view-store.js';
import { probeStore, prewarmStore, appVersion, knownStore } from './utils/store-identity.js';
import { RECENT_LIMIT, basename } from './utils/dataset-picker.js';
import { DatasetState, documentTitle, isUserSource } from './utils/dataset-state.js';
import { loadRecents, recordRecent, userKey, lookupPaths, recentEntries } from './utils/dataset-recents.js';
import { convenienceStorage } from './utils/convenience-storage.js';
import { formatLabel } from './utils/dataset-browser-model.js';
import { createDatasetBrowser } from './utils/dataset-browser.js';
import { createListingCache } from './utils/dataset-listing-cache.js';
import { initAboutDialog } from './utils/about-dialog.js';
import { firstDatasetChoice, keysUsedByPanels, isRemote } from './utils/dataset-browser-model.js';
import { loadPins, togglePin } from './utils/dataset-pins.js';
import { mountDatasetButton, backOffer } from './utils/dataset-button.js';
import { mountDatasetInfo } from './utils/dataset-info-dialog.js';
import { defaultHierarchy } from './utils/deeplink.js';
import * as LoadProgress from './utils/load-progress.js';
import { closedPanelsOfView, mergeClosedPlans, reconcileClosed } from './utils/closed-restore.js';
import { TableResolver } from './panels/table-utilities/table-background.js';
import { createHistoryPolicy, diffViews, layoutStep, viewMismatch, unrecordedChange, viewDiffers, openingEntry, viewJson, pushLinkEntry } from './utils/url-history.js';
import { installWheelHandover } from './utils/wheel-handover.js';
import { installDatasetHeaderFit } from './utils/header-fit.js';
import { datasetLabel, truncateDatasetLabel } from './utils/dataset-label.js';
import { parseLinkText, LINK_MESSAGES, portableLink, recentsNamed, linkPanels } from './utils/portable-link.js';
import { createOpenLinkDialog } from './utils/open-link.js';
import { pasteSettings, matchRules, resolveDataset, resolveDatasetPath, isTextTarget, storeBase } from './utils/paste-focus.js';
import { mountThemeToggle } from './utils/theme-toggle.js';
import { MODEBAR_REMOVE } from './utils/plot-theme.js';
import { startDesktopFrame } from './utils/desktop-frame.js';
import { keepLast } from './utils/site-footer.js';
import { panelSetDateText } from './utils/panelset-date.js';
import { createLoadActions, createDatasetBadge, createStyleBadge, helpContent, clearTips } from './panelset-load-ui.js';
import { markDatasetUnavailable, clearDatasetUnavailable, notAvailableText, UNAVAILABLE_TITLE } from './utils/no-dataset-screen.js';
import { vendorProblem } from './utils/vendor-check.js';
import * as LayoutMotion from './utils/layout-motion.js';
import { refusedNameText, overwriteTargets, savedSetNamed } from './utils/panel-set-name.js';
import { panelIconStrip } from './ui/panel-entry.js';
import { armSetPanels, disarmSetPanels } from './ui/set-panels.js';
import { ownNavigation, isOwnNavigation } from './utils/own-navigation.js';
import {
    loadSessionStylesFrom, replaceSessionStyles, saveSessionStylesTo, viewStyleChange, styleSummary, onSessionStyleChange, isStyleOnly
} from './utils/session-style.js';
import { restyleDefaultPlots } from './panels/plot-utilities/plot-aesthetics-menu.js';

const App = (function() {
    // Private variables
    let _isInitialized = false;
    let _closeAllAsking = false; // the Close all question is open
    let _sessionModal = null;
    let _sessionModalMoving = false;

    /** Close the panel-set dialog; a close asked while it is still fading in waits for it to finish. @private */
    function _hideSessionModal() {
        if (!_sessionModal) return;
        const el = document.getElementById('session-modal');
        if (_sessionModalMoving && el && el.classList.contains('show')) {
            el.addEventListener('shown.bs.modal', () => _sessionModal.hide(), { once: true });
            return;
        }
        _sessionModal.hide();
    }
    
    /**
     * Initialize the application
     */
    async function init() {
        if (_isInitialized) return;
        
        // Expose panel preview functions globally for reuse by other modules
        window._loadAllSessionPreviews = _loadAllSessionPreviews;
        window._updatePanelPreview = _updatePanelPreview;
        window._updateErrorPreview = _updateErrorPreview;
        
        try {
            // The bundled libraries (static/vendor) the server did not send:
            // say which, and do not start on a page that cannot work
            const vendor = vendorProblem();
            if (vendor) {
                console.error('Bundled libraries missing:', vendor.missing.join(', '), vendor.files);
                _showNotification(vendor.title, vendor.message, 'error');
                return;
            }

            // A panel set loaded from now on (the Load button works once _initUI has run, and scripts see
            // window.sessionManager) waits until setViewApplier below, never the closed-panels fallback
            SessionManager.expectViewApplier();

            installHoverCopy(() => DataManager.getCurrentDataset());
            _panelUnderPointer = trackPointerPanel();

            // When the login expires mid-session, go to the login page and
            // come back to this dataset and view (utils/session-expiry.js)
            installSessionExpiryHandler({
                root: appRoot(),
                currentViewUrl: () => ((_lastLoadedDatasetPath || DataManager.getCurrentDataset())
                    ? _buildShareView() : window.location.href)
            });

            // Make SessionManager and PanelManager accessible globally
            window.sessionManager = SessionManager;
            window.PanelManager = PanelManager;

            // The current dataset lives in DatasetState; the tab title and the
            // dataset box follow it, and the desktop app opens datasets through it
            _installDatasetState();
            
            // Initialize Plotly with optimized canvas settings
            _initPlotly();
            
            // Initialize UI components
            _initUI();
            initAboutDialog();
            
            // Setup custom event listeners for error handling
            _setupErrorHandlers();
            
            // Say who is signed in, or that nobody needs to be (not awaited:
            // the header must not hold up the first render)
            _loadAuthIndicator();

            // System / Light / Dark; the plots follow it (utils/plot-theme.js)
            const themeHost = document.getElementById('theme-toggle');
            if (themeHost) mountThemeToggle(themeHost);
            // Desktop app on Windows: the window controls take the header's colours
            startDesktopFrame();

            // A link names its dataset and panels: say so now, before the policy, the listings and the
            // store are read (that can take seconds on a slow disk), with each tile named where it will be
            // what the user does from here on is noted, even before the address follows the view (the opening view's entry)
            _watchActions();
            const earlyLink = await _parseDeepLink();
            let linkLoad = earlyLink ? _beginLinkLoad(earlyLink) : null;
            
            // Check for autosave session before initializing panel manager.
            //
            // Parse the deep-link up front: a deep-link (?dataset_path=...#view=...)
            // takes precedence over the autosave session, so when one is present we
            // must NOT show the "restoring previous panel set" spinner. That spinner
            // is only ever cleared as a side effect of a panel being created, so a
            // bare ?dataset_path (no view) — or a view that fails to materialize —
            // would otherwise pin it forever. With the spinner suppressed, a
            // deep-link boots into the normal Welcome tile, which is the correct
            // fallback whenever nothing opens.
            // The administrator's policy (which panels exist, what may leave
            // the browser) is read before any panel is offered or restored;
            // a server without one answers 404 and nothing changes. Every
            // later API reply is watched for a new policy version.
            Policy.installFetchObserver();
            await Policy.load();

            // the site's storage setting (site.storage) decides where the autosave is read from
            await Config.ready;
            // A reload of the tab (or Back/Forward to it) carries on where it was; a
            // fresh visit to the bare address (a new tab, the address typed, a
            // bookmark) is a clean start: no dataset and the server's default subset
            // Coming back from the admin or account pages by their link back is the
            // way back to the same view, as the browser's Back button is
            let navigation = navigationType(window.performance);
            if (navigation === 'navigate' && cameFromOwnPage(document.referrer, window.location.origin, appRoot())) {
                navigation = 'back_forward';
            }
            const cleanStart = navigation !== 'reload' && navigation !== 'back_forward'
                && !parseDeepLinkLocation(window.location);
            // The kept subset size is the tab's (sessionStorage); the one an
            // earlier version kept between visits (localStorage) is dropped
            try { dropSubsetSizes(window.localStorage); } catch { /* storage blocked */ }
            if (cleanStart) {
                try { dropSubsetSizes(window.sessionStorage); } catch { /* storage blocked */ }
            }
            // The session's default plot style carries on in a reload of the tab, not in a new one
            if (!cleanStart) {
                try { loadSessionStylesFrom(window.sessionStorage); } catch { /* storage blocked */ }
            }
            // A page that ended while it drew a session (out of memory, most
            // likely) left a marker: that session is not drawn by itself again
            SessionManager.initLastSessions();
            const autosave = SessionManager.getAutosaveSession();
            let deepLink = earlyLink;
            // nothing is opened by itself after a session that did not finish: the welcome screen offers it
            let holdBack = !!autosave && SessionManager.didNotFinish(autosave);
            if (deepLink && deepLink.view && SessionManager.linkDidNotFinishHere()) {
                holdBack = true;
                // the reload of a tab that ended while it drew this view: it is
                // offered first on the welcome screen instead (Restore)
                console.warn('The view in the address did not finish loading last time; it is not drawn by itself.');
                deepLink = null;
                if (linkLoad !== null) { LoadProgress.end(linkLoad); linkLoad = null; }
                try { ownNavigation(() => history.replaceState(history.state, '', bareUrl(window.location))); } catch { /* sandboxed frame */ }
            }
            // ui.autosave.auto_restore (utils/last-sessions.js): by default only a
            // reload of the tab restores the autosave; a fresh visit lists it first
            const hasAutosave = !!autosave && !deepLink && !holdBack
                && shouldAutoRestore({ mode: Config.AUTOSAVE.AUTO_RESTORE, navigation });

            // Initialize panel manager with autosave information
            // The site footer stays the page's last row, under the panels
            keepLast(document.getElementById('tile-container'), document.getElementById('site-footer'));
            PanelManager.init('tile-container', { hasAutosave });

            // The open dataset turning unreadable (a revoked grant, a removed store)
            DataManager.setDatasetGoneHandler(_datasetGone);
            // The previous dataset's panel loads (an axis change, a recolour, a refresh) end when the new dataset's structure is
            // in, not when its panels are told: they would otherwise read and decode what nothing will draw
            DataManager.setDatasetLeavingHandler(() => {
                PanelManager.abortUpdates();
                if (abortAllLoads('Dataset changed')) _panelLoadsEnded = true;
            });

            // Loading a panel set restores its whole view through _applyView
            SessionManager.setViewApplier(_applyPanelSet);
            SessionManager.setPanelSetHelpers({ status: _panelSetStatus, chooseDataset: _chooseDatasetForSet });

            // Every exported figure carries its recipe; `annzarro export`
            // drives the same export through window.annzarroExport
            setRecipeProvider(_figureRecipe);
            _installExportHooks();

            // Notices raised by modules that cannot import main.js (utils/notify.js)
            document.addEventListener(NOTIFY_EVENT, (e) => {
                const { title, message, type, duration, action } = e.detail || {};
                _showNotification(title || '', message || '', type || 'warning', duration, action);
            });

            // Load available datasets
            await _loadDatasets();

            // Load available sessions
            await _loadSessions();

            // Set default dataset if available.
            const datasets = await DataManager.loadDatasets();
            // the kept subset size is the user's: know who that is before a dataset opens on it
            await _recentsUser().catch(() => {});
            if (deepLink) {
                // A link with a view from the address bar asks first (a reload, Back, a tick or a site setting do not)
                let answered = { ask: false };
                try {
                    answered = await _askAboutAddressLink(deepLink, navigation, {
                        // the skeleton of the layout waits for the answer
                        onAsk: () => { if (linkLoad !== null) { LoadProgress.end(linkLoad); linkLoad = null; } }
                    });
                } catch (error) {
                    console.error('The question about the link failed; opening it:', error);
                }
                if (answered.ask && answered.pick === 'cancel') {
                    // the welcome screen, with the link offered there; the address keeps it
                    _cancelledLink = { url: window.location.href };
                    SessionManager.offerLink({ view: deepLink.view, datasetPath: deepLink.datasetPath, name: storeName(deepLink.datasetPath) });
                    PanelManager.refreshWelcomeSessions();
                    PanelManager.ensureWelcomeFallback();
                    deepLink = null;
                    holdBack = true;     // nothing else is opened by itself either
                } else if (answered.ask) {
                    deepLink = { ...deepLink, view: answered.view };
                    linkLoad = _beginLinkLoad(deepLink);
                }
            }
            _noteBootTarget(deepLink);
            if (deepLink) {
                // Materialize the shared view. Guard against a throwing or empty
                // apply: on ANY failure, or a deep-link that opens no panels, fall
                // back to the Welcome screen rather than leaving a spinner up.
                LoadProgress.setSkeletonStatus('Looking for the dataset…');
                try {
                    await _applyDeepLink(deepLink);
                } catch (error) {
                    console.error('Deep-link application failed:', error);
                    _showNotification('Shared link not opened', error.message || 'Could not open the shared view.', 'error');
                } finally {
                    if (linkLoad !== null) LoadProgress.end(linkLoad);
                }
                PanelManager.ensureWelcomeFallback();
            } else if (!hasAutosave && !holdBack) {
                if (linkLoad !== null) LoadProgress.end(linkLoad);
                // Nothing was asked for: the only dataset there is, else none (the welcome screen, with
                // the last sessions and the recent datasets). Never an arbitrary store of several: on a
                // shared server that can be a billion-cell one. A tab that had a dataset open names it
                // in its address, so its reload does not come here. The desktop app reopens the dataset
                // opened last (if the server says it may still be read), as a document app does.
                const desktop = document.documentElement.hasAttribute('data-desktop');
                const first = firstDatasetChoice(desktop ? await _recentLookup() : [], datasets);
                if (first) await DatasetState.open(first, { source: 'default' });
            } else if (hasAutosave) {
                // Genuine autosave restore. If it throws or restores zero panels,
                // don't hang on the spinner — drop back to the Welcome screen.
                try {
                    await SessionManager.loadSession(Config.AUTOSAVE.SESSION_NAME);
                } catch (error) {
                    console.error('Autosave restore failed:', error);
                }
                PanelManager.ensureWelcomeFallback();
            }

            
            // From here the address bar follows the view (see _syncUrlSoon)
            _startUrlSync();

            // Start autosave functionality if enabled in config
            if (Config.AUTOSAVE.ENABLED) {
                SessionManager.startAutosave();
            }
            
            // Add event listener to save state before the page unloads
            window.addEventListener('beforeunload', async () => {
                await SessionManager.saveToLocalStorage();
            });

            // Opening another share link for the same dataset in this tab changes only the fragment (or
            // nothing at all, when the address still holds that link while this page's own write of a
            // newer view is pending). The browser treats it as in-page navigation: no reload, so the new
            // view would silently not apply. Reload instead.
            // Told apart by who wrote the address, not by what history.state holds: a navigation to the
            // very address already shown fires no hashchange and may keep the old state.
            // (A tick later: the address has taken the new link by then, and the reload loads it.)
            const reloadForLink = (url) => {
                const parts = parseDeepLinkLocation(url);
                if (parts && parts.payload) setTimeout(() => window.location.reload(), 0);
            };
            if (window.navigation && typeof window.navigation.addEventListener === 'function') {
                window.navigation.addEventListener('navigate', (event) => {
                    // Back and Forward between our own entries are applied in place; our own writes are no link
                    if (event.navigationType === 'traverse' || isOwnNavigation()) return;
                    if (!event.destination.sameDocument) return;
                    // The very address shown, while the screen holds the view that address names: nothing to apply.
                    // (With a change not yet written to the address, the link is a different view: apply it.)
                    if (event.destination.url === window.location.href && !_addressBehindView()) return;
                    reloadForLink(new URL(event.destination.url));
                });
            } else {
                window.addEventListener('hashchange', () => {
                    // Without the Navigation API: Back and Forward land on entries that carry the state this page
                    // wrote; a typed or pasted fragment has none. (A time window after the step is not safe: a
                    // busy page can deliver this event much later.)
                    if (history.state && history.state.azPage) return;
                    reloadForLink(window.location);
                });
            }

            _isInitialized = true;
        } catch (error) {
            console.error('Error initializing application:', error);
            _showNotification('AnnZarro did not start', error.message, 'error');
        } finally {
            // a start-up that failed before the applier was set: the loads waiting for it go on (closed panels)
            SessionManager.startupEnded();
            _bootDone();
        }
    }

    /**
     * A link opens: the line in the dataset bar, and (for a link with panels) the named skeleton of its
     * layout, until the real tiles are built. Returns the load's token.
     * @private
     */
    function _beginLinkLoad(link) {
        const layout = link.view && link.view.layout;
        const ids = layout ? collectTileIds(layout.hierarchy) : [];
        const token = LoadProgress.begin({ kind: 'link', name: storeName(link.datasetPath) || link.datasetPath, ids });
        if (ids.length) LoadProgress.showSkeleton(document.getElementById('tile-container'), layout, 'Getting ready…');
        return token;
    }

    // ── The current dataset (utils/dataset-state.js) ──────────────────────

    let _datasetButton = null;
    let _datasetInfo = null;
    let _browser = { open: async () => null, close() {}, isOpen: () => false };

    let _bootDone = () => {};
    const _booted = new Promise(resolve => { _bootDone = resolve; });
    // a click on the dataset button, Ctrl/Cmd+O or the desktop menu before the app started opens the browser, once, now
    _booted.then(() => {
        if (window.annzarroEarlyOpen) {
            window.annzarroEarlyOpen.flush((asked) => {
                if (!_browser.isOpen()) _showChangeDataset({ browse: true, startFolder: (asked && asked.path) || null });
            });
        }
    });

    /**
     * Wire DatasetState: what opening runs, the views that follow it (tab
     * title, dataset box) and the entry point the desktop app calls
     * (`window.annzarro.openDataset`, contract in utils/dataset-state.js).
     * @private
     */
    function _installDatasetState() {
        _browser = createDatasetBrowser(_browserServices());
        DatasetState.setOpener(_openDataset);
        DatasetState.subscribe(_followDatasetState);
        window.annzarro = Object.assign(window.annzarro || {}, {
            ready: _booted,
            getDataset: () => DatasetState.get(),
            // the dataset browser, for the desktop app's menu and the welcome screen
            openBrowser: (options = {}) => _showChangeDataset({ browse: true, ...options }),
            // the Open link dialog, for the desktop app's File > Open Link... (Cmd/Ctrl+L)
            openLink: (text = '') => _showOpenLink(String(text || '')),
            // a message of the page for the desktop app (a refused drop, say); true when shown
            notify: (message, { level = 'info', title = '' } = {}) => {
                if (!message) return false;
                const type = level === 'danger' ? 'error' : level === 'warning' ? 'warning' : 'info';
                _showNotification(String(title || ''), String(message), type);
                return true;
            },
            recentDatasets: (limit = 5) => _recentEntries().then(list => list.slice(0, limit)),
            openDataset: async (path) => {
                await _booted;
                try {
                    const state = await DatasetState.open(path, { source: 'external' });
                    return { ok: state.status === 'open' && state.path !== null && !state.failed, path: state.path, status: state.status,
                        error: (state.failed && state.failed.message) || state.error };
                } catch (error) {
                    const state = DatasetState.get();
                    return { ok: false, path: state.path, status: state.status, error: (error && error.message) || String(error) };
                }
            }
        });
    }

    /** The tab title, the dataset button and the dataset bar follow the state. @private */
    function _followDatasetState(state, previous = null) {
        if (state.status === 'opening') LoadProgress.setSkeletonStatus('Opening dataset…');
        const app = document.querySelector('.app-title');
        document.title = documentTitle(state, (app && app.textContent.trim()) || 'AnnZarro');
        if (_datasetButton) _datasetButton.update(state, previous);
        if (_datasetInfo) _datasetInfo.update(state);
        _showFormatOf(state);
        _focusInputsFollow(state);
        _shareFollows(state);
        document.dispatchEvent(new CustomEvent('datasetState', { detail: state }));
        // the address names the dataset open (or none) at once, panels or not
        if (previous === null || state.status !== previous.status || state.path !== previous.path) {
            if (state.status === 'open' || state.status === 'none') {
                clearTimeout(_urlSyncTimer);
                _urlSyncTimer = null;
                _syncUrlNow();
            }
        }
        // the desktop app follows the dataset (proxy icon, recent documents), whoever opened it
        if (window.api && typeof window.api.datasetOpened === 'function'
            && (previous === null || state.status !== previous.status || state.path !== previous.path)) {
            if (state.status === 'open' && state.path && !isRemote(state.path)) window.api.datasetOpened(state.path);
            else if (state.status === 'none') window.api.datasetOpened(null);
        }
        // an open that something else started (the desktop app's menu or a drop) ends the browser
        if (_browser.isOpen() && state.status === 'opening' && !(previous && previous.path === state.path && previous.status === 'opening')) _browser.close();
    }

    /** Share Link needs a dataset: without one the button is off and says why, instead of a notice after the click. @private */
    let _shareTitle = null;
    function _shareFollows(state) {
        const button = document.getElementById('btn-share-link');
        if (!button) return;
        if (_shareTitle === null) _shareTitle = button.title;
        const none = !state.path;
        button.disabled = none;
        button.title = none ? 'Open a dataset first' : _shareTitle;
    }

    /** The format of the dataset bar ("zarr v2") for the dataset that opened, from the details the browser reads too. @private */
    let _formatFor = null;
    async function _showFormatOf(state) {
        const fact = document.getElementById('dataset-format-fact');
        const field = document.getElementById('dataset-format');
        if (!fact || !field) return;
        if (!state.path || state.status !== 'open') {
            if (state.status !== 'opening') { fact.hidden = true; _formatFor = null; }
            return;
        }
        if (_formatFor === state.path) return;
        _formatFor = state.path;
        try {
            const response = await fetch(`${Config.API.DATASET_DETAILS}?path=${encodeURIComponent(state.path)}&check=0`);
            const body = response.ok ? await response.json() : null;
            if (_formatFor !== state.path) return;
            field.textContent = body && body.format ? formatLabel(body.format) : '';
            fact.hidden = !field.textContent;
        } catch {
            fact.hidden = true;
        }
    }

    /** With no dataset (or a view without its dataset) the focus inputs say so and are off. @private */
    function _focusInputsFollow(state) {
        const none = state.status === 'none' || state.status === 'nodata' || state.status === 'unavailable';
        for (const id of ['focused-gene', 'focused-cell']) {
            const input = document.getElementById(id);
            if (!input) continue;
            if (none) {
                if (!input.disabled) input.dataset.placeholder = input.placeholder;
                input.disabled = true;
                input.placeholder = 'Open a dataset first';
            } else if (input.disabled && input.dataset.placeholder !== undefined) {
                input.disabled = false;
                input.placeholder = input.dataset.placeholder;
                delete input.dataset.placeholder;
            }
        }
    }

    /**
     * Parse the deep-link grammar from the current URL:
     *   ?dataset_path=<path>#view=<payload>           (what share links emit)
     *   ?dataset_path=<path>&view=<base64url(JSON)>   (legacy, e.g. DoLiMap)
     * `view` is optional — a bare ?dataset_path just opens the dataset with no
     * preset panels. Returns null when no dataset_path is present (normal boot).
     * Async because a compressed payload is inflated with DecompressionStream.
     *
     * Decoding + normalization live in ./utils/deeplink.js, the single source of
     * truth shared with the Node guard and the share-link encoder, so a link this
     * parses and a link _buildShareView produces are governed by one schema.
     * @returns {Promise<{datasetPath: string, view: Object|null}|null>}
     * @private
     */
    async function _parseDeepLink() {
        const parts = parseDeepLinkLocation(window.location);
        if (!parts) return null;
        let view = null;
        if (parts.payload) {
            try {
                view = normalizeView(await decodeViewPayload(parts.payload));
                const newer = newerViewMessage(view);
                if (newer) {
                    // a view of a format this version does not know is not applied as if it were today's
                    view = null;
                    _showNotification('Shared view needs a newer AnnZarro', `${newer} Opening the dataset only.`, 'warning');
                }
            } catch (error) {
                // A mangled view (truncated by a mail client, say) should still
                // open the dataset the link names rather than nothing at all.
                console.error('Failed to decode deep-link view:', error);
                if (error && error.code === 'newer') {
                    _showNotification('Shared view needs a newer AnnZarro', `${error.message} Opening the dataset only.`, 'warning');
                } else {
                    _showNotification('Shared view not readable', error && error.code === 'too_large'
                        ? 'The shared view is too large to open; opening the dataset only.'
                        : 'The shared view could not be decoded; opening the dataset only.', 'warning');
                }
            }
        }
        return { datasetPath: parts.datasetPath, view };
    }

    /**
     * Build a shareable deep-link URL for the CURRENT app state — the encode
     * mirror of _parseDeepLink. Captures the live focus constants plus the live
     * layout tree (via the same PanelManager.saveLayout serialization that
     * restoreLayout consumes), so the produced link reconstructs exactly this
     * view when opened. This is the "save current layout → shareable link" half
     * of the unified serialization.
     * @param {string} datasetPath - dataset to encode (defaults to the loaded one)
     * @returns {Promise<string>} absolute URL, ?dataset_path= plus #view=
     */
    async function _buildShareView(datasetPath) {
        // The same capture a saved panel set stores (SessionManager.captureView)
        const view = SessionManager.captureView();
        // The store as the view records it: relative to the data directory
        // when it is inside it, so the link opens on any server holding it
        const path = (view.store && view.store.path) || datasetPath || _lastLoadedDatasetPath || '';
        // The copy holds no local path: no `abs`, and a store outside the data directory is named by its file name (utils/portable-link.js).
        // The address bar keeps the whole view, which a refresh depends on.
        const copy = portableLink(view, path);
        return buildDeepLinkUrl(window.location.origin + window.location.pathname,
            copy.datasetPath, await encodeViewPayload(copy.view));
    }

    /**
     * Header "Share Link" handler: build the link for the current view and copy
     * it. The clipboard API needs a secure context, which a plain-http cluster
     * node is not, so on failure the link is shown in a pre-selected field
     * instead; the user can always copy it by hand. No modal dialogs either way.
     * @private
     */
    async function _shareCurrentView() {
        const button = document.getElementById('btn-share-link');
        const fallback = document.getElementById('share-link-fallback');
        const field = document.getElementById('share-link-field');
        const datasetPath = (_noDataView && _noDataView.missing) || _lastLoadedDatasetPath || DataManager.getCurrentDataset();
        if (!datasetPath) return;   // the button is off without a dataset (_shareFollows)

        let link;
        try {
            // A large store's names may still be being fingerprinted: wait
            // briefly, then share with what is known and say so
            const settled = _noDataView ? { complete: true } : await SessionManager.settleStoreOfView(3000);
            if (!settled.complete) _noticeFingerprintPending('link');
            link = await _buildShareView(datasetPath);
        } catch (error) {
            console.error('Building share link failed:', error);
            _showNotification('Share link failed', error.message || 'Could not encode this view.', 'error');
            return;
        }

        _noteLongLink(link.length);
        try {
            if (!await copyText(link)) throw new Error('copy not allowed');
            fallback.hidden = true;
            const label = button.querySelector('.btn-share-label');
            label.textContent = 'Copied!';
            clearTimeout(_shareLabelTimer);
            button.classList.add('show-label');   // visible even when the header shows icons only
            _shareLabelTimer = setTimeout(() => { label.textContent = 'Share Link'; button.classList.remove('show-label'); }, 2000);
        } catch (error) {
            console.debug('Clipboard unavailable, showing share link inline:', error);
            field.value = link;
            fallback.hidden = false;
            field.focus();   // selects it all, start in view (see _selectShowingStart)
        }
    }
    let _shareLabelTimer = null;

    // ── Open link… (utils/open-link.js; design-next/portable-links.md) ────────

    /** A pasted link opens this many panels as they were; above it they come closed, as a panel set's do. */
    const OPEN_LINK_MAX_PANELS = 24;

    /**
     * What a pasted text would open, in one line: its dataset, its panels, the version that saved it, where it came from, and whether
     * the dataset is here. `handle` is what _openLink takes. Nothing is opened.
     * @param {string} text
     * @private
     */
    async function _previewLink(text) {
        const parsed = parseLinkText(text);
        if (parsed.kind === 'invalid') return { ok: false, message: parsed.message };
        if (parsed.kind === 'panel-set') {
            return { ok: true, panelSet: true, line: 'A panel set.', where: 'It opens in the Load Panel Set dialog, as an uploaded file does.' };
        }
        let view = null;
        if (parsed.payload) {
            try {
                view = normalizeView(await decodeViewPayload(parsed.payload));
            } catch (error) {
                if (error && error.code === 'newer') return { ok: false, message: error.message };
                if (error && error.code === 'too_large') return { ok: false, message: 'This link holds a view that is too large to open.' };
                return { ok: false, message: LINK_MESSAGES.cut };
            }
            const newer = newerViewMessage(view);
            if (newer) return { ok: false, message: newer };
            if (!view) return { ok: false, message: LINK_MESSAGES.cut };
        }
        const current = DataManager.getCurrentDataset();
        const target = parsed.datasetPath || (view && view.store && view.store.path) || current || null;
        if (!target) return { ok: false, message: LINK_MESSAGES.noDataset };
        return _linkResult({ datasetPath: target, view, host: parsed.host });
    }

    /**
     * What the Open link dialog shows of a link whose dataset, view and origin are known: where its dataset is, its card, and what Open takes.
     * Shared by Open link… and the question asked of a link opened from the address bar.
     * @private
     */
    async function _linkResult({ datasetPath: target, view, host }) {
        const located = await _locateForCard({ datasetPath: target, view });
        const tiles = view && view.layout ? collectTileIds(view.layout.hierarchy).length : 0;
        const name = (view && view.store && view.store.name) || storeName(target);
        const desktop = document.documentElement.hasAttribute('data-desktop');
        const here = desktop ? 'this computer' : 'this server';
        // the one-line summary: the card says all of it; the notice of a link pasted outside a field has no card and says this
        const closed = linkPanels(view).filter(p => p.config._closed).length;
        const line = [name, `${tiles} open, ${closed} closed`, view && view.annzarro ? `saved with AnnZarro ${view.annzarro}` : null,
            host && host !== window.location.host ? `from ${host}` : null].filter(Boolean).join(' \u00b7 ');
        return {
            ok: true,
            line,
            where: located.path ? `On ${here}.` : `Not on ${here}: you will choose a dataset.`,
            handle: { datasetPath: target, view, host, tiles },
            details: (card) => _fillLinkCard(card, { datasetPath: target, view, host, name })
        };
    }

    /**
     * Open a link the preview accepted: it replaces the view on screen, in the page, as one history step. The change of the view before
     * it is written first, so the view on screen is its own entry and Back returns to it; a notice says where the link came from.
     * @param {{datasetPath: string, view: Object|null, host: string|null}} handle
     * @private
     */
    async function _openLink({ datasetPath, view: linkView, host }, choice = {}) {
        // a heavy link's "Open N cells": the same view, on a subset of that size
        const view = choice.size && linkView ? withSubsetSize(linkView, choice.size, (_linkDefaults().seed || 0)) : linkView;
        // the card was a memory block that the user opened anyway: the plots it draws pass the guard once each, 2D, without a second question
        endLoadGrant();
        if (choice.grant) grantLoad(choice.grant);
        if (_urlSyncTimer) { clearTimeout(_urlSyncTimer); _urlSyncTimer = null; }
        await _syncUrlNow({ key: _actionKey });
        let plan = { datasetPath, view: view || { v: VIEW_SCHEMA_VERSION }, closedPanels: [] };
        const tiles = view && view.layout ? collectTileIds(view.layout.hierarchy).length : 0;
        const tooMany = tiles > OPEN_LINK_MAX_PANELS;
        if (tooMany) plan = closePlanPanels(plan);
        const located = await _locateStore(datasetPath, plan.view);
        const incoming = new Set([
            ...(plan.view && plan.view.layout ? collectTileIds(plan.view.layout.hierarchy) : []),
            ...plan.closedPanels.map(p => p.id).filter(Boolean)
        ]);
        PanelManager.getActivePanels().map(p => p.getId()).forEach(id => PanelManager.closePanel(id));
        incoming.forEach(id => PanelManager.removePanel(id));
        if (!view) _requestKeptSize();
        // a new action: the view this makes is a history entry of its own, not a change of the one before
        _actionKey = `open-link-${++_actionSeq}`; _actionAt = Date.now();
        [_historyIndex, _urlSyncView] = await pushLinkEntry({ path: _urlSyncOn && located.path ? _labelOf(located.path) : '', view: plan.view, policy: _historyPolicy, key: _actionKey, own: ownNavigation }, [_historyIndex, _urlSyncView]);   // the link's own entry exists at once, not once its load has settled
        const applied = await _applyView({ datasetPath, view: plan.view }, { located, closedPanels: plan.closedPanels });
        if (applied && applied.status === 'cancelled') return;
        PanelManager.updateSourcePanelSelection();
        PanelManager.ensureWelcomeFallback();
        const where = document.documentElement.hasAttribute('data-desktop') ? 'on this computer' : 'on this server';
        const from = host && host !== window.location.host ? `Link from ${host} opened ${where}.` : `Link opened ${where}.`;
        const extra = tooMany ? ` It has ${tiles} panels, so they are listed closed; reopen the ones you want.` : '';
        _showNotification('Link opened', `${from} Back returns to the view you had.${extra}`, 'info');
        _syncUrlSoon();
    }

    /**
     * The card of a link, the one a panel set shows in the Load dialog, drawn from the link's view: the dataset and whether it is here
     * (the same status and badges as a panel set's), the panels as the loader's icon strip (a click lists them) and where it came from;
     * the dialog's footer Open is the one action. A link has no name, date or owner: those lines are left out. @private
     */
    async function _fillLinkCard(host, { datasetPath, view, host: from, name }) {
        const panels = linkPanels(view);
        const status = await _panelSetStatus({ dataset: datasetPath, datasetName: name, view }).catch(() => null);
        host.replaceChildren();
        const header = document.createElement('div');
        header.className = 'session-card-header';
        const title = document.createElement('h5');
        title.className = 'session-card-title';
        title.textContent = name || 'Link';
        header.appendChild(title);
        const dataset = document.createElement('div');
        dataset.className = 'session-card-dataset';
        const label = document.createElement('span');
        label.className = 'session-card-subtitle';
        // the name once when the path is only the name (a.zarr, a.zarr)
        label.textContent = datasetPath === name ? '' : datasetPath;
        label.hidden = datasetPath === name;
        const badge = createDatasetBadge();
        const styleBadge = createStyleBadge();
        dataset.append(label, badge.el, styleBadge.el);
        header.appendChild(dataset);
        host.appendChild(header);
        const strip = document.createElement('button');
        strip.type = 'button';
        strip.className = 'session-card-preview';
        host.appendChild(strip);
        const shown = panels.filter(p => !p.config._closed);
        if (panels.length) {
            strip.replaceChildren(panelIconStrip(panels, { max: 7 }));
            armSetPanels(strip, { panels, label: 'this link', dataset: datasetPath });
        } else {
            strip.innerHTML = '<div class="panel-preview-empty">No panels</div>';
            disarmSetPanels(strip);
        }
        const meta = document.createElement('div');
        meta.className = 'session-card-date small text-muted';
        meta.textContent = [`${shown.length} open, ${panels.length - shown.length} closed`,
            view && view.annzarro ? `saved with AnnZarro ${view.annzarro}` : null,
            from ? `from ${from}` : null].filter(Boolean).join(' \u00b7 ');
        host.appendChild(meta);
        // how many cells it would show, before anything is loaded: from the link, else from the store when it is here
        const located = await _locateForCard({ datasetPath, view }).catch(() => null);
        const assessed = _linkAssess(view, located && located.probe && located.probe.fingerprint ? located.probe.fingerprint : null);
        const size = document.createElement('div');
        size.className = 'open-link-size small';
        size.textContent = sizeText(assessed.size);
        host.appendChild(size);
        if (assessed.heavy) {
            const why = document.createElement('div');
            why.className = 'open-link-heavy small text-warning-emphasis mt-1';
            why.textContent = `Asked because this link shows ${assessed.size.shown.toLocaleString('en-US')} cells. ${assessed.lines.join(' ')}`
                + (loadAllTries(assessed.memory) ? ` ${riskLines(Config.AUTOSAVE.ENABLED !== false).join(' ')}` : '');
            host.appendChild(why);
        }
        badge.update(status);
        styleBadge.update(status);
        return assessed.heavy ? { subsample: assessed.subsample, openBlocked: loadAllTries(assessed.memory), cells: assessed.size.shown } : null;
    }

    /** The server's subset defaults: from the open dataset's reply, else from the page's configuration (nothing is open on a fresh page). @private */
    function _linkDefaults() {
        const open = DataManager.getSubsetDefaults();
        if (open) return open;
        const d = (Config.SERVER_CONFIG && Config.SERVER_CONFIG.ui && Config.SERVER_CONFIG.ui.defaults) || {};
        const num = (v, fallback) => (Number.isFinite(Number(v)) && v !== null && v !== undefined ? Number(v) : fallback);
        return { threshold: num(d.subset_threshold, ASK_ABOVE_CELLS), size: num(d.subset_size, 100000), seed: num(d.subset_seed, 0) };
    }

    /**
     * What a link would cost to open, from the link itself: its size, whether it is heavy (the growth guard's rule), and for a heavy one the
     * guard's subsample, its estimate and its lines. @private
     */
    function _linkAssess(view, counts = null) {
        const defaults = _linkDefaults();
        const large = _largePlotPoints();
        const size = linkSize(view, counts, defaults);
        const none = { size, heavy: false, subsample: null, memory: null, lines: [] };
        if (!size) return none;
        const memory = _memoryOf(size.shown, large, view);
        if (!heavyLink({ cells: size.shown, defaults, largeThreshold: large, memory }).heavy) return { ...none, memory };
        const subsample = subsampleSize({ eligible: size.total, after: size.shown, before: defaults.size, kept: undefined, defaults, largeThreshold: large,
            maxCells: maxSubsetCells(size.total, large) });
        const estimate = estimateLoad(size.shown, { nTotal: size.total, threshold: large });
        return { size, heavy: true, subsample, memory, lines: growthLines({ name: '', before: 0, after: size.shown, largeThreshold: large, estimate, memory, threeD: threeDGrowth() }).slice(1) };
    }

    /** A pasted panel set: the Load Panel Set dialog in its upload view, with the set's own card (as for an uploaded file). @private */
    async function _showPastedPanelSet(text) {
        await _showLoadSessionModal();
        const section = document.getElementById('file-upload-section');
        if (section.style.display === 'none') document.getElementById('toggle-upload-btn').click();
        document.getElementById('session-modal').dataset.uploadMode = 'true';
        const name = 'Pasted panel set.json';
        const display = document.getElementById('file-name-display');
        if (display) { display.textContent = name; display.classList.add('has-file'); }
        await _showUploadCard(new File([text], name, { type: 'application/json' }));
    }

    let _openLinkDialog = null;
    /** The dialog's "Ask before opening a link from the address bar": this browser's tick, where an address bar exists (not the desktop app). @private */
    const _linkConfirmSettings = {
        get available() { return !document.documentElement.hasAttribute('data-desktop'); },
        get: () => !linkConfirmTicked(window.localStorage),
        set: (ask) => setLinkConfirm(window.localStorage, ask)
    };
    function _linkDialog() {
        if (!_openLinkDialog) {
            _openLinkDialog = createOpenLinkDialog({ preview: _previewLink, open: _openLink, loadPanelSet: _showPastedPanelSet, settings: _linkConfirmSettings });
        }
        return _openLinkDialog;
    }
    /** Show Open link…, with `text` in its field. @private */
    function _showOpenLink(text = '') {
        _linkDialog().show(text);
    }

    /**
     * A link opened from the address bar on a fresh page: show what it would open and ask first (design-next/portable-links.md,
     * Amendment 1). Resolves to `{ask: false}` when it opens without a question (a reload or Back, a link without a view, the user's tick,
     * the site's setting), else to the answer: `{ask: true, pick: 'open'|'sample'|'cancel', view}`. A heavy link (the growth guard's rule)
     * asks whatever was ticked, and no question follows it: opening a view is not a switch the guard looks at. @private
     */
    async function _askAboutAddressLink(link, navigation, { onAsk }) {
        if (!link || !link.view) return { ask: false };
        const assessed = _linkAssess(link.view, null);
        const wanted = shouldConfirmLink({
            navigation, hasView: true, ticked: linkConfirmTicked(window.localStorage),
            siteAsks: siteConfirmsLinks(Config.DEFAULTS.CONFIRM_LINKS), heavy: assessed.heavy
        });
        if (!wanted) return { ask: false };
        if (onAsk) onAsk();
        const result = await _linkResult({ datasetPath: link.datasetPath, view: link.view, host: null });
        const answer = await _linkDialog().ask(result);
        if (answer.tick) setLinkConfirm(window.localStorage, false);
        endLoadGrant();
        if (answer.pick === 'open' && answer.grant) grantLoad(answer.grant);
        const view = answer.pick === 'sample' && answer.size ? withSubsetSize(link.view, answer.size, _linkDefaults().seed || 0) : link.view;
        return { ask: true, pick: answer.pick === 'cancel' ? 'cancel' : 'open', view };
    }

    /** The link a cancelled question left in the address: the address keeps it (a reload asks again) until something is opened. @private */
    let _cancelledLink = null;

    /**
     * Links over this many characters get a note. Chat and email programs commonly cut links between 2,000 and
     * 8,000 characters; measured, a view with one signature is about 3,400 characters at 500 gene symbols and 12,000
     * at 2,000. The copy is never blocked.
     */
    const LONG_LINK_CHARS = 8000;

    /** The note under Share Link: how long the link is, and the way to share a large gene list reliably. @private */
    function _noteLongLink(length) {
        const note = document.getElementById('share-link-note');
        if (!note) return;
        if (length <= LONG_LINK_CHARS) { note.hidden = true; return; }
        document.getElementById('share-link-note-text').textContent =
            `This link is long (${length.toLocaleString('en-US')} characters) and chat or email programs may cut it. `
            + 'Save a panel set to share a large gene list reliably.';
        note.hidden = false;
    }

    /**
     * Said when a view is saved, or a link made, before the open store's cell
     * and gene names are fingerprinted (a large store, just opened). The view
     * records the counts and the fields; only the names are not checked when
     * it opens.
     * @param {'saved'|'link'} [what]
     * @private
     */
    function _noticeFingerprintPending(what = 'saved') {
        const { title, message } = fingerprintPendingNotice(what);
        _showNotification(title, message, 'info');
    }

    /**
     * Select all of an input's text with the caret at the start, so the
     * beginning stays visible (a plain select() scrolls to the end).
     * @param {HTMLInputElement} input
     * @private
     */
    function _selectShowingStart(input) {
        try {
            input.setSelectionRange(0, input.value.length, 'backward');
        } catch (e) {
            input.select();
        }
        input.scrollLeft = 0;
    }

    /**
     * Apply a parsed deep-link: load the dataset, restore the focused gene, and
     * materialize each preset panel. Reuses the standard _loadDataset path and
     * PanelManager.createPanel (the same machinery a session restore uses), so a
     * deep-linked view behaves identically to a hand-built one.
     * @param {{datasetPath: string, view: Object|null}} deepLink
     * @private
     */
    async function _applyDeepLink(deepLink) {
        // a link without a view (the address of a tab with no panel open, say)
        // opens on the tab's subset size, as the startup open does
        if (!deepLink.view) _requestKeptSize();
        await _applyView(deepLink);
    }

    /**
     * Keep the address bar at the current view, as a map does: a refresh
     * restores what is on screen now, and the address copied from the bar is
     * the current state. history.replaceState (no new history entries), after
     * the view has been quiet for URL_SYNC_DELAY_MS (at the latest
     * URL_SYNC_MAX_MS after the first change: a view that keeps changing, or an
     * autosave every few hundred ms, still reaches it), never during a load or a
     * restore, and only when the dataset or the encoded view changed.
     * `?dataset_path=` names the open dataset (as the data directory names it)
     * from the moment it is open, whoever opened it, and goes with no dataset
     * open. With no panel at all the fragment is removed: the clean link opens
     * the blank dashboard of the dataset. A settled change that begins a new
     * action pushes a history entry, so Back and Forward step through views
     * (a cheap undo); the changes of one action replace it (url-history.js).
     * @private
     */
    // >>> view-history: everything between the markers moves to app/view-history.js; add its state here and nowhere else
    const URL_SYNC_DELAY_MS = 400;
    const URL_SYNC_MAX_MS = 3000;
    let _urlSyncTimer = null;
    let _urlSyncSince = 0;      // when the update pending was first asked for
    let _urlSyncOn = false;
    let _openedViewKey = null;  // the view the page showed when the address began to follow it (the link it opened with)
    let _urlSyncView = null;    // the dataset and JSON of the view the bar holds
    // The view the page opened with, kept when the user acts before the address first follows the view (the first write is
    // 400 ms after the view settles, and the boot does not even start the sync until the first draws are done): that view is
    // the tab's first history entry, and the change made meanwhile the second ({path, json}, utils/url-history.js openingEntry)
    let _openingSnap = null;
    let _bootTarget = null;     // the link's own view, until the page shows it
    function _noteBootTarget(deepLink) { _bootTarget = deepLink && deepLink.view ? { path: _labelOf(deepLink.datasetPath), json: JSON.stringify(deepLink.view), raw: true } : null; }   // the view the page was asked to open: the first history entry, whatever is changed before it can be written
    let _actionsWatched = false;
    const _historyPolicy = createHistoryPolicy();
    let _historyBusy = false;       // a history entry is being applied
    let _historyAgain = false;      // another step came meanwhile
    // The action a change belongs to (utils/url-history.js): one key per control taking repeated input,
    // a new one for every discrete action
    let _actionKey = null;
    let _actionAt = 0;              // when the user last acted
    let _actionSeq = 0;
    let _landedAt = 0;              // when a history entry was last applied
    let _historyIndex = 0;          // the position of the entry on screen among the entries this page wrote
    let _historyEpoch = 0;          // counts Back and Forward steps; a write started before one is dropped
    let _revertGate = null;         // open while a revert's forward step is on its way: a write in flight waits
    let _revertOpen = null;
    let _revertEpoch = -1;          // the epoch the revert's Back made: a write begun before it is still wanted
    let _revertedBack = false;      // the Back just taken was turned into a revert of an unrecorded change
    let _syncBusy = 0;              // writes under way
    let _wheelKey = null;
    let _pointerKey = null;         // the action a press started, until its click
    const _controlKeys = new WeakMap();
    /** Controls whose repeated input is one gesture: a slider, a number box, a field. */
    function _actionKeyOf(event) {
        const target = event && event.target instanceof Element ? event.target : null;
        const control = target && target.closest('input, textarea');
        if (control && !['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'color'].includes(control.type)) {
            if (!_controlKeys.has(control)) _controlKeys.set(control, `control-${++_actionSeq}`);
            return _controlKeys.get(control);
        }
        // wheel turns that follow each other are one zoom
        if (event && event.type === 'wheel') {
            const now = Date.now();
            if (!(_actionKey && String(_actionKey).startsWith('wheel-') && now - _actionAt < 700)) _wheelKey = `wheel-${++_actionSeq}`;
            return _wheelKey;
        }
        // a press, its release and its click are one action
        if (event && (event.type === 'pointerup' || event.type === 'click') && _pointerKey) {
            const key = _pointerKey;
            if (event.type === 'click') _pointerKey = null;
            return key;
        }
        const key = `action-${++_actionSeq}`;
        _pointerKey = event && event.type === 'pointerdown' ? key : null;
        return key;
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
            _actionKey = _actionKeyOf(event);
            _actionAt = Date.now();
            return;
        }
        const key = _actionKeyOf(event);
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
     * opening) with panels and no restore running, else the link the page was asked to open; null when neither can be named.
     * @returns {{path: string, json: string}|null}
     * @private
     */
    function _captureOpening() {
        const current = DatasetState.get().status === 'none' ? null : (_lastLoadedDatasetPath || DataManager.getCurrentDataset());
        // Panels still being built (their axis rows are held) are not yet the view the page opened with. Once their controls
        // are live the view is the one the link asked for, though the first loads may still be reading: that is when a
        // user can act, and what they did is the change after it.
        const building = !!document.querySelector('[data-axis-controls="loading"]');
        if (current && !_noDataView && !building) {
            const view = SessionManager.captureView();
            if (Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0) {
                return { path: _labelOf(current), json: viewJson(view) };
            }
        }
        return _bootTarget ? { ..._bootTarget } : null;
    }
    function _startUrlSync() {
        if (_urlSyncOn) return;
        _urlSyncOn = true;
        // what the address holds before the first write: the opening view when the user already changed something
        try { _openedViewKey = _openingSnap ? `${_openingSnap.path}\n${_openingSnap.json}` : _liveViewKey(); } catch { _openedViewKey = null; }
        // Back and Forward step through the views the address recorded
        window.addEventListener('popstate', (event) => {
            // only the entries this page wrote (a fragment someone typed has no state: hashchange reloads for it)
            if (!event.state || !event.state.azPage) return;
            const index = event.state.azIdx || 0;
            const from = _historyIndex;
            _historyIndex = index;
            // the second step of a revert (below) is no new step of the user's: it lands on the entry just left
            const landing = _revertedBack;
            // Every write waiting or on its way belongs to the view before this step: none may land after it
            if (!landing) {
                _historyEpoch++;
                _pointerKey = null;
            }
            clearTimeout(_urlSyncTimer);
            _urlSyncTimer = null;
            _actionKey = null;
            // A change not written yet is no entry to go back to: Back shows the last recorded view,
            // which is the entry just ahead of this one
            if (index < from && !_historyBusy && !landing && _unrecorded()) {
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
            _revertedBack = false;
            if (landing) {
                const open = _revertOpen;
                _revertGate = null;
                _revertOpen = null;
                if (open) open();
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
    }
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
    }
    /** The key of the view on screen, as _urlSyncView holds it. @private */
    function _liveViewKey() {
        const view = SessionManager.captureView();
        const hasPanels = Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0;
        const current = DatasetState.get().status === 'none' ? null : (_lastLoadedDatasetPath || DataManager.getCurrentDataset());
        const path = current ? _labelOf(current) : '';
        return `${path}\n${hasPanels ? viewJson(view) : ''}`;
    }
    /** Whether the view on screen differs from what the address holds, a write pending or not. @private */
    function _addressBehindView() {
        // a layout shown without data is not written to the address: it holds the link that opened it
        if (_noDataView) return false;
        // what the address holds: the view last written, or the link the page opened with before the first write.
        // A write still pending is no reason by itself: only a view that differs from it is
        const held = _urlSyncView !== null ? _urlSyncView : _openedViewKey;
        if (held === null) return false;
        try { return _liveViewKey() !== held; } catch { return false; }
    }
    /** Whether the view on screen has a change no history entry holds yet. @private */
    function _unrecorded() {
        if (_noDataView || _isLoadingDataset || _urlSyncView === null) return false;
        if (_urlSyncTimer || _syncBusy > 0) return true;
        try {
            const [path, ...rest] = _urlSyncView.split('\n');
            const json = rest.join('\n');
            const live = _liveViewKey().split('\n');
            if (live[0] !== path) return true;
            if (!json) return live.slice(1).join('\n') !== '';
            return unrecordedChange(SessionManager.captureView(), JSON.parse(json));
        } catch { return false; }
    }
    let _syncTail = Promise.resolve();     // the write before: writes to the history keep their order
    async function _syncUrlNow(options = {}) {
        const before = _syncTail;
        let done;
        _syncTail = new Promise(resolve => { done = resolve; });
        _syncBusy++;
        try {
            return await _syncUrlWrite(options, before);
        } finally {
            _syncBusy--;
            done();
        }
    }
    async function _syncUrlWrite({ force = false, capped = false, key: action = null, valueEvent = false } = {}, before = Promise.resolve()) {
        if (!_urlSyncOn) return;
        const epoch = _historyEpoch;
        // An entry of the history being applied (Back, Forward) is not a change to record
        if (_historyBusy) return;
        // A load in flight, a restore drawing its panels, or a layout shown
        // without data is not a view to keep (`force`: Close all, whose empty view is settled)
        if (_noDataView) return;
        const marker = SessionManager.restoreMarker();
        if (!force && (_isLoadingDataset || (marker && marker.hold > 0))) return _syncUrlSoon();
        try {
            const view = SessionManager.captureView();
            const hasPanels = Object.keys((view.layout && view.layout.panelConfigs) || {}).length > 0;
            const json = hasPanels ? viewJson(view) : '';
            const current = DatasetState.get().status === 'none' ? null : (_lastLoadedDatasetPath || DataManager.getCurrentDataset());
            // as the data directory names it (bm_aging.zarr), the form a link is opened by
            const path = current ? _labelOf(current) : '';
            const key = `${path}\n${json}`;
            // a link that was asked about and cancelled stays in the address until something is opened
            if (_cancelledLink) { if (!path && !hasPanels) return; _cancelledLink = null; }
            if (key === _urlSyncView) return;
            const payload = hasPanels ? await encodeViewPayload(view) : null;
            // a change the user made before the first write: the view the page opened with is the entry before it
            const opening = openingEntry({ written: _historyPolicy.seen(), snap: _openingSnap, path, view });
            const openingPayload = opening && opening.json ? await encodeViewPayload(JSON.parse(opening.json)) : null;
            await before;
            // a Back or Forward came meanwhile: this view is not the one to write
            if (_revertGate) await _revertGate;
            if (_historyBusy) return;
            if (epoch !== _historyEpoch && !(epoch + 1 === _historyEpoch && _revertEpoch === _historyEpoch)) return;
            if (key === _urlSyncView) return;
            const next = syncedLocation(window.location.href, path, payload);
            // Changed while encoding: the next tick takes it
            if (_isLoadingDataset) return _syncUrlSoon();
            if (next && new URL(next, window.location.href).href === window.location.href) {
                // the address holds this view already: an entry for it would be a Back that does nothing
                _historyPolicy.baseline({ path });
            } else if (next) {
                // A settled change starts a history entry, or rewrites the one it continues (utils/url-history.js)
                const now = Date.now();
                const openingUrl = opening ? syncedLocation(window.location.href, opening.path, openingPayload) : null;
                if (openingUrl) {
                    // both history calls are one synchronous stretch: no popstate falls between them
                    ownNavigation(() => history.replaceState(history.state, '', openingUrl));
                    _historyPolicy.written({ now, path: opening.path, key: null });
                }
                if (_historyPolicy.decide({ now, path, key: action, acted: _actionAt > _landedAt }) === 'push') {
                    _historyIndex = ((history.state && history.state.azIdx) || 0) + 1;
                    ownNavigation(() => history.pushState({ ...(history.state || {}), azIdx: _historyIndex }, '', next));
                } else {
                    ownNavigation(() => history.replaceState(history.state, '', next));
                }
                _historyPolicy.written({ now, path, key: valueEvent ? _actionKey : action, capped });   // a select's value is already set when its input event flushes the key before: the view written holds the change of the action now current
            } else {
                _historyPolicy.baseline({ path });
            }
            _urlSyncView = key;
            if (_historyPolicy.seen()) _openingSnap = null;
        } catch (e) {
            // replaceState can throw in sandboxed iframes; never fatal
            console.debug('URL sync skipped:', e);
        }
    }

    /**
     * Back or Forward landed on an entry this page wrote: show that view. A
     * second step while one is applied is taken after it, from the address
     * then. Nothing is recorded while it runs (_syncUrlNow); afterwards the
     * view on screen is the one the address holds.
     * @private
     */
    async function _onHistoryStep() {
        if (_historyBusy) { _historyAgain = true; return; }
        _historyBusy = true;
        try {
            do {
                _historyAgain = false;
                await _applyHistoryEntry();
            } while (_historyAgain);
        } catch (error) {
            console.error('Applying the history entry failed:', error);
            _showNotification('View not restored', error.message || 'Could not show that view.', 'error');
        } finally {
            try {
                // what is on screen is the entry's view now: later settling is no change to push
                const path = _liveViewKey().split('\n')[0];
                _urlSyncView = _liveViewKey();
                _landedAt = Date.now();
                _historyPolicy.landed({ now: _landedAt, path });
            } catch { /* bookkeeping only: the next sync takes what is on screen */ }
            _historyBusy = false;
        }
    }

    /**
     * Make the view the address holds the view on screen, redrawing only what
     * differs (utils/url-history.js diffViews): another dataset or other cells
     * open it as a link does; another arrangement rebuilds the layout; the
     * same arrangement rebuilds just the panels whose settings changed.
     * @private
     */
    async function _applyHistoryEntry() {
        const link = await _parseDeepLink();
        if (!link) return;      // no dataset in the address: not a view of ours
        const target = link.view;
        const open = DatasetState.get().status === 'open' && !_noDataView && !_isLoadingDataset;
        const current = open ? (_lastLoadedDatasetPath || DataManager.getCurrentDataset()) : null;
        const samePath = !!current && link.datasetPath === _labelOf(current);
        const subset = target && 'subset' in target ? target.subset : undefined;
        const shown = DataManager.getSubset();
        const sameCells = subset === undefined || sameSubset(shown ? shown.subset : null, subset);
        const live = open ? SessionManager.captureView() : null;
        const diff = target && live ? diffViews(live, target, { samePath, sameSubset: sameCells })
            : { kind: 'reload' };

        if (diff.kind === 'reload') {
            PanelManager.getActivePanels().map(p => p.getId()).forEach(id => PanelManager.closePanel(id));
            await _applyDeepLink(link);
            PanelManager.updateSourcePanelSelection();
            PanelManager.ensureWelcomeFallback();
            return;
        }
        SessionManager.beginRestore('history');
        try {
            _adoptViewStyle(target);
            await _applyFocusSteps(live.constants || {}, target.constants || {}, link.datasetPath);
            // the closed panels the entry lists are on the page before any panel is built or rebuilt
            _reconcileClosedPanels(target);
            const layout = target.layout;
            // animated only when it is the one step: not while another is queued or a motion still runs
            const step = diff.kind === 'layout' && !_historyAgain && !LayoutMotion.moving() ? layoutStep(live, target) : null;
            if (step && await PanelManager.applyLayoutStep(step, layout)) {
                // One move, shown as the app makes it. Panels that stay but whose settings changed are rebuilt in place.
                const kept = new Set(diff.keep);
                const stay = new Set(collectTileIds(live.layout.hierarchy || []));
                const ids = collectTileIds(layout.hierarchy || []).filter(id => stay.has(id));
                ids.filter(id => kept.has(id) && layout.controlState && layout.controlState[id] !== undefined
                    && layout.controlState[id] !== (live.layout.controlState || {})[id])
                    .forEach(id => PanelManager.showControls(id, layout.controlState[id]));
                await Promise.all(ids.filter(id => !kept.has(id)).map(id => {
                    const config = { ...(layout.panelConfigs || {})[id] };
                    if (layout.controlState && layout.controlState[id] !== undefined) {
                        config.controlsVisible = layout.controlState[id];
                    }
                    return PanelManager.replacePanel(id, config);
                }));
                PanelManager.ensureWelcomeFallback();
            } else if (diff.kind === 'layout') {
                // Several changes at once: the layout is rebuilt. Closed panels are cleaned up as ever; the panels whose settings did not change keep what they drew
                const kept = new Set(diff.keep);
                PanelManager.getActivePanels().map(p => p.getId()).filter(id => !kept.has(id))
                    .forEach(id => PanelManager.closePanel(id));
                await PanelManager.restoreLayout(target.layout, { keep: diff.keep });
                PanelManager.ensureWelcomeFallback();
            } else {
                diff.controls.forEach(id => PanelManager.showControls(id, layout.controlState[id]));
                // a zoom or a turned camera: one relayout of the graph; a graph that cannot take it is rebuilt
                const rebuild = [...diff.panels];
                await Promise.all(diff.views.map(async id => {
                    try {
                        if (!await PanelManager.applyViewport(id, (layout.panelConfigs || {})[id])) rebuild.push(id);
                    } catch (error) {
                        console.warn('Moving the view failed; the panel is rebuilt:', error);
                        rebuild.push(id);
                    }
                }));
                await Promise.all(rebuild.map(id => {
                    const config = { ...(layout.panelConfigs || {})[id] };
                    if (layout.controlState && layout.controlState[id] !== undefined) {
                        config.controlsVisible = layout.controlState[id];
                    }
                    return PanelManager.replacePanel(id, config);
                }));
            }
            // panels kept as they were drawn keep their zoom too: put it where the entry has it
            if (diff.kind === 'layout') {
                await Promise.all(diff.keep.filter(id => viewDiffers((live.layout.panelConfigs || {})[id], (layout.panelConfigs || {})[id]))
                    .map(id => PanelManager.applyViewport(id, (layout.panelConfigs || {})[id]).catch(() => false)));
            }
            // Whatever the way here (an animation cut short, a panel that did not come back), the
            // screen must be the entry's view: if it is not, that view is built at once
            const mismatch = viewMismatch(SessionManager.captureView(), target);
            if (mismatch) {
                console.warn(`The history step did not land on the entry's view (${mismatch}); building it at once`);
                PanelManager.getActivePanels().map(p => p.getId()).forEach(id => PanelManager.closePanel(id));
                await PanelManager.restoreLayout(target.layout);
                PanelManager.ensureWelcomeFallback();
            }
        } finally {
            SessionManager.endRestore();
        }
    }

    /** The focused gene, cell and species of a view, set where they differ from `from`. @private */
    async function _applyFocusSteps(from, to, datasetPath) {
        if ((from.focusedGene || '') !== (to.focusedGene || '')) {
            DataManager.setFocusedGene(to.focusedGene || null, true);
        }
        if ((from.focusedCell || '') !== (to.focusedCell || '')) {
            if (to.focusedCell) await _applyConstants({ focusedCell: to.focusedCell, cellRows: to.cellRows }, datasetPath);
            else DataManager.setFocusedCell(null, true);
        }
        if (to.taxonomyId && to.taxonomyId !== from.taxonomyId) {
            DataManager.setTaxonomyId(to.taxonomyId, { source: to.taxonomySource === 'inferred' ? 'inferred' : 'explicit' });
        }
    }
    // <<< view-history

    /**
     * Load a dataset, then restore a view on it: focus constants, then the
     * layout tree (or the legacy flat panel list). Shared by deep links and
     * loaded panel sets, so both restore exactly the same way.
     * @param {{datasetPath: string, view: Object|null}} target
     * @param {{exact?: boolean, located?: Object, trust?: boolean}} [opts] - trust:
     *   the user chose this store (a Load button): cells or genes that differ
     *   are said in a notice, not asked about first
     * @private
     */
    async function _applyView(target, options = {}) {
        // the restore marker stands until every panel is drawn (session-manager.js)
        SessionManager.beginRestore('view');
        // a newer view, or the user choosing a dataset, ends this one (see _viewSuperseded)
        const epoch = ++_viewEpoch;
        try {
            return await _applyViewNow(target, { ...options, epoch });
        } finally {
            SessionManager.endRestore();
        }
    }
    /**
     * A view opened with its panels sets the session's default plot style (utils/session-style.js
     * viewStyleChange): its own, or none when it has plots on Default, so they look as they did for the sender.
     * @private
     */
    function _adoptViewStyle(view) {
        const change = viewStyleChange(view);
        if (!change) return;
        replaceSessionStyles(change.styles);
        saveSessionStylesTo(window.sessionStorage);
        restyleDefaultPlots();
    }
    /**
     * The focus a view records: gene, cell (with the dataset rows it knows
     * them by) and species. Shared by opening a view and stepping the history.
     * @private
     */
    async function _applyConstants(constants, datasetPath) {
        if (constants.focusedGene) {
            DataManager.setFocusedGene(constants.focusedGene);
        }
        // Dataset rows the link recorded for its cells: checked against
        // the names, they spare a dataset-wide name lookup for a cell
        // the subset does not show
        DataManager.setCellRowHints(datasetPath, constants.cellRows);
        if (constants.focusedCell) {
            // Kept also when the subset does not show it (its rows are
            // read by dataset row); a cell the dataset lacks is focused as
            // before, and its panels say it is not in this dataset
            const cell = await DataManager.locateCell(constants.focusedCell);
            if (cell && cell.unreadable) {
                // Said once: loading the dataset may already have said it
                if (_focusOutsideSubsetNoticed !== constants.focusedCell) {
                    const said = focusOutsideSubsetNotice(constants.focusedCell);
                    _showNotification(said.title, said.message, 'warning');
                }
            } else {
                DataManager.setFocusedCell(constants.focusedCell);
                if (cell && !cell.shown && cell.row !== null) _noticeFocusOutside(constants.focusedCell);
            }
        }
        if (constants.taxonomyId) {
            DataManager.setTaxonomyId(constants.taxonomyId,
                { source: constants.taxonomySource === 'inferred' ? 'inferred' : 'explicit' });
        }
    }
    // Counts the views being applied and the datasets the user chose. A view that finds the count moved
    // on after an await was overtaken: it builds nothing more (no late panels on the wrong dataset).
    let _viewEpoch = 0;
    const _superseded = { status: 'cancelled', message: 'Another dataset or view was opened first.' };

    async function _applyViewNow({ datasetPath, view }, { exact = false, located = null, trust = false, epoch = _viewEpoch, closedPanels = [] } = {}) {
        const gone = () => epoch !== _viewEpoch;
        _adoptViewStyle(view);
        // Where the view's store is here: its path, the path relative to the
        // data directory, or a store in the data directory with the same
        // cells and genes (or, for a view without a fingerprint, the same
        // name). Not found: the layout opens without data.
        located = located || await _locateStore(datasetPath, view, { exact });
        if (gone()) return _superseded;
        if (!located.path) {
            await _applyViewWithoutData(view, located);
            return { status: 'no-data', message: `${located.missing || datasetPath} was not found` };
        }
        const savedFp = located.saved ? located.saved.fp : null;
        const cmp = compareStores(savedFp, located.probe.fingerprint);
        const said = describeComparison(cmp, located.path);
        if (said && said.strong && !trust) {
            // Open the layout without data while the user decides
            await _applyViewWithoutData(view, { ...located, differs: true, missing: located.path });
            if (_sessionModal) _hideSessionModal();
            const choice = await _askNotification(said.title, said.message, [
                { key: 'open', label: 'Open anyway', primary: true },
                { key: 'change', label: 'Change dataset' },
                { key: 'none', label: 'Keep without data' }
            ]);
            if (choice === 'change') {
                _showChangeDataset();
                return { status: 'no-data', message: 'The store differs; choose a dataset' };
            }
            if (choice !== 'open') return { status: 'no-data', message: 'The store differs; opened without data' };
        }
        datasetPath = located.path;
        // A store of the data directory is named as the listing (and so the
        // dropdown) names it, whichever spelling reached here: the server's
        // path for it, or the path relative to the data directory
        // (rel_path, as a share link or saved set records it).
        datasetPath = await _listedPathFor(datasetPath, located.probe && located.probe.relPath);
        if (gone()) return _superseded;
        _leaveNoDataMode();

        // 0. The cells the view shows. A view without `subset` keeps the
        //    subset of an already open dataset (or the default for a new
        //    one); a different subset of the open dataset reloads it.
        const subset = view && 'subset' in view ? view.subset : undefined;
        if (subset !== undefined) {
            const open = datasetPath === _lastLoadedDatasetPath && !_isLoadingDataset;
            const current = DataManager.getSubset();
            if (!open || !sameSubset(current ? current.subset : null, subset)) {
                DataManager.setSubsetRequest(subset);
                _lastLoadedDatasetPath = null;
            }
        }

        // 1. Load the dataset through the normal (non-silent) path so selectors
        //    and dataset info populate exactly as a manual selection would.
        await DatasetState.open(datasetPath, { source: 'view' });
        if (gone()) return _superseded;

        if (view) {
            // 2. Restore the focused gene (drives highlighting + the gene selector), the cell, the species.
            await _applyConstants(view.constants || {}, datasetPath);
            if (gone()) return _superseded;

            // 3. Materialize the panels. Two shapes, one preferred:
            //
            //    (a) view.layout — a full split/size/panel hierarchy tree (the
            //        same object PanelManager.saveLayout() emits). Reconstruct it
            //        through PanelManager.restoreLayout, the EXACT path a session
            //        restore uses, so a deep-linked layout and a hand-built one
            //        are byte-for-byte the same machinery. This is the
            //        future-proof path: any arrangement of horizontal/vertical
            //        splits with explicit size percentages auto-opens on load.
            //
            //    (b) view.panels — the legacy flat list (no split/size control).
            //        Kept as a simple shorthand. Panel `type` is normalized so the
            //        documented 'cell_plot' form and the internal 'cell-plot' id
            //        both resolve. createPanelInLayout (NOT createPanel) routes
            //        each panel through the wrapper + resize-handle wiring an
            //        interactively-created panel gets; a bare createPanel() appends
            //        a height-less tile that renders distorted with no handle.
            //
            //    normalizeView (utils/deeplink.js) guarantees at most one of these
            //    is set, with layout winning when both were supplied.
            //    The panels that were CLOSED come back first, from their saved settings alone
            //    (utils/closed-restore.js): a plot filtered by a closed table finds it registered.
            _restoreClosedOf(view, closedPanels);
            if (view.layout) {
                await PanelManager.restoreLayout(view.layout);
            } else {
                const panels = Array.isArray(view.panels) ? view.panels : [];
                panels.forEach(panel => {
                    const type = (panel.type || '').replace(/_/g, '-');
                    const config = { ...(panel.config || {}) };
                    if (panel.title && !config.title) config.title = panel.title;
                    PanelManager.createPanelInLayout(type, config);
                });
            }
        }
        _afterViewOpened(view, located, cmp, trust && said ? { ...said, strong: false } : said);
        return { status: 'success' };
    }

    /**
     * Back and Forward: the closed panels the entry lists, on the page. One that is missing is
     * registered; one that is closed with other settings is replaced; one the page has and the entry
     * does not list is kept (a step never throws a closed panel away). Nothing is built, so the
     * address does not change and no history entry is added.
     * @private
     */
    function _reconcileClosedPanels(view) {
        const can = (type) => PanelManager.canRestoreClosed(type);
        const { add, replace } = reconcileClosed(closedPanelsOfView(view, can).closed, PanelManager.panelStates());
        return PanelManager.restoreClosedPanels([...add, ...replace]);
    }

    /**
     * Register the closed panels a view lists (and those a caller lists beside it:
     * a legacy panel set keeps them apart). Configuration only; nothing is built.
     * @private
     */
    function _restoreClosedOf(view, extra = []) {
        // a link or a panel set is loaded: whatever was being built is for another view
        TableResolver.reset();
        const can = (type) => PanelManager.canRestoreClosed(type);
        const planned = mergeClosedPlans(closedPanelsOfView(view, can).closed, extra, can);
        return PanelManager.restoreClosedPanels(planned);
    }

    // ── Where a view's store is, and a view without one ───────────────────

    /** A view open without data: {view, saved, missing}; null otherwise. */
    let _noDataView = null;

    /**
     * Find the store a view names on this server.
     *
     * In order: the path as given (a relative name resolves in the data
     * directory, server side), the path the view recorded, the absolute path
     * it had where it was saved. If none is here, a store in the data
     * directory with the same cells and genes (by fingerprint), or for a view
     * without a fingerprint the one store with the same file name, is opened
     * instead, and the user is told. A path the server refuses (outside the
     * data directory, server.arbitrary_paths) is never opened.
     * @param {string|null} datasetPath
     * @param {Object|null} view
     * @param {{exact?: boolean}} [opts] - exact: only this path (the user chose it)
     * @returns {Promise<{path: string|null, probe?: Object, saved: Object|null,
     *           repointed?: Object, missing?: string, refused?: Object, candidates?: Array}>}
     * @private
     */
    const savedHasData = (saved) => !!(saved && hasDataTier(saved.fp));

    /**
     * The path the dataset listing uses for a store: the entry whose path is
     * `path`, or whose rel_path is the store's `relPath`. `path` itself when
     * the store is not listed (a remote URL, outside the data directory).
     * @private
     */
    async function _listedPathFor(path, relPath) {
        const listing = (await DataManager.loadDatasets().catch(() => [])) || [];
        const hit = listing.find(d => d && d.path === path)
            || (relPath && listing.find(d => d && d.rel_path === relPath));
        return hit ? hit.path : path;
    }

    async function _locateStore(datasetPath, view, { exact = false } = {}) {
        const saved = savedStoreOf(view, datasetPath);
        const tries = [...new Set([datasetPath, ...(exact ? [] : [saved && saved.path])].filter(Boolean))];
        let refused = null, failed = null;
        // A view with the cells-and-genes tier waits up to 1 s for the
        // store's (a small store's takes milliseconds; a large one's is
        // compared later, in the background: _verifyCellsLater)
        // A large store (over 2M cells) is not hashed at open: that would
        // compete with the first data requests; it is compared later too.
        const wait = savedHasData(saved) && !(saved.fp.n_obs > 2e6) ? 1 : 0;
        for (const path of tries) {
            const probe = await probeStore(path, { wait });
            if (probe.ok) return { path: probe.path || path, probe, saved };
            if (probe.httpStatus === 403) refused = refused || { path, ...probe };
            else if (probe.reason !== 'not_found') failed = failed || { path, ...probe };
        }
        const missing = datasetPath || (saved && saved.path) || null;
        if (exact || failed) return { path: null, saved, missing, refused, failed };
        const candidates = await _storeCandidates(saved);
        const pick = automaticCandidate(candidates, saved);
        if (pick) {
            const probe = await probeStore(pick.path);
            if (probe.ok) {
                return { path: probe.path || pick.path, probe, saved,
                    repointed: { from: missing, to: pick.path, match: pick.match } };
            }
        }
        // A store outside the data directory is named by its file name in a copied link: look for it in the opener's own Recent list,
        // where a store they opened by hand is. With a fingerprint it must match; without one the name is all there is.
        if (saved && !exact) {
            const found = await _recentStoreFor(saved, wait);
            if (found) return found;
        }
        // Last, the absolute path the view had where it was saved: a hint,
        // for a server whose data directory moved (confined as any path)
        if (saved && saved.abs && !tries.includes(saved.abs)) {
            const probe = await probeStore(saved.abs, { wait });
            if (probe.ok) {
                return { path: probe.path || saved.abs, probe, saved,
                    repointed: { from: missing, to: saved.abs, match: 'abs' } };
            }
        }
        return { path: null, saved, missing, refused, candidates };
    }

    /**
     * A store of the user's Recent list with the saved file name that is the saved store: its fingerprint says the same cells and genes
     * (or, a view without a fingerprint, the name is accepted, as a store of the data directory is). Null when there is none.
     * @private
     */
    async function _recentStoreFor(saved, wait) {
        const name = saved.name || storeName(saved.path);
        await _recentsUser();
        for (const path of recentsNamed(_storedRecents(), name)) {
            const probe = await probeStore(path, { wait }).catch(() => null);
            if (!probe || !probe.ok) continue;
            if (saved.fp) {
                const cmp = compareStores(saved.fp, probe.fingerprint);
                if (!((cmp.level === 'same' || cmp.level === 'fields') && cmp.dataKnown)) continue;
                return { path: probe.path || path, probe, saved, repointed: { from: saved.path, to: probe.path || path, match: cmp.level } };
            }
            return { path: probe.path || path, probe, saved, repointed: { from: saved.path, to: probe.path || path, match: 'name' } };
        }
        return null;
    }

    /**
     * The data directory's stores, ordered for a saved store: the ones with
     * the same counts are fingerprinted (the server waits up to 2 s each;
     * a large store still being hashed counts as "same size").
     * @param {Object|null} saved - view.store
     * @returns {Promise<Array>} orderCandidates output
     * @private
     */
    async function _storeCandidates(saved, { withErrors = false } = {}) {
        DataManager.clearCache(Config.API.DATASETS);
        const listing = (await DataManager.loadDatasets().catch(() => [])) || [];
        // the picker also lists the stores this server cannot read, with the reason
        const entries = listing.filter(d => d && d.path && (withErrors || !d.error)).map(d => ({ ...d }));
        const fp = saved && saved.fp;
        if (fp && Number.isFinite(fp.n_obs)) {
            const same = entries.filter(e => e.cells === fp.n_obs && e.genes === fp.n_var).slice(0, 12);
            await Promise.all(same.map(async entry => {
                const probe = await probeStore(entry.path, { wait: 2 }).catch(() => null);
                if (probe && probe.ok) entry.cmp = compareStores(fp, probe.fingerprint);
            }));
            entries.forEach(e => {
                if (!e.cmp && Number.isFinite(e.cells)
                    && (e.cells !== fp.n_obs || e.genes !== fp.n_var)) {
                    e.cmp = { level: 'different', dataKnown: true, changes: [] };
                }
            });
        }
        return orderCandidates(entries, saved);
    }

    /**
     * Open a view's layout without data: every panel a placeholder that keeps
     * its settings, a notice naming the store that is not here, and "Change
     * dataset" to open the view on a store of this server.
     * @private
     */
    async function _applyViewWithoutData(view, located) {
        const saved = located.saved || null;
        const missing = located.missing || (saved && saved.path) || 'its dataset';
        _noDataView = { view, saved, missing, differs: !!located.differs };
        DatasetState.set({ path: missing, label: missing, status: 'nodata' });
        SessionManager.setDetachedStore(saved, view);

        let layout = view && view.layout;
        if (!layout && view && Array.isArray(view.panels) && view.panels.length) {
            const panelConfigs = {};
            const ids = view.panels.map((panel, i) => {
                const type = (panel.type || '').replace(/_/g, '-');
                const id = (panel.config && panel.config.id && String(panel.config.id).startsWith(type + '-'))
                    ? panel.config.id : `${type}-${i + 1}`;
                panelConfigs[id] = { ...(panel.config || {}), id, ...(panel.title ? { title: panel.title } : {}) };
                return id;
            });
            layout = { v: VIEW_SCHEMA_VERSION, hierarchy: defaultHierarchy(ids), controlState: {}, panelConfigs };
        }
        // For a user who sees only what they are granted, "not on this server"
        // would be a guess: the server answers a store they may not read exactly
        // as one that is not there. Say what is true of both.
        const unavailable = !located.differs && !located.refused && !located.failed && await _isRestricted();
        if (unavailable) markDatasetUnavailable(missing);
        const message = located.differs
            ? `The store at ${missing} differs from the one this view was saved on. Its settings are kept.`
            : unavailable
                ? `This view's dataset, ${missing}, is not available to you, or no longer exists. Its settings are kept.`
                : `This view's dataset, ${missing}, is not on this server. Its settings are kept.`;
        if (layout) {
            PanelManager.getActivePanels().map(p => p.getId()).forEach(id => PanelManager.closePanel(id));
            await PanelManager.restoreLayout(layout, {
                placeholder: { message, onChangeDataset: () => _showChangeDataset() }
            });
        }
        if (located.differs) return;
        const why = located.refused
            ? `${located.refused.path} is outside the data directory this server shares, so it cannot be opened here.`
            : located.failed
                ? `${located.failed.path} could not be read: ${located.failed.error}`
                : unavailable
                    ? `${missing} is not available to you, or no longer exists.`
                    : `${missing} is not on this server, and no store in its data directory matches it.`;
        // not awaited: the view is open, the answer can come any time
        _askNotification(unavailable ? UNAVAILABLE_TITLE : 'Dataset not found',
            `${why}\n\nThe layout is open without data, every panel keeping its settings. ` +
            'Choose a dataset to open the view on.',
            [{ key: 'change', label: 'Change dataset', primary: true }, { key: 'later', label: 'Later' }])
            .then(choice => { if (choice === 'change') _showChangeDataset(); });
    }

    // Where a set's dataset is, for the cards of the Load dialog and the welcome
    // list. Sets saved on one store share one search (it can fingerprint every
    // store of the same size), kept for half a minute.
    const _locateCache = new Map();

    function _locateForCard(plan) {
        const saved = savedStoreOf(plan.view, plan.datasetPath);
        const key = JSON.stringify([plan.datasetPath, saved && saved.path, saved && saved.fp && saved.fp.data]);
        const hit = _locateCache.get(key);
        if (hit && Date.now() - hit.at < 30000) return hit.promise;
        const promise = _locateStore(plan.datasetPath, plan.view).catch(error => ({
            path: null, saved, missing: plan.datasetPath, failed: { path: plan.datasetPath, error: error.message }
        }));
        _locateCache.set(key, { at: Date.now(), promise });
        return promise;
    }

    /**
     * What a panel set's card shows: its dataset and whether it is on this
     * server (_locateStore: its path, or the store with the same cells and
     * genes), its panels (open at save / all), and whether a dataset is open.
     * @param {Object} data - the stored panel set
     * @returns {Promise<Object|null>} null when it is not a panel set
     * @private
     */
    async function _panelSetStatus(data) {
        const plan = panelSetToView(data);
        if (!plan) return null;
        const closed = closePlanPanels(plan);
        const status = {
            named: plan.datasetPath || null, found: null,
            open: closed.savedCount, total: closed.closedPanels.length
        };
        const style = styleSummary(data);
        if (style) { status.style = style; status.styleOnly = style.only; }
        if (plan.datasetPath) {
            const located = await _locateForCard(plan);
            status.found = !!located.path;
            status.foundPath = located.path || null;
            status.repointed = located.repointed || null;
            status.refused = located.refused || null;
            status.failed = located.failed || null;
        }
        return status;
    }

    /**
     * "Choose dataset...": the dataset browser, for a set. Resolves to
     * the path the user picked, or null when the picker is closed without one.
     * @private
     */
    function _chooseDatasetForSet(plan) {
        return new Promise(resolve => {
            let picked = false;
            if (_sessionModal) _hideSessionModal();
            const modalEl = document.getElementById('dataset-browser');
            if (modalEl) {
                modalEl.addEventListener('hidden.bs.modal', () => { if (!picked) resolve(null); }, { once: true });
            }
            _showChangeDataset({
                pending: { view: plan.view, saved: savedStoreOf(plan.view, plan.datasetPath),
                    missing: plan.datasetPath || null },
                onChoose: async (path) => { picked = true; resolve(path); }
            });
        });
    }

    /** A dataset is open again: the view is no longer without data. @private */
    /**
     * The open dataset answered 404 (DataManager.setDatasetGoneHandler): its
     * grant was revoked, or the store is gone. Return to the picker, whose
     * banner says so (as does the dataset button); what is already in the browser cannot be recalled.
     * @private
     */
    function _datasetGone(path) {
        DatasetState.set({ path, label: _labelOf(path), status: 'unavailable', error: notAvailableText(path) });
        markDatasetUnavailable(path);
        _showChangeDataset({ browse: true, unavailableName: path });
    }

    /** Who the requester is and what they may do (auth/me), read once; null when it cannot be read. @private */
    let _authMeBody;
    async function _authMe() {
        if (_authMeBody === undefined) {
            try {
                const response = await fetch(Config.API.AUTH_ME);
                _authMeBody = response.ok ? await response.json() : null;
            } catch (e) {
                return null;     // offline: the next call asks again
            }
        }
        return _authMeBody;
    }

    /** Whether the server shows this user only the datasets they are granted (auth/me `restricted`). @private */
    async function _isRestricted() {
        const me = await _authMe();
        return !!(me && me.restricted);
    }

    function _leaveNoDataMode() {
        clearDatasetUnavailable();
        _noDataView = null;
        SessionManager.setDetachedStore(null);
    }

    /**
     * After a view opened on a store: say what is worth saying (opened on
     * another path, other fields, another AnnZarro version), then check the
     * cells and genes once a large store's names are hashed.
     * @private
     */
    function _afterViewOpened(view, located, cmp, said) {
        if (!located) return;
        // One notice, every point in it
        const parts = [];
        let title = null;
        if (located.repointed) {
            const how = located.repointed.match === 'same' || located.repointed.match === 'fields'
                ? 'has the same cells and genes'
                : located.repointed.match === 'abs'
                    ? 'is where the view was saved'
                    : 'has the same name (this view records no fingerprint to check it by)';
            title = 'Opened on another path';
            parts.push(`${located.repointed.from} is not on this server. Opened ${located.repointed.to}, which ${how}.`);
        }
        if (said && !said.strong) {
            title = title || said.title;
            parts.push(said.message);
        }
        const version = versionNotice(view && view.annzarro, appVersion());
        if (version) {
            title = title || 'Saved with another AnnZarro version';
            parts.push(version);
        }
        if (parts.length) {
            // it lists fields when the store differs: stays until closed
            _showNotification(title, parts.join('\n\n'), 'info', said && !said.strong ? 0 : undefined);
        }
        const savedFp = located.saved && located.saved.fp;
        if (cmp && hasDataTier(savedFp) && !cmp.dataKnown && cmp.level !== 'different') {
            _verifyCellsLater(savedFp, located.path);
        }
    }

    /**
     * A large store's cell and gene names are hashed in the background on the
     * server; compare them when they are, without holding up the view.
     * @private
     */
    async function _verifyCellsLater(savedFp, path) {
        // Not while the first data requests of the open are in flight: the
        // hash of a large store competes with them
        await new Promise(resolve => setTimeout(resolve, 8000));
        for (let i = 0; i < 12; i++) {
            const probe = await probeStore(path, { wait: 10 }).catch(() => null);
            if (!probe || !probe.ok) return;
            if (DataManager.getCurrentDataset() !== path) return;
            if (probe.status !== 'ready') continue;
            const said = describeComparison(compareStores(savedFp, probe.fingerprint), path);
            if (said && said.strong) {
                const choice = await _askNotification(said.title, said.message,
                    [{ key: 'change', label: 'Change dataset', primary: true }, { key: 'keep', label: 'Keep' }]);
                if (choice === 'change') {
                    _noDataView = { view: SessionManager.captureView(), saved: { path, name: storeName(path) },
                        missing: path, differs: true };
                    _showChangeDataset();
                }
            }
            return;
        }
    }

    /**
     * The dataset browser (utils/dataset-browser.js), for every way of choosing a dataset:
     *
     * - `change` (`browse`): a dataset is open (or none is) and the user is choosing another
     * - `view`: a view open without data, or one whose store differs, is given a store of this
     *   server; the view then opens on it, behind the fingerprint warning if it differs
     * - `set` (`onChoose`): the Load dialog asked for a store for a panel set; it takes the path
     *
     * Stores with the same cells and genes as the view's get a match badge and the "Matches this
     * view" chip. A path is taken as the server confines it.
     * @private
     */
    async function _showChangeDataset({ pending: given = null, onChoose = null, browse = false, query = '', unavailableName = null, startFolder = null } = {}) {
        const normal = browse && !given && !onChoose && !_noDataView;
        const mode = normal ? 'change' : onChoose ? 'set' : 'view';
        const pending = given || _noDataView || {
            view: SessionManager.captureView(),
            saved: SessionManager.storeOfView(),
            missing: DataManager.getCurrentDataset()
        };
        // the notice that offered this has been answered
        document.querySelectorAll('.notification-ask').forEach(el => {
            if ((el.dataset.key || '').includes('Dataset not found')) {
                const close = el.querySelector('.notification-close');
                if (close) close.click();
            }
        });
        await _recentsUser();     // the recents and pins are the user's: know who that is before they are read
        const choose = async (path) => {
            _markUserChoice(path);
            // a caller that asked for a store (the Load dialog) takes it from here
            if (onChoose) { await onChoose(path); return; }
            if (normal) {
                await DatasetState.open(path, { source: 'user' });
                return;
            }
            const view = pending.view || { v: VIEW_SCHEMA_VERSION };
            await _applyView({ datasetPath: path, view }, { exact: true });
            PanelManager.ensureWelcomeFallback();
        };
        await _browser.open({ mode, pending, onChoose: choose, query, unavailableName, startFolder });
    }

    /**
     * After a switch nothing asks first (it would interrupt the common case), and the dataset that
     * was open is one click away: the back button of the dataset bar. Every open of the user's own
     * choice offers it (DatasetState.onSwitch), going back included, so the button then offers the
     * dataset just left.
     * @private
     */
    function _offerBack({ before, after }) {
        if (_datasetButton) _datasetButton.setBack(backOffer(before, after), after);
    }

    async function _goBack(offer) {
        await DatasetState.open(offer.path, { source: 'user' });
    }

    /**
     * Apply a loaded panel set (SessionManager hands every load to this; see
     * setViewApplier). A panel set restores what a share link restores: its
     * dataset, the focused cell and gene, and the split layout with each
     * panel's settings. Panel ids are kept, so a plot's tableFilter still
     * names its table.
     *
     * Nothing asks first: each Load button says what it does, and the open
     * panels a load replaces stay in the closed list, one click from
     * reopening. The options are the ablations of a plain Load (which
     * switches to the set's dataset and opens its panels, as a share link
     * does):
     *
     * - `keepDataset` / `onDataset`: load onto the open dataset, or onto the
     *   store the user picked, instead of the set's own (a store the user
     *   chose is not asked about again if its cells differ: a notice says so)
     * - `add: true`: keep the open view as it is and only add the set's
     *   panels to the closed list (_addPanelSet).
     *
     * The autosave restore and the subset change keep their panels open.
     * @param {{datasetPath: string|null, view: Object, closedPanels: Array, legacy: boolean}} plan
     * @param {Object} panelSet - the stored panel set
     * @param {{add?: boolean, keepDataset?: boolean, onDataset?: string|null}} [options]
     * @returns {Promise<{status: string, message: string}>}
     * @private
     */
    async function _applyPanelSet(plan, panelSet, { add = false, keepDataset = false, onDataset = null } = {}) {
        const name = (panelSet && panelSet.name) || 'panel set';
        const current = DataManager.getCurrentDataset();
        if (isStyleOnly(panelSet) && !(add && plan.closedPanels.length)) {
            // a set that is only a style: no dataset, no panel, so no open or closed; Add leaves the style out
            if (add) return { status: 'success', message: `"${name}" holds only a style: nothing to add` };
            _adoptViewStyle(plan.view);
            return { status: 'success', message: `Applied the style of "${name}"` };
        }
        if (add) return _addPanelSet(plan, name);
        // A store the user chose (the open one, or one picked) is opened
        // as asked; otherwise the set's own, found by its name in the data
        // directory or by the store with the same cells and genes
        const chosen = keepDataset ? current : onDataset;
        if (keepDataset && !current) {
            return { status: 'error', message: `No dataset is open to load "${name}" onto.` };
        }
        const target = chosen || plan.datasetPath || current;
        const located = target
            ? await _locateStore(target, plan.view, { exact: !!chosen })
            : { path: null };
        const listing = await DataManager.loadDatasets().catch(() => []);
        if (!target) {
            return { status: 'error', message: `"${name}" names no dataset, and none is open.` };
        }
        const total = closePlanPanels(plan).closedPanels.length;
        // From here the page says what is loading: its name, the named tiles, the line in the dataset bar
        const layout = plan.view && plan.view.layout;
        const ids = layout ? collectTileIds(layout.hierarchy) : [];
        const progress = LoadProgress.begin({ kind: 'set', name, ids });
        if (ids.length) LoadProgress.showSkeleton(document.getElementById('tile-container'), layout, 'Looking for the dataset…');
        try {
            return await _applyPanelSetOpen({ plan, name, current, located, target, listing, total, chosen });
        } finally {
            LoadProgress.end(progress);
        }
    }

    /** The part of _applyPanelSet that opens the dataset and the panels. @private */
    async function _applyPanelSetOpen({ plan, name, current, located, target, listing, total, chosen }) {
        // The set replaces the open view. Open panels are closed (they stay
        // available to reopen); a panel with an id the set brings is removed,
        // so the set's panel gets that id back unchanged.
        const incoming = new Set([
            ...(plan.view && plan.view.layout ? collectTileIds(plan.view.layout.hierarchy) : []),
            ...plan.closedPanels.map(p => p.id).filter(Boolean)
        ]);
        PanelManager.getActivePanels().map(p => p.getId()).forEach(id => PanelManager.closePanel(id));
        incoming.forEach(id => PanelManager.removePanel(id));

        // keep the open store's own path when the set names it differently
        if (current && located.path && sameDatasetPath(located.path, current, listing)) located.path = current;
        const applied = await _applyView({ datasetPath: target, view: plan.view }, { located, trust: !!chosen, closedPanels: plan.closedPanels });
        // the user opened something else meanwhile: this set builds nothing more
        if (applied && applied.status === 'cancelled') return applied;
        const datasetPath = located.path || target;

        // The panels that were closed when the set was saved came back closed before the open ones
        // were built (_applyViewNow), so a plot filtered by one found it.
        // A set opened without data (its store is not here) did not get that far: they are listed closed now
        if (applied && applied.status === 'no-data') _restoreClosedOf(plan.view, plan.closedPanels);
        PanelManager.updateSourcePanelSelection();
        PanelManager.ensureWelcomeFallback();
        const listed = `${total} panel${total === 1 ? '' : 's'} listed closed`;
        if (!(plan.view && plan.view.layout && collectTileIds(plan.view.layout.hierarchy).length)) {
            // a set saved with no panel open
            _showNotification(`Loaded "${name}": no panels open`,
                `Its ${listed} under Duplicate or Reopen Panel.`, 'success');
        }
        if (applied && applied.status === 'no-data') {
            return { status: 'no-data', message: `Loaded "${name}" without data: ${applied.message}` };
        }
        return { status: 'success', message: `Loaded "${name}"` };
    }

    // Fresh ids for panels added from a panel set: `<type>-<n>`, n never repeating
    let _addedIdCounter = Date.now();

    /**
     * "Add to closed panels": the set's panels join the closed list, each
     * with its full config and title; the open panels, dataset, subset and
     * focus stay as they are. Ids the app already uses get fresh ones, and
     * the set's references between its own panels follow (panelsToAdd). A
     * set saved on another dataset is added too, its panels marked so, and
     * the dataset is not switched. Nothing was replaced, so no saved layout
     * is offered.
     * @private
     */
    async function _addPanelSet(plan, name) {
        const current = DataManager.getCurrentDataset();
        let other = null;
        if (plan.datasetPath) {
            const listing = await DataManager.loadDatasets().catch(() => []);
            if (!current || !sameDatasetPath(plan.datasetPath, current, listing)) other = plan.datasetPath;
        }
        const added = panelsToAdd(plan, id => !!PanelManager.getPanel(id),
            type => `${type}-${++_addedIdCounter}`);
        // A title the app shows already (table-filter menus, notices) gets the
        // set's name after it: "Cell Plot 1 (walk_three_panels)"
        const titles = new Set(PanelManager.getAllPanels().map(p => p.getTitle()));
        added.forEach(p => {
            if (p.config.title && titles.has(p.config.title)) p.config.title = `${p.config.title} (${name})`;
            titles.add(p.config.title);
        });
        let n = 0;
        added.forEach(p => {
            const panel = PanelManager.registerClosedPanel(p.type, p.config, { keepTitle: true });
            if (!panel) return;
            panel._addedFrom = { set: name, otherDataset: other };
            n++;
        });
        PanelManager.updateSourcePanelSelection();
        const panels = `${n} panel${n === 1 ? '' : 's'}`;
        _showNotification(`Added "${name}"`,
            `${panels} added to the closed panels under Duplicate or Reopen Panel.` +
            (other ? ` The set was saved on ${other}: its panels are marked "other dataset".` : ''),
            'success');
        return { status: 'success', message: `Added ${panels} of "${name}" to the closed panels` };
    }

    /**
     * Show other cells (the subset dialog's Apply, a part step): the open
     * view, its panels, focus and layout, on the new subset. Only the data
     * changes: the panels are told `subsetChanged` and swap their points and
     * rows in place, so no tile, control or table is rebuilt and each plot
     * keeps the view the user chose. While a dataset is still loading, the
     * change waits for it (the panels are never closed for a part step).
     * A newer request stops the one that is reading cells.
     * @param {Object|null} spec - subset spec, or null for every cell
     * @private
     */
    async function _changeSubset(spec, { step = false } = {}) {
        const datasetPath = DataManager.getCurrentDataset();
        if (!datasetPath) return;
        // every Cell Plot redraws: the restore marker stands until they are drawn
        SessionManager.beginRestore('subset');
        try {
            return await _changeSubsetNow(spec, { step, datasetPath });
        } finally {
            SessionManager.endRestore();
        }
    }

    /** _changeSubset, past the restore marker. @private */
    async function _changeSubsetNow(spec, { step, datasetPath }) {
        // Say at once that other cells are coming: every tile is marked while
        // the cells are read (that takes long on a very large dataset)
        const request = ++_subsetRequestSeq;
        const effective = (DataManager.getSubset() || {}).subset || null;       // what applied before this Apply (the intent's filter is rewritten only if this differs)
        const label = step && spec && Number.isInteger(spec.part) ? `Loading part ${spec.part + 1}...` : 'Loading cells...';
        // only those the other cells change: a gene plot is not dimmed, it is not reloaded
        showSubsetLoading(label, () => _cancelSubsetChange(), null, (content) => {
            const tile = content.closest('.tile');
            const panel = tile && PanelManager.getPanel(tile.dataset.tileId);
            return !(panel && typeof panel.readsCellSubset === 'function' && !panel.readsCellSubset());
        });
        try {
            // The focused and locked cells are found in the new subset by their
            // dataset rows, learned now while this subset still shows them
            await DataManager.recordCellRows(getFixedCells().map(c => c.cell));
            // A dataset still loading: its cells are not settled, and closing
            // its panels to reopen them (what this used to do) loses the view.
            // Wait for it, then swap the cells of the dataset that was opened.
            while (_isLoadingDataset && _datasetLoadDone) await _datasetLoadDone;
            if (DataManager.getCurrentDataset() !== datasetPath) return;   // another dataset took over
            if (request <= _subsetCancelledSeq) return;                   // Cancel, while this waited
            if (request !== _subsetRequestSeq) return;                    // a later request asked meanwhile and is the one to show
            if (!(await _swapSubset(spec))) {
                return;     // a later request took over
            }
            // a size chosen by hand is the one the next datasets open on (a part step is not)
            if (!step) {
                const reply = DataManager.getSubsetReply();
                if (reply) _keepSubsetSize(spec, reply.n_total, effective);
                SubsetControl.update();
            }
            // No toast: the header and every plot's status strip say what is shown
        } catch (error) {
            if (error && error.name === 'AbortError') return;
            console.error('Changing the cell subset failed:', error);
            _showNotification('Cell subset not changed', error.message || String(error), 'error');
            SubsetControl.update();
        } finally {
            // the last request clears the mark; an earlier one leaves it to the later
            if (request === _subsetRequestSeq) hideSubsetLoading();
        }
    }

    // Read ahead: a while after a part is shown, the next part's cells and
    // embedding coordinates are read at low priority, so the common forward
    // step finds them. Any real subset request stops it (unless it asks for
    // that very part, which then joins the read).
    let _prefetchTimer = null;
    let _prefetch = null;       // {key, controller} of the read under way

    function _prefetchEnabled() {
        const setting = Config.DEFAULTS.PREFETCH_NEXT_PART;
        if (setting === true || setting === 'true' || setting === 'on') return true;
        if (setting === false || setting === 'false' || setting === 'off') return false;
        return !!(Config.SERVER_CONFIG && Config.SERVER_CONFIG.single_user);
    }

    function _stopPrefetch(exceptKey = null) {
        clearTimeout(_prefetchTimer);
        _prefetchTimer = null;
        if (_prefetch && _prefetch.key !== exceptKey) {
            _prefetch.controller.abort();
            _prefetch = null;
        }
    }

    /** The obsm keys and columns the open cell plots draw, once each. */
    function _embeddingsDrawn() {
        const seen = new Map();
        for (const panel of PanelManager.getActivePanels()) {
            if (!panel.getType || panel.getType() !== 'cell-plot') continue;
            const config = panel.getConfig ? panel.getConfig() : null;
            for (const axis of config ? [config.x, config.y, config.z] : []) {
                if (axis && axis.type === 'obsm' && axis.key && axis.column !== '' && axis.column !== undefined) {
                    if (!seen.has(axis.key)) seen.set(axis.key, new Set());
                    seen.get(axis.key).add(String(axis.column));
                }
            }
        }
        return [...seen].map(([key, columns]) => ({ key, columns: [...columns] }));
    }

    function _schedulePrefetch(tries = 0) {
        _stopPrefetch();
        if (!_prefetchEnabled() || _subsetQueued || _subsetController || _isLoadingDataset) return;
        const info = DataManager.getSubset();
        const parts = describeParts(info);
        if (!parts || !parts.canNext) return;
        const spec = partSpec(info, parts.part + 1, false, parts.part);
        if (!spec) return;
        const dataset = DataManager.getCurrentDataset();
        _prefetchTimer = setTimeout(() => {
            _prefetchTimer = null;
            if (DataManager.getCurrentDataset() !== dataset) return;
            const embeddings = _embeddingsDrawn();
            if (!embeddings.length) {
                // no cell plot yet (a view still opening, or none made yet): look again
                if (tries < PREFETCH_LOOKS) _schedulePrefetch(tries + 1);
                return;
            }
            const controller = new AbortController();
            const run = { key: JSON.stringify(spec), controller };
            _prefetch = run;
            DataManager.prefetchSubset(spec, embeddings, controller.signal)
                .finally(() => { if (_prefetch === run) _prefetch = null; });
        }, PREFETCH_IDLE_MS);
    }

    // One subset swap at a time; requests made meanwhile collapse into the
    // last one, which runs next. A newer request stops the swap that is
    // reading cells (its requests are aborted), so clicking through parts
    // 2, 3, 4 reads only 4.
    const PREFETCH_IDLE_MS = 1500;
    const PREFETCH_LOOKS = 40;      // x 1.5 s
    let _subsetSwap = null;
    let _subsetQueued = null;
    let _subsetController = null;      // AbortController of the swap reading cells
    let _subsetRequestSeq = 0;
    let _subsetCancelledSeq = 0;

    /** The pill's Cancel: stop reading the cells and keep those shown. */
    function _cancelSubsetChange() {
        _subsetCancelledSeq = _subsetRequestSeq;      // requests made so far, also those still waiting
        _subsetQueued = null;
        if (_subsetController) _subsetController.abort(new DOMException('Subset change cancelled', 'AbortError'));
        PanelManager.abortUpdates();
    }

    /**
     * Read the cells of `spec` and let the open panels redraw on them.
     * @returns {Promise<boolean>} true for the request that was shown, false
     *   for one a later request replaced before it ran
     * @private
     */
    function _swapSubset(spec) {
        const request = { spec };
        _subsetQueued = request;
        _stopPrefetch(JSON.stringify(spec));
        // the swap that is reading (or drawing) the cells of an earlier
        // request has no use any more
        if (_subsetController) _subsetController.abort(new DOMException('Superseded by a newer subset', 'AbortError'));
        PanelManager.abortUpdates();
        const run = async () => {
            if (_subsetQueued !== request) return false;
            _subsetQueued = null;
            const controller = _subsetController = new AbortController();
            try {
                DataManager.setSubsetRequest(spec);
                await DataManager.reloadSubset(controller.signal);
                if (controller.signal.aborted) throw new DOMException('Subset change aborted', 'AbortError');
                SubsetControl.update();
                await _resolveFocusForDataset('cells');
                _updateFocusBadge();
                // the panels draw the new cells; each shows its own loading
                // overlay from here (the tiles keep the dimming until all are drawn)
                handOverToPanels();
                await PanelManager.notifyPanels('subsetChanged', { dataset: DataManager.getCurrentDataset() });
                if (_subsetController === controller) _subsetController = null;
                _schedulePrefetch();
                return true;
            } finally {
                if (_subsetController === controller) _subsetController = null;
            }
        };
        const next = (_subsetSwap || Promise.resolve()).catch(() => {}).then(run);
        _subsetSwap = next;
        next.catch(() => {}).finally(() => { if (_subsetSwap === next) _subsetSwap = null; });
        return next;
    }

    /**
     * Say at a form field what is wrong with it (the browser's own bubble,
     * anchored to the field), instead of a blocking alert.
     * @private
     */
    function _invalid(input, message) {
        input.setCustomValidity(message);
        input.reportValidity();
        for (const ev of ['input', 'change']) input.addEventListener(ev, () => input.setCustomValidity(''), { once: true });
    }

    /**
     * Whether a panel's status strip offers `action` (see registerStatusActions
     * in utils/panel-surface.js).
     * @param {string} action
     * @param {HTMLElement} host - the panel's plot container
     * @private
     */
    function _statusActionAvailable(action, host) {
        const id = (host && host.id || '').replace(/^(?:plot|table)-container-/, '');
        const subset = DataManager.getSubset();
        if (action.startsWith('subset-n:')) {
            return !!subsetOfSize(DataManager.getSubset(), DataManager.getSubsetReply(), DataManager.getSubsetDefaults(), Number(action.slice(9)));
        }
        switch (action) {
            case 'next-part': return !!(subset && subset.parts > 1 && subset.part < subset.parts - 1);
            case 'subset': case 'subset-regular': return !!DataManager.getCurrentDataset();
            case '3d-off': { const b = document.getElementById(`z-axis-toggle-${id}`); return !!(b && b.classList.contains('active')); }
            case 'subset-half': return !!halfSubset(DataManager.getSubset(), DataManager.getSubsetReply(), DataManager.getSubsetDefaults());
            case 'focus-part': return DataManager.hasSubsetFeature('locate_parts');
            case 'stop-table': return !!document.getElementById(`remove-non-table-entries-${id}`);
            case 'show-nan': return !!document.getElementById(`hide-nan-${id}`);
            case 'show-outliers': return !!document.getElementById(`hide-outliers-${id}`);
            case 'draw-anyway': case 'redraw': case 'memory-reset': {
                const panel = PanelManager.getPanel(id);
                return !!(panel && (panel.refreshPlot || panel.refreshTable));
            }
            case 'try-anyway': case 'try-normal': { const panel = PanelManager.getPanel(id); return !!(panel && panel.getConfig && panel.refreshPlot); }
            case 'draw-normal': case 'draw-large': return !!(host && typeof host.__azSetDrawMode === 'function');
            case 'export-shown': return canSnapshot(host);
            case 'close-others': return _otherPlots(id).length > 0;
            case 'reopen-table': return !!document.querySelector(`.panel-closed-btn[data-id="${_tableFilterOf(id)}"]`);
            case 'table-filter-off': return !!_tableFilterSelect(id);
            case 'build-filter': case 'retry-filter': case 'cancel-filter':
            case 'table-score-compute': case 'table-score-cancel': case 'table-score-retry': return !!_tableFilterOf(id);
            default: return sourceActions.available(action, host);
        }
    }

    /**
     * Try anyway, from the panel's refusal or the strip's tag of a plot held in large-plot mode (the panel is the one gate: what was tested, the
     * reason, the estimates and the risk are on it, plot-utilities/large-plot.js panelTryLines). The panel is granted this size, for this page
     * only, and draws; nothing is asked after it.
     * @private
     */
    /** Panels whose Try anyway was answered and whose draw has not ended: the refusal still on screen is not asked of again. */
    const _tryInFlight = new Set();
    async function _tryAnyway(id) {
        const panel = PanelManager.getPanel(id);
        if (!panel || !panel.getConfig || _tryInFlight.has(id)) return;
        const n = (DataManager.getCells() || []).length;
        // the panel's refusal (or the strip's tag of a plot held in large-plot mode) is the one gate: it says everything a try risks
        // (plot-utilities/large-plot.js panelTryLines), and its Try anyway is the answer, with nothing asked after it
        const threeD = !!panel.getConfig().z;
        grantTry(id, { n, threeD });
        clearCrashed(id);
        // the refusal stays on screen until the draw replaces it: it says so, and its buttons are gone (one decision for this panel and size)
        const host = document.getElementById(`plot-container-${id}`);
        if (host && host.querySelector('.coverage-placeholder')) {
            drawPlaceholder(host, null, 'cells', { say: { severity: 'notice', headline: `Drawing ${n.toLocaleString('en-US')} points as asked`,
                lines: ['This may take a while, and the tab may stop responding.'] } });
        }
        if (typeof panel.refreshPlot === 'function') {
            _tryInFlight.add(id);
            panel.refreshPlot().catch(() => {}).finally(() => _tryInFlight.delete(id));
        }
    }

    /** The ids of the open Cell and Gene Plots other than `id`. */
    function _otherPlots(id) {
        return PanelManager.getActivePanels()
            .filter(p => p.getId() !== id && /^(cell|gene)-plot$/.test(p.getType()))
            .map(p => p.getId());
    }

    /** The table a plot panel is filtered by (its tableFilter setting), or null. */
    function _tableFilterOf(id) {
        const panel = PanelManager.getPanel(id);
        const cfg = panel && panel.getConfig ? panel.getConfig() : null;
        return cfg && cfg.tableFilter && cfg.tableFilter !== 'none' ? cfg.tableFilter : null;
    }

    /** A plot panel's table-filter select. */
    function _tableFilterSelect(id) {
        return document.querySelector(`.tile[data-tile-id="${id}"] select.table-filter-select`);
    }

    /**
     * Run a status-strip action: what undoes one reason a panel shows fewer
     * cells. The panel's own toggles do the undoing, so the strip and the
     * controls cannot disagree.
     * @private
     */
    async function _runStatusAction(action, host) {
        const id = (host && host.id || '').replace(/^(?:plot|table)-container-/, '');
        const click = (elId) => { const el = document.getElementById(elId); if (el) el.click(); };
        if (action.startsWith('subset-n:')) {
            // the most cells the browser holds (the refusal computed it): chosen as by hand
            const spec = subsetOfSize(DataManager.getSubset(), DataManager.getSubsetReply(), DataManager.getSubsetDefaults(), Number(action.slice(9)));
            if (spec) await _changeSubset(spec);
            return;
        }
        switch (action) {
            case 'next-part': SubsetControl.step(1); break;
            case 'subset': SubsetControl.open(); break;
            case '3d-off': click(`z-axis-toggle-${id}`); break;
            case 'subset-half': {
                // the browser ran out of memory: half the cells, chosen as by hand (the size is kept)
                const spec = halfSubset(DataManager.getSubset(), DataManager.getSubsetReply(), DataManager.getSubsetDefaults());
                if (spec) await _changeSubset(spec);
                break;
            }
            case 'subset-regular':
                document.dispatchEvent(new CustomEvent('annzarro:open-subset', { detail: { preset: 'largest-regular' } }));
                break;
            case 'focus-part': {
                const cell = DataManager.getFocusedCell();
                const part = await DataManager.partOfCell(cell);
                if (part !== null) SubsetControl.goTo(part);
                else if (host) {
                    // answered where it was asked: in the tag's own popover, which stays open without the action
                    setStatusTag(host, 'focus', {
                        text: `${cell} not shown`,
                        title: `The focused cell ${cell} is not in any part of this subset`,
                        pop: { text: `The focused cell ${cell} is in no part: the subset's filter leaves it out.` }
                    });
                }
                break;
            }
            case 'stop-table': click(`remove-non-table-entries-${id}`); break;
            case 'show-nan': click(`hide-nan-${id}`); break;
            case 'show-outliers': click(`hide-outliers-${id}`); break;
            case 'try-anyway': await _tryAnyway(id); break;
            case 'try-normal': await _tryAnyway(id); break;
            // the drawing mode is written as Plot Options writes it (its adapter: Undo, links and the panel's config see it), then the plot is drawn again
            case 'draw-normal': if (host && host.__azSetDrawMode) host.__azSetDrawMode('normal'); break;
            case 'draw-large': if (host && host.__azSetDrawMode) host.__azSetDrawMode('auto'); break;
            case 'draw-anyway': case 'redraw': case 'memory-reset': {
                // draw-anyway: past the memory guard (or the crash marker), once;
                // memory-reset: without the margin a crash taught, from now on
                if (action === 'draw-anyway') overrideOnce(id);
                if (action === 'memory-reset') resetLearned();
                const panel = PanelManager.getPanel(id);
                const reload = panel && (panel.refreshPlot || panel.refreshTable);
                if (typeof reload === 'function') reload().catch(() => {});
                break;
            }
            case 'close-others': {
                // the other plots go to the closed list (reopened from there); this one is drawn again
                _otherPlots(id).forEach(other => PanelManager.closePanel(other));
                const panel = PanelManager.getPanel(id);
                const reload = panel && (panel.refreshPlot || panel.refreshTable);
                if (typeof reload === 'function') reload().catch(() => {});
                break;
            }
            case 'reopen-table': {
                const btn = document.querySelector(`.panel-closed-btn[data-id="${_tableFilterOf(id)}"]`);
                if (btn) btn.click();
                break;
            }
            case 'build-filter': {
                // one click: the table's size is allowed for these cells (utils/table-resolver.js)
                const table = _tableFilterOf(id);
                if (table) TableResolver.accept(table);
                break;
            }
            case 'cancel-filter': {
                // stops the load phase of the build and returns to Build filter
                const table = _tableFilterOf(id);
                if (table) TableResolver.cancel(table);
                break;
            }
            case 'retry-filter': {
                const table = _tableFilterOf(id);
                if (table) TableResolver.retry(table);
                break;
            }
            case 'table-score-compute': case 'table-score-cancel': case 'table-score-retry': {
                // the score a table's filter reads, asked of its own handles (panels/table-utilities/table-scores.js)
                const table = _tableFilterOf(id);
                if (table) TableScores[action === 'table-score-compute' ? 'compute' : action === 'table-score-cancel' ? 'cancel' : 'retry'](table);
                break;
            }
            case 'table-filter-off': {
                const select = _tableFilterSelect(id);
                if (select) {
                    select.value = 'none';
                    select.dispatchEvent(new Event('change', { bubbles: true }));
                }
                break;
            }
            case 'export-shown':
                exportImage(host, 'shown', { format: 'png', transparent: !!(typeof host.__exportOptions === 'function' && host.__exportOptions().transparent),
                    filename: 'plot_' + new Date().toISOString().replace(/[:.]/g, '-') })
                    .catch(error => console.error('Export as shown failed:', error));
                break;
            default:
                // the notices of a gene-signature score: Compute, Cancel, Retry, Update score, Open signature, Choose another
                sourceActions.run(action, host);
        }
    }

    /**
     * The recipe an exported figure carries (utils/plot-export.js): the view
     * as a panel set, the panel, the export's size, and the AnnZarro
     * version. `annzarro export --from fig.png` makes the figure again from
     * it; with the same store and version, the same figure.
     * @param {HTMLElement} gd
     * @param {{how: string, format: string, width: number, height: number, scale: number}} info
     * @private
     */
    function _figureRecipe(gd, info) {
        const tile = gd && gd.closest ? gd.closest('.tile') : null;
        const view = SessionManager.captureView();
        // A figure is published: it names its store by name in the data
        // directory and by fingerprint, never by this server's absolute path
        // (unless the store is outside the data directory, where that path
        // is all there is)
        if (view.store && view.store.abs) {
            view.store = { ...view.store };
            delete view.store.abs;
        }
        const store = view.store || null;
        const panelSet = { name: 'figure', dataset: store ? store.path : DataManager.getCurrentDataset(), view };
        return {
            annzarro_recipe: 1,
            annzarro_version: appVersion(),
            panel: tile ? tile.dataset.tileId : null,
            // `transparent` only when it was: a figure with an opaque background has the recipe it always had
            export: { how: info.how, format: info.format, width: info.width, height: info.height, scale: info.scale, ...(info.transparent ? { transparent: true } : {}) },
            panel_set: panelSet
        };
    }

    /**
     * Hooks `annzarro export` (annzarro/export.py) calls in a headless browser:
     *   annzarroPlots()             the open plot panels' tile ids
     *   annzarroPlotState()         a signature of what is drawn (stable = done)
     *   annzarroExport(id, format)  the panel's image, exactly as its Export
     *                               button makes it (size and scale from its
     *                               settings, coverage notice, recipe)
     * @private
     */
    function _installExportHooks() {
        const plotOf = (id) => {
            const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`);
            return tile ? tile.querySelector('.js-plotly-plot') : null;
        };
        window.annzarroPlots = () => [...document.querySelectorAll('.tile-container .tile[data-tile-id]')]
            .filter(t => t.querySelector('.js-plotly-plot')).map(t => t.dataset.tileId);
        window.annzarroPlotState = () => {
            let pending = 0;
            const plots = window.annzarroPlots().map(id => {
                const gd = plotOf(id);
                const fl = gd && gd._fullLayout;
                const panel = PanelManager.getPanel(id);
                const cfg = (panel && panel.getConfig && panel.getConfig()) || {};
                // an automatic size or opacity still to be settled: waiting out its delay, or being applied
                if (gd && ((gd.__azFollowView && gd.__azFollowView.pending && gd.__azFollowView.pending())
                    || gd.__azRestyling > 0)) pending += 1;
                return [id, !!fl, ((gd && gd.data) || []).map(t => [t.type, (t.x || []).length,
                    t.marker && t.marker.color && t.marker.color.length]),
                fl ? [fl.width, fl.height, JSON.stringify(fl.annotations || []).length] : null,
                [cfg.pointSize, cfg.pointOpacity]];       // the resolved automatic values, which the figure carries
            });
            return JSON.stringify({ loading: _isLoadingDataset, noData: !!_noDataView, pending, plots });
        };
        window.annzarroExport = async (id, format = 'svg') => {
            const gd = plotOf(id);
            if (!gd) throw new Error(`Panel ${id} has no plot`);
            const panel = PanelManager.getPanel(id);
            const settings = (panel && panel.getConfig && panel.getConfig()) || {};
            const own = typeof gd.__exportOptions === 'function' ? gd.__exportOptions() : null;
            return exportImageData(gd, 'full', { format, ...exportOptions(settings), transparent: settings.exportTransparent !== false || !!(own && own.transparent) });
        };
    }

    /**
     * A notice that asks: like _showNotification, but it stays until one of
     * its buttons (or the close cross) is clicked. Never a modal dialog.
     * @param {string} title
     * @param {string} message
     * @param {Array<{key: string, label: string, primary?: boolean}>} actions
     * @returns {Promise<string|null>} the chosen key, null if dismissed
     * @private
     */
    function _askNotification(title, message, actions, { type = 'warning', handle = null, checkbox = null, focus = undefined } = {}) {
        return new Promise(resolve => {
            const id = _showNotification(title, message, type, 24 * 3600 * 1000);
            const el = document.getElementById(id);
            if (!el) { resolve(null); return; }
            el.classList.add('notification-ask');
            el.setAttribute('role', 'alertdialog');
            let done = false;
            const finish = (key) => {
                if (done) return;
                done = true;
                // answered: not clickable while it fades out
                el.classList.remove('notification-ask');
                el.querySelectorAll('.notification-actions button').forEach(btn => { btn.disabled = true; });
                _removeNotification(id);
                resolve(key);
            };
            const bar = document.createElement('div');
            bar.className = 'notification-actions';
            actions.forEach(action => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = `btn btn-sm ${action.primary ? 'btn-primary' : 'btn-outline-secondary'}`;
                btn.textContent = action.label;
                btn.dataset.action = action.key;
                if (action.title) btn.title = action.title;
                if (action.disabled) btn.disabled = true;
                btn.addEventListener('click', () => finish(action.key));
                bar.appendChild(btn);
            });
            el.appendChild(bar);
            const close = el.querySelector('.notification-close');
            if (close) close.addEventListener('click', () => finish(null));
            // lets the caller withdraw the question (resolves with null)
            if (handle) handle.cancel = () => finish(null);
            // an optional tick box above the buttons; its state is read from `handle.checked`
            if (checkbox) {
                const label = document.createElement('label');
                label.className = 'notification-check';
                const box = document.createElement('input');
                box.type = 'checkbox';
                box.id = checkbox.id || '';
                box.addEventListener('change', () => { if (handle) handle.checked = box.checked; });
                label.appendChild(box);
                label.appendChild(document.createTextNode(' ' + checkbox.label));
                el.insertBefore(label, bar);
                if (checkbox.note) {
                    // calm reassurance under the tick box
                    const note = document.createElement('div');
                    note.className = 'notification-check-note';
                    note.textContent = checkbox.note;
                    el.insertBefore(note, bar);
                }
            }
            // `focus`: the key of the button that takes focus ('' or null: none); by default the primary one
            const target = focus === undefined ? bar.querySelector('.btn-primary') : (focus ? bar.querySelector(`[data-action="${focus}"]`) : null);
            if (target) target.focus();
        });
    }

    /**
     * "Close all panels": ask, then close every open panel (each goes to the
     * closed list, as with its X). With the tick box, also clear what this
     * site stored in this browser and reload to the bare URL, a first visit.
     * Cookies, so the login, and panel sets saved on the server are untouched.
     * @private
     */
    async function _closeAllPanels() {
        if (_closeAllAsking) return;
        _closeAllAsking = true;
        try {
            const handle = { checked: false };
            const choice = await _askNotification('Close all panels?',
                'Every open panel closes and is listed under Duplicate or Reopen Panel.\n\n' +
                'Not affected: panel sets saved on the server, and your login.',
                [{ key: 'close', label: 'Close all', primary: true }, { key: 'cancel', label: 'Cancel' }],
                { type: 'info', handle, checkbox: { id: 'close-all-clear-storage',
                    label: 'Also clear everything this site stored in this browser and reload as a first visit',
                    note: 'A fresh start for this browser only: it forgets the remembered layout and settings, ' +
                        'then reloads. Nothing is deleted. Saved panel sets (yours and other users\'), ' +
                        'datasets and files on the server are not touched. Safe to use for a full refresh.' } });
            if (choice !== 'close') return;

            if (handle.checked) {
                // nothing may save the layout back into the storage being cleared
                SessionManager.holdAutosave();
            }
            PanelManager.getActivePanels().map(p => p.getId()).forEach(id => PanelManager.closePanel(id));
            PanelManager.updateSourcePanelSelection();
            PanelManager.ensureWelcomeFallback();
            if (!handle.checked) {
                // A reload or a crash before the next autosave tick, or the address's delay, would
                // restore the panels just closed: write both now.
                await SessionManager.saveToLocalStorage();
                await _syncUrlNow({ force: true });
                return;
            }

            const result = await clearSiteStorage(window);
            if (result.failed.length) console.warn('Could not clear:', result.failed.join(', '));
            // A link that differs only by its #view changes the fragment in
            // place without loading anything: reload that case by hand.
            const onlyFragment = !window.location.search;
            // Handlers that run as the page goes (memory-guard's pagehide, a
            // draw that began a crash marker) may write keys again: clear the
            // synchronous stores once more last, after them.
            window.addEventListener('pagehide', () => clearSiteStorageNow(window));
            clearSiteStorageNow(window);
            window.location.replace(bareUrl(window.location));
            if (onlyFragment) window.location.reload();
        } finally {
            _closeAllAsking = false;
        }
    }

    /**
     * Initialize Plotly.js with optimized canvas settings
     * @private
     */
    function _initPlotly() {
        if (typeof Plotly !== 'undefined') {
            
            // Set global Plotly configuration
            const plotlyConfig = {
                responsive: true,
                displayModeBar: true,
                displaylogo: false,
                modeBarButtonsToRemove: [...MODEBAR_REMOVE],
                toImageButtonOptions: {
                    format: 'png',
                    filename: 'annzarro_plot',
                    height: 800,
                    width: 1200,
                    scale: 2
                }
            };
            Plotly.setPlotConfig(plotlyConfig);
            
            // Store configuration on the window for access by other modules
            window.plotlyDefaultConfig = plotlyConfig;
        }
    }
    
    /**
     * Initialize UI components
     * @private
     */
    function _initUI() {
        // Setup bootstrap modals
        const sessionModalEl = document.getElementById('session-modal');
        _sessionModal = new bootstrap.Modal(sessionModalEl);
        // Bootstrap ignores hide() while the modal is still fading in or out
        sessionModalEl.addEventListener('show.bs.modal', () => { _sessionModalMoving = true; });
        sessionModalEl.addEventListener('shown.bs.modal', () => { _sessionModalMoving = false; });
        sessionModalEl.addEventListener('hidden.bs.modal', () => { _sessionModalMoving = false; });

        // Cell count and subset badge in the stats bar; its dialog reloads
        // the open view on the chosen cells
        SubsetControl.init({ onApply: _changeSubset, keptSize: _keptSubsetSize, keptIntent: _keptIntent, growthSkip: () => _growthSkip });
        // the size is kept per user: name the user, then say it in the badge
        _recentsUser().then(() => { if (DataManager.getCurrentDataset()) SubsetControl.update(); }).catch(() => {});
        registerStatusActions({ available: _statusActionAvailable, run: _runStatusAction });
        // the 3D toggle of a 2D plot above the line a 3D plot is drawn only on request: the click asks (listeners.js)
        
        // Setup keyboard shortcuts
        _initKeyboardShortcuts();
        
        // The dataset button opens the browser (Cmd/Ctrl+O does too: _initKeyboardShortcuts)
        if (window.annzarroEarlyOpen) window.annzarroEarlyOpen.detach();   // the real handlers take over (js/early-open.js)
        _datasetButton = mountDatasetButton({
            button: document.getElementById('dataset-button'),
            onOpen: () => _showChangeDataset({ browse: true }),
            shortcut: _isMac() ? '\u2318O' : 'Ctrl+O',
            back: document.getElementById('dataset-back'),
            onBack: _goBack
        });
        _datasetButton.update(DatasetState.get());
        _datasetInfo = mountDatasetInfo({ url: Config.API.DATASET_ABOUT, state: () => DatasetState.get() });
        _datasetInfo.update(DatasetState.get());
        DatasetState.onSwitch(_offerBack);
        _focusInputsFollow(DatasetState.get());
        // the desktop app's Open Dataset... menu item; a plain folder it was handed is shown as a place
        // (preventDefault: the app then does not say "not a zarr store")
        document.addEventListener('annzarro:open-dataset-browser', (e) => {
            const folder = e.detail && e.detail.path;
            if (folder) e.preventDefault();
            _showChangeDataset({ browse: true, startFolder: folder || null });
        });

        // Setup dataset refresh button
        const refreshDatasetBtn = document.getElementById('refresh-dataset');
        if (refreshDatasetBtn) {
            refreshDatasetBtn.addEventListener('click', async () => {

                // The dataset that is open (the picker only shows it, and
                // is empty while the list is read again), and one refresh at
                // a time: a second click used to read the list again over the
                // first and leave the picker on the first dataset
                if (_refreshingDataset) return;
                const datasetPath = _lastLoadedDatasetPath || DataManager.getCurrentDataset() || DatasetState.get().path;
                
                // Reset backend cache for the current dataset (if one is selected)
                if (!datasetPath) {
                    console.warn('No dataset selected for refresh');
                    return;
                }
                _refreshingDataset = true;
                try {
                _lastLoadedDatasetPath = null; // Reset last loaded dataset path to avoid duplicate loading

                document.getElementById('cell-count').textContent = 'Loading.';
                document.getElementById('gene-count').textContent = 'Loading.';

                // Clear frontend cache for datasets listing
                DataManager.clearCache(Config.API.DATASETS);
                
                document.getElementById('cell-count').textContent = 'Loading..';
                document.getElementById('gene-count').textContent = 'Loading..';

                // Every user: the server checks the store against the disk
                // and, if it changed, serves the change from every worker.
                const refreshed = await DataManager.revalidateDataset(datasetPath, {
                    // a large dataset's Refresh waits for its interval: say when it runs
                    onScheduled: (answer) => _showNotification('Refresh scheduled', answer.message, 'info')
                });
                // Clearing the server's whole cache for the dataset as well is
                // for an admin of a hosted server (and the desktop); a refusal
                // (403 admin_only) is expected, not an error.
                if (_refreshPlan.resetServerCache) {
                    try {
                        await DataManager.resetBackendCache(datasetPath);
                    } catch (e) {
                        console.warn('Server cache not cleared:', e && e.message);
                    }
                }
                // A store too large to check within the budget: the server cannot say
                // what changed but read it all again; say that (once per press, not per poll)
                const partial = partialRefreshNotice(refreshed);
                if (partial) _showNotification(partial.title, partial.message, 'info');
                // a layer whose kept gene statistics moved on disk is named, found or not by the walk's `changed`
                const stale = staleLayersNotice(refreshed);
                if (stale) _showNotification(stale.title, stale.message, 'info');
                
                // Reload available datasets
                await _loadDatasets();
                
                // Then refresh current dataset if one is selected
                if (datasetPath) {
                    // Clear the DataManager's frontend cache for this dataset
                    DataManager.refreshCacheForDataset(datasetPath);
                    await DatasetState.open(datasetPath, { source: 'refresh' });
                }
                } finally {
                    _refreshingDataset = false;
                }
            });
        }
        
        // Setup session management buttons
        const saveSessionBtn = document.getElementById('btn-save-session');
        if (saveSessionBtn) {
            saveSessionBtn.addEventListener('click', _showSaveSessionModal);
        }
        
        const loadSessionBtn = document.getElementById('btn-load-session');
        if (loadSessionBtn) {
            loadSessionBtn.addEventListener('click', _showLoadSessionModal);
        }

        const closeAllBtn = document.getElementById('btn-close-all');
        if (closeAllBtn) closeAllBtn.addEventListener('click', _closeAllPanels);

        const shareLinkBtn = document.getElementById('btn-share-link');
        if (shareLinkBtn) {
            shareLinkBtn.addEventListener('click', _shareCurrentView);
        }
        const openLinkBtn = document.getElementById('btn-open-link');
        if (openLinkBtn) openLinkBtn.addEventListener('click', () => _showOpenLink());
        const pasteLinkBtn = document.getElementById('paste-link-btn');
        if (pasteLinkBtn) pasteLinkBtn.addEventListener('click', () => { if (_sessionModal) _hideSessionModal(); _showOpenLink(); });
        // The share field selects its whole link on focus, ready to copy, but
        // keeps the START in view (host and dataset_path), not the tail of a
        // 1,300-character #view= payload.
        const shareLinkField = document.getElementById('share-link-field');
        if (shareLinkField) {
            shareLinkField.addEventListener('focus', () => _selectShowingStart(shareLinkField));
            shareLinkField.addEventListener('mouseup', (e) => e.preventDefault());
        }
        const shareLinkClose = document.getElementById('share-link-close');
        if (shareLinkClose) {
            shareLinkClose.addEventListener('click', () => {
                document.getElementById('share-link-fallback').hidden = true;
            });
        }

        const noteClose = document.getElementById('share-link-note-close');
        if (noteClose) noteClose.addEventListener('click', () => { document.getElementById('share-link-note').hidden = true; });

        // Gene and cell pickers: typeaheads that ask the server for matches
        // (see utils/name-picker.js), plus history navigation
        const focusedGeneInput = document.getElementById('focused-gene');
        if (focusedGeneInput) {
            _pickers.genes = mountNamePicker({
                input: focusedGeneInput, noun: 'gene', search: _nameSearch('genes'), indexState: _nameIndexState('genes'),
                onPick: name => DataManager.setFocusedGene(name)
            });
        }
        
        // Gene history buttons
        const geneHistoryBack = document.getElementById('gene-history-back');
        const geneHistoryForward = document.getElementById('gene-history-forward');
        
        if (geneHistoryBack) {
            geneHistoryBack.addEventListener('click', () => {
                DataManager.navigateGeneHistoryBack();
            });
        }
        
        if (geneHistoryForward) {
            geneHistoryForward.addEventListener('click', () => {
                DataManager.navigateGeneHistoryForward();
            });
        }
        
        // Listen for focused gene change events to update history UI
        document.addEventListener('focusedGeneChanged', (e) => {
            if (geneHistoryBack) {
                geneHistoryBack.disabled = !e.detail.canGoBack;
            }
            if (geneHistoryForward) {
                geneHistoryForward.disabled = !e.detail.canGoForward;
            }
            
            // Show the focused gene, whatever changed it (plot click, history, link)
            if (_pickers.genes) _pickers.genes.setValue(e.detail.gene);
        });
        
        const focusedCellInput = document.getElementById('focused-cell');
        if (focusedCellInput) {
            _pickers.cells = mountNamePicker({
                input: focusedCellInput, noun: 'cell', search: _nameSearch('cells'), indexState: _nameIndexState('cells'),
                onPick: (name, match) => {
                    // the search said where the cell is: no second lookup
                    if (match) DataManager.rememberCell(name, match);
                    DataManager.setFocusedCell(name);
                }
            });
        }
        
        // Cell history buttons
        const cellHistoryBack = document.getElementById('cell-history-back');
        const cellHistoryForward = document.getElementById('cell-history-forward');
        
        if (cellHistoryBack) {
            cellHistoryBack.addEventListener('click', () => {
                DataManager.navigateCellHistoryBack();
            });
        }
        
        if (cellHistoryForward) {
            cellHistoryForward.addEventListener('click', () => {
                DataManager.navigateCellHistoryForward();
            });
        }
        
        // Listen for focused cell change events to update history UI
        document.addEventListener('focusedCellChanged', (e) => {
            if (cellHistoryBack) {
                cellHistoryBack.disabled = !e.detail.canGoBack;
            }
            if (cellHistoryForward) {
                cellHistoryForward.disabled = !e.detail.canGoForward;
            }
            
            // Show the focused cell, whatever changed it (plot click, history, link)
            if (_pickers.cells) _pickers.cells.setValue(e.detail.cell);
            _updateFocusBadge();
        });
        document.addEventListener('datasetChanged', () => _updateFocusBadge());
        // Once a cell is located, its labels say whether the subset shows it
        document.addEventListener('cellLocated', (e) => {
            _relabelCell(e.detail);
            if (e.detail.name === DataManager.getFocusedCell()) _updateFocusBadge();
        });
        
        // No asynchronous sorting events
        
        
        // Setup session modal buttons
        const confirmSessionBtn = document.getElementById('btn-confirm-session');
        if (confirmSessionBtn) {
            confirmSessionBtn.addEventListener('click', _handleSessionModalConfirm);
            const downloadSessionBtn = document.getElementById('btn-download-session');
            if (downloadSessionBtn) downloadSessionBtn.addEventListener('click', _handleSessionDownload);
        }
    }
    
    /**
     * Load available datasets
     * @private
     */
    let _refreshingDataset = false;
    let _datasetsLoading = null;

    /**
     * Read the server's dataset list (the labels of stores derive from it). One read at a time.
     */
    function _loadDatasets() {
        if (!_datasetsLoading) {
            _datasetsLoading = _fillDatasetListing().finally(() => { _datasetsLoading = null; });
        }
        return _datasetsLoading;
    }

    // "Recently opened" lists what the USER opened (dropdown, picker, typed path). A default opened
    // on load, a restored view or a link records nothing, so a first visit leaves storage empty.
    let _userChoice = null;
    const _USER_CHOICE_MS = 60000;

    function _markUserChoice(path) {
        _userChoice = { path, at: Date.now() };
    }

    function _recordRecentIfChosen(datasetPath) {
        if (!_userChoice || Date.now() - _userChoice.at > _USER_CHOICE_MS) return;
        if (_userChoice.path !== datasetPath) return;
        _userChoice = null;
        const label = _labelOf(datasetPath);
        _recentsUser().then(user => {
            try { recordRecent(convenienceStorage(Config.SERVER_CONFIG, window), window.location.origin, user, { path: datasetPath, label }); } catch { /* storage blocked */ }
        });
    }

    /** How the interface names a dataset: its path relative to the data directory, a URL as it is. @private */
    function _labelOf(path) {
        return datasetLabel(path, _listedDatasets, knownStore(path));
    }

    /** The user the recents are kept for (utils/dataset-recents.js): from auth/me, `local` with login off. @private */
    let _recentsUserKey = null;
    async function _recentsUser() {
        if (_recentsUserKey) return _recentsUserKey;
        const me = await _authMe();
        return me ? (_recentsUserKey = userKey(me)) : 'local';
    }

    /** The stored recents (newest first, at most RECENT_LIMIT) of the user `_recentsUser` named. @private */
    function _storedRecents() {
        try { return loadRecents(convenienceStorage(Config.SERVER_CONFIG, window), window.location.origin, _recentsUserKey || 'local').slice(0, RECENT_LIMIT); } catch { return []; }
    }

    /**
     * What the server says of each recent (it may read it, it is no longer available, or it was not
     * checked): `[{path, ...answer}]`, newest first. Without an answer (offline) the path alone.
     * @private
     */
    async function _recentLookup() {
        await _recentsUser();
        const recents = _storedRecents();
        let results = [];
        try { results = await lookupPaths(Config.API.DATASET_LOOKUP, recents.map(r => r.path)); } catch { /* none answered */ }
        return recents.map((r, i) => ({ path: r.path, ...(results[i] || {}) }));
    }

    /**
     * The recents of this user as entries for a table: what the server says of each (a store in a
     * subfolder or a remote one shows too), one no longer available greyed where it was. The label
     * alone if the server cannot be asked.
     * @private
     */
    async function _recentEntries() {
        await _recentsUser();
        const recents = _storedRecents();
        let results = [];
        try { results = await lookupPaths(Config.API.DATASET_LOOKUP, recents.map(r => r.path)); } catch { /* shown by label */ }
        return recentEntries(recents, results).map((entry, i) => ({ ...entry, kind: 'store', openedAt: recents[i].openedAt }));
    }

    const _isMac = () => /Mac|iPod|iPhone|iPad/.test(navigator.platform);

    /** The keys the open panels use that are in the open dataset (utils/dataset-browser-model.js keysUsedByPanels). @private */
    async function _usedKeys() {
        const current = DataManager.getCurrentDataset();
        if (!current || !PanelManager.getActivePanels().length) return [];
        const structure = await DataManager.getDatasetStructure(current).catch(() => null);
        const layout = PanelManager.saveLayout();
        return keysUsedByPanels(layout && layout.panelConfigs, structure);
    }

    /** The dataset listings kept for the browser (utils/dataset-listing-cache.js), per server (origin and URL prefix) and user. @private */
    let _listings = null;
    function _listingCache() {
        if (!_listings) {
            let storage = null;
            try { storage = convenienceStorage(Config.SERVER_CONFIG, window); } catch { /* storage blocked */ }
            _listings = createListingCache({ storage, scope: window.location.origin + appRoot() });
        }
        return _listings;
    }

    /** What the dataset browser reads from the application (the contract is in utils/dataset-browser.js). @private */
    function _browserServices() {
        const origin = () => window.location.origin;
        const user = () => _recentsUserKey || 'local';
        return {
            urls: {
                folder: Config.API.DATASET_FOLDER, search: Config.API.DATASET_SEARCH, details: Config.API.DATASET_DETAILS, lookup: Config.API.DATASET_LOOKUP,
                textSearch: Config.API.DATASET_TEXT_SEARCH
            },
            /** Whether the policy lets this user search the descriptions (a server without a policy allows it; its own answer is the safety net). */
            textSearchAllowed: async () => {
                const r = await Policy.fresh(['datasets.text-search.enabled']).catch(() => ({ status: 'absent' }));
                return !(r.status === 'ok' && r.values && r.values['datasets.text-search.enabled'] === false);
            },
            get infoLoader() { return _datasetInfo ? _datasetInfo.loader : null; },      // mounted after the browser is made
            me: _authMe,
            stored: () => {
                try {
                    return { recents: loadRecents(convenienceStorage(Config.SERVER_CONFIG, window), origin(), user()), pins: loadPins(window.localStorage, origin(), user()) };
                } catch { return { recents: [], pins: [] }; }
            },
            get listings() { return _listingCache(); },      // made when the browser first opens: the site's storage setting is known by then
            lookup: (paths) => lookupPaths(Config.API.DATASET_LOOKUP, paths),
            togglePin: (item) => {
                try { return togglePin(window.localStorage, origin(), user(), item).pinned; } catch { return false; }
            },
            probe: (path) => probeStore(path),
            candidates: (saved) => _storeCandidates(saved, { withErrors: true }),
            currentPath: () => {
                const state = DatasetState.get();
                return state.status === 'open' || state.status === 'opening' ? state.path : null;
            },
            usedKeys: _usedKeys,
            label: _labelOf,
            // the desktop app's own dialog for a file or a folder; absent in the browser
            get nativeOpen() {
                return window.api && typeof window.api.openDatasetDialog === 'function' ? (which) => window.api.openDatasetDialog(which) : null;
            },
            // macOS has one dialog for a file or a folder; Windows and Linux cannot show one, so two buttons
            get nativeKinds() {
                return window.api && window.api.platform === 'darwin' ? [undefined] : ['h5ad', 'zarr'];
            },
            isDesktop: document.documentElement.hasAttribute('data-desktop'),
            get localMode() { return Config.SERVER_CONFIG.local_mode === true || Config.SERVER_CONFIG.single_user === true; },
            copy: async (text) => { if (!await copyText(text)) throw new Error('copy not allowed'); },
            shortcut: { open: _isMac() ? '\u2318O' : 'Ctrl+O', path: '/' }
        };
    }

    // The dataset listing the labels derive from (the path relative to the data directory of a store it lists)
    let _listedDatasets = [];

    /**
     * What opening a dataset runs (DatasetState.open): the user's own
     * choices are remembered for "Recently opened", and a view open without
     * data opens on the dataset chosen. Every other source loads it as it is.
     * @private
     */
    function _openDataset(datasetPath, { source = 'user' } = {}) {
        if (!datasetPath) return Promise.resolve();
        const seq = ++_switchSeq;
        if (_growthHandle) { _growthHandle.cancel(); _growthHandle = null; }      // a newer switch withdraws the question of the older
        // the user's own switch to another dataset: ask the server what it can apply of the filter kept, and the growth guard (utils/growth-guard.js)
        // whether the cells it would show are a lot more than the ones shown now, BEFORE anything is marked or loaded: a Cancel leaves everything as it was
        const toAnother = (isUserSource(source) || source === 'default') && datasetPath !== DataManager.getCurrentDataset()
            && !(datasetPath === _lastLoadedDatasetPath && !_isLoadingDataset);
        if (!toAnother || !_switchNeedsPlan()) return _openDatasetMarked(datasetPath, source, null);
        return _planSwitch(datasetPath).then((plan) => {
            if (seq !== _switchSeq) return undefined;      // a newer switch took over while this asked
            if (plan && plan.cancelled) return undefined;  // the user stayed: nothing was touched
            return _openDatasetMarked(datasetPath, source, plan).then((value) => {
                if (plan && plan.notice) _showNotification(plan.notice.title, plan.notice.message, plan.notice.type);
                return value;
            });
        });
    }

    /**
     * Whether a switch has anything to ask: a filter or balance kept (the pre-flight), or a kept size that could grow the cells past what the
     * server shows unasked (the guard). A size never chosen, or a number the server would show anyway, opens as it always did, synchronously.
     * @private
     */
    function _switchNeedsPlan() {
        const intent = _keptIntent();
        if (preflightSpec(intent, DataManager.getSubsetDefaults())) return true;
        const defaults = DataManager.getSubsetDefaults();
        const line = defaults && Number.isFinite(defaults.threshold) ? defaults.threshold : ASK_ABOVE_CELLS;
        return intent.size === 'all' || (Number.isInteger(intent.size) && intent.size > line);
    }

    /** The cells shown now: the subset's, else every cell of the open dataset; null when none is open. @private */
    function _cellsShownNow() {
        const subset = DataManager.getSubset();
        if (subset) return subset.n;
        const reply = DataManager.getSubsetReply();
        return reply ? reply.n_total : null;
    }

    const GROWTH_NAME_CHARS = 30;  // the longest dataset name the growth question writes (utils/dataset-label.js cuts the middle of a longer one)
    let _growthHandle = null;     // the question open now, to withdraw
    let _growthSkip = false;      // "Don't ask again in this session": the ratio trigger only; gone with a reload

    let _switchSeq = 0;

    /**
     * What a switch to `datasetPath` loads: `{request, notice}`, `{cancelled: true}` when the user stays, or null for the size-only path
     * without a question. The pre-flight (`GET /data/subset?carry=1`) gives the kept filter pruned to this dataset; the size-only path gives
     * the request of the size kept. Then the growth guard: when the cells to show are a lot more than the ones shown now, ask first (a
     * notice with the choices, never a modal), and the one-click subsample takes the filter along. @private
     */
    async function _planSwitch(datasetPath) {
        const intent = _keptIntent();
        const defaults = DataManager.getSubsetDefaults();
        const spec = preflightSpec(intent, defaults);
        const name = _labelOf(datasetPath);
        const large = _largePlotPoints();
        const before = _cellsShownNow();
        const pill = PanelManager.getActivePanels().length > 0;
        if (pill) showSubsetLoading(`Switching to ${name}…`, null);
        let request;                 // what the load asks for: 'auto', null (every cell) or a spec
        let after;                   // the cells it would show, null when unknown ('auto')
        let eligible;                // the cells that pass the kept filter there
        let notice = null;
        let losses = [];
        let nObs;
        try {
            let structure = null;
            try { structure = await DataManager.getDatasetStructure(datasetPath); } catch { /* the load fails the usual way */ }
            nObs = structure && Number.isFinite(structure.n_obs) ? structure.n_obs : null;
            let pre = null;
            if (spec) {
                try {
                    const reply = await DataManager.previewSubset(datasetPath, spec, { carry: true });
                    const got = requestFromPreflight(reply, { maxCells: maxSubsetCells(reply && reply.n_eligible ? reply.n_eligible : (reply && reply.n_total) || 0, large) });
                    if (got) {
                        const ctx = noticeContext(reply, intent, name);
                        pre = { request: got.request, after: got.request === 'auto' ? null : reply.n, eligible: reply.n_eligible, total: reply.n_total,
                            notice: carryNotice(reply.carry, ctx), losses: lossSentences(reply.carry, ctx), where: reply.subset && reply.subset.where, balance: reply.subset && reply.subset.balance };
                    }
                } catch (error) {
                    if (error && error.name === 'AbortError') return { cancelled: true };
                    _showNotification('Filter not checked', `${error.message || error}. Showing the default for this dataset.`, 'warning');
                }
            }
            if (pre) {
                ({ request, after, eligible, notice, losses } = pre);
                nObs = pre.total ?? nObs;
            } else if (intent.size !== undefined && nObs !== null) {
                const seed = defaults && Number.isInteger(defaults.seed) ? defaults.seed : 0;
                request = carriedRequest(intent.size, nObs, { seed, maxCells: maxSubsetCells(nObs, large) });
                after = request === 'auto' ? null : (request === null ? nObs : Math.min(request.n, nObs));
                eligible = nObs;
            } else {
                return pre ? { request: pre.request, notice } : null;
            }
            // the growth guard
            if (before !== null && after !== null) {
                const memory = _memoryOf(after, large);
                const verdict = growthVerdict({ before, after, defaults, largeThreshold: large, memory, skip: _growthSkip });
                if (verdict.ask) {
                    const subsample = subsampleSize({ eligible: eligible ?? after, after, before, kept: intent.size, defaults, largeThreshold: large,
                        maxCells: maxSubsetCells(eligible ?? after, large) });
                    const choice = await _askGrowth({ name, before, after, total: eligible ?? nObs, large, losses, memory, nObs, subsample });
                    if (choice === null) return { cancelled: true };
                    if (choice.pick === 'subsample') {
                        const seed = defaults && Number.isInteger(defaults.seed) ? defaults.seed : 0;
                        const sample = { n: choice.size, seed };
                        if (pre && pre.where && pre.where.length) sample.where = pre.where;
                        if (pre && pre.balance) sample.balance = pre.balance;
                        // the kept size becomes the subsample: later datasets open on it and the guard has nothing to ask
                        try { saveSubsetIntent(window.sessionStorage, window.location.origin, _recentsUserKey || 'local', { ...intent, size: choice.size }); } catch { /* storage blocked */ }
                        return { request: sample, notice: null };
                    }
                    if (choice.skipRatio) _growthSkip = true;
                    return { request, notice: null };     // the question said what the filter lost
                }
            }
            return { request, notice };
        } finally {
            if (pill) hideSubsetLoading();
        }
    }

    /** The memory guard's reading for `after` cells, for the guard: `{verdict, why, refusal}`. @private */
    function _memoryOf(after, large, view = null) {
        try {
            // the link's own Cell Plots are not open yet, and are what the load will cost: they are priced as plots that draw at `after` cells
            const coming = linkPanels(view).filter(p => p.type === 'cell-plot' && !p.config._closed)
                .map(p => ({ id: `link:${p.id}`, kind: 'cell-plot', n: 0, large: false, colour: colourKind(p.config, null), threeD: !!p.config.z }));
            const r = subsetCheck(after, large, undefined, coming);
            return { verdict: r.verdict, why: r.why, refusal: r.verdict === 'block' ? refusalText(r, 'Load the subsample instead.') : undefined };
        } catch {
            return { verdict: 'ok' };
        }
    }

    /**
     * The growth question of a switch: `{pick: 'all'|'subsample', size?, skipRatio}`, or null (Stay, or the question closed). @private
     */
    async function _askGrowth({ name, before, after, total, large, losses, memory, nObs, subsample }) {
        const oldPath = _labelOf(DataManager.getCurrentDataset() || '');
        // a path can be long: the question names a dataset by its file name, cut in the middle, and the button's tooltip has the whole path
        const shortOf = (label) => truncateDatasetLabel(basename(label), GROWTH_NAME_CHARS, (text) => text.length);
        const oldName = oldPath ? shortOf(oldPath) : 'this dataset';
        const words = growthWords({ after, total, subsample, oldName });
        const estimate = estimateLoad(after, { nTotal: nObs || after, threshold: large });
        const message = growthLines({ name: shortOf(name), before, after, total, largeThreshold: large, losses, estimate, memory, threeD: threeDGrowth(),
            tryAutosave: Config.AUTOSAVE.ENABLED !== false }).join(' ');
        const lead = primaryChoice({ after, largeThreshold: large, memory, subsample });
        const actions = [
            // a memory block no longer disables Load all: it is a try, never primary and never the focused button (amendment 1, 3.3)
            { key: 'all', label: words.loadAll, primary: lead === 'all' && !loadAllTries(memory) },
            ...(subsample ? [{ key: 'subsample', label: words.loadSubsample, primary: lead === 'subsample', title: words.subsampleTitle }] : []),
            { key: 'stay', label: words.stay, title: oldPath || undefined }
        ];
        const handle = { cancel: null, checked: false };
        _growthHandle = handle;
        const key = await _askNotification(words.title, message, actions, { type: 'warning', handle, checkbox: { id: 'growth-skip', label: words.tick },
            ...(loadAllTries(memory) ? { focus: (subsample ? 'subsample' : 'stay') } : {}) });
        if (_growthHandle === handle) _growthHandle = null;
        endLoadGrant();
        if (key === 'all') { if (loadAllTries(memory)) grantLoad(after); return { pick: 'all', skipRatio: !!handle.checked }; }
        if (key === 'subsample') return { pick: 'subsample', size: subsample };
        return null;
    }

    /** _openDataset, with the markers and the load (the pre-flight, if any, is `carried`). @private */
    function _openDatasetMarked(datasetPath, source, carried) {
        const chosen = isUserSource(source);
        if (chosen) { _markUserChoice(datasetPath); _viewEpoch++; }
        // a view open without data opens on the chosen dataset
        if (chosen && _noDataView) {
            return _applyView({ datasetPath, view: _noDataView.view }, { exact: true })
                .then(() => PanelManager.ensureWelcomeFallback());
        }
        // a switch under open panels redraws them all: the restore marker stands until they are drawn
        if (PanelManager.getActivePanels().length) {
            SessionManager.beginRestore('switch');
            // The open panels stay usable, dimmed, with a pill saying what comes; clicking in them is fine
            // (the switch is superseded cleanly, not blocked). The panels' own overlays take over as they redraw.
            const name = _labelOf(datasetPath);
            const progress = LoadProgress.begin({ kind: 'switch', name });
            showSubsetLoading(`Switching to ${name}…`, null);
            const end = () => {
                SessionManager.endRestore();
                if (LoadProgress.isCurrent(progress)) hideSubsetLoading();
                LoadProgress.end(progress);
            };
            return _openDatasetNow(datasetPath, chosen, source, carried)
                .then(value => { end(); return value; }, (error) => { end(); throw error; });
        }
        return _openDatasetNow(datasetPath, chosen, source, carried);
    }

    /** _openDataset, past the restore marker. @private */
    function _openDatasetNow(datasetPath, chosen, source, carried = null) {
        // the user's own switch, and the app's own startup open (nothing asked
        // for: no link, no autosave), open on the subset size they chose last
        // (utils/subset-carry.js); a link, a panel set or a restored session
        // asked for its own subset already
        if ((chosen || source === 'default') && !(datasetPath === _lastLoadedDatasetPath && !_isLoadingDataset)) {
            if (carried) DataManager.setSubsetRequest(carried.request);
            else _requestKeptSize();
        }
        // a Refresh re-reads the dataset that is open: the panels keep their views (refresh: true)
        return _loadDataset(datasetPath, false, { refresh: source === 'refresh' && datasetPath === DataManager.getCurrentDataset() });
    }

    /** The next dataset load asks for the kept subset size (if one is kept). @private */
    function _requestKeptSize() {
        const size = _keptSubsetSize();
        const defaults = DataManager.getSubsetDefaults();
        const seed = defaults && Number.isInteger(defaults.seed) ? defaults.seed : 0;
        if (size !== undefined) {
            DataManager.setSubsetRequest(nTotal => carriedRequest(size, nTotal,
                { seed, maxCells: maxSubsetCells(nTotal, _largePlotPoints()) }));
        }
    }

    /** What the user chose of the subset last in this tab, `{size, where, balance}` (utils/subset-carry.js), kept per user. @private */
    function _keptIntent() {
        try { return loadSubsetIntent(window.sessionStorage, window.location.origin, _recentsUserKey || 'local'); } catch { return {}; }
    }

    /** The subset size the user chose last in this tab. @private */
    function _keptSubsetSize() {
        return _keptIntent().size;
    }

    /**
     * Keep what the subset the user applied by hand on a dataset of `nTotal` cells chose. The filter and balance are rewritten only when they
     * differ from `effective`, the subset in effect before the Apply, so a size change on a dataset that applied a pruned filter keeps the
     * whole filter the user chose. @private
     */
    function _keepSubsetSize(spec, nTotal, effective = null) {
        const intent = intentAfterChoice({ intent: _keptIntent(), spec, nTotal, defaults: DataManager.getSubsetDefaults(), effective });
        try { saveSubsetIntent(window.sessionStorage, window.location.origin, _recentsUserKey || 'local', intent); } catch { /* storage blocked */ }
    }

    /** Points above which a Cell Plot uses large-plot mode (as the subset dialog reads it). @private */
    function _largePlotPoints() {
        const v = Config.DEFAULTS && Config.DEFAULTS.LARGE_PLOT_POINTS;
        return typeof v === 'number' && v >= 0 ? v : DEFAULT_LARGE_PLOT_POINTS;
    }

    /** Read the dataset listing the labels derive from (one read at a time: a second call joins it). */
    async function _fillDatasetListing() {
        try {
            _listedDatasets = (await DataManager.loadDatasets()) || [];
        } catch (err) {
            console.error('Error loading datasets:', err);
        }
    }

    /**
     * Load a specific dataset
     * @param {string} datasetPath - Path to the dataset
     * @param {boolean} [silent=false] - If true, don't notify panels (prevents UI reset)
     * @private
     */
    // Track last dataset path to avoid duplicate loading
    let _lastLoadedDatasetPath = null;
    let _isLoadingDataset = false;
    let _panelLoadsEnded = false;   // the loads of the panels were ended for a dataset that then did not open
    let _currentLoadingAbortController = null;
    let _datasetLoadDone = null;   // settles when the dataset load running now ends
    
    async function _loadDataset(datasetPath, silent = false, { refresh = false } = {}) {
        // This call's controller and its end. A load that a newer one aborted
        // must not reset the flag and the controller of the newer one (the
        // abort ends this call while the newer is running).
        let mine = null;
        let finish = null;
        const release = () => {
            if (mine && _currentLoadingAbortController === mine) {
                _isLoadingDataset = false;
                _currentLoadingAbortController = null;
            }
            if (finish) finish();
        };
        try {
            // Skip loading if it's the same as the last loaded (not just loading)
            if (datasetPath === _lastLoadedDatasetPath && !_isLoadingDataset) {
                console.log(`Skipping duplicate dataset load: ${datasetPath}`);
                return;
            }
            
            // If we're already loading something, abort it
            if (_isLoadingDataset && _currentLoadingAbortController) {
                console.log(`Aborting current dataset load to start new one: ${datasetPath}`);
                _currentLoadingAbortController.abort();
                _currentLoadingAbortController = null;
            }
            
            // Create a new abort controller for this loading operation
            mine = _currentLoadingAbortController = new AbortController();
            const signal = mine.signal;
            _panelLoadsEnded = false;
            // a subset change made meanwhile waits for this (see _changeSubset)
            _datasetLoadDone = new Promise(resolve => { finish = resolve; });
            
            // Set loading flag
            _isLoadingDataset = true;
            _lastLoadedDatasetPath = datasetPath;
            // The state (and so the picker) names the dataset that is loading. The picker
            // listed the first dataset until the load was done, and a Refresh made then
            // opened that one instead.
            DatasetState.set({ path: datasetPath, label: _labelOf(datasetPath), status: 'opening' });
            console.log(`Loading dataset: ${datasetPath}${silent ? ' (silent mode)' : ''}`);
            
            // Show loading indicators
            document.getElementById('cell-count').textContent = 'Loading...';
            document.getElementById('gene-count').textContent = 'Loading...';
            
            // Check for abort before proceeding with each major step
            if (signal.aborted) {
                console.log(`Dataset load aborted before loading: ${datasetPath}`);
                return;
            }
            
            // Load dataset
            const datasetStructure = await DataManager.setCurrentDataset(datasetPath, silent, signal);
            
            if (signal.aborted) {
                console.log(`Dataset load aborted after loading structure: ${datasetPath}`);
                return;
            }
            
            // Update dataset info: cells shown of the dataset's cells, and the subset
            SubsetControl.update();
            _recordRecentIfChosen(datasetPath);
            document.getElementById('gene-count').textContent = datasetStructure.n_vars || 0;
            // A refresh found the store's consolidated metadata out of date:
            // it is read without it now, and the fix is the user's to run
            // dense obsp/varp chunked so that one row read is more than the server allows
            // (the two can come together: one toast, so the second does not replace the first)
            const storeNotice = joinNotices([
                datasetStructure.consolidated_metadata && datasetStructure.consolidated_metadata.stale
                    ? { title: 'Consolidated metadata out of date', message: datasetStructure.consolidated_metadata.message } : null,
                datasetStructure.pairwise_chunking
                    ? { title: 'Pairwise matrices read in part', message: datasetStructure.pairwise_chunking.message } : null
            ]);
            if (storeNotice) _showNotification(storeNotice.title, storeNotice.message, 'warning');
            
            if (signal.aborted) {
                console.log(`Dataset load aborted before populating selectors: ${datasetPath}`);
                return;
            }
            
            // Keep or reset the focused gene and cell for this dataset (two
            // small server lookups; the pickers never hold the name lists)
            await Promise.all([_resolveFocusForDataset('genes'), _resolveFocusForDataset('cells')]);
            
            if (signal.aborted) {
                console.log(`Dataset load aborted after resolving focus: ${datasetPath}`);
                return;
            }
            
            // "Don't ask again for this panel" is for this dataset (a Refresh keeps it)
            if (!refresh) askPolicy.clearAll();

            // Only notify panels if not in silent mode
            if (!silent) {
                // Notify panels of dataset change - this can cause UI resets
                // Use await to ensure panels are updated (or update is aborted) before completing
                // A Refresh re-reads the disk: the groups and the statistics of a group held for the page (a z-score mean of a
                // group above all) are of the old files, and are asked for again by the panels notified below
                if (refresh) forgetGroupResults();
                await PanelManager.notifyPanels('datasetChanged', { dataset: datasetPath, refresh });
            }
            
            DatasetState.set({ path: datasetPath, label: _labelOf(datasetPath), status: 'open' });

            // Update last loaded dataset path and reset loading flag
            release();

            _schedulePrefetch();

            // Ask the store's metadata tier for saved views, after the first
            // draw has had its turn (this does not start the name hash: the
            // server hashes the names when a view is saved or compared)
            setTimeout(() => {
                if (DataManager.getCurrentDataset() === datasetPath) prewarmStore(datasetPath);
            }, 5000);
        } catch (error) {
            // Check if this is an abort error 
            if (error && error.name === 'AbortError') {
                // Only log in debug mode to avoid console spam
                if (Config.DEBUG_MODE) {
                    console.debug(`Dataset load was aborted: ${datasetPath}`);
                }
            } else {
                console.error('Error loading dataset:', error);

                // Revert _lastLoadedDatasetPath so the same dataset can be retried
                _lastLoadedDatasetPath = DataManager.getCurrentDataset() || null;

                // Strip a leading exception class name ("ValueError: ...") so the
                // notification reads as a message rather than a traceback fragment.
                const rawMsg = error.message || 'Unknown error';
                const userMsg = rawMsg.replace(/^[A-Za-z]+Error:\s*/i, '') || rawMsg;

                // The state goes back to the dataset that is open (the picker drops the refused path)
                const stayed = DataManager.getCurrentDataset();
                if (stayed) {
                    DatasetState.set({ path: stayed, label: _labelOf(stayed), status: 'open', failed: { path: datasetPath, message: userMsg } });
                } else if (_noDataView) {
                    DatasetState.set({ path: _noDataView.missing, label: _noDataView.missing, status: 'nodata', error: userMsg });
                } else {
                    DatasetState.set({ status: 'none', error: userMsg });
                }

                // Get the current dataset information to determine how to handle the error
                const currentDataset = DataManager.getCurrentDataset();

                if (currentDataset) {
                    // We have a current dataset loaded, so show a non-blocking notification
                    _showNotification(
                        'Dataset not opened',
                        `${datasetPath}\n${userMsg}\n${_labelOf(currentDataset)} is still open.`,
                        'error'
                    );

                    // The loads of the panels were ended when this dataset's structure came in; the dataset they belong to is
                    // still the open one, so they draw again (with the settings they have now)
                    if (_panelLoadsEnded) {
                        _panelLoadsEnded = false;
                        PanelManager.notifyPanels('datasetChanged', { dataset: currentDataset, refresh: true }).catch(() => {});
                    }

                    // Update UI elements to reflect we're still on the previous dataset
                    const cells = DataManager.getCells() || [];
                    const genes = DataManager.getGenes() || [];

                    document.getElementById('cell-count').textContent =
                        countNoun(cells.length, 'cells');
                    SubsetControl.update();
                    document.getElementById('gene-count').textContent =
                        countNoun(genes.length, 'genes');
                } else {
                    // No current dataset, so show an error notification
                    _showNotification('Dataset not opened', userMsg, 'error');

                    // Reset UI elements
                    document.getElementById('cell-count').textContent = 'No dataset loaded';
                    document.getElementById('gene-count').textContent = 'No dataset loaded';
                }
            }
            
        } finally {
            // The flag and controller of this call only (not of a newer load)
            release();
        }
    }
    
    /**
     * Header focus pickers (typeaheads over /data/names), created in _initUI.
     * @private
     */
    const _pickers = { cells: null, genes: null };

    /** The search function a picker calls: server-side, at most 100 names. */
    function _nameSearch(entity) {
        return async (query, { regex, signal }) => {
            const datasetPath = DataManager.getCurrentDataset();
            if (!datasetPath) return { matches: [], truncated: false };
            const opts = {
                datasetPath, entity, query, signal, limit: 100,
                mode: regex ? 'regex' : 'substring',
                subset: DataManager.getSubsetParam()
            };
            const shown = fetchNameMatches(Config.API.NAMES, opts); shown.catch(() => {});   // an abort may leave first
            if (entity !== 'cells' || !opts.subset || !DataManager.hasSubsetFeature('names_scope')) return shown;
            // A dataset too large for a name index is searched by scanning
            // it: not on every keystroke (the cells shown are searched)
            if (await datasetNamesScanned(Config.API.NAMES, { datasetPath, subset: opts.subset, signal })) return shown;
            // Under a subset every cell of the dataset can be focused: the
            // shown cells' matches come first, and the others, tagged "not
            // shown", follow from a dataset-wide search (slower the first
            // time, while the server builds that name index)
            const all = fetchNameMatches(Config.API.NAMES, { ...opts, scope: 'dataset' });
            all.catch(() => {});
            return shown.then(first => ({
                ...first, more: all.then(rest => mergeScopedMatches(first, rest, opts.limit))
            }));
        };
    }

    /**
     * Whether the search a picker waits for is waiting for its name index:
     * the dataset-wide one for the cells a subset does not show ('more'),
     * else the one asked.
     * @private
     */
    function _nameIndexState(entity) {
        return (pending) => {
            const datasetPath = DataManager.getCurrentDataset();
            if (!datasetPath) return Promise.resolve(null);
            const subset = DataManager.getSubsetParam();
            return fetchNameIndexState(Config.API.NAMES, { datasetPath, entity, subset,
                scope: pending === 'more' ? 'dataset' : 'subset' });
        };
    }

    // The last focused cell a notice said was outside the subset, so a view
    // restore does not say it a second time.
    let _focusOutsideSubsetNoticed = null;

    let _badgeSeq = 0;

    /**
     * The header badge beside the focused cell: "not shown", or "not in
     * part 3 of 7" when the subset has parts, while the subset does not show
     * the focused cell; hidden otherwise.
     * @private
     */
    async function _updateFocusBadge() {
        const badge = document.getElementById('focused-cell-outside');
        if (!badge) return;
        const seq = ++_badgeSeq;
        const name = DataManager.getFocusedCell();
        const cell = name ? await DataManager.locateCell(name).catch(() => null) : null;
        if (seq !== _badgeSeq) return;
        const outside = !!(cell && !cell.shown && cell.row !== null);
        badge.hidden = !outside;
        if (!outside) return;
        const subset = DataManager.getSubset();
        badge.textContent = subset && subset.parts > 1
            ? `not in part ${(subset.part + 1).toLocaleString('en-US')} of ${subset.parts.toLocaleString('en-US')}`
            : 'not shown';
        badge.title = `${name} is focused but not among the shown cells`;
    }

    /**
     * Add or drop "(not shown)" on the axis menu options that name a cell,
     * once it is located (they are drawn before that is known).
     * @private
     */
    function _relabelCell(cell) {
        if (!cell || !cell.name) return;
        const outside = !cell.shown && cell.row !== null;
        const labels = [`Focused cell ${cell.name}`, `Locked cell ${cell.name}`];
        for (const option of document.querySelectorAll('select.axis-column-select option')) {
            const base = option.text.endsWith(NOT_SHOWN) ? option.text.slice(0, -NOT_SHOWN.length) : option.text;
            if (labels.includes(base)) option.text = outside ? `${base}${NOT_SHOWN}` : base;
        }
    }

    /**
     * The focused cell is kept although the subset does not show it. No
     * toast: the badge beside the focus control says so (_updateFocusBadge),
     * and the plots mark where it lies.
     */
    function _noticeFocusOutside(name) {
        _focusOutsideSubsetNoticed = name;
    }

    /**
     * After a dataset loads, keep the focused cell/gene if the new dataset has
     * it, otherwise focus its first name. Asks the server for one exact match
     * (and, if needed, the first name) instead of scanning a downloaded list.
     * @param {'cells'|'genes'} entity
     * @private
     */
    async function _resolveFocusForDataset(entity) {
        const picker = _pickers[entity];
        if (picker) picker.reset();
        const getFocused = entity === 'cells' ? DataManager.getFocusedCell : DataManager.getFocusedGene;
        const setFocused = entity === 'cells' ? DataManager.setFocusedCell : DataManager.setFocusedGene;
        const datasetPath = DataManager.getCurrentDataset();
        if (!datasetPath) return;
        const subset = DataManager.getSubsetParam();
        try {
            const current = getFocused();
            if (current && entity === 'cells') {
                // A cell the subset does not show stays focused while the
                // dataset has it (a part step, a filter): its rows are read
                // by dataset row
                const cell = await DataManager.locateCell(current);
                if (cell && (cell.shown || cell.row !== null)) {
                    if (picker) picker.setValue(current);
                    if (!cell.shown) _noticeFocusOutside(current);
                    return;
                }
                if (cell && cell.unreadable) {
                    // An older server: say why the focus moves
                    _focusOutsideSubsetNoticed = current;
                    const said = focusOutsideSubsetNotice(current);
                    _showNotification(said.title, said.message, 'warning');
                }
            } else if (current) {
                const hit = await fetchNameMatches(Config.API.NAMES, {
                    datasetPath, entity, query: current, mode: 'exact', limit: 1, subset });
                if (hit.matches.length && hit.matches[0].name === current) {
                    if (picker) picker.setValue(current);
                    return;
                }
            }
            // The first name is in the list the dataset load already
            // downloaded. Asking the server for it (query '') makes it build
            // its name index first: 56 s for 95.6M cells.
            const names = entity === 'cells' ? DataManager.getCells() : DataManager.getGenes();
            let name;
            if (names && names.length) {
                // names[0], or asked for when the names stay on the server
                name = entity === 'cells' ? await DataManager.cellNameAt(0) : names[0];
            } else {
                const first = await fetchNameMatches(Config.API.NAMES, {
                    datasetPath, entity, query: '', limit: 1, subset });
                name = first.matches.length ? first.matches[0].name : null;
            }
            if (name && name !== current) setFocused(name);
            if (picker) picker.setValue(name);
        } catch (error) {
            console.error(`Error resolving the focused ${entity === 'cells' ? 'cell' : 'gene'}:`, error);
        }
    }
    /**
     * Show save session modal
     * @private
     */
    async function _showSaveSessionModal() {
        // Set up modal for save mode
        document.getElementById('session-modal-title').textContent = 'Save Panel Set';
        document.getElementById('save-session-container').style.display = 'block';
        document.getElementById('session-list-container').style.display = 'none';
        document.getElementById('file-upload-section').style.display = 'none';
        document.getElementById('toggle-upload-btn').style.display = 'none';
        document.getElementById('paste-link-btn').style.display = 'none';
        document.getElementById('btn-confirm-session').textContent = 'Save';
        document.getElementById('btn-confirm-session').style.display = '';
        document.getElementById('btn-download-session').style.display = '';
        document.getElementById('session-cancel-btn').textContent = 'Cancel';
        _setLoadHelp(false);
        
        // Set modal data attribute for type
        document.getElementById('session-modal').dataset.modalType = 'save';
        
        // Get existing sessions for suggestions
        const sessions = await SessionManager.listSessions();
        // Suggest only saved sets this user may overwrite (no autosave: the Load dialog lists those); offering someone else's
        // name would lead straight to a refusal.
        const sessionNames = overwriteTargets(sessions).map(s => s.name);
        
        // Get DOM elements
        const sessionNameInput = document.getElementById('session-name');
        const sessionSuggestions = document.getElementById('session-suggestions');
        
        // Clear previous input value and suggestions
        sessionNameInput.value = '';
        sessionSuggestions.innerHTML = '';
        delete sessionNameInput.dataset.overwrite;
        const saveNote = document.getElementById('session-save-note');
        if (saveNote) { saveNote.hidden = true; saveNote.textContent = ''; }
        
        // Function to update the suggestions based on input
        function updateSuggestions(query = '') {
            sessionSuggestions.innerHTML = '';
            const lowerQuery = query.toLowerCase();
            
            // Filter session names based on input
            const filteredNames = sessionNames.filter(name => 
                lowerQuery === '' || name.toLowerCase().includes(lowerQuery)
            );
            
            // Display filtered suggestions
            filteredNames.forEach(name => {
                const suggestionElement = document.createElement('span');
                suggestionElement.className = 'session-suggestion';
                suggestionElement.textContent = name;
                suggestionElement.addEventListener('click', () => {
                    sessionNameInput.value = name;
                    // Highlight this suggestion
                    document.querySelectorAll('.session-suggestion').forEach(el => {
                        el.classList.remove('highlighted');
                    });
                    suggestionElement.classList.add('highlighted');
                });
                sessionSuggestions.appendChild(suggestionElement);
            });
            
            // Hide existing sessions section if no suggestions
            document.getElementById('existing-sessions').style.display = 
                filteredNames.length > 0 ? 'block' : 'none';
        }
        
        // Initialize suggestions
        updateSuggestions();
        
        // Remove any existing input event listeners
        sessionNameInput.removeEventListener('input', updateSuggestionsHandler);
        
        // Add new input event listener for filtering
        function updateSuggestionsHandler(e) {
            updateSuggestions(e.target.value);
        }
        
        sessionNameInput.addEventListener('input', updateSuggestionsHandler);
        
        // Show modal and focus input field when it's fully visible
        _sessionModal.show();
        
        // Focus input field after modal is shown
        $('#session-modal').on('shown.bs.modal', function() {
            sessionNameInput.focus();
        });
    }
    
    /**
     * Show load session modal
     * @private
     */
    async function _showLoadSessionModal() {
        // Set up modal for load mode
        document.getElementById('session-modal-title').textContent = 'Load Panel Set';
        document.getElementById('save-session-container').style.display = 'none';
        document.getElementById('session-list-container').style.display = 'block';
        document.getElementById('file-upload-section').style.display = 'none';
        document.getElementById('toggle-upload-btn').style.display = 'block';
        document.getElementById('paste-link-btn').style.display = 'block';
        // every card has its own buttons: the footer's Load is not needed
        document.getElementById('btn-confirm-session').style.display = 'none';
        document.getElementById('btn-download-session').style.display = 'none';
        document.getElementById('session-cancel-btn').textContent = 'Close';
        _setLoadHelp(true);
        _resetUploadCard();
        _locateCache.clear();
        
        // Set modal data attribute for type
        document.getElementById('session-modal').dataset.modalType = 'load';
        document.getElementById('session-modal').dataset.uploadMode = 'false';
        
        // Clear previous selection
        document.querySelector('.session-card.selected')?.classList.remove('selected');
        
        // Setup session search
        const searchInput = document.getElementById('session-search');
        const searchClearBtn = document.getElementById('session-search-clear');
        
        // Clear previous search
        searchInput.value = '';
        searchClearBtn.style.display = 'none';
        
        // Remove existing event listeners to prevent duplicates
        searchInput.removeEventListener('input', handleSessionSearch);
        searchClearBtn.removeEventListener('click', clearSessionSearch);
        
        // Search functionality
        function handleSessionSearch() {
            const searchTerm = this.value.toLowerCase().trim();
            
            // Show/hide clear button
            searchClearBtn.style.display = searchTerm ? 'block' : 'none';
            
            // Filter session cards
            const cards = document.querySelectorAll('.session-card');
            let visibleCount = 0;
            
            cards.forEach(card => {
                // a last session is found by its label and dataset
                const sessionName = (card.classList.contains('last-session')
                    ? card.querySelector('.last-session__title').textContent : card.dataset.sessionName).toLowerCase();
                const subtitle = card.querySelector('.session-card-subtitle, .last-session__summary');
                const datasetName = (subtitle ? subtitle.textContent : '').toLowerCase();
                const isMatch = sessionName.includes(searchTerm) || datasetName.includes(searchTerm);
                
                card.style.display = isMatch ? 'block' : 'none';
                if (isMatch) visibleCount++;
            });
            
            // Show no results message if needed
            const noResultsMsg = document.querySelector('.no-search-results');
            if (visibleCount === 0 && searchTerm) {
                if (!noResultsMsg) {
                    const msg = document.createElement('div');
                    msg.className = 'no-search-results no-sessions-message';
                    msg.innerHTML = `No sessions found matching "<strong>${escapeHtml(searchTerm)}</strong>"`;
                    document.getElementById('session-grid').appendChild(msg);
                }
            } else {
                document.querySelector('.no-search-results')?.remove();
            }
        }
        
        // Clear search functionality
        function clearSessionSearch() {
            searchInput.value = '';
            searchClearBtn.style.display = 'none';
            
            // Show all cards
            document.querySelectorAll('.session-card').forEach(card => {
                card.style.display = 'block';
            });
            
            // Remove no results message
            document.querySelector('.no-search-results')?.remove();
            
            // Focus the search input
            searchInput.focus();
        }
        
        // Add event listeners
        searchInput.addEventListener('input', handleSessionSearch);
        searchClearBtn.addEventListener('click', clearSessionSearch);
        
        // Add keyboard support for searching
        searchInput.addEventListener('keydown', function(e) {
            // Escape key clears the search
            if (e.key === 'Escape') {
                clearSessionSearch();
            }
            
            // Enter key selects the first visible card
            if (e.key === 'Enter') {
                const visibleCards = Array.from(document.querySelectorAll('.session-card'))
                    .filter(card => card.style.display !== 'none');
                
                if (visibleCards.length > 0) {
                    // Clear any previous selection
                    document.querySelectorAll('.session-card.selected')
                        .forEach(el => el.classList.remove('selected'));
                    
                    // Select the first visible card
                    visibleCards[0].classList.add('selected');
                    
                    // Scroll to it
                    visibleCards[0].scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }
            }
        });
        
        // Reset file input and display
        const fileInput = document.getElementById('session-file-upload');
        const fileNameDisplay = document.getElementById('file-name-display');
        fileInput.value = '';
        fileNameDisplay.textContent = '';
        fileNameDisplay.classList.remove('has-file');
        
        // Setup drag and drop functionality
        const dropArea = document.querySelector('.file-drop-area');
        
        // Prevent defaults for drag events
        ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
            dropArea.addEventListener(eventName, preventDefaults, false);
        });
        
        function preventDefaults(e) {
            e.preventDefault();
            e.stopPropagation();
        }
        
        // Highlight drop area when file is dragged over
        ['dragenter', 'dragover'].forEach(eventName => {
            dropArea.addEventListener(eventName, highlight, false);
        });
        
        ['dragleave', 'drop'].forEach(eventName => {
            dropArea.addEventListener(eventName, unhighlight, false);
        });
        
        function highlight() {
            dropArea.classList.add('highlight');
        }
        
        function unhighlight() {
            dropArea.classList.remove('highlight');
        }
        
        // Handle file drop
        dropArea.addEventListener('drop', handleDrop, false);
        
        function handleDrop(e) {
            const dt = e.dataTransfer;
            const files = dt.files;
            handleFiles(files);
        }
        
        // Set up file upload handler
        fileInput.onchange = function() {
            handleFiles(this.files);
        };
        
        function handleFiles(files) {
            if (files.length > 0) {
                const file = files[0];
                // Update file name display
                fileNameDisplay.textContent = file.name;
                fileNameDisplay.classList.add('has-file');
                
                // Mark as file upload mode
                document.getElementById('session-modal').dataset.uploadMode = 'true';
                
                // Clear any selected session
                document.querySelector('.session-card.selected')?.classList.remove('selected');
                // its card, with the same Load buttons a saved set has
                _showUploadCard(file);
            }
        }
        
        // Set up toggle button to switch between list and upload views
        const toggleUploadBtn = document.getElementById('toggle-upload-btn');
        toggleUploadBtn.onclick = function() {
            if (document.getElementById('file-upload-section').style.display === 'none') {
                // Switch to upload view
                document.getElementById('file-upload-section').style.display = 'block';
                document.getElementById('session-list-container').style.display = 'none';
                toggleUploadBtn.innerHTML = '<i class="fas fa-list me-1"></i> Show saved sessions';
            } else {
                // Switch to list view
                document.getElementById('file-upload-section').style.display = 'none';
                document.getElementById('session-list-container').style.display = 'block';
                toggleUploadBtn.innerHTML = '<i class="fas fa-file-upload me-1"></i> Upload file';
                // Reset upload mode
                document.getElementById('session-modal').dataset.uploadMode = 'false';
                _resetUploadCard();
            }
        };
        
        // Load sessions
        await _loadSessionList();
        
        // Show modal and focus search field
        _sessionModal.show();
        
        // Set focus to search field when modal is fully shown
        $('#session-modal').on('shown.bs.modal', function() {
            document.getElementById('session-search').focus();
        });
    }
    
    /**
     * Load the list of saved sessions with improved UI
     * @private
     */
    async function _loadSessionList() {
        const sessionGrid = document.getElementById('session-grid');
        sessionGrid.innerHTML = `
            <div class="no-sessions-message">
                <div class="spinner-border spinner-border-sm text-primary me-2" role="status">
                    <span class="visually-hidden">Loading...</span>
                </div>
                Loading panel sets...
            </div>
        `;
        
        try {
            const sessions = await SessionManager.listSessions();
            
            if (sessions && sessions.length > 0) {
                // Save the current search term if any
                const searchInput = document.getElementById('session-search');
                const searchTerm = searchInput ? searchInput.value.toLowerCase().trim() : '';
                
                sessionGrid.innerHTML = '';
                
                // Create cards for each session
                sessions.forEach(session => {
                    if (session.isLastSession) {
                        // a last session, listed first; drawn only when Restore is pressed
                        sessionGrid.appendChild(lastSessionElement(session, session.lastIndex || 0, {
                            className: 'session-card',
                            restore: (opts) => SessionManager.restoreLastSession(session.entry.key, opts),
                            status: SessionManager.getPanelSetStatus(session.entry.session),
                            getCurrent: SessionManager.getCurrentDatasetInfo,
                            pageReady: () => (SessionManager.isReady() ? null : SessionManager.whenReady()),
                            forget: () => SessionManager.deleteLastSession(session.entry.key),
                            download: () => SessionManager.downloadLastSession(session.entry.key, session.lastIndex || 0),
                            downloadFailure: (result) => failureLine(result, 'Downloading this session'),
                            done: _hideSessionModal
                        }));
                        return;
                    }
                    const card = document.createElement('div');
                    // We no longer include autosave in the session list, but keep logic for backward compatibility
                    const isAutosave = session.isAutosave === true;
                    
                    // Apply standard class (since no autosave entries are included anymore)
                    card.className = 'session-card';
                    card.dataset.sessionName = session.name;
                    card.dataset.isAutosave = isAutosave;
                    // Names, dataset labels and owners come from files any user
                    // can upload; escape before they reach innerHTML.
                    const safeName = escapeHtml(session.name);
                    const locked = !isAutosave && !canModify(session);
                    const lockText = locked ? lockReason(session) : '';
                    
                    // Format date nicely (a missing or unreadable one says so)
                    const dateObj = new Date(session.timestamp);
                    const dateText = panelSetDateText(session.timestamp);
                    const timeStr = Number.isNaN(dateObj.getTime()) ? '' : dateObj.toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
                    const dateStr = Number.isNaN(dateObj.getTime()) ? '' : dateObj.toLocaleDateString();
                    
                    // Determine dataset display
                    const datasetDisplay = escapeHtml(session.datasetName || 
                                           (session.dataset ? session.dataset.split('/').pop()
                                               : session.styleOnly ? 'No dataset' : 'Unknown dataset'));
                    
                    // Prepare title with autosave badge if needed
                    const titleHTML = isAutosave ? 
                        `${safeName} <span class="autosave-indicator"><i class="fas fa-sync-alt me-1"></i> Auto</span>` : 
                        safeName;
                    
                    // Format last saved time for autosave
                    const autosaveTimeInfo = isAutosave ?
                        `<div class="autosave-time">Last saved: ${timeStr} on ${dateStr}</div>` : '';
                    
                    // Determine storage location for display
                    const storageInfo = isAutosave ? 
                        '<div class="browser-storage-indicator"><i class="fas fa-laptop"></i> Stored in browser</div>' : 
                        '';
                    
                    // The autosave has one Restore button; a saved set has the Load
                    // buttons (panelset-load-ui.js), drawn below
                    const footerButtons = isAutosave ?
                        `<button class="btn btn-sm btn-info session-restore" title="Restore this autosaved session">
                            <i class="fas fa-history me-1"></i> Restore
                        </button>` : '';
                    
                    // Create panel preview icons based on session data
                    // Panel configurations might not be included in the session list API
                    // We'll add a placeholder that will be populated asynchronously
                    
                    let panelPreview = `<button type="button" class="session-card-preview" data-session-name="${safeName}" disabled>
                        <div class="panel-preview-loading">
                            <i class="fas fa-spinner fa-pulse"></i>
                        </div>
                    </button>`;

                    card.innerHTML = `
                        <div class="session-card-header">
                            <h5 class="session-card-title">${titleHTML}</h5>
                            <div class="session-card-dataset"><span class="session-card-subtitle">${datasetDisplay}</span></div>
                        </div>
                        ${panelPreview}
                        ${storageInfo}
                        ${autosaveTimeInfo}
                        ${!isAutosave ? `
                        <div class="session-card-date">
                            <i class="far fa-calendar-alt"></i> ${escapeHtml(dateText)}
                            ${session.owner ? `<span class="session-card-owner"><i class="far fa-user"></i> ${escapeHtml(session.owner)}</span>` : ''}
                        </div>
                        ` : ''}
                        <div class="session-card-footer">
                            ${footerButtons}
                        </div>
                    `;
                    
                    sessionGrid.appendChild(card);
                    // Delete (or the lock that says why not) ends the action row of every card, as it does an autosave's
                    const end = document.createElement(locked ? 'span' : 'button');
                    end.className = `btn btn-sm btn-outline-secondary load-icon-btn ${locked ? 'session-lock' : 'session-delete'}`;
                    end.innerHTML = `<i class="fas fa-${locked ? 'lock' : 'trash-alt'}" aria-hidden="true"></i>`;
                    if (locked) {
                        end.title = lockText;
                        end.setAttribute('aria-label', lockText);
                    } else {
                        end.type = 'button';
                        end.title = 'Delete';
                        end.setAttribute('aria-label', 'Delete');
                    }
                    if (isAutosave) card.querySelector('.session-card-footer').appendChild(end);
                    else _addLoadButtons(card, session.name, end);
                });
                
                // Asynchronously load panel previews for all sessions
                _loadAllSessionPreviews(sessions);
                
                // Add delete button handlers
                document.querySelectorAll('.session-delete').forEach(btn => {
                    btn.addEventListener('click', async (e) => {
                        e.stopPropagation();
                        const card = e.target.closest('.session-card');
                        const sessionName = card.dataset.sessionName;
                        const isAutosave = card.dataset.isAutosave === 'true';
                        
                        if (card.querySelector('.session-card-ask')) return;
                        const question = isAutosave
                            ? 'Delete the autosave? It is removed from this browser.'
                            : `Delete panel set "${sessionName}"?`;
                        
                        if (await _askInCard(card, question, 'Delete')) {
                            if (isAutosave) {
                                // Delete from localStorage
                                SessionManager.clearAutosave();
                                card.remove();
                                if (sessionGrid.children.length === 0) {
                                    sessionGrid.innerHTML = `
                                        <div class="no-sessions-message">
                                            No saved panel sets found
                                        </div>
                                    `;
                                }
                            } else {
                                // Delete from server
                                const result = await SessionManager.deleteSession(sessionName);
                                if (result.status === 'success') {
                                    card.remove();
                                    if (sessionGrid.children.length === 0) {
                                        sessionGrid.innerHTML = `
                                            <div class="no-sessions-message">
                                                No saved panel sets found
                                            </div>
                                        `;
                                    }
                                } else {
                                    _dialogNote(card, failureLine(result, 'Deleting this panel set'));
                                }
                            }
                        }
                    });
                });
                
                // Add restore button handlers for autosave sessions
                document.querySelectorAll('.session-restore').forEach(btn => {
                    btn.addEventListener('click', async (e) => {
                        e.stopPropagation();
                        const card = e.target.closest('.session-card');
                        const sessionName = card.dataset.sessionName;
                        
                        // Load the autosave session
                        const result = await SessionManager.loadSession(sessionName);
                        
                        if (result.status === 'success') {
                            _hideSessionModal();
                        } else {
                            _dialogNote(card, failureLine(result, 'Restoring the autosave'));
                        }
                    });
                });
                
                // Apply search filter if there's an active search
                if (searchTerm) {
                    // Let's simulate the search input event to apply filters
                    searchInput.dispatchEvent(new Event('input'));
                }
                
                // We don't auto-select the autosave card anymore
                // But we'll make sure it's visible
                const autosaveCard = document.querySelector('.session-card.autosave');
                if (autosaveCard) {
                    // Just make sure it's in view without selecting
                    autosaveCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }
            } else {
                sessionGrid.innerHTML = `
                    <div class="no-sessions-message">
                        No saved panel sets found
                    </div>
                `;
            }
        } catch (error) {
            console.error('Error loading panel sets:', error);
            sessionGrid.innerHTML = `
                <div class="no-sessions-message text-danger">
                    <i class="fas fa-exclamation-triangle me-2"></i>
                    Error loading panel sets: ${escapeHtml(error.message)}
                </div>
            `;
        }
    }
    
    /**
     * Draw a saved set's Load buttons and dataset badge on its card, then
     * fill them in once the set is fetched and its dataset located.
     * @private
     */
    function _addLoadButtons(card, name, endButton = null) {
        const badge = createDatasetBadge();
        const styleBadge = createStyleBadge();
        card.querySelector('.session-card-dataset').append(badge.el, styleBadge.el);
        const actions = createLoadActions({
            getCurrent: SessionManager.getCurrentDatasetInfo,
            pageReady: () => (SessionManager.isReady() ? null : SessionManager.whenReady()),
            onLoad: async (mode) => {
                actions.setBusy(true);
                try {
                    await _runLoad(() => SessionManager.loadSession(name, { mode }), card, { close: mode !== 'add' });
                } finally {
                    actions.setBusy(false);
                }
            },
            // Download, the last icon of the row: the stored document as a file
            download: async () => {
                const result = await SessionManager.exportSession(name);
                if (result && result.status !== 'success') _dialogNote(card, failureLine(result, 'Downloading this panel set'));
            }
        });
        if (endButton) actions.el.appendChild(endButton);
        card.querySelector('.session-card-footer').appendChild(actions.el);
        const status = SessionManager.getPanelSetStatus(name).then(st => {
            if (!card.isConnected) return;
            actions.update(st);
            badge.update(st);
            styleBadge.update(st);
        });
        actions.setReady(status);
    }

    /**
     * Run a load started from the Load dialog and say how it went: the dialog
     * closes on success (or when the set opened without data, which has its
     * own notice); a refusal is a line in `host`, the card the user pressed.
     * @param {Function} load
     * @param {HTMLElement} [host]
     * @private
     */
    async function _runLoad(load, host = null, { close = false } = {}) {
        _dialogNote(host, '');
        // A load that opens panels leaves the dialog at once: the load shows in the page (the named tiles
        // and the line in the dataset bar), and nothing stays covered while it runs
        if (close) _hideSessionModal();
        const result = await load();
        if (result.status === 'success' || result.status === 'no-data') {
            _hideSessionModal();
        } else if (result.status !== 'cancelled') {
            // (a cancelled load is the user closing the dataset picker: nothing to report)
            const said = failureLine(result, 'Loading this panel set');
            if (close) _showNotification('Panel set not loaded', said, 'error');
            else _dialogNote(host, said);
        }
        return result;
    }

    /**
     * Show or hide the "?" in the dialog's header (the Load dialog only). Its
     * popover is drawn here, not by Bootstrap's: hovering the "?" shows it, a
     * click pins it (another click, the Esc key or closing the dialog hides it).
     * @private
     */
    function _setLoadHelp(show) {
        const button = document.getElementById('session-help-btn');
        if (!button) return;
        button.hidden = !show;
        let pop = document.getElementById('session-help-pop');
        if (!show) { if (pop) pop.hidden = true; return; }
        if (pop) return;
        const host = document.querySelector('#session-modal .modal-content');
        pop = document.createElement('div');
        pop.id = 'session-help-pop';
        pop.className = 'popover bs-popover-auto load-help-popover';
        pop.setAttribute('role', 'tooltip');
        pop.hidden = true;
        const head = document.createElement('h3');
        head.className = 'popover-header';
        head.textContent = 'What the Load buttons do';
        const body = document.createElement('div');
        body.className = 'popover-body';
        body.appendChild(helpContent());
        pop.append(head, body);
        host.appendChild(pop);
        let pinned = false;
        const place = () => {
            const box = host.getBoundingClientRect();
            const at = button.getBoundingClientRect();
            pop.style.left = `${Math.max(8, at.left - box.left - 16)}px`;
            pop.style.top = `${at.bottom - box.top + 8}px`;
        };
        const open = () => { place(); pop.hidden = false; };
        const close = () => { if (!pinned) pop.hidden = true; };
        button.addEventListener('mouseenter', open);
        button.addEventListener('focus', open);
        button.addEventListener('mouseleave', close);
        button.addEventListener('blur', close);
        button.addEventListener('click', () => {
            pinned = !pinned;
            button.setAttribute('aria-pressed', String(pinned));
            if (pinned) open(); else pop.hidden = true;
        });
        const reset = () => {
            pinned = false;
            button.setAttribute('aria-pressed', 'false');
            pop.hidden = true;
        };
        document.getElementById('session-modal').addEventListener('hidden.bs.modal', reset);
        document.getElementById('session-modal').addEventListener('hide.bs.modal', clearTips);
        document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !pop.hidden) reset(); });
    }

    /**
     * The card of a chosen file in the Load dialog's upload view: the same
     * buttons as a saved set's. The file is read here for its dataset and
     * panels; it is imported (and then loaded) when a button is used.
     * @private
     */
    async function _showUploadCard(file) {
        const host = document.getElementById('upload-card');
        host.hidden = false;
        host.innerHTML = '';
        const data = await file.text().then(text => JSON.parse(text)).catch(() => null);
        const st = data ? await SessionManager.getPanelSetStatus(data) : null;
        host.innerHTML = '';
        const title = document.createElement('h5');
        title.className = 'session-card-title';
        title.textContent = file.name;
        host.appendChild(title);
        if (!st) {
            const bad = document.createElement('div');
            bad.className = 'small text-danger mt-1';
            bad.textContent = 'This file is not a panel set that AnnZarro can read.';
            host.appendChild(bad);
            return;
        }
        const dataset = document.createElement('div');
        dataset.className = 'session-card-dataset';
        const label = document.createElement('span');
        label.className = 'session-card-subtitle';
        label.textContent = (data.datasetName || (data.dataset ? String(data.dataset).split('/').pop() : '')) || 'no dataset named';
        const badge = createDatasetBadge();
        const styleBadge = createStyleBadge();
        dataset.append(label, badge.el, styleBadge.el);
        host.appendChild(dataset);
        const actions = createLoadActions({
            getCurrent: SessionManager.getCurrentDatasetInfo,
            pageReady: () => (SessionManager.isReady() ? null : SessionManager.whenReady()),
            onLoad: async (mode) => {
                actions.setBusy(true);
                _dialogNote(host, '');
                try {
                    const imported = await SessionManager.importSession(file);
                    if (imported.status !== 'success') {
                        _dialogNote(host, failureLine(imported, 'Importing this file'));
                        return;
                    }
                    await _runLoad(() => SessionManager.loadSession(imported.name, { mode }), host, { close: mode !== 'add' });
                } catch (error) {
                    _dialogNote(host, `Importing this file failed: ${error.message}`);
                } finally {
                    actions.setBusy(false);
                }
            }
        });
        host.appendChild(actions.el);
        actions.update(st);
        badge.update(st);
        styleBadge.update(st);
    }

    function _resetUploadCard() {
        const host = document.getElementById('upload-card');
        if (host) { host.hidden = true; host.innerHTML = ''; }
    }

    /**
     * Load panel previews for all sessions asynchronously
     * @param {Array} sessions - List of session objects
     * @private
     */
    async function _loadAllSessionPreviews(sessions) {
        
        // Process sessions in batches to avoid overwhelming the server
        const BATCH_SIZE = 10;
        const sessionsCopy = [...sessions];
        
        // Function to update preview for a single session
        async function updatePreview(session) {
            try {
                // If the session already has panel configs, just use them
                if (session.panelConfigs) {
                    _updatePanelPreview(session);
                    return;
                }
                
                // For autosave, use loadFromLocalStorage
                if (session.isAutosave) {
                    const autosaveData = SessionManager.loadFromLocalStorage();
                    if (autosaveData && autosaveData.panelConfigs) {
                        session.panelConfigs = autosaveData.panelConfigs;
                        _updatePanelPreview(session);
                    }
                } else {
                    // Fetch session data from the server (shared with the card's status)
                    const sessionData = await SessionManager.fetchPanelSet(session.name);
                    if (sessionData && sessionData.panelConfigs) {
                        session.panelConfigs = sessionData.panelConfigs;
                        _updatePanelPreview(session);
                    }
                }
            } catch (error) {
                console.error(`Error loading preview for session ${session.name}:`, error);
                // Update the UI to show error
                _updateErrorPreview(session);
            }
        }
        
        // Process sessions in batches
        while (sessionsCopy.length > 0) {
            const batch = sessionsCopy.splice(0, BATCH_SIZE);
            await Promise.all(batch.map(session => updatePreview(session)));
            
            // Small delay between batches to avoid overloading
            if (sessionsCopy.length > 0) {
                await new Promise(resolve => setTimeout(resolve, 100));
            }
        }
    }
    
    /**
     * Update the panel preview UI based on session data
     * @param {Object} session - Session object with panelConfigs
     * @private
     */
    function _updatePanelPreview(session) {
        // Find all preview containers for this session
        const previewContainers = document.querySelectorAll(`.session-card-preview[data-session-name="${CSS.escape(String(session.name))}"]`);
        
        if (!previewContainers.length) return;
        
        if (session.panelConfigs) {
            const panelConfigs = Object.values(session.panelConfigs)
                .filter(panel => !panel.isSelectionTile);
            
            if (panelConfigs.length > 0) {
                // Up to seven icons then "+N": built as elements, each named for assistive technology
                previewContainers.forEach(container => {
                    container.replaceChildren(panelIconStrip(panelConfigs, { max: 7 }));
                    // the strip of the opener's and the last-session cards is a button: a click lists the panels (ui/set-panels.js)
                    if (container.tagName === 'BUTTON') {
                        const label = session.isAutosave ? 'the autosave'
                            : (container.dataset.setLabel || `"${session.name}"`);
                        armSetPanels(container, { panels: panelConfigs, label, dataset: session.datasetName || session.dataset || '' });
                    }
                });
            } else {
                // No panels in config
                previewContainers.forEach(container => {
                    container.innerHTML = `<div class="panel-preview-empty">${session.styleOnly ? 'A style, no panels' : 'No panels'}</div>`;
                    if (container.tagName === 'BUTTON') disarmSetPanels(container);
                });
            }
        } else {
            // No panel config available
            previewContainers.forEach(container => {
                container.innerHTML = `<div class="panel-preview-empty">No panel info</div>`;
                if (container.tagName === 'BUTTON') disarmSetPanels(container);
            });
        }
    }
    
    /**
     * Update the panel preview UI to show an error
     * @param {Object} session - Session object
     * @private
     */
    function _updateErrorPreview(session) {
        const previewContainers = document.querySelectorAll(`.session-card-preview[data-session-name="${CSS.escape(String(session.name))}"]`);
        
        if (!previewContainers.length) return;
        
        previewContainers.forEach(container => {
            container.innerHTML = `<div class="panel-preview-error">Error loading preview</div>`;
            if (container.tagName === 'BUTTON') disarmSetPanels(container);
        });
    }
    
    /**
     * Sanitize session name by removing special characters and replacing spaces with underscores
     * @param {string} name - The raw session name
     * @returns {string} - Sanitized session name
     * @private
     */
    function _sanitizeSessionName(name) {
        // Replace spaces with underscores and remove special characters
        return name.trim()
            .replace(/\s+/g, '_')
            .replace(/[^\w\\-]/g, '');
    }
    
    /**
     * Say how a panel-set dialog action went wrong where it was asked: a line
     * in `host` (a card, or the save dialog), which stays until the next try.
     * A toast would sit outside the dialog's focus trap, away from the eyes.
     * @param {HTMLElement} host
     * @param {string} text - empty clears the line
     * @private
     */
    function _dialogNote(host, text) {
        if (!host) return;
        let note = host.querySelector('.dialog-note');
        if (!text) { if (note) note.remove(); return; }
        if (!note) {
            note = document.createElement('div');
            note.className = 'dialog-note small text-danger mt-2';
            note.setAttribute('role', 'alert');
            host.appendChild(note);
        }
        note.textContent = text;
    }

    /**
     * Ask in a card, before something that cannot be undone: the card's
     * footer is replaced by the question and two buttons until answered.
     * (A notice would sit outside the dialog's focus trap.)
     * @param {HTMLElement} card
     * @param {string} question
     * @param {string} yes - label of the confirming button
     * @returns {Promise<boolean>}
     * @private
     */
    function _askInCard(card, question, yes) {
        return new Promise(resolve => {
            _dialogNote(card, '');
            const bar = document.createElement('div');
            bar.className = 'session-card-ask d-flex align-items-center gap-2 flex-wrap mt-2 small';
            bar.setAttribute('role', 'group');
            bar.setAttribute('aria-label', question);
            const text = document.createElement('span');
            text.textContent = question;
            const answer = (value) => { bar.remove(); resolve(value); };
            const confirmBtn = document.createElement('button');
            confirmBtn.type = 'button';
            confirmBtn.className = 'btn btn-sm btn-danger';
            confirmBtn.textContent = yes;
            confirmBtn.addEventListener('click', (e) => { e.stopPropagation(); answer(true); });
            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.className = 'btn btn-sm btn-outline-secondary';
            cancelBtn.textContent = 'Cancel';
            cancelBtn.addEventListener('click', (e) => { e.stopPropagation(); answer(false); });
            bar.append(text, confirmBtn, cancelBtn);
            card.appendChild(bar);
            cancelBtn.focus();
        });
    }

    /**
     * Save dialog, Download: the current view as a panel set file; nothing is
     * stored on the server, so no name collision or permission applies.
     * @private
     */
    async function _handleSessionDownload() {
        const input = document.getElementById('session-name');
        const refused = refusedNameText(input.value);
        if (refused) {
            _invalid(input, refused);
            return;
        }
        const name = _sanitizeSessionName(input.value);
        if (!name) {
            _invalid(input, 'Enter a panel set name');
            return;
        }
        const note = document.getElementById('session-save-note');
        const result = await SessionManager.downloadCurrentPanelSet(name);
        if (result.status === 'success') {
            _hideSessionModal();
            if (result.fingerprintPending) _noticeFingerprintPending();
        } else {
            note.hidden = false;
            note.className = 'small mt-2 text-danger';
            note.textContent = failureLine(result, 'Downloading this panel set');
        }
    }

    /**
     * Handle session modal confirm button click
     * @private
     */
    async function _handleSessionModalConfirm() {
        const modalType = document.getElementById('session-modal').dataset.modalType;
        
        if (modalType === 'save') {
            // Handle save session
            const sessionNameInput = document.getElementById('session-name');
            let sessionName = sessionNameInput.value.trim();
            
            if (!sessionName) {
                _invalid(sessionNameInput, 'Enter a panel set name');
                return;
            }
            const refused = refusedNameText(sessionName);
            if (refused) {
                _invalid(sessionNameInput, refused);
                return;
            }
            
            // Sanitize the session name
            const sanitizedName = _sanitizeSessionName(sessionName);
            
            // Check for name collision
            const sessions = await SessionManager.listSessions();
            // An autosave is not a name to collide with: the same name saves a new set beside it
            const existing = savedSetNamed(sessions, sanitizedName);
            
            if (existing && !canModify(existing)) {
                // The server would refuse the overwrite; say so before asking
                // anything, and leave the dialog open so a new name can be typed.
                _invalid(sessionNameInput, `"${sanitizedName}": ${lockReason(existing)}`);
                return;
            }
            
            const note = document.getElementById('session-save-note');
            const confirmBtn = document.getElementById('btn-confirm-session');
            const disarm = () => {
                delete sessionNameInput.dataset.overwrite;
                confirmBtn.textContent = 'Save';
                note.hidden = true;
                note.textContent = '';
            };
            if (existing
                && sessionNameInput.dataset.overwrite !== sanitizedName.toLowerCase()) {
                // A name collision: the button becomes Overwrite, in the dialog; another name disarms it
                sessionNameInput.dataset.overwrite = sanitizedName.toLowerCase();
                confirmBtn.textContent = 'Overwrite';
                note.hidden = false;
                note.className = 'small mt-2 text-warning-emphasis';
                note.textContent = `A panel set named "${sanitizedName}" already exists. Overwrite replaces it; or type another name.`;
                sessionNameInput.addEventListener('input', disarm, { once: true });
                return;
            }
            disarm();
            
            const result = await SessionManager.saveSession(sanitizedName);
            
            if (result.status === 'success') {
                _hideSessionModal();
                if (result.fingerprintPending) _noticeFingerprintPending();
            } else {
                note.hidden = false;
                note.className = 'small mt-2 text-danger';
                note.textContent = failureLine(result, 'Saving this panel set');
            }
        }
        // (the Load dialog has no confirm button: each card's own buttons load)
    }
    
    /**
     * Fill the header badge from `auth/me`: the signed-in user (a logout
     * link), or a warning when the server is on the network without login.
     * Silent on failure -- an older server simply has no such endpoint.
     * @private
     */
    // What Refresh may do for this user (utils/session-permissions.js refreshPlan);
    // until auth/me answers, try the server reset and tolerate a refusal
    let _refreshPlan = refreshPlan(null);

    async function _loadAuthIndicator() {
        const el = document.getElementById('auth-indicator');
        if (!el) return;
        try {
            const response = await fetch(Config.API.AUTH_ME);
            if (!response.ok) return;
            const me = await response.json();
            _refreshPlan = refreshPlan(me);
            const refreshBtn = document.getElementById('refresh-dataset');
            if (refreshBtn) refreshBtn.title = _refreshPlan.title;
            const holder = document.getElementById('account-links');
            if (holder) {
                holder.replaceChildren(...accountLinks(me).map((link) => {
                    const a = document.createElement('a');
                    a.className = 'auth-indicator auth-indicator--user';
                    a.dataset.link = link.id;
                    a.textContent = link.text;
                    a.title = link.title;
                    a.href = link.href;
                    // the page is left on purpose: what is still drawing is not a page that ended
                    a.addEventListener('click', () => SessionManager.leaveOnPurpose());
                    return a;
                }));
            }
            const badge = authIndicator(me);
            if (!badge) return;
            el.textContent = badge.text;
            el.title = badge.title;
            el.classList.add(`auth-indicator--${badge.variant}`);
            if (badge.href) {
                el.href = badge.href;
                // logging out is a POST with the page's token; the href is the fallback
                el.addEventListener('click', (event) => { event.preventDefault(); signOut(); });
            }
            el.hidden = false;
            Config.showVersion();
        } catch (error) {
            console.warn('Could not load sign-in status:', error);
        }
    }
    
    // Map to track active notification timers by ID
    const _notificationTimers = new Map();
    
    // Counter for generating unique notification IDs
    let _notificationCounter = 0;
    
    /**
     * Show a toast: something the user did not cause or cannot see (an
     * error, data that changed under them, a partial outcome, something not
     * done as asked). A confirmation of what is already on screen is no
     * toast; persistent state -- what a panel does not show, a mode it is
     * in -- belongs in the panel's status strip (utils/panel-surface.js).
     *
     * A new toast replaces those shown of equal or lower severity
     * (utils/notice-rules.js) and stacks below a more severe one, so an
     * error is never wiped by the info notice that follows it. The same
     * toast again only restarts its timer. Errors stay until closed; the
     * others for a time that scales with their length, paused while the
     * pointer or focus is on them.
     * @param {string} title - Notification title (sentence case, never generic)
     * @param {string} message - Notification message
     * @param {string} type - Notification type ('error', 'warning', 'info', 'success')
     * @param {number} [duration] - How long to show it (ms; 0 until closed);
     *   default by type and length (noticeDuration)
     * @private
     */
    function _showNotification(title, message, type = 'info', duration = undefined, action = undefined) {
        console.debug(`Notification (${type}): ${title} - ${message}`);
        duration = noticeDuration(type, title, message, duration);

        // The container is in the page from the start (templates/index.html), so its
        // live region is known to assistive technology before the first toast
        let container = document.getElementById('notification-container');
        if (!container) {
            container = document.createElement('div');
            container.id = 'notification-container';
            container.setAttribute('role', 'status');
            container.setAttribute('aria-live', 'polite');
            document.body.appendChild(container);
        }

        // The toasts shown now (a question asked by _askNotification waits for
        // its answer and is not replaced)
        const shown = [...container.children].filter(el =>
            el.classList.contains('notification') && !el.classList.contains('notification-ask'));
        const key = JSON.stringify([title, message, type]);
        const same = shown.find(el => el.dataset.key === key);
        if (same) {
            _armNotification(same.id, duration);
            return same.id;
        }
        const { replace } = planReplacement(shown.map(el => ({ id: el.id, type: el.dataset.type })), type);
        replace.forEach(_dropNotification);

        // Generate a unique ID for this notification
        const notificationId = `notification-${Date.now()}-${_notificationCounter++}`;

        // Create the notification element
        const notification = document.createElement('div');
        notification.id = notificationId;
        notification.className = `notification notification-${type}`;
        notification.dataset.key = key;
        notification.dataset.type = type;
        if (type === 'error') notification.setAttribute('role', 'alert');
        
        // Add close button
        const closeBtn = document.createElement('button');
        closeBtn.innerHTML = '&times;';
        closeBtn.className = 'notification-close';
        closeBtn.setAttribute('aria-label', 'Close');
        closeBtn.onclick = (e) => {
            e.preventDefault();
            e.stopPropagation();
            _removeNotification(notificationId);
        };
        
        // Add title and message
        const titleEl = document.createElement('div');
        titleEl.textContent = title;
        titleEl.className = 'notification-title';
        
        const messageEl = document.createElement('div');
        messageEl.textContent = message;
        messageEl.className = 'notification-message';
        
        // Assemble the notification
        notification.appendChild(closeBtn);
        if (title) notification.appendChild(titleEl);
        notification.appendChild(messageEl);
        // one button (an Undo), which closes the notice once it has run
        if (action && typeof action.run === 'function') {
            const actionBtn = document.createElement('button');
            actionBtn.type = 'button';
            actionBtn.className = 'btn btn-sm btn-link notification-action';
            actionBtn.textContent = action.label || 'Undo';
            actionBtn.onclick = (e) => {
                e.preventDefault();
                e.stopPropagation();
                _removeNotification(notificationId);
                action.run();
            };
            notification.appendChild(actionBtn);
        }

        // Reading it takes time the clock must not run out of: hold it while the pointer or focus is on it
        notification.addEventListener('mouseenter', () => _holdNotification(notificationId, true));
        notification.addEventListener('mouseleave', () => _holdNotification(notificationId, false));
        notification.addEventListener('focusin', () => _holdNotification(notificationId, true));
        notification.addEventListener('focusout', () => _holdNotification(notificationId, false));
        
        // Add to container
        container.appendChild(notification);
        
        // Fade in - use requestAnimationFrame for better performance
        requestAnimationFrame(() => {
            requestAnimationFrame(() => {
                notification.style.opacity = '1';
            });
        });
        
        _armNotification(notificationId, duration);
        return notificationId;
    }

    // what is left of each timed toast: id -> {left (ms), since (ms epoch, 0 while held)}
    const _notificationClocks = new Map();
    /** The least a toast gets after the pointer leaves it. */
    const _NOTIFICATION_GRACE_MS = 2000;

    /** (Re)start the timer that removes a toast; 0 keeps it until closed. */
    function _armNotification(notificationId, duration) {
        if (_notificationTimers.has(notificationId)) {
            clearTimeout(_notificationTimers.get(notificationId));
            _notificationTimers.delete(notificationId);
        }
        _notificationClocks.delete(notificationId);
        if (duration > 0) {
            _notificationClocks.set(notificationId, { left: duration, since: Date.now() });
            _notificationTimers.set(notificationId, setTimeout(() => _removeNotification(notificationId), duration));
            // restarted under the pointer (the same toast again): hold it
            const el = document.getElementById(notificationId);
            if (el && (el.matches(':hover') || el.contains(document.activeElement))) _holdNotification(notificationId, true);
        }
    }

    /** Stop (hold) or restart the clock of a toast the pointer or focus is on. */
    function _holdNotification(notificationId, hold) {
        const clock = _notificationClocks.get(notificationId);
        const el = document.getElementById(notificationId);
        if (!clock || !el) return;
        if (hold) {
            if (!clock.since) return;
            clearTimeout(_notificationTimers.get(notificationId));
            _notificationTimers.delete(notificationId);
            clock.left = Math.max(0, clock.left - (Date.now() - clock.since));
            clock.since = 0;
        } else {
            // leaving one part while still on another (pointer out, focus in) does not restart it
            if (clock.since || el.matches(':hover') || el.contains(document.activeElement)) return;
            const left = Math.max(_NOTIFICATION_GRACE_MS, clock.left);
            clock.left = left;
            clock.since = Date.now();
            _notificationTimers.set(notificationId, setTimeout(() => _removeNotification(notificationId), left));
        }
    }

    /** Take a toast away at once, without its fade: the next one replaces it. */
    function _dropNotification(notificationId) {
        _notificationClocks.delete(notificationId);
        if (_notificationTimers.has(notificationId)) {
            clearTimeout(_notificationTimers.get(notificationId));
            _notificationTimers.delete(notificationId);
        }
        const el = document.getElementById(notificationId);
        if (el) el.remove();
    }
    
    /**
     * Removes a notification with proper animation and cleanup
     * @param {string} notificationId - The ID of the notification to remove 
     * @private
     */
    function _removeNotification(notificationId) {
        const notification = document.getElementById(notificationId);
        if (!notification) return;
        
        // Clear any existing timer
        _notificationClocks.delete(notificationId);
        if (_notificationTimers.has(notificationId)) {
            clearTimeout(_notificationTimers.get(notificationId));
            _notificationTimers.delete(notificationId);
        }
        
        // Start the fade out
        notification.style.opacity = '0';
        
        // Remove after animation completes
        const removeTimer = setTimeout(() => {
            try {
                if (notification.parentNode) {
                    notification.parentNode.removeChild(notification);
                }
            } catch (e) {
                // Already removed, ignore
            }
        }, 300);
        
        // Store the remove timer
        _notificationTimers.set(`${notificationId}-remove`, removeTimer);
    }
    
    // Track if error handlers have been set up
    let _errorHandlersInitialized = false;
    
    /**
     * Setup custom event handlers for error management
     * Ensures handlers are only registered once to prevent duplicates
     * @private
     */
    function _setupErrorHandlers() {
        // Prevent adding duplicate event listeners
        if (_errorHandlersInitialized) return;
        
        // We've removed the datasetLoadError event listener since errors are now
        // handled directly in the _loadDataset function
        
        // Note: We removed the dataFetchError listener to avoid duplicate error messages
        // since errors are already handled in the _loadDataset function
        
        // Mark as initialized to prevent duplicate registrations
        _errorHandlersInitialized = true;
    }
    
    /**
     * Show a modal with keyboard shortcuts help
     * @private
     */
    function _showKeyboardShortcutsHelp() {
        // Create the modal if it doesn't exist, or show it if it does
        let modal = document.getElementById('keyboard-shortcuts-modal');
        
        // Format shortcut configuration to display format
        function formatShortcut(shortcutConfig) {
            const parts = [];
            
            if (shortcutConfig.modifiers.ctrl) parts.push('Ctrl');
            if (shortcutConfig.modifiers.alt) parts.push('Alt');
            if (shortcutConfig.modifiers.shift) parts.push('Shift');
            if (shortcutConfig.modifiers.meta) parts.push('⌘');
            
            // Add the key at the end (capitalized for special keys)
            parts.push(shortcutConfig.key.length === 1 ? 
                shortcutConfig.key.toUpperCase() : 
                shortcutConfig.key);
            
            return parts.join('+');
        }
        
        // Generate table rows for all keyboard shortcuts
        function generateShortcutTableRows() {
            const shortcuts = Config.KEYBOARD_SHORTCUTS;
            const rows = [];
            
            // Mapping of shortcut names to descriptions
            const descriptions = {
                'SAVE_SESSION': 'Save panel set',
                'LOAD_SESSION': 'Load panel set',
                'OPEN_DATASET': 'Open a dataset (the dataset browser)',
                'REFRESH_DATASETS': 'Refresh the dataset',
                'NEW_PANEL': 'New panel (go to the panel selector)',
                'CLOSE_PANEL': 'Close the panel under the pointer',
                'CLOSE_PANEL_MENU': 'More ways to close the panel under the pointer (Close and delete)',
                'SPLIT_HORIZONTAL': 'Split the panel under the pointer side by side',
                'SPLIT_VERTICAL': 'Split the panel under the pointer top and bottom',
                'TOGGLE_CONTROLS': 'Toggle controls of the panel under the pointer',
                'COPY_HOVER': 'Copy the hover label of the point under the pointer',
                'SHOW_HELP': 'Show this help',
                'CLOSE_MODAL': 'Close modal dialogs'
            };
            
            // Determine if we should format macOS style
            const isMac = /Mac|iPod|iPhone|iPad/.test(navigator.platform);
            
            // Skip BROWSER_COMPATIBLE which is a setting, not a shortcut
            Object.entries(shortcuts).forEach(([name, config]) => {
                if (name === 'BROWSER_COMPATIBLE') return;
                // the browser keeps Ctrl+R for reloading the page; the desktop app's menu owns it there
                if (name === 'REFRESH_DATASETS' && !document.documentElement.hasAttribute('data-desktop')) return;
                
                const description = descriptions[name] || name.replace(/_/g, ' ').toLowerCase();
                let formattedShortcut = formatShortcut(config);
                
                // In desktop mode, we can add Ctrl keys for single-key shortcuts
                if (!shortcuts.BROWSER_COMPATIBLE && Object.keys(config.modifiers).length === 0) {
                    // Add Ctrl+ version for desktop mode only if this is a single key shortcut
                    const desktopShortcuts = ['NEW_PANEL', 'CLOSE_PANEL', 'SPLIT_HORIZONTAL', 'SPLIT_VERTICAL', 'TOGGLE_CONTROLS'];
                    if (desktopShortcuts.includes(name)) {
                        // Create a desktop version with Ctrl
                        let desktopConfig = JSON.parse(JSON.stringify(config));
                        desktopConfig.modifiers.ctrl = true;
                        
                        // Add the desktop shortcut as an alternative
                        rows.push(`
                            <tr>
                                <td><kbd>${formatShortcut(config)}</kbd> or <kbd>${formatShortcut(desktopConfig)}</kbd></td>
                                <td>${description}</td>
                            </tr>
                        `);
                        
                        // Skip adding the regular entry later
                        return;
                    }
                }
                
                // Format according to platform when displaying Ctrl or ⌘
                if (isMac && formattedShortcut.includes('Ctrl')) {
                    formattedShortcut = formattedShortcut.replace('Ctrl', '⌘');
                }
                
                rows.push(`
                    <tr>
                        <td><kbd>${formattedShortcut}</kbd></td>
                        <td>${description}</td>
                    </tr>
                `);
            });
            
            return rows.join('');
        }
        
        if (!modal) {
            // Create the modal element
            modal = document.createElement('div');
            modal.id = 'keyboard-shortcuts-modal';
            modal.className = 'modal fade';
            modal.tabIndex = -1;
            modal.setAttribute('aria-labelledby', 'keyboard-shortcuts-modal-title');
            modal.setAttribute('aria-hidden', 'true');
            
            // Modal HTML content
            modal.innerHTML = `
                <div class="modal-dialog modal-lg">
                    <div class="modal-content">
                        <div class="modal-header">
                            <h5 class="modal-title" id="keyboard-shortcuts-modal-title">Keyboard Shortcuts</h5>
                            <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
                        </div>
                        <div class="modal-body">
                            <p>AnnZarro supports the following keyboard shortcuts to improve your workflow:</p>
                            <table class="table table-striped">
                                <thead>
                                    <tr>
                                        <th>Shortcut</th>
                                        <th>Action</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    ${generateShortcutTableRows()}
                                </tbody>
                            </table>
                            <div class="platform-note">
                                <p>On Mac, use <kbd>⌘</kbd> (Command) instead of <kbd>Ctrl</kbd> for the key combinations shown with Ctrl.</p>
                                <p>Single-key shortcuts (n, w, h, v, c) only work when no text input field is in focus.</p>
                            </div>
                        </div>
                        <div class="modal-footer">
                            <button type="button" class="btn btn-primary" data-bs-dismiss="modal">Close</button>
                        </div>
                    </div>
                </div>
            `;
            
            // Add CSS for the keyboard shortcuts modal
            const style = document.createElement('style');
            style.textContent = `
                .cmd-key {
                    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
                    font-weight: normal;
                }
                
                #keyboard-shortcuts-modal .table {
                    margin-top: 1rem;
                }
                
                #keyboard-shortcuts-modal kbd {
                    background-color: var(--az-surface-3, #f7f7f7);
                    border: 1px solid var(--az-border-strong, #ccc);
                    border-radius: 3px;
                    box-shadow: 0 1px 0 rgba(0,0,0,0.2);
                    color: var(--az-text, #333);
                    display: inline-block;
                    font-size: 0.85em;
                    font-weight: 700;
                    line-height: 1;
                    padding: 0.2em 0.4em;
                    white-space: nowrap;
                }
                
                #keyboard-shortcuts-modal .platform-note {
                    background-color: var(--az-surface-2, #f8f9fa);
                    border-left: 4px solid var(--az-muted, #6c757d);
                    padding: 0.75rem;
                    margin-top: 1rem;
                    font-size: 0.9em;
                }
            `;
            document.head.appendChild(style);
            
            // Add to document
            document.body.appendChild(modal);
            
            // Initialize Bootstrap modal
            new bootstrap.Modal(modal);
        }
        
        // Show the modal
        const modalInstance = bootstrap.Modal.getInstance(modal) || new bootstrap.Modal(modal);
        modalInstance.show();
    }
    
    /**
     * Load available sessions
     * @private
     */
    async function _loadSessions() {
        try {
            return await SessionManager.listSessions();
        } catch (error) {
            console.error('Error loading panel sets:', error);
            return [];
        }
    }
    
    
    // -- paste to focus (utils/paste-focus.js): a pasted cell or gene name sets the focus --

    /** The question a paste asked about another dataset, while it is on screen (one at a time). */
    let _pasteQuestion = null;

    /** The graph of the panel under the pointer, for a pasted view (utils/view-copy.js). */
    let _panelUnderPointer = null;

    /** Whether the open dataset has a gene of this name (asks the server when the genes are not in the page). @private */
    async function _geneExists(name) {
        if (DataManager.getGeneIndex(name) >= 0) return true;
        const datasetPath = DataManager.getCurrentDataset();
        if (!datasetPath) return false;
        try {
            const body = await fetchNameMatches(Config.API.NAMES, { datasetPath, entity: 'genes', query: name, mode: 'exact', limit: 1 });
            return !!(body && body.matches && body.matches[0] && body.matches[0].name === name);
        } catch {
            return false;
        }
    }

    /**
     * Focus the pasted cell, else the pasted gene, in the open dataset, and say so in one toast.
     * The cell is located the way the Focused Cell box does (also on a dataset whose names stay on
     * the server, and outside the subset). @private
     */
    async function _focusPasted(hit) {
        if (!DataManager.getCurrentDataset()) return;
        if (hit.cell) {
            const cell = await DataManager.locateCell(hit.cell).catch(() => null);
            if (cell && (cell.position >= 0 || cell.row !== null)) {
                DataManager.setFocusedCell(hit.cell);
                _showNotification('', `Focused cell ${hit.cell} (from clipboard)`, 'success');
                return;
            }
        }
        if (hit.gene && await _geneExists(hit.gene)) {
            DataManager.setFocusedGene(hit.gene);
            _showNotification('', `Focused gene ${hit.gene} (from clipboard)`, 'success');
            return;
        }
        _showNotification('', `${hit.cell || hit.gene} is not in this dataset`, 'info');
    }

    /** Open `entry`, then focus what was pasted in it. @private */
    async function _openForPaste(entry, hit) {
        const state = await DatasetState.open(entry.path, { source: 'user' });
        if (state && state.status === 'open') await _focusPasted(hit);
    }

    /** Act on the first rule that matched the pasted text (or on what a copied view names). @private */
    async function _applyPaste(hit) {
        if (_pasteQuestion) _pasteQuestion.cancel();
        const target = hit.datasetPath !== undefined
            ? resolveDatasetPath(hit.datasetPath, _listedDatasets, DataManager.getCurrentDataset())
            : resolveDataset(hit.dataset, _listedDatasets, DataManager.getCurrentDataset(), hit.datasetMatch);
        const name = hit.cell || hit.gene;
        if (target.kind === 'one') {
            const handle = _pasteQuestion = { cancel: () => {} };
            const choice = await _askNotification('', `${name} is in ${target.entry.name || storeBase(target.entry.path)}. Open it?`,
                [{ key: 'open', label: 'Open', primary: true }], { type: 'info', handle });
            if (_pasteQuestion === handle) _pasteQuestion = null;
            if (choice === 'open') await _openForPaste(target.entry, hit);
        } else if (target.kind === 'many') {
            const shown = target.entries.slice(0, 5);
            const more = target.entries.length - shown.length;
            const handle = _pasteQuestion = { cancel: () => {} };
            const choice = await _askNotification('',
                `${name} may be in ${target.entries.length} other datasets. Open one?${more ? ` (${more} more not listed)` : ''}`,
                shown.map((e, i) => ({ key: String(i), label: e.name || storeBase(e.path), primary: i === 0 })),
                { type: 'info', handle });
            if (_pasteQuestion === handle) _pasteQuestion = null;
            if (choice !== null && shown[Number(choice)]) await _openForPaste(shown[Number(choice)], hit);
        } else {
            await _focusPasted(hit);
        }
    }

    /**
     * The document's paste event (it needs no clipboard permission, also on plain http): text
     * pasted outside a text field and a dialog, matching a rule, sets the focus. Anything else is
     * the browser's and the user's business. @private
     */
    function _onPaste(e) {
        if (isTextTarget(e.target) || isTextTarget(document.activeElement)) return;
        if (document.querySelector('.modal.show')) return;
        // a link to open (a single http(s) address with a dataset_path): offered, never opened by itself
        if (_offerPastedLink(e)) return;
        const settings = pasteSettings((key, fallback) => Policy.get(key, fallback));
        // the focus first, as ever; it is on its own switch. A copied view names its entity and
        // dataset itself, so the rules read the text only when there is none
        const view = readView(e.clipboardData);
        let hit = null;
        // a view copied with no point hovered names no cell: nothing to focus, whatever the text says
        if (view && !(view.entity && view.entity.id)) {
            if (settings.enabled && !(_panelUnderPointer && _panelUnderPointer())) {
                _showNotification('', 'Nothing to focus: the copied view has no cell', 'info', 3000);
                e.preventDefault();
                return;
            }
        } else if (settings.enabled) {
            const entity = view && view.entity && view.entity.id ? view.entity : null;
            hit = entity
                ? { rule: -1, datasetMatch: 'exact', dataset: '', datasetPath: view.dataset || '',
                    cell: entity.kind === 'gene' ? '' : entity.id, gene: entity.kind === 'gene' ? entity.id : '' }
                : matchRules(e.clipboardData ? e.clipboardData.getData('text/plain') : '', settings.rules);
        }
        if (hit) _applyPaste(hit).catch(err => console.warn('Paste to focus failed:', err));
        // then the copied view, on the panel under the pointer only (utils/view-copy.js)
        const handled = _pasteView(e, view);
        if (hit || handled) e.preventDefault();
    }

    let _pastedLinkAsking = false;
    /**
     * Text pasted outside a field that is one http(s) address with `dataset_path=` in its query: a notice names what it would open and asks
     * (Open / Dismiss). Anything else is left to the paste-to-focus rules. True when the paste was taken. @private
     */
    function _offerPastedLink(e) {
        const text = e.clipboardData ? e.clipboardData.getData('text/plain') : '';
        const token = text.trim();
        if (!token || token.length > 100000 || /\s/.test(token) || !/^https?:\/\//i.test(token)) return false;
        const parsed = parseLinkText(token);
        if (parsed.kind !== 'link' || !parsed.datasetPath) return false;
        e.preventDefault();
        if (_pastedLinkAsking) return true;
        _pastedLinkAsking = true;
        (async () => {
            try {
                const preview = await _previewLink(token);
                if (!preview.ok) { _showNotification('Link on the clipboard', preview.message, 'warning'); return; }
                const choice = await _askNotification('Link on the clipboard', `${preview.line}\n${preview.where}`,
                    [{ key: 'open', label: 'Open', primary: true }, { key: 'dismiss', label: 'Dismiss' }], { type: 'info' });
                if (choice === 'open') await _openLink(preview.handle);
            } catch (error) {
                console.warn('Opening the pasted link failed:', error);
                _showNotification('Link not opened', error.message || String(error), 'error');
            } finally {
                _pastedLinkAsking = false;
            }
        })();
        return true;
    }

    /** Apply the view on the clipboard to the panel under the pointer; true if there was one to say something about. @private */
    function _pasteView(e, view) {
        if (!view) return false;
        const gd = _panelUnderPointer ? _panelUnderPointer() : null;
        if (!gd) return false;
        const target = describeTarget(gd, DataManager.getCurrentDataset());
        if (!target) return false;
        const plan = planView(view, target);
        // info: the focus toast that follows (success) stacks below it instead of replacing it
        _showNotification('', viewMessage(plan), 'info', 3000);
        applyPlan(gd, plan).catch(err => console.warn('Applying the pasted view failed:', err));
        return true;
    }

    /**
     * Initialize keyboard shortcut handlers
     * @private
     */
    function _initKeyboardShortcuts() {
        // Helper function to trigger an action on the panel the shortcut is aimed at (utils/panel-target.js)
        const _targetTile = installPanelTarget();
        // Close is never aimed by a guess: with the pointer and the focus on no panel it does nothing
        function _triggerActionOnFocusedPanel(buttonClass) {
            const tile = _targetTile({ guess: buttonClass !== 'tile-close' });
            const button = tile && tile.querySelector(`.${buttonClass}`);
            if (button) button.click();
        }

        // Helper function to check if a keyboard event matches a shortcut configuration
        function matchesShortcut(event, shortcutConfig) {
            // Check key match first (case-insensitive)
            if (event.key.toLowerCase() !== shortcutConfig.key.toLowerCase()) {
                return false;
            }
            
            // Get all modifiers from the event
            const hasModifiers = event.ctrlKey || event.altKey || event.shiftKey || event.metaKey;
            
            // Special case: if no modifiers in config, ensure no modifiers in event
            // This handles single-key shortcuts like 'n', 'w', etc.
            if (Object.keys(shortcutConfig.modifiers).length === 0) {
                return !hasModifiers;
            }
            
            // MacOS uses Command key (metaKey) for most shortcuts
            const isMac = /Mac|iPod|iPhone|iPad/.test(navigator.platform);
            
            // Check for Ctrl/Command key (treat them interchangeably on Mac)
            if (shortcutConfig.modifiers.ctrl) {
                // On Mac, treat either Ctrl or Command as matching Ctrl
                if (isMac) {
                    if (!event.ctrlKey && !event.metaKey) return false;
                } else {
                    if (!event.ctrlKey) return false;
                }
            } else if (!shortcutConfig.modifiers.meta) {
                // If Ctrl is not required (and Meta is not explicitly required),
                // ensure Ctrl/Cmd are not pressed (for single key or Alt+key shortcuts)
                if (isMac) {
                    if (event.ctrlKey || event.metaKey) return false;
                } else {
                    if (event.ctrlKey) return false;
                }
            }
            
            // Check other modifiers
            if (shortcutConfig.modifiers.alt && !event.altKey) return false;
            if (!shortcutConfig.modifiers.alt && event.altKey) return false;
            
            if (shortcutConfig.modifiers.shift && !event.shiftKey) return false;
            if (!shortcutConfig.modifiers.shift && event.shiftKey) return false;
            
            // Special case for Meta key (Command on Mac)
            if (shortcutConfig.modifiers.meta && !event.metaKey) return false;
            if (!shortcutConfig.modifiers.meta && !shortcutConfig.modifiers.ctrl && event.metaKey) return false;
            
            return true;
        }

        // Chords with a modifier work wherever the focus is, also in a text field that handles its own keys (so: in
        // the capture phase). Cmd/Ctrl+O opens the dataset browser, Cmd/Ctrl+Shift+L the Load Panel Set dialog;
        // neither opens over another dialog.
        document.addEventListener('keydown', (e) => {
            const shortcuts = Config.KEYBOARD_SHORTCUTS;
            const otherModal = document.querySelector('.modal.show:not(#dataset-browser)');
            if (matchesShortcut(e, shortcuts.OPEN_DATASET)) {
                e.preventDefault();
                if (!otherModal && !_browser.isOpen()) _showChangeDataset({ browse: true });
                else if (_browser.isOpen()) document.getElementById('dsb-search').focus();
            } else if (matchesShortcut(e, shortcuts.LOAD_SESSION)) {
                e.preventDefault();
                if (!otherModal && !_browser.isOpen()) _showLoadSessionModal();
            }
        }, true);

        document.addEventListener('keydown', (e) => {
            const shortcuts = Config.KEYBOARD_SHORTCUTS;

            // Skip if user is typing in an input field
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.isContentEditable) {
                return;
            }
            
            // Save Session
            if (matchesShortcut(e, shortcuts.SAVE_SESSION)) {
                e.preventDefault();
                _showSaveSessionModal();
                return;
            }
            
            // Refresh the dataset (the desktop app only: in a browser Ctrl+R reloads the page)
            if (document.documentElement.hasAttribute('data-desktop') && matchesShortcut(e, shortcuts.REFRESH_DATASETS)) {
                e.preventDefault();
                const refreshDatasetBtn = document.getElementById('refresh-dataset');
                if (refreshDatasetBtn) {
                    refreshDatasetBtn.click();
                }
                return;
            }
            
            // Show Help
            if (matchesShortcut(e, shortcuts.SHOW_HELP)) {
                e.preventDefault();
                _showKeyboardShortcutsHelp();
                return;
            }
            
            // New Panel
            if (matchesShortcut(e, shortcuts.NEW_PANEL)) {
                e.preventDefault();
                // Create a new selection tile or focus the existing one
                const selectionTiles = document.querySelectorAll('.tile-selector');
                if (selectionTiles.length > 0) {
                    // Focus the first selection tile
                    selectionTiles[0].scrollIntoView({ behavior: 'smooth', block: 'center' });
                } else {
                    // Create a new selection tile
                    PanelManager.updateSourcePanelSelection();
                }
                return;
            }
            
            // Close Panel, the menu with Close and delete (Shift+W)
            if (matchesShortcut(e, shortcuts.CLOSE_PANEL_MENU)) {
                e.preventDefault();
                const tile = _targetTile({ guess: false });
                const x = tile && tile.querySelector('.tile-close');
                if (x) x.dispatchEvent(new CustomEvent('az-open-menu'));
                return;
            }

            // Close Panel
            if (matchesShortcut(e, shortcuts.CLOSE_PANEL)) {
                e.preventDefault();
                _triggerActionOnFocusedPanel('tile-close');
                return;
            }
            
            // Split Horizontal
            if (matchesShortcut(e, shortcuts.SPLIT_HORIZONTAL)) {
                e.preventDefault();
                _triggerActionOnFocusedPanel('tile-split-h');
                return;
            }
            
            // Split Vertical
            if (matchesShortcut(e, shortcuts.SPLIT_VERTICAL)) {
                e.preventDefault();
                _triggerActionOnFocusedPanel('tile-split-v');
                return;
            }
            
            // Toggle Controls
            if (matchesShortcut(e, shortcuts.TOGGLE_CONTROLS)) {
                e.preventDefault();
                _triggerActionOnFocusedPanel('tile-toggle-controls');
                return;
            }
            
            // Close Modal (Escape)
            if (matchesShortcut(e, shortcuts.CLOSE_MODAL)) {
                // Only handle if there's no modal-specific handler
                if (!document.querySelector('.modal.show .modal-close-btn:focus')) {
                    const openModal = document.querySelector('.modal.show');
                    if (openModal) {
                        // Use Bootstrap's hide method on the modal
                        const modalInstance = bootstrap.Modal.getInstance(openModal);
                        if (modalInstance) {
                            modalInstance.hide();
                        }
                    }
                }
            }
        });
        
        // If in desktop mode, register additional Ctrl+key combinations for common actions
        if (!Config.KEYBOARD_SHORTCUTS.BROWSER_COMPATIBLE) {
            // Add Ctrl+key combinations for desktop/application mode
            const desktopKeys = ['n', 'w', 'h', 'v', 't'];
            const desktopActions = ['NEW_PANEL', 'CLOSE_PANEL', 'SPLIT_HORIZONTAL', 'SPLIT_VERTICAL', 'TOGGLE_CONTROLS'];
            
            desktopKeys.forEach((key, index) => {
                if (index < desktopActions.length) {
                    // Create desktop versions with Ctrl key
                    Config.KEYBOARD_SHORTCUTS[`${desktopActions[index]}_DESKTOP`] = { 
                        key: key, 
                        modifiers: { ctrl: true } 
                    };
                }
            });
        }
        
        document.addEventListener('paste', _onPaste);
        console.log('Keyboard shortcuts initialized');
    }
    
    // Public API
    return {
        init,
        // Encode the current focus + layout into a shareable deep-link URL — the
        // round-trip partner of the deep-link boot path. Exposed for a "copy
        // shareable link" affordance and for end-to-end serialization tests.
        buildShareView: _buildShareView
    };
})();

// Initialize the application when DOM is ready and all scripts are loaded
document.addEventListener('DOMContentLoaded', async () => {
    // The plots measure their text when they are drawn: the bundled font (static/css/fonts.css) is loaded first, so a plot drawn at
    // once and one drawn from a link a moment later have the same layout (a local file of 45 KB; one that fails to load is the fallback's)
    await fontsReady();
    App.init();
    // A panel's scroller hands the wheel to the page at its end (utils/wheel-handover.js)
    installWheelHandover(document.getElementById('tile-container'));
    installDatasetHeaderFit();
    
    // Register for app close events if in Electron environment
    if (window.api && typeof window.api.onWillQuit === 'function') {
        window.api.onWillQuit(async () => {
            console.log('Application closing - triggering final autosave');
            try {
                // Force immediate autosave
                await SessionManager.saveToLocalStorage();
                console.log('Final autosave completed successfully');
            } catch (e) {
                console.error('Error during final autosave:', e);
            }
        });
    }
});

// Export the module
export { App };