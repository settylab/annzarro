/**
 * What every palette and color map says about itself (palette-info-085): the words of the hover flyout of the palette
 * menus and the Map menu. Pure data and two readers; no imports. US spelling (the docs page is British).
 *
 * An entry is `is` (what it is and where it comes from), `use` (what it is for) and `note` (what is special, good or bad), each a
 * whole sentence so a translation takes whole sentences, and `facts` the Node test checks against the colors themselves
 * (colour-info.test.mjs), so a text cannot claim a safety that the colors lack:
 *  - `rg`: 'pass' (every color meets the red-green bar), 'fail', 'part' (a stated prefix does), or null (colors that are not fixed here);
 *  - `nearNoValue`: the gray (a color with almost no chroma) within 8 of the gray of cells without a value, if there is one;
 *  - for a map, `lightness` as drawn, low to high: 'up', 'down', 'peak' or 'mixed'.
 * No text names a version: a user does not need to know when a palette was added.
 *
 * The 84 maps that can be sampled into a palette have nine families (`SAMPLED_FAMILIES`) that supply `is` and `use`; a
 * map may add a `note` (`SAMPLED_NOTES`). A test holds that every sampled name has a family.
 */

/** The guide section the footer link of every palette and Map menu opens (docs/user-guide/cell-and-gene-plots.md, "Choosing colours"). */
// export-unused-ok: the Node test (colour-info.test.mjs) holds it
export const GUIDE = Object.freeze({
    colours: 'https://annzarro.readthedocs.io/en/latest/user-guide/cell-and-gene-plots.html#choosing-colours'
});

/** The special entries and the registry palettes, by the id a menu entry has (default, dataset, grouping, binned, classic, tol-*, hue, chroma, fromMap). */
// export-unused-ok: the Node test (colour-info.test.mjs) holds it
export const PALETTE_INFO = Object.freeze({
    default: {
        is: 'The seven Okabe-Ito colors, then six kept from AnnZarro\'s earlier default.',
        use: 'A sound first choice for up to 10 categories: the first 10, underlined, stay distinct under red-green color blindness.',
        note: 'The smaller blocks after the gap are generated colors, drawn from the 14th category on. They do not repeat before 64.',
        facts: { rg: 'part', nearNoValue: null }
    },
    dataset: {
        is: ({ key }) => (key ? `The colors stored with the dataset for this column (uns.${key}_colors), as scanpy writes them.` : 'The colors stored with the dataset for this column.'),
        use: 'Keeps the plot in step with figures made from the same dataset elsewhere.',
        note: 'Not colorblind-checked. If too few or invalid colors are stored, the default colors are drawn and the status line says why.',
        facts: { rg: null, nearNoValue: null }
    },
    grouping: {
        is: ({ title }) => (title ? `The colors of ${title}, as its Cell Grouping panel sets them: its palette, and any colors chosen by hand.`
            : 'The colors of the grouping, as its Cell Grouping panel sets them: its palette, and any colors chosen by hand.'),
        use: 'Keeps this plot in step with every panel that draws the grouping.',
        note: 'Not colorblind-checked as a set.',
        facts: { rg: null, nearNoValue: null }
    },
    binned: {
        is: 'Viridis over the bins in order: dark purple for the lowest bin, yellow for the highest.',
        use: 'Bins are ordered, and an even dark-to-light ramp shows the order.',
        note: 'Readable with color blindness and in grayscale.',
        facts: { rg: null, nearNoValue: null, lightness: 'up' }
    },
    classic: {
        is: 'AnnZarro\'s earlier default: ten strong colors close to tab10, then ten lighter ones.',
        use: 'Choose it to match figures made earlier with AnnZarro.',
        note: 'Not colorblind-safe: some pairs look alike under red-green color blindness.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    'tol-bright': {
        is: 'Paul Tol\'s bright scheme: six colors. Its gray is left out, because gray means "no value" here.',
        use: 'For up to 6 categories.',
        note: 'Distinct under red-green color blindness, less so under the rare blue-yellow kind.',
        facts: { rg: 'pass', nearNoValue: null }
    },
    'tol-vibrant': {
        is: 'Paul Tol\'s vibrant scheme: six saturated colors, its gray left out.',
        use: 'For up to 6 categories.',
        note: 'Distinct under red-green and blue-yellow color blindness.',
        facts: { rg: 'pass', nearNoValue: null }
    },
    'tol-muted': {
        is: 'Paul Tol\'s muted scheme: nine softer colors.',
        use: 'The colorblind-safe choice for 7 to 9 categories.',
        note: 'Distinct under red-green and blue-yellow color blindness.',
        facts: { rg: 'pass', nearNoValue: null }
    },
    hue: {
        is: 'Hues spaced evenly around the color wheel, one per category, at one saturation and lightness.',
        use: 'Gives any number of categories equal visual weight.',
        note: 'Not colorblind-safe. The colors depend on the number of categories, and neighbors look alike when there are many.',
        facts: { rg: null, nearNoValue: null }
    },
    chroma: {
        is: 'A ColorBrewer scheme, drawn through Chroma.js.',
        use: null,
        note: 'No longer listed; shown because this view stores it.',
        facts: { rg: null, nearNoValue: null }
    },
    fromMap: {
        is: 'Color maps and evenly spaced hues, cut into as many colors as there are categories.',
        use: 'Best for ordered categories such as stages or bins. For unordered ones, prefer a palette above.',
        note: null,
        facts: { rg: null, nearNoValue: null }
    }
});

/** The 18 stock discrete palettes (More palettes). "Not colorblind-safe" is `rg: 'fail'` in every entry that says it. */
// export-unused-ok: the Node test (colour-info.test.mjs) holds it
export const STOCK_INFO = Object.freeze({
    Accent: {
        is: 'ColorBrewer\'s Accent: four pale and four strong colors.',
        use: 'For up to 8 categories of which a few should stand out: give those the strong colors.',
        note: 'Not colorblind-safe. Its pale yellow is faint on a white background.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    Dark2: {
        is: 'ColorBrewer\'s Dark2: eight dark, saturated colors.',
        use: 'For up to 8 categories drawn as small points or thin lines on a light background.',
        note: 'Not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    Paired: {
        is: 'ColorBrewer\'s Paired: six hues, each as a light and a dark color.',
        use: 'For up to 12 categories that come in pairs, such as control and treated per sample.',
        note: 'Not colorblind-safe. The pairs line up only when the categories are ordered pair by pair.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    Pastel1: {
        is: 'ColorBrewer\'s Pastel1: nine pale colors.',
        use: 'For large filled areas such as bars, where strong colors would be heavy.',
        note: 'Faint as small points on a white background, and not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    Pastel2: {
        is: 'ColorBrewer\'s Pastel2: eight pale colors.',
        use: 'For large filled areas such as bars, where strong colors would be heavy.',
        note: 'Faint as small points on a white background, and not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    Set1: {
        is: 'ColorBrewer\'s Set1: nine bold colors.',
        use: 'For up to 8 categories.',
        note: 'Its ninth color is almost exactly the gray of cells without a value. Not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: '#999999' }
    },
    Set2: {
        is: 'ColorBrewer\'s Set2: eight medium-strength colors.',
        use: 'For up to 7 categories; softer than Set1.',
        note: 'Not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    Set3: {
        is: 'ColorBrewer\'s Set3: twelve light colors.',
        use: 'For up to 12 categories in filled areas.',
        note: 'Faint as small points on a white background, and not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    tab10: {
        is: 'Matplotlib\'s default ten colors.',
        use: 'For up to 10 categories; familiar from matplotlib figures.',
        note: 'Not colorblind-safe: some pairs look nearly the same under red-green color blindness. Its gray is close to the gray of cells without a value.',
        facts: { rg: 'fail', nearNoValue: '#7f7f7f' }
    },
    tab20: {
        is: 'Matplotlib\'s tab20: the ten tab10 hues, each as a dark and a light color.',
        use: 'For up to 20 categories, or 10 pairs.',
        note: 'Not colorblind-safe. Its grays are close to the gray of cells without a value.',
        facts: { rg: 'fail', nearNoValue: '#7f7f7f' }
    },
    tab20b: {
        is: 'Matplotlib\'s tab20b: five hues in four shades each.',
        use: 'For up to 5 groups with up to 4 ordered levels each.',
        note: 'Shades of one hue are close by design. Not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    tab20c: {
        is: 'Matplotlib\'s tab20c: blue, orange, green, purple and gray in four shades each.',
        use: 'For up to 4 groups with up to 4 ordered levels each.',
        note: 'One of its grays is exactly the gray of cells without a value, so avoid its last four colors. Not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: '#969696' }
    },
    RetroMetro: {
        is: 'Retro Metro: nine bright colors in rainbow order.',
        use: 'For up to 9 categories.',
        note: 'Neighbors in the order are similar. Not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    DutchField: {
        is: 'Dutch Field: nine vivid colors.',
        use: 'For up to 9 categories that must be told apart at a glance.',
        note: 'Distinct under red-green color blindness, less so under the rare blue-yellow kind.',
        facts: { rg: 'pass', nearNoValue: null }
    },
    RiverNights: {
        is: 'River Nights: nine colors running from dark red through purple and blue to green and yellow.',
        use: 'For up to 9 ordered categories, such as stages or time points.',
        note: 'Not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    SpringPastels: {
        is: 'Spring Pastels: nine soft colors.',
        use: 'For up to 9 categories in filled areas.',
        note: 'Not colorblind-safe.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    Tableau10: {
        is: 'Tableau\'s current ten colors.',
        use: 'For up to 10 categories; softer than tab10.',
        note: 'Not colorblind-safe: several pairs look nearly the same under red-green color blindness.',
        facts: { rg: 'fail', nearNoValue: null }
    },
    Plotly: {
        is: 'Plotly\'s default trace colors: the same ten as tab10.',
        use: 'For up to 10 categories.',
        note: 'Not colorblind-safe. Its gray is close to the gray of cells without a value.',
        facts: { rg: 'fail', nearNoValue: '#7f7f7f' }
    }
});

/** The nine families of the 84 sampled maps; the family says what a map is and what it is for. */
// export-unused-ok: the Node test (colour-info.test.mjs) holds it
export const SAMPLED_FAMILIES = Object.freeze({
    'brewer-seq': {
        maps: 'Blues BuGn BuPu GnBu Greens Greys Grays OrRd Oranges PuBu PuBuGn PuRd Purples RdPu Reds YlGn YlGnBu YlOrBr YlOrRd',
        is: 'A ColorBrewer sequential map, light to dark.',
        use: 'For ordered categories such as stages or doses: darker is further along.',
        note: 'The order survives grayscale print.'
    },
    'brewer-div': {
        maps: 'BrBG PRGn PiYG PuOr RdBu RdGy RdYlBu RdYlGn Spectral',
        is: 'A ColorBrewer diverging map: two hues that meet in a pale middle.',
        use: 'For ordered categories with a meaningful middle, such as low, neutral, high.',
        note: null
    },
    uniform: {
        maps: 'viridis plasma inferno magma cividis rocket mako flare crest',
        is: 'A perceptually uniform map from matplotlib or seaborn: even steps in lightness.',
        use: 'For ordered categories; the order stays readable with color blindness and in grayscale.',
        note: null
    },
    div: {
        maps: 'bwr coolwarm seismic vlag',
        is: 'A diverging map: blue to red through a pale middle.',
        use: 'For ordered categories with a meaningful middle, such as low, neutral, high.',
        note: null
    },
    'div-dark': {
        maps: 'berlin managua vanimo icefire',
        is: 'A diverging map with a near-black middle.',
        use: 'For ordered categories with a meaningful middle.',
        note: 'The middle stands out on a light background and nearly disappears on the dark theme.'
    },
    cyclic: {
        maps: 'twilight twilight_shifted hsv',
        is: 'A cyclic map: it ends on the color it starts with.',
        use: 'For categories on a cycle, such as cell-cycle phase or time of day.',
        note: 'Sampled as a palette, the first and the last category get the same color.'
    },
    gray: {
        maps: 'binary gist_yarg gist_yerg gray grey gist_gray gist_grey',
        is: 'A grayscale ramp.',
        use: 'For ordered categories in black-and-white print.',
        note: 'One end is white and one black; each disappears on the matching background.'
    },
    'classic-seq': {
        maps: 'afmhot autumn bone cool copper gist_heat hot pink spring summer winter Wistia CMRmap cubehelix gnuplot2',
        is: 'An older sequential map from matplotlib.',
        use: 'For ordered categories, when matching existing figures.',
        note: 'Its steps are uneven; viridis or cividis show an order more faithfully.'
    },
    rainbow: {
        maps: 'brg flag gist_earth gist_ncar gist_rainbow gist_stern gnuplot jet nipy_spectral ocean prism rainbow terrain turbo',
        is: 'A rainbow or multi-band map: the hue turns several times and lightness goes up and down.',
        use: 'Gives many different-looking colors, with no readable order.',
        note: 'Hard to read with color blindness. Use it to match existing figures.'
    }
});

/** The family of a sampled map, by name. */
// export-unused-ok: the Node test (colour-info.test.mjs) holds it
export const SAMPLED_FAMILY_OF = Object.freeze(Object.fromEntries(
    Object.entries(SAMPLED_FAMILIES).flatMap(([family, f]) => f.maps.split(' ').map((m) => [m, family]))
));

const DARK_START = 'Starts near black, which disappears on the dark theme.';

/** A note of one map. `after: true` adds it after the family's note; otherwise it replaces it. */
// export-unused-ok: the Node test (colour-info.test.mjs) holds it
export const SAMPLED_NOTES = Object.freeze({
    RdYlGn: { note: 'Its red and green ends are hard to tell apart under red-green color blindness.' },
    RdGy: { note: 'Its red and dark gray ends are hard to tell apart under red-green color blindness.' },
    Grays: { note: 'The same colors as Greys.' },
    Greys: { note: 'The order survives grayscale print. One end is white and disappears on a white background.' },
    gray: { after: true, note: 'The same ramp under four names.' },
    grey: { after: true, note: 'The same ramp under four names.' },
    gist_gray: { after: true, note: 'The same ramp under four names.' },
    gist_grey: { after: true, note: 'The same ramp under four names.' },
    binary: { after: true, note: 'The same ramp under three names.' },
    gist_yarg: { after: true, note: 'The same ramp under three names.' },
    gist_yerg: { after: true, note: 'The same ramp under three names.' },
    cividis: { note: 'Built for color blindness: it runs from blue to yellow only.' },
    inferno: { note: DARK_START },
    magma: { note: DARK_START },
    rocket: { note: DARK_START },
    mako: { note: DARK_START },
    turbo: { note: 'A smoother replacement for jet, by Google. Still a rainbow: no readable order.' },
    jet: { note: 'The classic rainbow map. Hard to read with color blindness; no readable order.' }
});

const SEQ_AGAIN = 'Turn on Reverse for the usual light = low.';
const GLOW = 'For amounts where high values should glow.';
const NEAR_BLACK = 'Low values are near black: they disappear on the dark theme and dominate a light one.';
const BANDS = 'Its bright bands suggest boundaries that are not in the data, and it is hard to read with color blindness. Prefer Viridis.';

/** The 21 maps of the Map menu. Low and high are as drawn without Reverse. */
// export-unused-ok: the Node test (colour-info.test.mjs) holds it
export const MAP_INFO = Object.freeze({
    Viridis: {
        is: 'Perceptually uniform: dark purple (low) through green to yellow (high).',
        use: 'A sound choice for any amount: expression, counts, scores.',
        note: 'Reads correctly with color blindness and in grayscale.',
        facts: { lightness: 'up' }
    },
    Cividis: {
        is: 'Perceptually uniform: dark blue (low) to yellow (high), built to look alike with and without red-green color blindness.',
        use: 'For figures that must work for every reader.',
        note: 'Reads correctly in grayscale.',
        facts: { lightness: 'up' }
    },
    Inferno: {
        is: 'Perceptually uniform: black (low) through red and orange to pale yellow (high).',
        use: GLOW,
        note: NEAR_BLACK,
        facts: { lightness: 'up' }
    },
    Magma: {
        is: 'Perceptually uniform: black (low) through purple and pink to pale yellow (high).',
        use: GLOW,
        note: NEAR_BLACK,
        facts: { lightness: 'up' }
    },
    Plasma: {
        is: 'Perceptually uniform: dark blue (low) through magenta to yellow (high).',
        use: 'For amounts; more colorful than Viridis.',
        note: 'Reads correctly with color blindness and in grayscale.',
        facts: { lightness: 'up' }
    },
    Blues: {
        is: 'Plotly\'s Blues: dark blue (low) to light gray (high).',
        use: `A one-hue ramp for amounts. ${SEQ_AGAIN}`,
        note: null,
        facts: { lightness: 'up' }
    },
    Reds: {
        is: 'Plotly\'s Reds: light gray (low) to dark red (high).',
        use: 'A one-hue ramp for amounts, light = low as it is.',
        note: null,
        facts: { lightness: 'down' }
    },
    Greens: {
        is: 'ColorBrewer\'s Greens, drawn dark green (low) to near white (high).',
        use: `A one-hue ramp for amounts. ${SEQ_AGAIN}`,
        note: 'The light end fades on a white background.',
        facts: { lightness: 'up' }
    },
    Greys: {
        is: 'Black (low) to white (high).',
        use: `For grayscale print. ${SEQ_AGAIN}`,
        note: 'Black disappears on the dark theme, white on the light one.',
        facts: { lightness: 'up' }
    },
    YlGnBu: {
        is: 'ColorBrewer\'s YlGnBu, drawn dark blue (low) through green to pale yellow (high).',
        use: 'For amounts, with more color steps than a one-hue ramp. Turn on Reverse for light = low.',
        note: 'The order survives grayscale print.',
        facts: { lightness: 'up' }
    },
    YlOrRd: {
        is: 'ColorBrewer\'s YlOrRd, drawn dark red (low) through orange to pale yellow (high).',
        use: 'For amounts, with more color steps than a one-hue ramp. Turn on Reverse for light = low.',
        note: 'The order survives grayscale print.',
        facts: { lightness: 'up' }
    },
    Hot: {
        is: 'Black (low) through red and yellow to white (high).',
        use: 'A heat ramp for amounts.',
        note: 'Its steps are uneven; Inferno covers similar colors evenly.',
        facts: { lightness: 'up' }
    },
    Blackbody: {
        is: 'Black (low) through red, yellow and white to pale blue (high).',
        use: 'A heat ramp for amounts.',
        note: 'The brightest color sits below the top of the range, so the highest values look dimmer than those just under them.',
        facts: { lightness: 'peak' }
    },
    Earth: {
        is: 'Blue (low) through green, yellow and brown to white (high), like a terrain map.',
        use: 'For a map-like look.',
        note: 'Lightness rises, falls and rises again, so it does not show an order reliably.',
        facts: { lightness: 'mixed' }
    },
    Electric: {
        is: 'Black (low) through purple and orange to pale yellow (high).',
        use: GLOW,
        note: 'Low values are near black and disappear on the dark theme.',
        facts: { lightness: 'up' }
    },
    RdBu: {
        is: 'Plotly\'s RdBu: blue (low) through gray to red (high).',
        use: 'For signed values such as fold changes and z-scores. Turn on Center so that gray sits at zero.',
        note: 'Blue is low here, the opposite of matplotlib\'s RdBu. Values near zero share their gray with cells outside a linked table.',
        facts: { lightness: 'peak' }
    },
    Picnic: {
        is: 'Blue (low) through white to red (high).',
        use: 'For signed values. Turn on Center so that white sits at zero.',
        note: 'The white middle disappears on a white background: values near zero look absent.',
        facts: { lightness: 'peak' }
    },
    Bluered: {
        is: 'Pure blue (low) straight to pure red (high), through purple.',
        use: 'For two-sided values where only the direction matters.',
        note: 'It has no neutral middle: zero is purple even with Center. Prefer RdBu to show values near zero as neutral.',
        facts: { lightness: 'mixed' }
    },
    Portland: {
        is: ({ startsWith }) => `Blue (low) through teal, yellow and orange to red (high).${startsWith === 'Portland' ? ' The map a Cell or Gene Plot starts with.' : ''}`,
        use: 'Strong contrast across the whole range, for exploring on screen.',
        note: 'Yellow, in the middle, is its brightest color, so the order is lost in grayscale and weakened by color blindness. For figures, prefer Viridis or Cividis.',
        facts: { lightness: 'peak' }
    },
    Rainbow: {
        is: 'A full rainbow: purple and blue (low) through green and yellow to red (high).',
        use: 'For matching older figures.',
        note: BANDS,
        facts: { lightness: 'mixed' }
    },
    Jet: {
        is: 'The classic jet rainbow: dark blue (low) through cyan and yellow to dark red (high).',
        use: 'For matching older figures.',
        note: BANDS,
        facts: { lightness: 'mixed' }
    }
});

// --------------------------------------------------------------------------------------------------------------- the readers

/** A field that is a sentence or a function of the context. */
const field = (v, ctx) => (typeof v === 'function' ? v(ctx || {}) : v);

/** `{name, lines}` for the flyout from an entry's fields and the sentences that follow them (muted). */
function lines(entry, ctx, ...after) {
    const out = [];
    const is = field(entry.is, ctx);
    const use = field(entry.use, ctx);
    const note = field(entry.note, ctx);
    if (is) out.push({ text: is });
    if (use) out.push({ text: use });
    if (note) out.push({ text: note, kind: 'muted' });
    for (const text of after) if (text) out.push({ text, kind: 'muted' });
    return out;
}

/** The sentence about colors past a palette's own: generated ones, which the checked palettes say are not checked. */
function pastOwn(k, checked) {
    return `Past its ${k} colors, generated colors follow${checked ? ', which are not colorblind-checked' : ''}.`;
}

/**
 * The flyout's content for an entry of `paletteOptions`, or null when the entry has nothing to say.
 * @param {{value: string, text: string, kind: string, binned?: boolean}} entry
 * @param {Object} [ctx]
 * @param {number} [ctx.count] - the palette's own colors (its strip's count)
 * @param {boolean} [ctx.binned] - a binned factor's menu: maps are sampled over the bins in order
 * @param {{key?: string, title?: string}} [ctx.of] - the column or grouping that Dataset or Grouping colors name
 * @returns {{name: string, lines: Array<{text: string, kind?: string}>}|null}
 */
// export-unused-ok: the pickers consume it from the next commit; the Node test (colour-info.test.mjs) holds it now
export function paletteInfo(entry, { count = 0, binned = false, of = {} } = {}) {
    if (!entry) return null;
    const name = entry.text;
    const ctx = of;
    const own = (info, extra) => ({ name, lines: lines(info, ctx, extra) });
    switch (entry.kind) {
        case 'registry': {
            if (entry.value === 'classic' || (entry.value.startsWith('tol-') && PALETTE_INFO[entry.value])) {
                const info = PALETTE_INFO[entry.value];
                return own(info, pastOwn(count, info.facts.rg === 'pass'));
            }
            return own(PALETTE_INFO.default);
        }
        case 'dataset': return own(PALETTE_INFO.dataset);
        case 'grouping': return own(PALETTE_INFO.grouping);
        case 'stock': {
            const info = STOCK_INFO[entry.value];
            return info ? own(info, pastOwn(count, info.facts.rg === 'pass')) : null;
        }
        case 'sampled': {
            if (entry.binned) return own(PALETTE_INFO.binned);
            if (entry.value === 'hue') return own(PALETTE_INFO.hue);
            if (entry.value.startsWith('chroma:')) return own(PALETTE_INFO.chroma);
            const family = SAMPLED_FAMILIES[SAMPLED_FAMILY_OF[entry.value]];
            if (!family) return null;
            const special = SAMPLED_NOTES[entry.value];
            const note = special ? (special.after ? `${family.note} ${special.note}` : special.note) : family.note;
            const sentence = binned ? 'Each bin takes an evenly spaced color along the map, in order.'
                : 'Each category takes an evenly spaced color along the map, so the colors shift when the number of categories changes.';
            return { name, lines: lines({ is: family.is, use: family.use, note }, ctx, sentence) };
        }
        default:
            return entry.title ? { name, lines: [{ text: entry.title }] } : null;
    }
}

/** The folded heading of a palette menu ("From a color map"): what is inside it. */
// export-unused-ok: the pickers consume it from the next commit; the Node test (colour-info.test.mjs) holds it now
export function paletteGroupInfo(label) {
    return { name: label, lines: lines(PALETTE_INFO.fromMap, {}) };
}

/**
 * The flyout's content for a map of the Map menu, or null for a name without a text.
 * @param {string} name
 * @param {Object} [o]
 * @param {boolean} [o.reversed] - Reverse is on: a sentence says low and high are swapped
 * @param {string} [o.startsWith] - the map a Cell or Gene Plot starts with (Portland says so only while it is this)
 */
// export-unused-ok: the pickers consume it from the next commit; the Node test (colour-info.test.mjs) holds it now
export function mapInfo(name, { reversed = false, startsWith = '' } = {}) {
    const info = MAP_INFO[name];
    if (!info) return null;
    return { name, lines: lines(info, { startsWith }, reversed ? 'Reverse is on: low and high are swapped.' : '') };
}
