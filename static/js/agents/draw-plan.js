/**
 * Where each plot of a panel set sits in a window, from the set's own layout tree and without drawing anything (review M3): a `check`
 * request needs the size of every tile, and opening the set to read them would draw every plot at once.
 * The tree is `{type: 'split', direction: 'horizontal'|'vertical', panes: [{percentage}], children}` with `{type: 'tile', id}` as leaves.
 */

/**
 * @param {object} hierarchy - `view.layout.hierarchy`: an array of nodes
 * @param {number} width
 * @param {number} height
 * @returns {Object<string, {x: number, y: number, width: number, height: number}>} a rectangle for each tile
 */
export function layoutRects(hierarchy, width, height) {
    const out = {};
    const place = (nodes, x, y, w, h) => {
        const list = Array.isArray(nodes) ? nodes : [];
        if (list.length === 1 && list[0] && list[0].type === 'tile') { out[list[0].id] = { x, y, width: Math.round(w), height: Math.round(h) }; return; }
        for (const node of list) {
            if (!node) continue;
            if (node.type === 'tile') { out[node.id] = { x, y, width: Math.round(w), height: Math.round(h) }; continue; }
            if (node.type !== 'split') continue;
            const children = Array.isArray(node.children) ? node.children : [];
            const share = children.map((_, i) => Math.max(0, Number(((node.panes || [])[i] || {}).percentage) || 100 / (children.length || 1)));
            const total = share.reduce((a, b) => a + b, 0) || 1;
            let at = node.direction === 'vertical' ? y : x;
            children.forEach((child, i) => {
                const part = (node.direction === 'vertical' ? h : w) * share[i] / total;
                if (node.direction === 'vertical') place([child], x, at, w, part);
                else place([child], at, y, part, h);
                at += part;
            });
        }
    };
    place(hierarchy, 0, 0, width, height);
    return Object.fromEntries(Object.entries(out).map(([id, r]) => [id, { ...r, x: Math.round(r.x), y: Math.round(r.y) }]));
}
