/**
 * What a Cell Plot's controls offer while the panel is above the large-plot
 * threshold (large-plot.js), and the rules both share.
 *
 * Above the threshold the panel draws only what large-plot mode can draw. The
 * controls say so instead of letting a choice fail: the axis and colour types
 * the mode cannot draw are disabled, and so are the 3D toggle and z axis,
 * the Hover picker (the tooltip shows the name, position and colour; extra
 * columns are not read) and the table filter (a cell table cannot list this
 * many cells), each with a tooltip naming the way out. Hover, click and the
 * Highlight focused cell toggle work in this mode.
 * Below the threshold (or with a subset on) everything is enabled again, with
 * the tooltips it had before. A 3D Cell Plot above the threshold is drawn in large-plot mode too (large-3d-083.md), up to
 * threeDMax(); above that the 3D toggle is off with the reason on hover and keyboard focus. A toggle that is on keeps its state;
 * styles.css draws it as off while `data-large-off` is set, so it neither
 * reads as on nor loses the user's choice.
 *
 * What the mode draws on each axis is the source registry's to say (largeAccepts: the built-in sources it reads,
 * and each provider's `largeAxes`). DOM only otherwise, so it can be tested without a browser.
 */
import { largeAccepts, getSource, sourcesFor } from '../../utils/source-registry.js';
import { decodeSet, GROUPING_ENTRY } from '../../utils/axis-aggregate.js';

/** Points above which a Cell Plot uses large-plot mode; `defaults` is Config.DEFAULTS. */
export function largeThreshold(defaults) {
  const v = defaults && defaults.LARGE_PLOT_POINTS;
  return typeof v === 'number' && v >= 0 ? v : 1000000;
}

/**
 * The most cells a 3D Cell Plot draws (server ui.defaults.three_d_max_points, Config THREE_D_MAX_POINTS), never below the
 * large-plot threshold: 0 means 3D only up to the threshold, the 0.8.2 rule. `defaults` is Config.DEFAULTS.
 */
export function threeDMax(defaults) {
  const v = defaults && defaults.THREE_D_MAX_POINTS;
  return Math.max(largeThreshold(defaults), typeof v === 'number' && v >= 0 ? v : 100000000);
}

/**
 * The most cells a Cell Plot set to Normal plot is drawn as a normal plot (server ui.defaults.normal_plot_max_points, Config
 * NORMAL_PLOT_MAX_POINTS), never below the large-plot threshold; 0 turns the choice off (the ceiling is then the threshold).
 */
export function normalMax(defaults) {
  const v = defaults && defaults.NORMAL_PLOT_MAX_POINTS;
  return Math.max(largeThreshold(defaults), typeof v === 'number' && v >= 0 ? v : 5000000);
}

/**
 * The strip's tag of a Cell Plot of n cells, above the large-plot threshold, whose table filter is not applied (plot-make.js updateTableEntities).
 * Every way of saving reads it (utils/load-scope.js filterNotApplied): a file has no strip to say it in.
 */
export function largeFilterTag(n, defaults) {
  const limit = largeThreshold(defaults);
  const text = `Table filter not applied: large plot. It shows ${formatPoints(n)} cells, and table filters work up to ${formatPoints(limit)}. `
    + 'Stop filtering, or choose fewer cells.';
  return { text: 'Table filter not applied: large plot', severity: 'warning', title: text, pop: { text,
    actions: [['table-filter-off', 'Stop filtering'], ['subset-regular', `Subset to \u2264${formatPoints(limit)}`]] } };
}

/**
 * Which way a Cell Plot of n cells is drawn, in one place (design-next/large-3d-083-amendment-2.md 2): `large` is true above the
 * large-plot threshold unless the panel says `drawMode: 'normal'` and n is within normalMax(); `held` is 'ceiling' when it says
 * normal above that (the plot is drawn large and says why). The memory guard may hold a normal plot back as well: the gate's own
 * `__azNormalHeld = 'memory'`.
 * @param {Object} defaults - Config.DEFAULTS
 * @param {{drawMode?: string}|null} settings
 * @param {number} n
 * @returns {{large: boolean, held: ?string}}
 */
export function drawPathFor(defaults, settings, n) {
  if (!(n > largeThreshold(defaults))) return { large: false, held: null };
  // with the choice off (the ceiling is the threshold) a stored 'normal' is plainly large: nothing is held back, nothing is said
  if (!settings || settings.drawMode !== 'normal' || !(normalMax(defaults) > largeThreshold(defaults))) return { large: true, held: null };
  return n <= normalMax(defaults) ? { large: false, held: null } : { large: true, held: 'ceiling' };
}

/** The title of an axis choice large-plot mode cannot draw. */
export const TEXT_AXIS_TIP = 'Categorical: use a subset or a numeric column';

/**
 * Whether an obs column's info (from the dataset structure) says its values are
 * labels: a categorical column, or strings stored as text. Large-plot mode draws
 * an axis from numbers only.
 * @param {{type?: string}|undefined} info
 */
export function isTextColumn(info) {
  const t = info && typeof info.type === 'string' ? info.type : '';
  // dtype names as the server reports them: object, str, StringDType(), <U7, |S4 ...
  return t === 'categorical' || /(str|object|unicode)/i.test(t) || /^[<>|=]?[US]\d*$/.test(t);
}

/**
 * The obs columns that cannot be an x or y axis of a large plot.
 * @returns {Set<string>}
 */
export function textObsColumns(structure) {
  const info = structure && structure.obs && structure.obs.columns_info;
  const out = new Set();
  if (info) for (const key of Object.keys(info)) if (isTextColumn(info[key])) out.add(key);
  return out;
}

/** "5M", "95.6M" or "12,000". */
export function formatPoints(n) {
  if (n >= 1e6) return `${Number((n / 1e6).toFixed(1))}M`;
  return Number(n).toLocaleString('en-US');
}

/** The tooltip on a control that large-plot mode turns off. */
export function largePlotTooltip(threshold) {
  return `Not available for more than ${formatPoints(threshold)} cells. Make a subset of up to ${formatPoints(threshold)} cells to use it.`;
}

/** What the 3D toggle (and its tooltip) says above the line a 3D plot is drawn on request: little or nothing is tested beyond it. */
export function threeDLimitTip(n, max) {
  return `3D plots above ${formatPoints(max)} cells are drawn only on request: little or nothing is tested beyond that size. This plot has ${formatPoints(n)}. Click for the estimate and the choice to try it.`;
}

function _off(el, tip) {
  if (!el) return;
  if (el.dataset.largeOff !== '1') {
    el.dataset.largeOff = '1';
    el.dataset.largeWasDisabled = el.disabled ? '1' : '0';
    el.dataset.largeTitle = el.getAttribute('title') || '';
  }
  el.disabled = true;
  el.setAttribute('title', tip);
}

function _on(el) {
  if (!el || el.dataset.largeOff !== '1') return;
  el.disabled = el.dataset.largeWasDisabled === '1';
  if (el.dataset.largeTitle) el.setAttribute('title', el.dataset.largeTitle);
  else el.removeAttribute('title');
  delete el.dataset.largeOff;
  delete el.dataset.largeWasDisabled;
  delete el.dataset.largeTitle;
}

const _WHY = '-why';

/**
 * Give a control a reason that stays reachable: a tooltip on hover and keyboard focus (Bootstrap's, else the native title) and a
 * visually hidden description for screen readers. The control is NOT disabled, and not aria-disabled either: above the line a 3D plot
 * is drawn only on request, and a click on the toggle opens the question (amendment 1, 1.1).
 */
function _withReason(el, tip) {
  if (!el) return;
  if (el.dataset.largeReason !== '1') {
    el.dataset.largeReason = '1';
    el.dataset.largeReasonTitle = el.getAttribute('title') || '';
  }
  const doc = el.ownerDocument;
  const whyId = `${el.id}${_WHY}`;
  let why = doc.getElementById(whyId);
  if (!why) {
    why = doc.createElement('span');
    why.id = whyId;
    why.className = 'visually-hidden';
    el.insertAdjacentElement('afterend', why);
  }
  why.textContent = tip;
  el.setAttribute('aria-describedby', whyId);
  const BS = typeof window !== 'undefined' ? window.bootstrap : null;
  if (BS && BS.Tooltip) {
    el.removeAttribute('title');
    // the tooltip is never disposed (only disabled and enabled again): Bootstrap's show and hide timers read a configuration that dispose
    // removes, a page error when one is pending, and the user may be reading it
    const old = BS.Tooltip.getInstance(el);
    el.setAttribute('data-bs-title', tip);
    if (old) {
      old.enable();
      if (old._config && old._config.title !== tip) { old._config.title = tip; if (typeof old.setContent === 'function') old.setContent({ '.tooltip-inner': tip }); }
    } else {
      new BS.Tooltip(el, { trigger: 'hover focus', container: 'body', placement: 'top', title: tip });
    }
  } else {
    el.setAttribute('title', tip);
  }
}

function _onWithReason(el) {
  if (!el || el.dataset.largeReason !== '1') return;
  const BS = typeof window !== 'undefined' ? window.bootstrap : null;
  if (BS && BS.Tooltip) {
    const tip = BS.Tooltip.getInstance(el);
    if (tip) { tip.hide(); tip.disable(); }
  }
  el.removeAttribute('data-bs-title');
  el.removeAttribute('aria-describedby');
  const why = el.ownerDocument.getElementById(`${el.id}${_WHY}`);
  if (why) why.remove();
  if (el.dataset.largeReasonTitle) el.setAttribute('title', el.dataset.largeReasonTitle);
  else el.removeAttribute('title');
  delete el.dataset.largeReason;
  delete el.dataset.largeReasonTitle;
}

/**
 * Grey out (or restore) the label columns in an obs axis's key select. They stay
 * listed, with a title saying why, so users see the limit instead of a missing column.
 * @param {HTMLSelectElement} keySelect
 * @param {boolean} active  large-plot mode is on
 * @param {Set<string>} blocked  textObsColumns(structure)
 */
export function limitTextAxisOptions(keySelect, active, blocked) {
  if (!keySelect) return;
  const obs = keySelect.dataset.keyType === 'obs';
  for (const option of Array.from(keySelect.options || [])) {
    if (active && obs && blocked && blocked.has(option.value)) _off(option, TEXT_AXIS_TIP);
    else _on(option);
  }
}

/**
 * Grey out (or restore) the sets an axis's item picker lists that large-plot mode cannot draw on that axis: they stay
 * listed, with the provider's reason as the title (a grouping can color a large plot, not be one of its axes).
 * @param {HTMLSelectElement} columnSelect
 * @param {boolean} active  large-plot mode is on
 * @param {string} axis
 */
export function limitSetOptions(columnSelect, active, axis) {
  if (!columnSelect) return;
  for (const option of Array.from(columnSelect.options || [])) {
    const set = decodeSet(option.value);
    const provider = set ? getSource(set.type) : null;
    const reason = provider && provider.largeAxesReason;
    if (active && reason && !largeAccepts(set.type, axis)) _off(option, reason);
    else if (option.dataset.largeOff === '1') _on(option);
  }
}

/**
 * Turn the panel's controls to what large-plot mode supports (`active`), or
 * back. Idempotent; safe to call on every draw.
 * @param {Element} root  the panel (holds the plot controls)
 * @param {boolean} active  the panel shows more points than `threshold`
 * @param {number} threshold
 * @param {Object|null} structure  the dataset structure (text columns)
 * @param {{n?: number, threeDMax?: number, opacityOff?: ?string, normal?: boolean}} [extra]  `normal`: drawn as a normal plot above the
 *   threshold, which keeps every control but the table filter;  `n` cells shown and the line above which 3D is drawn only on
 *   request (the toggle then carries the reason); `opacityOff`: the tooltip of the opacity controls, which a 3D plot above the translucency cap turns off
 */
export function updateLargePlotControls(root, active, threshold, structure = null, extra = {}) {
  if (!root || typeof root.querySelectorAll !== 'function') return;
  // a normal plot above the threshold (drawMode 'normal'): everything is restored except the table filter, which has no cells to filter by
  if (extra.normal && active) {
    updateLargePlotControls(root, false, threshold, structure, { ...extra, normal: false });
    for (const el of root.querySelectorAll('select.table-filter-select')) _off(el, largePlotTooltip(threshold));
    return;
  }
  const tip = largePlotTooltip(threshold);
  const ceiling = typeof extra.threeDMax === 'number' ? extra.threeDMax : Infinity;
  const above3d = active && typeof extra.n === 'number' && extra.n > ceiling;
  const limitTip = above3d ? threeDLimitTip(extra.n, ceiling) : '';
  const set = (el) => (active ? _off(el, tip) : _on(el));
  for (const axis of ['x', 'y', 'z', 'color']) {
    for (const select of root.querySelectorAll(`select.axis-type-select[data-axis="${axis}"]`)) {
      for (const option of Array.from(select.options || [])) {
        if (option.value === GROUPING_ENTRY) {
          // the `grouping` entry is the cell-group source's: a large plot colors by a grouping but cannot draw it as an axis,
          // and the entry says so (the provider's reason), not the mode's general sentence
          const provider = sourcesFor('cell-plot', ['x']).find((p) => p.countEntry);
          if (active && !(provider && largeAccepts(provider.type, axis))) _off(option, (provider && provider.largeAxesReason) || tip);
          else _on(option);
        } else if (!largeAccepts(option.value, axis) && option.value !== '') set(option);
      }
    }
  }
  for (const axis of ['x', 'y', 'z']) {
    for (const select of root.querySelectorAll(`select.axis-column-select[data-axis="${axis}"]`)) limitSetOptions(select, active, axis);
  }
  if (structure) {
    const blocked = textObsColumns(structure);
    for (const axis of ['x', 'y', 'z']) {
      for (const select of root.querySelectorAll(`select.axis-key-select[data-axis="${axis}"]`)) {
        const type = root.querySelector(`select.axis-type-select[data-axis="${axis}"]`);
        select.dataset.keyType = type ? type.value : '';
        limitTextAxisOptions(select, active, blocked);
      }
    }
  }
  for (const el of root.querySelectorAll('select.hover-columns-select, select.table-filter-select')) set(el);
  // a 3D plot above the translucency cap is drawn opaque: its opacity controls say so and keep their value (the tooltip is `opacityOff`)
  for (const el of root.querySelectorAll('[id^="point-opacity-"]')) {
    if (active && extra.opacityOff) _off(el, extra.opacityOff);
    else _on(el);
  }
  // the z selects are limited like x and y and never turned off for the ceiling. The 3D toggle is never off either: above the line (the
  // ceiling, or the largest 3D plot this browser drew) a plot that is not 3D carries the reason on hover and keyboard focus, and a click
  // opens the question; one that is 3D (a link, a stored view, a subset grown) turns 3D off as always
  for (const el of root.querySelectorAll('select.axis-type-select[data-axis="z"]')) _on(el);
  for (const el of root.querySelectorAll('button[id^="z-axis-toggle-"]')) {
    _on(el);
    if (above3d && !(el.classList && el.classList.contains('active'))) _withReason(el, limitTip);
    else _onWithReason(el);
  }
}
