"""Runs phone.sh against a stand-in for GitHub, with real assertions. Needs only Python and a shell.

    python tests/phone_script.py [path to sh]
"""
import functools
import http.server
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SH = sys.argv[1] if len(sys.argv) > 1 else shutil.which('sh')
PORT = 8951  # not 8123, so an app that is in use is left alone
FILES = ['index.html', 'sw.js', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'serve.py', 'phone.sh', 'README.md']


def pack(path, skip=(), mark=''):
    with tarfile.open(path, 'w:gz') as t:
        for n in FILES:
            if n in skip:
                continue
            data = open(os.path.join(ROOT, n), 'rb').read().replace(b'\r\n', b'\n') if not n.endswith('.png') else open(os.path.join(ROOT, n), 'rb').read()
            if n == 'serve.py':
                data = data.replace(b'PORT = 8123', b'PORT = %d' % PORT).replace(b"'--no-open' not in sys.argv", b'False')
            if n == 'index.html':
                data += mark.encode()
            i = tarfile.TarInfo('baby-care-checklist-main/' + n)
            i.size = len(data)
            t.addfile(i, io.BytesIO(data))
        evil = tarfile.TarInfo('baby-care-checklist-main/../../escaped.txt')
        t.addfile(evil, io.BytesIO(b''))


def page():
    try:
        return urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=2).read().decode()
    except OSError:
        return ''


def main():
    assert SH, 'no shell found'
    assert b'\r' not in open(os.path.join(ROOT, 'phone.sh'), 'rb').read(), 'phone.sh has Windows line endings'
    assert not page(), f'port {PORT} is in use'
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        web, app, bin_ = (os.path.join(d, n) for n in ('web', 'my app', 'bin'))
        os.mkdir(web)
        os.mkdir(bin_)
        with open(os.path.join(bin_, 'python3'), 'w', newline='\n') as f:  # Windows has no python3 command
            f.write(f'#!/bin/sh\nexec "{sys.executable.replace(os.sep, "/")}" "$@"\n')
        os.chmod(os.path.join(bin_, 'python3'), 0o755)

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=web))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        env = {**os.environ, 'PATH': os.pathsep.join([bin_, os.path.dirname(SH), os.environ['PATH']]),
               'BABY_CARE_SOURCE': f'http://127.0.0.1:{s.server_port}/app.tar.gz', 'BABY_CARE_HOME': app.replace(os.sep, '/'), 'PYTHONDONTWRITEBYTECODE': '1'}

        def run(ok=True):
            """Start the script; return its output after checking the page, then stop it."""
            p = subprocess.Popen([SH, os.path.join(ROOT, 'phone.sh').replace(os.sep, '/')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True)
            html = ''
            for _ in range(100):
                html = page()
                if html or p.poll() is not None:
                    break
                time.sleep(.1)
            assert bool(html) == ok, p.communicate(timeout=5)[0] if p.poll() is not None else 'no page'
            if ok:
                if os.name == 'nt':
                    subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], capture_output=True)
                    out = subprocess.run(['netstat', '-ano'], capture_output=True, text=True).stdout  # exec can detach on Windows
                    for line in out.splitlines():
                        if f'127.0.0.1:{PORT} ' in line and 'LISTENING' in line:
                            subprocess.run(['taskkill', '/PID', line.split()[-1], '/F'], capture_output=True)
                else:
                    p.terminate()
            out = p.communicate(timeout=10)[0]
            assert ok or p.returncode
            return html, out

        _, out = run(ok=False)  # no download and nothing installed
        assert 'Check the internet' in out and not os.listdir(app)
        pack(os.path.join(web, 'app.tar.gz'))
        html, _ = run()
        assert '<title>Baby care checklist</title>' in html
        assert sorted(os.listdir(app)) == sorted(set(FILES) - {'README.md'}), os.listdir(app)
        child = os.path.join(app, 'baby-care-Mia-k1.json')
        open(child, 'w').write('mine')
        pack(os.path.join(web, 'app.tar.gz'), mark='<!--v2-->')
        assert '<!--v2-->' in run()[0]  # updated
        pack(os.path.join(web, 'app.tar.gz'), skip=['sw.js'], mark='<!--v3-->')
        html, out = run()  # an incomplete download changes nothing
        assert '<!--v2-->' in html and '<!--v3-->' not in html and 'missing sw.js' in out
        os.remove(os.path.join(web, 'app.tar.gz'))
        html, out = run()  # offline
        assert '<!--v2-->' in html and 'already on this phone' in out
        assert open(child).read() == 'mine'
        assert not [n for _, _, f in os.walk(d) for n in f if n == 'escaped.txt' or n.endswith('.new')]
    print('ok   phone script')


if __name__ == '__main__':
    main()
