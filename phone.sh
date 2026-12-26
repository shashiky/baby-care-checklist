#!/bin/sh
# Downloads the app from GitHub, serves it on this phone only, and opens it.
#   Android: run in Termux.   iPhone: run in iSH.   Also works on macOS and Linux.
# Run it again to update and start. Child files in the app's folder are never changed by an update.
set -eu

SOURCE="${BABY_CARE_SOURCE:-https://codeload.github.com/shashiky/baby-care-checklist/tar.gz/refs/heads/main}"
APP="${BABY_CARE_HOME:-$HOME/baby-care}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Installing Python. This can take a few minutes the first time..."
  if [ -n "${TERMUX_VERSION:-}" ]; then pkg install -y python </dev/null
  elif command -v apk >/dev/null 2>&1; then apk add python3 </dev/null
  else echo "Please install Python 3 first."; exit 1; fi
fi

mkdir -p "$APP"
echo "Getting the app..."
if ! python3 - "$SOURCE" "$APP" <<'PY'
import io, os, sys, tarfile, urllib.request
source, app = sys.argv[1:]
files = ['index.html', 'sw.js', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'serve.py', 'phone.sh']
try:
    with urllib.request.urlopen(source, timeout=30) as r:
        data = r.read(20_000_000)
    got = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as t:
        for m in t:
            name = m.name.partition('/')[2]  # GitHub puts everything in one top folder
            if m.isfile() and name in files:
                got[name] = t.extractfile(m).read()
    missing = [f for f in files if not got.get(f)]
    if missing:
        raise ValueError('missing ' + ', '.join(missing))
except Exception as e:  # nothing has been written yet, so an installed copy still works
    sys.exit(f'Download failed: {e}')
for name in files:
    part = os.path.join(app, name + '.new')
    with open(part, 'wb') as f:
        f.write(got[name])
    os.replace(part, os.path.join(app, name))
PY
then
  if [ ! -f "$APP/serve.py" ]; then echo "Check the internet connection and try again."; exit 1; fi
  echo "Starting the copy already on this phone."
fi

# Android may otherwise pause the server when the browser is in front.
if command -v termux-wake-lock >/dev/null 2>&1; then termux-wake-lock || true; fi

echo
echo "If the page does not open by itself, open http://localhost:8123 in the browser."
echo "Next time, run:  sh $APP/phone.sh"
echo
cd "$APP"
exec python3 serve.py
