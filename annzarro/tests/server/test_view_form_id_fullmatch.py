"""An id the schema's pattern refuses is refused by the view form as by ``check`` (review of lane sot-check, finding 2): Python's ``$`` matches before a final newline."""
import pytest

from annzarro.agent import check
from annzarro.server.agent import view_form


@pytest.mark.parametrize("panel_id", ["cell-plot-a\n", "cell-plot-a" + "b" * 100 + "\n", "cell-plot-a\n\n"])
def test_an_id_with_a_trailing_newline_names_no_panel(panel_id):
    assert view_form.panel_type(panel_id) is None
    pattern, _ = check.panel_id_rule()
    assert pattern.fullmatch(panel_id) is None, "check refuses it too"


def test_a_plain_id_still_names_its_type():
    assert view_form.panel_type("cell-plot-a") == "cell-plot"
