# Baby care checklist

A checklist app for parents of children from birth to 5 years. Enter a birth date and it fills in:

- daily, weekly, monthly and one-time care tasks
- CDC milestones
- US vaccines and doctor checkups, with dates

Parents tick things off, change or add tasks, and copy a summary for the doctor. It is a planner, not medical advice.

## Use it

**https://shashiky.github.io/baby-care-checklist/** works on phones and computers, with nothing to install. Entries stay in your own browser. On an iPhone, open it in Safari and use Share, **Add to Home Screen** before adding a child. On Android, use Chrome's **Install app**.

This site is published from the `main` branch, so every push updates it.

## Run it

You need Python 3 and a current browser. There is nothing to build.

On Windows, double-click `start.cmd`. Elsewhere, run `python3 serve.py`. Both open http://localhost:8123. Keep the window open while you use the app, so it can save the child files.

After a browser has opened the app once, it works there with no internet and with the server stopped. Bookmark the address, or use the browser's install option in Chrome or Edge. Always use this exact address: browsers tie saved entries to it, so another port, or `127.0.0.1`, looks like an empty app.

To try it out, choose **See an example first** for a sample baby that is never saved.

## Your entries

There is no account, and entries are not sent anywhere. **Your data** in the header has these options:

The home page lists every child found in this app's folder, in any browser. Tap one to continue.

- **Saving:** each child has a file in this folder, `baby-care-(name)-(id).json`. Every entry is also kept in the browser, so the app works while the server is stopped. The files catch up when it runs again.
- **Files somewhere else:** press **Choose a folder** on the home page. Chrome and Edge then keep saving in that folder. Firefox and Safari read it once, and save in the app's folder.
- **Without `serve.py`**, such as on another web server, only the browser and a chosen folder (Chrome, Edge) are used.
- Reloading the page skips the home page.
- Do not change the id at the end. Renaming a child renames the file. Deleting a child replaces it with a small `deleted` marker, so other browsers delete the child too.
- Chrome may refuse Documents itself, so choose or make a folder inside it.
- Every tick saves by itself. The tab bar shows a check mark once the browser confirms it, or "Not saved". Forms save with **Save** or a click outside them. **Cancel** and Esc discard changes.
- A new browser's first visit needs the server running.
- The files update after each change, and are read when the app opens or regains focus.
- Chrome or Edge may ask to use the folder again after a restart, when you press **Continue**. If you say no, entries are still saved in the browser.
- The files are plain text with your child's details. Keep them somewhere private.
- Do not publish or share this folder while they are in it. `.gitignore` leaves them out of Git.
- **Without these files, clearing browser data deletes everything.**

## Run it on a phone from GitHub

`phone.sh` downloads the app, serves it on the phone itself, and opens it. The repository must be public for this to work.

- **Android:** install [Termux](https://f-droid.org/packages/com.termux/) from F-Droid, open it and paste:

  ```
  curl -fLO https://raw.githubusercontent.com/shashiky/baby-care-checklist/main/phone.sh && sh phone.sh
  ```

- **iPhone:** install [iSH Shell](https://ish.app) from the App Store, open it and paste the line below. When it says the app is ready, open http://localhost:8123 in Safari straight away, because iOS pauses iSH soon after you leave it.

  ```
  wget https://raw.githubusercontent.com/shashiky/baby-care-checklist/main/phone.sh && sh phone.sh
  ```

After the page has opened once, use the browser's **Add to Home Screen** or **Install app**. Later, `sh ~/baby-care/phone.sh` updates and starts it. Child files are in `~/baby-care` inside the terminal app: updates leave them alone, but uninstalling the terminal app deletes them.

Test the script with `python tests/phone_script.py`.

## Try it on a phone

On Windows, double-click `start-phone-test.cmd`. Elsewhere, run `python3 serve.py --phone`. Open the address it prints on a phone on the same Wi-Fi. That page checks the phone and shows the results in the server window too.

- Test entries go to `phone-test/`. The real child files are not used.
- The connection is not encrypted, so use made-up entries on a network you trust.
- Offline use and installing need a secure address. Android gets one over a USB cable (`chrome://inspect`, port forwarding). An iPhone needs the app on an `https` site.
- If the address is wrong, for example with a VPN, add `--ip` and this computer's address.

Automated: `playwright install chromium webkit`, then `python tests/mobile.py`. It imitates both phones, which does not replace trying a real one.

## Tech

| Part | What we use |
|---|---|
| App | Plain HTML, CSS and JavaScript, in `index.html`. `sw.js` keeps the offline copy |
| Framework, packages, build step | None |
| Fonts | Fredoka and Nunito from Google Fonts, with system fallbacks |
| Storage | The browser's IndexedDB and optional files, one per child, or a synced database when run as a Claude artifact |
| Tests | Python Playwright: `tests/offline.py` and `tests/smoke.py` |

`serve.py` runs on this computer only. It serves the app and reads and writes the child files. It refuses requests from other websites. There is no server of our own, and no accounts or push reminders.

## Architecture

```mermaid
flowchart LR
  User[Tap or form] --> Actions["Actions: A.* and form handlers"]
  Actions -->|"put, patch, del"| Docs["docs: in-memory Map"]
  Actions -->|"tab, date, stage"| UI["ui: screen state"]
  Docs --> Draw["draw()"]
  UI --> Draw
  Content["Content: TASKS, MS, VAX..."] --> Draw
  Draw --> Views["Views: V.*"]
  Docs -->|"send()"| Save{Where are we running?}
  Save -->|Claude artifact| DB[Synced database]
  Save -->|Anywhere else| IDB[IndexedDB]
  IDB <-->|"read, merge, write"| Py[serve.py] <--> File[One file per child]
  IDB <-->|Chrome or Edge| Pick[Folder the parent picked]
  IDB -->|other open tabs| Docs
  DB -->|"sync() listeners"| Docs
```

1. A click on an element with `data-a="name"` calls `A.name`. Form submits go to one shared handler.
2. The handler changes `ui`, or changes saved data through `put`, `patch` or `del`.
3. Those three update memory first, save in the background, and redraw. If a database save fails, the app shows a message and tries to reload the stored copy.
4. `draw()` builds HTML strings from the views. `paint()` replaces a part of the page only if its HTML changed.

### Inside `index.html`, top to bottom

| Section | What it does |
|---|---|
| Styles and page shell | Colors, layout, header, tabs, footer, dialog |
| Content | The built-in tasks, milestones, vaccines and checkups |
| Helpers | Dates, ages and `esc()` for safe text |
| Store | `docs`, saving and syncing |
| Local storage | IndexedDB, merging, file checks, and the files, one per child |
| Selectors | Turn content and saved data into what applies to this child |
| Pieces and views | Shared rows, then the Today, Milestones, Health and Tasks screens |
| Dialogs and actions | Forms and everything a tap can do |
| Start | Picks the storage and loads the data |

### Saved data

`docs` maps a path to a document:

| Path | Contents |
|---|---|
| `kids/{id}` | Name, birth date, weeks early, milk type |
| `kids/{id}/tasks/{taskId}` | Custom tasks (`c-` ids) and changes to built-in tasks |
| `kids/{id}/log/{period}` | Task counts for a day (`d-`), week (`w-`) or month (`m-`) |
| `kids/{id}/book/records` | Vaccines `v-`, checkups `c-`, milestones `m-`, one-time jobs `t-`, firsts `f-` or `fx` |

Only the parent's own entries are saved. Built-in content and due dates are worked out from the code each time, so a content fix reaches everyone. 

Outside Claude, documents are in the IndexedDB database `bcc`. The `docs` store holds `{p: path, v: document, t: {entry: change time}, x: deletion time}`. The `meta` store holds the folder handle, file names and copy dates. localStorage keeps `bcc-kid` (the selected child), `bcc-theme` and `bcc-open` (folded sections). It may also hold `bcc-docs`, the copy from older versions. That copy is read at start to fill gaps, and is the fallback when IndexedDB is unavailable.

Two copies are merged entry by entry in `mergeDocs()`: the newest change wins, and a deletion beats anything older. The files and other tabs all use it. Files are checked by `parseData()` first, so **a new saved field must be added to `FIELDS`**, or files containing it will be refused.

### Rules worth knowing

- Ages are in months. `to = 60` means the task continues through age 5.
- Weeks start on Sunday.
- For babies born early, milestones use corrected age until 24 months. Vaccines and checkups always use the birth date.
- Flu seasons and the RSV dates are calculated in `health()`, not listed in `VAX`.
- A vaccine or checkup is `soon`, `due` or `late` by date, unless it is recorded as `done` or `skip` ("Not needed").

## Design

- **Themes:** the header menu offers Match browser (the default, follows the browser's light or dark setting), Light, Dark and Nursery. The first three share a neutral blue and gray palette. Nursery is the original bright yellow look and also follows light or dark. The choice is saved per browser as `bcc-theme` and set as `data-look` on the page. `data-theme` is separate: it is honored if the page hosting the app sets it.
- **Look:** the stacking toy gains one ring for each year, and the ruler moves through ages.
- **Colors:** two sets of CSS variables at the top of the file, one neutral and one for Nursery, each with light and dark values. Change both sets together, and use the variables instead of fixed colors.
- **Layout:** two columns on Today, dropping to one below 700px.
- **Ease of use:** main controls are at least 44px, for one-handed tapping. Keep visible focus outlines, labels for screen readers, and support for reduced motion.
- **Foldable:** sections on every tab fold, show their progress when closed, and stay as you left them in that browser. Safety advice never folds.
- **Compact:** explanations are behind the info button on each line. Due dates always show.
- **Red dot:** Today has one when a one-time job is past its date, and Health when a vaccine or checkup is. Milestones never do, because children vary.
- **Forgiving:** most quick actions offer Undo. Deleting a child asks first.
- **Wording:** short, calm and plain. An overdue item says "Not recorded", because the child may already have had it.

## Making changes safely

- **Never change or reuse an id.** Saved entries point to them.
- **Milestones and firsts are numbered by position.** `m-2-s0` is the first social milestone at 2 months. Reordering, inserting or removing one attaches saved ticks to the wrong item. Adding to the end of a list is safe.
- **Use CDC guidance.** Use the American Academy of Pediatrics (AAP) only where the CDC has nothing.
- **Recheck the CDC schedule before editing `VAX`.** It follows the July 2, 2025 version. The January 2026 revision was put on hold by a federal court. Update the date in the page footer too.
- **Pass anything a user typed through `esc()`** before putting it in HTML.

To add a built-in task, add a line to `TASKS` with a new id:

```js
// id, frequency, times, category, from month, to month, title, note
['sunhat','daily',1,'care',6,60,'Pack a sun hat','For outdoor play.'],
```

## Test it

```
pip install playwright
playwright install chromium firefox
python tests/offline.py
```

`tests/offline.py` checks saving, merging, the files and offline use. It starts its own servers, runs several checks at a time, and takes names to run only some, such as `python tests/offline.py tabs`. It uses a stand-in for the folder picker, so try that by hand in Chrome and Edge.

With the app running, also run `python tests/smoke.py`. That script has **no assertions**. Read its output and look for `ERR`, which marks page errors. It covers most screens with a stand-in database and saves screenshots in the current folder.

## Known limits

- Outside Claude, there is no automatic sync between computers or phones.
- The child files change only while the app is open in a browser and `serve.py` is running, or a folder was picked in Chrome or Edge.
- Task counts are saved as totals, so tapping the same task in two places at the same moment can lose a tap.

Logins, our own database, sharing between parents and reminders have been proposed but not built. A new backend would replace `send()`, `sync()` and the `use()` calls.

See [CLAUDE.md](CLAUDE.md) for the product requirements and guidance notes.
