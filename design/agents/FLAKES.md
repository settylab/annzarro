# Flake suspects

One entry per suspect: test id, commit, Slurm job, failure, `--repeat 5` result, classification.

| Test | Commit | Failed in | Repeat 5 alone | Classification |
|---|---|---|---|---|
| `annzarro/tests/utils/test_stop_pid_file.py::test_stops_an_annzarro_process` | 687ad2ce | full suite 13967649 task 0 (`assert 1 == 0`) | 5/5 pass (13969281); again in 14027566 (1c54765d, python lane), 5/5 on 1c54765d (14028842) and on 6a0844b6 (14028843) | flake under load (`-n 5` python lane); watch |
| `annzarro/tests/e2e/test_subset_parts_browser.py::test_stepping_parts_loads_disjoint_cells_that_cover_the_dataset` | 687ad2ce | full suite 13967649 task 0 (60 s `wait_for_function` timeout) | 5/5 pass (13969281) | flake under load (browser e2e inside the `-n 5` python lane); watch |
| `annzarro/tests/server/test_text_index.py::test_a_crawl_cut_by_its_time_is_kept_and_the_next_one_continues_from_it` | 88d24792 (code untouched by the agent work) | full suite 13969284 task 0 | 5/5 pass (13969600); again in 14027566 (1c54765d, python lane), 5/5 on 1c54765d (14028842) and on 6a0844b6 (14028843) | flake under load (time-budgeted crawl inside the `-n 5` python lane); watch; again in z2-pytest 14095759 on b761d5829 (annzarro v0100 lane sot-fixes): repeat 10 alone 10/10 (14097590) |
| `annzarro/tests/browser/test_split_motion.py::test_split_motion_ends_where_layout_did[h]` | 687ad2ce and c3791f1f | full suite 13970329 shard 2 (`(638, 1280, [])`) | repeat 20: baseline 15/20 (13970526), M1 head 18/20 (13970527), same assertion | pre-existing flake (baseline fails as often); not caused by the agent work; candidate for the laptop to look at |
| `annzarro/tests/browser/test_site_admin_page.py::test_a_config_files_texts_are_shown_and_survive_looking_and_saving[webkit]` | c3791f1f | full suite 13970505 shard 1 (30 s `wait_for_selector` timeout) | 5/5 pass (13971975, on 6f863488); passed in full suite 13970545 | flake under load (WebKit); watch |
| `annzarro/tests/browser/test_admin_user_access.py::test_grant_a_collaborator_see_only_the_grants_then_revoke` | page lane 6353c77c | one combined run in the page lane (bob shown restricted at the start) | 5/5 alone; passes at baseline 687ad2ce and in a combined rerun | flake suspect under load; watch |
| `annzarro/tests/browser/test_select_filter.py::test_open_and_a_filter_step_are_within_the_loose_bound` | 687ad2ce and af01279d | M1 final gate 13976203 shard 4 (open 54.9 ms against a 50 ms bound) | repeat 20: baseline 9/20 (13977882), M1 head 17/20 (13977883) | host timing (SwiftShader, CPU under load): fails more often at baseline; not caused by the agent work; laptop check if wanted |
| `annzarro/tests/server/test_text_index.py::test_start_crawl_runs_in_the_background_and_finishes` | af01279d | M1 final gate 13976203 task 0 | 5/5 alone (13977828) | flake under load (same family as the crawl entry above) |
| `annzarro/tests/browser/test_rapid_settle.py::test_settle[large-reply_in_the_middle]` | af01279d | M1 final gate 13976203 shard 5 | 5/5 on af01279d (13977828) and at baseline (13977829) | Not a flake: attributed to LQ2's cause (LAPTOP-QUEUE.md, fixed in PR 227 CI) by the identical P1 signature "2 requests in flight, 1 of them needed"; no trace of this instance |
| `annzarro/tests/browser/test_memory_guard_buffers.py::test_subset_counts_the_buffers_of_every_plot[chromium]` | b761d5829 (draw guard only; the test does not touch the agent layer) | full suite 14095758 task 4 (30 s wait for `#subset-modal` to hide; the same task also failed `test_split_motion[h]`) | repeat 10 alone 10/10 (14096657) | flake under load, failed once; not caused by the lane |
| `annzarro/tests/browser/test_count_plot_sources.py::test_picking_grouping_lists_groupings_then_tables_then_a_new_grouping_and_stores_the_groupings_source` | b761d5829 (the lane's change does not touch it) | full suite 14095758 task 3 (grouping popover list `[['Cell groupings', ['Grouping 1']], ['', ['New grouping…']]]` where a Cell tables row was expected; test_count_plot_sources.py:337) | repeat 10 alone 10/10 on 136591093 (14101636) | flake under load, failed once; not caused by the lane |
| `annzarro/tests/browser/test_site_links.py::test_the_footer_is_small_centred_and_covers_nothing[390-844-light]` | 9429d368b (sot-fixes merged with int 59bd07866) | full suite 14098462 task 1 (also 14094626 task 1) | repeat 10: head 9/10 (14099819), int 59bd07866 10/10 (14099821); repeat 20: head 20/20 (14100294), int 19/20 (14100295) | pre-existing flake (int fails as well); not caused by the lane |
| `annzarro/tests/browser/test_desktop_words.py::test_a_walk_of_the_desktop_app_never_says_server_host_upload_or_remote` | 9429d368b | full suite 14098462 task 1 (15 s timeout waiting for Back to leave history entry 3) | repeat 10 alone 10/10 (14099820) | flake under load, failed once; not caused by the lane |

| `annzarro/tests/browser/test_render_drift.py::test_cell_plot_large_mode_risky_sequence[subset-in-and-out]` | ef589e4d | full gate 13978025 shard 1 (wait_for_selector timeout 60 s) | 5/5 on ef589e4d (13978065) and at baseline 687ad2ce (13978066) | flake under load |
| `annzarro/tests/browser/test_table_resolver.py::test_race_back_and_forward_with_other_settings_rebuilds` | 365afaac | full gate 13984625 shard 1 | 10/10 on 17f6739f (13987676) and on df8d8261 (13987678) | flake under load |
| `annzarro/tests/server/test_agent_owner.py::test_a_hundred_wrong_keys_cost_the_right_one_nothing_and_write_nothing` | 010771d0 (levels), also base 632db40a | 14014070 / 14014071 (×8 each) | 4 of 8 head, 3 of 8 base | Cause shown: after `test_path_access.py` in the same worker, its health thread writes `health/<host>.json` into the watched state directory; not an agent write. Work item: stop that thread at teardown |
| `annzarro/tests/...export_staged run-reports` (headless export, staged run report) | aa8e2445 / cdc122ee | ev-keys full suite | 10/10 alone on both | Cause shown (review-evkeys): `static/js/headless-run.js:95` records whole-second durations, which JSON turns into an integer where the test expects a float; not agent code. Work item |
| `annzarro/tests/server/test_listeners.py` (the old-port case) | aa8e2445 / cdc122ee | ev-keys full suite | 10/10 alone on both | Pre-existing race in the test helper `_free_port` (a port freed then taken by another worker); not agent code |
| `annzarro/tests/browser/test_gene_score_plots.py::test_large_plot_mode_axes_and_states` | d0dfd944 | full gate 14024772 shard 5 (1 failure under full load) | 10/10 alone on d0dfd944 (14025167) and on cdc122ee (14025168) | Large plot mode, the same class as LQ2: `_drawn` read before the large-mode draw settled under a loaded node; no lane touched the test or the plot code. |
| `annzarro/tests/browser/test_rapid_settle.py::test_plot_draws_once[large-reply_in_the_middle]` | 6381d827 | full gate 14030041 shard 2 (under full load) | 10/10 alone on 6381d827 (14030736) | Not a flake: attributed to LQ2's cause (LAPTOP-QUEUE.md, fixed in PR 227 CI) by the identical P1 signature "2 requests in flight, 1 of them needed"; no trace of this instance |
| `annzarro/tests/browser/test_table_resolver.py::test_race_back_and_forward_with_other_settings_rebuilds` | 6381d827 | full gate 14030041 shard 2 (under full load) | 10/10 alone on 6381d827 (14030736) | A timing race under a loaded node; no table or plot code changed since 8cdfa3e4. |
| `annzarro/tests/browser/test_rapid_changes.py::test_one_plot_x_y_colour_then_x_again[large-reversed]` | fb0414c9 and 1edb1c03 | rapid-settle/changes set of five files, `-n 2` (14031777, 14032068, 14032165): Back did not leave history entry 3 in 15 s | 10/10 alone on fb0414c9 (14031960) and c530013d (14031962); in the set: baseline 1 of 5 failed, ev-settle commits 2 of 6 | pre-existing flake under load (baseline fails too); same symptom as the CI item 20 Back failure |
| `annzarro/tests/browser/test_rapid_settle.py::test_settle[large-three_plots_in_turn]` / `::test_plot_draws_once[...]`: **P3** "work after the last change that a direct load of the final view does not do (or does twice)", a series address fetched twice | page code of fb0414c9 (before the fix), temporary tracing | repeat run 14032005, run 15 (once; dump truncated) | with the fix: 0 failures in 251 runner executions of the P3 check on these ids (95% upper bound about 1.2% per execution) | Open residual, not LQ2: a shared read whose grace ran out between a reply's headers and its body is read again, and P3 counts both. A large-plot load that waits for its draw turn does not join the reads it will need, so they are cancelled after the grace and read again |
| `annzarro/tests/browser/test_rapid_settle.py::test_settle[regular-one_plot_many_axes]` | 055f570f | PR 227 full suite 49244889421, browser shard 1 (CI runner): Back did not leave history entry 3 in 15 s, nothing outstanding | repeat 40 on ubuntu-latest at `-n 2`: branch 055f570f 40/40 (49261089281), main 40/40 (49261129191) | rare flake under the full suite's load; same symptom as the `rapid_changes[large-reversed]` row, which fails at baseline too; no branch raise shown |
| `annzarro/tests/js/cell-gene-draw.test.mjs` "scaling: ten times the cells take at most fifteen times as long" | 055f570f | PR 227 full suite 49244889421, pytest + JS job: dots 3.06 ms of CPU for 4,000 cells, 46.83 ms for 40,000 (15.3 times against 15) | neither the test nor the draw code differs from main | timing at the bound on a CI runner; not caused by the branch; watch |

## PR 227's five browser intermittents, branch against main

Each failed once in the full CI of PR 227 (fb0414c9). Question: does the branch raise their rate? Passes of the five together
at `-n 2`, `repeat=20` or `repeat=40`. Main is origin/main 5e40b2aa; its runner runs add only the targeted tooling and the list.
The branch's app code is the same in all its runs; run 3 also logged what Back does in `view-history.js`.

| Test (`annzarro/tests/browser/`) | Nexus branch / main | Runner branch | Runner main | Verdict |
|---|---|---|---|---|
| `test_split_motion.py::test_split_motion_ends_where_layout_did[h]` `(638, 1280, [])` | 19/20, 14/20 | 81/100 (17/20, 31/40, 33/40) | 55/60 (18/20, 37/40) | pre-existing; no branch raise shown |
| `test_rapid_changes.py::test_one_reply_comes_in_the_middle_of_the_changes[large-oldest_last]` (Back stays on entry 4) | 20/20, 20/20 | 95/100 (17/20, 38/40, 40/40) | 60/60 | no branch raise shown; cause not found |
| `test_cell_gene_plot_options.py::test_the_point_size_acts_goes_auto_again_and_is_undone[cell-plot]` (wait timeout) | 20/20, 20/20 | 99/100 | 60/60 | no branch raise shown |
| `test_wheel_flick_smooth.py::test_flick_moves_at_once[slow_across]` | 20/20, 20/20 | 100/100 | 60/60 | not reproduced |
| `test_autosave_download.py::test_download_writes_the_autosave_without_opening_or_fetching_and_the_file_uploads_to_the_same_view` | 20/20, 20/20 | 100/100 | 60/60 | not reproduced (under L1 load it failed once in CI) |

Runs: nexus 14031694 (branch), 14031695 (main); runner branch 49208693131, 49210266648, 49213881810; runner main 49208697881,
49210275762.

**Verdict: no branch raise is shown at these n.** It is not shown absent either. On the runner the branch fails more often
(Fisher two-sided p = 0.07 for split motion, 0.16 for rapid changes); on the nexus split motion fails more often on main, and
runner plus nexus together give p = 0.69 and 0.16.

**Join grace (ac57a411, the rapid-settle fix of PR 227 CI).** Branch plus that commit, run 49210272087: split motion 37/40, rapid changes 40/40,
point size 39/40. This is not taken as a fix of either flake: on the nexus neither session gives a data request up or asks for
a series twice (probes 14032202, 14032204, 14032206), which is what the commit acts on. The same stale grace timer was in
`plot-utilities/large-plot.js` (fixed since, 1b2fc4f2), a path the large-plot case runs through; neither file differed from main,
and no run that logged Back caught the failure, so no link is shown.

| `annzarro/tests/browser/test_gene_score_plots.py::test_signatures_turned_off_by_the_administrator_says_so_over_the_plot` | int 9145e853 | q23 lane repeats | 2 of 10 fail on int alone | flake suspect, not caused by the own-files work; watch |
| `annzarro/tests/browser/test_count_set_conditions.py::test_changing_the_source_of_a_condition_set_commits_at_once_as_one_undo_step` | 6dfc9e11a (q23ext) | full array 14093796 task 6 (`wait_for_function` timeout for `.name-picker-option` count 1) | repeat 5 on 6dfc9e11a: 0/5 (14095256); repeat 3 on base 1931a4a43: 1/3 (14095410) | pre-existing, fails on the base as well (not this change); name-picker wait; candidate for the laptop |
| `annzarro/tests/e2e/test_dataset_list_cache.py::test_the_list_survives_a_reload_and_is_shown_before_the_server_answers` | 6dfc9e11a (q23ext) | z2-pytest full 14093799 (list order differs at index 3, `broken.zarr`) | alone on zarr 2: pass on 6dfc9e11a (14095469) and on base 1931a4a43 (14095470) | order-dependent in the full zarr-2 run; passes alone; watch |
**Ruled out for these tests:** agent polling and agent scripts (agent connections are off on their servers, and the page then
loads none). The five test files are those of main. A Back swallowed because an address write was only pending: a probe passes
on both trees (14032087, 14032088), since the `popstate` handler clears that timer first.

Not flakes (reproducible on the nexus at baseline, in LAPTOP-QUEUE.md): LQ1 bundle gzip (zlib-ng), LQ3 listing signatures (coarse mtime).
