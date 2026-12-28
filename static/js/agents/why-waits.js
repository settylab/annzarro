/**
 * Why a card waits though the user may have allowed more: one sentence, the first that holds. Every reason stands here and nowhere else, but for the three
 * the card already says (another dataset, a view changed since, a filter the agent has not seen). `link` leads to the agent's one control
 * (panel-levels.js), and only where nothing but the user's choice there holds the card. Apart from the DOM, so the rule is tested without a browser.
 */
import { enums, limits } from './contract.js';
import { named } from './enum-names.js';
import { standing } from './images-reach.js';

const LEVEL = named(enums.levels);
const MODE = named(enums.proposalModes);

/** Why this page did not apply a proposal when it came (proposal-auto.js). */
export const CAME = Object.freeze({ trying: 'trying', before: 'before', guide: 'guide', background: 'background', asked: 'asked', other: 'other' });

const SO = 'so it waits for you.';
const CAME_WORDS = {
    [CAME.before]: `It came before you allowed this, ${SO}`,
    [CAME.guide]: `It came while a guide ran, ${SO}`,
    [CAME.background]: `It came while this tab was in the background, ${SO}`,
    [CAME.asked]: `It came while a dialog, a filter or a question was open, ${SO}`,
    [CAME.other]: 'It waits for you.',
};
/** What a set itself holds back under every level: the server's word (levels.always_asks), and the page's own for the names. */
const ALWAYS = {
    subset: 'It changes which cells are shown. That always waits for you.',
    names: 'It changes names or colors in use. That always waits for you.',
    too_many_panels: `It has more than ${limits.unaskedPanels} panels. That always waits for you.`,
    level_ask: CAME_WORDS[CAME.other],
};
const PAUSED = 'This agent is paused.';
const UNANSWERED = 'A stop you pressed had no answer, so this waits for you. Press the stop again.';
/** `accounts`: this AnnZarro has some, so its settings can be another person's. */
const limited = (what, setting, accounts) => ({ text: `The settings of this AnnZarro let no agent ${what} without asking (${setting}).${accounts ? ' Its administrator can change that.' : ''}` });

/**
 * @param {{mode: string, always_asks: string|null}} proposal - the card form of `state.proposals`
 * @param {{grant: object|undefined, paused: boolean, accounts: boolean, pageId: string, names: boolean, came: string|undefined, said: boolean}} at - `names`: its set gives
 *   names or colors that ask; `came`: CAME; `said`: the card says already what held it when it came;
 *   `unanswered`: a stop of the user's for this agent had no answer (api.js), and nothing is applied until one has
 * @returns {{text: string, link?: string}|null}
 */
export function proposalWaits(proposal, { grant, paused, accounts, pageId, names, came, said, unanswered = false }) {
    if (!grant) return null;
    if (paused || grant.paused) return { text: PAUSED };
    if (unanswered && grant.level !== LEVEL.ask) return { text: UNANSWERED };
    const always = proposal.always_asks || (names ? 'names' : null);
    if (always) return { text: ALWAYS[always] || CAME_WORDS[CAME.other] };
    const replaces = proposal.mode !== MODE.add;
    if (grant.max_level === LEVEL.ask) return limited('act', 'agent.max_level', accounts);
    if (replaces && grant.max_level === LEVEL.add) return limited('change your view', 'agent.max_level', accounts);
    if (grant.level === LEVEL.ask) return { text: 'This agent asks before each change.', link: 'Choose what it may do' };
    if (grant.level_page !== pageId) return { text: 'What this agent may do without asking is set in another tab.' };
    if (replaces && grant.level === LEVEL.add) return { text: 'This agent may add panels without asking, but not change your view.', link: 'Change what it may do' };
    return said || !CAME_WORDS[came] ? null : { text: CAME_WORDS[came] };
}

/** The same for a drawing that needs the user's Draw. How the images of its dataset stand is the server's word (`grant.images`). */
export function drawingWaits(render, { grant, paused, accounts, images }) {
    if (!grant) return null;
    if (paused || grant.paused) return { text: PAUSED };
    if (images === 'ask') return limited('receive images', 'agent.images', accounts); // enum-scan-ok: how the images of a dataset stand (off, ask, level, always), not a level
    const word = (when) => { const stand = standing(grant, when); return stand.datasets[render.dataset] ?? stand.others; };
    if (['level', 'always'].includes(word('now'))) return { text: CAME_WORDS[CAME.before] };
    if (word('by_level') === 'ask') return { text: 'You chose to be asked for each image of this dataset.' }; // enum-scan-ok: how the images of a dataset stand (off, ask, level, always), not a level
    // where the settings allow no choice above Ask the row's one choice lifts nothing; Always for the dataset may, so nothing is said of a limit
    return { text: 'This agent asks before it draws images of this dataset.', ...(grant.max_level === LEVEL.ask ? {} : { link: 'Choose what it may do' }) };
}
