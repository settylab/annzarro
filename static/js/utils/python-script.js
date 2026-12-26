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
import { copyText } from './clipboard.js';
import { saveTextFile } from './download-file.js';
import { notFinal } from './load-scope.js';

/** `{script, name}` for the plot `gd`; throws with a sentence for the user. */
async function scriptOf(gd) {
    const why = notFinal(gd);
    if (why) throw new Error(`${why} Try again when it is drawn.`);
    const size = gd.__exportOptions();
    const recipe = figureRecipe(gd, { how: 'full', format: 'png', ...size });
    const dataset = recipe && recipe.panel_set && recipe.panel_set.dataset;
    if (!dataset) throw new Error('No dataset is open.');
    const response = await csrfFetch(`${appUrl('/api/v1/export/python')}?dataset_path=${encodeURIComponent(dataset)}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ view: recipe.panel_set.view, panel: recipe.panel, width: size.width, height: size.height, scale: size.scale,
            background: size.transparent ? 'transparent' : 'opaque' }),
    });
    let body;
    try { body = await response.json(); } catch { throw new Error('AnnZarro did not answer.'); }
    if (!response.ok || !body.script) throw new Error(body.error || 'AnnZarro did not answer.');
    return body;
}

/**
 * @param {HTMLElement} gd - the plot
 * @param {'copy'|'save'} how
 * @returns {Promise<string>} what happened, for the line under the buttons
 */
export async function pythonFile(gd, how) {
    try {
        const { script, name } = await scriptOf(gd);
        if (how === 'save') {
            saveTextFile(script, name, 'text/x-python');
            return `Saved ${name}.`;
        }
        if (!await copyText(script)) return 'Could not copy: try Save Python.';
        return 'Python copied.';
    } catch (error) {
        return `No Python file: ${error.message}`;
    }
}
