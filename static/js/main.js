/**
 * Main Application Module for AnnZarro
 */
import { fontsReady } from './utils/fonts.js';
import { namesFor, namesMoved, isStoreOf } from './utils/names-of-dataset.js';
import { namesArrival, namesReady } from './utils/names-notice.js';
import { notifySettle, beginWork } from './utils/settle-bus.js';
import { createHeadless, figureBrowser } from './app/headless.js';
import { recipeView, figureCarries } from './utils/recipe-view.js';
import { copyText } from './utils/clipboard.js';
import { askPolicy } from './utils/ask-policy.js';
import { PanelManager } from './panel-manager.js';
import { abortAllLoads, isAbort } from './utils/load-scope.js';
import { Config } from './config.js';
import { Policy } from './policy.js';
import { followDisplayPolicy } from './utils/display-policy.js';
import { DataManager } from './data-manager.js';
import { SessionManager } from './session-manager.js';
import {
    VIEW_SCHEMA_VERSION, encodeViewPayload, decodeViewPayload, normalizeView, newerViewMessage,
    parseDeepLinkLocation, buildDeepLinkUrl, collectTileIds, panelSetToView, closePlanPanels, panelsToAdd,
    sameDatasetPath
} from './utils/deeplink.js';
import { escapeHtml, canModify, lockReason, failureLine, authIndicator, refreshPlan, showRefresh, partialRefreshNotice, staleLayersNotice, signOut } from './utils/session-permissions.js';
import { accountLinks } from './utils/account-links.js';
import { mountNamePicker, fetchNameMatches, fetchNameIndexState, mergeScopedMatches, datasetNamesScanned } from './utils/name-picker.js';
import { NOTIFY_EVENT } from './utils/notify.js';
import { saidChanged } from './utils/cells-mark.js';
import { installHoverCopy } from './utils/hover-copy.js';
import { createShortcutHelp } from './app/shortcut-help.js';
import { installCopyControls } from './app/copy-controls.js';
import { readView, trackPointerPanel } from './utils/view-copy.js';
import { planView, viewMessage, describeTarget, applyPlan } from './utils/view-descriptor.js';
import { installPanelTarget } from './utils/panel-target.js';
import { numberedNotice, storeNoticeShown } from './utils/numbered-axes.js';
import { noticeDuration, planReplacement, joinNotices, focusOutsideSubsetNotice, fingerprintPendingNotice, errorWords } from './utils/notice-rules.js';
import { viewRequest, stepAgain } from './utils/subset-ask.js';
import { installPageGuards } from './utils/page-guards.js';
import { appRoot } from './utils/app-url.js';
import { clearSiteStorage, clearSiteStorageNow, bareUrl } from './utils/site-storage.js';
import { shouldAutoRestore, navigationType, cameFromOwnPage } from './utils/last-sessions.js';
import { goesBeyond } from './utils/autosave-document.js';
import { lastSessionElement } from './utils/last-session-card.js';
import { sameSubset, describeParts, partSpec } from './utils/subset.js';
import { holdsView, focusFromLink } from './utils/url-history.js';
import { countNoun } from './utils/coverage.js';
import { count } from './utils/count.js';
import { day, clock } from './utils/day.js';
import { SubsetControl } from './subset-dialog.js';
import { showSubsetLoading, hideSubsetLoading } from './utils/subset-loading.js';
import { wait } from './utils/wait.js';
import { registerStatusActions, setStatusTag, drawPlaceholder } from './utils/panel-surface.js';
import './utils/score-source.js';
import './utils/cell-group-source.js';
import './utils/cell-table-source.js';
import './utils/group-stat-source.js';
import { forgetGroupResults, groupSources, readGroupsAgain } from './utils/group-host.js';
import './utils/table-stat-source.js';
import { actions as sourceActions } from './utils/source-actions.js';
import { TableColumns } from './panels/table-utilities/table-columns.js';
import { canSnapshot, exportImage, setRecipeProvider } from './utils/plot-export.js';
import { overrideOnce, maxSubsetCells, resetLearned, subsetCheck, refusalText, threeDGrowth,
    grantTry, clearCrashed, grantLoad, endLoadGrant } from './utils/memory-guard-ui.js';
import { colourKind } from './utils/memory-guard.js';
import { DEFAULT_LARGE_PLOT_POINTS, estimateLoad } from './utils/subset-presets.js';
import { ASK_ABOVE_CELLS, growthVerdict, subsampleSize, primaryChoice, loadAllTries, growthLines, growthWords, heavyLink } from './utils/growth-guard.js';
import { linkConfirmTicked, setLinkConfirm, siteConfirmsLinks, shouldConfirmLink, noteAnswer, wasDeclined, linkSize, withSubsetSize } from './utils/link-confirm.js';
import { carriedRequest, intentAfterChoice, intentAfterView, loadSubsetIntent, saveSubsetIntent, preflightSpec, requestFromPreflight, noticeContext, carryNotice, lossSentences, dropSubsetSizes, halfSubset, subsetOfSize } from './utils/subset-carry.js';
import { getFixedCells } from './panels/table-utilities/panel-tracker.js';
import { NOT_SHOWN } from './panels/plot-utilities/panel-ui-update.js';
import {
    compareStores, describeComparison, versionNotice, orderCandidates, offeredCandidates, offerWords, outsideWords, listedAs,
    savedStoreOf, storeName, hasDataTier
} from './utils/view-store.js';
import { probeStore, prewarmStore, appVersion, knownStore } from './utils/store-identity.js';
import { RECENT_LIMIT, basename } from './utils/dataset-picker.js';
import { DatasetState, documentTitle, isUserSource } from './utils/dataset-state.js';
import { loadRecents, recordRecent, userKey, lookupPaths, recentEntries } from './utils/dataset-recents.js';
import { convenienceStorage, persistentConvenience } from './utils/convenience-storage.js';
import { createFormatFact } from './utils/dataset-format-fact.js';
import { structureIfKnown } from './app/structure-known.js';
import { installOpenCancel } from './app/open-cancel.js';
import { createReadyOpener } from './app/open-when-ready.js';
import { createDatasetBrowser } from './utils/dataset-browser.js';
import { sayCopied } from './utils/copied-mark.js';
import { createListingCache } from './utils/dataset-listing-cache.js';
import { initAboutDialog } from './utils/about-dialog.js';
import { isDesktop, applyHostWords, hw } from './utils/host-words.js';
import { pageEntries } from './app/page-bridge.js';
import { firstDatasetChoice, keysUsedByPanels, isRemote } from './utils/dataset-browser-model.js';
import { loadPins, togglePin } from './utils/dataset-pins.js';
import { mountDatasetButton, backOffer } from './utils/dataset-button.js';
import { mountDatasetInfo } from './utils/dataset-info-dialog.js';
import { defaultHierarchy } from './utils/deeplink.js';
import * as LoadProgress from './utils/load-progress.js';
import { carried, closedPanelsOfView, mergeClosedPlans, reconcileClosed } from './utils/closed-restore.js';
import { TableResolver } from './panels/table-utilities/table-background.js';
import { aWhile, payOwed } from './app/owed-cells.js';
import { stepHasItsDataset } from './app/refresh-in-step.js';
import { createViewHistory } from './app/view-history.js';
import { installWheelHandover } from './utils/wheel-handover.js';
import { installDatasetHeaderFit } from './utils/header-fit.js';
import { datasetLabel, truncateDatasetLabel } from './utils/dataset-label.js';
import { parseLinkText, LINK_MESSAGES, portableLink, recentsNamed, linkPanels, isAbsoluteLocalPath } from './utils/portable-link.js';
import { createOpenLinkDialog } from './utils/open-link.js';
import { pasteSettings, matchRules, resolveDataset, resolveDatasetPath, isTextTarget, storeBase } from './utils/paste-focus.js';
import { mountThemeToggle } from './utils/theme-toggle.js';
import { MODEBAR_REMOVE } from './utils/plot-theme.js';
import { startDesktopFrame } from './utils/desktop-frame.js';
import { keepLast } from './utils/site-footer.js';
import { panelSetDateText } from './utils/panelset-date.js';
import { createLoadActions, createDatasetBadge, createStyleBadge, setLoadHelp } from './panelset-load-ui.js';
import { markDatasetUnavailable, clearDatasetUnavailable, notAvailableText, notAvailableWords, UNAVAILABLE_TITLE } from './utils/no-dataset-screen.js';
import { vendorProblem } from './utils/vendor-check.js';
import { refusedNameText, overwriteTargets, overwriteQuestion } from './utils/panel-set-name.js';
import { panelIconStrip } from './ui/panel-entry.js';
import { dialogNote, askInCard } from './ui/card-dialog.js';
import { showDatasetSets, setDatasetSetApplier } from './dataset-sets-section.js';
import { createPlaces } from './load-places.js';
import { createSaveDestination } from './save-destination.js';
import { setPlaceFacts, getPlaceFacts, currentPlaceTexts, currentCardTexts } from './utils/place-facts.js';
import { YOURS, savedNoticeFor } from './utils/set-places.js';
import { createSaveInDataset } from './save-in-dataset.js';
import { BACK_SENTENCE, withBackHint, withoutEntry } from './utils/back-hint.js';
import { fillLinkCard } from './link-card.js';
import { offerWanted, prepareOffer, OFFER_DIALOG, OFFER_OPENED } from './dataset-offer.js';
import { createWriteFlagUi } from './write-flag-ui.js';
import { createOfferTicks, createDatasetSetsClient } from './utils/dataset-sets.js';
import { armSetPanels, disarmSetPanels } from './ui/set-panels.js';
import { ownNavigation } from './utils/own-navigation.js'; import { createEveryCell, keptAPart, keptWords, nameEveryCell } from './app/every-cell.js';
import { createArrival, adoptViewStyle, once } from './app/view-arrival.js';
import './utils/webgl-blocked.js';
import './utils/dialog-close.js';
import {
    loadSessionStylesFrom, saveSessionStylesTo, viewStyleChange, styleSummary, isStyleOnly
} from './utils/session-style.js';
import { refuseSave, restyleDefaultPlots } from './panels/plot-utilities/plot-aesthetics-menu.js';

const App = (function() {
    // Private variables
    let _isInitialized = false;
    let _closeAllAsking = false; // the Close all question is open
    let _sessionModal = null;

    /** Close the panel-set dialog (utils/dialog-close.js: also while it is still fading in). @private */
    function _hideSessionModal() {
        if (_sessionModal) _sessionModal.hide();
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

            // When the login expires mid-session, go to the login page and come back to this dataset and view; when
            // the server is updated under this tab, say so (utils/session-expiry.js, utils/build-watch.js)
            installPageGuards({
                root: appRoot(), placesOf: DataManager.placesOf,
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
            Policy.onChange(() => { _loadAuthIndicator(); });   // dataset.refresh may change under an open tab

            // System / Light / Dark; the plots follow it (utils/plot-theme.js)
            const themeHost = document.getElementById('theme-toggle');
            if (themeHost) mountThemeToggle(themeHost);
            // Desktop app on Windows: the window controls take the header's colours
            startDesktopFrame();

            // A link names its dataset and panels: say so now, before the policy, the listings and the
            // store are read (that can take seconds on a slow disk), with each tile named where it will be
            // what the user does from here on is noted, even before the address follows the view (the opening view's entry)
            _history.watchActions();
            const earlyLink = await _parseDeepLink();
            let linkLoad = earlyLink ? _beginLinkLoad(earlyLink) : null;
            
            // Check for autosave session before initializing panel manager.
            //
            // Parse the deep-link up front: a deep-link (?dataset_path=...#view=...)
            // takes precedence over the autosave session, so when one is present we
            // must NOT show the "restoring previous panel set" line. That line
            // is only ever cleared as a side effect of a panel being created, so a
            // bare ?dataset_path (no view) — or a view that fails to materialize —
            // would otherwise pin it forever. With the line suppressed, a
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
            followDisplayPolicy(Policy, Config.DEFAULTS);      // the site's point style defaults (Plot display on the Settings page)
            // A reload of the tab (or Back/Forward to it) carries on where it was; a
            // fresh visit to the bare address (a new tab, the address typed, a
            // bookmark) is a clean start: no dataset and the server's default subset
            // Coming back from the admin or account pages by their link back is the
            // way back to the same view, as the browser's Back button is
            let navigation = navigationType(window.performance);
            if (navigation === 'navigate' && cameFromOwnPage(document.referrer, window.location.origin, appRoot())) {
                navigation = 'back_forward';
            }
            _bootNavigation.type = navigation;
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
            await SessionManager.initLastSessions();
            _refreshPlaceFacts().catch(() => {});      // the words of the panel set lists: this server or this computer, who sees what
            const autosave = SessionManager.autoRestoreCandidate({ navigation });
            let deepLink = earlyLink;
            // nothing is opened by itself after a session that did not finish: the welcome screen offers it
            let holdBack = SessionManager.startHeldBack(autosave);
            if (deepLink && deepLink.view && SessionManager.linkDidNotFinishHere()) {
                holdBack = true;
                // the reload of a tab that ended while it drew this view: it is
                // offered first on the welcome screen instead (Restore)
                console.warn('The view in the address did not finish loading last time; it is not drawn by itself.');
                const { datasetPath } = deepLink, view = _history.keptOver(deepLink, navigation) || deepLink.view;      // with the change the address did not have yet
                const kept = SessionManager.lastSessions().some(({ session }) => [session.dataset, ((session.view || {}).store || {}).abs].includes(datasetPath) && holdsView(session.view, view));
                if (!kept) SessionManager.offerLink({ view, datasetPath, name: storeName(datasetPath), unfinished: true });
                if (linkLoad !== null) { LoadProgress.end(linkLoad); linkLoad = null; }
                for (const state of [{ ...history.state, azHeld: _history.holdAddress(deepLink) }, history.state]) try { ownNavigation(() => history.replaceState(state, '', bareUrl(window.location))); break; } catch { /* a view too large for the entry; a sandboxed frame */ }
                deepLink = null;
            }
            // ui.autosave.auto_restore (utils/last-sessions.js): by default only a
            // reload of the tab restores the autosave; a fresh visit lists it first
            const hasAutosave = !!autosave && !deepLink && !holdBack
                && shouldAutoRestore({ mode: Config.AUTOSAVE.AUTO_RESTORE, navigation });

            // Initialize panel manager with autosave information
            // The site footer stays the page's last row, under the panels
            keepLast(document.getElementById('tile-container'), document.getElementById('site-footer'));
            PanelManager.init('tile-container', { hasAutosave });
            _opener.ready();

            // The open dataset turning unreadable (a revoked grant, a removed store)
            DataManager.setDatasetGoneHandler(_datasetGone);
            // The previous dataset's panel loads (an axis change, a recolour, a refresh) end when the new dataset's structure is
            // in, not when its panels are told: they would otherwise read and decode what nothing will draw
            DataManager.setReadAgainHandler(forgetGroupResults, readGroupsAgain);
            DataManager.setDatasetLeavingHandler(() => {
                if ([_owed.cells, PanelManager.abortUpdates(), abortAllLoads('Dataset changed')].some(Boolean)) _panelLoadsEnded = true;
                _owed.cells = false;
            });

            // Loading a panel set restores its whole view through _applyView
            SessionManager.setViewApplier(_applyPanelSet);
            setDatasetSetApplier(_applyPanelSet);
            SessionManager.setPanelSetHelpers({ status: _panelSetStatus, chooseDataset: _chooseDatasetForSet });

            // Every exported figure carries its recipe; `annzarro export`
            // drives the same export through window.annzarroExport
            setRecipeProvider(_figureRecipe);
            _installExportHooks();

            // Notices raised by modules that cannot import main.js (utils/notify.js)
            document.addEventListener(NOTIFY_EVENT, (e) => {
                const { title, message, type, duration, action } = e.detail || {};
                const shown = _showNotification(title || '', message || '', type || 'warning', duration, action);
                e.detail.close = () => _removeNotification(shown);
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
                    _history.holdAddress(deepLink);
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
            // The view is saved as the page is left; before the first one stands only where the user changed what the address holds
            window.addEventListener('beforeunload', () => { if (_isInitialized || goesBeyond()) SessionManager.saveToLocalStorage(); });
            _history.noteBootTarget(deepLink, navigation);
            if (deepLink) {
                // Materialize the shared view. Guard against a throwing or empty
                // apply: on ANY failure, or a deep-link that opens no panels, fall
                // back to the Welcome screen rather than leaving the line up.
                LoadProgress.setSkeletonStatus('Looking for the dataset…');
                try {
                    if ((await _applyDeepLink(deepLink, { what: 'link', retry: () => window.location.reload() }))?.failed) { _history.noteBootTarget(null); _history.holdAddress(); }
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
                // opened last (if the server says it may still be read), as a document app does; its
                // further windows, and one a file is about to open in, start on Welcome.
                const desktop = isDesktop();
                const stays = desktop && window.api && window.api.opensLast && !(await window.api.opensLast());
                const first = stays ? null : firstDatasetChoice(desktop ? await _recentLookup() : [], datasets);
                if (first) await DatasetState.open(first, { source: 'default' });
            } else if (hasAutosave) {
                // Genuine autosave restore. If it throws or restores zero panels,
                // don't hang on the line — drop back to the Welcome screen.
                try {
                    await SessionManager.loadSession(Config.AUTOSAVE.SESSION_NAME);
                } catch (error) {
                    console.error('Autosave restore failed:', error);
                }
                PanelManager.ensureWelcomeFallback();
            }

            // From here the address bar follows the view (app/view-history.js)
            _history.start();

            // Start autosave functionality if enabled in config
            if (Config.AUTOSAVE.ENABLED) {
                SessionManager.startAutosave();
            }
            
            _isInitialized = true;
            _bootNavigation.type = 'navigate';          // the start-up is over: the page's own opens are no history
        } catch (error) {
            console.error('Error initializing application:', error);
            _showNotification('AnnZarro did not start', error.message, 'error');
        } finally {
            // a start-up that failed before the applier was set: the loads waiting for it go on (closed panels)
            SessionManager.startupEnded();
            _opener.ready();
            _starting = false; _bootDone();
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

    let _bootDone = () => {}, _starting = true;       // _starting: until the start-up has ended, well or not
    const _booted = new Promise(resolve => { _bootDone = resolve; });
    // a click on the dataset button, Ctrl/Cmd+O or the desktop menu before the app started opens the browser, once, now
    const _opener = createReadyOpener((options) => _showChangeDataset({ browse: true, ...options }));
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
        installOpenCancel({
            state: DatasetState,
            supersede: _supersedeOpen,
            loading: () => _currentLoadingAbortController,
            reopenBrowser: () => _showChangeDataset()
        });
        DatasetState.subscribe(_followDatasetState);
        window.annzarro = Object.assign(window.annzarro || {}, {
            ready: _booted,
            ...pageEntries({ shortcuts: _showKeyboardShortcutsHelp, panels: PanelManager, policy: Policy, sessions: SessionManager, autosave: Config.AUTOSAVE, history: () => _history, shareUrl: () => _buildShareView() }),   // run, leave, viewUrl (app/page-bridge.js)
            getDataset: () => DatasetState.get(),
            // the dataset browser, for the desktop app's menu and the welcome screen
            openBrowser: (options = {}) => _opener.request(options),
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
                _history.writeNow();
            }
        }
        // the desktop app follows the dataset (proxy icon, recent documents), whoever opened it
        if (window.api && typeof window.api.datasetOpened === 'function'
            && (previous === null || state.status !== previous.status || state.path !== previous.path)) {
            if (state.status === 'open' && state.path && !isRemote(state.path)) window.api.datasetOpened(state.path);
            else if (state.status === 'none') window.api.datasetOpened(null);
        }
        // an open that something else started (the desktop app's menu or a drop) ends the browser; the page's own open as it starts does not
        if (!_starting && _browser.isOpen() && state.status === 'opening' && !(previous && previous.path === state.path && previous.status === 'opening')) _browser.close();
    }

    /** Share link needs a dataset: without one the button is off and says why, instead of a notice after the click. @private */
    let _shareTitle = null;
    function _shareFollows(state) {
        const button = document.getElementById('btn-share-link');
        if (!button) return;
        if (_shareTitle === null) _shareTitle = button.title;
        const none = !state.path;
        button.disabled = none;
        button.title = none ? 'Open a dataset first' : _shareTitle;
    }

    const _showFormatOf = createFormatFact(Config.API.DATASET_DETAILS);      // the format in the dataset bar (utils/dataset-format-fact.js)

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
                view = focusFromLink(normalizeView(await decodeViewPayload(parts.payload)));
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
    async function _buildShareView(datasetPath, view = SessionManager.captureView()) {      // the same capture a saved panel set stores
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
     * Header "Share link" handler: build the link for the current view and copy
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
            const settled = await SessionManager.settledView();
            if (!settled.complete) _noticeFingerprintPending('link');
            link = await _buildShareView(datasetPath, settled.view);
        } catch (error) {
            console.error('Building share link failed:', error);
            _showNotification('Share link failed', error.message || 'Could not encode this view.', 'error');
            return;
        }

        _noteLongLink(link.length);
        try {
            if (!await copyText(link)) throw new Error('copy not allowed');
            fallback.hidden = true;
            sayCopied(button);
        } catch (error) {
            console.debug('Clipboard unavailable, showing share link inline:', error);
            field.value = link;
            fallback.hidden = false;
            field.focus();   // selects it all, start in view (see _selectShowingStart)
        }
    }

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
            return { ok: true, panelSet: true, line: 'A panel set.', where: `It opens in the Load panel set dialog, as ${hw.uploadedFile} does.` };
        }
        let view = null;
        if (parsed.payload) {
            try {
                view = focusFromLink(normalizeView(await decodeViewPayload(parsed.payload)));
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
    async function _linkResult({ datasetPath: target, view, host, title = null, stored = null }) {
        const located = await _locateForCard({ datasetPath: target, view });
        const tiles = view && view.layout ? collectTileIds(view.layout.hierarchy).length : 0;
        const name = title || (view && view.store && view.store.name) || storeName(target);
        const here = hw.here;
        // the one-line summary: the card says all of it; the notice of a link pasted outside a field has no card and says this
        const closed = linkPanels(view).filter(p => p.config._closed).length;
        const line = [name, `${tiles} open, ${closed} closed`, view && view.annzarro ? `saved with AnnZarro ${view.annzarro}` : null,
            stored ? `stored in ${stored}` : null, host && host !== window.location.host ? `from ${host}` : null].filter(Boolean).join(' \u00b7 ');
        return {
            ok: true,
            line,
            where: located.path ? `${isRemote(target) ? 'The address answers' : `On ${here}`}${_differs(located) ? ', with other cells or genes than the link was made for' : ''}.`
                : [located.failed ? `${target} could not be opened: ${located.failed.error}` : located.outside ? `${outsideWords(target, located.outside)}: you will choose the dataset.` : `Not on ${here}: you will choose a dataset.`,
                    located.offers && located.offers.length ? offerWords(located.offers) : ''].filter(Boolean).join('\n'),
            handle: { datasetPath: target, view, host, tiles },
            details: (card) => fillLinkCard(card, { datasetPath: target, view, host, name, stored }, { panelSetStatus: _panelSetStatus, locateForCard: _locateForCard, linkAssess: _linkAssess })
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
        // the card was a memory block that the user opened anyway: the plots it draws pass the guard once each, 2D, without a second question (`grant`: given with the view, gone with it)
        endLoadGrant();
        let plan = { datasetPath, view: view || { v: VIEW_SCHEMA_VERSION }, closedPanels: choice.closed || [] };
        const tiles = view && view.layout ? collectTileIds(view.layout.hierarchy).length : 0;
        const tooMany = tiles > OPEN_LINK_MAX_PANELS;
        if (tooMany) plan = closePlanPanels(plan);
        const stepped = _history.steps(), located = await _locateStore(datasetPath, plan.view);
        if (stepped !== _history.steps()) return;     // a Back meanwhile: they went on
        const pushed = await _history.begin({ path: located.path ? _labelOf(located.path) : '', view: plan.view, label: choice.label || 'open link' });     // the pending change is its own entry, then the link's: both exist at once, not once its load has settled
        if (pushed === null) return;     // a Back meanwhile ended it
        const at = _history.position();
        const incoming = new Set([
            ...(plan.view && plan.view.layout ? collectTileIds(plan.view.layout.hierarchy) : []),
            ...plan.closedPanels.map(p => p.id).filter(Boolean)
        ]);
        if (!view) _requestKeptSize();
        const applied = await _applyView({ datasetPath, view: plan.view }, { located, grant: choice.grant, closedPanels: plan.closedPanels, onArrive: () => SessionManager.makeRoom(incoming), what: 'link', retry: () => _openLink({ datasetPath, view: linkView, host }, choice) });
        if (applied && applied.status === 'cancelled') return applied.failed && _history.takeBack(pushed, at);
        PanelManager.updateSourcePanelSelection();
        PanelManager.ensureWelcomeFallback();
        const where = hw.onHere;
        const from = host && host !== window.location.host ? `Link from ${host} opened ${where}.` : `Link opened ${where}.`;
        const extra = tooMany ? ` It has ${tiles} panels, so they are listed closed; reopen the ones you want.` : keptAPart(pushed) ? ` ${keptWords('link')}` : '';
        const told = choice.notice ? `${choice.notice.message}${extra}` : `${from} ${BACK_SENTENCE}${extra}`;
        _showNotification(choice.notice ? choice.notice.title : 'Link opened', await withBackHint(applied && applied.status === 'no-data' && !pushed ? withoutEntry(told) : told), 'info', ...(keptAPart(pushed) ? [0, _everyCell.button()] : []));
        _history.soon();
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

    /** A pasted panel set: the Load panel set dialog in its upload view, with the set's own card (as for an uploaded file). @private */
    async function _showPastedPanelSet(text) {
        await _showLoadSessionModal();
        document.getElementById('session-modal').dataset.uploadMode = 'true';
        const name = 'Pasted panel set.json';
        const display = document.getElementById('file-name-display');
        if (display) { display.textContent = name; display.classList.add('has-file'); }
        await _showUploadCard(new File([text], name, { type: 'application/json' }));
    }

    let _openLinkDialog = null;
    /** The dialog's "Ask before opening a link from the address bar": this browser's tick, where an address bar exists (not the desktop app). @private */
    const _linkConfirmSettings = {
        get available() { return !isDesktop(); },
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
            navigation, hasView: true, ticked: linkConfirmTicked(window.localStorage), declined: wasDeclined(window.sessionStorage, link.view),
            siteAsks: siteConfirmsLinks(Config.DEFAULTS.CONFIRM_LINKS), heavy: assessed.heavy
        });
        if (!wanted) return { ask: false };
        if (onAsk) onAsk();
        const result = await _linkResult({ datasetPath: link.datasetPath, view: link.view, host: null });
        const answer = await _linkDialog().ask(result);
        noteAnswer(window, answer, link.view);
        endLoadGrant();
        if (answer.pick === 'open' && answer.grant) grantLoad(answer.grant);
        const view = answer.pick === 'sample' && answer.size ? withSubsetSize(link.view, answer.size, _linkDefaults().seed || 0) : link.view;
        return { ask: true, pick: answer.pick === 'cancel' ? 'cancel' : 'open', view };
    }


    /**
     * Links over this many characters get a note. Chat and email programs commonly cut links between 2,000 and
     * 8,000 characters; measured, a view with one signature is about 3,400 characters at 500 gene symbols and 12,000
     * at 2,000. The copy is never blocked.
     */
    const LONG_LINK_CHARS = 8000;

    /** The note under Share link: how long the link is, and the way to share a large gene list reliably. @private */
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
        } catch {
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
    async function _applyDeepLink(deepLink, options = {}) {
        // a link without a view (the address of a tab with no panel open, say)
        // opens on the tab's subset size, as the startup open does
        if (!deepLink.view) _requestKeptSize();
        return _applyView(deepLink, options);
    }

    /** The address follows the view, and Back and Forward step through the views it recorded (app/view-history.js, app/history-apply.js). @private */
    const _history = createViewHistory({
        labelOf: _labelOf, parseLink: _parseDeepLink, applyLink: (link, onArrive) => _applyDeepLink(link, { returning: true, onArrive, retry: stepAgain() }), adoptStyle: _adoptViewStyle, reconcileClosed: _reconcileClosedPanels,
        applyConstants: _applyConstants, notify: _showNotification, isLoadingDataset: () => _isLoadingDataset, noDataView: () => !!_noDataView,
        openPath: () => _lastLoadedDatasetPath || DataManager.getCurrentDataset(),
        endDatasetLoad: _endDatasetLoad,
        // a history step ends the views and loads in flight: panel reads, dataset reads, a subset change
        supersedeLoads: (why) => { const cut = _leaving.shows > 0; _supersedeViews(); if (PanelManager.abortUpdates() || cut) _owed.cells = true; abortAllLoads(why); _cancelSubsetChange(); return cut; },
        leaveQuestion: () => { if (_leaving.asks === _viewEpoch) _supersedeViews(); _subsetCancelledSeq = _subsetRequestSeq; }      // a further step: cells asked for before it, still waiting for the dataset, are left too
    });

    /**
     * Load a dataset, then restore a view on it: focus constants, then the
     * layout tree (or the legacy flat panel list). Shared by deep links and
     * loaded panel sets, so both restore exactly the same way.
     * @param {{datasetPath: string, view: Object|null}} target
     * @param {{exact?: boolean, located?: Object, trust?: boolean, returning?: boolean}} [opts] - returning: a step of the history shows it (_returning); trust:
     *   the user chose this store (a Load button): cells or genes that differ
     *   are said in a notice, not asked about first
     * @private
     */
    async function _applyView(target, options = {}) {
        // the restore marker stands until every panel is drawn (session-manager.js)
        SessionManager.beginRestore('view');
        // a newer view, or the user choosing a dataset, ends this one (see _viewSuperseded)
        const epoch = _supersedeViews();
        _returning = options.returning ? target : null;
        // left: over at once, whatever it still waits for (a store that is looked for, a question), or no change made after it would get an entry
        let grant = options.grant;
        const left = new Promise((resolve) => { _leaving.view = () => { if (grant) endLoadGrant(); resolve(_superseded); }; });
        if (grant) grantLoad(grant);
        try {
            return await Promise.race([_applyViewNow(target, { ...options, epoch, left }), left]);
        } finally {
            grant = 0;
            if (_returning === target) _returning = null;
            if (_leaving.shows === epoch) _leaving.shows = 0; SessionManager.endRestore();
        }
    }
    // The view Back, Undo or Forward is putting on screen, until it stands. Its panels are the user's own and closed meanwhile: a dataset
    // chosen before they are back opens with them, as it does with the panels on screen. (A link's panels are dropped: they never were the user's.)
    let _returning = null;

    /** Open the view a history step was bringing back on the dataset the user chose instead; its cells and its store are those of the dataset left. @private */
    function _openReturning(datasetPath, carried) {
        let view = _returning.view;
        if (_labelOf(datasetPath) !== _labelOf(_returning.datasetPath)) {
            view = { ...view };
            delete view.store;
            delete view.subset;
        }
        _endDatasetLoad();      // before the cells are asked for: the load of the step must not take them
        if (carried) DataManager.setSubsetRequest(carried.request);
        else _requestKeptSize();
        return _applyView({ datasetPath, view }, { exact: true, returning: true, onArrive: () => SessionManager.makeRoom() });
    }
    function _adoptViewStyle(view) { adoptViewStyle(view, restyleDefaultPlots); }
    /**
     * The focus a view records: gene, cell (with the dataset rows it knows
     * them by) and species. Shared by opening a view and stepping the history.
     * @private
     */
    async function _applyConstants(constants, datasetPath, own = true) {
        if (constants.focusedGene) {
            DataManager.setFocusedGene(constants.focusedGene, false, true);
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
                DataManager.setFocusedCell(constants.focusedCell, false, true);
                if (cell && !cell.shown && cell.row !== null) _noticeFocusOutside(constants.focusedCell);
            }
        }
        // the species of another dataset is not this one's: the panel finds it, or says that it is not checked
        if (constants.taxonomyId && own) {
            DataManager.setTaxonomyId(constants.taxonomyId,
                { source: constants.taxonomySource === 'inferred' ? 'inferred' : 'explicit', byPage: true });
        }
    }
    // Counts the views being applied and the datasets the user chose. A view that finds the count moved
    // on after an await was overtaken: it builds nothing more (no late panels on the wrong dataset).
    let _viewEpoch = 0;
    const _leaving = { view: () => {}, asks: 0, shows: 0 };      // `view()`: the view being applied is left; `asks`: the epoch of the one whose question stands; `shows`: of the one that has replaced the screen, till its panels stand
    function _supersedeViews() { _leaving.view(); return ++_viewEpoch; }   // ends the views being applied (their `gone()` turns true); the epoch of the one that takes over
    const _superseded = { status: 'cancelled', message: 'Another dataset or view was opened first.' };
    const _arrival = createArrival({ currentDataset: () => DataManager.getCurrentDataset(), loading: (path) => (_isLoadingDataset && _lastLoadedDatasetPath === path ? _datasetLoadDone : null) });

    /** The dataset whose names the panels on the page use now (names-of-dataset.js). */
    let _namesDataset = null;

    /** The settings of a view and of closed panels, saved on dataset `from`, for dataset `to`. */
    function _withNamesFor({ view, closedPanels = [] }, from, to) {
        const one = (config) => namesFor(namesMoved(config, from), from, to);
        const all = (configs) => Object.fromEntries(Object.entries(configs).map(([id, c]) => [id, one(c)]));
        const next = { ...view };
        if (view.layout && view.layout.panelConfigs) next.layout = { ...view.layout, panelConfigs: all(view.layout.panelConfigs) };
        if (Array.isArray(view.panels)) next.panels = view.panels.map(p => (p && p.config ? { ...p, config: one(p.config) } : p));
        namesArrival();
        return { view: next, closedPanels: closedPanels.map(p => (p && p.config ? { ...p, config: one(p.config) } : p)) };
    }

    /** The panels on the page, open and closed, for the dataset that opened. */
    function _namesForSwitch(to) {
        const from = _namesDataset;
        _namesDataset = to;
        if (!from || from === to) return;
        namesArrival();
        for (const panel of PanelManager.getAllPanels()) {
            const config = panel.getConfig ? panel.getConfig() : null;
            const next = namesFor(config, from, to);
            if (next !== config) (panel.setConfig || panel.updateConfig)(next);
        }
    }

    async function _applyViewNow({ datasetPath, view }, { exact = false, located = null, trust = false, epoch = _viewEpoch, closedPanels = [], onArrive = null, what = 'view', retry = null, left = null, picked = false } = {}) {
        const gone = () => epoch !== _viewEpoch;
        const enter = once(() => { _leaving.shows = epoch; _owed.cells = false; _arrival.release(); if (onArrive) onArrive(); _adoptViewStyle(view); });     // what replaces the screen: when the dataset is in, at once for a view shown without it
        // Where the view's store is here: its path, the path relative to the
        // data directory. Not found: the layout opens without data.
        located = located || await _locateStore(datasetPath, view, { exact });
        if (gone()) return _superseded;
        if (!located.path) {
            enter();
            await _applyViewWithoutData(view, located, () => {
                if (!view) _requestKeptSize();
                return _applyView({ datasetPath, view }, { exact, trust, what, retry, picked }).then(() => PanelManager.ensureWelcomeFallback());
            }, gone);
            return { status: 'no-data', message: `${located.missing || datasetPath} ${located.failed ? 'could not be opened' : 'was not found'}` };
        }
        const savedFp = located.saved ? located.saved.fp : null;
        const cmp = compareStores(savedFp, located.probe.fingerprint);
        const said = describeComparison(cmp, located.path);
        if (said && said.strong && !trust) {
            // Open the layout without data while the user decides
            enter();
            await _applyViewWithoutData(view, { ...located, differs: true, missing: located.path }, null, gone);
            if (gone()) return _superseded;
            if (_sessionModal) _hideSessionModal();
            const asked = {};
            _leaving.asks = epoch; _history.asks(true);
            if (left) left.then(() => asked.cancel?.());
            const choice = await _askNotification(said.title, said.message, [{ key: 'open', label: 'Open anyway', primary: true },
                { key: 'change', label: 'Change dataset' }, { key: 'none', label: 'Keep without data' }], { handle: asked });
            if (gone()) return _superseded;
            _leaving.asks = 0;
            if (choice === 'change') {
                _showChangeDataset();
                return { status: 'no-data', message: 'The store differs; choose a dataset' };
            }
            if (choice !== 'open') return { status: 'no-data', message: 'The store differs; opened without data' };
            picked = picked || (what !== 'panel set' && cmp.saved.n_obs !== cmp.current.n_obs);      // the link's card counted the cells of the dataset it names
        }
        if (picked && view && view.subset === null) {      // the dataset was found or picked after the view was looked at: many cells are asked for now
            _leaving.asks = epoch; _history.asks(true);
            view = (await _everyCell.planned({ view }, { located, picked, left, still: () => !gone() }) || {}).view;
            if (gone()) return _superseded;
            _leaving.asks = 0; if (!view) { _showNotification('Cells not loaded', 'The layout is open without data. Choose a dataset, or reload the page.'); return { status: 'no-data', message: 'The cells were not loaded' }; }
        }
        _history.asks(false);
        datasetPath = located.path;
        // A store of the data directory is named as the listing (and so the
        // dropdown) names it, whichever spelling reached here: the server's
        // path for it, or the path relative to the data directory
        // (rel_path, as a share link or saved set records it).
        datasetPath = await _listedPathFor(datasetPath, located.probe && located.probe.relPath);
        if (gone()) return _superseded;
        // 0. The cells the view shows (null: every cell of what opens). One that names none keeps an open dataset's subset (a new one: its default); another subset reloads it.
        const own = !located.saved || isStoreOf(located.saved, datasetPath, located.probe && located.probe.relPath), subset = view && 'subset' in view ? view.subset : undefined;
        if (subset !== undefined) {
            const open = datasetPath === _lastLoadedDatasetPath && !_isLoadingDataset;
            const current = DataManager.getSubset();
            if (!open || !sameSubset(current ? current.subset : null, subset)) {
                DataManager.setSubsetRequest(viewRequest(subset, what, retry || (() => _applyView({ datasetPath, view }, { exact: true }))));
                _lastLoadedDatasetPath = null;
            }
        }

        // 1. Load the dataset through the normal (non-silent) path so selectors
        //    and dataset info populate exactly as a manual selection would.
        const arrived = await _arrival.open(datasetPath, () => DatasetState.open(datasetPath, { source: 'view' }), () => { enter(); _leaveNoDataMode(); }, gone);
        if (gone()) return _superseded;
        if (!arrived) {      // the load has said why; nothing of this view was applied
            DataManager.setSubsetRequest('auto'); endLoadGrant();
            return { status: 'cancelled', failed: true, message: `${datasetPath} was not opened` };
        }
        // the filter this view shows is the one the next switch carries, as if it had been applied by hand
        if (subset) _keepViewFilter(subset);

        if (view) {
            // 2. Restore the focused gene (drives highlighting + the gene selector), the cell, the species.
            const of = located.saved ? located.saved.abs || located.saved.path : datasetPath;
            await _applyConstants(view.constants || {}, datasetPath, own);
            if (gone()) return _superseded;
            ({ view, closedPanels } = _withNamesFor({ view, closedPanels }, own ? datasetPath : of, datasetPath));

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
        if (gone()) return _superseded;     // overtaken while the panels were built (a history step, another dataset): nothing to say about itself
        _afterViewOpened(view, located, cmp, trust && said ? { ...said, strong: false } : said);
        namesReady();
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
        const { add, replace } = reconcileClosed(closedPanelsOfView(view, can, carried.anew()).closed, PanelManager.panelStates());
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
        const planned = mergeClosedPlans(closedPanelsOfView(view, can, carried.anew()).closed, extra, can, carried);
        return PanelManager.restoreClosedPanels(planned);
    }

    // ── Where a view's store is, and a view without one ───────────────────

    /** A view open without data: {view, saved, missing}; null otherwise. */
    let _noDataView = null;

    /**
     * Find the store a view names on this server.
     *
     * In order: the path as given (a relative name resolves in the data
     * directory, server side), the listed store that path names in another
     * spelling. A store anywhere else is another store: one with the same
     * name or the same cells and genes (the fingerprint compares names, not
     * numbers) is offered (`offers`: of the data directory, the path the view
     * recorded, the opener's Recent list, the absolute path the store had
     * where it was saved), never opened by itself. A path the server refuses
     * (outside the data directory, server.arbitrary_paths) is never opened.
     * @param {string|null} datasetPath
     * @param {Object|null} view
     * @param {{exact?: boolean}} [opts] - exact: only this path (the user chose it)
     * @returns {Promise<{path: string|null, probe?: Object, saved: Object|null,
     *           missing?: string, refused?: Object, failed?: Object, offers?: Array<{path: string, match: string}>}>}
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
        const missing = datasetPath || (saved && saved.path) || null;
        const address = isRemote(missing);
        // A view with the cells-and-genes tier waits up to 1 s for the
        // store's (a small store's takes milliseconds; a large one's is
        // compared later, in the background: _verifyCellsLater)
        // A large store (over 2M cells) is not hashed at open: that would
        // compete with the first data requests; it is compared later too.
        const wait = savedHasData(saved) && !(saved.fp.n_obs > 2e6) ? 1 : 0;
        const probe = await probeStore(missing, { wait });
        // A copied link names a store outside the data directory by its file name alone (utils/portable-link.js): the one of that name
        // here is offered like any other, whatever its fingerprint
        const mark = probe.ok && !exact && !address && saved ? saved.outside : undefined;
        const outside = mark === true ? 'outside'
            : mark === false && !probe.relPath && !isAbsoluteLocalPath(missing) && !await _isRestricted() ? 'start' : null;
        if (probe.ok && !outside) return { path: probe.path || missing, probe, saved };
        const at = { path: missing, ...probe };
        const refused = !address && probe.httpStatus === 403 ? at : null;
        const failed = !probe.ok && !refused && (address || probe.reason !== 'not_found') ? at : null;
        if (!saved || exact || (failed && !address)) return { path: null, saved, missing, refused, failed };

        const candidates = outside ? [] : await _storeCandidates(saved);
        const listed = address ? null : listedAs(candidates, missing);
        if (listed) {
            const here = await probeStore(listed.path, { wait });
            if (here.ok) return { path: here.path || listed.path, probe: here, saved };
        }
        const offers = offeredCandidates(candidates).filter(e => e !== listed).map(e => ({ path: e.path, rel: e.rel_path, match: e.match === 'same' || e.match === 'fields' ? 'cells' : 'name' }));
        if (outside) {
            const cmp = compareStores(saved.fp, probe.fingerprint);
            offers.push({ path: probe.path || missing, rel: probe.relPath, match: cmp.level === 'different' ? 'different' : cmp.dataKnown ? 'cells' : 'name' });
        }
        // A store outside the data directory is named by its file name in a copied link: it is looked for in the opener's own
        // Recent list, where a store they opened by hand is
        await _recentsUser();
        const elsewhere = [saved.path, ...recentsNamed(_storedRecents(), saved.name || storeName(saved.path)), saved.abs];
        for (const path of new Set(elsewhere)) {
            if (!path || path === missing || isRemote(path)) continue;
            const other = await probeStore(path, { wait }).catch(() => null);
            if (!other || !other.ok) continue;
            const to = other.path || path;
            const cmp = compareStores(saved.fp, other.fingerprint);
            if (cmp.level !== 'different' && !offers.some(o => o.path === to || (o.rel && o.rel === other.relPath))) offers.push({ path: to, match: cmp.dataKnown ? 'cells' : 'name' });
        }
        return { path: null, saved, missing, refused, failed, outside, offers };
    }

    /**
     * The data directory's stores, ordered for a saved store: the ones with
     * the same counts are fingerprinted (the server waits up to 2 s each;
     * a large store still being hashed counts as "same size").
     * @param {Object|null} saved - view.store
     * @returns {Promise<Array>} orderCandidates output
     * @private
     */
    async function _storeCandidates(saved, { withErrors = false, signal = null } = {}) {
        DataManager.clearCache(Config.API.DATASETS);
        const listing = (await DataManager.loadDatasets(signal).catch(() => [])) || [];
        // the picker also lists the stores this server cannot read, with the reason
        const entries = listing.filter(d => d && d.path && (withErrors || !d.error)).map(d => ({ ...d }));
        const fp = saved && saved.fp;
        if (fp && Number.isFinite(fp.n_obs)) {
            const same = entries.filter(e => e.cells === fp.n_obs && e.genes === fp.n_var).slice(0, 12);
            await Promise.all(same.map(async entry => {
                const probe = await probeStore(entry.path, { wait: 2, signal }).catch(() => null);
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
     * dataset" to open the view on a store of this server. A store that may be
     * the one meant (`located.offers`) is named there, and opens when the user
     * says so; `again` tries an address once more.
     * @private
     */
    async function _applyViewWithoutData(view, located, again = null, gone = () => false) {
        const saved = located.saved || null;
        const missing = located.missing || (saved && saved.path) || 'its dataset';
        const offers = located.offers || [];
        _noDataView = { view, saved, missing, differs: !!located.differs };
        DatasetState.set({ path: missing, label: missing, status: 'nodata' });
        for (const id of ['cell-count', 'gene-count']) document.getElementById(id).textContent = 'No dataset loaded';      // whatever was open or loading before
        SubsetControl.update();
        _lastLoadedDatasetPath = null; _owed.cells = false;      // the dataset open before is read again when chosen: the bar names it, not the missing store; its panels go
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
        const unavailable = !located.differs && !located.outside && !located.refused && !located.failed && await _isRestricted();
        if (gone()) return;
        if (unavailable) markDatasetUnavailable(missing);
        const message = located.differs
            ? `The store at ${missing} differs from the one this view was saved on. Its settings are kept.`
            : located.outside
                ? `${outsideWords(missing, located.outside)}. Its settings are kept.`
            : unavailable
                ? `This view's dataset, ${missing}, ${notAvailableWords(located.missing || (saved && saved.path))}. Its settings are kept.`
                : `This view's dataset, ${missing}, is not ${hw.onHere}. Its settings are kept.`;
        if (layout) {
            SessionManager.makeRoom();
            await PanelManager.restoreLayout(layout, {
                placeholder: { message, onChangeDataset: () => _showChangeDataset() }
            });
        }
        if (located.differs) return;
        const address = isRemote(missing);
        const why = located.refused
            ? `${located.refused.path} is outside ${hw.dataFolder}, so it cannot be opened here.`
            : located.failed
                ? `${located.failed.path} could not be ${address ? 'opened' : 'read'}: ${located.failed.error}`
                : located.outside
                    ? `${outsideWords(missing, located.outside)}.`
                : unavailable
                    ? `${missing} ${notAvailableWords(located.missing || (saved && saved.path))}.`
                    : `${missing} is not ${hw.onHere}${offers.length ? '.' : ', and no store in its data directory matches it.'}`;
        // a file a killed program left marked "open for writing": the same notice and action as an open that fails (desktop app)
        if (located.failed && located.failed.reason === 'stale_write_flag') {
            const flagged = await _writeFlag.noticeFor({ data: { reason: 'stale_write_flag', error: located.failed.error } }, located.failed.path);
            if (flagged) {
                _showNotification('Dataset not opened', `${located.failed.path}\n${flagged.message}\n\nThe layout is open without data, every panel keeping its settings.`,
                    'error', undefined, flagged.action);
                return;
            }
        }
        const one = offers.length === 1 ? offers[0] : null;
        // not awaited: the view is open, the answer can come any time
        _askNotification(unavailable ? UNAVAILABLE_TITLE : located.outside ? 'Is this the dataset of the link?' : address ? 'Dataset not opened' : 'Dataset not found',
            `${why}\n\n${offers.length ? `${offerWords(offers)}\n\n` : ''}The layout is open without data, every panel keeping its settings. ` +
            'Choose a dataset to open the view on.',
            [...(address && again ? [{ key: 'again', label: 'Retry' }] : []),
                ...(one ? [{ key: 'offer', label: 'Open that dataset', title: one.path }] : []),
                { key: 'change', label: 'Change dataset', primary: true }, { key: 'later', label: 'Later' }])
            .then(choice => {
                if (choice === 'change') _showChangeDataset();
                else if (choice === 'again') again();
                else if (choice === 'offer') DatasetState.open(one.path, { source: 'user' });
            });
    }

    // Where a set's dataset is, for the cards of the Load dialog and the welcome
    // list. Sets saved on one store share one search (it can fingerprint every
    // store of the same size), kept for half a minute.
    const _locateCache = new Map();

    const _differs = (located) => !!located.path && compareStores(located.saved && located.saved.fp, located.probe.fingerprint).level === 'different';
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
     * server (_locateStore: its path, and the stores that may be meant where
     * it is not), its panels (open at save / all), and whether a dataset is open.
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
            status.offers = located.offers || null;
            status.outside = located.outside || null;
            status.differs = _differs(located);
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
            } catch {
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
     * After a view opened on a store: say what is worth saying (other
     * fields, another AnnZarro version), then check the
     * cells and genes once a large store's names are hashed.
     * @private
     */
    function _afterViewOpened(view, located, cmp, said) {
        if (!located) return;
        // One notice, every point in it
        const parts = [];
        let title = null;
        if (said && !said.strong) {
            title = said.title;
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
            if (el.querySelector('button[data-action="change"]')) {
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
            await _applyView({ datasetPath: path, view }, { exact: true, picked: true });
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
    async function _applyPanelSet(plan, panelSet, { add = false, keepDataset = false, onDataset = null, unasked = false } = {}) {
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
        // as asked; otherwise the set's own
        const chosen = keepDataset ? current : onDataset;
        if (keepDataset && !current) {
            return { status: 'error', message: `No dataset is open to load "${name}" onto.` };
        }
        const target = chosen || plan.datasetPath || current, stepped = _history.steps();
        const located = target
            ? await _locateStore(target, plan.view, { exact: !!chosen })
            : { path: null };
        const listing = await DataManager.loadDatasets().catch(() => []);
        if (!target) {
            return { status: 'error', message: `"${name}" names no dataset, and none is open.` };
        }
        const epoch = _viewEpoch, still = () => epoch === _viewEpoch && stepped === _history.steps(), named = await _everyCell.planned(plan, { located, onto: keepDataset ? current : null, unasked, picked: !!onDataset, still });
        if (!named || !still()) return { status: 'cancelled' };     // the user stays, or a Back or another view meanwhile
        plan = named;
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
        const pushed = await _history.begin({ path: _labelOf(located.path || target), view: plan.view, label: `load panel set ${name}` });
        if (pushed === null) return { status: 'cancelled' };
        const at = _history.position();
        // The set replaces the open view. Open panels are closed (they stay
        // available to reopen); a panel with an id the set brings is removed,
        // so the set's panel gets that id back unchanged.
        const incoming = new Set([
            ...(plan.view && plan.view.layout ? collectTileIds(plan.view.layout.hierarchy) : []),
            ...plan.closedPanels.map(p => p.id).filter(Boolean)
        ]);

        // keep the open store's own path when the set names it differently
        const asListed = (path) => (listedAs(listing, path) || { path }).path;
        if (current && located.path && asListed(located.path) === asListed(current)) located.path = current;
        const applied = await _applyView({ datasetPath: target, view: plan.view }, { located, trust: !!chosen, closedPanels: plan.closedPanels, onArrive: () => SessionManager.makeRoom(incoming), what: 'panel set', retry: () => _applyPanelSetOpen({ plan, name, current, located, target, listing, total, chosen }) });
        if (applied && applied.failed) _history.takeBack(pushed, at);
        // the user opened something else meanwhile: this set builds nothing more
        if (applied && applied.status === 'cancelled') return applied;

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
                `Its ${listed} under Current panels.`, 'success');
        }
        if (keptAPart(pushed)) _showNotification(`Loaded "${name}"`, keptWords('panel set', plan.aside), 'info', 0, _everyCell.button());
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
        let namesOther = null;
        if (plan.datasetPath) {
            const listing = await DataManager.loadDatasets().catch(() => []);
            if (!current || !sameDatasetPath(plan.datasetPath, current, listing)) other = plan.datasetPath;
            const known = listing.find(d => d && d.path === current);
            if (current && !isStoreOf(savedStoreOf(plan.view, plan.datasetPath), current, known && known.rel_path)) namesOther = plan.datasetPath;
        }
        const added = panelsToAdd(plan, id => !!PanelManager.getPanel(id) || carried.has(id),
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
            if (current) p.config = namesFor(namesMoved(p.config, namesOther || current), namesOther || current, current);
            const panel = PanelManager.registerClosedPanel(p.type, p.config, { keepTitle: true });
            if (!panel) return carried.keep([{ id: p.config.id, config: p.config }]);
            panel._addedFrom = { set: name, otherDataset: other };
            n++;
        });
        PanelManager.updateSourcePanelSelection();
        const panels = `${n} panel${n === 1 ? '' : 's'}`;
        _showNotification(`Added "${name}"`,
            `${panels} added to the closed panels under Current panels.` +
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
    async function _changeSubset(spec, { step = false, carry = null, over } = {}) {
        const datasetPath = DataManager.getCurrentDataset();
        if (!datasetPath) return;
        const endWork = beginWork('other cells');       // from Apply on, nothing is saved while the plots still show the cells of before
        try {
            const stepping = _history.applying(), begin = (view, asked, came) => _history.begin({ path: _labelOf(datasetPath), view, asked, came });
            const own = SessionManager.captureView(), asked = _history.askedOver(own);
            const made = _isLoadingDataset && !stepping ? false : await begin({ ...(asked ? asked.view : own), subset: spec }, asked);
            if (made === null) return;
            // every Cell Plot redraws: the restore marker stands until they are drawn
            SessionManager.beginRestore('subset');
            try {
                // asked for while a step was applied, which took no entry: they have theirs once they are there (is the step still not over, its end is told and writes them)
                if (await _changeSubsetNow(spec, { step, datasetPath, carry, over }) && stepping && !made) await begin(SessionManager.captureView(), null, true);
            } finally {
                SessionManager.endRestore(); _history.soon();       // their entry is written as the page stands, whether the cells came or not: the next change has its own
            }
        } finally {
            endWork();
        }
    }

    /** _changeSubset, past the restore marker. @private */
    async function _changeSubsetNow(spec, { step, datasetPath, carry = null, over = () => {} }) {
        // Say at once that other cells are coming: every tile is marked while the cells are read (that takes long on a very large dataset)
        const request = ++_subsetRequestSeq;
        const effective = (DataManager.getSubset() || {}).subset || null;       // what applied before this Apply (the intent's filter is rewritten only if this differs)
        const label = step && spec && Number.isInteger(spec.part) ? `Loading part ${spec.part + 1}…` : 'Loading cells…';
        // only those the other cells change: a gene plot is not dimmed, it is not reloaded
        const mark = (text) => showSubsetLoading(text, () => _cancelSubsetChange(true), null, (content) => {
            const tile = content.closest('.tile');
            const panel = tile && PanelManager.getPanel(tile.dataset.tileId);
            return !(panel && typeof panel.readsCellSubset === 'function' && !panel.readsCellSubset());
        });
        mark(label);
        try {
            // The focused and locked cells are found in the new subset by their dataset rows, learned now while this subset still shows them
            await DataManager.recordCellRows(getFixedCells().map(c => c.cell));
            // A dataset still loading: wait for it, then swap the cells of the dataset that was opened (closing its panels loses the view). A load of this dataset
            // (Refresh) may overtake the read and keep the subset it began with: ask again after it (twice at most), so the step wins and the box, header and cells agree.
            for (let attempt = 0; ; attempt++) {
                while (_isLoadingDataset && _datasetLoadDone) await _datasetLoadDone;
                const live = () => request > _subsetCancelledSeq && request === _subsetRequestSeq;   // not cancelled, not asked over
                if (DataManager.getCurrentDataset() !== datasetPath || !live()) return;
                try { if (!(await _swapSubset(spec))) return; break; } catch (error) { if (!isAbort(error) || !live() || attempt > 1) throw error; }
            }
            // a size chosen by hand is the one the next datasets open on (a part step is not)
            if (!step) {
                const reply = DataManager.getSubsetReply();
                if (reply) _keepSubsetSize(spec, reply.n_total, effective, carry);
                SubsetControl.update();
            }
            return true;      // no toast: the header and every plot's status strip say what is shown
        } catch (error) {
            if (error && error.name === 'AbortError') return;
            console.error('Changing the cell subset failed:', error);
            if (!saidChanged(error)) _showNotification('Cell subset not changed', error.message || String(error), 'error');
            SubsetControl.update();
        } finally {
            // the last request clears the mark; an earlier one leaves it to the later. Where its cells did not come, the panels that were stopped load those that stand
            const last = () => request === _subsetRequestSeq;
            if (last() && _owed.cells) over();      // the header and the part box name the cells that stand, while the panels still load them
            await payOwed(_owed, { mine: last, wait: () => (_isLoadingDataset && _datasetLoadDone) || (_history.applying() && aWhile()),      // these may bring other cells
                here: () => DataManager.getCurrentDataset() === datasetPath, tell: () => { mark('Loading cells…'); return _tellCells(); } });
            if (last()) hideSubsetLoading();
        }
    }

    // Read ahead: a while after a part is shown, the next part's cells and embedding coordinates are read at low priority, so the
    // common forward step finds them. Any real subset request stops it (unless it asks for that very part, which then joins the read).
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

    // One subset swap at a time; requests made meanwhile collapse into the last one, which runs next. A newer request stops
    // the swap that is reading cells (its requests are aborted), so clicking through parts 2, 3, 4 reads only 4.
    const PREFETCH_IDLE_MS = 1500;
    const PREFETCH_LOOKS = 40;      // x 1.5 s
    let _subsetSwap = null;
    let _subsetQueued = null;
    let _subsetController = null;      // AbortController of the swap reading cells
    let _subsetRequestSeq = 0;
    let _subsetCancelledSeq = 0;
    const _owed = { cells: false };    // a newer request, or a step of the history, stopped the panels before they had drawn the cells the page has
    /** The panels draw the cells the page has, each with its own loading display. @private */
    function _tellCells() {
        _owed.cells = false;
        return PanelManager.notifyPanels('subsetChanged', { dataset: DataManager.getCurrentDataset() });
    }

    /** The pill's Cancel (`byUser`): stop reading the cells and keep those shown. Have they landed already, the panels that are stopped say so. */
    function _cancelSubsetChange(byUser = false) {
        _subsetCancelledSeq = _subsetRequestSeq;      // requests made so far, also those still waiting
        _subsetQueued = null;
        if (_subsetController) _subsetController.abort(new DOMException('Subset change canceled', 'AbortError'));
        PanelManager.abortUpdates(byUser);
    }

    /**
     * Read the cells of `spec` and let the open panels redraw on them.
     * @returns {Promise<boolean>} true where the page has them, false for a request that a later one replaced before it ran
     * @private
     */
    function _swapSubset(spec) {
        const request = { spec };
        _subsetQueued = request;
        _stopPrefetch(JSON.stringify(spec));
        // the swap that is reading (or drawing) the cells of an earlier request has no use any more
        if (_subsetController) _subsetController.abort(new DOMException('Superseded by a newer subset', 'AbortError'));
        if (PanelManager.abortUpdates()) _owed.cells = true;
        const run = async () => {
            if (_subsetQueued !== request) return false;
            _subsetQueued = null;
            const controller = _subsetController = new AbortController();
            try {
                DataManager.setSubsetRequest(spec);
                await DataManager.reloadSubset(controller.signal);
                if (controller.signal.aborted) throw new DOMException('Subset change aborted', 'AbortError');
                SubsetControl.update();
                await _resolveFocusForDataset('cells', true);
                _updateFocusBadge();
                await _tellCells();       // the tiles keep the mark until all are drawn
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
    const _missingChooser = (host) => [...(host?.closest('.tile')?.querySelectorAll('select') || [])].find((s) => s.selectedOptions[0]?.text.endsWith('(not in this dataset)'));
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
            case 'choose-missing': return !!_missingChooser(host);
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
            drawPlaceholder(host, null, 'cells', { say: { severity: 'notice', kind: 'drawing', headline: `Drawing ${n.toLocaleString('en-US')} points as asked`,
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
            case 'choose-missing': _missingChooser(host)?.focus(); break;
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
            // the drawing mode is written as Plot options writes it (its adapter: Undo, links and the panel's config see it), then the plot is drawn again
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
                // the score a table's filter reads, asked of its own handles (panels/table-utilities/table-columns.js)
                const table = _tableFilterOf(id);
                if (table) TableColumns[action === 'table-score-compute' ? 'compute' : action === 'table-score-cancel' ? 'cancel' : 'retry'](table);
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
                if (refuseSave(host, 'exported')) break;
                exportImage(host, 'shown', { format: 'png', transparent: !!(typeof host.__exportOptions === 'function' && host.__exportOptions().transparent),
                    filename: 'plot_' + new Date().toISOString().replace(/[:.]/g, '-') })
                    .catch(error => console.error('Export as shown failed:', error));
                break;
            default:
                // the notices of a gene-signature score: Compute, Cancel, Retry, Open signature, Choose another
                sourceActions.run(action, host);
        }
    }

    /**
     * The recipe an exported figure carries (utils/plot-export.js): the view
     * as a panel set, the panel, the export's size, and the AnnZarro
     * version. `annzarro export --from fig.png` makes the figure again from
     * it; with the same store and version, the same figure. Asked as the image's data are copied; what it returns makes the recipe of that moment's view.
     * @param {HTMLElement} gd - @param {Object} still - gets `__azExportStyle`, the size and opacity the image was drawn with
     * @returns {(info: {how: string, format: string, width: number, height: number, scale: number}) => Promise<Object>}
     * @private
     */
    function _figureRecipe(gd, still) {
        const tile = gd && gd.closest ? gd.closest('.tile') : null, tileId = tile ? tile.dataset.tileId : null;
        const seen = JSON.parse(JSON.stringify(nameEveryCell(SessionManager.captureView()))), dataset = storeName(DataManager.getCurrentDataset()), settled = SessionManager.settleStoreOfView();      // as a link's: names tell a file whose cells were reordered
        return async (info) => {
            // A figure is published: it carries what draws its plot and no more (utils/recipe-view.js)
            const view = recipeView({ ...seen, store: (await settled).store || seen.store }, tileId, still && still.__azExportStyle);
            const panelSet = { name: 'figure', dataset: view.store ? view.store.path : dataset, view };
            const carries = figureBrowser() ? null : figureCarries(view);       // a headless run has nobody to tell
            if (carries) _showNotification('The figure file holds more than the picture', `So that it can be made again, it holds ${carries}.`, 'info');
            return {
                annzarro_recipe: 1, annzarro_version: appVersion(), panel: tileId,
                // `transparent` only when it was: a figure with an opaque background has the recipe it always had
                ...(figureBrowser() ? { browser: figureBrowser() } : {}),       // a headless run says which browser drew it
                export: { how: info.how, format: info.format, width: info.width, height: info.height, scale: info.scale, ...(info.transparent ? { transparent: true } : {}) },
                panel_set: panelSet };
        };
    }

    /**
     * What `annzarro export` (annzarro/export.py) calls in a headless browser: window.annzarroHeadless (app/headless.js: open the panel
     * set, wait until the figures are final, export each panel as its Export button does), and the older hooks the tests use:
     *   annzarroPlots()             the open plot panels' tile ids
     *   annzarroPlotState()         a signature of what is drawn (stable = done)
     *   annzarroExport(id, format)  the panel's image, as its Export button makes it (size and scale from its settings, the memory
     *                               check, the coverage notice, recipe); a refusal throws the app's sentence
     * @private
     */
    function _installExportHooks() {
        const headless = createHeadless({ applyPanelSet: _applyPanelSet, isLoadingDataset: () => _isLoadingDataset, noDataView: () => !!_noDataView });
        // one assignment, as window.annzarro below: the names the Python driver and the tests call
        Object.assign(window, {
            annzarroHeadless: headless,
            annzarroPlots: headless.plots,
            annzarroPlotState: headless.plotState,
            annzarroExport: async (id, format = 'svg') => {
                const made = await headless.exportPanel(id, { formats: [format] });
                if (made.refused || made.error) throw new Error(made.refused || made.error);
                return made[format];
            }
        });
    }

    /**
     * A notice that asks: like _showNotification, but it stays until one of
     * its buttons (or the close cross) is clicked. Never a modal dialog. A
     * dialog that opens withdraws it, as the cross does: it would lie over
     * the dialog's corner, outside the dialog's focus.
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
                document.removeEventListener('show.bs.modal', withdraw);
                resolve(key);
            };
            const withdraw = () => finish(null);
            document.addEventListener('show.bs.modal', withdraw);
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
                'Every open panel closes and is listed under Current panels.\n\n' +
                `Not affected: panel sets saved ${hw.onTheServer}, and your login.`,
                [{ key: 'close', label: 'Close all', primary: true }, { key: 'cancel', label: 'Cancel' }],
                { type: 'info', handle, checkbox: { id: 'close-all-clear-storage',
                    label: 'Also clear everything this site stored in this browser and reload as a first visit',
                    note: 'A fresh start for this browser only: it forgets the remembered layout and settings, ' +
                        'then reloads. Nothing is deleted. Saved panel sets (yours and other users\'), ' +
                        `datasets and files ${hw.onTheServer} are not touched. Safe to use for a full refresh.` } });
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
                await _history.writeNow({ force: true, key: {} });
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
                responsive: false,
                displayModeBar: true,
                displaylogo: false, showSendToCloud: false, plotlyServerURL: '',      // no "Share chart...": it posts the plot's data to cloud.plotly.com
                modeBarButtonsToRemove: [...MODEBAR_REMOVE], doubleClickDelay: 300,      // a click on the legend acts after this wait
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
            onOpen: () => _opener.request(),
            shortcut: _isMac() ? '\u2318O' : 'Ctrl+O',
            back: document.getElementById('dataset-back'),
            onBack: _goBack
        });
        _datasetButton.update(DatasetState.get());
        // the same from a panel that has no dataset (utils/no-dataset-screen.js)
        document.addEventListener('click', (e) => { if (e.target.closest('[data-browse-datasets]')) _opener.request({ browse: true }); });
        _datasetInfo = mountDatasetInfo({ url: Config.API.DATASET_ABOUT, state: () => DatasetState.get() });
        _datasetInfo.update(DatasetState.get());
        DatasetState.onSwitch(_offerBack);
        _focusInputsFollow(DatasetState.get());
        // the desktop app's Open Dataset... menu item; a plain folder it was handed is shown as a place
        // (preventDefault: the app then does not say "not a zarr store")
        document.addEventListener('annzarro:open-dataset-browser', (e) => {
            const folder = e.detail && e.detail.path;
            if (folder) e.preventDefault();
            _opener.request({ startFolder: folder || null });
        });

        // Setup dataset refresh button
        const refreshDatasetBtn = document.getElementById('refresh-dataset');
        if (refreshDatasetBtn) {
            refreshDatasetBtn.addEventListener('click', async () => {
                if (!_refreshPlan.allowed) return;      // turned off (dataset.refresh); the shortcut and the desktop menu click a hidden button

                // The dataset that is open (the picker only shows it, and
                // is empty while the list is read again), and one refresh at
                // a time: a second click used to read the list again over the
                // first and leave the picker on the first dataset
                if (_refreshingDataset) return;
                _refreshingDataset = true; const endWork = beginWork('the Refresh');      // from the press on, also while it waits for a step: what is on screen may be of the file as it was
                try {
                if (!await stepHasItsDataset({ say: (...notice) => { const id = _showNotification(...notice); return () => _removeNotification(id); }, elsewhere: () => _history.applying() && !_isLoadingDataset && _history.leadsElsewhere() })) return;
                const datasetPath = _lastLoadedDatasetPath || DataManager.getCurrentDataset() || DatasetState.get().path;
                if (!datasetPath) {
                    console.warn('No dataset selected for refresh');
                    return;
                }
                _lastLoadedDatasetPath = null; // Reset last loaded dataset path to avoid duplicate loading

                // the figures are not known until the dataset is read again; the dataset bar's line says that it is (utils/load-progress.js)
                document.getElementById('cell-count').textContent = '-';
                document.getElementById('gene-count').textContent = '-';

                // Clear frontend cache for datasets listing
                DataManager.clearCache(Config.API.DATASETS);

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
                    // The values go here; the scores, the groups and the statistics of a group in the step in which its new cells come
                    // (setReadAgainHandler above): an opening that does not come leaves them beside the cells they are of.
                    DataManager.refreshCacheForDataset(datasetPath);
                    await DatasetState.open(datasetPath, { source: 'refresh' });
                }
                } finally {
                    _refreshingDataset = false; endWork();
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

    /** The keys the open panels use that are in the open dataset (utils/dataset-browser-model.js keysUsedByPanels); reads the structure already in the cache. @private */
    function _usedKeys() {
        const current = DataManager.getCurrentDataset();
        // while a dataset is opening the panels on screen are of the one being left: no hint then, and never a request for one
        if (DatasetState.get().status !== 'open' || !current || !PanelManager.getActivePanels().length) return [];
        const layout = PanelManager.saveLayout();
        return keysUsedByPanels(layout && layout.panelConfigs, structureIfKnown(current));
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
            lookup: (paths, options) => lookupPaths(Config.API.DATASET_LOOKUP, paths, options),
            togglePin: (item) => {
                try { return togglePin(window.localStorage, origin(), user(), item).pinned; } catch { return false; }
            },
            probe: (path) => probeStore(path),
            candidates: (saved, options) => _storeCandidates(saved, { withErrors: true, ...options }),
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
            isDesktop: isDesktop(),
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
        const seq = _supersedeOpen();
        if (_growthHandle) { _growthHandle.cancel(); _growthHandle = null; }      // a newer switch withdraws the question of the older
        // the dataset's default panel set: asked BEFORE anything is loaded, by the table of design 4.4; an open it cannot apply to goes on as it always did
        if (!offerWanted({ source, panelsOpen: PanelManager.getActivePanels().length || (_returning ? 1 : 0), navigation: _bootNavigation.type, ticks: _offerTicks,
            offerEnabled: Policy.get('dataset.panel_sets.offer_default', true) !== false, datasetPath, current: DataManager.getCurrentDataset() })) {
            return _openDatasetPlanned(datasetPath, source, seq);
        }
        return _offerDefaultSet(datasetPath, seq).then((taken) => (taken || seq !== _switchSeq ? undefined : _openDatasetPlanned(datasetPath, source, seq)));
    }

    /** Open `datasetPath` (the offer, if any, declined or not made): the pre-flight and the growth guard, then the load. @private */
    function _openDatasetPlanned(datasetPath, source, seq) {
        // the user's own switch to another dataset: ask the server what it can apply of the filter kept, and the growth guard (utils/growth-guard.js)
        // whether the cells it would show are a lot more than the ones shown now, BEFORE anything is marked or loaded: a Cancel leaves everything as it was
        const toAnother = (isUserSource(source) || source === 'default') && datasetPath !== DataManager.getCurrentDataset()
            && !(datasetPath === _lastLoadedDatasetPath && !_isLoadingDataset);
        if (!toAnother || !_switchNeedsPlan()) return _openDatasetMarked(datasetPath, source, null);
        return _planSwitch(datasetPath).then((plan) => {
            if (seq !== _switchSeq) return undefined;      // a newer switch took over while this asked
            if (plan && plan.cancelled) return undefined;  // the user stayed: nothing was touched
            const stepped = _history.steps();
            return _openDatasetMarked(datasetPath, source, plan).then((value) => {
                if (plan && plan.notice && stepped === _history.steps()) _showNotification(plan.notice.title, plan.notice.message, plan.notice.type);     // not after a Back or Undo left it
                return value;
            });
        });
    }

    /**
     * The default panel set of the dataset about to open, asked as the "Open link?" dialog in its third mode. Open runs the link opener on the set's
     * plan: one history step ("open default panel set"), the dataset and its panels arriving together. Not now (or Escape, the cross, a click
     * outside) leaves everything to the ordinary open; the tick only stops the question for this dataset. Resolves to whether the set was opened.
     * @private
     */
    async function _offerDefaultSet(datasetPath, seq) {
        let offer = null;
        try { offer = await prepareOffer({ client: _setsClient, datasetPath }); } catch (error) { console.warn('The default panel set was not looked for:', error); }
        if (!offer || seq !== _switchSeq) return false;
        const result = await _linkResult({ datasetPath, view: offer.plan.view, host: null, title: offer.name, stored: offer.label });
        const answer = await _linkDialog().ask(result, OFFER_DIALOG);
        if (answer.tick) _offerTicks.suppress(datasetPath);
        if (answer.pick === 'cancel' || seq !== _switchSeq) return false;
        await _openLink({ datasetPath, view: offer.plan.view, host: null }, {
            size: answer.pick === 'sample' ? answer.size : null, grant: answer.grant, closed: offer.plan.closedPanels,
            label: OFFER_OPENED.label, notice: { title: OFFER_OPENED.title, message: OFFER_OPENED.message }
        });
        return true;
    }

    /**
     * Whether a switch has anything to ask: a filter or balance kept (the pre-flight), or a kept size that could grow the cells past what the
     * server shows unasked (the guard). A size never chosen, or a number the server would show anyway, opens as it always did, synchronously.
     * @private
     */
    function _switchNeedsPlan() {
        const intent = _keptIntent(), defaults = DataManager.getSubsetDefaults();
        if (preflightSpec(intent, defaults)) return true;
        const line = defaults && Number.isFinite(defaults.threshold) ? defaults.threshold : ASK_ABOVE_CELLS;
        return intent.size === 'all' || (Number.isInteger(intent.size) && intent.size > line);
    }

    /** The cells shown now: the subset's, else every cell of the open dataset; null when none is open. @private */
    function _cellsShownNow() {
        const subset = DataManager.getSubset(), reply = DataManager.getSubsetReply();
        return subset ? subset.n : reply ? reply.n_total : null;
    }

    const GROWTH_NAME_CHARS = 30;  // the longest dataset name the growth question writes (utils/dataset-label.js cuts the middle of a longer one)
    let _growthHandle = null;     // the question open now, to withdraw
    let _growthSkip = false;      // "Don't ask again in this session": the ratio trigger only; gone with a reload
    const _everyCell = createEveryCell({ defaults: _linkDefaults, largePoints: _largePlotPoints, memoryOf: _memoryOf, shownNow: _cellsShownNow, change: (spec) => _changeSubset(spec),
        ask: ({ path, ...rest }) => { if (_growthHandle) _growthHandle.cancel(); return _askGrowth({ name: _labelOf(path), ...rest }); }, withdraw: () => _growthHandle && _growthHandle.cancel(), skip: { asked: () => _growthSkip, stop: () => { _growthSkip = true; } } });

    let _switchSeq = 0;
    /** A newer open, or a Cancel, ends what an older one is still asking. @private */
    function _supersedeOpen() {
        return ++_switchSeq;
    }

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
        const oldPath = DatasetState.get().status === 'nodata' ? '' : _labelOf(DataManager.getCurrentDataset() || '');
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
            { key: 'stay', label: oldPath ? words.stay : 'Cancel', title: oldPath || undefined }
        ];
        const handle = { cancel: null, checked: false };
        _growthHandle = handle;
        const key = await _askNotification(words.title, message, actions, { type: 'warning', handle, checkbox: { id: 'growth-skip', label: words.tick },
            ...(loadAllTries(memory) ? { focus: (subsample ? 'subsample' : 'stay') } : {}) });
        if (_growthHandle === handle) _growthHandle = null; endLoadGrant();
        if (key === 'all') { if (loadAllTries(memory)) grantLoad(after); return { pick: 'all', skipRatio: !!handle.checked }; }
        if (key === 'subsample') return { pick: 'subsample', size: subsample };
        return null;
    }

    /** _openDataset, with the markers and the load (the pre-flight, if any, is `carried`). @private */
    function _openDatasetMarked(datasetPath, source, carried) {
        const chosen = isUserSource(source);
        if (chosen) { _markUserChoice(datasetPath); _supersedeViews(); }
        if (chosen && _returning && _returning.view) return _openReturning(datasetPath, carried);
        // a view open without data opens on the chosen dataset
        if (chosen && _noDataView) {
            return _applyView({ datasetPath, view: _noDataView.view }, { exact: true, picked: true })
                .then(() => PanelManager.ensureWelcomeFallback());
        }
        if (chosen && _history.isSwitch(datasetPath)) _history.beginSwitch(datasetPath);     // its entry follows at once, the load does not wait for it
        // a switch under open panels redraws them all: the restore marker stands until they are drawn
        const reads = !(source === 'view' && datasetPath === _lastLoadedDatasetPath && !_isLoadingDataset);
        if (reads && PanelManager.getActivePanels().length) {
            SessionManager.beginRestore('switch');
            // The open panels stay usable, dimmed, with a pill saying what comes; clicking in them is fine
            // (the switch is superseded cleanly, not blocked). The panels' own overlays take over as they redraw.
            const name = _labelOf(datasetPath);
            const progress = LoadProgress.begin({ kind: 'switch', name });
            showSubsetLoading(`Switching to ${name}…`, null);
            const endWork = beginWork('another dataset');
            const end = () => {
                endWork();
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
    function _keepSubsetSize(spec, nTotal, effective = null, carry = null) {
        const intent = intentAfterChoice({ intent: _keptIntent(), spec, nTotal, defaults: DataManager.getSubsetDefaults(), effective, carry });
        try { saveSubsetIntent(window.sessionStorage, window.location.origin, _recentsUserKey || 'local', intent); } catch { /* storage blocked */ }
    }

    /** Keep the filter and balance of the subset a view applied as the intent of the next switches (`intentAfterView`). @private */
    function _keepViewFilter(spec) {
        const intent = intentAfterView(_keptIntent(), spec);
        if (!intent) return;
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
    
    /** End the dataset load under way, and the cells asked for it: the caller opens a view next, which loads the dataset anew (never a duplicate to skip). @private */
    function _endDatasetLoad() {
        if (!_isLoadingDataset || !_currentLoadingAbortController) return;
        _currentLoadingAbortController.abort();
        _lastLoadedDatasetPath = null;
        DataManager.setSubsetRequest('auto');
    }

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
                notifySettle();
            }
            if (finish) finish();
        };
        try {
            // Skip loading if it's the same as the last loaded (not just loading)
            if (datasetPath === _lastLoadedDatasetPath && !_isLoadingDataset) {
                console.log(`Skipping duplicate dataset load: ${datasetPath}`);
                _arrival.dataIn(datasetPath);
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
            
            // the figures are not known yet; the dataset bar's line says that the dataset opens (utils/load-progress.js)
            document.getElementById('cell-count').textContent = '-';
            document.getElementById('gene-count').textContent = '-';
            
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
            _arrival.dataIn(datasetPath);      // a view waiting for this dataset replaces the screen here, before any panel is told
            
            // Update dataset info: cells shown of the dataset's cells, and the subset
            SubsetControl.update();
            _recordRecentIfChosen(datasetPath);
            document.getElementById('gene-count').textContent = count(datasetStructure.n_vars || 0);
            // A refresh found the store's consolidated metadata out of date:
            // it is read without it now, and the fix is the user's to run
            // dense obsp/varp chunked so that one row read is more than the server allows
            // (the two can come together: one toast, so the second does not replace the first)
            const noNames = numberedNotice(datasetStructure.numbered);
            _dropNotification(storeNoticeShown.id);          // what was said of the dataset before
            const storeNotice = joinNotices([noNames,
                datasetStructure.consolidated_metadata && datasetStructure.consolidated_metadata.stale
                    ? { title: 'Consolidated metadata out of date', message: datasetStructure.consolidated_metadata.message } : null,
                datasetStructure.pairwise_chunking
                    ? { title: 'Pairwise matrices read in part', message: datasetStructure.pairwise_chunking.message } : null
            ]);
            storeNoticeShown.id = storeNotice && _showNotification(storeNotice.title, storeNotice.message, 'warning', noNames ? 0 : undefined);      // that numbers stand for names: until it is closed
            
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
            _owed.cells = false;      // these panels are told now, or built anew
            if (!silent) {
                _namesForSwitch(datasetPath);
                const tell = () => { _owed.cells = false; return PanelManager.notifyPanels('datasetChanged', { dataset: datasetPath, refresh }); };
                await tell();       // till the panels are updated, or were stopped
                // stopped by a step of the history: this load counts as running, so the step ends it and opens its entry anew; is the step over without, the panels are told again
                const mineStill = () => (_currentLoadingAbortController || mine) === mine && DataManager.getCurrentDataset() === datasetPath;
                if (_owed.cells && (await payOwed(_owed, { mine: mineStill, wait: () => { if (signal.aborted) release(); return _history.applying() && aWhile(); }, tell }), !mineStill() || _noDataView)) return;
            }
            if (!signal.aborted) _panelLoadsEnded = false;      // kept over a load that was ended: the panels still wait for the dataset that stays
            DatasetState.set({ path: datasetPath, label: _labelOf(datasetPath), status: 'open' });
            namesReady();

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

                const userMsg = errorWords(error);

                // The state goes back to the dataset that is open (the picker drops the refused path)
                const stayed = DataManager.getCurrentDataset();
                if (stayed) {
                    DatasetState.set({ path: stayed, label: _labelOf(stayed), status: 'open', failed: { path: datasetPath, message: userMsg } });
                } else if (_noDataView) {
                    DatasetState.set({ path: _noDataView.missing, label: _noDataView.missing, status: 'nodata', error: userMsg });
                } else {
                    DatasetState.set({ status: 'none', error: userMsg });
                }

                const say = error.say || _showNotification;      // a view whose cells could not be loaded says that
                const currentDataset = DataManager.getCurrentDataset();
                // a file a killed program left marked "open for writing": the desktop app says what it is and offers to clear the mark
                const flagged = await _writeFlag.noticeFor(error, datasetPath);

                if (currentDataset) {
                    if (datasetPath !== currentDataset || !saidChanged(error)) say(
                        'Dataset not opened',
                        `${datasetPath}\n${flagged ? flagged.message : userMsg}\n${_labelOf(currentDataset)} is still open.`,
                        'error', undefined, flagged ? flagged.action : undefined
                    );

                    // The loads of the panels were ended when this dataset's structure came in; the dataset they belong to is
                    // still the open one, so they draw again (with the settings they have now)
                    if (_panelLoadsEnded || _owed.cells) {      // owed: stopped by a step of the history whose own load this was
                        _panelLoadsEnded = _owed.cells = false;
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
                    say('Dataset not opened', flagged ? flagged.message : userMsg, 'error', undefined, flagged ? flagged.action : undefined);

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
     * @param {boolean} [sameDataset] - other cells of the dataset that is open: a cell it does not have stays focused, as a link left it
     * @private
     */
    async function _resolveFocusForDataset(entity, sameDataset = false) {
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
                if (cell && (cell.shown || cell.row !== null || (sameDataset && !cell.unreadable))) {
                    if (picker) picker.setValue(current);
                    if (!cell.shown && cell.row !== null) _noticeFocusOutside(current);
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
            if (name && name !== current) setFocused(name, false, true);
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
        document.getElementById('session-modal-title').textContent = 'Save panel set';
        document.getElementById('save-session-container').style.display = 'block';
        document.getElementById('session-list-container').style.display = 'none';
        document.getElementById('btn-confirm-session').style.display = '';
        document.getElementById('session-cancel-btn').textContent = 'Cancel';
        setLoadHelp(false);
        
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
                    _saveDest.askOverwrite(null);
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
        // the choice of where it goes starts on the server place; the dataset row comes from what the dataset allows
        await _refreshPlaceFacts();
        _saveDest.open({ datasetLabel: getPlaceFacts().datasetLabel, autosaveOn: !!(Config.AUTOSAVE.ENABLED && Config.AUTOSAVE.SHOW_IN_LIST) });
        if (sessions.unread) _saveDest.note('The list of saved panel sets could not be read, so the names in use are not shown. Saving still asks before it replaces one.', 'warning-emphasis');
        sessionNameInput.onkeydown = (e) => {      // Enter presses the primary button
            if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); if (!e.repeat) document.getElementById('btn-confirm-session').click(); }
        };
        _sessionModal.show();
        _saveInDataset.open().catch(error => console.error('Save in dataset:', error));
        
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
        document.getElementById('session-modal-title').textContent = 'Load panel set';
        document.getElementById('save-session-container').style.display = 'none';
        document.getElementById('session-list-container').style.display = '';
        // every card has its own buttons: the footer's Load is not needed
        document.getElementById('btn-confirm-session').style.display = 'none';
        document.getElementById('session-cancel-btn').textContent = 'Close';
        setLoadHelp(true);
        _saveInDataset.close();
        _resetUploadCard();
        _locateCache.clear();
        
        // Set modal data attribute for type
        document.getElementById('session-modal').dataset.modalType = 'load';
        document.getElementById('session-modal').dataset.uploadMode = 'false';
        
        // Clear previous selection
        document.querySelector('.session-card.selected')?.classList.remove('selected');
        
        // Setup session search: one box filters the cards of every place (load-places.js)
        const searchInput = document.getElementById('session-search');
        const searchClearBtn = document.getElementById('session-search-clear');
        await _refreshPlaceFacts();
        searchInput.value = '';
        searchClearBtn.style.display = 'none';
        _places().search('');
        _places().resetScroll();

        // Replace the listeners of an earlier opening
        searchInput.oninput = function() {
            searchClearBtn.style.display = this.value.trim() ? 'block' : 'none';
            _places().search(this.value);
        };
        searchClearBtn.onclick = function() {
            searchInput.value = '';
            searchClearBtn.style.display = 'none';
            _places().search('');
            searchInput.focus();
        };
        searchInput.onkeydown = function(e) {
            // Escape key clears the search
            if (e.key === 'Escape') searchClearBtn.click();
            // Enter key selects the first visible card
            if (e.key === 'Enter') {
                const visible = [...document.querySelectorAll('#load-places .session-card')].filter(card => card.style.display !== 'none');
                if (visible.length > 0) {
                    document.querySelectorAll('.session-card.selected').forEach(el => el.classList.remove('selected'));
                    visible[0].classList.add('selected');
                    visible[0].scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }
            }
        };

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
        
        // Upload file (in the footer, beside Close) asks for the file; the place "From a file or a link" appears with its card
        // once there is one. A file can also be dropped on the lists.
        document.getElementById('toggle-upload-btn').onclick = () => document.getElementById('session-file-upload').click();
        const lists = document.getElementById('session-list-container');
        lists.ondragover = (e) => e.preventDefault();
        lists.ondrop = (e) => { e.preventDefault(); handleFiles(e.dataTransfer.files); };
        
        // Load sessions
        await _loadSessionList();
        // the sets the open dataset carries, above them; the search filters both
        await _drawDatasetSetsSection();
        
        // Show modal and focus search field
        _sessionModal.show();
        
        // Set focus to search field when modal is fully shown
        $('#session-modal').on('shown.bs.modal', function() {
            document.getElementById('session-search').focus();
        });
    }
    
    /** The Load dialog's "In this dataset" section: the sets stored in the open dataset (ui/dataset-sets-section.js). @private */
    async function _drawDatasetSetsSection() {
        const host = document.getElementById('dataset-sets-section');
        if (!host) return;
        await showDatasetSets(host, {
            sessionManager: SessionManager,
            notify: _showNotification,
            done: _hideSessionModal,
            copied: () => { _loadSessionList().catch(() => {}); }
        });
        _places().refresh();
    }

    // -- where panel sets live (load-places.js, utils/set-places.js) --------------------------------------------------

    const _placesHolder = { view: null };
    /** The Load dialog's places (sections), made once. @private */
    function _places() {
        if (!_placesHolder.view) {
            _placesHolder.view = createPlaces({
                root: document.getElementById('load-places'),
                texts: currentPlaceTexts,
                state: () => ({ datasetOpen: !!DataManager.getCurrentDataset(),
                    autosave: !!(Config.AUTOSAVE.ENABLED && Config.AUTOSAVE.SHOW_IN_LIST) }),
                none: document.getElementById('load-search-none'),
                bar: document.querySelector('#session-list-container .session-search-container')
            });
        }
        return _placesHolder.view;
    }

    /** Tell the words of the dialogs who is asking: the desktop app or a server, login, a restricted user, session-only storage. @private */
    async function _refreshPlaceFacts() {
        const me = await _authMe();
        const current = DataManager.getCurrentDataset();
        setPlaceFacts({
            desktop: isDesktop() || !!(Config.SERVER_CONFIG && Config.SERVER_CONFIG.electron_mode),
            login: !!(me && me.auth_enabled), restricted: !!(me && me.restricted),
            persistent: persistentConvenience(Config.SERVER_CONFIG),
            username: me && me.auth_enabled ? me.username || '' : '',
            datasetLabel: current ? (storeName(current) || current) : ''
        });
    }

    /** The owner of a set as its card says it: "Yours" for the signed-in user's own sets. @private */
    function _ownerText(owner) {
        const mine = getPlaceFacts().username;
        return mine && owner === mine ? YOURS : owner;
    }

    /**
     * Load the list of saved sessions with improved UI
     * @private
     */
    async function _loadSessionList() {
        const sessionGrid = document.getElementById('session-grid');
        sessionGrid.innerHTML = '';
        wait(sessionGrid, { text: 'Loading panel sets…', line: true }, 'list');
        
        const lastGrid = document.getElementById('last-session-grid');
        try {
            const sessions = await SessionManager.listSessions();
            wait(sessionGrid, null, 'list');
            lastGrid.replaceChildren();
            sessionGrid.replaceChildren();
            {
                
                // Create cards for each session
                const drawCard = (session) => {
                    if (session.isLastSession) {
                        // a last session, in its own place (In this browser only); drawn only when Restore is pressed
                        lastGrid.appendChild(lastSessionElement(session, session.lastIndex || 0, {
                            className: 'session-card',
                            restore: (opts) => _runLoad(() => SessionManager.restoreLastSession(session.entry.key, opts), null, { close: opts.mode !== 'add' }),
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
                    const timeStr = clock(dateObj);
                    const dateStr = day(dateObj);
                    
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
                        <div class="panel-preview-loading" aria-busy="true">Loading…</div>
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
                            ${session.owner ? `<span class="session-card-owner"><i class="far fa-user"></i> ${escapeHtml(_ownerText(session.owner))}</span>` : ''}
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
                        end.title = currentCardTexts().deleteServer;
                        end.setAttribute('aria-label', 'Delete');
                    }
                    if (isAutosave) card.querySelector('.session-card-footer').appendChild(end);
                    else _addLoadButtons(card, session.name, end);
                };
                for (const session of sessions || []) {
                    try {
                        drawCard(session);
                    } catch (error) {      // it hides no other card, and has its own by its name and owner alone, with Delete
                        console.error(`Panel set "${session.name}" cannot be shown:`, error);
                        drawCard({ name: String(session.name), owner: session.owner, datasetName: 'This panel set cannot be read' });
                    }
                }
                
                // Asynchronously load panel previews for all sessions
                _loadAllSessionPreviews(sessions || []);
                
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
                            } else {
                                // Delete from server
                                const result = await SessionManager.deleteSession(sessionName);
                                if (result.status === 'success') {
                                    card.remove();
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
                
                _places().refresh();
                // We don't auto-select the autosave card anymore
                // But we'll make sure it's visible
                const autosaveCard = document.querySelector('.session-card.autosave');
                if (autosaveCard) {
                    // Just make sure it's in view without selecting
                    autosaveCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }
            }
        } catch (error) {
            console.error('Error loading panel sets:', error);
            wait(sessionGrid, null, 'list');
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
            // Download, slot 4 of the row: the stored document as a file
            download: async () => {
                const result = await SessionManager.exportSession(name);
                if (result && result.status !== 'success') _dialogNote(card, failureLine(result, 'Downloading this panel set'));
            },
            kind: 'server',
            remove: endButton        // slot 5: Delete, or the lock that says why not
        });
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
     * The card of a chosen file in the Load dialog's upload view: the same
     * buttons as a saved set's. The file is read here for its dataset and
     * panels; Load applies it as it is; only Save imports it (stores it on the server).
     * @private
     */
    async function _showUploadCard(file) {
        const host = document.getElementById('upload-card');
        document.getElementById('place-file').hidden = false;
        _places().refresh();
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
            kind: 'upload',
            getCurrent: SessionManager.getCurrentDatasetInfo,
            pageReady: () => (SessionManager.isReady() ? null : SessionManager.whenReady()),
            // slot 4: keep it on the server (the import), so it is listed with the saved sets
            save: async () => {
                actions.setBusy(true);
                _dialogNote(host, '');
                try {
                    const imported = await SessionManager.importSession(file);
                    if (imported.status !== 'success') { _dialogNote(host, failureLine(imported, 'Saving this file')); return; }
                    _showNotification('Panel set saved', savedNoticeFor('server', imported.name, currentPlaceTexts()), 'success');
                    await _loadSessionList();
                } catch (error) {
                    _dialogNote(host, `Saving this file failed: ${error.message}`);
                } finally {
                    actions.setBusy(false);
                }
            },
            onLoad: async (mode) => {
                actions.setBusy(true);
                _dialogNote(host, '');
                try {
                    // the document is applied as it is: nothing is written to the server's store
                    await _runLoad(() => SessionManager.loadSessionDocument(data, { mode, name: file.name }), host, { close: mode !== 'add' });
                } catch (error) {
                    _dialogNote(host, `Loading this file failed: ${error.message}`);
                } finally {
                    actions.setBusy(false);
                }
            }
        });
        host.appendChild(actions.el);
        const stored = document.createElement('div');
        stored.className = 'upload-card-note small text-muted mt-2';
        stored.textContent = currentCardTexts().notStored;      // Load opens it without storing; only Save keeps it
        host.appendChild(stored);
        actions.update(st);
        badge.update(st);
        styleBadge.update(st);
    }

    function _resetUploadCard() {
        const host = document.getElementById('upload-card');
        if (host) { host.hidden = true; host.innerHTML = ''; }
        const place = document.getElementById('place-file');
        if (place) place.hidden = true;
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
    
    const _setsClient = createDatasetSetsClient();
    const _offerTicks = createOfferTicks(() => { try { return convenienceStorage(Config.SERVER_CONFIG, window); } catch { return null; } });      // the site's storage setting is known only after start
    const _bootNavigation = { type: 'navigate' };      // 'reload' or 'back_forward' for the open of a page that carries on where it was (no offer then)
    const _writeFlag = createWriteFlagUi({ notify: (...a) => _showNotification(...a), reopen: (path) => window.annzarro.openDataset(path), changed: (path) => _saveInDataset.recheck(path) });
    const _saveDest = createSaveDestination();
    const _saveInDataset = createSaveInDataset({ sessionManager: SessionManager, notify: (...a) => _showNotification(...a), hideDialog: () => _hideSessionModal(), destination: _saveDest, writeFlag: _writeFlag });
    const _dialogNote = dialogNote;
    const _askInCard = askInCard;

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
            _showNotification('Panel set downloaded', savedNoticeFor('file', result.fileName || name, currentPlaceTexts()), 'success');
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
            // The choice in "Save to": the dataset asks its question first, a file is written in the browser, the server saves
            if (_saveDest.current() === 'dataset') return _saveInDataset.ask();
            if (_saveDest.current() === 'file') return _handleSessionDownload();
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
            
            const asked = _saveDest.asked();
            if (asked && !asked.counts) return;      // the second click of a double click is no answer
            _saveDest.askOverwrite(null);
            
            let left = false;       // the user closed this dialog meanwhile: it says nothing any more, and another one may stand there
            document.getElementById('session-modal').addEventListener('hide.bs.modal', () => { left = true; }, { once: true });
            const result = await SessionManager.saveSession(sanitizedName, asked ? asked.version : undefined);
            if (result.status === 'success') {
                if (!left) _hideSessionModal();
                _showNotification('Panel set saved', savedNoticeFor('server', sanitizedName, currentPlaceTexts()), 'success');
                if (result.fingerprintPending) _noticeFingerprintPending();
            } else if (left) {
                _showNotification('Panel set not saved', `"${sanitizedName}" was not saved: ${result.message}`, 'warning', 0);
            } else if (result.taken) {
                _saveDest.askOverwrite(result.taken, `${overwriteQuestion(result.taken, getPlaceFacts().username)}; or type another name.`);
            } else {
                _saveDest.note(failureLine(result, 'Saving this panel set'), 'danger');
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
        if (!el) { showRefresh({ allowed: true }); return; }
        try {
            const response = await fetch(Config.API.AUTH_ME);
            if (!response.ok) { showRefresh({ allowed: true }); return; }
            const me = await response.json();
            _refreshPlan = refreshPlan(me);
            showRefresh(_refreshPlan);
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
            if (badge.href && !el.dataset.signOut) {
                el.dataset.signOut = '1';
                el.href = badge.href;
                // logging out is a POST with the page's token; the href is the fallback
                el.addEventListener('click', (event) => { event.preventDefault(); signOut().then((not) => { if (not) _showNotification(not.title, not.message, 'error'); }); });
            }
            el.hidden = false;
            Config.showVersion();
        } catch (error) {
            showRefresh({ allowed: true });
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
            if (action) same.azAction = action;      // its button is for what was done last
            _armNotification(same.id, duration); return same.id;
        }
        const { replace } = planReplacement(shown.map(el => ({ id: el.id, type: el.dataset.type, stays: el.dataset.stays })), type);
        replace.forEach(_dropNotification);

        // Generate a unique ID for this notification
        const notificationId = `notification-${Date.now()}-${_notificationCounter++}`;

        // Create the notification element
        const notification = document.createElement('div');
        notification.id = notificationId;
        notification.className = `notification notification-${type}`;
        notification.dataset.key = key;
        notification.dataset.type = type;
        if (duration === 0 && type !== 'error') notification.dataset.stays = '1';      // only its close button takes it away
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
        if (action && typeof action.run === 'function') { notification.azAction = action;
            const actionBtn = document.createElement('button');
            actionBtn.type = 'button';
            actionBtn.className = 'btn btn-sm btn-link notification-action';
            actionBtn.textContent = action.label || 'Undo';
            actionBtn.onclick = (e) => {
                e.preventDefault();
                e.stopPropagation();
                _removeNotification(notificationId);
                notification.azAction.run();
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
            } catch {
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
    
    /** The F1 help (app/shortcut-help.js); built when first asked for, so it reads the paste rules in force then. @private */
    const _shortcutHelp = createShortcutHelp({
        config: Config, desktop: () => isDesktop(), refresh: () => _refreshPlan.allowed,
        pasteSettings: () => pasteSettings((key, fallback) => Policy.get(key, fallback)),
        cellName: () => DataManager.cellNameAt(0),
        onPolicyChange: (cb) => Policy.onChange(cb)
    });
    function _showKeyboardShortcutsHelp() { _shortcutHelp.show(); }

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
     * The cell is located the way the focused cell box does (also on a dataset whose names stay on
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
        installCopyControls({ targetTile: _targetTile, mac: /Mac|iPod|iPhone|iPad/.test(navigator.platform) });   // Ctrl/Cmd+C copies the plot (app/copy-controls.js)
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
        // the capture phase). Cmd/Ctrl+O opens the dataset browser, Cmd/Ctrl+Shift+L the Load panel set dialog;
        // neither opens over another dialog.
        document.addEventListener('keydown', (e) => {
            const shortcuts = Config.KEYBOARD_SHORTCUTS;
            const otherModal = document.querySelector('.modal.show:not(#dataset-browser)');
            if (matchesShortcut(e, shortcuts.OPEN_DATASET)) {
                e.preventDefault();
                if (!otherModal && !_browser.isOpen()) _opener.request();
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
            if (isDesktop() && matchesShortcut(e, shortcuts.REFRESH_DATASETS)) {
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
            
            // Load panel set (L): never over a dialog, as the chord
            if (matchesShortcut(e, shortcuts.LOAD_SESSION_KEY)) {
                e.preventDefault();
                if (!document.querySelector('.modal.show') && !_browser.isOpen()) _showLoadSessionModal();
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
            
            // Toggle controls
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
    applyHostWords();       // the static headings of index.html read right for this host (utils/host-words.js)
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