/**
 * What a row of an allowed agent offers beyond Pause and Revoke (M3 contract 8.1 and 9): the level this tab lets it have, what another
 * tab lets it have (with Stop), and "Add this dataset". Every choice is the user's press; a wider one is asked once, in AnnZarro's words.
 */
import { h, button, framed, quoted } from './dom.js';
import { oneLine } from './connect-prompt.js';
import { askInCard } from '../ui/card-dialog.js';
import { sameDatasetPath } from '../utils/deeplink.js';

const RANK = { ask: 0, add: 1, change: 2 };
const CHOICES = { ask: 'Ask every time', add: 'Add panels without asking', change: 'Change this view without asking' };
const ELSEWHERE = { add: 'adds panels without asking, in another tab', change: 'changes the view without asking, in another tab' };
const TAIL = 'It applies only in this tab, only while the tab is visible, and you can undo each change. It ends when you close the tab.';
const QUESTION = { add: ' add panels to Current panels without asking? ', change: ' change this view without asking? ' };

function levelMenu(grant, ctx, card) {
    const mine = grant.level_page === ctx.pageId ? grant.level : 'ask';
    const id = `agents-level-${grant.id}`;
    const select = h('select', { class: 'form-select form-select-sm agents-level', attrs: { id, 'aria-label': `What ${quoted(grant.name)} may do without asking` }, data: { focusKey: id } },
        ...Object.keys(CHOICES).filter((level) => RANK[level] <= RANK[grant.max_level]).map((level) => h('option', { text: CHOICES[level], attrs: { value: level, selected: level === mine } })));
    select.disabled = !!(grant.paused || ctx.allPaused);
    select.addEventListener('change', async () => {
        const level = select.value;
        if (level !== 'ask' && !(await askInCard(card, ['Let ', framed(grant.name), `${QUESTION[level]}${TAIL}`], 'Let it'))) { select.value = mine; return; }
        await ctx.chooseLevel(grant, level, card);
    });
    return h('div', { class: 'agents-level-row small' }, h('label', { text: 'Without asking ', attrs: { for: id } }), select);
}

/** @returns {HTMLElement[]} the extra lines of an allowed agent's row */
export function levelLines(grant, ctx, card) {
    const lines = [];
    if ((RANK[grant.max_level] || 0) > 0) lines.push(levelMenu(grant, ctx, card));
    if (grant.level !== 'ask' && grant.level_page !== ctx.pageId && ELSEWHERE[grant.level]) {
        lines.push(h('div', { class: 'small fw-semibold agents-level-elsewhere' }, `${ELSEWHERE[grant.level]} `,
            button('Stop', () => ctx.chooseLevel(grant, 'ask', card), { focusKey: `stop-${grant.id}` })));
    }
    const open = ctx.openPath;
    if (open && !(grant.datasets || []).some((d) => sameDatasetPath(d, open))) {
        lines.push(h('div', {}, button('Add this dataset', async () => {
            const images = ctx.policy.images === 'off' ? '' : ' Images ask each time.';
            const yes = await askInCard(card, ['Let ', framed(grant.name), ` work with ${oneLine(open, 80)} too? It will see the structure of this dataset.${images}`], 'Add it');
            if (yes) await ctx.addDataset(grant, open, card);
        }, { focusKey: `add-dataset-${grant.id}` })));
    }
    return lines;
}
