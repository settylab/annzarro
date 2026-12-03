/**
 * Read a gzip-compressed oracle JSON (tests/data/oracle/<name>.json.gz). The big oracles are stored compressed because the
 * oracle folder has a size budget (tests/core/test_oracle_files.py::test_size_budget); the text is the same as before.
 */
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';

/** @param {string|URL} location - the .json.gz file */
export const readOracleJson = (location) => JSON.parse(gunzipSync(readFileSync(location)).toString('utf8'));
