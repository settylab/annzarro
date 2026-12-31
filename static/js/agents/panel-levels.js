/**
 * What the row of an allowed agent offers beyond Pause and Revoke: the one control for what it may do without asking (images and panels
 * together, held by this tab), what the user gave it for good, with the way back, and "Add this dataset". Every choice is the user's press;
 * a wider one is asked once, in AnnZarro's words. The server decides at each step (levels.py, renders.py); this says what it answered.
 */
import { h, button, framed, keyOf, quoted } from './dom.js';
import { oneLine } from './connect-prompt.js';
import { askInCard } from '../ui/card-dialog.js';
import { isOfOpen } from './open-dataset.js';
import { enums, wordsFor } from './contract.js';
import { named } from './enum-names.js';
import { datasetWords } from './dataset-name.js';
import { FOLLOW, IMAGES_SHOW } from './images-select.js';
import { alwaysLines, atAGlance, but, imagesOf, listed, reachOf, standing, whose } from './images-reach.js';

const LEVEL = named(enums.levels);
// the levels that need a word of their own: every one above the lowest, which is what "nothing" means
const ABOVE_ASK = enums.levels.filter((level) => level !== LEVEL.ask);

// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const RANK = Object.freeze(Object.fromEntries(enums.levels.map((level, i) => [level, i])));
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const CHOICES = wordsFor(enums.levels, { ask: 'nothing', add: 'add panels', change: 'change my view' });
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const ELSEWHERE = wordsFor(ABOVE_ASK, { add: 'panels are added there, not here', change: 'your view is changed there, not here' });
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const QUESTION = wordsFor(ABOVE_ASK, { add: 'It may add panels, closed, without asking.', change: 'It may change your view at once, without asking.' });
const HEADING = 'Without asking, this agent may\u2026';
const YES = 'Allow until this tab closes';
const MORE = wordsFor(ABOVE_ASK, {
    add: 'New panels arrive in Current panels, in this tab, while you see it.',
    change: 'It changes your view in this tab alone, while you see it. The filter and search of a table are part of this.',
});

const small = (cls, ...parts) => h('div', { class: `small ${cls}` }, ...parts);
/** Whether the question before a level names images: only then does the choice let any through. And whether the level that `grant` has now does. */
const namesImages = (grant, policy) => policy.images === 'on' && !!reachOf(standing(grant, 'by_level'));
const lifted = (grant) => !!(grant.images && grant.images.lifted);
const choiceWords = (level, images) => (images && level !== LEVEL.ask ? `draw images and ${CHOICES[level]}` : CHOICES[level]);

/** The images in the question before a wider choice: by the server's own word of what a level reaches. Two lines, or one where it reaches none. */
function imagesAsked(grant, ctx) {
    const reached = standing(grant, 'by_level'), reach = reachOf(reached, ctx.names);
    if (!reach) return [h('div', { text: 'It draws no more images without asking: you chose otherwise for each dataset.' })];
    const which = h('span', {}, ...reach.words);
    if (reach.ruled) {
        const say = (count) => { which.textContent = `every dataset you can open${but(grant, reach.apart)} (${count}), and of new ones,`; };
        say('AnnZarro is counting them');
        ctx.everyFound().then(({ count, complete }) => say(`AnnZarro found ${complete ? '' : 'at least '}${count}`), () => say('AnnZarro could not count them'));
    }
    return [h('div', {}, 'It may draw images of ', which, ' without asking: of anything in them, not only what you see now.'),
        h('div', { text: 'They go to the company that runs its model and cannot be called back. They can show values of single cells, also where Values are off.' })];
}

/** The question before `level`. In front stands what would make a yes a mistake if it were not known; what only calms is under More. */
function question(grant, level, moves, ctx) {
    const images = ctx.policy.images === 'on', reached = standing(grant, 'by_level');
    const which = (images && reachOf(reached)?.which) || [];
    const on = images ? whose(reached, 'always', ctx.names) : null;
    const asks = images ? imagesOf(reached, 'ask', ctx.names) : null, off = images ? imagesOf(reached, 'off', ctx.names) : null; // enum-scan-ok: how the images of a dataset stand (off, ask, level, always), not a level
    return [h('div', { class: 'agents-may-question' },
        h('div', { class: 'fw-semibold' }, 'Let ', framed(grant.name), ' do this?'),
        ...(moves ? [h('div', { text: 'This moves it from the other tab to this one.' })] : []),
        ...(images ? imagesAsked(grant, ctx) : []),
        h('div', { text: QUESTION[level] }),
        h('div', {}, 'This ends when the tab closes or reloads, or when you take it back.', ...(on ? [' Images of ', ...on, ' go on: Always.'] : [])),
        h('details', {}, h('summary', { text: 'More' }),
            ...(which.length ? [h('div', { class: 'agents-may-which' }, 'It may draw images of ', ...listed(which, ctx.names), '.')] : []),
            h('div', {}, 'It still asks: ', ...(asks ? [...asks, ', '] : []), 'which cells are shown, names and colors in use.', ...(off ? [' Off: ', ...off, '.'] : [])),
            h('div', { text: `${MORE[level]} It ends too when you pause or revoke the agent, or lock AnnZarro.` }),
            ...(images ? [h('div', { text: `${IMAGES_SHOW} An image it has not fetched by then is not given any more.` })] : [])))];
}

/** The choices: a group of buttons, the one that holds pressed. No radio buttons: there an arrow key alone would ask for a wider right. */
function choices(grant, ctx, { here, off }) {
    const nowhere = grant.level === LEVEL.ask, stand = standing(grant);
    const always = stand.others === 'always' || Object.values(stand.datasets).includes('always');
    const label = `agents-may-${grant.id}`, box = h('div', { class: 'agents-control' });
    const items = enums.levels.filter((level) => RANK[level] <= RANK[grant.max_level]).map((level) => {
        const holds = level === grant.level;
        const item = button('', async () => {
            // the level shown is sent too: it takes back a wider one still on its way
            if (level !== LEVEL.ask && !(await askInCard(box, question(grant, level, !nowhere && !here, ctx), YES, 'primary'))) { item.focus({ preventScroll: true }); return; }
            await ctx.chooseLevel(grant, level, level !== LEVEL.ask && namesImages(grant, ctx.policy));
        }, { focusKey: `level-${level}-${grant.id}`, attrs: { 'aria-pressed': String(holds), ...(level === LEVEL.ask ? { 'data-stops': '' } : {}) } });
        item.append(level === LEVEL.ask && always ? 'nothing else' : choiceWords(level, holds ? lifted(grant) : namesImages(grant, ctx.policy)), ...(holds ? [h('span', { class: 'agents-may-now', text: nowhere || here ? ' \u00b7 now' : ' \u00b7 in another tab' })] : []));
        item.dataset.level = level;
        item.disabled = off;
        return item;
    });
    box.append(h('div', { class: 'small fw-semibold mt-1', text: HEADING, attrs: { id: label } }),
        h('div', { class: 'agents-level', attrs: { role: 'group', 'aria-labelledby': label }, data: { level: here ? grant.level : LEVEL.ask } }, ...items));
    return box;
}

/** A level that another tab holds, and the way to end it. */
const elsewhere = (grant, ctx, here) => (grant.level === LEVEL.ask || here ? []
    : [small('fw-semibold agents-level-elsewhere', `Set in another tab: ${ELSEWHERE[grant.level]}. `, button('Stop', () => ctx.chooseLevel(grant, LEVEL.ask), { focusKey: `stop-${grant.id}`, attrs: { 'data-stops': '' } }))]);

/** What the user gave for good, each with its way back. */
function forGood(grant, ctx) {
    const lines = alwaysLines(standing(grant), (dataset) => {
        const about = dataset === null ? 'every dataset it can read, also ones added later' : datasetWords(dataset, ctx.names);
        return h('div', { class: 'agents-always-line' }, 'images of ', ...(dataset === null ? [about] : listed([dataset], ctx.names)), ', also after this tab is closed. ',
            button('Take back', () => ctx.act(grant.id, (api) => (dataset === null ? api.everyImages(grant.id, FOLLOW, grant.version) : api.scope(grant.id, { dataset, images: FOLLOW, version: grant.version }))),
                { focusKey: `take-back-${grant.id}-${dataset === null ? ':every' : keyOf(dataset)}`, attrs: { 'data-stops': '', 'aria-label': `Take back: images of ${about} always, for ${quoted(grant.name)}` } }));
    });
    return lines.length && lifted(grant) ? [...lines, h('div', { class: 'text-muted agents-take-back-note', text: 'After \u201cTake back\u201d they may still be drawn, by the choice above.' })] : lines;
}

/** @returns {HTMLElement[]} the one choice and what holds by it, the first lines of an allowed agent's row; `row` holds the settings they lead to */
export function levelLines(grant, ctx, row) {
    const here = grant.level !== LEVEL.ask && grant.level_page === ctx.pageId;
    const control = grant.page === undefined || grant.page === 'here' ? choices(grant, ctx, { here, off: !!(grant.paused || ctx.allPaused) })
        : small('text-muted agents-may-elsewhere', grant.page === 'open' ? 'This agent works in another tab. Choose there what it may do without asking.' : 'No open page of AnnZarro is this agent\u2019s. Give it one, then choose what it may do without asking.');
    return [control, ...elsewhere(grant, ctx, here), ...atAGlance(grant, ctx, row, forGood(grant, ctx))];
}

/** "Add this dataset", where the open one is not the agent's. */
export function addLine(grant, ctx, card) {
    const open = ctx.openPath;
    if (!open || isOfOpen(grant, open)) return [];
    return [h('div', {}, button('Add this dataset', async () => {
        const yes = await askInCard(card, ['Let ', framed(grant.name), ` work with ${oneLine(open, 80)} too? It will see the structure of this dataset, with the names of its groups, which can be sample or patient ids.${imagesOfNew(grant, ctx)}`], 'Add it');
        if (yes) await ctx.addDataset(grant, open);
    }, { focusKey: `add-dataset-${grant.id}` }))];
}

/** What holds for the images of a dataset the agent gets now, as the end of a question. */
export const imagesOfNew = (grant, { policy }) => imagesBy(standing(grant).added, policy);

/** How images stand at `word` of the server (`grant.images`), as a sentence. */
export function imagesBy(word, policy) {
    if (policy.images === 'off') return '';
    if (word === 'level') return ' Images are drawn without asking while the tab that allows it is open.';
    return word === 'always' ? ' Images are always drawn without asking.' : word === 'off' ? ' Images are off.' : ' Images ask each time.';
}

/** `grant` as the server says it stands once its images are as above: for the one `dataset`, or for all under the rule (null). */
function followed(grant, dataset) {
    const reached = standing(grant, 'by_level');
    const then = dataset === null ? standing(grant, 'follow') : { ...reached, datasets: { ...reached.datasets, ...changes(grant, 'follow_one', dataset) } };
    return { ...grant, images: { ...grant.images, by_level: then } };
}

const LEAVES = 'of anything in them, not only what you see now. They go to the company that runs its model and cannot be called back. They can show values of single cells, also where Values are off.';
/** What the server says a press on the menu of `dataset` alone changes (`key`: follow_one, always_one). */
const changes = (grant, key, dataset) => ((grant.images && grant.images[key]) || {})[dataset] || {};

const drawn = (word) => word === 'level' || word === 'always';
/** What "As above" lets through that asks or is off now, by the server's word (grants.follow_widens): its names, and whether all others. None: it only takes away. */
export function gainsBy(grant, dataset) {   // export-unused-ok: the Node test (agents-one-control.test.mjs) holds it
    const now = standing(grant), then = dataset === null ? standing(grant, 'follow') : { datasets: changes(grant, 'follow_one', dataset), others: null };
    return { names: Object.keys(then.datasets).filter((name) => drawn(then.datasets[name]) && !drawn(now.datasets[name])), others: drawn(then.others) && !drawn(now.others) };
}

/** The question before Always for the images of `dataset`, or of all under the rule (null). */
function alwaysQuestion(grant, ctx, dataset) {
    const end = ` always drawn without asking, also after this tab is closed, until you take it back: ${LEAVES}`;
    if (dataset !== null && changes(grant, 'always_one', dataset)[dataset] !== 'always') {
        return ['Images of ', ...listed([dataset], ctx.names), ' are not drawn without asking by this alone: this list has the same file under another name, and the stricter choice counts. Keep the choice anyway?'];
    }
    if (dataset !== null) {
        const others = Object.entries(changes(grant, 'always_one', dataset)).filter(([name, word]) => name !== dataset && word === 'always').map(([name]) => name);
        return ['Images of ', ...listed([dataset, ...others], ctx.names), ` are then${end}`];
    }
    const now = standing(grant).datasets, then = Object.entries(standing(grant, 'always').datasets);
    const own = then.filter(([, word]) => word !== 'always').length, more = then.filter(([name, word]) => word === 'level' && now[name] !== 'level').map(([name]) => name);
    return [`Images of every dataset you can open${but(grant, own, 'gave by name')}, and of new ones, are then${end}`,
        ...(more.length ? [' Images of ', ...listed(more, ctx.names), ' are then drawn without asking too, while the choice above holds.'] : [])];
}

/**
 * What lets more images of `dataset` through (null: of all under the rule). Always asks. "As above" asks where images are then drawn: once where the
 * choice in the row draws images; where that choice is held here and draws none, by its own question anew, now with the images in it.
 * @returns {(images: string) => Promise<boolean>} false after a Cancel
 */
export function givesImages(grant, ctx, box, dataset) {
    return async (images) => {
        const send = (api) => (dataset === null ? api.everyImages(grant.id, images, grant.version) : api.scope(grant.id, { dataset, images, version: grant.version }));
        if (images !== FOLLOW) {
            if (!(await askInCard(box, alwaysQuestion(grant, ctx, dataset), 'Allow always', 'primary'))) return false;
            ctx.act(grant.id, send);
            return true;
        }
        const then = followed(grant, dataset), reach = reachOf(standing(then, 'by_level'));
        const { names, others } = gainsBy(grant, dataset), gains = names.length > 0 || others;
        if (gains && lifted(grant)) {
            const which = dataset === null ? [`every dataset you can open${but(grant, reach.apart)}, and of new ones,`] : listed(names, ctx.names);
            if (!(await askInCard(box, ['Images of ', ...which, ` are then drawn without asking too, while the choice above holds: ${LEAVES}`], 'Allow', 'primary'))) return false;
        } else if (gains && grant.level !== LEVEL.ask && grant.level_page === ctx.pageId) {
            if (!(await askInCard(box, question(then, grant.level, false, ctx), YES, 'primary'))) return false;
            ctx.followAndDraw(grant, send);
            return true;
        }
        ctx.act(grant.id, send);
        return true;
    };
}
