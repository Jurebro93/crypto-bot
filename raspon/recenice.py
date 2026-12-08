"""Two plain sentences per token, Croatian and English, built only from the measured numbers (raspon/citaj.py).

    1. where the price is in the range (or why we cannot say)
    2. what this token's earlier ranges did, the uncomfortable part included: how many ended under the low.
       While the token's own record is short (under uzorak_min ended ranges; internal, never in the text) the
       record of all tracked tokens stands next to it, in the same sentence.

The sentences say results (prices, days, counts, shares). They never say how a range is found: no threshold, no
window, no formula. Nothing here is advice.
"""
import time

D = 86400
_MJ = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _loc(s, jezik):
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".") if jezik == "hr" else s


def cijena(x, jezik):
    """$1.23, $0.0169, $0.00001234 (four significant digits under one dollar); decimal comma in Croatian."""
    if x is None or x <= 0:
        return "–"
    if x >= 1:
        return _loc(f"${x:,.2f}", jezik)
    s = f"{x:.4g}"
    if "e" in s:
        s = f"{x:.14f}".rstrip("0")
    return _loc("$" + s, jezik)


def posto(x, jezik):
    """A fraction as a whole percent: 30 % (Croatian), 30% (English)."""
    return f"{x * 100:.0f} %" if jezik == "hr" else f"{x * 100:.0f}%"


def _jedan(n):
    return n % 10 == 1 and n % 100 != 11


def _par(n):
    return n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)


def trajanje(s, jezik):
    if s is None:
        return "–"
    n = int(round(s / D))
    if jezik == "hr":
        return "manje od jednog dana" if n < 1 else f"{n} dan" if _jedan(n) else f"{n} dana"
    return "less than a day" if n < 1 else "1 day" if n == 1 else f"{n} days"


def datum(ts, jezik):
    t = time.gmtime(ts)
    return f"{t.tm_mday}.{t.tm_mon}." if jezik == "hr" else f"{t.tm_mday} {_MJ[t.tm_mon - 1]}"


_KAKO = {
    "hr": {"dolje": "padom ispod dna", "gore": "probojem iznad vrha",
           "izblijedio": "bez proboja, cijena se smirila u sredini", "rupa": "prekidom u našim podacima"},
    "en": {"dolje": "with a drop below its low", "gore": "with a break above its high",
           "izblijedio": "without a break, the price settled in the middle", "rupa": "with a gap in our data"},
}


def _gdje(pol, jezik):
    if pol < 0:
        return "ispod njegova dna" if jezik == "hr" else "below its low"
    if pol > 1:
        return "iznad njegova vrha" if jezik == "hr" else "above its high"
    if jezik == "hr":
        rijec = "pri dnu" if pol < 1 / 3 else "pri vrhu" if pol > 2 / 3 else "oko sredine"
        return f"{rijec}, na {posto(pol, jezik)} visine raspona"
    rijec = "near the low" if pol < 1 / 3 else "near the high" if pol > 2 / 3 else "around the middle"
    return f"{rijec}, {posto(pol, jezik)} of the way from the low to the high"


def prva(r, jezik):
    """Where the price is in the range."""
    st = r.get("status")
    if st == "raspon" and r.get("polozaj") is not None:
        lo, hi = cijena(r["dno"], jezik), cijena(r["vrh"], jezik)
        if jezik == "hr":
            return (f"Raspon od {lo} do {hi} traje {trajanje(r.get('traje_s'), jezik)}; cijena je sada "
                    f"{_gdje(r['polozaj'], jezik)}.")
        return (f"The range from {lo} to {hi} has lasted {trajanje(r.get('traje_s'), jezik)}; the price is now "
                f"{_gdje(r['polozaj'], jezik)}.")
    if st == "nema":
        z = r.get("zadnji")
        if z:
            lo, hi = cijena(z["dno"], jezik), cijena(z["vrh"], jezik)
            if jezik == "hr":
                return (f"Sada nije u rasponu: zadnji raspon (od {lo} do {hi}) završio je {datum(z['do_ts'], jezik)} "
                        f"{_KAKO[jezik][z['kako']]}.")
            return (f"It is not in a range now: the last one (from {lo} to {hi}) ended on "
                    f"{datum(z['do_ts'], jezik)} {_KAKO[jezik][z['kako']]}.")
        return ("Sada nije u rasponu i dosad mu nismo izmjerili nijedan." if jezik == "hr"
                else "It is not in a range now and we have not measured one for it so far.")
    if st in ("malo", "ceka"):
        return ("Još nemamo dovoljno povijesti cijene da izmjerimo raspon ovog tokena." if jezik == "hr"
                else "We do not have enough price history yet to measure a range for this token.")
    if st == "izvan":
        return ("Ovaj token trenutačno ne pratimo, pa ne možemo reći je li sada u rasponu." if jezik == "hr"
                else "We are not tracking this token at the moment, so we cannot say whether it is in a range now.")
    return ("Nemamo svježu cijenu ovog tokena, pa ne možemo reći je li sada u rasponu." if jezik == "hr"
            else "We have no fresh price for this token, so we cannot say whether it is in a range now.")


def _svi(svi, jezik):
    """The record of all tracked tokens as a clause: how often the low broke. "" without an ended range."""
    n = (svi or {}).get("zavrseno") or 0
    if not n:
        return ""
    d = svi.get("dolje") or 0
    if jezik == "hr":
        return f"kod svih praćenih tokena padom ispod dna završilo je {posto(d / n, jezik)} raspona ({d} od {n})"
    return f"across all tracked tokens {posto(d / n, jezik)} of ranges ended with a drop below the low ({d} of {n})"


def druga(r, svi, jezik, uzorak_min=5):
    """What this token's earlier ranges did, with how often the low broke. One sentence: while the token's own
    record is short, its second half is the record of all tracked tokens instead of the usual length."""
    p = r.get("povijest") or {}
    n, d, g, i = (p.get(k) or 0 for k in ("zavrseno", "dolje", "gore", "izblijedio"))
    opce = _svi(svi, jezik)
    if not n:
        if jezik == "hr":
            return ("Ovom tokenu još nismo vidjeli kraj nijednog raspona; " + opce + "." if opce else
                    "Još nismo vidjeli kraj nijednog raspona, pa ne znamo kako obično završavaju.")
        return ("We have not seen any range of this token end yet; " + opce + "." if opce else
                "We have not seen any range end yet, so we do not know how they usually end.")
    if n == 1:
        kako = "dolje" if d else "gore" if g else "izblijedio"
        s = (f"Ovaj token je prije imao 1 raspon i on je završio {_KAKO['hr'][kako]}" if jezik == "hr"
             else f"This token has had 1 earlier range and it ended {_KAKO['en'][kako]}")
    elif jezik == "hr":
        if d == 0:
            dolje = "nijedan nije završio padom ispod dna"
        else:
            glagol = "je završio" if _jedan(d) else "su završila" if _par(d) else "je završilo"
            dolje = f"{d} {glagol} padom ispod dna"
        s = (f"Ovaj token je prije imao {n} {'raspon' if _jedan(n) else 'raspona'}: {dolje}, "
             f"{g if g else 'nijedan'} probojem iznad vrha" + (f", {i} bez proboja" if i else ""))
    else:
        s = (f"This token has had {n} earlier ranges: {d if d else 'none'} ended with a drop below the low, "
             f"{g if g else 'none'} with a break above the high" + (f", {i} without a break" if i else ""))
    if n < uzorak_min and opce:
        return s + "; " + opce + "."
    med = p.get("med_zivot_s")
    if n > 1 and med:
        s += (f"; obično su trajali oko {trajanje(med, jezik)}" if jezik == "hr"
              else f"; they usually lasted about {trajanje(med, jezik)}")
    return s + "."


def recenice(r, svi=None, uzorak_min=5):
    """{"hr": [first, second], "en": [first, second]} for one token's row (raspon/citaj._red)."""
    return {j: [prva(r, j), druga(r, svi, j, uzorak_min)] for j in ("hr", "en")}
