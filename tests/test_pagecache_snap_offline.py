"""Warmed pages are saved to disk and served at once after a restart (empty memory), then rebuilt in the background;
a POST (clear) makes older snapshots unusable."""
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import pagecache  # noqa: E402


class Snap(unittest.TestCase):
    def setUp(self):
        self.saved = (pagecache.SNAP_DIR, set(pagecache._snap_paths), pagecache._cleared_at)
        pagecache.SNAP_DIR = tempfile.mkdtemp()
        pagecache._snap_paths.clear()
        pagecache._snap_paths.add("/pregled")
        pagecache._cleared_at = 0.0
        pagecache._store.clear()

    def tearDown(self):
        pagecache.SNAP_DIR, paths, pagecache._cleared_at = self.saved
        pagecache._snap_paths.clear()
        pagecache._snap_paths.update(paths)
        pagecache._store.clear()

    def test_served_from_disk_after_restart_then_refreshed(self):
        key = ("/pregled", "", None)
        pagecache.get(key, lambda: (200, b"<p>v1</p>" * 300))
        self.assertTrue(os.listdir(pagecache.SNAP_DIR))
        pagecache._store.clear()                      # "deploy": memory empty
        done = threading.Event()

        def slow():
            done.set()
            return 200, b"<p>v2</p>" * 300
        t0 = time.time()
        code, raw, gz = pagecache.get(key, slow)
        self.assertLess(time.time() - t0, 1)
        import gzip
        self.assertIn(b"v1", raw or gzip.decompress(gz))
        self.assertTrue(done.wait(5))                 # rebuilt in the background

    def test_a_copy_from_before_a_switch_went_off_is_never_served(self):
        """29.12.: the pages hold the bets closed by force (silom/); with its switch off no copy made with them comes back, and with it on nothing is thrown away."""
        from makrosit import izvori
        key = ("/pregled", "", None)
        with mock.patch("silom.prikaz", return_value=True):
            pagecache.get(key, lambda: (200, b"<p>s karticom</p>" * 300))
            self.assertIn(os.sep + izvori.otisak() + os.sep, pagecache._snap_file(key))       # the folder every copy lies in today
        pagecache._store.clear()
        self.assertIsNotNone(pagecache._load_snap(key))
        with mock.patch("silom.prikaz", return_value=False):
            self.assertIsNone(pagecache._load_snap(key, stale_ok=True))

    def test_a_page_without_its_end_is_neither_kept_nor_served(self):
        """30.12., seen on the live server after a start: a stored page that stopped in the middle. The last whole one is answered instead, and the log says where it stopped."""
        import contextlib
        import gzip
        import io
        cijela, pola = b"<main>" + b"<p>a</p>" * 300 + b"</main></html>", b"<main>" + b"<p>b</p>" * 300
        key, citaj = ("/pregled", "", None), lambda r: r[1] or gzip.decompress(r[2])   # noqa: E731
        with contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(citaj(pagecache.get(key, lambda: (200, cijela))), cijela)
            self.assertEqual(gzip.decompress(pagecache._build(key, lambda: (200, pola))[3]), cijela)       # the old copy goes on
            self.assertEqual(gzip.decompress(pagecache._load_snap(key)[3]), cijela)
            self.assertIn("stranica /pregled bez kraja", log.getvalue())
            with open(pagecache._snap_file(key), "wb") as f:                                               # one that lies on the disk from before
                f.write(gzip.compress(pola))
            pagecache._store.clear()
            self.assertIsNone(pagecache._load_snap(key))
            self.assertEqual(citaj(pagecache.get(key, lambda: (200, pola))), pola)                          # nothing else there: better half a page than none, but it is not kept
            self.assertEqual((pagecache._store.get(key), pagecache._load_snap(key)), (None, None))
        for bez in (b"{}", b"<p>dio</p>", b"<h1>x</h1>"):                                                  # an answer that is no page has no end to miss
            self.assertTrue(pagecache._cijela(bez))

    def test_not_saved_for_query_or_other_pages(self):
        pagecache.get(("/pregled", "x=1", None), lambda: (200, b"a"))
        pagecache.get(("/kol", "", None), lambda: (200, b"a"))
        self.assertEqual(os.listdir(pagecache.SNAP_DIR), [])

    def test_clear_serves_snapshot_at_once_and_refreshes(self):
        """9.11. 19:05: after a POST's clear() the saved copy is served at once (stale) and rebuilt in the background,
        instead of the visitor waiting for the build (60 s+ behind the heavy lock)."""
        import gzip
        key = ("/pregled", "", None)
        pagecache.get(key, lambda: (200, b"old"))
        time.sleep(0.01)
        pagecache.clear()
        code, raw, gz = pagecache.get(key, lambda: (200, b"new"))
        self.assertEqual(raw or gzip.decompress(gz), b"old")      # at once, from disk
        for _ in range(200):                                        # the background refresh brings the new one
            time.sleep(0.01)
            with pagecache._lock:
                hit = pagecache._store.get(key)
            if hit and gzip.decompress(hit[3]) == b"new":
                break
        self.assertEqual(gzip.decompress(hit[3]), b"new")


if __name__ == "__main__":
    unittest.main()


class SnapshotAfterClearTest(unittest.TestCase):
    """9.11. 18:08: a POST's clear() made the saved copy 'out of date' while the KOL round held the heavy lock, so
    Pregled was a 503 for 20 min. The last-copy fallback may serve a copy from before the clear (stale_ok)."""

    def setUp(self):
        import tempfile
        from ui import pagecache
        self.pagecache = pagecache
        self.saved = (pagecache.SNAP_DIR, set(pagecache._snap_paths), pagecache._cleared_at)
        self.tmp = tempfile.mkdtemp()
        pagecache.SNAP_DIR = self.tmp
        pagecache._snap_paths.add("/probna")   # not /pregled: a background render from an earlier test may still write it
        pagecache._cleared_at = 0.0

    def tearDown(self):
        import shutil
        pc = self.pagecache
        pc.SNAP_DIR, paths, pc._cleared_at = self.saved
        pc._snap_paths.clear()
        pc._snap_paths.update(paths)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_stale_ok_serves_copy_from_before_clear(self):
        import gzip
        import time
        pc = self.pagecache
        key = ("/probna", "", None)
        pc._save_snap(key, gzip.compress(b"<html>kopija</html>"))
        self.assertIsNotNone(pc._load_snap(key))
        pc._cleared_at = time.time() + 1      # a POST after the save
        self.assertIsNone(pc._load_snap(key))                  # the normal path waits for a fresh build
        snap = pc._load_snap(key, stale_ok=True)               # the last-copy fallback does not
        self.assertEqual(gzip.decompress(snap[3]), b"<html>kopija</html>")
