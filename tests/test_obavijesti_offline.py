"""Notices for the owner (ui/obavijesti) and the bot hint on /zahtjevi (ui/robot). No network: every sender is replaced."""
import contextlib
import io
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from league import members, profiles, roles, store  # noqa: E402
from report import mail  # noqa: E402
from ui import cijene, landing, obavijesti as ob, register, robot  # noqa: E402

MAIL = {"REPORT_EMAIL_TO": "vlasnik@example.com, drugi@example.com", "SMTP_USER": "bot@example.com",
        "SMTP_PASSWORD": "x" * 16}
TG = {"TELEGRAM_BOT_TOKEN": "111:tajnitoken", "TELEGRAM_CHAT_ID": "42"}
CLEAR = ("REPORT_EMAIL_TO", "SMTP_USER", "SMTP_PASSWORD", "RESEND_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
         "UI_ADMINS", "TRADE_OWNER")
T0 = 1_790_000_000


class Baza(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for k in CLEAR:
            os.environ.pop(k, None)
        old = store.DB
        store.DB = os.path.join(tempfile.mkdtemp(), "league.db")
        self.addCleanup(setattr, store, "DB", old)
        landing._IPS.clear()
        cijene._IPS.clear()
        profiles.reset_cache()
        roles.reset_cache()
        self.mails, self.tgs, self.logs = [], [], []
        p = mock.patch.dict(ob.SEND, mail=lambda *a: self.mails.append(a), tg=lambda *a: self.tgs.append(a))
        p.start()
        self.addCleanup(p.stop)

    def zahtjev(self, i=0, **kw):
        f = {"name": f"Ana{i}", "contact": f"ana{i}@example.com", "interest": "midcap tokeni"}
        self.assertEqual(landing.submit({**f, **kw}, f"10.0.{i // 250}.{i % 250}"), (True, None))

    def ceka(self):
        con = ob.connect()
        try:
            return con.execute("SELECT COUNT(*) FROM obavijesti WHERE done_ts IS NULL").fetchone()[0]
        finally:
            con.close()

    def pas(self, now=T0):
        return ob.prolaz(now, self.logs.append)


class Red(Baza):
    def test_every_kind_is_queued_once_and_nothing_is_sent_in_the_request(self):
        os.environ.update(MAIL)
        self.zahtjev()
        self.zahtjev()                                             # the same open request again: no second line
        landing.submit({"name": "Bot", "contact": "b@example.com", "web": "x"}, "1.1.1.1")   # honeypot
        form = {"plan": "pro", "email": "iva@example.com", "name": "Iva", "consent": "1"}
        cijene.submit(form, "2.2.2.2")
        cijene.submit(form, "2.2.2.2")
        con = members.connect()
        tok = members.standing(con, "Jure")
        con.close()
        self.assertEqual(register.post({"k": tok, "name": "Marko", "email": "marko@example.com", "pw": "tajna12tajna",
                                        "pw2": "tajna12tajna"}, []), ("Marko", None))
        self.assertEqual((self.mails, self.ceka()), ([], 3))
        self.pas()
        self.assertEqual((len(self.mails), self.ceka()), (1, 0))   # three waiting = one grouped mail
        for s in ("ana0@example.com", "iva@example.com", "marko@example.com", "nova registracija", "Pro mjesečno"):
            self.assertIn(s, self.mails[0][2])
        self.assertEqual(self.pas(T0 + 60), 0)                     # sent once

    def test_without_a_channel_all_waits_then_one_summary(self):
        for i in range(12):
            self.zahtjev(i)
        self.assertEqual((self.pas(), self.ceka()), (0, 12))
        os.environ.update(MAIL)
        self.pas(T0 + 60)
        self.assertEqual((len(self.mails), self.ceka()), (1, 0))
        self.assertIn("12", self.mails[0][0])

    def test_one_request_in_full(self):
        os.environ.update(MAIL, APP_URL="https://app.example.com")
        self.zahtjev(name="Ana <b>", interest="<script>x</script> vidi https://zlo.example.com/a")
        self.pas()
        subject, html, text = self.mails[0]
        self.assertIn("zahtjev za pristup", subject)
        self.assertNotIn("<script>", html)
        self.assertIn("Ana &lt;b&gt;", html)
        self.assertNotIn("zlo.example.com", html + text)           # a stranger's link never lands in the mailbox
        for s in ("ana0@example.com", "https://app.example.com/zahtjevi", "izgleda kao robot: u tekstu je poveznica",
                  "Zahtjeva koji čekaju odgovor: 1."):
            self.assertIn(s, text)

    def test_no_header_injection(self):
        self.assertEqual(ob.red("a\r\nBcc: x@example.com\u2028b\x00c"), "a Bcc: x@example.com b c")
        item = {"kind": "zahtjev", "ime": "Ana\r\nBcc: x@example.com", "kontakt": "a@example.com\nX: 1", "zanima": "",
                "ts": T0, "razlozi": []}
        self.assertNotRegex(ob.sastavi([item])[0], r"[\r\n\x00]")

    def test_flood_is_capped_and_nothing_lost(self):
        os.environ.update(MAIL)
        with mock.patch.object(landing, "MAX_PENDING", 10_000):
            for i in range(300):
                self.zahtjev(i)
                if i % 5 == 0:
                    self.pas(T0 + i)                               # five minutes of a bot, a pass every five requests
        self.assertLessEqual(len(self.mails), ob.CAP_HOUR)
        self.pas(T0 + 4000)
        self.assertLessEqual(len(self.mails), ob.CAP_HOUR + 1)
        self.assertEqual(self.ceka(), 0)
        self.assertLess(max(len(m[2]) for m in self.mails), 4096)

    def test_backoff_and_retry(self):
        os.environ.update(MAIL)
        self.zahtjev()
        boom = mock.Mock(side_effect=OSError("ana0@example.com odbijen"))
        with mock.patch.dict(ob.SEND, mail=boom):
            self.pas(T0)
            self.pas(T0 + 30)
            self.assertEqual(boom.call_count, 1)                   # waits a minute
            self.pas(T0 + 61)
            self.pas(T0 + 130)
            self.assertEqual(boom.call_count, 2)                   # then two
        self.assertEqual(self.ceka(), 1)
        self.assertIn("nije poslana", ob.stanje_html())
        self.pas(T0 + 400)
        self.assertEqual((len(self.mails), self.ceka()), (1, 0))
        self.assertNotIn("@", " ".join(self.logs))                 # counts and error types only

    def test_channels_are_independent(self):
        os.environ.update(MAIL, **TG)
        self.zahtjev()
        with mock.patch.dict(ob.SEND, mail=mock.Mock(side_effect=OSError())):
            self.pas()
        self.assertEqual((len(self.tgs), self.ceka()), (1, 1))
        self.pas(T0 + 120)
        self.assertEqual((len(self.mails), len(self.tgs), self.ceka()), (1, 1, 0))

    def test_only_the_owner_gets_it(self):
        os.environ.update(MAIL)
        with mock.patch.object(mail, "player_emails", return_value=["igrac@example.com"]), \
                mock.patch.object(mail, "send") as send:
            ob._posalji_mail("s", "<p>x</p>", "x")
            self.assertEqual(send.call_args.kwargs["to"], ["vlasnik@example.com"])
            os.environ.pop("REPORT_EMAIL_TO")
            self.assertEqual(ob.kanali(), [])                      # subscribers alone are not a channel
            with self.assertRaises(RuntimeError):
                ob._posalji_mail("s", "<p>x</p>", "x")

    def test_a_broken_queue_never_loses_the_request(self):
        with mock.patch.object(ob, "SCHEMA", "SELECT 1;"), contextlib.redirect_stdout(io.StringIO()):
            self.zahtjev()
        self.assertEqual(landing.pending_count(), 1)

    def test_nothing_is_sent_when_the_mark_cannot_be_saved(self):
        os.environ.update(MAIL)
        self.zahtjev()
        import sqlite3
        with mock.patch.object(ob, "_zapisi", side_effect=sqlite3.OperationalError("disk I/O error")), \
                self.assertRaises(sqlite3.OperationalError):
            self.pas()
        self.assertEqual((self.mails, self.ceka()), ([], 1))

    def test_no_thread_starts_by_itself(self):
        self.zahtjev()
        self.assertNotIn("obavijesti", [t.name for t in threading.enumerate()])


class Robot(Baza):
    def test_names(self):
        for n in ("Hrvoje Krstinić", "Smrkinić", "JoaoPedroSilva", "Lichtschlag", "MARKOPOLO", "KryptoKing99", "Ivo"):
            self.assertFalse(robot.slucajno(n), n)
        for n in ("TmUzcBSEgdnPAuODwq", "qXzRtPlmWv", "xjqkzvbnmp"):
            self.assertTrue(robot.slucajno(n), n)

    def test_reasons(self):
        r = {"id": 1, "ts": T0, "name": "Ana", "contact": "ana@example.com", "interest": "gledam solana.com", "ip": "1"}
        self.assertEqual(robot.procijeni([r]), {1: []})
        self.assertTrue(robot.razlozi({**r, "contact": "a@mailinator.com"}))
        many = robot.procijeni([{**r, "id": i, "ip": str(i)} for i in range(4)])
        self.assertIn("4 zahtjeva u istoj minuti", many[0])
        same = robot.procijeni([{**r, "id": i, "ts": T0 + i * 3600} for i in range(3)])
        self.assertIn("3 zahtjeva s iste adrese u jednom danu", same[0])

    def test_page(self):
        self.zahtjev(0, name="Marko Horvat")
        self.zahtjev(1, name="TmUzcBSEgdnPAuODwq")
        body = landing.admin_page({}, "Jure")[1]
        for s in ("Zahtjeva koji čekaju odgovor: 2. Izgleda stvarno: 1, izgleda kao robot: 1.", "Obavijesti se ne šalju.",
                  "ime je nasumičan niz slova", "ne dobiva sama", "redni broj zahtjeva"):
            self.assertIn(s, body)
        os.environ.update(MAIL)
        self.assertNotIn("Obavijesti se ne šalju", landing.admin_page({}, "Jure")[1])


if __name__ == "__main__":
    unittest.main()
