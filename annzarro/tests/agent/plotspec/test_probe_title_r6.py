"""Review probe, round 6: a criterion that names its column by title only (no origData). The reference finds the type column by title or
origData (reference/rows.py _Criterion), so the page types it date; the numbers type only origData-named columns and keep it string."""
from annzarro.tests.agent.plotspec.test_probe_numbers_r6 import data, store_path, doc, EXTRA, _day  # noqa: F401
from annzarro.tests.agent.plotspec import numbers_helpers as nh


def test_a_title_only_date_criterion_counts_days(store_path):
    c = {"condition": "<", "data": "dmix", "type": "date", "value": ["2024-02-10"]}
    want = sum(1 for x in EXTRA["dmix"] if _day(x) is not None and _day(x) < "2024-02-10")
    answer = nh.run(doc([c], "dmix"), store_path, strict=False)
    assert nh.number(answer, "cell-table-a#filter", "table.filter", "passing") == nh.held("int", want)


def test_a_title_only_equals_on_a_date_column_compares_days(store_path):
    c = {"condition": "=", "data": "dmix", "type": "string", "value": ["2024-02-12"]}
    want = sum(1 for x in EXTRA["dmix"] if _day(x) == "2024-02-12")
    answer = nh.run(doc([c], "dmix"), store_path, strict=False)
    assert nh.number(answer, "cell-table-a#filter", "table.filter", "passing") == nh.held("int", want)
