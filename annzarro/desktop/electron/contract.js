/**
 * The agent contract (static/js/agents/contract.json, generated from annzarro/server/agent) as the desktop app reads it. The build
 * copies the file next to this one (annzarro/desktop/scripts/electron_build.js); in development and in the tests it is read in place.
 */
'use strict';

function load() {
    try {
        return require('./contract.json');
    } catch (err) {
        if (err.code !== 'MODULE_NOT_FOUND') throw err;
        return require('../../../static/js/agents/contract.json');
    }
}

module.exports = load();
