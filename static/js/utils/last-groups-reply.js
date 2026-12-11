/**
 * The last ready reply of a cell axis's groups, kept with the groups it was of, for Choose levels to list while the plot recomputes.
 *
 * A tick leaves groups out of the plot's request, so its handle is not ready until the new reply lands; the levels, their order and names and
 * their cell counts belong to the grouping, not to what the plot draws, so the last reply stays true for as long as the grouping is the same.
 * A changed grouping, column or subset has another identity and recalls nothing.
 */

/** Whether two identities (`{recipe, subset}`, cell-gene groupsIdentity) are the same groups. */
export const sameGroups = (a, b) => !!a && !!b && a.recipe === b.recipe && a.subset === b.subset;

export function createLastGroupsReply(same = sameGroups) {
    let last = null;
    return {
        remember(id, groupsOf, reply) { last = { id, groupsOf, reply }; return last; },
        /** The reply remembered for `id`, if it is of `groupsOf` still; else null. */
        recall(id, groupsOf) { return last && last.id === id && same(groupsOf, last.groupsOf) ? last.reply : null; },
        forget() { last = null; }
    };
}
