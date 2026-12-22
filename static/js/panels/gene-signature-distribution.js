/** The Gene Signature panel's Distribution button: a Count Plot of the score, off while the signature has no gene. */
const TIP = 'Open a Cell Count Plot of this score (z-score mean of X) beside the panel';

export function createDistributionButton(el, open) {
    return el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary gsig-distribution',
        data: { distribution: '' }, on: { click: open } }, 'Distribution');
}

export function paintDistributionButton(button, genes) {
    button.disabled = !genes;
    button.title = genes ? TIP : 'A score needs genes. Tick at least one first.';
}
