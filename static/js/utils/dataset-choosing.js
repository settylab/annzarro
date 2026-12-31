/**
 * "Choose datasets…": the way from a part of the page that has no dataset browser at hand to the one the page has.
 * What is asked for is in dataset-browser-several.js.
 */
let browser = null;
let choosing = 0;

/** The dataset browser, once it is made: `open(several)` shows it and settles when it has closed, `close` closes it. */
export function offerChoosing({ open, close }) {
    browser = { open, close };
}

/**
 * Let the user tick datasets. Nothing is opened, whatever they choose.
 * @param {import('./dataset-browser-several.js').Several} several
 * @returns {Promise<void>} settles when the dialog has closed; at once where the page has no dataset browser yet
 */
export async function chooseDatasets(several) {
    if (!browser) return;
    choosing += 1;
    try { await browser.open(several); } finally { choosing -= 1; }
}

/** What is being chosen cannot be given any more (the page was locked). A dataset browser opened for something else stays. */
export function endChoosing() {
    if (choosing) browser.close();
}
