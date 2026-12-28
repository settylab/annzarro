/** The choice of Images: for one dataset given by name, and the one for every dataset the user can open. */
import { h } from './dom.js';

/** Said beside the choice, before it is made. */
export const IMAGES_SHOW = 'Images can show the names of groups, numbers and the values of single cells.';

/** The word that gives a dataset back to the choice of the agent's row; the user's own Ask, Off or Always sets it apart from that. */
export const FOLLOW = 'follow';
const CHOICES = { off: 'Off', ask: 'Ask each time', [FOLLOW]: 'As above', on: 'Always' };

/** @param {{id: string, label: string, chosen: string, apart: boolean, policy: object, set: (images: string) => void, gives: (images: string) => Promise<boolean>}} p -
 *    `apart`: the user chose it for this one; `gives`: asks and does what lets more through, "As above" and Always (panel-levels.js givesImages), false after a Cancel */
export function imagesSelect({ id, label, chosen, apart, policy, set, gives }) {
    // a grant at `on` under the administrator's cap `ask` works as `ask`: show what applies
    const capped = policy.images === 'ask';
    const shown = capped && chosen === 'on' ? policy.images : !capped && chosen === 'ask' && !apart ? FOLLOW : chosen; // enum-scan-ok: how the images of a dataset stand (off, ask, level, always), not a level
    const offered = Object.keys(CHOICES).filter((c) => !capped || (c !== 'on' && c !== FOLLOW));
    const select = h('select', { class: 'form-select form-select-sm agents-scope-select', attrs: { id, 'aria-label': label }, data: { focusKey: id } },
        ...offered.map((c) => h('option', { text: CHOICES[c], attrs: { value: c, selected: shown === c } })));
    select.addEventListener('change', async () => {
        const wanted = select.value;
        if (wanted !== FOLLOW && wanted !== 'on') { set(wanted); return; }
        if (!(await gives(wanted))) { select.value = shown; select.focus({ preventScroll: true }); }
    });
    select.shown = shown;
    return select;
}
