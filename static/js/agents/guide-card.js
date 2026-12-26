/**
 * The card of a guide that waits for the user (design 0.10.0, F5): who made it, its title and what it points at, each of AnnZarro's names in
 * AnnZarro's words, then Start guide and Decline. The agent's title is framed text.
 */
import { h, button, clock, framed, framedBlock, quoted } from './dom.js';
import { datasetElement } from './dataset-name.js';
import { isOfOpen } from './open-dataset.js';
import { CONTROLS } from './guide-find.js';

const REFUSED = 'That did not work. The guide may have ended.';

/** @param {object} ctx - {guides (guide-run.js), openDataset(): path|null, names: the state's `dataset_names`} */
export function guideCard(guide, ctx) {
    const here = isOfOpen(guide, ctx.openDataset());
    const problem = h('p', { class: 'small text-danger', attrs: { role: 'status', hidden: true } });
    const act = (call) => (press) => call(guide, press).catch((error) => {
        console.warn('A guide was not decided:', error);
        problem.textContent = (error.data && error.data.next) || REFUSED;
        problem.hidden = false;
    });
    const start = here && button('Start guide', act(ctx.guides.start), { kind: 'primary', focusKey: `start-g-${guide.id}` });
    if (start) start.disabled = !!ctx.guides.running();
    const n = guide.steps.length;
    return h('div', { class: 'agents-card agents-guide-card', attrs: { tabindex: '-1' }, data: { offer: guide.id } },
        h('div', {}, framed(guide.agent), ` offers a guide of ${n} step${n === 1 ? '' : 's'}.`),
        h('div', { class: 'small text-muted', text: clock(guide.created) }),
        framedBlock(guide.title, `${quoted(guide.agent)} wrote`),
        h('p', { class: 'small mb-1', text: `It points at: ${guide.steps.map((s) => CONTROLS[s.control]?.words || 'an unknown control').join(', ')}. You press everything yourself.` }),
        here ? null : h('p', { class: 'small', }, 'For ', datasetElement(guide.dataset, ctx.names), ', which is not open in this tab.'),
        problem,
        h('div', { class: 'd-flex gap-2 mt-1' }, start, button('Decline', act(ctx.guides.decline), { focusKey: `decline-g-${guide.id}` })));
}
