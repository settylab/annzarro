/** The choice of Images: for one dataset given by name, and the one for every dataset the user can open. */
import { h } from './dom.js';

/** Said beside the choice, before it is made. */
export const IMAGES_SHOW = 'Images can show the names of groups, numbers and the values of single cells.';

const CHOICES = { off: 'Off', ask: 'Ask each time', on: 'Always' };

/** @param {{id: string, label: string, chosen: string, policy: object, set: (images: string) => void}} p */
export function imagesSelect({ id, label, chosen, policy, set }) {
    // a grant at `on` under the administrator's cap `ask` works as `ask`: show what applies
    const capped = policy.images === 'ask';
    const shown = capped && chosen === 'on' ? policy.images : chosen;
    const offered = Object.keys(CHOICES).filter((c) => !capped || c !== 'on');
    const select = h('select', { class: 'form-select form-select-sm agents-scope-select', attrs: { id, 'aria-label': label }, data: { focusKey: id } },
        ...offered.map((c) => h('option', { text: CHOICES[c], attrs: { value: c, selected: shown === c } })));
    select.addEventListener('change', () => set(select.value));
    return select;
}
