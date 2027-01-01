import datetime as dt
import tempfile
import unittest
from pathlib import Path

from station.entries import Entry
from station.journal import Journal
from station.layout import Layout, LayoutError

D = dt.date(2026, 12, 26)


class LayoutTests(unittest.TestCase):
    def test_patterns(self):
        root = Path("/v")
        cases = {
            "YYYY/MM/YYYY-MM-DD": "2026/12/2026-12-26.md",
            "YYYY/MM/YYYYMMDD": "2026/12/20261226.md",
            "YYYY/YYYY-MM-DD": "2026/2026-12-26.md",
            "YYYY-MM-DD": "2026-12-26.md",
            "YYYY/MMMM/D MMM YYYY, dddd": "2026/December/26 Dec 2026, Saturday.md",
            "[Journal] YYYY.M.D": "Journal 2026.12.26.md",
            "YY/MM-DD": "26/12-26.md",
        }
        for fmt, name in cases.items():
            lay = Layout(root, fmt)
            self.assertEqual(lay.name(D), name, fmt)
            self.assertEqual(lay.date_of(root / name), D, fmt)

    def test_default_is_year_month_folders(self):
        from station.layout import DEFAULT_FORMAT
        lay = Layout(Path("/v"), DEFAULT_FORMAT)
        self.assertEqual(lay.path_for(D), Path("/v/2026/12/2026-12-26.md"))

    def test_rejects(self):
        for bad in ("YYYY/MM", "notes", "YYYY/../MM/DD", "[unclosed YYYY MM DD"):
            with self.assertRaises(LayoutError, msg=bad):
                Layout(Path("/v"), bad)
        lay = Layout(Path("/v"), "YYYY/MM/YYYYMMDD")
        for wrong in ("2026/12/20251226.md", "2026/11/20261226.md", "2026/12/20261326.md", "x/2026/12/20261226.md"):
            self.assertIsNone(lay.date_of(Path("/v") / wrong), wrong)
        self.assertIsNone(Layout(Path("/v"), "YYYY-MM-DD dddd").date_of(Path("/v/2026-12-26 Monday.md")))


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.vault = base / "Vault"
        daily = self.vault / "Daily"
        (daily / "2026" / "12").mkdir(parents=True)
        (self.vault / ".obsidian").mkdir()
        (self.vault / ".obsidian" / "20261226.md").write_text("not a note")
        # An Obsidian daily note: its own properties, no date property
        self.note = daily / "2026" / "12" / "20261226.md"
        self.note.write_text("---\ntags:\n- daily\naliases:\n- Boxing Day\n---\n\nWrote this in Obsidian.\n- [ ] Call Sam #home\n")
        (daily / "2026" / "12" / "20261225.md").write_text("Christmas, no properties at all.")
        (daily / "Ideas.md").write_text("not a daily note")
        self.j = Journal.create(base / "Station", cache=base / "cache")
        self.j.log("mood", 6, dt.date(2026, 12, 20))   # an entry in the old place

    def tearDown(self):
        self.j.close()
        self.tmp.cleanup()

    def test_point_at_vault(self):
        r = self.j.set_layout(str(self.vault / "Daily"), "YYYY/MM/YYYYMMDD", move=True)
        self.assertEqual(r["moved"], 1)
        self.assertEqual(r["found"], 3)
        self.assertEqual(r["others"][0], 1)                       # Ideas.md
        self.assertTrue((self.vault / "Daily/2026/12/20261220.md").exists())
        self.assertEqual(self.j.path_for(D), self.note)
        self.assertEqual(len(self.j.todos()), 1)

        # Logging a value leaves the note's own properties and writing alone.
        self.j.log("coffee", 2, D)
        self.j.log("mood", 7, D)
        text = self.note.read_text()
        self.assertTrue(text.startswith("---\ntags:\n- daily\naliases:\n- Boxing Day\nmood: 7\ncoffee: 2\n---\n"), text)
        self.assertNotIn("date:", text)
        self.assertIn("Wrote this in Obsidian.\n- [ ] Call Sam #home", text)

        # A note with no properties block gets one only when something is logged.
        xmas = dt.date(2026, 12, 25)
        self.assertEqual(self.j.entry(xmas).body, "Christmas, no properties at all.")
        self.j.log("meditation", True, xmas)
        self.assertEqual(self.j.path_for(xmas).read_text(),
                         "---\nmeditation: true\n---\n\nChristmas, no properties at all.\n")

        # A new day made by Station goes in the vault, named the vault's way.
        self.j.log("mood", 5, dt.date(2026, 11, 2))
        self.assertTrue((self.vault / "Daily/2026/11/20261102.md").exists())

        # The setting sticks.
        root = self.j.root
        self.j.close()
        self.j = Journal(root, cache=Path(self.tmp.name) / "cache")
        self.assertEqual(self.j.path_for(D), self.note)

    def test_new_note_title(self):
        from station.entries import count_words
        from station.layout import format_date
        self.assertEqual(format_date("# YYYYMMDD", D), "# 20261226")
        self.assertEqual(format_date("# [Day] D, dddd", D), "# Day 26, Saturday")
        self.j.set_setting("entry_template", "")      # just a title, no template
        self.j.set_setting("entry_title", "# YYYYMMDD")
        self.j.set_layout(str(self.vault / "Daily"), "YYYY/MM/YYYYMMDD")
        new = dt.date(2026, 11, 3)
        self.j.log("mood", 7, new)
        text = self.j.path_for(new).read_text()
        self.assertTrue(text.endswith("---\n\n# 20261103\n"), text)
        self.assertEqual(self.j.entry(new).word_count, 0)
        self.assertEqual(count_words("# 20261103\n\nTwo words."), 2)
        self.assertEqual(count_words("# Real heading\nTwo words."), 4)
        # Existing notes don't get a title added.
        self.j.log("coffee", 1, D)
        self.assertNotIn("# 2026", self.note.read_text())

    def test_template(self):
        from station.layout import render_template
        self.assertEqual(render_template("# {{date:YYYYMMDD}} {{date}} {{ title }} {{time:HH}}h", D, "x",
                                         dt.datetime(2026, 12, 26, 9, 5)),
                         "# 20261226 2026-12-26 x 09h")
        self.j.set_layout(str(self.vault / "Daily"), "YYYY/MM/YYYYMMDD")
        # The default template: a date title, room to write, and a Todo section.
        new = dt.date(2027, 1, 4)
        self.assertEqual(self.j.new_body(new), "# 20270104\n\n\n\n# Todo\n- [ ] ")
        self.assertEqual(self.j.new_cursor(new), len("# 20270104\n\n"))
        # Template text isn't counted as writing; what you add is.
        e = self.j.new_entry(new)
        self.assertEqual(self.j.words(e), 0)
        e.body = e.body.replace("\n\n\n\n", "\n\nThree more words.\n\n")
        self.assertEqual(self.j.words(e), 3)
        self.j.save(e)
        self.assertEqual(self.j.index.numbers("words")[new], 3)
        # A template with properties, from another place, e.g. an Obsidian template.
        tpl = self.vault / "Templates" / "Daily.md"
        tpl.parent.mkdir()
        tpl.write_text("---\ntags:\n- daily\n---\n# {{title}}\n{{cursor}}")
        self.j.set_setting("entry_template", str(tpl))
        e = self.j.new_entry(dt.date(2027, 1, 5))
        self.assertEqual(e.meta["tags"], ["daily"])
        self.assertEqual(e.body, "# 20270105\n")   # the cursor waits on the line below

    def test_move_leaves_clashes_in_place(self):
        old = self.j.path_for(dt.date(2026, 12, 20))
        (self.vault / "Daily/2026/12/20261220.md").write_text("Already here")
        r = self.j.set_layout(str(self.vault / "Daily"), "YYYY/MM/YYYYMMDD", move=True)
        self.assertEqual(r["moved"], 0)
        self.assertEqual(r["kept"], [str(old)])
        self.assertTrue(old.exists())


if __name__ == "__main__":
    unittest.main()
