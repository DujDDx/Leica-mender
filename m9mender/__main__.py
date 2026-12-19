"""python -m m9mender             the desktop window
python -m m9mender --browser   the same interface in a browser on 127.0.0.1 (development)
"""
import argparse
import webbrowser

from . import __version__


def main():
    ap = argparse.ArgumentParser(prog='m9mender', description=f'Leica-mender {__version__}')
    ap.add_argument('--browser', action='store_true', help='serve the interface on 127.0.0.1 instead of opening a window')
    ap.add_argument('--port', type=int, default=0)
    ap.add_argument('--no-open', action='store_true', help='with --browser: only print the address')
    ap.add_argument('--fake-card', action='append', default=[], metavar='DIR',
                    help='development: use this folder as an SD card (repeatable); no real cards are listed then')
    ap.add_argument('--debug', action='store_true')
    a = ap.parse_args()
    if not a.browser:
        from .app import run
        return run(a.debug)
    from .api import Api
    from .server import make_server
    backend = None
    if a.fake_card:
        from .write.volumes import FolderBackend
        backend = FolderBackend(*a.fake_card)
    server, url = make_server(Api(backend=backend), a.port)
    print(f'Leica-mender {__version__}: {url}', flush=True)
    if not a.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
