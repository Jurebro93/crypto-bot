"""ui/zakljucci.py (25.12., vlasnik: "važnija AI interpretacija tih podataka kroz 1-2 rečenice nego prikazivati tablicu"):
the sentence above closed numbers, one way for the whole app. No AI, no network: a rule decides what may be said.

    level(p, m)          the written rule of the four levels (see there); pure
    veza / razlika       a link of two daily series / the difference between two kinds of days, as level() reads them
    knjiga(con, ...)     the small ledger table `veze`: a level changes only after 3 days in a row with the new result
    S(case, ...)         {"case", "level", "hr", "en"}: one or two plain sentences in both languages
    blok(s, brojke)      the sentence and, closed under "Prikaži brojke", the table

DISPLAY ONLY: nothing that trades, scores or decides imports this module or reads the ledger (tests/test_zakljucci_offline).
A link never becomes a cause in the words: "isti dan", "nakon", never "zbog"."""
import math
import random
import time
from statistics import NormalDist

from ui.html import esc

D = 86400
STARO_S = 2 * D            # older data get no conclusion
MIN_N, MIN_ODVOJENIH, MIN_DIO, MIN_STRANA = 30, 20, 10, 20
Z_DIO, Z_NAZNAKA = 1.28, 1.96
MIN_VEZA, MIN_RAZLIKA = 0.15, 0.05
NOCI = 3                   # so many days in a row before a level changes
NESTALA_D = 14             # so long a page says that a hint is gone
BLOK_D, IZVLACENJA = 7, 300

CSS = """
.zk1{font-size:17px;line-height:1.45;margin:6px 0 4px}.zk2{font-size:14px;line-height:1.4;color:var(--mut);margin:0 0 6px}
.zk-b{margin:4px 0 18px}.zk-b>summary{cursor:pointer;color:var(--acc);font-size:14px;padding:10px 0;min-height:24px}
.zk-en{display:none}html[lang=en] .zk-en{display:block}html[lang=en] .zk-hr{display:none}
"""   # part of ui/html.page's styles

RAZINA = {
    "potvrdeno": ("Potvrđeno: vrijedilo je i prije i u novije vrijeme. Može prestati.",
                  "Confirmed: it held earlier and lately. It can stop."),
    "naznaka": ("Naznaka: još nije potvrđeno, može biti i slučajnost.", "Hint: not confirmed, it may be chance."),
}
PROVJERENO = (" Provjerili smo {m} {v}.", " We checked {m} such {v}.")
SLUCAJNO = ("Slabih naznaka: {k} od {m} provjera. Toliko ih da i slučajnost.", "Weak hints: {k} of {m} checks. Chance alone gives "
            "about as many.")
NESTALA = ("Naznaka od {d} više se ne vidi.", "The hint from {d} is no longer there.")


# ---------- the rule ----------------------------------------------------------------------------------------------------

def level(p, m=1):
    """The one rule, set before looking at the results. p: {"r": size (a link or a difference), "z": r / uncertainty,
    "n": cases, "n_odv": separate cases (n when left out), "strane": days on each side or None, "min": the smallest size
    worth a word, "stariji" / "noviji": {"r", "z", "n"} of the two halves}; m = how many links the block checked.
      premalo    under 30 cases, 20 separate ones, 10 in a half or 20 days on a side, or a part is missing
      potvrdeno  same direction in both halves, each half alone z >= 1.28, the whole passes 5 % divided by m
      naznaka    same direction in both halves and z >= 1.96 for the whole
      nema       everything else"""
    p = p or {}
    a, b = p.get("stariji") or {}, p.get("noviji") or {}
    if any(x.get(k) is None for x in (p, a, b) for k in ("r", "z", "n")):
        return "premalo"
    if (p["n"] < MIN_N or p.get("n_odv", p["n"]) < MIN_ODVOJENIH or min(a["n"], b["n"]) < MIN_DIO
            or (p.get("strane") and min(p["strane"]) < MIN_STRANA)):
        return "premalo"
    if a["r"] * b["r"] <= 0 or a["r"] * p["r"] <= 0 or abs(p["r"]) < p.get("min", MIN_VEZA):
        return "nema"
    if min(abs(a["z"]), abs(b["z"])) >= Z_DIO and abs(p["z"]) >= max(Z_NAZNAKA, NormalDist().inv_cdf(1 - .025 / max(1, m))):
        return "potvrdeno"
    return "naznaka" if abs(p["z"]) >= Z_NAZNAKA else "nema"


def slucajnost(levels, m):
    """The block guard: True when a block of m checks shows hints, but no more than chance alone gives: about m / 20, rounded
    up, so a lone hint of a small block is never shown (review: in noise 66 of 150 blocks of 14 checks showed one)."""
    k = sum(1 for x in levels if x == "naznaka")
    return 0 < k <= math.ceil(m / 20)


def bez_slucajnih(razine):
    """{link: level} of a whole block as it may be said: hints that are no more than chance gives (slucajnost) are "nema"."""
    return {k: "nema" if v == "naznaka" else v for k, v in razine.items()} if slucajnost(razine.values(), len(razine)) else razine


def _boot(rows, stat):
    """The spread of stat(sums) over moving blocks of BLOK_D neighbouring days (they are alike, so single days would look
    surer than they are). rows: tuples of numbers; stat takes the tuple of their sums. The same draw every time."""
    n = len(rows)
    if n < 2 * BLOK_D:
        return None
    w = len(rows[0])
    sums = [tuple(sum(r[j] for r in rows[i:i + BLOK_D]) for j in range(w)) for i in range(n - BLOK_D + 1)]
    rnd, k, got = random.Random(25), max(2, round(n / BLOK_D)), []
    for _ in range(IZVLACENJA):
        pick = [sums[rnd.randrange(len(sums))] for _ in range(k)]
        v = stat(tuple(map(sum, zip(*pick))))
        if v is not None:
            got.append(v)
    if len(got) < IZVLACENJA / 2:
        return None
    mean = sum(got) / len(got)
    return math.sqrt(sum((v - mean) ** 2 for v in got) / (len(got) - 1))


def _r(s):
    n, x, y, xx, yy, xy = s
    vx, vy = xx - x * x / n, yy - y * y / n
    return None if vx <= 1e-12 or vy <= 1e-12 else (xy - x * y / n) / math.sqrt(vx * vy)


def _dif(s):
    a, ya, _yya, b, yb, _yyb = s
    return ya / a - yb / b if a and b else None


def _ocjena(rows, stat, obicna):
    """{"r", "z", "n"} of one part; the uncertainty is the LARGER of the blocks' and of plain counting."""
    out = {"r": None, "z": None, "n": len(rows)}
    if len(rows) < 4:
        return out
    r = stat(tuple(map(sum, zip(*rows))))
    if r is None:
        return out
    se = [x for x in (_boot(rows, stat), obicna(rows, r)) if x]
    out["r"] = round(r, 4)
    out["z"] = round(r / max(se), 3) if se else None
    return out


def _cijelo(rows, stat, obicna):
    h = len(rows) // 2
    return {**_ocjena(rows, stat, obicna), "stariji": _ocjena(rows[:h], stat, obicna),
            "noviji": _ocjena(rows[h:], stat, obicna)}


def veza(xs, ys):
    """The link (-1 to 1) of two series in the order of time, with both halves, as level() reads it."""
    n = len(xs)
    if not n:
        return {"r": None, "z": None, "n": 0, "stariji": None, "noviji": None, "min": MIN_VEZA}
    mx, my = sum(xs) / n, sum(ys) / n
    rows = [(1, x - mx, y - my, (x - mx) ** 2, (y - my) ** 2, (x - mx) * (y - my)) for x, y in zip(xs, ys)]
    return {**_cijelo(rows, _r, lambda q, r: math.sqrt(max(1e-9, 1 - r * r) / (len(q) - 2))), "min": MIN_VEZA}


def razlika(ys, flags):
    """How much higher y is on the flagged days than on the others, in the order of time, as level() reads it."""
    rows = [(1, y, y * y, 0, 0, 0) if f else (0, 0, 0, 1, y, y * y) for y, f in zip(ys, flags)]

    def obicna(q, _d):
        a, ya, yya, b, yb, yyb = map(sum, zip(*q))
        if a < 2 or b < 2:
            return None
        return math.sqrt(max(0.0, yya / a - (ya / a) ** 2) / (a - 1) + max(0.0, yyb / b - (yb / b) ** 2) / (b - 1))
    k = sum(1 for f in flags if f)
    return {**_cijelo(rows, _dif, obicna), "strane": [k, len(rows) - k], "min": MIN_RAZLIKA}


# ---------- the ledger ---------------------------------------------------------------------------------------------------

SCHEMA = ("CREATE TABLE IF NOT EXISTS veze (kljuc TEXT PRIMARY KEY, stanje TEXT, od INTEGER, prije TEXT, prije_od INTEGER, "
          "n INTEGER, dan INTEGER, novo TEXT, noci INTEGER)")


def oznaka(p, m=1):
    """level() with its direction: "naznaka+", "potvrdeno-", "nema", "premalo"."""
    x = level(p, m)
    return x + ("+" if p["r"] > 0 else "-") if x in ("naznaka", "potvrdeno") else x


def razina(stanje):
    return (stanje or "").rstrip("+-") or None


def knjiga(con, veze, now, m=None):
    """Write today's results into the ledger and return {key: {"stanje", "od", "prije", "prije_od"}} of the keys.
    veze: {key: p}. The first result stands at once; later the level (or its direction) changes only when NOCI days in a
    row gave the same new one. A second run on the same day changes nothing. The caller commits."""
    con.execute(SCHEMA)
    day, m, out = int(now) // D * D, m or len(veze), {}
    for k, p in veze.items():
        x, n = oznaka(p, m), int((p or {}).get("n") or 0)
        r = con.execute("SELECT stanje, od, prije, prije_od, dan, novo, noci FROM veze WHERE kljuc=?", (k,)).fetchone()
        if r is None:
            s, od, prije, prije_od, novo, noci = x, day, None, None, None, 0
        else:
            s, od, prije, prije_od, dan, novo, noci = r
            if day <= dan:   # the same day again (or a clock that went back): what stands, stands
                out[k] = {"stanje": s, "od": od, "prije": prije, "prije_od": prije_od}
                continue
            if x == s:
                novo, noci = None, 0
            else:
                novo, noci = x, noci + 1 if x == novo else 1
                if noci >= NOCI:
                    s, od, prije, prije_od, novo, noci = x, day, s, od, None, 0
        con.execute("INSERT OR REPLACE INTO veze VALUES (?,?,?,?,?,?,?,?,?)", (k, s, od, prije, prije_od, n, day, novo, noci))
        out[k] = {"stanje": s, "od": od, "prije": prije, "prije_od": prije_od}
    return out


def nestala(x, now):
    """The day a hint began when it is gone since at most NESTALA_D days, else None. x: one value of knjiga()."""
    x = x or {}
    if razina(x.get("prije")) in ("naznaka", "potvrdeno") and razina(x.get("stanje")) in ("nema", "premalo") \
            and now - (x.get("od") or 0) <= NESTALA_D * D:
        return x.get("prije_od")
    return None


# ---------- the words ----------------------------------------------------------------------------------------------------

_MJ = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def datum(ts):
    t = time.gmtime(int(ts))
    return f"{t.tm_mday}.{t.tm_mon}.", f"{t.tm_mday} {_MJ[t.tm_mon - 1]}"


def broj(x, dec=0):
    """A number in both languages: ("1 498", "1,498"), ("2,6", "2.6"); the space does not break, as in ui/redak.num."""
    en = f"{x:,.{dec}f}".replace("-", "−")
    return en.translate(str.maketrans(",.", "\u00a0,")), en


def mnozina(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def od100(x):
    """A share as "of 100"; a share that is not nothing (or not everything) never reads 0 (or 100)."""
    return max(1, min(99, round(100 * x))) if 0 < x < 1 else round(100 * x)


def _u(t, i, kw):
    return t.format(**{k: (v[i] if isinstance(v, tuple) else broj(v)[i] if isinstance(v, int) else v) for k, v in kw.items()})


def S(case, hr, en, lvl=None, veza_n=None, dana=None, **kw):
    """{"case", "level", "hr", "en", "red": (the level's line in both languages) or None}. A value of kw is a pair
    (Croatian, English), a whole number (written in each language's way) or the same text for both. veza_n: how many links
    the block checked (said with a hint); dana: on how many days the link rests, or (such days, all days)."""
    red = None
    if lvl in RAZINA:
        extra = ["", ""]
        if dana:
            od = isinstance(dana, tuple)
            x = {"k": dana[0], "n": dana[1]} if od else {"n": dana, "d": (mnozina(dana, "dan", "dana", "dana"), "")}
            t = (" Takvih je dana bilo {k} od {n}.", " There were {k} such days of {n}.") if od else \
                (" Gledali smo {n} {d}.", " We looked at {n} days.")
            extra = [_u(t[i], i, x) for i in (0, 1)]
        if lvl == "naznaka" and veza_n:
            v = mnozina(veza_n, "takvu vezu", "takve veze", "takvih veza"), "link" if veza_n == 1 else "links"
            extra = [extra[i] + _u(PROVJERENO[i], i, {"m": veza_n, "v": v}) for i in (0, 1)]
        red = tuple(RAZINA[lvl][i] + extra[i] for i in (0, 1))
    return {"case": case, "level": lvl, "hr": _u(hr, 0, kw), "en": _u(en, 1, kw), "red": red}


def staro(ts, now, granica=STARO_S):
    """The sentence of data too old for a conclusion, None while they are fresh. ts: the time the data go up to."""
    if ts and now - ts <= granica:
        return None
    if not ts:
        return S("nema_podataka", "Još nemamo podataka za zaključak.", "We have no data for a conclusion yet.")
    return S("staro", "Ovi podaci su od {d}, pa danas ne donosimo zaključak.",
             "This data is from {d}, so we draw no conclusion today.", d=datum(ts))


def dodaj_nestalu(s, od):
    """The sentence with the line that a hint from `od` is gone (None: unchanged)."""
    if od:
        s["red"] = tuple(NESTALA[i].format(d=datum(od)[i]) for i in (0, 1))
    return s


def tekst(s):
    """Only the sentence, both languages (the page shows one)."""
    if not s:
        return ""
    return "".join(f'<div class="zk-{j}" lang={j} translate=no><p class=zk1>{esc(s[j])}</p>'
                   + (f"<p class=zk2>{esc(s['red'][i])}</p>" if s.get("red") else "") + "</div>"
                   for i, j in enumerate(("hr", "en")))


def blok(s, brojke="", sid=None):
    """The sentence first, the numbers closed under it. brojke: finished HTML; "" = no closed part."""
    at = f' id="{esc(sid)}"' if sid else ""
    return tekst(s) + (f"<details class=zk-b{at}><summary>Prikaži brojke</summary>{brojke}</details>" if brojke else "")
