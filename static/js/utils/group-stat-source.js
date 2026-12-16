/**
 * The page's side of the `group-stat` source: a Cell Grouping's group as the cells whose statistic colours a Gene Plot, or
 * is its x, y or z axis (each axis its own setting and record; the moments are shared by the key they are asked under)
 * (offered-removal-080.md 10.1, SO-8b). Each gene's value is one statistic (mean, fraction of cells, mean of expressing cells,
 * sum, SD) of that gene over the group's cells, on a layer.
 *
 * A setting is `{type, key, column, stat, layer, groupWas, follow?}` (utils/group-stat-model.js): the grouping's panel id,
 * the canonical JSON of the group's key, the statistic, the layer, the default labels of the group's levels when it was
 * chosen, and whether it follows its key. The server sends the five moments of every gene over the group once
 * (`shape: "genes"`); every statistic is derived here, so switching between statistics sends nothing, and an edit of the
 * grouping's Expressed above sends one request.
 *
 * Two handles back one record: the GROUPING's (its groups, to resolve the group's reference: ok, changed or gone) and the
 * MOMENTS' (utils/group-sources.js `watchGenes`), made once the grouping's groups are there and the group is one of them.
 * A group that is gone asks for nothing. Its structure follows utils/cell-group-source.js.
 *
 * The notices are the sources' (utils/source-notices.js) in a grouping's words, with two of their own: a group that has
 * changed (Keep, Choose another) and one that is gone (Choose another).
 */
import { hw } from './host-words.js';
import { drawPlaceholder } from './panel-surface.js';
import { announcePanelsChanged } from './panels-changed.js';
import { Coverage, GAP } from './coverage.js';
import { describeSource, paintProgress, sentenceOf, coverageKindOf, durationText, timeLeftText, queueOf } from './source-notices.js';
import { actions, chooseLevelsAction } from './source-actions.js';
import { createHostBinding, isVisible, panelIdOf } from './host-binding.js';
import { registerSource, SourceUnavailable } from './source-registry.js';
import { registerPanelSourceType, wouldLoop } from './panel-references.js';
import { groupSources } from './group-host.js';
import { makeEmptyGrouping } from './new-grouping.js';
import { VOCABULARY } from './vocabulary.js';
import { createStoreRetry } from './store-retry.js';
import { gradedOptions } from './definitions.js';
import { openMethodsOf } from './threshold-line.js';
import { canonKey } from './level-id.js';
import { referToGroup, resolveGroup, keepGroup, describeGroupReference } from './group-reference.js';
import { layerFacts, datasetLayersNow, noteDatasetLayers } from './score-source.js';
import { layerKeys } from './structure-keys.js';
import * as M from './group-stat-model.js';
import { effectiveSmall } from './cell-grouping.js';
import { STATISTIC_INFO } from './group-statistics.js';
import { STAT_SYMBOLS } from './aggregation-symbols.js';
const W = VOCABULARY.word;
const PL = VOCABULARY.plural;

/** The type of the source this module provides: what a consumer's setting names. */
export const GROUP_STAT_TYPE = 'group-stat';

/** The panel type whose panels are groupings. */
const GROUPING_PANEL = 'cell-grouping';

/** The value that is not a grouping: "New grouping…" in the key list. */
const NEW_GROUPING = '__new_grouping__';

/** The page's panel registry (window.PanelManager): importing panel-manager.js would load every panel. */
const PanelManager = {
    getPanel: (id) => (globalThis.PanelManager ? globalThis.PanelManager.getPanel(id) : null),
    getAllPanels: () => (globalThis.PanelManager ? globalThis.PanelManager.getAllPanels() : []),
    getActivePanels: () => (globalThis.PanelManager ? globalThis.PanelManager.getActivePanels() : []),
    reopenClosedPanel: (id, opts) => globalThis.PanelManager.reopenClosedPanel(id, opts),
    createPanelNextTo: (type, nextTo) => globalThis.PanelManager.createPanelNextTo(type, nextTo)
};

const isGrouping = (panel) => !!panel && typeof panel.getType === 'function' && panel.getType() === GROUPING_PANEL;

function groupingPanel(id) {
    const panel = id ? PanelManager.getPanel(id) : null;
    return isGrouping(panel) ? panel : null;
}

/** Every grouping, open or closed, in the order they were made: [{id, title, open}]. */
function groupingList() {
    const open = new Set(PanelManager.getActivePanels().map((p) => p.getId()));
    return PanelManager.getAllPanels().filter(isGrouping).map((p) => ({ id: p.getId(), title: p.getTitle(), open: open.has(p.getId()) }));
}

/** The title of the grouping a setting names, or what it was called when last seen (the setting's `label`). */
function groupingTitle(setting) {
    const panel = groupingPanel(setting && setting.key);
    return panel ? panel.getTitle() : (setting && (setting.label || setting.key)) || '';
}

/** The key list of a setting: every grouping, open or closed; the one held when it is gone; and the way to make one. */
function keyEntries(list, setting) {
    const options = list.map((g) => ({ value: g.id, text: g.title }));
    const held = setting && setting.key;
    if (held && held.startsWith(`${GROUPING_PANEL}-`) && !list.some((g) => g.id === held)) {
        options.push({ value: held, text: `${setting.label || held} (deleted)` });
    }
    if (!options.length) options.push({ value: '', text: `No ${PL.grouping} yet` });
    options.push({ value: NEW_GROUPING, text: `New ${W.grouping}…` });
    return options;
}

// ---------------------------------------------------------------------------------------------- the groups of a grouping

/** grouping id -> the group name a row had when it picked that grouping before its groups were known (applied when they are). */
const PENDING_WAS = new Map();

/** grouping id -> {handle, reply}: what the menus read of a grouping's groups (held while a menu may list them). */
const MENUS = new Map();

/**
 * The reply of a grouping (its groups) as a menu reads it: null until it is there. The first ask holds a watch on the
 * grouping, which computes it if nothing else has; the menus are built again when the reply arrives.
 */
function menuReply(id) {
    let held = MENUS.get(id);
    if (!held) {
        held = { reply: null, handle: null, names: null, title: '', off: null };
        MENUS.set(id, held);
        held.handle = groupSources().sources.watch(id, {
            consumer: { kind: 'plot', role: 'menu', panelId: null, host: null }, option: {}, visible: () => true,
            onChange: (snap) => {
                const reply = snap.values && snap.values.reply ? snap.values.reply : null;
                if (reply === held.reply) return;
                held.reply = reply;
                announcePanelsChanged();
            }
        });
        const snap = held.handle.read();
        held.reply = snap.values && snap.values.reply ? snap.values.reply : null;
        // a rename of a group (or of a level) is an edit of the grouping that asks for nothing: the menus and the plots'
        // titles name it again (the names are made once per reply and recipe, so this is false until they change)
        held.title = groupingTitle({ key: id });
        held.off = groupSources().sources.onSource(id, () => {
            const names = held.reply ? groupSources().sources.namesOf(id, held.reply) : null;
            const title = groupingTitle({ key: id });
            // the names by value: an answer made again with the same names is no change (and, said as one, would call the menus again for ever)
            const same = names === held.names || (!!names && !!held.names && names.length === held.names.length && names.every((n, i) => n === held.names[i]));
            if (same && title === held.title) return;
            held.names = names;
            held.title = title;
            announcePanelsChanged();
        });
        held.names = held.reply ? groupSources().sources.namesOf(id, held.reply) : null;
    }
    return held.reply;
}

/** A menu's hold on a grouping is let go when the grouping is gone. */
function forgetMenus() {
    for (const [id, held] of [...MENUS]) {
        if (groupingPanel(id)) continue;
        held.handle.release();
        if (held.off) held.off();
        MENUS.delete(id);
    }
}

/** The name the grouping gives the group a setting names now (a rename shows), else the labels it was chosen by. */
function groupNameOf(setting) {
    const held = MENUS.get(setting.key);
    const key = M.groupKeyOf(setting);
    if (held && held.reply && key) {
        const i = held.reply.groups.findIndex((g) => M.columnOf(g.key) === setting.column);
        if (i >= 0) return groupSources().sources.namesOf(setting.key, held.reply)[i];
    }
    return Array.isArray(setting.groupWas) ? setting.groupWas.join(' | ') : '';
}

const kindsNow = () => layerFacts(datasetLayersNow() || [M.DEFAULT_LAYER]).kinds;
const layoutsNow = () => layerFacts(datasetLayersNow() || [M.DEFAULT_LAYER]).layouts;
const layersNow = () => datasetLayersNow() || [M.DEFAULT_LAYER];

/**
 * The group select (the registry's subKeyMenu): every group of the grouping by its name, in group order; none chosen
 * until the user picks one (nothing is asked before that); a held group the grouping no longer has stays, marked.
 */
function groupMenu(setting) {
    const id = setting && setting.key;
    const reply = id && groupingPanel(id) ? menuReply(id) : null;
    const choose = { value: '', text: id ? (reply ? 'Choose a group' : 'Groups…') : 'Choose a grouping first', column: '', disabled: true };
    if (!reply) return { options: [choose], chosen: '', adopt: null };
    const names = groupSources().sources.namesOf(id, reply);
    // a group is found by the name it is shown with (a label the user gave it) and by its generated name
    const generated = groupSources().sources.coloursOf(id, reply).generated;
    // a group that is turned off is no group to choose (its cells are left out of every rest); one that is held stays, marked
    const off = offIndexes(id, reply);
    const options = [choose, ...reply.groups.map((g, i) => ({ value: M.columnOf(g.key), text: off.has(i) ? VOCABULARY.order.off.hoverOff(names[i]) : names[i], column: M.columnOf(g.key),
        alt: generated[i] !== names[i] ? generated[i] : '', ...(off.has(i) ? { disabled: true } : {}) })).filter((o, i) => !off.has(i) || o.value === (setting.column || ''))];
    const held = setting.column || '';
    if (held && M.groupKeyOf(setting) && !options.some((o) => o.value === held)) {
        const was = Array.isArray(setting.groupWas) ? setting.groupWas.join(' | ') : held;
        options.push({ value: held, text: `${was} (no longer a group)`, column: held });
    }
    return { options, chosen: held, adopt: null };
}

/** The reply indexes of the groups of grouping `id` that are turned off (a display fact of its recipe: no group to choose, no statistic to draw). */
function offIndexes(id, reply) {
    const ord = groupSources().sources.orderOf(id, reply);
    return new Set(ord ? ord.all.filter((g) => g.off && g.index >= 0).map((g) => g.index) : []);
}

/** The layer select (the registry's layerMenu): every layer, graded for the setting's statistic. */
function layerMenu(setting) {
    return M.layerMenu(setting, kindsNow(), layersNow());
}

/**
 * The setting's fields after the user touched one of its selects (the registry's settingAfter): the group chosen (its
 * key and default labels, no longer following), or the statistic or the layer, the other moving only when it became
 * impossible, said once. A first group chosen also writes the statistic and layer the menus show.
 * @returns {Object|null} the fields to write (`undefined` removes one), with `say`; null when nothing changes
 */
function settingAfter(setting, touched, value) {
    if (touched === 'stat' || touched === 'layer') {
        const p = M.pairAfter(setting, touched, value, kindsNow(), layersNow());
        return { stat: p.stat, layer: p.layer, say: p.say };
    }
    const reply = setting.key ? menuReply(setting.key) : null;
    if (!value) return { column: '', groupWas: undefined, follow: undefined, say: '' };
    const key = M.groupKeyOf({ column: value });
    const labelled = reply && key ? groupSources().sources.labelsOf(setting.key, reply) : null;
    const ref = labelled ? referToGroup(labelled, key) : null;
    return { column: value, groupWas: ref ? ref.groupWas : key, follow: undefined, stat: M.statOf(setting), layer: M.layerOf(setting), say: '' };
}

// ---------------------------------------------------------------------------------------------- names

/**
 * Write into a consumer's setting what it is called: `label`, the grouping's title (kept for when it is deleted), and
 * `labelFull`, the two lines a colour bar is titled by: the grouping and the group, then the statistic and the layer.
 * @returns {boolean} whether either changed
 */
function nameSetting(setting) {
    const title = groupingTitle(setting);
    const panel = groupingPanel(setting.key);
    const above = panel && typeof panel.getConfig === 'function' ? M.thresholdOf(panel.getConfig()) : 0;
    const threshold = ['fraction_of_cells', 'mean_expressing'].includes(M.statOf(setting)) ? ` (> ${Number(above.toPrecision(4))})` : '';
    // the Cell-Gene Plot's words for a statistic: "Mean · logged", "fraction of cells (> 0) · counts"
    const lines = [[title, groupNameOf(setting)].filter(Boolean).join(' · '), `${VOCABULARY.cellGene.statistic[M.statOf(setting)]}${threshold} · ${M.layerOf(setting)}`].join('\n');
    const changed = (!!title && setting.label !== title) || setting.labelFull !== lines;
    if (title) setting.label = title;
    setting.labelFull = lines;
    return changed;
}

// ---------------------------------------------------------------------------------------------- notices

/**
 * What the strip says of a "vs. rest" that is drawn (A5 P2b): nothing to compare when the rest is empty (nothing is drawn), Few
 * cells when the group or its rest is small, else the counts of the group and of its rest, with what was left out of it. null for
 * any other statistic.
 */
function restNotice(snap, f) {
    const rest = snap.rest;
    if (!rest) return undefined;
    const W = VOCABULARY.cellGene.vsRest;
    const name = snap.groupName || (snap.group && snap.group.was && snap.group.was.join(' | ')) || 'the group';
    // the Cell-Gene Plot's sentence: with several factors the rest is named by its groups (those that are on, when some are off);
    // with one factor, or a table, only what the turned-off groups take out is said
    const off = rest.offGroups > 0;
    const named = rest.otherGroups > 0 && !rest.table && rest.factors > 1;
    const sentences = [rest.table ? W.tableRest : '',
        named ? (off ? W.whatRestOn : W.whatRest)(rest.otherGroups, snap.title || 'the grouping') : '',
        off && !named ? W.restOff(rest.offGroups, rest.offCells) : ''].filter(Boolean).join(' ');
    if (rest.rest < 1) {
        return { ...f.out('norest', 'notice', W.noRestTag, rest.table ? W.tableNoRest(name) : W.noRest(name), '', []), blocksAxis: true };
    }
    const t = rest.threshold;
    const few = (rest.n > 0 && rest.n < t) ? W.few(name, rest.n) : (rest.rest > 0 && rest.rest < t) ? W.fewRest(name, rest.rest) : '';
    if (few) return { ...f.out('few', 'warning', W.fewTag, few, sentences, []), blocksAxis: false, tagOnly: true };
    return { ...f.out('restcounts', 'notice', W.counts(name, rest.n, rest.rest), W.counts(name, rest.n, rest.rest), sentences, []), blocksAxis: false, tagOnly: true };
}

/**
 * The notices of a statistic taken against the kept gene statistics (the moments file): the question before the one pass that makes
 * them, the layer changing under the read, the pass and the wait for another's, and the reply that brought them up to date. A cell
 * group's states and a Cell Table's share them, so a z-score reads the same everywhere (A5 P3).
 */
export const KEPT_STATES = Object.freeze({
    // a z-score mean on a layer whose reference (each gene's mean and SD over all cells) is not current: the question says
    // that it is one pass over the layer, kept afterwards (G1d). The estimate's `reference` is the server's moments file.
    awaiting(snap, f) {
        const ref = snap.estimate && snap.estimate.reference;
        if (!ref || !(ref.entries > 0)) return undefined;
        const when = durationText(snap.estimate.seconds);
        const layer = snap.layer || 'X';
        const said = ref.state === 'update' ? VOCABULARY.reference.update(layer, when)
            : snap.vsRest ? VOCABULARY.reference.buildVsRest(layer, when) : VOCABULARY.reference.build(layer, when);
        return f.out('awaiting', 'notice', f.tagOf('awaiting', 'Group statistic not computed'), `${said}${f.none}`, '',
            [['score-compute', 'Compute'], f.choose]);
    },
    // the layer was being written to, or moved while it was read: no z-score was made; the other statistics still draw. The
    // page asks again by itself (utils/store-retry.js), so there is no button until it has stopped asking
    failed(snap, f) {
        if (snap.reason !== 'store_changing') return undefined;
        const layer = snap.layer || 'X';
        if (snap.keepAsking === false) {
            return f.out('changing', 'notice', VOCABULARY.reference.tags.changing, `${VOCABULARY.reference.stillChanging(layer)}${f.none}`, '', [['score-retry', 'Retry']]);
        }
        const statistic = VOCABULARY.cellGene.statistic[snap.vsRest ? 'mean_vs_rest' : 'zscore_mean'];
        return f.out('changing', 'notice', VOCABULARY.reference.tags.changing, `${VOCABULARY.reference.changing(layer, statistic)}${f.none}`, '', []);
    },
    // this request is summing the layer for the reference, or is waiting for another that is: where it is, in the layer's words
    computing(snap, f) {
        // "vs. rest" reading the groups that are off (or the other groups) beside the group's own moments (A5 P2b)
        if (snap.reading) {
            const said = snap.reading.merge ? VOCABULARY.cellGene.vsRest.readingMerge(snap.reading.done, snap.reading.total)
                : VOCABULARY.cellGene.vsRest.reading(snap.reading.done, snap.reading.total);
            return f.out('computing', 'notice', f.tagOf('computing', 'Group statistic…'), `${said}${f.none}`, '', [['score-cancel', f.cancelLabel]]);
        }
        const p = snap.progress;
        if (!p || p.stage !== 'reference' || snap.notStarted) return undefined;
        const queue = queueOf(p);
        if (queue && queue.ahead > 0) return undefined;
        const layer = snap.layer || 'X';
        const share = Number(p.total) > 0 ? `${Math.min(100, Math.floor(100 * (Number(p.done) || 0) / Number(p.total)))}%` : '';
        const left = timeLeftText(p);
        const said = p.waiting ? VOCABULARY.reference.waiting(layer, share) : VOCABULARY.reference.summing(layer, [share, left].filter(Boolean).join(' · '));
        return f.out('computing', 'notice', f.tagOf('computing', 'Group statistic…'), `${said}${f.none}`, '', [['score-cancel', f.cancelLabel]]);
    },
    // the reply found the layer changed on disk and brought the reference up to date: said in the strip, not over the plot
    ready(snap, f) {
        const ref = snap.held ? null : snap.header && snap.header.reference;
        if (!ref || ref.state !== 'updated') return restNotice(snap, f);
        const layer = snap.layer || 'X';
        const made = f.out('refreshed', 'notice', VOCABULARY.reference.tags.updated, VOCABULARY.reference.updated(layer), '', []);
        // the tag's tooltip says how much was read again (the count means nothing in the sentence itself)
        return { ...made, tag: { ...made.tag, title: VOCABULARY.reference.updatedDetail(ref.changed, ref.blocks, layer) }, blocksAxis: false, tagOnly: true };
    },
});

/** What a group's notices call things (utils/source-notices.js): the grouping's words, with the group's own states. */
const VOCAB = Object.freeze({
    thing: W.grouping, source: W.grouping, result: 'group statistic', Computing: 'Computing', progressUnit: 'values',
    found: 'cells', act: { to: 'group', ing: W.grouping },
    tags: { computing: 'Group statistic…', refused: 'Group statistic refused', failed: 'Group statistic failed' },
    off: `Cell Grouping is turned off${hw.offSuffix}.`,
    states: {
        unset(snap, f) {
            return f.out('unset', 'notice', 'No group', 'No group is chosen.', '', [f.choose]);
        },
        ...KEPT_STATES,
        gone(snap, f) {
            const d = describeGroupReference({ state: 'gone', was: snap.was, say: false }, snap.title || 'the grouping');
            return f.out('gone', 'warning', d.tag, d.text, '', [f.choose]);
        },
        groupOff(snap, f) {
            return f.out('groupOff', 'warning', VOCABULARY.order.off.tag, VOCABULARY.order.off.groupOffText(snap.groupName || snap.was, snap.title || 'the grouping'), '', [f.choose, f.open]);
        },
        changed(snap, f) {
            const g = snap.group;
            const d = describeGroupReference(g, snap.title || 'the grouping');
            return f.out('changed', 'notice', d.tag, d.text || `This group has changed: was '${g.was}', now '${g.now}'.`, '',
                [['group-keep', 'Keep'], f.choose]);
        }
    }
});

function describe(snap, ctx = {}) {
    // a group that has changed still draws; its tag says so
    if (snap && snap.group && snap.group.state === 'changed' && snap.values) return describeSource({ ...snap, state: 'changed' }, ctx, VOCAB);
    return describeSource(snap, ctx, VOCAB);
}

const roleWord = (role) => (role === 'color' ? 'colour' : role);

const unavailable = (notice, coverage, state = null) => new SourceUnavailable(notice.headline, notice, coverage, state, GROUP_STAT_TYPE);

const missingCoverage = (notice, setting, unit, total, kind) => Coverage.missing(GAP.UNAVAILABLE, sentenceOf(notice),
    { source: `${W.grouping} ${groupingTitle(setting)}`, unit, total, kind });

// ---------------------------------------------------------------------------------------------- records

/** Whether the plot still reads the group a record holds (the user may have changed the colour). */
function stillUsed(rec) {
    const panel = rec.panelId ? PanelManager.getPanel(rec.panelId) : null;
    if (!panel || typeof panel.getConfig !== 'function') return true;
    const s = panel.getConfig()[rec.role];
    return !!(s && s.type === GROUP_STAT_TYPE && s.key === rec.groupId && (s.column || '') === rec.column && M.layerOf(s) === rec.layer
        && (M.statOf(s) === M.ZSCORE) === rec.z && (M.statOf(s) === M.VS_REST) === rec.vsRest);
}

function refreshPanel(host) {
    const panel = PanelManager.getPanel(panelIdOf(host));
    const reload = panel && (panel.refreshPlot || panel.refreshTable);
    if (typeof reload === 'function') Promise.resolve(reload()).catch(() => {});
}

function drawGroupPlaceholder(host, notice) {
    if (!host) return;
    const unit = 'genes';
    const cov = Coverage.missing(GAP.UNAVAILABLE, notice.headline, { source: 'group statistic', unit, total: null, kind: coverageKindOf(notice) });
    drawPlaceholder(host, cov, unit, {
        actions: notice.actions,
        say: { severity: notice.severity === 'error' ? 'error' : 'notice', headline: notice.headline, lines: notice.text ? [notice.text] : [] }
    });
    const box = host.querySelector('.coverage-placeholder');
    if (box) {
        box.dataset.scoreState = notice.state;
        paintProgress(box, notice.progress || null, sentenceOf(notice));
    }
    host.__sourcePlaceholder = true;
}

/** The id of this provider: its notices on the painter, its actions in the registry. */
const PROVIDER = 'plot-group-stat';

/** Whether two "vs. rest" reads are of the same replies (the universe and the groups' moments are held by identity). */
function sameRest(a, b) {
    const x = [a.form, a.universe, ...a.others];
    const y = [b.form, b.universe, ...b.others];
    return x.length === y.length && x.every((v, i) => v === y[i]);
}

/** The grouping's key a reply of the moments was made for (the `g` of its hash): replies of different keys are never one value. */
function groupingKeyOf(snap) {
    try {
        return snap && typeof snap.key === 'string' ? JSON.parse(snap.key.split('\u0001')[0]).g : null;
    } catch {
        return null;
    }
}

let _binding = null;

/**
 * The handle a record reads: the grouping's and, once the group is one of its groups, the moments'. Its snapshot is the
 * moments' with what the group's reference says (`group`), or the state the group or the grouping is in.
 */
function openRecord(host, role, setting, onChange, opts = {}) {
    const { sources } = groupSources();
    const id = setting.key;
    const consumer = opts.consumer || { kind: 'plot', role, panelId: panelIdOf(host), host };
    const rec = { groupId: id, column: setting.column || '', layer: M.layerOf(setting), z: M.statOf(setting) === M.ZSCORE, vsRest: M.statOf(setting) === M.VS_REST,
        consumer, seen: new Map(), handle: null, stat: null };
    const visible = opts.visible || (() => isVisible(host));
    let note = () => {};
    const grouping = sources.watch(id, { consumer, option: {}, visible, onChange: () => note() });
    let moments = null;
    let withUniverse = false;               // whether the group's own request asks the universe (the rest by subtraction)
    const sides = new Map();                // "vs. rest": the groups the rest is read of, by their key (A5 P2b)
    let waiting = null;                     // the handle a notice's buttons go to: the first that is not ready
    const dropSides = () => { for (const h of sides.values()) h.release(); sides.clear(); };
    const stop = () => { if (moments) { moments.release(); moments = null; } dropSides(); waiting = null; };
    const target = () => (waiting || (moments && grouping.read().values ? moments : grouping));
    // a layer being written to is asked again by itself, then offered Retry (A5 P0)
    const retryNow = () => target().retry();
    const series = createStoreRetry({ retry: retryNow, visible: () => visible(), timers: opts.timers });

    function read() {
        const s = rec.setting || setting;
        const g = grouping.read();
        const title = g.title || groupingTitle(s);
        if (!(g.values && g.values.reply)) { stop(); return { ...g, title }; }
        const ref = M.referenceOf(s);
        if (!ref) { stop(); return { state: 'unset', title, key: null }; }
        const labelled = sources.labelsOf(id, g.values.reply);
        const found = resolveGroup(ref, labelled, rec.seen);
        if (found.state === 'gone') { stop(); return { state: 'gone', title, was: found.was, key: null, group: found }; }
        if (found.update) Object.assign(s, { groupWas: found.update.groupWas });     // follows its key, silently
        // a group that is turned off is not drawn, and draws again by itself when it is turned on (no request is made meanwhile)
        const ord = sources.orderOf(id, g.values.reply);
        const shown = ord ? ord.all.find((x) => x.index >= 0 && canonKey(x.key) === canonKey(ref.group)) : null;
        if (shown && shown.off) { stop(); return { state: 'groupOff', title, key: null, was: found.was, groupName: shown.name, group: found }; }
        // "vs. rest": the group's rest is the universe minus the groups that are off, or the other groups that are on, whichever needs the
        // moments of fewer groups; the group's own request asks the universe only for the first (group-off-rev3-082.md 2.1)
        const plan = rec.vsRest ? M.restPlan(ord, ref.group) : null;
        const wantUniverse = !!plan && plan.form === 'subtract';
        if (moments && withUniverse !== wantUniverse) { moments.release(); moments = null; }
        if (!moments) {
            withUniverse = wantUniverse;
            moments = sources.watchGenes(id, { consumer, option: { group: ref.group, layer: M.layerOf(s), ...(rec.z ? { transform: 'zscore' } : {}), ...(wantUniverse ? { universe: true } : {}) },
                visible, onChange: () => note() });
        }
        const out = moments.read();
        const extra = { title, layer: M.layerOf(s), group: found, held: g.held, groupName: groupNameOf(s), keepAsking: !series.exhausted(), vsRest: rec.vsRest };
        if (!plan) { dropSides(); waiting = null; return { ...out, ...extra }; }
        const wanted = new Map(plan.others.map((k) => [JSON.stringify(k), k]));
        for (const [k, h] of [...sides]) if (!wanted.has(k)) { h.release(); sides.delete(k); }
        for (const [k, key] of wanted) {
            if (!sides.has(k)) sides.set(k, sources.watchGenes(id, { consumer, option: { group: key, layer: M.layerOf(s) }, visible, onChange: () => note() }));
        }
        const reads = plan.others.map((k) => ({ handle: sides.get(JSON.stringify(k)), snap: sides.get(JSON.stringify(k)).read() }));
        const ready = (sn) => !!(sn && sn.values && sn.values.moments);
        // a value is made only of replies of one grouping: a regroup moves every handle to "updating" together, and a reply of another key waits
        const same = (sn) => groupingKeyOf(sn) === groupingKeyOf(out);
        const first = !ready(out) ? null : reads.find((r) => !ready(r.snap) || !same(r.snap));
        if (!ready(out) || !first) {
            waiting = null;
            if (!ready(out)) return { ...out, ...extra };
        } else {
            waiting = first.handle;
            const done = reads.filter((r) => ready(r.snap) && same(r.snap)).length;
            const state = ready(first.snap) ? 'updating' : first.snap.state;
            return { ...first.snap, ...extra, state, values: null, reading: { done: done + 1, total: reads.length, merge: plan.form === 'merge' } };
        }
        if (wantUniverse && !out.values.universe) return { ...out, ...extra, state: 'updating', values: null };
        const n = Number(out.values.reply.n_group);
        const sideCells = reads.reduce((p, r) => p + Number(r.snap.values.reply.n_group), 0);
        const universeCells = wantUniverse ? Number(out.values.reply.universe && out.values.reply.universe.cells) : 0;
        const panel = groupingPanel(id);
        const status = ord && ord.status ? ord.status : { offCells: 0, offGroups: 0 };
        const rest = { form: plan.form, universe: out.values.universe || null, others: reads.map((r) => r.snap.values.moments),
            n, rest: wantUniverse ? universeCells - n - sideCells : sideCells,
            threshold: panel && typeof panel.getRecipe === 'function' ? effectiveSmall(panel.getRecipe()).threshold : 10,
            offCells: status.offCells, offGroups: status.offGroups,
            otherGroups: ord ? ord.all.filter((x) => x.index >= 0 && !x.off).length - 1 : 0,
            factors: (g.values.reply.partitionings || []).length };
        return { ...out, ...extra, rest };
    }
    note = () => { series.observe(read()); onChange(read()); };
    rec.handle = {
        read,
        release() { series.release(); stop(); grouping.release(); },
        sharers: () => (moments ? moments.sharers() : grouping.sharers()),
        // the buttons go to whichever handle is waiting: the grouping's, the group's moments, or a group read for the rest
        compute() { target().compute(); },
        retry() { series.restart(); retryNow(); },
        cancel() { target().cancel(); }
    };
    return rec;
}

function binding() {
    if (!_binding) {
        _binding = createHostBinding({
            id: PROVIDER,
            open: openRecord,
            matches: (rec, setting) => rec.groupId === setting.key && rec.column === (setting.column || '') && rec.layer === M.layerOf(setting)
                && rec.z === (M.statOf(setting) === M.ZSCORE) && rec.vsRest === (M.statOf(setting) === M.VS_REST),
            describe,
            stillUsed,
            // the same key with other values: a Refresh re-read the disk and the statistics were asked for again
            stale: (rec, snap) => (!!rec.drawnKey && !!rec.drawnValues && !!snap.values && snap.values !== rec.drawnValues)
                || (!!rec.drawnKey && !!rec.drawnRest && !!snap.rest && !sameRest(rec.drawnRest, snap.rest))
                || (!!rec.drawnKey && !!snap.title && snap.title !== rec.setting.label)
                || (!!rec.drawnKey && rec.drawnName !== undefined && snap.groupName !== undefined && snap.groupName !== rec.drawnName)
                || (rec.drawnKey === null && rec.drawnKind !== undefined && coverageKindOf(snap) !== rec.drawnKind),
            refresh: refreshPanel,
            visibilityChanged: () => groupSources().sources.visibilityChanged(),
            placeholder: drawGroupPlaceholder
        });
    }
    return _binding;
}

// ---------------------------------------------------------------------------------------------- the series

/** moments -> {stat -> values}: a statistic is made once from the moments it is read of. */
const DERIVED = new WeakMap();

/** The statistic of every gene as a plain array (the regular plot's form), made once per moments and statistic. */
function valuesOf(moments, stat, genes, rest = null) {
    let byStat = DERIVED.get(moments);
    if (!byStat) DERIVED.set(moments, byStat = new Map());
    if (rest) {
        // "vs. rest" is of the moments AND the replies the rest was read from: made again when any of them is another reply
        const sig = [rest.form, rest.universe, ...rest.others];
        const held = byStat.get(`${stat}:rest`);
        if (held && held.sig.length === sig.length && held.sig.every((x, i) => x === sig[i])) return held.values;
        const values = Array.from(M.statValues(stat, moments, genes, rest));
        byStat.set(`${stat}:rest`, { sig, values });
        return values;
    }
    let values = byStat.get(stat);
    if (!values) byStat.set(stat, values = Array.from(M.statValues(stat, moments, genes)));
    return values;
}

/**
 * The series of a group's statistic for a Gene Plot's colour.
 * @param {Object} setting
 * @param {{host: HTMLElement, role: string, expected: (number|null), unit?: string, quiet?: boolean}} opts
 * @throws {SourceUnavailable} when no values can be drawn
 */
function loadSeries(setting, { host, role, expected, unit = 'genes', quiet = false }) {
    nameSetting(setting);
    if (!host || !setting.key || !M.groupKeyOf(setting)) {
        const notice = describe({ state: 'unset', title: groupingTitle(setting) }, { role: roleWord(role) });
        throw unavailable(notice, missingCoverage(notice, setting, unit, expected, 'stopped'));
    }
    const rec = binding().recordFor(host, role, setting);
    const snap = rec.handle.read();
    if (snap.values && snap.values.moments) {
        const genes = Number(snap.values.reply.n_var);
        // a group with no rest has nothing to compare with: nothing is drawn, and the strip says why
        if (snap.rest && snap.rest.rest < 1 && snap.rest.n >= 1) {
            const notice = describe(snap, { role: roleWord(role) });
            rec.drawnKey = null;
            rec.drawnKind = 'stopped';
            binding().paint(host);
            throw unavailable(notice, missingCoverage(notice, setting, unit, expected, 'stopped'), 'norest');
        }
        rec.drawnKey = snap.shownKey || snap.key;
        rec.drawnName = snap.groupName;
        rec.drawnKind = undefined;
        rec.drawnValues = snap.values;
        rec.drawnRest = snap.rest || null;
        binding().paint(host);
        const values = valuesOf(snap.values.moments, M.statOf(setting), genes, snap.rest || null);
        return { type: 'numerical', values, coverage: Coverage.complete(values.length, 'genes') };
    }
    rec.drawnKey = null;
    rec.drawnKind = coverageKindOf(snap);
    const ctx = { role: roleWord(role), sharers: rec.handle.sharers() };
    const notice = describe(snap, ctx) || describe({ ...snap, state: 'estimating' }, ctx);
    if (!(quiet && ['idle', 'estimating', 'queued', 'computing', 'updating'].includes(snap.state))) binding().paint(host);
    throw unavailable(notice, missingCoverage(notice, setting, unit, expected, coverageKindOf(snap)), snap.state);
}

function loadForPlot(setting, { host, role, expected, unit = 'genes', signal }) {
    return binding().loadWhenReady((quiet) => loadSeries(setting, { host, role, expected, unit, quiet }), { host, role }, signal);
}

// ---------------------------------------------------------------------------------------------- actions

/** The select a plot's grouping is chosen in, to take the user to: null when the plot has none. */
function chooser(host, role) {
    const tile = host.closest ? host.closest('.tile') : null;
    const select = tile && tile.querySelector(`.axis-key-select[data-axis="${role}"]`);
    if (!select) return null;
    return { focus() { if (select.scrollIntoView) select.scrollIntoView({ block: 'nearest' }); select.focus(); } };
}

function openGrouping(id, nextTo = null) {
    const panel = groupingPanel(id);
    if (!panel) return null;
    if (PanelManager.getActivePanels().includes(panel)) {
        const tile = typeof document !== 'undefined' ? document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`) : null;
        if (tile && tile.scrollIntoView) tile.scrollIntoView({ block: 'nearest' });
        return panel;
    }
    return PanelManager.reopenClosedPanel(id, { nextTo });
}

/** Keep (UX 2.8): the group as it is now, following its key from now on. The plot draws again with the setting. */
function keep(rec, host) {
    const panel = PanelManager.getPanel(panelIdOf(host));
    const held = panel && typeof panel.getConfig === 'function' ? panel.getConfig()[rec.role] : null;
    const reply = menuReply(rec.groupId);
    const ref = held ? M.referenceOf(held) : null;
    if (!held || !ref || !reply) return;
    Object.assign(held, keepGroup(ref, groupSources().sources.labelsOf(rec.groupId, reply)));
    nameSetting(held);
    refreshPanel(host);
}

actions.register({
    id: PROVIDER,
    owns: (host) => !!binding().shownRecord(host),
    actions: {
        'score-compute': { target: (host) => (binding().recordsOf(host).size ? host : null), run: (host) => { for (const r of binding().recordsOf(host).values()) r.handle.compute(); } },
        'score-cancel': { target: (host) => binding().shownRecord(host) || null, run: (rec) => { rec.handle.cancel(); } },
        'score-retry': { target: (host) => binding().shownRecord(host) || null, run: (rec) => { rec.handle.retry(); } },
        'score-update': { target: (host) => binding().shownRecord(host) || null, run: (rec) => { groupSources().sources.update(rec.groupId); } },
        'score-open': { target: (host) => { const rec = binding().shownRecord(host); return rec && groupingPanel(rec.groupId) ? rec : null; },
            run: (rec, host) => { openGrouping(rec.groupId, panelIdOf(host)); } },
        'score-choose': { target: (host) => { const rec = binding().shownRecord(host); return rec ? chooser(host, rec.role) : null; }, run: (place) => { place.focus(); } }, 'group-choose-levels': chooseLevelsAction({ idOf: (host) => { const rec = binding().shownRecord(host); return rec ? rec.groupId : null; }, panelOf: groupingPanel, open: (id, host) => { openGrouping(id, panelIdOf(host)); } }),
        'group-keep': { target: (host) => { const rec = binding().shownRecord(host); return rec && rec.handle.read().group && rec.handle.read().group.state === 'changed' ? rec : null; },
            run: (rec, host) => { keep(rec, host); } }
    }
});

// ---------------------------------------------------------------------------------------------- events from the page

/** Panels were added, removed, closed, reopened or renamed: a deleted grouping shows, a returned one resolves. */
function panelsChanged() {
    forgetMenus();
    if (!_binding || !_binding.hosts().length) return;
    const { sources } = groupSources();
    sources.recheck();
    sources.contextChanged();
    for (const host of _binding.hosts()) {
        for (const rec of _binding.recordsOf(host).values()) {
            if (rec.drawnKey && (groupingTitle(rec.setting) !== rec.setting.label
                || (rec.drawnName !== undefined && groupNameOf(rec.setting) !== rec.drawnName))) _binding.refreshSoon(host);
        }
        _binding.schedulePaint(host);
    }
}

if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('annzarro:panels-changed', () => panelsChanged());
}

// ---------------------------------------------------------------------------------------------- the provider

/**
 * The groups of every grouping in an axis's item picker (utils/axis-aggregate.js): each as "Grouping › group", found by
 * its displayed name, its generated name and its grouping's title; the statistic is the aggregation.
 */
const A = VOCABULARY.aggregation;
const groupAggregate = {
    // the item column lists the groupings by their names; the group is the row's next select (`members`)
    sections: () => [{ heading: A.sections.groupings, empty: 'No cell groupings yet', entries: [...groupingList().map((g) => {
        menuReply(g.id);                       // its groups are asked for now, so they are there when it is picked
        return { entry: g.id, text: g.title };
    }), { entry: NEW_GROUPING, text: VOCABULARY.aggregation.groupingEntry.newGrouping, make: true }] }],
    /**
     * A grouping newly picked on a layer: the group the row had, if the grouping has one of that name, else its first; none
     * (nothing is asked) while its groups are not known yet.
     */
    start: (id, layer, previous = null) => {
        const reply = menuReply(id);
        const { sources } = groupSources();
        let column = '';
        let groupWas;
        if (!reply) PENDING_WAS.set(id, previous && previous.type === GROUP_STAT_TYPE ? groupNameOf(previous) : '');
        else PENDING_WAS.delete(id);
        if (reply && reply.groups.length) {
            const names = sources.namesOf(id, reply);
            const was = previous && previous.type === GROUP_STAT_TYPE ? groupNameOf(previous) : '';
            const at = Math.max(0, was ? names.indexOf(was) : 0);
            column = M.columnOf(reply.groups[at].key);
            groupWas = referToGroup(sources.labelsOf(id, reply), reply.groups[at].key).groupWas;
        }
        const held = { type: GROUP_STAT_TYPE, key: id, column, stat: previous && previous.type === GROUP_STAT_TYPE ? M.statOf(previous) : M.DEFAULT_STAT, layer, ...(groupWas ? { groupWas } : {}) };
        const p = M.pairAfter(held, 'layer', layer, kindsNow(), layersNow());
        return { ...held, stat: p.stat, layer: p.layer, label: groupingTitle({ key: id }) };
    },
    /**
     * A grouping picked before its groups were known has no group; once they are, the rule of a grouping switch gives it one
     * (the group of the same name, else the first). Returns the fields to set, once, or null.
     */
    settle: (setting) => {
        const id = setting.key;
        if (setting.type !== GROUP_STAT_TYPE || setting.column || !PENDING_WAS.has(id)) return null;
        const reply = menuReply(id);
        if (!reply || !reply.groups.length) return null;
        const names = groupSources().sources.namesOf(id, reply);
        const key = reply.groups[Math.max(0, names.indexOf(PENDING_WAS.get(id)))].key;
        PENDING_WAS.delete(id);
        return { column: M.columnOf(key), groupWas: referToGroup(groupSources().sources.labelsOf(id, reply), key).groupWas };
    },
    /** The groups of the row's grouping by their names, in the grouping's order; null when it has none to list (gone, no reply). */
    members: (setting) => {
        const id = setting.key;
        const reply = id && groupingPanel(id) ? menuReply(id) : null;
        const choose = { value: '', text: reply ? 'Choose a group' : 'Groups\u2026', disabled: true };
        if (!id || !groupingPanel(id)) return null;
        if (!reply) return { options: [choose], chosen: '' };
        const names = groupSources().sources.namesOf(id, reply);
        const off = offIndexes(id, reply);
        const options = [choose, ...reply.groups.map((g, i) => ({ value: M.columnOf(g.key), text: off.has(i) ? VOCABULARY.order.off.hoverOff(names[i]) : names[i], ...(off.has(i) ? { disabled: true } : {}) }))
            .filter((o, i) => !off.has(i) || o.value === (setting.column || ''))];
        const held = setting.column || '';
        if (held && M.groupKeyOf(setting) && !options.some((o) => o.value === held)) {
            options.push({ value: held, text: `${Array.isArray(setting.groupWas) ? setting.groupWas.join(' | ') : held} (no longer a group)` });
        }
        return { options, chosen: held };
    },
    entryOf: (setting) => setting.key,
    layerOf: (setting) => M.layerOf(setting),
    methods: (setting) => gradedOptions('group', M.statMenu(setting, kindsNow(), layoutsNow()).options, M.statOf(setting)),
    // Expressed above is the grouping's Methods: the menu names its level and links there, with no box (aggregation-hover-082.md 7.2)
    threshold: (setting) => thresholdOwner(setting.key, M.statOf(setting)),
    layers: (setting) => layerMenu(setting),
    after: (setting, kind, value) => settingAfter(setting, kind === 'method' ? 'stat' : kind === 'member' ? 'column' : kind, value),
    symbolOf: (setting) => STAT_SYMBOLS[M.statOf(setting)]
};

// a Gene Plot's colour of a group's statistic follows its grouping in a remap, as the grouping's own sources do
registerPanelSourceType(GROUP_STAT_TYPE);

// ---------------------------------------------------------------------------------------------- a Gene Table's column

/** moments -> {stat -> Float32Array}: a column's series is made once per moments and statistic (a table holds floats). */
const SERIES = new WeakMap();

function seriesOf(moments, stat, genes, rest = null) {
    let byStat = SERIES.get(moments);
    if (!byStat) SERIES.set(moments, byStat = new Map());
    if (rest) {
        const sig = [rest.form, rest.universe, ...rest.others];
        const held = byStat.get(`${stat}:rest`);
        if (held && held.sig.length === sig.length && held.sig.every((x, i) => x === sig[i])) return held.values;
        const values = Float32Array.from(M.statValues(stat, moments, genes, rest));
        byStat.set(`${stat}:rest`, { sig, values });
        return values;
    }
    let values = byStat.get(stat);
    if (!values) byStat.set(stat, values = Float32Array.from(M.statValues(stat, moments, genes)));
    return values;
}

/** What a column of this table calls its values while it has none (utils/table-source.js `words`). */
const COLUMN_WORDS = Object.freeze({ the: 'the group statistic', none: 'no values', ready: 'the group statistic is ready' });

/** A column's snapshot as a table reads it: the moments' statistic of every gene as one series, or the state it is in. */
function columnSnapshot(raw, column) {
    const out = { state: raw.state, title: raw.title || groupingTitle(column), words: COLUMN_WORDS, raw };
    // what the column's names (the export header) are made of: a renamed grouping is a change the table redraws for
    out.held = { edits: [raw.held && raw.held.edits, groupingTitle(column), columnLabel(column)].join('|') };
    if (raw.values && raw.values.moments) {
        out.values = seriesOf(raw.values.moments, M.statOf(column), Number(raw.values.reply.n_var), raw.rest || null);
        if (out.state !== 'updating') out.state = 'ready';
    }
    return out;
}

/** "B cell: mean · logged": the group, the statistic (with the grouping's threshold when it has one) and the layer. */
function columnLabel(column) {
    const stat = M.statOf(column);
    const info = STATISTIC_INFO.find((m) => m.value === stat);
    const panel = groupingPanel(column.key);
    const above = panel && typeof panel.getConfig === 'function' ? M.thresholdOf(panel.getConfig()) : 0;
    const threshold = info.needs.includes('detect_above') && above !== 0 ? ` (> ${Number(above.toPrecision(4))})` : '';
    return `${groupNameOf(column)}: ${info.menu}${threshold} \u00b7 ${M.layerOf(column)}`;
}

/** The choice a column of this table is made of, written as the Gene Plot's setting of the same choice. */
function columnOf(entity, { group, groupWas, stat = M.DEFAULT_STAT, layer = M.DEFAULT_LAYER }) {
    return { type: GROUP_STAT_TYPE, key: entity.id, column: M.columnOf(group), stat, layer, groupWas: groupWas || group, label: entity.title };
}

/** What a column is told apart by in the chooser: its grouping, group, statistic and layer. */
const columnIdentity = (column) => [column.key, column.column || '', M.statOf(column), M.layerOf(column)].join('|');

/** The table's add row for one grouping: its group select (w43's menu), then the layer and the statistic, graded as the plot's are. */
/** Who sets Expressed above for a statistic of a grouping's group: the grouping, when the statistic reads a threshold. */
const THRESHOLD_STATS = STATISTIC_INFO.filter((m) => m.needs.includes('detect_above')).map((m) => m.value);
function thresholdOwner(id, stat) {
    const panel = groupingPanel(id);
    if (!panel || !THRESHOLD_STATS.includes(stat)) return null;
    return { title: panel.getTitle(), value: M.thresholdOf(panel.getConfig()), open: () => openMethodsOf(id) };
}

const groupAdd = {
    family: 'group',
    threshold: (entity, pair) => thresholdOwner(entity.id, pair.method),
    symbols: STAT_SYMBOLS,
    name: (stat) => (STATISTIC_INFO.find((m) => m.value === stat) || { label: stat }).label,
    start: () => ({ method: M.DEFAULT_STAT, layer: M.DEFAULT_LAYER }),
    menus: (entity, pair, facts = layerFacts(datasetLayersNow() || [M.DEFAULT_LAYER])) => {
        const held = { stat: pair.method, layer: pair.layer };
        const layers = datasetLayersNow() || [M.DEFAULT_LAYER];
        return { methods: M.statMenu(held, facts.kinds, facts.layouts || {}).options.map((o) => ({ value: o.value, text: o.text, disabled: o.disabled, title: o.title })),
            layers: M.layerMenu(held, facts.kinds, layers).options.map((o) => ({ value: o.value, text: o.text, disabled: o.disabled, title: o.title })) };
    },
    after: (entity, changed, value, pair) => {
        const facts = layerFacts(datasetLayersNow() || [M.DEFAULT_LAYER]);
        const p = M.pairAfter({ stat: pair.method, layer: pair.layer }, changed === 'method' ? 'stat' : 'layer', value, facts.kinds, datasetLayersNow() || [M.DEFAULT_LAYER]);
        return { method: p.stat, layer: p.layer, say: p.say };
    },
    label: (pair) => `${pair.method}`,
    /** The group select: the grouping's groups by their displayed names; `search` filters it by name and generated name. */
    group: {
        menu: (entity) => groupMenu({ key: entity.id, column: '' }),
        groupWas: (entity, value) => { const key = M.groupKeyOf({ column: value }); const s = groupMenuReply(entity.id); return key && s ? (referToGroup(groupSources().sources.labelsOf(entity.id, s), key) || {}).groupWas || key : key; }
    }
};

const groupMenuReply = (id) => menuReply(id);

const groupTable = {
    tab: VOCABULARY.sourceType.groupStatTab,
    tabOrder: 20,
    watch: (column, { host, visible, onChange }) => {
        const rec = openRecord(null, 'column', column, (raw) => onChange(columnSnapshot(raw, column)), {
            consumer: { kind: 'table', role: 'column', panelId: host, host: null }, visible });
        const h = rec.handle;
        // a grouping or a group renamed, a panel closed or opened: the column's names follow (header, export name)
        const renamed = () => onChange(columnSnapshot(h.read(), column));
        if (typeof document !== 'undefined') document.addEventListener('annzarro:panels-changed', renamed);
        const offSource = groupSources().sources.onSource(column.key, renamed);       // a rename or an edit of the grouping
        return {
            read: () => columnSnapshot(h.read(), column),
            release: () => {
                if (typeof document !== 'undefined') document.removeEventListener('annzarro:panels-changed', renamed);
                if (offSource) offSource();
                h.release();
            },
            sharers: () => h.sharers(),
            compute: () => { h.compute(); return true; },
            retry: () => { h.retry(); return true; },
            cancel: () => { h.cancel(); return true; }
        };
    },
    visibilityChanged: () => groupSources().sources.visibilityChanged(),
    update: (column) => { groupSources().sources.update(column.key); return true; },
    label: columnLabel,
    fullLabel: (column) => `${groupingTitle(column)} \u203a ${columnLabel(column)}`,
    // the notice of a column that is not ready: the plot's own, but a table has no other grouping to choose
    describe: (snap, { sharers = 1 } = {}) => {
        const notice = describe({ ...(snap.raw || snap), title: snap.title }, { role: 'column', sharers });
        if (!notice) return null;
        const actions = notice.actions.filter(([action]) => action !== 'score-choose');
        if (['gone', 'deleted', 'off', 'failed', 'refused', 'cancelled', 'unset'].includes(notice.state)) actions.push(['score-remove', 'Remove column']);
        return { ...notice, actions };
    },
    open: (column, hostId) => openGrouping(column.key, hostId),
    /** Whether a condition on the column may be built in this table: not when the grouping is built from it (decision 15). */
    filterable: (column, tableId) => !(tableId && column && wouldLoop(tableId, column.key)),
    /** Keep (UX 2.8): the group as it is now, following its key from now on. */
    keep: (column) => {
        const reply = menuReply(column.key);
        const ref = M.referenceOf(column);
        if (!ref || !reply) return false;
        Object.assign(column, keepGroup(ref, groupSources().sources.labelsOf(column.key, reply)));
        return true;
    },
    chooser: {
        layerOf: (column) => M.layerOf(column),
        identity: columnIdentity,
        columnOf,
        entityLabel: (entity) => entity.title,
        /** A grouping built from this table can be shown in it but not filtered on: its heading says so. */
        entityNote: (entity, tableId) => (tableId && wouldLoop(tableId, entity.id) ? `Can't be filtered here: ${entity.title} depends on this table` : ''),
        /** The grouping's ticked columns only; the add row below them adds another. */
        options: (entity, ticked) => ticked.filter((c) => c.key === entity.id).map((c) => ({
            column: c.column, layer: M.layerOf(c), text: columnLabel(c), symbol: STAT_SYMBOLS[M.statOf(c)], extra: { stat: M.statOf(c), groupWas: c.groupWas } })),
        add: groupAdd,
        note: (structure) => noteDatasetLayers(layerKeys(structure)),
        empty: { text: 'No cell groupings yet.', button: `New ${W.grouping}\u2026` }
    }
};

registerSource({
    type: GROUP_STAT_TYPE,
    valueType: 'numerical', names: [GROUPING_PANEL],
    readsClosed: true,
    entity: 'genes',
    consumers: ['gene-plot', 'gene-table'],
    axes: ['x', 'y', 'z', 'color', 'column'],
    table: groupTable,
    defaultSub: '',
    layered: true,
    aggregate: groupAggregate,
    // made over the cells shown: a change of the cell subset changes it (utils/subset-reads.js)
    readsCellSubset: true,
    entities: groupingList,
    keyEntries,
    newEntity: { value: NEW_GROUPING, run: (nextTo) => makeEmptyGrouping(nextTo) },
    subKeys: () => [],
    subKeyMenu: groupMenu,
    layerMenu,
    settingAfter,
    load: loadForPlot,
    titleOf: (setting) => `${W.grouping} ${groupingTitle(setting)}`,
    placeholder: drawGroupPlaceholder,
    releaseHost: (host) => { if (_binding) _binding.releaseHost(host); },
    vocabulary: { result: 'group statistic' }
});
