/**
 * What the names and colours given by hand in two views differ in: groups, the levels of a factor, sets, columns of one group. A name says
 * what a thing of the dataset is, so one that is given, changed, taken away or left standing on other cells makes a true picture say something
 * false; a colour does so where another group of the same grouping has it or had it. A view an agent wrote never does either without a press
 * (agents/proposal-apply.js), and the card says each in words (utils/view-diff.js).
 *
 * Which settings hold a name is asked of the one walk over them (names-of-dataset.js `takeNames`). Pure, so Node tests cover it.
 */
import { eachFactor, sourceId, takeNames } from './names-of-dataset.js';
import { generatedNames } from './names-of-columns.js';
import { asHex } from './grouping-colours.js';
import { getColumnKey } from './column-key.js';
import { parseLevelId } from './level-id.js';
import { oneLine, quotedLine } from './one-line.js';
import { canon, valueText } from './value-diff.js';
import { referencesWithin } from './panel-references.js';
import { TOLD_TOGETHER } from './panel-summary.js';
import { setText } from './set-plot-model.js';

/** The length of a name in a line (chosen). */
const LONGEST = 60;
/** Two colours no channel of which differs by more are one colour to a reader (chosen; 0 to 255). */
const ALIKE = 24;

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const text = (value) => JSON.stringify(value === undefined ? null : value);
const quoted = (name) => quotedLine(name, LONGEST);

/** What a name or a colour is of, as one text: a group by its key, a level by its factor, a set by its condition. */
export const givenThing = {
    source: sourceId,
    group: (key) => `group ${text(key)}`,
    level: (of, nth, id) => `level ${text([of, nth, id])}`,
};

/** What the user knows a level by. */
function levelText(id) {
    const level = parseLevelId(id);
    if (level && level.kind === 'category') return level.text;
    if (level && level.kind === 'bin') return `bin ${level.index + 1}`;
    if (level && level.kind === 'group') return keyText(level.key);
    return String(id).replace(/^@/, '');
}
const keyText = (key) => key.map(levelText).join(' | ');
/** A category is its own text, whatever else the factor does; a bin, "other" and the like are what the factor makes of them. */
const isPlain = (id) => String(id).startsWith('c:');

const MAKES_LEVELS = ['levels', 'unticked', 'ticked', 'rest', 'binning'];
const MAKES_GROUPS = ['small', 'detect_above', 'clip'];
const MAKES_SCORES = ['genes', 'down', 'directions', 'down_weight', 'method', 'input', 'clip', 'seed', 'bins', 'controls', 'detect_above'];
const pick = (from, keys) => keys.map((k) => from[k] ?? null);
const madeOf = (factor) => [sourceId(factor), ...pick(factor, MAKES_LEVELS)];
/** What the groups or the score of a panel are computed from; null for a panel that has neither. */
const makes = (config) => (Array.isArray(config.partitionings) ? [config.partitionings.filter(isObject).map(madeOf), pick(config, MAKES_GROUPS)]
    : Array.isArray(config.genes) ? pick(config, MAKES_SCORES) : isTable(config) ? rowsOf(config) : null);
const isTable = (config) => Array.isArray(config.columns) || isObject(config.searchBuilderConfig);
/** A panel others read: the title of one stands in them as a name. */
const READ = ['cell-grouping', 'cell-table', 'gene-table', 'gene-signature'];
const isRead = ({ type }) => READ.includes(type);

const SEARCHES = ['searchRegex', 'searchSmart', 'searchCaseInsensitive'];
/**
 * What decides which rows a table shows, by what it means: its conditions, each with what the column it reads is computed by, and its search, which reads every
 * column. A table writes its filter back in a form of its own. Null: it shows them all (a table it follows is above it).
 */
function rowsOf(config) {
    const bare = (takeNames(config).rest.columns || []).filter(isObject), read = [];
    const byKey = new Map(bare.map((c) => [getColumnKey(c), c])), titled = new Map([...bare.map((c) => [c.column || c.key, getColumnKey(c)]), ...[...generatedNames(bare)].map(([key, name]) => [name, key]),
        ...config.columns?.filter((c) => isObject(c) && (c.name || c.label)).map((c) => [c.name || c.label, getColumnKey(c)]) ?? []]);
    const column = (c) => { const key = byKey.has(c.origData) ? c.origData : titled.get(c.data); if (key) read.push(byKey.get(key)); return key ? [key, byKey.get(key)] : c.data; };
    const said = (f) => [f.criteria.filter(isObject).length > 1 ? f.logic || 'AND' : '', f.criteria.filter(isObject).map((c) => (Array.isArray(c.criteria) ? said(c)
        : [column(c), c.condition, [c.value ?? [c.value1, c.value2]].flat().filter((v) => v !== undefined && v !== '').map(String)]))];
    const filter = isObject(config.searchBuilderConfig) && Array.isArray(config.searchBuilderConfig.criteria) && config.searchBuilderConfig.criteria.some(isObject) ? said(config.searchBuilderConfig) : null;
    const search = config.searchText ? [config.searchText, pick(config, SEARCHES), bare] : null;
    if (search) read.push(...bare);
    if (!filter && !search) return null;
    return canon([filter, search, read.some((c) => !['obs', 'obsm', 'var'].includes(c.type)) ? config.methods : null]);
}

/** A long text as a number, the same for the same text. */
const shortener = (seen = new Map()) => (long) => { if (!seen.has(long)) seen.set(long, seen.size); return seen.get(long); };
/** What is left of a list as things are taken out of it: `take(n, key)` takes the first with that `keys[n]`. In one step, as a list can hold thousands. */
function leftOf(list, ...keys) {
    const left = new Set(list), places = keys.map(() => new Map());
    for (const one of [...list].reverse()) keys.forEach((key, n) => { const k = key(one); if (!places[n].has(k)) places[n].set(k, []); places[n].get(k).push(one); });
    const take = (n, key) => {
        const at = places[n].get(key) || [];
        while (at.length && !left.has(at[at.length - 1])) at.pop();
        left.delete(at[at.length - 1]);
        return at.pop();
    };
    return { left, take };
}

/**
 * Every name and colour given in one panel: `[{thing, made, what, name?, colour?, own}]`. `thing`: which group, level, set or column; `made`: what it is
 * computed from; `what`: the text it has by itself; `own`: whether that text is sure to be its own, so that a name that repeats it says nothing.
 * @param {{all: Array, read: Array}} [above] - what the panels below it compute; `read`: without the table whose rows it only follows
 */
function givenIn(config, { all = '', read = '' } = {}, short = shortener()) {
    const out = [], made = new Map([[all, new Map()], [read, new Map()]]);
    // many names can hang on one long list: its text is made once
    const madeText = (of, from) => { if (!made.get(from).has(of)) made.get(from).set(of, short(text([of, from]))); return made.get(from).get(of); };
    // a category, a set and a column are what they are whichever cells the panel shows: the table it only follows does not make them
    const add = (thing, of, what, own, { name, colour }) => out.push({ thing, made: madeText(of, own || /^(set|column) /.test(thing) ? read : all), what, own, name, colour });
    if (Array.isArray(config.partitionings)) {
        const sources = config.partitionings.filter(isObject).map(sourceId), groups = makes(config);
        for (const o of Array.isArray(config.groupOverrides) ? config.groupOverrides.filter(isObject) : []) {
            const key = Array.isArray(o.key) ? o.key : null;
            const plain = !!key && key.every(isPlain);
            add(givenThing.group(key || o.name), plain ? sources : groups, key ? keyText(key) : o.name, plain, { name: o.label, colour: o.color });
        }
    }
    const seen = new Map();
    eachFactor(config, (factor) => {
        const of = sourceId(factor), nth = seen.get(of) || 0;
        seen.set(of, nth + 1);
        const levels = madeOf(factor);
        const labels = isObject(factor.labels) ? factor.labels : {}, colours = (isObject(factor.colors) && factor.colors.overrides) || {};
        for (const id of new Set([...Object.keys(labels), ...Object.keys(colours)])) {
            add(givenThing.level(of, nth, id), isPlain(id) ? null : levels, levelText(id), isPlain(id), { name: labels[id], colour: colours[id] });
        }
        return factor;
    });
    for (const set of Array.isArray(config.sets) ? config.sets.filter(isObject) : []) {
        const { name, color, ...bare } = set;
        let what = 'a set';
        try { what = setText(bare); } catch { /* one that cannot be read has no text of its own */ }
        const { levels, group, op, value } = bare.member || {};
        add(`set ${text([sourceId(bare), levels, group, op, value])}`, null, what, false, { name, colour: color });
    }
    if (Array.isArray(config.columns)) {
        const own = generatedNames(takeNames(config).rest.columns);
        const taken = takeNames(config).names;
        for (const { of, name, line, text: formula } of (taken && taken.columns) || []) add(`column ${of}`, null, own.get(of) || 'a column', false, { name: name || line || formula });
    }
    return out;
}

/** The things of one panel that can hold a name, given one or not: a set or a column that is gone took its name with it. */
function thingsOf(config) {
    const sets = givenIn({ sets: config.sets }).map((e) => e.thing);
    return new Set([...sets, ...(Array.isArray(config.columns) ? config.columns.filter(isObject).map((c) => `column ${getColumnKey(c)}`) : [])]);
}
const canGo = (thing) => thing.startsWith('set ') || thing.startsWith('column ');

/** `id` -> what the panels it reads, at any depth, compute, `{all, read}`: other groups, scores or rows above are other groups below. */
function aboveOf(panels) {
    const readsIn = (list) => {
        const { usedBy } = referencesWithin(list);
        return new Map(list.map((p) => [p.id, list.filter((q) => usedBy.get(q.id).includes(p.id)).map((q) => q.id)]));
    };
    const reads = readsIn(panels), direct = readsIn(panels.map((p) => ({ ...p, config: { ...p.config, tableFilter: undefined } })));
    const byId = new Map(panels.map((p) => [p.id, p]));
    const from = (id, first) => {
        const found = new Set();
        const walk = (ids) => { for (const up of ids || []) if (up !== id && !found.has(up)) { found.add(up); walk(reads.get(up)); } };
        walk(first.get(id));
        return [...found].sort().map((up) => [up, makes(byId.get(up).config)]).filter(([, made]) => made);
    };
    return (id) => ({ all: from(id, reads), read: from(id, direct) });
}

const channels = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const isHex = (c) => /^#[0-9a-f]{6}$/i.test(c);
/** Whether two colours look the same; one that cannot be read may be any. */
function alike(a, b) {
    const [x, y] = [asHex(a), asHex(b)];
    if (!isHex(x) || !isHex(y)) return true;
    const other = channels(y);
    return channels(x).every((c, i) => Math.abs(c - other[i]) <= ALIKE);
}

/** `(kind, thing, colour)` -> whether another thing of the kind looks like that. Colours are kept by cells of `ALIKE`, so that only near ones are compared. */
function nearColours(entries) {
    const cells = new Map(), kinds = new Map();
    const cellOf = (hex) => channels(hex).map((c) => Math.floor(c / (ALIKE + 1)));
    // of several things with one colour two are enough: one of them is another thing
    const put = (map, key, colour, thing) => {
        if (!map.has(key)) map.set(key, new Map());
        const of = map.get(key), things = of.get(colour) || [];
        if (things.length < 2 && !things.includes(thing)) of.set(colour, [...things, thing]);
    };
    for (const [kind, thing, colour] of entries) {
        const hex = asHex(colour);
        put(kinds, kind, 'any', thing);
        put(cells, `${kind} ${isHex(hex) ? cellOf(hex) : 'unread'}`, colour, thing);
    }
    const others = (of, thing, is = () => true) => !!of && [...of].some(([colour, things]) => things.some((t) => t !== thing) && is(colour));
    return (kind, thing, colour) => {
        const hex = asHex(colour);
        if (!isHex(hex)) return others(kinds.get(kind), thing);
        const [r, g, b] = cellOf(hex), near = [-1, 0, 1];
        return others(cells.get(`${kind} unread`), thing)
            || near.some((x) => near.some((y) => near.some((z) => others(cells.get(`${kind} ${[r + x, g + y, b + z]}`), thing, (c) => alike(c, colour)))));
    };
}

const HUES = [[15, 'red'], [45, 'orange'], [70, 'yellow'], [165, 'green'], [195, 'cyan'], [255, 'blue'], [290, 'purple'], [345, 'pink'], [361, 'red']];
/** A colour in a word a person uses, and its code: `blue #1f77b4`. */
function colourText(css) {
    const hex = asHex(css);
    if (!isHex(hex)) return quoted(css);
    const [r, g, b] = channels(hex), top = Math.max(r, g, b), low = Math.min(r, g, b), span = top - low;
    if (span < 25) return `${top < 50 ? 'black' : low > 230 ? 'white' : 'grey'} ${hex}`;
    const sixth = top === r ? ((g - b) / span + 6) % 6 : top === g ? (b - r) / span + 2 : (r - g) / span + 4;
    return `${HUES.find(([end]) => sixth * 60 < end)[1]} ${hex}`;
}

/** What differs in the names of one panel, as sentences; the first `traded` of them are of groups that are called what another one is. */
function nameLines(old, now, things) {
    const at = (e) => `${e.thing} ${e.made}`;
    const says = (e) => typeof e.name === 'string' && e.name !== '' && !(e.own && e.name === e.what);
    const was = new Map(old.filter(says).map((e) => [at(e), e]));
    const will = new Map(now.filter(says).map((e) => [at(e), e]));
    const gone = leftOf([...was].filter(([k]) => !will.has(k)).map(([, e]) => e), (e) => e.name, (e) => e.thing);
    const out = [], first = [];
    // a group called what another one is comes first: a list that is cut short must not leave it out
    const own = new Set([...will.values()].map((e) => e.what)), traded = (e) => e.name !== e.what && own.has(e.name);
    for (const [k, e] of will) {
        const before = was.get(k);
        if (before && before.name === e.name) continue;
        const from = before ? null : gone.take(0, e.name);
        if (from) {
            out.push(`${quoted(e.name)} is made of other cells here${from.what === e.what ? '' : `: ${quoted(e.what)}, before ${quoted(from.what)}`}`);
        } else (traded(e) ? first : out).push(`${quoted(e.what)} ${oneLine(e.name) ? `is called ${quoted(e.name)}` : 'is shown without a name'} here${before ? `, before ${quoted(before.name)}` : ''}`);
        if (!before) gone.take(1, e.thing);
    }
    for (const e of gone.left) if (!canGo(e.thing) || things.has(e.thing)) out.push(`${quoted(e.what)} is no longer called ${quoted(e.name)}`);
    return { lines: [...first, ...out], traded: first.length };
}

/**
 * What differs in the colours of one panel, and whether one asks: another group of the same grouping has the colour, or had it, or nobody knows
 * (`shown`: the colours on screen of the panel's groups, by thing; null where the page has not drawn them).
 */
function colourLines(old, now, shown) {
    const was = new Map(old.filter((e) => e.colour).map((e) => [e.thing, e]));
    const will = new Map(now.filter((e) => e.colour).map((e) => [e.thing, e]));
    const kind = (thing) => thing.slice(0, thing.indexOf(' ')) + (thing.startsWith('level ') ? text(JSON.parse(thing.slice(6)).slice(0, 2)) : '');
    const lines = [], seen = nearColours([...was, ...will, ...(shown || [])].map(([thing, x]) => [kind(thing), thing, typeof x === 'string' ? x : x.colour]));
    let asks = false;
    for (const [thing, e] of new Map([...was, ...will])) {
        const [before, after] = [was.get(thing), will.get(thing)].map((x) => (x ? x.colour : null));
        if (before === after) continue;
        const held = before || (shown && shown.get(thing)) || null;
        const name = e.name || e.what;
        lines.push(`${quoted(name)}: ${after ? colourText(after) : 'its own color again'}${held ? `, was ${colourText(held)}` : ''}`);
        if (thing.startsWith('set ')) continue;               // the colour of a set marks its place in the plot, not what it holds
        asks = asks || !shown || !after || seen(kind(thing), thing, after);
    }
    return { lines, asks };
}

/** What chooses the colours of all groups of a panel at once: `Map thing -> [its words, its value]`. */
function palettesOf(config) {
    const out = new Map(), nth = new Map();
    const palette = (colors = {}) => { const [name, start] = TOLD_TOGETHER.colors.palette.map((k) => colors[k]); return `${name ? quoted(name) : 'its own'}${start ? ` from color ${Number(start) + 1}` : ''}`; };
    eachFactor(config, (factor) => {
        const of = sourceId(factor), n = nth.get(of) || 0;
        nth.set(of, n + 1);
        out.set(givenThing.level(of, n, ''), [`Palette of ${quoted(factor.source.column || factor.source.key)}`, palette(factor.colors || {})]);
        return factor;
    });
    if (Array.isArray(config.partitionings)) {
        const { by, ...colors } = config.colors || {};
        out.set('groups', ['Palette of the groups', palette(colors)]);
        out.set('by', ['Groups colored by', Number.isInteger(by) ? `factor ${by + 1}` : 'their place']);
    } else if (isObject(config.x)) out.set('levels', ['Palette of the levels', palette(isObject(config.color) ? config.color : {})]);
    if ('categoryPalette' in config) out.set('categories', ['Palette of the categories', palette({ palette: config.categoryPalette })]);
    return out;
}

/** The palettes that differ: with another one, or the same from another colour on, a group has the colour another group had. */
function paletteLines(old, now) {
    const [was, will] = [palettesOf(old), palettesOf(now)];
    return [...will].filter(([thing, [, value]]) => was.has(thing) && was.get(thing)[1] !== value).map(([thing, [words, value]]) => `${words}: ${was.get(thing)[1]} → ${value}`);
}

/** A title a panel is made with: it says nothing of what is in it. */
const madeTitle = ({ id, config }) => !config.title || config.title === id || /^(?:(?:Gene|Cell) )?(?:Signature|Grouping|Table)(?: \d+)?$/i.test(config.title);
/** A title as a reader sees it: wide and small forms, case, spaces and invisible signs are one. */
const asRead = (title) => String(title).normalize('NFKC').toLowerCase().replace(/[\s\p{C}\p{Default_Ignorable_Code_Point}]/gu, '');

const listed = (sign, genes) => (genes.length ? [`${sign} ${genes.map(quoted).join(', ')}`] : []);
const moved = (was, will) => { const [old, now] = [new Set(was), new Set(will)]; return [...listed('+', will.filter((g) => !old.has(g))), ...listed('-', was.filter((g) => !now.has(g)))].join(', '); };

const genesOf = (p) => (p && Array.isArray(p.config.genes) ? { genes: p.config.genes, down: p.config.down || [] } : null);
const otherGenes = (was, will) => {
    const [up, down] = [moved(was.genes, will.genes), moved(was.down, will.down)];
    return [up, down && `down ${down}`].filter(Boolean).join('; ') || (was.table !== will.table ? 'those of another table' : was.rows !== will.rows ? 'those its table shows now' : '');
};

/** `name` (in quotes): its title became `title`, unless it is the `same`, and its genes `other` ones. */
function titledSentence(name, same, title, other) {
    if (same) return `${name} has other genes here: ${other}`;
    return `${name} ${title ? `is called ${quoted(title)}` : 'has no title of its own'} here${other ? `, and has other genes: ${other}` : ''}`;
}

/** What the sections of a Cell-Gene Plot hold, each with the title it has of its own. */
const sectionsOf = ({ config }, byId, above, short, rows = new Map()) => (Array.isArray(config.sections) ? config.sections : []).filter(isObject).map((s) => {
    const id = isObject(s.source) ? s.source.key : s.source;
    // a section of a table's rows: the table is what it stands for
    const from = byId.get(id);
    if (from && !rows.has(id)) rows.set(id, short(text([makes(from.config), above(id).all])));
    return { title: s.title || '', shows: s.title || (from && !madeTitle(from) && from.config.title) || '', ...(genesOf(byId.get(id)) || { genes: s.gene ? [s.gene] : [], down: [], table: id, rows: from ? rows.get(id) : '' }) };
});

/**
 * The title of a signature is a name, and so is a section's: another one, and other genes under one the user gave, by the panel and never by the title, as a title
 * can read the same and be another. Of a plot with such a section every section counts, as a section has no id; the same ones in another order say nothing.
 */
function geneLines(old, now, [oldById, nowById], [aboveWas, aboveWill]) {
    const [was, will] = [genesOf(old), genesOf(now)];
    if (was && will) {
        const [own, next] = [old, now].map((p) => (madeTitle(p) ? '' : p.config.title));
        const other = own ? otherGenes(was, will) : '';
        return own !== next || other ? [titledSentence(quoted(old.config.title || old.id), own === next, now.config.title, other)] : [];
    }
    // of a grouping or a table what it holds is said by the settings; the title is what the others show
    if (isRead(old) && isRead(now)) {
        const [own, next] = [old, now].map((p) => (madeTitle(p) ? '' : p.config.title));
        return own === next ? [] : [titledSentence(quoted(old.config.title || old.id), false, now.config.title, '')];
    }
    const short = shortener(), [had, has] = [sectionsOf(old, oldById, aboveWas, short), sectionsOf(now, nowById, aboveWill, short)];
    const titled = [...had, ...has].some((s) => s.title);
    // the same genes in any order, the same table and the same rows of it; sections of one signature share its list
    const lists = new Map(), listOf = (genes) => { if (!lists.has(genes)) lists.set(genes, short(text([...new Set(genes)].map(text).sort()))); return lists.get(genes); };
    const same = leftOf(had, (s) => text([s.title, listOf(s.genes), listOf(s.down), s.table, s.rows]));
    const come = has.filter((s) => !same.take(0, text([s.title, listOf(s.genes), listOf(s.down), s.table, s.rows])));
    const gone = leftOf([...same.left], (s) => s.title, () => '');
    // a section without a title shows its signature's: what goes from under that one counts too
    if (!titled && ![...gone.left].some((s) => s.shows)) return [];
    const name = (s) => (s.shows ? quoted(s.shows) : 'A section without a title');
    return [...come.map((s) => {
        const from = gone.take(0, s.title) || gone.take(1, '');
        if (!from) return `A section${s.title ? ` ${quoted(s.title)}` : ''} is added here${s.genes.length ? `: ${moved([], s.genes)}` : ''}`;
        return titledSentence(name(from), from.title === s.title, s.title, otherGenes(from, s));
    }), ...[...gone.left].map((s) => `The section${s.title ? ` ${quoted(s.title)}` : ' without a title'} is not here`)];
}

const FEW = 3;                  // genes named in a line about something else (chosen)
/** What a panel that others read holds, in a few words of AnnZarro's with every name in quotes; null for any other panel. */
export function holdsText({ config }) {
    if (Array.isArray(config.genes)) {
        const { genes } = config, more = genes.length - FEW;
        return genes.length ? `${genes.slice(0, FEW).map(quoted).join(', ')}${more > 0 ? ` and ${more} more` : ''}` : 'no gene';
    }
    if (Array.isArray(config.partitionings)) return `the groups of ${config.partitionings.filter(isObject).map((f) => quoted(f.source ? f.source.column || f.source.key : '')).join(', ') || 'nothing'}`;
    if (!isTable(config)) return null;
    const { searchBuilderConfig: f, searchText } = config, conditions = isObject(f) && Array.isArray(f.criteria) ? f.criteria.filter(isObject) : [];
    const parts = [...(conditions.length ? [`where ${conditions.map((c) => quoted(valueText(c))).join(f.logic === 'OR' ? ' or ' : ' and ')}`] : []), ...(searchText ? [`with ${quoted(searchText)}`] : [])];
    return parts.length ? `the rows ${parts.join(', ')}` : 'every row';
}

/** Of a panel that comes: that one whose title reads the same is there already, and what this one holds in its place. */
function twinLines(p, there) {
    if (!isRead(p) || madeTitle(p)) return [];
    const twin = there.find((q) => q.id !== p.id && isRead(q) && !madeTitle(q) && asRead(q.config.title) === asRead(p.config.title));
    if (!twin) return [];
    const [was, will] = [genesOf(twin), genesOf(p)], other = was && will ? otherGenes(was, will) : '';
    return [`${quoted(twin.config.title)} is there already; this is another one${other ? `, with other genes: ${other}` : was && will ? ', with the same genes' : `, with ${holdsText(p)}`}`];
}

/**
 * The panels whose names or colours given by hand differ between two lists of panels: `Map id -> {names: string[], colours: string[], asks}`.
 * @param {Array<{id: string, type: string, config: Object}>} before
 * @param {Array<{id: string, type: string, config: Object}>} after - with the panels that stay closed: a name of theirs can come to stand on other cells
 * @param {{there?: Array, read?: (panel: Object) => Object, shown?: (panel: Object) => ?Map<string, string>}} [env] - `there`: the panels on screen, where `before` is not them (a set to add);
 *   - `read`: a panel's settings as it opens; `shown`: of a panel as it is, see `colourLines`
 */
export function givenChanges(before, after, { there = before, read = (p) => p.config, shown = null } = {}) {
    const settle = (list) => list.map((p) => ({ ...p, config: isObject(p.config) ? { ...read(p), title: p.config.title } : {} }));
    const [was, will] = [settle(before), settle(after)];
    const [aboveWas, aboveWill] = [aboveOf(was), aboveOf(will)];
    const short = shortener(), old = new Map(was.map((p) => [p.id, givenIn(p.config, aboveWas(p.id), short)]));
    const byId = new Map(was.map((p) => [p.id, p])), willBe = new Map(will.map((p) => [p.id, p])), out = new Map(), onScreen = settle(there);
    for (const p of will) {
        const now = givenIn(p.config, aboveWill(p.id), short), then = old.get(p.id) || [];
        const palettes = old.has(p.id) ? paletteLines(byId.get(p.id).config, p.config) : [];
        const genes = old.has(p.id) ? geneLines(byId.get(p.id), p, [byId, willBe], [aboveWas, aboveWill]) : twinLines(p, onScreen);
        if (!now.length && !then.length && !palettes.length && !genes.length) continue;
        const { lines: called, traded } = nameLines(then, now, thingsOf(p.config)), names = [...called, ...genes], colours = colourLines(then, now, shown && old.has(p.id) ? shown(byId.get(p.id)) : null);
        const lines = [...colours.lines, ...palettes];
        if (names.length || lines.length) out.set(p.id, { names, colours: lines, ...(traded ? { traded } : {}), ...(genes.length ? { titled: true } : {}), asks: names.length + palettes.length > 0 || colours.asks });
    }
    return out;
}
