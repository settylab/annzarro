// The request code a user pastes (contract 0.10.0, 5.2): read out of what the agent printed, or refused with the right word.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { checkCharacters, readRequestCode, isConnectString } from '../../../static/js/agents/request-code.js';

const CODE = 'AZA1-3R2D-ZG3B-9E67-MV38-RBPH-V47C-EXM4-FFN6-99A6-KEXC-JK';
const CONNECT = 'AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-4Z6Q-Q4KH-L6CY-WH27-D73S-DF';

test('the check characters are the ones of the contract\'s table', () => {
    for (const [letters, check] of [['ABCD', 'CG'], ['EBRLUUL39SJ2UK5ZZ35W3MWSQK623XDQMM7EY2YV', 'EV'], ['3R2DZG3B9E67MV38RBPHV47CEXM4FFN699A6KEXC', 'JK'], ['4Z6QQ4KHL6CYWH27', 'A8']]) {
        assert.equal(checkCharacters(letters), check);
    }
});

test('a code is found in the line the agent printed, whatever its case, hyphens and line breaks', () => {
    for (const text of [CODE, `  ${CODE}\n`, `Request code: ${CODE}. Give the user this line`, `${CODE} Give this to the user`, CODE.toLowerCase(), CODE.replace(/-/g, ''), CODE.replace(/-/g, ' '), CODE.replace('-V47C', '-\nV47C')]) {
        assert.deepEqual(readRequestCode(text), { code: CODE }, text);
    }
});

test('every single changed character, and every two neighbours swapped, is noticed', () => {
    const body = CODE.slice(5);
    for (let i = 0; i < body.length; i += 1) {
        if (body[i] === '-') continue;
        const other = body[i] === 'A' ? 'B' : 'A';
        assert.deepEqual(readRequestCode(`AZA1-${body.slice(0, i)}${other}${body.slice(i + 1)}`), { error: 'copied_wrongly' }, `character ${i}`);
        if (i + 1 < body.length && body[i + 1] !== '-' && body[i] !== body[i + 1]) {
            assert.deepEqual(readRequestCode(`AZA1-${body.slice(0, i)}${body[i + 1]}${body[i]}${body.slice(i + 2)}`), { error: 'copied_wrongly' }, `swap ${i}`);
        }
    }
});

test('a code cut short or grown is copied wrongly; another text, also AnnZarro\'s own key, is no request code', () => {
    for (const text of [CODE.slice(0, -1), CODE.slice(0, 20), `${CODE}A`, 'AZA1-']) assert.deepEqual(readRequestCode(text), { error: 'copied_wrongly' }, text);
    for (const text of ['', null, undefined, 'hello', CONNECT, 'AZS1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-EV']) assert.deepEqual(readRequestCode(text), { error: 'not_a_request_code' }, String(text));
});

test('a connect string goes into a command only in its exact form', () => {
    assert.equal(isConnectString(CONNECT), true);
    for (const text of [`${CONNECT}; ls`, ` ${CONNECT}`, CONNECT.toLowerCase(), CONNECT.replace('D73S', 'D73T'), CODE, null]) assert.equal(isConnectString(text), false, String(text));
});
