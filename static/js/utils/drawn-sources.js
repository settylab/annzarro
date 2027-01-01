/**
 * The names on a plot are those of the values it draws. The settings say what the user wants; a change that was canceled, refused
 * or is still being read leaves the points of before, and then the axis titles, the color bar, the legend's title and the hover
 * labels have to go on naming those. So `data.sources` keeps, beside the series, the sources they were read from and their dataset, the
 * graph keeps those of the picture it shows, and whoever writes a name on it asks `settingsDrawn`.
 */
import { NOT_ITS_LAST } from './load-scope.js';

const ROLES = ['x', 'y', 'z', 'color'];

/** The sources `settings` name now, of the dataset at `dataset`: copies, for the menus change the settings' own objects in place. */
export function sourcesAsked(settings, dataset) {
    return { ...Object.fromEntries(ROLES.map((role) => [role, settings[role] ? { ...settings[role] } : null])), dataset };
}

const same = (a, b) => !!a && !!b && ['type', 'key', 'column', 'stat', 'layer'].every((k) => (a[k] || '') === (b[k] || ''));

const none = (source) => !source || !source.type || source.type === 'none';

/** Whether `gd` shows the sources that `asked` names (a plot's settings, or its data's `sources`). */
export const drawsSources = (gd, asked) => !!gd.__azDrawnSources
    && ROLES.every((role) => same(gd.__azDrawnSources[role], asked[role]) || (none(gd.__azDrawnSources[role]) && none(asked[role])));

/**
 * Why the picture of `host` is not that of its settings, '' where it is: it was refused for memory, and says so over the plot; or a whole load of it
 * was given up; or its sources, or its color range (`range` false), are others.
 */
export const notShown = (host, data, settings, range = true) => host.__azNoMemory
    || (range && !data.givenUp && drawsSources(host, settings) ? '' : NOT_ITS_LAST);

/** What `sourcesAsked` gave, once `roles` of it are read: a read fills in what the settings left empty (a first column, a score's layer), and a title. */
export function sourcesRead(asked, settings, roles = ROLES) {
    const read = { dataset: asked.dataset };
    for (const role of roles) {
        const was = asked[role], now = settings[role], filled = was && now && { ...was, column: was.column || now.column, layer: was.layer || now.layer };
        read[role] = same(filled, now) ? { ...filled, label: now.label, labelFull: now.labelFull } : was;
    }
    return read;
}

/** The graph draws all of `data` now. Returns what it showed before, for a drawing that does not come about. */
export function noteSources(gd, data) {
    const before = gd.__azDrawnSources;
    gd.__azDrawnSources = data.sources ? { ...data.sources } : undefined;
    return before;
}

/**
 * `settings` with the sources that `gd` shows in place of the chosen ones. Where the two are the same, the setting itself, under the
 * title it was drawn with (a score that was edited keeps its key, and one that is renamed is drawn again); before the first picture, the settings.
 */
export function settingsDrawn(gd, settings) {
    const drawn = gd && gd.__azDrawnSources;
    if (!drawn) return settings;
    const shown = (was, now) => (same(was, now) ? { ...now, label: was.label, labelFull: was.labelFull } : was);
    return { ...settings, ...Object.fromEntries(ROLES.map((role) => [role, shown(drawn[role], settings[role])])) };
}
