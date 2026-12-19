"""Development mode: the same interface in an ordinary browser, served on 127.0.0.1 only.

API calls need the random token from the address the program prints, and the Host header must be this server, so that
other web pages cannot call it (cross-site requests, DNS rebinding).
"""
import http.server
import json
import mimetypes
import os
import secrets
import urllib.parse

UI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'ui')


def make_server(api, port=0):
    token = secrets.token_urlsafe(24)
    allowed = set(api._methods())

    class Handler(http.server.BaseHTTPRequestHandler):
        def reply(self, code, body=b'', kind='application/json'):
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; style-src 'self'")
            self.end_headers()
            self.wfile.write(body)

        def host_ok(self):
            return self.headers.get('Host') in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')

        def do_GET(self):
            if not self.host_ok():
                return self.reply(403)
            path = urllib.parse.urlparse(self.path).path
            rel = os.path.normpath(path.lstrip('/') or 'index.html')
            full = os.path.join(UI, rel)
            if rel.startswith('..') or not os.path.isfile(full):
                return self.reply(404)
            with open(full, 'rb') as f:
                self.reply(200, f.read(), mimetypes.guess_type(full)[0] or 'application/octet-stream')

        def do_POST(self):
            name = urllib.parse.urlparse(self.path).path.removeprefix('/api/')
            if not self.host_ok() or not secrets.compare_digest(self.headers.get('X-Token', ''), token):
                return self.reply(403)
            if name not in allowed or self.headers.get('Content-Type') != 'application/json':
                return self.reply(404)
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            result = getattr(api, name)(*body.get('args', []))
            self.reply(200, json.dumps(result, default=str).encode())

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(('127.0.0.1', port), Handler)
    return server, f'http://127.0.0.1:{server.server_port}/index.html#token={token}'
