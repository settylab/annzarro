/**
 * What the drawing lane asks of the page before each plot (amendment 3, "Memory"): the visible page's memory guard, and a place in the page's
 * queue of heavy draws, so that an agent's plot never runs beside one of the user's and never takes the tab past its ceiling. The page's own
 * functions are passed in so the rule is tested without a browser.
 *
 * Only a Cell Plot and a Gene Plot are costed and queued, as on the page: Cell-Gene and Cell Count have no memory model there (a fixed
 * panel cost), so they never take a turn, and are refused only when the page is already at its ceiling. A plot is large only when its type says `largeMode` (the Cell Plot) and it is above the page's line
 * (plot-make.js:1527); the lane does not hand the panel's own settings to the guard, so a Cell Plot set to `drawMode: 'normal'` is costed
 * large between the line and the normal-plot maximum, where the page (`drawPathFor`, large-plot-controls.js:58) would keep it regular.
 */
import { largeThreshold } from '../panels/plot-utilities/large-plot-controls.js';
import { panelTypeFromTileId } from '../utils/deeplink.js';
import { hasLargeMode } from '../panels/schema/index.js';

/**
 * @param {object} page
 * @param {(p: object) => Promise<*>} page.takeTurn - utils/memory-guard-ui.js: waits for the page's turn for a heavy draw; resolves to a ticket or null
 * @param {(ticket: *) => void} page.releaseTurn
 * @param {(p: object) => {verdict: string, why?: string}} page.drawCheck - the page's memory check of one plot
 * @param {() => number} [page.largeAbove] - cells above which a plot is drawn large; the page's own line (large-plot-controls.js `largeThreshold`, 1,000,000 unless the server's default says otherwise)
 */
export function createPageGuard({ takeTurn, releaseTurn, drawCheck, largeAbove = () => largeThreshold(null) }) {
    return {
        /**
         * @param {string} panel
         * @param {number} cells - the cells the plot will show
         * @returns {Promise<{ok: boolean, why: string, release: Function}>} `release` gives the turn back once the plot is done
         */
        async admit(panel, cells) {
            const kind = panelTypeFromTileId(panel);
            const p = { id: `agent-${panel}`, kind, n: Number(cells) || 0, large: hasLargeMode(kind) && (Number(cells) || 0) > largeAbove(), colour: 'numeric' };
            const ticket = await takeTurn(p);
            const release = () => releaseTurn(ticket);
            let result = null;
            try { result = drawCheck(p); } catch { /* the guard must never be why a plot is not drawn */ }
            if (result && result.verdict === 'block') {
                release();
                return { ok: false, why: result.why || 'This page is near its memory limit, so the plot was not drawn.', release: () => {} };
            }
            return { ok: true, why: '', release };
        },
    };
}
