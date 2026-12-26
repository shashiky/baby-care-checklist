"""Serve the app to this computer only, and keep one file per child in this folder.

Usage: python serve.py [--no-open]
       python serve.py --phone    try the app on a phone on the same Wi-Fi (see phone_test)

Keep the address http://localhost:8123. Browsers tie saved entries to the exact address,
so a different port would look like an empty app.
"""
import functools
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

PORT = 8123
PHONE_PORT = 8124
URL = f'http://localhost:{PORT}/'
STATIC = {'/', '/index.html', '/sw.js', '/manifest.webmanifest', '/icon-192.png', '/icon-512.png'}
WRITABLE = re.compile(r'baby-care-[\w-]{1,120}\.json')  # no dots, slashes or spaces, so it stays in the folder
MAX = 20_000_000
LOCK = threading.Lock()


def tag(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def retry(work):
    """Windows refuses briefly while a virus scanner or backup has the file open."""
    for _ in range(10):
        try:
            return work()
        except PermissionError:
            time.sleep(.05)
    return work()


class Handler(http.server.SimpleHTTPRequestHandler):
    """data is the folder for the children's files. Without it there is no file access at all."""
    # Set here because Windows can report .js as text/plain, which blocks the offline copy.
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        '.js': 'text/javascript',
        '.webmanifest': 'application/manifest+json',
    }

    def __init__(self, *args, data=None, key=None, hosts=(), **kwargs):
        self.data, self.key, self.hosts = data, key, ('localhost', '127.0.0.1', *hosts)
        super().__init__(*args, **kwargs)

    def log_message(self, *args):
        pass

    # Other websites must not reach the files. The Host check stops a site that points its own name at this
    # computer, and a page from elsewhere cannot send our header without permission, which is never given.
    def local(self):
        port = self.server.server_port
        return self.headers.get('Host') in [f'{h}:{port}' for h in self.hosts]

    def trusted(self):
        return (self.data and self.local() and self.headers.get('X-Baby-Care') == '1'
                and self.headers.get('Origin') in (None, 'http://' + self.headers['Host'])
                and (not self.key or hmac.compare_digest(self.headers.get('X-Key', '').encode(), self.key.encode())))

    def reply(self, code, body=None):
        out = json.dumps(body or {}).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(out)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(out)

    def send_head(self):  # GET and HEAD of the app itself, and nothing else in the folder
        if not self.local():
            return self.send_error(403)
        path = urllib.parse.urlsplit(self.path).path
        if path not in STATIC and not (self.key and path == '/phone-check.html'):
            return self.send_error(404)
        return super().send_head()

    def do_GET(self):
        if self.path != '/api/files':
            return super().do_GET()
        if not self.data:
            return self.reply(404)
        if not self.trusted():
            return self.reply(403)
        files = []
        with LOCK:
            for e in sorted(os.scandir(self.data), key=lambda e: e.name):
                if re.fullmatch(r'baby-care-.+\.json', e.name, re.I) and e.is_file() and e.stat().st_size <= MAX:
                    data = retry(lambda: read(e.path))
                    files.append({'name': e.name, 'text': data.decode('utf-8-sig', 'replace'), 'tag': tag(data)})
        self.reply(200, {'folder': os.path.basename(self.data), 'files': files})

    def change(self, body):
        """Write (or delete, when body is None) only if the file is still the one the page last read."""
        name = urllib.parse.unquote(self.path[len('/api/files/'):]) if self.path.startswith('/api/files/') else ''
        if not self.data:
            return self.reply(404)
        if not self.trusted():
            return self.reply(403)
        if not WRITABLE.fullmatch(name):
            return self.reply(400)
        path = os.path.join(self.data, name)
        with LOCK:
            now = tag(retry(lambda: read(path))) if os.path.isfile(path) else 'none'
            if self.headers.get('If-Match') != now:
                return self.reply(409)
            if body is None:
                if now != 'none':
                    retry(lambda: os.remove(path))
            else:  # write beside it, then swap, so a crash cannot leave half a file
                part = path + '.part'
                with open(part, 'wb') as f:
                    f.write(body)
                    f.flush()
                    os.fsync(f.fileno())
                retry(lambda: os.replace(part, path))
        self.reply(200)

    def do_PUT(self):
        size = self.headers.get('Content-Length', '')
        if not size.isdigit() or int(size) > MAX:
            return self.reply(413)
        body = self.rfile.read(int(size))
        try:
            ok = json.loads(body.decode('utf-8'))['app'] == 'baby-care-checklist'
        except (ValueError, KeyError, TypeError):
            ok = False
        self.change(body) if ok else self.reply(400)

    def do_POST(self):  # results from phone-check.html, in phone test mode only
        size = self.headers.get('Content-Length', '')
        if not size.isdigit() or int(size) > 5000:
            return self.reply(413)
        text = self.rfile.read(int(size)).decode('utf-8', 'replace')
        if not self.key or self.path != '/api/report':
            return self.reply(404)
        if not self.trusted():
            return self.reply(403)
        self.server.report(''.join(c for c in text if c.isprintable() or c == '\n'))
        self.reply(200)

    def do_DELETE(self):
        self.change(None)


def show_page():
    if shutil.which('termux-open-url'):  # Android, started by phone.sh
        subprocess.run(['termux-open-url', URL], check=False)
    else:
        webbrowser.open(URL)


def running():
    """What is on the port: 'app', 'old' (the app without file access), 'other' or None."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=3) as r:
            if b'<title>Baby care checklist</title>' not in r.read(4000):
                return 'other'
    except urllib.error.HTTPError:
        return 'other'
    except urllib.error.URLError as e:
        return None if isinstance(e.reason, ConnectionRefusedError) else 'other'
    except OSError:
        return 'other'
    try:
        ask = urllib.request.Request(f'http://127.0.0.1:{PORT}/api/files', headers={'X-Baby-Care': '1'})
        with urllib.request.urlopen(ask, timeout=10):
            return 'app'
    except OSError:
        return 'old'


def phone_test():
    """Serve to phones on the same Wi-Fi. Uses its own folder, phone-test, and never the real child files.

    The connection is plain http, so others on the network could read it. Use made-up entries, on a trusted network.
    """
    folder = os.path.dirname(os.path.abspath(__file__))
    data = os.path.join(folder, 'phone-test')
    os.makedirs(data, exist_ok=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:  # finds our own address; nothing is sent
        try:
            s.connect(('192.0.2.1', 9))
            ip = s.getsockname()[0]
        except OSError:
            sys.exit('This computer is not connected to a network.')
    if '--ip' in sys.argv[:-1]:  # when a VPN or second adapter makes the guess wrong
        ip = sys.argv[sys.argv.index('--ip') + 1]
    saved = os.path.join(data, 'key.txt')  # kept, so an icon on the phone still works next time
    if not os.path.exists(saved):
        with open(saved, 'w') as f:
            f.write(''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(8)))
    with open(saved) as f:
        key = f.read().strip()
    if not key:
        sys.exit(f'{saved} is empty. Delete it and try again.')
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex((ip, PHONE_PORT)) == 0:
            sys.exit(f'Port {PHONE_PORT} is already in use. The phone test may be running in another window.')
    server = http.server.ThreadingHTTPServer((ip, PHONE_PORT), functools.partial(Handler, directory=folder, data=data, key=key, hosts=(ip,)))
    server.report = lambda text: print('\nPhone check result:\n' + text, flush=True)
    print(f'On the phone, on the same Wi-Fi, open:\n\n    http://{ip}:{PHONE_PORT}/phone-check.html?key={key}\n\n'
          f'Android over USB: in chrome://inspect, forward port {PHONE_PORT} to {ip}:{PHONE_PORT}, then open\n\n'
          f'    http://localhost:{PHONE_PORT}/phone-check.html?key={key}\n\n'
          f'Test entries go to {data}. Your real child files are not used.\n'
          'If Windows asks, allow private networks only. Press Ctrl+C or close this window to stop.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    if '--phone' in sys.argv:
        return phone_test()
    show = '--no-open' not in sys.argv
    found = running()
    if found == 'other':
        sys.exit(f'Port {PORT} is being used by another program. Close it and try again.')
    if found == 'old':
        sys.exit(f'An older server for this app is still running on port {PORT}, and it cannot save files.\n'
                 'Close its window, or restart the computer, and try again.')
    if found == 'app':
        print(f'Already running at {URL}')
        if show:
            show_page()
        return
    folder = os.path.dirname(os.path.abspath(__file__))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Handler, directory=folder, data=folder))
    print(f'Baby care checklist is at {URL}\nChild files are saved in {folder}\n'
          'Keep this window open while you use the app. If you close it, entries stay in the browser\n'
          'and go into the files the next time you start it.', flush=True)
    if show:
        show_page()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
