/**
 * The words of the Cell-Gene Plot's Swarm (0.9.1 swarm design 1.3 and 1.5): the status tags when Auto drew a swarm as
 * jitter, and the reasons a field is greyed. UI words, US spelling.
 */
const fmt = (n) => Number(n).toLocaleString('en-US');

export const SWARM_WORDS = Object.freeze({
    jitteredTag: 'Jittered',
    /** @param {{count: number, fit: number, swarms: number}} j - the swarms drawn as jitter, by reason */
    jitteredNote: (j, total, cap) => {
        const parts = [];
        if (j.count) parts.push(`Too many cells for a swarm: jittered. ${fmt(j.count)} of ${fmt(total)} swarms hold more than ${fmt(cap)} points.`);
        if (j.fit) parts.push(`Too crowded for a swarm: jittered. ${fmt(j.fit)} of ${fmt(total)} swarms do not fit side by side at this point size. Make the plot wider or the points smaller.`);
        return parts.join(' ');
    },
    noValuesTag: 'Swarm not drawn',
    noValues: 'The values are not loaded; Box and Violin are drawn from summaries.',
    heading: 'Swarms',
    layout: 'Layout',
    layoutChoice: Object.freeze({ auto: 'Auto', jitter: 'Jitter' }),
    pointSize: 'Point size',
    pointOpacity: 'Point opacity',
    median: 'Median line',
    notABox: 'A swarm draws its points, not a box.'
});
