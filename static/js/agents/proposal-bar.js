/**
 * The bar of a preview (M3 contract 6.2): AnnZarro's words with the agent's name quoted, what this dataset did not take of the proposal's
 * filter, and Keep and Discard. The page stays usable under it.
 */
import { h, button } from './dom.js';

/** @param {{keep: Function, discard: Function}} on */
export function createPreviewBar({ keep, discard }) {
    let bar = null;
    const hide = () => { if (bar) bar.remove(); bar = null; };
    return {
        /** @param {string} from - the agent's name, already quoted @param {string[]} [notes] */
        show(from, notes = []) {
            hide();
            bar = h('div', { class: 'agents-preview-bar', attrs: { role: 'region', 'aria-label': 'Preview of a proposal', id: 'agents-preview-bar' } },
                h('div', { class: 'agents-preview-words' }, h('strong', { text: `Previewing a proposal from ${from}` }),
                    ...notes.map((note) => h('div', { class: 'small', text: note }))),
                button('Keep', keep, { kind: 'primary', focusKey: 'preview-keep' }),
                button('Discard', discard, { focusKey: 'preview-discard' }));
            document.body.append(bar);
        },
        hide,
    };
}
