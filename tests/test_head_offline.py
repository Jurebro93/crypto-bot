"""3.12.: HEAD answers like GET (status and headers), without a body; it was 501."""
import http.client
import os
import tempfile
import threading
import unittest


class Head(unittest.TestCase):
    def test_head_is_get_without_body(self):
        tmp = tempfile.mkdtemp()
        os.environ.setdefault("DB_DIR", tmp)
        import run_ui
        srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        srv.verbose = False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def req(method):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
                c.request(method, "/healthz")
                r = c.getresponse()
                body = r.read()
                c.close()
                return r.status, r.getheader("Content-Length"), body
            g, h = req("GET"), req("HEAD")
            self.assertEqual(g[0], 200)
            self.assertEqual(h[0], 200)
            self.assertEqual(h[1], g[1])
            self.assertEqual(h[2], b"")
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
            c.request("GET", f"/{run_ui.INDEXNOW_KEY}.txt")
            r = c.getresponse()
            self.assertEqual((r.status, r.read().decode()), (200, run_ui.INDEXNOW_KEY))
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
