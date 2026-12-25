/**
 * "Choose datasets…": the way from a part of the page that is not main.js to the one dataset browser, which main.js makes.
 * What is asked for is in dataset-browser-several.js.
 */
let ask = null;

/** main.js: `open(several)` shows the browser and settles when it has closed. */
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
