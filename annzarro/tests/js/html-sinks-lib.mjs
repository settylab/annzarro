// A scanner for the places the page's JavaScript turns a string into markup: `.innerHTML =`,
// `.outerHTML =`, `.insertAdjacentHTML(pos, html)` and jQuery's `.html(html)`. For each it reads the
// operand and lists the pieces that are not constant text and are not wrapped in an escaping call.
//
// It reads the operand where it stands. It cannot follow a value built elsewhere
// (`html += ...; el.innerHTML = html`): such an operand is reported as a bare name, and
// each one is reviewed once and listed in the test's allowlist, with the reason.

const ESCAPERS = new Set(["escapeHtml", "escapeText", "escapeAttr", "escapeHtmlText", "esc"]);

/** The index after the string or template literal that starts at `i`. */
function skipLiteral(src, i) {
  const q = src[i];
  let j = i + 1;
  while (j < src.length) {
    const c = src[j];
    if (c === "\\") { j += 2; continue; }
    if (c === q) return j + 1;
    if (q === "`" && c === "$" && src[j + 1] === "{") { j = skipBraces(src, j + 1); continue; }
    j++;
  }
  return src.length;
}

/** The index after the `{ ... }` that starts at `i` (strings, templates and nesting skipped). */
function skipBraces(src, i) {
  let depth = 0;
  let j = i;
  while (j < src.length) {
    const c = src[j];
    if (c === "'" || c === '"' || c === "`") { j = skipLiteral(src, j); continue; }
    if (c === "{") depth++;
    if (c === "}") { depth--; if (depth === 0) return j + 1; }
    j++;
  }
  return src.length;
}

/** Split `text` at the top-level occurrences of `sep` (a one- or two-character operator). */
function splitTop(text, sep) {
  const parts = [];
  let depth = 0;
  let start = 0;
  let i = 0;
  while (i < text.length) {
    const c = text[i];
    if (c === "'" || c === '"' || c === "`") { i = skipLiteral(text, i); continue; }
    if (c === "(" || c === "[" || c === "{") depth++;
    else if (c === ")" || c === "]" || c === "}") depth--;
    else if (depth === 0 && text.startsWith(sep, i)) {
      const prev = text[i - 1];
      const next = text[i + sep.length];
      const clash = (sep === "?" && (next === "." || next === "?" || prev === "?"))
        || (sep === "+" && (next === "+" || next === "=" || prev === "+"))
        || (sep === ":" );
      if (!clash || sep === ":") { parts.push(text.slice(start, i)); start = i + sep.length; i += sep.length; continue; }
    }
    i++;
  }
  parts.push(text.slice(start));
  return parts;
}

/** The text up to the end of the operand that starts at `i`: a `;` or a closing bracket at depth 0. */
function operandEnd(src, i, closer) {
  let depth = 0;
  let j = i;
  while (j < src.length) {
    const c = src[j];
    if (c === "'" || c === '"' || c === "`") { j = skipLiteral(src, j); continue; }
    if (c === "(" || c === "[" || c === "{") depth++;
    else if (c === ")" || c === "]" || c === "}") {
      if (depth === 0) return j;
      depth--;
    } else if (depth === 0 && (c === ";" || (closer === "," && c === ","))) return j;
    j++;
  }
  return src.length;
}

/** The `${...}` expressions of a template literal, at its top level. */
function interpolations(tpl) {
  const out = [];
  let j = 1;
  while (j < tpl.length - 1) {
    const c = tpl[j];
    if (c === "\\") { j += 2; continue; }
    if (c === "$" && tpl[j + 1] === "{") {
      const end = skipBraces(tpl, j + 1);
      out.push(tpl.slice(j + 2, end - 1));
      j = end;
      continue;
    }
    j++;
  }
  return out;
}

const norm = (s) => s.replace(/\s+/g, " ").trim();

/**
 * The unsafe pieces of an expression that becomes markup. Constant strings, calls of an
 * escaping function, and the branches of a conditional are looked through; a template literal
 * is checked piece by piece.
 * @returns {string[]} normalised source of each piece that is not known safe
 */
export function unsafePieces(expr) {
  const text = expr.trim();
  if (!text) return [];
  // a conditional (the loosest operator): its two branches; the condition is not markup
  const q = splitTop(text, "?");
  if (q.length > 1) return splitTop(q.slice(1).join("?"), ":").flatMap(unsafePieces);
  for (const op of ["||", "??"]) {
    const alt = splitTop(text, op);
    if (alt.length > 1) return alt.flatMap(unsafePieces);
  }
  const both = splitTop(text, "&&");
  if (both.length > 1) return unsafePieces(both[both.length - 1]);
  // a sum: each part
  const sum = splitTop(text, "+");
  if (sum.length > 1) return sum.flatMap(unsafePieces);
  // a constant string
  if (/^(['"])(?:\\.|(?!\1).)*\1$/s.test(text)) return [];
  // a template literal: its pieces
  if (text.startsWith("`") && skipLiteral(text, 0) === text.length) {
    return interpolations(text).flatMap(unsafePieces);
  }
  // parentheses
  if (text.startsWith("(") && text.endsWith(")") && operandEnd(text.slice(1), 0, "") === text.length - 2) {
    return unsafePieces(text.slice(1, -1));
  }
  // a call of an escaping function
  const call = /^([A-Za-z_$][\w$]*)\(/.exec(text);
  if (call && ESCAPERS.has(call[1]) && operandEnd(text.slice(call[0].length), 0, "") === text.length - call[0].length - 1) return [];
  // `.join('')` of a list of safe pieces, `.map(...)`: the callback's own template is what matters
  const mapped = /^(.*)\.map\(([\s\S]*)\)\s*\.join\((['"])\3\)$/s.exec(text);
  if (mapped) {
    const body = mapped[2];
    const arrow = splitTop(body, "=>");
    return arrow.length > 1 ? unsafePieces(arrow.slice(1).join("=>")) : [norm(text)];
  }
  return [norm(text)];
}

/** Every sink in `src`: `{line, sink, operand, pieces}`. */
export function findSinks(src) {
  const sinks = [];
  const re = /\.(innerHTML|outerHTML)\s*\+?=(?!=)\s*|\.insertAdjacentHTML\(\s*[^,]+,\s*|\.html\(\s*(?=[^)\s])/g;
  let m;
  while ((m = re.exec(src))) {
    const lineStart = src.lastIndexOf("\n", m.index) + 1;
    const head = src.slice(lineStart, m.index).trim();
    if (head.startsWith("//") || head.startsWith("*")) continue;
    const start = m.index + m[0].length;
    const closer = m[0].startsWith(".insertAdjacentHTML") || m[0].startsWith(".html(") ? ")" : ";";
    const end = operandEnd(src, start, closer);
    const operand = src.slice(start, end);
    sinks.push({ line: src.slice(0, m.index).split("\n").length, sink: m[0].replace(/\s+/g, " ").trim(), operand: norm(operand),
      pieces: unsafePieces(operand) });
  }
  return sinks;
}
