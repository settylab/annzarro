/**
 * The keyboard shortcuts help (F1): every key the page answers, in one table.
 *
 * The rows come from Config.KEYBOARD_SHORTCUTS (each needs a description here or in the config) and from OTHER_KEYS, the keys that
 * are not in the config: Cmd/Ctrl+V and C, the move key, the number boxes' arrows. The paste row shows the rules in force now and
 * whether they accept the text C copies, read from the same matcher a paste uses (utils/paste-focus.js).
 * A key added without an entry here fails annzarro/tests/js/shortcut-help.test.mjs.
 */
import { hw } from '../utils/host-words.js';
import { DEFAULT_RULES, matchRules, compileRules } from '../utils/paste-focus.js';
import { hoverLines } from '../utils/hover-copy.js';

/** What each Config.KEYBOARD_SHORTCUTS entry does (an entry may carry its own `description` instead). */
const DESCRIPTIONS = {
    SAVE_SESSION: 'Save panel set',
    LOAD_SESSION: 'Load panel set',
    LOAD_SESSION_KEY: 'Load panel set',
    OPEN_DATASET: 'Open a dataset (the dataset browser)',
    REFRESH_DATASETS: 'Refresh the dataset',
    NEW_PANEL: 'New panel (go to the panel selector)',
    CLOSE_PANEL: 'Close the panel under the pointer',
    CLOSE_PANEL_MENU: 'More ways to close the panel under the pointer (Close and delete)',
    SPLIT_HORIZONTAL: 'Split the panel under the pointer side by side',
    SPLIT_VERTICAL: 'Split the panel under the pointer top and bottom',
    TOGGLE_CONTROLS: 'Toggle controls of the panel under the pointer',
    FILTER_TABLE: 'Filter the table under the pointer',
    COPY_HOVER: "Copy the hovered point's label, with its plot's view; over a plot with no point hovered, the view alone. Paste it with Ctrl+V to focus the cell",
    COPY_PLOT: 'Copy the plot under the pointer (or the focused plot) as a PNG at its size on screen, with the Scale and Transparent background of Export; selected text is copied as usual',
    SHOW_HELP: 'Show this help',
    CLOSE_MODAL: 'Close dialogs, pop-ups and menus; cancel a move'
};

/** The keys that are not in the config. `keys` uses Ctrl for the command key (Cmd on a Mac); `paste` marks the row with the live rules. */
// export-unused-ok: held by the Node tests
export const OTHER_KEYS = [
    { id: 'paste', keys: ['Ctrl+V'], action: '' },
    { id: 'move', keys: ['M'], action: 'Move the panel under the pointer: arrow keys choose a place, Enter or Space drops it, Escape cancels' },
    { id: 'steps', keys: ['↑', '↓'], action: 'In a number box with arrows beside a slider: one step of the slider (Shift+↑ ↓ or PageUp PageDown: ten steps)' },
    { id: 'picker', keys: ['Enter', 'Space', 'F4'], action: 'On a long drop-down: open its searchable list (typing a letter opens it too)' }
];

/** Config keys that work but are not listed: browsers keep Cmd/Ctrl+Shift+L for themselves (L is the listed key). */
const UNLISTED = new Set(['LOAD_SESSION']);

/** The pattern of the standard rule, which the page words rather than shows. */
const STANDARD = DEFAULT_RULES[0].pattern;

/**
 * "Ctrl+Z" as the page shows it: ⌘ for Ctrl on a Mac.
 * @param {{key: string, modifiers: Object}} shortcut
 * @param {boolean} mac
 */
function formatShortcut(shortcut, mac = false) {
    const parts = [];
    if (shortcut.modifiers.ctrl) parts.push(mac ? '⌘' : 'Ctrl');
    if (shortcut.modifiers.alt) parts.push('Alt');
    if (shortcut.modifiers.shift) parts.push('Shift');
    if (shortcut.modifiers.meta) parts.push('⌘');
    parts.push(shortcut.key.length === 1 ? shortcut.key.toUpperCase() : shortcut.key);
    return parts.join('+').replace('⌘+', '⌘');
}

/**
 * The table rows: {name, keys: string[] (alternatives), action}.
 * @param {{shortcuts: Object, mac: boolean, desktop: boolean, refresh?: boolean}} where
 */
// export-unused-ok: pure model, held by the Node tests
export function shortcutRows({ shortcuts, mac = false, desktop = false, refresh = true }) {
    const rows = [];
    for (const [name, config] of Object.entries(shortcuts)) {
        if (name === 'BROWSER_COMPATIBLE' || UNLISTED.has(name)) continue;
        // the browser keeps Ctrl+R for reloading the page; the desktop app's menu owns it there
        if (name === 'REFRESH_DATASETS' && !desktop) continue;
        // an administrator turned Refresh off (dataset.refresh): its key does nothing, so it is not listed
        if (name === 'REFRESH_DATASETS' && !refresh) continue;
        const action = DESCRIPTIONS[name] || config.description || name.replace(/_/g, ' ').toLowerCase();
        const keys = [formatShortcut(config, mac)];
        const plain = Object.keys(config.modifiers).length === 0;
        if (!shortcuts.BROWSER_COMPATIBLE && plain && ['NEW_PANEL', 'CLOSE_PANEL', 'SPLIT_HORIZONTAL', 'SPLIT_VERTICAL', 'TOGGLE_CONTROLS'].includes(name)) {
            keys.push(formatShortcut({ ...config, modifiers: { ctrl: true } }, mac));
        }
        rows.push({ name, keys, action: mac ? action.replace(/Ctrl\+/g, '\u2318') : action });
    }
    for (const k of OTHER_KEYS) rows.push({ name: k.id, keys: k.keys.map((s) => (mac ? s.replace('Ctrl+', '⌘') : s)), action: k.action });
    return rows;
}

/** Config entries that have no words in the help: a test fails on any. */
// export-unused-ok: pure model, held by the Node tests
export function undescribed(shortcuts) {
    return Object.keys(shortcuts).filter((n) => n !== 'BROWSER_COMPATIBLE' && !DESCRIPTIONS[n] && !shortcuts[n].description);
}

/**
 * The text C writes for a cell, as the Cell Plot's hover label gives it (the real hoverLines on a template trace of the plot's shape).
 * @param {string} cell - a cell name
 */
// export-unused-ok: pure model, held by the Node tests
export function copiedText(cell) {
    const trace = { hovertemplate: '%{text}<br>x: %{x}<br>y: %{y}', text: [cell], x: [1.234], y: [-0.567] };
    return hoverLines(trace, { pointNumber: 0, x: 1.234, y: -0.567 }).join('\n');
}

/** A rule in a few words: [text, hover]. */
function describeRule(rule) {
    const hover = `${rule.pattern}${rule.dataset_match ? `  (dataset group: ${rule.dataset_match})` : ''}`;
    if (rule.pattern === STANDARD) return ['a cell name, else a gene symbol or Ensembl ID', hover];
    const short = rule.pattern.length > 44 ? `${rule.pattern.slice(0, 43)}\u2026` : rule.pattern;
    return [`pattern ${short}`, hover];
}

const ALSO = 'A copied view or a dataset link is applied or opened too.';

/**
 * The paste row, two short lines: what the rules in force match (at most `max` rules, then "and N more") and, only when true, that they
 * accept the text C copies; and what else a paste does. The source of the rules and where to change them are in the first line's hover.
 * @param {{enabled: boolean, rules: Object[]}} settings - pasteSettings(...)
 * @param {{cell?: string, max?: number}} [options] - cell: a real cell name of the open dataset, else a made-up one
 * @returns {{text: string, title?: string, compat?: boolean}[]}
 */
// export-unused-ok: pure model, held by the Node tests
export function pasteLines(settings, { cell = 'AAACCTGAGCTAGAAT-1', max = 2 } = {}) {
    if (!settings.enabled) return [{ text: `Setting the focus from the clipboard is switched off${hw.offSuffix}.` }, { text: ALSO }];
    const live = compileRules(settings.rules).map((r) => settings.rules[r.index]);
    const shown = live.slice(0, max).map(describeRule);
    const rules = live.length ? shown.map((r) => r[0]).join('; or ') + (live.length > max ? `, and ${live.length - max} more` : '') : `nothing (${hw.hasNoRule})`;
    const compat = live.length > 0 && !!matchRules(copiedText(cell), settings.rules);
    const standard = settings.rules.length === 1 && settings.rules[0].pattern === STANDARD;
    const source = standard ? 'The standard rule.' : 'Set by the administrator.';
    const title = `${live.map((r) => describeRule(r)[1]).join('\n')}\n${source} To change it: Settings, Features, Paste to focus (administrators).`.trim();
    return [{ text: `Set the focused cell or gene from the text in the clipboard, if it matches: ${rules}.${compat ? ' Compatible with the hover info copied with C.' : ''}`, title, compat },
        { text: ALSO }];
}

const SHELL = `
<div class="modal-dialog modal-lg modal-dialog-scrollable"><div class="modal-content">
  <div class="modal-header"><h5 class="modal-title" id="keyboard-shortcuts-modal-title">Keyboard shortcuts</h5>
    <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button></div>
  <div class="modal-body">
    <p>AnnZarro supports the following keyboard shortcuts to improve your workflow:</p>
    <table class="table table-striped"><thead><tr><th>Shortcut</th><th>Action</th></tr></thead><tbody></tbody></table>
    <div class="platform-note">
      <p class="platform-mac-note">On Mac, use <kbd>⌘</kbd> (Command) instead of <kbd>Ctrl</kbd> for the key combinations shown with Ctrl.</p>
      <p>Single-key shortcuts (n, w, h, v, c, m, t, l) only work when no text input field is in focus.</p>
    </div>
  </div>
  <div class="modal-footer"><button type="button" class="btn btn-primary" data-bs-dismiss="modal">Close</button></div>
</div></div>`;

const STYLE = `
#keyboard-shortcuts-modal .table { margin-top: 1rem; }
#keyboard-shortcuts-modal kbd { background-color: var(--az-surface-3, #f7f7f7); border: 1px solid var(--az-border-strong, #ccc); border-radius: 3px;
  box-shadow: 0 1px 0 rgba(0,0,0,0.2); color: var(--az-text, #333); display: inline-block; font-size: 0.85em; font-weight: 700; line-height: 1;
  padding: 0.2em 0.4em; white-space: nowrap; }
#keyboard-shortcuts-modal .platform-note { background-color: var(--az-surface-2, #f8f9fa); border-left: 4px solid var(--az-muted, #6c757d);
  padding: 0.75rem; margin-top: 1rem; font-size: 0.9em; }
#keyboard-shortcuts-modal .shortcut-paste-rules { margin-top: 0; }
#keyboard-shortcuts-modal .shortcut-paste-rules div { margin-bottom: 0.15rem; }`;

function node(tag, props = {}, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) if (v !== undefined && v !== null) n[k] = v;
    n.append(...kids);
    return n;
}

/** The table's rows, as elements; the paste row's note is filled by `paintPaste`. */
function paintRows(body, rows) {
    body.replaceChildren(...rows.map((r) => {
        const keys = node('td');
        r.keys.forEach((k, i) => { if (i) keys.append(r.name === 'steps' ? ' ' : ' or '); keys.append(node('kbd', {}, k)); });
        const action = node('td', {}, r.action);
        if (r.name === 'paste') action.append(node('div', { className: 'shortcut-paste-rules', id: 'shortcut-paste-rules' }));
        return node('tr', {}, keys, action);
    }));
}

function paintPaste(box, lines) {
    if (!box) return;
    box.replaceChildren(...lines.map((l) => {
        const d = node('div', { title: l.title || '' }, l.text);
        if (l.compat !== undefined) d.dataset.compat = l.compat ? 'yes' : 'no';
        return d;
    }));
}

/**
 * The F1 help. The table is built each time the dialog opens, so it shows the rules in force then.
 * @param {{config: Object, desktop?: boolean|function(): boolean, refresh?: boolean|function(): boolean, pasteSettings: function(): Object, cellName: function(): Promise<string|undefined>, onPolicyChange: function(function): function}} io
 * @returns {{show: function(): void}}
 */
export function createShortcutHelp({ config, desktop = false, refresh = true, pasteSettings, cellName, onPolicyChange }) {
    return {
        show() {
            let modal = document.getElementById('keyboard-shortcuts-modal');
            if (!modal) {
                modal = node('div', { id: 'keyboard-shortcuts-modal', className: 'modal fade', tabIndex: -1 });
                modal.setAttribute('aria-labelledby', 'keyboard-shortcuts-modal-title');
                modal.setAttribute('aria-hidden', 'true');
                modal.innerHTML = SHELL;           // constant markup, no values
                document.head.append(node('style', { textContent: STYLE }));
                document.body.append(modal);
            }
            const mac = /Mac|iPod|iPhone|iPad/.test(navigator.platform);
            paintRows(modal.querySelector('tbody'), shortcutRows({ shortcuts: config.KEYBOARD_SHORTCUTS, mac, desktop: typeof desktop === 'function' ? desktop() : desktop, refresh: typeof refresh === 'function' ? refresh() : refresh }));
            modal.querySelector('.platform-mac-note').hidden = mac;     // the table already shows the Mac's keys on a Mac
            const box = modal.querySelector('#shortcut-paste-rules');
            // the paste row follows the rules while the dialog is open; the line about C uses a real cell of the open dataset once its name is at hand
            let cell;
            const paint = () => { modal.dataset.pasteRules = 'painting'; paintPaste(box, pasteLines(pasteSettings(), { cell })); modal.dataset.pasteRules = 'ready'; };
            paint();
            Promise.resolve(cellName()).catch(() => undefined).then((name) => { if (name) { cell = name; paint(); } });
            const off = onPolicyChange(paint);
            modal.addEventListener('hidden.bs.modal', off, { once: true });
            (bootstrap.Modal.getInstance(modal) || new bootstrap.Modal(modal)).show();
        }
    };
}
