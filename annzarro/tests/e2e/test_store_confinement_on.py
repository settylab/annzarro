"""The app the end-to-end tests share is read like a server's: with the checks on its own files (core/store_confine.py)."""


def test_the_shared_app_reads_with_the_own_files_checks(app):
    from annzarro.core import store_confine
    assert store_confine._own_fn is not None
