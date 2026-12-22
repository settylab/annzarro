/**
 * The one registry of what a notice's buttons do. A notice offers [action, label] pairs (utils/source-notices.js); the
 * page asks here whether an action applies to a host (a plot's or a table's container) and runs it.
 *
 * An action is declared once, as a `target` (what it would act on, or null) and a `run` of that target. It is
 * available exactly when it has a target, and running it does exactly that, so a button cannot be offered and then do
 * nothing: the registry, not the provider, makes `available` and `run` agree. A provider says which hosts are its own
 * (`owns`) and brings only the actions that make sense there.
 *
 * A host may hold several providers' sources (a plot with a score on x and a grouping on colour). Its notice is one
 * provider's (utils/host-binding.js's painter decides which), and the notice's buttons go to THAT provider, by its id
 * (`routeBy`). Only when no provider's notice is shown does the first provider that owns the host answer.
 */

import { askPolicy, panelOfHost } from './ask-policy.js';
import { pastAvailable, runPast } from './colour-entries-action.js';

/** Every action a notice may offer. A provider may declare only some of them. */
const ACTIONS = Object.freeze(['score-compute', 'score-cancel', 'score-retry', 'score-open', 'score-choose',
    'score-remove', 'score-unfilter', 'fewer-genes', 'cgene-choose-genes', 'group-keep',
    'count-way-picker', 'count-way-mode', 'count-way-bins', 'count-way-bin', 'count-way-levels', 'count-way-remove', 'venn-equal-circles', 'count-open-grouping',
    'cgene-way-one-row',
    'cgene-way-remove', 'cgene-choose-levels', 'group-choose-levels']);

/** The panel-level actions of the tick "Don't ask again for this panel" (utils/ask-policy.js), which no provider owns. */
const ASK_ACTIONS = Object.freeze(['ask-tick:confirm', 'ask-tick:try', 'ask-again']);

/**
 * @typedef {Object} ActionProvider
 * @property {string} id
 * @property {(host: HTMLElement) => boolean} owns - whether the host is this provider's
 * @property {Record<string, {target: (host: HTMLElement) => *, run: (target: *, host: HTMLElement) => void}>} actions
 *   `target` returns what the action acts on, or null when it does not apply now
 */

/**
 * "Choose levels of X" of a notice about a grouping that waits for levels (design-091-cgene-levels, Amendment 3d): opens the grouping and its factor's list. One
 * definition for every provider that shows a grouping's notice.
 * @param {{idOf: (host: HTMLElement) => ?string, panelOf: (id: string) => ?Object, open: (id: string, host: HTMLElement) => void}} o
 *   `idOf` is the id of the grouping the host's shown notice is about; `open` shows its panel (open already, or reopened beside the host)
 */
export function chooseLevelsAction({ idOf, panelOf, open }) {
    return {
        target: (host) => { const id = idOf(host); const p = id ? panelOf(id) : null; return p && p.chooseLevels && p.getNeedsLevels && p.getNeedsLevels() ? id : null; },
        run: (id, host) => { open(id, host); const p = panelOf(id); if (p && p.chooseLevels) p.chooseLevels(); }
    };
}

/** A registry of providers. The page uses the one exported as `actions`; tests make their own. */
function createActionRegistry() {
    /** @type {ActionProvider[]} */
    const providers = [];
    /** The id of the provider whose notice a host shows, or null. */
    let shownBy = () => null;

    function ownerOf(host) {
        const id = shownBy(host);
        if (id) {
            const shown = providers.find(p => p.id === id);
            if (shown) return shown.owns(host) ? shown : null;
        }
        return providers.find(p => p.owns(host)) || null;
    }

    function targetOf(name, host) {
        const owner = ownerOf(host);
        const action = owner && owner.actions[name];
        if (!action) return null;
        const target = action.target(host);
        return target === null || target === undefined || target === false ? null : { action, target };
    }

    return {
        /** Add a provider. An action it names that the registry does not know, or a second provider of the same id, is a bug and throws. */
        register(provider) {
            if (providers.some(p => p.id === provider.id)) throw new Error(`Action provider '${provider.id}' is already registered`);
            for (const [name, action] of Object.entries(provider.actions)) {
                if (!ACTIONS.includes(name)) throw new Error(`Unknown action '${name}' in provider '${provider.id}'`);
                if (typeof action.target !== 'function' || typeof action.run !== 'function') {
                    throw new Error(`Action '${name}' of provider '${provider.id}' needs a target and a run`);
                }
            }
            providers.push(provider);
        },
        /** Say whose notice a host shows (the painter's), so its buttons go to that provider. */
        routeBy(fn) {
            shownBy = typeof fn === 'function' ? fn : () => null;
        },
        providerIds() {
            return providers.map(p => p.id);
        },
        /** Every action a notice may offer. */
        known: ACTIONS,
        /** An empty registry under the same rules, to hold one provider apart (a test, or a provider being checked). */
        fresh: createActionRegistry,
        /** Whether an action applies to this host now. */
        available(name, host) {
            if (pastAvailable(name, host)) return true;
            if (ASK_ACTIONS.includes(name)) return !!panelOfHost(host) && (name === 'ask-again' ? !!askPolicy.get(panelOfHost(host)) : true);
            return targetOf(name, host) !== null;
        },
        /** Run an action on this host. @returns {boolean} whether it ran: always the same as `available` was */
        run(name, host) {
            if (runPast(name, host)) return true;
            if (ASK_ACTIONS.includes(name)) {
                const panel = panelOfHost(host);
                if (!panel) return false;
                if (name === 'ask-again') askPolicy.clear(panel); else askPolicy.set(panel, name.slice('ask-tick:'.length));
                return true;
            }
            const found = targetOf(name, host);
            if (!found) return false;
            found.action.run(found.target, host);
            return true;
        }
    };
}

/**
 * The page's registry: score-source.js registers the plots' provider, panels/table-utilities/table-score-ui.js the tables';
 * utils/host-binding.js routes it by the painter.
 */
export const actions = createActionRegistry();
