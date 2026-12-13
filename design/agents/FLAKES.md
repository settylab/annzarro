# Flake suspects

One entry per suspect: test id, commit, Slurm job, failure, `--repeat 5` result, classification.

| Test | Commit | Failed in | Repeat 5 alone | Classification |
|---|---|---|---|---|
| `annzarro/tests/utils/test_stop_pid_file.py::test_stops_an_annzarro_process` | 687ad2ce | full suite 13967649 task 0 (`assert 1 == 0`) | 5/5 pass (13969281) | flake under load (`-n 5` python lane); watch |
| `annzarro/tests/e2e/test_subset_parts_browser.py::test_stepping_parts_loads_disjoint_cells_that_cover_the_dataset` | 687ad2ce | full suite 13967649 task 0 (60 s `wait_for_function` timeout) | 5/5 pass (13969281) | flake under load (browser e2e inside the `-n 5` python lane); watch |
| `annzarro/tests/server/test_text_index.py::test_a_crawl_cut_by_its_time_is_kept_and_the_next_one_continues_from_it` | 88d24792 (code untouched by the agent work) | full suite 13969284 task 0 | 5/5 pass (13969600) | flake under load (time-budgeted crawl inside the `-n 5` python lane); watch |
| `annzarro/tests/browser/test_split_motion.py::test_split_motion_ends_where_layout_did[h]` | 687ad2ce and c3791f1f | full suite 13970329 shard 2 (`(638, 1280, [])`) | repeat 20: baseline 15/20 (13970526), M1 head 18/20 (13970527), same assertion | pre-existing flake (baseline fails as often); not caused by the agent work; candidate for the laptop to look at |
| `annzarro/tests/browser/test_site_admin_page.py::test_a_config_files_texts_are_shown_and_survive_looking_and_saving[webkit]` | c3791f1f | full suite 13970505 shard 1 (30 s `wait_for_selector` timeout) | 5/5 pass (13971975, on 6f863488); passed in full suite 13970545 | flake under load (WebKit); watch |
| `annzarro/tests/browser/test_admin_user_access.py::test_grant_a_collaborator_see_only_the_grants_then_revoke` | page lane 6353c77c | one combined run in the page lane (bob shown restricted at the start) | 5/5 alone; passes at baseline 687ad2ce and in a combined rerun | flake suspect under load; watch |
| `annzarro/tests/browser/test_select_filter.py::test_open_and_a_filter_step_are_within_the_loose_bound` | 687ad2ce and af01279d | M1 final gate 13976203 shard 4 (open 54.9 ms against a 50 ms bound) | repeat 20: baseline 9/20 (13977882), M1 head 17/20 (13977883) | host timing (SwiftShader, CPU under load): fails more often at baseline; not caused by the agent work; laptop check if wanted |
| `annzarro/tests/server/test_text_index.py::test_start_crawl_runs_in_the_background_and_finishes` | af01279d | M1 final gate 13976203 task 0 | 5/5 alone (13977828) | flake under load (same family as the crawl entry above) |
| `annzarro/tests/browser/test_rapid_settle.py::test_settle[large-reply_in_the_middle]` | af01279d | M1 final gate 13976203 shard 5 | 5/5 on af01279d (13977828) and at baseline (13977829) | flake under load (same family as LQ2) |

| `annzarro/tests/browser/test_render_drift.py::test_cell_plot_large_mode_risky_sequence[subset-in-and-out]` | ef589e4d | full gate 13978025 shard 1 (wait_for_selector timeout 60 s) | 5/5 on ef589e4d (13978065) and at baseline 687ad2ce (13978066) | flake under load |
| `annzarro/tests/browser/test_table_resolver.py::test_race_back_and_forward_with_other_settings_rebuilds` | 365afaac | full gate 13984625 shard 1 | 10/10 on 17f6739f (13987676) and on df8d8261 (13987678) | flake under load |
| `annzarro/tests/server/test_agent_owner.py::test_a_hundred_wrong_keys_cost_the_right_one_nothing_and_write_nothing` | 010771d0 (levels), also base 632db40a | 14014070 / 14014071 (×8 each) | 4 of 8 head, 3 of 8 base | Cause shown: after `test_path_access.py` in the same worker, its health thread writes `health/<host>.json` into the watched state directory; not an agent write. Work item: stop that thread at teardown |
| `annzarro/tests/...export_staged run-reports` (headless export, staged run report) | aa8e2445 / cdc122ee | ev-keys full suite | 10/10 alone on both | Cause shown (review-evkeys): `static/js/headless-run.js:95` records whole-second durations, which JSON turns into an integer where the test expects a float; not agent code. Work item |
| `annzarro/tests/server/test_listeners.py` (the old-port case) | aa8e2445 / cdc122ee | ev-keys full suite | 10/10 alone on both | Pre-existing race in the test helper `_free_port` (a port freed then taken by another worker); not agent code |
| `annzarro/tests/browser/test_gene_score_plots.py::test_large_plot_mode_axes_and_states` | d0dfd944 | full gate 14024772 shard 5 (1 failure under full load) | 10/10 alone on d0dfd944 (14025167) and on cdc122ee (14025168) | Large plot mode, the same class as LQ2: `_drawn` read before the large-mode draw settled under a loaded node; no lane touched the test or the plot code. |

Not flakes (reproducible on the nexus at baseline, in LAPTOP-QUEUE.md): LQ1 bundle gzip (zlib-ng), LQ2 rapid settle
large-three_plots_in_turn (5/5 fail), LQ3 listing signatures (coarse mtime).
