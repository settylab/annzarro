// Whether a tab that ends now may have been frozen by what it draws (session-marker.js: such a view is not opened again by itself).
// session-manager.js holds its marker back for such a draw alone; a step back is none: its reload opens a view the tab has shown before.
import { isHeavyDraw } from './memory-guard.js';
import { ledger, limits } from './memory-guard-ui.js';
import { waitsForValue } from './derived-sources.js';

/** Heavy by the measure of one draw (isHeavyDraw), all draws in flight taken together. The ledger's, not the turns, which lapse; without a draw
 * that waits for a value (one in the window, or the user's scroll): it has drawn nothing yet. */
export function drawsHeavily() {
    const draws = [...ledger._drawing.values()].filter((e) => !waitsForValue(e.id, true)), sum = (field) => draws.reduce((n, { peak }) => n + peak[field], 0);
    return isHeavyDraw({ heap: sum('heap'), off: sum('off') }, limits(), draws.some((e) => e.large));
}
