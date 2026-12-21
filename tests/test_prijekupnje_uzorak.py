"""prijekupnje ("How this token started", 21.12.2026): the synthetic world the test_prijekupnje_* files share, and a
check that the world is what they assume (the tracker's own readers see the same outcomes).

One token under test (MINT, pool POOL, graduated at G) with
  - a creator wallet that graduated three tokens before it (two died within a day, one is alive after 7 days) and
    one after it (never counted),
  - twelve `fb` rows: ten ordinary wallets, one service address (longtail/not_shown.txt) and one address that is not
    on the curve; the last two are never counted,
  - earlier tokens of those wallets in `rec`: RA (died; bought by three of the wallets: counts once), RB (doubled),
    RC (its first week ended AFTER the graduation: look-ahead, never counted), RS (the service address' own),
  - 300 other measured tokens for the base, their weeks ending from 30 days before to 5 days after the graduation.
Plus the silent cases: a token with two pool rules (DRUGI), a program-derived creator (PDA), an unknown creator
(NEPOZNAT, also without `fb` rows), a token that is no graduation (NIJE) and a creator wallet with 60 tokens (VELIK).
"""
import calendar
import hashlib
import json
import os
import random
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from longtail import hkanaliza as HK  # noqa: E402
from longtail import lt2, pumpcurve as PC, store  # noqa: E402

H, DAY = 3600, 86400
NOW = calendar.timegm((2026, 12, 20, 12, 0, 0))
G = calendar.timegm((2026, 12, 10, 9, 30, 0))       # the graduation of the token under test


def wallet(seed):
    """A synthetic ordinary wallet address: 32 bytes that are a point on ed25519 (not a real account)."""
    i = 0
    while True:
        b = hashlib.sha256(f"prijekupnje-test-{seed}-{i}".encode()).digest()
        if PC.on_curve(b):
            return PC.b58encode(b)
        i += 1


def off_curve(seed):
    i = 0
    while True:
        b = hashlib.sha256(f"prijekupnje-pda-{seed}-{i}".encode()).digest()
        if not PC.on_curve(b):
            return PC.b58encode(b)
        i += 1


def addr(seed):
    return PC.b58encode(hashlib.sha256(f"prijekupnje-addr-{seed}".encode()).digest())


MINT, POOL = addr("mint"), addr("pool")
CREATOR, BIG, CREATOR2 = wallet("creator"), wallet("big-creator"), wallet("creator-2")
W = [wallet(f"w{i}") for i in range(10)]
SERVIS, PDA_W = wallet("servis"), off_curve("kupac")
DRUGI, PDA, NEPOZNAT, NIJE, VELIK = (addr(x) for x in ("drugi", "pda", "nepoznat", "nije", "velik"))
RA, RB, RC, RS = (addr(x) for x in ("ra", "rb", "rc", "rs"))
EARLIER = [("e1", G - 40 * DAY, 3), ("e2", G - 30 * DAY, None), ("e3", G - 20 * DAY, 5)]   # (name, created, dead_h)
ALL_WALLETS = W + [CREATOR, BIG, CREATOR2, SERVIS, PDA_W]


def add_pool(con, token, pool, created, dead_h=None, fdv0=60000.0, name="T / SOL"):
    """A graduation with hourly candles for its first week: dead_h = the hour its price collapses (None: alive)."""
    p0 = fdv0 / 1e9
    con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, "
                "launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pool, token, name, "pumpswap", created, created + 60, p0, fdv0, 12000, p0, "pump.fun"))
    ts = created - created % H
    while ts < created + 169 * H:
        age = (ts + H - created) / H
        dead = dead_h is not None and age >= dead_h
        pr = p0 * (0.02 if dead else 1.0)
        con.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", (pool, ts, pr, pr, pr, pr, 5 if dead else 3000))
        ts += H


def base_rows(seed=3):
    """[(pool, fin_ts, x2, dead)] of the 300 other measured tokens."""
    rng = random.Random(seed)
    out = []
    for i in range(300):
        fin = G - 30 * DAY + int(rng.uniform(0, 35 * DAY))
        dead = int(rng.random() < 0.8)
        out.append((addr(f"base{i}"), fin, int(not dead and rng.random() < 0.5), dead))
    return out


def build(folder, now=NOW, glavni=None, stranice=True):
    """survival.db, hkfirstbuyers.db, the tracker's cache file, not_shown.txt, public.db and tokenstranice.db in
    `folder`. Returns the paths. glavni: another mint for the token under test (a page fixture's own token);
    stranice=False: without public.db and tokenstranice.db (the page fixture has its own in that folder)."""
    MINT = glavni or globals()["MINT"]
    p = {"lt": os.path.join(folder, "survival.db"), "fb": os.path.join(folder, HK.FB_NAME),
         "ns": os.path.join(folder, "not_shown.txt"), "pub": os.path.join(folder, "public.db"),
         "ts": os.path.join(folder, "tokenstranice.db"), "pk": os.path.join(folder, "prijekupnje.db")}
    con = store.connect(p["lt"])
    add_pool(con, MINT, POOL, G)
    con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (MINT, "curve", CREATOR, 0, G + 600))
    for name, created, dead_h in EARLIER + [("kasniji", G + DAY, 2)]:
        tok = addr("tok-" + name)
        add_pool(con, tok, addr("pool-" + name), created, dead_h, name=name)
        con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (tok, "curve", CREATOR, 0, created + 600))
    # two pool rules: the card takes the earliest pool of any size, the tracker the earliest graduation-sized one
    add_pool(con, DRUGI, addr("pool-drugi-a"), G - 2 * DAY, fdv0=900000.0)
    add_pool(con, DRUGI, addr("pool-drugi-b"), G - DAY)
    con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (DRUGI, "curve", CREATOR2, 0, G))
    add_pool(con, PDA, addr("pool-pda"), G - 3 * DAY)
    con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (PDA, "curve", off_curve("kreator"), 1, G))
    add_pool(con, NEPOZNAT, addr("pool-nepoznat"), G - 4 * DAY)
    add_pool(con, VELIK, addr("pool-velik"), G - 5 * DAY)
    con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (VELIK, "curve", BIG, 0, G))
    for i in range(60):       # 60 other tokens name the same wallet (no pools needed for the count)
        con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (addr(f"big{i}"), "curve", BIG, 0, G - 50 * DAY))
    con.commit()
    con.close()

    f = sqlite3.connect(p["fb"])
    f.executescript(HK.FB_SCHEMA)
    order = W[:2] + [SERVIS] + W[2:5] + [PDA_W] + W[5:]
    f.executemany("INSERT INTO fb VALUES (?,?,?,?)", [(POOL, i, w, G + i) for i, w in enumerate(order)])
    f.executemany("INSERT INTO fb VALUES (?,?,?,?)",
                  [(addr("pool-pda"), i, w, G - 3 * DAY + 2) for i, w in enumerate(W[:3])])
    rec = [(W[0], G - 10 * DAY, RA, 0, 1), (W[1], G - 10 * DAY, RA, 0, 1), (W[3], G - 10 * DAY, RA, 0, 1),
           (W[0], G - 5 * DAY, RB, 1, 0), (W[1], G + DAY, RC, 0, 1), (SERVIS, G - 8 * DAY, RS, 0, 1),
           (PDA_W, G - 8 * DAY, RS, 0, 1)]
    other = wallet("netko-drugi")
    rec += [(other, fin, pool, x2, dead) for pool, fin, x2, dead in base_rows()]
    f.executemany("INSERT INTO rec VALUES (?,?,?,?,?)", rec)
    f.executemany("INSERT INTO meta VALUES (?,?)", [("v", str(HK.FB_V)), ("computed", str(now)), ("mark", "0")])
    f.commit()
    f.close()

    months = sorted({time.strftime("%Y-%m", time.gmtime(c)) for _n, c, _d in EARLIER})
    with open(os.path.join(folder, lt2.CACHE_NAME), "w", encoding="utf-8") as fh:
        json.dump({"v": lt2.BLOCK_V, "computed": time.time(),
                   "months": [{"key": m, "cp": {"24": 0.5}, "ripe": {"24": True}} for m in months]}, fh)
    with open(p["ns"], "w", encoding="utf-8") as fh:
        fh.write(f"# servis\n{SERVIS}  # test\n")

    if not stranice:
        return p
    c = sqlite3.connect(p["pub"])
    c.execute("CREATE TABLE coins (mint TEXT PRIMARY KEY, slug TEXT UNIQUE, rank INTEGER)")
    c.executemany("INSERT INTO coins VALUES (?,?,?)", [(MINT, "glavni", 1), (NIJE, "nije", 2), (DRUGI, "drugi", 3)])
    c.commit()
    c.close()
    from tokenstranice import store as TS
    c = TS.connect(p["ts"])
    c.executemany("INSERT INTO pages (mint, slug, active, out_ts, enough, mcap) VALUES (?,?,?,?,?,?)",
                  [(PDA, "pda", 1, None, 1, 5e6), (NEPOZNAT, "nepoznat", 0, int(now - 5 * DAY), 1, 4e6),
                   (VELIK, "velik", 1, None, 0, 3e6), (addr("davno"), "davno", 0, int(now - 90 * DAY), 1, 2e6)])
    c.commit()
    c.close()
    return p


def add_token(p, mint, name, created=G - DAY):
    """One more graduation in a built world: the same creator wallet and the same ten first buyers as the token
    under test. Returns its pool."""
    pool = addr("pool-" + name)
    con = sqlite3.connect(p["lt"])
    add_pool(con, mint, pool, created, name=name)
    con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (mint, "curve", CREATOR, 0, created + 600))
    con.commit()
    con.close()
    f = sqlite3.connect(p["fb"])
    f.executemany("INSERT INTO fb VALUES (?,?,?,?)", [(pool, i, w, created + i) for i, w in enumerate(W)])
    f.commit()
    f.close()
    return pool


def env(p):
    return {"LONGTAIL_DB": p["lt"], "PRIJEKUPNJE_DB": p["pk"], "PUBLIC_DB": p["pub"], "TOKENSTRANICE_DB": p["ts"],
            "HEAVY_NIGHT": ""}


def expected_base(lo_ts, grad_ts):
    """(n, dead, x2) of the base by brute force: weeks ended from the UTC day of lo_ts to the day before grad_ts'
    day, over every measured token of the world (the 300 and RA, RB, RC, RS)."""
    rows = [(fin, x2, dead) for _p, fin, x2, dead in base_rows()]
    rows += [(G - 10 * DAY, 0, 1), (G - 5 * DAY, 1, 0), (G + DAY, 0, 1), (G - 8 * DAY, 0, 1)]
    a, b = lo_ts // DAY, grad_ts // DAY
    hit = [r for r in rows if a <= r[0] // DAY < b]
    return len(hit), sum(r[2] for r in hit), sum(r[1] for r in hit)


class World(unittest.TestCase):
    """Base class: the world in a temp folder, the environment pointing at it, the process caches empty."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.p = build(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        from prijekupnje import izracun, spremi
        for patch in (mock.patch.dict(os.environ, env(self.p)), mock.patch.object(lt2, "NOT_SHOWN_FILE", self.p["ns"])):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("PROVJERA_JAVNO", None)
        spremi._C.clear()
        izracun._RATES.clear()
        if os.path.exists(self.p["pk"]):
            os.remove(self.p["pk"])       # a test file of this run only, never data

    def cons(self, baza=True):
        """(survival.db, hkfirstbuyers.db, prijekupnje.db with the base built) for izracun.za_mint."""
        from prijekupnje import izracun, spremi
        lcon, fcon = izracun.otvori()
        pcon = spremi.connect()
        if baza:
            spremi.baza_osvjezi(pcon, self.p["fb"])
        for c in (lcon, fcon, pcon):
            self.addCleanup(c.close)
        return lcon, fcon, pcon


class Uzorak(World):
    def test_the_tracker_sees_the_outcomes_the_tests_assume(self):
        con = sqlite3.connect(self.p["lt"])
        self.addCleanup(con.close)
        self.assertEqual(lt2._token_pool(con, MINT)["pool"], POOL)
        self.assertIsNone(lt2._token_pool(con, NIJE))
        h = lt2.creator_history(con, CREATOR, before_ts=G, exclude_pool=POOL, limit=500, now=NOW)
        self.assertEqual((h["n"], h["old_24h"], h["died_24h"], h["old_7d"], h["alive_7d"]), (3, 3, 2, 3, 1))
        self.assertTrue(all(lt2._on_curve(w) for w in W + [SERVIS, CREATOR, BIG]))
        self.assertFalse(lt2._on_curve(PDA_W))


if __name__ == "__main__":
    unittest.main()
