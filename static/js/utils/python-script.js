/**
 * "Copy Python" and "Save Python" of a plot's Export options: a Python file that makes the plot again with the package's `export_panels`.
 *
 * The page sends what the plot's figure would carry as its recipe (the view, the plot's tile id) and the size Export would use; the
 * server writes the file (annzarro/headless/script.py: the one generator), cut to the plot and the panels it reads, with the dataset's
 * path only where this user may be shown it.
 */
import { appUrl } from './app-url.js';
import { csrfFetch } from './csrf.js';
import { figureRecipe } from './plot-export.js';
import { copyMade } from './clipboard.js';
import { saveTextFile } from './download-file.js';
import { notFinal } from './load-scope.js';

let ownerProof = () => ({});

/** The headers that show this page is the owner's, set by the Agents interface where it runs (agents/boot.js). */
export function setOwnerProof(headers) {
    ownerProof = headers;
}

/** The request for the file of the plot `gd`, made at once (nothing awaited); throws with a sentence for the user. */
function requestOf(gd) {
    const why = notFinal(gd);
    if (why) throw new Error(`${why} Try again when it is drawn.`);
    const size = gd.__exportOptions();
    const recipe = figureRecipe(gd, { how: 'full', format: 'png', ...size });
    const dataset = recipe && recipe.panel_set && recipe.panel_set.dataset;
    if (!dataset) throw new Error('No dataset is open.');
    return { proof: ownerProof(), url: `${appUrl('/api/v1/export/python')}?dataset_path=${encodeURIComponent(dataset)}`,
        body: JSON.stringify({ view: recipe.panel_set.view, panel: recipe.panel, width: size.width, height: size.height, scale: size.scale,
            background: size.transparent ? 'transparent' : 'opaque' }) };
}

/** `{script, name}` as the server writes it for `request`. */
async function fileOf({ proof, url, body }) {
    const response = await csrfFetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', ...proof }, body });
    let made;
    try { made = await response.json(); } catch { throw new Error('AnnZarro did not answer.'); }
    if (!response.ok || !made.script) throw new Error(made.error || 'AnnZarro did not answer.');
    return made;
}

/**
 * "Copy Python", here and under "Drawn for you": copy the file `make` asks for (utils/clipboard.js copyMade).
 * @param {string} key - everything the file is made from
 * @param {() => Promise<string>} make
 * @param {string} refused - the sentence where this browser takes no copy at all
 * @returns {Promise<string>} what happened, for the line under the buttons
 */
export async function copyPython(key, make, refused) {
    try {
        const how = await copyMade(key, make);
        if (how === 'copied') return 'Python copied.';
        return how === 'again' ? 'The Python code is ready. Press Copy Python again.' : refused;
    } catch (error) {
        return `No Python file: ${error.message}`;
    }
}

/**
 * @param {HTMLElement} gd - the plot
 * @param {'copy'|'save'} how
 * @returns {Promise<string>} what happened, for the line under the buttons
 */
export async function pythonFile(gd, how) {
    try {
        const request = requestOf(gd);
        if (how === 'copy') return await copyPython(`${request.url} ${JSON.stringify(request.proof)} ${request.body}`, async () => (await fileOf(request)).script, 'Could not copy: try Save Python.');
        const { script, name } = await fileOf(request);
        saveTextFile(script, name, 'text/x-python');
        return `Saved ${name}.`;
    } catch (error) {
        return `No Python file: ${error.message}`;
    }
}
