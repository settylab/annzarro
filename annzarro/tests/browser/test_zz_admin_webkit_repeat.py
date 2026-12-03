"""TEMPORARY, not for merge: open the admin Site tab in a fresh WebKit context 30 times, to see the CI-only timeout of
test_site_admin_page.py::test_a_config_files_texts_are_shown_and_survive_looking_and_saving[webkit] happen again, with the page's state
in the failure message (test_site_admin_page._explain). Delete with the branch."""
import pytest

from annzarro.tests.browser.test_site_admin_page import _open_tab, pw, yaml_site  # noqa: F401


@pytest.fixture(scope="module")
def webkit(pw):  # noqa: F811
    b = pw.webkit.launch()
    yield b
    b.close()


@pytest.mark.parametrize("n", range(30))
def test_the_site_tab_opens_in_a_fresh_webkit_context(webkit, yaml_site, n):  # noqa: F811
    context, page = _open_tab(webkit, yaml_site[0])
    context.close()
