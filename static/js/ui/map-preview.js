/**
 * What a Values pop-over shows of its color map and its level palette (A5 V1, values-popover-sliders-082 section 3): a strip of the map
 * under the Map select, the direction in Reverse's label, and chips of the level colors. A preview shows what is drawn: it takes the
 * map and its direction from the same function the figure takes them from (`resolvedScale`, Cell-Gene `styleOf`), never from a stored key
 * or a second default, and its stops from `scaleStops`, synchronously, so no off-screen plot is drawn.
 */
import { scaleStops, scaleGradient, scaleDirection } from '../utils/color-scales.js';
import { VOCABULARY } from '../utils/vocabulary.js';

const V = VOCABULARY.values;
/** The chips shown before "+N". */
const CHIPS_MAX = 12;

/** The words that say a strip's direction: "RdBu, reversed: low values left, high right." */
// export-unused-ok: the Node tests state the sentence
export const stripSentence = (map, reversed) => V.stripLabel(map, reversed);

/** Reverse's label: the direction as drawn for a sequential map ("Reverse (now light → dark)"), else the word alone. */
export function reverseText(word, map, reversed) {
    const direction = scaleDirection(map, reversed);
    return direction ? V.reverseNow(direction) : word;
}

/**
 * The strip under a Map select, 10 px high, low values left. `aria-hidden`: the direction is carried by a visually hidden sentence the
 * select is described by, never by color alone.
 * @param {Object} o
 * @param {Function} o.el - the page's element maker (D.el)
 * @param {string} o.id - the id of the sentence (the select's `aria-describedby`)
 * @returns {{element: HTMLElement, sentence: HTMLElement, set: (map: string, reversed: boolean) => void}}
 */
export function createMapStrip({ el, id }) {
    const strip = el('div', { class: 'az-pop-strip', aria: { hidden: 'true' } });
    const sentence = el('span', { class: 'visually-hidden', id });
    return {
        element: strip, sentence,
        set(map, reversed) {
            const stops = scaleStops(map);
            strip.hidden = !stops;
            strip.style.background = stops ? scaleGradient(stops, !!reversed) : '';
            const text = stripSentence(map, !!reversed);
            strip.title = text;
            sentence.textContent = text;
        }
    };
}

/**
 * The chips of the level colors drawn now: up to `CHIPS_MAX` of 12 by 12 px, then "+N". `aria-hidden`; the select's description says how
 * many are shown.
 * @returns {{element: HTMLElement, sentence: HTMLElement, set: (colours: string[]) => void}}
 */
export function createChips({ el, id }) {
    const chips = el('span', { class: 'az-pop-chips', aria: { hidden: 'true' } });
    const sentence = el('span', { class: 'visually-hidden', id });
    return {
        element: chips, sentence,
        set(colours) {
            const shown = colours.slice(0, CHIPS_MAX);
            chips.replaceChildren(...shown.map(() => el('span', { class: 'az-pop-chip' })));
            shown.forEach((colour, i) => { chips.children[i].style.background = colour; });
            if (colours.length > shown.length) chips.append(el('span', { class: 'az-pop-chips__more', text: `+${colours.length - shown.length}` }));
            chips.hidden = !colours.length;
            sentence.textContent = colours.length ? V.levelColorsShown(shown.length, colours.length) : '';
        }
    };
}
