/**
 * The agent contract (static/js/agents/contract.json, generated from annzarro/server/agent) as the desktop app reads it. electron-builder
 * places the file next to this one through package.json build.files. A packaged app (this module inside app.asar, or under
 * process.resourcesPath) reads only that bundled copy: a packaged AppImage is mounted under a world-writable temporary directory, so a repo
 * path resolved from there would lead outside the app. A source checkout (this module at <root>/annzarro/desktop/electron) reads the repo
 * contract when it lies inside that checkout, so a stray copy beside this file never shadows it.
 */
'use strict';
const fs = require('fs');
const path = require('path');

function inside(root, file) {
    const rel = path.relative(root, file);
    return rel !== '' && !rel.startsWith('..') && !path.isAbsolute(rel);
}

function packaged() {
    const parts = __dirname.split(path.sep);
    if (parts.includes('app.asar') || parts.includes('app.asar.unpacked')) return true;
    return Boolean(process.resourcesPath) && inside(path.resolve(process.resourcesPath), __dirname);
}

function checkoutContract() {
    if (packaged()) return null;
    const tail = __dirname.split(path.sep).slice(-3).join('/');
    if (tail !== 'annzarro/desktop/electron') return null;
    try {
        const root = fs.realpathSync(path.resolve(__dirname, '../../..'));
        const file = fs.realpathSync(path.join(root, 'static/js/agents/contract.json'));
        return inside(root, file) ? file : null;                         // a link leading outside the checkout is not read
    } catch (err) {
        if (err.code === 'ENOENT') return null;
        throw err;
    }
}

function load() {
    const repo = checkoutContract();
    if (repo) return JSON.parse(fs.readFileSync(repo, 'utf8'));          // a source checkout: the one source, whatever stray copy lies beside this file
    try {
        return require('./contract.json');                              // a packaged app: electron-builder put it here
    } catch (err) {
        if (err.code !== 'MODULE_NOT_FOUND') throw err;
        throw new Error('contract.json is missing from this build: electron-builder takes it from static/js/agents through package.json build.files');
    }
}

module.exports = load();
