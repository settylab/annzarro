/**
 * Names and colours given in a Cell Count on another dataset (utils/names-of-dataset.js): what they would change in the plot drawn, for
 * the notice that offers them (utils/names-notice.js).
 */
import { putNames } from '../../utils/names-of-dataset.js';
import { sayKeptNames } from '../../utils/names-notice.js';
import { setText } from '../../utils/set-plot-model.js';
import { shownLabels } from './controls-model.js';
import { topLabels } from './draw.js';

const overridesOf = (p) => (p && p.colors && p.colors.overrides) || {};

/** `{names: [{is, was}], more}` as names-notice.js reads it, or null when none of `names` is of a level or a set of the plot. */
// export-unused-ok: the Node tests read it
export function countNamesThatHit(config, table, names, { titleOf, structure } = {}) {
    const other = putNames(config, names);
    const changed = [];
    let more = false;
    const compare = (levels, now, then, was, is) => {
        for (const id of levels) {
            if (now.get(id) !== then.get(id)) changed.push({ is: now.get(id), was: then.get(id) });
            if (overridesOf(was)[id] !== overridesOf(is)[id]) more = true;
        }
    };
    const [now, then] = [config, other].map((c) => shownLabels(c, table, c, titleOf));
    table.axes.forEach((axis, i) => {
        if (axis.input !== 'sets') { compare(axis.levels, now[i], then[i], config[axis.input], other[axis.input]); return; }
        const [set, named] = [config.sets[axis.set], other.sets[axis.set]];
        const levels = set.member && set.member.levels;
        const gone = levels && axis.info && axis.info.absent && axis.info.absent.length >= levels.length;      // none of its categories is here
        if (set.name !== named.name && !gone) changed.push({ is: setText(set, { titleOf, structure }), was: named.name });
    });
    if (table.top) compare(table.top.levels, ...[config, other].map((c) => topLabels(c, table, { titleOf })), config.value.factor, other.value.factor);
    return changed.length || more ? { names: changed, more } : null;
}

/** A plot is drawn: say what is kept of another dataset. */
export function sayCountNames({ config, grid, table, titleOf, structure, ...found }) {
    sayKeptNames({ ...found, recipe: config, reply: grid, hitOf: (names) => countNamesThatHit(config, table, names, { titleOf, structure }) });
}
