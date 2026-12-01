/**
 * A5 P0: the sentences about the kept gene statistics use the dataset's words, never the builder's ("part", "store",
 * "Reference", "block", "settles").
 *
 * Run:  node --test annzarro/tests/js/kept-statistics-words.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');

const BANNED = /\b(part|parts|store|stores|Reference|reference|block|blocks|settles)\b/;

function sentences() {
    const R = VOCABULARY.reference;
    const out = [];
    const sample = { build: ['X', 'about 6 minutes'], update: ['X', 'about 2 minutes'], updated: ['X'], updatedDetail: [1, 5008, 'X'], buildVsRest: ['X', 'about 6 minutes'],
        summing: ['X', '42%'], waiting: ['X', '42%'], changing: ['X', 'Z-score mean'], stillChanging: ['X'], refreshFound: ['X'] };
    for (const [key, args] of Object.entries(sample)) out.push([`reference.${key}`, R[key](...args)]);
    out.push(['reference.updatedDetail (many)', R.updatedDetail(3, 5008, 'X')]);
    for (const [k, v] of Object.entries(R.tags)) out.push([`reference.tags.${k}`, v]);
    out.push(['reasons.store_changing.text', VOCABULARY.reasons.store_changing.text]);
    out.push(['cellGene.zscoreCannot.genesLayout', VOCABULARY.cellGene.zscoreCannot.genesLayout]);
    return out;
}

test('every function of VOCABULARY.reference is sampled here', () => {
    const fns = Object.entries(VOCABULARY.reference).filter(([, v]) => typeof v === 'function').map(([k]) => k).sort();
    const sampled = [...new Set(sentences().map(([k]) => k.split(' ')[0].replace('reference.', '')))].filter((k) => fns.includes(k)).sort();
    assert.deepEqual(sampled, fns);
});

test('no sentence about the kept gene statistics holds a builder word', () => {
    for (const [key, text] of sentences()) assert.doesNotMatch(text, BANNED, `${key}: ${text}`);
});

test('the sentences read as the design has them', () => {
    const R = VOCABULARY.reference;
    assert.equal(R.changing('X', 'Z-score mean'), "'X' is being written to. Z-score mean is drawn when writing has stopped.");
    assert.equal(R.stillChanging('X'), "'X' is still being written to.");
    assert.equal(R.updatedDetail(1, 5008, 'X'), "1 of 5,008 chunk groups of 'X' was read again.");
    assert.equal(R.updatedDetail(2, 5008, 'X'), "2 of 5,008 chunk groups of 'X' were read again.");
    assert.equal(VOCABULARY.reasons.store_changing.text, 'The dataset is being written to. Try again when writing has stopped.');
});
