/**
 * How the Agents interface names a dataset: the name the dataset button shows, which the server says for every path its answers carry
 * (`dataset_names`, from `datasets.names`), the same name an agent is told. A long one is cut in the middle, never at its end, where the
 * file's own name is, and not at all where another dataset's would then read the same. The full path is the element's `title`.
 */
import { h, quoted } from './dom.js';
import { oneLine } from './connect-prompt.js';

/** What an agent reads of a dataset it is given, for the questions and dialogs that give it more than the open one. */
export const THEN_READS = 'It then reads column, gene and group names, which can be sample or patient ids, group sizes and ranges.';

const MAX = 48;      // chosen: one line of the 26 rem panel

/** `text` within `MAX` characters: the start and the longer end, around one ellipsis. */
function middleCut(text) {
    const s = [...text];
    if (s.length <= MAX) return text;
    const tail = Math.ceil((MAX - 1) * 0.65);
    return `${s.slice(0, MAX - 1 - tail).join('')}…${s.slice(-tail).join('')}`;
}

/**
 * @param {string} path - the dataset as a grant, a drawing or a record names it
 * @param {Object<string, string>} [names] - `dataset_names` of an answer; a path it does not hold reads as its file name
 */
export function datasetWords(path, names) {
    const name = (names && names[path]) || String(path || '').replace(/[\\/]+$/, '').split(/[\\/]/).pop() || String(path || '');
    const said = oneLine(name, 400), cut = middleCut(said);
    const alike = cut !== said && Object.values(names || {}).some((other) => other !== name && middleCut(oneLine(other, 400)) === cut);
    return alike ? said : cut;
}

/** The name as an element, the full path in `title`. */
export function datasetElement(path, names) {
    return h('span', { class: 'agents-dataset', text: datasetWords(path, names), attrs: { title: oneLine(path, 400) } });
}

/**
 * What the agent of `grant` calls `dataset` where that is not the name the page shows (`agent_calls`: the server compares), as the text
 * after "calls it"; null where it is the same. The user reads one name here and the other in the agent's chat.
 */
export function agentCalls(grant, dataset) {
    const name = (grant.agent_calls || {})[dataset];
    return name ? quoted(datasetWords(name, { [name]: name })) : null;
}
