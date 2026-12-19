/**
 * Does this panel show the present state? The one answer: the panel's notice (utils/present-notice.js), its Export, Copy and Download
 * CSV buttons and `annzarro export` (app/headless.js) all ask here.
 *
 * A panel reads other panels, which read others: table, grouping, plot; score, table, mask. Its numbers are old while a change
 * anywhere in that chain is held back for a press of Update, is being checked or computed, or a table in it has not filtered its rows
 * yet. The panel's own source cannot say so: a Count Plot whose grouping holds an edit back reads `ready`. So the chain is walked here:
 * over the declared references (utils/panel-references.js) and over what the modules of derived values report (`reportSources` of
 * utils/settle-bus.js). Nothing is asked of the server, and no value is read again.
 */
import { dependsOn } from './panel-references.js';
import { sourceBooks } from './settle-bus.js';
import { isConsumer } from './consumer-kinds.js';
import { tableOfCells } from './group-stat-model.js';
import { AXIS_PREFIX, isOpen, panelOf, titleOfPanel } from './group-host.js';

/** States of a value a panel asked for and did not get; each says so on the panel, with the button that asks again. */
const LACKING = Object.freeze(['failed', 'awaiting', 'cancelled', 'stopped']);
const isHover = (role) => typeof role === 'string' && role.startsWith('hover');

/** The panel behind a source's id: a table's cells and a panel's own axis have ids of their own. */
function panelOfSource(id) {
    if (typeof id !== 'string') return null;
    return tableOfCells(id) || (id.startsWith(AXIS_PREFIX) ? id.slice(AXIS_PREFIX.length).split('#')[0] : id);
}

/** Whether an open table cannot give its rows yet: they are not read, or its filter waits for a score. */
function tableWaits(id) {
    const panel = panelOf(id);
    return !!panel && isOpen(panel) && typeof panel.isReady === 'function' && !panel.isReady();
}

/**
 * @typedef {Object} Standing
 * @property {'held'|'checking'|'working'|'failed'} kind - `held`: waits for Update; `checking`: whether it must wait is being asked
 * @property {string} title - the panel the change is in
 * @property {number|null} seconds - what a held change is estimated to take
 * @property {boolean} own - the panel's own notice says it already, or it shows no earlier numbers (a value on its way for the first time)
 * @property {(() => void)|null} update - applies every change of the chain that is held or being checked
 */

/**
 * @param {string} id - a panel
 * @returns {Standing|null} null: it shows the present state
 */
export function panelStanding(id) {
    const reads = [];
    for (const book of sourceBooks()) {
        for (const h of book.handles()) {
            if (isConsumer(h.kind)) reads.push({ book, h, by: panelOfSource(h.panelId), of: panelOfSource(h.id) });
        }
    }
    // what each panel of the chain is computed from; for the panel asked about, everything it reads: it shows all of that
    const chain = new Map();
    const walk = (one) => {
        if (chain.has(one)) return;
        const from = new Set(dependsOn(one));
        if (one === id) for (const r of reads) if (r.by === one && r.of !== one) from.add(r.of);
        chain.set(one, from);
        for (const up of from) walk(up);
    };
    walk(id);

    const open = new Map();          // source id -> {book, held}: changes not applied
    let working = null;
    let failed = null;
    let own = false;
    let first = false;
    for (const { book, h, by, of } of reads) {
        if (!chain.has(by) || !(of === by || chain.get(by).has(of))) continue;
        const held = book.heldOf(h.id);
        if (held || book.checking(h.id)) open.set(h.id, { book, held, of });
        if (held && by === id && h.kind !== 'grouping' && !isHover(h.role)) own = true;
        if (h.onItsWay && !isHover(h.role)) {
            working = working || of;
            if (by === id && h.kind !== 'grouping' && h.state !== 'updating') first = true;
        }
        if (by === id && !isHover(h.role) && LACKING.includes(h.state)) failed = failed || of;
    }
    for (const one of chain.keys()) if (one !== id && tableWaits(one)) working = working || one;

    if (open.size) {
        const all = [...open];
        const [, one] = all.find(([, o]) => o.held) || all[0];
        return { kind: one.held ? 'held' : 'checking', title: titleOfPanel(one.of), seconds: one.held ? one.held.seconds : null, own,
            update: () => { for (const [source, { book }] of all) if (book.heldOf(source) || book.checking(source)) book.update(source); } };
    }
    if (working) return { kind: 'working', title: titleOfPanel(working), seconds: null, own: first, update: null };
    if (failed) return { kind: 'failed', title: titleOfPanel(failed), seconds: null, own: true, update: null };
    return null;
}

/**
 * Why a panel's figure or numbers are not saved now, and what to do; '' when they may be.
 * @param {string} id
 * @returns {string}
 */
export function saveRefusal(id) {
    const now = panelStanding(id);
    if (!now) {
        const panel = panelOf(id);
        return (panel && panel.missingInFigure && panel.missingInFigure(true)) || '';
    }
    if (now.kind === 'held' || now.kind === 'checking') return `It shows the numbers from before a change in '${now.title}'. Press Update on this panel, then save it again.`;
    if (now.kind === 'working') return `It shows the numbers from before a change: '${now.title}' is being updated. Wait until it is, then save it again.`;
    return `'${now.title}' was not computed. Press the button in this panel's notice, then save it again.`;
}
