import datetime as dt
import tempfile
import unittest
from pathlib import Path

from station.importers import import_jrnl, parse_jrnl
from station.journal import Journal

SAMPLE = """[2024/09/29 08:39 AM] Revenge. Same-line text.
Next line.

[2024/09/29 09:12 PM] Evening walk.
@Mom called.
[2024-10-01 13:45] Lunch
[2024-10-02 06:30:15] Run *
5 km.
[2024/10/03] Date only.
"""


class ImportTests(unittest.TestCase):
    def test_parse(self):
        entries, problems = parse_jrnl(SAMPLE)
        self.assertEqual(len(entries), 5)
        e = entries[0]
        self.assertEqual((e.when, e.title, e.body), (dt.datetime(2024, 9, 29, 8, 39), "Revenge", "Same-line text.\nNext line."))
        self.assertEqual(entries[1].heading, "## 9:12 PM · Evening walk")
        self.assertEqual(entries[2].heading, "## 1:45 PM · Lunch")
        self.assertTrue(entries[3].starred)
        self.assertEqual(entries[3].heading, "## 6:30 AM · Run #starred")
        self.assertEqual(entries[3].when.second, 15)
        self.assertEqual(entries[4].heading, "## Date only")
        self.assertEqual(problems, [])
        self.assertEqual(parse_jrnl("[2024/02/30 10:00 AM] Nope.\n")[0], [])

    def test_import_is_safe_to_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            j = Journal.create(base / "J", cache=base / "cache")
            src = base / "journal.md"
            src.write_text(SAMPLE)
            existing = j.path_for(dt.date(2024, 10, 1))
            existing.parent.mkdir(parents=True, exist_ok=True)
            existing.write_text("My own note.")
            dry = import_jrnl(j, src, dry_run=True)
            self.assertEqual((dry["created"], dry["added_to"]), (3, 1))
            self.assertFalse(j.path_for(dt.date(2024, 9, 29)).exists())
            r = import_jrnl(j, src)
            self.assertEqual((r["created"], r["added_to"]), (3, 1))
            day = j.entry(dt.date(2024, 9, 29)).body
            self.assertTrue(day.startswith("# 20240929\n\n## 8:39 AM · Revenge"), day)
            self.assertNotIn("Todo", day)                                   # no empty template sections
            self.assertIn("My own note.\n\n## From jrnl\n\n## 1:45 PM · Lunch", j.entry(dt.date(2024, 10, 1)).body)
            again = import_jrnl(j, src)
            self.assertEqual((again["created"], again["added_to"], again["skipped"]), (0, 0, 5))
            self.assertEqual(j.entry(dt.date(2024, 9, 29)).body, day)
            j.close()


if __name__ == "__main__":
    unittest.main()
