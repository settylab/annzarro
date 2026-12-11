/**
 * Which plots are drawn once, at the export's size, on the staged graph, and which are drawn twice (a FULL export from the stage). A
 * class is `true` only in a commit whose equality rows against FULL are all green (tests/integration/test_export_exact.py); the others
 * fall back, and the run says so. `ANNZARRO_EXPORT_PATH=staged|full` (set by the driver from the environment, for the tests) overrides
 * the table. Pure: no page.
 */
import { hasScene } from './export-background.js';

export const STAGED = Object.freeze({ cell2d: true, gene2d: true, large2d: false, scene3d: false, largeScene3d: false, cellGene: false, cellCount: false }); // export-unused-ok: the Node test reads the table as it stands
const CLASS_NAME = { cell2d: 'Cell plots', gene2d: 'Gene plots', large2d: 'large 2D plots', scene3d: '3D plots', largeScene3d: 'large 3D plots',
    cellGene: 'Cell-Gene plots', cellCount: 'Cell Count plots' };

/** The class of a plot for STAGED: from its panel type and what it drew. */
export function classOfPlot(type, gd) {
    if (hasScene(gd && gd.layout)) return gd.__azLarge3d ? 'largeScene3d' : 'scene3d';
    if (type === 'cell-gene') return 'cellGene';
    if (type === 'cell-count') return 'cellCount';
    if (gd && gd.__azLod) return 'large2d';
    return type === 'gene-plot' ? 'gene2d' : 'cell2d';
}

/**
 * @param {string} cls
 * @param {string} [forced] - 'staged', 'full' or ''
 * @param {Object} [table] - STAGED, or another for a test
 * @returns {{drawn: 'once'|'twice', why?: string}}
 */
export function pathFor(cls, forced = '', table = STAGED) {
    if (forced === 'full') return { drawn: 'twice', why: 'ANNZARRO_EXPORT_PATH=full' };
    if (forced === 'staged' || table[cls]) return { drawn: 'once' };
    return { drawn: 'twice', why: `${CLASS_NAME[cls] || cls} are not yet exported from a single drawing` };
}
