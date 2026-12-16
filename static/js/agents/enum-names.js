/**
 * The members of an enumeration of the contract by name: `named(enums.claimKinds).hidden` is the contract's 'hidden', and a name the contract
 * does not have throws at the read, so a member the server drops is a failure at load and not a branch that never runs.
 */
export function named(members) {
    return new Proxy(Object.freeze(Object.fromEntries(members.map((m) => [m, m]))), {
        get(target, name) {
            if (typeof name === 'symbol') return target[name];
            if (!(name in target)) throw new Error(`the contract has no ${String(name)} in ${members.join(', ')}`);
            return target[name];
        },
    });
}
