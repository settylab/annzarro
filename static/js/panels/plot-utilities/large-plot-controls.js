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
 * Highlight Focused Cell toggle work in this mode.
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

/** Why the 3D toggle (and the z selects) are off above the ceiling. */
export function threeDLimitTip(n, max) {
  return `3D draws up to ${formatPoints(max)} cells, and this plot has ${formatPoints(n)}. Make a subset of up to ${formatPoints(max)} cells to use 3D.`;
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
 * Turn a control off with a reason that stays reachable: it is NOT given `disabled` (a disabled button cannot be focused, so a
 * keyboard user would never read the reason), but aria-disabled, the class az-ctl-off and a tooltip on hover and keyboard focus
 * (Bootstrap's, else the native title) and a visually hidden description for screen readers. The click handler ignores it.
 */
function _offWithReason(el, tip) {
  if (!el) return;
  if (el.dataset.largeReason !== '1') {
    el.dataset.largeReason = '1';
    el.dataset.largeReasonTitle = el.getAttribute('title') || '';
  }
  el.setAttribute('aria-disabled', 'true');
  el.classList.add('az-ctl-off');
  el.dataset.largeOff = '1';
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
    el.setAttribute('data-bs-title', tip);
    const old = BS.Tooltip.getInstance(el);
    if (old) old.dispose();
    new BS.Tooltip(el, { trigger: 'hover focus', container: 'body', placement: 'top', title: tip });
  } else {
    el.setAttribute('title', tip);
  }
}

function _onWithReason(el) {
  if (!el || el.dataset.largeReason !== '1') return;
  const BS = typeof window !== 'undefined' ? window.bootstrap : null;
  if (BS && BS.Tooltip) {
    const tip = BS.Tooltip.getInstance(el);
    if (tip) tip.dispose();
  }
  el.removeAttribute('data-bs-title');
  el.removeAttribute('aria-disabled');
  el.removeAttribute('aria-describedby');
  el.classList.remove('az-ctl-off');
  const why = el.ownerDocument.getElementById(`${el.id}${_WHY}`);
  if (why) why.remove();
  if (el.dataset.largeReasonTitle) el.setAttribute('title', el.dataset.largeReasonTitle);
  else el.removeAttribute('title');
  delete el.dataset.largeReason;
  delete el.dataset.largeReasonTitle;
  delete el.dataset.largeOff;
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
 * @param {{n?: number, threeDMax?: number, opacityOff?: ?string}} [extra]  `n` cells shown and the 3D ceiling (above it 3D is off, with
 *   the reason); `opacityOff`: the tooltip of the opacity controls, which a 3D plot above the translucency cap turns off
 */
export function updateLargePlotControls(root, active, threshold, structure = null, extra = {}) {
  if (!root || typeof root.querySelectorAll !== 'function') return;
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
  // the z selects: on (limited like x and y) up to the 3D ceiling; above it off with the reason
  for (const el of root.querySelectorAll('select.axis-type-select[data-axis="z"]')) {
    if (above3d) _off(el, limitTip);
    else _on(el);
  }
  // the 3D toggle: on up to the ceiling. Above it a plot that is not 3D cannot turn it on (the reason is on hover and
  // keyboard focus); one that is 3D (a link, a stored view, a subset grown) can turn it off, the way to 2D
  for (const el of root.querySelectorAll('button[id^="z-axis-toggle-"]')) {
    _on(el);
    _onWithReason(el);
    if (above3d && !(el.classList && el.classList.contains('active'))) _offWithReason(el, limitTip);
  }
}
