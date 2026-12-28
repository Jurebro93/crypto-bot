"""What a project and its largest holders do, in the app (27.12.): the one place where a page reads lanac/podaci.py.

    blok(mint, now)   the block of the token page; "" for a token we do not follow on the chain or before the first reading

The conclusion comes first, each answer with its level (Dokazano / Vjerojatno / Ne znamo). An account is named only by its role with the
evidence, never by a name we did not confirm, and no address is printed (the link leads to it). Both languages are written here
(translate=no). APP ONLY, display only: nothing that trades reads this module (tests/test_lanac_offline.py)."""
import time

from lanac import podaci as L
from ui import redak as R
from ui.html import esc

NB = R.NBSP
T = {
    "hr": {
        "naslov": "Što radi projekt i najveći vlasnici", "dokazano": "Dokazano", "vjerojatno": "Vjerojatno", None: "Ne znamo",
        "kup": "Projekt stvarno kupuje svoj token.", "kupio": "{r} kupio je oko {t}{usd}.", "za": " za oko {x}", "r": "U zadnjih 7 dana", "r_do": "U 7 dana do {d}",
        "spalj": "Kupljene tokene spaljuje, pa ih je sve manje.", "udio": "To je {x} svih postojećih tokena.",
        "do_sada": "Od početka je spaljeno {x} svih tokena.", "bez_usd": "Koliko je platio, ne znamo.",
        "pad": "Ukupan broj tokena u 7 dana pao je za {t}. Zašto se to ne poklapa s kupnjama, ne znamo.",
        "ne_kup": "{r} nismo vidjeli da novčanici koje je projekt objavio kupuju token.",
        "ne_kup_pada": "Broj tokena i dalje pada, dakle netko ih spaljuje, ali nismo vidjeli kupnje s novčanika koje je projekt objavio. Kupuje li s nekog drugog, ne znamo.",
        "rano_kup": "Kupuje li projekt svoj token, još ne zaključujemo: vidjeli smo {d} od potrebnih 7 dana.",
        "burze": "Šalju li tim i ulagači tokene na burze", "tko": "Gledamo riznicu, račune koje je napunila i primatelje isplata po rasporedu (vjerojatno tim i ulagači). Račune koji nisu ništa potrošili čitamo jednom mjesečno, nakon isplate.",
        "bez_nap": ("riznicu, račune koje je napunila i", "riznicu i"), "rano_p": "Još ne zaključujemo: račune koji primaju isplate projekta još nismo pročitali.",
        "rano_b": "Još ne zaključujemo: pročitali smo {a} od {b} računa.",
        "dio_b": "Pročitali smo {a} od {b} računa.",
        "na_b": "U zadnjih {d} s {n} poslano je {t} na račune burzi. To nije dokaz prodaje.",
        "nista_b": "U zadnjih {d} nismo vidjeli slanje na račune burzi koje poznajemo.",
        "prod": "Izravno na tržištu prodano je {t}.", "nep": "Još {t} otišlo je na račune čijeg vlasnika ne znamo, a to može biti i burza.",
        "vl": "Što rade najveći vlasnici", "vl_s": "Gledamo {n} računa koji su najveći sada ili su to bili prije 7 dana (bez riznice, burzi i poolova): {v} ima više tokena, {i} jednako, a {m} manje.", "novih": "Za još {n} ne znamo promjenu.",
        "drze": "Zajedno drže {t}.", "rano_v": "Promjenu ćemo pokazati kad prođe 7 dana, do sada {d}.", "vl_0": "Najveće račune još nismo pročitali.",
        "pr": "Novčanici koje pratimo", "pr_s": "Od {n} novčanika koje pratimo ovaj token drži {k}{t}.", "pr_t": ", zajedno {t}",
        "pr_p": "Prije 7 dana držalo ih je {k}.", "pr_0": "Drže li ga novčanici koje pratimo, još nismo pročitali.",
        "racuni": "Čiji su veliki računi", "racuna": "{n} računa", "racuna1": "jednog računa", "lanac": "Pogledaj na lancu", "n": "{n} računa", "kol": "Drže {t}", "kol1": "Drži {t}", "nema": "stanje ne znamo",
        "prom": "u 7 dana {t}", "isto": "u 7 dana bez promjene", "mjer": "Stanje: {d} Količina otkupa je procjena iz dijela kupnji i pada ukupnog broja tokena.",
        "mjer_u": "Stanje: {d} Količina otkupa je procjena iz dijela kupnji.",
    },
    "en": {
        "naslov": "What the project and the largest holders do", "dokazano": "Proven", "vjerojatno": "Probable", None: "We do not know",
        "kup": "The project really buys its own token.", "kupio": "{r} it bought about {t}{usd}.", "za": " for about {x}", "r": "In the last 7 days", "r_do": "In the 7 days to {d}",
        "spalj": "It burns what it buys, so there are fewer and fewer tokens.", "udio": "That is {x} of all existing tokens.",
        "do_sada": "{x} of all tokens have been burned since the start.", "bez_usd": "We do not know how much it paid.",
        "pad": "The total number of tokens fell by {t} in 7 days. Why that does not match the purchases, we do not know.",
        "ne_kup": "{r} we did not see the wallets the project published buy the token.",
        "ne_kup_pada": "The number of tokens is still falling, so someone burns them, but we saw no purchases from the wallets the project published. Whether it buys from another one, we do not know.",
        "rano_kup": "We do not conclude yet whether the project buys its own token: we have seen {d} of the 7 days needed.",
        "burze": "Do the team and investors send tokens to exchanges", "tko": "We watch the treasury, the accounts it filled and the recipients of scheduled payouts (probably the team and investors). Accounts that have spent nothing are read once a month, after the payout.",
        "bez_nap": ("the treasury, the accounts it filled and", "the treasury and"), "rano_p": "We do not conclude yet: we have not read the accounts that receive the project's payouts.",
        "rano_b": "We do not conclude yet: we have read {a} of {b} accounts.",
        "dio_b": "We have read {a} of {b} accounts.",
        "na_b": "In the last {d}, {t} went from {n} to accounts of exchanges. That does not prove a sale.",
        "nista_b": "In the last {d} we saw nothing sent to the exchange accounts we know.",
        "prod": "{t} was sold directly on the market.", "nep": "Another {t} went to accounts whose owner we do not know, and that can be an exchange too.",
        "vl": "What the largest holders do", "vl_s": "We look at {n} accounts that are the largest now or were 7 days ago (without the treasury, exchanges and pools): {v} have more tokens, {i} the same and {m} fewer.", "novih": "For another {n} we do not know the change.",
        "drze": "Together they hold {t}.", "rano_v": "We will show the change after 7 days; so far {d}.", "vl_0": "We have not read the largest accounts yet.",
        "pr": "Wallets we follow", "pr_s": "Of {n} wallets we follow, {k} hold this token{t}.", "pr_t": ", {t} together",
        "pr_p": "Seven days ago {k} held it.", "pr_0": "We have not read yet whether the wallets we follow hold it.",
        "racuni": "Whose the large accounts are", "racuna": "{n} accounts", "racuna1": "one account", "lanac": "See it on the chain", "n": "{n} accounts", "kol": "They hold {t}", "kol1": "It holds {t}", "nema": "balance unknown",
        "prom": "{t} in 7 days", "isto": "no change in 7 days", "mjer": "As of {d}. The amount bought is an estimate from part of the purchases and from the fall in the number of tokens.",
        "mjer_u": "As of {d}. The amount bought is an estimate from part of the purchases.",
    },
}
MJ = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
CSS = """<style>.lan{background:var(--soft);border-radius:18px;padding:14px 18px;margin:18px 0 0;font-size:15px;line-height:1.5}
.lan h2{font-size:17px;margin:0}.lan h3{font-size:15px;margin:16px 0 0}.lan p{margin:4px 0 0}.lan .m{color:var(--mut)}.lan .g{font-size:17px;font-weight:600}
.lan .r{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:0 9px;font-size:12px;font-weight:500;line-height:20px;color:var(--mut);white-space:nowrap}
.lan summary{cursor:pointer;color:var(--mut);padding:12px 0 0}.lan ul{list-style:none;margin:0;padding:0}.lan li{padding:10px 0;border-top:1px solid var(--line)}
.lan li:first-child{border:0}.lan-en{display:none}html[lang=en] .lan-en{display:block}html[lang=en] .lan-hr{display:none}</style>"""


def _br(x, j, dec):
    return R.num(x, dec) if j == "hr" else f"{x:,.{dec}f}"


def kolicina(x, sim, j, znak=False):
    """1096000000 -> "1,1 mlrd PUMP" / "1.1B PUMP"."""
    a = abs(x)
    g, hr, en = next(((g, h, e) for g, h, e in ((1e9, "mlrd", "B"), (1e6, "mil.", "M"), (1e3, "tis.", "K")) if a >= 0.9995 * g), (1, "", ""))
    v = a / g
    s = _br(v, j, 0 if v >= 99.95 or g == 1 else 1)
    pre = ("−" if x < 0 else "+") if znak else ""
    return f"{pre}{s}{NB + hr if hr and j == 'hr' else en}{NB}{esc(sim)}"


def dolari(x, j):
    g, hr, en = next(((g, h, e) for g, h, e in ((1e9, "mlrd", "B"), (1e6, "mil.", "M"), (1e3, "tis.", "K")) if x >= 0.9995 * g), (1, "", ""))
    v = x / g
    s = _br(v, j, 0 if v >= 99.95 or g == 1 else 1)
    return f"{s}{NB + hr if hr else ''}{NB}$" if j == "hr" else f"${s}{en}"


def posto(u, j):
    v = 100 * u
    if 0 < v < 0.1:
        return f"manje od 0,1{NB}%" if j == "hr" else "less than 0.1%"
    return f"{_br(v, j, 1)}{NB}%" if j == "hr" else f"{_br(v, j, 1)}%"


def _dana(n, j):
    return (f"{n}{NB}dan" if n % 10 == 1 and n % 100 != 11 else f"{n}{NB}dana") if j == "hr" else f"{n}{NB}day" + ("" if n == 1 else "s")


def _datum(d, j):
    return f"{d.tm_mday}.{d.tm_mon}." if j == "hr" else f"{d.tm_mday} {MJ[d.tm_mon - 1]}"


def _raz(r, t):
    return f' <span class=r>{t[r]}</span>'


def _otkup(o, sim, t, j):
    if not o["zakljuceno"]:
        return f'<p class=g>{t["rano_kup"].format(d=o["dana"])}{_raz(None, t)}</p>'
    r = t["r_do"].format(d=_datum(time.gmtime(o["do"]), j)) if o["do"] else t["r"]       # the days are UTC days
    if not o["kupuje"]:
        return f'<p class=g>{(t["ne_kup_pada"] if o["pada"] else t["ne_kup"]).format(r=r)}{_raz(o["razina"], t)}</p>'
    usd = t["za"].format(x=dolari(o["usd"], j)) if o["usd"] else ""
    d = [t["spalj"]] if o["spaljeno"] else []
    d += [t["udio"].format(x=posto(o["udio"], j))] if o["udio"] else []
    d += [t["do_sada"].format(x=posto(o["do_sada"], j))] if o["do_sada"] and o["spaljeno"] else []
    d += [] if usd else [t["bez_usd"]]
    d += [t["pad"].format(t=kolicina(o["pad"], sim, j))] if o["pad"] else []
    return (f'<p class=g>{t["kup"]}{_raz(o["razina"], t)}</p><p>{t["kupio"].format(r=r, t=kolicina(o["tokena"], sim, j), usd=usd)}{_raz(o["razina_kol"], t)}</p>'
            f'<p>{" ".join(d)}</p>')


def _burze(b, sim, t, j):
    k = lambda x: kolicina(x, sim, j)  # noqa: E731
    if not b["primatelji"]:              # who receives the payouts is not known yet: nothing about them, no numbers
        return f'<h3>{t["burze"]}{_raz(None, t)}</h3><p>{t["rano_p"]}</p>'
    if not b["zakljuceno"]:
        s, r = t["rano_b"].format(a=b["procitano"], b=b["racuna"]), None
    else:
        na = sum(b["na_burzu"].values())
        d = "30" + NB + ("dana" if j == "hr" else "days") if b["dana"] >= 30 else _dana(b["dana"], j)
        if na > 0:
            s, r = t["na_b"].format(d=d, n=t["racuna"].format(n=b["posiljatelja"]) if b["posiljatelja"] != 1 else t["racuna1"], t=k(na)), "vjerojatno" if b["na_burzu"]["vjerojatno"] else "dokazano"
        else:
            s, r = t["nista_b"].format(d=d), None if b["nepoznato"] else "vjerojatno"
        s += " " + t["prod"].format(t=k(b["prodano"])) if b["prodano"] else ""
        s += " " + t["nep"].format(t=k(b["nepoznato"])) if b["nepoznato"] else ""
        s += " " + t["dio_b"].format(a=b["procitano"], b=b["racuna"]) if b["procitano"] < b["racuna"] else ""
    return f'<h3>{t["burze"]}{_raz(r, t)}</h3><p>{s}</p><p class=m>{t["tko"] if b["napunjeni"] else t["tko"].replace(*t["bez_nap"])}</p>'


def _vlasnici(v, sim, t, j):
    if not v["n"]:
        return f'<h3>{t["vl"]}{_raz(None, t)}</h3><p>{t["vl_0"]}</p>'
    drze = t["drze"].format(t=kolicina(v["drze"], sim, j))
    if not v["zakljuceno"]:
        return f'<h3>{t["vl"]}{_raz(None, t)}</h3><p>{t["rano_v"].format(d=_dana(v["dana"], j))}</p>'
    novih = " " + t["novih"].format(n=v["novih"]) if v["novih"] else ""
    return f'<h3>{t["vl"]}{_raz("dokazano", t)}</h3><p>{t["vl_s"].format(n=v["n"], v=v["vise"], i=v["isto"], m=v["manje"])} {drze}{novih}</p>'


def _praceni(x, sim, t, j):
    if not x or not x["procitano"]:
        return f'<h3>{t["pr"]}{_raz(None, t)}</h3><p>{t["pr_0"]}</p>'
    s = t["pr_s"].format(n=_br(x["procitano"], j, 0), k=x["drzi"], t=t["pr_t"].format(t=kolicina(x["kolicina"], sim, j)) if x["drzi"] else "")
    s += " " + (t["pr_p"].format(k=x["prije"]["drzi"]) if x["zakljuceno"] else t["rano_v"].format(d=_dana(x["dana"], j)))
    return f'<h3>{t["pr"]}{_raz("dokazano", t)}</h3><p>{s}</p>'


def _racuni(grupe, opis, sim, t, j):
    red = []
    for g in grupe:
        o = opis[g["grupa"]]
        if g["kolicina"] is None:
            k = t["nema"]
        else:
            k = t["kol1" if g["n"] == 1 else "kol"].format(t=kolicina(g["kolicina"], sim, j))
            if g["promjena"] is not None:
                k += ", " + (t["isto"] if abs(g["promjena"]) <= L.ISTO * max(g["kolicina"], 1) else t["prom"].format(t=kolicina(g["promjena"], sim, j, True)))
        n = "" if g["n"] == 1 else " · " + t["n"].format(n=g["n"])
        veza = (f' <a href="https://solscan.io/account/{esc(g["novcanik"])}" target=_blank rel="noopener noreferrer">{t["lanac"]}</a>' if g["novcanik"] else "")
        red.append(f'<li><b>{esc(o[j].format(ime=g["ime"] or ""))}</b>{n}{_raz(g["razina"], t)}<p>{k}.</p><p class=m>{esc(o["dokaz_" + j])}{veza}</p></li>')
    return f'<details><summary>{t["racuni"]}</summary><ul>{"".join(red)}</ul></details>'


def blok(mint, now=None):
    try:
        s = L.stanje(mint, now or time.time())
        if s is None:
            return ""
        d, sim, opis = R.zg(s["ts"]), s["simbol"], L.opis(mint)

        def jezik(j):
            t = T[j]
            dat = _datum(d, j)
            return (f'<div class=lan-{j} lang={j} translate=no><h2>{t["naslov"]}</h2>{_otkup(s["otkup"], sim, t, j)}{_burze(s["burze"], sim, t, j)}'
                    f'{_vlasnici(s["vlasnici"], sim, t, j)}{_praceni(s["praceni"], sim, t, j)}{_racuni(s["grupe"], opis, sim, t, j)}'
                    f'<p class=m>{t["mjer" if s["otkup"]["nacin"] == "ponuda" else "mjer_u"].format(d=dat)}</p></div>')
        return f'{CSS}<section class=lan id=lanac>{jezik("hr")}{jezik("en")}</section>'
    except Exception as e:  # noqa: BLE001 - the page never breaks over this block
        print(f"lanac: {type(e).__name__}: {e}"[:200], flush=True)
        return ""
