import { DataManager } from '../../data-manager.js';
import { indexRanksOfCells } from '../../utils/index-rank-info.js';
import { SIMILAR_MAX_USED } from '../../utils/colour-entries.js';

/**
 * The cell names as a colour: one category per cell, ranked by the cell's place (utils/index-rank-info.js). In the form of a ranked
 * provider series (providerCategories), with the rank info the colour entries are made from, so the strip says how it is drawn.
 */
export async function loadIndexSeries(signal) {
  await DataManager.whenNamesLoaded();
  if (signal) signal.throwIfAborted();
  const cells = DataManager.getCells();
  // names kept on the server (a very large dataset) are asked for: the ranks the info and the legend name are the first cells
  await DataManager.ensureCellNames(Array.from({ length: Math.min(cells.length, SIMILAR_MAX_USED + 1) }, (_, i) => i));
  const nameAt = (i) => (typeof cells.at === 'function' ? cells.at(i) : cells[i]);
  const { codes, info } = indexRanksOfCells(cells.length, nameAt);
  return { codes, MISSING: 0xFFFFFFFF, categories: [], ranked: true, used: info.used, rankOfCode: null, groupNames: null, rankInfo: info,
    labelOfRank: { get: nameAt },   // any rank's name (a rank is a cell's place), not only the ones the info keeps
    colours: null, missingLabel: null, hide: null, hideInfo: null };
}
