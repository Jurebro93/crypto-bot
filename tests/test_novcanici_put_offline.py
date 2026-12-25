"""The owner's path, end to end (25.12.): token page -> the list of wallets behind the jump -> each wallet's own page.

One synthetic data set (insajderi.db + wallets.db), the real modules and the real server with a logged-in player: every
wallet on the list opens, and both pages say the same about it (the jump, the result, the overall result). Offline: a
connection to anything but this machine is refused."""
import json
import os
import re
import socket
import sys
import unittest
from html import unescape
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_tokenstranice_offline as TT  # noqa: E402
from insajderi import store as istore  # noqa: E402
from ui import data, i18n, pagecache, pages, skoktoken  # noqa: E402
from wallets import pnl, store as wstore  # noqa: E402

NOW, D, H = TT.NOW, TT.D, 3600
A = TT.A                                                    # a token with a public page of its own
T2, T3, T4 = (f"Drug{c * 36}pump" for c in "ghj")
T5 = "Dead" + "k" * 36 + "pump"
_R = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosg"
PLUS, MINUS, PART, SEEN, CALL = (_R + x for x in ("Pza", "Mzb", "Hzc", "Szd", "Cze"))
FILL = [_R + f"{a}{b}f" for a in "123456" for b in "abcdeghjkm"]        # 60 more, so the list is folded and cut


def dataset(ins_path, w_path):
    """The two databases. PLUS: scored, in profit, three tokens. MINUS: scored, at a loss. PART: sold only a part of A.
    SEEN and FILL: known only around jumps. CALL: only sold after a call."""
    i, w = istore.connect(ins_path), wstore.connect(w_path)
    for eid, tok, sym, days, kind in (("a1", A, "MIDA", 10, "jump"), ("a2", A, "MIDA", 8, "jump"), ("a3", A, "MIDA", 6, "call"),
                                      ("b1", T2, "DVA", 20, "jump"), ("c1", T3, "TRI", 25, "jump"), ("d1", T4, "CETIRI", 30, "jump")):
        t0 = NOW - days * D
        i.execute("INSERT OR REPLACE INTO i2_events (eid, kind, token, symbol, t0, win_end, n_part, mcap0, peak_mc, peak_x, peak_ts) "
                  "VALUES (?,?,?,?,?,?,1,1e6,3e6,2.0,?)", (eid, kind, tok, sym, t0, t0 + 6 * H, t0 + 2 * H))

    def part(eid, wal, si, so, lead=2 * H):
        t0 = i.execute("SELECT t0 FROM i2_events WHERE eid=?", (eid,)).fetchone()[0]
        i.execute("INSERT INTO i2_part (eid, wallet, buy_ts, sol_in, n_sells, sol_out, first_sell_ts, bought_before, sold_into) "
                  "VALUES (?,?,?,?,?,?,?,?,?)", (eid, wal, t0 - lead if si else None, si, int(bool(so)), so,
                                                 t0 + H if so else None, int(bool(si)), int(bool(so))))
    n = [0]

    def trade(wal, mint, kind, tokens, sol, days):
        n[0] += 1
        w.execute("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)", (wal, f"p{n[0]}", int(NOW - days * D), mint, tokens, sol, kind))

    # PLUS bought A once; the two neighbouring jumps both saw that buy: 1.2 -> 3.4 must stay +2.2 on both pages
    for eid in ("a1", "a2"):
        part(eid, PLUS, 1.2, 3.4, 2 * H if eid == "a1" else 2 * D + 2 * H)
    part("b1", PLUS, 1.0, 5.0)
    part("c1", PLUS, 2.0, 1.0)
    for mint, si, so, days in ((A, 1.2, 3.4, 10.1), (T2, 1.0, 5.0, 20.1), (T3, 2.0, 1.0, 25.1), (T4, 0.5, 0.9, 30.1)):
        trade(PLUS, mint, "buy", 1000, -si, days)
        trade(PLUS, mint, "sell", -1000, so, days - 0.3 if mint != A else 8 - 1 / 24)       # into the later jump
    for k in range(9):
        m = f"Ost{k + 1}" + "m" * 36 + "pump"
        trade(PLUS, m, "buy", 1000, -0.4, 40 + k)
        trade(PLUS, m, "sell", -1000, 0.3 + k * 0.06, 39.9 + k)
    part("a2", MINUS, 2.0, 1.5)
    for mint, si, so, days in ((A, 2.0, 1.5, 8.1), (T2, 3.0, 0.6, 20.1), (T3, 1.0, 0.8, 25.1)):
        trade(MINUS, mint, "buy", 1000, -si, days)
        trade(MINUS, mint, "sell", -1000, so, days - 0.3)
    part("a2", PART, 2.0, 1.6)
    trade(PART, A, "buy", 1000, -2.0, 8.1)
    trade(PART, A, "sell", -500, 1.6, 7.9)
    trade(PART, T2, "buy", 1000, -1.0, 20.1)
    trade(PART, T2, "sell", -1000, 1.3, 19.9)
    part("a1", SEEN, 0.7, 1.9)
    part("d1", SEEN, 0.3, None)
    part("a3", CALL, None, 4.0)
    for k, wal in enumerate(FILL):
        part("a2", wal, 0.5, 0.4 + k * 0.01 if k % 2 else None)
    w.commit()
    for wal in (PLUS, MINUS, PART):
        rows = [dict(zip(("ts", "mint", "tokens", "sol", "kind"), r)) for r in w.execute(
            "SELECT ts, mint, tokens, sol, kind FROM wallet_trades WHERE wallet=? ORDER BY ts", (wal,))]
        s = pnl.score(pnl.positions(rows), rows, now=NOW)            # scored by the job's own function
        w.execute("INSERT INTO wallets (wallet, first_seen, last_seen, scored_at, stats, labels, score) VALUES (?,?,?,?,?,'[]',?)",
                  (wal, NOW - 40 * D, NOW, NOW - D, json.dumps(s), s["score"]))
    for c in (i, w):
        c.commit()
        c.close()


def text(html):
    html = re.sub(r"<style\b.*?</style>|<script\b.*?</script>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))


def skoktoken_row(wal):
    return text(next(x for x in re.findall(r"<li\b.*?</li>", skoktoken.html(A, None, NOW), flags=re.S) if wal in x))


class Path(TT.Http):
    test_feedback_routes = None

    def setUp(self):
        self.asked = []
        real = socket.create_connection

        def local_only(addr, *a, **k):
            if addr[0] not in ("127.0.0.1", "localhost"):
                self.asked.append(addr[0])
                raise OSError("network is off in this test")
            return real(addr, *a, **k)
        self.wdb = None
        super().setUp()
        self.wdb = os.path.join(self.d, "novcanici.db")
        dataset(os.environ["INSAJDERI_DB"], self.wdb)
        groups = dict(data.GROUPS, wallets=[self.wdb])
        for p in (mock.patch.object(socket, "create_connection", local_only), mock.patch.object(data, "GROUPS", groups),
                  mock.patch.object(data, "WALLET_DB", self.wdb), mock.patch.object(wstore, "DB", self.wdb),
                  mock.patch.object(i18n, "_start_worker", lambda: None), mock.patch.object(i18n, "_auto", {})):
            p.start()
            self.addCleanup(p.stop)
        _c, hdr, _b = self.call("/prijava", {"name": "Ivan", "pw": "ivanpw", "next": "/tokens"})
        self.who = hdr["Set-Cookie"].split(";")[0]
        pagecache.clear()                       # a page kept by the test before this one is not this test's answer

    def page(self, path, lang="hr"):
        code, _h, body = self.call(path, cookie=f"{self.who}; {i18n.COOKIE}={lang}")
        self.assertEqual(code, 200, path)
        return body

    def section(self, lang="hr"):
        body = self.page(f"/token/{A}", lang)
        self.assertEqual(body.count("<section id=prije-skoka>"), 1)
        return body.split("<section id=prije-skoka>")[1].split("</section>")[0]

    def rows(self, sec):
        out = {}
        for li in re.findall(r"<li\b.*?</li>", sec, flags=re.S):
            out[re.search(r'href="/wallet/([^"#?]+)"', li).group(1)] = text(li)
        return out

    def test_every_wallet_of_the_list_opens_and_the_two_pages_agree(self):
        sec = self.section()
        rows = self.rows(sec)
        self.assertEqual(len(rows), 50)
        for s in ("Kupili prije i prodali u skok 35", "Samo kupili prije 31", "Samo prodavali u skok 2",
                  "Prikazano 50 od 68"):          # ours and three of the token page's own fixture
            self.assertIn(s, text(sec))
        self.assertEqual(list(rows)[0], PLUS)                                   # both sides and in profit: first
        self.assertIn("+2,2 SOL na ovom tokenu", rows[PLUS])                    # once, though two jumps saw the buy
        self.assertIn("isto na drugim tokenima: 2", rows[PLUS])
        self.assertIn("−0,50 SOL na ovom tokenu", rows[MINUS])
        self.assertIn("+0,60 SOL od prodanog dijela", rows[PART])
        t = text(self.page(f"/wallet/{PART}").split('id="prije-skoka"')[1])
        self.assertIn("+0,60 SOL", t)                                            # was -0,40: the unsold half counted as lost
        self.assertIn("rezultat od prodanog dijela", t)
        self.assertIn("još nije analiziran", rows[SEEN])
        for wal, row in rows.items():
            body = self.page(f"/wallet/{wal}")
            t = text(body)
            self.assertNotIn("nema u registru", t, wal)
            own = body.split('id="prije-skoka"')[1]
            self.assertIn(f'href="/token/{A}"', own, wal)                       # the way back
            self.assertIn("MIDA", text(own), wal)
            mida = text(next(x for x in re.findall(r"<li>.*?</li>", own, flags=re.S) if f'"/token/{A}"' in x))
            sign = lambda s, rx: re.sub(r"[^+−]", "", re.search(rx, s).group(1)) if re.search(rx, s) else "?"  # noqa: E731
            self.assertEqual(sign(row, r"([+−][\d.,]+) SOL (?:na ovom|od prod|iz proč|za dio|razlika)"),
                             sign(mida.split("·")[0], r"([+−][\d.,]+) SOL"), wal)       # the same sign, or no result on both
            m = re.search(r"ukupno ([+−][\d.,]+) SOL", row)
            if m:
                self.assertIn(wal, (PLUS, MINUS, PART))
                key = re.search(r"Zarada na zatvorenima.{0,80}?([+−][\d.,]+) SOL", t).group(1)
                num = lambda x: float(x.replace("−", "-").replace(".", "").replace(",", "."))  # noqa: E731
                self.assertAlmostEqual(num(m.group(1)), num(key), delta=0.051, msg=wal)
                self.assertNotIn("Još nije analiziran", t)
            else:
                self.assertIn("još nije analiziran", row)
                self.assertIn("Još nije analiziran", t)

    def test_the_profitable_wallet_in_pictures(self):
        body = self.page(f"/wallet/{PLUS}")
        t = text(body)
        for s in ("Kako je zarađivao", "Rezultat po tokenu", "Dobici i gubici", "Koliko drži", "Prije skoka", "Zadnji tradeovi"):
            self.assertIn(s, t)
        self.assertIn("Tokeni koje je kupio prije skoka cijene i prodao u skok: 3.", t)   # 2 others + this one
        bars = body[body.index("<ul class=ng-b"):].split("</ul>")[0]
        self.assertRegex(text(bars), r"MIDA \+2,20 SOL")
        self.assertRegex(text(bars), r"DVA \+4,00 SOL")
        self.assertGreater(body.count("class=tkz"), 10)

    def test_a_staged_token_is_not_listed_on_the_wallet_page(self):
        from kvaliteta import zdravlje
        link = f'href="/token/{T2}"'
        self.assertIn(link, self.page(f"/wallet/{PLUS}"))
        with mock.patch.object(zdravlje, "nezdravi_svi", lambda *a, **k: {T2: "namjesteno"}):
            _t, body = pages.wallet(PLUS, {})
        self.assertNotIn(link, body)
        self.assertIn("Tokeni koje je kupio prije skoka cijene i prodao u skok: 3.", text(body))
        self.assertIn("Bez 1 tokena koji izgledaju namješteno.", text(body))

    def test_a_dead_rest_is_one_result_on_every_block_and_page(self):
        """Bought for 10 SOL, sold 40 % for 8, the rest is in a dead token: -2 everywhere once the scoring says it is dead;
        before that the sold part's +4, and no block of the page says -2."""
        from insajderi import rezultat, store as ist
        t0 = NOW - 10 * D
        w = wstore.connect(self.wdb)
        w.execute("DELETE FROM wallet_trades WHERE wallet = ? AND mint = ?", (PLUS, A))
        for k, (ts, tok, sol, kind) in enumerate(((t0 - 2 * H, 1000, -10.0, "buy"), (NOW - 8 * D + H, -400, 8.0, "sell"))):
            w.execute("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)", (PLUS, f"x{k}", int(ts), A, tok, sol, kind))
        w.commit()
        block = lambda body, start: text(next((x for x in re.findall(r"<li\b.*?</li>", body.split(start, 1)[1], flags=re.S)  # noqa: E731
                                               if f"/token/{A}" in x), ""))

        def seen():
            with mock.patch("wallets.prices.sol_prices", return_value={A: 0.0}):
                _t, body = pages.wallet(PLUS, {})
            c = ist.connect(os.environ["INSAJDERI_DB"])
            net = rezultat.parovi(c, {(PLUS, A)}, self.wdb)[(PLUS, A)][2]
            c.close()
            return body, skoktoken_row(PLUS), net
        body, row, net = seen()
        self.assertEqual(net, 4.0)
        self.assertIn("+4,0 SOL od prodanog dijela", row)
        self.assertIn("+4,00 SOL", block(body, 'id="prije-skoka"'))
        self.assertNotIn("−2,00", block(body, "Rezultat po tokenu") + block(body, "Zadnji tradeovi"))
        st = json.loads(w.execute("SELECT stats FROM wallets WHERE wallet = ?", (PLUS,)).fetchone()[0])
        w.execute("UPDATE wallets SET stats = ? WHERE wallet = ?", (json.dumps(dict(st, mrtvi=[A])), PLUS))
        w.commit()
        w.close()
        body, row, net = seen()
        self.assertEqual(net, -2.0)
        self.assertIn("−2,0 SOL na ovom tokenu", row)
        self.assertIn("prodao dio", row)
        for start in ('id="prije-skoka"', "Rezultat po tokenu"):
            self.assertIn("−2,00 SOL", block(body, start), start)

    def test_only_sold_after_a_call(self):
        t = text(self.page(f"/wallet/{CALL}"))
        self.assertIn("prodavao nakon poziva", t)
        self.assertNotIn("Pratimo ga", t)

    def test_an_icon_already_on_the_disk_is_shown_and_no_other(self):
        d = os.path.join(self.d, "icons")
        os.makedirs(d)
        with open(os.path.join(d, A + ".webp"), "wb") as f:
            f.write(b"RIFF")
        with mock.patch.dict(os.environ, {"ICON_CACHE_DIR": d}):
            body = self.page(f"/wallet/{PLUS}")
        self.assertEqual(set(re.findall(r'src="(/img/t/[^"]+)', body)), {f"/img/t/{A}.webp"})

    def test_wallet_pages_ask_no_host_when_nothing_is_open(self):
        self.asked.clear()
        for wal in (PLUS, SEEN, CALL):
            self.page(f"/wallet/{wal}")
        self.assertEqual(self.asked, [])

    def test_guests_and_public_pages_see_no_wallet(self):
        for path in (f"/token/{A}", f"/wallet/{PLUS}", "/coin/mida", "/hr/coin/mida"):
            _c, _h, body = self.call(path)
            for wal in (PLUS, MINUS, SEEN):
                self.assertNotIn(wal, body.replace("/wallet/" + wal, "") if path.startswith("/wallet") else body, path)
                self.assertNotIn(wal[:4] + "…" + wal[-4:], body, path)

    def test_english(self):
        self.assertIn("Bought before and sold into the jump", text(self.section("en")))
        t = text(self.page(f"/wallet/{PLUS}", "en"))
        for s in ("Result per token", "Wins and losses", "How long it holds", "Before the jump"):
            self.assertIn(s, t)
        self.assertIn("most of the profit from one trade", t)
        self.assertNotRegex(t.split("Result per token")[1], r"skok|uložio|tokenu|zarad")


if __name__ == "__main__":
    unittest.main()
