"""8.12. (revizija 7.12., paket "poslovi", stavka 7; render-2), offline: the circuit breaker in front of Claude.

Since 1.12. every Claude call was answered 401 (key rejected) and the jobs kept asking, about 440 failed calls a day
(the council ~192, the influencers' profile check ~250, each of those after paid X reads). ops/anthropic_api:
a 401 pauses every Claude job for 6 hours, then one try; an answered call closes the breaker by itself; the health
report says it in one line; the council treats Claude as unavailable (notes wait, as with no key) and the profile
check does not read X for a check Claude cannot finish. Nothing here touches the key or the network.

    python3 -m unittest tests.test_poslovi_anthropic_offline
"""
import calendar
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ops import anthropic_api as A  # noqa: E402

T0 = calendar.timegm((2026, 12, 8, 14, 5, 0))
H = 3600


class AuthenticationError(Exception):
    status_code = 401


class BadRequestError(Exception):
    status_code = 400


class RateLimitError(Exception):
    status_code = 429


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Sdk:
    """A stand-in for anthropic.Anthropic(): counts what would have reached the network; `answer` decides how each
    call ends (an exception class to raise, or a value to return)."""

    def __init__(self, answer=AuthenticationError):
        self.answer, self.sent = answer, []
        make = lambda where: (lambda **kw: self._call(where, kw))   # noqa: E731
        self.messages = types.SimpleNamespace(create=make("messages"),
                                              batches=types.SimpleNamespace(create=make("batches")))
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=make("beta")))
        self.api_key = "not-a-real-key"

    def _call(self, where, kw):
        self.sent.append(where)
        if isinstance(self.answer, type) and issubclass(self.answer, Exception):
            raise self.answer("401 invalid x-api-key" if self.answer is AuthenticationError else "x")
        return self.answer


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._state = A.STATE
        A.STATE = os.path.join(self.tmp, "anthropic_prekid.json")
        self.clock = T0
        p = mock.patch("time.time", lambda: self.clock)
        p.start()
        self.addCleanup(p.stop)
        self.env = mock.patch.dict(os.environ, {"ANTHROPIC_PAUSE_H": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.log = io.StringIO()
        self.out = contextlib.redirect_stdout(self.log)
        self.out.__enter__()
        self.addCleanup(lambda: self.out.__exit__(None, None, None))

    def tearDown(self):
        A.STATE = self._state
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ask(self, client, where="messages"):
        """One job's call through the guarded client: "sent" (reached the SDK) or "paused" (stopped before it)."""
        n = len(client._o.sent)
        try:
            (client.beta.messages if where == "beta" else client.messages).create(model="m")
        except A.Pauzirano:
            self.assertEqual(len(client._o.sent), n)
            return "paused"
        except AuthenticationError:
            return "sent"
        return "sent"


class Breaker(Base):
    def test_a_day_of_a_rejected_key(self):
        sdk = Sdk()
        c = A.guard(sdk)
        for k in range(440):                                 # the jobs' 440 tries a day, spread over 24 h
            self.clock = T0 + k * 86400 // 440
            self.ask(c, "beta" if k % 2 else "messages")
        self.assertEqual(len(sdk.sent), 4)                   # before: 440 calls answered 401
        s = A.state()
        self.assertEqual((s["since"], s["n"]), (T0, 4))      # the date of the FIRST rejection stays
        self.assertGreater(A.paused(), 0)

    def test_pause_then_one_try_then_resumes_by_itself(self):
        sdk = Sdk()
        c = A.guard(sdk)
        self.assertEqual(A.paused(), 0)
        self.assertEqual(self.ask(c), "sent")                # the 401 that opens the breaker
        self.assertEqual(A.paused(), 6 * H)
        self.clock = T0 + 5 * H + 3599
        self.assertEqual(self.ask(c), "paused")
        self.clock = T0 + 6 * H                              # the pause is over: one try, rejected again
        self.assertEqual(A.paused(), 0)
        self.assertEqual(self.ask(c), "sent")
        self.assertEqual(self.ask(c), "paused")
        self.assertEqual(A.state()["until"], T0 + 12 * H)
        sdk.answer = {"ok": True}                            # the owner puts a working key in
        self.clock = T0 + 11 * H
        self.assertEqual(self.ask(c), "paused")              # still inside the pause
        self.clock = T0 + 12 * H
        self.assertEqual(c.messages.create(model="m"), {"ok": True})
        self.assertEqual((A.state(), A.paused(), A.health_line()), ({}, 0, None))
        self.assertFalse(os.path.exists(A.STATE))
        self.assertEqual(self.ask(c), "sent")                # and every job goes on
        self.assertEqual(len(sdk.sent), 4)
        self.assertIn("Claude: ključ opet radi (bio odbijen od 8.12.2026. 14:05 UTC)", self.log.getvalue())

    def test_other_errors_neither_open_nor_close(self):
        sdk = Sdk(RateLimitError)
        c = A.guard(sdk)
        for _ in range(3):
            with self.assertRaises(RateLimitError):
                c.messages.create(model="m")
        self.assertEqual((A.state(), len(sdk.sent)), ({}, 3))
        sdk.answer = BadRequestError                         # callers catch the SDK's own class: it comes through
        with self.assertRaises(BadRequestError):
            c.beta.messages.create(model="m")
        self.assertEqual(A.state(), {})
        sdk.answer = AuthenticationError
        self.ask(c)
        self.clock = T0 + 7 * H
        sdk.answer = RateLimitError                          # a try that ends 429 says nothing about the key
        with self.assertRaises(RateLimitError):
            c.messages.create(model="m")
        self.assertEqual(A.state()["since"], T0)

    def test_every_path_under_the_client_is_guarded(self):
        sdk = Sdk({"id": "b1"})
        c = A.guard(sdk)
        self.assertEqual(c.messages.batches.create(requests=[]), {"id": "b1"})
        self.assertEqual(c.api_key, "not-a-real-key")        # plain values are handed back as they are
        self.assertIs(A.guard(c), c)
        A.failed(AuthenticationError("x"))
        for call in (lambda: c.messages.create(), lambda: c.beta.messages.create(),
                     lambda: c.messages.batches.create(requests=[])):
            with self.assertRaises(A.Pauzirano):
                call()
        self.assertEqual(sdk.sent, ["batches"])
        m = mock.MagicMock()                                 # the fakes of the existing tests are MagicMocks
        m.beta.messages.create.return_value = "r"
        A.ok()
        self.assertEqual(A.guard(m).beta.messages.create(x=1), "r")
        m.beta.messages.create.assert_called_once_with(x=1)

    def test_a_start_lets_the_first_call_through_and_keeps_the_date(self):
        sdk = Sdk()
        c = A.guard(sdk)
        self.ask(c)
        self.clock = T0 + H
        self.assertTrue(A.try_now())                         # start.sh: a new key arrives only with a restart
        self.assertEqual((A.paused(), A.state()["since"]), (0, T0))
        self.assertIn("idući poziv je pokušaj", A.health_line())
        self.assertEqual(self.ask(c), "sent")                # still rejected: paused again from now
        self.assertEqual((A.state()["since"], A.state()["until"]), (T0, T0 + 7 * H))
        self.assertFalse(A.try_now(now=T0 + 20 * H))         # nothing to end
        sh = read(os.path.join(ROOT, "start.sh"))
        self.assertRegex(sh, r"(?m)^python3 -m ops\.anthropic_api start \|\| true")

    def test_state_file_broken_or_unwritable_means_not_paused(self):
        with open(A.STATE, "w") as f:
            f.write("{not json")
        self.assertEqual((A.state(), A.paused()), ({}, 0))
        A.STATE = os.path.join(self.tmp, "nema", "mape", "x.json")
        self.assertTrue(A.failed(AuthenticationError("x")))  # cannot be written: the calls go on as before
        self.assertEqual(A.paused(), 0)
        self.assertIsNone(A.health_line())

    def test_pause_length_is_a_setting(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_PAUSE_H": "2"}):
            A.failed(AuthenticationError("x"))
            self.assertEqual(A.paused(), 2 * H)

    def test_nothing_of_the_key_is_read_or_stored(self):
        src = read(os.path.join(ROOT, "ops", "anthropic_api.py"))
        self.assertNotIn("API_KEY", src)
        self.assertNotIn("api_key", src)
        A.failed(AuthenticationError("401 invalid x-api-key sk-ant-secret"))
        self.assertEqual(sorted(json.loads(read(A.STATE))), ["last", "n", "since", "until"])
        self.assertNotIn("sk-ant", self.log.getvalue() + read(A.STATE) + A.health_line())


class Health(Base):
    def test_one_clear_line_while_rejected(self):
        self.assertIsNone(A.health_line())
        A.failed(AuthenticationError("x"))
        self.clock = T0 + 2 * H
        A.failed(AuthenticationError("x"))                   # (a second process's call at the same moment)
        self.assertEqual(A.health_line(), "zdravlje: Anthropic ključ odbijen od 8.12.2026. 14:05 UTC; vijeće "
                                          "pauzirano (odbijenih poziva 2, idući pokušaj oko 22:05 UTC)")

    def test_the_health_report_prints_it(self):
        from ops import disk, health
        with mock.patch.object(disk, "DATA_DIR", self.tmp), mock.patch("ops.dbs.files", lambda: []):
            health.line()
            self.assertNotIn("Anthropic", self.log.getvalue())
            A.failed(AuthenticationError("x"), log=None)
            health.line()
        lines = [ln for ln in self.log.getvalue().splitlines() if "Anthropic" in ln]
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("zdravlje: Anthropic ključ odbijen od 8.12.2026. 14:05 UTC; vijeće pauzirano"))

    def test_status_command(self):
        self.assertEqual(A.main(["status"]), 0)
        self.assertIn("Claude: ključ nije odbijen", self.log.getvalue())
        A.failed(AuthenticationError("x"), log=None)
        A.main([])
        self.assertIn("vijeće pauzirano", self.log.getvalue())
        self.assertEqual(A.main(["start"]), 0)
        self.assertEqual(A.paused(), 0)


class Callers(Base):
    def test_every_claude_client_in_the_code_goes_through_the_breaker(self):
        out = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        made = []
        for rel in out.split():
            if rel.startswith("tests/") or rel.startswith("audit/"):
                continue
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                for i, ln in enumerate(f, 1):
                    if re.search(r"\banthropic\.Anthropic\(", ln) and not ln.lstrip().startswith("#"):
                        made.append((rel, i, "anthropic_api.guard(anthropic.Anthropic(" in ln))
        self.assertEqual(sorted({m[0] for m in made}),
                         ["corr/ai.py", "kol/discover.py", "learn/detektiv.py", "learn/postai.py", "report/ai.py",
                          "ui/i18n.py", "vijece/kriticari.py"])
        self.assertEqual([m for m in made if not m[2]], [])

    def fake_sdk(self, answer):
        sdk = Sdk(answer)
        mod = types.ModuleType("anthropic")
        mod.Anthropic = lambda **kw: sdk
        mod.BadRequestError, mod.AuthenticationError = BadRequestError, AuthenticationError
        return mod, sdk

    def test_council_one_rejected_call_then_claude_is_unavailable_and_notes_wait(self):
        from vijece import kriticari
        mod, sdk = self.fake_sdk(AuthenticationError)
        with mock.patch.dict(sys.modules, {"anthropic": mod}), \
                mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-x"}):
            self.assertIsNone(kriticari.nedostupan(None, "claude"))
            with self.assertRaises(kriticari.Greska) as e:                     # the call that is answered 401
                kriticari._claude_call("sustav", "tekst", kriticari.SCHEMA, 100)
            self.assertIn("AuthenticationError", str(e.exception))
            self.assertEqual(sdk.sent, ["beta"])
            # from now on the member is unavailable (the council's own rule for it: said once a day, notes wait)
            self.assertEqual(kriticari.nedostupan(None, "claude"), "ključ odbijen, pozivi pauzirani")
            with mock.patch.object(kriticari, "_claude_call") as call:
                with self.assertRaises(kriticari.Nedostupan):
                    kriticari.pitaj(None, "claude", "s", "t", kriticari.SCHEMA, "vijece_ocjena", 100, T0)
                call.assert_not_called()
            with self.assertRaises(kriticari.Greska) as e:                     # a direct call is stopped too
                kriticari._claude_call("sustav", "tekst", kriticari.SCHEMA, 100)
            self.assertIn("Pauzirano", str(e.exception))
            self.assertEqual(sdk.sent, ["beta"])                               # before: one 401 per pass, ~192 a day
            self.clock = T0 + 6 * H                                            # the pause is over: asked again
            self.assertIsNone(kriticari.nedostupan(None, "claude"))

    def test_council_with_a_working_key_is_untouched(self):
        from vijece import kriticari
        resp = types.SimpleNamespace(
            stop_reason="end_turn", model="claude-x", usage=types.SimpleNamespace(input_tokens=10, output_tokens=5),
            content=[types.SimpleNamespace(type="text", text=json.dumps({"verdict": "slazem"}))])
        mod, sdk = self.fake_sdk(resp)
        with mock.patch.dict(sys.modules, {"anthropic": mod}), \
                mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-x"}):
            res = kriticari._claude_call("sustav", "tekst", kriticari.SCHEMA, 100)
        self.assertEqual((res["data"], sdk.sent, A.state()), ({"verdict": "slazem"}, ["beta"], {}))

    def test_profile_check_stops_reading_x_when_the_key_is_rejected(self):
        from kol import discover, store
        cfg = json.loads(read(os.path.join(ROOT, "kol", "config.json")))
        now = 1793500000
        self.clock = now
        con = store.connect(os.path.join(self.tmp, "kol.db"))
        for i in range(5):
            con.execute("INSERT INTO kols (handle, score, stats) VALUES (?,?,?)", (f"kol{i}", 90, "{}"))
            con.execute("INSERT INTO calls (tweet_id, handle, token, ts, kind, text) VALUES (?,?,?,?,?,?)",
                        (f"t{i}", f"kol{i}", "Tok1111111111111111111111111111111111111pump", now - 86400, "call", "x"))
        x_reads = []

        def get(url, params):
            x_reads.append(url)
            if "user/info" in url:
                return {"status": "success", "data": {"name": "N", "description": "d", "createdAt": "2019-01-01",
                                                      "followers": 900, "pinnedTweetIds": []}}
            return {"tweets": []}
        sdk = Sdk(AuthenticationError)
        self.assertGreaterEqual(len(discover.audit_targets(con, cfg, now)), 5)
        with mock.patch("usage.meter.record"):
            n = discover.audit(con, cfg, client=A.guard(sdk), get=get, now=now)
            self.assertEqual((n, len(sdk.sent)), (0, 1))     # one rejected call, not one per account (5 a round)
            self.assertEqual(len([u for u in x_reads if "user/info" in u]), 1)   # before: 5 paid profile reads
            x_reads.clear()
            self.clock = now + 1200                          # the next rounds inside the pause: nothing is read
            self.assertEqual(discover.audit(con, cfg, client=A.guard(sdk), get=get, now=now + 1200), 0)
            self.assertEqual((x_reads, len(sdk.sent)), ([], 1))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM audits").fetchone()[0], 0)   # the accounts stay due
        con.close()


if __name__ == "__main__":
    unittest.main()
