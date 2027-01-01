/**
 * The colour bar of a continuous colour, built from the panel's settings in one
 * place: title and tick labels in the panel's font, position, length and tick
 * count. Every site that draws or redraws a colour bar uses it (a first draw,
 * a change of colour, large-plot mode), so none drops an option.
 */
import { DEFAULT_FONT } from '../../utils/fonts.js';
import { getPositioningByLocation } from './plot-aesthetics-menu.js';
import { colorbarPosition, colorbarExtras } from './plot-options.js';
import { plotColour } from '../../utils/plot-theme.js';

/** The panel's text font for a colour bar title (`extra` points larger than the text) or its tick labels (0). */
function barFont(settings, extra) {
  return {
    size: settings.fontSize ? settings.fontSize + extra : 12 + extra,
    family: settings.fontFamily || DEFAULT_FONT,
    color: plotColour(settings, 'textColor')
  };
}

/**
 * @param {Object} settings - the panel's settings
 * @param {string} title - the colour bar's title
 * @returns {Object} a Plotly colorbar
 */
export function colourBar(settings, title) {
  const pos = getPositioningByLocation(colorbarPosition(settings));
  return {
    // the title's side is the position's (beside a vertical bar, above or below a horizontal one), given once: the
    // deprecated `titleside` beside a `title.side` made a first draw keep one and a restyle take the other
    title: { text: title, side: pos.titleside, font: barFont(settings, 2) },
    tickfont: barFont(settings, 0),
    ...colorbarExtras(settings),
    x: pos.x, xanchor: pos.xanchor, y: pos.y, yanchor: pos.yanchor,
    ypad: pos.ypad, ticklabelposition: pos.ticklabelposition,
    orientation: pos.orientation
  };
}

/**
 * The colour bar of a 3D scene (both panels' 3D views): the Cell Plot's, 12 px thick and 0.7 of the plot long, its title along the
 * bar in the plot's font.
 * @param {{textColor: string, fontSize?: number, fontFamily?: string}} th - the plot theme
 * @param {string} title - the bar's title (escaped)
 * @param {string} [exponentformat] - how small ticks are written, when the values are fractions
 */
export function sceneColourBar(th, title, exponentformat) {
  return { ...colourBar({ textColor: th.textColor, fontSize: th.fontSize, fontFamily: th.fontFamily, colorbarLength: 0.7 }, title),
    thickness: 12, outlinewidth: 0, ...(exponentformat !== undefined ? { exponentformat } : {}) };
}
