"""One conclusion from everything the home screen and the macro store hold (23.12.2026., vlasnik: "želim da AI iz svih
podataka koje imamo na početnom ekranu donese nekakav zaključak. Tržište bi moglo gore ili dolje zbog toga i toga").

Source "zakljucak" of the hourly macro pass (makrosit/collect.SOURCES, after the sources it reads). The pass writes a new
conclusion only every EVERY_S (6 h), and sooner when BTC's last move changed (key_of).

  facts()   pure: the fresh stored numbers as short sentences in both languages, each with its age and its usual reading:
            1 speaks for up, -1 for down, None = background, never a reason. A late or missing source is left out, never
            guessed. ALWAYS background, because our history does not show that they tell what comes next: the last move and
            what the bets with borrowed money did during it (28.12.: makrosit/btcminuta.py); the whole market's last day (Bitcoin moves
            with it, and since September 2020 BTC was higher a day later in about 47 % of the days after a rise of 1 % or more
            and in about 54 % after such a fall); how similar moves ended (of 16 looks one stands
            out, and its neighbours in time do not).
  ask()     one call of a cheap model through critic/openai_api with a strict JSON schema; the second model once, when the
            first is not there (404, or 403 naming the model; the rest of that UTC day it is asked directly).
  check()   the AI only CHOOSES: the direction, how sure, and the ids of the strongest reasons in order. No text of its own
            is ever read, so it cannot invent a number or an event, turn a fact around or give advice.
  text()    the sentences, built from the stored facts of the chosen ids.
  rules()   the same choice counted from the same facts, without AI: no key, cap 0, cap reached, an error or a rejected
            choice. The page labels it as such.

Cost: own cap DAY_USD (0.05 USD a UTC day at most; ZAKLJUCAK_AI_USD_DAY may only lower it, 0 = off) and MAX_CALLS calls a
day, from the ledger table zk_ai. The most a call can cost (openai_api.max_cost) is booked BEFORE it is sent, in one
transaction with the cap check, and corrected by the answer; without an answer it stays. One request a call, no silent
retry. Every call also goes to usage/meter ("openai", "zakljucak"). Replayed on 121 days: 5 texts on a usual day, 10 at most,
so about 0.01 USD a day.
Honesty: every conclusion is stored (zk) with BTC's price (only from a report under PRICE_MAX old, else it is not scored)
and scored 24 h and 7 days later from the prices this database already holds (no request). score() counts AI conclusions
with a direction only, at most one per 24 h, so that the same day is not counted four times.

ANALYSIS ONLY: nothing that trades reads this.
"""
import json
import os
import sqlite3
import time

H, D = 3600, 86400
EVERY_S, MARGIN = 6 * H, 600
HIDE = 12 * H
REPORT_MAX = 3 * H           # no conclusion without a fresh Bitcoin report
PRICE_MAX = H                # an older price would count what happened before the conclusion
MAX_CALLS, DAY_CAP = 10, 0.05
MAX_OUT = 2000
TIMEOUT_S = 60
SCORE_MIN = 20
INFL_MIN = 5                 # fewer influencers with a stance are not "the influencers"
MODEL, EFFORT = os.environ.get("ZAKLJUCAK_AI_MODEL") or "gpt-6-luna", "low"
MODEL2, EFFORT2 = "gpt-6.1-terra", "none"
METER = True                 # tests: False (no usage.db write)
CALL = None                  # tests: a stand-in for openai_api.call_json (no network)
BIVSI = '"fact": "pool"'     # 28.12.: a reason from the map of estimated liquidations, which is no longer given: a stored
                             # conclusion that uses it is not shown and the next pass writes a new one

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS zk (ts INTEGER PRIMARY KEY, src TEXT, model TEXT, key TEXT, price REAL, lean TEXT, data TEXT,
    facts TEXT, why TEXT, p24 REAL, p7 REAL);
CREATE TABLE IF NOT EXISTS zk_ai (id INTEGER PRIMARY KEY, ts INTEGER, model TEXT, tin INTEGER, tout INTEGER, usd REAL,
    ok INTEGER, status INTEGER, err TEXT);
"""


def day_usd():
    try:
        v = float(os.environ.get("ZAKLJUCAK_AI_USD_DAY") or DAY_CAP)
    except ValueError:
        v = DAY_CAP
    return max(0.0, min(DAY_CAP, v))


# ---------- the facts ---------------------------------------------------------------------------------------------------

def facts(M, d, x=None):
    """[{"id", "hr", "en", "reading", "age_h", "c_hr", "c_en"}] (c_*: the same as a clause after "jer" / "because", only
    where it can be a reason). M: tumac.snapshot(); d: the Bitcoin report; x: {"range", "jumped", "calls", "infl"}."""
    from makrosit import btcminuta as B
    from makrosit.tumac import chg_over, num, pct, price, usd
    from ui import btcminuta as U
    x, now, st = x or {}, M["now"], M.get("status") or {}
    out = []

    def p(v, dec=1, signed=False):
        return {lang: pct(v, lang, dec, signed) for lang in ("hr", "en")}

    def add(fid, src, reading, hr, en, c_hr=None, c_en=None):
        ts = src if isinstance(src, (int, float)) else (st.get(src) or {}).get("ok_ts")
        out.append({"id": fid, "hr": hr, "en": en, "reading": reading, "age_h": max(0, round((now - ts) / H)) if ts else None,
                    "c_hr": c_hr, "c_en": c_en})
    bts, mv = d["ts"], d.get("mv")
    ph, pe = price(d["price"], "hr"), price(d["price"], "en")
    dy = d.get("day") or {}
    if not mv and dy.get("sign"):
        c = p(abs(dy["chg"]))
        add("move", bts, None, f"Bitcoin vrijedi {ph} i u zadnja 24 sata je {'porastao' if dy['sign'] > 0 else 'pao'} {c['hr']}.",
            f"Bitcoin is worth {pe} and {'rose' if dy['sign'] > 0 else 'fell'} {c['en']} in the last 24 hours.")
    elif not mv:
        add("move", bts, None, f"Bitcoin vrijedi {ph} i u zadnja 24 sata nije napravio veliki pokret.",
            f"Bitcoin is worth {pe} and made no big move in the last 24 hours.")
    else:
        up, x1, k = mv["sign"] > 0, p(abs(mv["pct"])), p(min(1, max(0, mv["kept"])), 0)
        gone = mv["kept"] <= B.GONE
        add("move", bts, None,
            f"Bitcoin vrijedi {ph}. Zadnji veći pokret bio je {'skok' if up else 'pad'} od {x1['hr']}, "
            + ("ali ga gotovo više nema." if gone else f"a od njega je ostalo {k['hr']}."),
            f"Bitcoin is worth {pe}. Its last bigger move was a {'jump' if up else 'fall'} of {x1['en']}, "
            + ("but it is almost gone." if gone else f"and {k['en']} of it is still there."))
    _step, word = B.scale(d)
    jedna = (" na jednoj velikoj burzi", " on one large exchange")          # one exchange is not the market: the fee and the big players are always read on one,
    gdje = ("", "") if d.get("scope") == "all" else jedna                      # the open bets until all of them have enough days (makrosit/oklade.points)
    if word != "nodata":
        a, b = ("Za vrijeme zadnjeg pokreta", "During the last move") if mv else ("U zadnja 24 sata", "In the last 24 hours")
        ch, ce = {"leverage": ("stizale su nove oklade s posuđenim novcem", "new bets with borrowed money came"),
                  "closing": ("oklade s posuđenim novcem su se zatvarale", "bets with borrowed money were being closed"),
                  "flat": ("oklade s posuđenim novcem jedva su se promijenile", "bets with borrowed money hardly changed"),
                  "usual": ("oklade s posuđenim novcem mijenjale su se kao i inače", "bets with borrowed money changed as they usually do")}[word]
        add("kind", bts, None, f"{a}{gdje[0]} {ch}. Je li to važno za dalje, još ne znamo.", f"{b} {ce}{gdje[1]}. Whether that matters for what comes next, we do not know yet.")
    h = d.get("hist")
    if h and h.get("usual") and h["n"] >= B.HIST_MIN:
        a, b = p(h["up7"] / h["n"], 0), p(h["usual"]["up7"], 0)
        add("history", bts, None, f"Nakon {h['n']} sličnih pokreta cijena je 7 dana poslije bila viša u {a['hr']} slučajeva, a obično je u {b['hr']}.",
            f"After {h['n']} similar moves the price was higher 7 days later in {a['en']} of cases, and usually it is in {b['en']}.")
    v = B.vrste(d.get("_mjesto"))
    if v:
        k, n = (v["up"]["with"][j] + v["down"]["with"][j] for j in (0, 1))
        add("coins", bts, None, f"Kad je Bitcoin naglo skočio ili pao, veliki coini išli su s njim u {k} od {n} {U.plural(n, ('slučaja', 'slučaja', 'slučajeva'), 'hr')}.",
            f"The big coins went together with Bitcoin in {k} of its {n} sudden moves.")
    if d.get("ma200"):
        up = d["price"] >= d["ma200"]
        add("trend", bts, 1 if up else -1, f"Cijena je {'viša' if up else 'niža'} od prosjeka zadnjih 200 dana.",
            f"The price is {'above' if up else 'below'} its average of the last 200 days.",
            f"je cijena {'iznad' if up else 'ispod'} prosjeka zadnjih 200 dana (znak {'snage' if up else 'slabosti'})",
            f"the price is {'above' if up else 'below'} its average of the last 200 days (a sign of {'strength' if up else 'weakness'})")
    f = d.get("fund")
    if f is not None:
        if f >= B.FUND_HOT:
            add("funding", bts, -1, f"Naknada za oklade na rast Bitcoina{jedna[0]} je visoka: mnogi se ondje već klade na rast.",
                f"The fee for bets on a rise of Bitcoin{jedna[1]} is high: many there are already betting on it.",
                f"se{jedna[0]} već mnogi klade na rast, a tada dio ljudi čeka preokret", f"many{jedna[1]} are already betting on a rise, and some then expect a turn")
        elif f <= B.FUND_NEG:
            add("funding", bts, 1, f"Naknadu za oklade na Bitcoin{jedna[0]} plaćaju oni koji se klade na pad: mnogi ondje već očekuju pad.",
                f"The fee for bets on Bitcoin{jedna[1]} is paid by those betting on a fall: many there already expect one.",
                f"se{jedna[0]} već mnogi klade na pad, a tada dio ljudi čeka preokret", f"many{jedna[1]} are already betting on a fall, and some then expect a turn")
        else:
            add("funding", bts, None, f"Naknada za oklade na Bitcoin{jedna[0]} je obična.", f"The fee for bets on Bitcoin{jedna[1]} is normal.")
    oi = d.get("bets")
    if oi:
        c = p(abs(oi["now"]))
        w = (("prije skoka", "before the jump") if mv and mv["sign"] > 0 else ("prije pada", "before the fall") if mv else
             ("dan prije", "a day earlier"))
        more = oi["now"] > 0
        if round(abs(oi["now"]) * 100, 1) == 0:
            add("bets", bts, None, f"Otvorenih oklada na Bitcoin{gdje[0]} je otprilike jednako kao {w[0]}.", f"There are about as many open bets on Bitcoin{gdje[1]} as {w[1]}.")
        else:
            add("bets", bts, None, f"Otvorenih oklada na Bitcoin{gdje[0]} je {c['hr']} {'više' if more else 'manje'} nego {w[0]}.",
                f"There are {c['en']} {'more' if more else 'fewer'} open bets on Bitcoin{gdje[1]} than {w[1]}.")
    hr = ((M.get("hrpe") or {}).get("coini") or {}).get("BTC")
    if hr:           # 28.12.: background only: our check found no link with where the price goes next (makrosit/hrpe_povijest.json)
        from ui import makro_hrpe
        add("pool", "hl_karta", None, *(makro_hrpe.zakljucak(lang, "BTC", hr) for lang in ("hr", "en")))
    fg = M.get("fng") or []
    if fg:
        day, g = fg[-1][0], int(round(fg[-1][1]))
        a, b = (("velik strah", "great fear") if g <= 25 else ("strah", "fear") if g < 45 else ("ni strah ni pohlepa", "neither fear nor greed")
                if g <= 55 else ("pohlepa", "greed") if g < 75 else ("velika pohlepa", "great greed"))
        add("fear", day, 1 if g <= 25 else -1 if g >= 75 else None, f"Indeks straha i pohlepe je {g} od 100: {a}." + (" Tada mnogi čekaju preokret." if g <= 25 or g >= 75 else ""),
            f"The fear and greed index is {g} of 100: {b}." + (" Many then wait for a turn." if g <= 25 or g >= 75 else ""),
            f"{'se ljudi jako boje' if g <= 25 else 'su ljudi jako pohlepni'}, a mnogi tada čekaju preokret",
            f"people are very {'afraid' if g <= 25 else 'greedy'}, and many then expect a turn")
    c = (M.get("dom") or {}).get("mcap_chg24")
    if c is not None:
        c = c / 100          # the source gives percent
        a = p(abs(c))
        if round(abs(c) * 100, 1) == 0:
            add("market", "cg_global", None, "Cijelo kripto tržište vrijedi otprilike jednako kao dan prije.", "The whole crypto market is worth about the same as a day earlier.")
        else:
            add("market", "cg_global", None, f"Cijelo kripto tržište vrijedi {a['hr']} {'više' if c > 0 else 'manje'} nego dan prije.",
                f"The whole crypto market is worth {a['en']} {'more' if c > 0 else 'less'} than a day earlier.")
    tot = (M.get("stable") or {}).get("total") or []
    c = chg_over(tot, 30) if tot else None
    if c is not None:
        a = p(abs(c))
        rd = 1 if c >= .01 else -1 if c <= -.005 else None
        if round(abs(c) * 100, 1) == 0:
            add("stable", "stable", None, "Digitalnih dolara na kripto tržištu je otprilike jednako kao prije 30 dana.", "There are about as many digital dollars in crypto as 30 days ago.")
        else:
            add("stable", "stable", rd, f"Digitalnih dolara na kripto tržištu je {a['hr']} {'više' if c > 0 else 'manje'} nego prije 30 dana. Njima se kupuju coini.",
                f"There are {a['en']} {'more' if c > 0 else 'fewer'} digital dollars in crypto than 30 days ago. Coins are bought with them.",
                f"je digitalnih dolara {'više' if c > 0 else 'manje'} nego prije mjesec dana", f"there are {'more' if c > 0 else 'fewer'} digital dollars than a month ago")
    try:
        from makrosit import novac
        m2 = (novac.view(M.get("novac")) or {}).get("m2") or {}
    except Exception:  # noqa: BLE001
        m2 = {}
    if m2.get("yoy") is not None and now - m2["last"] <= 110 * D:
        c = m2["yoy"]
        a = p(abs(c))
        add("money", m2["last"], 1 if c >= .02 else -1 if c < 0 else None,
            f"Novca u SAD-u je {a['hr']} {'više' if c > 0 else 'manje'} nego prije godinu dana.",
            f"There is {a['en']} {'more' if c > 0 else 'less'} money in the US than a year ago.",
            f"novca u SAD-u ima {'više' if c > 0 else 'manje'} nego prije godinu dana, pa ga {'više' if c > 0 else 'manje'} može doći i u kripto",
            f"there is {'more' if c > 0 else 'less'} money in the US than a year ago, so {'more' if c > 0 else 'less'} of it can reach crypto")
    q = x.get("infl")
    if q and (q.get("n") or 0) >= INFL_MIN and now - (q.get("ts") or 0) <= 2 * D:
        rd = {"bull": 1, "bear": -1}.get(q.get("lean"))
        a, b = {1: ("rast", "a rise"), -1: ("pad", "a fall")}.get(rd, (None, None))
        add("influencers", q["ts"], rd,
            f"Najtočniji influenceri (njih {q['n']}) zajedno {'očekuju ' + a if a else 'nemaju jasan stav'}.",
            f"The {q['n']} most accurate influencers together {'expect ' + b if b else 'have no clear view'}.",
            f"najtočniji influenceri zajedno očekuju {a}", f"the most accurate influencers together expect {b}")
    w = {"long_usd": hr["l_usd"], "short_usd": hr["s_usd"]} if hr else (((M.get("kitovi") or {}).get("coins")) or {}).get("BTC") or {}      # hr: the accounts with the largest bets (likvhl.py)
    lo, sh = w.get("long_usd") or 0, w.get("short_usd") or 0
    if lo + sh > 0:
        rd = 1 if lo >= 1.5 * sh else -1 if sh >= 1.5 * lo else None
        a = {lang: (usd(lo, lang), usd(sh, lang)) for lang in ("hr", "en")}
        add("whales", (M["hrpe"].get("ts") or "hl_karta") if hr else M["kitovi"].get("ts") or "hl_kitovi", rd,
            f"Veliki igrači{jedna[0]} drže {a['hr'][0]} oklada na rast i {a['hr'][1]} oklada na pad Bitcoina.",
            f"Big players{jedna[1]} hold {a['en'][0]} of bets on a rise and {a['en'][1]} of bets on a fall of Bitcoin.",
            f"veliki igrači{jedna[0]} drže više oklada na {'rast' if rd == 1 else 'pad'}", f"big players{jedna[1]} hold more bets on a {'rise' if rd == 1 else 'fall'}")
    for fid, hr, en in (("range", "Praćenih tokena koji su sada u svom rasponu cijene: {n}.", "Tracked tokens now inside their price range: {n}."),
                        ("jumped", "Praćenih tokena koji su skočili u zadnjih 7 dana: {n}.", "Tracked tokens that jumped in the last 7 days: {n}."),
                        ("calls", "Novih poziva influencera u zadnja 24 sata: {n}.", "New influencer calls in the last 24 hours: {n}.")):
        if x.get(fid) is not None:
            add(fid, now, None, hr.format(n=num(x[fid], "hr")), en.format(n=num(x[fid], "en")))
    return out


def home(now):
    """The counts of the home screen's own blocks and the influencers' stance; a block that cannot be read is absent."""
    out = {}

    def rng():
        from ui import midcaplist, tokens
        rows = tokens._raspon_rows({t["mint"] for t in midcaplist.load20(now)["tokens"]}, now)
        return None if rows is None else len(rows)

    def jumped():
        from ui import midcaplist
        m = midcaplist.load20(now)
        return m["pumped7"] if now - (m["updated"] or 0) <= D else None

    def calls():
        from ui import pregledsvjeze as PS
        return len(PS.pozivi(now, stats={}, n=1000)) or None      # none found may also mean nothing was read

    def infl():
        from makroinf import web
        from ui import xsvjeze
        if not xsvjeze.za_sada("makro", now):   # 25.12.: scored again every 30 min, but from old posts
            return None
        v = web.view(fresh=True, now=now) or {}
        return {**v["index"], "ts": v.get("ts")} if v.get("index") and v.get("ts") else None
    for k, f in (("range", rng), ("jumped", jumped), ("calls", calls), ("infl", infl)):
        try:
            v = f()
            if v is not None:
                out[k] = v
        except Exception:  # noqa: BLE001 - one block never stops the conclusion
            pass
    return out


# ---------- the choice and its text -------------------------------------------------------------------------------------

LEAD = 4                     # reasons more on one side: "medium"; that many against the choice, or "even" in spite of
                             # them: not a view of these facts
CHANGE = ("Mišljenje bi promijenio novi nagli pokret Bitcoina ili kad bi se više ovih znakova okrenulo.",
          "A new sudden move of Bitcoin, or several of these signs turning, would change this view.")


def sides(fs):
    return [f for f in fs if f["reading"] == 1], [f for f in fs if f["reading"] == -1]


def text(lean, sure, up, dn, n):
    """The stored conclusion: every sentence from the facts themselves. up, dn: the chosen facts, the strongest first; n:
    how many facts speak for up and for down in all."""
    out = {"lean": lean, "sure": sure, "n": list(n), "change_hr": CHANGE[0], "change_en": CHANGE[1]}
    for lang, go, both, plus, thin, none in (
            ("hr", {1: "Tržište bi moglo gore jer ", -1: "Tržište bi moglo dolje jer "}, ". Ali moglo bi i dolje jer ", ". Uz to ",
             ", ali to je premalo za jasan smjer", "Tržište bi moglo i gore i dolje jer se nijedan znak ne ističe"),
            ("en", {1: "The market could go up because ", -1: "The market could go down because "}, ". But it could also go down because ", ". Also, ",
             ", but that is too little for a clear direction", "The market could go either way because no sign stands out")):
        c = "c_" + lang
        if lean != "even":
            s = go[1 if lean == "up" else -1] + plus.join(f[c] for f in (up if lean == "up" else dn)[:2])
        elif up and dn:
            s = go[1] + up[0][c] + both + dn[0][c]
        else:
            s = go[1 if up else -1] + (up or dn)[0][c] + thin if up or dn else none
        out["conclusion_" + lang] = s + "."
    for k, side in (("up", up), ("down", dn)):
        out[k] = [{"fact": f["id"], "hr": f["hr"], "en": f["en"]} for f in side]
    return out


def rules(fs):
    """The conclusion counted from the facts: more reasons for up than for down, or the other way round."""
    up, dn = sides(fs)
    k = len(up) - len(dn)
    return text("up" if k >= 2 else "down" if k <= -2 else "even", "medium" if abs(k) >= LEAD else "weak", up, dn, (len(up), len(dn)))


# ---------- the AI --------------------------------------------------------------------------------------------------------

INSTR = """You read the crypto market from a list of facts. Each fact has an id, a text in Croatian (hr) and English (en),
its age in hours and "speaks_for": up, down, or background.
Decide which way the market could go: lean = up, down, or even when the reasons are balanced or weak (never even
when one side has 4 or more facts more than the other), and how sure you are: weak or medium. Nothing here is a proven
signal, so weak is the normal answer.
- up: the ids of the 2 or 3 strongest facts that speak for up, the strongest first; down: the same for down. Fewer only
  when there are fewer such facts, an empty list when there is none. Use each id once.
- Background facts are context: never give them as a reason.
- You write no text. The page shows the facts you choose in its own words."""

_IDS = {"type": "array", "items": {"type": "string"}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["lean", "sure", "up", "down"],
          "properties": {"lean": {"type": "string", "enum": ["up", "down", "even"]},
                         "sure": {"type": "string", "enum": ["weak", "medium"]}, "up": _IDS, "down": _IDS}}


def check(a, fs):
    """(the conclusion's text, None) or (None, why the choice is rejected)."""
    if not isinstance(a, dict) or a.get("lean") not in ("up", "down", "even") or a.get("sure") not in ("weak", "medium"):
        return None, "oblik"
    by, picked = {f["id"]: f for f in fs}, []
    up, dn = sides(fs)
    for side, have, sign in (("up", up, 1), ("down", dn, -1)):
        ids = a.get(side)
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
            return None, "oblik"
        if not min(2, len(have)) <= len(ids) <= 3 or len(set(ids)) < len(ids):
            return None, f"{side}: broj razloga"
        if any(x not in by or by[x]["reading"] != sign for x in ids):
            return None, f"{side}: razlog bez podatka"
        picked.append([by[x] for x in ids])
    lead = len(up) - len(dn)
    lead = -abs(lead) if a["lean"] == "even" else lead if a["lean"] == "up" else -lead
    if a["lean"] != "even" and not picked[a["lean"] == "down"]:
        return None, "smjer bez razloga"
    if lead <= -LEAD:
        return None, "smjer protiv većine znakova"
    return text(a["lean"], "medium" if a["sure"] == "medium" and lead >= LEAD else "weak", *picked, (len(up), len(dn))), None


def spent(con, now):
    """(USD, calls) of this UTC day."""
    r = con.execute("SELECT COALESCE(SUM(usd), 0), COUNT(*) FROM zk_ai WHERE ts >= ?", (int(now) // D * D,)).fetchone()
    return float(r[0]), int(r[1])


def _reserve(con, now, model, est):
    """The ledger row of a call about to be sent, booked at the most it can cost; None when the caps leave no room. One
    transaction, so two passes at once cannot both take the last place, and a killed process leaves the cost booked."""
    con.commit()
    con.execute("BEGIN IMMEDIATE")
    usd, n = spent(con, now)
    row = None
    if n < MAX_CALLS and usd + est <= day_usd():
        row = con.execute("INSERT INTO zk_ai (ts, model, usd, ok, err) VALUES (?,?,?,0,'bez odgovora')", (int(now), model, est)).lastrowid
    con.commit()              # no open write while the answer is awaited: other jobs write to this database
    return row


def _settle_call(con, row, usage, usd, ok, status=None, err=None):
    u = usage or {}
    con.execute("UPDATE zk_ai SET tin=?, tout=?, usd=?, ok=?, status=?, err=? WHERE id=?",
                (u.get("in"), u.get("out"), usd, int(ok), status, (err or "")[:120] or None, row))
    con.commit()
    if METER:
        try:
            from usage import meter
            meter.record("openai", "zakljucak", amount=float(usd or 0), error=not ok)
        except Exception:  # noqa: BLE001 - a lost count never stops the pass
            pass


def ask(con, fs, now):
    """(the checked conclusion, model, None) or (None, None, why the rules write this one)."""
    from critic import openai_api as A
    if day_usd() <= 0:
        return None, None, "isključeno"
    if CALL is None and not A.has_key():
        return None, None, "nema ključa"
    say = {1: "up", -1: "down"}
    user = json.dumps([{"id": f["id"], "hr": f["hr"], "en": f["en"], "age_h": f["age_h"], "speaks_for": say.get(f["reading"], "background")}
                       for f in fs], ensure_ascii=False)
    gone = con.execute("SELECT 1 FROM zk_ai WHERE ts >= ? AND model = ? AND status IN (403, 404)", (int(now) // D * D, MODEL)).fetchone()
    for model, effort in ((MODEL, EFFORT), (MODEL2, EFFORT2))[1 if gone else 0:]:
        est = A.max_cost(model, len(INSTR) + len(user) + len(json.dumps(SCHEMA)), MAX_OUT)
        try:
            row = _reserve(con, now, model, est)
        except sqlite3.OperationalError:      # another job holds the database: nothing is booked, so nothing is sent
            con.rollback()
            return None, None, "baza zauzeta"
        if row is None:
            return None, None, "dnevni strop"
        try:
            r = (CALL or A.call_json)(model, INSTR, user, SCHEMA, "market_view", MAX_OUT, effort, timeout=TIMEOUT_S, retries=0)
            data, usage, used, usd = r["data"], r.get("usage"), r.get("model") or model, float(r.get("cost_usd") or 0)
        except Exception as e:  # noqa: BLE001 - whatever broke, the rules write the text and the call stays booked
            status, usage = getattr(e, "status", None), getattr(e, "usage", None)
            # no status: the network broke, the call may still be billed
            usd = A.cost(getattr(e, "model", None) or model, usage) if usage else est if status is None else 0.0
            _settle_call(con, row, usage, usd, False, status, f"{type(e).__name__}: {e}")
            if status == 404 or (status == 403 and "model" in str(e).lower()):
                continue
            return None, None, "AI nije odgovorio"
        try:
            out, why = check(data, fs)
        except Exception as e:  # noqa: BLE001
            out, why = None, type(e).__name__
        _settle_call(con, row, usage, usd, out is not None, None, why)
        return (out, used, None) if out else (None, None, f"odbijen izbor ({why})"[:120])
    return None, None, "model nije dostupan"


# ---------- storing, scoring, reading --------------------------------------------------------------------------------------

def ensure(con):
    con.executescript(SCHEMA_SQL)


def settle(con, now):
    """BTC's price 24 h and 7 days after every conclusion, from the stored hourly reports (no request)."""
    from makrosit import collect as C
    for col, d in (("p24", D), ("p7", 7 * D)):
        for (ts,) in con.execute(f"SELECT ts FROM zk WHERE {col} IS NULL AND ts <= ? AND ts >= ?",
                                 (int(now) - d, int(now) - d - 3 * D)).fetchall():
            r = C.near(con, "btcminuta", ts + d, within=2 * H)
            if r and r.get("price"):
                con.execute(f"UPDATE zk SET {col} = ? WHERE ts = ?", (r["price"], ts))


def score(con):
    """{"n", "k", "n7", "k7"}: AI conclusions with a direction that came true, one per 24 h (7 days) at most."""
    out = {}
    for col, d, s in (("p24", D, ""), ("p7", 7 * D, "7")):
        n = k = 0
        last = None
        for ts, lean, a, b in con.execute(f"SELECT ts, lean, price, {col} FROM zk WHERE src = 'ai' AND lean != 'even' "
                                          f"AND price IS NOT NULL AND {col} IS NOT NULL ORDER BY ts"):
            if b == a or (last is not None and ts - last < d - MARGIN):
                continue
            last, n = ts, n + 1
            k += (b > a) == (lean == "up")
        out["n" + s], out["k" + s] = n, k
    return out


def key_of(d):
    """What must be the same for the last conclusion to stand: the kind, the direction and whether the move is still there;
    on a calm day what carried it. Also the side of the 200-day average, which the card under the conclusion shows live."""
    from makrosit import btcminuta as B
    mv = d.get("mv")
    word = B.scale(d)[1].replace("usual", "flat")          # between these two nothing changes that the text stands on, so none of the paid calls is spent on it
    k = f"{word}:{mv['sign']}{':gone' if mv['kept'] <= B.GONE else ''}" if mv else f"day:{word}:{d['day']['sign']}" if B.sign_of(d) else f"calm:{word}"
    return k + (("|above" if d["price"] >= d["ma200"] else "|below") if d.get("ma200") else "")


# what each fact is made of: the names of stored rows and files (makrosit/izvori.OD), or a source itself
IZ = {"move": "btcminuta", "kind": "btcminuta", "history": "btcminuta btc_hl.json", "coins": "btc_hl.json", "trend": "btcminuta",
      "funding": "btcminuta", "bets": "btcminuta", "pool": "likv", "fear": "=altme", "market": "cg_global", "stable": "stable", "money": "=sluzbeno",
      "influencers": "=x", "whales": "hl_kitovi", "range": "=vlastito", "jumped": "=vlastito", "calls": "=x"}


IZ_NOVO = {"pool": ("likvidacije", "hl_karta"), "stable": ("stabilne", "male")}      # 28.12.: with this word in "novo" (izvori.json) the fact comes from that row


def _redci(id):
    from makrosit import izvori
    blok, novi = IZ_NOVO.get(id, (None, None))
    return novi if blok and izvori.novo(blok) else IZ.get(id, izvori.NEPOZNAT)


def izvori_od(fs, con):
    """The sources of all facts the choice was made from, so the conclusion goes with any of them."""
    from makrosit import collect as C, izvori
    from makrosit import btcminuta as B
    red, out = {"btc_hl.json": B.history()}, set()
    for f in fs:
        for ime in _redci(f["id"]).split():
            if ime[0] == "=":
                out.add(ime[1:])
                continue
            if ime not in red:
                red[ime] = C.latest(con, ime)[1]
            out.update(izvori.od(ime, red[ime]))
    return sorted(out)


def _path(con):
    return next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "main"), None) or None


def src_zakljucak(now, con):
    """One hourly pass: settle the old ones, write a new one when it is due. The row says only what was done."""
    from makrosit import collect as C, izvori, tumac
    ensure(con)
    settle(con, now)
    con.commit()
    ts, d = C.before(con, "btcminuta", now, REPORT_MAX)
    d = izvori.procisti("btcminuta", d, "app")          # 28.12.: only what the app may show can be a reason
    if not d:
        raise ValueError("nema svježeg izvještaja o Bitcoinu")
    last = con.execute("SELECT ts, key, data FROM zk ORDER BY ts DESC LIMIT 1").fetchone()
    key = key_of(d)
    if last and last[1] == key and now - last[0] < EVERY_S - MARGIN and BIVSI not in (last[2] or ""):
        return {"new": False}
    fs = facts(tumac.snapshot(now, _path(con), mjesto="app"), {**d, "_mjesto": "app"}, home(now))
    a, model, why = ask(con, fs, now)
    src = "ai" if a else "rules"
    a = a or rules(fs)
    a["_iz"] = izvori_od(fs, con)
    con.execute("INSERT OR REPLACE INTO zk (ts, src, model, key, price, lean, data, facts, why) VALUES (?,?,?,?,?,?,?,?,?)",
                (int(now), src, model, key, d["price"] if now - ts <= PRICE_MAX else None, a["lean"], json.dumps(a, ensure_ascii=False),
                 json.dumps(fs, ensure_ascii=False), why))
    con.commit()
    return {"new": True, "src": src, "why": why}


def load(path=None, mjesto="app"):
    """{"ts", "src", "score", **the texts} of the newest conclusion, or None (the page; read-only, no network)."""
    from makrosit import collect as C, izvori
    con = C.ro(path)
    if con is None:
        return None
    try:
        r = con.execute("SELECT ts, src, data FROM zk ORDER BY ts DESC LIMIT 1").fetchone()
        if not r or BIVSI in (r[2] or ""):
            return None
        z = json.loads(r[2])
        if not izvori.smije(izvori.od("zakljucak", z), mjesto):
            return None
        return {"ts": r[0], "src": r[1], "score": score(con), **z}
    except Exception:  # noqa: BLE001 - no table yet, an unreadable database: the page goes on without the block
        return None
    finally:
        con.close()
