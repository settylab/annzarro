/**
 * What the Count Plot's strip says of the cells it counts and the cells it does not, each with its own cause and the input it
 * concerns (design "one binning editor" A3, B2). Split out of panels/cell-count.js to make room.
 */
import { Coverage, GAP } from '../../utils/coverage.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { EDITOR_WORDS } from '../../utils/vocabulary-binning.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { panelOf, groupSources } from '../../utils/group-host.js';
import { noGroupReasons } from '../../utils/no-group-reasons.js';
import { sourceName } from '../../utils/cell-grouping.js';
import { withSubsetCoverage } from '../plot-utilities/subset-coverage.js';

const W = EDITOR_WORDS.strip;
const total = (v) => (Array.isArray(v) ? v.reduce((a, b) => a + (Number(b) || 0), 0) : Number(v) || 0);

/**
 * The reasons cells are in no group of the groupings a plot uses as inputs, in the groupings' own words: from the grouping's panel
 * when it has computed them, else from a light watch of the grouping itself (its factors' counts and hidden small groups are in
 * its own reply, which the plot's grid reply does not hold), started only when a plot asks for them.
 * @param {{panelId: string, titleOf: Function, visible: () => boolean, repaint: () => void}} o
 */
export function createGroupingReasons({ panelId, titleOf, visible, repaint }) {
    const held = new Map();                 // grouping id -> {handle, lines}
    const read = (id, snap) => {
        const reply = snap && snap.state === 'ready' && snap.values && snap.values.reply;
        const panel = panelOf(id);
        if (!reply || !panel || typeof panel.getRecipe !== 'function') return [];
        const recipe = panel.getRecipe();
        return noGroupReasons(recipe, groupSources().sources.replyOf(id, reply), (i) => sourceName(recipe.partitionings[i].source, titleOf));
    };
    return {
        /** @returns {string[]} what is known now; the plot is painted again when the grouping's reply arrives */
        of(id) {
            const panel = panelOf(id);
            const own = panel && typeof panel.getNoGroupReasons === 'function' ? panel.getNoGroupReasons() : null;
            if (own) return own;
            if (!held.has(id) && panel) {
                const entry = { handle: null, lines: [] };
                held.set(id, entry);
                entry.handle = groupSources().sources.watch(id, { consumer: { kind: 'inspect', role: 'reasons', panelId }, option: {}, visible,
                    onChange: (snap) => { const next = read(id, snap); if (next.join('\n') !== entry.lines.join('\n')) { entry.lines = next; repaint(); } } });
                entry.lines = read(id, entry.handle.read());
            }
            return held.has(id) ? held.get(id).lines : [];
        },
        release() { for (const e of held.values()) if (e.handle) e.handle.release(); held.clear(); }
    };
}

/** The panel id of the first input (X, Y, Color by) that is a grouping, or null: what the strip's Open grouping opens. */
export function groupingInputOf(config) {
    const field = ['x', 'y', 'split'].find((f) => config && config[f] && config[f].source && config[f].source.type === cellGroupType());
    return field ? config[field].source.key : null;
}

/**
 * What the plot shows of the cells shown (the panel surface states it): the cells counted, and one gap for each cause and input
 * of the cells that are not, largest first: in no group of a grouping used as the input, without a value, at or below 0 on
 * log-spaced bins, outside a range, in levels the input leaves out, in groups turned off. No cause is guessed: what the plot
 * cannot explain is the strip's own "no reason given".
 * @param {Object} table - from countTable
 * @param {Object} names - the inputs' names
 * @param {Object} [config] - the plot's config, for which inputs are groupings

 */
export function coverageOf(table, names, config = {}, reasons = null) {
    // the grouping's own reasons, as its panel says them: marginal, so they may add up to more than the row
    const notesOf = (input) => {
        const id = config[input].source.key;
        const panel = panelOf(id);
        const lines = reasons ? reasons.of(id) : (panel && typeof panel.getNoGroupReasons === 'function' && panel.getNoGroupReasons()) || [];
        return lines.length ? [W.reasonsHead, ...lines] : [];
    };
    const gaps = [];
    const add = (kind, input, detail, count, extra = {}) => {
        if (count > 0) gaps.push({ reason: GAP.FILTERED, kind, detail, source: VOCABULARY.countPlot.rows[input] || input, count, ...extra });
    };
    const infoOf = (input) => ((table.axes || []).find((a) => a.input === input) || {}).info || {};
    const grouping = (input) => !!(config[input] && config[input].source && config[input].source.type === cellGroupType());
    const inputs = [...new Set([...(table.axes || []).map((a) => a.input), ...Object.keys(table.noValue)])];
    for (const input of inputs) {
        const name = names[input] || input;
        const info = infoOf(input);
        // cells with a value that no log-spaced bin takes are not cells without a value
        const noValue = table.noValue[input] || 0;
        const notPositive = Math.min(noValue, total(info.n_not_positive));
        const noLevel = total(info.n_no_level);
        const byGrouping = grouping(input);
        add('no-group', input, W.noGroup(name), byGrouping ? noLevel : 0, byGrouping && noLevel > 0 ? { notes: notesOf(input) } : {});
        add('no-value', input, W.noValue(name), noValue - notPositive + (byGrouping ? 0 : noLevel));
        add('not-positive', input, W.notPositive(name), notPositive);
        add('range', input, W.outside(name), total(info.n_outside));
        add('left-out', input, W.leftOut(name), total(info.n_left_out));
    }
    // cells outside a range with no axis to name them (a table made without its axes)
    add('range', '', 'outside the range', (table.outside || 0) - inputs.reduce((n, i) => n + total(infoOf(i).n_outside), 0));
    // the groups of a grouping input that are turned off: their cells are not counted, said as a gap of their own
    if (table.off && table.off.cells > 0) {
        const titles = [...new Set(table.off.by.map((b) => b && b.title).filter(Boolean))].join(', ');
        add('groups-off', '', VOCABULARY.countPlot.strip.offGap(table.off.groups, titles), table.off.cells);
    }
    gaps.sort((a, b) => b.count - a.count);
    return withSubsetCoverage(new Coverage({ shown: table.total, total: table.shown, unit: 'cells', gaps }));
}
