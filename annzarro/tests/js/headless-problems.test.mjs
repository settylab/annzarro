/**
 * `annzarroHeadless.inspect().problems` covers all five normalised panel types (review L3): what each page normaliser objects to in a
 * configuration is a list of {field, reason}, and a type with no normaliser reports none.
 *
 * Run:  node --test annzarro/tests/js/headless-problems.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { quiet } from './panel-schema-lib.mjs';

const { problemsOf } = await quiet('app/headless-inspect.js');
const services = await quiet('panels/gene-set-utilities/services/index.js');
services.registerAll({});

// a configuration each normaliser objects to, and what it says
const BAD = {
    'cell-count': [{ mode: 'no-such-mode' }, [{ field: 'mode', reason: 'bad_mode' }]],
    'cell-gene': [{ mode: 'no-such-mode' }, null],
    'cell-grouping': [{ version: 'x' }, [{ field: 'version', reason: 'bad_version' }]],
    'gene-signature': [{ genes: ['A', 'B'], down: ['B'] }, null],
    'gene-set': [{ sections: { 'gprofiler-gost': { visible: true, params: { correction: 'no-such-correction' } } } }, null]
};

test('a clean configuration has no problems, for every normalised type', () => {
    for (const type of Object.keys(BAD)) assert.deepEqual(problemsOf(type, {}), [], type);
});

test('each of the five types reports what its normaliser objects to, as {field, reason}', () => {
    // before this change only Cell Count and Cell-Gene reported: the other three gave [] whatever the configuration
    for (const [type, [config, exact]] of Object.entries(BAD)) {
        const got = problemsOf(type, config);
        assert.ok(got.length > 0, `${type} reports a problem`);
        for (const p of got) assert.deepEqual(Object.keys(p).sort(), ['field', 'reason'], type);
        if (exact) assert.deepEqual(got, exact, type);
        else assert.ok(got.every((p) => p.field === '' && p.reason.length > 0), `${type}: sentences`);
    }
});

test('a type with no normaliser, and a missing configuration, report none', () => {
    assert.deepEqual(problemsOf('cell-plot', { colorScale: 'nope' }), []);
    assert.deepEqual(problemsOf('cell-grouping', undefined), []);
});
