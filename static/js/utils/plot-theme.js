/**
 * How a plot's own colours follow the app theme (utils/theme.js).
 *
 * Rule: a plot follows the app theme for every colour the user has NOT set.
 * The state is explicit and small: a themed colour is either absent from the
 * panel's settings (auto: it is the theme's colour, light or dark, and changes
 * with the app theme) or a stored colour string (pinned: kept across theme
 * changes). Nothing but pinned colours is saved in a link or a panel set.
 * Choosing a colour or the Publication preset pins; a colour's Reset and the
 * Default preset unpin. A saved link or panel set that pins a whole palette
 * (made when Plot options had Light colours and Dark colours buttons) loads and
 * draws as saved; each colour's Reset frees it.
 *
 * Links saved before this model stored every themed colour, the light
 * defaults included, so "pinned" and "never touched" looked the same. A
 * settings object without `colourModel` is therefore migrated once: a colour
 * equal to the light default becomes auto, any other value stays pinned. This
 * is safe because the light default is exactly what the plot showed anyway:
 * in the Light theme nothing changes, and the only difference is in Dark,
 * which no old link was ever viewed in. A person who chose white deliberately
 * and shares an old link sees it follow the dark theme there; picking the
 * colour again pins it for good. The one case it cannot
 * tell apart is cheap to correct, the other way round (treating a light
 * default as pinned) would leave every old link a white sheet in a dark app.
 *
 * Pure functions, no DOM except `currentTheme`, which reads <html data-theme>;
 * annzarro/tests/js/plot-theme.test.mjs runs them in Node.
 */
import { currentTheme } from './theme.js';

/** Settings written by the model above carry this; older ones do not. */
export const COLOUR_MODEL = 2;

/** The colours that follow the app theme, by their settings key. */
export const THEMED_COLOURS = Object.freeze(['bgColor', 'gridColor', 'axisColor', 'textColor', 'zeroLineColor', 'backdropColor', 'notInTableColor',
    'focusedColor', 'focusedEdgeColor']);

/** The colours the Publication preset sets (the grey of points not in the table and the focused marker have their own controls). */
export const BUTTON_COLOURS = Object.freeze(['bgColor', 'gridColor', 'axisColor', 'textColor', 'zeroLineColor', 'backdropColor']);

export const PLOT_PALETTES = Object.freeze({
    light: Object.freeze({
        bgColor: '#ffffff', gridColor: '#e6e6e6', axisColor: '#000000', textColor: '#000000',
        zeroLineColor: '#cccccc', backdropColor: '#f0f0f0', notInTableColor: '#b4b4b4',
        otherColor: '#808080',
        noneColor: '#1f77b4',
        focusedColor: '#ff0000', focusedEdgeColor: '#000000'
    }),
    dark: Object.freeze({
        bgColor: '#1e1e1e', gridColor: '#444444', axisColor: '#ffffff', textColor: '#ffffff',
        zeroLineColor: '#666666', backdropColor: '#121212', notInTableColor: '#6b7178',
        otherColor: '#9a9a9a',
        noneColor: '#4e9fe0',
        // the same red dot in both themes; its edge is white on the dark plot, black on the light one
        focusedColor: '#ff0000', focusedEdgeColor: '#ffffff'
    })
});

/**
 * The hover box of every plot: the theme's ink on the theme's surface, one look everywhere. Plotly's own takes the point's
 * color, on which its text read as low as 3.3:1.
 */
export function hoverLabel(theme = currentTheme()) {
    const p = PLOT_PALETTES[theme === 'dark' ? 'dark' : 'light'];
    return { bgcolor: p.bgColor, font: { color: p.textColor }, bordercolor: p.axisColor };
}

const hasValue = (v) => typeof v === 'string' && v.trim() !== '';

/** '#abc' and '#AABBCC' as '#aabbcc'; anything else unchanged and lower case. */
export function normalizeHex(value) {
    const s = String(value).trim().toLowerCase();
    return /^#[0-9a-f]{3}$/.test(s) ? '#' + s.slice(1).split('').map(c => c + c).join('') : s;
}

/**
 * The grey of the entry that draws the smallest categories together (utils/colour-entries.js): darker than the grey of
 * "no value" (200) and of points not in the table, and following the app theme.
 */
export function otherColour(theme = currentTheme()) {
    return PLOT_PALETTES[theme === 'dark' ? 'dark' : 'light'].otherColor;
}

/** Whether the colour `key` is auto (no stored colour): it follows the app theme. */
export function isFollowing(settings, key) {
    return !hasValue(settings && settings[key]);
}

/**
 * The colour of points with no colour data: Colour set to None, in both plot
 * modes. Blue, since grey already says "not in the table". It follows the app
 * theme; a `pointColor` in the settings (a plot made before this) pins it.
 */
export function noneColour(settings, theme = currentTheme()) {
    if (settings && hasValue(settings.pointColor)) return settings.pointColor;
    return PLOT_PALETTES[theme === 'dark' ? 'dark' : 'light'].noneColor;
}

/** The grey of points whose colour could not be read (a missing column): a gap, which the panel says. */
export const GAP_COLOUR = 'rgba(150, 150, 150, 1.)';

/**
 * The one colour of a plot drawn without a colour series: None's blue, or
 * the gap's grey when a colour was asked for and could not be read.
 */
export function constantColour(settings, theme = currentTheme()) {
    const type = settings && settings.color && settings.color.type;
    return !type || type === 'none' ? noneColour(settings, theme) : GAP_COLOUR;
}

/** The colour `key` shows now: the pinned one, else the theme's. */
export function plotColour(settings, key, theme = currentTheme()) {
    if (settings && hasValue(settings[key])) return settings[key];
    return PLOT_PALETTES[theme === 'dark' ? 'dark' : 'light'][key];
}

/**
 * Migrate a settings object from before the colour model (see the top of this
 * file) and mark it. Idempotent; returns the keys that became auto.
 */
export function adoptColourModel(settings) {
    const freed = [];
    if (settings.colourModel !== COLOUR_MODEL) {
        for (const key of THEMED_COLOURS) {
            if (!hasValue(settings[key])) { delete settings[key]; continue; }
            if (normalizeHex(settings[key]) === PLOT_PALETTES.light[key]) { delete settings[key]; freed.push(key); }
        }
        settings.colourModel = COLOUR_MODEL;
    }
    return freed;
}

/** Pin the Publication preset's colours to a palette ('light' or 'dark'). */
export function pinPalette(settings, theme) {
    const palette = PLOT_PALETTES[theme === 'dark' ? 'dark' : 'light'];
    for (const key of BUTTON_COLOURS) settings[key] = palette[key];
    settings.colourModel = COLOUR_MODEL;
}

/** Make colours auto again (all of them without `keys`); returns the keys changed. */
export function followTheme(settings, keys = THEMED_COLOURS) {
    const changed = [];
    for (const key of keys) {
        if (!isFollowing(settings, key)) changed.push(key);
        delete settings[key];
    }
    settings.colourModel = COLOUR_MODEL;
    return changed;
}

/** '#rrggbb' as 'rgba(r, g, b, a)'; a colour that is not a hex code is returned as it is. */
export function withAlpha(colour, alpha) {
    const m = /^#([0-9a-f]{6})$/.exec(normalizeHex(colour));
    if (!m) return colour;
    const n = parseInt(m[1], 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/**
 * Plotly's toolbar draws a fixed grey (invisible on a dark plot), so it takes
 * the plot's text colour: faint at rest, full when pressed or hovered.
 */
export function modebarColours(settings, theme = currentTheme()) {
    return modebarOf(plotColour(settings, 'textColor', theme));
}

/** The toolbar's colours from a text colour: no box, the text colour faint at rest and full when pressed. */
export function modebarOf(text) {
    return { bgcolor: 'rgba(0, 0, 0, 0)', color: withAlpha(text, 0.55), activecolor: text };
}

/** The toolbar buttons no panel offers: box and lasso select, and Autoscale (a plot's Reset axes does it). */
export const MODEBAR_REMOVE = Object.freeze(['lasso2d', 'select2d', 'autoScale2d']);
