"""What one full read of a token's holders leaves behind (25.12., version 2 of the quality score): how many hold how much,
who of the people we follow is among them, whether the largest ones and a fixed sample stayed. Written by the weekly
count (holderi/popis.py) into holderi.db; the balances themselves are summed page by page and dropped.

    vlasnici  one row per finished read: n; pojasi = {band: [holders, sum]} where band k is a raw amount from 2^k to
              2^(k+1), without pools, exchanges and burn (any later question about sizes is answered from it, also
              when the price has changed); najvecih = the 20 largest amounts; izuzeto = the raw amount left out;
              nasi = {shortened hash of a person: [sets, raw amount]}; stari = what the largest holders of four weeks ago still hold
    uzorak    1 holder in 16, always the same ones: a shortened hash of address, token and a secret of this server,
              the band when first seen, first and last read it was seen in

No address is stored or logged here. An owner split over two pages counts twice, as in the count itself. A read that a
cap or the window cut short leaves nothing. No network."""
import collections
import hashlib
import heapq
import json
import math
import os
import secrets
import sqlite3
import statistics

D = 86400
UZORAK = 16
STARI_OD_D, STARI_DO_D = 28, 35      # how old the list of the largest holders is that a read is compared with
STROGO, KOPIRLJIV, STRPLJIV = 1, 2, 4
DOBRI = STROGO | KOPIRLJIV        # a trading result was checked; a large patient holder (STRPLJIV) is a whale and no more
LOSE = {"bot", "sniper", "bundler", "mev", "rugger", "cex", "dev", "insider", "funder_of_rugger", "izbačen"}
IZVAN = ("lp", "burn", "exchange")
SCHEMA = """
CREATE TABLE IF NOT EXISTS vlasnici (mint TEXT, ts INTEGER, nacin TEXT, n INTEGER, decimala INTEGER, pojasi TEXT,
    najvecih TEXT, izuzeto TEXT, nasi TEXT, stari TEXT, PRIMARY KEY (mint, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS uzorak (mint TEXT, h INTEGER, k INTEGER, prvi INTEGER, zadnji INTEGER,
    PRIMARY KEY (mint, h)) WITHOUT ROWID;
"""


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _q(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.OperationalError as e:
        if "no such" in str(e):
            return []
        raise


# ---------- the people we follow ------------------------------------------------------------------------------------------

def nasi_novcanici(wallet_db=None, kol_db=None, holderi_db=None):
    """{wallet: (person, sets, the only token it proved itself on or None)}. Sets: passed our check twice, copyable, large
    and patient. A wallet with a bad label is out, and so is one that only the FOMO list knows (its terms). A large
    patient holder is one in ANOTHER token: za_token() leaves out the ones known only from this very token."""
    if wallet_db is None:
        from wallets import store as ws
        wallet_db = ws.DB
    if kol_db is None:
        from kol import store as ks
        kol_db = ks.DB
    w, k, h = _ro(wallet_db), _ro(kol_db), _ro(holderi_db)
    try:
        skup, gdje = collections.defaultdict(int), collections.defaultdict(set)
        zadnji = (_q(w, "SELECT MAX(as_of) FROM dokazani") or [(None,)])[0][0]
        for (a,) in _q(w, "SELECT wallet FROM dokazani WHERE as_of=? AND passed=1", (zadnji,)) if zadnji else ():
            skup[a] |= STROGO
        for (a,) in _q(w, "SELECT target FROM copy_rank WHERE kind='wallet' AND copyable=1 AND proven=1"):
            skup[a] |= KOPIRLJIV
        for a, m in _q(w, "SELECT wallet, mint FROM veliki_holderi WHERE value_usd >= 50000 AND held_days >= 30"):
            gdje[a].add(m)
            skup[a] |= STRPLJIV
        for a, lab in _q(w, "SELECT wallet, labels FROM wallets WHERE labels IS NOT NULL AND labels != '[]'"):
            if a in skup:
                try:
                    lose = LOSE & set(json.loads(lab))
                except (TypeError, ValueError):
                    lose = True          # an unreadable label is no proof that the wallet is clean
                if lose:
                    del skup[a]
        for (a,) in _q(k, "SELECT wallet FROM kol_ids WHERE source='fomo'"):
            skup.pop(a, None)
        osoba = {a: c for a, c in _q(h, "SELECT wallet, cluster FROM holder_pos WHERE cluster IS NOT NULL AND cluster != ''")}
        return {a: (osoba.get(a, a), s, next(iter(gdje[a])) if len(gdje.get(a) or ()) == 1 else None) for a, s in skup.items()}
    finally:
        for c in (w, k, h):
            if c is not None:
                c.close()


def za_token(nasi, mint):
    """{wallet: (person, sets)} that may count on this token: a whale of this token does not prove itself."""
    out = {}
    for a, (o, s, samo) in nasi.items():
        if samo == mint:
            s &= ~STRPLJIV
        if s:
            out[a] = (o, s)
    return out


# ---------- one read -------------------------------------------------------------------------------------------------------

def pojas(raw):
    return int(raw).bit_length() - 1


def _sol(con):
    con.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
    r = con.execute("SELECT v FROM kv WHERE k='uzorak_sol'").fetchone()
    if r:
        return json.loads(r[0])
    s = "-".join(secrets.token_hex(4) for _ in range(4))   # in groups: 32 signs in a row can look like an address
    con.execute("INSERT INTO kv VALUES ('uzorak_sol', ?)", (json.dumps(s),))
    con.commit()
    return s


class Zbirka:
    """Sums one read. stranica([(owner, raw amount)]) for every page, then spremi() once, only after a complete read."""

    def __init__(self, con, mint, now, nasi=None, burze=(), decimala=None):
        con.executescript(SCHEMA)
        self.mint, self.now, self.decimala = mint, int(now), decimala
        self.sol = _sol(con)
        self.nasi = za_token(nasi or {}, mint)
        self.izvan = set(burze)
        self.iznosi = {}                 # raw amounts of the few addresses we ask about, in memory only
        self.n, self.pojasi, self.najvecih, self.izuzeto, self.uzorak = 0, {}, [], 0, {}
        self.snimka, self.stara, self.stara_ts = {}, {}, None
        ts = (_q(con, "SELECT MAX(ts) FROM snap WHERE mint=?", (mint,)) or [(None,)])[0][0]
        for o, a, cls in _q(con, "SELECT owner, amount, cls FROM snap WHERE mint=? AND ts=?", (mint, ts)) if ts else ():
            self.snimka[o] = a
            if cls in IZVAN:
                self.izvan.add(o)
        self.stara_ts = (_q(con, "SELECT MAX(ts) FROM snap WHERE mint=? AND ts BETWEEN ? AND ?",
                            (mint, self.now - STARI_DO_D * D, self.now - STARI_OD_D * D)) or [(None,)])[0][0]
        for o, a, cls in _q(con, "SELECT owner, amount, cls FROM snap WHERE mint=? AND ts=?", (mint, self.stara_ts)) if self.stara_ts else ():
            if cls in IZVAN:
                self.izvan.add(o)
            elif o and a and a > 0:
                self.stara[o] = self.stara.get(o, 0.0) + a
        self.prati = set(self.snimka) | set(self.stara) | set(self.nasi)

    def stranica(self, racuni):
        po = {}
        for o, a in racuni:
            if o and a:
                po[o] = po.get(o, 0) + int(a)
        for o, a in po.items():
            if o in self.prati:
                self.iznosi[o] = self.iznosi.get(o, 0) + a
            if o in self.izvan:
                self.izuzeto += a
                continue
            k = pojas(a)
            self.n += 1
            p = self.pojasi.setdefault(k, [0, 0])
            p[0] += 1
            p[1] += a
            if len(self.najvecih) < 20:
                heapq.heappush(self.najvecih, a)
            elif a > self.najvecih[0]:
                heapq.heapreplace(self.najvecih, a)
            x = int.from_bytes(hashlib.sha256(f"{self.sol}|{self.mint}|{o}".encode()).digest()[:8], "big")
            if x % UZORAK == 0:
                self.uzorak[x >> 1] = k          # fits a signed 64-bit column

    def _decimala(self):
        """Known from the token itself (the new read) or from Jupiter's list; else from the holders of our own snapshot,
        whose whole amounts we have."""
        if self.decimala is not None:
            return self.decimala
        x = [math.log10(self.iznosi[o] / a) for o, a in self.snimka.items() if a and a > 0 and self.iznosi.get(o)]
        if len(x) < 5:
            return None
        d = statistics.median(x)
        return round(d) if abs(d - round(d)) < 0.05 else None

    def spremi(self, con, nacin):
        dec = self._decimala()
        stari = None
        if dec is not None and self.stara:
            stari = {"ts": self.stara_ts, "udio": round(zadrzano({o: (a, self.iznosi.get(o, 0) / 10 ** dec) for o, a in self.stara.items()}), 4)}
        nasi = {}
        for a, (osoba, s) in self.nasi.items():
            if self.iznosi.get(a) and a not in self.izvan:
                h = hashlib.sha256(f"{self.sol}|{osoba}".encode()).hexdigest()[:12]
                x = nasi.setdefault(h, [0, 0])
                x[0] |= s
                x[1] += self.iznosi[a]
        con.execute("INSERT OR REPLACE INTO vlasnici VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (self.mint, self.now, nacin, self.n, dec, json.dumps({k: [n, str(s)] for k, (n, s) in sorted(self.pojasi.items())}),
                     json.dumps([str(x) for x in sorted(self.najvecih, reverse=True)]), str(self.izuzeto), json.dumps(nasi),
                     json.dumps(stari) if stari else None))
        con.executemany("INSERT INTO uzorak VALUES (?,?,?,?,?) ON CONFLICT(mint, h) DO UPDATE SET zadnji=excluded.zadnji",
                        [(self.mint, h, k, self.now, self.now) for h, k in self.uzorak.items()])


# ---------- the facts (pure) -------------------------------------------------------------------------------------------------

def zadrzano(parovi):
    """{owner: (then, now)} -> the share of the amount of then that is still held; adding counts a little more."""
    uk = sum(a for a, _b in parovi.values())
    return sum(a * min(b / a, 1.25) for a, b in parovi.values()) / uk if uk else None


def _p(pojasi):
    return {int(k): (int(v[0]), int(v[1])) for k, v in pojasi.items()}


def broj_od(pojasi, prag):
    """How many holders have at least prag (raw amount); inside a band they are taken as evenly spread on a log scale."""
    if prag <= 1:
        return float(sum(n for n, _s in _p(pojasi).values()))
    x = math.log2(prag)
    return sum(n * max(0.0, min(1.0, k + 1 - x)) for k, (n, _s) in _p(pojasi).items())


def medijan_od(pojasi, prag):
    """The middle amount among the holders of at least prag, None when there are none."""
    uk = broj_od(pojasi, prag)
    if uk < 1:
        return None
    ostalo, x = uk / 2, max(0.0, math.log2(max(1.0, prag)))
    for k, (n, _s) in sorted(_p(pojasi).items(), reverse=True):
        d = max(0.0, min(1.0, k + 1 - x))
        if n * d >= ostalo:
            return 2 ** (k + 1 - ostalo / n)
        ostalo -= n * d
    return max(1.0, prag)


def prosjek_od(pojasi, prag, najvecih=()):
    """The mean of the holders of at least prag, without the largest ones given."""
    x, n, s = math.log2(max(1.0, prag)), 0.0, 0.0
    for k, (b, z) in _p(pojasi).items():
        if k + 1 <= x or not b:
            continue
        d = min(1.0, k + 1 - x)
        n += b * d
        # the cut band: the upper part of an even spread on a log scale holds this share of the sum
        s += z * ((2 ** (k + 1) - 2 ** max(x, k)) / 2 ** k)
    veliki = [v for v in map(int, najvecih) if v >= prag]
    n, s = n - len(veliki), s - sum(veliki)
    return s / n if n >= 1 and s > 0 else None


def skok(stari, novi, prag, jedna=0.7, od=0.1):
    """(band, how many) when real holders jumped between two reads and nearly all the new ones hold the same amount: that is
    one person with many wallets, not a crowd. Else None."""
    a, b = _p(stari), _p(novi)
    x = math.log2(max(1.0, prag))
    rast = {k: b.get(k, (0, 0))[0] - a.get(k, (0, 0))[0] for k in set(a) | set(b) if k + 1 > x}
    gore = sum(v for v in rast.values() if v > 0)
    if not gore > max(50, od * broj_od(stari, prag)):
        return None
    k = max(rast, key=rast.get)
    return (k, rast[k]) if rast[k] >= jedna * gore else None


def namjesteni(citanja, prag):
    """How many holders of the newest read came in such jumps and are still there. citanja: [bands], the newest first."""
    x, uk = math.log2(max(1.0, prag)), 0.0
    sada = _p(citanja[0]) if citanja else {}
    for novi, stari in zip(citanja, citanja[1:]):
        s = skok(stari, novi, prag)
        if s:
            k, n = s
            uk += min(n, max(0, sada.get(k, (0, 0))[0] - _p(stari).get(k, (0, 0))[0])) * max(0.0, min(1.0, k + 1 - x))
    return uk


def ostali(uzorak, sada, prije, k_min):
    """The share of the sampled holders of a real amount seen at the read `prije` who still hold at the read `sada`."""
    s = [z for k, p, z in uzorak if p <= prije <= z and k >= k_min]
    return sum(1 for z in s if z >= sada) / len(s) if len(s) >= 30 else None
