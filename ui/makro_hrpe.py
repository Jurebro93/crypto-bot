"""The block "How many large bets would fail on one exchange" of the macro page and of Makro in the app (28.12.2026.; makrosit/likvhl.py), in place of the liquidation
heat map.

One sentence with which way more of them would fail, a ladder of six steps around the price of the reading, one sentence with what our check says about where the price
goes. Closed: the few largest single bets and how we checked. An address is never shown.

It stands beside charts that speak of the whole market (ui/likvidacije.py), a hundred times larger sums. So the heading and the first sentence both say that these are the
largest bets of ONE exchange (its name stands only among the public page's sources), and the steps count bets, not accounts: "accounts" are those on X there.
"More" is always more money, because one bet of 100 million weighs more than eight of five."""
import time

from makrosit import likvhl as L
from makrosit.tumac import num, pct, price
from ui.html import esc
from ui.likvidacije import _kad, iznos          # one way to write an amount and a moment in the whole row

TX = {
    "hr": dict(
        h2="Koliko bi velikih oklada propalo na jednoj burzi",
        uvod="Kad cijena krene protiv oklade s posuđenim novcem, burza je prisilno zatvori: oklada je propala.",
        pad="Od najvećih oklada na jednoj velikoj burzi veći bi dio propao da {c} padne 10 % ({a}) nego da naraste 10 % ({b}).",
        rast="Od najvećih oklada na jednoj velikoj burzi veći bi dio propao da {c} naraste 10 % ({b}) nego da padne 10 % ({a}).",
        isto="Od najvećih oklada na jednoj velikoj burzi propao bi otprilike jednak dio da {c} padne 10 % ({a}) ili naraste 10 % ({b}).",
        dolje="Od najvećih oklada na jednoj velikoj burzi propale bi one vrijedne ukupno {a} da {c} padne 10 %. Da naraste 10 %, ne bi propala nijedna.",
        gore="Od najvećih oklada na jednoj velikoj burzi propale bi one vrijedne ukupno {b} da {c} naraste 10 %. Da padne 10 %, ne bi propala nijedna.",
        nista="Nijedna od najvećih oklada na jednoj velikoj burzi ne bi propala kad bi se cijena {g} pomaknula do 10 %.",
        ukupno="Te su oklade {sto}: {a} na rast i {b} na pad.", vise={1: "većinom na rast", -1: "većinom na pad", 0: "podijeljene otprilike popola"},
        smjer="To ne govori kamo ide cijena. Provjerili smo unatrag, na procijenjenim okladama: cijena nije češće nego slučajno išla na stranu na kojoj bi ih propalo više.",
        kako="Kako smo provjerili",
        kako_t="Išli smo unatrag do {od} i za svaka 4 sata gledali dvije najveće hrpe oklada: jednu ispod cijene i jednu iznad nje. Kad je cijena u 3 dana došla do jedne od njih, "
               "prvo je došla do veće u {x} od 100 slučajeva, a {y}. Prave oklade ne mogu se čitati unatrag, pa smo hrpe za tu provjeru procijenili iz trgovanja.",
        isto_s="toliko bi ih bilo i slučajno", inace="slučajno bi ih bilo {y}",
        n_gore="Ako raste, propadaju oklade na pad", n_dolje="Ako pada, propadaju oklade na rast",
        naraste="naraste {k} %", padne="padne {k} %", cijena="cijena oko {p}", nema="ništa", ok=("oklada", "oklade", "oklada"),
        vidi="Čitamo račune s najvećim okladama na toj burzi. Drže oko {p} svih oklada na {na} ondje; manji računi i druge burze nisu u ovoj slici, pa je na cijelom tržištu puno više.",
        proc="Cijenu na kojoj bi oklada propala procjenjuje burza. Pomiče se kad isti račun ima i druge oklade.",
        naj="Najveće pojedinačne oklade blizu cijene", naj_d="Oklada na rast, {u}: propala bi na oko {p} ({d}).", naj_g="Oklada na pad, {u}: propala bi na oko {p} ({d}).",
        kad="Očitano {t}. Vlasnik okladu može promijeniti ili zatvoriti u svakom trenutku.", coin="Coin", nfa="Nije financijski savjet.",
        ime={"BTC": ("Bitcoin", "Bitcoina", "Bitcoin"), "ETH": ("Ethereum", "Ethereuma", "Ethereum"), "SOL": ("Solana", "Solane", "Solanu")},
        mj=("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja", "srpnja", "kolovoza", "rujna", "listopada", "studenoga", "prosinca")),
    "en": dict(
        h2="How many large bets would fail on one exchange",
        uvod="When the price moves against a bet with borrowed money, the exchange closes it by force: the bet has failed.",
        pad="Of the largest bets on one large exchange, a larger part would fail if {c} fell 10% ({a}) than if it rose 10% ({b}).",
        rast="Of the largest bets on one large exchange, a larger part would fail if {c} rose 10% ({b}) than if it fell 10% ({a}).",
        isto="Of the largest bets on one large exchange, about the same part would fail whether {c} fell 10% ({a}) or rose 10% ({b}).",
        dolje="Of the largest bets on one large exchange, those worth {a} in all would fail if {c} fell 10%. If it rose 10%, none would.",
        gore="Of the largest bets on one large exchange, those worth {b} in all would fail if {c} rose 10%. If it fell 10%, none would.",
        nista="None of the largest bets on one large exchange would fail if the price of {g} moved by up to 10%.",
        ukupno="These bets are {sto}: {a} on a rise and {b} on a fall.", vise={1: "mostly on a rise", -1: "mostly on a fall", 0: "split about in half"},
        smjer="That does not say where the price goes. We checked back in time, on estimated bets: the price did not go to the side with more bets at risk more often than by chance.",
        kako="How we checked",
        kako_t="We went back to {od} and for every 4 hours looked at the two largest piles of bets: one below the price and one above it. When the price came to one of them within "
               "3 days, it reached the larger one first in {x} of 100 cases, and {y}. Real bets cannot be read back in time, so for this check we estimated the piles from trading.",
        isto_s="chance alone would give the same", inace="chance alone would give {y}",
        n_gore="If the price rises, bets on a fall fail", n_dolje="If the price falls, bets on a rise fail",
        naraste="rises {k}%", padne="falls {k}%", cijena="price about {p}", nema="nothing", ok=("bet", "bets", "bets"),
        vidi="We read the accounts with the largest bets on that exchange. They hold about {p} of all bets on {na} there; smaller accounts and other exchanges are not in this "
             "picture, so on the whole market there is much more.",
        proc="The price at which a bet would fail is estimated by the exchange. It moves when the same account has other bets too.",
        naj="The largest single bets near the price", naj_d="A bet on a rise, {u}: would fail at about {p} ({d}).", naj_g="A bet on a fall, {u}: would fail at about {p} ({d}).",
        kad="Read {t}. The owner can change or close a bet at any moment.", coin="Coin", nfa="Not financial advice.",
        ime={"BTC": ("Bitcoin", "Bitcoin", "Bitcoin"), "ETH": ("Ethereum", "Ethereum", "Ethereum"), "SOL": ("Solana", "Solana", "Solana")},
        mj=("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")),
}
VISE = 1.25              # from this many times on the larger side is called larger


def nb(s, lang):
    """No line break between a number and its unit; in English the sign stands before the number, so there is nothing to hold together."""
    for a in (" %", " $", " mil.", " mlrd.", " tis.") if lang == "hr" else ():
        s = s.replace(a, "\u00a0" + a[1:])
    return s


def _oko(p, lang):
    """A price in three digits: "48.600 $", "59,1 $". The exchange's own estimate, and beside a chart whose price is of another minute."""
    dec = max(0, 3 - len(str(int(p))))
    x = float(f"{p:.3g}")
    return price(x, lang) if x >= 1000 or dec == 2 else f"{num(x, lang, dec)} $" if lang == "hr" else f"${num(x, lang, dec)}"


def _oklada(n, t):
    a, b = n % 10, n % 100
    return f"{n} {t['ok'][0 if (a == 1 and b != 11 and t is TX['hr']) or n == 1 else 1 if 2 <= a <= 4 and not 12 <= b <= 14 else 2]}"


def zakljucak(lang, coin, x):
    """Which way more of the largest bets would fail, with whose bets these are: the answer of the block. It also stands alone (the list Makro, the reasons of the conclusion),
    beside sums of the whole market a hundred times larger, so it never leaves out that these are the largest bets of ONE exchange."""
    t = TX[lang]
    a, b = x["dolje"]["10"][0], x["gore"]["10"][0]
    c, g, _na = t["ime"][coin]
    k = ("pad" if a >= VISE * b else "rast" if b >= VISE * a else "isto") if a and b else "dolje" if a else "gore" if b else "nista"
    return nb(t[k].format(c=c, g=g, a=iznos(a, lang), b=iznos(b, lang)), lang)


def ukupno(lang, x):
    """How these accounts lean in all: the same accounts, so the page and the reasons of the conclusion never tell two stories of "the big players"."""
    t, a, b = TX[lang], x.get("l_usd") or 0, x.get("s_usd") or 0
    if not a + b:
        return ""
    return nb(t["ukupno"].format(sto=t["vise"][1 if a >= VISE * b else -1 if b >= VISE * a else 0], a=iznos(a, lang), b=iznos(b, lang)), lang)


def smjer(lang, coin, M):
    """(what the check of the past says, how it was made), two empty ones without it."""
    t, h = TX[lang], L.povijest(M.get("mjesto"))
    x = (h.get("coini") or {}).get(coin)
    if not x or x.get("razina") != "nema":          # another result would need other words, written when it comes
        return "", ""
    od = time.gmtime(time.mktime(time.strptime(h["od"], "%Y-%m-%d")) + 43200)
    p, s = round(100 * x["prva"]), round(100 * x["slucajno"])
    return t["smjer"], t["kako_t"].format(od=f"{t['mj'][od.tm_mon - 1]} {od.tm_year}" + ("." if lang == "hr" else ""), x=p, y=t["isto_s"] if p == s else t["inace"].format(y=s))


def _ljestve(lang, x):
    t, mx = TX[lang], max([x[s]["20"][0] for s in ("dolje", "gore")] + [1])

    def red(smjer, k):
        u, n = x[smjer][str(k)]
        ime = t["naraste" if smjer == "gore" else "padne"].format(k=k)
        stupac = f"<b style='width:{100 * u / mx:.1f}%'></b>" if u else ""                 # nothing is no short bar
        return (f"<li class={'hrp-up' if smjer == 'gore' else 'hrp-dn'}><span>{esc(nb(ime, lang))}</span><i>{stupac}</i>"
                f"<span>{esc(iznos(u, lang) if u else t['nema'])}{f'<small>{esc(_oklada(n, t))}</small>' if n else ''}</span></li>")
    k = L.KORACI
    return (f"<ul class=hrp-l><li class='hrp-n hrp-up'><i aria-hidden=true></i>{esc(t['n_gore'])}</li>" + "".join(red("gore", i) for i in reversed(k))
            + f"<li class=hrp-c0>{esc(nb(t['cijena'].format(p=_oko(x['px'], lang)), lang))}</li>" + "".join(red("dolje", i) for i in k)
            + f"<li class='hrp-n hrp-dn'><i aria-hidden=true></i>{esc(t['n_dolje'])}</li></ul>")


def _zatvoreno(naslov, sadrzaj):
    return f"<details class=hrp-z><summary>{esc(naslov)}</summary>{sadrzaj}</details>" if sadrzaj else ""


def _coin(lang, coin, x, M, prvi):
    t = TX[lang]
    udio = (x["l_usd"] + x["s_usd"]) / x["oi"] if x.get("oi") else 0         # both have both sides in them (makrosit/collect.HL_OBJE)
    naj = "".join(f"<li>{esc(nb(t['naj_d' if s == 'dolje' else 'naj_g'].format(u=iznos(u, lang), p=_oko(p, lang), d=pct(p / x['px'] - 1, lang, 0)), lang))}</li>" for s, u, p in x["naj"])
    s, kako = smjer(lang, coin, M)
    return (f"<div class=hrp-c data-c={coin}{'' if prvi else ' hidden'}><p class=hrp-1>{esc(zakljucak(lang, coin, x))}</p><p class=hrp-2>{esc(' '.join(q for q in (ukupno(lang, x), s) if q))}</p>"
            + _ljestve(lang, x) + _zatvoreno(t["naj"], naj and f"<ul>{naj}</ul>") + _zatvoreno(t["kako"], kako and f"<p>{esc(nb(kako, lang))}</p>")
            + f"<p class=hrp-3>{esc(nb(t['vidi'].format(p=pct(udio, lang, 0, signed=False), na=t['ime'][coin][2]), lang))} {esc(t['proc'])}</p></div>")


def prvi(M):
    """(coin, its sums) the block opens with, (None, None) without a reading."""
    c = (M.get("hrpe") or {}).get("coini") or {}
    k = next((k for k in L.COINS if k in c), None)
    return k, c.get(k)


def html(lang, M, id="g-likv", u_retku=False, uvod=True):
    """The section, '' without a fresh reading. id: "g-hrpe" where another block already holds the anchor of the liquidations (the charts from X posts, ui/likvidacije.py).
    u_retku: inside the row of the app, whose blocks have small headings of their own. uvod=False: what a failed bet is stands above already."""
    d = M.get("hrpe") or {}
    coini = [c for c in L.COINS if c in (d.get("coini") or {})]
    if not coini:
        return ""
    t = TX[lang]
    kad = _kad(d.get("ts") or M["now"], lang, M["now"])
    gumbi = "".join(f"<button type=button data-c={c} aria-pressed={'true' if i == 0 else 'false'}>{esc(t['ime'][c][0])}</button>" for i, c in enumerate(coini))
    h2, h3 = ("", f"<h3 id={id}>{esc(t['h2'])}</h3>") if u_retku else (f"<h2 class=s id={id}>{esc(t['h2'])}</h2>", "")
    return (h2 + (f"<p class=gp>{esc(t['uvod'])}</p>" if uvod else "") + f"<section class='msc hrp' id=hrp-{lang}>{h3}<div class=hrp-b role=group aria-label='{esc(t['coin'])}'>{gumbi}</div>"
            + "".join(_coin(lang, c, d["coini"][c], M, i == 0) for i, c in enumerate(coini))
            + f"<p class=hrp-3>{esc(t['kad'].format(t=kad))} {esc(t['nfa'])}</p></section><style>{CSS}</style><script>{JS % lang}</script>"
            "<noscript><style>.hrp-b{display:none}.hrp-c[hidden]{display:block}</style></noscript>")            # without a script every coin stands there, and no button that does nothing


# the same letters and colours as the charts above it; its own class names, because the public site gives plain ones like .g a meaning of its own
CSS = """
.ms .hrp{padding:16px;display:block}.ms .hrp h3{font-size:19px;line-height:1.3;font-weight:700;color:var(--fg);margin:0 0 10px;letter-spacing:-.01em}
.ms .hrp p{margin:0 0 10px;max-width:760px}.ms .hrp .hrp-1{font-size:17px;line-height:1.45;color:var(--fg);margin-top:14px}.ms .hrp .hrp-2{font-size:15px;line-height:1.45;color:var(--mut)}
.ms .hrp .hrp-3{font-size:13.5px;line-height:1.5;color:var(--mut);margin:10px 0 0}.hrp-b{display:flex;flex-wrap:wrap;gap:6px}
.hrp-b button{font:inherit;font-size:15px;min-height:44px;padding:0 14px;border-radius:999px;border:1px solid var(--line);background:var(--ms-card);color:var(--fg);cursor:pointer}
.hrp-b button[aria-pressed=true]{background:var(--fg);color:var(--ms-card);border-color:var(--fg)}
.ms .hrp-l{list-style:none;margin:14px 0 6px;padding:0;max-width:620px}.hrp-l li{display:grid;grid-template-columns:6.6em minmax(0,1fr) 6.4em;gap:10px;align-items:center;min-height:38px;margin:0;font-size:15px;color:var(--fg)}
.hrp-l li>i{display:block;height:14px}.hrp-l i b{display:block;height:100%;min-width:2px;border-radius:0 4px 4px 0}.hrp-up i b{background:var(--ms-short)}.hrp-dn i b{background:var(--ms-long)}
.hrp-l span+i+span{text-align:right;font-weight:650;font-variant-numeric:tabular-nums;line-height:1.25}.hrp-l small{display:block;font-weight:400;font-size:12.5px;color:var(--mut)}
.hrp-l .hrp-n{display:flex;gap:7px;font-size:14px;min-height:28px}.hrp-l .hrp-n i{flex:none;width:11px;height:11px;border-radius:50%}
.hrp-n.hrp-up i{background:var(--ms-short)}.hrp-n.hrp-dn i{background:var(--ms-long)}
.hrp-l .hrp-c0{display:block;min-height:0;border-bottom:1.5px dashed var(--mut);margin:3px 0 6px;padding:2px 0 6px;font-weight:650;text-align:right}
.ms .hrp details.hrp-z{border:0;padding:0;margin:0;background:none}
.ms .hrp-z>summary{display:flex;align-items:center;gap:9px;min-height:44px;padding:0;font-size:15px;font-weight:500;color:var(--acc,#4f46e5);cursor:pointer;list-style:none}
.hrp-z>summary::-webkit-details-marker{display:none}
.ms .hrp-z>summary:after{content:"";flex:none;width:7px;height:7px;border:solid currentColor;border-width:0 2px 2px 0;transform:rotate(45deg) translate(-2px,-2px);background:none}
.ms .hrp-z[open]>summary:after{transform:rotate(225deg) translate(-2px,-2px)}
.ms .hrp-z ul{list-style:none;margin:0 0 8px;padding:0}.ms .hrp-z li{border-top:1px solid var(--line);padding:9px 0;margin:0}.ms .hrp-z li,.ms .hrp-z p{font-size:15px;line-height:1.45;color:var(--mut)}
.hrp button:focus-visible,.hrp summary:focus-visible{outline:2px solid var(--acc,#4f46e5);outline-offset:2px}
.mk-b .hrp{border:0;padding:0;border-radius:0;margin-top:30px}@media(min-width:900px){.ms .hrp{padding:20px 22px}.ms .mk-b .hrp{padding:0}}
"""
JS = ("(function(){var r=document.getElementById('hrp-%s');if(!r)return;r.querySelectorAll('.hrp-b button').forEach(function(b){b.addEventListener('click',function(){"
      "r.querySelectorAll('.hrp-b button').forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});"
      "r.querySelectorAll('.hrp-c').forEach(function(c){c.hidden=c.dataset.c!==b.dataset.c})})})})();")
