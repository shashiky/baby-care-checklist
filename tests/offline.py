"""Checks for saving, the data file and offline use, with real assertions.

    python tests/offline.py                 run everything, several at a time
    python tests/offline.py tabs offline    run only these

Needs: pip install playwright, then playwright install chromium firefox
Each check starts its own server on a free port, so nothing else has to be running.
"""
import datetime as dt
import functools
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from serve import Handler  # noqa: E402

DOB = str(dt.date.today() - dt.timedelta(40))
RECS = """() => new Promise(ok => { const r = indexedDB.open('bcc'); r.onsuccess = () => {
  const q = r.result.transaction('docs').objectStore('docs').getAll();
  q.onsuccess = () => { r.result.close(); ok(Object.fromEntries(q.result.map(x => [x.p, x]))) } } })"""
HAS_DIR = """() => new Promise(ok => { const r = indexedDB.open('bcc'); r.onsuccess = () => {
  const q = r.result.transaction('meta').objectStore('meta').get('dir');
  q.onsuccess = () => { r.result.close(); ok(!!q.result) } } })"""
# A stand-in for the folder picker, backed by a real folder in the browser's private file system.
PICKERS = """(() => { if (!window.FileSystemHandle) return;
  const dir = async () => (await navigator.storage.getDirectory()).getDirectoryHandle('Baby care', {create: true});
  FileSystemHandle.prototype.queryPermission = async () => localStorage.noperm ? 'prompt' : 'granted';
  FileSystemHandle.prototype.requestPermission = async () => { if (localStorage.deny) return 'denied'; localStorage.removeItem('noperm'); return 'granted' };
  window.showDirectoryPicker = dir;
  window.files = async (n = 0) => { try { return await all() } catch (e) { if (n > 20) throw e; await new Promise(r => setTimeout(r, 50)); return files(n + 1) } };
  const all = async () => { const o = {}; for await (const f of (await dir()).values()) o[f.name] = await (await f.getFile()).text(); return o };
  window.writeFile = async ([n, t]) => { const w = await (await (await dir()).getFileHandle(n, {create: true})).createWritable(); await w.write(t); await w.close() } })()"""


class Quiet(ThreadingHTTPServer):
    def handle_error(self, *args):
        pass


def serve(port=0, data=None):
    """data: a folder for child files. Without it the page has only the browser, as when hosted elsewhere."""
    s = Quiet(('127.0.0.1', port), functools.partial(Handler, directory=ROOT, data=data))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def stop(s):
    s.shutdown()
    s.server_close()


class Env:
    def __init__(self, p):
        self.p, self.server, self.errors = p, serve(), []
        self.url = f'http://localhost:{self.server.server_port}/'

    def watch(self, ctx):
        ctx.set_default_timeout(8000)
        ctx.on('page', lambda q: q.on('pageerror', lambda e: self.errors.append(str(e))))
        return ctx

    def open(self, ctx):
        q = ctx.new_page()
        self.visit(q)
        return q

    def visit(self, q, path=''):
        """Go to the app, and continue with the first child if it lists any."""
        q.goto(self.url + path)
        q.wait_for_selector('#kn, .go, #t-today:visible')
        if q.locator('.go').count():
            q.locator('.go').first.click()


def add_kid(q, name='Mia'):
    q.fill('#kn', name)
    q.fill('#kd', DOB)
    q.click('text=Save and start')
    q.wait_for_selector('#k-feed0')


def until(q, js, arg=None):
    """Poll an expression that may be async, which wait_for_function does not wait for."""
    for _ in range(160):
        if q.evaluate(js, arg):
            return
        time.sleep(.05)
    raise AssertionError('never true: ' + js)


def shows(q, id, text):
    until(q, '([i, t]) => document.getElementById(i)?.innerText.trim() === t', [id, text])


def stored(q, test):
    """Wait until the saved records satisfy test, and return them."""
    for _ in range(80):
        r = q.evaluate(RECS)
        if test(r):
            return r
        time.sleep(.05)
    raise AssertionError('not stored: ' + json.dumps(r)[:600])


def counts(r):
    return next((x['v'].get('counts', {}) for p, x in r.items() if '/log/d-' in p), {})


def rec_of(r, i):
    return next((x['v'].get('r', {}).get(i) for p, x in r.items() if p.endswith('/book/records')), None)


def backup(q):
    q.click('#yd')
    with q.expect_download() as d:
        q.locator('.sf').first.click()
    text = open(d.value.path(), encoding='utf-8').read()
    q.click('dialog >> text=Close')
    return text


def restore(q, text):
    q.click('#yd')
    q.set_input_files('#bf', {'name': 'b.json', 'mimeType': 'application/json', 'buffer': text.encode()})


def wait_offline_copy(q):
    until(q, "async () => !!navigator.serviceWorker.controller && !!(await caches.match(new URL('icon-512.png', location.href).href))")


# ---------- checks ----------
def restart(e):
    """Entries survive closing the browser."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        c = e.watch(e.p.chromium.launch_persistent_context(d))
        q = e.open(c)
        add_kid(q)
        q.click('#k-feed0')
        q.click('#add')
        q.fill('#tn', 'Oil massage <b>')
        q.click('#f-task .b >> nth=0')
        stored(q, lambda r: counts(r).get('feed0') == 1 and any('/tasks/c-' in p for p in r))
        c.close()
        c = e.watch(e.p.chromium.launch_persistent_context(d))
        q = e.open(c)
        shows(q, 'k-feed0', '1/8')
        assert q.locator('text=Oil massage <b>').count() == 1
        assert 'Saved on this computer' in q.inner_text('#say')
        c.close()


def offline(e):
    """Opens and saves with the server stopped, then picks up a server that is back."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        c = e.watch(e.p.chromium.launch_persistent_context(d))
        q = e.open(c)
        add_kid(q)
        wait_offline_copy(q)
        port = e.server.server_port
        stop(e.server)
        c.close()
        c = e.watch(e.p.chromium.launch_persistent_context(d))
        q = e.open(c)
        q.click('#k-feed0')
        stored(q, lambda r: counts(r).get('feed0') == 1)
        q.reload()
        shows(q, 'k-feed0', '1/8')
        e.visit(q, 'index.html#health')
        q.wait_for_selector('#t-health[aria-current=page]')
        e.server = serve(port)
        e.visit(q)
        shows(q, 'k-feed0', '1/8')
        c.close()


def foreign(e):
    """Another site on the same port does not replace the stored app."""
    c = e.watch(e.p.chromium.launch().new_context())
    q = e.open(c)
    add_kid(q)
    wait_offline_copy(q)
    port = e.server.server_port
    stop(e.server)
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, 'index.html'), 'w').write('<title>Other</title>')
        s = Quiet(('127.0.0.1', port), functools.partial(Handler, directory=d))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        q.goto(e.url)
        q.wait_for_timeout(300)
        stop(s)
    e.visit(q)
    q.wait_for_selector('#k-feed0')
    e.server = serve(port)


def migrate(e):
    """Old localStorage entries move over; the old copy stays until the child is deleted."""
    today = 'd-' + str(dt.date.today())
    old = [['kids/k1', {'name': 'Leo', 'dob': DOB, 'early': 0, 'feed': 'breast'}],
           ['kids/k1/log/' + today, {'counts': {'feed0': 5}}],
           ['kids/k1/tasks/c-a', {'title': 'Walk', 'freq': 'weekly', 'times': 1, 'cat': 'play', 'note': '', 'day': '5', 'from': 0, 'to': 60}],
           ['kids/k1/tasks/bath', {'off': True}],
           ['kids/k1/book/records', {'r': {'m-2-s0': {'s': 'done', 'd': DOB, 'n': 'yes'}, 'v-x': {'s': '', 'd': '', 'n': ''}}}]]
    c = e.watch(e.p.chromium.launch().new_context())
    c.add_init_script("if(location.protocol==='http:'&&!localStorage.seeded){localStorage.seeded=1;localStorage.setItem('bcc-docs',%s)}" % json.dumps(json.dumps(old)))
    q = e.open(c)
    shows(q, 'k-feed0', '5/8')
    r = stored(q, lambda r: len(r) == 5)
    assert {p: x['v'] for p, x in r.items()} == dict(old)
    assert json.loads(q.evaluate("localStorage.getItem('bcc-docs')")) == old
    q.click('#k-feed0')
    stored(q, lambda r: counts(r).get('feed0') == 6)
    q.reload()
    shows(q, 'k-feed0', '6/8')
    q.click('#ed')
    q.click('text=Delete child')
    q.click('text=Delete everything')
    q.wait_for_selector('#kn')
    assert q.evaluate("localStorage.getItem('bcc-docs')") == '[]'
    q.reload()
    q.wait_for_selector('#kn')
    assert 'Leo' not in json.dumps(q.evaluate(RECS))


def tabs(e):
    """Two open tabs keep each other's entries."""
    c = e.watch(e.p.chromium.launch().new_context())
    a = e.open(c)
    add_kid(a)
    b = e.open(c)
    b.wait_for_selector('#k-feed0')
    # Tap in both at once, before either can hear about the other.
    a.evaluate("document.getElementById('k-feed0').click()")
    b.evaluate("document.getElementById('k-crib').click()")
    r = stored(a, lambda r: len(counts(r)) == 2)
    assert counts(r) == {'feed0': 1, 'crib': 1}
    shows(b, 'k-feed0', '1/8')
    a.wait_for_selector('#k-crib.y')


def firefox(e):
    """A backup from Chromium opens in Firefox, which also keeps entries and works offline."""
    c = e.watch(e.p.chromium.launch().new_context(accept_downloads=True))
    q = e.open(c)
    add_kid(q, 'Zoë')
    q.click('#k-feed0')
    q.click('#t-milestones')
    q.click('#k-m-2-s0')
    stored(q, lambda r: rec_of(r, 'm-2-s0') and counts(r))
    text = backup(q)
    f = e.watch(e.p.firefox.launch().new_context())
    w = e.open(f)
    restore(w, text)
    shows(w, 'k-feed0', '1/8')
    assert 'can’t keep files' in (w.click('#yd') or w.inner_text('dialog'))
    w.click('dialog >> text=Close')
    assert 'Zoë' in w.inner_text('#title')
    assert {p: x['v'] for p, x in w.evaluate(RECS).items()} == {p: x['v'] for p, x in q.evaluate(RECS).items()}
    wait_offline_copy(w)
    stop(e.server)
    w.reload()
    shows(w, 'k-feed0', '1/8')
    w.click('#k-feed0')
    stored(w, lambda r: counts(r)['feed0'] == 2)


def merging(e):
    """Old backups fill gaps but never undo newer changes or bring back deleted things."""
    c = e.watch(e.p.chromium.launch().new_context(accept_downloads=True))
    q = e.open(c)
    add_kid(q)
    q.click('#k-feed0')
    q.click('#k-crib')
    q.click('#add')
    q.fill('#tn', 'Old task')
    q.click('#f-task .b >> nth=0')
    r = stored(q, lambda r: counts(r).get('crib') and any('/tasks/c-' in p for p in r))
    task = next(p for p in r if '/tasks/c-' in p).split('/')[-1]
    early = backup(q)
    q.click('#k-feed0')
    q.click('#x-' + task)
    q.click('dialog >> text=Delete')
    stored(q, lambda r: counts(r)['feed0'] == 2 and not next(x for p, x in r.items() if task in p)['t'])
    # The same backup, edited elsewhere: one newer entry that must come in.
    other = json.loads(early)
    log = next(p for p in other['docs'] if '/log/d-' in p)
    other['docs'][log]['v']['counts']['talk'] = 1
    other['docs'][log]['t']['counts/talk'] = other['docs'][log]['t']['counts/feed0'] + 1
    restore(q, json.dumps(other))
    q.wait_for_selector('text=File opened')
    r = stored(q, lambda r: 'talk' in counts(r))
    assert counts(r) == {'feed0': 2, 'crib': 1, 'talk': 1}
    assert q.locator('main >> text=Old task').count() == 0
    # Undo after a delete restores the task for good.
    q.click('#add')
    q.fill('#tn', 'Keep me')
    q.click('#f-task .b >> nth=0')
    q.click('text=Keep me')
    q.click('dialog >> text=Delete')
    q.click('#undo')
    q.wait_for_timeout(200)
    q.reload()
    q.wait_for_selector('text=Keep me')
    # A deleted child stays deleted, with everything under it.
    late = backup(q)
    q.click('#ed')
    q.click('text=Delete child')
    q.click('text=Delete everything')
    q.wait_for_selector('#kn')
    q.wait_for_timeout(200)
    restore(q, late)
    q.wait_for_selector('text=File opened')
    r = q.evaluate(RECS)
    assert len(r) == 1 and not list(r.values())[0]['t'], r
    assert q.locator('#kn').count() == 1


def badfiles(e):
    """Damaged or foreign files are refused and change nothing."""
    c = e.watch(e.p.chromium.launch().new_context(accept_downloads=True))
    q = e.open(c)
    add_kid(q)
    q.click('#k-feed0')
    before = stored(q, lambda r: counts(r))
    good = json.loads(backup(q))
    kid = next(p for p in good['docs'] if p.count('/') == 1)
    log = next(p for p in good['docs'] if '/log/' in p)

    def broken(f):
        d = json.loads(json.dumps(good))
        f(d)
        return json.dumps(d)
    cases = ['', '{', '[]', '{"docs":{}}', json.dumps(good)[:-40],
             broken(lambda d: d.update(version=2)),
             broken(lambda d: d['docs'].update({'kids/k/evil/x': d['docs'][kid]})),
             broken(lambda d: d['docs'][kid]['v'].update(name=5)),
             broken(lambda d: d['docs'][kid]['v'].update(dob='soon')),
             broken(lambda d: d['docs'][log]['v']['counts'].update(feed0='<img>')),
             broken(lambda d: d['docs'][log]['t'].clear()),
             broken(lambda d: d['docs'][log]['v']['counts'].update({'"><img src=x>': 1}))]
    for text in cases:
        restore(q, text)
        q.wait_for_selector('#toast >> text=Nothing was changed')
        q.click('dialog >> text=Close')
        q.evaluate("document.getElementById('toast').hidden = true")
        assert q.evaluate(RECS) == before, text[:80]


def folder(e):
    """Each child gets a file that follows changes both ways, and problems never cost entries."""
    c = e.watch(e.p.chromium.launch().new_context())
    c.add_init_script(PICKERS)
    q = e.open(c)

    def files(test):
        for _ in range(100):
            f = q.evaluate('files()')
            if test(f):
                return f
            time.sleep(.05)
        raise AssertionError('files: ' + json.dumps(f)[:900])

    def one(f, name):
        return next((json.loads(t) for n, t in f.items() if n.startswith(f'baby-care-{name}-') and t), None)
    add_kid(q)
    q.click('#rc')
    files(lambda f: len(f) == 1 and one(f, 'Mia'))
    assert 'Baby care' in q.inner_text('#say')
    # A second child gets a second file by itself, and each file holds only its own child.
    q.click('#ac')
    q.fill('#kn', 'Ben: 2/3?')
    q.fill('#kd', DOB)
    q.click('dialog >> text=Save')
    q.click('#k-feed0')
    f = files(lambda f: len(f) == 2 and 'feed0' in json.dumps(one(f, 'Ben-2-3')))
    mia, ben = one(f, 'Mia'), one(f, 'Ben-2-3')
    assert not {p.split('/')[1] for p in mia['docs']} & {p.split('/')[1] for p in ben['docs']}
    # A file that is briefly unreadable, because another browser is replacing it, is not a problem.
    q.evaluate("""() => { const g = FileSystemFileHandle.prototype.getFile; let n = 2;
      FileSystemFileHandle.prototype.getFile = function () { return n-- > 0 ? Promise.reject(new DOMException('', 'NotReadableError')) : g.call(this) } }""")
    q.evaluate("dispatchEvent(new Event('focus'))")
    q.wait_for_timeout(700)
    assert 'could not' not in q.inner_text('#say')
    # Another browser adds to Ben's file. It shows up on focus, and the next save keeps it.
    name = next(n for n in f if 'Ben' in n)
    log = next(p for p in ben['docs'] if '/log/' in p)
    ben['docs'][log]['v']['counts']['crib'] = 1
    ben['docs'][log]['t']['counts/crib'] = 5
    q.evaluate('a => writeFile(a)', [name, json.dumps(ben)])
    q.evaluate("dispatchEvent(new Event('focus'))")
    q.wait_for_selector('#k-crib.y')
    q.click('#k-feed0')
    files(lambda f: one(f, 'Ben')['docs'][log]['v']['counts'] == {'feed0': 2, 'crib': 1})
    # Renaming renames the file. A change of case only must not lose it.
    for new in ('Benji', 'benji'):
        q.click('#ed')
        q.fill('#kn', new)
        q.click('dialog >> text=Save')
        f = files(lambda f: len(f) == 2 and any(d and any(x['v'].get('name') == new for x in d['docs'].values()) for d in (json.loads(t) for t in f.values() if t)))
    assert one(f, 'Benji')
    # Other files in the folder are not touched.
    q.evaluate('a => writeFile(a)', ['notes.json', 'mine'])
    # Permission lost, as after a restart. Continue asks for it again.
    q.evaluate('localStorage.noperm = 1; localStorage.deny = 1')
    q.goto(e.url)
    q.click('.go >> nth=0')
    q.wait_for_selector('text=Reconnect folder')
    q.click('#k-feed0')
    stored(q, lambda r: 3 in [x['v'].get('counts', {}).get('feed0') for x in r.values()])
    q.evaluate("localStorage.removeItem('deny')")
    q.goto(e.url)
    q.click('.go >> nth=0')
    files(lambda f: one(f, 'Benji')['docs'][log]['v']['counts']['feed0'] == 3)
    assert q.locator('text=Reconnect folder').count() == 0
    # A damaged file is left exactly as it is, and the other child is still saved.
    bad = next(n for n in q.evaluate('files()') if 'Mia' in n)
    q.evaluate('a => writeFile(a)', [bad, 'damaged'])
    q.click('#k-feed0')
    files(lambda f: f[bad] == 'damaged' and one({n: t for n, t in f.items() if n != bad}, 'Benji')['docs'][log]['v']['counts']['feed0'] == 4)
    q.wait_for_selector('text=could not be read')
    q.evaluate('a => writeFile(a)', [bad, json.dumps(mia)])
    # Deleting a child leaves only an empty marker, so other browsers delete it too.
    q.click('#ed')
    q.click('text=Delete child')
    q.click('text=Delete everything')
    f = files(lambda f: any('deleted' in n for n in f) and not any('enji' in n for n in f))
    assert 'enji' not in json.dumps(f) and f['notes.json'] == 'mine' and len(f) == 3
    assert one(f, 'Mia')


def second(e):
    """An empty browser gets every child back from the folder, including the old all-in-one file."""
    b = e.p.chromium.launch()
    c = e.watch(b.new_context())
    c.add_init_script(PICKERS)
    q = e.open(c)
    add_kid(q)
    q.click('#k-feed0')
    q.click('#rc')
    until(q, "async () => JSON.stringify(await files()).includes('feed0')")
    have = q.evaluate('files()')
    c = e.watch(b.new_context())
    c.add_init_script(PICKERS)
    q = e.open(c)
    for n, t in have.items():
        q.evaluate('a => writeFile(a)', [n, t])
    old = {'kids/kold': {'v': {'name': 'Leo', 'dob': DOB, 'early': 0, 'feed': 'breast'}, 't': {'name': 5, 'dob': 5, 'early': 5, 'feed': 5}, 'x': 0}}
    old = json.dumps({'app': 'baby-care-checklist', 'version': 1, 'docs': old})
    q.evaluate('a => writeFile(a)', ['baby-care-data.json', old])
    q.click('#yd')
    q.click('dialog >> button:has-text("Choose a folder")')
    q.wait_for_selector('text=Who are you caring for now?', state='attached')
    if q.locator('dialog').is_visible():
        q.click('dialog >> text=Close')
    assert q.locator('.go').count() == 2
    q.click('[aria-label="Continue with Mia"]')
    shows(q, 'k-feed0', '1/8')
    now = q.evaluate('files()')
    assert all(now[n] == t for n, t in have.items())  # nothing new, so not rewritten
    assert now['baby-care-data.json'] == old and any(n.startswith('baby-care-Leo-') for n in now)


def appfolder(e):
    """Children in the app's own folder are listed at once, in any browser, and kept up to date there."""
    with tempfile.TemporaryDirectory() as d:
        port = e.server.server_port

        def up(data=d):
            stop(e.server)
            e.server = serve(port, data)

        def files(test):
            for _ in range(120):
                f = {}
                try:
                    for n in os.listdir(d):
                        if n.endswith('.json'):
                            f[n] = json.loads(open(os.path.join(d, n), encoding='utf-8').read())
                except (PermissionError, FileNotFoundError):  # being swapped right now
                    time.sleep(.02)
                    continue
                if test(f):
                    return f
                time.sleep(.05)
            raise AssertionError('files: ' + json.dumps(f)[:900])

        def total(f, name, task):
            return sum(x['v'].get('counts', {}).get(task, 0) for n, j in f.items() if name in n for x in j['docs'].values())
        up()
        q = e.open(e.watch(e.p.chromium.launch().new_context()))
        assert 'No child files were found' in q.inner_text('main')
        add_kid(q)
        q.click('#k-feed0')
        q.click('#ac')
        q.fill('#kn', 'Ben')
        q.fill('#kd', DOB)
        q.click('dialog >> text=Save')
        files(lambda f: len(f) == 2 and total(f, 'Mia', 'feed0') == 1)
        assert q.locator('text=Keep a file for each child').count() == 0
        # Firefox has never seen the app, and lists both children on the home page.
        w = e.watch(e.p.firefox.launch().new_context()).new_page()
        w.goto(e.url)
        w.wait_for_selector('.go')
        assert sorted(w.locator('.kids b').all_inner_texts()) == ['Ben', 'Mia']
        w.click('text=5 weeks old >> nth=0')  # anywhere on the card
        w.wait_for_selector('#nav:visible')
        w.select_option('#pick', label='Mia')
        shows(w, 'k-feed0', '1/8')
        # Both browsers save at the same moment. Nothing is lost.
        q.select_option('#pick', label='Mia')
        for i in ('k-crib', 'k-talk', 'k-vitd'):
            q.evaluate('i => document.getElementById(i).click()', i)
            w.evaluate("document.getElementById('k-feed0').click()")
        files(lambda f: total(f, 'Mia', 'feed0') == 4 and all(total(f, 'Mia', t) for t in ('crib', 'talk', 'vitd')))
        # Server stopped: entries wait in the browser, then go into the file.
        wait_offline_copy(q)
        stop(e.server)
        q.click('#k-feed0')
        until(q, "() => document.getElementById('say').innerText.includes('server runs again')")
        q.reload()
        q.wait_for_selector('#k-feed0')
        have = files(lambda f: True)
        e.server = serve(port, d)
        q.evaluate("dispatchEvent(new Event('focus'))")
        files(lambda f: f != have and total(f, 'Mia', 'crib') == 1)
        # A damaged file is reported and left alone.
        bad = next(n for n in os.listdir(d) if 'Ben' in n)
        open(os.path.join(d, bad), 'w').write('oops')
        q.evaluate("dispatchEvent(new Event('focus'))")
        q.wait_for_selector('text=could not be read')
        assert open(os.path.join(d, bad)).read() == 'oops'


def folderless(e):
    """Files kept somewhere else: the home page lets the user choose that folder, in Firefox too."""
    kid = {'kids/kold': {'v': {'name': 'Leo', 'dob': DOB, 'early': 0, 'feed': 'breast'}, 't': {'name': 5, 'dob': 5, 'early': 5, 'feed': 5}, 'x': 0}}
    text = json.dumps({'app': 'baby-care-checklist', 'version': 1, 'docs': kid})
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as other:
        open(os.path.join(other, 'baby-care-Leo-kold.json'), 'w').write(text)
        open(os.path.join(other, 'letter.json'), 'w').write('{}')
        port = e.server.server_port
        stop(e.server)
        e.server = serve(port, d)
        w = e.open(e.watch(e.p.firefox.launch().new_context()))
        with w.expect_file_chooser() as fc:
            w.click('#fo')
        fc.value.set_files(other)
        w.wait_for_function("() => document.getElementById('title').innerText.includes('Leo')")
        for _ in range(60):
            if os.listdir(d) == ['baby-care-Leo-kold.json']:
                break
            time.sleep(.05)
        assert os.listdir(d) == ['baby-care-Leo-kold.json'], os.listdir(d)
        # Chrome: a picked folder is used for saving, and children in the app's folder are listed as well.
        c = e.watch(e.p.chromium.launch().new_context())
        c.add_init_script(PICKERS)
        q = c.new_page()
        q.goto(e.url)
        q.wait_for_selector('.go')
        assert q.locator('.kids b').all_inner_texts() == ['Leo']
        q.click('#fo')
        until(q, "async () => Object.keys(await files()).join() === 'baby-care-Leo-kold.json'")
        assert q.evaluate(HAS_DIR)
        # The picked folder turns out to be the app's own: use it directly, without asking for permission again.
        same = os.path.join(other, 'Baby care')
        os.mkdir(same)
        open(os.path.join(same, 'baby-care-Leo-kold.json'), 'w', encoding='utf-8').write(q.evaluate('files()')['baby-care-Leo-kold.json'])
        stop(e.server)
        e.server = serve(port, same)
        q.goto(e.url)
        q.wait_for_selector('.go')
        until(q, 'async () => !(await (%s)())' % HAS_DIR)
        q.click('.go')
        q.click('#k-crib')
        for _ in range(80):
            try:
                if 'crib' in open(os.path.join(same, 'baby-care-Leo-kold.json'), encoding='utf-8').read():
                    return
            except (PermissionError, FileNotFoundError):  # being swapped right now
                pass
            time.sleep(.05)
        raise AssertionError('not saved in the app folder')


def guard(e):
    """The file access refuses other websites, other paths and stale writes."""
    import http.client
    with tempfile.TemporaryDirectory() as d:
        port = e.server.server_port
        stop(e.server)
        e.server = serve(port, d)
        ok = json.dumps({'app': 'baby-care-checklist', 'docs': {}})

        def ask(method, path, body=None, **h):
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            head = {'Host': f'localhost:{port}', 'X-Baby-Care': '1', 'If-Match': 'none', **{k.replace('_', '-'): v for k, v in h.items()}}
            c.request(method, path, body, {k: v for k, v in head.items() if v is not None})
            r = c.getresponse()
            return r.status, r.read()
        f = '/api/files/baby-care-Mia-k1.json'
        assert ask('PUT', f, ok)[0] == 200
        assert ask('PUT', f, ok)[0] == 409  # exists now, and this page has not read it
        for bad in ({'Host': 'evil.example'}, {'Host': f'evil.example:{port}'}, {'X_Baby_Care': None}, {'Origin': 'https://evil.example'}, {'Origin': 'null'}):
            assert ask('GET', '/api/files', **bad)[0] == 403, bad
            assert ask('PUT', f, ok, **bad)[0] == 403, bad
            assert ask('DELETE', f, **bad)[0] == 403, bad
        assert ask('GET', '/', Host='evil.example')[0] == 403
        for p in ('../x.json', '..%2Fbaby-care-x.json', 'baby-care-..%5Cx.json', 'index.html', 'baby-care-a.json%00', 'baby-care-a.json:x', ''):
            assert ask('PUT', '/api/files/' + p, ok)[0] == 400, p
        assert ask('PUT', '/api/files/baby-care-b.json', 'not json')[0] == 400
        for p in ('/baby-care-Mia-k1.json', '/serve.py', '/CLAUDE.md', '/tests/', '/../serve.py', '/%69ndex.html/../serve.py'):
            assert ask('GET', p)[0] == 404, p
        assert ask('OPTIONS', f)[0] == 501  # so no other site gets permission to send our header
        assert os.listdir(d) == ['baby-care-Mia-k1.json']


def welcome(e):
    """Opening the site after a restart lists the children and continues with the one picked."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        c = e.watch(e.p.chromium.launch_persistent_context(d))
        q = e.open(c)
        add_kid(q)
        q.click('#k-feed0')
        q.click('#ac')
        q.fill('#kn', 'Ben <i>')
        q.fill('#kd', DOB)
        q.click('dialog >> text=Save')
        q.click('#k-crib')
        stored(q, lambda r: 'crib' in json.dumps(r) and 'feed0' in json.dumps(r))
        q.reload()
        q.wait_for_selector('#k-crib.y')  # a reload carries on without asking
        c.close()
        c = e.watch(e.p.chromium.launch_persistent_context(d))
        q = c.new_page()
        q.goto(e.url)
        q.wait_for_selector('.go')
        assert q.locator('.kids b').all_inner_texts() == ['Ben <i>', 'Mia']  # last used first
        assert '1 of 14 daily tasks done today' in q.locator('.kids li').first.inner_text()
        assert not q.locator('#nav').is_visible()
        q.click('[aria-label="Continue with Mia"]')
        shows(q, 'k-feed0', '1/8')
        q.goto(e.url)
        q.click('#ac')
        q.fill('#kn', 'Ada')
        q.fill('#kd', DOB)
        q.click('dialog >> text=Save')
        q.wait_for_selector('#k-feed0')
        assert 'Ada' in q.inner_text('#title')
        c.close()


def example(e):
    """The example baby is never saved, and the calendar button works."""
    c = e.watch(e.p.chromium.launch().new_context(accept_downloads=True))
    q = e.open(c)
    q.click('#ex')
    q.click('#k-feed3')
    assert q.locator('#yd').count() == 0
    q.wait_for_timeout(200)
    assert q.evaluate(RECS) == {}
    q.click('#leave')
    add_kid(q)
    q.click('#t-health')
    with q.expect_download() as d:
        q.click('#ics')
    assert d.value.suggested_filename == 'baby-health-dates.ics'
    assert 'BEGIN:VEVENT' in open(d.value.path(), encoding='utf-8').read()


def autosave(e):
    """Every click saves by itself and says so. Forms save on Save or a click outside, not on Cancel."""
    c = e.watch(e.p.chromium.launch().new_context())
    q = e.open(c)
    add_kid(q)
    ok = "() => document.getElementById('sv').className === 'ok'"
    until(q, ok)
    q.click('#k-crib')
    until(q, ok)
    q.reload()
    q.wait_for_selector('#k-crib.y')
    q.click('#ac')
    q.fill('#kn', 'Ben')
    q.fill('#kd', DOB)
    q.click('dialog >> text=Save')
    r = stored(q, lambda r: 'Ben' in json.dumps(r))
    assert sum(p.count('/') == 1 for p in r) == 2
    q.click('#ed')
    q.fill('#kn', 'Benji')
    q.mouse.click(4, 4)
    q.wait_for_selector('dialog', state='hidden')
    stored(q, lambda r: 'Benji' in json.dumps(r))
    q.click('#ed')
    q.fill('#kn', 'Wrong')
    q.click('dialog >> text=Cancel')
    q.click('#ed')
    q.fill('#kn', '')
    q.mouse.click(4, 4)
    assert q.locator('dialog').is_visible()  # incomplete, so it stays open
    q.click('dialog >> text=Cancel')
    q.wait_for_timeout(200)
    assert 'Wrong' not in json.dumps(q.evaluate(RECS))
    # A write that fails must never look saved.
    q.evaluate("() => { IDBObjectStore.prototype.put = () => { throw new Error('full') } }")
    q.click('#k-feed0')
    until(q, "() => document.getElementById('sv').className === 'bad'")
    assert e.errors == ['full'], e.errors  # only the failure made above
    e.errors.clear()


def folding(e):
    """Sections fold on every tab, stay as left, and keep showing their progress."""
    c = e.watch(e.p.chromium.launch().new_context(viewport={'width': 390, 'height': 844}))
    q = e.open(c)
    add_kid(q)

    def is_open(k):
        return q.locator(f'details[data-k="{k}"]').evaluate('d => d.open')
    tabs = {'today': ['today-feed', 'today-care', 'today-sleep', 'today-week', 'today-month', 'today-next'],
            'milestones': ['miles-s', 'miles-l', 'miles-c', 'miles-m', 'miles-firsts'],
            'health': ['seas', 'v2'], 'tasks': ['tasks-daily', 'tasks-weekly', 'tasks-monthly']}
    was = {}
    for t, keys in tabs.items():
        q.click('#t-' + t)
        for k in keys:
            was[k] = is_open(k)
            assert was[k] or t == 'health', k
            q.click(f'#sm-{k}')
            assert is_open(k) != was[k], k
        assert q.evaluate('document.documentElement.scrollWidth') <= 390
    q.reload()
    q.wait_for_selector('#nav:visible')
    for t, keys in tabs.items():
        q.click('#t-' + t)
        assert all(is_open(k) != was[k] for k in keys), t
    # A search always shows what it finds, even in a closed section.
    q.fill('#q', 'bath')
    assert q.locator('#tl .row:visible').count() > 0
    q.fill('#q', '')
    # Ticking elsewhere redraws the page without opening anything. A closed section shows its progress.
    q.click('#t-today')
    n = q.locator('#sm-today-care .soft').inner_text()
    q.focus('#sm-today-care')
    q.keyboard.press('Enter')
    assert is_open('today-care')
    q.locator('details[data-k="today-care"] .chk').first.click()
    q.wait_for_timeout(200)
    q.click('#sm-today-care')
    assert not is_open('today-care') and not is_open('today-feed')
    assert n.startswith('0 of') and q.locator('#sm-today-care .soft').inner_text() != ''


def counting(e):
    """Tasks done several times can be taken back by one or reset. Tasks done once untick with a tap."""
    c = e.watch(e.p.chromium.launch().new_context(viewport={'width': 320, 'height': 844}))
    q = e.open(c)
    add_kid(q)
    assert q.locator('#l-feed0, #z-feed0').count() == 0  # nothing to take back yet
    for _ in range(3):
        q.click('#k-feed0')
    shows(q, 'k-feed0', '3/8')
    q.click('#l-feed0')
    shows(q, 'k-feed0', '2/8')
    q.click('#z-feed0')
    shows(q, 'k-feed0', '0/8')
    assert q.locator('#z-feed0').count() == 0
    q.click('#dm')  # Undo belongs to the day it was reset on, not the one now open
    q.click('#undo')
    shows(q, 'k-feed0', '0/8')
    q.click('#d0')
    shows(q, 'k-feed0', '2/8')
    q.click('#z-feed0')
    stored(q, lambda r: counts(r).get('feed0') == 0)
    q.reload()
    shows(q, 'k-feed0', '0/8')
    q.click('#k-bath')  # weekly tasks too
    q.click('#z-bath')
    shows(q, 'k-bath', '0/3')
    q.click('#k-crib')
    q.click('#k-crib')
    assert q.get_attribute('#k-crib', 'aria-pressed') == 'false'
    assert q.evaluate('document.documentElement.scrollWidth') <= 320


def details(e):
    """Explanations show only after a tap on the info button, on every tab. Dates stay visible."""
    c = e.watch(e.p.chromium.launch().new_context(viewport={'width': 320, 'height': 844}))
    q = e.open(c)
    add_kid(q)
    text = 'Tap once for each feed'
    for t, i in (('today', 'feed0'), ('tasks', 'feed0'), ('health', 'v-rsv')):
        q.click('#t-' + t)
        if t == 'health' and not q.locator('#i-v-rsv').is_visible():
            q.click('#sm-seas')
        assert q.locator('.info').count() == (1 if t == 'tasks' else 0), t  # still open from Today
        if t == 'tasks':
            q.click('#i-feed0')
            assert q.locator('.info').count() == 0
        q.click('#i-' + i)
        assert q.locator('.info').count() == 1 and q.get_attribute('#i-' + i, 'aria-expanded') == 'true'
        assert t == 'health' or text in q.inner_text('.info')
        assert q.evaluate('document.documentElement.scrollWidth') <= 320
    assert 'by' in q.inner_text('#x-v-rsv') or 'From' in q.inner_text('#x-v-rsv')
    q.click('#t-today')
    q.click('#i-feed0')
    assert text not in q.inner_text('main')
    q.click('#k-feed0')
    shows(q, 'k-feed0', '1/8')
    tall = q.evaluate("() => document.getElementById('k-feed0').closest('li').offsetHeight")
    assert tall <= 90, tall  # stays compact with the count buttons showing


def dots(e):
    """A red dot marks tabs with something overdue, and goes away once it is dealt with."""
    c = e.watch(e.p.chromium.launch().new_context(viewport={'width': 320, 'height': 844}))
    q = e.open(c)

    def dotted():
        return q.locator('#tabs button:has(i)').all_inner_texts()
    q.fill('#kn', 'New')
    q.fill('#kd', str(dt.date.today()))
    q.click('text=Save and start')
    q.wait_for_selector('#k-feed0')
    assert dotted() == []  # born today, nothing is late
    q.click('#ac')
    q.fill('#kn', 'Mia')
    q.fill('#kd', DOB)
    q.click('dialog >> text=Save')
    until(q, "() => document.querySelectorAll('#tabs i').length === 2")
    assert dotted() == ['Today', 'Health']
    assert 'overdue' in q.get_attribute('#t-health', 'aria-label')
    q.click('#dm')
    assert dotted() == ['Today', 'Health']  # looking at another day changes nothing
    q.click('#d0')
    q.click('#t-health')
    q.click('#bulk')
    assert dotted() == ['Today']
    q.click('#t-today')
    late = q.locator('li:has(small:text("Was due")) .chk:not(.y)')
    assert late.count() == int(q.get_attribute('#t-today', 'title').split()[0])
    while late.count():
        late.first.click()
    assert dotted() == []
    q.click('#undo')
    assert dotted() == ['Today']
    q.reload()
    q.wait_for_selector('#tabs i')
    assert q.evaluate('document.documentElement.scrollWidth') <= 320


def basic(e):
    """Without IndexedDB it falls back to localStorage."""
    c = e.watch(e.p.chromium.launch().new_context())
    c.add_init_script("Object.defineProperty(window, 'indexedDB', {value: undefined})")
    q = e.open(c)
    add_kid(q)
    q.click('#k-feed0')
    q.reload()
    shows(q, 'k-feed0', '1/8')
    assert 'this browser only' in q.inner_text('#say')


def install(e):
    """Chrome sees a valid installable app."""
    c = e.watch(e.p.chromium.launch().new_context())
    q = e.open(c)
    wait_offline_copy(q)
    s = c.new_cdp_session(q)
    m = s.send('Page.getAppManifest')
    assert m['url'].endswith('manifest.webmanifest') and not m['errors'], m
    bad = [x for x in s.send('Page.getInstallabilityErrors')['installabilityErrors'] if x['errorId'] != 'in-incognito']
    assert not bad, bad


CHECKS = [restart, offline, foreign, migrate, tabs, firefox, merging, badfiles, folder, second, appfolder, folderless, guard, welcome, example, autosave, folding, counting, details, dots, basic, install]


def run_one(name):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        e = Env(p)
        next(c for c in CHECKS if c.__name__ == name)(e)
        assert not e.errors, e.errors


def main():
    if sys.argv[1:2] == ['--one']:
        return run_one(sys.argv[2])
    names = sys.argv[1:] or [c.__name__ for c in CHECKS]
    unknown = set(names) - {c.__name__ for c in CHECKS}
    if unknown:
        sys.exit(f'No such check: {", ".join(sorted(unknown))}')

    def go(n):
        t = time.time()
        try:
            r = subprocess.run([sys.executable, __file__, '--one', n], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
            return n, r.returncode, r.stderr, time.time() - t
        except subprocess.TimeoutExpired:
            return n, 1, 'took longer than 90 seconds', time.time() - t
    failed = 0
    with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as ex:
        for n, code, err, secs in ex.map(go, names):
            failed += code != 0
            print(f'{"FAIL" if code else "ok  "} {n} ({secs:.1f}s)', flush=True)
            if code:
                print('     ' + '\n     '.join(err.strip().splitlines()[-14:]))
    print(f'{len(names) - failed} of {len(names)} passed')
    sys.exit(bool(failed))


if __name__ == '__main__':
    main()
