/**
 * What differs between two settings, told by their values: a line that only counts ("2 custom") or only names the setting ("Other settings: sections")
 * leaves the reader to guess what happened. Rows of `{path, label, old, new}`; `old` and `new` both null: the label says it all; `old` alone null: a value
 * that came, went or moved, with the word for it in the label.
 *
 * A source is told by its type, key and column, never by a label it carries: whoever wrote the settings wrote the label too. Pure, so Node tests cover it.
 */
import { parseLevelId } from './level-id.js';
import { quotedLine } from './one-line.js';
import { AUTO } from './panel-summary.js';

/** A list with at most this many values on each side is written whole; of a longer one, what came and what went (chosen). */
const WHOLE = 3;
const DEEP = 12;
/** The length of a name nobody declared in a label (chosen). A value is never cut here: whoever shows a line cuts it, and says so. */
const SHORT = 30;
/** Lists of what is out of sight. */
const HIDDEN = ['unticked', 'hiddenLevels'];
const SIDES = { l: 'left', r: 'right', t: 'top', b: 'bottom', pad: 'padding' };

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
export const isSource = (v) => isObject(v) && typeof v.type === 'string' && (typeof v.key === 'string' || v.type === 'none');
const isLeaf = (v) => v === null || typeof v !== 'object' || (Array.isArray(v) && v.every((x) => x === null || typeof x !== 'object'));
/** Which groups of a grouping are on. */
export const isShown = (v) => isObject(v) && ['except', 'only'].includes(v.mode);
/** One condition of a table's filter. */
const isCondition = (v) => typeof v.condition === 'string' && typeof (v.data ?? v.origData) === 'string';
const absent = (v) => v === undefined || v === null || v === '';
/** The limits and counts the page works out itself where they are empty, by name (the schema's own words; a test holds the two together). */
export const AUTO_IF_EMPTY = ['colorMin', 'colorMax', 'limits', 'heightLimits', 'min', 'max', 'center', 'range', 'dotMin', 'dotMax', 'tickCount'];
/** What a source remembers or is shown by; none of it is what the source is. */
const NOT_THE_SOURCE = ['label', 'labelFull', 'groupWas', 'history', 'auto'];

/** What a setting means, as one text: without what a source is only shown by, and a number as its text. */
export const canon = (v) => (Array.isArray(v) ? `[${v.map(canon).join()}]` : isObject(v)
    ? `{${Object.keys(v).sort().filter((k) => !absent(v[k]) && !NOT_THE_SOURCE.includes(k)).map((k) => `${JSON.stringify(k)}:${canon(v[k])}`).join()}}`
    : JSON.stringify(typeof v === 'number' ? String(v) : absent(v) ? null : v));
/** Whether two settings mean the same. */
export const equal = (a, b) => canon(a) === canon(b);

/** The name of a setting as words: `valueRef` is "value ref". */
export const keyWords = (key) => String(key).replace(/_/g, ' ').replace(/([a-z])([A-Z0-9])/g, '$1 $2').toLowerCase();

/** An id of a level as the user reads it; any other text as it is. */
function wordOf(value) {
    const level = parseLevelId(value);
    if (level && level.kind === 'category') return level.text;
    if (level && level.kind === 'bin') return `bin ${level.index + 1}`;
    if (level && level.kind === 'group') return level.key.map(wordOf).join(' | ');
    return value;
}

/** A source as its key and column say it. */
function sourceText(source, titleOf) {
    const { type, key = '', column } = source;
    if (type === 'none') return 'none';
    const title = titleOf && titleOf(key);
    const part = absent(column) ? '' : String(column);
    if (title) return part ? `${title}: ${valueText(part[0] === '[' ? tryKey(part) : part)}` : title;
    return part ? `${part} (${key})` : key;
}
const tryKey = (text) => { try { return JSON.parse(text); } catch { return text; } };

/** A value in words: a number, on or off, a text, a source, a short list, or the settings in an object one by one. */
export function valueText(value, titleOf, depth = 0) {
    if (absent(value)) return 'none';
    if (typeof value === 'boolean') return value ? 'on' : 'off';
    if (typeof value === 'number') return String(Number(value.toPrecision(6)));
    if (typeof value === 'string') return wordOf(value);
    if (depth > DEEP) return '…';
    if (Array.isArray(value)) return value.length ? value.map((v) => valueText(v, titleOf, depth + 1)).join(Array.isArray(value[0]) ? '; ' : ', ') : 'none';
    if (isSource(value)) return sourceText(value, titleOf);
    if (isCondition(value)) return [value.data || value.origData, value.condition, valueText(value.value, titleOf, depth + 1)].join(' ');
    const parts = Object.entries(value).filter(([k, v]) => !absent(v) && !NOT_THE_SOURCE.includes(k));
    return parts.length ? parts.map(([k, v]) => `${keyWords(k)} ${valueText(v, titleOf, depth + 1)}`).join(', ') : 'none';
}

const some = (items, titleOf) => items.map((v) => valueText(v, titleOf)).join(', ');

/** Whether the text of a value is AnnZarro's own word or a number: nothing there, a switch, a number, no source. Any other text can be anybody's. */
export const isOurs = (v) => absent(v) || ['boolean', 'number'].includes(typeof v) || (isObject(v) && v.type === 'none' && isSource(v));

/** The items of `list` that `other` has not, each as often as it is there more. One pass, by the text of each: a list can hold a hundred thousand. */
function beyond(list, other) {
    const left = new Map();
    for (const text of other.map(canon)) left.set(text, (left.get(text) || 0) + 1);
    return list.filter((v) => { const text = canon(v), n = left.get(text) || 0; if (n) left.set(text, n - 1); return !n; });
}
/** `[only in a, only in b]`. */
const onlyIn = (a, b) => [beyond(a, b), beyond(b, a)];

/** What a source is; whatever else is set of it is a part. */
export const OF_A_SOURCE = ['type', 'key', 'column'];

/** What a thing in a list is, whatever else is set of it: a factor and a section by their source, a set by its condition, a column by its key, a group by its own. */
function whatItIs(v) {
    const source = isObject(v.source) ? v.source : isSource(v) ? v : null;
    if (source) return canon([OF_A_SOURCE.map((k) => source[k] ?? ''), v.member ?? null]);
    return canon(v.source ?? v.gene ?? v.key ?? (v.data ? [v.data, v.condition] : v));
}

/**
 * Which of `to` is each of `from`: `{pairs: Map index -> index, unsure}`. The same thing with the same settings first, then the same thing; what is left is one
 * that was made another in its place, as long as the others kept theirs. `unsure`: some of what is left on both sides may be one thing, and nobody knows which;
 * `guessed`: of several of one source or key, one came or went, and only their places say which.
 */
export function pairUp(from, to) {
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
    let unsure = false, guessed = false;
    const [rest, same] = [places(ofA, (i) => !pairs.has(i)), places(ofB, (j) => !taken.has(j))];
    for (const [what, mine] of rest) {
        const theirs = same.get(what) || [];
        for (const i of mine) if (ofB[i] === what && !taken.has(i)) pair(i, i);
        const [here, there] = [mine.filter((i) => !pairs.has(i)), theirs.filter((j) => !taken.has(j))];
        if (here.length && there.length && (mine.length > 1 || theirs.length > 1)) unsure = true;
        if ((here.length || there.length) && (mine.length > 1 || theirs.length > 1)) guessed = true;
        here.slice(0, there.length).forEach((i, n) => pair(i, there[n]));
    }
    const [here, there] = [a.map((_, i) => i).filter((i) => !pairs.has(i)), b.map((_, j) => j).filter((j) => !taken.has(j))];
    if ([...pairs].every(([i, j]) => i === j) && here.join() === there.join()) here.forEach((i) => pair(i, i));
    else unsure = unsure || (here.length > 0 && there.length > 0);
    return { pairs, unsure, guessed };
}

/**
 * What the user knows each thing in a list by: the name it was given, where no other has it, else its source, its key or its condition; with its kind
 * where two read the same.
 * `named`: the same list with the names given by hand, where `list` is without them.
 */
function namesOf(list, titleOf, named) {
    const given = (Array.isArray(named) && named.length === list.length && named.every(isObject) ? named : list).map((v) => v.title || v.name || (!isSource(v) && v.label) || ''), often = new Map();
    for (const name of given) often.set(name, (often.get(name) || 0) + 1);
    const texts = list.map((v, i) => {
        if (given[i] && often.get(given[i]) === 1) return String(given[i]);
        if (isSource(v)) return sourceText(v, titleOf);
        const { source, member, gene, key } = v;
        if (source ?? gene ?? key) return [source ?? gene ?? key, member].filter((part) => !absent(part)).map((part) => valueText(part, titleOf)).join(' ');
        return isCondition(v) ? `${v.data || v.origData} ${v.condition}` : valueText(v, titleOf);
    });
    const count = new Map(), typeOf = (v) => (isSource(v) ? v : v.source)?.type;
    for (const text of texts) count.set(text, (count.get(text) || 0) + 1);
    return texts.map((text, i) => (count.get(text) > 1 && typeOf(list[i]) ? `${text} (${typeOf(list[i])})` : text));
}

/**
 * @param {*} a - the value now
 * @param {*} b - the value to come
 * @param {string} label - what the setting is called
 * @param {{titleOf?: (id: string) => ?string, unset?: string, key?: string, known?: (key: string) => boolean, named?: *}} [ctx] - `key`: the setting's name; `named`: `a` with the names given by hand; `unset`: the word for a setting that is not given; `known`: whether
 *   AnnZarro has a setting of that name: any other can be anybody's text, and stands in quotes
 * @param {string[]} [path] - the keys that led here
 * @returns {Array<{path: string[], label: string, old: ?string, new: ?string, ours: ?boolean[]}>} `ours`: of the old and the new value, that its words are AnnZarro's; none when the two mean the same
 */
export function valueDiff(a, b, label, ctx = {}, path = []) {
    if (equal(a, b) || path.length > DEEP) return [];
    const { titleOf, known = () => true } = ctx;
    const isAuto = AUTO_IF_EMPTY.includes(path.at(-1) ?? ctx.key), unset = isAuto ? AUTO : ctx.unset;
    // a setting of the panel that differs from a switch which is given is its other position, whichever that is; deeper, what is not given is not known
    const given = path.length ? undefined : [a, b].find((v) => typeof v === 'boolean');
    const list = Array.isArray(a) || Array.isArray(b);
    const say = (v) => (isAuto && Array.isArray(v) ? v.map((one) => say(one)).join(', ') : !absent(v) ? valueText(v, titleOf) : unset ? unset : list ? 'none' : given === undefined ? 'default' : given ? 'off' : 'on');
    // `ours`: of each of the two, that its words are AnnZarro's: whoever writes for an agent puts everything else in quotes
    const row = (was, will, more = '', ours = [false, false]) => [{ path, label: label + more, old: was, new: will, ours }];
    const said = (was, will) => row(say(was), say(will), '', [was, will].map((v) => isOurs(v) && (isAuto || !(absent(v) && unset))));
    const inSight = (hidden, shown) => [...(hidden.length ? [{ path, label: `${label}, now hidden`, old: null, new: some(hidden, titleOf) }] : []),
        ...(shown.length ? [{ path, label: `${label}, now shown`, old: null, new: some(shown, titleOf) }] : [])];
    const words = (key) => (label === 'Margins' && SIDES[key] ? SIDES[key] : known(key) ? keyWords(key) : quotedLine(wordOf(key), SHORT));
    const into = (x, y, key) => valueDiff(x, y, key === 'source' || HIDDEN.includes(key) ? label : `${label} \u00b7 ${words(key)}`, ctx, [...path, key]);
    if (isSource(a) || isSource(b)) {
        const [was, will] = [a, b].map((v) => (isSource(v) || isObject(v) ? v : {}));
        const moved = !['type', 'key', 'column'].every((k) => equal(was[k], will[k]));
        const sides = [a, b].map((v) => (isSource(v) ? v : null)), [old, now] = sides.map(say);
        const kind = (v, text) => (isSource(v) ? `${text} (${v.type})` : text);
        const rows = !moved ? [] : old === now ? row(kind(a, old), kind(b, now)) : said(...sides);
        const rest = Object.keys({ ...was, ...will }).filter((k) => !['type', 'key', 'column', ...NOT_THE_SOURCE].includes(k));
        return [...rows, ...rest.flatMap((k) => into(was[k], will[k], k))];
    }
    if (Array.isArray(a) || Array.isArray(b)) {
        const [was, will] = [a, b].map((v) => (Array.isArray(v) ? v : []));
        const [gone, come] = onlyIn(was, will);
        if (!gone.length && !come.length) {
            const at = was.findIndex((v, i) => !equal(v, will[i]));
            return row(some(was.slice(at), titleOf), some(will.slice(at), titleOf), ' \u00b7 order');
        }
        if (HIDDEN.includes(path[path.length - 1])) return inSight(come, gone);
        // one thing that is there on both sides and differs in a part of it is told by that part
        const found = was.every(isObject) && will.every(isObject) ? pairUp(was, will) : { unsure: true };
        if (!found.unsure && !found.guessed && found.pairs.size) {
            // a number is a place in both lists; an entry that stands elsewhere now is told by what it is
            const names = namesOf(was, titleOf, path.length ? null : ctx.named), nth = (i, j) => (i === j ? `${label} ${i + 1}` : `${label}, ${quotedLine(names[i], SHORT)}`);
            const taken = new Set(found.pairs.values()), one = was.length > 1 || will.length > 1, kept = [...found.pairs].sort(([i], [j]) => i - j);
            const left = [['taken out', was.filter((_, i) => !found.pairs.has(i))], ['added', will.filter((_, j) => !taken.has(j))]].filter(([, list]) => list.length);
            return [...kept.flatMap(([i, j]) => valueDiff(isSource(was[i]) ? was[i] : { ...was[i] }, will[j], one ? nth(i, j) : label, ctx, [...path, String(i)])),
                ...(kept.some(([, j], n) => n && j < kept[n - 1][1]) ? [{ path, label: `${label} \u00b7 order`, old: kept.map(([i]) => names[i]).join(', '), new: [...kept].sort(([, i], [, j]) => i - j).map(([i]) => names[i]).join(', ') }] : []),
                ...left.map(([word, list]) => ({ path, label: `${label}, ${word}`, old: null, new: some(list, titleOf) }))];
        }
        const pairs = gone.length === come.length && gone.every((v, i) => isObject(v) && isObject(come[i]));
        if (pairs) {
            const at = new Map(was.map((v, i) => [v, i]));
            return gone.flatMap((v, i) => valueDiff(isSource(v) ? v : { ...v }, come[i], gone.length + was.length > 2 ? `${label} ${at.get(v) + 1}` : label, ctx, [...path, String(at.get(v))]));
        }
        if (was.length <= WHOLE && will.length <= WHOLE && isLeaf(was) && isLeaf(will)) return said(was.length ? was : null, will.length ? will : null);
        return [...(gone.length ? [{ path, label: `${label}, taken out`, old: null, new: some(gone, titleOf) }] : []),
            ...(come.length ? [{ path, label: `${label}, added`, old: null, new: some(come, titleOf) }] : [])];
    }
    if (isShown(a) || isShown(b)) {
        // which groups are on: those that go out of sight and those that come back, whichever way the setting lists them
        const [was, will] = [a, b].map((v) => (isShown(v) ? v : { mode: 'except', keys: [] }));
        const text = ({ mode, keys = [] }) => (mode === 'only' ? `only ${some(keys, titleOf) || 'none'}` : keys.length ? `all but ${some(keys, titleOf)}` : 'all');
        if (was.mode !== will.mode) return row(text(was), text(will));
        const [gone, come] = onlyIn(was.keys || [], will.keys || []);
        const [hidden, shown] = will.mode === 'only' ? [gone, come] : [come, gone];
        return inSight(hidden, shown);
    }
    if (isObject(a) || isObject(b)) {
        const [was, will] = [a, b].map((v) => (isObject(v) ? v : {}));
        const parts = Object.keys({ ...was, ...will }).filter((k) => !NOT_THE_SOURCE.includes(k)).flatMap((k) => into(was[k], will[k], k));
        if (parts.length && isObject(a) === isObject(b)) return parts;
        return parts.length && (absent(a) || absent(b)) ? parts : said(a, b);
    }
    // two values of one text are told as they are written
    return say(a) === say(b) ? row(JSON.stringify(a ?? null), JSON.stringify(b ?? null)) : said(a, b);
}
