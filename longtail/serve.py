"""A local server for the Graduation Survival Tracker pages only (the judge path: no key, no MemeSonar web app).

  python3 run_longtail.py serve --dir longtail_sample     # http://127.0.0.1:8765/graduation-survival

It serves the three tracker pages through ui/longtailpub.public_route, the token check page (ui/ltcheck, English and
Croatian) and the two data files (longtail/lt2), and nothing else: no trading module, no loop, no job. The pages read
the database read-only; the only file written is longtailpub's own small cache file next to the database. Every page
carries the same X-Robots-Tag as on memesonar.app.
"""
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

HOME = "/graduation-survival"
PAGES = ("/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "/graduation-survival/api-usage")
ROBOTS = "noindex, follow"   # run_ui.py sends the same for these three paths (longtailpub.is_public)
SITE = "https://memesonar.app"


def _not_found():
    from ui import ltcheck
    # 14.12. (clean-clone run): the message named three pages while the server also answers the token check
    links = "\n".join("  " + p for p in PAGES + tuple(ltcheck.PATHS.values()))
    return (f"Not found. This local server serves only the Graduation Survival Tracker pages:\n{links}\n"
            f"The rest of MemeSonar is at {SITE}\n").encode()


class Handler(BaseHTTPRequestHandler):
    server_version = "longtail-serve"

    def do_GET(self):
        self._answer(head=False)

    def do_HEAD(self):
        self._answer(head=True)

    def do_POST(self):
        """Only the token check's form (ui/ltcheck) posts; every other path is 404."""
        self._head = False
        path = urlsplit(self.path).path
        if len(path) > 1:
            path = path.rstrip("/")
        from ui import ltcheck
        if not ltcheck.is_path(path):
            return self._send(404, _not_found(), "text/plain; charset=utf-8")
        try:
            n = max(0, int(self.headers.get("Content-Length") or 0))
        except ValueError:
            n = 0
        form = dict(parse_qsl(self.rfile.read(min(n, 20_000)).decode("utf-8", "replace")))
        return self._check("POST", path, {}, form)

    def _check(self, method, path, qs, form):
        """8.12. (HK-PLUS-PROVJERA): the page "Check a graduated token", noindex, nofollow, no-store, like run_ui."""
        from ui import ltcheck
        code, body = ltcheck.handle(method, path, qs, form, self.client_address[0],
                                    self.headers.get("User-Agent") or "", "hr" if path.startswith("/hr/") else "en")
        return self._send(code, body, "text/html; charset=utf-8", robots="noindex, nofollow", no_store=True)

    def _data(self, path):
        """9.12. (LT2): the two public data files from the pages' cached summary; noindex, nofollow, with the same
        per-visitor limit as on memesonar.app."""
        from longtail import lt2

        def summary():
            from ui import longtailpub
            return longtailpub.summary()
        code, body, headers = lt2.data_answer(path, self.client_address[0], summary)
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not self._head:
            self.wfile.write(body)

    def _send(self, code, body, ctype, location=None, robots=ROBOTS, no_store=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Robots-Tag", robots)
        if no_store:
            self.send_header("Cache-Control", "no-store")
        if location:
            self.send_header("Location", location)
        self.end_headers()
        if not self._head:
            self.wfile.write(body)

    def _answer(self, head):
        self._head = head
        path = urlsplit(self.path).path
        if len(path) > 1:
            path = path.rstrip("/")
        if path in ("", "/"):
            return self._send(302, b"", "text/plain; charset=utf-8", location=HOME)
        from longtail import lt2
        if path in lt2.DATA_PATHS:   # 9.12. (LT2): data.json and survival.csv, the same answer as on memesonar.app
            return self._data(path)
        from ui import ltcheck
        if ltcheck.is_path(path):   # the token check: ?token= / ?pool= are our own links, the form is a POST
            # a HEAD request never starts a live check (like run_ui): it gets the empty form's headers
            qs = {} if head else dict(parse_qsl(urlsplit(self.path).query))
            return self._check("GET", path, qs, None)
        from ui import longtailpub
        fn = longtailpub.public_route(path)
        if fn is None:
            return self._send(404, _not_found(), "text/plain; charset=utf-8")
        try:
            body = fn()
        except Exception as e:  # noqa: BLE001  one bad render must not stop the server
            self.log_message("render error: %s", f"{type(e).__name__}: {e}"[:200])
            return self._send(500, b"The page could not be rendered.\n", "text/plain; charset=utf-8")
        return self._send(200, body.encode() if isinstance(body, str) else body, "text/html; charset=utf-8")


def make_server(port=8765, host="127.0.0.1", db=None):
    """The server, not yet serving (tests start it in a thread). `db` points the pages at that database."""
    if db:
        os.environ["LONGTAIL_DB"] = os.path.abspath(db)
        from ui import longtailpub
        longtailpub.drop_cache()
    return ThreadingHTTPServer((host, port), Handler)


def serve(port=8765, host="127.0.0.1", db=None):
    srv = make_server(port, host, db)
    h, p = srv.server_address[:2]
    print(f"Graduation Survival Tracker: http://{h}:{p}{HOME}  (Ctrl+C stops)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
