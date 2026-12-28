"""The two sentences on top of a project's page: what speaks for it, what the risk is. A rule, no AI, no network.

At most two reasons a sentence, always in this order; the first that holds is taken:
  for    1 a fact checked by a person (card, zakljucak.za)
         2 at least 90 % of the tokens are on the market and no new ones are made
  risk   1 more than half (under 45 %) or about half (45 to 55 %) of the tokens are not on the market yet; not when holders
           locked them themselves, not when a total does not exist or two sources disagree on it (HYPE has it in its card)
         2 one listed company holds at least 10 % of the amount on the market
         3 risks checked by a person (card, zakljucak.rizik)
A part that already joins two facts (", a ") stands alone. The good side is never said without a risk: without one the whole
conclusion says that we do not know enough. What is not known never becomes a reason. The cuts were set beforehand; nothing
here claims to foretell a price, and the income of the project is not used (28.12.: prihodi/config.json).
"""
from projekti import podaci as P

SVI, MANJINA, POLA, VELIK = .9, .45, .55, .10
PREMALO = {"hr": "Još nemamo dovoljno podataka za zaključak.", "en": "We do not have enough data for a conclusion yet."}
NATPIS = {"hr": ("Govori za njega:", "Rizik:"), "en": ("In its favor:", "Risk:")}
VEZNIK = {"hr": ", a ", "en": ", and "}


def _r(hr, en):
    return {"hr": hr, "en": en}


def _slozen(x):
    return VEZNIK["hr"] in x["hr"]


def _dva(xs):
    """The first reason and the next one that can be joined to it."""
    if not xs or _slozen(xs[0]):
        return xs[:1]
    return xs[:1] + [x for x in xs[1:] if not _slozen(x)][:1]


def _rucno(k, sto, dan):
    xs = [x for x in k["zakljucak"][sto] if P.vrijedi(x, dan)]
    return [x for x in xs if not x.get("zamjena")] or xs[:1]


def razlozi(k, t=None, v=None, dan=None):
    """({"za": [...], "rizik": [...]}): t = P.trziste()[id], v = P.tvrtke(id), either may be None."""
    pon = t["ponuda"] if t and not t["ponuda_raste"] else None
    za, rizik = _rucno(k, "za", dan)[:1], []
    if pon and pon >= SVI and not k.get("nastaju"):
        za.append(_r("gotovo svi tokeni već su na tržištu", "almost all tokens are already on the market"))
    if pon and pon < POLA and not k.get("zakljucano"):
        rizik.append(_r("više od polovice tokena još nije na tržištu", "more than half of the tokens are not on the market yet") if pon < MANJINA
                     else _r("oko polovice tokena još nije na tržištu", "about half of the tokens are not on the market yet"))
    top = v["popis"][0]["kolicina"] / v["ukupno"] * v["udio"] if v and v["popis"] and v["ukupno"] and v["udio"] else 0
    if top >= VELIK:
        rizik.append(_r(f"jedna tvrtka s burze drži količinu jednaku oko {100 * top:.0f}\u00a0% tokena na tržištu",
                        f"one listed company holds an amount equal to about {100 * top:.0f}% of the tokens on the market"))
    return {"za": _dva(za), "rizik": _dva(rizik + _rucno(k, "rizik", dan))}


def zakljucak(k, t=None, v=None, dan=None):
    """{"razina": "ima" or "premalo", "hr": [(label, text)], "en": [(label, text)]}; premalo: one pair without a label."""
    r = razlozi(k, t, v, dan)
    if not r["rizik"]:
        return {"razina": "premalo", **{j: [("", PREMALO[j])] for j in ("hr", "en")}}
    return {"razina": "ima", **{j: [(NATPIS[j][i], VEZNIK[j].join(x[j] for x in r[s]).rstrip(".") + ".")
                                    for i, s in enumerate(("za", "rizik")) if r[s]] for j in ("hr", "en")}}


def tekst(z, j):
    return " ".join(f"{a} {b}".strip() for a, b in z[j])
