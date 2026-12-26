/**
 * The words of the Cell-Gene Plot's Swarm (0.9.1 swarm design 1.3 and 1.5): the status tags when Auto drew a swarm as
 * jitter, and the reasons a field is greyed. UI words, US spelling.
 */
import { count as fmt } from './count.js';

export const SWARM_WORDS = Object.freeze({
    jitteredTag: 'Jittered',
    /** @param {{count: number, fit: number, swarms: number}} j - the swarms drawn as jitter, by reason */
    jitteredNote: (j, total, cap) => {
        const parts = [];
        if (j.count) parts.push(`Too many cells for a swarm: jittered. ${fmt(j.count)} of ${fmt(total)} swarms hold more than ${fmt(cap)} points.`);
        if (j.fit) parts.push(`Too crowded for a swarm: jittered. ${fmt(j.fit)} of ${fmt(total)} swarms do not fit side by side at this point size. Make the plot wider or the points smaller.`);
        return parts.join(' ');
    },
    allCells: 'All cells (no groups)',
    chooseGroups: 'Choose Groups first.',
    crowdedTag: { genes: 'Many genes per group', groups: 'Many groups per gene' },
    crowded: (kind, n) => (kind === 'genes'
        ? `${n} genes share each group's slot. Split them into sections, show a section as one row, or use Group, over cells.`
        : `${n} groups share each gene's slot. Turn groups off in the grouping, untick groups in Choose levels, or use Gene, over cells.`),
    sampled: (s) => `This plot draws ${fmt(s.drawn)} of ${fmt(s.held)} cells: at most ${fmt(s.most)} per swarm, picked at random with a fixed seed. Smaller groups are drawn whole. Median lines, boxes and violins use every cell.`,
    noValuesTag: 'Swarm not drawn',
    noValues: 'The values are not loaded; Box and Violin are drawn from summaries.',
    /** All values as dots, in a Violin and a Box of single cells: the help, the tag, and why it cannot be taken (`held`: utils/box-summary.js allValuesOf). */
    allValuesHelp: (most) => `All values draws every value as a dot, up to ${fmt(most)} in the whole plot.`,
    allValuesTag: 'Values not drawn',
    allValuesOff: (held, most) => (!held.loaded ? 'The values are not loaded.' : held.points > most
        ? `All values draws up to ${fmt(most)} points in a plot; this one has ${fmt(held.points)}. A swarm draws more.` : 'Not all cells are loaded.'),
    heading: 'Swarms',
    refOn: 'reference line on',
    refOff: 'reference line off',
    refAt: (v) => `Reference line at ${v}.`,
    refIsOff: 'Reference line off.',
    refOffAt: (v) => `Off, at ${v}`,
    refHelp: 'A dashed line at this value, such as 0 for z-scores. Untick to hide it and keep the value; empty the box to remove it.',
    geneColors: 'Gene colors',
    undoGeneColors: (id) => `gene colors ${id}`,
    paletteDefault: 'Default',
    groupColor: 'Group color',
    eachPoint: 'Each point has its own color.',
    geneLegendShown: 'The Gene legend is shown.',
    groupColors: 'Group colors',
    undoGroupColors: (on) => (on ? 'group colors' : 'one dot color'),
    geneLegend: 'Gene legend',
    layout: 'Layout',
    layoutChoice: Object.freeze({ auto: 'Auto', jitter: 'Jitter' }),
    pointSize: 'Point size',
    pointOpacity: 'Point opacity',
    median: 'Median line',
    notABox: 'A swarm draws its points, not a box.'
});
