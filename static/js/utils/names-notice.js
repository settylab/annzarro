/**
 * The notice that names, colours and places given to groups on another dataset are kept and not used here (names-of-dataset.js), with
 * the one press that uses them. Said when the groups are worked out for the open dataset, only for names that would hit one of them,
 * once per arrival (a dataset, a panel set or a link opened). A notice goes with the dataset it was said on. Groupings whose groups come at the same time share a notice.
 */
import { groupNames, generatedGroupNames } from './cell-grouping.js';
import { groupingColours } from './grouping-colours.js';
import { keptNames, putNames, nameInMark } from './names-of-dataset.js';
import { anchorsOf, keyText } from './order-schema.js';
import { notify } from './notify.js';
import { VOCABULARY } from './vocabulary.js';

const SHOWN = 4;
const LONGEST = 60;
let _said = new Set();
/** Closes the notices that stand. */
let _shown = [];
/** @type {Map<string, Object>} grouping -> its groups as last worked out, not looked at yet */
let _waiting = new Map();
let _ready = true;
let _timer = null;
/** @type {WeakMap<Object, string>} the dataset that was open when a reply was first read: a switch still shows the old one's groups */
const _datasetOf = new WeakMap();

/** A name as the notice says it: in quotes, on one line, at most `LONGEST` characters. Names come with sets and links other people made. */
// export-unused-ok: the Node tests read it
export function shownName(name) {
    const all = [...String(name).replace(/[\p{C}\u2028\u2029]/gu, ' ').replace(/\s+/g, ' ').trim()];
    return `"${all.slice(0, LONGEST).join('')}${all.length > LONGEST ? '…' : ''}"`;
}

/** Something opens: what is kept may be said again, once it is open (`namesReady`). */
export function namesArrival() {
    _shown.forEach((close) => close());
    _shown = [];
    _said = new Set();
    _waiting = new Map();
    _ready = false;
}

/** It is open: say what was found meanwhile. */
export function namesReady() {
    _ready = true;
    later();
}

function later() {
    if (_ready && _waiting.size && _timer === null) _timer = setTimeout(flush, 0);
}

/**
 * What the names of another dataset would change here: `{names: [{is, was}], more}` (`more`: a colour or a place would change), or null.
 * Pure.
 */
function namesThatHit(recipe, reading, names, titleOf) {
    const other = putNames(recipe, names);
    const now = groupNames(recipe, reading, titleOf);
    const then = groupNames(other, reading, titleOf);
    const changed = now.flatMap((is, i) => (is === then[i] ? [] : [{ is, was: then[i] }]));
    const colours = (r) => groupingColours(r, reading, generatedGroupNames(r, reading, titleOf)).groups.join();
    const keys = new Set((reading.groups || []).map((g) => keyText(g.key)));
    const placed = !anchorsOf(recipe.order).length && anchorsOf(other.order).some((a) => keys.has(keyText(a.key)));
    const more = placed || colours(recipe) !== colours(other);
    return changed.length || more ? { names: changed, more } : null;
}

/**
 * A grouping's groups are worked out: say what is kept of another dataset, when the groups are the open dataset's.
 * @param {{id: string, title: string, recipe: Object, reply: Object, reading: Object, dataset: string, titleOf: Function, use: Function}} found
 *   `use(id, mark)` puts the names kept under a mark in use. A panel that is no grouping gives `hitOf(names)` in place of `reading`: what
 *   the names would change in it (as `namesThatHit`)
 */
export function sayKeptNames(found) {
    if (!_datasetOf.has(found.reply)) _datasetOf.set(found.reply, found.dataset);
    if (!found.recipe.namesOf || _datasetOf.get(found.reply) !== found.dataset) return;
    _waiting.set(found.id, found);
    later();
}

function flush() {
    _timer = null;
    if (!_ready) return;
    const hits = [];
    for (const { id, title, recipe, reading, titleOf, use, hitOf } of _waiting.values()) {
        for (const { from, names } of keptNames(recipe)) {
            const mark = JSON.stringify([id, from]);
            const hit = _said.has(mark) ? null : (hitOf ? hitOf(names) : namesThatHit(recipe, reading, names, titleOf));
            if (!hit) continue;
            _said.add(mark);
            hits.push({ id, title, from, hit, use });
        }
    }
    _waiting.clear();
    const V = VOCABULARY.keptNames;
    for (const from of new Set(hits.map((w) => w.from))) {
        const of = hits.filter((w) => w.from === from);
        const lines = of.map((w) => V.line(shownName(w.title), w.hit.names.slice(0, SHOWN).map((n) => ({ is: shownName(n.is), was: shownName(n.was) })), w.hit.names.length - SHOWN));
        const shown = _shown;
        const run = () => { if (shown === _shown) of.forEach((w) => w.use(w.id, from)); };      // not from a notice that is going
        shown.push(notify(V.title(shownName(nameInMark(from))), [...lines, V.where].join('\n'), 'info', 0,
            { label: V.use, run }));
    }
}
