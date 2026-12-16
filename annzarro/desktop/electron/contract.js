/**
 * The agent contract (static/js/agents/contract.json, generated from annzarro/server/agent) as the desktop app reads it. electron-builder
 * places the file next to this one through package.json build.files, so every build path ships it; a source checkout reads the repo path
 * first (development and the tests), so a stray copy beside this file never shadows it.
 */
'use strict';

function load() {
    try {
        return require('../../../static/js/agents/contract.json');       // a source checkout: the one source, whatever stray copy lies beside this file
    } catch (err) {
        if (err.code !== 'MODULE_NOT_FOUND') throw err;
    }
    try {
        return require('./contract.json');                              // a packaged app: electron-builder put it here
    } catch (err) {
        if (err.code !== 'MODULE_NOT_FOUND') throw err;
        throw new Error('contract.json is missing from this build: electron-builder takes it from static/js/agents through package.json build.files');
    }
}

module.exports = load();
