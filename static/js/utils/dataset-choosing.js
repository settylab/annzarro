/**
 * "Choose datasets…": the way from a part of the page that has no dataset browser at hand to the one the page has.
 * What is asked for is in dataset-browser-several.js.
 */
let ask = null;

/** The dataset browser, once it is made: `open(several)` shows it and settles when it has closed. */
export function offerChoosing(open) {
    ask = open;
}

/**
 * Let the user tick datasets. Nothing is opened, whatever they choose.
 * @param {import('./dataset-browser-several.js').Several} several
 * @returns {Promise<void>} settles when the dialog has closed; at once where the page has no dataset browser yet
 */
// export-unused-ok: the Agents panel calls it
export async function chooseDatasets(several) {
    if (ask) await ask(several);
}
