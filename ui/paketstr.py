"""The graduation data set ("skup podataka o bondanju"): its pages (21.12.2026, owner: "Moze sve").

Owner side, no switch (run_ui checks the owner before anything is read; never cached):
  /prijave/skup                 status of the newest build, links to the files and to the preview
  /prijave/skup/<file>          graduations.csv.gz, first_buyers.csv.gz, README.txt, sample.csv (streamed, no-store)
  /prijave/skup/pregled?lang=   the public description exactly as a visitor would get it

Public description, only while the owner's switch PAKET_JAVNO is on ("1") AND a build exists; all noindex, outside
the sitemap:
  /data-package, /hr/skup-podataka      what the data set holds: counts and limits only, no survival percentages
  /data-package/sample.csv              the free sample (200 rows, ids only, price columns empty), per-visitor limit
With the switch off run_ui never reaches this module for those paths and every address answers as before.

Every page here reads ONLY stanje.json (paket/gradnja.read_state): no database, no network. Wallets never appear, not
as addresses and not as ids: the pages print counts. Users see facts with their n and dates; nothing is advice.
Customers get no file by code: the owner sends files by hand once the terms of the price source are confirmed.
"""
import os

from paket import gradnja as G
from ui.html import esc

EN, HR, SAMPLE_PATH = "/data-package", "/hr/skup-podataka", "/data-package/sample.csv"
PUBLIC = (EN, HR, SAMPLE_PATH)
OWNER = "/prijave/skup"
PREVIEW = OWNER + "/pregled"
CTYPE = {G.GRAD: "application/gzip", G.FIRST: "application/gzip", G.README: "text/plain; charset=utf-8",
         G.SAMPLE: "text/csv; charset=utf-8"}
SAMPLE_LIMIT, SAMPLE_WINDOW_S = 20, 3600     # sample downloads per visitor per hour
TOO_MANY = b"Too many requests, please try again later.\n"
_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_limiter = None


def javno_on():
    """The owner's switch for the public description: exactly "1" is on. Read here and nowhere else."""
    return os.environ.get("PAKET_JAVNO", "").strip() == "1"


def state():
    return G.read_state()


_usable = (None, False)      # (stat of stanje.json, did both languages render): one render per build, not per request


def usable(st):
    """Can the public description be shown from this state? Only when both languages render from it and the sample
    file is there: a state with a field missing must never give a page that fails or a button that leads nowhere."""
    global _usable
    if not st or not os.path.isfile(G.file_path(G.SAMPLE)):
        return False
    try:
        x = os.stat(G.file_path(G.STATE))
        key = (x.st_mtime_ns, x.st_size, x.st_ino)
    except OSError:
        return False
    if _usable[0] != key:
        try:
            ok = bool(body("en", st) and body("hr", st))
        except Exception as e:  # noqa: BLE001 - whatever is wrong with the file, the answer is "not there"
            print(f"paket: opis se ne moze prikazati iz stanja: {type(e).__name__}"[:200], flush=True)
            ok = False
        _usable = (key, ok)
    return _usable[1]


def live():
    """The newest build's state when the public description is on, built and can be shown, else None."""
    if not javno_on():
        return None
    st = state()
    return st if usable(st) else None


# ---------- words and numbers ------------------------------------------------------------------------------------

T = {
    "en": dict(
        title="Graduation data package",
        lead="The tokens we recorded after they graduated from a launchpad, almost all from pump.fun: what happened to "
             "each, who created it and who bought first. Dead tokens are included.",
        tracked="{n} tracked from the first hour ({a}).",
        later="{n} found later, from {a} to {b}, between {lo} and {hi} a day.",
        later_one="{n} found later, from {a} to {b}, about {lo} a day.",
        version="Version {v}.",
        tiles=("{grads} recorded", "with a known creator wallet", "with first buyers (up to 10)",
               "tracked from the first hour, since {d}"),
        grads=("graduation", "graduations", "graduations"),
        tile4_0="tracked from the first hour",
        in_h="What is in it",
        in_p=("Two files. The first has one row per token: when it graduated, when it was seen dead, whether it crashed "
              "in the first hours, its price after 1, 3 and 7 days, and how many tokens the same creator graduated "
              "before.",
              "The second has the first buyers of each token, up to 10: how many seconds after graduation each one "
              "bought, and how the earlier tokens of that buyer ended. Earlier means before this token, never after.",
              "Wallets appear as stable ids, not addresses. The same wallet has the same id in both files."),
        good_h="What it is good for, and what not",
        surv="Survival can be measured only on tokens we tracked from the first hour: {n} since {d}, of which {m} {old} "
             "at least 7 days old. Each row says which part it belongs to.",
        old=("is", "are", "are"),
        other=("The other {n} token was found later. ", "The other {n} tokens were found later. ",
               "The other {n} tokens were found later. "),
        other_why="In that part far more tokens look alive after a week than among the tokens we tracked from the "
                  "start, so do not measure survival on it.",
        other_plain="Do not measure survival on that part.",
        not_all="This is not every graduation. We record tokens worth $20,000 to $500,000 at the start, one pool per "
                "token.",
        capture=" In a check of {h} watched {hours} since {d} ({g} {grads}), {p} of the graduations the source list "
                "showed a week later were not in our live record.",
        hours=("hour", "hours", "hours"),
        lower=G.LOWER_BOUND, lower_0=G.LOWER_BOUND_0, months_gen=G.MONTHS_EN, lower_random=G.LOWER_RANDOM,
        unknown="The creator is unknown for {a} {tokens} and the first buyers for {b}. Those fields are empty, not "
                "guessed.",
        tokens=("token", "tokens", "tokens"),
        busy="One wallet is among the first 10 buyers of {a} of {n} tokens; the next two of {b} and {c}. They are in "
             "the file as they are.",
        pads="Other launchpads have too few tokens to compare ({x}).",
        months="Show month by month",
        cols=("Month", "Graduations", "Per day", "Tracked from the first hour", "Creator known", "First buyers known"),
        sample_btn="Download the sample (CSV)",
        sample_note="{n} {rows}, free: {a} from one tracked day and {b} from one earlier month. Price columns are empty "
                    "in the sample.",
        rows=("row", "rows", "rows"),
        ask_btn="Ask for the data", ask_note="The files are licensed to companies and researchers.",
        method="How we measure survival and what counts as dead: ", method_a="see the tracker's method",
        sources="Prices and market caps: CoinGecko on-chain API (GeckoTerminal). Creators and first buyers: Solana "
                "chain.",
        foot="Historical measurements. Not financial advice.",
        card="See what is in the graduation data package",
        to="to"),
    "hr": dict(
        title="Skup podataka o bondanju",
        lead="Tokeni koje smo zabilježili nakon bondanja, gotovo svi s pump.funa: što je bilo sa svakim, tko ga je "
             "napravio i tko je prvi kupio. Uključeni su i mrtvi tokeni.",
        tracked="{n} praćeno od prvog sata ({a}).",
        later="{n} pronađeno naknadno, od {a} do {b}, između {lo} i {hi} dnevno.",
        later_one="{n} pronađeno naknadno, od {a} do {b}, oko {lo} dnevno.",
        version="Verzija {v}.",
        tiles=("{grads} u zapisu", "s poznatim novčanikom kreatora", "s prvim kupcima (do 10)",
               "praćeno od prvog sata, od {d}"),
        grads=("bondanje", "bondanja", "bondanja"),
        tile4_0="praćeno od prvog sata",
        in_h="Što sadrži",
        in_p=("Dvije datoteke. Prva ima jedan red po tokenu: kad se bondao, kad je viđen mrtav, je li se srušio u "
              "prvim satima, cijenu nakon 1, 3 i 7 dana te koliko je tokena isti kreator bondao prije.",
              "Druga ima prve kupce svakog tokena, do 10: koliko sekundi nakon bondanja je svaki kupio i kako su "
              "završili raniji tokeni tog kupca. Raniji znači prije ovog tokena, nikad poslije.",
              "Novčanici su prikazani kao stalne oznake, ne kao adrese. Isti novčanik ima istu oznaku u obje datoteke."),
        good_h="Za što je dobar, a za što nije",
        surv="Preživljavanje se može mjeriti samo na tokenima koje smo pratili od prvog sata: {n} od {d}, od toga {m} "
             "{old} barem 7 dana. Svaki red kaže kojem dijelu pripada.",
        old=("star", "stara", "starih"),
        other=("Ostali {n} token pronađen je naknadno. ", "Ostala {n} tokena pronađena su naknadno. ",
               "Ostalih {n} tokena pronađeno je naknadno. "),
        other_why="U tom dijelu puno više tokena izgleda živo nakon tjedan dana nego među tokenima koje smo pratili od "
                  "početka, zato na njemu ne mjerite preživljavanje.",
        other_plain="Na tom dijelu ne mjerite preživljavanje.",
        not_all="Ovo nisu sva bondanja. Bilježimo tokene vrijedne 20.000 do 500.000 $ na početku, jedan pool po tokenu.",
        capture=" U provjeri {h} {hours} od {d} ({g} {grads}), {p} bondanja koja je izvorni popis pokazao tjedan dana "
                "kasnije nije bilo u našem zapisu uživo.",
        hours=("praćenog sata", "praćena sata", "praćenih sati"),
        lower="Brojevi o ranijim tokenima pokrivaju samo tokene iz ove datoteke. Prije {month}. datoteka sadrži "
              "mali dio svih bondanja, pa su ti brojevi donja granica.",
        lower_0="Brojevi o ranijim tokenima pokrivaju samo tokene iz ove datoteke. Datoteka sadrži mali dio svih "
                "bondanja, pa su ti brojevi donja granica.",
        lower_random=" Za razdoblje {kad} datoteka počiva na slučajnom uzorku novih bondanja, {dio}, izabranom po adresi, pa su "
                     "i ondje ti brojevi donja granica.",
        months_gen=("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja", "srpnja", "kolovoza", "rujna",
                    "listopada", "studenoga", "prosinca"),
        unknown="Kreator nije poznat za {a} {tokens}, a prvi kupci za {b}. Ta su polja prazna, ne nagađamo.",
        tokens=("token", "tokena", "tokena"),
        busy="Jedan novčanik je među prvih 10 kupaca u {a} od {n} tokena; sljedeća dva u {b} i {c}. U datoteci su "
             "takvi kakvi jesu.",
        pads="Drugih launchpadova ima premalo za usporedbu ({x}).",
        months="Prikaži po mjesecima",
        cols=("Mjesec", "Bondanja", "Dnevno", "Praćeno od prvog sata", "Poznat kreator", "Poznati prvi kupci"),
        sample_btn="Preuzmi uzorak (CSV)",
        sample_note="{n} {rows}, besplatno: {a} iz jednog praćenog dana i {b} iz jednog ranijeg mjeseca. Stupci s "
                    "cijenama su u uzorku prazni.",
        rows=("red", "reda", "redova"),
        ask_btn="Zatraži podatke", ask_note="Datoteke licenciramo tvrtkama i istraživačima.",
        method="Kako mjerimo preživljavanje i što se računa kao mrtvo: ", method_a="pogledajte metodu trackera",
        sources="Cijene i tržišne vrijednosti: CoinGecko on-chain API (GeckoTerminal). Kreatori i prvi kupci: Solana "
                "lanac.",
        foot="Povijesna mjerenja. Nije financijski savjet.",
        card="Pogledajte što sadrži skup podataka o bondanju",
        to="do"),
}
TRACKER = {"en": "/graduation-survival#method", "hr": "/hr/prezivljavanje-nakon-bondanja#method"}
PRICING = {"en": "/pricing", "hr": "/hr/cijene"}
CSS = """<style>
.dp-tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:0 0 14px}
.dp-tiles div{border:1px solid var(--line);border-radius:18px;padding:16px;background:#fff}
.dp-tiles b{display:block;font-size:28px;letter-spacing:-.02em;line-height:1.15}
.dp-tiles span{color:var(--mut);font-size:14px}
.dp-per{color:var(--mut);font-size:14.5px;margin:0 0 24px}
.dp-cta{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:0 0 8px;max-width:760px}
.dp-cta .btn{width:100%}.dp-cta p{color:var(--mut);font-size:14px;margin:8px 4px 0}
.dp h2{margin-top:48px}.dp p.t{max-width:720px;font-size:16.5px}
.dp details{margin:26px 0;max-width:820px}.dp summary{cursor:pointer;font-weight:650;padding:10px 0;min-height:44px}
.dp-tab{overflow-x:auto;-webkit-overflow-scrolling:touch}
.dp-tab table{border-collapse:collapse;min-width:620px;width:100%;font-size:14.5px}
.dp-tab th,.dp-tab td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
.dp-tab th:first-child,.dp-tab td:first-child{text-align:left}
.dp-src{color:var(--mut);font-size:14px;max-width:720px}
@media(max-width:860px){.dp-tiles{grid-template-columns:1fr 1fr}.dp-cta{grid-template-columns:1fr}}
</style>"""


def num(x, lang):
    s = f"{int(x):,}"
    return s if lang == "en" else s.replace(",", ".")


def form(n, forms, lang):
    """The word form that goes with a count: Croatian by the site's rule (1, 21 / 2-4, 22-24 / the rest, 11-14 too),
    English singular for exactly 1. forms = (one, few, many)."""
    if lang == "en":
        return forms[0] if int(n) == 1 else forms[2]
    from ui.tokens import plural
    return plural(n, *forms)


def lower_text(c, lang):
    """The lower-bound sentence with the month tracking began (from the build's counts), or without a month."""
    t, day = T[lang], c.get("tracked_since")
    if not day:
        return t["lower_0"]
    return (t["lower"].format(month=f"{t['months_gen'][int(day[5:7]) - 1]} {day[:4]}")
            + G.lower_random(t["lower_random"], c, lang, lambda ts: G._day(ts) if lang == "en" else day_text(G._day(ts), lang)))


def dec(x, lang):
    """A per-day figure with one decimal, the decimal comma in Croatian."""
    s = f"{float(x):,.1f}"
    return s if lang == "en" else s.replace(",", " ").replace(".", ",").replace(" ", ".")


def about(x, lang):
    """A per-day figure in a sentence: whole from 1 up, one decimal below."""
    return dec(x, lang) if x < 1 else num(int(x + 0.5), lang)


def pct(x, lang):
    return f"{x * 100:.0f}%" if lang == "en" else f"{x * 100:.0f} %"


def _ymd(day):
    y, m, d = (int(x) for x in day.split("-"))
    return y, m, d


def day_text(day, lang):
    y, m, d = _ymd(day)
    return f"{d} {_MON[m - 1]} {y}" if lang == "en" else f"{d}. {m}. {y}."


def month_text(key, lang):
    y, m = int(key[:4]), int(key[5:7])
    return f"{_MON[m - 1]} {y}" if lang == "en" else f"{m}. {y}."


def span_text(a, b, lang):
    """'2 to 21 Dec 2026' / '2. do 21. 12. 2026.' inside one month, else both days in full."""
    (y1, m1, d1), (y2, m2, d2) = _ymd(a), _ymd(b)
    to = T[lang]["to"]
    if (y1, m1) == (y2, m2):
        if d1 == d2:
            return day_text(a, lang)
        return f"{d1} {to} {day_text(b, lang)}" if lang == "en" else f"{d1}. {to} {day_text(b, lang)}"
    return f"{day_text(a, lang)} {to} {day_text(b, lang)}"


# ---------- the public description ---------------------------------------------------------------------------------

def period_line(st, lang):
    t, c = T[lang], st["counts"]
    parts = []
    if c["tracked"] and c.get("tracked_since") and c.get("tracked_to"):
        parts.append(t["tracked"].format(n=num(c["tracked"], lang), a=span_text(c["tracked_since"], c["tracked_to"], lang)))
    if c["later"] and c.get("later_from") and c.get("later_per_day_min") is not None:
        lo, hi = about(c["later_per_day_min"], lang), about(c["later_per_day_max"], lang)
        parts.append(t["later" if lo != hi else "later_one"].format(
            n=num(c["later"], lang), a=day_text(c["later_from"], lang), b=month_text(c["later_to"], lang), lo=lo, hi=hi))
    parts.append(t["version"].format(v=st["version"]))
    return " ".join(parts)


def more_alive_later(st):
    """Did the build measure a larger share alive at 7 days in the found-later part than in the tracked part? Decides
    one sentence; the shares themselves are never printed (survival numbers stay on the tracker)."""
    a = st["counts"].get("alive_7d") or {}
    if a.get("later") is None or a.get("tracked") is None:
        return False
    if min(a.get("later_n") or 0, a.get("tracked_n") or 0) < G.MIN_N:      # too few tokens in a part to say "far more"
        return False
    return a["later"] > a["tracked"]


def body(lang, st):
    """The description between the site's header and footer. Counts and dates from `st` (stanje.json) only."""
    lang = "en" if lang == "en" else "hr"
    t, c = T[lang], st["counts"]
    since = day_text(c["tracked_since"], lang) if c.get("tracked_since") else None
    tiles = ((c["all"], t["tiles"][0].format(grads=form(c["all"], t["grads"], lang))),
             (c["creator_known"], t["tiles"][1]), (c["first_buyers_known"], t["tiles"][2]),
             (c["tracked"], t["tiles"][3].format(d=since) if since else t["tile4_0"]))
    tiles = "".join(f"<div><b>{num(n, lang)}</b><span>{esc(s)}</span></div>" for n, s in tiles)
    ask = f"{PRICING[lang]}?interest=licenca#b2b-forma"
    sm = st.get("sample") or {}
    n_rows = sm.get("tracked_rows", 0) + sm.get("earlier_rows", 0)
    note = t["sample_note"].format(n=num(n_rows, lang), rows=form(n_rows, t["rows"], lang),
                                   a=num(sm.get("tracked_rows", 0), lang), b=num(sm.get("earlier_rows", 0), lang))
    cta = (f"<div class=dp-cta><div><a class='btn p' href={SAMPLE_PATH} download>{esc(t['sample_btn'])}</a>"
           f"<p>{esc(note)}</p></div>"
           f"<div><a class='btn g' href=\"{ask}\">{esc(t['ask_btn'])}</a><p>{esc(t['ask_note'])}</p></div></div>")
    good = []
    if c["tracked"] and since:
        good.append(t["surv"].format(n=num(c["tracked"], lang), d=since, m=num(c["tracked_7d"], lang),
                                     old=form(c["tracked_7d"], t["old"], lang)))
    if c["later"]:
        good.append(form(c["later"], t["other"], lang).format(n=num(c["later"], lang))
                    + (t["other_why"] if more_alive_later(st) else t["other_plain"]))
    cap = G.capture_shown(c)
    cap_n = cap["n"] + cap["extra"] if cap else 0
    good.append(t["not_all"] + (t["capture"].format(
        h=num(cap["hours"], lang), hours=form(cap["hours"], t["hours"], lang), d=day_text(cap["since"], lang),
        g=num(cap_n, lang), grads=form(cap_n, t["grads"], lang), p=pct(cap["missed_live"], lang)) if cap else ""))
    good.append(lower_text(c, lang))
    no_cr = c["all"] - c["creator_known"]
    good.append(t["unknown"].format(a=num(no_cr, lang), tokens=form(no_cr, t["tokens"], lang),
                                    b=num(c["all"] - c["first_buyers_known"], lang)))
    busy = c.get("busiest_buyers") or []
    if len(busy) >= 3:
        good.append(t["busy"].format(a=num(busy[0], lang), n=num(c["first_buyers_known"], lang),
                                     b=num(busy[1], lang), c=num(busy[2], lang)))
    pads = [(k, v) for k, v in (c.get("launchpads") or {}).items() if k not in ("pump.fun", "other")]
    if pads:
        good.append(t["pads"].format(x=", ".join(f"{k} {num(v, lang)}" for k, v in sorted(pads, key=lambda x: (x[1], x[0])))))
    head = "".join(f"<th scope=col>{esc(x)}</th>" for x in t["cols"])
    trs = "".join(f"<tr><td>{esc(month_text(m['key'], lang))}</td><td>{num(m['n'], lang)}</td>"
                  f"<td>{dec(m['per_day'], lang)}</td><td>{num(m['tracked'], lang)}</td>"
                  f"<td>{num(m['creator_known'], lang)}</td><td>{num(m['first_buyers_known'], lang)}</td></tr>"
                  for m in st.get("months") or [])
    months = (f"<details><summary>{esc(t['months'])}</summary><div class=dp-tab><table class=nomob><thead><tr>{head}"
              f"</tr></thead><tbody>{trs}</tbody></table></div></details>")
    par = lambda xs: "".join(f"<p class=t>{esc(x)}</p>" for x in xs)   # noqa: E731
    return (f"{CSS}<div class=dp><section class=ph1><h1>{esc(t['title'])}</h1><p class=lead>{esc(t['lead'])}</p></section>"
            f"<div class=dp-tiles>{tiles}</div><p class=dp-per>{esc(period_line(st, lang))}</p>{cta}"
            f"<h2>{esc(t['in_h'])}</h2>{par(t['in_p'])}<h2>{esc(t['good_h'])}</h2>{par(good)}{months}"
            f"<p class=dp-src>{esc(t['method'])}<a href={TRACKER[lang]}>{esc(t['method_a'])}</a></p>"
            f"<p class=dp-src>{esc(t['sources'])}</p><p class=dp-src><b>{esc(t['foot'])}</b></p></div>")


def page(lang, st):
    """The whole public page (the site's shell; noindex, follow)."""
    from ui import public as P
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    return P._shell(lang, t["title"], t["lead"], EN, HR, body(lang, st), noindex=True)


def _limit():
    global _limiter
    if _limiter is None:
        from longtail import lt2
        _limiter = lt2.Limiter(SAMPLE_LIMIT, SAMPLE_WINDOW_S)
    return _limiter


def public_answer(path, client, now=None):
    """(status, body bytes, content type, robots, seconds to wait) for one of PUBLIC. The caller (run_ui) has checked
    the switch. No build yet, or a state the page cannot be shown from: the site's 404 (never an empty page, never a
    dropped connection, never a link that leads nowhere). The last value is set only with a 429 (Retry-After)."""
    from ui import public as P
    st = state()
    lang = "hr" if path == HR else "en"
    robots = "noindex, nofollow" if path == SAMPLE_PATH else "noindex, follow"
    if not usable(st):
        return 404, P.not_found_html(EN if path == SAMPLE_PATH else path).encode("utf-8"), "text/html", robots, None
    if path == SAMPLE_PATH:
        wait = _limit().take(client or "", now)
        if wait:
            return 429, TOO_MANY, "text/plain", robots, wait
        try:
            with open(G.file_path(G.SAMPLE), "rb") as f:
                return 200, f.read(), "text/csv", robots, None
        except OSError:
            return 404, P.not_found_html(EN).encode("utf-8"), "text/html", robots, None
    try:
        return 200, page(lang, st).encode("utf-8"), "text/html", robots, None
    except Exception as e:  # noqa: BLE001 - a page that cannot be built is a page that is not there
        print(f"paket: javni opis: {type(e).__name__}"[:200], flush=True)
        return 404, P.not_found_html(path).encode("utf-8"), "text/html", robots, None


# ---------- the pricing page's two additions (ui/cijene.py calls these) ---------------------------------------------

def pricing_line(lang):
    """One more line for the "Data licence" card: '' unless the description is on and built."""
    if live() is None:
        return ""
    lang = "en" if lang == "en" else "hr"
    return (f"<a href={EN if lang == 'en' else HR} style='display:block;margin-top:8px;font-size:14px'>"
            f"{esc(T[lang]['card'])}</a>")


def pricing_interest(qs, needs):
    """The enquiry form's preset from ?interest=: None unless the description is on and built and the key is known."""
    k = (qs or {}).get("interest")
    return k if k in needs and live() is not None else None


# ---------- the owner's side ---------------------------------------------------------------------------------------

def _size(n):
    return f"{n / 1e6:.1f} MB".replace(".", ",") if n >= 1e6 else f"{max(1, round(n / 1e3))} kB"


def _hr_time(utc):
    return f"{day_text(utc[:10], 'hr')} {utc[11:16]} UTC"


def owner_page(st=None, on=None):
    """(title, body) of /prijave/skup, Croatian. From stanje.json only."""
    st = state() if st is None else st
    on = javno_on() if on is None else on
    head = "<h1>Skup podataka o bondanju</h1>"
    back = "<p><a href=/prijave>← Prijave i B2B upiti</a></p>"
    if not st:
        return "Skup podataka", (f"{head}<div class=card><p>Skup još nije izrađen.</p><p class=mut>Izrađuje se noću "
                                 f"(01–06), prvi put prve noći nakon što se izrada uključi.</p>{back}</div>")
    c = st["counts"]
    rows = "".join(
        f"<tr><td class=pk-n><a href='{OWNER}/{n}'>{n}</a></td>"
        f"<td>{num(st['files'][n]['rows'], 'hr') if st['files'][n].get('rows') is not None else '–'}</td>"
        f"<td>{_size(st['files'][n]['bytes'])}</td><td class=pk-z><code>{st['files'][n]['sha256'][:16]}</code></td></tr>"
        for n in G.FILES if n in st["files"])
    ended = (f"<p>Skupljanje je stalo: zadnje bondanje u zapisu je od {day_text(st['data_to'], 'hr')}</p>"
             if st.get("collection_ended") else "")
    b = st.get("build") or {}
    body_ = (
        f"{head}<div class=card><p>Verzija <b>{esc(st['version'])}</b>, izrađena {_hr_time(st['built'])}. Podaci od "
        f"{day_text(st['data_from'], 'hr')} do {day_text(st['data_to'], 'hr')}"
        + (f" Prvi kupci očitani do {day_text(st['first_buyers_to'], 'hr')}" if st.get("first_buyers_to") else "")
        + f"</p>{ended}"
        f"<p>Bondanja: <b>{num(c['all'], 'hr')}</b> · praćeno od prvog sata: <b>{num(c['tracked'], 'hr')}</b> · "
        f"pronađeno naknadno: <b>{num(c['later'], 'hr')}</b> · poznat kreator: <b>{num(c['creator_known'], 'hr')}</b> · "
        f"poznati prvi kupci: <b>{num(c['first_buyers_known'], 'hr')}</b></p>"
        "<p><b>Ne šalji kupcu dok ne potvrdimo uvjete CoinGecka.</b> Datoteke vidiš i preuzimaš samo ti; kupac ih ne "
        "može preuzeti sam. Novčanici su u datotekama stalne oznake, ne adrese.</p></div>"
        "<style>.pk-n,.pk-n a{white-space:nowrap}@media(max-width:600px){.pk-z{display:none}}</style>"
        "<h2>Datoteke</h2><div class=card><table><tr><th>Datoteka</th><th>Redova</th><th>Veličina</th>"
        f"<th class=pk-z>Kontrolni zbroj (početak)</th></tr>{rows}</table>"
        f"<p class=mut>Oznaka ključa za oznake novčanika: {esc(st.get('ids') or '–')}. Dvije verzije s istom oznakom mogu se spajati "
        "po oznakama novčanika.</p></div>"
        "<h2>Javni opis</h2><div class=card>"
        f"<p>Javni opis je <b>{'uključen' if on else 'isključen'}</b>."
        f"{'' if on else ' Dok je isključen, javne adrese odgovaraju kao i prije.'}</p>"
        f"<p><a href='{PREVIEW}?lang=hr'>Pregled opisa (hrvatski)</a> · <a href='{PREVIEW}?lang=en'>Pregled opisa "
        "(engleski)</a></p><p class=mut>Pregled je ista stranica koju bi vidio posjetitelj."
        + ("" if on else " Poveznica na uzorak u pregledu radi tek kad se opis uključi; uzorak je gore u popisu "
                         "datoteka.")
        + "</p></div>"
        f"<p class=mut>Izrada: {esc(str(b.get('seconds', '–')).replace('.', ','))} s, najviše "
        f"{esc(str(b.get('peak_mb', '–')))} MB memorije.</p>{back}")
    return "Skup podataka", body_


def owner_answer(path, qs=None):
    """What run_ui sends the owner for a path under OWNER:
      ("page", title, body)             the status page (wrapped in the app's frame by the caller)
      ("html", bytes)                   the preview: the public page as a visitor would get it
      ("file", path on disk, content type, file name)
      ("none",)                         any other name, or a file that is not there: 404."""
    qs = qs or {}
    if path == OWNER:
        return ("page", *owner_page())
    name = path[len(OWNER) + 1:]
    if name == "pregled":
        st = state()
        if st is None:
            return ("none",)
        return ("html", page("en" if qs.get("lang") == "en" else "hr", st).encode("utf-8"))
    if name in G.FILES:
        p = G.file_path(name)
        if state() is not None and os.path.isfile(p):
            return ("file", p, CTYPE[name], name)
    return ("none",)
