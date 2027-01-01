/**
 * The cell subset in the UI: the header's cell count and badge, and the
 * dialog that changes the subset (issue #7).
 *
 * The header always says how many cells are shown, of how many, and with
 * which seed; the badge opens the dialog. The dialog edits a spec
 * (utils/subset.js), previews what the server would select for it, and
 * hands the spec to `onApply`, which reloads the open view on those cells.
 */
import { Config } from './config.js';
import { DataManager } from './data-manager.js'; import { DatasetState } from './utils/dataset-state.js';
import { PanelManager } from './panel-manager.js';
import { getColumnKey } from './panels/table-utilities/table-data.js';
import { createConditionEditor } from './subset-conditions.js';
import {
    MAX_SEED, canonicalSubset, subsetParam, describeSubset,
    describeCondition, searchBuilderToWhere, describeParts, partSpec
} from './utils/subset.js';
import {
    presetSizes, partsFor, initialSize, largestRegularSize, DEFAULT_LARGE_PLOT_POINTS, BROWSER_POINT_CEILING, shortCount, estimateLoad, formatSeconds, recordServer, serverSeconds, loadSamples
} from './utils/subset-presets.js';
import { escapeHtml } from './utils/session-permissions.js';
import { MAX_BALANCE_GROUPS } from './utils/categories.js';
import { subsetCheck, subsetProbe, maxSubsetCells, headroomText, refusalText, resetLearned, ledger, formatGB, MEMORY_EVENT, threeDGrowth, grantLoad, endLoadGrant } from './utils/memory-guard-ui.js';
import { roundDownNice } from './utils/memory-guard.js';
import { DORMANT_CLEARED_NOTE } from './ui/subset-dormant.js';
import { bindPartBox, showPart } from './ui/part-box.js';
import { findDormant, readFiltered } from './subset-levels.js';
import { growthVerdict, subsampleSize, primaryChoice, loadAllTries, growthLines, growthWords } from './utils/growth-guard.js';

/** The ceiling a refused size chip names, short (memory-guard.js bindingLabel). */
const CHIP_BINDING = { heap: 'JS memory', total: 'memory', buffers: 'buffers' };

import { count as fmt } from './utils/count.js';
/** Groups of a balance the preview line names; the rest are counted, and all of them are in the line's title. */
const GROUPS_SHOWN = 4;
/** document event that opens the dialog; detail is open()'s options, e.g. { preset: 'largest-regular' } */
const OPEN_EVENT = 'annzarro:open-subset';
const OVER_CEILING = `<span class="sp-warn" title="Above ${fmt(BROWSER_POINT_CEILING)} points the browser tab may run out of memory">may exceed browser memory</span>`;

const SubsetControl = (function() {
    let _onApply = null;
    let _keptIntent = () => ({});     // what the user chose of the subset: {size, where, balance}
    let _keptSize = () => undefined;   // the subset size the user chose last (utils/subset-carry.js)
    let _growthSkip = () => false;     // "Don't ask again in this session", ticked in the switch question (main.js)
    let _before = null;                // the cells shown when the dialog opened: what the growth guard compares with
    let _previewAsked = 0;             // previews asked for; _previewPending while the last one is still to answer
    let _previewPending = false;
    let _modal = null;
    let _el = null;            // modal root
    let _columns = [];         // [{name, type}] obs columns of the open dataset
    let _dormantBefore = [];   // the dormant parts the dialog opened with (ui/subset-dormant.js)
    let _filter = null;        // the condition editor (subset-conditions.js): the rows of the Filter
    let _previewSeq = 0;
    let _previewTimer = null;
    let _nTotal = 0;           // cells in the dataset
    let _eligible = 0;         // cells passing the filter (the last preview's)
    let _previewBlocked = false;   // the preview says the spec cannot be applied
    let _probeTried = 0;           // the size the browser refused to allocate and the user is about to try
    let _savedBalance = null;      // the balance column chosen before "All" switched Sampling off
    let _memoryBlocked = false;    // the browser memory guard says it does not fit

    /**
     * Bind the header badge. `onApply(spec|null)` reloads the view;
     * `keptSize()` is the subset size the user chose last, `keptIntent()` all they chose of it (size, filter, balance).
     */
    function init({ onApply, keptSize = null, keptIntent = null, growthSkip = null }) {
        _onApply = onApply;
        if (growthSkip) _growthSkip = growthSkip;
        if (keptSize) _keptSize = keptSize;
        if (keptIntent) _keptIntent = keptIntent;
        const button = document.getElementById('subset-button');
        if (button) button.addEventListener('click', () => open());
        // other modules open the dialog without importing it (OPEN_EVENT)
        document.addEventListener(OPEN_EVENT, (e) => open((e && e.detail) || {}));
        const prev = document.getElementById('subset-part-prev');
        const next = document.getElementById('subset-part-next');
        if (prev) prev.addEventListener('click', () => step(-1));
        if (next) next.addEventListener('click', () => step(1));
        bindPartBox({ goTo, refresh: update });
    }

    // The part asked for and not shown yet: {part}. The reply of /data/subset
    // replaces DataManager's subset long before the plots show the cells, so
    // the part to step from, the number in the box and the arrows follow this.
    let _pending = null;

    // The dialog's choice, until its cells are shown: {info}, what the header
    // says meanwhile. The header names the cells asked for at once, also when
    // an earlier request is still reading its cells and this one waits behind
    // it; the last request is the one it follows.
    let _requested = null;

    /** The 0-based part the view is on, or going to. */
    function _partNow(info) {
        const parts = describeParts(info);
        return _pending ? _pending.part : (parts ? parts.part : null);
    }

    /** Show the part `delta` away (the ‹ › buttons). Same view, other cells. */
    function step(delta) {
        const info = DataManager.getSubset();
        const here = _partNow(info);
        if (here === null) return;
        _goToSpec(partSpec(info, here + delta, false, here), here + delta);
    }

    /** Show part `part` (0-based; a typed number past the end shows the last). */
    function goTo(part) {
        const info = DataManager.getSubset();
        const here = _partNow(info);
        const parts = describeParts(info);
        const target = parts && Number.isFinite(part) ? Math.min(Math.max(Math.trunc(part), 0), parts.parts - 1) : null;
        _goToSpec(partSpec(info, part, true, here === null ? undefined : here), target);
        update();   // an unchanged or invalid entry snaps back to the current part
    }

    /**
     * Ask for a part. The box and the arrows show it at once; the request
     * runs on (onApply returns when the cells are shown, or a later request
     * took over), and the box follows the last request until it is done, or
     * until onApply calls `over`: its cells do not come.
     */
    function _goToSpec(spec, target) {
        if (!spec || !_onApply) return;
        const mine = _pending = { part: target };
        update();
        const over = () => {
            if (_pending !== mine) return;
            _pending = null;
            update();
        };
        Promise.resolve(_onApply(spec, { step: true, over })).catch(() => {}).finally(over);
    }

    /** Refresh the header's cell count and badge from the DataManager. */
    function update() {
        const bare = DatasetState.get().status === 'nodata', none = bare || !DataManager.getCurrentDataset();      // bare: a view without data, nothing of the dataset left is named
        const count = document.getElementById('cell-count'), button = document.getElementById('subset-button');
        const reply = DataManager.getSubsetReply();
        const text = describeSubset(_requested ? _requested.info : (DataManager.getSubset() || reply),
            reply ? reply.n_total : (DataManager.getCells() || []).length, _keptSize(), _keptIntent());
        if (count && bare) { count.title = ''; count.classList.remove('subset-pending'); } else if (count) {
            count.textContent = text.count;
            count.title = text.title;
            // the cells asked for, not yet shown: marked, so that it can be told from the cells loaded
            count.classList.toggle('subset-pending', !!_requested);
            count.setAttribute('data-pending', _requested ? 'true' : 'false');
        }
        if (button) {
            button.hidden = none;
            // one span per part: a narrow header shortens the badge from
            // its end (styles.css .subset-badge), the seed and the balance
            // name stay; the title has it all
            button.textContent = '';
            (text.badgeParts || [text.badge]).forEach((part, i) => {
                const span = document.createElement('span');
                span.className = i === 0 ? 'sb-part sb-first' : 'sb-part';
                span.textContent = i === 0 ? part : ` · ${part}`;
                button.appendChild(span);
            });
            button.setAttribute('aria-label', text.badge);
            button.title = text.title;
            button.classList.toggle('subset-active', text.active);
            button.setAttribute('aria-busy', _requested ? 'true' : 'false');
            button.classList.toggle('subset-pending', !!_requested);
        }
        const box = document.getElementById('subset-parts');
        const parts = describeParts(DataManager.getSubset());
        if (box) {
            box.hidden = !parts || none;
            if (parts) {
                // a part asked for shows as the part (the cells follow)
                const shown = _pending ? Math.min(Math.max(_pending.part, 0), parts.parts - 1) : parts.part;
                box.title = parts.title;
                box.setAttribute('aria-busy', _pending ? 'true' : 'false');
                box.classList.toggle('subset-parts-busy', !!_pending);
                showPart(shown, parts.parts);
                const count = document.getElementById('subset-part-count');
                if (count) count.textContent = fmt(parts.parts);
                const prev = document.getElementById('subset-part-prev');
                const next = document.getElementById('subset-part-next');
                // still clickable while loading: another step goes on from here
                if (prev) prev.disabled = !(shown > 0);
                if (next) next.disabled = !(shown < parts.parts - 1);
            }
        }
    }

    // -- dialog --------------------------------------------------------------

    function _build() {
        const el = document.createElement('div');
        el.className = 'modal fade';
        el.id = 'subset-modal';
        el.tabIndex = -1;
        el.setAttribute('aria-hidden', 'true');
        el.setAttribute('aria-labelledby', 'subset-modal-title');
        el.innerHTML = `
          <div class="modal-dialog modal-dialog-scrollable subset-modal-dialog">
            <div class="modal-content">
              <div class="modal-header">
                <h5 class="modal-title" id="subset-modal-title">Cell subset</h5>
                <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
              </div>
              <div class="modal-body subset-dialog">
                <div class="subset-head">
                  <div class="form-check form-switch m-0">
                    <input class="form-check-input" type="checkbox" id="subset-enabled">
                    <label class="form-check-label" for="subset-enabled">Show a subset of the cells</label>
                  </div>
                  <span class="subset-total" id="subset-total"></span>
                </div>
                <div class="small text-muted" id="subset-dormant-note" hidden></div>
                <div id="subset-fields">
                  <div class="subset-section-label" id="subset-presets-label">Cells to show
                    <span class="subset-hint">fast → complete</span></div>
                  <div class="subset-presets" id="subset-presets" role="group" aria-labelledby="subset-presets-label">
                    <label class="subset-preset subset-preset-all" id="subset-preset-all"
                           title="Every cell passing the filter (one part)">
                      <input class="subset-preset-input" type="checkbox" id="subset-n-all">
                      <span class="sp-n">All</span><span class="sp-time"></span>
                      <span class="sp-parts">every cell</span>
                    </label>
                  </div>
                  <div class="subset-estimate-note" id="subset-estimate-note"></div>
                  <div class="subset-grid">
                    <label class="subset-label" for="subset-n">Cells</label>
                    <div class="subset-field subset-n-field">
                      <input type="number" class="form-control form-control-sm" id="subset-n" min="1" step="1">
                      <span class="subset-n-parts" id="subset-n-parts"></span>
                    </div>
                    <label class="subset-label" for="subset-seed">Seed</label>
                    <div class="subset-field">
                      <div class="input-group input-group-sm">
                        <input type="number" class="form-control" id="subset-seed" min="0" max="${MAX_SEED}" step="1">
                        <button class="btn btn-outline-secondary" type="button" id="subset-new-seed" title="Draw another seed">New seed</button>
                      </div>
                    </div>
                    <label class="subset-label" for="subset-balance">Sampling</label>
                    <div class="subset-field">
                      <select class="form-select form-select-sm" id="subset-balance"></select>
                    </div>
                    <span class="subset-label">Filter</span>
                    <div class="subset-field">
                      <div id="subset-conditions"></div>
                      <div class="subset-filter-actions">
                        <button type="button" class="btn btn-sm btn-outline-secondary" id="subset-add-condition">Add condition</button>
                        <button type="button" class="btn btn-sm btn-link" id="subset-clear-filter" hidden title="Remove every condition">Clear filter</button>
                        <button type="button" class="btn btn-sm btn-link" id="subset-reset-filter" hidden title="Back to the filter this dialog opened with">Reset</button>
                        <span class="small text-muted">or a cell table's filter:</span>
                        <span class="subset-import">
                          <select class="form-select form-select-sm" id="subset-table" aria-label="Cell table"></select>
                          <button type="button" class="btn btn-sm btn-outline-secondary" id="subset-import">Use</button>
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
                <div id="subset-use-note" class="subset-preview small text-warning-emphasis" role="status" hidden></div>
                <div id="subset-preview" class="subset-preview small" role="status" aria-live="polite"></div>
                <div id="subset-guard" class="subset-guard small text-warning-emphasis" role="status" aria-live="polite" hidden></div>
                <details class="subset-help small text-muted">
                  <summary>How subsets and load times work</summary>
                  <p>Every panel, table and share link uses the same cells. The same seed always selects
                    the same cells, and more cells with the same seed keeps every cell of fewer.</p>
                  <p>A subset of n cells is part 1 of k = ⌈eligible / n⌉ disjoint parts that together hold
                    every cell passing the filter; step through them with ‹ › next to the badge.</p>
                </details>
              </div>
              <div class="modal-footer">
                <span class="subset-memory" id="subset-memory" role="status" aria-live="polite"></span>
                <button type="button" class="btn btn-link btn-sm" id="subset-memory-reset" hidden
                  title="Forget the extra margin this browser keeps since its tab ended, and check again">Reset the margin</button>
                <button type="button" class="btn btn-primary" id="subset-apply">Apply</button>
                <button type="button" class="btn btn-primary" id="subset-load-all" hidden></button>
                <button type="button" class="btn btn-outline-primary" id="subset-load-sample" hidden></button>
                <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Cancel</button>
              </div>
            </div>
          </div>`;
        document.body.appendChild(el);
        const q = (id) => el.querySelector(`#${id}`);
        q('subset-enabled').addEventListener('change', () => { _syncEnabled(); _renderPresets(); _schedulePreview(); });
        q('subset-n-all').addEventListener('change', () => {
            // "All" is a size like the others: choosing it turns the subset on
            if (q('subset-n-all').checked) q('subset-enabled').checked = true;
            _syncEnabled(); _renderPresets(); _schedulePreview();
        });
        q('subset-presets').addEventListener('click', (e) => {
            const chip = e.target.closest('button.subset-preset');
            if (chip) _choose(Number(chip.dataset.n));
        });
        q('subset-n').addEventListener('input', _renderPresets);
        ['subset-n', 'subset-seed', 'subset-balance'].forEach(id => q(id).addEventListener('input', _schedulePreview));
        q('subset-new-seed').addEventListener('click', () => {
            q('subset-seed').value = String(Math.floor(Math.random() * 100000));
            _schedulePreview();
        });
        _filter = createConditionEditor({
            box: q('subset-conditions'), columns: () => _columns, addButton: () => q('subset-add-condition'),
            onChange: () => { _syncFilterActions(); _schedulePreview(); }, onEnter: _enterApplies,
            onForget: () => { _syncEnabled(); _syncApply(); _syncFilterActions(); }
        });
        q('subset-add-condition').addEventListener('click', () => _filter.add());
        q('subset-clear-filter').addEventListener('click', () => { _useNote(''); _filter.clear(); });
        q('subset-reset-filter').addEventListener('click', () => { _useNote(''); _filter.reset(); });
        q('subset-import').addEventListener('click', _importTableFilter);
        q('subset-apply').addEventListener('click', () => _apply());
        q('subset-load-all').addEventListener('click', () => _apply());
        q('subset-load-sample').addEventListener('click', () => { if (_guard && _guard.subsample) _apply(_guard.subsample); });
        // the dialog follows MEMORY_EVENT, which the reset raises
        q('subset-memory-reset').addEventListener('click', () => resetLearned());
        // a panel closed or drawn while the dialog is open changes what fits
        document.addEventListener(MEMORY_EVENT, () => { if (el.classList.contains('show')) _renderPresets(); });
        el.querySelector('#subset-dormant-note').textContent = DORMANT_CLEARED_NOTE;
        return el;
    }

    /**
     * Open the dialog on the current subset. `preset: 'largest-regular'`
     * chooses the largest size a regular Cell Plot draws (at most
     * Config.DEFAULTS.LARGE_PLOT_POINTS points; every passing cell when they
     * fit), for "subset to get hover and click back".
     */
    async function open(opts = {}) {
        const datasetPath = DataManager.getCurrentDataset();
        if (!datasetPath) return;
        if (!_el) _el = _build();
        if (!_modal) _modal = new bootstrap.Modal(_el);
        const q = (id) => _el.querySelector(`#${id}`);

        const reply = DataManager.getSubsetReply() || {};
        const defaults = reply.defaults || { size: 100000, seed: 0, threshold: 200000 };
        const current = DataManager.getSubset();
        const spec = current ? current.subset : null;
        const nTotal = reply.n_total || (DataManager.getCells() || []).length;

        const structure = await DataManager.getDatasetStructure(datasetPath);
        const info = (structure.obs && structure.obs.columns_info) || {};
        _columns = ((structure.obs && structure.obs.columns) || [])
            .filter(name => name !== '_index')
            .map(name => ({ name, type: (info[name] && info[name].type) || '',
                            nCategories: info[name] && typeof info[name].n_categories === 'number'
                                ? info[name].n_categories : null }));

        _nTotal = nTotal;
        _before = current && Number.isFinite(current.n) ? current.n : nTotal;
        _eligible = (current && current.n_eligible) || nTotal;
        q('subset-enabled').checked = !!spec;
        const kept = _keptSize();
        q('subset-n').value = String(spec && spec.n !== null ? spec.n
            : initialSize(Number.isInteger(kept) ? kept : defaults.size, nTotal));
        q('subset-n').max = String(nTotal);
        q('subset-n-all').checked = !!spec && spec.n === null;
        q('subset-n').disabled = q('subset-n-all').checked;
        q('subset-seed').value = String(spec ? spec.seed : defaults.seed);

        const balance = q('subset-balance');
        // A column with more than MAX_BALANCE_GROUPS categories is offered
        // disabled, with its count: one group per cell (a barcode column) is
        // no balance, and the server refuses it (too_many_categories).
        const limit = MAX_BALANCE_GROUPS;
        balance.innerHTML = '<option value="">Uniform</option>' + _columns
            .filter(c => /categor|bool|str|object/i.test(c.type))
            .map(c => (c.nCategories !== null && c.nCategories > limit
                ? `<option value="${escapeHtml(c.name)}" disabled>Balanced across ${escapeHtml(c.name)} `
                  + `(${c.nCategories.toLocaleString('en-US')} categories, over ${limit.toLocaleString('en-US')})</option>`
                : `<option value="${escapeHtml(c.name)}">Balanced across ${escapeHtml(c.name)}</option>`))
            .join('');
        balance.value = spec && spec.balance ? spec.balance : '';
        _savedBalance = null;

        _filter.set(spec && spec.where ? spec.where : []);
        _filter.setDormant(await findDormant((_keptIntent() || {}).where, _columns));
        _dormantBefore = _filter.dormant();
        _filter.markOpened();
        _syncFilterActions();
        _useNote('');
        _renderTables();
        _syncEnabled();
        _renderPresets();
        if (opts && opts.preset === 'largest-regular') _chooseLargestRegular();
        _modal.show();
        _schedulePreview();
    }

    function _syncEnabled() {
        const on = _el.querySelector('#subset-enabled').checked;
        const note = _el.querySelector('#subset-dormant-note');
        note.hidden = on || !_filter.dormant().length;
        _el.querySelector('#subset-fields').classList.toggle('subset-disabled', !on);
        // the size presets stay live: choosing one turns the subset on
        _el.querySelectorAll('#subset-fields .subset-grid input, #subset-fields .subset-grid select, #subset-fields .subset-grid button')
            .forEach(node => { node.disabled = !on || (node.id === 'subset-n' && _el.querySelector('#subset-n-all').checked); });
        _syncBalance();
    }

    /**
     * Every cell passing the filter cannot be balanced (the server wants a number of cells): with "All" the Sampling select is off and says so,
     * and the column chosen comes back when a number is chosen again. The same rule as a dataset switch applies (utils/subset-carry.js preflightSpec).
     */
    function _syncBalance() {
        const select = _el.querySelector('#subset-balance');
        const all = _el.querySelector('#subset-n-all').checked;
        if (all) {
            if (select.value) _savedBalance = select.value;
            select.value = '';
            select.disabled = true;
        } else if (_savedBalance !== null) {
            select.value = _savedBalance;
            _savedBalance = null;
        }
        select.options[0].textContent = all ? 'Uniform (every cell is shown)' : 'Uniform';
    }

    /** Points above which a Cell Plot uses large-plot mode (as large-plot.js reads it). */
    function _threshold() {
        const v = Config.DEFAULTS && Config.DEFAULTS.LARGE_PLOT_POINTS;
        return typeof v === 'number' && v >= 0 ? v : DEFAULT_LARGE_PLOT_POINTS;
    }

    /** A size preset was chosen: show a subset of `n` cells. */
    function _choose(n) {
        const q = (id) => _el.querySelector(`#${id}`);
        q('subset-enabled').checked = true;
        q('subset-n-all').checked = false;
        q('subset-n').value = String(n);
        _syncEnabled();
        _renderPresets();
        _schedulePreview();
    }

    function _chooseLargestRegular() {
        const n = largestRegularSize(_eligible, _threshold());
        if (n === null) {
            const q = (id) => _el.querySelector(`#${id}`);
            q('subset-enabled').checked = true;
            q('subset-n-all').checked = true;
            _syncEnabled();
            _renderPresets();
        } else {
            _choose(n);
        }
    }

    function _estimate(n) {
        return estimateLoad(n, { nTotal: _nTotal, threshold: _threshold(),
            serverTime: serverSeconds(DataManager.getCurrentDataset()) });
    }

    function _timeHtml(est) {
        const source = est.calibrated ? 'this session\'s plots' : 'a laptop benchmark';
        const title = est.extrapolated
            ? `Extrapolated: ${source} timed plots of up to ${fmt(est.measuredUpTo)} points of this kind`
            : `Estimated from ${source}`;
        return `<span class="sp-time${est.extrapolated ? ' sp-extrapolated' : ''}" title="${escapeHtml(title)}">${formatSeconds(est.seconds)}</span>`;
    }

    /**
     * The size presets for the eligible cells, each with its parts and
     * estimated load time, the large-plot marker, and the note on where the
     * estimates come from.
     */
    function _renderPresets() {
        if (!_el) return;
        const q = (id) => _el.querySelector(`#${id}`);
        const box = q('subset-presets');
        const allChip = q('subset-preset-all');
        const threshold = _threshold();
        const on = q('subset-enabled').checked;
        const all = q('subset-n-all').checked;
        const n = Number(q('subset-n').value);
        const divider = `<div class="subset-large-divider" role="note">Large-plot mode above ${shortCount(threshold)} points:
            no table filters or extra hover columns</div>`;
        let marked = false;
        let html = '';
        // the largest size that fits in the browser's memory with the panels open
        const fitsUpTo = _maxCells(threshold);
        for (const size of presetSizes(_eligible)) {
            const est = _estimate(size);
            if (est.large && !marked) { html += divider; marked = true; }
            const parts = partsFor(_eligible, size);
            const pressed = on && !all && n === size;
            const mem = size > fitsUpTo ? _memoryWhy(size, threshold) : null;
            html += `<button type="button" class="subset-preset${est.large ? ' sp-large' : ''}${est.overCeiling && !mem ? ' sp-over' : ''}${mem ? ' sp-memory' : ''}"
                data-n="${size}" aria-pressed="${pressed}"
                title="${escapeHtml(mem ? mem.title : `${fmt(size)} cells, part 1 of ${fmt(parts)}`)}">
                <span class="sp-n">${shortCount(size)}</span>${_timeHtml(est)}
                <span class="sp-parts">${parts >= 10000 ? shortCount(parts) : fmt(parts)} parts</span>${mem ? mem.chip : (est.overCeiling ? OVER_CEILING : '')}</button>`;
        }
        const estAll = _estimate(_eligible);
        if (estAll.large && !marked) html += divider;
        // a chip put in anew under a press takes no click: only what changed is written, and "All" stays where it is
        if (box._drawn !== html) { while (allChip.previousSibling) allChip.previousSibling.remove(); allChip.insertAdjacentHTML('beforebegin', html); box._drawn = html; }
        allChip.classList.toggle('sp-large', estAll.large);
        const memAll = _eligible > fitsUpTo ? _memoryWhy(_eligible, threshold) : null;
        allChip.classList.toggle('sp-over', estAll.overCeiling && !memAll);
        allChip.classList.toggle('sp-memory', !!memAll);
        allChip.title = memAll ? memAll.title : 'Every cell passing the filter (one part)';
        q('subset-n-all').disabled = false;       // a size the estimate rules out is a try, not a refusal (amendment 1)
        for (const old of allChip.querySelectorAll('.sp-warn, .sp-mem')) old.remove();
        if (memAll) allChip.insertAdjacentHTML('beforeend', memAll.chip);
        else if (estAll.overCeiling) allChip.insertAdjacentHTML('beforeend', OVER_CEILING);
        allChip.classList.toggle('active', on && all);
        const parts = _eligible ? shortCount(_eligible) : 'every cell', said = allChip.querySelector('.sp-parts'), old = allChip.querySelector('.sp-time');
        if (said.textContent !== parts) said.textContent = parts;
        if (old.outerHTML !== _timeHtml(estAll)) old.outerHTML = _timeHtml(estAll);

        const partsLabel = q('subset-n-parts');
        partsLabel.textContent = on && !all && n > 0 && _eligible
            ? `${fmt(partsFor(_eligible, n))} part${partsFor(_eligible, n) === 1 ? '' : 's'} · ${formatSeconds(_estimate(n).seconds)}`
            : '';
        q('subset-total').textContent = _nTotal
            ? (_eligible !== _nTotal ? `${fmt(_eligible)} of ${fmt(_nTotal)} cells pass the filter` : `${fmt(_nTotal)} cells`)
            : '';

        _renderMemory(threshold);

        const samples = loadSamples();
        const upTo = samples.reduce((m, x) => Math.max(m, x.n), 0);
        q('subset-estimate-note').innerHTML = samples.length
            ? `Load times are estimates from this session's ${samples.length} timed plot${samples.length === 1 ? '' : 's'}
               (up to ${fmt(upTo)} points); <span class="sp-extrapolated">gray</span> ones are extrapolated.`
            : `Load times are defaults from a laptop benchmark until this session has drawn a plot;
               <span class="sp-extrapolated">gray</span> ones are extrapolated.`;
    }

    /** The largest subset that fits next to what the open panels hold (memory-guard-ui.js). */
    function _maxCells(threshold) {
        try {
            return maxSubsetCells(Math.max(_eligible, _nTotal), threshold);
        } catch (error) {
            console.warn('Browser memory check failed', error);
            return Infinity;
        }
    }

    /** Why `n` cells do not fit: the chip's line and its title. */
    function _memoryWhy(n, threshold) {
        const r = subsetCheck(n, threshold);
        return {
            title: refusalText(r, 'Close a panel or choose a smaller size.'),
            chip: `<span class="sp-mem">needs ~${formatGB(r.needBytes)}${CHIP_BINDING[r.binding] ? ` of ${CHIP_BINDING[r.binding]}` : ''}</span>`,
            result: r
        };
    }

    /** Cells the dialog's spec would show: every cell, every passing cell, or the size typed. */
    function _cellsOfSpec() {
        const q = (id) => _el.querySelector(`#${id}`);
        if (!q('subset-enabled').checked) return _nTotal;
        if (q('subset-n-all').checked) return _eligible || _nTotal;
        return Math.min(Number(q('subset-n').value) || 0, _eligible || _nTotal);
    }

    /**
     * The footer's headroom line, and Apply refused (with why) when the
     * spec's cells would not fit. A subset applies to every plot, so this
     * is the prediction for all of them together.
     */
    function _renderMemory(threshold) {
        const line = _el.querySelector('#subset-memory');
        let text = '';
        let learned = false;
        _memoryBlocked = false;
        try {
            text = headroomText();
            const n = _cellsOfSpec();
            const r = n > 0 && ledger.panels().length ? subsetCheck(n, threshold) : null;
            if (r && r.verdict === 'block') {
                _memoryBlocked = true;
                learned = !!r.learned;
                text = `${fmt(n)} cells: ${refusalText(r, 'Close a panel or choose a smaller size.')}`;
                // the largest size that fits with these panels open
                const most = roundDownNice(_maxCells(threshold));
                if (most >= 1 && most < n) text += ` At most ${fmt(most)} cells fit.`;
            } else if (r && r.verdict === 'warn') {
                text = `${fmt(n)} cells may not fit: ${r.why}. ${text}`;
            }
        } catch (error) {
            console.warn('Browser memory check failed', error);
        }
        if (line) {
            line.textContent = text;
            line.classList.toggle('subset-memory--short', _memoryBlocked);
        }
        const reset = _el.querySelector('#subset-memory-reset');
        if (reset) reset.hidden = !learned;
        _syncApply();
    }

    /** The question the dialog's choice raises, or null: the cells would be a lot more than the ones shown (utils/growth-guard.js). A size chosen
     * as a number (a chip, the Cells box) is explicit and never asks. */
    function _guardNow() {
        const q = (id) => _el.querySelector(`#${id}`);
        if (q('subset-enabled').checked && !q('subset-n-all').checked) return null;
        const after = _cellsOfSpec();
        const threshold = _threshold();
        const reply = DataManager.getSubsetReply() || {};
        let memory = null;
        try {
            const r = after > 0 && ledger.panels().length ? subsetCheck(after, threshold) : null;
            if (r) memory = { verdict: r.verdict, why: r.why, refusal: r.verdict === 'block' ? refusalText(r, 'Load the subsample instead.') : undefined };
        } catch { /* the memory line says nothing */ }
        const verdict = growthVerdict({ before: _before, after, defaults: reply.defaults, largeThreshold: threshold, memory, skip: _growthSkip() });
        if (!verdict.ask) return null;
        const subsample = subsampleSize({ eligible: _eligible || after, after, before: _before, kept: _keptSize(), defaults: reply.defaults,
            largeThreshold: threshold, maxCells: _maxCells(threshold) });
        const total = _eligible || _nTotal;
        const words = growthWords({ after, total, subsample, oldName: '' });
        const lines = growthLines({ name: '', before: _before, after, total, largeThreshold: threshold, estimate: _estimate(after), memory, threeD: threeDGrowth(),
            tryAutosave: Config.AUTOSAVE.ENABLED !== false }).slice(1);
        return { after, subsample, words, memory,
            lead: primaryChoice({ after, largeThreshold: threshold, memory, subsample }),
            text: [`You see ${fmt(_before)} cells now.`, ...lines].join(' ') };
    }

    let _guard = null;   // the question standing now (_guardNow), or null

    function _syncApply() {
        if (!_el) return;
        const q = (id) => _el.querySelector(`#${id}`);
        const apply = q('subset-apply');
        const open = !(q('subset-enabled').checked && !q('subset-n-all').checked);   // the size is not a number the user chose
        _guard = _previewPending ? null : _guardNow();
        const box = q('subset-guard');
        box.hidden = !_guard;
        box.textContent = _guard ? _guard.text : '';
        const all = q('subset-load-all'), sample = q('subset-load-sample');
        const say = (button, text) => { if (button.textContent !== text) button.textContent = text; };      // the same words put in anew under a press: WebKit makes no click of it
        // while the preview is in flight the count is not the server's yet: a size that is not a number waits for it
        apply.hidden = !!_guard;
        // a memory block is a try, not a refusal (amendment 1, 3.3): Apply is enabled, labelled for what it risks, and not the primary button
        apply.disabled = _previewBlocked || (open && _previewPending);
        say(apply, _memoryBlocked ? `Try ${fmt(_cellsOfSpec())} cells` : 'Apply');
        apply.className = `btn ${_memoryBlocked ? 'btn-outline-secondary' : 'btn-primary'}`;
        all.hidden = sample.hidden = !_guard;
        if (_guard) {
            say(all, _guard.words.loadAll);
            all.disabled = _previewBlocked;
            all.className = `btn ${loadAllTries(_guard.memory) ? 'btn-outline-secondary' : _guard.lead === 'all' ? 'btn-primary' : 'btn-outline-primary'}`;
            sample.hidden = !_guard.subsample;
            say(sample, _guard.words.dialogSubsample || '');
            sample.title = _guard.words.subsampleTitle;
            sample.disabled = _previewBlocked;
            sample.className = `btn ${_guard.lead === 'subsample' ? 'btn-primary' : 'btn-outline-primary'}`;
        }
    }

    function _renderTables() {
        const select = _el.querySelector('#subset-table');
        const tables = PanelManager.getActivePanels().filter(p => p.getType && p.getType() === 'cell-table');
        select.innerHTML = tables.length
            ? tables.map(p => `<option value="${escapeHtml(p.getId())}">${escapeHtml(p.getTitle ? p.getTitle() : p.getId())}</option>`).join('')
            : '<option value="">no cell table open</option>';
        _el.querySelector('#subset-import').disabled = !tables.length;
    }

    /** The spec the dialog describes, or null for every cell. Throws if malformed. */
    function _spec(forceN) {
        const q = (id) => _el.querySelector(`#${id}`);
        if (forceN === undefined && !q('subset-enabled').checked) return null;
        const all = forceN === undefined && q('subset-n-all').checked;
        const n = forceN !== undefined ? forceN : (all ? null : Number(q('subset-n').value));
        const seed = Number(q('subset-seed').value || 0);
        const spec = { n, seed };
        const balance = q('subset-balance').value || (forceN !== undefined ? _savedBalance : null);
        if (balance) spec.balance = balance;
        if (_filter.get().length) spec.where = _filter.get();
        return canonicalSubset(spec);
    }

    function _schedulePreview() {
        clearTimeout(_previewTimer);
        _previewAsked++;
        // a condition that is not finished is said at once, in muted words (Apply is off until it is): no preview to wait for
        try {
            _spec();
        } catch {
            _previewPending = false;
            _previewNow();      // says why, before its first await: and ends any preview still on its way
            return;
        }
        _previewPending = true;
        _syncApply();
        _previewTimer = setTimeout(_preview, 250);
    }

    /** Say why the spec cannot be applied: muted for what is still to choose, red for what is wrong. */
    function _showSpecError(error) {
        const box = _el.querySelector('#subset-preview');
        box.className = `subset-preview small ${error.incomplete ? 'text-muted' : 'text-danger'}`;
        box.title = '';
        box.textContent = error.message;
        _previewBlocked = true;
    }

    /** The Filter's buttons: Clear from two conditions on, Reset once the filter differs from the one the dialog opened with. */
    function _syncFilterActions() {
        if (!_el || !_filter) return;
        _el.querySelector('#subset-clear-filter').hidden = _filter.get().length < 2;
        _el.querySelector('#subset-reset-filter').hidden = !_filter.isChanged();
    }

    /** Enter in a value box applies, when the footer shows a plain, enabled Apply (not the growth question, not "Try n cells"). */
    function _enterApplies(event) {
        const apply = _el.querySelector('#subset-apply');
        if (apply.hidden || apply.disabled || _guard || _memoryBlocked || apply.textContent !== 'Apply') return;
        event.preventDefault();
        _apply();
    }

    /** Ask the server what the spec selects, without applying it. */
    async function _preview() {
        const asked = _previewAsked;
        try {
            await _previewNow();
        } finally {
            if (_previewAsked === asked) { _previewPending = false; _syncApply(); }
        }
    }

    async function _previewNow() {
        const box = _el.querySelector('#subset-preview');
        const seq = ++_previewSeq;
        const reply = DataManager.getSubsetReply() || {};
        let spec;
        try {
            spec = _spec();
        } catch (error) {
            _showSpecError(error);
            _syncApply();
            return;
        }
        _previewBlocked = false;
        _syncApply();
        if (spec === null) {
            const n = reply.n_total;
            const large = reply.defaults && n > reply.defaults.threshold;
            box.className = `subset-preview small ${large ? 'text-warning-emphasis' : 'text-muted'}`;
            box.textContent = n
                ? `All ${fmt(n)} cells.` + (large ? ' Drawing this many points can make the browser slow or unresponsive.' : '')
                : 'All cells.';
            return;
        }
        box.className = 'subset-preview small text-muted';
        box.textContent = 'Checking…';
        try {
            const params = new URLSearchParams({ dataset_path: DataManager.getCurrentDataset(), subset: subsetParam(spec) });
            const started = performance.now();
            const resp = await fetch(`${Config.API.SUBSET}?${params}`);
            const body = await resp.json().catch(() => ({}));
            if (seq !== _previewSeq) return;
            if (!resp.ok) throw new Error(body.error || `HTTP ${resp.status}`);
            recordServer(DataManager.getCurrentDataset(), body.n_total, (performance.now() - started) / 1000);
            if (body.n_total) _nTotal = body.n_total;
            if (body.n_eligible) _eligible = body.n_eligible;
            _renderPresets();
            const shown = body.subset ? body.n : body.n_total;
            const lines = [`${fmt(shown)} of ${fmt(body.n_total)} cells will be shown.`];
            if (spec.where) lines.push(`${fmt(body.n_eligible)} pass the filter (${spec.where.map(describeCondition).join(' and ')}).`);
            if (body.parts > 1) {
                lines.push(`These are part 1 of ${fmt(body.parts)}; the parts together show every cell once.`);
            }
            let groupsAt = -1;          // the line that names the groups; the title holds them all
            let fullGroups = '';
            if (body.groups) {
                // the first few groups in the line, all of them in its title: 120 groups ran over the help below
                const groups = Object.entries(body.groups).map(([g, c]) => `${g} ${fmt(c.shown)}/${fmt(c.total)}`);
                groupsAt = lines.length;
                fullGroups = `Per group: ${groups.join(', ')}.`;
                lines.push(`Per group: ${groups.slice(0, GROUPS_SHOWN).join(', ')}${groups.length > GROUPS_SHOWN ? ` and ${fmt(groups.length - GROUPS_SHOWN)} more` : ''}.`);
            }
            if (shown === 0) {
                box.className = 'subset-preview small text-danger';
                lines.push('No cell passes the filter.');
                _previewBlocked = true;
                _syncApply();
            } else if (body.defaults && shown > body.defaults.threshold) {
                box.className = 'subset-preview small text-warning-emphasis';
                lines.push('Drawing this many points can make the browser slow or unresponsive.');
            }
            box.textContent = lines.join(' ');
            box.title = groupsAt < 0 ? '' : lines.map((l, i) => (i === groupsAt ? fullGroups : l)).join(' ');
        } catch (error) {
            if (seq !== _previewSeq) return;
            box.className = 'subset-preview small text-danger';
            box.textContent = error.message || String(error);
            _previewBlocked = true;
            _syncApply();
        }
    }

    /** What "Use" could not copy, on a line of its own: a count asked for before or after it does not write over it. '' takes it away. */
    function _useNote(text) {
        const note = _el.querySelector('#subset-use-note');
        note.textContent = text;
        note.hidden = !text;
    }

    /** Copy a cell table's SearchBuilder filter into the conditions. */
    async function _importTableFilter() {
        const id = _el.querySelector('#subset-table').value;
        const panel = PanelManager.getActivePanels().find(p => p.getId() === id);
        if (!panel) return;
        _useNote('');
        const config = panel.getConfig ? panel.getConfig() : {};
        const { unread, booleans, namesOf, oddDays, filter, refused } = await readFiltered(config, _columns, getColumnKey, id);
        if (unread.length) {
            _useNote(`Not copied: the values of ${unread.join(', ')} could not be read.`);
            return;
        }
        const { where, unsupported } = searchBuilderToWhere(filter,
            config.columns || [], getColumnKey, booleans, namesOf, oddDays, refused);
        if (!where.length && !unsupported.length) {
            _useNote('That table has no filter.');
            return;
        }
        const standing = _filter.dormant();
        _filter.set(where);
        _filter.setDormant(standing);
        _syncFilterActions();
        if (unsupported.length) _useNote(`Not copied (the subset cannot apply them to all cells): ${unsupported.join('; ')}.`);
        _schedulePreview();
    }

    /** Apply the dialog's spec; `sampleN` (the guard's "Load n instead") applies it with that many cells. */
    async function _apply(sampleN) {
        let spec;
        try {
            spec = _spec(sampleN);
        } catch (error) {
            // the click is never dead: say what is missing and go to that row
            _showSpecError(error);
            _syncApply();
            if (error.conditionIndex !== undefined) _filter.focusRow(error.conditionIndex);
            return;
        }
        const cells = sampleN === undefined ? _cellsOfSpec() : Math.min(sampleN, _eligible || _nTotal);
        if (sampleN === undefined) {
            _renderMemory(_threshold());
            // the footer says why; a memory block is a try, and the loads that follow pass the guard without a second question (a subset
            // size the browser itself refuses to allocate is refused below)
            endLoadGrant();
            if (_memoryBlocked) grantLoad(cells);
        } else {
            let r = null;
            try { r = ledger.panels().length ? subsetCheck(cells, _threshold()) : null; } catch { /* the probe below decides */ }
            if (r && r.verdict === 'block') {
                const line = _el.querySelector('#subset-memory');
                if (line) { line.textContent = `${fmt(cells)} cells: ${refusalText(r, 'Close a panel or choose a smaller size.')}`; line.classList.add('subset-memory--short'); }
                return;
            }
        }
        // the RAM budget fits it; does the browser give the buffers? (utils/alloc-probe.js)
        const probed = subsetProbe(cells, _threshold());
        if (!probed.ok && _probeTried !== cells) {
            // the browser refused the buffers the plots would need at their modelled peak: say so, and let a second Apply try it (the draw
            // then probes only the buffers it really fills, and ends in its own message if the browser refuses those too)
            _probeTried = cells;
            const line = _el.querySelector('#subset-memory');
            if (line) {
                line.textContent = `${fmt(cells)} cells: ${probed.why}. Apply again to try it, or choose a smaller size.`;
                line.classList.add('subset-memory--short');
            }
            _el.querySelector('#subset-apply').textContent = `Try ${fmt(cells)} cells`;
            return;
        }
        if (!probed.ok) grantLoad(cells);
        _probeTried = 0;
        _modal.hide();
        await _request(spec, cells, { dormant: _filter.dormant(), before: _dormantBefore });
    }

    /** Apply `spec` (its `cells` cells), the header following it from now until the cells are shown. */
    async function _request(spec, cells, carry = null) {
        if (!_onApply) return;
        const reply = DataManager.getSubsetReply();
        const nTotal = reply ? reply.n_total : _nTotal;
        const mine = _requested = {
            info: spec ? { subset: spec, n: cells, n_total: nTotal, n_eligible: _eligible || nTotal }
                : { subset: null, n_total: nTotal }
        };
        update();
        // a later request leaves the header to itself; this one's end (shown, cancelled or failed) shows the cells in effect
        const over = () => {
            if (_requested !== mine) return;
            _requested = null;
            update();
        };
        await Promise.resolve(_onApply(spec, { carry, over })).finally(over);
    }

    return { init, update, open, step, goTo };
})();

export { SubsetControl, OPEN_EVENT };
