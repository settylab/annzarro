/**
 * What holds for an agent, below its one choice, in short lines with a label each: how far the choice reaches, what is Always, what asks, what is
 * off. How the images of each dataset stand is the server's word (`grant.images`, grants.images_told, by the lines that decide each request).
 */
import { h, button, keyOf } from './dom.js';
import { datasetElement } from './dataset-name.js';
import { enums } from './contract.js';
import { named } from './enum-names.js';
import { showSetting } from './show-setting.js';

const LEVEL = named(enums.levels);
const NAMED = 3;      // contract-value-ok: chosen, so many datasets are named in a sentence, the rest are counted

const NONE = Object.freeze({ datasets: {}, others: null });
/** How the images stand: `now`, or `by_level`, as they would under a level. */
export const standing = (grant, when = 'now') => (grant.images && grant.images[when]) || NONE;
const those = (stand, word) => Object.keys(stand.datasets).filter((dataset) => stand.datasets[dataset] === word);

/** What the settings of a dataset are called in the row; a line that leads to one finds it by this. */
export const scopeKey = (grant, dataset) => `agents-scope-${grant.id}-${keyOf(dataset)}`;

/** `parts` as one list of a sentence. */
const joined = (parts) => parts.flatMap((part, i) => [...(i ? [', '] : []), ...[].concat(part)]);

/** “a”, “b” and 2 more. */
function names(datasets, called) {
    const shown = datasets.slice(0, NAMED), more = datasets.length - shown.length;
    return [...joined(shown.map((dataset) => ['\u201c', datasetElement(dataset, called), '\u201d'])), ...(more ? [` and ${more} more`] : [])];
}

/** The datasets whose images stand at `word`, as one part of a sentence, or null. */
export function whose(stand, word, called) {
    const mine = those(stand, word), others = stand.others === word, total = Object.keys(stand.datasets).length;
    if (!mine.length && !others) return null;
    if (mine.length === total && (others || (stand.others === null && total > 1))) return [others ? 'every dataset it can read' : `all ${total} datasets`];
    return [...names(mine, called), ...(others ? [`${mine.length ? ' and ' : ''}every other dataset it can read`] : [])];
}

/** The same with what is meant: "images of “a”". */
export function imagesOf(stand, word, called) {
    const datasets = whose(stand, word, called);
    return datasets && ['images of ', ...datasets];
}

/** Every one of `datasets`: “a”, “b” and “c”. */
export const listed = (datasets, called) => datasets.flatMap((dataset, i) => [i ? (i === datasets.length - 1 ? ' and ' : ', ') : '', '\u201c', datasetElement(dataset, called), '\u201d']);

/**
 * How far a level reaches; null: to no dataset. `ruled`: every one the user can open, but `apart`. Else `words`, parts of a sentence: "all 4 datasets", up to
 * three by name, or "5 of 9 datasets", and then `which` they are.
 */
export function reachOf(stand, called = {}) {
    const mine = those(stand, 'level'), total = Object.keys(stand.datasets).length;
    if (stand.others === 'level') return { ruled: true, apart: total - mine.length - those(stand, 'always').length, words: [], which: [] };
    if (!mine.length) return null;
    if (mine.length === total) return { ruled: false, words: [total === 1 ? 'its one dataset' : `all ${total} datasets`], which: [] };
    return mine.length <= NAMED ? { ruled: false, words: listed(mine, called), which: [] } : { ruled: false, words: [`${mine.length} of ${total} datasets`], which: mine };
}

/** What every dataset does not hold: those the user set apart (or `how` else), and those they took away from the rule. */
export function but(grant, apart, how = 'set apart') {
    const out = (grant.every && grant.every.out) || 0, said = [...(apart ? [`${apart === 1 ? 'one' : apart} you ${how}`] : []), ...(out ? [`${out === 1 ? 'one' : out} you took away`] : [])];
    return said.length ? ` but ${said.join(' and ')}` : '';
}
/** "Images: … Until …", below the choice that holds. */
function reachLine(grant, ctx) {
    if (grant.level === LEVEL.ask) return [];
    const reach = grant.images && grant.images.lifted ? reachOf(standing(grant), ctx.names) : null;
    const until = `Until ${grant.level_page === ctx.pageId ? 'this' : 'the other'} tab is closed or reloaded.`;
    const images = !reach ? [] : reach.ruled ? [`Images: every dataset you can open${but(grant, reach.apart)}, and new ones. `] : ['Images: ', ...reach.words, '. '];
    const which = reach && reach.which.length ? [h('details', {}, h('summary', { text: 'Which' }), h('div', {}, ...listed(reach.which, ctx.names)))] : [];
    return [h('div', { class: 'small agents-reach' }, ...images, until, ...which)];
}

/** The limits the administrator set: `[what, setting]`. */
function limits(grant, policy) {
    return [...(policy.images === 'ask' ? [['images ask each time', 'agent.images']] : policy.images === 'off' ? [['no images', 'agent.images']] : []), // enum-scan-ok: how the images of a dataset stand (off, ask, level, always), not a level
        ...(grant.max_level === LEVEL.ask ? [['adding panels and changing your view ask', 'agent.max_level']] : grant.max_level === LEVEL.add ? [['changing your view asks', 'agent.max_level']] : []),
        ...(policy.values ? [] : [['no Values', 'agent.values']])];
}

/** A word that leads to its setting. */
const leads = (row, parts, focusKey, fold) => {
    const link = button('', () => showSetting(row, focusKey, fold), { focusKey: `to-${focusKey}` });
    link.className = 'btn btn-link btn-sm agents-to-setting';
    link.append(...parts);
    return link;
};

/**
 * @param {object} grant - its row as the server gave it
 * @param {{names: object, policy: object, pageId: string, ownsSettings: boolean}} ctx - `ownsSettings`: the user is who sets the limits, so they are named by their settings
 * @param {HTMLElement} row - what holds the settings that the lines lead to
 * @param {HTMLElement[]} always - the lines of what is Always
 */
export function atAGlance(grant, ctx, row, always = []) {
    const stand = standing(grant), { policy } = ctx, holds = grant.level !== LEVEL.ask;
    const asks = [policy.images === 'on' ? imagesOf(stand, 'ask', ctx.names) : null, // enum-scan-ok: how the images of a dataset stand (off, ask, level, always), not a level
        !holds && grant.max_level !== LEVEL.ask ? ['panels it adds'] : null,
        grant.level !== LEVEL.change && grant.max_level === LEVEL.change ? ['changes to your view'] : null, ['which cells are shown']].filter(Boolean);
    const noValues = policy.values ? Object.keys(stand.datasets).filter((dataset) => !((grant.scopes || {})[dataset] || {}).values) : [];
    const noImages = policy.images === 'off' ? [] : those(stand, 'off');
    const to = (dataset, what) => [`${scopeKey(grant, dataset)}-${what}`, scopeKey(grant, dataset)];
    const hasTick = grant.page === undefined || grant.page === 'here';      // the tick itself says it; the row of an agent of another tab has none
    const off = [grant.see_view || hasTick ? null : 'seeing your view',
        noValues.length ? leads(row, [`Values of ${noValues.length} dataset${noValues.length === 1 ? '' : 's'}`], ...to(noValues[0], 'values')) : null,
        noImages.length || stand.others === 'off' ? noImages.length ? leads(row, imagesOf(stand, 'off', ctx.names), ...to(noImages[0], 'images')) : 'images of every other dataset it can read' : null].filter(Boolean);
    const limited = limits(grant, policy);
    const line = (cls, label, ...parts) => [h('dt', { text: `${label}:` }), h('dd', { class: cls }, ...parts)];
    return [...reachLine(grant, ctx), h('dl', { class: 'small agents-glance' },
        ...(always.length ? line('agents-always', 'Always', ...always) : []),
        ...line('agents-asks', 'Asks', ...joined(asks)),
        ...(off.length ? line('agents-off', 'Off', ...joined(off)) : []),
        ...(limited.length ? line('agents-limited', 'Limited', `${ctx.ownsSettings ? 'by this AnnZarro\u2019s settings' : 'by your administrator'}: ${limited.map(([what, setting]) => (ctx.ownsSettings ? `${what} (${setting})` : what)).join(', ')}`) : []))];
}

/** The lines of what is Always, each made by `one(dataset)`, or `one(null)` for every other dataset; beyond three they are folded. */
export function alwaysLines(stand, one) {
    const lines = [...(stand.others === 'always' ? [one(null)] : []), ...those(stand, 'always').map((dataset) => one(dataset))];
    if (lines.length <= NAMED) return lines;
    return [...lines.slice(0, NAMED), h('details', {}, h('summary', { text: `and ${lines.length - NAMED} more` }), ...lines.slice(NAMED))];
}
