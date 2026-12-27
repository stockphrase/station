import datetime as dt
import tempfile
import unittest
from pathlib import Path

from station.dashboard import dashboard, goal_progress, tracker_detail
from station.entries import Entry
from station.journal import Journal
from station.trackers import Tracker, TrackerError

WED = dt.date(2026, 12, 23)       # a Wednesday; Monday the 21st starts its week


class GoalDefinitionTests(unittest.TestCase):
    def tracker(self, **kw):
        return Tracker.from_dict({"id": "coffee", "name": "Coffee", "type": "counter", **kw})

    def test_a_goal_is_kept_and_written_back(self):
        t = self.tracker(goal={"at_most": 6, "per": "week"})
        self.assertEqual(t.goal, {"at_most": 6, "per": "week"})
        self.assertEqual(t.to_dict()["goal"], {"at_most": 6, "per": "week"})
        self.assertNotIn("goal", self.tracker().to_dict())             # none by default

    def test_bad_goals_are_refused(self):
        for goal in [{"at_least": 4}, {"at_least": 4, "at_most": 6, "per": "week"}, {"per": "week"},
                     {"at_least": 0, "per": "week"}, {"at_least": "lots", "per": "week"},
                     {"at_least": 4, "per": "year"}, {"at_least": 4, "per": "daily"}, {"at_least": True, "per": "week"}, "4 a week"]:
            with self.assertRaises(TrackerError, msg=str(goal)):
                self.tracker(goal=goal)
        self.tracker(goal={"at_most": 3, "per": "day"})
        self.tracker(goal={"at_most": 0, "per": "month"})              # "none at all" is a fine limit

    def test_only_countable_trackers_have_goals(self):
        with self.assertRaises(TrackerError):
            Tracker.from_dict({"id": "mood", "type": "scale", "min": 1, "max": 10,
                               "goal": {"at_least": 4, "per": "week"}})


class GoalProgressTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.j = Journal.create(base / "J", cache=base / "cache")
        # Mon 21 .. Sat 26 December, and Sunday 6 December
        for day, coffee, ran in [(6, 5, False), (21, 1, True), (22, 2, True), (23, 3, False),
                                 (24, 4, True), (26, 9, True)]:
            d = dt.date(2026, 12, day)
            meta = {"date": d, "coffee": coffee}
            if ran:
                meta["exercise"] = [{"type": "run", "duration": 30}]
            self.j.save(Entry(date=d, meta=meta, body="words here now"))
        self.j.sync()

    def tearDown(self):
        self.j.close()
        self.tmp.cleanup()

    def goal(self, tid, goal, today=WED):
        self.j.tracker(tid).goal = goal
        return goal_progress(self.j, self.j.tracker(tid), today)

    def test_a_counter_adds_up_this_week_only(self):
        g = self.goal("coffee", {"at_most": 6, "per": "week"})
        self.assertEqual((g["done"], g["target"], g["state"]), (6, 6, "ok"))      # 1+2+3; the 24th and 26th aren't yet
        self.assertEqual(g["text"], "6 of 6 max this week")
        self.assertEqual(self.goal("coffee", {"at_most": 5, "per": "week"})["state"], "over")

    def test_days_are_counted_for_sessions(self):
        g = self.goal("exercise", {"at_least": 4, "per": "week"})
        self.assertEqual((g["done"], g["state"], g["text"]), (2, "open", "2 of 4 this week"))
        g = self.goal("exercise", {"at_least": 4, "per": "week"}, today=dt.date(2026, 12, 26))
        self.assertEqual((g["done"], g["state"]), (4, "met"))

    def test_a_day_goal_is_about_today_only(self):
        g = self.goal("coffee", {"at_most": 2, "per": "day"})
        self.assertEqual((g["done"], g["state"], g["text"]), (3, "over", "3 of 2 max today"))
        g = self.goal("exercise", {"at_least": 1, "per": "day"})
        self.assertEqual((g["done"], g["state"], g["text"]), (0, "open", "0 of 1 today"))     # nothing logged on the 23rd
        g = self.goal("exercise", {"at_least": 1, "per": "day"}, today=dt.date(2026, 12, 24))
        self.assertEqual((g["done"], g["state"]), (1, "met"))

    def test_a_month_runs_from_the_first(self):
        g = self.goal("coffee", {"at_most": 40, "per": "month"})
        self.assertEqual((g["done"], g["text"]), (1 + 2 + 3 + 5, "11 of 40 max this month"))   # the 6th counts

    def test_weeks_start_on_the_day_chosen_in_settings(self):
        self.j.set_setting("week_start", "sunday")        # the week is Sun 20 .. Sat 26
        self.assertEqual(self.goal("coffee", {"at_most": 99, "per": "week"})["done"], 6)
        self.j.set_setting("week_start", "wednesday")     # the week is Wed 23 .. Tue 29
        self.assertEqual(self.goal("coffee", {"at_most": 99, "per": "week"})["done"], 3)

    def test_no_goal_no_progress(self):
        self.assertIsNone(goal_progress(self.j, self.j.tracker("coffee"), WED))

    def test_tiles_and_full_views_carry_the_goal(self):
        self.j.tracker("exercise").goal = {"at_least": 4, "per": "week"}
        tiles = {t["id"]: t for t in dashboard(self.j, WED, WED, WED)["tiles"]}
        self.assertEqual(tiles["exercise"]["goal"]["text"], "2 of 4 this week")
        self.assertNotIn("goal", tiles["coffee"])
        self.assertEqual(tracker_detail(self.j, "exercise", WED, WED, WED)["goal"]["done"], 2)


if __name__ == "__main__":
    unittest.main()
