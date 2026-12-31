/**
 * "Copy Python" and "Save Python" of a plot's Export options: a Python file that makes the plot again with the package's `export_panels`.
 *
 * The page sends what the plot's figure would carry as its recipe (the view, the plot's tile id) and the size Export would use; the
 * server writes the file (annzarro/headless/script.py: the one generator), cut to the plot and the panels it reads, with the dataset's
 * path only where this user may be shown it.
 *
 * "Copy plain Python" and "Save plain Python" (a Cell Plot) take the same way with what the plot drew (plain-python.js): the file
 * draws with matplotlib and holds no view.
 */
import { appUrl } from './app-url.js';
import { csrfFetch } from './csrf.js';
import { figureRecipe, fullImage } from './plot-export.js';
import { copyMade } from './clipboard.js';
import { saveTextFile } from './download-file.js';
import { notFinal } from './load-scope.js';
import { drawnFacts, saidBeside } from './plain-python.js';

let ownerProof = () => ({});

/** The headers that show this page is the owner's, set by the Agents interface where it runs (agents/boot.js). */
export function setOwnerProof(headers) {
    ownerProof = headers;
}

/** The request for the file of the plot `gd`, made at once (nothing awaited); throws with a sentence for the user. */
function requestOf(gd, plain) {
    const why = notFinal(gd);
    if (why) throw new Error(`${why} Try again when it is drawn.`);
    const size = gd.__exportOptions();
    const recipe = figureRecipe(gd, { how: 'full', format: 'png', ...size, quiet: plain });       // the short file holds no view
    const dataset = recipe && recipe.panel_set && recipe.panel_set.dataset;
    if (!dataset) throw new Error('No dataset is open.');
    const view = recipe.panel_set.view;
    const asked = plain
        ? { drawn: { ...drawnFacts(gd, (view.layout.panelConfigs || {})[recipe.panel] || {}, size), told: saidBeside.get(gd) || [] } }
        : { width: size.width, height: size.height, scale: size.scale, background: size.transparent ? 'transparent' : 'opaque' };
    return { proof: ownerProof(), url: `${appUrl(`/api/v1/export/${plain ? 'plain-python' : 'python'}`)}?dataset_path=${encodeURIComponent(dataset)}`,
        body: JSON.stringify({ view, panel: recipe.panel, ...asked }) };
}

/**
 * The short file's point size and opacity are those Export draws at its own size, not the screen's: the automatic values follow the
 * plot's area. Export's own off-screen copy sets them (`gd.__azExportStyle`); the drawn image is thrown away.
 */
async function atExportSize(gd, request) {
    if (['matrix', 'counts'].includes(JSON.parse(request.body).drawn.kind)) return request;      // the script lays these out in its own figure
    const { width, height } = gd.__exportOptions();
    await fullImage(gd, { format: 'svg', width, height });
    const style = gd.__azExportStyle;
    if (!style) return request;
    const body = JSON.parse(request.body);
    if (body.drawn.ring) body.drawn.ring.size *= style.pointSize / body.drawn.size;     // the ring grows with the points
    Object.assign(body.drawn, { size: style.pointSize, opacity: style.pointOpacity });
    return { ...request, body: JSON.stringify(body) };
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
 * "Copy Python": copy the file `make` asks for (utils/clipboard.js copyMade).
 * @param {string} key - everything the file is made from
 * @param {() => Promise<string>} make
 * @param {string} refused - the sentence where this browser takes no copy at all
 * @returns {Promise<string>} what happened, for the line under the buttons
 */
async function copyPython(key, make, refused) {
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
 * @param {boolean} [plain] - the short matplotlib file, without AnnZarro
 * @returns {Promise<string>} what happened, for the line under the buttons
 */
export async function pythonFile(gd, how, plain = false) {
    try {
        const request = requestOf(gd, plain);
        let note = '';          // what the server says about the file, as that the figure shows a sample
        const made = async () => { const file = await fileOf(plain ? await atExportSize(gd, request) : request); note = file.note ? ` ${file.note}` : ''; return file; };
        if (how === 'copy') {
            const said = await copyPython(`${request.url} ${JSON.stringify(request.proof)} ${request.body}`, async () => (await made()).script,
                `Could not copy: try Save ${plain ? 'plain ' : ''}Python.`);
            return said + note;
        }
        const { script, name } = await made();
        saveTextFile(script, name, 'text/x-python');
        return `Saved ${name}.${note}`;
    } catch (error) {
        return /^No plain Python/.test(error.message) ? error.message : `No Python file: ${error.message}`;
    }
}
