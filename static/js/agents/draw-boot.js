/**
 * Registers the drawing lane's hooks with the Agents interface (agents/hooks.js): the stage lane that claims and draws, and the "Drawn for
 * you" section. Imported by boot.js, which loads only when the server says agents are on.
 */
import { setAgentHook } from './hooks.js';
import { startDrawLane } from './draw-lane.js';
import { createDrawApi } from './draw-api.js';
import { fillDrawn, fillPictures } from './drawn-section.js';
import { fillDrawing } from './drawing-status.js';
import { fillNames } from './drawn-names.js';

export function registerDrawLane() {
    let owner = null;
    let visitor = null;
    setAgentHook('stage', (env) => { owner = env.owner || null; visitor = env.visitor || null; return startDrawLane({ state: env.state, owner, visitor, load: env.load, turned: env.turned }); });
    setAgentHook('drawing', (mount, env) => fillDrawing(mount, env));
    // the thumbnails are fetched with the same headers as every agent call (the owner header with login off)
    const api = createDrawApi({ getOwner: () => owner, getVisitor: () => visitor });
    const read = async (id) => (await api.get(id)).document;
    setAgentHook('names', (mount, env) => fillNames(mount, { ...env, read }));
    setAgentHook('pictures', (mount, id) => fillPictures(mount, { id, api }));
    setAgentHook('drawn', (mount, env) => fillDrawn(mount, { drawn: env.drawn, api, names: env.names, fresh: env.fresh, openName: env.openName }));
}
