"""Tjedni pregled, the owner's page /tjedni-pregled (feature `tjedno`, 21.12.2026.): the weekly text with measured
numbers that report/pregled.py built at night, shown so the owner can read it, copy it and paste it into Substack.

The caller (run_ui.py) checks the owner BEFORE this module is asked for anything. A page view reads the directory
listing and one small JSON file: no database, no network, nothing computed. Nothing here sends or posts the text.
Query parameters are accepted only from fixed sets: `tjedan` must be a date AND a file name of the listing (a path is
never built from the query), `lang` en | hr (default en), `imena` 0 | 1 (default 0: the text without names).
Everything written into the HTML goes through ui.html.esc.
"""
import os
import re

from report import pregled as P
from ui.html import esc

WEEKS_SHOWN = 4
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MINT = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

UNFINISHED = "Tjedan još nije dovršen: što nedostaje, pokušat će se ponovno sljedeće noći."
CSS = """<style>
.tp-row{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;margin:8px 0}
.tp-row a.on{font-weight:700;text-decoration:none;color:inherit}
.tp-f{display:block;width:100%;box-sizing:border-box;font-size:16px;line-height:1.45;font-family:inherit;padding:10px;
 border:1px solid var(--line);border-radius:8px;background:var(--card);color:inherit;margin:8px 0}
textarea.tp-f{height:60vh;resize:vertical}
.tp-b{display:block;width:100%;min-height:44px;box-sizing:border-box;font-size:16px;font-weight:600;padding:10px;
 border:0;border-radius:8px;background:var(--acc);color:#fff;cursor:pointer;margin:8px 0 16px}
.tp-why li{margin:4px 0}
</style>"""

JS = """<script>
function tpCopy(id,btn){var el=document.getElementById(id),old=btn.textContent;
function ok(){btn.textContent=btn.getAttribute('data-ready');setTimeout(function(){btn.textContent=old},1500)}
function fb(){el.focus();el.select();try{document.execCommand('copy');ok()}catch(e){}}
if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(el.value).then(ok,fb)}else{fb()}}
</script>"""


def _one(qs, key):
    v = (qs or {}).get(key)
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
    return v if isinstance(v, str) else None


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return 0


def _hr_day(day):
    y, m, d = day.split("-")
    return f"{int(d)}.{int(m)}.{y}."


def _href(day, lang, names):
    return f"/tjedni-pregled?tjedan={day}&amp;lang={lang}&amp;imena={1 if names else 0}"


def _why(code, w):
    """One Croatian sentence for a stored reason; numbers only, never a name."""
    n, x, h, c = _int(w.get("n")), _int(w.get("x")), _int(w.get("h")), _int(w.get("c"))
    what = "nakon sedam dana" if h == 168 else "nakon jednog dana"
    # 21.12. (review 0-T-D5): the sentence follows the count (1 sat, 2 sata, 5 sati); each form is one i18n entry
    rupa = P._pl(h, "hr", (f"{h} sat tog tjedna prošao je", f"{h} sata tog tjedna prošla su",
                           f"{h} sati tog tjedna prošlo je"))
    presk = P._pl(c, "hr", (f"{c} kandidat preskočen", f"{c} kandidata preskočena", f"{c} kandidata preskočeno"))
    return {
        "nema_baze": ("Pozivi influencera: baza poziva nije dostupna." if w.get("what") == "kol"
                      else "Bondanja i rug: baza bondanih tokena nije dostupna."),
        "greska": "Izračun jednog dijela nije uspio.",
        "stop": "Noćni posao je stao prije kraja noći, pa jedan dio nije izračunat.",
        "nema_tokena": "Bondanja: taj tjedan nije skupljen nijedan bondani token.",
        "nema_tokena_prije": "Tjedan prije: nije skupljen nijedan bondani token.",
        "premalo": f"Preživljavanje {what}: premalo tokena za pošten broj (n = {n}).",
        "nedovrseno": f"Preživljavanje {what}: očitanja još nisu stigla dovoljno daleko za {x} od {n} tokena.",
        "rupa": f"Skupljanje: {rupa} bez ijednog novog tokena.",
        "prvi_tjedan": "Tjedan prije: pouzdano mjerimo tek od 7.12.2026., pa ovaj pregled nema broj za sedam dana.",
        "rug_nema_ocitanja": "Rug: za tokene tog tjedna nema minutnih očitanja.",
        "rug_preskocen": f"Rug: {presk} jer cijena prije pada nije potvrđena.",
        "kol_nema": "Pozivi influencera: taj tjedan nema izmjerenih prvih poziva.",
        "kol_malo": f"Pozivi influencera: taj tjedan je premalo izmjerenih prvih poziva za pošten postotak (n = {n}).",
    }.get(code)


def missing(d):
    """The Croatian lines of the card "Što nije ušlo i zašto" for one stored week (no duplicates, stored order)."""
    out = []
    for b in P.BLOCKS:
        blk = d["blocks"].get(b)
        for w in (blk.get("why") if isinstance(blk, dict) else None) or []:
            if not isinstance(w, dict):
                continue
            line = _why(w.get("code"), w)
            if line and line not in out:
                out.append(line)
    if not P.complete(d):
        out.append(UNFINISHED)
    elif d.get("final"):
        out.append("Nakon tri noći ovaj je tjedan zaključen s onim što je izmjereno.")
    return out


def page(qs=None):
    """(title, body) of /tjedni-pregled. The caller has already checked that the user is the owner."""
    days = P.listing()
    lang = _one(qs, "lang") if _one(qs, "lang") in ("en", "hr") else "en"
    names = _one(qs, "imena") == "1"
    head = "<h1>Tjedni pregled za Substack</h1>"
    note = ("<p class=muted>Ovaj tekst nitko ne objavljuje umjesto tebe. Pročitaj ga, zalijepi u Substack i objavi "
            "sam.</p>")
    if not days:
        return "Tjedni pregled", (head + "<div class=card><p>Još nema nijednog tjednog pregleda. Prvi se slaže noću "
                                         "nakon što tjedan završi.</p></div>" + note)
    want = _one(qs, "tjedan")
    day = want if want and _DAY.match(want) and want in days else days[0]
    d = P.load(os.path.join(P.folder(), day + ".json"))
    weeks = " ".join(f'<a href="{_href(x, lang, names)}"{" class=on" if x == day else ""}>{esc(_hr_day(x))}</a>'
                     for x in days[:WEEKS_SHOWN])
    langs = " | ".join(f'<a href="{_href(day, x, names)}"{" class=on" if x == lang else ""} translate=no>{x.upper()}</a>'
                       for x in ("en", "hr"))
    nm = " | ".join(f'<a href="{_href(day, lang, v)}"{" class=on" if v == names else ""}>{label}</a>'
                    for v, label in ((False, "Bez imena"), (True, "S imenima")))
    body = [CSS, head, f"<div class=tp-row>{weeks}</div>", f"<div class=tp-row>{langs}</div>",
            f"<div class=tp-row>{nm}</div>"]
    if d is None:
        body.append("<div class=card><p>Datoteka ovog tjedna ne može se pročitati.</p></div>")
        return "Tjedni pregled", "".join(body) + note
    try:
        title, text = P.title(d, lang), P.text(d, lang, names)
        why = missing(d)       # 21.12. (review 1-TJ-B5): a reason of the wrong shape gives the card, not an error page
    except Exception:  # noqa: BLE001
        body.append("<div class=card><p>Datoteka ovog tjedna ne može se pročitati.</p></div>")
        return "Tjedni pregled", "".join(body) + note
    if not P.complete(d):       # before the copy buttons, so an unfinished week is not pasted by mistake
        body.append(f"<p style='font-weight:600'>{UNFINISHED}</p>")
    body.append(f'<input id=tp-naslov class=tp-f readonly translate=no value="{esc(title)}">'
                '<button type=button class=tp-b data-ready="Kopirano" onclick="tpCopy(\'tp-naslov\',this)">Kopiraj '
                'naslov</button>'
                f'<textarea id=tp-tekst class=tp-f readonly translate=no>{esc(text)}</textarea>'
                '<button type=button class=tp-b data-ready="Kopirano" onclick="tpCopy(\'tp-tekst\',this)">Kopiraj '
                'tekst</button>')
    own = d.get("owner_only")
    mint = own.get("token") if isinstance(own, dict) else None
    worst = (d["blocks"].get("rug") or {}).get("worst") if isinstance(d["blocks"].get("rug"), dict) else None
    if worst and isinstance(mint, str) and _MINT.match(mint):
        body.append(f'<p><a href="/token/{esc(mint)}">Pogledaj token prije objave</a></p>')
    body.append("<h2>Što nije ušlo i zašto</h2><div class=card>"
                + ("<ul class=tp-why>" + "".join(f"<li>{esc(x)}</li>" for x in why) + "</ul>" if why
                   else "<p>Sve je ušlo.</p>") + "</div>")
    body.append(note)
    body.append(JS)
    return "Tjedni pregled", "".join(body)
