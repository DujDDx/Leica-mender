"""The desktop window: the interface in the system's own web view (WebKit on macOS, Edge WebView2 on Windows) via pywebview."""
import os

from .api import Api
from .server import UI


def run(debug=False):
    try:
        import webview
    except ImportError:
        raise SystemExit('pywebview is needed for the window:  pip install -r requirements.txt\n'
                         'Or open the interface in a browser:  python -m m9mender --browser')
    api = Api()
    window = webview.create_window('Leica-mender', url=os.path.join(UI, 'index.html'),
                                   width=1280, height=820, min_size=(1024, 680))
    # Only the endpoints go to the page (as window.pywebview.api.<name>), not the Api object: pywebview would walk a
    # js_api object's attributes, so the workspace, card backend and USB transport would be reachable past the checks.
    window.expose(*(getattr(api, name) for name in api._methods()))
    api._attach(window)
    # http_server: the interface is served over http, as ES modules and the translations need it
    webview.start(debug=debug, private_mode=True, http_server=True)
