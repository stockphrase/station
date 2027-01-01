# How Station works

This is a guide to Station's code for someone opening it for the first time.
It explains the big picture, where things are, and how to make common changes.
Every file starts with a comment saying what it's for, and every function has
a short description, so once you know which file to open, the code explains
itself as you read.

## The big picture

Station has three layers:

```
  your notes (markdown files)          ← the truth: everything is kept here
          │
          ▼
  the Python program (station/)        ← reads and writes the notes, answers the page
          │   talks over a local web connection (only this computer can reach it)
          ▼
  the page (station/web/)              ← what you see and click, in the app window
```

**The notes are the only place anything is kept.** Each day is one markdown
file. Tracker values are in the properties block at the top (the YAML between
the `---` lines), the writing follows, and todos are a checklist under a Todo
heading at the end. Station never keeps your data anywhere else; you could
delete Station and every note would still be complete and readable.

**The index is a shortcut, not a store.** Reading thousands of notes for every
dashboard would be slow, so Station keeps a small database in `~/.cache/station`
with what's in them: values, todos, word counts. It's rebuilt from the notes
whenever they change (`index.py`), and it's safe to delete.

**The page never touches files.** It asks the Python side for what it needs,
like "give me December 26", and sends changes back, like "save this writing
and these values". These requests are the *API*; they're all in `server.py`.

**Requests don't block each other.** The server runs each request in its own
thread (a slow upload can't freeze the window). Requests that use the journal
still take turns, using a lock; the clipboard ones don't need it.

## Where things are

```
station/
  __init__.py      the version number
  __main__.py      lets "python -m station" work
  cli.py           the "station" command: every terminal command, and opening the app
  app.py           opens the app window (or the browser) and starts the server

  journal.py       the heart: a journal folder and everything done with it
  entries.py       one day's note: reading it, writing it, its todos, its word count
  trackers.py      tracker types and definitions (trackers.yaml), and square shading
  layout.py        where notes live and how their files are named (YYYY/MM/YYYY-MM-DD)
  index.py         the fast-to-search copy of the notes, in a small database

  server.py        the local web server: every request the page can make
  dashboard.py     the numbers for the dashboard, a tracker's full view, and the Todos page
  search.py        searching notes and todos
  attachments.py   copying files in, and finding them again
  notes.py         the vault's notes, for [[links]]: searching them and opening one in Obsidian
  spelling.py      spellcheck, from the system's dictionaries
  themes.py        colour themes
  importers.py     bringing in a jrnl journal
  demo.py          made-up sample journals, for trying things

  web/             the page
    index.html     the one page, with a place for each part
    style.css      how everything looks (colours come from the theme)
    app.js         the Journal page, saving, Settings, and shared helpers
    editor.js      the writing area: live preview, spellcheck, the right-click menu
    menu.js        the right-click menu and the clipboard
    dashboard.js   the dashboard, its tiles and full views, and the shared todo row
    todos.js       the Todos page
    search.js      the Search page
    trackers.js    the tracker editor
    tree.js        the Journal's list of entries
    vendor/        CodeMirror, the editor component (MIT licence)
    fonts/         the bundled fonts (SIL Open Font Licence)

tests/             automated checks (see "Tests" below)
install.sh         sets Station up for one person on Linux
```

## Following one action through: saving a day

When you type in the writing area:

1. **editor.js** notices the change and calls `onChange`, which is `edited()` in
   **app.js**. That waits a moment (in case you keep typing), then calls `save()`.
2. `save()` collects the day with `payload()`: the writing, every tracker value
   and the todos, plus the file's "last changed" time from when it was loaded.
   It sends them with `api("PUT", "day/2026-12-26", …)`.
3. In **server.py**, `Handler._route` checks the request is from the page
   (the secret token) and passes it to `_api`, which calls `save_day()`.
4. `save_day()` checks the file hasn't been changed by another program since
   it was loaded (if it has, it says so and saves nothing). It checks each
   value against its tracker (`Tracker.normalize` in **trackers.py**), puts the
   writing and the Todo section back together (`join_todo_section` in
   **entries.py**), and saves with `Journal.save()` in **journal.py**.
5. `Journal.save()` writes the file safely (`Entry.write`) and updates the
   index straight away, so the dashboard is up to date.
6. The answer goes back to the page, which shows "Saved" and the word count.

Most other actions work the same way: a function in a `web/` script calls
`api()`, an `if` in `server.py`'s `_api` answers it, usually by calling a
`Journal` method.

## The requests the page can make

All of these are in `Handler._api` in `server.py`:

| Request | What it does |
|---|---|
| `GET bootstrap` | the setup when the page opens: trackers, settings, themes |
| `GET day/DATE`, `PUT day/DATE` | load or save one day |
| `GET dashboard?start=…&end=…` | the dashboard for a range |
| `GET tracker/ID?start=…&end=…` | one tracker's full view |
| `GET todos?start=…&end=…` | the Todos page |
| `PUT todo`, `PUT todo/priority` | tick a todo, or change its priority, wherever it is (both go through `Journal.edit_todo`) |
| `GET search?q=…` | search |
| `GET calendar` | the Journal's list of entries |
| `GET trackers`, `PUT trackers/save`, `PUT trackers/order` | the tracker editor |
| `PUT settings` | change a setting |
| `GET spell`, `GET spell/suggest`, `POST spell/add` | spellcheck |
| `POST attach/DATE`, `POST attach-path`, `POST attachments/info` | attachments |
| `GET notes?q=…` | the vault's notes matching what's typed after `[[` |
| `POST open` | open a link or file with the desktop's program |
| `GET clipboard`, `PUT clipboard` | the desktop clipboard |

## Common changes

**Change how something looks.** Find its class name with the browser's
inspector (or search the `web/` scripts for the words on screen), then find
that class in `style.css`. Use the theme's variables, like `var(--accent)`,
rather than fixed colours, so every theme still works.

**Add a setting.** Add it with its default to `DEFAULT_SETTINGS` in
`journal.py`, and read it with `j.settings.get("name")`. If the page should
change it, add its name to `SETTING_KEYS` in `server.py`, and a control to the
Settings dialog in `index.html` and `openSettings()` in `app.js`.

**Add a request the page can make.** Add an `if parts == [...]` block to
`Handler._api` in `server.py`, and call it from a script with `api(...)`.

**Change what a todo's text can say.** Todo text is taken apart in one place,
`parse_todo_text` in `entries.py` (title, tags, priority, done date), and
priority is rewritten by `with_priority` beside it. Every Python caller uses
them. The page keeps a small copy (`todoParts`, `withPriority` in `app.js`) so a
todo redraws instantly while you edit; change both together. Every change to a
todo that's already in a note goes through `Journal.edit_todo`, which refuses
to touch a line that is no longer the todo the caller saw.

**Add a tracker type.** Add it to `TYPES` in `trackers.py` (and to `GOAL_TYPES` if it can have a goal), then teach
`Tracker.normalize` (how its values are checked), `Tracker.summary` (its value
as one number) and `square` (its shade) about it. On the page, add a drawing
function for it to `RENDER` in `app.js`, and an entry to `TYPE_INFO` in
`trackers.js`. Search for an existing type, like `"list"`, to see every place
one is handled.

## Tests

`tests/` holds automated checks. Each makes a throwaway journal in a
temporary folder, does something, and checks the result, so they never touch
your real notes. Run them all with:

```bash
.venv/bin/python -m unittest discover -s tests
```

It ends with `OK` if everything passes. When you change something, run them;
when you fix a bug, add a test that would have caught it.

## A few words you'll meet

- **Front matter, properties:** the YAML block at the top of a note, between
  `---` lines, holding its tracker values (and anything Obsidian adds).
- **Index:** the small database in `~/.cache/station` that makes searching fast.
- **API, request, route:** the page asking the server for something, like
  `GET day/2026-12-26`; the "route" is which part of the server answers it.
- **Token:** a secret made each time Station starts, which the page sends with
  every request, so other web pages on the computer can't use the API.
- **mtime:** a file's "last changed" time, used to notice when another program
  (like Obsidian) changed a note.
- **Render, redraw:** build (or rebuild) part of the page from data.
- **CodeMirror:** the editor component the writing area is built on.
