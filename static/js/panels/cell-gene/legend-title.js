/**
 * The titles of the Cell-Gene Plot's legends, fitted to the legend column: wrapped at spaces, cut with an ellipsis where the
 * room ends (the whole title is then the hover's). Pure.
 */
import { CHAR_EM, esc } from '../../utils/scene-3d.js';
import { VOCABULARY } from '../../utils/vocabulary.js';

const W = VOCABULARY.cellGene;
export const TITLE_LINES = 3;

/** How many characters a line of the legend column holds at the figure's width; with no width known, any. */
export function legendChars(model, th, x) {
    if (!model.pixels || !(model.pixels.width > 0)) return Infinity;
    const px = Math.max(model.pixels.width - 20, 1) * (1 - x);
    return Math.max(4, Math.floor(px / (CHAR_EM * (th.fontSize || 12))));
}

/**
 * A legend title fitted to the legend column: each of its lines wrapped at spaces to `chars` characters, at most
 * TITLE_LINES lines, a word or a last line too long cut with an ellipsis. Returns the markup and, when anything was cut,
 * the whole title for the hover (`full`, else null).
 * @param {string[]} lines
 * @param {number} chars
 * @param {number} [most] - the most lines it takes (TITLE_LINES, or fewer in a short slot; 0: no title, all in the hover)
 * @returns {{text: string, full: (string|null)}}
 */
export function fitTitle(lines, chars, most = TITLE_LINES) {
    if (most < 1) return { text: '', full: lines.join(' · ') };
    const out = [];
    let cut = false;
    const push = (line) => {
        if (out.length < most) { out.push(line); return; }
        cut = true;
        const last = out[most - 1];
        out[most - 1] = cutOff(last, chars);
    };
    for (const line of lines) {
        let now = '';
        for (const word of words(line)) {
            const w = word.length > chars ? `${word.slice(0, chars - 1)}…` : word;
            if (w !== word) cut = true;
            if (!now) now = w;
            else if (now.length + 1 + w.length <= chars) now = `${now} ${w}`;
            else { push(now); now = w; }
        }
        push(now);
    }
    if (cut && out.length === most && !out[most - 1].endsWith('…')) out[most - 1] = cutOff(out[most - 1], chars);
    return { text: out.map(esc).join('<br>'), full: cut ? lines.join(' · ') : null };
}

/** A line with its ellipsis; the dot that joins a statistic to its layer never stands before it. */
const cutOff = (line, chars) => `${line.slice(0, Math.max(chars - 1, 1)).replace(/[\s·]+$/, '')}…`;

/** Give the slots that are `short` of title lines what the column has left over, in order, a whole line (`line`, paper) at a time. */
export function growForTitles(slots, total, line, short) {
    let spare = total - slots.reduce((a, s) => a + s, 0);
    short.forEach((lines, i) => {
        for (let k = 0; k < lines && spare >= line + 1e-6; k += 1) { slots[i] += line + 1e-6; spare -= line + 1e-6; }
    });
}

/** A line's words for wrapping: a bracketed part such as "(> 0)" is one word, so it never breaks inside. */
function words(line) {
    const out = [];
    let open = null;
    for (const w of String(line).split(' ')) {
        if (open !== null) {
            open = `${open} ${w}`;
            if (w.includes(')')) { out.push(open); open = null; }
        } else if (w.startsWith('(') && !w.includes(')')) {
            open = w;
        } else {
            out.push(w);
        }
    }
    if (open !== null) out.push(open);
    return out;
}

/**
 * A size legend's title and, when its dots are drawn 1:N, the note that says so, in `most` lines: the note on a line of its
 * own, or, where only one line is left, after the title on that line.
 * @returns {{fitted: object, noted: boolean}} `noted`: the note takes a line of its own, under the title
 */
export function sizeTitle(k, entry, most, scale) {
    if (!(scale > 1) || most < 1) return { fitted: fitTitle(k.lines, entry.titleChars, most), noted: false };
    if (most > 1) return { fitted: fitTitle(k.lines, entry.titleChars, most - 1), noted: true };
    const note = W.legendScaled(scale);
    const room = entry.titleChars - note.length - 1;
    if (room < 8) return { fitted: fitTitle(k.lines, entry.titleChars, 0), noted: true };
    const fitted = fitTitle([k.lines.join(' · ')], room, 1);
    return { fitted: { ...fitted, text: `${fitted.text} ${esc(note)}`, name: 'size legend scale' }, noted: false };
}
