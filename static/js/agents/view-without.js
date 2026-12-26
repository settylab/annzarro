/**
 * A view without what some steps changed, part by part: what stood before them, with everything that others changed since left as it is now. It is what a
 * change is told against (agents/changes-since.js): two small steps on one setting are one change, and a harmless one after another hides nothing.
 *
 * A part counts as the step's while it still has the value the step gave it. Pure, so Node tests cover it.
 */
import { openedForm, compareOpened, isKnown } from '../panels/schema/opened-form.js';
import { linkPanels } from '../utils/portable-link.js';
import { sameFilter } from '../utils/same-filter.js';
import { TOLD_TOGETHER } from '../utils/panel-summary.js';
import { canon, equal, isShown, isSource } from '../utils/value-diff.js';

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const OF_A_SOURCE = ['type', 'key', 'column'];
/** A list of things, each of which comes and goes by itself; numbers in a list (a range, bin edges) are one value. */
const isSet = (list) => list.every((v) => typeof v !== 'number' && typeof v !== 'boolean' && v !== null);

/** What a thing in a list is, whatever else is set of it: a factor and a section by their source, a set by its condition, a column by its key, a group by its own. */
function whatItIs(v) {
    const source = isObject(v.source) ? v.source : isSource(v) ? v : null;
    if (source) return canon([OF_A_SOURCE.map((k) => source[k] ?? ''), v.member ?? null]);
    return canon(v.source ?? v.gene ?? v.key ?? (v.data ? [v.data, v.condition] : v));
}

/**
 * Which of `to` is each of `from`: `{pairs: Map index -> index, unsure}`. The same thing with the same settings first, then the same thing; what is left is one
 * that was made another in its place, as long as the others kept theirs. `unsure`: some of what is left on both sides may be one thing, and nobody knows which.
 */
function pairUp(from, to) {
    const pairs = new Map(), taken = new Set(), [a, b] = [from, to].map((list) => list.map(canon)), [ofA, ofB] = [from, to].map((list) => list.map(whatItIs));
    const pair = (i, j) => { pairs.set(i, j); taken.add(j); };
    /** Text -> the places in `texts` that hold it, of those `is` lets through: one pass, as a list can be long. */
    const places = (texts, is) => {
        const out = new Map();
        texts.forEach((text, at) => { if (!is(at)) return; if (!out.has(text)) out.set(text, []); out.get(text).push(at); });
        return out;
    };
    a.forEach((text, i) => { if (text === b[i]) pair(i, i); });
    const equalTo = places(b, (j) => !taken.has(j));
    a.forEach((text, i) => { if (!pairs.has(i) && equalTo.get(text)?.length) pair(i, equalTo.get(text).shift()); });
    let unsure = false;
    const [rest, same] = [places(ofA, (i) => !pairs.has(i)), places(ofB, (j) => !taken.has(j))];
    for (const [what, mine] of rest) {
        const theirs = same.get(what) || [];
        for (const i of mine) if (ofB[i] === what && !taken.has(i)) pair(i, i);
        const [here, there] = [mine.filter((i) => !pairs.has(i)), theirs.filter((j) => !taken.has(j))];
        if (here.length && there.length && (mine.length > 1 || theirs.length > 1)) unsure = true;
        here.slice(0, there.length).forEach((i, n) => pair(i, there[n]));
    }
    const [here, there] = [a.map((_, i) => i).filter((i) => !pairs.has(i)), b.map((_, j) => j).filter((j) => !taken.has(j))];
    if ([...pairs].every(([i, j]) => i === j) && here.join() === there.join()) here.forEach((i) => pair(i, i));
    else unsure = unsure || (here.length > 0 && there.length > 0);
    return { pairs, unsure };
}

/** {@link partWithout} for a list of things with settings of their own (factors, sets, sections, columns), wherever each of them stands now. */
function thingsWithout(now, before, after, clash, name) {
    const step = pairUp(after, before), since = pairUp(after, now), at = new Map([...since.pairs].map(([i, j]) => [j, i]));
    if (since.unsure) clash();
    const without = now.map((v, j) => {
        const i = at.get(j);
        if (i === undefined) return { v };                           // somebody else's
        const old = step.pairs.get(i);
        return old === undefined ? null : { v: partWithout(v, before[old], after[i], clash, name), old };       // null: the step brought it
    }).filter(Boolean);
    const kept = new Set(step.pairs.values()), there = new Set(now.map(canon));
    before.forEach((v, old) => { if (!kept.has(old) && !there.has(canon(v))) without.splice(Math.min(old, without.length), 0, { v, old }); });
    // the order is the step's too, where nobody moved anything since
    const moved = [...step.pairs].some(([, old], n, all) => n && old < all[n - 1][1]), stands = now.length === after.length && [...since.pairs].every(([i, j]) => i === j);
    if (moved && stands) without.sort((x, y) => x.old - y.old);
    return without.map(({ v }) => v);
}

/** Whether something the step changed is still there, in a value of which somebody changed a part since. */
function stands(now, before, after) {
    if (equal(before, after)) return false;
    if (equal(now, after)) return true;
    if (![now, after].every((v) => v !== null && typeof v === 'object')) return false;
    return Object.keys(after).some((k) => stands(now[k], before?.[k], after[k]));
}

/**
 * What one line tells as one value goes or stays as one: where anything of it is not the step's any more, `out` keeps all of it as it is `now`.
 * `part`: called with the settings of it where the rest of what the step gave it still stands.
 */
function keepTogether(name, out, [now, before, after], alike, part = () => {}) {
    for (const keys of Object.values(TOLD_TOGETHER[name] || {})) {
        if (keys.every(alike)) continue;
        if (keys.some((k) => (alike(k) ? !equal(before[k], after[k]) : stands(now[k], before[k], after[k])))) part(keys);
        for (const k of keys) if (now[k] === undefined) delete out[k]; else out[k] = now[k];
    }
    return out;
}

/**
 * `now` without what `after` has that `before` had not. `clash`: called where somebody else changed the same thing since and the two cannot be told apart, with
 * the settings where they are parts of what one line tells as one;
 * `name`: the setting that holds it.
 */
function partWithout(now, before, after, clash = () => {}, name = '') {
    if (equal(before, after)) return now;
    if (equal(now, after)) return before;
    if (Array.isArray(now) && Array.isArray(after)) {
        const was = Array.isArray(before) ? before : [];
        if (![now, after, was].every(isSet)) return now;
        if ([now, after, was].every((list) => list.every(isObject))) return thingsWithout(now, was, after, clash, name);
        const lacks = (list) => { const texts = new Set(list.map(canon)); return (v) => !texts.has(canon(v)); };
        const [came, went] = [after.filter(lacks(was)), was.filter(lacks(after))];
        return [...now.filter(lacks(came)), ...went.filter(lacks(now))];
    }
    if (isObject(now) && isObject(after)) {
        // which groups are on is one thing where the way of saying it changed
        const was = isObject(before) ? before : isShown(after) ? { mode: 'except', keys: [] } : {};
        if (isShown(after) && was.mode !== after.mode) { clash(); return now; }
        const out = { ...now }, source = [now, after, was].some(isSource);
        const whole = source && !OF_A_SOURCE.every((k) => equal(now[k], after[k]));
        for (const k of Object.keys({ ...was, ...after })) {
            if (whole && OF_A_SOURCE.includes(k)) continue;           // another source since: it is nobody's half
            const value = partWithout(now[k], was[k], after[k], clash, k);
            if (value === undefined) delete out[k]; else out[k] = value;
        }
        // a palette asks: no step without a press has one
        keepTogether(name, out, [now, was, after], (k) => equal(now[k], after[k]), /^colors?$/.test(name) ? undefined : clash);
        return before === undefined && !Object.keys(out).length ? undefined : out;
    }
    return now;
}

/** The settings of one panel without a step; each is compared as it opens, as a panel holds more than was written. */
function configWithout(type, now, before, after, clash) {
    const forms = [now, after].map((config) => openedForm(type, config, {}));
    const { keys = [], zoom = null, values } = forms.every(Boolean) ? compareOpened(type, ...forms, {}) : {};
    const alike = (k) => (k === 'searchBuilderConfig' ? sameFilter(now[k], after[k]) : equal(now[k], after[k]) || (!!values && (k in forms[0] || k in forms[1]) && !keys.includes(k) && !(zoom && /^viewport/.test(k))));
    const out = { ...now };
    for (const k of Object.keys({ ...before, ...after })) {
        if (k === '_closed' || (k === 'searchBuilderConfig' ? sameFilter(before[k], after[k]) : equal(before[k], after[k]))) continue;
        // what AnnZarro does not know is told as one text
        const value = alike(k) ? before[k] : isKnown(type, k) ? partWithout(now[k], before[k], after[k], (keys) => clash(k, !!keys), k) : now[k];
        if (!isKnown(type, k) && !alike(k) && stands(now[k], before[k], after[k])) clash(k, true);
        if (value === undefined) delete out[k]; else out[k] = value;
    }
    return keepTogether('config', out, [now, before, after], alike, (keys) => clash(keys[0], true));
}

const panelsOf = (view) => new Map(linkPanels(view).map((p) => [p.id, p]));
const isClosed = (p) => !!p.config._closed;

/**
 * @param {Object} now - the view on screen
 * @param {Array<{before: Object, after: Object}>} steps - the newest first: the views before and after each
 * @returns {{view: Object, clashes: Array<{step: Object, panel: ?string, key: string, part: boolean}>, added: Set<string>}} `added`: panels the steps brought, which
 *   stay in the view, so that a later step on one is told too; `clashes`: the settings of a step that somebody else changed since, so that
 *   what of it still stands cannot be said by comparing; `part`: of a value one line tells, a part is the step's still and another is not
 */
export function viewWithout(now, steps) {
    let view = now;
    const clashes = [], added = new Set();
    for (const step of steps) {
        const [was, then, on] = [step.before, step.after, view].map(panelsOf);
        const configs = Object.fromEntries([...on].map(([id, p]) => [id, p.config])), open = new Map([...on].map(([id, p]) => [id, !isClosed(p)]));
        for (const id of new Set([...was.keys(), ...then.keys()])) {
            const [b, a, n] = [was.get(id), then.get(id), on.get(id)];
            if (b && !a && !n) { configs[id] = b.config; open.set(id, !isClosed(b)); }
            else if (!b && a && n) added.add(id);
            else if (b && a && n) {
                configs[id] = configWithout(n.type, n.config, b.config, a.config, (key, part) => clashes.push({ step, panel: id, key, part }));
                if (isClosed(b) !== isClosed(a) && isClosed(n) === isClosed(a)) open.set(id, !isClosed(b));
            }
        }
        const same = open.size === on.size && [...open].every(([id, is]) => on.has(id) && !isClosed(on.get(id)) === is);
        const rest = Object.fromEntries(Object.entries(partWithout({ ...view, layout: null }, { ...step.before, layout: null }, { ...step.after, layout: null },
            (keys) => { if (keys) clashes.push({ step, panel: null, key: keys[0], part: true }); }, 'view') || {}).filter(([k]) => k !== 'layout'));
        const panelConfigs = Object.fromEntries(Object.entries(configs).map(([id, config]) => [id, open.get(id) ? Object.fromEntries(Object.entries(config).filter(([k]) => k !== '_closed')) : { ...config, _closed: true }]));
        view = { ...rest, layout: { ...view.layout, panelConfigs, ...(same ? {} : { hierarchy: [...open].filter(([, is]) => is).map(([id]) => ({ type: 'tile', id })) }) } };
    }
    return { view, clashes, added };
}
