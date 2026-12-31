/**
 * The two buttons of a proposal, a drawn plot or a guide whose dataset is not the one on screen (step 6): open that dataset first, or use the one
 * on screen. Both are the user's press; nothing presses them unasked.
 */
import { button } from './dom.js';

const HERE = { 'and add': 'Add to this dataset', 'and accept': 'Accept on this dataset', 'and start': 'Start here' };

/**
 * @param {string} name - the other dataset, as the rest of the panel calls it
 * @param {{open: Function, here: Function, add: boolean, then: string, key: string, off: boolean}} how - `add`: it adds to the view (a proposal that
 *   replaces the view is accepted); `then`: a key of HERE, else told by `add`; `key`: what tells these buttons' focus from others'; `off`: neither can be pressed now
 */
export function twoWays(name, { open, here, add, then = add ? 'and add' : 'and accept', key, off = false }) {
    const both = [button(`Open ${name} ${then}`, open, { kind: 'primary', focusKey: `open-${key}` }),
        button(HERE[then], here, { focusKey: `here-${key}` })];
    for (const b of both) { b.disabled = off; b.classList.add('agents-two-ways'); }
    return both;
}
