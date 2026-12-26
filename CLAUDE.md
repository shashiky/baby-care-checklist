# Baby care checklist

Checklist app for a child from birth to 5 years: daily, weekly, monthly and one-time tasks, CDC milestones, US vaccines and checkups. No build step: the app is `index.html`, with `sw.js`, `manifest.webmanifest` and icons for offline use.

## Run
    python3 serve.py        (or start.cmd on Windows)
Open http://localhost:8123. Keep that exact address: saved entries are tied to it. "See an example first" loads a sample baby that is never saved.

Storage and offline tests, with assertions (own servers, run in parallel): `python3 tests/offline.py [names]`.

Phones: `python3 tests/mobile.py` (imitated iPhone and Android). On a real phone: `python3 serve.py --phone`, which uses `phone-test/` and an access key, never the real child files.

`phone.sh` installs and runs the app inside Termux or iSH. New files the app needs must be added to its `files` list. Test: `python3 tests/phone_script.py`.

Smoke test (needs Python Playwright and Chromium, with the server running): `python3 tests/smoke.py`. It prints results and page errors (`ERR`) to read through; it has no assertions yet.

## User's requirements
- Add daily, weekly and monthly tasks, newborn to 5 years, with most items pre-filled.
- Cover monthly milestones, vaccinations, bathing, massage and similar care.
- Work every day without sign-in or internet, with data kept on the user's own computer.
- The home page lists the children from files in the app's own folder; tapping one continues. If there are none, let the user choose a folder. Keep one file per child.
- Use American health and CDC guidance only. AAP fills gaps where the CDC has nothing.

## Code map (all in index.html)
- Content: `TASKS` (recurring), `ONCE` (one-time), `MS` (milestones), `FOCUS`, `FIRSTS`, `VAX`, `VISITS`. Ages are in months. Flu seasons and RSV dates are computed in `health()`.
- Local storage: `sendLocal`, `mergeDocs`, `parseData`, `fileRun`, `openLocal`. New saved fields must be added to `FIELDS`, or files with them are refused.
- Store: `docs` maps path to document. `put`, `patch`, `del` update it and save.
  - `kids/{id}`: name, dob, early (weeks), feed
  - `kids/{id}/tasks/{taskId}`: custom tasks (`c-` ids) or changes to built-in ones
  - `kids/{id}/log/{d-|w-|m-date}`: counts per task for that day, week or month
  - `kids/{id}/book/records`: vaccines `v-`, checkups `c-`, milestones `m-`, one-time jobs `t-`, firsts `f-`/`fx`
- Views: `V.*`; `draw()` renders. Actions: `A.*`, wired by `data-a`.
- Keep existing ids: saved entries point to them.

## Storage
- As a Claude artifact it uses `claude.use("db")`, synced across devices, and `claude.use("downloads")` for the calendar file.
- Anywhere else it uses IndexedDB (`bcc`), with change times per entry so copies merge safely. Optional folder with one file per child (Chrome, Edge: `useFolder`, `fileRun`) and files saved or opened by hand (all browsers). Falls back to localStorage if IndexedDB is unavailable.
- Child files: `serve.py` reads and writes them in the app's folder (`/api/files`), used through `root` in index.html. A picked folder replaces it for saving. Keep the Host, Origin and header checks: they stop other websites reaching the files.
- The service worker is registered only outside Claude.

## If it becomes a standalone product
Not built: own backend, accounts, push reminders, growth charts. Replace `send()`, `sync()` and the `use()` calls to connect a different backend.

## Guidance notes (checked Dec 25, 2026)
- Vaccines: schedule on cdc.gov dated July 2, 2025. The January 2026 revision is stayed by a federal court. Recheck before changing `VAX`.
- COVID-19 at 6-23 months: CDC says shared decision, AAP recommends it.
- Task targets and household items are editable starting points, not all official guidance.
