"""The pytest hooks of the layered-test tooling, in one module.

The suite's conftest calls these; a temporary project (the tooling's own tests) loads the same hooks with
``-p annzarro.tests.layers.plugin`` (or standalone, see the import below). Selection runs before the shard split, so ``--select-from`` and
``--shard`` compose (the shard then splits the selected files).
"""
if __package__:
    from annzarro.tests.layers import record, selection
else:                       # the tooling's own tests load this file standalone (-p plugin, its folder on PYTHONPATH), and an
                            # installed annzarro may be another version than the files beside this one:
    import record           # importing the annzarro package costs a second of numpy and zarr in every pytest they start
    import selection


def pytest_addoption(parser):
    parser.addoption(selection.OPTION, dest="select_from", metavar="FILE[:lane]", default=None,
                     help="run exactly the tests this manifest names (JSON lanes, JSON list, or one id per line); "
                          "an id that is not collected is an error")
    parser.addoption("--select-missing", dest="select_missing", choices=("error", "warn"), default="error",
                     help="a listed id that is not collected: error (default) or warn and run the rest (another environment)")
    parser.addoption(record.OPTION, dest="durations_jsonl", metavar="FILE", default=None,
                     help="append one JSON line per test with its setup/call/teardown seconds and outcome")


class _Recorder:
    """Registered by ``pytest_configure``: the logreport hook does not get the config, this holds it."""

    def __init__(self, config):
        self.config = config

    def pytest_runtest_logreport(self, report):
        record.logreport(self.config, report)

    def pytest_runtest_logstart(self, nodeid):
        record.logstart(self.config, nodeid)

    def pytest_collection_finish(self, session):
        record.collected(self.config, session.items)

    def pytest_report_collectionfinish(self, config):
        return getattr(config, "_annzarro_select", None)


def pytest_configure(config):
    record.configure(config)
    config.pluginmanager.register(_Recorder(config), "annzarro-layers-recorder")


def pytest_collection_modifyitems(config, items):
    selection.select_items(config, items)
