"""The app on an imitated iPhone (WebKit) and Android phone (Chromium), with real assertions.

    python tests/mobile.py

Needs: pip install playwright, then playwright install chromium webkit
This imitates screen, touch and browser engine. It does not replace trying a real phone.
"""
import functools
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from offline import DOB, ROOT, Handler, Quiet, add_kid, shows, stop, until, wait_offline_copy  # noqa: E402

KEY = 'testkey1'
WIDE = '() => document.documentElement.scrollWidth - innerWidth'


def phone(name):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p, tempfile.TemporaryDirectory() as d:
        s = Quiet(('127.0.0.1', 0), functools.partial(Handler, directory=ROOT, data=d, key=KEY, hosts=('phone.test',)))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        port, errors, said = s.server_port, [], []
        s.report = said.append
        android = name == 'android'
        # phone.test stands for the computer's Wi-Fi address: plain http, so the browser limits what the page can do.
        b = p.chromium.launch(args=['--host-resolver-rules=MAP phone.test 127.0.0.1']) if android else p.webkit.launch()
        for host in (['phone.test'] if android else []) + ['localhost']:
            c = b.new_context(**p.devices['Pixel 7' if android else 'iPhone 15'])
            c.set_default_timeout(10000)
            q = c.new_page()
            q.on('pageerror', lambda e: errors.append(str(e)))
            base = f'http://{host}:{port}/'
            q.goto(base + 'phone-check.html?key=' + KEY)
            until(q, "() => document.getElementById('sum').innerText.startsWith('Everything')")
            for _ in range(40):
                if said:
                    break
                time.sleep(.05)
            assert 'OK: Saving on this phone' in said.pop()
            q.tap('#go')
            q.wait_for_selector('#kn, .go')
            if q.locator('.go').count():
                q.tap('.go')
            else:
                add_kid(q)
            before = q.locator('#k-feed0').inner_text()
            q.tap('#k-feed0')
            shows(q, 'k-feed0', f'{int(before.split("/")[0]) + 1}/8')
            for t in ('milestones', 'health', 'tasks', 'today'):
                q.tap('#t-' + t)
                assert q.evaluate(WIDE) <= 0, t
            q.tap('#yd')
            box = q.locator('dialog').bounding_box()
            assert box['x'] >= 0 and box['x'] + box['width'] <= q.evaluate('innerWidth')
            q.tap('dialog >> text=Close')
            small = q.evaluate("() => [...document.querySelectorAll('main button, nav button')].filter(b => b.offsetParent && b.getBoundingClientRect().height < 43.5).map(b => b.id)")
            assert not small, small
            until(q, "() => document.getElementById('sv').className === 'ok'")
            want = int(before.split('/')[0]) + 1
            for _ in range(100):
                try:
                    j = [json.loads(open(os.path.join(d, n), encoding='utf-8').read()) for n in os.listdir(d) if n.endswith('.json')]
                    if any(x['v'].get('counts', {}).get('feed0') == want for f in j for x in f['docs'].values()):
                        break
                except (PermissionError, FileNotFoundError):  # being swapped right now
                    pass
                time.sleep(.05)
            else:
                raise AssertionError('not in the test folder')
            if host == 'localhost' and android:  # what a phone gets over a USB cable
                wait_offline_copy(q)
                stop(s)
                q.reload()
                shows(q, 'k-feed0', f'{want}/8')
            elif host != 'localhost':
                assert not q.evaluate('isSecureContext')
                w = b.new_context().new_page()  # without the key: usable, but no files
                w.goto(base)
                w.wait_for_selector('#kn')
        assert not errors, errors


def key():
    """Nobody on the Wi-Fi gets the files without the key."""
    with tempfile.TemporaryDirectory() as d:
        s = Quiet(('127.0.0.1', 0), functools.partial(Handler, directory=ROOT, data=d, key=KEY, hosts=('phone.test',)))
        s.report = lambda t: None
        threading.Thread(target=s.serve_forever, daemon=True).start()

        def ask(method, path, **h):
            c = http.client.HTTPConnection('127.0.0.1', s.server_port, timeout=5)
            c.request(method, path, 'x' if method == 'POST' else None, {'Host': f'phone.test:{s.server_port}', 'X-Baby-Care': '1', **{k.replace('_', '-'): v for k, v in h.items()}})
            return c.getresponse().status
        for m, path in (('GET', '/api/files'), ('DELETE', '/api/files/baby-care-a.json'), ('POST', '/api/report')):
            assert ask(m, path) == 403
            assert ask(m, path, X_Key='wrong') == 403
        assert ask('GET', '/api/files', X_Key=KEY) == 200
        assert ask('GET', '/api/files', X_Key=KEY, Host='evil.example') == 403
        # The everyday server has no check page and takes no reports.
        t = Quiet(('127.0.0.1', 0), functools.partial(Handler, directory=ROOT, data=d))
        threading.Thread(target=t.serve_forever, daemon=True).start()
        c = http.client.HTTPConnection('127.0.0.1', t.server_port, timeout=5)
        c.request('GET', '/phone-check.html', headers={'Host': f'localhost:{t.server_port}'})
        assert c.getresponse().status == 404


def main():
    if sys.argv[1:2] == ['--one']:
        return key() if sys.argv[2] == 'key' else phone(sys.argv[2])
    names = ['iphone', 'android', 'key']
    jobs = [subprocess.Popen([sys.executable, __file__, '--one', n], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace') for n in names]
    failed = 0
    for n, j in zip(names, jobs):
        try:
            err = j.communicate(timeout=90)[1]
        except subprocess.TimeoutExpired:
            j.kill()
            err = 'took longer than 90 seconds'
        failed += j.returncode != 0
        print('ok  ' if j.returncode == 0 else 'FAIL', n)
        if j.returncode != 0:
            print('     ' + '\n     '.join(err.strip().splitlines()[-14:]))
    sys.exit(bool(failed))


if __name__ == '__main__':
    main()
