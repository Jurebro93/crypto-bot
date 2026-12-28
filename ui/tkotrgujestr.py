"""Who trades a token, in the app (25.12.): the one place where a page reads kvaliteta/tkotrguje.py.

    blok(mint, now, ...)  the block of the token page: (html, is there a number)
    za_popis(mints, now)  {mint: (share in % or None, words)} for the list "Najveći", {} without enough readings

Two bars that are never added together: ordinary people (Jupiter's estimate) and, only for a jump we read well enough,
the groups of wallets. Every number is called an estimate; no limit, no formula, no address, and never a word that says fake:
trading that evens out prices is done by programs on healthy tokens too. Both languages are written here (translate=no).
Display only: nothing that trades reads this module (tests/test_tkotrguje_offline.py)."""
import time

from kvaliteta import tkotrguje as K
from ui import redak as R
from ui.html import esc

# checked for colour blindness; none is the colour of the first bar, which counts something else
BOJE = {K.BOT: "#eb6834", K.AKTIVNI: "#1baf7a", K.POVREMENI: "#eda100", K.DUGOROCNI: "#d9619c"}
T = {
    "hr": {
        "naslov": "Tko trguje ovim tokenom",
        "ljudi": "Obični ljudi: {x} prometa (procjena)",
        "ostalo": "Ostalo ne znamo točno. Tu su botovi, ali i trgovci koji izjednačuju cijene.",
        "manje": "To je manje nego kod većine tokena koje mjerimo.", "slicno": "To je slično kao kod većine tokena koje mjerimo.",
        "vise": "To je više nego kod većine tokena koje mjerimo.",
        "nizak": "Nizak udio je čest kod velikih memova. Važna je usporedba među tokenima.",
        "izvor": "Mjereno: {r}.", "r0": "zadnja 24 h", "r7": "zadnjih 7 dana", "rn": "{n} od zadnjih 7 dana", "crta": " Crtica je sredina svih koje mjerimo.",
        "nema": "Ne znamo tko trguje ovim tokenom.", "malo": "Premalo se trguje za procjenu.",
        "skok": "Novčanici u skoku {d} (procjena)", "procitano": "Pročitali smo {x} prometa tog skoka. Što nismo pročitali, piše pod „Ne znamo”.",
        "drugo": "Ovo je drugo mjerenje i ne zbraja se s gornjim.",
        "bez_b": "Koji su novčanici botovi, za ovaj token ne znamo.",
        K.BOT: "Izgleda kao bot", K.AKTIVNI: "Aktivni trgovac", K.POVREMENI: "Povremeni kupac", K.DUGOROCNI: "Dugoročni vlasnik",
        K.NE_ZNAMO: "Ne znamo",
        "kako": "Kako prepoznajemo",
        "kako_t": "Bot trguje jako često, danima, bez pauze za spavanje, ili isti iznos kupi i proda u nekoliko sekundi. Dugoročni vlasnik "
                  "drži token već dugo i većinu nije prodao. Novčanik s kratkom povijesti ne svrstavamo.",
    },
    "en": {
        "naslov": "Who trades this token",
        "ljudi": "Ordinary people: {x} of trading (estimate)",
        "ostalo": "We do not know exactly who the rest is. It includes bots, but also traders who even out prices.",
        "manje": "That is less than most tokens we measure.", "slicno": "That is similar to most tokens we measure.",
        "vise": "That is more than most tokens we measure.",
        "nizak": "A low share is common for big memes. What helps is comparing tokens.",
        "izvor": "Measured: {r}.", "r0": "last 24 h", "r7": "last 7 days", "rn": "{n} of the last 7 days", "crta": " The small line is the middle of all we measure.",
        "nema": "We do not know who trades this token.", "malo": "Too little trading for an estimate.",
        "skok": "Wallets in the jump on {d} (estimate)", "procitano": "We read {x} of the trading in that jump. What we did not read is under “We do not know”.",
        "drugo": "This is a separate measurement; do not add it to the one above.",
        "bez_b": "We do not know which wallets are bots for this token.",
        K.BOT: "Looks like a bot", K.AKTIVNI: "Active trader", K.POVREMENI: "Occasional buyer", K.DUGOROCNI: "Long-term holder",
        K.NE_ZNAMO: "We do not know",
        "kako": "How we recognise them",
        "kako_t": "A bot trades very often, for days, without a pause for sleep, or buys and sells the same amount within seconds. A "
                  "long-term holder has held the token for a long time and has not sold most of it. A wallet with a short history is not put in any group.",
    },
}
CSS = """<style>.tko{background:var(--soft);border-radius:18px;padding:14px 18px;margin:18px 0 0;font-size:15px;line-height:1.5}
.tko h2{font-size:17px;margin:0}.tko h3{font-size:15px;margin:16px 0 0}.tko p{margin:4px 0 0}.tko .m{color:var(--mut)}.tko .g{font-size:17px;font-weight:600}
.tko-b{position:relative;display:flex;gap:2px;height:12px;border-radius:4px;background:var(--line2);margin:10px 0 8px}
.tko-b i{display:block;height:12px;min-width:3px;border-radius:4px}.tko-b s{position:absolute;top:-4px;width:2px;height:20px;background:var(--fg)}
.tko-l{list-style:none;margin:0;padding:0}.tko-l li{display:flex;align-items:baseline;gap:8px;margin:2px 0}.tko-l i{flex:none;width:10px;height:10px;border-radius:3px}
.tko-l b{margin-left:auto;font-weight:600;white-space:nowrap;font-variant-numeric:tabular-nums}.tko summary{cursor:pointer;color:var(--mut);padding:8px 0 0}
.tko-en{display:none}html[lang=en] .tko-en{display:block}html[lang=en] .tko-hr{display:none}</style>"""
PROCJENA = "Udio običnih ljudi u prometu je procjena."
MJ = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def posto(x, j):
    """0.031 -> "oko 3 %" / "about 3%"; under one percent it says so."""
    n = round(100 * x)
    if j == "en":
        return "less than 1%" if 100 * x < 1 else f"about {n}%"
    return f"manje od 1{R.NBSP}%" if 100 * x < 1 else f"oko {n}{R.NBSP}%"


def _datum(ts, j):
    d = R.zg(ts)
    return f"{d.tm_mday}.{d.tm_mon}." if j == "hr" else f"{d.tm_mday} {MJ[d.tm_mon - 1]}"


def _par(f):
    return "".join(f'<div class=tko-{j} lang={j} translate=no>{f(T[j], j)}</div>' for j in ("hr", "en"))


def _ljudi(o, st, usporedba=True):
    """The first bar and its words. usporedba False: the page says elsewhere how the share compares with the list."""
    u = o["udio"]
    m = K.mjesto(u, st["granice"])
    d = o["dana"]
    razdoblje = "r0" if not d else "r7" if d >= K.PRAG["prosjek_d"] else "rn"
    crta = f'<s style="left:{100 * st["sredina"]:.1f}%"></s>' if m else ""

    def f(t, j):
        return (f'<h2>{t["naslov"]}</h2><div class=tko-b role=img aria-label="{esc(t["ljudi"].format(x=posto(u, j)))}">'
                f'<i style="width:{100 * u:.1f}%;background:var(--acc)"></i>{crta}</div>'
                f'<p class=g>{t["ljudi"].format(x=posto(u, j))}</p><p>{t["ostalo"]}</p>'
                f'<p>{t[m] + " " if m and usporedba else ""}{t["nizak"]}</p>'
                f'<p class=m>{t["izvor"].format(r=t[razdoblje].format(n=d))}{t["crta"] if m else ""}</p>')
    return _par(f)


def _skok(s):
    """The second bar: the groups in the last jump we read well enough. An exchange or a pool goes under "ne znamo"."""
    u = s["udjeli"]
    ne = max(0.0, 1 - sum(u[k] for k in K.SKUPINE))

    def f(t, j):
        traka = "".join(f'<i style="width:{100 * u[k]:.1f}%;background:{BOJE[k]}" title="{t[k]}: {posto(u[k], j)}"></i>' for k in K.SKUPINE if u[k] > 0)
        red = [(k, u[k], BOJE[k]) for k in K.SKUPINE if u[k] > 0] + [(K.NE_ZNAMO, ne, "var(--line2)")]
        return (f'<h3>{t["skok"].format(d=_datum(s["od"], j))}</h3><div class=tko-b aria-hidden=true>{traka}</div><ul class=tko-l>'
                + "".join(f'<li><i style="background:{b}"></i><span>{t[k]}</span><b>{posto(x, j)}</b></li>' for k, x, b in red)
                + f'</ul><p>{t["procitano"].format(x=posto(min(1.0, s["pokrivenost"]), j))} {t["drugo"]}</p>'
                f'<details><summary>{t["kako"]}</summary><p class=m>{t["kako_t"]}</p></details>')
    return _par(f)


def blok(mint, now=None, usporedba=True):
    """(html, True when the share of ordinary people is printed). Never raises; ("", False) while nothing was ever read."""
    try:
        now = now or time.time()
        st = K.citaj(now)
        if not st["red"]:
            return "", False
        o, s = st["red"].get(mint), K.citaj_skok(mint, now)
        ima = bool(o and o["udio"] is not None)
        prvi = _ljudi(o, st, usporedba) if ima else _par(lambda t, j: f'<h2>{t["naslov"]}</h2><p>{t["malo" if o else "nema"]}</p>')
        drugi = _skok(s) if s else _par(lambda t, j: f'<p class=m>{t["bez_b"]}</p>') if ima else ""
        return f'{CSS}<section class=tko id=tko>{prvi}{drugi}</section>', ima
    except Exception as e:  # noqa: BLE001 - the page never breaks over this block
        print(f"tkotrguje: {type(e).__name__}: {e}"[:200], flush=True)
        return "", False


def mjesto(mint, now=None):
    """27.12.: (its place by the share of ordinary people, how many tokens of the list have one); None without a comparison."""
    try:
        st = K.citaj(now or time.time())
        u, o = st.get("udjeli"), st["red"].get(mint)
        return (1 + sum(x > o["udio"] for x in u), len(u)) if u and o and o["udio"] is not None and o["udio"] in u else None
    except Exception as e:  # noqa: BLE001 - the page then has no such line
        print(f"tkotrguje: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def za_popis(mints, now=None):
    """{mint: (share in %, "oko 3 %")}, (None, "ne znamo") without a number; {} when fewer than the readings a comparison
    needs are there: the list is then as before."""
    try:
        red = K.citaj(now)["red"]
        ima = {m: red[m]["udio"] for m in mints if m in red and red[m]["udio"] is not None}
        if len(ima) < K.PRAG["min_usporedba"]:
            return {}
        return {m: (round(100 * ima[m], 2), posto(ima[m], "hr")) if m in ima else (None, "ne znamo") for m in mints}
    except Exception as e:  # noqa: BLE001
        print(f"tkotrguje: {type(e).__name__}: {e}"[:200], flush=True)
        return {}
