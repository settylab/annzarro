/**
 * The status zone of a Cell Grouping (UX 2.3, UX 2.6, GRP-7, GRP-11, GRP-14, GRP-15, GRP-16, SHR-12, SHR-13, SHR-34):
 * what the grouping's own snapshot says, in one line with its buttons, the small-groups line, "in no group" as a
 * button that lists the reasons, and who uses the grouping.
 *
 * Pure: a snapshot (utils/group-sources.js `watch(...).read()`) and the recipe in, the words and the actions out, so
 * Node tests hold every state. panels/cell-grouping.js draws it.
 */
import { hw } from '../../utils/host-words.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { GROUPING_LIMITS, defaultLabelMaps } from '../../utils/cell-grouping.js';
import { factorBody } from '../../utils/factor-levels.js';
import { compactCount } from '../../utils/coverage.js';
import { outsideDetail } from '../../utils/subset.js';
import { durationText } from '../../utils/source-notices.js';
import { factorKind, tooManyLevelsText } from './factors.js';
import { LEVEL_LIMIT_WORDS } from '../../utils/level-limit-words.js';
import { noGroupReasons } from '../../utils/no-group-reasons.js';

// the reasons moved to utils/no-group-reasons.js, which the Cell Count Plot reads too; the grouping panel and its tests read them from here
// export-unused-ok: the grouping panel's status is read by its Node tests
export { noGroupReasons };

const W = VOCABULARY.word;
const P = VOCABULARY.phrase;
import { count as fmt } from '../../utils/count.js';
import { createSteps } from '../../ui/steps.js';
const plural = (n, one, many) => (n === 1 ? one : many);

/** "Grouping 1 and Table 2", "A, B and C". */
function listText(items) {
    if (items.length < 2) return items.join('');
    return `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`;
}

/**
 * The totals of a computed grouping (UX 2.3): "28 groups · 8,012 of 8,090 cells in a group", and the cells in none. Under a
 * cell subset the total is the dataset's, and the line says where the rest are, as a plot's strip does.
 */
function totalsLine(reply, subset) {
    const groups = Array.isArray(reply.groups) ? reply.groups.length : 0;
    const shown = Number(reply.n_shown) || 0;
    const grouped = typeof reply.n_grouped === 'number' ? reply.n_grouped
        : (reply.groups || []).reduce((sum, g) => sum + (Number(g.n) || 0), 0);
    const outside = subset ? Math.max(0, subset.n_total - subset.n) : 0;
    const rest = outside ? ` · ${fmt(outside)} ${outsideDetail(subset)}` : '';
    return { text: `${VOCABULARY.count(groups, 'group')} · ${fmt(grouped)} of ${fmt(shown + outside)} cells in a ${W.group}${rest}`,
        noGroup: Math.max(0, shown - grouped) };
}

/** The small-groups line (SHR-12), or null when no group is small. */
export function smallLine(reply) {
    const small = reply && reply.small;
    const n = small ? Number(small.n_small) || 0 : 0;
    if (!n) return null;
    const head = `${n} ${plural(n, W.smallGroup, `${W.smallGroup}s`)} (under ${small.threshold} cells)`;
    if (small.mode === 'collect') return `${head}, collected into "${P.smallGroups(small.threshold)}"`;
    if (small.mode === 'hide') return `${head}, hidden: ${small.n_cells ? `their ${fmt(small.n_cells)} cells are` : 'their cells are'} in no ${W.group}`;
    return `${head}, kept`;
}

const action = (id, label) => ({ id, label });

/** The states of groups nobody computes yet: they stay so for as long as the panel is out of the window. */
export const NOT_BEGUN = Object.freeze(['estimating', 'queued']);

/**
 * The status of a grouping: one line and its buttons, for every state of UX 2.6.
 * @param {Object} input
 * @param {Object} input.recipe - normalised
 * @param {?Object} input.snap - the panel's own handle's snapshot (null when nothing is watched)
 * @param {?Object} [input.header] - the store's header of a refused result (its `refused` figures)
 * @param {number} input.cells - cells shown
 * @param {(i: number) => string} input.nameOf - the short name of factor i
 * @param {number[]} input.missing - the factors whose source the dataset lacks
 * @param {string[]} [input.cycleIds] - the panels on a cycle through this one
 * @param {string} [input.self] - this panel's id
 * @param {boolean} [input.loopUndo] - the last edit closed the loop: Undo undoes it (operator decision 16)
 * @param {(key: string) => (number|null)} [input.obsmWidth] - an obsm matrix's columns
 * @param {(id: string) => string} [input.tableTitle] - a table's title, for a table whose filter is not known yet
 * @param {{index: number, fixed: boolean}[]} [input.under] - factors back under the level limit (said once)
 * @param {string} [input.gateTable] - the table a gate waits on
 * @param {boolean} [input.unseen] - the panel is not in the window: its groups are asked for once it is
 * @returns {{state: string, text: string, actions: {id: string, label: string}[], noGroup?: number,
 *   card?: {index: number, text: string}}}
 */
export function describeStatus(input) {
    const { recipe, snap, cells, nameOf, missing = [] } = input;
    const out = (state, text, actions = [], extra = {}) => ({ state, text, actions, ...extra });
    if (!recipe.partitionings.length) return out('empty', `Add a ${W.factor} to divide the cells into ${VOCABULARY.plural.group}.`);
    if (missing.length) {
        return out('missing', `Nothing computed until ${listText(missing.map(nameOf))} ${missing.length === 1 ? 'is' : 'are'} replaced or removed.`);
    }
    if (!snap) return out('estimating', `Grouping ${compactCount(cells)} cells…`);
    if (snap.state === 'off') return out('off', `Cell Grouping is turned off${hw.offSuffix}.`);
    if (snap.state === 'cycle') return cycleStatus(input);
    if (input.unseen && NOT_BEGUN.includes(snap.state) && !snap.gate) return out(snap.state, 'The groups are computed when this panel is on screen.');      // nothing runs: nothing to cancel

    switch (snap.state) {
        case 'ready': {
            const reply = snap.values && snap.values.reply;
            if (!reply) return out('ready', '');
            const totals = totalsLine(reply, input.subset);
            const under = (input.under || []).map((u) => LEVEL_LIMIT_WORDS.under(nameOf(u.index), u.fixed)).join(' ');      // I4: a factor back under the limit
            return out('ready', under ? `${under} ${totals.text}`.trim() : totals.text, [], { noGroup: totals.noGroup });
        }
        case 'awaiting':
            return out('awaiting', `Grouping ${compactCount(cells)} cells will take ${durationText(snap.estimate && snap.estimate.seconds)}.`,
                [action('compute', 'Compute'), action('cancel', 'Not now')]);
        case 'refused': return refusedStatus(input);
        case 'failed':
            // `upstream`: the grouping this one is made of failed, so that is what Retry computes again
            return out('failed', `${snap.upstream ? `'${snap.upstream}'` : 'Groups'} could not be computed: ${stripStop(snap.message || snap.reason || `${hw.actor} did not answer`)}.`,
                [action('retry', 'Retry')]);
        case 'cancelled': return out('cancelled', `${VOCABULARY.plural.group[0].toUpperCase()}${VOCABULARY.plural.group.slice(1)} not computed: canceled.`,
            [action('retry', 'Compute')]);
        case 'building': case 'ask': return tableStatus(input);
        case 'deleted': return out('deleted', 'This grouping is gone.');
        default:
            if (snap.gate || input.gateTable) return tableStatus(input);
            return out(snap.state === 'updating' ? 'computing' : snap.state, `Grouping ${compactCount(cells)} cells…`, [action('cancel', 'Cancel')]);
    }
}

const stripStop = (text) => String(text).replace(/\.\s*$/, '');

function cycleStatus({ snap, cycleIds = [], self, loopUndo }) {
    const titles = [];
    const ids = [];
    (snap.cycle || []).forEach((title, i) => {
        const pid = cycleIds[i];
        if (pid ? ids.includes(pid) : titles.includes(title)) return;
        titles.push(title);
        ids.push(pid || null);
    });
    const actions = loopUndo ? [action('undo', 'Undo')] : [];
    ids.forEach((pid, i) => { if (pid && pid !== self) actions.push(action(`open:${pid}`, `Open ${titles[i]}`)); });
    return { state: 'cycle', text: `${listText(titles)} depend on each other.`, actions };
}

function refusedStatus({ recipe, snap, header, nameOf }) {
    const refused = (header && header.refused) || (snap.reason === 'too_many_levels' && Number.isInteger(snap.partitioning) ? snap : null);      // a server refusal, or the gate of a factor that needs levels
    const reason = (refused && refused.reason) || snap.reason;
    if (reason === 'too_many_groups' && refused) {
        const levels = Array.isArray(refused.levels) ? refused.levels : [];
        let k = -1;
        levels.forEach((n, i) => { if (k < 0 || n > levels[k]) k = i; });
        const most = k >= 0 ? ` ${nameOf(k)} has ${fmt(levels[k])} ${VOCABULARY.plural.level}.` : '';
        const actions = [];
        if (k >= 0 && factorKind(recipe.partitionings[k] || {}) !== 'binned') actions.push(action(`levels:${k}`, `Choose levels of ${nameOf(k)}`));
        if (recipe.partitionings.some((p) => factorKind(p) === 'binned')) actions.push(action('binfewer', 'Bin fewer'));
        return { state: 'refused', text: `${fmt(refused.count)} ${VOCABULARY.plural.group}: a ${W.grouping} holds up to ${fmt(refused.limit || GROUPING_LIMITS.groups)}. `
            + `Nothing was computed.${most}`, actions };
    }
    if (reason === 'too_many_levels' && refused && Number.isInteger(refused.partitioning)) {
        // Amendment 3d: over the level limit the factor needs levels (a subset to tick), in the one sentence every surface uses; it is no failure
        const i = refused.partitioning;
        const cap = refused.limit || GROUPING_LIMITS.levels;
        const text = refused.tooMany ? LEVEL_LIMIT_WORDS.tooManyTicked(nameOf(i), refused.ticked, cap) : LEVEL_LIMIT_WORDS.tooMany(nameOf(i), refused.count, cap);
        return { state: 'refused', text, actions: [action(`levels:${i}`, `Choose levels of ${nameOf(i)}`)], card: { index: i, text: tooManyLevelsText(nameOf(i), refused.count) } };
    }
    return { state: 'refused', text: snap.message || (header && header.message) || 'Nothing was computed.', actions: [] };
}

function tableStatus({ snap, tableTitle, gateTable }) {
    const gate = snap.gate || {};
    const title = gateTable && tableTitle ? tableTitle(gateTable) : 'the table';
    const open = gateTable ? [action(`open:${gateTable}`, 'Open table')] : [];
    if (snap.state === 'ask') {
        const rows = gate.rows ? ` (${fmt(gate.rows)} rows)` : '';
        return { state: 'ask', text: `'${title}' needs a click to build its filter${rows}.`, actions: [action('compute', 'Build filter'), ...open] };
    }
    if (snap.state === 'refused') return { state: 'refused', text: snap.message || `'${title}' cannot be built here.`, actions: open };
    if (snap.state === 'failed') return { state: 'failed', text: `Groups could not be computed: ${stripStop(snap.message || 'the table could not be built')}.`, actions: [action('retry', 'Retry'), ...open] };
    return { state: 'building', text: `Building '${title}'…`, actions: open };
}

/**
 * The reply a grouping shows with the recipe that made it, and for each factor of the recipe now its partitioning of the reply (and the
 * default level labels, with the renames the recipe has now).
 * @param {{reply: Object, reading: Object, made: Object, recipe: Object, titleOf: Function}} o
 */
export function shownGrouping({ reply, reading, made, recipe, titleOf }) {
    const named = { ...made, partitionings: made.partitionings.map((p) => {
        const live = recipe.partitionings.find((q) => factorBody(q) === factorBody(p));
        return live && live.labels ? { ...p, labels: live.labels } : p;
    }) };
    const defaults = defaultLabelMaps(named, reading, titleOf);
    const used = new Set();
    const index = recipe.partitionings.map((p) => {
        const j = made.partitionings.findIndex((q, k) => !used.has(k) && factorBody(q) === factorBody(p));
        if (j >= 0) used.add(j);
        return j;
    });
    return { reply, reading, made, index, defaults };
}

/**
 * What an empty grouping shows in the middle of the panel (UX 2.6, GRP-2): the one step, with the button that opens Add factor.
 * @param {function} el - the panel's DOM builder
 * @param {() => void} addFactor
 * @returns {{element: HTMLElement}}
 */
export function createEmptySteps(el, addFactor) {
    const { word, plural } = VOCABULARY;
    return createSteps({ el, steps: [{ text: `Add a ${word.factor} to divide the cells into ${plural.group}.`, button: 'Add factor ▾', run: addFactor }],
        note: `A ${word.factor} is a column, a gene in bins, a score in bins or a cell table. `
            + `${plural.group[0].toUpperCase()}${plural.group.slice(1)} are the combinations of its ${plural.level}.` });
}
