/**
 * What a row of an allowed agent offers beyond Pause and Revoke (M3 contract 8.1 and 9): the level this tab lets it have, what another
 * tab lets it have (with Stop), and "Add this dataset". Every choice is the user's press; a wider one is asked once, in AnnZarro's words.
 */
import { h, button, framed, quoted } from './dom.js';
import { oneLine } from './connect-prompt.js';
import { askInCard } from '../ui/card-dialog.js';
import { isOfOpen } from './open-dataset.js';
import { enums, wordsFor } from './contract.js';
import { named } from './enum-names.js';

const LEVEL = named(enums.levels);

// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const RANK = Object.freeze(Object.fromEntries(enums.levels.map((level, i) => [level, i])));
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const CHOICES = wordsFor(enums.levels, { ask: 'Ask each time', add: 'Add panels without asking', change: 'Change this view without asking' });
const ABOUT = 'Changes to your view: ';
// the levels that need a word of their own: every one above the lowest, which is what Ask means
const ABOVE_ASK = enums.levels.filter((level) => level !== LEVEL.ask);
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const ELSEWHERE = wordsFor(ABOVE_ASK, { add: 'adds panels without asking, in another tab', change: 'changes the view without asking, in another tab' });
const NOT_OFFERED = wordsFor(enums.levels.slice(0, -1), { ask: 'Adding panels or changing this view without asking', add: 'Changing this view without asking' });
const TABLES = 'The filter and search of a table are part of this; the cells shown still ask.';
const TAIL = 'It applies only in this tab, only while the tab is visible, and you can undo each change. It ends when you close the tab.';
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const QUESTION = wordsFor(ABOVE_ASK, { add: ' add panels to Current panels without asking? ', change: ' change this view without asking? ' });

// a repaint of the row must not close the menu under the user's pointer
const opened = new Set();

/** A menu of the levels under the cap: a disclosure of buttons, the one in force in this tab pressed. */
function levelMenu(grant, ctx, card) {
    const mine = grant.level_page === ctx.pageId ? grant.level : LEVEL.ask;
    const off = !!(grant.paused || ctx.allPaused);
    const choices = Object.keys(CHOICES).filter((level) => RANK[level] <= RANK[grant.max_level]).map((level) => {
        const item = button(CHOICES[level], async () => {
            opened.delete(grant.id);
            menu.removeAttribute('open');
            // the level shown is sent too: it takes back a wider one still on its way
            if (level !== LEVEL.ask && !(await askInCard(card, ['Let ', framed(grant.name), `${QUESTION[level]}${level === LEVEL.change ? `${TABLES} ` : ''}${TAIL}`], 'Let it'))) return;
            await ctx.chooseLevel(grant, level);
        }, { focusKey: `level-${level}-${grant.id}`, attrs: { 'aria-pressed': String(level === mine) } });
        item.dataset.level = level;
        item.disabled = off;
        return item;
    });
    const menu = h('details', { class: 'agents-level small', data: { level: mine } },
        h('summary', { text: `${ABOUT}${CHOICES[mine]}`, attrs: { 'aria-label': `${ABOUT}${CHOICES[mine]}, for ${quoted(grant.name)}` } }),
        h('div', { class: 'd-flex flex-column align-items-start gap-1 mt-1' }, ...choices));
    if (opened.has(grant.id)) menu.setAttribute('open', '');
    menu.addEventListener('toggle', () => { if (menu.open) opened.add(grant.id); else opened.delete(grant.id); });
    return menu;
}

/** @returns {HTMLElement[]} the extra lines of an allowed agent's row */
export function levelLines(grant, ctx, card) {
    const lines = [];
    if ((RANK[grant.max_level] || 0) > 0) lines.push(levelMenu(grant, ctx, card));
    if (grant.level === LEVEL.change && grant.level_page === ctx.pageId) lines.push(h('div', { class: 'small text-muted agents-level-tables', text: TABLES }));
    const cap = NOT_OFFERED[grant.max_level];
    if (cap) lines.push(h('div', { class: 'small text-muted agents-level-off', text: `${cap}: not offered on this AnnZarro. Its administrator can allow it (agent.max_level).` }));
    if (grant.level !== LEVEL.ask && grant.level_page !== ctx.pageId && ELSEWHERE[grant.level]) {
        lines.push(h('div', { class: 'small fw-semibold agents-level-elsewhere' }, `${ELSEWHERE[grant.level]} `,
            button('Stop', () => ctx.chooseLevel(grant, LEVEL.ask), { focusKey: `stop-${grant.id}` })));
    }
    const open = ctx.openPath;
    if (open && !isOfOpen(grant, open)) {
        lines.push(h('div', {}, button('Add this dataset', async () => {
            const images = ctx.policy.images === 'off' ? '' : ' Images ask each time.';
            const yes = await askInCard(card, ['Let ', framed(grant.name), ` work with ${oneLine(open, 80)} too? It will see the structure of this dataset, with the names of its groups, which can be sample or patient ids.${images}`], 'Add it');
            if (yes) await ctx.addDataset(grant, open);
        }, { focusKey: `add-dataset-${grant.id}` })));
    }
    return lines;
}
