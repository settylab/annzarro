/**
 * A view without what some steps changed, part by part: what stood before them, with everything that others changed since left as it is now. It is what a
 * change is told against (agents/changes-since.js): two small steps on one setting are one change, and a harmless one after another hides nothing.
 *
 * A part counts as the step's while it still has the value the step gave it. Pure, so Node tests cover it.
 */
import { openedForm, compareOpened } from '../panels/schema/opened-form.js';
import { linkPanels } from './portable-link.js';
import { sameFilter } from './same-filter.js';
import { equal, isShown, isSource } from './value-diff.js';

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const OF_A_SOURCE = ['type', 'key', 'column'];
/** A list of things, each of which comes and goes by itself; numbers in a list (a range, bin edges) are one value. */
const isSet = (list) => list.every((v) => typeof v !== 'number' && typeof v !== 'boolean' && v !== null);

/** `now` without what `after` has that `before` had not. `clash`: called where somebody else changed the same thing since and the two cannot be told apart. */
export function partWithout(now, before, after, clash = () => {}) {
    if (equal(before, after)) return now;
    if (equal(now, after)) return before;
    if (Array.isArray(now) && Array.isArray(after)) {
        const was = Array.isArray(before) ? before : [];
        if (![now, after, was].every(isSet)) return now;
        if (now.length === after.length && now.length === was.length && now.every((v, i) => isObject(v) && isObject(after[i]) && isObject(was[i]))) {
            return now.map((v, i) => partWithout(v, was[i], after[i], clash));
        }
        const lacks = (list) => (v) => !list.some((x) => equal(x, v));
        const [came, went] = [after.filter(lacks(was)), was.filter(lacks(after))];
        if (came.some((v) => isObject(v) && lacks(now)(v))) clash();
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
            const value = partWithout(now[k], was[k], after[k], clash);
            if (value === undefined) delete out[k]; else out[k] = value;
        }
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
        const value = alike(k) ? before[k] : partWithout(now[k], before[k], after[k], () => clash(k));
        if (value === undefined) delete out[k]; else out[k] = value;
    }
    return out;
}

const panelsOf = (view) => new Map(linkPanels(view).map((p) => [p.id, p]));
const isClosed = (p) => !!p.config._closed;

/**
 * @param {Object} now - the view on screen
 * @param {Array<{before: Object, after: Object}>} steps - the newest first: the views before and after each
 * @returns {{view: Object, clashes: Array<{step: Object, panel: ?string, key: string}>, added: Set<string>}} `added`: panels the steps brought, which
 *   stay in the view, so that a later step on one is told too; `clashes`: the settings of a step that somebody else changed since, so that
 *   what of it still stands cannot be said by comparing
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
                configs[id] = configWithout(n.type, n.config, b.config, a.config, (key) => clashes.push({ step, panel: id, key }));
                if (isClosed(b) !== isClosed(a) && isClosed(n) === isClosed(a)) open.set(id, !isClosed(b));
            }
        }
        const same = open.size === on.size && [...open].every(([id, is]) => on.has(id) && !isClosed(on.get(id)) === is);
        const rest = Object.fromEntries(Object.entries(partWithout({ ...view, layout: null }, { ...step.before, layout: null }, { ...step.after, layout: null }) || {}).filter(([k]) => k !== 'layout'));
        const panelConfigs = Object.fromEntries(Object.entries(configs).map(([id, config]) => [id, open.get(id) ? Object.fromEntries(Object.entries(config).filter(([k]) => k !== '_closed')) : { ...config, _closed: true }]));
        view = { ...rest, layout: { ...view.layout, panelConfigs, ...(same ? {} : { hierarchy: [...open].filter(([, is]) => is).map(([id]) => ({ type: 'tile', id })) }) } };
    }
    return { view, clashes, added };
}
