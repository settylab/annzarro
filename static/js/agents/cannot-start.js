/**
 * What the "could not start" dialog says, from the server's `cannot-start` answer. Server text is placed as text, never as markup.
 */
import { h } from './dom.js';

export const CANNOT_START = 'Agents are switched on but could not start.';
export const CANNOT_GO_ON = 'Agents cannot work now.';

/** The dialog's body. An answer without a reason is for someone who is not told paths of this computer. `running`: AnnZarro goes on by itself. */
export function cannotStartParts({ reason, fix, advice } = {}, { running = false } = {}) {
    if (!reason) return [h('p', { text: 'Ask whoever runs this AnnZarro. The reason is in its log.' })];
    const parts = [h('p', { class: 'text-break', text: `${reason}.` })];      // a path may have no place to break
    if (advice) parts.push(h('p', { text: `${advice}.` }));
    if (fix) {
        parts.push(h('p', { text: 'Run this on the computer where AnnZarro runs, then restart AnnZarro:' }),
            h('pre', { class: 'agents-fix border rounded p-2 text-wrap user-select-all' }, h('code', { text: fix })));
    } else if (!running) {
        parts.push(h('p', { text: 'Then restart AnnZarro.' }));
    }
    return parts;
}
