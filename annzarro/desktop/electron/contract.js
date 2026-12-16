/**
 * The agent contract (static/js/agents/contract.json, generated from annzarro/server/agent) as the desktop app reads it. electron-builder
 * places the file next to this one through package.json build.files, so every build path ships it; the repo path serves development
 * and the tests.
 */
'use strict';

function load() {
    try {
        return require('./contract.json');
    } catch (err) {
        if (err.code !== 'MODULE_NOT_FOUND') throw err;
    }
    try {
        return require('../../../static/js/agents/contract.json');
    } catch (err) {
        if (err.code !== 'MODULE_NOT_FOUND') throw err;
        throw new Error('contract.json is missing from this build: electron-builder takes it from static/js/agents through package.json build.files');
    }
}

module.exports = load();
