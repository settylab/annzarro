"""Shared fixtures for the deep-link smoke tests.

These tests exercise the DoLiMap -> AnnZarro deep-link path in-process via Flask's
test client (no live server / no bound port needed), against the tiny committed
``fixture_small.zarr`` so they run anywhere ``pytest`` runs -- no real dataset and
no ``anndata`` required at test time. Regenerate the fixture with
``annzarro/tests/utils/make_fixture_zarr.py`` (needs an env with anndata).
"""
import os

import pytest

# Repo root = .../annzarro (package) -> parent of the package dir.
_THIS = os.path.abspath(__file__)
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(_THIS))))
TEST_DATA_DIR = os.path.join(REPO_ROOT, "annzarro", "tests", "data")
FIXTURE_PATH = os.path.join(TEST_DATA_DIR, "fixture_small.zarr")


@pytest.fixture(scope="session")
def fixture_path():
    """Absolute path to the committed toy zarr dataset."""
    if not os.path.isdir(FIXTURE_PATH):
        pytest.skip(
            f"fixture missing: {FIXTURE_PATH} -- regenerate via "
            "annzarro/tests/utils/make_fixture_zarr.py"
        )
    return FIXTURE_PATH


@pytest.fixture(scope="session")
def app():
    """A Flask app wired to the test data dir, auth disabled."""
    from annzarro.server.core import create_app

    from annzarro.core import store_confine

    made = create_app(
        {
            "TESTING": True,
            "DEBUG": False,
            "auth_enabled": False,
            "data_dir": TEST_DATA_DIR,
        }
    )
    _APP_CHECKS[:] = [store_confine.state()]
    return made


@pytest.fixture()
def client(app):
    return app.test_client()


_APP_CHECKS = []


@pytest.fixture(autouse=True)
def _the_shared_app_keeps_its_checks():
    """The session's app configures core/store_confine once; the settings are put back for every test (the suite's own reset
    runs per module and per test), so the end-to-end tests read through the checks a server has."""
    from annzarro.core import store_confine
    if _APP_CHECKS:
        store_confine.restore(_APP_CHECKS[0])
    yield
