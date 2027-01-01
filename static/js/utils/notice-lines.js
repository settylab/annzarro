/** The coverage notice of an exported image (panel-surface.js coverageAnnotation), its reasons broken into lines that end inside an image of that width, no more of them than leave the plot its room. */

/** One character of the notice's text: an escaped one is never cut in two. */
const CHAR = '(?:&[a-z#\\d]+;|[^&])';
const chars = (text) => text.match(new RegExp(CHAR, 'g')) || [];
/** A reason, "name: what is wrong: more", whose first line of `room` characters says what is wrong: a long name is shortened for it. */
function brief(reason, room) {
    const [name, what, ...more] = reason.split(': '), left = Math.max(6, room - chars(what || '').length - 5);
    return what && chars(name).length > left ? [`${chars(name).slice(0, left).join('')}…`, what, ...more].join(': ') : reason;
}
const PATH = `(^|[\\s'"(])(?:[a-z][a-z\\d+.-]*://|[a-z]:[\\\\/]|\\\\\\\\|/)`;
const PATHS = [`${PATH}(?:(?:[^:'"]|:(?!\\s))*?[\\\\/])?([^\\\\/:'"]+?\\.(?:zarr|h5ad))(?![\\w.])`, `${PATH}(?:[^\\s'"]*[\\\\/])?([^\\s\\\\/:'"]+)`].map((one) => new RegExp(one, 'gi'));
/** A reason as an image says it: an image is shown to others, so of a path or an address only the last name stays; and that a read failed is said once. */
export function forImage(reason) {
    return PATHS.reduce((text, one) => text.replace(one, '$1$2'), reason.replace(/(failed to read): Failed to read .+?(?=: |$)/, '$1'));
}
/** `lines` (the count of cells, then the reasons, the gravest first) in `most` of them, of which the last counts the reasons left out. */
function fewer(lines, most) {
    const [head, ...first] = lines, out = first.splice(most - 2).reduce((n, one) => n + (Number((/^\.\.\.and (\d+) more$/.exec(one) || [])[1]) || 1), 0);
    return [head, ...first, `and ${out} more reasons`];
}
/** The widest a character of the notice is on average, in px (11 px text). */
const CHAR_PX = 6.2;

/**
 * `<br />` is a break made here, `<br>` one between two reasons. A notice fitted once keeps its words in `whole`, so it can be fitted again, to another size.
 * @param {Object} annotation
 * @param {number} width - the image's, in CSS px
 * @param {number} [right] - its right margin: the notice ends where the plot does
 * @param {number} height - the image's: the notice takes a third of it at most, but for the three (or fewer) there are to say: long names are shortened first, what is cut ends in "…", and reasons without a line are counted
 * @returns {Object} a copy
 */
export function fitNotice(annotation, width, right = 0, height = Infinity) {
    const n = Math.max(20, Math.floor((width - right - 16) / CHAR_PX)), parts = new RegExp(`${CHAR}{1,${n}}(?:\\s|$)|${CHAR}{${n}}`, 'g');
    const whole = annotation.whole || String(annotation.text), broken = (line) => (line.startsWith('<b>') ? [line] : line.match(parts) || [line]);
    const lines = whole.split('<br>'), most = Math.max(Math.min(3, lines.length), Math.floor((height / 3 - 16) / 15));
    let reasons = lines.map(broken);
    if (reasons.flat().length > most) reasons = (lines.length > most ? fewer((annotation.low || whole).split('<br>'), most) : lines).map((line) => broken(brief(line, n)));
    for (let over = reasons.flat().length - most; over > 0; over--) {
        const longest = reasons.reduce((a, b) => (b.length > a.length ? b : a));
        longest.pop();
        longest.push(`${longest.pop().replace(/[\s:…]+$/, '')}…`);
    }
    const text = reasons.map((lines) => lines.join('<br />')).join('<br>');
    return { ...annotation, text, ...(text !== whole && { whole }) };
}

/** Top margin (px) an export needs to show the coverage annotation's lines. */
export function coverageMarginFor(annotation) {
    if (!annotation) return 0;
    return 15 * String(annotation.text).split(/<br(?: \/)?>/).length + 16;
}
