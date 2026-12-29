"""The pages of the 30 serious projects in the app (27.12., vlasnik: "Stranica za svaki projekt, kao osobna iskaznica firme"; 28.12.:
ten more): the one place where a page reads projekti/.

    popis(now)             /projekti: what comes next in all of them (#datumi), then all of them, the most valuable first
    stranica(id, now)      /projekti/<id>: (title, body), None for an unknown id
    redak(mint)            the line of a token page that belongs to a project (PUMP, JUP, RAY), "" elsewhere
    top30_veze()           {CoinGecko id: {lang: (href, words)}} for the app's table of the 30 largest coins
    trazi(q)               the search: by symbol, name or another name of the project

First what the project does, the conclusion (projekti/zakljucak.py), where the price stands (projekti/kretanje.py) with the chart of its year, how far it
may go (ui/prognozastr.py), what comes next, then short answers; what is longer is closed under them, and who holds it, courts and investors are one line
each. A text of the card that has run out is not shown, and the sentence that stands for it says from which day it is. A price is of a moment, one a day
(prognozastr.trenutak), and always says so. Facts and no advice; a mark on the chart is a fact with a day, never a cause. Hacks and
courts name and link who reported them: they are claims about people and companies. Both languages are written here (translate=no), run_ui
sends a reader his own. Admins also see what has run out, what is uncertain and the sources. No network; nothing that trades reads this."""
import bisect
import datetime as dt
import re
import time

from projekti import kretanje as KR, podaci as P, serija as S, zakljucak as ZK
from ui import danstr, prognozastr
from ui.html import esc
from ui.prognozastr import cijena
from ui.zakljucci import mnozina

PUT = "/projekti"
N = "\u00a0"
MJ = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MJ_HR = ("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja", "srpnja", "kolovoza", "rujna", "listopada", "studenoga", "prosinca")
MJ_IME = ("siječanj", "veljača", "ožujak", "travanj", "svibanj", "lipanj", "srpanj", "kolovoz", "rujan", "listopad", "studeni", "prosinac")
OTVORENO = 3        # so many dates or events stand open, the rest is closed
USKORO = 3          # the next dates of all projects on top of the list
# projects that do about the same, every one of the 30 in one group: (hr, en, ids). By name on the page, nobody is ahead of anybody
SKUPINE = (
    ("Druge najveće mreže za aplikacije", "The other largest networks for apps", ("bnb", "eth", "sol")),
    ("Druge mreže za aplikacije", "Other networks for apps", ("ada", "avax", "gram", "hbar", "near", "sui")),
    ("Druge mreže za slanje novca", "Other networks for sending money", ("trx", "xlm", "xrp", "zec")),
    ("Drugi projekti za podatke, računalnu snagu i umjetnu inteligenciju", "Other projects for data, computing power and AI", ("link", "render", "tao")),
    ("Druge burze za zamjenu tokena", "Other exchanges for swapping tokens", ("aero", "cake", "jup", "ray", "uni")),
    ("Druge burze s polugom i mjesta za nove tokene", "Other leverage exchanges and places for new tokens", ("hype", "lit", "pump")),
    ("Drugi projekti za zajmove, štednju i digitalne dolare", "Other projects for lending, saving and digital dollars", ("aave", "ena", "ldo", "ondo", "pendle", "sky")),
)

TX = {
    "hr": dict(
        naslov="Projekti", natrag="Projekti", od="od {g}.",
        uvod="Kod {b} od {n} projekata vlasnici tokena zasad ne dobivaju ništa od prihoda.", i=" i ",
        desno="Iznos desno: koliko vrijede svi tokeni na tržištu.", iznos="vrijednost svih tokena",
        vrijedi="Svi tokeni na tržištu vrijede oko {v}.", nfa="Činjenice, nije savjet.",
        h=dict(cijena="Cijena", dolazi="Što dolazi", slicni="Slični projekti", zar="Od čega zarađuje", iza="Tko stoji iza", vl="Što dobivaju vlasnici tokena", novi="Dolaze li novi tokeni",
               drzi="Tko ga drži", hak="Je li bio hakiran", sud="Sud i vlasti", rizici="Rizici", ulog="Tko je uložio"),
        cij="Cijena je {d} bila {p}", prije={30: "prije 30 dana", 365: "prije godinu dana"},
        razl=("{x} viša nego {k}", "{x} niža nego {k}", "gotovo ista kao {k}"), spoj=(", a ", ", a "),
        btc={1: "U zadnjih 90 dana prošla je bolje od Bitcoina", 0: "U zadnjih 90 dana prošla je otprilike kao Bitcoin",
             -1: "U zadnjih 90 dana prošla je lošije od Bitcoina"},
        vrh=("od najviše u zadnjih godinu dana niža je {x}", "blizu je najviše u zadnjih godinu dana"), otad=("od najviše otad niža je {x}", "blizu je najviše otad"),
        pratimo="Pratimo je od {d}", malo="Pratimo je tek od {d}, pa grafa još nema.",
        crta="Cijena na kraju svakog dana", brojevi="Broj na grafu označava događaj iz popisa ispod. Ne znači da je taj događaj pomaknuo cijenu.", tada="Što se tada dogodilo",
        prvi=dict(sad=("Prvi fond na burzi u SAD-u koji prati njegovu cijenu", "Prvi fondovi na burzama u SAD-u koji prate njegovu cijenu"),
                  eu=("Prvi proizvod na burzi u Frankfurtu koji prati njegovu cijenu",) * 2),
        br=dict(n={30: "30 dana", 90: "90 dana", 365: "Godina dana"}, vrh="Najviša ({d})", dani="Cijena na kraju dana, zadnji dan svakog mjeseca i dani s događajem:"),
        oko="oko {d}", ostali="Ostali datumi ({n})", nema_datuma="Ne znamo ni za jedan važan datum do kraja {m}.",
        uskoro="Što dolazi uskoro", pomak="Datumi se mogu pomaknuti.", svi_datumi="Svi datumi ({n})", svi_projekti="Svi projekti",
        abeceda="po abecedi", u_godini="{x} u godinu dana",
        rast=("U godinu dana broj tokena na tržištu porastao je za oko {x} ({o}).",
              "U godinu dana broj tokena na tržištu smanjio se za oko {x}.", "U godinu dana broj tokena na tržištu gotovo se nije promijenio."),
        otkud=("otključani ili pušteni iz pričuve", "novi, otključani ili pušteni iz pričuve"),
        fond="Na burzi ima fondova i sličnih proizvoda koji prate njegovu cijenu: u SAD-u {sad}, u Frankfurtu {eu}.", f_od=("{n} (od {d})", "{n} (prvi od {d})"),
        f_ugovori="{n} koji drži samo ugovore na cijenu", f_ne="nijedan", f_gdje=dict(sad="SAD", eu="Frankfurt"), f_uz=", samo ugovori na cijenu",
        f_nema="Na burzama u SAD-u i u Frankfurtu nema fonda ni sličnog proizvoda koji prati njegovu cijenu (stanje {d}).", f_popis="Stanje {d}",
        vise="Više o tome", brojke="Prikaži brojke", stariji="Ostali slučajevi ({n})", gotovo="Završeno ({n})", popis="Prikaži popis ({n})",
        broj=dict(tvrtke=("tvrtka", "tvrtke", "tvrtki"), fondovi=("fond", "fonda", "fondova"), sud=("otvoren slučaj", "otvorena slučaja", "otvorenih slučajeva"),
                  ulog=("ulaganje", "ulaganja", "ulaganja")), sud_0=("nijedan slučaj", "nema otvorenih"), stanje_na="Stanje {d}: {s}",
        nacin=dict(otkup_unistenje="Novcem od naknada kupuje se token i trajno se uništava.",
                   unistenje="Dio tokena trajno se uništava, ali tko samo drži token, ne dobiva isplatu.",
                   otkup_drzi="Dijelom zarade kupuje se token, ali se većinom čuva, a ne uništava.",
                   kupovao="Vlasnici ne dobivaju isplatu; projekt je u 2026. povremeno kupovao token i čuva ga.",
                   zakljucani="Dio prihoda dobivaju samo oni koji zaključaju token.",
                   prijavljeni="Dio prihoda dobivaju samo oni koji token prijave za staking; token pritom ostaje slobodan.",
                   staking="Tko sudjeluje u stakingu, dobiva nagradu, ali gotovo svu u novim tokenima, a ne od prihoda. Tko token samo drži, ne dobiva ništa.",
                   nista="Vlasnici zasad ne dobivaju ništa od prihoda.",
                   mreza="Dio naknada trajno se uništava. Tko zaključa token, dobiva nagradu.",
                   mreza_sve="Sve naknade mreže trajno se uništavaju. Tko zaključa token, dobiva nagradu."),
        kratko=dict(otkup_unistenje="kupuje i uništava token", unistenje="uništava dio tokena", otkup_drzi="kupuje i čuva token", kupovao="povremeno kupovao token u 2026.",
                    zakljucani="dijeli onima koji zaključaju token", prijavljeni="dijeli onima koji token prijave za staking",
                    staking="nagrade za staking u novim tokenima", nista="vlasnicima zasad ništa", mreza="uništava dio naknada",
                    mreza_sve="uništava sve naknade"),
        svi="Gotovo svi tokeni već su na tržištu.", svi_novi="Gotovo svi dosad stvoreni tokeni na tržištu su, ali novi i dalje nastaju.",
        raste="Broj tokena nema gornju granicu i novi stalno nastaju.", raste_malo="Broj tokena nema gornju granicu, ali novih nastaje malo.",
        dio="Na tržištu je oko {n}" + N + "% tokena, ostali tek mogu doći.", zaklj="Oko polovice tokena vlasnici su sami zaključali.",
        ponuda_no="Ne znamo koliko je tokena već na tržištu.",
        tvrtke="Tvrtke s burze ({n}) drže oko {k}{v}{p}. Najviše ima {ime}.", tvrtka="Jedna tvrtka s burze, {ime}, drži oko {k}{v}{p}.",
        udio=", što je jednako oko {p} tokena na tržištu", vrijednost=" ({v})", nula="Ne znamo za tvrtku s burze koja ga drži.",
        prom=("U 30 dana količina je porasla za {p}.", "U 30 dana količina je pala za {p}.", "U 30 dana količina se gotovo nije promijenila."),
        kit="Od {r} velikih računa koje pratimo na jednoj velikoj burzi, na rast cijene klade se {a} ({v1}), a na pad {b} ({v2}). "
            "Dio oklada na pad može biti i zaštita.",
        put={1: "jednom", 2: "dvaput", 3: "triput"}, puta="{n} puta",
        hak_da="Da, {n}: {g}.", hak_gr="Greška samog projekta {n} je oštetila korisnike ({g}).", hak_ne="Provalu u sam projekt nismo našli.",
        hak_oko="Bilo je i slučajeva oko njega.", nema="Do {m} nismo našli nijedan slučaj.", nema_otv="Do {m} nismo našli otvoren slučaj.",
        povrat=dict(sve="Novac je vraćen.", dio="Vraćen je dio.", korisnicima="Korisnici su obeštećeni."),
        stanje="Stanje {d}: {s}.", krug_ne="ulaganje", a_nz="iznos nije poznat",
        web="Službena stranica", graf="Cijena i graf tokena", brojke_od="Brojke od {d}",
        adm="Provjera činjenica", adm_t="Provjereno {a}, sljedeća provjera {b}", adm_i="Isteklo: {x}.", adm_0="Ništa nije isteklo.",
        adm_n="Nesigurno", adm_iz="Izvori", adm_l="Rokovi provjere činjenica", adm_f="Fondovi na burzama (svi projekti)", red_t="Projekt iza tokena",
        red="{ime}: čime se bavi, što dobivaju vlasnici i koji je rizik", top="Više o projektu"),
    "en": dict(
        naslov="Projects", natrag="Projects", od="since {g}",
        uvod="At {b} of {n} projects token holders get nothing of the income so far.", i=" and ",
        desno="The amount on the right: what all tokens on the market are worth.", iznos="value of all tokens",
        vrijedi="All tokens on the market are worth about {v}.", nfa="Facts, not advice.",
        h=dict(cijena="Price", dolazi="What is coming", slicni="Similar projects", zar="How it earns", iza="Who is behind it", vl="What token holders get", novi="Are new tokens coming",
               drzi="Who holds it", hak="Has it been hacked", sud="Courts and authorities", rizici="Risks", ulog="Who invested"),
        cij="The price on {d} was {p}", prije={30: "30 days ago", 365: "a year ago"},
        razl=("{x} higher than {k}", "{x} lower than {k}", "almost the same as {k}"), spoj=(", and ", ", but "),
        btc={1: "Over the last 90 days it did better than Bitcoin", 0: "Over the last 90 days it did about the same as Bitcoin",
             -1: "Over the last 90 days it did worse than Bitcoin"},
        vrh=("it is {x} below its highest of the last 12 months", "it is close to its highest of the last 12 months"),
        otad=("it is {x} below its highest since then", "it is close to its highest since then"),
        pratimo="We have followed it since {d}", malo="We have followed it only since {d}, so there is no chart yet.",
        crta="The price at the end of each day", brojevi="A number on the chart marks an event from the list below. It does not mean the event moved the price.", tada="What happened then",
        prvi=dict(sad=("The first fund on a US exchange that follows its price", "The first funds on US exchanges that follow its price"),
                  eu=("The first product on the Frankfurt exchange that follows its price",) * 2),
        br=dict(n={30: "30 days", 90: "90 days", 365: "A year"}, vrh="Highest ({d})", dani="The price at the end of the day, the last day of every month and the days with an event:"),
        oko="about {d}", ostali="Other dates ({n})", nema_datuma="We know of no important date up to the end of {m}.",
        uskoro="Coming soon", pomak="Dates can move.", svi_datumi="All dates ({n})", svi_projekti="All projects",
        abeceda="by name", u_godini="{x} in a year",
        rast=("Over a year the number of tokens on the market grew by about {x} ({o}).",
              "Over a year the number of tokens on the market fell by about {x}.", "Over a year the number of tokens on the market has hardly changed."),
        otkud=("unlocked or released from a reserve", "new, unlocked or released from a reserve"),
        fond="On stock exchanges there are funds and similar products that follow its price: in the US {sad}, in Frankfurt {eu}.", f_od=("{n} (since {d})", "{n} (the first since {d})"),
        f_ugovori="{n} that holds only contracts on the price", f_ne="not one", f_gdje=dict(sad="US", eu="Frankfurt"), f_uz=", only contracts on the price",
        f_nema="The US exchanges and Frankfurt have no fund or similar product that follows its price (as of {d}).", f_popis="As of {d}.",
        vise="More about this", brojke="Show the numbers", stariji="Other cases ({n})", gotovo="Finished ({n})", popis="Show the list ({n})",
        broj=dict(tvrtke=("company", "companies", "companies"), fondovi=("fund", "funds", "funds"), sud=("open case", "open cases", "open cases"),
                  ulog=("investment", "investments", "investments")), sud_0=("no case", "no open case"), stanje_na="As of {d}: {s}",
        nacin=dict(otkup_unistenje="Money from fees buys the token, which is destroyed for good.",
                   unistenje="Some of the tokens are destroyed for good; those who only hold the token are not paid.",
                   otkup_drzi="Part of the earnings buys the token, but it is mostly kept, not destroyed.",
                   kupovao="Holders get no payout; in 2026 the project bought the token from time to time and keeps it.",
                   zakljucani="Only those who lock the token get part of the income.",
                   prijavljeni="Only those who sign the token up for staking get part of the income; the token stays free to move.",
                   staking="Those who take part in staking get a reward, but almost all of it is new tokens, not income. Those who only hold the token get nothing.",
                   nista="Holders get nothing of the income so far.",
                   mreza="Part of the fees is destroyed for good. Those who lock the token get a reward.",
                   mreza_sve="All fees of the network are destroyed for good. Those who lock the token get a reward."),
        kratko=dict(otkup_unistenje="buys and destroys the token", unistenje="destroys some tokens", otkup_drzi="buys and keeps the token", kupovao="bought the token at times in 2026",
                    zakljucani="shares with those who lock the token", prijavljeni="shares with those who sign the token up for staking",
                    staking="staking rewards in new tokens", nista="nothing for holders so far", mreza="destroys part of the fees",
                    mreza_sve="destroys all fees"),
        svi="Almost all tokens are already on the market.", svi_novi="Almost all tokens made so far are on the market, but new ones are still being made.",
        raste="There is no upper limit and new tokens keep being made.", raste_malo="There is no upper limit, but few new tokens are made.",
        dio="About {n}% of the tokens are on the market; the rest can still come.", zaklj="Holders have locked about half of the tokens themselves.",
        ponuda_no="We do not know how many tokens are already on the market.",
        tvrtke="Listed companies ({n}) hold about {k}{v}{p}. {ime} has the most.", tvrtka="One listed company, {ime}, holds about {k}{v}{p}.",
        udio=", equal to about {p} of the tokens on the market", vrijednost=" ({v})", nula="We know of no listed company that holds it.",
        prom=("The amount grew by {p} in 30 days.", "The amount fell by {p} in 30 days.", "The amount has hardly changed in 30 days."),
        kit="Of the {r} large accounts we follow on one large exchange, {a} are betting on a rise in the price ({v1}) and {b} on a fall ({v2}). "
            "Some bets on a fall may be protection.",
        put={1: "once", 2: "twice"}, puta="{n} times",
        hak_da="Yes, {n}: {g}.", hak_gr="A mistake by the project itself cost users money {n} ({g}).", hak_ne="We found no break-in into the project itself.",
        hak_oko="There were also cases around it.", nema="We found no case up to {m}.", nema_otv="We found no open case up to {m}.",
        povrat=dict(sve="The money was returned.", dio="Part was returned.", korisnicima="Users were compensated."),
        stanje="As of {d}: {s}.", krug_ne="investment", a_nz="amount not known",
        web="Official website", graf="Price and chart of the token", brojke_od="Numbers from {d}",
        adm="Check of the facts", adm_t="Checked {a}, next check {b}.", adm_i="Run out: {x}.", adm_0="Nothing has run out.",
        adm_n="Uncertain", adm_iz="Sources", adm_l="When the facts are due for a check", adm_f="Funds on exchanges (all projects)", red_t="The project behind the token",
        red="{ime}: what it does, what holders get and what the risk is", top="More about the project"),
}

CSS = """<style>
.pj{max-width:760px}.pj h1{margin:0 0 2px}.ms .pj h2{font-size:17px;margin:0 0 4px;letter-spacing:-.01em}.pj p{margin:0 0 6px;font-size:16px;line-height:1.5}
.pj .m{color:var(--mut);font-size:14px;line-height:1.45}.pj section{padding:16px 0 12px;border-top:1px solid var(--line)}.pj .ms-nat{margin:0 0 2px}
.pj .zak{background:var(--soft);border-radius:18px;padding:14px 18px 10px;margin:14px 0 18px}.pj .zak p{font-size:17px;line-height:1.45;margin:0 0 8px}
.pj .zak p.m{font-size:14px;margin:0}.pj a{color:var(--acc)}
.ms .pj details{border:0;background:none;padding:0;margin:0}.ms .pj summary{list-style:none;cursor:pointer;color:var(--acc);font-size:15px;font-weight:600;
 min-height:44px;display:flex;align-items:center;gap:8px;padding:0}.pj summary::-webkit-details-marker{display:none}
.ms .pj summary:after{content:"";width:7px;height:7px;border:solid var(--acc);border-width:0 2px 2px 0;transform:translateY(-2px) rotate(45deg)}
.ms .pj details[open]>summary:after{transform:translateY(2px) rotate(225deg)}.pj summary:focus-visible,.pj a:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.pj ul{margin:0;padding:0;list-style:none}.pj li{padding:9px 0;border-top:1px solid var(--line);font-size:15.5px;line-height:1.5}.pj li:first-child{border-top:0}
.pj .riz li{border:0;padding:4px 0 4px 18px;position:relative}.pj .riz li:before{content:"";position:absolute;left:3px;top:14px;width:6px;height:6px;border-radius:50%;background:var(--mut)}
.pj li b.d{display:block;font-size:14px;font-weight:600}.pj li span.m{display:block}.pj li a{white-space:nowrap}
.pj li.dv{display:flex;justify-content:space-between;gap:14px}.pj li.dv span:last-child{text-align:right;white-space:nowrap}
.pj li small{display:block}.pj .zr{padding:0}.ms .pj .zr summary{min-height:56px;color:var(--fg);font-weight:400}.ms .pj .zr h2{flex:1;margin:0}.pj .zr summary span{color:var(--mut);font-size:14px;text-align:right}
.pj .zr details[open]{padding-bottom:12px}.pj .zr summary:after{margin-right:3px}
.pj .veze .lt-src,.pj .lt-src{margin:0 0 6px!important}.pj .veze>a{display:flex;align-items:center;min-height:44px;font-weight:600;font-size:15.5px;text-decoration:none}
.pj-l{border-bottom:1px solid var(--line);margin:14px 0 10px}.pj .pj-l a{display:grid;grid-template-columns:minmax(0,1fr) auto 10px;gap:1px 12px;align-items:center;min-height:64px;box-sizing:border-box;
 padding:10px 0;border-top:1px solid var(--line);color:var(--fg);text-decoration:none}.pj-l b{font-size:16.5px;font-weight:650}.pj-l b small{color:var(--mut);font-weight:500;font-size:14px;margin-left:4px}
.pj-l span{font-size:15px;font-variant-numeric:tabular-nums}.pj-l a>small{grid-column:1/3;color:var(--mut);font-size:14px;line-height:1.4}
.pj-l i{grid-column:3;grid-row:1/3;width:8px;height:8px;border:solid var(--mut);border-width:2px 2px 0 0;transform:rotate(45deg)}.pj-l a:hover b{color:var(--acc)}
.pj .adm{font-size:14px;overflow-wrap:anywhere}.pj .adm li a,.pj .fnd a,.pj .tada a{white-space:normal}
.pj #datumi{margin-top:8px;padding:12px 0 0}.pj #datumi a>small{color:var(--fg);font-size:15px}.pj #datumi .pj-l{margin-top:2px}
.pj-h{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin-top:8px}.pj-h+.pj-l{margin-top:2px}.pj-h .m{padding-right:22px}
.pj h3{font-size:15px;font-weight:600;margin:8px 0 0}.pj .pj-l h3{color:var(--mut);font-size:14px;padding:16px 0 6px;margin:0;border-top:1px solid var(--line)}
.pj .gf{margin:12px 0 0}.pj .gf .gf-note{font-size:14px;margin:0 0 10px}.pj .gf p.m{margin:12px 0 4px}
.pj .tada li{display:flex;gap:10px}.pj .nr{flex:none;width:21px;height:21px;box-sizing:border-box;border:1.5px solid var(--mut);border-radius:50%;font-size:12px;line-height:18px;font-weight:600;text-align:center}
.pj .gf-tb{margin:0}
.ms .pj .gf-tb summary:before{content:none}.ms .pj .gf .gf-tb summary:after{content:""}
</style>"""


# ---------- numbers and days ------------------------------------------------------------------------------------------------

def _broj(v, dec, lang):
    s = f"{v:,.{dec}f}"
    s = s.rstrip("0").rstrip(".") if dec else s
    return s if lang == "en" else s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def _skala(v, lang, novac):
    """(number as text, the word after it)."""
    for f, hr, en in ((1e12, "bil.", " trillion"), (1e9, "mlrd.", " billion"), (1e6, "mil.", " million")):
        if v >= .9995 * f:
            x = v / f
            return _broj(x, 0 if x >= 99.5 else 1, lang), N + hr if lang == "hr" else en
    if v >= 9995 and novac and lang == "hr":
        return _broj(v / 1e3, 0, lang), N + "tisuća"
    if v >= 9995:
        v = round(v, -3)
    return _broj(v, 0, lang), ""


def iznos(v, lang):
    """1700000000 -> "1,7 mlrd. $" / "$1.7 billion"."""
    a, b = _skala(v, lang, True)
    return f"{a}{b}{N}$" if lang == "hr" else f"${a}{b}"


def kolicina(v, simbol, lang):
    a, b = _skala(v, lang, False)
    return f"{a}{b}{N}{simbol}"


def _post(x, lang):
    """A part of 1 as percent: one decimal under 10 %, never 0 for something."""
    p = 100 * x
    if 0 < p < .1:
        return f"0,1{N}%" if lang == "hr" else "0.1%"
    s = _broj(p, 0 if p >= 9.95 else 1, lang)
    return f"{s}{N}%" if lang == "hr" else f"{s}%"


def _znak(x, lang):
    """A change with its sign: "+8,9 %" / "−21%"."""
    return ("+" if x > 0 else "−" if x else "") + _post(abs(x), lang)


def datum(d, lang):
    """"2026-11-12" -> "12.11.2026." / "12 Nov 2026"; also "2026-11" and "2026"."""
    x = [int(a) for a in d.split("-")]
    if lang == "hr":
        return ".".join(str(a) for a in reversed(x)) + "."
    return " ".join([str(d) for d in x[2:]] + [MJ[m - 1] for m in x[1:2]] + [str(x[0])])


def _mjesec(d, lang, hr=MJ_HR):
    """"2026-12" and "2026-12-28" -> "prosinca 2026." / "December 2026"."""
    g, m = d.split("-")[:2]
    return f"{hr[int(m) - 1]} {g}." if lang == "hr" else time.strftime("%B", (2000, int(m), 1, 0, 0, 0, 0, 1, 0)) + f" {g}"


def _do(k, lang):
    """The month in which a person last looked."""
    return _mjesec(k["provjereno"], lang)


def kada(e, lang):
    """The day of an event (card, dogadaji), "about" a day nobody has set for sure; when only the month is known, the month: "siječanj 2027." / "January 2027"."""
    if len(e["datum"]) < 8:
        return _mjesec(e["datum"], lang, MJ_IME)
    return ("{d}" if e["tocno"] else TX[lang]["oko"]).format(d=datum(e["datum"], lang))


def _u(dan, lang):
    """The moment a day of the series closed: "28.12. u 1 h" for 2026-12-27."""
    return prognozastr.trenutak(dt.date.fromisoformat(dan).toordinal() - 719163, lang, True)     # 719163: 1 January 1970


def ime(k, lang):
    return k["ime"] if lang == "hr" else k.get("ime_en") or k["ime"]


def _tvrtka(s):
    """The name of a listed company without its former name and its legal form."""
    return re.sub(r"\s*\(formerly[^)]*\)|,?\s+(?:Inc|Ltd|Corp|Corporation|PLC)\.?$", "", re.sub(r"\s*\(formerly[^)]*\)", "", s).strip())


def _vrsta(k, lang):
    return P.VRSTE[k["vrsta"]][lang == "en"]


# ---------- the blocks of a page --------------------------------------------------------------------------------------------

def _p(*xs, cls=""):
    s = " ".join(x for x in xs if x)
    return f"<p{f' class={cls}' if cls else ''}>{esc(s)}</p>" if s else ""


def _zatvoreno(sazetak, html):
    return f"<details><summary>{esc(sazetak)}</summary>{html}</details>" if html else ""


def _blok(naslov, html):
    return f'<section><h2 data-sec="">{esc(naslov)}</h2>{html}</section>' if html else ""


def _redak(naslov, sitno, html):
    """A section that is one line: its name, the short answer, the rest behind a tap."""
    return (f'<section class=zr><details><summary><h2 data-sec="">{esc(naslov)}</h2><span>{esc(sitno)}</span></summary>{html}</details></section>' if html else "")


def _broj_od(n, sto, t, lang):
    """"3 tvrtke" / "3 companies"."""
    o = t["broj"][sto]
    return f"{n}{N}{mnozina(n, *o) if lang == 'hr' else o[n != 1]}"


def _tekst(k, polje, lang, dan):
    return k[polje][lang] if k.get(polje) and P.vrijedi(k[polje], dan) else ""


def _kratko(k, t, dan):
    """What holders get, in a few words for a row; nothing once the text it stands for has run out."""
    return t["kratko"][k["nacin"]] if P.vrijedi(k["vlasnicima"], dan) else ""


def _vrh(c, t, lang):
    k, m = c["k"], c["t"]
    v = m and m["mc"]
    red = " · ".join([k["simbol"], _vrsta(k, lang), t["od"].format(g=k["od"])])
    z = c["z"]
    zak = "".join(f"<p>{f'<b>{esc(a)}</b> ' if a else ''}{esc(b)}</p>" for a, b in z[lang])
    return (f"<h1>{esc(ime(k, lang))}</h1>{_p(red, cls='m')}{_p(k['sto_radi'][lang])}{_p(t['vrijedi'].format(v=iznos(v, lang))) if v else ''}"
            f"<div class=zak>{zak}{_p(t['nfa'], cls='m')}</div>")


def _mjera(x, k, t, lang):
    """One change in words: "9,1 % viša nego prije 30 dana"."""
    return t["razl"][2 if abs(x) < .02 else int(x < 0)].format(x=_post(abs(x), lang), k=t["prije"][k])


def _stoji(s, t, lang, cijena=cijena):
    """Where the price stands, as sentences. cijena: how a price is written, here and in the next two (ui/coini.py has its own)."""
    px = t["cij"].format(p=cijena(s["px"], lang), d=_u(s["dan"], lang))
    dva = [(s["p"][n], n) for n in (30, 365) if s["p"][n] is not None]
    razno = len(dva) > 1 and (dva[0][0] < 0) != (dva[1][0] < 0) and min(abs(x) for x, _n in dva) >= .02
    out = [px + (": " if dva else "") + (t["spoj"][1] if razno else t["i"]).join(_mjera(x, n, t, lang) for x, n in dva) + "."]
    blizu = s["ispod"] < .03
    vrh = t["vrh" if s["cijela"] else "otad"][blizu].format(x=_post(s["ispod"], lang))
    btc = s["jace"] is not None and t["btc"][s["jace"]]
    if s["cijela"]:
        prvo = btc
    else:
        out, prvo = out + ([btc + "."] if btc else []), t["pratimo"].format(d=datum(s["od"], lang))
    spoj = t["spoj"][s["cijela"] and (s["jace"] == 1) != blizu]
    return out + [(prvo + spoj + vrh if prvo else vrh[:1].upper() + vrh[1:]) + "."]


def _dogodilo(o, i, t, lang):
    """One event of the chart under its number."""
    dan, vrsta, e = o
    if vrsta == "fond":
        gdje, f = e
        tekst = esc(t["prvi"][gdje][len(f) > 1]) + ": " + ", ".join(f'<a href="{esc(x["izvor"])}" target=_blank rel="noopener nofollow">{esc(x["ime"])}</a>' for x in f)
    elif vrsta == "otkljucavanje":
        tekst = esc(e[lang]) + _izdavac(e)
    else:       # the whole text stands in its own block below
        tekst = esc((e.get("kratko") or e["opis"])[lang]) + _izdavac({"izvor": e["izvor"], "izdavac": e["izdavac"]})
    return f"<li><b class=nr>{i}</b><div><b class=d>{esc(datum(dan, lang))}</b>{tekst}</div></li>"


def _natpis(o, t, lang):
    """The same event in one line, for the table and the tooltip of the chart."""
    _dan, vrsta, e = o
    return t["prvi"][e[0]][len(e[1]) > 1] if vrsta == "fond" else (e.get("kratko") or e.get("opis") or e)[lang]


def _brojke(s, dog, t, lang, cijena=cijena):
    """The numbers of the sentences, then the days worth a line, the newest first: the last of every month that is over and those with an event (dog)."""
    red = [(_u(s["dan"], lang), cijena(s["px"], lang), "")]
    red += [(t["br"]["n"][n], _znak(s["p"][n], lang), "" if s["btc"][n] is None else f"Bitcoin {_znak(s['btc'][n], lang)}") for n in (30, 90, 365) if s["p"][n] is not None]
    red.append((t["br"]["vrh"].format(d=datum(s["vrh"][0], lang)), cijena(s["vrh"][1], lang), ""))
    px, sto = dict(r[:2] for r in s["godina"]), {}
    dani = list(px)
    for i, o in dog:
        sto.setdefault(dani[bisect.bisect_right(dani, o[0]) - 1], []).append(f"{i} · {_natpis(o, t, lang)}")
    kroz = "".join(f"<li class=dv><span>{esc(datum(d, lang))}{''.join(f'<small class=m>{esc(x)}</small>' for x in sto.get(d, ()))}</span><span>{esc(cijena(px[d], lang))}</span></li>"
                   for d in sorted({*sto, *list({d[:7]: d for d in dani}.values())[:-1]}, reverse=True))
    return ("<ul>" + "".join(f"<li class=dv><span>{esc(a)}</span><span>{esc(b)}{f'<span class=m>{esc(m)}</span>' if m else ''}</span></li>" for a, b, m in red) + "</ul>"
            + _p(t["br"]["dani"], cls="m") + f"<ul>{kroz}</ul>")


def _cijena(c, t, lang, cijena=cijena):
    """Where the price stands in two sentences, the chart of its year with what happened on its days, the numbers closed."""
    from ui import graf
    s = c["s"]
    if not s:
        return ""
    recenice = _stoji(s, t, lang, cijena)
    if len(s["godina"]) < KR.GRAF_OD:
        return _blok(t["h"]["cijena"], _p(recenice[0], t["malo"].format(d=datum(s["od"], lang))))
    ts = lambda d: (dt.date.fromisoformat(d).toordinal() - 719163) * P.D     # noqa: E731 - 719163: 1 January 1970
    dog = list(enumerate(P.oznake(c["k"], s["godina"][0][0], s["dan"]), 1))
    popis = f"<ul class=tada>{''.join(_dogodilo(o, i, t, lang) for i, o in dog)}</ul>"
    ispod = _p(t["brojevi"], cls="m") + (_zatvoreno(f"{t['tada']} ({len(dog)})", popis) if len(dog) > OTVORENO else f"<h3>{esc(t['tada'])}</h3>{popis}") if dog else ""
    return _blok(t["h"]["cijena"], _p(*recenice) + graf.html(f"pj-{lang}", [
        {"kind": "candles", "name": t["h"]["cijena"], "fmt": "cijena", "area": False, "data": [(ts(r[0]), r[1]) for r in s["godina"]]},
        {"kind": "events", "data": [(ts(o[0]), i, _natpis(o, t, lang)) for i, o in dog]}],
        {"frame": False, "caption": False, "points": 400, "note": t["crta"], "under": ispod, "table": (t["brojke"], _brojke(s, dog, t, lang, cijena), False)}, lang))


def _prognoza(c, t, lang):
    """How far the price may go (ui/prognozastr.py). Its credit is left out, the page has one at its foot; its styles go behind both languages (stranica)."""
    from ui.makrosit import cg_credit
    return prognozastr.blok(c["k"]["id"], c["now"], lang).replace(cg_credit(lang), "").replace(prognozastr.CSS, "")


def _dolazi(c, t, lang):
    svi, r = P.dogadaji(c["k"], c["dan"]), c["k"].get("redovito")
    red = [f"<li><b class=d>{esc(kada(e, lang))}</b>{esc(e[lang])}{_izdavac(e)}</li>" for e in svi]
    # a release that comes every month, while none of the single ones is among the dates
    stalno = f"<p>{esc(r[lang])}{_izdavac(r)}</p>" if r and P.vrijedi(r, c["dan"]) and not any(e["vrsta"] == "otkljucavanje" for e in svi) else ""
    if not red and not stalno:
        nema = t["nema_datuma"].format(m=_mjesec(P.DOGADAJI_DO, lang)).replace("..", ".")
        return _blok(t["h"]["dolazi"], _p(nema)) if c["dan"] <= P.DOGADAJI_DO else ""
    ostalo = red[OTVORENO:]
    return _blok(t["h"]["dolazi"], (f"<ul>{''.join(red[:OTVORENO])}</ul>" if red else "") + stalno
                 + _zatvoreno(t["ostali"].format(n=len(ostalo)), f"<ul>{''.join(ostalo)}</ul>" if ostalo else ""))


def _posao(c, t, lang):
    k, h = c["k"], t["h"]
    zar, iza = _p(_tekst(k, "zaraduje", lang, c["dan"])), _p(_tekst(k, "tko_stoji_iza", lang, c["dan"]))
    return _blok(h["zar"], zar + _zatvoreno(h["iza"], iza)) if zar else _blok(h["iza"], iza)


def _vlasnici(c, t, lang):
    k = c["k"]
    s, vise = t["nacin"][k["nacin"]], _tekst(k, "vlasnicima", lang, c["dan"])
    return _blok(t["h"]["vl"], _p(s if vise else t["stanje_na"].format(d=datum(k["provjereno"], lang), s=s[:1].lower() + s[1:])) + _zatvoreno(t["vise"], _p(vise)))


def ponuda(k, m, t, lang):
    """How much is on the market, as sentences; [] when we cannot say."""
    if k.get("na_trzistu"):
        return [k["na_trzistu"][lang]]
    out = []
    if k["ponuda"] == "raste":
        out = [t["raste_malo" if k.get("malo_novih") else "raste"]]
    elif m and m["ponuda"]:
        out = [t["dio"].format(n=round(100 * m["ponuda"])) if m["ponuda"] < ZK.SVI else t["svi_novi" if k.get("nastaju") else "svi"]]
    return out + ([t["zaklj"]] if k.get("zakljucano") else [])


def _novi(c, t, lang):
    r, vise = ponuda(c["k"], c["t"], t, lang), _p(_tekst(c["k"], "novi_tokeni", lang, c["dan"]))
    x = None if not c["s"] or c["k"].get("ponuda_sporna") or c["k"].get("rast_sporan") else c["s"]["tokeni"]
    if x is not None:
        novi = c["k"]["ponuda"] != "ukupno" or bool(c["k"].get("nastaju"))
        r = r + [t["rast"][2 if abs(x) < .005 else int(x < 0)].format(x=_post(abs(x), lang), o=t["otkud"][novi])]
    return _blok(t["h"]["novi"], _p(*r) + _zatvoreno(t["vise"], vise) if r else vise or _p(t["ponuda_no"]))


def _fondovi(k, t, lang):
    """Products on the US exchanges and in Frankfurt that follow the price: how many and since when, the names closed. Those that hold only contracts
    on the price are counted apart."""
    f = P.fondovi(k["id"])
    if not f:
        return ""
    dan, koliko, red = P.fondovi()["provjereno"], {}, ""
    for g, svi in f.items():
        x = [y for y in svi if not y.get("ugovori")]
        od, ug = x[0]["od"] if x else None, len(svi) - len(x)       # the unknown day is the last
        dio = [t["f_od"][len(x) > 1].format(n=len(x), d=datum(od, lang)) if od else str(len(x))] if x else []
        koliko[g] = t["i"].join(dio + ([t["f_ugovori"].format(n=ug)] if ug else [])) or t["f_ne"]
        for y in svi:
            naziv = f'<a href="{esc(y["izvor"])}" target=_blank rel="noopener nofollow">{esc(y["ime"])}</a>' if y["izvor"] else esc(y["ime"])
            red += (f"<li class=dv><span>{naziv} ({esc(y['oznaka'])}){esc(t['f_uz']) if y.get('ugovori') else ''}</span><span>{esc(t['f_gdje'][g])}"
                    + (f"<span class=m>{esc(datum(y['od'], lang))}</span>" if y["od"] else "") + "</span></li>")
    if not red:
        return _p(t["f_nema"].format(d=datum(dan, lang)))
    return _p(t["fond"].format(**koliko)) + _zatvoreno(t["popis"].format(n=red.count("<li")), f"<ul class=fnd>{red}</ul>" + _p(t["f_popis"].format(d=datum(dan, lang)), cls="m"))


def _drzi(c, t, lang):
    k, v, w = c["k"], c["v"], c["w"]
    out, f = _p(_tekst(k, "drzi", lang, c["dan"])), P.fondovi(k["id"]) or {}
    sitno = [_broj_od(n, sto, t, lang) for n, sto in ((v["n"] if v else 0, "tvrtke"), (sum(map(len, f.values())), "fondovi")) if n]
    if v and v["n"] == 0:
        out += _p(t["nula"])
    elif v and v["popis"]:
        d = dict(n=v["n"], ime=_tvrtka(v["popis"][0]["ime"]), k=kolicina(v["ukupno"], k["simbol"], lang),
                 v=t["vrijednost"].format(v=iznos(v["usd"], lang)) if v["usd"] else "",
                 p=t["udio"].format(p=_post(v["udio"], lang)) if v["udio"] else "")
        x = v["promjena30"]
        prom = "" if x is None else t["prom"][2 if abs(x) < .01 else int(x < 0)].format(p=_post(abs(x), lang))
        red = "".join(f"<li class=dv><span>{esc(_tvrtka(r['ime']))}</span><span>{esc(kolicina(r['kolicina'], k['simbol'], lang))}"
                      + (f"<span class=m>{esc(iznos(r['usd'], lang))}</span>" if r.get("usd") else "") + "</span></li>" for r in v["popis"][:5])
        out += _p(t["tvrtke" if v["n"] > 1 else "tvrtka"].format(**d), prom) + (_zatvoreno(t["brojke"], f"<ul>{red}</ul>") if v["n"] > 1 else "")
    out += _safe(_fondovi, k, t, lang) or ""
    if w:
        out += _p(t["kit"].format(r=c["racuna"], a=w["n_long"], v1=iznos(w["long"], lang), b=w["n_short"], v2=iznos(w["short"], lang)))
    return _redak(t["h"]["drzi"], " · ".join(sitno), out)


def _puta(n, t):
    return t["put"].get(n) or t["puta"].format(n=n)


def _godine(xs, t, lang):
    g = sorted({x["datum"][:4] for x in xs})
    g = [x + "." for x in g] if lang == "hr" else g
    return (", ".join(g[:-1]) + t["i"] if g[1:] else "") + g[-1] + (" godine" if lang == "hr" else "")


def hak_recenica(k, t, lang):
    svi = k["hakovi"]
    if not svi:
        return t["nema"].format(m=_do(k, lang))
    svoji, greske = ([h for h in svi if h["vrsta"] == v] for v in ("projekt", "greska"))
    out = [t["hak_da"].format(n=_puta(len(svoji), t), g=_godine(svoji, t, lang))] if svoji else [t["hak_ne"]]
    if greske:
        out.append(t["hak_gr"].format(n=_puta(len(greske), t), g=_godine(greske, t, lang).removesuffix(" godine")))
    return " ".join(out + ([t["hak_oko"]] if len(svi) > len(svoji) + len(greske) else []))


def _izdavac(x):
    """Who reported it, each once."""
    po = {}
    for i in (x, *x.get("jos_izvori", ())):
        po.setdefault(i["izdavac"], i["izvor"])
    return "".join(f' <a href="{esc(u)}" target=_blank rel="noopener nofollow">{esc(i)}</a>' for i, u in po.items())


def _hak(h, t, lang):
    d = " · ".join([datum(h["datum"], lang)] + ([iznos(h["iznos_usd"], lang)] if h["iznos_usd"] else []))
    uz = " ".join(x for x in (t["povrat"].get(h["vraceno"]), (h.get("napomena") or {}).get(lang)) if x)
    return f"<li><b class=d>{esc(d)}</b>{esc(h['opis'][lang])}{_izdavac(h)}{f'<span class=m>{esc(uz)}</span>' if uz else ''}</li>"


def _hakovi(c, t, lang):
    svi = sorted(c["k"]["hakovi"], key=lambda h: h["datum"], reverse=True)
    red = [_hak(h, t, lang) for h in sorted(svi, key=lambda h: h["vrsta"] not in ("projekt", "greska"))]       # its own first, the newest of them open
    return _blok(t["h"]["hak"], _p(hak_recenica(c["k"], t, lang)) + (f"<ul>{red[0]}</ul>" if red else "")
                 + _zatvoreno(t["stariji"].format(n=len(red) - 1), f"<ul>{''.join(red[1:])}</ul>" if red[1:] else ""))


def _slucaj(s, t, lang):
    st = s["stanje"][lang].rstrip(".")      # an open case also says from when its state is
    st = t["stanje"].format(d=datum(s["stanje_na"], lang), s=st) if s["otvoreno"] else st[:1].upper() + st[1:] + "."
    return f"<li><b class=d>{esc(datum(s['datum'], lang))}</b>{esc(s['opis'][lang])}{_izdavac(s)}<span class=m>{esc(st)}</span></li>"


def _sud(c, t, lang):
    svi = sorted(c["k"]["sud"], key=lambda s: s["datum"], reverse=True)
    otv, gotovo = ([_slucaj(s, t, lang) for s in svi if s["otvoreno"] is o] for o in (True, False))
    m = _do(c["k"], lang)
    return _redak(t["h"]["sud"], _broj_od(len(otv), "sud", t, lang) if otv else t["sud_0"][bool(gotovo)],
                  (f"<ul>{''.join(otv)}</ul>" if otv else _p(t["nema_otv" if gotovo else "nema"].format(m=m)))
                  + _zatvoreno(t["gotovo"].format(n=len(gotovo)), f"<ul>{''.join(gotovo)}</ul>" if gotovo else ""))


def _rizici(c, t, lang):
    r = P.rizici(c["k"], c["dan"])
    return _blok(t["h"]["rizici"], f"<ul class=riz>{''.join(f'<li>{esc(x[lang])}</li>' for x in r)}</ul>" if r else "")


def _ulog(c, t, lang):
    red = ""
    for u in sorted(c["k"]["ulaganja"], key=lambda u: u["datum"], reverse=True):
        a = iznos(u["iznos_usd"], lang) if u["iznos_usd"] else "" if "iznos" in (u["krug"] or {}).get("hr", "") else t["a_nz"]
        d = " · ".join([datum(u["datum"], lang)] + ([a] if a else []))
        tko = ", ".join((u.get("ulagaci_en") if lang == "en" else None) or u["ulagaci"])
        krug = (u["krug"] or {}).get(lang) or t["krug_ne"]
        red += f"<li><b class=d>{esc(d)}</b>{esc(krug[:1].upper() + krug[1:])}{f'<span class=m>{esc(tko)}</span>' if tko else ''}</li>"
    return _redak(t["h"]["ulog"], _broj_od(len(c["k"]["ulaganja"]), "ulog", t, lang), f"<ul>{red}</ul>" if red else "")


def _red(k, desno, sitno, lang):
    """One row of a list of projects: the name, something on the right, a small line."""
    return (f'<a href="{PUT}/{k["id"]}"><b>{esc(ime(k, lang))} <small>{esc(k["simbol"])}</small></b><span>{esc(desno)}</span>'
            f'<small>{esc(sitno)}</small><i aria-hidden=true></i></a>')


def _popis(naziv, red):
    return f'<nav class=pj-l aria-label="{esc(naziv)}">{red}</nav>'


def skupina(id):
    return next((s for s in SKUPINE if id in s[2]), None)


def _slicni(c, t, lang):
    s, red = skupina(c["k"]["id"]), ""
    if not s:
        return ""
    for k in sorted((k for k in P.kartoni() if k["id"] in s[2] and k["id"] != c["k"]["id"]), key=lambda k: ime(k, lang).lower()):
        mc, x = (c["svi"].get(k["id"]) or {}).get("mc"), c["god"].get(k["id"])
        sitno = " · ".join(y for y in (t["u_godini"].format(x=_znak(x, lang)) if x is not None else "", _kratko(k, t, c["dan"])) if y)
        red += _red(k, iznos(mc, lang) if mc else "", sitno, lang)
    return _blok(t["h"]["slicni"], _p(f"{s[lang == 'en']}, {t['abeceda']}.") + _popis(t["h"]["slicni"], red) + (_p(t["desno"], cls="m") if c["svi"] else ""))


def _dno(c, t, lang):
    from ui.makrosit import cg_credit
    k, s = c["k"], c["s"]
    v = [(f"/token/{k['mint']}", t["graf"], "")] if k.get("karta") else []
    v.append((k["web"], t["web"], ' target=_blank rel="noopener nofollow"'))
    out = "<section class=veze>" + "".join(f'<a href="{esc(h)}"{x}>{esc(n)} →</a>' for h, n, x in v)
    dani = [x["dan"] for x in (c["t"], c["v"]) if x] + ([s["dan"] if s["staro"] else KR._prije(s["dan"], -1)] if s else [])       # a day closes at the next midnight
    if dani:
        out += _p(t["brojke_od"].format(d=datum(min(dani), lang)) + ("" if lang == "hr" else "."), cls="m") + cg_credit(lang)
    return out + "</section>" + _admin(c, t, lang)


def _admin(c, t, lang):
    k = c["k"]
    ist = P.isteklo(k, c["dan"])
    izv = "".join(f"<li>{esc(x['tvrdnja'])}: <a href=\"{esc(x['url'])}\" target=_blank rel=\"noopener nofollow\">{esc(x['url'])}</a></li>" for x in k.get("izvori") or [])
    nes = "".join(f"<li>{esc(x if isinstance(x, str) else str(x))}</li>" for x in k.get("nesigurno") or [])
    return (f'<section class="adm adm-only"><h2 data-sec="">{esc(t["adm"])}</h2>'
            + _p(t["adm_t"].format(a=datum(k["provjereno"], lang), b=datum(k["sljedeca"], lang)), t["adm_i"].format(x=", ".join(ist)) if ist else t["adm_0"])
            + _zatvoreno(t["adm_n"], f"<ul>{nes}</ul>" if nes else "") + _zatvoreno(t["adm_iz"], f"<ul>{izv}</ul>" if izv else "") + "</section>")


BLOKOVI = (_vrh, _cijena, danstr.blok, _prognoza, _dolazi, _posao, _vlasnici, _novi, _drzi, _hakovi, _sud, _rizici, _ulog, _slicni, _dno)


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # noqa: BLE001 - one block never takes the page down
        print(f"projekti: {fn.__name__}: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _okvir(out):
    from ui import makrosit
    # the texts of the cards have plain spaces: no line may break inside "14 %" or "23. 12. 2026."
    return makrosit.app_frame({j: re.sub(r"(?<=\d) (?=[%$])|(?<=\d\.) (?=\d+\.)", N, h) for j, h in out.items()}) + CSS


def stranica(id, now=None):
    """(title, body) of one project, None when there is no such page."""
    k = P.karton(id)
    if not k:
        return None
    from ui import graf
    now, i = now or time.time(), k["id"]
    kit, svi = _safe(P.kitovi, now) or {"racuna": 0, "coini": {}}, _safe(P.trziste, now) or {}
    c = {"k": k, "now": now, "dan": P.dan_zg(now), "svi": svi, "t": svi.get(i), "v": _safe(P.tvrtke, i, now), "w": kit["coini"].get(i), "racuna": kit["racuna"],
         "s": _safe(KR.kretanje, S.niz(i, now), S.niz(S.BTC["id"], now), now), "god": _safe(KR.godina, [x for x in (skupina(i) or ("", "", ()))[2] if x != i], now) or {}}
    c["z"] = ZK.zakljucak(k, c["t"], c["v"], c["dan"])
    out = {}
    for lang in ("hr", "en"):
        t = TX[lang]
        out[lang] = (f'<div class=pj><a class=ms-nat href="{PUT}">{esc(t["natrag"])}</a>'
                     + "".join(_safe(b, c, t, lang) or "" for b in BLOKOVI) + "</div>")
    return ime(k, "hr"), _okvir(out) + (prognozastr.CSS if "class=rp-b" in out["hr"] else "") + (graf.assets(events=True) if "<figure" in out["hr"] else "")


# ---------- the list --------------------------------------------------------------------------------------------------------

def po_vrijednosti(m):
    """The cards, the most valuable first (m: P.trziste()), without values by name."""
    return sorted(P.kartoni(), key=lambda k: (-((m.get(k["id"]) or {}).get("mc") or 0), k["ime"].lower()))


def datumi(dan, m):
    """[(card, event)] of what comes next in all projects, of one day the most valuable project first."""
    return sorted(P.kalendar(dan), key=lambda x: (P._red(x[1]), -((m.get(x[0]["id"]) or {}).get("mc") or 0)))


def _kalendar(dan, m, t, lang):
    """What comes next in all projects, a row a date; behind the first USKORO the rest is closed, month by month."""
    svi, prvi, ostalo, mjesec = datumi(dan, m), "", "", ""
    for n, (k, e) in enumerate(svi):
        red = _red(k, kada(e, lang), e["kratko"][lang], lang)
        if n < USKORO:
            prvi += red
            continue
        x = _mjesec(e["datum"], lang, MJ_IME)
        ostalo += (f"<h3>{esc(x)}</h3>" if x != mjesec else "") + red
        mjesec = x
    if not svi:
        return ""
    return (f'<section id=datumi><h2 data-sec="">{esc(t["uskoro"])}</h2>{_popis(t["uskoro"], prvi)}'
            + _zatvoreno(t["svi_datumi"].format(n=len(svi)), _p(t["pomak"], cls="m") + _popis(t["svi_datumi"].format(n=len(svi)), ostalo) if ostalo else "") + "</section>")


def popis(now=None):
    """(title, body): all projects, the most valuable first (without values: by name)."""
    from ui.makrosit import cg_credit
    now = now or time.time()
    m, dan = _safe(P.trziste, now) or {}, P.dan_zg(now)
    svi = po_vrijednosti(m)
    nista = sum(k["nacin"] in P.BEZ_DIJELA for k in svi)
    out = {}
    for lang in ("hr", "en"):
        t = TX[lang]
        red = ""
        for k in svi:
            v = (m.get(k["id"]) or {}).get("mc")
            red += _red(k, iznos(v, lang) if v else "", " · ".join(x for x in (_vrsta(k, lang), _kratko(k, t, dan)) if x), lang)
        dani = [x["dan"] for x in m.values()]
        uvod = t["uvod"].format(b=nista, n=len(svi)) if nista else ""
        rokovi = [(ime(k, lang), P.isteklo(k, dan), k["sljedeca"]) for k in svi] + [(t["adm_f"], [], x) for x in [P.fondovi().get("sljedeca")] if x]
        rok = "".join(f"<li class=dv><span>{esc(a)}{esc(': ' + ', '.join(i)) if i else ''}</span><span>{esc(datum(d, lang))}</span></li>"
                      for a, i, d in sorted(rokovi, key=lambda x: (not x[1], x[2])))
        out[lang] = (f"<div class=pj><h1>{esc(t['naslov'])}</h1>{_p(uvod)}{_safe(_kalendar, dan, m, t, lang) or ''}"
                     + f'<div class=pj-h><h2 data-sec="">{esc(t["svi_projekti"])}</h2><span class=m>{esc(t["iznos"]) if m else ""}</span></div>' + _popis(t["naslov"], red)
                     + (_p(t["brojke_od"].format(d=datum(min(dani), lang)) + ("" if lang == "hr" else "."), t["nfa"], cls="m") + cg_credit(lang) if dani else _p(t["nfa"], cls="m"))
                     + f"<div class=\"adm adm-only\">{_zatvoreno(t['adm_l'], f'<ul>{rok}</ul>')}</div></div>")
    return TX["hr"]["naslov"], _okvir(out)


def page(path, qs=None, now=None):
    """What run_ui.route answers for /projekti and everything under it; None = no such page."""
    return popis(now) if path == PUT else stranica(path[len(PUT) + 1:], now)


# ---------- the ways in -----------------------------------------------------------------------------------------------------

RED_CSS = """<style>.pj-t{display:block;padding:11px 0;margin:10px 0 0;border:solid var(--line);border-width:1px 0;text-decoration:none;color:var(--fg);font-size:15.5px;line-height:1.45}
.pj-t b{display:block;font-size:14px;color:var(--mut);font-weight:600}.pj-t i{font-style:normal;color:var(--acc)}.pj-t .e{display:none}html[lang=en] .pj-t .e{display:block}html[lang=en] .pj-t .h{display:none}</style>"""


def redak(mint):
    """The line under the name of a token that belongs to a project. Never raises."""
    k = _safe(lambda: P.karton(mint=mint)) if mint else None
    if not k:
        return ""
    return (f'{RED_CSS}<a class=pj-t href="{PUT}/{k["id"]}" translate=no>' + "".join(
        f"<span class={c} lang={j}><b>{esc(TX[j]['red_t'])}</b>{esc(TX[j]['red'].format(ime=ime(k, j)))} <i>→</i></span>" for c, j in (("h", "hr"), ("e", "en"))) + "</a>")


def top30_veze():
    return {k["cg"]: {j: (f"{PUT}/{k['id']}", TX[j]["top"]) for j in ("hr", "en")} for k in P.kartoni()}


def trazi(q, najvise=5):
    """[{"href", "ime", "simbol", "vrsta"}]: the whole symbol first, then a whole name, a beginning, a part of 3 letters or more."""
    from ui.search import fold
    f = fold(q).strip().lstrip("$").strip()
    if len(f) < 2:
        return []
    out = []
    for k in P.kartoni():
        imena = [fold(x) for x in (k["simbol"], k["ime"], *k["traziti"])]
        r = (0 if f == imena[0] else 1 if f in imena else 2 if any(x.startswith(f) for x in imena) else
             3 if len(f) > 2 and any(f in x for x in imena) else None)
        if r is not None:
            out.append((r, k["simbol"], {"href": f"{PUT}/{k['id']}", "ime": k["ime"], "simbol": k["simbol"], "vrsta": _vrsta(k, "hr")}))
    return [x for _r, _s, x in sorted(out, key=lambda x: x[:2])][:najvise]
