"""Provjera ruga s izmjerenom točnošću (8.12.2026., vlasnik: "provjera ruga s izmjerenom točnošću ... da su podaci dobro
interpretirani i korisni"): one honest sentence about what the rug check's verdicts were worth, shared by the app page
/provjera-ruga (ui/provjeraruga.py) and the public pages that promise "a rug check with measured accuracy".

Source: the night accuracy table (tocnost/noc.py writes tocnost.db, table tocnost), read through tocnost.store.latest:
one local SQLite file, cached 10 min per process. Nothing is computed or fetched on a page view.

sazetak(path) picks ONE score and says it under its own name, never one score's number under the other's name:
  * "rug"      the rug filter's verdict as stored in rug.db at the moment of the check ("provjera ruga");
  * "topcheck" the required check shown on the token page ("obavezna provjera ruga na stranici tokena").
The first of them whose risky part has enough checked cases wins; else the first whose passed part has; else the
first with any checked case (the page then shows the counts and says the accuracy is still being measured).
  risky  = (k, n) summed over the verdicts that say the token will be rugged or collapse (dir +1 in izvori.SPECS)
           and have enough cases (stat.MIN_N); a verdict with too few cases is left out, None when none has enough;
  passed = (k, n) of the verdict that says it will not (dir -1), None without enough cases;
  all    = (base_k, base_n): every checked case of the score, whatever the verdict (what any token did).
Both scores are hand-set rules (SPECS oos "rule"): the night counts only checks after the rule's last change
(`since`) and inside its 30-day window, so the counted period starts at the later of the two (`od`, the row's own
`since` column) and ends a day before the night (`do`: the outcome needs that day). The sentence names that period and
the date of the rule change; it never says "days it had not seen" (that is the learned scores' guarantee, not this one).
Users see shares, how many cases and dates; never a threshold, a bucket rule, a weight or a formula.
"""
import html as _html
import time

DAY = 86400
ORDER = ("rug", "topcheck")
NAMES = {"rug": ("provjera ruga", "the rug check"),
         "topcheck": ("obavezna provjera ruga na stranici tokena", "the required rug check on the token page")}
_MON_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
NBSP = " "

# one sentence per shape (which parts have enough cases); {..} are numbers and dates, filled by _fill
_TAIL_HR = ("od svih provjerenih {ap} ({ak} od {an} provjera od {od}. do {do}.; pravilo je zadnji put promijenjeno "
            "{since}.).")
_TAIL_EN = "of all checked tokens {ap} ({ak} of {an} checks from {od} to {do}; the rule last changed on {since})."
SENT = {
    "hr": {"both": "Od tokena koje je {name} označila rizičnima, {rp} ({rk} od {rn}) je idući dan bilo rugano ili "
                   "srušeno; od onih koje je propustila {pp} ({pk} od {pn}), a " + _TAIL_HR,
           "risky": "Od tokena koje je {name} označila rizičnima, {rp} ({rk} od {rn}) je idući dan bilo rugano ili "
                    "srušeno, a " + _TAIL_HR,
           "passed": "Od tokena koje je {name} propustila, {pp} ({pk} od {pn}) je idući dan bilo rugano ili srušeno, "
                     "a " + _TAIL_HR},
    "en": {"both": "Of the tokens {name} flagged as risky, {rp} ({rk} of {rn}) were rugged or collapsed the next day; "
                   "of those it let through {pp} ({pk} of {pn}), and " + _TAIL_EN,
           "risky": "Of the tokens {name} flagged as risky, {rp} ({rk} of {rn}) were rugged or collapsed the next day, "
                    "and " + _TAIL_EN,
           "passed": "Of the tokens {name} let through, {pp} ({pk} of {pn}) were rugged or collapsed the next day, "
                     "and " + _TAIL_EN},
}
SHORT = {
    "hr": {"risky": "{name}: od tokena koje označi rizičnima, {rp} idući dan srušeno; od svih provjerenih {ap}",
           "passed": "{name}: od tokena koje propusti, {pp} idući dan srušeno; od svih provjerenih {ap}"},
    "en": {"risky": "{name}: of the tokens it flags as risky, {rp} collapsed the next day; of all checked tokens {ap}",
           "passed": "{name}: of the tokens it lets through, {pp} collapsed the next day; of all checked tokens {ap}"},
}


def _rows(path=None):
    """{(score, bucket): row} of the newest night, {} on any error (the page then says it is still measuring)."""
    try:
        from tocnost import store
        if path is None:
            from ui import tocnost as UT
            path = UT.db_path()
        return store.latest(path) or {}
    except Exception:  # noqa: BLE001 - a page never fails over this
        return {}


def _sum(rs):
    rs = [r for r in rs if r and r.get("enough") and int(r.get("n") or 0) > 0]
    if not rs:
        return None
    return sum(int(r.get("k") or 0) for r in rs), sum(int(r.get("n") or 0) for r in rs)


def _one(rows, score):
    """The summary of one score from the night's rows, None when it has no checked case."""
    from tocnost import izvori
    spec = izvori.SPECS[score]
    got = [(rows.get((score, b)), d) for b, d in spec["buckets"]]
    mine = [r for r, _d in got if r]
    if not mine:
        return None
    base = max(mine, key=lambda r: int(r.get("base_n") or 0))
    base_n = int(base.get("base_n") or 0)
    if base_n <= 0:
        return None
    as_of = max(int(r.get("as_of") or 0) for r in mine)
    if not as_of:
        return None
    od = max((int(r.get("since") or 0) for r in mine), default=0) or int(spec["since"])
    return {"score": score, "name": NAMES[score], "since": int(spec["since"]),
            "risky": _sum([r for r, d in got if d > 0]), "passed": _sum([r for r, d in got if d < 0]),
            "all": (int(base.get("base_k") or 0), base_n),
            "day": time.strftime("%Y-%m-%d", time.gmtime(as_of)), "as_of": as_of, "od": od, "do": as_of - DAY}


def sazetak(path=None):
    """None or {"score", "name": (hr, en), "since" (the rule's last change, ts), "risky": (k, n) | None,
    "passed": (k, n) | None, "all": (k, n), "day" (the night, YYYY-MM-DD), "as_of", "od" (first day counted, ts),
    "do" (last day counted, ts)} from the newest night of tocnost.db (path: TOCNOST_DB / next to hype.db)."""
    try:
        rows = _rows(path)
        if not rows:
            return None
        cand = [d for d in (_one(rows, s) for s in ORDER) if d]
        for has in (lambda d: d["risky"] is not None, lambda d: d["passed"] is not None, lambda d: True):
            for d in cand:
                if has(d):
                    return d
        return None
    except Exception:  # noqa: BLE001 - never raises: the callers show "still measuring" instead
        return None


# ---------- text ----------------------------------------------------------------------------------------------------

def _num(n, lang, html):
    s = f"{int(n):,}"
    if lang == "en":
        return s
    return s.replace(",", NBSP if html else ".")     # the app's own style (ui/redak.num) on app pages


def _pct(k, n, lang, html):
    """The share k of n as a whole percent; never "0 %" when some did (48 of 12 345: "<1 %") and never "100 %" when
    some did not (399 of 400: ">99 %"): the counts stand next to it, the share must not contradict them."""
    p = round(100 * k / n)
    v = "<1" if (p == 0 and k > 0) else ">99" if (p == 100 and k < n) else f"{p:.0f}"
    if lang == "en":
        return v + "%"
    return v + (NBSP if html else " ") + "%"


def _date(ts, lang):
    t = time.gmtime(int(ts))
    if lang == "en":
        return f"{_MON_EN[t.tm_mon - 1]} {t.tm_mday}"
    return f"{t.tm_mday}.{t.tm_mon}"                  # the templates add the closing dot: "8.11."


def _shape(d):
    if d["risky"] is not None and d["passed"] is not None:
        return "both"
    if d["risky"] is not None:
        return "risky"
    if d["passed"] is not None:
        return "passed"
    return None


def _fill(tpl, d, lang, html):
    """The template with the numbers of d; html=True: every number and date its own <span translate=no> (app pages:
    ui/i18n then looks the sentence up as one entry whatever the numbers are, and turns 1 240 / 41 % English)."""
    def v(x):
        return f'<span class="rt-n" translate=no>{_html.escape(x)}</span>' if html else x
    en = lang == "en"
    f = {"name": _html.escape(d["name"][1 if en else 0]) if html else d["name"][1 if en else 0],
         "since": v(_date(d["since"], lang)), "od": v(_date(d["od"], lang)), "do": v(_date(d["do"], lang))}
    for key, part in (("r", d["risky"]), ("p", d["passed"]), ("a", d["all"])):
        if part:
            k, n = part
            f.update({key + "p": v(_pct(k, n, lang, html)), key + "k": v(_num(k, lang, html)),
                      key + "n": v(_num(n, lang, html))})
    return tpl.format(**f)


def recenica(d, lang="hr", html=False):
    """One sentence (HR or EN): of the tokens the check flagged as risky, how many were rugged or collapsed the next
    day; of those it let through, how many; of all checked, how many; the period counted and the rule's last change.
    None without data or when neither the risky nor the passed part has enough cases (no accuracy claim then).
    html=True: HTML with each number in its own span (for app pages); the words are the same."""
    try:
        if not d:
            return None
        shape = _shape(d)
        if not shape or not d["all"][1]:
            return None
        lang = "en" if lang == "en" else "hr"
        return _fill(SENT[lang][shape], d, lang, html)
    except Exception:  # noqa: BLE001
        return None


def kratko(d, lang="hr"):
    """The short form for a home-page card, e.g. "provjera ruga: od tokena koje označi rizičnima, 41 % idući dan
    srušeno; od svih provjerenih 12 %". None as recenica."""
    try:
        if not d or not d["all"][1]:
            return None
        shape = _shape(d)
        if not shape:
            return None
        lang = "en" if lang == "en" else "hr"
        return _fill(SHORT[lang]["passed" if shape == "passed" else "risky"], d, lang, False)
    except Exception:  # noqa: BLE001
        return None
