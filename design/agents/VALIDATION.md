# VALIDATION: AnnZarro 0.10.0 (draft, grows with each milestone)

The operator walks through this list before 0.10.0 is approved. Each item: what to look at, how, and what to expect.
The full list (every user-visible behaviour and every security claim) is written at the release candidate; until then
this file collects the items that need the operator's confirmation as they arise.

## Provisional decisions to confirm

- Every "provisional" row of DECISIONS.md (open operator questions of amendments 1 and 2, answered as recommended).
- QUESTIONS.md Q1 to Q7 and their meanwhile options.
- A share link's view may carry the set's `description` (one optional text field added to the link format).
- The page and proof routes the design does not name (Q3).
- **Undo or Discard of a proposal leaves the panels it added closed in Current panels** (M3-CONTRACT 6.2,
  integrator's ruling): the same as after undoing Open link; they are not removed from the list.
- **A reload during a preview is a Discard** (M3-CONTRACT 6.3): the page shows the view from before the preview and
  the proposal is still pending.
- QUESTIONS Q15, Q21 and Q22 and their meanwhile options (Q21: the limits dropped after the security review).

## Security claims and residual risks to confirm

- **A user's uploaded view is on disk** (M2-CONTRACT C5): with "Let this agent see my current view" ticked, the page's
  view is kept in `<state_dir>/run/view-<hash>.json` (0600) for at most 30 minutes, so that every server worker answers
  `get_view` the same. The server operator can see that view (amendment 1's residual risk, restated).
- **Agents never receive the filter intent's dormant parts**, only the applied subset and a count (design-0100-filter-intent).
- **Allow covers one dataset per grant in M2** (design agent, M2-CONTRACT 3b): an agent allowed on one dataset must
  be allowed again for another; widening the dialog is an M3 decision.
