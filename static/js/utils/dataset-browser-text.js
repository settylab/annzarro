/** How the dataset browser (dataset-browser.js) puts text on the page: always as text nodes, with what the search found marked. */
import { splitByRanges } from './dataset-picker.js';
import { snippetParts, termRanges } from './dataset-browser-model.js';

export function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null && text !== '') node.textContent = text;
    return node;
}

/** Append `text` to `parent`, in <mark> where `ranges` say, with a <wbr> after each / _ . - so long names wrap there first. */
export function appendWrapped(parent, text, ranges = []) {
    for (const part of splitByRanges(text, ranges)) {
        const holder = part.hit ? document.createElement('mark') : parent;
        for (const piece of part.text.split(/(?<=[/_.-])/)) {
            holder.appendChild(document.createTextNode(piece));
            holder.appendChild(document.createElement('wbr'));
        }
        if (part.hit) parent.appendChild(holder);
    }
}

/** Append `text` to `parent`, in <mark> where the snippet's highlights say (text nodes only, never markup). */
export function appendSnippet(parent, snippet) {
    for (const part of snippetParts(snippet)) {
        if (part.hit) parent.appendChild(el('mark', null, part.text));
        else parent.appendChild(document.createTextNode(part.text));
    }
}

/** Mark every place the terms occur in the text of `container` and bring the first into view. */
export function markTerms(container, terms) {
    const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
    const nodes = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) nodes.push(node);
    let first = null;
    let marks = 0;
    for (const node of nodes) {
        if (marks >= 200) break;
        const text = node.nodeValue;
        const ranges = termRanges(text, terms);
        if (!ranges.length) continue;
        const pieces = document.createDocumentFragment();
        let at = 0;
        for (const [from, to] of ranges) {
            if (from > at) pieces.appendChild(document.createTextNode(text.slice(at, from)));
            const mark = el('mark', 'dsi-mark', text.slice(from, to));
            pieces.appendChild(mark);
            first = first || mark;
            marks++;
            at = to;
        }
        if (at < text.length) pieces.appendChild(document.createTextNode(text.slice(at)));
        node.parentNode.replaceChild(pieces, node);
    }
    if (first) first.scrollIntoView({ block: 'center' });
}
