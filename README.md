# Station

A journal that keeps everything in plain markdown. Each day is one file with a
YAML block of tracked values (mood, exercise, weight, …) followed by your
writing. The app's dashboard, todo list, heatmaps and reports are all views
over those files, so your journal stays readable and yours even without the app.

Station has a dashboard, a journal and a tracker editor. Reports with export
are still to come. (It was called Lantern until version 0.11; it carries
your setup over by itself.)

If you'd like to read or change the code, start with [HOW-IT-WORKS.md](HOW-IT-WORKS.md),
a guide to how the pieces fit together.

## Install (Pop!_OS)

```bash
cd station
./install.sh
```

The installer creates a private Python environment in `station/.venv`
(nothing is installed system-wide), adds Station to COSMIC's app launcher with
its icon, adds a `station` command, and asks where your journal folder
should live (`~/Journal` by default).

The app's own window uses pywebview with Qt, a large one-time download of
about 150 MB. To skip it, run `./install.sh --no-window`, and Station opens in
your web browser instead. If the window ever fails to open, Station falls back
to the browser on its own.

To uninstall, run `./uninstall.sh` and delete the folder. Your journal is
never touched.

## Using the app

Open Station from the launcher, or run `station`. It opens on the dashboard;
switch between **Dashboard** and **Journal** at the top left.

### Dashboard

Choose a range at the top: **Day**, **Week**, **Month**, **Year**, or
**Custom** for any two dates. The arrows step back and forward through
earlier weeks, months or years. Each tracker gets a square tile with one large
number for that range: the average for a scale like mood, the latest value
for a measurement like weight, the number of days for a checkbox or exercise,
and the total for counters, reading and words. On **Day**, each tile shows
that day's value.

Hover over a tile and it flips over like a split-flap departures board to
show the range as a heatmap: a row for a week, a calendar
for a month, a row per month for a year (weight shows a line instead). Click a
tile for the tracker's full view, with its key figures, a large heatmap where
every square opens its day, and a list of what you logged.

The word under each number is the tracker's name, or its `label` in
`trackers.yaml` if you'd like a shorter one. To leave a tracker off the
dashboard, add `dashboard: false` to it.

Your recent entries are on the left, each with a bar coloured by that day's
mood, and below them anything you wrote on this day in past years. All open
todos are on the right (under the tiles in a narrower window), grouped by
tag with the newest first; tick one and
it's marked done in the entry where you wrote it.

If a note has a value a tracker can't use, such as `mood: good` (mood expects
a number), that
value is left out of the dashboard and charts, and a notice at the top of the
dashboard lists each one with a link to its day, so you can fix or remove it.
The note itself is never changed.

### Todos

The **Todos** page uses the same ranges as the dashboard. For each tag it
shows how many todos you finished in the range, how many were added, and how
many are still open; a chart of what you finished, by day, week or month and
coloured by tag; and every open and finished todo. In every list of todos,
only the checkbox ticks a todo; click its text to open the day it was written.

Give a todo a priority with a tag: `#high`, `#medium` or `#low`, as in
`- [ ] Pay the plumber #home #high`. Higher priorities come first everywhere,
and priority tags aren't counted as categories. A coloured dot beside each todo
shows its priority (red high, amber medium, grey low); click it to change the
priority, and Station rewrites the tag in the note. The Obsidian Tasks plugin's
priority symbols work too, if a note has them. To use other tag names, change
`priority_tags` in `settings.yaml`, highest first:

```yaml
priority_tags: [p1, p2, p3]
```

When you tick a todo in Station, it adds the day you did it, as
`- [x] Plant garlic #garden (done 2026-12-26)`; unticking removes it. A todo
ticked without a date, for instance by hand, counts as done on the day of its
note. If you use an Obsidian plugin that tracks done dates, choose its form
under **Done dates** in Settings: the Tasks plugin's `✅ 2026-12-26` or
Dataview's `[completion:: 2026-12-26]`. Station reads all three forms, so
changing this never loses a date. To rewrite the dates already in your notes
in the form you've chosen (only the todo lines change):

```bash
station convert-done-dates --dry-run    # how many would change
station convert-done-dates
```

### The list of entries

In the Journal, the pane on the left lists every day with an entry, by year
and month, newest first, with how many entries each has. Each day shows its
weekday, a dot in that day's mood colour and its word count; hover for the
start of what you wrote, and click to open it. The year and month of the day
you're on start open. At the top, the double-chevron button collapses every
year and month (going to a day in another month opens that month again), and
the arrow hides the list to give the writing more room, which Station
remembers.

### Search

Open **Search**, the fourth tab, or press **Ctrl+K** anywhere. You can
search for words (`garden` also finds "gardening"), "exact phrases", `#tags`
and `@mentions`, together and in any mix; everything has to match. Put a minus
in front of anything to leave it out, as in `#garden -#high`. Your writing, your
todos and the text in trackers (reading items, exercise notes) are all
searched. Results show entries with the matches highlighted, and todos you can
tick right there. An empty search lists all your tags and mentions, with how
many days use each.

Write `@Sam`, `@Mom` or `@Lisbon` to mention someone or somewhere; e-mail
addresses don't count. Every `#tag` and `@mention` works like a link: click
one, in the writing area or on a todo, to see everything that has it. On the
line you're editing, tags are ordinary text, so you can change them.

In every list of todos, only the checkbox ticks a todo; click its text to
open the day it was written.

### Journal

Write on the left; the trackers are on the right. Everything saves on its own
a moment after you stop typing, and the status at the top says when it has.
Press **Ctrl+S** to save right away, and **Alt+←** / **Alt+→** to move between
days. The date picker jumps to any day, and **Today** brings you back.

A day's file is only created once you write or log something, so browsing
empty days leaves no clutter behind. Days that haven't happened yet can't
have entries: the arrows and date picker stop at today. (A future day that
already has a note, made in another program, still opens.) If you edit a day's file in another
program while Station has it open, Station notices before saving and asks
which version to keep, so nothing is overwritten by surprise.

The writing area shows your markdown formatted as you type: headings in
larger type, real bold and italic, links as their text, checkboxes for todos,
bullets for lists, quotes with a side bar, and rules as lines. The markdown
symbols reappear on the line you're editing, so you can always see and change
them, and the file itself is always plain markdown. Click a checkbox to tick a
todo. Press Enter in a list to start the next item, and Enter on an empty item
to end the list.

The editor is CodeMirror 5 (MIT license), bundled in `station/web/vendor`.

Right-click in the writing area or any text box for Cut, Copy, Paste and
Select all. In the writing area, the menu also has spelling suggestions for a
misspelled word, "Open link" on a link, and "Show entries with…" on a tag or
mention. If Paste doesn't work, install the Wayland clipboard tools, which let
Station reach the desktop's clipboard directly:
`sudo apt install wl-clipboard`.

Spelling is checked as you write, using your computer's own dictionaries
(the ones Firefox and LibreOffice use). Misspelled words get a red wavy
underline; right-click one for suggestions, to add it to your dictionary, or
to ignore it for now. Words you add are kept in `dictionary.txt` in your
journal folder. Links, code, tags, file paths, Zotero keys and code blocks
aren't checked, and neither is the word you're typing until you've moved on.
Choose the language, or turn spellcheck off, in Settings. More languages can
be added with your package manager, e.g. `sudo apt install hunspell-en-gb`.

In **Settings** (the sliders button) you can pick a theme, have Station follow
COSMIC's light and dark mode, and choose a writing font: Typewriter
(Anonymous Pro), Book (Crimson Text) or Plain (DM Sans). The fonts are bundled
under the SIL Open Font License, so they look the same with or without
internet.

## Try it with sample data first

```bash
station demo ~/StationDemo
station --journal ~/StationDemo summary
station --journal ~/StationDemo heatmap exercise
station --journal ~/StationDemo heatmap words --theme meadow
station --journal ~/StationDemo heatmap alcohol
station --journal ~/StationDemo todos
```

Open the demo in the app with `station --journal ~/StationDemo`. Delete
`~/StationDemo` when you're done; it's only sample data.

## Start your real journal

```bash
station init ~/Journal
station log mood 7
station log weight 182.4
station log exercise type=walk duration=45 distance=2.4
station log coffee +1
station log reading "The Overstory, ch. 12–14"
station show
```

Write in today's file with any editor: `xdg-open "$(station today)"` or
`vim "$(station today)"`. Add todos anywhere in your writing as
`- [ ] Renew car registration #home`, then see them all with `station todos`
and tick one with `station done <id>`.

## Keeping entries in an Obsidian vault

Station can read and write your Obsidian daily notes in place. Tell it where
they are and how they're named, using the same pattern as Obsidian's Daily
Notes setting:

```bash
station entries --folder ~/Vault/Daily --format YYYY/MM/YYYYMMDD --move
```

`--move` brings any entries Station already has into the vault; a day that
already has a note there is left where it was and listed, so nothing is
overwritten. Run `station entries` on its own to see the current setting.

Notes Obsidian made are treated gently. Properties Station doesn't track,
like `tags` or `aliases`, stay as they are and where they are; tracker
values are added after them. A note without a `date` property doesn't get
one, since its name already says the date. Your writing is never changed
when you log a tracker. Other notes in the folder, and hidden folders like
`.obsidian`, are left alone.

Obsidian applies your daily-note template only when it creates the note. If
you log something in Station before opening that day in Obsidian, Station
makes the file and Obsidian won't add the template to it.

Station's own files (`trackers.yaml`, `settings.yaml` and `themes/`) stay in
the journal folder, outside the vault.

### Linking to other notes

When your entries are in a vault, type `[[` in the writing area and a list of
the vault's notes appears under the cursor. Keep typing to narrow it; Up and
Down choose, Enter or Tab links the note, and Esc closes the list. The link is
the note's name, as in Obsidian, or its folder and name if two notes share a
name. Ctrl+click a `[[link]]` to open that note in Obsidian. Your daily
entries aren't offered in the list (there would be too many), unless you start
by typing a number; links to them still work. Station only needs Obsidian
installed and the vault known to it, as for any `obsidian://` link.

### Todos in the panel

Each day's todos are at the end of the tracker panel, after your trackers. Type one in the box and
press Enter, with any `#tags` and a priority (`#high`, `#medium`, `#low`);
tick it with its checkbox; click its dot to change its priority; click its
text to edit it; and × deletes it.

They're kept in the note as an ordinary checklist under a Todo heading at the
end (`# Todo`, `## Todos` and `## To-do` all count), so Obsidian and the Tasks
plugin see them as usual:

```markdown
# Todo
- [ ] Renew car registration #home #high
- [x] Call Mom (done 2026-12-26)
```

The writing area leaves that section out, so it holds only your writing, and
Station adds the section when a day gets its first todo and removes it when the
last one goes. Todos aren't counted as words you wrote. A checklist item
written elsewhere in the text stays in the writing and still counts as a todo
everywhere.

### Templates for new notes

A template can start with properties, which every new note gets. An empty one,
like `subject:`, stays empty and ready to fill in (Station keeps empty
properties, Obsidian's included, when it saves a note):

```markdown
---
subject:
---
# {{date:YYYY-MM-DD}}

{{cursor}}
```

To fill a property in from Station's panel, make a tracker for it: a **Text**
tracker gives one line of text a day, such as a subject or a place, which is
searchable and shows on the dashboard.


Each new day's note starts from `templates/daily.md` in your journal folder,
which uses the same placeholders as Obsidian's Templates:

```markdown
# {{date:YYYYMMDD}}

{{cursor}}

# Todo
- [ ] 
```

`{{date}}` is the day as 2026-12-26, `{{date:FORMAT}}` any pattern of the
date tokens, `{{title}}` the note's file name, and `{{time}}` the time it was
made. `{{cursor}}` marks where the cursor starts. A template can begin with a
properties block, such as `tags`, and new notes get those properties.

Edit the file to change your template. To use a template from your Obsidian
vault instead, point `entry_template` in `settings.yaml` at it:

```yaml
entry_template: ~/Vault/Templates/Daily.md
```

The template only goes into notes Station creates, and only once you write or
log something. Text that came from the template isn't counted as words you
wrote, and a title that is only a date never is.

## Bringing in a jrnl journal

If you kept a journal with jrnl, Station can turn its export into daily
notes. jrnl writes each entry as `[2024/09/29 08:39 AM] Title.` followed by
its text; all of jrnl's usual date and time formats are understood. Preview
first, which writes nothing:

```bash
station import-jrnl ~/journal.md --dry-run
```

It reports how many entries and days it found, the date range, anything it
couldn't read, and what one of the new notes will look like. Then import:

```bash
station import-jrnl ~/journal.md
```

Each day becomes one daily note, in your entries folder and named by your
pattern, starting with your template's title line. Each entry becomes a
section headed with its time and title, like `## 8:39 AM · Revenge`, in time
order; a starred entry gets a `#starred` tag, so you can search for them. A day that already has a note keeps it, with
the jrnl entries added at the end under `## From jrnl`. Running the import
again never duplicates anything. jrnl's `@tags` become Station's @mentions,
so they're searchable straight away. Back up your vault before a large import.

## The journal folder

```
Journal/
  entries/2026/12/2026-12-25.md one file per day (unless you've moved them, above)
  trackers.yaml                your trackers (edit freely)
  settings.yaml                theme and preferences
  themes/*.yaml                colour themes (copy one to make your own)
```

### Where settings live

Station keeps three things in three places:

| Where | What | Why there |
|---|---|---|
| `~/.config/station/config.yaml` | One key, `journal:`, the path to your journal folder | Station has to know where the journal is before it can read anything inside it. Set by `station init`. |
| `<journal>/settings.yaml` | Everything else: theme, fonts, week start, spellcheck language, the entries folder and file pattern (`entries_folder`, `entry_format`), the daily template, and so on | These belong to the journal, so they sync with it and follow it to another machine. |
| `~/.cache/station` | The search index | A disposable cache, kept out of any synced folder. Safe to delete. |

To change a preference, edit `settings.yaml` in your journal folder (changes
are picked up without a restart) or use Settings in the app. A new journal
gets a `settings.yaml` with every setting written out; anything you remove
from the file falls back to its default. Changing Station's default for a
setting doesn't alter a journal that already has it written down, so an
existing journal keeps its own `entry_format` until you edit it.

Editing files outside the app is fine: changes are picked up the next time it
syncs. Keys in a YAML block that match no tracker are always kept.

## Trackers

Edit trackers in the app: **Edit trackers** at the foot of the journal's
tracker panel, or in Settings. Pick a tracker to change its name, tile label,
options, fields or colour; **New tracker** adds one; drag a tracker by its ⠿ handle (or press
Alt+↑ / Alt+↓) to change their order; **Retire** hides one and keeps
everything logged for it. For a tracker with sessions, like exercise, the editor
also lists any fields found in your notes that the tracker doesn't have (an
old field you removed, say), so you can add one back or merge it into another
field; merged values are kept, joined with " · " where a session had both. A
tracker's colour shows as a dot beside its name and in its squares. Pick one
of the theme's colours, or the rainbow swatch for any colour, or type a colour
code like `#4FA3D1`. (To change the theme's own set of colours, edit
`tracker-colors` in its file in `themes/`.)
Renaming a tracker or one of its fields renames it
in every entry, and Station checks every entry first, so either all of them
change or none do. A tracker's type can't change; retire it and make a new
one instead.

You can still edit `trackers.yaml` by hand. Station notices the change within
a few seconds. If the file has a mistake, Station keeps using the last good
version and says what's wrong at the top of the tracker editor.

| Type | Stored as | Square |
|---|---|---|
| checkbox | `meditation: true` | filled when ticked |
| number | `weight: 182.4` | shows it was logged; trends use a line chart |
| scale | `mood: 7` | four shades across the range |
| counter | `coffee: 2` | brighter with more (or `zero` / `limit` styles) |
| choice | `location: gym` | filled when chosen |
| text | `subject: Birthday dinner` | filled when there's text |
| list | `reading: [...]` | brighter with more items |
| files | `attachments: ['[[attachments/…/photo.jpg]]']` | brighter with more files |
| composite | `exercise: [{type: run, duration: 30}]`, or just `exercise: [walk]` | brighter with more of one field, e.g. minutes |
| computed | not stored | words written, shaded against your own history |

Rename a tracker everywhere with `station rename-tracker coffee caffeine`, and
retire one with `station retire coffee` (its history stays). Remove fields
from a composite tracker with `station remove-field exercise sets reps`;
a session with nothing but its type can be written as a plain word, as in
`exercise: [walk, run]` (or one per line, `- walk`), which suits Obsidian's
Properties panel, and Station writes type-only sessions that way too;
values already logged for them stay in your entries. Rename a field with
`station rename-field exercise focus notes`, which renames it in every
session you've logged too.

### Goals

A checkbox, counter, sessions or words tracker can have a goal: **at least**
or **at most** a number, **per day**, **per week** or **per month**. Set it in the tracker
editor under Goal. Checkboxes and sessions count the days with something
logged ("exercise at least 4 a week"); counters and words add up ("alcohol at
most 6 a week"). The tile shows how this week or month is going, like
"3 of 4 this week" (or "2 of 3 max today"), whatever range the dashboard is showing, in green once
you've met an at-least goal or are within an at-most one, and in red when you
go over. A week starts on the day chosen in Settings. In `trackers.yaml` it's
written like this:

```yaml
- id: exercise
  goal:
    at_least: 4
    per: week
```

### Attachments

A **Files** tracker (called Attachments in new journals) holds photos and
documents for a day. Drop files onto it in the journal panel, or click
**Add files…**. Each file is copied into an attachments folder, filed by year
and month, and listed on that day; removing it from the day keeps the copy.
Click a file to open it, or use its link button to mention it in your
writing.

When your entries are in an Obsidian vault, the folder is `attachments` at
the top of the vault and files are listed as Obsidian links, such as
`'[[attachments/2026/12/photo.jpg]]'`, which Obsidian shows as links in the
note's properties; a photo linked in the writing is an Obsidian embed,
`![[attachments/2026/12/photo.jpg]]`. Otherwise the folder is in the journal
folder. Set `attachments_folder` in `settings.yaml` to use another.

List items, like reading, can run over several lines (Shift+Enter) and can
hold links, written as a web address or as `[text](address)`. Links open in
your web browser. Pasting several lines adds each as its own item, and
clicking an item lets you edit it.

In the writing area, **Ctrl+click** a link to open it; a plain click places
the cursor so you can edit the link. Links open with your desktop's handler for
them through `xdg-open`: web links in your browser, `zotero:` links in Zotero, `obsidian:` links in
Obsidian.

Links can also point at files and folders on your computer, written as
`[Contract](file:///home/you/Documents/contract.pdf)` (the form Obsidian
uses) or as a path, `[Contract](~/Documents/contract.pdf)`; put a path with
spaces in angle brackets, `[Notes](<~/My Docs/notes.pdf>)`. To make one, drag
a file from the Files app into the writing area, or press **Ctrl+Shift+L** to
choose one (in Station's own window). Files open in their usual app and
folders in Files. A link to a program or script opens the folder it's in
rather than running it.

Station opens web, email, Zotero and Obsidian links, plus any kinds listed
under `link_schemes` in `settings.yaml`. To allow others, add them there:

```yaml
link_schemes:
- onenote
- logseq
```

## Themes

`station themes` lists them and flags problems such as low contrast. To make
your own, copy `themes/meadow.yaml` to `themes/mine.yaml` and edit it, or make
a small file that starts with `extends: meadow` and lists only what changes.
Use it with `station themes --use mine`.

Each theme can also set the markdown highlight colours under `syntax:`
(heading, heading-mark, emphasis, strong, code, code-block, link,
link-symbol, link-url, list-marker, quote, rule, tag, done, selection,
current-line, caret), and `heading-scale` sets heading sizes for `#` through
`######`. Any you leave out are worked out from the theme's
other colours. The **Al Dark** theme is built from Alan's GtkSourceView
scheme and its Pop palette; see `themes/al-dark.yaml`.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```
