/**
 * "Every dataset I can open here, now and later": the tick where an agent is allowed, and its lines in the agent's row. It is a rule with an
 * end, not a list: the server asks at each call whether the user may open the dataset. Images have one choice for all of them, which begins at
 * asking each time; Values are never given.
 */
import { h, button, clock, framed, quoted } from './dom.js';
import { askInCard } from '../ui/card-dialog.js';
import { enums, limits } from './contract.js';
import { named } from './enum-names.js';
import { THEN_READS, agentCalls, datasetElement, datasetWords } from './dataset-name.js';
import { IMAGES_SHOW, imagesSelect } from './images-select.js';
import { givesImages, imagesBy } from './panel-levels.js';
import { standing } from './images-reach.js';

const DAYS = limits.everyDatasetS / 86400;
const LABEL = 'Every dataset I can open here, now and later';
const READS = 'The agent can read the names of all of them. What it reads leaves this AnnZarro for wherever the agent runs and for the service behind it.';
const ENDS = `It ends by itself after ${DAYS} days. Values are not included.`;
const ASKS_IMAGES = ' Images ask each time until you choose otherwise in its row.';
const KEEP_ONE = 'To keep a dataset out, allow the agent first without this, then choose in its row.';
const LEVEL = named(enums.levels);
const COUNTS_THERE = 'What it may do without asking counts for these datasets too';
const ALL_USERS = 'You are an administrator: these are the datasets of all users.';

/** What the server says it would reach. */
function foundWords({ count, complete, left_out: leftOut }) {
    return `AnnZarro found ${count} dataset${count === 1 ? '' : 's'}${complete ? '.' : '; the search stopped at its limit, others are not included.'}${
        leftOut ? ' Datasets in folders whose names it cannot tell apart are not included. You can choose them by name.' : ''}`;
}

/**
 * The tick of the two dialogs that allow an agent; it is never set beforehand.
 * @param {{policy: object, checked?: boolean, look?: () => Promise<{count: number, complete: boolean, left_out: boolean}>}} p - `checked`: the user set it before
 *     they went to choose datasets; `look`: asks the server what the rule would reach
 * @returns {{nodes: Node[], on: () => boolean, onChange: (then: () => void) => void}}
 */
export function everyTick({ policy, checked = false, look }) {
    if (!policy || !policy.every_dataset) return { nodes: [], on: () => false, onChange: () => {} };
    const input = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: 'agents-allow-every', checked, 'aria-describedby': 'agents-allow-every-about' } });
    const found = h('div', { attrs: { 'aria-live': 'polite' } });
    const about = h('div', { class: 'form-text', attrs: { id: 'agents-allow-every-about' } }, `${READS} ${ENDS}${ASKS_IMAGES} ${KEEP_ONE}`,
        ...(policy.every_of_all_users ? [h('div', { class: 'fw-semibold', text: ALL_USERS })] : []), found);
    let asked = false;
    const show = async () => {
        if (!input.checked || asked || !look) return;
        asked = true;
        found.textContent = 'Looking for your datasets\u2026';
        try { found.textContent = foundWords(await look()); } catch { asked = false; found.textContent = 'AnnZarro could not say how many there are.'; }
    };
    input.addEventListener('change', show);
    show();
    return { nodes: [h('div', { class: 'form-check mt-2' }, input, h('label', { class: 'form-check-label', text: LABEL, attrs: { for: 'agents-allow-every' } })), about], on: () => !!input.checked, onChange: (then) => input.addEventListener('change', then) };
}

const TAKE = 'Take away this dataset';

/** "Take away" of one dataset, asked once. The mark says which one: a name can be another dataset's by the time it is pressed. */
export function takeAway(grant, dataset, { act, names, marks = grant.marks }, card) {
    return button(TAKE, async () => {
        const yes = await askInCard(card, ['Take ', framed(datasetWords(dataset, names)), ' away from ', framed(grant.name), '? What it read already stays with it.'], 'Take away', 'danger', true);
        if (yes) act(grant.id, (api) => api.takeAway(grant.id, marks[dataset], grant.version));
    }, { focusKey: `take-${grant.id}-${dataset}`, attrs: { 'data-stops': '', 'aria-label': `${TAKE}: ${datasetWords(dataset, names)}, from ${quoted(grant.name)}` } });
}

// a repaint of the row must not close a list the user opened
const opened = new Set();

/** One of the two lists the state only counts: it is asked for when the user opens it. */
function fold(key, title, load) {
    const body = h('div', { attrs: { 'aria-live': 'polite' } });
    const list = h('details', { class: 'agents-every-list' }, h('summary', { text: title, data: { focusKey: key } }), body);
    let asked = false;
    const show = async () => {
        if (!list.open || asked) return;
        asked = true;
        body.textContent = 'Loading\u2026';
        try { body.replaceChildren(...await load()); } catch { asked = false; body.textContent = 'AnnZarro did not answer. Close this and open it again.'; }
    };
    if (opened.has(key)) { list.setAttribute('open', ''); list.open = true; show(); }
    list.addEventListener('toggle', () => { if (list.open) opened.add(key); else opened.delete(key); show(); });
    return list;
}

const line = (...parts) => h('div', { class: 'agents-scope' }, ...parts);

/** "Keep datasets out…", and those kept out, each with its way back. */
function keptOut(grant, ctx, live) {
    const { act, everyLists, keepOut, policy } = ctx;
    const n = grant.every ? grant.every.out : 0;
    const back = live ? 'Let the agent read it' : 'No longer keep out';      // while the rule holds, the agent has it at once
    return [button('Keep datasets out\u2026', () => keepOut(grant), { focusKey: `every-out-${grant.id}` }),
        ...(n ? [fold(`every-kept-${grant.id}`, `Kept out: ${n} dataset${n === 1 ? '' : 's'}`, async () => {
            const { out, dataset_names: names, marks } = await everyLists(grant);
            const then = live ? [h('div', { class: 'form-text', text: `The agent can read it at once.${imagesBy(standing(grant).others, policy)}` })] : [];
            return [...then, ...out.map((d) => line(datasetElement(d, names), ' ', button(back, () => act(grant.id, (api) => api.letBack(grant.id, [marks[d]], grant.version)),
                { focusKey: `back-${grant.id}-${d}`, attrs: { 'aria-label': `${back}: ${datasetWords(d, names)}` } })))];
        })] : [])];
}

/** Images of all that the agent has under the rule. */
function imagesOfAll(grant, ctx) {
    const { act, policy } = ctx;
    if (policy.images === 'off') return [];
    const id = `agents-every-${grant.id}-images`, box = h('div', { class: 'agents-scope' });
    box.append(h('label', { class: 'me-2', text: 'Images of all of them:', attrs: { for: id } }), ' ',
        imagesSelect({ id, label: `Images of every dataset ${quoted(grant.name)} can read this way`, chosen: grant.every.images, apart: !!grant.every.apart, policy, gives: givesImages(grant, ctx, box, null),
            set: (images) => act(grant.id, (api) => api.everyImages(grant.id, images, grant.version)) }),
        h('div', { class: 'form-text', text: `${IMAGES_SHOW} Also datasets that are added later. One you gave by name keeps its own choice. Without one, it asks after Ask or Off here, and after Always or As above it follows the choice above.` }));
    return [box];
}

/** @returns {HTMLElement[]} what the row of an allowed agent says of the rule */
export function everyLines(grant, ctx, card) {
    const { act, policy, names } = ctx;
    const rule = grant.every;
    const offered = !!policy.every_dataset && !!grant.way;      // an agent that came by a one-time code cannot have it
    if (!rule && !offered) return [];
    const set = (on) => act(grant.id, (api) => api.everyDataset(grant.id, on, grant.version));
    const ask = async () => {
        const word = standing(grant).ruled, drawn = word === 'level' || word === 'always';
        if (await askInCard(card, ['Let ', framed(grant.name), ` read every dataset you can open here, now and later? ${THEN_READS} ${READS} ${ENDS}${drawn || policy.images === 'off' ? '' : ASKS_IMAGES}${grant.level && grant.level !== LEVEL.ask ? ` ${COUNTS_THERE}${drawn ? ': their images are drawn without asking' : ', while one is open'}.` : ''}${policy.every_of_all_users ? ` ${ALL_USERS}` : ''}`], 'Let it')) set(true);
    };
    const live = !!(rule && rule.until);
    const over = !!(rule && rule.begun && !live);
    const press = (text, run, key, attrs) => button(text, run, { focusKey: `every-${key}-${grant.id}`, attrs });
    const used = (d, its, marks = grant.marks) => {
        const called = agentCalls(grant, d);
        return line('Used: ', datasetElement(d, its), ' ', ...(called ? [h('span', { class: 'text-muted agents-calls', text: `The agent calls it ${called}. ` })] : []), takeAway(grant, d, { ...ctx, names: its, marks }, card));
    };
    return [h('div', { class: 'agents-every small mt-1' },
        ...(live ? [h('div', { text: `Can read every dataset you can open, until ${clock(rule.until)}.` })] : over ? [h('div', { text: 'No longer reads every dataset you can open.' })] : []),
        h('div', { class: 'd-flex flex-wrap gap-2 mb-1' },
            ...(live ? [press(`Renew for ${DAYS} days`, () => set(true), 'renew')] : offered ? [press('Every dataset I can open\u2026', ask, 'on')] : []),
            ...(live ? [press('Only the ones I name', () => set(false), 'off', { 'data-stops': '' })] : [])),
        ...(live ? imagesOfAll(grant, ctx) : []),
        ...(offered || (rule && rule.out) ? keptOut(grant, ctx, live) : []),
        ...(live ? rule.read.map((d) => used(d, names)) : []),
        ...(live && rule.used > rule.read.length ? [fold(`every-used-${grant.id}`, `Show all ${rule.used} it used`, async () => {
            const all = await ctx.everyLists(grant);
            return all.used.map((d) => used(d, all.dataset_names, all.marks));
        })] : []))];
}
