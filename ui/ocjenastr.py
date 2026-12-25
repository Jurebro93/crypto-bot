"""The quality score in the app (25.12., vlasnik: "dodati u tablicu, neku ocjenu i opisati tu ocjenu kako je napravljena
... i poredati ih automatski po toj ocjeni"): the one place where a page reads kvaliteta/ocjena.py.

    stanje(now)            the last daily pass as the pages need it (svjeze / zadano / red)
    za_redak(t, st, now)   what one row of a list prints: {"n", "nepotpuno", "razlozi", "kratko", "bez", "red"}
    kartica(mint, ...)     the small card on the token page of the app
    page(qs)               /ocjena-kvalitete: how the score is made, in plain words

The words name which facts are measured and which count most; no share, no limit and no formula is ever printed (the
owner's rule). They say the score describes the token today; nothing here may say that it foretells the price.
Display only: nothing that trades reads this module (tests/test_ocjena_offline.py)."""
import json
import time

from kvaliteta import ocjena as O
from kvaliteta import zdravlje as Z
from ui import redak as R
from ui.html import esc

PUT = "/ocjena-kvalitete"
CEKA = "Čeka ocjenu"
PROVJERAVAMO = "Provjeravamo"
NEPOTPUNO = "nepotpuno"
NEMA_IZRACUNA = "Ocjene se trenutno ne računaju."
UVOD = ("Poredano po našoj ocjeni kvalitete.", "Ocjena opisuje token danas, ne predviđa cijenu.")
KAKO = f'<a class="ms-acc" href="{PUT}">Kako nastaje ocjena?</a>'
PAD = 0.5     # liquidity or value now under this share of the one the score was made with: the number is not shown
PALO = "Cijena ili likvidnost naglo je pala, pa ocjenu sada ne prikazujemo."


def stanje(now=None, path=None):
    return O.citaj(now, path)


def broj(x):
    """The number as printed (a whole one), None without a score."""
    return None if x is None else int(round(x))


def _slab(kod):
    return kod.endswith("_lose") or kod in ("mlad", "bez_d", "print")


def za_redak(t, st, now=None):
    """t: a token as a list holds it ({"mint", "liq", "liq_kind", "mcap", "fdv_only", "created_ts"}). "red" is its group in the list: 0 =
    scored, 1 = being checked, 2 = without a score."""
    now = now or time.time()
    r = (st.get("red") or {}).get(t.get("mint"))
    out = {"n": None, "nepotpuno": False, "razlozi": [], "kratko": [], "bez": None, "red": 2, "trosak": None, "povjerenje": None, "slab": False}
    if r is None or r["ocjena"] is None:
        kod = r["bez"] if r else O.MLAD if t.get("created_ts") and Z.mlad(t["created_ts"], now) else None
        return dict(out, bez=O.BEZ[kod][0] if kod in O.BEZ else CEKA)
    # both must be the figure of ALL pools: one pool against all of them would look like a fall
    if t.get("liq_kind") == "all" and t.get("liq") is not None and r["liq"] and t["liq"] < PAD * r["liq"] \
            or t.get("mcap") and not t.get("fdv_only") and r["mc"] and t["mcap"] < PAD * r["mc"]:
        return dict(out, bez=PROVJERAVAMO, red=1)
    return dict(out, n=broj(r["ocjena"]), nepotpuno=r["povjerenje"] == O.NISKA, razlozi=O.rijeci(r["razlozi"]), red=0,
                kratko=O.rijeci(r["razlozi"], kratko=True),
                trosak=r["trosak"], povjerenje=r["povjerenje"],
                slab=bool(r["razlozi"]) and _slab(r["razlozi"][-1][0]) and not _slab(r["razlozi"][0][0]))


def kljuc(t, o):
    """The order of a list: the printed number, then the cheaper sale, then the larger value; the rest by value."""
    return (o["red"], -(o["n"] or 0), o["trosak"] if o["trosak"] is not None else 1.0, -(t.get("mcap") or 0))


def aria(o):
    return f"Ocjena kvalitete {o['n']} od 100"


def celija(o):
    """The number of one row ("–" without one); an incomplete one has a dot and the word."""
    if o["n"] is None:
        return f'<span class="mc-o mut">{esc(R.DASH)}</span>'
    nep = f'<i class="mc-dot" title="{NEPOTPUNO}"></i><small><span>{NEPOTPUNO}</span></small>' if o["nepotpuno"] else ""
    return f'<span class="mc-o" aria-label="{aria(o)}"><b>{o["n"]}</b>{nep}</span>'


def dva(o):
    """At most two short reasons for one line of a list: the first, and the last (a weak fact is always the last one). In the
    lower half the weak one comes first: a phone shows only one, and it should say why the score is low."""
    r = o["kratko"]
    r = list(r) if len(r) < 3 else [r[0], r[-1]]
    return r[::-1] if o["n"] is not None and o["n"] < 50 and o["slab"] else r


# ---------- the card on the token page ------------------------------------------------------------------------------------

def kartica(mint, liq=None, now=None, st=None, mcap=None):
    """"Ocjena kvalitete 82 / 100", how sure we are, the reasons, the link to the method; "" when the token has no
    number. liq, mcap: the liquidity of all pools and the value the page prints, when it knows them. Never raises."""
    try:
        st = st or stanje(now)
        o = za_redak({"mint": mint, "liq": liq, "liq_kind": "all" if liq is not None else None, "mcap": mcap}, st, now)
        if o["n"] is None and o["red"] != 1:
            return ""
        if o["n"] is None:
            tijelo = f'<p class="ok-n"><b>{PROVJERAVAMO}</b></p><p class="ok-p">{PALO}</p>'
        else:
            tijelo = (f'<p class="ok-n" aria-label="{aria(o)}"><b>{o["n"]}</b> / 100</p>'
                      + "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in o["razlozi"]) + "</ul>"
                      + f'<p class="ok-p">Pouzdanost ocjene: {o["povjerenje"]}</p>')
        return ('<style>.ok-k{background:var(--soft);border-radius:18px;padding:14px 18px;margin:18px 0 0}.ok-k h2{font-size:17px;margin:0}'
                '.ok-n{font-size:20px;margin:4px 0;font-variant-numeric:tabular-nums}.ok-n b{font-size:28px}'
                '.ok-k ul{margin:4px 0;padding-left:20px;line-height:1.5}.ok-p{font-size:15px;color:var(--mut);margin:4px 0}</style>'
                f'<section class="ok-k"><h2>Ocjena kvalitete</h2>{tijelo}<p class="ok-p">Opisuje token danas, ne predviđa cijenu. {KAKO}</p></section>')
    except Exception as e:  # noqa: BLE001 - the page never breaks over this card
        print(f"ocjena: {type(e).__name__}: {e}"[:200])
        return ""


# ---------- the method page -----------------------------------------------------------------------------------------------

DIJELOVI = (
    ("Je li preživio.", "Koliko dugo postoji, drži li vrijednost zadnja tri mjeseca i skače li mu cijena divlje. Ovo vrijedi "
                        "najviše, jer se dug život teško može namjestiti."),
    ("Možeš li ga prodati.", "Procjenjujemo koliko bi izgubio kad bi odjednom prodao veći iznos."),
    ("Trguje li se stvarno.", "Brojimo dane s pravim trgovanjem. Jedan veliki dan ne pomaže."),
    ("Tko ga drži.", "Je li raširen među mnogo ljudi ili ga drži nekoliko novčanika. Burze koje prepoznamo ne brojimo kao jednog "
                     "vlasnika."),
)
PITANJA = (
    ("Što radimo kad nešto ne znamo?", "Napišemo da nema dovoljno podataka. Bez važnih podataka token nema ocjenu. Ako ne znamo samo "
                                       "tko ga drži, ne može dobiti najvišu ocjenu."),
    ("Može li se ocjena namjestiti?", "Teško, ali nije nemoguće. Tokene koji izgledaju namješteno ne ocjenjujemo, a nagli skok "
                                      "volumena ili broja holdera ne donosi bodove."),
    ("Kad se mijenja?", "Jednom dnevno, polako. Samo jak pad cijene ili likvidnosti vidi se odmah. Ako token "
                        "padne na našoj provjeri, nestaje s popisa."),
    ("Što ocjena ne govori?", "Ne govori hoće li cijena rasti. I dobri tokeni često padaju. Provjeravamo drže li se tokeni s višom "
                              "ocjenom kasnije bolje. Ovo nije financijski savjet."),
)
METODA_CSS = """<style>.ok-m h1{margin-bottom:10px}.ok-m{font-size:17px;line-height:1.5}.ok-m ol{padding-left:24px;margin:8px 0}.ok-m li{margin:0 0 10px}
.ok-m h2{font-size:20px;margin:26px 0 6px}.ok-m p{margin:0 0 10px}.ok-adm{font-size:13px;overflow-wrap:anywhere}</style>"""


def _admin():
    """The owner's block: coverage and the results of the checks. The class is cut from every other role's copy."""
    a = O.za_admina()
    if not a.get("ts"):
        return ""
    red = [f"Zadnji izračun {time.strftime('%d.%m.%Y. %H:%M', R.zg(a['ts']))}", json.dumps(a["pokrivenost"], ensure_ascii=False)]
    red += [f"{v}, {w} dana ({time.strftime('%d.%m.%Y.', R.zg(t))}): {json.dumps(x, ensure_ascii=False)}" for t, v, w, x in a["test"]]
    return ('<div class="adm-only ok-adm" translate="no"><h2>Za vlasnika</h2>' + "".join(f"<p>{esc(x)}</p>" for x in red) + "</div>")


def page(qs=None):
    b = [METODA_CSS, '<div class="ms-page ok-m">', R.top("Kako nastaje ocjena"),
         "<p>Ocjena od 0 do 100 kaže koliko je token danas kvalitetan u usporedbi s ostalim starijim tokenima na našem popisu.</p>",
         "<h2>Gledamo četiri stvari, od najvažnije</h2><ol>",
         "".join(f"<li><b>{esc(n)}</b> {esc(t)}</li>" for n, t in DIJELOVI), "</ol>",
         "".join(f"<h2>{esc(p)}</h2><p>{esc(o)}</p>" for p, o in PITANJA),
         '<p><a class="ms-acc" href="/tokens?t=najveci">Pogledaj tokene po ocjeni</a></p>', _admin(), "</div>"]
    return "Kako nastaje ocjena", "".join(b)
