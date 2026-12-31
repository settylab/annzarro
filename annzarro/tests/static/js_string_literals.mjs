// Reads {name: text} as JSON on stdin; writes {name: [[line, value], ...]}: every string literal of each file and the static text of
// every template literal, tokenised by espree (eslint's parser, so a syntax error fails too), so a regex holding a quote or a nested template cannot shift a line.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
const require = createRequire(new URL('../../../package.json', import.meta.url));
const espree = require('espree');
const files = JSON.parse(readFileSync(0, 'utf8'));
const out = {};
for (const [name, text] of Object.entries(files)) {
    const found = [];
    for (const t of espree.parse(text, { ecmaVersion: 'latest', sourceType: 'module', loc: true, tokens: true }).tokens) {
        if (t.type === 'String') found.push([t.loc.start.line, t.value.slice(1, -1)]);
        else if (t.type === 'Template') found.push([t.loc.start.line, t.value.replace(/^[`}]/, '').replace(/(\$\{|`)$/, '')]);
    }
    out[name] = found;
}
process.stdout.write(JSON.stringify(out));
