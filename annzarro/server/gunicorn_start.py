"""What ``annzarro serve`` becomes: gunicorn on this AnnZarro, from whatever folder the command stands in.

Run as a file, not imported: gunicorn starts itself anew by the name it was started with (USR2). The working folder is
the folder it stands in and nothing else, also when it reads its configuration anew.
"""
import sys

if __name__ == "__main__":
    import os

    here = os.path.dirname(os.path.abspath(__file__))
    own_folders = {here, os.path.dirname(os.path.realpath(__file__))}
    sys.path[:] = [p for p in sys.path if p not in own_folders]          # started as a file, its folder stands in front
    from importlib.machinery import PathFinder
    from importlib.util import module_from_spec

    spec = PathFinder.find_spec("annzarro", [os.path.dirname(os.path.dirname(here))])
    sys.modules["annzarro"] = own = module_from_spec(spec)
    spec.loader.exec_module(own)

    from gunicorn.app.wsgiapp import WSGIApplication

    class Gunicorn(WSGIApplication):
        def chdir(self):
            os.chdir(self.cfg.chdir)

    Gunicorn("%(prog)s [OPTIONS] [APP_MODULE]", prog="gunicorn").run()
