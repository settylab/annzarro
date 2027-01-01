/**
 * What a cell panel's strip says of a cell subset: the Cell Plot's, the Cell Count Plot's and the Cell-Gene Plot's alike.
 */
import { DataManager } from '../../data-manager.js';
import { outsideDetail } from '../../utils/subset.js';
import { Coverage, GAP, exactCount } from '../../utils/coverage.js';

/**
 * A cell panel's coverage with the cells the subset (or its part) does not
 * show counted in: the total becomes the dataset's, as in the header's
 * "Cells: 50 of 200", and one reason says where the rest are.
 * @param {Coverage} coverage
 * @param {string} [unit]  'cells' (the default) or 'genes', which no subset limits
 * @returns {Coverage}
 */
export function withSubsetCoverage(coverage, unit = 'cells') {
  if (unit !== 'cells') return coverage;
  return coverage.withOutside(DataManager.getCellsNotInSubset(), outsideDetail(DataManager.getSubset()));
}

/**
 * A cell panel with nothing to show because the subset holds no cell: "0 of 200 cells shown, 200 not in the cell subset", as
 * the count plots say it. Null when the subset holds cells, or there is none: a dataset without cell names is another matter.
 * @returns {Coverage|null}
 */
export function emptySubsetCoverage(unit = 'cells') {
  const subset = DataManager.getSubset();
  return unit === 'cells' && subset && subset.n === 0 ? withSubsetCoverage(Coverage.complete(0, unit)) : null;
}

/**
 * A Gene Plot's series, one value per gene, of a source made over the cells shown (utils/source-registry.js `readsCellSubset`): where these are a part
 * of the dataset's, a line in the strip and in the image says so.
 * @param {{coverage: Coverage}} series
 * @param {{readsCellSubset?: boolean}} provider
 * @param {string} unit  what the plot draws: 'cells' or 'genes'
 */
export function saysItsCells(series, provider, unit) {
  const subset = DataManager.getSubset(), { coverage } = series;
  if (unit !== 'genes' || provider.readsCellSubset !== true || !DataManager.getCellsNotInSubset()) return series;
  const detail = `Statistics over cells use only cells that are shown (${exactCount(subset.n)} of ${exactCount(subset.n_total)} cells are shown)`;
  return { ...series, coverage: new Coverage({ shown: coverage.shown, total: coverage.total, unit: coverage.unit, role: coverage.role,
    gaps: [...coverage.gaps, { reason: GAP.SAMPLED, kind: 'points', detail, hides: false }] }) };
}
