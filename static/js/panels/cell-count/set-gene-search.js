/**
 * The gene search of a set's condition (Venn and UpSet sets on a number from a layer). The item select of a layer row lists
 * the focused gene and the sets; this typeahead beside it finds any gene of the dataset, with the same server-side search
 * as the header's Focused Gene box (utils/name-picker.js), and writes the pick as the row's gene.
 */
import { Config } from '../../config.js';
import { DataManager } from '../../data-manager.js';
import { mountNamePicker, fetchNameMatches, fetchNameIndexState } from '../../utils/name-picker.js';
import { SET_GENE_WORDS as G } from '../../utils/vocabulary-set-gene.js';
import { isAggregate } from '../../utils/axis-aggregate.js';

/** The search a gene picker calls: the dataset's genes, at most 100 names. */
function geneSearch() {
    return async (query, { regex, signal }) => {
        const datasetPath = DataManager.getCurrentDataset();
        if (!datasetPath) return { matches: [], truncated: false };
        return fetchNameMatches(Config.API.NAMES, { datasetPath, entity: 'genes', query, signal, limit: 100, mode: regex ? 'regex' : 'substring' });
    };
}

/**
 * @param {Object} options
 * @param {Function} options.el - the DOM builder (gene-set-utilities/dom.js)
 * @param {Object} options.setting - the row's axis setting
 * @param {() => string} options.layer - the layer the row reads
 * @param {(gene: string) => void} options.pick - called with the chosen gene, after it is written to the setting
 * @returns {{element: HTMLElement, sync: () => void}} sync shows the search only while the row reads a plain layer item
 */
export function createSetGeneSearch({ el, setting, layer, pick }) {
    const input = el('input', { type: 'text', class: 'form-control form-control-sm ccnt-sets__gene', data: { field: 'gene-search' },
        placeholder: G.placeholder, title: G.title, aria: { label: G.label } });
    const element = el('div', { class: 'ccnt-sets__gene-box', hidden: true }, input);
    if (setting.type === 'layer' && setting.column && !isAggregate(setting)) setting.locked = true;   // a stored gene is shown, not the focus
    mountNamePicker({
        input, noun: G.noun, search: geneSearch(),
        indexState: () => {
            const datasetPath = DataManager.getCurrentDataset();
            return datasetPath ? fetchNameIndexState(Config.API.NAMES, { datasetPath, entity: 'genes' }) : Promise.resolve(null);
        },
        onPick: (name) => { setting.key = layer() || setting.key; setting.column = name; setting.locked = true; pick(name); input.value = ''; }
    });
    const sync = () => { element.hidden = !(setting.type === 'layer' && !isAggregate(setting)); };
    return { element, sync };
}
