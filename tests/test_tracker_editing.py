import datetime as dt
import tempfile
import time
import unittest
from pathlib import Path

from station.entries import EntryError
from station.journal import Journal
from station.trackers import TrackerError

D = dt.date(2026, 12, 25)


class TrackerEditingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.j = Journal.create(base / "J", cache=base / "cache")
        for i in range(3):
            self.j.log("exercise", {"type": "run", "duration": 30, "notes": "ok"}, D - dt.timedelta(days=i))
            self.j.log("coffee", 2, D - dt.timedelta(days=i))

    def tearDown(self):
        self.j.close()
        self.tmp.cleanup()

    def test_add_new_tracker(self):
        self.j.save_tracker({"id": "sleep", "name": "Sleep", "type": "number", "unit": "hours"})
        self.assertEqual(self.j.trackers.ids[-1], "sleep")
        self.j.log("sleep", "7.5", D)
        self.assertEqual(self.j.entry(D).get("sleep"), 7.5)
        with self.assertRaises(TrackerError):
            self.j.save_tracker({"id": "sleep", "name": "Again", "type": "checkbox"})

    def test_edit_rename_and_fields(self):
        data = self.j.tracker("exercise").to_dict()
        data["id"] = "workout"
        data["label"] = "Workout"
        data["fields"][0]["options"].append("hike")
        for f in data["fields"]:
            if f["id"] == "notes":
                f["id"] = "comment"
        r = self.j.save_tracker(data, "exercise", {"notes": "comment"})
        self.assertEqual(r["changed"], 3)
        e = self.j.entry(D)
        self.assertNotIn("exercise", e.meta)
        self.assertEqual(e.get("workout"), [{"type": "run", "duration": 30, "comment": "ok"}])
        self.assertIn("hike", self.j.tracker("workout").fields[0].options)
        self.assertEqual(self.j.trackers.ids.index("workout"), 2)   # kept its place

    def test_merge_a_field_found_only_in_notes(self):
        p = self.j.path_for(D)
        p.write_text(p.read_text().replace("notes: ok", "notes: ok\n  focus: hills"))
        p2 = self.j.path_for(D - dt.timedelta(days=1))
        p2.write_text(p2.read_text().replace("  notes: ok\n", "  focus: legs\n"))
        self.j.sync()
        data = self.j.tracker("exercise").to_dict()
        r = self.j.save_tracker(data, "exercise", {"focus": "notes"})
        self.assertEqual(r["changed"], 2)
        self.assertEqual(self.j.entry(D).get("exercise")[0]["notes"], "ok · hills")
        self.assertEqual(self.j.entry(D - dt.timedelta(days=1)).get("exercise")[0]["notes"], "legs")
        dup = self.j.tracker("exercise").to_dict()
        dup["fields"].append({"id": "notes", "type": "text"})
        with self.assertRaises(TrackerError):
            self.j.save_tracker(dup, "exercise")

    def test_type_change_refused(self):
        data = self.j.tracker("coffee").to_dict()
        data["type"] = "checkbox"
        with self.assertRaises(TrackerError):
            self.j.save_tracker(data, "coffee")

    def test_rename_is_all_or_nothing(self):
        # One entry already has the new name, so nothing may change at all.
        p = self.j.path_for(D - dt.timedelta(days=2))
        p.write_text(p.read_text().replace("coffee: 2", "coffee: 2\ncaffeine: 1"))
        self.j.sync()
        data = self.j.tracker("coffee").to_dict()
        data["id"] = "caffeine"
        with self.assertRaises(EntryError):
            self.j.save_tracker(data, "coffee")
        self.assertIn("coffee: 2", self.j.path_for(D).read_text())
        self.assertIsNotNone(self.j.trackers.get("coffee"))

    def test_reorder(self):
        ids = self.j.trackers.ids
        self.j.reorder_trackers(list(reversed(ids)))
        self.assertEqual(self.j.trackers.ids, list(reversed(ids)))
        with self.assertRaises(TrackerError):
            self.j.reorder_trackers(ids[:-1])

    def test_hand_edits_are_picked_up_and_mistakes_survived(self):
        self.j.refresh_trackers()
        f = self.j.trackers_file
        time.sleep(0.01)
        f.write_text(f.read_text().replace("name: Coffee", "name: Espresso"))
        self.assertIsNone(self.j.refresh_trackers())
        self.assertEqual(self.j.tracker("coffee").name, "Espresso")
        time.sleep(0.01)
        f.write_text(f.read_text().replace("type: counter", "type: countre", 1))
        err = self.j.refresh_trackers()
        self.assertIn("last good version", err)
        self.assertEqual(self.j.tracker("coffee").type, "counter")


if __name__ == "__main__":
    unittest.main()
