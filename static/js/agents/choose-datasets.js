/**
 * "Choose datasets…" of the Agents interface: in the row of an allowed agent, and in the two dialogs that allow one. The user ticks in the
 * page's one dataset browser (`utils/dataset-choosing.js`); nothing is opened, and what they tick starts as a dataset allowed alone does.
 */
import { chooseDatasets } from '../utils/dataset-choosing.js';
import { bodyOf } from './contract.js';
import { theAgent } from './dom.js';
import { THEN_READS, datasetWords } from './dataset-name.js';

/** How many datasets one agent may have. The server counts. */
const MOST = bodyOf('grant_allow').properties.datasets.maxItems;
const NAMED = 3;      // contract-value-ok: chosen, how many names a sentence holds; in the dataset browser each refused one is marked as well

/** What is said of datasets the server refused; it says the same of one that does not exist and of one the user may not open. */
function refusedWords(paths, names, nothing = 'Nothing was allowed') {
    const more = paths.length - NAMED;
    const listed = `${paths.slice(0, NAMED).map((path) => datasetWords(path, names)).join(', ')}${more > 0 ? ` and ${more} more` : ''}`;
    return `${nothing}: ${listed} cannot be opened. ${paths.length === 1 ? 'Its tick is' : 'Their ticks are'} cleared, so you can go on without ${paths.length === 1 ? 'it' : 'them'}.`;
}

/** The question that is asked now, also while it has stepped aside for the dataset browser: one at a time. An answer on its way holds up no other. */
let asked = null;
function takeTurn() {
    let done;
    const mine = asked = new Promise((resolve) => { done = resolve; });
    return () => { if (asked === mine) asked = null; done(); };
}

const counted = (n) => (n === 1 ? 'Add 1 dataset' : `Add ${n} datasets`);

/**
 * More datasets for an allowed agent, all in one change or none.
 * @param {object} grant
 * @param {{images: string, names?: object, add: (paths: string[]) => Promise<null | {refused?: string[], message: string, images?: string}>}} o - `images`:
 *     what holds for the images of a dataset it gets now; in an answer, what holds since, for the next press is made on that
 */
export function chooseForAgent(grant, { images, names, add }) {
    const note = (said) => `${THEN_READS}${said} Nothing is opened here.`;
    return chooseDatasets({
        title: `Choose datasets for ${theAgent(grant.name)}`,
        note: note(images),
        given: grant.datasets || [], givenWords: 'has it already', max: MOST, action: counted,
        accept: async (paths) => {
            const answer = await add(paths);
            return answer && { ...answer, ...(answer.refused ? { message: refusedWords(answer.refused, names) } : {}), ...(answer.images === undefined ? {} : { note: note(answer.images) }) };
        },
    });
}

/**
 * Datasets the user keeps out of "every dataset I can open", before they set that or while it holds.
 * @param {object} grant
 * @param {{out: string[], names?: object, keep: (paths: string[]) => Promise<null | {refused?: string[], message: string}>}} o - `out`: those kept out already
 */
export function chooseToKeepOut(grant, { out, names, keep }) {
    return chooseDatasets({
        title: `Keep datasets out for ${theAgent(grant.name)}`,
        note: 'The agent cannot read the datasets you tick, also while it may read every dataset you can open. One you gave it by name is taken away. Nothing is opened here.',
        given: out, givenWords: 'kept out already', max: out.length + MOST, action: (n) => (n === 1 ? 'Keep out 1 dataset' : `Keep out ${n} datasets`),
        accept: async (paths) => {
            const answer = await keep(paths);
            return answer && answer.refused ? { ...answer, message: refusedWords(answer.refused, names, 'Nothing was kept out') } : answer;
        },
    });
}

/**
 * A dialog that allows an agent, asked until it is answered: "Choose datasets…" closes it, and it comes back with what was ticked added;
 * a dataset the server refused comes back without its tick. Before it comes back it is looked at again (`again`).
 * @param {{path: string, label: string}[]} datasets - the ones the user has open
 * @param {object} o
 * @param {(kept: {datasets: object[], note: string|null} & object) => Promise<object|null>} o.ask - shows the dialog; `more: true` in its answer asks for the browser
 * @param {(answer: object) => Promise<string[]|null>} o.send - sends an answer; the datasets the server refused, null where there are none
 * @param {(kept: object) => Promise<object|null>} o.again - looks at what is asked about as it is now: null where it is gone (and says so), else what of `kept` changed
 * @param {() => boolean} o.still - false once the page was locked, or shows another user's agents
 */
export async function allowWithDatasets(datasets, o) {
    if (asked) return;
    const turn = { end: takeTurn() };
    try { await askUntilAnswered(datasets, o, turn); } finally { turn.end(); }
}

async function askUntilAnswered(datasets, { ask, send, again, still }, turn) {
    let kept = { datasets: datasets.map((d) => ({ ...d, off: false })), note: null };
    for (;;) {
        const answer = await ask(kept);
        if (!answer || !still()) return;
        const { more, ...chosen } = answer;
        const listed = kept.datasets.map((d) => ({ ...d, off: !chosen.datasets.includes(d.path) }));
        if (more) {
            const added = [];
            await chooseDatasets({
                title: 'Choose datasets the agent may read', note: 'They are added to the list of the question before. Nothing is allowed or opened yet.',
                given: listed.map((d) => d.path), givenWords: 'in the list already', max: MOST, action: counted,
                accept: async (paths) => { added.push(...paths); return null; },
            });
            kept = { ...chosen, datasets: [...listed, ...added.map((path) => ({ path, label: datasetWords(path), off: false }))], note: null };
        } else {
            turn.end();
            const refused = await send(chosen);
            if (!refused) return;
            while (asked) await asked;      // the user has gone on to another agent meanwhile
            turn.end = takeTurn();
            kept = { ...chosen, datasets: listed.map((d) => (refused.includes(d.path) ? { ...d, off: true } : d)), note: refusedWords(refused) };
        }
        const now = still() && await again(kept);
        if (!now || !still()) return;
        kept = { ...kept, ...now, note: [kept.note, now.note].filter(Boolean).join(' ') || null };
    }
}
