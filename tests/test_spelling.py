import tempfile
import unittest
from pathlib import Path

from station import spelling


@unittest.skipUnless("en_US" in spelling.available(), "no en_US dictionary on this computer")
class SpellingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = spelling.load("en_US")

    def test_checking(self):
        for w in ["walked", "Walked", "WALKED", "tries", "tried", "doesn't", "don’t", "Paris",
                  "well-being", "unhappiness", "trees'", "2026", "a"]:
            self.assertTrue(self.d.check(w), w)
        for w in ["teh", "definately", "paris", "recieve", "journl"]:
            self.assertFalse(self.d.check(w), w)

    def test_suggestions(self):
        self.assertEqual(self.d.suggest("teh")[0], "the")
        self.assertEqual(self.d.suggest("journl")[0], "journal")
        self.assertEqual(self.d.suggest("definately")[0], "definitely")
        self.assertEqual(self.d.suggest("Thier")[0], "Their")
        self.assertIn("of the", self.d.suggest("ofthe"))

    def test_personal_dictionary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spelling.add_personal(root, "Saoirse")
            spelling.add_personal(root, "Saoirse")
            self.assertEqual(spelling.personal_words(root) - spelling.BUILTIN, {"Saoirse"})
            self.assertIn("Todo", spelling.personal_words(root))
            self.assertTrue(self.d.check("Saoirse", spelling.personal_words(root)))
            with self.assertRaises(ValueError):
                spelling.add_personal(root, "two words")


if __name__ == "__main__":
    unittest.main()
