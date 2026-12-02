"""Started inside the server subprocess when ``annzarro.tests.layers.cov_server`` put this folder on PYTHONPATH.

Starts coverage.py (``COVERAGE_PROCESS_START``; a ``.pth`` that does the same is harmless, coverage starts once),
registers the process, and installs a SIGUSR1 handler: the test runner writes the node id of the test about to run
into ``<ANNZARRO_COV_DIR>/ctx`` and signals; the handler switches coverage.py's dynamic context to it and
acknowledges in ``<dir>/ack/<pid>``. Only active when ``ANNZARRO_COV_DIR`` is set, and never raises.
"""
import os

_d = os.environ.get("ANNZARRO_COV_DIR")
if _d and os.environ.get("COVERAGE_PROCESS_START"):
    try:
        import coverage
        coverage.process_startup()
    except Exception:
        pass
    try:
        import signal

        def _switch(sig, frame):
            try:
                import coverage
                with open(os.path.join(_d, "ctx")) as fh:
                    name = fh.read().strip()
                cov = coverage.Coverage.current()
                if cov is not None:
                    cov.switch_context(name)
                with open(os.path.join(_d, "ack", str(os.getpid())), "w") as fh:
                    fh.write(name)
            except Exception:
                pass

        os.makedirs(os.path.join(_d, "pids"), exist_ok=True)
        os.makedirs(os.path.join(_d, "ack"), exist_ok=True)
        with open(os.path.join(_d, "pids", str(os.getpid())), "w") as fh:
            fh.write("1")
        signal.signal(signal.SIGUSR1, _switch)
    except Exception:
        pass
