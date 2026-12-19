/**
 * The box with the part number in the header ("Part 3 of 957"): what is typed in it, and what it shows.
 *
 * Enter, a change or an arrow of the box asks for the part. The header is written again whenever a step ends; a number being
 * typed stays in the box then, until it is asked for or the box is left. A box left without a change, or emptied, says the
 * part shown again.
 */
let typing = false;

const partBox = () => document.getElementById('subset-part-input');

/** Bind the box. `goTo(part)` asks for a part (0-based; NaN for an emptied box), `refresh()` writes the header again. */
export function bindPartBox({ goTo, refresh }) {
    const input = partBox();
    if (!input) return;
    const ask = () => {
        typing = false;
        goTo(input.value === '' ? NaN : Number(input.value) - 1);
    };
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') ask(); });
    input.addEventListener('change', ask);
    input.addEventListener('input', () => { typing = true; });
    input.addEventListener('blur', () => {
        if (!typing) return;
        typing = false;
        refresh();
    });
}

/** Say part `part` (0-based) of `parts` in the box, unless a number is being typed there. */
export function showPart(part, parts) {
    const input = partBox();
    if (!input) return;
    if (!typing) input.value = String(part + 1);
    input.max = String(parts);
}
