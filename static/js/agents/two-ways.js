/**
 * The two buttons of a proposal or a drawn plot whose dataset is not the one on screen (step 6): open that dataset first, or add it to the one
 * on screen. Both are the user's press; nothing presses them unasked.
 */
import { button } from './dom.js';

/**
 * @param {string} name - the other dataset, as the rest of the panel calls it
 * @param {{open: Function, here: Function, add: boolean, key: string, off: boolean}} how - `add`: it adds to the view (a proposal that replaces
 *   the view is accepted); `key`: what tells these buttons' focus from others'; `off`: neither can be pressed now
 */
export function twoWays(name, { open, here, add, key, off = false }) {
    const both = [button(`Open ${name} ${add ? 'and add' : 'and accept'}`, open, { kind: 'primary', focusKey: `open-${key}` }),
        button(add ? 'Add to this dataset' : 'Accept on this dataset', here, { focusKey: `here-${key}` })];
    for (const b of both) { b.disabled = off; b.classList.add('agents-two-ways'); }
    return both;
}
