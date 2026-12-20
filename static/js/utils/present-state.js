/**
 * Does this panel show the present state? The one answer: the panel's notice (utils/present-notice.js), its Export, Copy and Download
 * CSV buttons and `annzarro export` (app/headless.js) all ask here.
 *
 * A panel reads other panels, which read others: table, grouping, plot; score, table, mask. Its numbers are old while a change
 * anywhere in that chain is held back for a press of Update, is being checked or computed, or a table in it has not filtered its rows
 * yet. The panel's own source cannot say so: a Count Plot whose grouping holds an edit back reads `ready`. So the chain is walked here:
 * over the declared references (utils/panel-references.js) and over what the modules of derived values report (`reportSources` of
 * utils/settle-bus.js). Nothing is asked of the server, and no value is read again.
 *
 * Sources that are up to date are not enough: the figure must be made from them. So the version each drawing was made from is compared
 * with the one its source has, and a plot that is loading or being drawn does not show the present state yet.
 */
import { dependsOn } from './panel-references.js';
import { sourceBooks, workOn } from './settle-bus.js';
import { hasLoads } from './load-scope.js';
import { drawnFromEarlier } from './host-binding.js';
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

/** The plot a panel has drawn, or null. */
function plotOf(id) {
    const tiles = typeof document !== 'undefined' && typeof document.querySelector === 'function' ? document : null;
    return tiles ? tiles.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"] .js-plotly-plot`) : null;
}

/**
 * @typedef {Object} Standing
 * @property {'held'|'checking'|'working'|'failed'} kind - `held`: waits for Update; `checking`: whether it must wait is being asked
 * @property {string} title - the panel the change is in
 * @property {boolean} self - that panel is the one asked about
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
            const by = panelOfSource(h.panelId);
            const of = panelOfSource(h.id);
            // a grouping or a gene signature looks at its own value as Inspect does, and shows it
            if (isConsumer(h.kind) || (by === id && of === id)) reads.push({ book, h, by, of });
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
            if ((by === id && h.kind !== 'grouping' && h.state !== 'updating') || !isConsumer(h.kind)) first = true;
        }
        if (by === id && !isHover(h.role) && LACKING.includes(h.state)) failed = failed || of;
    }
    for (const one of chain.keys()) if (tableWaits(one)) { working = working || one; first = first || one === id; }

    if (open.size) {
        const all = [...open];
        const [, one] = all.find(([, o]) => o.held) || all[0];
        return { kind: one.held ? 'held' : 'checking', title: titleOfPanel(one.of), self: one.of === id, seconds: one.held ? one.held.seconds : null, own,
            update: () => { for (const [source, { book }] of all) if (book.heldOf(source) || book.checking(source)) book.update(source); } };
    }
    if (working) return { kind: 'working', title: titleOfPanel(working), self: working === id, seconds: null, own: first, update: null };
    if (failed) return { kind: 'failed', title: titleOfPanel(failed), self: failed === id, seconds: null, own: true, update: null };
    // every source is up to date: is the figure made from it? A load has the plot's own loading pill, which says it
    const plot = plotOf(id);
    const loads = !!plot && hasLoads(plot);
    if (loads || (plot && workOn(plot)) || drawnFromEarlier(id)) return { kind: 'working', title: titleOfPanel(id), self: true, seconds: null, own: loads, update: null };
    return null;
}

const UPDATES = '[data-ps-action="score-update"], .cgrp-action[data-action="update"], [data-score-command="update"], .present-line button';
const TRIES_AGAIN = '[data-ps-action="score-retry"], [data-ps-action="score-compute"], .cgrp-action[data-action="retry"], .cgrp-action[data-action="compute"]';

/** A button as the panel names it now ("Update score", "Update groups"), or '' when it shows none. */
function buttonOf(id, which) {
    const tiles = typeof document !== 'undefined' && typeof document.querySelector === 'function' ? document : null;
    const button = tiles ? tiles.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"] :is(${which})`) : null;
    return button ? button.textContent.trim() : '';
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
    const where = now.self ? 'this panel' : `'${now.title}'`;
    if (now.kind === 'held' || now.kind === 'checking') return `It shows the numbers from before a change in ${where}. Press ${buttonOf(id, UPDATES) || 'Update'} on this panel, then save it again.`;
    if (now.kind === 'working') return now.self ? 'It is being updated. Wait until it is, then save it again.'
        : `It shows the numbers from before a change: ${where} is being updated. Wait until it is, then save it again.`;
    const again = buttonOf(id, TRIES_AGAIN);
    return `${now.self ? 'It' : where} was not computed. Press ${again ? `${again} on this panel` : "the button in this panel's notice"}, then save it again.`;
}
