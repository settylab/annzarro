// A minimal DOM for the Agents panel modules (they use createElement, text nodes, attributes, dataset, listeners; never markup). Run with `node --test`.
class T { constructor(d) { this.data = String(d); this.nodeType = 3; } get textContent() { return this.data; } }
class E {
    constructor(tag) { this.tagName = tag.toUpperCase(); this.nodeType = 1; this.childNodes = []; this.attrs = {}; this.dataset = {}; this.style = {}; this.listeners = {}; this.className = ''; this.hidden = false; this.parentNode = null; }
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'class') this.className = String(v); } getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; } removeAttribute(k) { delete this.attrs[k]; }
    addEventListener(t, f) { (this.listeners[t] ||= []).push(f); } removeEventListener() {}
    append(...ns) { for (const n of ns) { const c = typeof n === 'string' ? new T(n) : n; const was = c.parentNode; if (was) was.childNodes = was.childNodes.filter((one) => one !== c); c.parentNode = this; this.childNodes.push(c); } } appendChild(n) { this.append(n); return n; }
    prepend(...ns) { const rest = this.childNodes.filter((one) => !ns.includes(one)); this.childNodes = []; this.append(...ns, ...rest); }
    replaceChildren(...ns) { this.childNodes = []; this.append(...ns); }
    removeChild(n) { this.childNodes = this.childNodes.filter((x) => x !== n); } remove() { if (this.parentNode) this.parentNode.removeChild(this); } after() {}
    replaceWith(n) { const host = this.parentNode; host.childNodes = host.childNodes.map((x) => (x === this ? n : x)); n.parentNode = host; this.parentNode = null; }
    get firstChild() { return this.childNodes[0] || null; }
    get textContent() { return this.childNodes.map((n) => n.textContent).join(''); } set textContent(t) { this.childNodes = [new T(t)]; }
    contains(n) { return n === this || this.childNodes.some((c) => c.nodeType === 1 && c.contains(n)); }
    all(out = []) { for (const c of this.childNodes) if (c.nodeType === 1) { out.push(c); c.all(out); } return out; }
    querySelectorAll(sel) { const m = /^\.([\w-]+)$/.exec(sel) || /^#([\w-]+)$/.exec(sel); return this.all().filter((n) => (sel[0] === '.' ? n.className.split(' ').includes(m[1]) : sel[0] === '#' ? n.attrs.id === m[1] : sel.startsWith('[') ? false : n.tagName === sel.toUpperCase())); }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
    focus() {} click() { for (const f of this.listeners.click || []) f({ stopPropagation() {}, preventDefault() {} }); }
}
export function install() {
    const body = new E('body');
    globalThis.document = { body, createElement: (t) => new E(t), createElementNS: (_, t) => new E(t), createTextNode: (d) => new T(d), activeElement: null, listeners: {}, addEventListener(t, f) { (this.listeners[t] ||= []).push(f); }, removeEventListener() {}, querySelector: (s) => body.querySelector(s), getElementById: (id) => body.querySelector('#' + id) };
    // a tab says that it is shown, as Bootstrap's does, at each of its ancestors
    const showTab = (tab) => { for (let el = tab.parentNode; el; el = el.parentNode) for (const f of (el.listeners || {})['shown.bs.tab'] || []) f({ target: tab }); };
    globalThis.bootstrap = { Modal: class { show() {} hide() {} dispose() {} }, Tab: { getOrCreateInstance: (tab) => ({ show: () => showTab(tab) }) } };
    return globalThis.document;
}
