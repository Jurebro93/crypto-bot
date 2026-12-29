"""The two charts of liquidations (28.12.2026., vlasnik: „Ne treba mi čak slika, bitno mi je napraviti neki custom graf”, „da, stavi oba
grafa u aplikaciju i na javnu stranicu”): on /macro-situation and in the app under Tržište > Makro.

    html(lang, v)        both charts of one language; v = podaci_za(M)
    red(lang, v)         the one sentence of the row in the app; kaze(v): is there anything to say

1  How many bets with borrowed money failed: a bar a day, 30 days. 2  Where the next ones could: Bitcoin's price and the prices that accounts named.
The numbers are the accounts' claims, each with its author and a link to the post; what we measured ourselves is only whether the price came to the levels
(likvidacije/tvrdnje.py). A sentence first, the numbers closed under it. Nothing is fetched here.

The words may never say more than the posts under them: every first sentence begins with whose words it is, the newest figure is told with its own hours ("in
the 24 hours to today at 13:01", never "today so far"), a statement in the list holds only what its author wrote, and whatever is larger or left out is
explained in the text of the day. The amounts are those of the whole market; a price that holds for one exchange only says so, without its name. In the app the
largest bets of one exchange stand under these charts (ui/makro_hrpe.py): the headings of both say which of the two it is.

The pictures are SVG from the server. Their widths are percentages and their heights pixels, so one picture fits a phone and a computer without scaling its
letters. Under the first one stands one day in words; a tap on the chart, the two buttons or the arrow keys on them change the day, the mouse only shows one
while it is over the chart. Without JavaScript all days are listed. Colour never stands alone: the sides have their place (a rise at the bottom of a bar and
under the price, a fall above) and are written out. The two colours are the page's own (ui/makrosit: longs, shorts), so a side looks the same everywhere.
"""
import datetime as dt
import re

from likvidacije import slozi as S
from makrosit.tumac import num, price
from ui import zakljucci as Z
from ui.html import esc

UTC = dt.timezone.utc
VRH, PLOHA, DNO = 26, 164, 22        # the first chart, px: room for a label, the plot, the dates
NAJUZI, SLOVO, RAZMAK = 250, 7.2, 6  # px: the narrowest the first chart gets (a phone of 360), a letter of its labels at most, the room between two of them
RED, RED2 = 25, 15                   # the ladder, px: one line of text, and a second one under it
NAJNIZA, NAJVISA, OS = 190, 380, 18  # the least and the most from the lowest to the highest mark, and where the scale stands
OBJAVA_DAN, OBJAVA_RAZINA = 5, 6     # posts listed for one day (what the figure is made of, then the largest) and at one level (the newest)

MJ = {"hr": ("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja", "srpnja", "kolovoza", "rujna", "listopada", "studenoga", "prosinca"),
      "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")}

TX = {
    "hr": dict(
        h2="Likvidacije: propale oklade",
        sto_je="Kad cijena krene protiv oklade s posuđenim novcem, burza je prisilno zatvori: oklada je propala. To se zove likvidacija.",
        otkud="Ovaj i sljedeći graf napravljeni su iz javnih objava kripto računa na X-u.",
        uz_nase="Objave broje zadnja 24 sata, a ne dan od ponoći: najveći im dan može biti drugi nego gore.",
        h_a="Koliko je oklada propalo na cijelom tržištu", h_b="Gdje bi mogle propasti iduće",
        rast="oklade na rast", pad="oklade na pad", leg={"rast": "oklade na rast", "pad": "oklade na pad", "nije": "strana nije navedena"},
        l_jedan="Svjetliji stupac: piše samo jedan račun.", l_barem="moglo je i više.",
        naj="Po objavama na X-u najviše ih je propalo {d}: {v}{s}.", naj_z="Po objavama na X-u najviše ih je propalo u {w} do {k}, {v}{s}.", s_rast=", uglavnom oklada na rast",
        s_pad=", uglavnom oklada na pad", s_oba=", podjednako na rast i na pad", oko="oko {v}", bar="barem {v}", danas="danas", jucer="jučer",
        naj_jedan=" (to piše samo jedan račun)", zad="U {w} do {k} propalo je {v}{kako}.", zad_x="Po objavama na X-u u {w} do {k} propale su oklade vrijedne {v}{kako}.", vise="više nego običnog dana", manje="manje nego običnog dana",
        kao="otprilike kao i inače", obican="Običan dan je oko {v}.", nista="U zadnjih 30 dana nema objava o tome koliko je oklada propalo.",
        jedinica={1e9: "Zadnjih 30 dana, milijarde dolara", 1e6: "Zadnjih 30 dana, milijuni dolara"}, dodir="dodirni dan",
        prije="Dan ranije", poslije="Dan kasnije",
        nema="nema objave", nema_t="Nijedan račun nije objavio iznos za taj dan. To ne znači da ništa nije propalo.",
        nepoznat="nema podatka", nepoznat_t="Objave za taj dan još nismo pročitali. To ne znači da ništa nije propalo.",
        danas_n="još nema podatka", danas_t="Računi pišu o zadnja 24 sata, pa broj za danas obično stigne sutra ujutro.",
        nesigurno="nema potvrđenog iznosa",
        d_rast="{v} na rast", d_pad="{v} na pad", d_nije="za {v} strana nije navedena", d_nista="Koliko je bilo na rast, a koliko na pad, nije napisano.",
        d_samo={"rast": "Broje se samo oklade na rast, za oklade na pad nema broja.", "pad": "Broje se samo oklade na pad, za oklade na rast nema broja."},
        d_druga={"rast": "Broje se samo oklade na rast. Za oklade na pad @{r} piše {v} za {w}.", "pad": "Broje se samo oklade na pad. Za oklade na rast @{r} piše {v} za {w}."},
        d_do="To je za {w}.", d_barem="To je za {w}, pa je cijeli dan mogao imati i više.", d_vise="Slično piše više računa.", d_jedan="To piše samo jedan račun.",
        d_jedan_dio="Ukupan iznos navodi samo jedan račun, ostali samo dio.", d_jedan_drugi="Toliko navodi samo jedan račun.",
        d_isti="Računi {x} objavljuju iste tekstove, pa ih brojimo kao jedan.",
        d_srednji="Računi se ne slažu ({x}), pa je uzet srednji broj.", d_manji="Računi se ne slažu ({x}), pa je uzet manji broj.", d_dva="Računi se ne slažu ({x}), pa je uzet broj koji potvrđuje više njih.",
        d_susjed="Neki pišu i više: njihova 24 sata hvataju više susjednog dana.",
        d_proturjeci="@{r} piše i {x}. To se s ostalima ne slaže, pa se ne uzima.",
        d_neobicno="@{r} piše {x}. Nitko drugi ne piše ni trećinu toga, pa se ne uzima.",
        d_traje="Dan još traje, pa se broj može promijeniti.", ne_uz=" (ne uzimamo)", objave="Objave ({n})", od="{a} od {b}", brojke="Prikaži brojke",
        o_uk="{v} za {w}", o_dio="{v} za {w}, od toga {a}", o_sve="{v} za {w}, od toga {a} i {b}", o_oba="{a} i {b} za {w}, zajedno {v}",
        o_rast="{v} oklada na rast za {w}", o_pad="{v} oklada na pad za {w}",
        th_a=("Dan", "Propalo", "Na rast", "Na pad", "Koliko je sigurno"), t_vise="više računa", t_jedan="jedan račun", t_ne="ne slažu se", t_barem="barem",
        sitno_a="Računi pišu o zadnja 24 sata. Stupac je iznos čija 24 sata najviše pokrivaju taj dan, pa njegova objava može biti i od idućeg jutra. "
                "Stupci se ne zbrajaju jer se sati preklapaju. Bez stupca: nitko nije objavio iznos ili taj dan još nismo pročitali. To nije nula.",
        tvrdnje="To su tvrdnje tih računa, ne naše mjerenje. Nije savjet.",
        lj_tko="Računi na X-u pišu", lj_tko1="@{r} piše",
        lj_oba="{t} da bi na {a} propalo mnogo oklada na rast, a na {b} mnogo oklada na pad.",
        lj_rast="{t} da bi na {a} propalo mnogo oklada na rast.", lj_pad="{t} da bi na {b} propalo mnogo oklada na pad.",
        lj_najv="Najviše računa spominje {c}.", lj_malo="Zadnjih 7 dana računi nisu naveli dovoljno cijena koje još nisu dosegnute.",
        lj_jedna="Zasad se spominje samo {c}: ondje bi propale oklade na {s}.", lj_blizu="Blizu sadašnje cijene spominje se samo {c}: ondje bi propale oklade na {s}.",
        na={"rast": "rast", "pad": "pad"}, samo_b="samo jedna burza", lj_cijena="Cijena trenutačno nije dostupna, pa ljestvice nema.",
        gore="Ako raste, propadaju oklade na pad", dolje="Ako pada, propadaju oklade na rast",
        sada="{c} {p}", cij_kad="Cijena {c}a je od {k}.", coin={"BTC": "Bitcoin", "ETH": "Ethereum"},
        racuna=("račun", "računa", "računa"), pise=("piše {n} račun", "pišu {n} računa", "piše {n} računa"), burza="samo o jednoj burzi",
        dos="Već dosegnuto: {x}", dos_1="{p} ({s}, {d})", dalje="Daleko od cijene: {x}.",
        th_b=("Cijena", "Udaljenost", "Propale bi", "Računa"), o_raz="oklade na {s} propale bi na {p}", krug="Veći krug: više računa.",
        sitno_b="{n} {j} {q} u zadnjih 7 dana; novija objava istog računa zamjenjuje stariju. {c} otad nije došao do tih cijena (gledamo kraj svakog sata).",
        naveo=("koje je naveo {m} račun", "koje su navela {m} računa", "koje je navelo {m} računa"),
        cijena=("cijena", "cijene", "cijena"),
        pr_malo="Dolazi li cijena stvarno do tih razina? Još premalo podataka: zasad {n} {s} u {t} {j}.",
        pr_nula="Dolazi li cijena stvarno do tih razina? Još premalo podataka.",
        pr_nema="Do tih razina cijena ne dolazi češće nego do drugih jednako udaljenih cijena.",
        pr_vise="Do tih razina cijena je u 7 dana došla češće nego do drugih jednako udaljenih: {a} od 100 prema {b} od 100.",
        pr_manje="Do tih razina cijena je u 7 dana došla rjeđe nego do drugih jednako udaljenih: {a} od 100 prema {b} od 100.",
        slucaj=("slučaj", "slučaja", "slučajeva"), tjedan=("tjednu", "tjedna", "tjedana"),
        pr_t=("Provjerenih slučajeva", "Cijena je došla do razine u 7 dana", "Do druge jednako udaljene cijene, u jednako nemirnim danima, došla bi",
              "{n} (tjedana: {t})", "{x} od 100"),
        pr_kako="Slučaj je jedan račun, jedan dan i jedna strana. Brojimo od minute objave.", pr_tko="Tko najčešće pogodi",
        zadnje="Zadnje objave su od {d}.", sat=("sat", "sata", "sati"), minuta="{n} minuta", opis_a="Stupci po danima od {a} do {b}. Iste brojke su u tablici ispod.",
        opis_b="{c}: ljestvica cijena. Iste brojke su u tablici ispod.", i="i"),
    "en": dict(
        h2="Liquidations: failed bets",
        sto_je="When the price moves against a bet with borrowed money, the exchange closes it by force: the bet has failed. That is called a liquidation.",
        otkud="This chart and the next one are made from public posts of crypto accounts on X.",
        uz_nase="Posts count the last 24 hours, not a day from midnight: their largest day can differ from the one above.",
        h_a="How many bets failed across the whole market", h_b="Where the next ones could fail",
        rast="bets on a rise", pad="bets on a fall", leg={"rast": "bets on a rise", "pad": "bets on a fall", "nije": "side not stated"},
        l_jedan="A lighter bar: only one account says so.", l_barem="it could have been more.",
        naj="According to posts on X, the biggest day was {d}: {v}{s}.", naj_z="According to posts on X, the biggest were {w} to {k}: {v}{s}.", s_rast=", mostly bets on a rise",
        s_pad=", mostly bets on a fall", s_oba=", about as many on a rise as on a fall", oko="about {v}", bar="at least {v}", danas="today", jucer="yesterday",
        naj_jedan=" (only one account says so)", zad="In {w} to {k}, bets worth {v} failed{kako}.", zad_x="According to posts on X, bets worth {v} failed in {w} to {k}{kako}.", vise="more than on a usual day", manje="less than on a usual day",
        kao="about as much as on a usual day", obican="A usual day has about {v}.", nista="In the last 30 days there are no posts on how many bets failed.",
        jedinica={1e9: "Last 30 days, billions of dollars", 1e6: "Last 30 days, millions of dollars"}, dodir="tap a day",
        prije="One day earlier", poslije="One day later",
        nema="no post", nema_t="No account published an amount for that day. That does not mean nothing failed.",
        nepoznat="no data", nepoznat_t="We have not read the posts for that day yet. That does not mean nothing failed.",
        danas_n="no data yet", danas_t="The accounts write about the last 24 hours, so the number for today usually comes tomorrow morning.",
        nesigurno="no confirmed amount",
        d_rast="{v} on a rise", d_pad="{v} on a fall", d_nije="for {v} the side is not stated", d_nista="How much was on a rise and how much on a fall is not said.",
        d_samo={"rast": "Only bets on a rise are counted, there is no number for bets on a fall.",
                "pad": "Only bets on a fall are counted, there is no number for bets on a rise."},
        d_druga={"rast": "Only bets on a rise are counted. For bets on a fall @{r} writes {v} in {w}.", "pad": "Only bets on a fall are counted. For bets on a rise @{r} writes {v} in {w}."},
        d_do="This is for {w}.", d_barem="This is for {w}, so the whole day could have had more.", d_vise="Several accounts say about the same.",
        d_jedan="Only one account says so.", d_jedan_dio="Only one account gives the total, the others only a part of it.", d_jedan_drugi="Only one account gives this number.",
        d_isti="The accounts {x} publish the same texts, so we count them as one.",
        d_srednji="The accounts disagree ({x}), so the middle number is taken.", d_manji="The accounts disagree ({x}), so the smaller number is taken.", d_dva="The accounts disagree ({x}), so the number that more than one of them confirms is taken.",
        d_susjed="Some write more: their 24 hours take in more of the neighbouring day.",
        d_proturjeci="@{r} also writes {x}. It does not fit the others, so we do not take it.",
        d_neobicno="@{r} writes {x}. Nobody else writes even a third of that, so we do not take it.",
        d_traje="The day is not over, so the number can still change.", ne_uz=" (we do not take it)", objave="Posts ({n})", od="{a} of {b}", brojke="Show the numbers",
        o_uk="{v} in {w}", o_dio="{v} in {w}, of it {a}", o_sve="{v} in {w}, of it {a} and {b}", o_oba="{a} and {b} in {w}, together {v}",
        o_rast="{v} of bets on a rise in {w}", o_pad="{v} of bets on a fall in {w}",
        th_a=("Day", "Failed", "On a rise", "On a fall", "How sure"), t_vise="several accounts", t_jedan="one account", t_ne="they disagree", t_barem="at least",
        sitno_a="The accounts write about the last 24 hours. A bar is the amount whose 24 hours cover that day most, so its post can be from the next morning. The "
                "bars are not added up because the hours overlap. No bar: nobody published an amount, or we have not read that day yet. It is not a zero. Days are "
                "counted in Zagreb time.",
        tvrdnje="These are the accounts' claims, not our measurement. Not financial advice.",
        lj_tko="Accounts on X write", lj_tko1="@{r} writes",
        lj_oba="{t} that many bets on a rise would fail at {a}, and many bets on a fall at {b}.",
        lj_rast="{t} that many bets on a rise would fail at {a}.", lj_pad="{t} that many bets on a fall would fail at {b}.",
        lj_najv="More accounts name {c} than any other price.", lj_malo="In the last 7 days the accounts did not name enough prices that are still ahead.",
        lj_jedna="So far only {c} is named: bets on a {s} would fail there.", lj_blizu="Near the present price only {c} is named: bets on a {s} would fail there.",
        na={"rast": "rise", "pad": "fall"}, samo_b="one exchange only", lj_cijena="The price is not available right now, so there is no ladder.",
        gore="If the price rises, bets on a fall fail", dolje="If the price falls, bets on a rise fail",
        sada="{c} {p}", cij_kad="The price of {c} is from {k}.", coin={"BTC": "Bitcoin", "ETH": "Ethereum"},
        racuna=("account", "accounts", "accounts"), pise=("{n} account says", "{n} accounts say", "{n} accounts say"), burza="only about one exchange",
        dos="Already reached: {x}", dos_1="{p} ({s}, {d})", dalje="Far from the price: {x}.",
        th_b=("Price", "Distance", "Would fail", "Accounts"), o_raz="bets on a {s} would fail at {p}", krug="A bigger circle: more accounts.",
        sitno_b="{n} {j} named by {q} in the last 7 days; a newer post of an account replaces its older one. {c} has not reached them since (we look at the end of every hour).",
        naveo=("{m} account", "{m} accounts", "{m} accounts"),
        cijena=("price", "prices", "prices"),
        pr_malo="Does the price really come to these levels? Not enough data yet: {n} {s} in {t} {j} so far.",
        pr_nula="Does the price really come to these levels? Not enough data yet.",
        pr_nema="The price does not come to these levels more often than to other prices at the same distance.",
        pr_vise="Within 7 days the price came to these levels more often than to others at the same distance: {a} of 100 against {b} of 100.",
        pr_manje="Within 7 days the price came to these levels less often than to others at the same distance: {a} of 100 against {b} of 100.",
        slucaj=("case", "cases", "cases"), tjedan=("week", "weeks", "weeks"),
        pr_t=("Cases checked", "The price came to the level within 7 days", "To another price at the same distance, on equally restless days, it would have",
              "{n} (weeks: {t})", "{x} of 100"),
        pr_kako="A case is one account, one day and one side. We count from the minute of the post.", pr_tko="Who is right most often",
        zadnje="The last posts are from {d}.", sat=("hour", "hours", "hours"), minuta="{n} minutes", opis_a="Bars by day from {a} to {b}. The same numbers are in the table below.",
        opis_b="{c}: a ladder of prices. The same numbers are in the table below.", i="and"),
}


# ---------- words -------------------------------------------------------------------------------------------------------

def _mn(lang, n, oblici):
    return Z.mnozina(n, *oblici) if lang == "hr" else oblici[0 if n == 1 else 1]


def _dec(x, lang):
    """One decimal, none when it is a whole number."""
    return num(x, lang, 0 if abs(x - round(x)) < .05 else 1)


def iznos(x, lang):
    """"4,4 mlrd. $", "319 mil. $"; the space does not break."""
    v, u = (_dec(x / 1e9, lang), "mlrd.") if x >= 999.5e6 else (num(x / 1e6, lang, 0) if x >= 10e6 else _dec(x / 1e6, lang), "mil.")
    return f"{v}\u00a0{u}\u00a0$" if lang == "hr" else f"${v}{'B' if u == 'mlrd.' else 'M'}"


def rijecima(x, lang):
    """"4,4 milijarde dolara", "319 milijuna dolara"."""
    if x >= 999.5e6:
        s = _dec(x / 1e9, lang)
        u = "milijarde" if "," in s else Z.mnozina(round(x / 1e9), "milijarda", "milijarde", "milijardi")
    else:
        s = num(x / 1e6, lang, 0)
        u = Z.mnozina(round(x / 1e6), "milijun", "milijuna", "milijuna")
    return f"{s}\u00a0{u} dolara" if lang == "hr" else f"${s}\u00a0{'billion' if x >= 999.5e6 else 'million'}"


def datum(dan, lang, kratko=False):
    """dan: "2026-12-05" -> "5. prosinca" / "December 5"; kratko: "5. 12." / "Dec 5"."""
    d = dt.date.fromisoformat(dan)
    if lang == "hr":
        return f"{d.day}.\u00a0{d.month}." if kratko else f"{d.day}.\u00a0{MJ['hr'][d.month - 1]}"
    return f"{MJ['en'][d.month - 1][:3] if kratko else MJ['en'][d.month - 1]}\u00a0{d.day}"


def _sati(lang, h):
    if h < 1:
        return TX[lang]["minuta"].format(n=round(h * 60))
    n = round(h)
    return f"{n}\u00a0{_mn(lang, n, TX[lang]['sat'])}"


def _razdoblje(lang, h):
    """"24 sata", "30 minuta" / "the 24 hours", "the hour"."""
    w = _sati(lang, h)
    return w if lang == "hr" else "the hour" if round(h) == 1 and h >= 1 else f"the {w}"


def _kad(ts, lang, now=None, dan=None):
    """"danas u 13:01", "jučer u 23 h", "26. prosinca u 14:10" / "today, 12:01 UTC": Zagreb's time for a Croatian reader, UTC for the English one. Without
    now the short date, "23. 12. u 2:33"; only the time when it is of the day that the text speaks of (dan)."""
    z = S.ZG if lang == "hr" else UTC
    t = dt.datetime.fromtimestamp(ts, z)
    sat = f"{t:%H:%M}\u00a0UTC" if lang == "en" else f"{t.hour}:{t.minute:02d}" if t.minute else f"{t.hour}\u00a0h"
    if dan == t.date().isoformat():
        return sat
    prije = None if now is None else (dt.datetime.fromtimestamp(now, z).date() - t.date()).days
    d = TX[lang]["jucer" if prije else "danas"] if prije in (0, 1) else datum(t.date().isoformat(), lang, now is None)
    return f"{d}, {sat}" if lang == "en" else f"{d} u\u00a0{sat}"


def _uz_kad(lang, x):
    """The hours a statement speaks of: "24 sata do 23. 12. u 2:33" / "the 24 hours to Dec 23, 01:33 UTC"; "24 sata do 16:42" when they end on its own day."""
    return f"{_razdoblje(lang, x['prozor'])} {'do' if lang == 'hr' else 'to'} {_kad(x['ts'], lang, dan=x['dan'])}"


def _koliko(lang, d):
    return TX[lang]["bar" if d["barem"] or d["samo"] else "oko"]


def recenica_dani(lang, v, najveci=True):
    """What stands out: the largest day with its date and side, then the newest figure with its own hours, against a usual day. najveci=False: the newest figure alone, where our
    own count (silom/) stands beside it: a post speaks of the 24 hours before it, so its largest day can be another one than ours."""
    t, p, now = TX[lang], v["pregled"], v["now"]
    if not p["naj"]:
        return t["nista"]
    naj, z = p["naj"], p["zadnji"]
    u = naj["usd"]
    strana = t["s_rast"] if naj["rast"] >= .6 * u else t["s_pad"] if naj["pad"] >= .6 * u else t["s_oba"] if min(naj["rast"], naj["pad"]) >= .4 * u else ""
    sto = {"v": _koliko(lang, naj).format(v=rijecima(u, lang)), "s": strana + (t["naj_jedan"] if naj["jedan"] else "")}
    kada = {"w": _razdoblje(lang, z["prozor"]), "k": _kad(z["izvor"]["ts"], lang, now)}
    if z is naj and najveci:
        return " ".join([t["naj_z"].format(**sto, **kada)] + ([t["obican"].format(v=rijecima(p["obican"], lang))] if p["obican"] else []))
    prva = t["naj"].format(d=t["jucer"] if naj["dan"] == S.dan(now - S.D) else datum(naj["dan"], lang), **sto)
    if v["staro"] and najveci:      # the line under it says from when the last posts are
        return prva
    kako, omjer = "", z["usd"] / p["obican"] if p["obican"] else None
    if omjer and omjer >= 1.5:
        kako = t["vise"]
    elif omjer and not (z["barem"] or z["samo"]):      # "at least" is never "less"
        kako = t["manje"] if omjer <= 1 / 1.5 else t["kao"]
    zad = t["zad" if najveci else "zad_x"].format(v=_koliko(lang, z).format(v=rijecima(z["usd"], lang)), kako=f", {kako}" if kako else "", **kada)
    return f"{prva} {zad}" if najveci else zad


def _najblize(lj):
    """(the nearest mark under the price, the nearest above it)."""
    return (next((z for z in lj["znakovi"] if z["strana"] == "rast"), None), next((z for z in reversed(lj["znakovi"]) if z["strana"] == "pad"), None))


def _cijena(z, lang):
    """The price of a mark: one number, or its band."""
    return price(z["od"], lang).replace(" ", "\u00a0") if z["do"] <= z["od"] * 1.0005 else (
        f"{num(z['od'], lang)}\u2013{num(z['do'], lang)}\u00a0$" if lang == "hr" else f"${num(z['od'], lang)}\u2013{num(z['do'], lang)}")


def _cijena_u(z, lang):
    """The price of a mark inside a sentence: one that holds for a single exchange says so."""
    return _cijena(z, lang) + (f" ({TX[lang]['samo_b']})" if z["burza"] else "")


def recenica_razine(lang, lj):
    """The nearest price under the present one and the nearest above it. When both come from one account it is named: it is one claim, not the word of many."""
    t, zz = TX[lang], lj["znakovi"]
    if lj["stara"]:
        return t["lj_cijena"]
    if not zz:
        return t["lj_malo"]
    if len(zz) == 1:
        return t["lj_blizu" if lj["daleko"] else "lj_jedna"].format(c=_cijena_u(zz[0], lang), s=t["na"][zz[0]["strana"]])
    a, b = _najblize(lj)
    rr = [r for z in (a, b) if z for r in z["objave"]]
    tko = t["lj_tko1"].format(r=max(rr, key=lambda r: r["ts"])["racun"]) if len({S.glas(r) for r in rr}) == 1 else t["lj_tko"]
    s = t["lj_oba" if a and b else "lj_rast" if a else "lj_pad"].format(t=tko, a=a and _cijena_u(a, lang), b=b and _cijena_u(b, lang))
    m = max(zz, key=lambda z: z["racuna"])
    if m["racuna"] > 1 and sum(z["racuna"] == m["racuna"] for z in zz) == 1:
        s += " " + t["lj_najv"].format(c=_cijena(m, lang))
    return s


def _zadnje(lang, v):
    """"Zadnje objave su od 28. prosinca." when nobody has read or written since; else ""."""
    return TX[lang]["zadnje"].format(d=datum(S.dan(v["zadnja"]), lang)) if v["staro"] else ""


def _ima_razina(v):
    """Are there two prices that are still ahead, and a present price beside them."""
    lj = v["ljestvice"]["BTC"]
    return len(lj["znakovi"]) > 1 and not lj["stara"]


def kaze(v):
    """Have the charts anything to say: an amount of the last thirty days, or prices that are still ahead."""
    return bool(v) and bool(v["pregled"]["naj"] or _ima_razina(v))


def red(lang, v, najveci=True):
    """The one sentence of the row in the app: where the next bets could fail, else how many failed (najveci: recenica_dani); from when it is, when it is old."""
    if not v:
        return ""
    return " ".join(x for x in (recenica_razine(lang, v["ljestvice"]["BTC"]) if _ima_razina(v) else recenica_dani(lang, v, najveci), _zadnje(lang, v)) if x)


# ---------- posts -------------------------------------------------------------------------------------------------------

def _objava(lang, r, tekst):
    """One post in our words: the whole line is the link to it."""
    if not re.fullmatch(r"\w{1,15}", r["racun"]) or not re.fullmatch(r"\d{5,25}", str(r["id"])):
        return ""
    return (f'<li><a href="https://x.com/{r["racun"]}/status/{r["id"]}" rel="nofollow noopener" target=_blank><b>@{r["racun"]}</b> {esc(tekst)}</a></li>')


def _sto(lang, x):
    """What one statement says, in our words and only as far as its author goes: a side that we worked out ourselves is not put into his mouth."""
    t, w, r = TX[lang], _uz_kad(lang, x), x["receno"]
    a, b = (t[f"d_{k}"].format(v=iznos(x[k], lang)) if k in r else "" for k in ("rast", "pad"))
    if "ukupno" in r:
        return t["o_sve" if a and b else "o_dio" if a or b else "o_uk"].format(v=iznos(x["uk"], lang), w=w, a=a or b, b=b)
    if a and b:
        return t["o_oba"].format(v=iznos(x["uk"], lang), w=w, a=a, b=b)
    return t["o_rast" if a else "o_pad"].format(v=iznos(x["v"], lang), w=w)


def _zatvoreno(naslov, sadrzaj, cls="lq-b"):
    return f"<details class={cls}><summary>{esc(naslov)}</summary>{sadrzaj}</details>" if sadrzaj else ""


# ---------- chart 1 -----------------------------------------------------------------------------------------------------

def _koraci(vrh):
    """The step of the grid: a round number, one to three lines."""
    for k in (1e6, 1e7, 1e8, 1e9, 1e10, 1e11):
        for m in (1, 2, 2.5, 5):
            if vrh / (m * k) <= 3.6:
                return m * k
    return vrh


def _stupac(i, n, d, vrh):
    """The bar of one day: a rise at the bottom, a fall on it, the unnamed rest on top; 2 px between them."""
    sir, h = 100 / n, d["usd"] / vrh * PLOHA
    x, w = i * sir + .11 * sir, .78 * sir
    dijelovi = [(k, d[k]) for k in ("rast", "pad", "nije") if d[k] > 0]
    raspon = h - 2 * (len(dijelovi) - 1)
    if raspon < 3 * len(dijelovi):                       # too low to be cut: the colour of its largest part
        dijelovi, raspon = [max(dijelovi, key=lambda p: p[1])], max(h, 2)
    zbroj, y, out = sum(p[1] for p in dijelovi), VRH + PLOHA, []
    visine = [max(2.0, raspon * p[1] / zbroj) for p in dijelovi]
    visine[visine.index(max(visine))] -= sum(visine) - raspon
    for j, ((k, _u), vis) in enumerate(zip(dijelovi, visine)):
        y -= vis
        if j == len(dijelovi) - 1:                       # the free end is round: the box cuts off the lower corners
            out.append(f'<svg x="{x:.2f}%" y="{y:.1f}" width="{w:.2f}%" height="{vis:.1f}"><rect class={k} width="100%" height="{vis + 8:.1f}" rx=3 /></svg>')
        else:
            out.append(f'<rect class={k} x="{x:.2f}%" y="{y:.1f}" width="{w:.2f}%" height="{vis:.1f}"/>')
        y -= 2
    vrh_y = VRH + PLOHA - max(h, 2)
    if d["barem"] or d["samo"]:
        out.append(f'<svg class=lq-v x="{(i + .5) * sir:.2f}%" y="{vrh_y - 7:.1f}" width=1 height=1><path d="M-4 4L0 0L4 4z"/></svg>')
    return f"<g{' class=j' if d['jedan'] else ''}>{''.join(out)}</g>", vrh_y - (9 if d["barem"] or d["samo"] else 0)


def _visina(d, vrh):
    """How high a bar stands, with the small mark over it (px)."""
    return max(d["usd"] / vrh * PLOHA, 2) + (9 if d["barem"] or d["samo"] else 0) if d["usd"] else 0


def _natpisi(lang, dd, obican):
    """[(day, anchor, x in %)] of the amounts that stand on the bars: the largest day, then clear peaks. Measured on the narrowest phone: a label may touch
    neither another label nor a bar higher than its own."""
    n, vrh, out, zauzeto = len(dd), max((d["usd"] or 0 for d in dd), default=0), [], []
    for i in sorted((i for i, d in enumerate(dd) if d["usd"]), key=lambda i: -dd[i]["usd"]):
        w, x = SLOVO * len(iznos(dd[i]["usd"], lang)), (i + .5) * NAJUZI / n
        sidro, x = ("start", 0) if x < w / 2 else ("end", NAJUZI) if x > NAJUZI - w / 2 else ("middle", x)
        od = x if sidro == "start" else x - w if sidro == "end" else x - w / 2
        ispod = range(max(0, int(od * n / NAJUZI)), min(n, int((od + w) * n / NAJUZI) + 1))
        if (all(od + w + RAZMAK <= a or b + RAZMAK <= od for a, b in zauzeto) and all(_visina(dd[j], vrh) <= _visina(dd[i], vrh) + 4 for j in ispod)
                and (not out or dd[i]["usd"] >= 1.3 * (obican or 0)) and len(out) < 4):
            out.append((i, sidro, x * 100 / NAJUZI))
            zauzeto.append((od, od + w))
    return out


def _bez(lang, d):
    """What stands for a day without an amount: nothing yet, one nobody confirms, no post, or nobody has read that day."""
    return TX[lang]["nesigurno" if d["popis"] else "danas_n" if d["traje"] else "nema" if d["citan"] else "nepoznat"]


def _objave_dana(d):
    """(the statements listed under a day, those of them we do not take): what the text speaks of is always among the listed."""
    van = [x for x in d["popis"] if S.kljuc(x) in d["izostavljeno"]][:2]
    return [x for x in d["popis"] if S.kljuc(x) not in d["izostavljeno"]][:OBJAVA_DAN - len(van)] + van, van


def _koliko_sigurno(lang, d, drugi):
    """One sentence: who else says it. drugi: the other listed statements that we do believe."""
    t, x = TX[lang], d["izvor"]
    if d["ne_slazu"]:
        spor = [x] + [y for y in drugi if y["prozor"] == 24 and S.proturjeci(x, y)]
        return t["d_dva" if d["cvrst"] else "d_srednji" if len(spor) > 2 else "d_manji"].format(
            x=", ".join(f"@{y['racun']} {iznos(y['v'], lang)}" for y in sorted(spor, key=lambda y: -y["v"])))
    if any(y["glas"] != x["glas"] and S.slazu_se(x, y) for y in drugi):
        return t["d_vise"]
    isti = sorted({f"@{y['racun']}" for y in [x] + drugi if y["glas"] == x["glas"]}, key=str.lower)
    ostali = [y for y in drugi if y["glas"] != x["glas"]]
    dio = all((y["prozor"] < x["prozor"] or y["uk"] is None) and y["v"] <= d["usd"] for y in ostali)
    s = t["d_jedan" if not ostali else "d_jedan_dio" if dio and x["uk"] is not None and not d["barem"] else "d_jedan_drugi"]
    return s + (" " + t["d_isti"].format(x=f" {t['i']} ".join(isti)) if len(isti) > 1 else "")


def _tekst_dana(lang, d, popis, van):
    """The sentences under the amount of one day. They hold together with the list below them: which hours, which sides, who agrees, what is larger there and
    why, what we leave out."""
    t, x = TX[lang], d["izvor"]
    izbaceno = [t["d_" + d["izostavljeno"][S.kljuc(y)]].format(r=y["racun"], x=_sto(lang, y)) for y in van]
    if not x:
        return izbaceno or [t["danas_t" if d["traje"] else "nema_t" if d["citan"] else "nepoznat_t"]]
    drugi = [y for y in popis if y is not x and y not in van]
    out = [t["d_barem" if d["barem"] else "d_do"].format(w=_uz_kad(lang, x))]
    if d["samo"]:
        s = "pad" if d["samo"] == "rast" else "rast"
        y = next((y for y in sorted(drugi, key=lambda y: -y["prozor"]) if s in y["receno"]), None)
        out.append(t["d_druga"][d["samo"]].format(r=y["racun"], v=iznos(y[s], lang), w=_uz_kad(lang, y)) if y else t["d_samo"][d["samo"]])
    else:
        dio = [t[f"d_{k}"].format(v=iznos(d[k], lang)) for k in ("rast", "pad") if d[k] > 0]
        if d["nije"] and dio:
            dio.append(t["d_nije"].format(v=iznos(d["nije"], lang)))
        out.append(", ".join(dio) + "." if dio else t["d_nista"])
    out.append(_koliko_sigurno(lang, d, drugi))
    vise = [y for y in drugi if y["v"] > 1.05 * d["usd"] or not d["nije"] and any((y[k] or 0) > 1.05 * d[k] > 0 for k in ("rast", "pad"))]
    if vise and not d["ne_slazu"]:
        out.append(t["d_susjed"])
    return out + izbaceno + ([t["d_traje"]] if d["traje"] else [])


def _dan(lang, d, skriven):
    """One day in words: the amount, its hours and sides, how sure it is, who says so."""
    t = TX[lang]
    popis, van = _objave_dana(d)
    n = len(d["popis"]) if len(d["popis"]) <= len(popis) else t["od"].format(a=len(popis), b=len(d["popis"]))
    tko = _zatvoreno(t["objave"].format(n=n), "<ul class=lq-o>" + "".join(_objava(lang, x, _sto(lang, x) + (t["ne_uz"] if x in van else "")) for x in popis) + "</ul>") if popis else ""
    glava = _koliko(lang, d).format(v=iznos(d["usd"], lang)) if d["usd"] else _bez(lang, d)
    return (f"<div class=lq-d{' hidden' if skriven else ''}><p class=lq-h><b>{esc(datum(d['dan'], lang))}</b> {esc(glava)}</p>"
            f"<p>{esc(' '.join(_tekst_dana(lang, d, popis, van)))}</p>{tko}</div>")


def _tablica(glave, redci, brojevi=(), cls="lq-t"):
    """A table that keeps its columns on a phone (nomob, nostk) and without the site's column and page buttons. brojevi: the columns of numbers."""
    th = "".join(f"<th{' class=n' if i in brojevi else ''}>{esc(h)}</th>" for i, h in enumerate(glave))
    return (f"<table class='{cls} nomob nostk nocols nopage'>" + (f"<thead><tr>{th}</tr></thead>" if th else "") + f"<tbody>{''.join(redci)}</tbody></table>")


def _tablica_dana(lang, dd, jed):
    t, rr = TX[lang], []

    def broj(x):
        return num(x / 1e6, lang, 0) if x else "–"
    for d in reversed(dd):
        if d["usd"] is None:
            rr.append(f"<tr><td>{esc(datum(d['dan'], lang, True))}</td><td colspan=4>{esc(_bez(lang, d))}</td></tr>")
            continue
        sig = [t["t_barem"]] if d["barem"] or d["samo"] else []
        sig.append(t["t_ne"] if d["ne_slazu"] else t["t_vise"] if d["cvrst"] else t["t_jedan"])
        rr.append(f"<tr><td>{esc(datum(d['dan'], lang, True))}</td><td>{broj(d['usd'])}</td><td>{broj(d['rast'])}</td><td>{broj(d['pad'])}</td>"
                  f"<td>{esc(', '.join(sig))}</td></tr>")
    return f"<p class=lq-c>{esc(jed)}</p>" + _tablica(t["th_a"], rr, cls="lq-t lq-td")                # its numbers stand to the right by the styles


def _legenda(stavke):
    return "<p class=lq-l>" + "".join(f"<span><i class='{c}' aria-hidden=true></i>{esc(n)}</span>" for c, n in stavke) + "</p>"


def graf_dana(lang, v):
    """The chart, the day under it and the closed numbers; "" without one amount in the period."""
    t, dd = TX[lang], v["dani"]
    ima = [i for i, d in enumerate(dd) if d["usd"]]
    if not ima:
        return ""
    n, vrh = len(dd), max(dd[i]["usd"] for i in ima)
    kor, jed = _koraci(vrh), 1e9 if vrh >= 999.5e6 else 1e6
    crte, osi, sirina = [], [], 0
    for k in range(int(vrh / kor) + 1):
        y, broj = VRH + PLOHA * (1 - k * kor / vrh), _dec(k * kor / jed, lang)
        crte.append(f'<line class="{"os" if not k else "mr"}" x1="0" x2="100%" y1="{y:.1f}" y2="{y:.1f}"/>')
        osi.append(f"<span style='top:{y:.0f}px'>{broj}</span>")
        sirina = max(sirina, 8 * len(broj))
    zadnji, sir = dd.index(v["pregled"]["zadnji"]), 100 / n                          # the day of the sentence above is the one that stands open
    dijelovi, vrhovi = [], {}
    for i in ima:
        g, vrhovi[i] = _stupac(i, n, dd[i], vrh)
        dijelovi.append(g)
    for i, sidro, x in _natpisi(lang, dd, v["pregled"]["obican"]):
        dijelovi.append(f'<text class=vr x="{x:.2f}%" y="{vrhovi[i] - 6:.1f}" text-anchor={sidro}>{esc(iznos(dd[i]["usd"], lang))}</text>')
    for k in range(0, n, 7):                         # today and every seventh day before it
        i = n - 1 - k
        sidro, x = ("end", 100) if not k else ("start", 0) if i < 2 else ("middle", (i + .5) * sir)
        dijelovi.append(f'<text class=da x="{x:.2f}%" y="{VRH + PLOHA + 16}" text-anchor={sidro}>{esc(datum(dd[i]["dan"], lang, True))}</text>')
    H = VRH + PLOHA + DNO
    leg = [(k, x) for k, x in t["leg"].items() if any(dd[i][k] for i in ima)]
    znakovi = [esc(t["l_jedan"])] if any(dd[i]["jedan"] for i in ima) else []
    znakovi += [f"<i aria-hidden=true></i>{esc(t['l_barem'])}"] if any(dd[i]["barem"] or dd[i]["samo"] for i in ima) else []
    opis = t["opis_a"].format(a=datum(dd[0]["dan"], lang), b=datum(dd[-1]["dan"], lang))
    return (f"<p class=lq-c>{esc(t['jedinica'][jed])} · {esc(t['dodir'])}</p>{_legenda(leg)}"
            f"<div class=lq-g data-i={zadnji}><div class=lq-y style='height:{H}px;width:{sirina}px' aria-hidden=true>{''.join(osi)}</div>"
            f'<svg width="100%" height="{H}" role=img aria-label="{esc(opis)}">'
            f'<rect class=lq-m x="{zadnji * sir:.2f}%" y="6" width="{sir:.2f}%" height="{VRH + PLOHA - 6}"/>{"".join(crte)}{"".join(dijelovi)}</svg></div>'
            + (f"<p class='lq-c lq-w'>{' '.join(f'<span>{x}</span>' for x in znakovi)}</p>" if znakovi else "") +
            f"<div class=lq-n><button type=button class=lq-p aria-label='{esc(t['prije'])}' hidden></button><div class=lq-s aria-live=polite>"
            + "".join(_dan(lang, d, i != zadnji) for i, d in enumerate(dd))
            + f"</div><button type=button class=lq-k aria-label='{esc(t['poslije'])}' hidden></button></div>"
            + _zatvoreno(t["brojke"], _tablica_dana(lang, dd, t["jedinica"][1e6])))


# ---------- chart 2 -----------------------------------------------------------------------------------------------------

def _razmakni(yy, visine, od, do):
    """The places of the lines of text: as near to their marks as the room each one needs (visine) allows, all inside od..do. Neighbours that would touch are
    moved together, so nobody is pushed farther than needed. yy: the marks from the top."""
    skupine = []                                       # [the mean of the places the first line would like, lines, their room]
    for y, v in zip(yy, visine):
        skupine.append([y, 1, v])
        while len(skupine) > 1 and skupine[-2][0] + skupine[-2][2] > skupine[-1][0]:
            q, n, b = skupine.pop()
            p, m, a = skupine[-1]
            skupine[-1] = [(p * m + (q - a) * n) / (m + n), m + n, a + b]
    out = []
    for q, n, _b in skupine:
        y = min(max(q, od + sum(visine[:len(out)])), do - sum(visine[len(out):]))
        for _k in range(n):
            out.append(y)
            y += visine[len(out) - 1]
    return out


def _uz_cijenu(lang, z):
    """(what stands beside the price of a mark, the smaller line under it): how many accounts say it, and that they speak of one exchange only. Beside a long
    band of six digits there is no room on a phone, so all of it goes under."""
    t = TX[lang]
    koliko = _mn(lang, z["racuna"], t["pise"]).format(n=z["racuna"]).replace(" ", "\u00a0")
    if len(_cijena(z, lang)) <= 15:
        return koliko, t["burza"] if z["burza"] else ""
    return "", koliko + (f" · {t['samo_b']}" if z["burza"] else "")


def ljestvica(lang, lj):
    """The price ladder: one scale, the named prices on it, the present price as the dashed line. "" with fewer than two levels."""
    t, zz = TX[lang], lj["znakovi"]
    if lj["stara"] or len(zz) < 2:
        return ""
    p = lj["cijena"]
    gore, dolje = [z for z in zz if z["strana"] == "pad"], [z for z in zz if z["strana"] == "rast"]
    vg, vd = ([RED + (RED2 if _uz_cijenu(lang, z)[1] else 0) for z in x] for x in (gore, dolje))
    g, d = max([z["cijena"] for z in gore] + [p]) - p, p - min([z["cijena"] for z in dolje] + [p])      # how far the marks go, up and down
    # px per dollar, the same up and down: enough for the lines of the fuller side, within NAJNIZA..NAJVISA for the whole
    mj = min(NAJVISA, max(NAJNIZA, *(sum(x) * (g + d) / r for x, r in ((vg, g), (vd, d)) if r))) / (g + d)
    sad = 12 + max(g * mj, sum(vg) + 14 if gore else 26)                            # where the price stands
    H = sad + max(d * mj, sum(vd)) + 14
    mjesta = _razmakni([sad - (z["cijena"] - p) * mj for z in gore], vg, 12, sad - 13) + _razmakni([sad + (p - z["cijena"]) * mj for z in dolje], vd, sad + 18, H + 13)
    crte, krugovi, rijeci = [], [], []
    for z, m in zip(gore + dolje, mjesta):
        y, r = sad - (z["cijena"] - p) * mj, 6 + 3 * (min(z["racuna"], 4) - 1)
        crte.append(f'<path class=vod d="M{OS + r + 3} {y:.1f}L46 {m:.1f}h5"/>')
        krugovi.append((-r, f'<circle class={z["strana"]} cx="{OS}" cy="{y:.1f}" r="{r}"/>'))          # the small ones on top of a large one
        uz, ispod = _uz_cijenu(lang, z)
        rijeci.append(f'<text x="56" y="{m + 5:.1f}"><tspan class=vr>{esc(_cijena(z, lang))}</tspan>' + (f'<tspan class=da dx="7">{esc(uz)}</tspan>' if uz else "") + "</text>"
                      + (f'<text class=bu x="56" y="{m + 5 + RED2:.1f}">{esc(ispod)}</text>' if ispod else ""))
    s = t["sada"].format(c=t["coin"][lj["coin"]], p=price(p, lang)).replace(" ", "\u00a0")              # when it was: under the picture (_pod_ljestvicom)
    ima = {z["strana"] for z in zz}

    def natpis(k, x):
        return f"<p class='lq-l lq-z'><span><i class='{k} o' aria-hidden=true></i>{esc(t[x])}</span></p>" if k in ima else ""
    return (natpis("pad", "gore") + f'<svg class=lq-lj width="100%" height="{H:.0f}" role=img aria-label="{esc(t["opis_b"].format(c=t["coin"][lj["coin"]]))}">'
            f'<line class=st x1="{OS}" x2="{OS}" y1="4" y2="{H - 4:.1f}"/>{"".join(crte)}<line class=sad x1="0" x2="100%" y1="{sad:.1f}" y2="{sad:.1f}"/>'
            f'<text class=vr x="100%" y="{sad - 8:.1f}" text-anchor=end>{esc(s)}</text>{"".join(k for _r, k in sorted(krugovi, key=lambda x: x[0]))}{"".join(rijeci)}</svg>' + natpis("rast", "dolje"))


def _popis_cijena(lang, zz):
    t = TX[lang]
    return ", ".join(f"{_cijena(z, lang)} ({z['racuna']}\u00a0{_mn(lang, z['racuna'], t['racuna'])})" for z in zz)


def _pod_ljestvicom(lang, lj, now):
    """From when the price is, what fell off the ladder and what lies too far to be drawn."""
    t, out = TX[lang], []
    if not lj["stara"] and len(lj["znakovi"]) > 1:
        out.append(t["cij_kad"].format(c=t["coin"][lj["coin"]], k=_kad(lj["cijena_ts"], lang, now)))
    if lj["dosegnuti"]:
        # with its side, so that nobody has to guess whose bets failed there; one that waits on the ladder again is not among them (slozi.ljestvica)
        x = [t["dos_1"].format(p=_cijena(z, lang), s=t[z["strana"]], d=datum(S.dan(z["kada"]), lang, True)) for z in lj["dosegnuti"]]
        out.append(t["dos"].format(x=", ".join(x)) + ".")
    if lj["daleko"]:
        out.append(t["dalje"].format(x=_popis_cijena(lang, lj["daleko"])))
    return "".join(f"<p class=lq-r>{esc(s)}</p>" for s in out)


def _objave_razina(lang, lj):
    t, rr = TX[lang], []
    for z in lj["znakovi"] + lj["daleko"] + lj["dosegnuti"]:
        for r in z["objave"][:OBJAVA_RAZINA]:
            x = t["o_raz"].format(s=t["na"][z["strana"]], p=_cijena(r, lang))
            rr.append(_objava(lang, r, f"{x} ({datum(S.dan(r['ts']), lang, True)}{', ' + t['samo_b'] if r['burza'] else ''})"))
    rr = [x for x in rr if x]
    return _zatvoreno(t["objave"].format(n=len(rr)), f"<ul class=lq-o>{''.join(rr)}</ul>" if rr else "")


def _tablica_razina(lang, lj):
    from makrosit.tumac import pct
    t, rr = TX[lang], []
    if lj["stara"] or not lj["znakovi"]:
        return ""
    for z in lj["znakovi"]:
        rr.append(f"<tr><td>{esc(_cijena(z, lang))}</td><td class=n>{esc(pct(z['cijena'] / lj['cijena'] - 1, lang, 0).replace(' ', chr(160)))}</td>"
                  f"<td>{esc(t[z['strana']])}</td><td>{z['racuna']}{esc(', ' + t['samo_b']) if z['burza'] else ''}</td></tr>")
    return _tablica(t["th_b"], rr, (1,))


def provjera(lang, x):
    """(our own check in one sentence with the line of its level, its closed numbers)."""
    t, p = TX[lang], x["p"]
    lvl = Z.level(p)
    if not x["n"]:
        return t["pr_nula"], "", ""
    kw = {"a": Z.od100(x["pogodak"]), "b": Z.od100(x["obicno"])}
    if lvl == "premalo":
        s = t["pr_malo"].format(n=x["n"], s=_mn(lang, x["n"], t["slucaj"]), t=x["tjedana"], j=_mn(lang, x["tjedana"], t["tjedan"]))
    else:
        s = t["pr_nema"] if lvl == "nema" else t["pr_vise" if p["r"] > 0 else "pr_manje"].format(**kw)
    q = t["pr_t"]
    rr = [(q[0], q[3].format(n=x["n"], t=x["tjedana"])), (q[1], q[4].format(x=kw["a"])), (q[2], q[4].format(x=kw["b"]))]
    rr += [(f"{t['pr_tko']}: @{r['racun']}", f"{q[4].format(x=Z.od100(r['pogodak']))} (n = {r['n']})") for r in x["racuni"][:3]]
    red2 = Z.RAZINA[lvl][0 if lang == "hr" else 1] if lvl in Z.RAZINA else ""
    return s, red2, _tablica((), [f"<tr><td>{esc(a)}</td><td class=n>{esc(b)}</td></tr>" for a, b in rr]) + f"<p class=lq-r>{esc(t['pr_kako'])}</p>"


def _coin(lang, v, coin):
    lj = v["ljestvice"][coin]
    return f"{ljestvica(lang, lj)}{_pod_ljestvicom(lang, lj, v['now'])}"


def _sitno_razine(lang, lj):
    """How many prices of how many accounts stand on the ladder; the word about larger circles only when there is one."""
    t, zz = TX[lang], lj["znakovi"]
    if len(zz) < 2:
        return []
    n, m = len(zz), lj["racuna"]
    return [t["krug"]] * any(z["racuna"] > 1 for z in zz) + [t["sitno_b"].format(n=n, j=_mn(lang, n, t["cijena"]), q=_mn(lang, m, t["naveo"]).format(m=m), c=t["coin"][lj["coin"]])]


# ---------- the section -------------------------------------------------------------------------------------------------

def podaci_za(M):
    """What the charts show: the macro reading's own (tests), else the stored one. None where posts from X may not stand, and no present price where CoinGecko's
    may not (makrosit/izvori.json)."""
    from likvidacije import podaci
    from makrosit import izvori
    if "likvidacije" in M:
        return M["likvidacije"]
    mjesto = M.get("mjesto")
    return podaci.ucitaj(s_cijenom=izvori.smije(("coingecko",), mjesto)) if izvori.smije(("x",), mjesto) else None


def html(lang, v, cije="", nase=False):
    """Both charts of one language. In the app the row is the heading: ui/trzisteapp cuts the <h2> off. cije: the block "whose bets failed" (how many accounts write what), which
    the pages pass in. On a phone it stands between the two charts, because above them it pushed the first one off the screen; on a wide screen its own styles put it above both.
    Only what a failed bet is stands over the charts: every line there pushes them down on a phone. Whose posts they are made from says the first sentence of each, and in full
    the small print under the first; it speaks of "this chart and the next one", because others can stand in the same row. nase: our own count stands above them; then a line says
    why the largest day of the posts can be another one."""
    from ui.makrosit import cg_credit
    t = TX[lang]
    if not v:
        return ""
    graf, btc, eth = graf_dana(lang, v), v["ljestvice"]["BTC"], v["ljestvice"]["ETH"]
    staro = f"<p class=lq-2><b>{esc(_zadnje(lang, v))}</b></p>" if v["staro"] else ""
    a = (f"<section class='msc lq'><h3>{esc(t['h_a'])}</h3><p class=lq-1>{esc(recenica_dani(lang, v))}</p>" + (f"<p class=lq-2>{esc(t['uz_nase'])}</p>" if nase and graf else "") + staro + graf
         + (f"<p class=lq-r>{esc(t['otkud'])} {esc(t['sitno_a'])} {esc(t['tvrdnje'])}</p>" if graf else "") + "</section>")
    s, red2, brojke = provjera(lang, v["provjera"]) if v["razina"] and btc["cijena"] else ("", "", "")
    slika, objave, drugi = _coin(lang, v, "BTC"), _objave_razina(lang, btc), ""
    if len(eth["znakovi"]) >= 2:
        drugi = _zatvoreno(t["coin"]["ETH"], f"<p class=lq-1>{esc(recenica_razine(lang, eth))}</p>{_coin(lang, v, 'ETH')}<p class=lq-r>{esc(' '.join(_sitno_razine(lang, eth)))}</p>"
                           + _zatvoreno(t["brojke"], _tablica_razina(lang, eth)) + _objave_razina(lang, eth))
    sitno = _sitno_razine(lang, btc)
    if objave or drugi:
        sitno.append(t["tvrdnje"])
    b = (f"<section class='msc lq'><h3>{esc(t['h_b'])}</h3><p class=lq-1>{esc(recenica_razine(lang, btc))}</p>{staro}"
         + (f"<p class=lq-2>{esc(s)}{' <b>' + esc(red2) + '</b>' if red2 else ''}</p>" if s else "") + slika
         + _zatvoreno(t["brojke"], _tablica_razina(lang, btc) + brojke) + objave + drugi + (f"<p class=lq-r>{esc(' '.join(sitno))}</p>" if sitno else "")
         + (cg_credit(lang) if objave or drugi else "") + "</section>")
    return (f"<h2 class=s id=g-likv>{esc(t['h2'])}</h2><p class=gp>{esc(t['sto_je'])}</p><div class='lq-2x'>{a}{cije}{b}</div>"
            f"<style>{CSS}</style><script>{JS}</script><noscript><style>.lq-d[hidden]{{display:block}}.lq-d+.lq-d{{margin-top:14px}}</style></noscript>")


CSS = """
.lq{--lq-r:var(--ms-long,#e0702e);--lq-p:var(--ms-short,#2a78d6);--lq-n:#959baa}.lq-2x{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;margin:0 0 22px}
.ms .lq{padding:16px;display:block}.ms .lq h3{font-size:19px;line-height:1.3;font-weight:700;color:var(--fg);margin:0 0 6px;letter-spacing:-.01em}
.ms .lq p{margin:0 0 10px;max-width:none}.ms .lq .lq-1{font-size:17px;line-height:1.45;color:var(--fg)}.ms .lq .lq-2{font-size:15px;line-height:1.45;color:var(--mut)}
.ms .lq .lq-c{font-size:13.5px;color:var(--mut);margin:0 0 6px}.ms .lq .lq-r{font-size:13.5px;line-height:1.5;color:var(--mut);margin:10px 0 0}
.ms .lq .lq-l{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:14px;line-height:1.4;color:var(--fg);margin:0 0 8px}.lq-l span{display:inline-flex;align-items:baseline;gap:7px}
.lq-l i{flex:none;width:11px;height:11px;border-radius:3px}.lq-l i.o{border-radius:50%}.lq-l i.rast{background:var(--lq-r)}.lq-l i.pad{background:var(--lq-p)}
.lq-l i.nije{background:var(--lq-n)}.ms .lq .lq-w{display:flex;flex-wrap:wrap;gap:0 14px;margin:2px 0 0;font-size:13px}
.lq-w i{display:inline-block;width:0;height:0;border:4.5px solid transparent;border-top:0;border-bottom-color:var(--mut);margin:0 6px 3px 0}
.lq-g{display:flex;gap:7px;touch-action:pan-y}.lq-g>svg{display:block;flex:1;min-width:0;overflow:visible;cursor:pointer}
.lq-y{position:relative;flex:none;font-size:12px;color:var(--mut);font-variant-numeric:tabular-nums;text-align:right}
.lq-y span{display:block;position:absolute;right:0;transform:translateY(-50%);white-space:nowrap}.lq-y:before{content:"";display:block;height:0}
.lq .mr{stroke:var(--line);stroke-width:1}.lq .os{stroke:#c9ced9;stroke-width:1}.lq .lq-m{fill:#eef1f8}
.lq rect.rast,.lq circle.rast{fill:var(--lq-r)}.lq rect.pad,.lq circle.pad{fill:var(--lq-p)}.lq rect.nije{fill:var(--lq-n)}.lq g.j rect{fill-opacity:.48}
.lq svg.lq-v{overflow:visible}.lq .lq-v path{fill:var(--mut)}.lq circle{stroke:#fff;stroke-width:2}
.lq svg text{font-size:15px;fill:var(--mut)}.lq svg .vr{fill:var(--fg);font-weight:650}
.lq .lq-g svg .vr{font-size:13px;paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round}
.lq svg .da{font-size:12px;fill:var(--mut)}.lq .lq-lj .da{font-size:14px}.lq .lq-lj .bu{font-size:12.5px}
.lq .st{stroke:#dfe3ec;stroke-width:3;stroke-linecap:round}.lq .vod{fill:none;stroke:#c9ced9;stroke-width:1}.lq .sad{stroke:var(--mut);stroke-width:1.5;stroke-dasharray:6 4}
.lq-lj{display:block;margin:2px 0 4px;overflow:visible}
.lq-n{position:relative;margin:10px 0 0;border-top:1px solid var(--line);padding-top:4px}.lq-s{min-height:134px}
.lq-n button{position:absolute;top:4px;width:44px;height:44px;border:0;border-radius:12px;background:none;cursor:pointer;color:var(--fg);padding:0}
.lq-n .lq-p{left:-10px}.lq-n .lq-k{right:-10px}
.lq-n button[hidden]{display:none}.lq-n button[aria-disabled=true]{opacity:.25;cursor:default}.lq-n button:hover{background:var(--soft,#f6f7fb)}
.lq-n button:before{content:"";display:inline-block;width:9px;height:9px;border:solid currentColor;border-width:0 0 2px 2px;transform:rotate(45deg);margin-left:4px}
.lq-n .lq-k:before{transform:rotate(-135deg);margin:0 4px 0 0}
.lq button:focus-visible,.lq summary:focus-visible,.lq a:focus-visible{outline:2px solid var(--acc,#4f46e5);outline-offset:2px}
.ms .lq-d p{font-size:15px;line-height:1.45;margin:0;color:var(--mut)}.ms .lq-d .lq-h{font-size:17px;line-height:24px;padding:10px 38px;text-align:center;color:var(--fg)}
.lq-d[hidden]{display:none}
.ms .lq details.lq-b{border:0;padding:0;margin:0;background:none}
.ms .lq-b>summary{display:flex;align-items:center;gap:9px;min-height:44px;padding:0;font-size:15px;font-weight:500;color:var(--acc,#4f46e5);cursor:pointer;list-style:none}
.lq-b>summary::-webkit-details-marker{display:none}
.ms .lq-b>summary:after{content:"";flex:none;width:7px;height:7px;border:solid currentColor;border-width:0 2px 2px 0;transform:rotate(45deg) translate(-2px,-2px);background:none}
.ms .lq-b[open]>summary:after{transform:rotate(225deg) translate(-2px,-2px)}
.lq-o{list-style:none;margin:0 0 8px;padding:0}.lq-o li{border-top:1px solid var(--line);margin:0}
.lq-o a{display:block;padding:11px 0;min-height:22px;font-size:15px;line-height:1.45;color:var(--mut);text-decoration:none}
.lq-o a b{color:var(--acc,#4f46e5);font-weight:600}.lq-o a:hover b{text-decoration:underline}
.ms .lq-t{width:100%;border-collapse:collapse;font-size:14px;margin:0 0 8px;font-variant-numeric:tabular-nums}
.ms .lq-t th,.ms .lq-t td{padding:8px 6px 8px 0;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;white-space:normal;
font-weight:400;color:var(--fg)}
.ms .lq-t th{font-size:12.5px;color:var(--mut);background:none;text-transform:none;letter-spacing:0}.ms .lq-t .n,.ms .lq-td tr>:nth-child(n+2):nth-child(-n+4):not([colspan]){text-align:right;padding-right:12px;white-space:nowrap}
.ms .lq .lt-src{margin:0!important}.lq .lt-src a{display:inline-flex;align-items:center;min-height:44px}
.mk-b .lq{border:0;padding:0;border-radius:0}.mk-b .lq-2x{gap:30px;margin-bottom:6px}
@media(min-width:900px){.lq-2x{grid-template-columns:minmax(0,1fr) minmax(0,1fr);align-items:start}.ms .lq{padding:20px 22px}.ms .mk-b .lq{padding:0}}
"""

# One day at a time under the first chart. A tap, a click, a finger drawn sideways, the two buttons and the arrow keys on them choose a day; the mouse only shows
# the day it is over and gives the chosen one back when it leaves, so the way down to the posts does not change it. A finger that only scrolls changes nothing.
JS = ("(function(){document.querySelectorAll('.lq-g:not([data-on])').forEach(function(g){g.dataset.on=1;var s=g.querySelector('svg'),m=s.querySelector('.lq-m'),"
      "q=g.parentElement.querySelector('.lq-n'),d=q.querySelectorAll('.lq-d'),b=q.querySelectorAll('.lq-p,.lq-k'),n=d.length,i=+g.dataset.i,v=i,x=null;"
      "function pokazi(k){if(k!==v){d[v].hidden=true;d[k].hidden=false;v=k}m.setAttribute('x',k*100/n+'%');"
      "b[0].setAttribute('aria-disabled',!k);b[1].setAttribute('aria-disabled',k===n-1)}"
      "function go(k){i=Math.max(0,Math.min(n-1,k));pokazi(i)}"
      "function at(e){var r=s.getBoundingClientRect();return r.width?Math.max(0,Math.min(n-1,Math.floor((e.clientX-r.left)/r.width*n))):v}"
      "s.addEventListener('click',function(e){go(at(e))});s.addEventListener('pointerdown',function(e){x=e.clientX});"
      "s.addEventListener('pointermove',function(e){if(e.pointerType==='mouse')pokazi(at(e));else if(x!==null&&Math.abs(e.clientX-x)>8)go(at(e))});"
      "s.addEventListener('pointerleave',function(e){if(e.pointerType==='mouse')pokazi(i)});"
      "['pointerup','pointercancel'].forEach(function(k){s.addEventListener(k,function(){x=null})});"
      "[-1,1].forEach(function(k,j){b[j].hidden=false;b[j].addEventListener('click',function(){go(i+k)});"
      "b[j].addEventListener('keydown',function(e){var k=e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0;if(k){e.preventDefault();go(i+k)}})});go(i)})})()")
