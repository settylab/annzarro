/**
 * What the Open link… card, the Load card of a file or pasted set and the saved-set panel list add under their own words (design 0.10.0):
 * the set's description and "What will change". Wired once in main.js with the two things only the page owns.
 *
 *   const cards = createCardExtras({ sessionManager, keptWhere });
 *   cards.extras(description, datasetPath, view, panels)   the description paragraph, then "What will change" (a fragment)
 *   cards.aboutIt(description, lead)                      `lead` (default '') and " About it: <text>", for the end of a notice
 */
import { changesOnScreen } from './kept-filter.js';
export { registerSourceOrder } from './kept-filter.js';   // main.js wires the page's panel order through this module too
import { descriptionBlock, noticeText } from '../ui/change-card.js';

/**
 * @param {{sessionManager: Object, keptWhere: function(): Array}} wiring - the session manager, and what the user's kept filter holds now
 */
export function createCardExtras({ sessionManager, keptWhere }) {
    return {
        extras(description, datasetPath, view, panels) {
            const out = descriptionBlock(description);
            out.append(changesOnScreen(datasetPath, view, panels, keptWhere(), sessionManager));
            return out;
        },
        aboutIt(description, lead = '') {
            const text = noticeText(description);
            return text ? `${lead} About it: ${text}` : lead;
        },
    };
}
