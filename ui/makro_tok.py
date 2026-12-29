"""The part "Who starts the trading" of "Buyers and sellers" (28.12.2026.): buyers or sellers, per coin, in the last 24 hours, on the market of
bets with borrowed money. Drawn from stored hours only (makrosit/hltok.view). The sentence first, the numbers closed under it.

A coin is left out when it traded too little or one account made most of it: there "the buyers" would be one person. What it means for the
price is not said: that is checked once enough days are collected (MEASURE_D), and until then the text says so. The sentence stands alone too (the closed
row of /trziste?v=makro), so it says itself that it speaks of one exchange.
"""
from makrosit.tumac import pct, usd
from ui.html import esc
from ui.zakljucci import datum

D = 86400
MEASURE_D = 90         # days of collecting before the first check of what it means
IME = {"kPEPE": "PEPE", "kBONK": "BONK", "kSHIB": "SHIB"}
GLAVNI = {"hr": {"BTC": "Bitcoina", "ETH": "Ethereuma", "SOL": "Solane"}, "en": {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana"}}
T = {
    "hr": dict(h="Tko pokreće trgovanje", oba="U zadnja 24 sata na jednoj velikoj burzi više su trgovanja kod {b} pokrenuli kupci, a kod {s} prodavači.",
               b="U zadnja 24 sata na jednoj velikoj burzi više su trgovanja kod {b} pokrenuli kupci.", s="U zadnja 24 sata na jednoj velikoj burzi više su trgovanja kod {s} pokrenuli prodavači.",
               e="Kod {e} je podjednako.", none="U zadnja 24 sata na jednoj velikoj burzi ni kupci ni prodavači nisu pokrenuli jasno više trgovanja.",
               few="Kod nekih meme tokena ondje trguje premalo ljudi da bismo išta rekli.",
               scope="Trgovanje pokreće onaj tko ne želi čekati, nego odmah prihvati tuđu cijenu. Gledamo samo trgovanje okladama s posuđenim novcem.",
               since="Što to znači za cijenu, još ne znamo. Brojimo od {d}", first="Što to znači za cijenu, još ne znamo. Brojimo od {d}, a prvu provjeru radimo {m}",
               more="Prikaži brojke", row="kupci {x}, promet {v}", wait="Brojimo od {d} Prvi odgovor stiže nakon jednog dana.", gap="Trenutno nema dovoljno podataka za odgovor.", a=" i "),
    "en": dict(h="Who starts the trading", oba="In the last 24 hours, on one large exchange, buyers started more of the trading in {b}, and sellers in {s}.",
               b="In the last 24 hours, on one large exchange, buyers started more of the trading in {b}.", s="In the last 24 hours, on one large exchange, sellers started more of the trading in {s}.",
               e="In {e} it was about even.", none="In the last 24 hours, on one large exchange, neither buyers nor sellers clearly started more of the trading.",
               few="In some meme tokens too few people trade there for us to say anything.",
               scope="The one who does not want to wait and takes the other's price at once starts the trading. We look only at the trading in bets with borrowed money.",
               since="What it means for the price, we do not know yet. We have counted since {d}.", first="What it means for the price, we do not know yet. We have counted since {d}, and the first check is on {m}.",
               more="Show the numbers", row="buyers {x}, traded {v}", wait="We have counted since {d}. The first answer comes after one day.", gap="There is not enough data for an answer at the moment.", a=" and "),
}
CSS = """
.tkr{display:grid;grid-template-columns:minmax(3.4em,max-content) minmax(0,1fr);gap:2px 10px;font-size:14px;margin:10px 0;max-width:680px}.tkr b{font-weight:650}
.tkr span{font-size:13.5px;color:var(--mut)}.tkr .o{grid-column:1/-1;display:flex;gap:2px;height:12px}.tkr .o i{display:block;height:100%;border-radius:3px}
.tkr .o i.b{background:var(--good,#16a34a)}.tkr .o i.s{background:repeating-linear-gradient(135deg,#d1453b 0 4px,#e58a83 4px 6px)}
"""


def _list(cs, lang):
    """"Bitcoina, Solane i PUMP-a" / "Bitcoin, Solana and PUMP"; the hyphen of a ticker never ends a line."""
    cs = [GLAVNI[lang].get(c) or IME.get(c, c) + ("\u2011a" if lang == "hr" else "") for c in cs]
    return cs[0] if len(cs) == 1 else ", ".join(cs[:-1]) + T[lang]["a"] + cs[-1]


def said(lang, v):
    """The conclusion alone (also the row of /trziste?v=makro), "" before the first day is over."""
    t, cs = T[lang], (v or {}).get("coins") or {}
    if not cs:
        return ""
    b, s, e = (_list(x, lang) if x else "" for x in ([c for c, x in cs.items() if x["side"] == k] for k in (1, -1, 0)))
    if not b and not s:
        return t["none"]
    return t["oba" if b and s else "b" if b else "s"].format(b=b, s=s) + (" " + t["e"].format(e=e) if e else "")


def html(lang, v):
    """The part, "" before we listened at all. v: hltok.view()."""
    if not v:
        return ""
    t, i = T[lang], 0 if lang == "hr" else 1
    d, m = datum(v["since"])[i], datum(v["since"] + MEASURE_D * D)[i]
    head = f"<h3>{esc(t['h'])}</h3>"
    line = said(lang, v)
    if not line:
        return head + f"<p>{esc(t['wait' if v['early'] else 'gap'].format(d=d))}</p>"
    rows = ""
    for c, x in v["coins"].items():
        w = round(100 * x["buyers"], 1)
        rows += (f"<div class=tkr><b>{esc(IME.get(c, c))}</b><span>{esc(t['row'].format(x=pct(x['buyers'], lang, 0, signed=False), v=usd(x['usd'], lang)))}</span>"
                 f"<div class=o><i class=b style='width:{w}%'></i><i class=s style='width:{round(100 - w, 1)}%'></i></div></div>").replace(" %", "\u00a0%").replace(" $", "\u00a0$")
    next_ = t["first" if v["now"] < v["since"] + MEASURE_D * D else "since"].format(d=d, m=m)          # a date that has passed is not announced
    return (f"{head}<p><b>{esc(line)}</b>{' ' + esc(t['few']) if v.get('few') else ''}</p><p class=mnote>{esc(t['scope'])} {esc(next_)}</p>"
            f"<details class=zk-b><summary>{esc(t['more'])}</summary>{rows}</details><style>{CSS}</style>")
