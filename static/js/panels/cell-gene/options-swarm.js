/**
 * Plot Options ▸ Swarms (0.9.1 swarm design 1.6): the fields of a Swarm, at the keys `box.swarm`, `box.pointSize`, `box.pointOpacity`
 * and `box.median` (panels/cell-gene/box-config.js cleans them; each is written only off its default). The Box fields that draw a
 * box (Whiskers, Points, Fill opacity, Inner box) are not shown in a Swarm; Width, Point color and Mean marker are shared.
 */
import { SWARM_WORDS } from '../../utils/vocabulary-swarm.js';

const swarmMode = (config) => !!config && config.mode === 'swarm';

// export-unused-ok: panels/cell-gene/options.js spreads them into its fields
export const SWARM_FIELDS = Object.freeze([
    { id: 'swarmLayout', section: 'panel:box', type: 'select', path: 'box.swarm', label: SWARM_WORDS.layout, dflt: 'auto', when: swarmMode,
        choices: ['auto', 'jitter'].map((v) => [v, SWARM_WORDS.layoutChoice[v]]) },
    { id: 'swarmPointSize', section: 'panel:box', type: 'range', path: 'box.pointSize', label: SWARM_WORDS.pointSize, dflt: 4, min: 2, max: 10, step: 1, when: swarmMode },
    { id: 'swarmPointOpacity', section: 'panel:box', type: 'range', path: 'box.pointOpacity', label: SWARM_WORDS.pointOpacity, dflt: 0.8, min: 0.1, max: 1, step: 0.05, when: swarmMode },
    { id: 'swarmMedian', section: 'panel:box', type: 'check', path: 'box.median', label: SWARM_WORDS.median, dflt: true, when: swarmMode }
]);

// export-unused-ok: the Plot Options sections' title reads it (options.js)
export { SWARM_WORDS };
