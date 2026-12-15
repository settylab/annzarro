/**
 * The score method of the one-row sections of a plot over cells (Group, over cells; Gene, over cells split by groups): the panel's
 * `cellScore`, chosen in the Value field beside the layer (design-one-row-distribution.md, Amendment 1). The grading of its menu,
 * the reason a held method cannot be asked for, and the button. The method's own settings stay in the source's Methods ▾.
 */
import { createMethodMenu } from '../../ui/method-menu.js';
import { menuOptions } from '../../utils/definitions.js';
import { scorePairMenus } from '../../utils/score-source.js';
import { methodShort } from '../../utils/signature-options.js';
import { cellScoreOf } from '../../utils/box-cells.js';
import { cellsKind } from './box-config.js';

/** The note of the menu. */
const CELL_SCORE_NOTE = 'Scores sections shown as One row. Genes shown one by one draw their own value. '
    + "Each method's settings are in the source's Methods ▾.";

/** Whether the Value field shows the score method: over cells, with a section (or the one-row half of a Split) shown as One row. */
// export-unused-ok: the Node test (cell-gene-cell-score.test.mjs) holds it
export function showsCellScore(config) {
    return cellsKind(config) !== null && (config.sections || []).some((s) => s && typeof s === 'object' && !('gene' in s) && (s.rows === 'set' || s.rows === 'both'));
}

/** The live one-row entries of a plan: a source that is gone or gated has no recipe and is skipped. */
const liveOneRows = (entries, method, layer) => entries.filter((e) => !e.single && e.section && e.section.rows === 'set' && e.scoreRecipe(method, layer));

/**
 * The true grading of every method for an entry's source on `layer`. `scorePairMenus` keeps the method its consumer holds enabled
 * (an impossible pair "stays"), so it is asked twice, holding Mean and then z-score mean, and each method is read from the call
 * that did not hold it.
 * @returns {Array<{value: string, disabled: boolean, title: string}>}
 */
function menuOf(entry, layer) {
    const asked = (held) => scorePairMenus(entry.section.source, { method: held, layer }).methods;
    const first = asked('mean');
    const second = asked('zscore_mean');
    return first.map((o) => (o.value === 'mean' ? second.find((m) => m.value === 'mean') : o));
}

/**
 * The entries of the menu graded over every one-row section: disabled when any section's source cannot compute the method, with that
 * source's reason (prefixed with the section's title when there is more than one); a costly method keeps its note.
 * @param {Array<{title: string, methods: Array<{value: string, disabled: boolean, title: string}>}>} parts - one per live one-row section
 * @returns {(id: string) => ({disabled: boolean, reason: string})}
 */
// export-unused-ok: the Node test (cell-gene-cell-score.test.mjs) holds it
export function combinedGrade(parts) {
    return (id) => {
        const found = parts.map((p) => ({ title: p.title, o: p.methods.find((m) => m.value === id) })).filter((f) => f.o);
        const bad = found.filter((f) => f.o.disabled);
        if (bad.length) return { disabled: true, reason: bad.map((f) => (parts.length > 1 && f.title ? `${f.title}: ${f.o.title}` : f.o.title)).join(' ') };
        const note = found.map((f) => f.o.title).find(Boolean);
        return { disabled: false, reason: note || '' };
    };
}

/**
 * Why one-row section `entry` cannot be scored by `method` on `layer`, or null: what `planBoxFeatures` is given as `cannot`, so a held
 * method that became impossible draws that section's note and asks nothing (never a 400).
 */
export function cannotScore(entry, method, layer) {
    if (!entry.section || !entry.section.source || typeof entry.scoreRecipe !== 'function' || !entry.scoreRecipe(method, layer)) return null;
    const o = menuOf(entry, layer).find((m) => m.value === method);
    return o && o.disabled ? (o.title || `${methodShort(method)} cannot be computed for ${entry.title} on ${layer}.`) : null;
}

/**
 * The note a One-row section's card carries when the held method cannot score it (its reason), else null: the section draws nothing
 * and says why where its own empty notes are said.
 * @param {Object} config
 * @param {{rows: string, source: string}} section
 * @param {{scoreRecipe?: Function}} r - the resolved source
 * @param {string} title - the section's title
 */
export function oneRowNote(config, section, r, title) {
    if (!showsCellScore(config) || section.rows === 'genes') return null;
    return cannotScore({ section, scoreRecipe: r.scoreRecipe, title }, cellScoreOf(config), (config.color && config.color.layer) || 'X');
}

/**
 * What the Value field's score button reads: shown or not, the method held, and its graded menu.
 * @param {{config: Object, entries: () => Array<Object>}} p - the panel's configuration and its plan's entries (asked only when the button shows)
 */
export function cellScoreModel({ config, entries }) {
    if (!showsCellScore(config)) return { shown: false };
    const held = cellScoreOf(config);
    const layer = (config.color && config.color.layer) || 'X';
    const live = liveOneRows(entries(), held, layer);
    const parts = live.map((e) => ({ title: e.title, methods: menuOf(e, layer) }));
    return { shown: showsCellScore(config), held, grade: combinedGrade(parts), lapsed: parts.some((p) => p.methods.some((m) => m.value === held && m.disabled)) };
}

/** `config` with the method chosen: stored only when it is not Mean; `color.stat` and the rest are untouched. */
// export-unused-ok: the Node test (cell-gene-cell-score.test.mjs) holds it
export function withCellScore(config, method) {
    const next = { ...config, cellScore: method };
    if (cellScoreOf(next) === 'mean') delete next.cellScore; else next.cellScore = cellScoreOf(next);
    return next;
}

/** The pick of a method: one undo step, "one-row score {method}". */
export function pickCellScore(commit, config, method) {
    commit(withCellScore(config, method), `one-row score ${methodShort(method)}`);
}

/**
 * The button, in the slot the statistic button leaves over cells; attached to `parts` only while it shows. `on(method)` hears a pick.
 * @returns {{button: HTMLButtonElement, paint: (model: Object) => void}}
 */
export function createCellScoreButton({ on, parts }) {
    let held = null;
    const menu = createMethodMenu({
        label: 'Value: score of One-row sections', axis: 'cell-score',
        methods: () => (held ? menuOptions('score', { chosen: held.held, grade: (id) => ({ ...held.grade(id), lapsed: held.lapsed && id === held.held }),
            nameOf: (id, name) => (held.lapsed && id === held.held ? `${name} (not available)` : name) }) : null),
        onPick: (value) => on(value),
        note: () => CELL_SCORE_NOTE,
        menuNote: () => CELL_SCORE_NOTE
    });
    menu.button.classList.add('cgene-cell-score');
    return { button: menu.button, paint(model) {
        held = model;
        // not shown means not in the row: the row is the layer and the statistic until a section is One row
        if (!model.shown) { menu.button.remove(); return; }
        if (!parts.contains(menu.button)) parts.appendChild(menu.button);
        menu.update();
    } };
}
