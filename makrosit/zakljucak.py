"""One conclusion from everything the home screen and the macro store hold (23.12.2026., vlasnik: "želim da AI iz svih
podataka koje imamo na početnom ekranu donese nekakav zaključak. Tržište bi moglo gore ili dolje zbog toga i toga").

Source "zakljucak" of the hourly macro pass (makrosit/collect.SOURCES, after the sources it reads). The pass writes a new
conclusion only every EVERY_S (6 h), and once more when the kind or the direction of BTC's last move changed (key).

  facts()   pure: the fresh stored numbers as short sentences in both languages, each with its age and its usual reading:
            1 speaks for up, -1 for down, None = background, never a reason. A late or missing
            source is left out, never guessed. What carried the move (spot / leverage) is ALWAYS background: the
            history (makrosit/btcvrste.py) found no difference in what came next.
  ask()     one call of a cheap model through critic/openai_api with a strict JSON schema; the second model once, when the
            first is not there (404, or 403 naming the model; the rest of that UTC day it is asked directly).
  check()   the validator: fixed openings, every reason tied to one fact that speaks for its side and holds its numbers,
            no links, addresses, orders to buy or sell, promises, claims of a proven signal, no internal names.
  rules()   the same kind of text counted from the same facts, without AI: no key, cap 0, cap reached, an error or a
            rejected text. The page labels it as such.

Cost: own cap DAY_USD (0.05 USD a UTC day at most; ZAKLJUCAK_AI_USD_DAY may only lower it, 0 = off) and MAX_CALLS calls a
day, from the ledger table zk_ai; before every call the most it can cost is counted (openai_api.max_cost). A call without
an answer is booked at that most. Every call also goes to usage/meter ("openai", "zakljucak"). Normally 4-6 calls a day,
under 0.01 USD.
Honesty: every conclusion is stored (zk) with BTC's price and scored 24 h and 7 days later from the prices this database
already holds (no request). score() counts AI conclusions with a direction only, at most one per 24 h, so that the same
day is not counted four times.

ANALYSIS ONLY: nothing that trades reads this.
"""
import json
import os
import re
import time

H, D = 3600, 86400
EVERY_S, MARGIN = 6 * H, 600
HIDE = 12 * H
REPORT_MAX = 3 * H           # no conclusion without a fresh Bitcoin report
MAX_CALLS, DAY_CAP = 6, 0.05
MAX_OUT = 2000
TIMEOUT_S = 60
SCORE_MIN = 20
INFL_MIN = 5                 # fewer influencers with a stance are not "the influencers"
MODEL, EFFORT = os.environ.get("ZAKLJUCAK_AI_MODEL") or "gpt-6-luna", "low"
MODEL2, EFFORT2 = "gpt-6.1-terra", "none"
METER = True                 # tests: False (no usage.db write)
CALL = None                  # tests: a stand-in for openai_api.call_json (no network)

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
    if not mv:
        add("move", bts, None, f"Bitcoin vrijedi {ph} i u zadnja 24 sata nije napravio veliki pokret.",
            f"Bitcoin is worth {pe} and made no big move in the last 24 hours.")
    else:
        up, x1, k = mv["sign"] > 0, p(abs(mv["pct"])), p(min(1, max(0, mv["kept"])), 0)
        gone = mv["kept"] <= .15
        add("move", bts, None if gone else mv["sign"],
            f"Bitcoin vrijedi {ph}. Zadnji veći pokret bio je {'skok' if up else 'pad'} od {x1['hr']}, "
            + ("ali ga gotovo više nema." if gone else f"a od njega je ostalo {k['hr']}."),
            f"Bitcoin is worth {pe}. Its last bigger move was a {'jump' if up else 'fall'} of {x1['en']}, "
            + ("but it is almost gone." if gone else f"and {k['en']} of it is still there."),
            f"je od zadnjeg {'skoka' if up else 'pada'} ostalo {k['hr']}", f"{k['en']} of the last {'jump' if up else 'fall'} is still there")
    _step, word = B.scale(d)
    i = 0 if not mv or mv["sign"] > 0 else 1
    t = {lang: U.T[lang] for lang in ("hr", "en")}
    k = ("mixed_sq" if (d.get("liq") or {}).get("forced") else "mixed_lev") if word == "mixed" else word
    say = {lang: (t[lang]["bd"][k][i] if mv else (t[lang]["bd_calm"][0], t[lang]["bd_calm"][1][word])) for lang in t}
    what = ("zadnji pokret", "the last move") if mv else ("zadnja 24 sata", "the last 24 hours")
    add("kind", bts, None, f"Što je nosilo {what[0]}: {say['hr'][0]} ({say['hr'][1]}). Dosad to nije govorilo što dolazi poslije.",
        f"What carried {what[1]}: {say['en'][0]} ({say['en'][1]}). So far that has not told what comes next.")
    h = d.get("hist")
    if h and h.get("usual") and h["n"] >= B.HIST_MIN:
        rel = {"diff_up": 1, "diff_dn": -1}.get(U._than_usual(h["up7"], h["n"], h["usual"]["up7"]))
        a, b = p(h["up7"] / h["n"], 0), p(h["usual"]["up7"], 0)
        add("history", bts, rel, f"Nakon {h['n']} sličnih pokreta cijena je 7 dana poslije bila viša u {a['hr']} slučajeva, a obično je u {b['hr']}.",
            f"After {h['n']} similar moves the price was higher 7 days later in {a['en']} of cases, and usually it is in {b['en']}.",
            f"je nakon sličnih pokreta cijena 7 dana poslije bila viša u {a['hr']} slučajeva",
            f"after similar moves the price was higher 7 days later in {a['en']} of cases")
    v = B.vrste()
    if v:
        k, n = (v["up"]["with"][j] + v["down"]["with"][j] for j in (0, 1))
        add("coins", bts, None, f"Kad je Bitcoin naglo skočio ili pao, veliki coini išli su s njim u {k} od {n} {U.plural(n, ('slučaja', 'slučaja', 'slučajeva'), 'hr')}.",
            f"The big coins went together with Bitcoin in {k} of its {n} sudden moves.")
    if d.get("ma200"):
        up = d["price"] >= d["ma200"]
        add("trend", bts, 1 if up else -1, f"Cijena je {'viša' if up else 'niža'} od prosjeka zadnjih 200 dana.",
            f"The price is {'above' if up else 'below'} its average of the last 200 days.",
            f"je cijena {'viša' if up else 'niža'} od prosjeka zadnjih 200 dana",
            f"the price is {'above' if up else 'below'} its average of the last 200 days")
    f = d.get("fund")
    if f is not None:
        if f >= B.FUND_HOT:
            add("funding", bts, -1, "Naknada za oklade na rast Bitcoina je visoka: mnogi se već klade na rast.",
                "The fee for bets on a rise is high: many are already betting on it.",
                "je naknada za oklade na rast visoka", "the fee for bets on a rise is high")
        elif f <= B.FUND_NEG:
            add("funding", bts, 1, "Naknadu za oklade plaćaju oni koji se klade na pad: mnogi već očekuju pad.",
                "The fee is paid by those betting on a fall: many already expect one.",
                "se mnogi već klade na pad i za to plaćaju naknadu", "many are already betting on a fall and pay a fee for it")
        else:
            add("funding", bts, None, "Naknada za oklade na Bitcoin je obična.", "The fee for bets on Bitcoin is normal.")
    oi = d.get("oi")
    if oi:
        c = p(abs(oi["now"]))
        w = (("prije skoka", "before the jump") if mv and mv["sign"] > 0 else ("prije pada", "before the fall") if mv else
             ("dan prije", "a day earlier"))
        hot, more = oi["now"] >= B.OI_HOT, oi["now"] > 0
        add("bets", bts, -1 if hot else None, f"Otvorenih oklada na Bitcoin je {c['hr']} {'više' if more else 'manje'} nego {w[0]}." + (" Kad ih je puno, cijena zna naglo pasti." if hot else ""),
            f"There are {c['en']} {'more' if more else 'fewer'} open bets on Bitcoin than {w[1]}." + (" With many of them the price can fall suddenly." if hot else ""),
            f"je otvorenih oklada {c['hr']} više nego {w[0]}", f"there are {c['en']} more open bets than {w[1]}")
    win = ((((M.get("likv") or {}).get("coins") or {}).get("BTC") or {}).get("win") or {}).get("7d") or {}
    if win.get("up") and win.get("dn"):
        up = win["up"][0][1] > win["dn"][0][1]
        px = win["up" if up else "dn"][0][0]
        a, b = (price(round(px, -2), lang) for lang in ("hr", "en"))
        clear = max(win["up"][0][1], win["dn"][0][1]) >= 1.25 * min(win["up"][0][1], win["dn"][0][1])
        add("pool", "likv", (1 if up else -1) if clear else None,
            f"Najveća hrpa oklada koje bi se silom zatvorile je {'iznad' if up else 'ispod'} cijene, oko {a}. Mnogi gledaju hoće li cijena krenuti prema njoj.",
            f"The largest pile of bets that would be closed by force is {'above' if up else 'below'} the price, around {b}. Many watch whether the price moves towards it.",
            f"je najveća hrpa oklada za prisilno zatvaranje {'iznad' if up else 'ispod'} cijene, oko {a}",
            f"the largest pile of bets waiting to be closed by force is {'above' if up else 'below'} the price, around {b}")
    fg = M.get("fng") or []
    if fg:
        day, g = fg[-1][0], int(round(fg[-1][1]))
        a, b = (("velik strah", "great fear") if g <= 25 else ("strah", "fear") if g < 45 else ("ni strah ni pohlepa", "neither fear nor greed")
                if g <= 55 else ("pohlepa", "greed") if g < 75 else ("velika pohlepa", "great greed"))
        add("fear", day, 1 if g <= 25 else -1 if g >= 75 else None, f"Indeks straha i pohlepe je {g} od 100: {a}." + (" Tada mnogi čekaju preokret." if g <= 25 or g >= 75 else ""),
            f"The fear and greed index is {g} of 100: {b}." + (" Many then wait for a turn." if g <= 25 or g >= 75 else ""),
            f"na tržištu vlada {a} (indeks {g} od 100), a tada mnogi čekaju preokret", f"there is {b} in the market (index {g} of 100), and then many wait for a turn")
    c = (M.get("dom") or {}).get("mcap_chg24")
    if c is not None:
        c = c / 100          # the source gives percent
        a = p(abs(c))
        rd = 1 if c >= .01 else -1 if c <= -.01 else None
        add("market", "cg_global", rd, f"Cijelo kripto tržište vrijedi {a['hr']} {'više' if c > 0 else 'manje'} nego dan prije.",
            f"The whole crypto market is worth {a['en']} {'more' if c > 0 else 'less'} than a day earlier.",
            f"cijelo kripto tržište vrijedi {a['hr']} {'više' if c > 0 else 'manje'} nego dan prije",
            f"the whole crypto market is worth {a['en']} {'more' if c > 0 else 'less'} than a day earlier")
    tot = (M.get("stable") or {}).get("total") or []
    c = chg_over(tot, 30) if tot else None
    if c is not None:
        a = p(abs(c))
        rd = 1 if c >= .01 else -1 if c <= -.005 else None
        add("stable", "stable", rd, f"Digitalnih dolara na kripto tržištu je {a['hr']} {'više' if c > 0 else 'manje'} nego prije 30 dana. Njima se kupuju coini.",
            f"There are {a['en']} {'more' if c > 0 else 'fewer'} digital dollars in crypto than 30 days ago. Coins are bought with them.",
            f"digitalnih dolara na kripto tržištu ima {a['hr']} {'više' if c > 0 else 'manje'} nego prije 30 dana",
            f"there are {a['en']} {'more' if c > 0 else 'fewer'} digital dollars in crypto than 30 days ago")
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
            f"novca u SAD-u ima {a['hr']} {'više' if c > 0 else 'manje'} nego prije godinu dana",
            f"there is {a['en']} {'more' if c > 0 else 'less'} money in the US than a year ago")
    q = x.get("infl")
    if q and (q.get("n") or 0) >= INFL_MIN and now - (q.get("ts") or 0) <= 2 * D:
        rd = {"bull": 1, "bear": -1}.get(q.get("lean"))
        a, b = {1: ("rast", "a rise"), -1: ("pad", "a fall")}.get(rd, (None, None))
        add("influencers", q["ts"], rd,
            f"Najtočniji influenceri (njih {q['n']}) zajedno {'očekuju ' + a if a else 'nemaju jasan stav'}.",
            f"The {q['n']} most accurate influencers together {'expect ' + b if b else 'have no clear view'}.",
            f"najtočniji influenceri zajedno očekuju {a}", f"the most accurate influencers together expect {b}")
    w = (((M.get("kitovi") or {}).get("coins")) or {}).get("BTC") or {}
    lo, sh = w.get("long_usd") or 0, w.get("short_usd") or 0
    if lo + sh > 0:
        rd = 1 if lo >= 1.5 * sh else -1 if sh >= 1.5 * lo else None
        a = {lang: (usd(lo, lang), usd(sh, lang)) for lang in ("hr", "en")}
        add("whales", M["kitovi"].get("ts") or "hl_kitovi", rd,
            f"Veliki igrači drže {a['hr'][0]} oklada na rast i {a['hr'][1]} oklada na pad Bitcoina.",
            f"Big players hold {a['en'][0]} of bets on a rise and {a['en'][1]} of bets on a fall of Bitcoin.",
            f"veliki igrači drže više oklada na {'rast' if rd == 1 else 'pad'}", f"big players hold more bets on a {'rise' if rd == 1 else 'fall'}")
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
        from tokenstranice import podaci
        return len(podaci.u_rasponu(now)) if podaci.raspon_svjez(now) else None

    def jumped():
        from ui import midcaplist
        m = midcaplist.load(now)
        return m["pumped7"] if m.get("tokens") and now - (m.get("updated") or 0) <= D else None

    def calls():
        from ui import pregledsvjeze as PS
        return len(PS.pozivi(now, stats={}, n=1000)) or None      # none found may also mean nothing was read

    def infl():
        from makroinf import web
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


# ---------- the text by rules -----------------------------------------------------------------------------------------

OPEN = {"up": ("Tržište bi moglo gore jer ", "The market could go up because "),
        "down": ("Tržište bi moglo dolje jer ", "The market could go down because "),
        "even": ("Tržište bi moglo i gore i dolje jer ", "The market could go either way because ")}


def sides(fs):
    return [f for f in fs if f["reading"] == 1], [f for f in fs if f["reading"] == -1]


def rules(fs):
    """The conclusion counted from the facts: more reasons for up than for down, or the other way round."""
    up, dn = sides(fs)
    k = len(up) - len(dn)
    lean = "up" if k >= 2 else "down" if k <= -2 else "even"
    side = {"up": up, "down": dn}.get(lean) or []
    if side:
        c = [", a uz to ".join(f["c_hr"] for f in side[:2]), ", and ".join(f["c_en"] for f in side[:2])]
    elif up or dn:
        c = ["se znakovi ne slažu", "the signs do not agree"]
    else:
        c = ["se nijedan znak ne ističe", "no sign stands out"]
    a, b = OPEN[lean]
    return {"lean": lean, "sure": "medium" if abs(k) >= 4 else "weak", "conclusion_hr": a + c[0] + ".", "conclusion_en": b + c[1] + ".",
            "up": [{"fact": f["id"], "hr": f["hr"], "en": f["en"]} for f in up[:3]],
            "down": [{"fact": f["id"], "hr": f["hr"], "en": f["en"]} for f in dn[:3]],
            "change_hr": "Mišljenje bi promijenio novi nagli pokret Bitcoina ili kad bi se više ovih znakova okrenulo.",
            "change_en": "A new sudden move of Bitcoin, or several of these signs turning, would change this view."}


# ---------- the AI --------------------------------------------------------------------------------------------------------

INSTR = """You sum up the crypto market for beginners from a list of facts. Each fact has an id, a text in Croatian (hr) and
English (en), its age in hours and "speaks_for": up, down, or background.
Decide which way the market could go: lean = up, down or even (when the reasons are balanced or weak), and how sure you
are: weak or medium. Nothing here is a proven signal, so weak is the normal answer.
Write for a 13-year-old: short, plain sentences, no jargon, natural Croatian and natural English with the same meaning.
- conclusion_hr starts exactly with "Tržište bi moglo gore jer ", "Tržište bi moglo dolje jer " or "Tržište bi moglo i gore i
  dolje jer " and conclusion_en exactly with "The market could go up because ", "The market could go down because " or
  "The market could go either way because ". One sentence each, at most 220 characters, naming the strongest reasons.
- up: 2 or 3 reasons from facts that speak for up; down: 2 or 3 from facts that speak for down. Fewer only when there are
  fewer such facts, an empty list when there is none. Give the id of the fact, use each fact once, and say only what that
  fact says. One short sentence each.
- change_hr / change_en: one sentence on what would change your mind.
- Use only numbers from the facts, written as in the facts (Croatian 1.234,5 and %, English 1,234.5). Invent nothing.
- Background facts are context: never give them as a reason. In particular do not write about spot, leverage, real buying or
  borrowed money at all; the page says that itself.
- Say could, never will; in Croatian "bi moglo", never "će". No promises, no advice, nothing about buying or selling as an instruction, no links, no emojis."""

_REASONS = {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["fact", "hr", "en"],
                                       "properties": {k: {"type": "string"} for k in ("fact", "hr", "en")}}}
SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["lean", "sure", "conclusion_hr", "conclusion_en", "up", "down", "change_hr", "change_en"],
          "properties": {"lean": {"type": "string", "enum": ["up", "down", "even"]},
                         "sure": {"type": "string", "enum": ["weak", "medium"]},
                         "conclusion_hr": {"type": "string"}, "conclusion_en": {"type": "string"},
                         "up": _REASONS, "down": _REASONS, "change_hr": {"type": "string"}, "change_en": {"type": "string"}}}

_NEVER = re.compile(
    r"https?:|www\.|\b[\w-]+\.(com|io|org|net|hr|app|xyz)\b|@\w|\b0x[0-9a-f]{6,}|[1-9A-HJ-NP-Za-km-z]{32,}|[<>{}\[\]*_#`]|"
    r"[\U0001F000-\U0001FFFF\u2600-\u27BF]|\b(open ?ai|gpt|chatgpt|json|api|prompt)\b|"
    # orders and advice
    r"\bkupi(te|mo)?\b|\bprodaj(te|mo)?\b|\b(ulaži|uloži|uđi|izađi)(te)?\b|\b(treba|trebate|trebaš|vrijedi|isplati|vrijeme je|savjet\w*|"
    r"preporuč\w*)\b[^.]{0,25}\b(kup|prod|ul[ao][zž]|drža)\w*|\b(buy|sell|hold|long|short) (now|it|btc|bitcoin|crypto|the dip|some|more)\b|"
    r"\b(should|must|time to|better to|recommend\w*|advise\w*|consider) (\w+ )?(buy|sell|hold|invest|enter|exit)\w*|"
    # promises
    r"\bće\b|\b(sigurno|zajamčen\w*|garantira\w*|garancij\w*|bez rizika|uvijek|nikad[a]?|obavezno)\b|"
    r"\bwill\b|\b(guarantee\w*|certain(ly)?|definitely|surely|risk-free|always|never|for sure|no doubt)\b|"
    # a proven signal
    r"(?<!nije )(?<!nisu )\bdokazan\w*|(?<!not )(?<!no )\bproven\b|\bpouzdan\w* (znak|signal)|\breliable (sign|signal)|"
    # what carried the move is no reason (makrosit/btcvrste.py)
    r"\bspot\w*|leverag\w*|polug\w*|posuđen\w*|borrowed|\bprav\w+ (kupnj|prodaj)\w*|\bstvarn\w+ (kupnj|prodaj)\w*|\breal (buy|sell)ing", re.I)
_NUM = re.compile(r"\d+(?:[.,\u00a0 ]\d{3})*(?:[.,]\d+)?")


def _values(tok):
    """Every value a written number can mean: "87.432" is 87432 or 87.432, "1,5" is 1.5. [(value, decimals)]"""
    tok = tok.replace("\u00a0", "").replace(" ", "")
    out = []
    for th, dec in ((".", ","), (",", ".")):
        if re.fullmatch(rf"\d+(\{th}\d{{3}})*(\{dec}\d+)?", tok):
            whole = tok.replace(th, "").replace(dec, ".")
            out.append((float(whole), len(whole.partition(".")[2])))
    return out


def numbers(text):
    return [_values(t) for t in _NUM.findall(text)]


def _known(text, allowed):
    """Every number of the text is one of `allowed`, or that number rounded to the decimals (or the zeros) shown."""
    for vals in numbers(text):
        ok = False
        for v, dec in vals:
            zeros = len(str(int(v))) - len(str(int(v)).rstrip("0")) if v >= 1000 and not dec else 0
            ok = ok or any(abs(v - a) <= max(.5 * 10 ** -dec, min(.5 * 10 ** zeros, .01 * a) if zeros else 0) + 1e-9 for a in allowed)
        if not vals or not ok:
            return False
    return True


def _of(f):
    """The numbers of a fact, each read the way its language writes it (and 24: hours in a day)."""
    return {24.0} | {float(t.replace("\u00a0", "").replace(" ", "").replace(th, "").replace(dec, "."))
                     for lang, th, dec in (("hr", ".", ","), ("en", ",", ".")) for t in _NUM.findall(f[lang])}


def check(a, fs):
    """(the clean answer, None) or (None, why it is rejected)."""
    if not isinstance(a, dict) or a.get("lean") not in OPEN or a.get("sure") not in ("weak", "medium"):
        return None, "oblik"
    by, every = {f["id"]: f for f in fs}, set().union(*(_of(f) for f in fs)) if fs else set()
    out = {"lean": a["lean"], "sure": a["sure"]}

    def text(v, lang, most, allowed):
        s = " ".join(str(v or "").split())
        if not 15 <= len(s) <= most:
            return None, "duljina"
        m = _NEVER.search(s)
        if m:
            return None, f"zabranjeno: {m[0][:20]}"
        if lang == "en" and re.search("[čćžšđ]", s, re.I):
            return None, "jezik"
        return (s, None) if _known(s, allowed) else (None, "broj kojeg nema u ulazu")
    for k, most in (("conclusion", 260), ("change", 240)):
        for j, lang in enumerate(("hr", "en")):
            s, why = text(a.get(f"{k}_{lang}"), lang, most, every)
            if why:
                return None, f"{k}_{lang}: {why}"
            if k == "conclusion" and not s.startswith(OPEN[a["lean"]][j]):
                return None, f"{k}_{lang}: početak"
            out[f"{k}_{lang}"] = s
    seen = set()
    for side, have, sign in zip(("up", "down"), sides(fs), (1, -1)):
        rows = a.get(side) or []
        if not isinstance(rows, list) or not min(2, len(have)) <= len(rows) <= 3:
            return None, f"{side}: broj razloga"
        out[side] = []
        for r in rows:
            f = by.get((r or {}).get("fact")) if isinstance(r, dict) else None
            if not f or f["reading"] != sign or f["id"] in seen:
                return None, f"{side}: razlog bez podatka"
            seen.add(f["id"])
            row = {"fact": f["id"]}
            for lang in ("hr", "en"):
                row[lang], why = text(r.get(lang), lang, 220, _of(f))
                if why:
                    return None, f"{side} {f['id']} {lang}: {why}"
            out[side].append(row)
    if a["lean"] != "even" and not out[a["lean"]]:
        return None, "smjer bez razloga"
    if out["sure"] == "medium" and abs(len(sides(fs)[0]) - len(sides(fs)[1])) < 2:
        out["sure"] = "weak"         # nearly balanced facts never carry more
    return out, None


def spent(con, now):
    """(USD, calls) of this UTC day."""
    r = con.execute("SELECT COALESCE(SUM(usd), 0), COUNT(*) FROM zk_ai WHERE ts >= ?", (int(now) // D * D,)).fetchone()
    return float(r[0]), int(r[1])


def _book(con, now, model, usage, usd, ok, status=None, err=None):
    u = usage or {}
    con.execute("INSERT INTO zk_ai (ts, model, tin, tout, usd, ok, status, err) VALUES (?,?,?,?,?,?,?,?)",
                (int(now), model, u.get("in"), u.get("out"), usd, int(ok), status, (err or "")[:120] or None))
    con.commit()
    if METER:
        try:
            from usage import meter
            meter.record("openai", "zakljucak", amount=float(usd or 0), error=not ok)
        except Exception:  # noqa: BLE001 - a lost count never stops the pass
            pass


def ask(con, fs, now):
    """(the checked answer, model, None) or (None, None, why the rules write this one)."""
    from critic import openai_api as A
    cap = day_usd()
    if cap <= 0:
        return None, None, "isključeno"
    if CALL is None and not A.has_key():
        return None, None, "nema ključa"
    say = {1: "up", -1: "down"}
    user = json.dumps([{"id": f["id"], "hr": f["hr"], "en": f["en"], "age_h": f["age_h"], "speaks_for": say.get(f["reading"], "background")}
                       for f in fs], ensure_ascii=False)
    gone = con.execute("SELECT 1 FROM zk_ai WHERE ts >= ? AND model = ? AND status IN (403, 404)", (int(now) // D * D, MODEL)).fetchone()
    for model, effort in ((MODEL, EFFORT), (MODEL2, EFFORT2))[1 if gone else 0:]:
        est = A.max_cost(model, len(INSTR) + len(user) + len(json.dumps(SCHEMA)), MAX_OUT)
        usd, n = spent(con, now)
        if n >= MAX_CALLS or usd + est > cap:
            return None, None, "dnevni strop"
        con.commit()          # no open write while the answer is awaited: other jobs write to this database
        try:
            r = (CALL or A.call_json)(model, INSTR, user, SCHEMA, "market_view", MAX_OUT, effort, timeout=TIMEOUT_S)
        except A.ApiError as e:
            # no answer and no status: the network broke, the call may still be billed
            usd = A.cost(e.model or model, e.usage) if e.usage else est if e.status is None else 0.0
            _book(con, now, model, e.usage, usd, False, e.status, str(e))
            if e.status == 404 or (e.status == 403 and "model" in str(e).lower()):
                continue
            return None, None, "AI nije odgovorio"
        out, why = check(r.get("data"), fs)
        _book(con, now, model, r.get("usage"), float(r.get("cost_usd") or 0), out is not None, None, why)
        return (out, r.get("model") or model, None) if out else (None, None, f"odbijen tekst ({why})"[:120])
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
                                          f"AND {col} IS NOT NULL ORDER BY ts"):
            if b == a or (last is not None and ts - last < d - MARGIN):
                continue
            last, n = ts, n + 1
            k += (b > a) == (lean == "up")
        out["n" + s], out["k" + s] = n, k
    return out


def key_of(d):
    return f"{d['kind']}:{(d.get('mv') or {}).get('sign') or 0}"


def _path(con):
    return next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "main"), None) or None


def src_zakljucak(now, con):
    """One hourly pass: settle the old ones, write a new one when it is due. The row says only what was done."""
    from makrosit import collect as C, tumac
    ensure(con)
    settle(con, now)
    con.commit()
    ts, d = C.before(con, "btcminuta", now, REPORT_MAX)
    if not d:
        raise ValueError("nema svježeg izvještaja o Bitcoinu")
    last = con.execute("SELECT ts, key FROM zk ORDER BY ts DESC LIMIT 1").fetchone()
    key = key_of(d)
    if last and last[1] == key and now - last[0] < EVERY_S - MARGIN:
        return {"new": False}
    fs = facts(tumac.snapshot(now, _path(con)), d, home(now))
    a, model, why = ask(con, fs, now)
    src = "ai" if a else "rules"
    a = a or rules(fs)
    con.execute("INSERT OR REPLACE INTO zk (ts, src, model, key, price, lean, data, facts, why) VALUES (?,?,?,?,?,?,?,?,?)",
                (int(now), src, model, key, d["price"], a["lean"], json.dumps(a, ensure_ascii=False),
                 json.dumps(fs, ensure_ascii=False), why))
    con.commit()
    return {"new": True, "src": src, "why": why}


def load(path=None):
    """{"ts", "src", "score", "kind" (what carried the last move, the stored fact), **the texts} of the newest conclusion, or
    None (the page; read-only, no network)."""
    from makrosit import collect as C
    con = C.ro(path)
    if con is None:
        return None
    try:
        r = con.execute("SELECT ts, src, data, facts FROM zk ORDER BY ts DESC LIMIT 1").fetchone()
        if not r:
            return None
        kind = next((f for f in json.loads(r[3] or "[]") if f["id"] == "kind"), None)
        return {"ts": r[0], "src": r[1], "score": score(con), "kind": kind, **json.loads(r[2])}
    except Exception:  # noqa: BLE001 - no table yet, an unreadable database: the page goes on without the block
        return None
    finally:
        con.close()
