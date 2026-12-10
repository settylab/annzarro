/**
 * The look of a box, violin or swarm in a stored Cell-Gene configuration (`box`; design A.6 and 0.9.1 swarm section 1.6),
 * only what is off its default. Moved out of sections.js, which has no lines to spare.
 */
import { isColourString } from '../../utils/uns-palette.js';

const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
const isText = (v) => typeof v === 'string' && v !== '';

/**
 * `whiskers` 'range', `points` 'all' or 'none', `width` 0.1 to 1, `opacity` 0 to 1, `color` a color, `inner` false, `mean` true (a
 * marker at each mean); of a Swarm: `swarm` 'jitter' (absent is Auto: a beeswarm where it fits), `pointSize` 2 to 10 (4),
 * `pointOpacity` 0.1 to 1 (0.8), `median` false (the median line is on), `palette` the id of the Gene colors palette.
 * Anything else is dropped, with a problem line for a value that is not allowed.
 * @param {*} raw
 * @param {string[]} problems
 * @returns {Object|null}
 */
export function cleanBox(raw, problems) {
    if (!isObject(raw)) {
        if (raw !== undefined) problems.push('box: not a list of settings, left out');
        return null;
    }
    const out = {};
    const drop = (key, why) => problems.push(`box.${key}: ${why}, the default used`);
    if ('whiskers' in raw) { if (raw.whiskers === 'range') out.whiskers = 'range'; else if (raw.whiskers !== 'tukey') drop('whiskers', 'not tukey or range'); }
    if ('points' in raw) { if (raw.points === 'all' || raw.points === 'none') out.points = raw.points; else if (raw.points !== 'outliers') drop('points', 'not outliers, all or none'); }
    if ('swarm' in raw) { if (raw.swarm === 'jitter') out.swarm = 'jitter'; else if (raw.swarm !== 'auto') drop('swarm', 'not auto or jitter'); }
    const unit = (key, lo, hi, dflt) => {
        if (!(key in raw)) return;
        const v = raw[key];
        if (typeof v === 'number' && Number.isFinite(v) && v >= lo && v <= hi) { if (v !== dflt) out[key] = v; } else drop(key, `not a number from ${lo} to ${hi}`);
    };
    unit('width', 0.1, 1, 0.7);
    unit('opacity', 0, 1, 0.5);
    unit('pointSize', 2, 10, 4);
    unit('pointOpacity', 0.1, 1, 0.8);
    if ('color' in raw) { if (isText(raw.color) && isColourString(raw.color)) out.color = raw.color.trim(); else if (raw.color !== undefined) drop('color', 'not a color'); }
    if ('palette' in raw) { if (isText(raw.palette)) out.palette = raw.palette; else if (raw.palette !== undefined) drop('palette', 'not a palette id'); }
    const flag = (key, off) => {
        if (key in raw) { if (raw[key] === off) out[key] = off; else if (raw[key] !== !off) drop(key, 'not true or false'); }
    };
    flag('inner', false);
    flag('mean', true);
    flag('median', false);
    return Object.keys(out).length ? out : null;
}
