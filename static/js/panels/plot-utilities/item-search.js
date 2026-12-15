/**
 * The name search an item chooser (ui/item-chooser.js) calls: the dataset's genes, or its cells (the subset's first, then the
 * others, as the header's picker does), through /data/names, at most 100 names.
 */
import { Config } from '../../config.js';
import { DataManager } from '../../data-manager.js';
import { fetchNameMatches, fetchNameIndexState, mergeScopedMatches, datasetNamesScanned } from '../../utils/name-picker.js';

const LIMIT = 100;

/** @param {'genes'|'cells'} entity @returns {{search: Function, indexState: Function, rememberCell: Function}} */
export function itemSearch(entity) {
    const search = async (query, { regex, signal }) => {
        const datasetPath = DataManager.getCurrentDataset();
        if (!datasetPath) return { matches: [], truncated: false };
        const opts = { datasetPath, entity, query, signal, limit: LIMIT, mode: regex ? 'regex' : 'substring' };
        if (entity !== 'cells') return fetchNameMatches(Config.API.NAMES, opts);
        const subset = DataManager.getSubsetParam();
        const shown = fetchNameMatches(Config.API.NAMES, { ...opts, subset }); shown.catch(() => {});   // an abort may leave first
        if (!subset || !DataManager.hasSubsetFeature('names_scope')) return shown;
        if (await datasetNamesScanned(Config.API.NAMES, { datasetPath, subset, signal })) return shown;
        const all = fetchNameMatches(Config.API.NAMES, { ...opts, subset, scope: 'dataset' }); all.catch(() => {});
        return shown.then((first) => ({ ...first, more: all.then((rest) => mergeScopedMatches(first, rest, LIMIT)) }));
    };
    const indexState = () => {
        const datasetPath = DataManager.getCurrentDataset();
        return datasetPath ? fetchNameIndexState(Config.API.NAMES, { datasetPath, entity }) : Promise.resolve(null);
    };
    // the search said where a cell is: the header does not look it up again
    const rememberCell = (name, match) => { if (entity === 'cells' && match) DataManager.rememberCell(name, match); };
    return { search, indexState, rememberCell };
}
