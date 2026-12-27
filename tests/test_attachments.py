import datetime as dt
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from station.attachments import Attachments
from station.journal import Journal
from station.server import make_server

D = dt.date(2026, 12, 26)


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "photo.jpg").write_bytes(b"\xff\xd8 not really a jpeg")
        (self.base / "notes.pdf").write_bytes(b"%PDF")

    def tearDown(self):
        self.tmp.cleanup()

    def journal(self, in_vault: bool) -> Journal:
        j = Journal.create(self.base / "Station", cache=self.base / "cache")
        if in_vault:
            vault = self.base / "Vault"
            (vault / ".obsidian").mkdir(parents=True)
            j.set_layout(str(vault / "Daily"), "YYYY/MM/YYYYMMDD")
        return j

    def test_in_a_vault(self):
        j = self.journal(True)
        a = Attachments(j)
        ref = a.add_path(D, self.base / "photo.jpg")
        self.assertEqual(ref, "[[attachments/2026/12/photo.jpg]]")
        self.assertTrue((self.base / "Vault/attachments/2026/12/photo.jpg").exists())
        again = a.add_path(D, self.base / "photo.jpg")                      # never overwrites
        self.assertEqual(again, "[[attachments/2026/12/photo 2.jpg]]")
        self.assertEqual(a.link_text(ref), "![[attachments/2026/12/photo.jpg]]")
        info = a.info(ref)
        self.assertTrue(info["image"] and info["exists"])
        j.log("attachments", [ref], D)
        text = j.path_for(D).read_text()
        self.assertIn("attachments:\n- '[[attachments/2026/12/photo.jpg]]'", text)
        self.assertEqual(a.resolve("[[photo.jpg]]"), (self.base / "Vault/attachments/2026/12/photo.jpg").resolve())
        j.close()

    def test_outside_a_vault(self):
        j = self.journal(False)
        a = Attachments(j)
        ref = a.add_path(D, self.base / "notes.pdf")
        self.assertEqual(ref, "attachments/2026/12/notes.pdf")
        self.assertTrue(a.link_text(ref).startswith("[notes](file:///"))
        self.assertFalse(a.info(ref)["image"])
        # References can't reach outside the journal.
        self.assertIsNone(a.resolve("../photo.jpg"))
        self.assertIsNone(a.resolve("/etc/passwd"))
        j.close()

    def test_upload_and_serve(self):
        j = self.journal(False)
        srv = make_server(j)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        def req(method, path, body=b"", headers=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request(method, path, body=body, headers={"Host": f"127.0.0.1:{port}", **(headers or {})})
            r = c.getresponse(); data = r.read(); c.close()
            return r.status, data
        st, data = req("POST", f"/api/attach/{D}", b"\x89PNG data",
                       {"X-Station-Token": srv.token, "X-Filename": "My%20Picture.png"})
        self.assertEqual(st, 200)
        ref = json.loads(data)["ref"]
        self.assertEqual(ref, "attachments/2026/12/My Picture.png")
        from urllib.parse import quote
        st, body = req("GET", f"/files?t={srv.token}&ref={quote(ref)}")
        self.assertEqual((st, body), (200, b"\x89PNG data"))
        self.assertEqual(req("GET", f"/files?t=wrong&ref={quote(ref)}")[0], 403)
        self.assertEqual(req("GET", f"/files?t={srv.token}&ref={quote('/etc/passwd')}")[0], 404)
        st, data = req("POST", "/api/attach-path", json.dumps({"date": str(D), "path": (self.base / "notes.pdf").as_uri()}).encode(),
                       {"X-Station-Token": srv.token, "Content-Type": "application/json"})
        self.assertEqual(json.loads(data)["ref"], "attachments/2026/12/notes.pdf")
        srv.shutdown(); srv.server_close(); j.close()


if __name__ == "__main__":
    unittest.main()
