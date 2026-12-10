/**
 * Plotly's `Snapshot.toSVG` changes the graph it is given: it puts a background rectangle in the paper layer, moves the top layer's
 * children into it, removes the drag layer, adds the WebGL canvases as images and rewrites the text styles of the layer. So it can run
 * once per graph, and a graph that goes on (the headless export's staged plot, which makes an image for each format) cannot be given
 * to it as it is.
 *
 * `withScratchSvg` points the graph's layers (`_paper`, `_toppaper`, and the groups inside the paper that toSVG uses: `_glimages`,
 * `_draggers`) at deep copies for the length of the call, and puts the originals back. The WebGL canvases are not part of those layers:
 * toSVG reads them from the graph's own DOM, as it always did.
 */

/**
 * @param {HTMLElement} graph - a drawn Plotly graph
 * @param {() => *} fn - runs while the copies stand in; its value is returned
 * @returns {*}
 */
export function withScratchSvg(graph, fn) {
    const full = graph._fullLayout;
    const keep = { _paper: full._paper, _toppaper: full._toppaper, _glimages: full._glimages, _draggers: full._draggers };
    const paperCopy = keep._paper.node().cloneNode(true);
    const topCopy = keep._toppaper.node().cloneNode(true);
    full._paper = keep._paper.select(() => paperCopy);
    full._toppaper = keep._toppaper.select(() => topCopy);
    full._glimages = full._paper.select('.glimages');
    full._draggers = full._paper.select('.draglayer');
    try {
        return fn();
    } finally {
        Object.assign(full, keep);
    }
}
