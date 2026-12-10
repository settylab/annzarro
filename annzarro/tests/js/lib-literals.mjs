/**
 * The string literals and template texts of a JavaScript source, with their lines, for the tests that scan the app's words (no parser
 * dependency: a small tokenizer that knows comments, regular expression literals, strings and nested `${}` of templates). Not a general
 * parser: it is exact on this code base, which a test below the scan holds with known literals.
 */
const REGEX_AFTER = new Set(['(', ',', '=', ':', '[', '!', '&', '|', '?', '{', '}', ';', '+', '-', '*', '%', '<', '>', '~', '^']);
const KEYWORDS_BEFORE_REGEX = new Set(['return', 'typeof', 'case', 'in', 'of', 'else', 'do', 'void', 'delete', 'throw', 'new']);

/**
 * @param {string} src
 * @returns {Array<{line: number, text: string}>}
 */
export function literalsOf(src) {
    const out = [];
    let line = 1;
    const n = src.length;
    let prev = '';          // the last significant character or word, to tell a division from a regular expression
    function scanString(i, quote) {
        let j = i + 1;
        let text = '';
        const startLine = line;
        while (j < n && src[j] !== quote) {
            if (src[j] === '\\') { text += src[j + 1] === 'n' ? '\n' : src[j + 1]; if (src[j + 1] === '\n') line++; j += 2; continue; }
            if (src[j] === '\n') line++;
            text += src[j];
            j++;
        }
        out.push({ line: startLine, text });
        return j + 1;
    }
    function scanTemplate(i) {
        let j = i + 1;
        let text = '';
        let startLine = line;
        const flush = () => { out.push({ line: startLine, text }); text = ''; };
        while (j < n && src[j] !== '`') {
            if (src[j] === '\\') { text += src[j + 1]; j += 2; continue; }
            if (src[j] === '$' && src[j + 1] === '{') {
                flush();
                j = scanCode(j + 2, true);
                startLine = line;
                continue;
            }
            if (src[j] === '\n') line++;
            text += src[j];
            j++;
        }
        flush();
        return j + 1;
    }
    // code until the `}` that closes a template substitution (nested = true) or the end
    function scanCode(i, nested) {
        let depth = 0;
        let j = i;
        while (j < n) {
            const c = src[j];
            if (c === '\n') { line++; j++; continue; }
            if (c === ' ' || c === '\t' || c === '\r') { j++; continue; }
            if (c === '/' && src[j + 1] === '/') { while (j < n && src[j] !== '\n') j++; continue; }
            if (c === '/' && src[j + 1] === '*') { j += 2; while (j < n && !(src[j] === '*' && src[j + 1] === '/')) { if (src[j] === '\n') line++; j++; } j += 2; continue; }
            if (c === "'" || c === '"') { j = scanString(j, c); prev = 'x'; continue; }
            if (c === '`') { j = scanTemplate(j); prev = 'x'; continue; }
            if (c === '/' && (REGEX_AFTER.has(prev) || prev === '' || KEYWORDS_BEFORE_REGEX.has(prev))) {
                j++;
                let inClass = false;
                while (j < n && (src[j] !== '/' || inClass)) {
                    if (src[j] === '\\') j++;
                    else if (src[j] === '[') inClass = true;
                    else if (src[j] === ']') inClass = false;
                    j++;
                }
                j++;
                while (/[a-z]/.test(src[j] || '')) j++;
                prev = 'x';
                continue;
            }
            if (c === '{') depth++;
            if (c === '}') { if (nested && depth === 0) return j + 1; depth--; }
            if (/[A-Za-z_$]/.test(c)) { let k = j; while (/[\w$]/.test(src[k] || '')) k++; prev = src.slice(j, k); j = k; continue; }
            if (/[0-9]/.test(c)) { while (/[\w.]/.test(src[j] || '')) j++; prev = 'x'; continue; }
            prev = c === ')' || c === ']' ? 'x' : c;
            j++;
        }
        return j;
    }
    scanCode(0, false);
    return out;
}
