/**
 * The dataset's default panel set, offered when the dataset opens (design 4.4): whether to ask (the pure table in
 * utils/dataset-sets.js), the listing that decides it (2 seconds at most), and the plan of the default set on the dataset being opened.
 * Asking and opening are the page's (main.js: the "Open link?" dialog in its third mode, and the link opener). Nothing here opens anything.
 */
import { createDatasetSetsClient, listWithBudget, offerDecision, planOfDatasetSet } from './utils/dataset-sets.js';
import { storeName } from './utils/view-store.js';

// The notices that promise Back (this one and the link opener's) say it truthfully: utils/back-hint.js
export { BACK_SENTENCE, withBackHint } from './utils/back-hint.js';

/** What the dialog says (design 4.4). */
export const OFFER_DIALOG = {
    title: "Open this dataset's default panel set?",
    openLabel: 'Open',
    declineLabel: 'Not now',
    tickLabel: "Don't offer this again for this dataset",
    tickOnDecline: true
};

/** What the history step and the notice say after Open. */
export const OFFER_OPENED = { label: 'open default panel set', title: 'Default panel set opened', message: 'Back returns to the view you had.' };

/**
 * Whether opening `datasetPath` is one the offer may be made on, before anything is asked of the server (a plain, synchronous test: an
 * open that cannot be offered on goes on exactly as it always did).
 * @param {{source: string, panelsOpen: number, navigation: string, offerEnabled: boolean, ticks: Object, datasetPath: string, current: string|null}} input
 */
export function offerWanted({ source, panelsOpen, navigation, offerEnabled, ticks, datasetPath, current }) {
    if (!datasetPath || datasetPath === current) return false;
    return offerDecision({ source, panelsOpen, navigationType: navigation, hasUsableDefault: true, offerEnabled,
        suppressed: ticks.suppressed(datasetPath) }).offer;
}

/**
 * The default set of the dataset and its plan, or null (no default, an unusable one, a slow or failed listing: the dataset opens as usual).
 * @returns {Promise<{plan: Object, name: string, key: string, label: string}|null>}
 */
export async function prepareOffer({ client = createDatasetSetsClient(), datasetPath, budget }) {
    const body = await listWithBudget(client, datasetPath, budget);
    if (!body || !body.default || !body.default_set || !body.default_set.set) return null;
    const plan = planOfDatasetSet(body.default_set.set, datasetPath);
    if (!plan) return null;
    return { plan, key: body.default, name: body.default_set.name || body.default, label: storeName(datasetPath) || datasetPath };
}
