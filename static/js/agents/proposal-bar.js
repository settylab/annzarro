/**
 * The bar of a preview (M3 contract 6.2): AnnZarro's words with the agent's name quoted, what this dataset did not take of the proposal's
 * filter, and Keep and Discard. The page stays usable under it.
 */
import { h, button } from './dom.js';

/** @param {{keep: Function, discard: Function}} on */
export function createPreviewBar({ keep, discard }) {
    let bar = null;
    return {
        /** @param {string} from - the agent's name, already quoted @param {string[]} [notes] @param {boolean} [canKeep] */
        show(from, notes = [], canKeep = true) {
            document.getElementById('agents-preview-bar')?.remove();      // one still leaving included
            bar = h('div', { class: 'agents-preview-bar', attrs: { role: 'region', 'aria-label': 'Preview of a proposal', id: 'agents-preview-bar' } },
                h('div', { class: 'agents-preview-words' }, h('strong', { text: `Previewing a proposal from ${from}` }),
                    canKeep ? h('div', { class: 'small', text: 'Nothing is saved until you press Keep.' }) : null,
                    ...notes.map((note) => h('div', { class: 'small', text: note }))),
                canKeep ? button('Keep', keep, { kind: 'primary', focusKey: 'preview-keep' }) : null,
                button('Discard', discard, { focusKey: 'preview-discard' }));
            document.body.append(bar);
        },
        /** The view is on its way back: the bar stays as long as the proposal is on screen, its buttons off. Returns what removes it. */
        leaving() {
            const going = bar;
            bar = null;
            if (!going) return () => {};
            for (const b of going.querySelectorAll('button')) b.disabled = true;
            return () => going.remove();
        },
    };
}
