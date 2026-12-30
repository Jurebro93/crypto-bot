"""Danas (28.12.2026., vlasnik: "da je makro naš fokus i veliki coinovi ... jednostavnost korisnosti i korisnost na prvom mjestu"): /pregled of the new look
(ui/ekran.py). One sentence of the day, Bitcoin's price and its last 24 hours, what the big coins did yesterday, the bets closed by force on a day that had many, how
far the price may go, the next date with the market's odds of a decision on the rate, one line about memecoins; all the rest of today's page stands under "Prikaži
sve", as it is.

    stranica(html, lang)    today's finished /pregled of this reader (his role, his language) -> (the new page, when its data is from)
    trziste(html, lang)     a finished view of /trziste with the same sentence in place of its own and the odds in Vijesti
    podaci(now)             everything the screen reads, each part on its own: a part without data is None and its block is missing

Stored rows only. It is worked out on every visit and needs no stored copy: the long rows of prices are kept by danstr and prognoza/ until their files change,
the rest is a few small reads. The conclusion of makrosit/zakljucak.py ("could go up", "could go down") is written on as before and stands nowhere here.
Both languages are written here. The numbers of the exchange carry no name, the licence credits stand once, at the foot.
29.12.: the bets closed by force (silom/) are for everybody; the odds are the one thing this file reads of ucenje/."""
import collections
import datetime as dt
import itertools
import re
import time

from makrosit import stanje as ST
from makrosit.tumac import price, usd
from projekti import dan as D, podaci as P
from ui import admstrip, danstr, ekran, prognozastr, silomstr
from ui.btcminuta import _local, novi_html as kartica, plural
from ui.html import esc
from ui.zakljucci import mnozina

N = "\u00a0"
IZVORI = {"hyperliquid", "coingecko"}      # whose numbers may stand on the new screens (makrosit/izvori.od)
KRAJ_S = 24 * 3600                         # an older price is no price any more
OKVIR = .06                                # the day's chart is so much of the price high: a calm day looks calm; a larger move stretches it and says so
VRH, DNO, VISINA = 18, 98, 110             # px of the chart: the highest and the lowest place of the line, the axis
RASPON = .07                               # the dots: at least so much on both sides of zero
SIRINA = 280                               # px of the picture on the narrowest phone (320), where the names must find their place
NAJMANJE = 5                               # fewer coins than this are no picture
MEME = 15                                  # so many of the 20 must have both prices
DANI = ("ponedjeljak", "utorak", "srijeda", "četvrtak", "petak", "subota", "nedjelja")

TX = {
    "hr": dict(
        naslov="Danas", ceka="Podaci o tržištu još se skupljaju.", nema="Cijene Bitcoina trenutačno nema.", u24="{x} u 24 sata", dani=("danas", "jučer"), u="{d} u {t}", oko="{d} oko {t}",
        sada="sada", dno="najniže {x}", vrh="najviše {x}",
        raspon_g="raspon grafa {x}, inače 6" + N + "%", opis="Bitcoin u zadnja 24 sata: od {a} do {b}, najniže {c}, najviše {d}.",
        coini="Bitcoin i {n} {c} {kad}", c=("veliki coin", "velika coina", "velikih coina"), svi="Svi", tocke="Svaka točka je jedan coin: lijevo pad, desno rast. Dodirni je za više.", sredina=("srednji od", "Srednji: pola je prošlo bolje, pola lošije."),
        sedam="Koliko daleko može za sedam dana", kraj="{i} {kad} na kraju dana: {x}", opis_r="Raspon za sedam dana: od {a} do {b}.",
        izvan=("Cijena je već iznad tog raspona. Novi računamo svako jutro.", "Cijena je već ispod tog raspona. Novi računamo svako jutro."),
        dolazi="Što dolazi", kalendar="Kalendar", fed="Odluka o kamati u SAD-u", cpi="Inflacija u SAD-u", posao="Objava o zaposlenosti u\u00a0SAD-u", kada="u {t}, {za}", za="za {n} {d}", sutra="sutra", isti="danas", d=("dan", "dana", "dana"),
        meme=("Jučer {g} {k} od {n} memecoina koje smo izmjerili.", ("je porastao", "su porasla", "je poraslo")), meme0="Jučer nije porastao nijedan od {n} memecoina koje smo izmjerili.",
        silom="Oklade zatvorene na silu", otvori="Otvori", trziste="Tržište daje <b>{n} od 100</b> da će kamata {sto}.", sto=dict(rast="porasti", isto="ostati ista", pad="pasti"), rub=("manje od 1", "više od 99"),
        brojke="Prikaži brojke", izgledi="To je cijena oklada, ne naša procjena. Da će porasti: {rast} od 100, da će ostati ista: {isto}, da će pasti: {pad}. U zadnja 24 sata tim se okladama trgovalo za {v}.",
        sve="Prikaži sve", slaze='Ostatak stranice se slaže: <a href="/pregled" onclick="location.reload();return false">učitaj ponovno</a> za koji trenutak.', pada="Ostatak stranice trenutačno nije dostupan.",
        dan="Dan se broji od ponoći do ponoći po svjetskom vremenu (UTC). Mjerenje, nije savjet.", od="podaci su od {t}"),
    "en": dict(
        naslov="Today", ceka="Market data is still being collected.", nema="There is no price of Bitcoin right now.", u24="{x} in 24 hours", dani=("today", "yesterday"), u="{d} {t}", oko="{d} ~{t}",
        sada="now", dno="lowest {x}", vrh="highest {x}",
        raspon_g="the chart spans {x}, usually 6%", opis="Bitcoin in the last 24 hours: from {a} to {b}, lowest {c}, highest {d}.",
        coini="Bitcoin and {n} {c} {kad}", c=("big coin", "big coins", "big coins"), svi="All", tocke="Each dot is a coin: fallers left, risers right. Tap for more.", sredina=("the middle one", "The middle one: half better, half worse."),
        sedam="How far it can go in seven days", kraj="{i} at the end of {kad}: {x}", opis_r="The range for seven days: from {a} to {b}.",
        izvan=("The price is already above that range. We work out a new one every morning.", "The price is already below that range. We work out a new one every morning."),
        dolazi="What comes next", kalendar="Calendar", fed="US interest rate decision", cpi="US inflation", posao="US jobs report", kada="at {t}, {za}", za="in {n} {d}", sutra="tomorrow", isti="today", d=("day", "days", "days"),
        meme=("{k} of the {n} memecoins we measured rose yesterday.", ("",) * 3), meme0="None of the {n} memecoins we measured rose yesterday.",
        silom="Bets closed by force", otvori="Open", trziste="The market sees <b>{n} chances in 100</b> that the rate will {sto}.", sto=dict(rast="rise", isto="stay the same", pad="fall"), rub=("less than 1", "over 99"),
        brojke="Show the numbers", izgledi="This is the price of bets, not our estimate. That it will rise: {rast} in 100, stay the same: {isto}, fall: {pad}. {v} of these bets were traded in the last 24 hours.",
        sve="Show all", slaze='The rest of the page is being prepared: <a href="/pregled" onclick="location.reload();return false">reload</a> in a moment.', pada="The rest of the page is not available right now.",
        dan="A day runs from midnight to midnight, world time (UTC). A measurement, not advice.", od="data from {t}"),
}
DALJE = '<svg viewBox="0 0 24 24" aria-hidden=true><path d="M9.500 5.500l6.500 6.500-6.500 6.500"/></svg>'

CSS = """<style>
.ds,.ds-sve{max-width:640px}.ds{--dolje:#c2302a;--blijedo:#8a93a5;font-size:16px;line-height:24px}.ds p{margin:0;text-wrap:pretty}.ds b{font-weight:600}
.ds h1,.ds-c b{font:600 28px/34px "Inter Display",Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;letter-spacing:-.018em}.ds h1{margin:8px 0;text-wrap:balance}
.ds h2{margin:0;padding:0;font-size:18px;line-height:24px;font-weight:600;letter-spacing:-.01em}.ds .ds-m{color:var(--mut)}.ds .ds-s{font-size:14px;line-height:20px}
.ds-h{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px;margin:30px 0 0}
.ds-h a{display:inline-flex;align-items:center;gap:2px;min-height:44px;font-weight:600;text-decoration:none;white-space:nowrap}
.ds-h svg,.ds-l svg,.ds-sve>summary svg,.ds-b svg{flex:none;width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
.ds-c{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 10px;margin-top:14px!important}.ds-c span{color:var(--mut)}.ds-c i{font-style:normal;font-weight:600;white-space:nowrap}
.ds-c .ds-up{color:var(--good-t)}.ds-c .ds-d{color:var(--dolje)}.ds-c .ds-u{color:var(--mut);font-weight:400}
.ds-g{position:relative;height:110px;margin:4px 6px 0 1px;touch-action:pan-y;font-size:12px;line-height:16px}
.ds-g svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}.ds-g path{fill:none;stroke:var(--fg);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.ds-g i{position:absolute;width:10px;height:10px;margin:-5px 0 0 -5px;border-radius:50%;background:var(--fg);box-shadow:0 0 0 2px var(--bg)}.ds-g i.ds-o{width:9px;height:9px;background:var(--bg);border:2px solid var(--fg)}
.ds-g b,.ds-g span{position:absolute;white-space:nowrap}.ds-g span{top:-4px;color:var(--mut)}.ds-g u{position:absolute;top:0;bottom:0;width:1px;background:var(--fg)}.ds-g u[hidden]{display:none}.ds-g:after{content:"";position:absolute;left:-1px;right:-6px;bottom:0;height:1px;background:var(--line)}
.ds-x{position:relative;display:flex;justify-content:space-between;font-size:12px;line-height:16px;color:var(--mut);padding-top:6px}.ds-x b{position:absolute;color:var(--fg);transform:translateX(-50%);white-space:nowrap}
.ds-t{display:block;box-sizing:content-box;margin:0 0 8px;padding-top:14px;overflow:visible;font-size:12px}.ds-t text{paint-order:stroke;stroke:var(--bg);stroke-width:3px}.ds-t a:hover circle{fill:var(--acc);fill-opacity:1}
.ds-r{position:relative;height:42px;margin:8px 6px 0;font-size:12px;line-height:16px}.ds-r:before{content:"";position:absolute;left:0;right:0;top:25px;height:12px;border:solid var(--fg);border-width:0 2px;background:linear-gradient(var(--blijedo),var(--blijedo)) center/100% 2px no-repeat}
.ds-r b{position:absolute;top:0;white-space:nowrap}.ds-r i{position:absolute;top:31px;width:13px;height:13px;margin:-6.500px;border-radius:50%;background:var(--fg);box-shadow:0 0 0 2px var(--bg)}
.ds-q{display:flex;justify-content:space-between;gap:12px;margin:2px 0 10px!important;font-size:14px;line-height:20px;color:var(--mut)}.ds-q b{color:var(--fg)}
.ds-i{margin:0 0 10px!important}.ds-n{margin-top:14px!important}
.ds-k{display:flex;gap:24px;padding:4px 0}.ds-k span{display:block}.ds-k~p{margin-top:8px}
.ds-b>summary{display:inline-flex;align-items:center;gap:2px;min-height:44px;padding:0;color:var(--acc);font-weight:600;cursor:pointer;list-style:none}.ds-b>summary::-webkit-details-marker{display:none}
.ds-b svg{transform:rotate(90deg)}.ds-b[open] svg{transform:rotate(-90deg)}
.vj-r .ds b{display:inline}.ms .vj .ds-b{border:0}.ms .vj .ds-b>summary{display:inline-flex;gap:2px;padding:0;color:var(--acc);font-size:16px;font-weight:600}.ms .vj .ds-b>summary:after{content:none}.vj-r .ds-b[open]{margin-bottom:10px}
.ds-l{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:56px;margin-top:30px;padding:10px 0;box-sizing:border-box;border-top:1px solid var(--line);color:var(--fg);text-decoration:none}.ds-l svg{color:var(--acc)}
main>.ds-sve{margin:30px 0 0;padding:0;border:solid var(--line);border-width:1px 0;border-radius:0;background:none}main>.ds:has(>.ds-l)+.ds-sve{margin-top:0}.ds-sve>summary{display:flex;align-items:center;justify-content:space-between;min-height:56px;padding:0;color:var(--acc);font-size:16px;line-height:24px;font-weight:600;list-style:none}
.ds-sve>summary::-webkit-details-marker{display:none}.ds-sve>summary svg{transform:rotate(90deg);transition:transform .18s cubic-bezier(.2,.8,.2,1)}.ds-sve[open]>summary svg{transform:rotate(-90deg)}
.ds-f{margin-top:24px!important}.ds .lt-src{font-size:14px!important;line-height:20px;margin:0!important}.ds .lt-src a{display:inline-flex;align-items:center;min-height:44px}
.ds .zns-c{margin-top:4px;color:var(--mut);font-size:14px;line-height:20px}.ds .zns-c a{padding:14px 0}.ds .pg-open{font-size:16px;line-height:22px;margin:4px 0 14px}
.ds a:focus-visible,.ds-sve>summary:focus-visible{outline:2px solid var(--acc);outline-offset:3px;border-radius:6px}
@media(max-width:1000px){main:has(>.ds>.ds-2){padding-top:4px}}@media(prefers-reduced-motion:reduce){.ds-sve>summary svg{transition:none}}
@media(min-width:1001px){.ds,.ds-sve{max-width:1080px}.ds-2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:72px}.ds-2 .ds-h{margin-top:12px}.ds-2+.ds-2{margin-top:36px}}
</style>"""
# a finger on the day's chart: the price and the time of that moment stand in place of today's, in a row that keeps its height; lifted, they come back. A tap beside the
# dots and their names opens the nearest of them: every one of them is a target of 44 px, also Bitcoin's
JS = ('<script>(function(){var g=document.querySelector(".ds-g"),b=document.querySelector(".ds-c b"),c=document.querySelector(".ds-c i");'
      'if(g&&b&&c){var u=g.querySelector("u"),i=g.querySelector("i"),n=g.dataset.n.split(";").map(function(r){return r.split("|")}),a=[b.textContent,c.textContent,c.className,i.style.cssText];'
      'var f=function(e){var q=g.getBoundingClientRect(),x=100*(e.clientX-q.left)/q.width,m=n.reduce(function(s,r){return Math.abs(r[0]-x)<Math.abs(s[0]-x)?r:s});'
      'b.parentNode.style.minHeight=b.parentNode.offsetHeight+"px";u.hidden=false;u.style.left=i.style.left=m[0]+"%";i.style.top=m[1]+"px";b.textContent=m[2];c.className="ds-u";c.textContent=m[3]},'
      'o=function(){u.hidden=true;b.textContent=a[0];c.textContent=a[1];c.className=a[2];i.style.cssText=a[3]};'
      'g.addEventListener("pointerdown",f);g.addEventListener("pointermove",f);["pointerleave","pointercancel","pointerup"].forEach(function(t){g.addEventListener(t,o)})}'
      'var t=document.querySelector(".ds-t");if(t)t.addEventListener("click",function(e){if(e.target.closest("a"))return;var k=null,d=17.1;t.querySelectorAll("a>*").forEach(function(o){'
      'var q=o.getBoundingClientRect(),r=Math.hypot(Math.max(q.left-e.clientX,0,e.clientX-q.right),Math.max(q.top-e.clientY,0,e.clientY-q.bottom));if(r<d){d=r;k=o.parentNode}});'
      'if(k)location.href=k.getAttribute("href")})})()</script>')


# ---------- what the screen reads ---------------------------------------------------------------------------------------------

def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # noqa: BLE001 - one part never takes the screen down
        print(f"danas: {fn.__name__}: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _bitcoin(now, kad=None):
    """{"ts", "px", "chg": the change in 24 hours, "tocke": [(moment, price)] of them, "dno", "vrh": their lowest and highest price, "put": what makrosit/stanje.py hears
    of the way between (the sudden move of the report, else the way to the farthest price), "kraj": (moment, price) of the farthest one, on a day that was not calm a
    point of the line with a name of its own, else None, "staro"} from the stored hourly report, the newest or the one of the moment `kad`. The closes of the hours alone
    miss the bottom of a crash."""
    from makrosit import btcminuta, izvori
    d = btcminuta.load(mjesto="app", kad=kad)
    if not d or not set(izvori.od("btcminuta", d)) <= IZVORI or now - d["ts"] >= KRAJ_S:
        return None
    ts, prije, mv, kraj = d["ts"], d["price"] / (1 + d["chg24"]), d.get("mv"), None
    dalje = max(d["lo24"], d["hi24"], key=lambda x: abs(x[1] / prije - 1)) if d.get("lo24") else None      # a report from before 29.12. does not know it
    put = (mv["p0"], mv["p1"], True) if mv else dalje and (prije, dalje[1], False)
    t = {ts - 86400: prije, **{min(h + 3600, ts): c for h, c in d["pts"] if c}, ts: d["price"]}
    if dalje and not ST.tiho(put):
        kraj = min(dalje[0] + 1800, (dalje[0] + ts) // 2), dalje[1]      # inside its hour; in the one that still runs, before now
        t[kraj[0]] = kraj[1]
    lo, hi = (d[k][1] if d.get(k) else d["price"] for k in ("lo24", "hi24"))
    return {"ts": ts, "px": d["price"], "chg": d["chg24"], "tocke": sorted(t.items()), "dno": lo, "vrh": hi, "put": put, "kraj": kraj, "staro": now - ts >= ekran.STARO_S}


def _jucer(now):
    return (dt.date.fromisoformat(P.dan_zg(now)) - dt.timedelta(days=1)).isoformat()


def _kraj(dan):
    """The moment a UTC day ended."""
    return (dt.date.fromisoformat(dan).toordinal() - dt.date(1970, 1, 1).toordinal() + 1) * P.D


def _tablica(now):
    """The finished days (danstr._racun) with the way of Bitcoin's price inside yesterday, from the report of its midnight, as makrosit/stanje.py hears of it: Danas and
    Coini tell of that day from this one table."""
    T, kraj = danstr._racun(now), _kraj(_jucer(now))
    b = T and _safe(_bitcoin, kraj, kraj)
    return {**T, "put": (*b["put"], b["dno"], b["vrh"])} if b and b["put"] and b["dno"] < b["vrh"] else T      # a report from before 29.12. does not know those two


def _dan(T, now):
    """The last finished day as projekti/dan.trziste() gives it. While too few coins have a price for a middle one, the same without it: the dots of those that have."""
    x = D.trziste(T)
    if not x and T:
        r = T["r"]
        i = next((i for i in range(len(T["dani"]) - 1, -1, -1) if r[D.BTC][i] is not None and sum(v[i] is not None for v in r.values()) > NAJMANJE), None)
        svi = {} if i is None else {k: v[i] for k, v in r.items() if v[i] is not None}
        x = svi and {"dan": T["dani"][i], "btc": svi[D.BTC], "srednji": None, "n": len(svi) - 1, "svi": svi}
    return x if x and (dt.date.fromisoformat(P.dan_zg(now)) - dt.date.fromisoformat(x["dan"])).days <= danstr.KASNI_D else None


def _raspon(now, id=D.BTC):
    from prognoza import podaci as F
    d = F.citaj(now)
    r = d and 7 in prognozastr._vidljivi(d) and d["rasponi"].get(id, {}).get(7)
    return (d, r) if r else None


def _datum(now):
    from makrosit import vijesti
    return next((r for r in vijesti.sljedeci(now) if r["ts"] > now), None)


def _meme(now):
    from kvaliteta import top20
    k, n = top20.porasli(dt.date.fromisoformat(_jucer(now)).toordinal() - dt.date(1970, 1, 1).toordinal())
    return (k, n) if n >= MEME else None


def _izgledi(now):
    """What the market gives for the next decision on the rate (ucenje/podaci.py), "kad" = its moment in our calendar; None without it, or when the two speak of different days."""
    from makrosit import izvori, vijesti
    from ucenje.podaci import sljedeca_odluka
    r, x = next((r for r in vijesti.sljedeci(now) if r["ts"] > now and r["vrsta"] == "fed"), None), izvori.smije(("hyperliquid",), "app") and sljedeca_odluka(now)[0]
    return {**x, "kad": r["ts"]} if r and x and x["dan"] == time.strftime("%Y-%m-%d", time.gmtime(r["ts"])) else None


def _silom(btc):
    """What is stored of the bets closed by force, {} while silom/config.json keeps them off."""
    return silomstr.podaci_za({"btc": {"price": btc and btc["px"]}})


def podaci(now=None):
    now = now or time.time()
    btc, T = _safe(_bitcoin, now), _safe(_tablica, now)
    r = None if not btc or btc["staro"] else btc["chg"]
    return {"now": now, "btc": btc, "dan": _safe(_dan, T, now), "raspon": _safe(_raspon, now), "datum": _safe(_datum, now), "meme": _safe(_meme, now),
            "silom": _safe(_silom, btc), "izgledi": _safe(_izgledi, now),
            "stanje": _safe(ST.stanje, r, T, _jucer(now), now % 86400 / 3600, {j: prognozastr._imena(j) for j in TX}, btc and btc["put"])}


# ---------- numbers and moments -----------------------------------------------------------------------------------------------

def _usd(x, lang):
    return price(x, lang).replace(" ", N)


def _sat(ts, lang):
    d = _local(ts, lang)
    return f"{d.hour}:{d.minute:02d}" + ("" if lang == "hr" else " UTC")


def _dm(d, lang):
    return f"{d.day}.{N}{d.month}." if lang == "hr" else f"{d:%b}{N}{d.day}"


def _trenutak(ts, lang):
    """"petak 4. 12. u 8:00" / "Friday, Dec 4, 7:00 UTC"."""
    d = _local(ts, lang)
    return f"{DANI[d.weekday()]} {_dm(d, lang)} u {_sat(ts, lang)}" if lang == "hr" else f"{d:%A}, {_dm(d, lang)}, {_sat(ts, lang)}"


def od(ts, lang):
    """What the top bar says of old data: "podaci su od 28. 12. u 19:18"."""
    return TX[lang]["od"].format(t=f"{_dm(_local(ts, lang), lang)} u {_sat(ts, lang)}" if lang == "hr" else f"{_dm(_local(ts, lang), lang)}, {_sat(ts, lang)}")


def _kad(dan, d, lang):
    """The name of a finished day: "jučer", else its date."""
    return TX[lang]["dani"][1] if dan == _jucer(d["now"]) else _dm(dt.date.fromisoformat(dan), lang)


def _kada(ts, now, lang, kako="u"):
    """A moment as its reader calls it at `now`: "jučer u 8:00", an older one and with now=None every one by its date; kako="oko": only its hour is known. The top
    bar says the zone."""
    d, t = _local(ts, lang), TX[lang]
    n = (_local(now, lang).date() - d.date()).days if now else None
    return t[kako].format(d=t["dani"][n] if n in (0, 1) else _dm(d, lang) + ("," if lang == "en" else ""), t=_sat(ts, lang).removesuffix(" UTC"))


# ---------- the blocks --------------------------------------------------------------------------------------------------------

def recenica(d, lang):
    s = d["stanje"]
    return f"<h1>{esc(s[lang][0])}</h1><p class=ds-m>{esc(s[lang][1])}</p>" if s else ""


def _naslov(t, veza="", href=""):
    return f"<div class=ds-h><h2 class=nosec>{esc(t)}</h2>" + (f'<a href="{href}">{esc(veza)}{DALJE}</a>' if veza else "") + "</div>"


def _cijena(d, lang):
    """The price, its change and the line of the last 24 hours. Old data has the date at both ends, as in the top bar."""
    b, t = d["btc"], TX[lang]
    if not b:
        return ""
    x0, x1, cijene = b["ts"] - 86400, b["ts"], [p for _t, p in b["tocke"]]
    lo, hi = min(cijene), max(cijene)
    pola = max(OKVIR / 2, (hi - lo) / (hi + lo) * 1.08)
    vrh, dno = (hi + lo) / 2 * (1 + pola), (hi + lo) / 2 * (1 - pola)
    x, y = lambda s: 100 * (s - x0) / (x1 - x0), lambda p: VRH + (DNO - VRH) * (vrh - p) / (vrh - dno)   # noqa: E731
    pts = [(x(s), y(p), p, s) for s, p in b["tocke"]]
    ime, natpis, kraj, now = "", "", b["kraj"], None if b["staro"] else d["now"]
    iznad = dolje = b["chg"] < 0
    uz = kraj and x(kraj[0]) < 25                      # the farthest price stands near the first one: with two names, each on its side of the line
    if not ST.tiho(b["put"]):                          # a calm day has no names on its line
        blizu = [q for px, q, _p, _s in pts if px <= 20]
        pod = max(blizu) + 21 <= VISINA                # under the line only where it stays off the axis
        iznad = kraj[1] < pts[0][2] if uz else dolje or not pod
        if iznad or pod:
            ime = f"<b style='left:0;{f'bottom:{VISINA - min(blizu) + 5:.0f}px' if iznad else f'top:{max(blizu) + 5:.0f}px'}'>{_usd(pts[0][2], lang)}</b>"
    if kraj:
        kx, naziv = x(kraj[0]), t["dno" if kraj[1] < pts[0][2] else "vrh"].format(x=_usd(kraj[1], lang))
        ime += f"<i class=ds-o style='left:{kx:.1f}%;top:{y(kraj[1]):.1f}px'></i>" if kx < 97 else ""      # beside the dot of now there is no room for one
        natpis = f"<b style='left:clamp({147 if lang == 'en' and now else 138}px,{kx:.0f}%,100% - {84 if now else 138}px)'>{esc(naziv)}</b>"      # clear of its neighbours
    if round(200 * pola) > round(100 * OKVIR):          # as the reader sees them: "6 %, usually 6 %" says nothing
        ime += f"<span style='{'right' if iznad or dolje or uz else 'left'}:0'>{esc(t['raspon_g'].format(x=prognozastr.posto(2 * pola, lang, False)))}</span>"
    niz = ";".join(f"{px:.1f}|{q:.1f}|{_usd(p, lang)}|{_kada(s, now, lang, 'oko' if (s, p) == kraj else 'u')}" for px, q, p, s in pts)
    opis = t["opis"].format(a=_usd(cijene[0], lang), b=_usd(cijene[-1], lang), c=_usd(min(lo, b["dno"]), lang), d=_usd(max(hi, b["vrh"]), lang))
    znak = "ds-u" if abs(b["chg"]) < danstr.NISTA else "ds-d" if dolje else "ds-up"
    return (f"<p class=ds-c><span>Bitcoin</span><b>{_usd(b['px'], lang)}</b><i class={znak}>{esc(t['u24'].format(x=danstr._z(b['chg'], lang)))}</i></p>"
            f'<div class=ds-g role=img aria-label="{esc(opis)}" data-n="{esc(niz)}"><svg viewBox="0 0 100 {VISINA}" preserveAspectRatio=none aria-hidden=true>'
            f'<path vector-effect=non-scaling-stroke d="M{"L".join(f"{px:.2f} {q:.1f}" for px, q, _p, _s in pts)}"/></svg><u hidden></u>'
            f"<i style='left:100%;top:{pts[-1][1]:.1f}px'></i>{ime}</div>"
            f"<p class=ds-x><span>{esc(_kada(x0, now, lang))}</span>{natpis}<span>{esc(t['sada'] if now else _kada(x1, now, lang))}</span></p>")


GDJE = (("middle", 0, 0), ("end", 5, 1), ("start", -5, 1), ("end", -10, 2), ("start", 10, 2))      # text-anchor and px from the dot: three above it, two beside it; the last
Ime = collections.namedtuple("Ime", "a b y crta x dx sidro")                                      # number says which is taken first


def _mjesto(i, gdje, mjesta, ime, nula, ima, r):
    """Where the name of one dot stands so that it covers nothing: Ime(its left and right edge and the height of the number under it, px of the narrowest phone; does a line
    lead from it down to the dot; x in percent, dx, text-anchor), None without such a place. ima: the names that stand already, r: the radius of a dot. On a wider screen dots
    only move apart."""
    (na, y), (sidro, dx, _red) = mjesta[i], GDJE[gdje]
    x, w, dx = na * SIRINA / 100, max(47, 2 + 7 * len(ime)), round(dx * r / danstr.TOCKA)      # the number is as wide as a short name
    a = x + dx - w * {"start": 0, "middle": .5, "end": 1}[sidro]
    if not gdje and not 0 <= a <= SIRINA - w:                              # at an edge it goes along it
        na, sidro, a = (0, "start", 0) if a < 0 else (100, "end", SIRINA - w)
    b, tocke = a + w, [(p * SIRINA / 100, q) for k, (p, q) in mjesta.items() if k != i]
    if a < 0 or b > SIRINA:
        return None
    ispod, drugi = [q for p, q in tocke if a - r - 3.5 < p < b + r + 3.5], [v for v in ima if a < v.b + 6 and v.a < b + 6]
    if gdje > 2:
        v, crta = y - 4.5, False
        smeta = a - 3 < nula < b + 3 or any(v - r - 3.5 < q < v + r + 27.5 for q in ispod) or any(abs(v - d.y) < 30 for d in drugi)
    else:
        v = max(max([y, *ispod]) + r + 6, *(d.y + 32 for d in drugi), 0)
        crta = v > y + r + 9
        smeta = crta and (any(abs(p - x) < r + 2.5 and q > y for p, q in tocke) or any(d.a - 2 < x < d.b + 2 and d.y > y for d in ima))
    return None if smeta else Ime(a, b, v, crta, na, dx, sidro)


def _imena_na_slici(svi, red, imena, r):
    """(the places of all dots, the scale, its ends, {id: Ime}): the names of the first coin of `red` and of the next one there is room for beside it. Both dots lie on top
    of their neighbours, so that a line reaches them."""
    for drugi in (*red[1:8], None):
        par = [i for i in (red[0], drugi) if i]
        mjesta, m, granice = danstr._mjesta(svi, par, RASPON, r)
        for gdje in sorted(itertools.product(range(len(GDJE)), repeat=len(par)), key=lambda g: sum(GDJE[k][2] for k in g)):
            for redom in (par, par[::-1]):                                 # the one that stands first is the lower one
                ima = {}
                for i in redom:
                    v = _mjesto(i, gdje[par.index(i)], mjesta, imena.get(i, i), m(0) * SIRINA / 100, list(ima.values()), r)
                    if not v:
                        break
                    ima[i] = v
                else:
                    return mjesta, m, granice, ima
    return mjesta, m, granice, {}


def _coini(d, lang, r=danstr.TOCKA, svi_na="/projekti"):
    """Every big coin of the day as a dot at its change, Bitcoin dark, two by name: the farthest from the middle, on a calm day first those it was an unusual one
    for. A dot and its name are the link to its page. r: the radius of a dot; svi_na: where all of them are, "" on that page itself."""
    x, t = d["dan"], TX[lang]
    if not x:
        return ""
    svi, imena, neobicni = x["svi"], prognozastr._imena(lang), (d["stanje"] or {}).get("neobicni", ())
    sredina, ostali = sorted(svi.values())[len(svi) // 2], [i for i in svi if i != D.BTC]
    red = sorted(ostali, key=lambda i: (i not in neobicni, -abs(svi[i] - sredina)))
    mjesta, m, (lo, hi), ime = _imena_na_slici(svi, red, imena, r)
    vrh = max(*(b + r + 3.5 for _a, b in mjesta.values()), *(v.y + 28 for v in ime.values()))

    def tekst(a, y, s, jako=True, sidro=None, dx=0):
        if not sidro:
            a, sidro = (0, "start") if a < 12 else (100, "end") if a > 88 else (a, "middle")
        return (f'<text x="{a:.1f}%" y="{vrh - y:.0f}"{f" dx={dx}" if dx else ""} text-anchor={sidro} {"font-weight=600 fill=" if jako else "fill="}'
                f'"var(--{"fg" if jako else "mut"})">{esc(s)}</text>')

    def tocka(i):
        a, y = mjesta[i]
        c = f'<circle cx="{a:.1f}%" cy="{vrh - y:.1f}" r={r + .5}{" fill=var(--fg)" if i == D.BTC else ""}><title>{esc(imena.get(i, i))} {danstr._z(svi[i], lang)}</title></circle>'
        if i in ime:
            v = ime[i]
            c += tekst(v.x, v.y + 15, imena.get(i, i), True, v.sidro, v.dx) + tekst(v.x, v.y, danstr._z(svi[i], lang), False, v.sidro, v.dx)
        elif i == D.BTC:
            c += tekst(a, -40, f"Bitcoin {danstr._z(x['btc'], lang)}")
        return f'<a href="{"/trziste" if i == D.BTC else f"/projekti/{i}"}" tabindex=-1>{c}</a>'
    crta = lambda a, y1, y2, boja: f'<line x1="{a:.1f}%" x2="{a:.1f}%" y1="{vrh - y1:.0f}" y2="{vrh - y2:.0f}" stroke="var(--{boja})"/>'   # noqa: E731
    (bx, by), nula = mjesta[D.BTC], m(0)
    do = min([vrh - 6, *(v.y - 5 for v in ime.values() if v.a - 3 < nula * SIRINA / 100 < v.b + 3)])          # the line of zero ends under a name
    out = f'<line x1=0 x2="100%" y1="{vrh:.0f}" y2="{vrh:.0f}" stroke="var(--line)"/>' + crta(nula, do, -5, "line2")
    korak = next((k for k in (.05, .1, .2, .5, 1, 2, 5) if hi - lo <= 4 * k), 10)
    blizu = abs(nula - bx) <= 9                        # the line to Bitcoin's name goes through this row: zero steps aside, any other number stays out
    out += tekst(nula, -18, "0", False, ("end" if bx >= nula else "start") if blizu else "middle", (-5 if bx >= nula else 5) if blizu else 0)
    for v in (korak * n for n in range(int(lo // korak), int(hi // korak) + 2) if n):
        if lo <= v <= hi and abs(m(v) - bx) > 9:
            out += tekst(m(v), -18, prognozastr.posto(v, lang), False, "middle")
    out += "".join(crta(mjesta[i][0], v.y - 3, mjesta[i][1] + r + 1.5, "line2") for i, v in ime.items() if v.crta) + crta(bx, by, -26, "fg")
    out += '<g fill="var(--blijedo)">' + "".join(tocka(i) for i in (*(i for i in ostali if i not in ime), D.BTC, *ime)) + "</g>"
    n = x["n"]
    naslov = t["coini"].format(n=n, c=mnozina(n, *t["c"]), kad=_kad(x["dan"], d, lang))
    rijec, sto_je = t["sredina"]                       # said where the line under the sentence of the day has used the word
    pod = t["tocke"] + (f" {sto_je}" if rijec in (d["stanje"] or {}).get(lang, ("", ""))[1] else "")
    opis = "; ".join(f"{imena.get(i, i)} {danstr._z(svi[i], lang)}" for i in (D.BTC, *ime))
    return (_naslov(naslov, svi_na and t["svi"], svi_na) + f'<svg class=ds-t width="100%" height="{vrh + 46:.0f}" role=img aria-label="{esc(naslov)}: {esc(opis)}">{out}</svg>'
            f"<p class='ds-s ds-m'>{esc(pod)}</p>")


def _daleko(d, lang, ime="Bitcoin", px_=_usd):
    """The range of seven days of the coin `ime`; px_ writes the price it starts from."""
    if not d["raspon"]:
        return ""
    f, r = d["raspon"]
    t, z = TX[lang], lambda x: prognozastr.cijena(x, lang)   # noqa: E731
    sredina = 100 * (r["px"] - r["lo"]) / (r["hi"] - r["lo"])
    dan = (dt.date(1970, 1, 1) + dt.timedelta(days=r["dan"])).isoformat()
    kraj = t["kraj"].format(i=ime, kad=_kad(dan, d, lang), x=px_(r["px"], lang))
    a, b = (prognozastr.posto(r[k] / r["px"] - 1, lang) for k in ("lo", "hi"))
    px, (lo, hi) = d["btc"] and d["btc"]["px"], (float(f"{r[k]:.3g}") for k in ("lo", "hi"))      # as prognozastr.cijena() writes them: what the reader compares
    izvan = px and (px < lo or px > hi) and t["izvan"][px < lo]
    return (_naslov(t["sedam"]) + f'<div class=ds-r role=img aria-label="{esc(t["opis_r"].format(a=z(r["lo"]), b=z(r["hi"])))}"><b style="left:{sredina:.0f}%;transform:translateX(-{sredina:.0f}%)">'
            f'{esc(kraj)}</b><i style="left:{sredina:.1f}%"></i></div><p class=ds-q><span><b>{esc(z(r["lo"]))}</b> {a}</span><span>{b} <b>{esc(z(r["hi"]))}</b></span></p>'
            + (f"<p class=ds-i>{esc(izvan)}</p>" if izvan else "") +
            f"<p class='ds-s ds-m'>{esc(prognozastr.TX[lang]['smjer'])} {esc(prognozastr._koliko(f, 7, lang))}</p>")


def _na_silu(d, lang):
    """The bets closed by force yesterday, on a day with a large hour. The rest stands in Makro, in the row it leads to."""
    s, t = silomstr.danas(lang, d.get("silom") or {}, _jucer(d["now"])), TX[lang]
    return _naslov(t["silom"], t["otvori"], "/trziste?v=makro#g-likv") + f"<p>{s}</p>" if s else ""


def izgledi(x, lang):
    """The market's odds of the next decision on the rate: the likeliest of the three, all three closed under it. Never a link to a place to bet."""
    t = TX[lang]
    n = {k: round(100 * x[k]) for k in ("rast", "isto", "pad")}
    n = {k: t["rub"][p > 50] if p in (0, 100) else p for k, p in n.items()}              # nobody is sure: never 0 and never 100
    k = max(n, key=lambda k: x[k])
    return (f"<p>{t['trziste'].format(n=n[k], sto=t['sto'][k])}</p><details class=ds-b><summary>{esc(t['brojke'])}{DALJE}</summary>"
            f"<p class='ds-s ds-m'>{esc(t['izgledi'].format(**n, v=usd(x['promet'], lang).replace(' ', N)))}</p></details>")


def _dolazi(d, lang):
    r, t = d["datum"], TX[lang]
    if not r:
        return ""
    x = _local(r["ts"], lang)
    n = (x.date() - _local(d["now"], lang).date()).days
    za = t["isti"] if n <= 0 else t["sutra"] if n == 1 else t["za"].format(n=n, d=plural(n, t["d"], lang))
    dan = DANI[x.weekday()] if lang == "hr" else f"{x:%A}"
    return (_naslov(t["dolazi"], t["kalendar"], "/trziste?v=vijesti") + f"<div class=ds-k><span><b>{_dm(x, lang)}</b><span class='ds-s ds-m'>{dan}</span></span>"
            f"<span><b>{esc(t[r['vrsta']])}</b><span class='ds-s ds-m'>{esc(t['kada'].format(t=_sat(r['ts'], lang), za=za))}</span></span></div>"
            + (izgledi(d["izgledi"], lang) if r["vrsta"] == "fed" and d.get("izgledi") else ""))


def _memecoini(d, lang):
    if not d["meme"]:
        return ""
    (k, n), t = d["meme"], TX[lang]
    s = t["meme"][0].format(g=mnozina(k, *t["meme"][1]), k=k, n=n) if k else t["meme0"].format(n=n)
    return f'<a class=ds-l href="/tokens"><span>{esc(s)}</span>{DALJE}</a>'


def vrh(d, lang):
    """The screen above the fold of "Prikaži sve": the sentence and the price, then what there is, two and two side by side on a wide screen. Without a price of Bitcoin
    one short line says so, and the next block moves up to it."""
    blok, t = lambda f: _safe(f, d, lang) or "", TX[lang]   # noqa: E731
    cijena, ostalo = blok(_cijena), [b for b in map(blok, (_coini, _na_silu, _daleko, _dolazi)) if b]
    ima = cijena or d["dan"] or d["raspon"]
    if ima and not cijena:
        cijena = f"<p class='ds-m ds-n'>{esc(t['nema'])}</p>" + "".join(ostalo[:1])
        ostalo = ostalo[1:]
    glava = blok(recenica) or (f'<h1 style="position:absolute;clip-path:inset(50%)">{t["naslov"]}</h1>' if ima else f"<h1>{t['ceka']}</h1>")
    polja = [glava + cijena, *ostalo]
    return "".join(f"<div class=ds-2>{''.join(f'<div>{p}</div>' for p in polja[k:k + 2])}</div>" for k in range(0, len(polja), 2)) + blok(_memecoini)


# ---------- the page ----------------------------------------------------------------------------------------------------------

OTVORENO = re.compile(r"<!--pg-open-->.*?<!--/pg-open-->", re.S)


def ostatak(html):
    """What stands on today's page under the line of open real money, without what the new screen says itself: the conclusion with its arrow, the state of the market
    and the second "Prikaži sve"; and without the licence credit, which stands once at the foot. "" when there is no finished page of today's look yet."""
    m, kraj = OTVORENO.search(html), html.rfind("</main>")
    if not m or "<div class=\"ms-page pg\">" not in html[:m.start()]:
        return ""
    s = admstrip.strip(html[m.end():kraj], "zk")
    i = s.find("pg-trziste")
    a, b = s.rfind("<section class=pg-trio>", 0, max(i, 0)), s.find("</section>", i)
    s = s[:a] + s[b + len("</section>"):] if 0 <= a < b else s
    s = re.sub(r"<details class=pg-sve .*?</summary>", "", s, count=1, flags=re.S).replace("</details><p class=pg-disc>", "<p class=pg-disc>", 1)
    return re.sub(r"<p class=lt-src\b.*?</p>", "", s, flags=re.S)


def stranica(html, lang, now=None, napomena="", pada=False):
    """napomena: how old the stored page is whose rest stands under "Prikaži sve" (run_ui.age_note), "" while it is new. Without such a page one line stands in place of the
    fold; pada: it could not be made."""
    from ui import pocetna
    from ui.makrosit import cg_credit
    d, t, m = podaci(now), TX[lang], OTVORENO.search(html)
    sve = ostatak(html)
    if sve:                                            # it brings its own closing tag of the page's frame
        sve = _safe(kartica, sve, lang, now) or sve
        sve = f'<details class=ds-sve><summary>{t["sve"]}{DALJE}</summary><div class="ms-page pg">{napomena}{sve}</details>'
    else:
        sve = f"<div class=ds><p class='ds-m ds-n'>{t['pada' if pada else 'slaze']}</p></div>"
    b, gore = d["btc"], vrh(d, lang)
    zahvale = (cg_credit(lang) if d["dan"] or d["raspon"] else "") + (silomstr.potpis(lang, d["silom"]) if t["silom"] in gore else "")
    tijelo = (f"{pocetna.PG_CSS}{CSS}<div class=ds>{m[0] if m else ''}{gore}</div>{sve}"
              f"<div class=ds><p class='ds-s ds-m ds-f'>{esc(t['dan'])}</p>{zahvale}</div>{JS}")
    i, k = html.index("<main>") + len("<main>"), html.rindex("</main>")
    j = html.index("</div>", html.index("<div id=pglab", i)) + len("</div>")       # the arrow up and the words of the long tables stay in front
    html = html[:j] + tijelo + html[k:]
    html = re.sub(r'<meta http-equiv="refresh"[^>]*>', "", re.sub(r"<title>.*?(?= · )", f"<title>{t['naslov']}", html, count=1), count=1)
    return html, b and ((od if b["staro"] else _trenutak)(b["ts"], lang), b["staro"])


def trziste(html, lang, now=None):
    """The views of /trziste: the one sentence where they had one of their own (none, when there is none), with the licence credit of the daily prices it is counted from
    at the foot, unless the view has one in sight; in Vijesti the odds under the next decision on the rate; and no word about an opinion on the first screen."""
    from ui import vijestistr
    from ui.makrosit import cg_credit
    for t in prognozastr.TX.values():
        html = html.replace(" " + t["pocetna"], "")
    now = now or time.time()
    d = _safe(podaci, now) or {}
    html = _safe(kartica, html, lang, now) or html
    s, x, zahvale = d.get("stanje"), d.get("izgledi"), ""
    i, k = html.find("<section class=ms-sum"), html.find("<p class=mk-u>")
    if i >= 0:
        j = html.index("</section>", i) + len("</section>")
        html = html[:i] + (f"<div class=ds style='margin-bottom:20px'>{recenica(d, lang)}</div>".replace("h1>", "h2>") if s else "") + html[j:]
    elif k >= 0:                                       # "Tržište sada: <b>...</b>. Dodirni redak ..."
        j = html.index("</p>", k)
        html = html[:k] + "<p class=mk-u>" + (f"<b>{esc(s[lang][0])}</b> " if s else "") + html[k:j].rpartition("</b>. ")[2].removeprefix("<p class=mk-u>") + html[j:]
    cg = cg_credit(lang)
    if s and k >= 0:                                   # the one credit of Makro may stand in a closed row
        html = html.replace(cg, "")
    if s and (i >= 0 or k >= 0) and "<p class=lt-src" not in html:
        zahvale = cg
    for kada in (vijestistr.full_when(x["kad"], lang), vijestistr._date_words(x["kad"], now, lang)) if x else ():       # by its date, else "danas": the page can be some minutes old
        i = html.find(f"<li><b>{esc(vijestistr.T[lang]['fed'])}</b><p class=vj-w>{esc(kada)}")
        if i >= 0:
            j = html.index("</p>", i) + len("</p>")
            html = f"{html[:j]}<div class=ds>{izgledi(x, lang)}</div>{html[j:]}"
            break
    if zahvale:
        glavni, kraj, ostalo = html.rpartition("</main>")
        html = (glavni or ostalo) + f"<div class=ds>{zahvale}</div>" + kraj + (ostalo if glavni else "")
    return html.replace("<main>", "<main>" + CSS, 1) if "<div class=ds" in html else html
