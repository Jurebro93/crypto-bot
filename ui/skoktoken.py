"""The token page's section "Insajderi i pametni novac" inside the app: WHICH wallets bought this token before a jump (or
a call) and sold into it, each linking to its own page, with the result on this token and whether we have analysed the
wallet (25.12.2026). The data: ui/skokpodaci.py.

APP ONLY. The public token page keeps ui/tokenstranica.insiders_html (counts, a day late, no address); nothing here may
be called from it (tests/test_skoktoken_offline.py). Facts from the chain only: no word about who a wallet belongs to.
"""
import time

from ui import pagecache
from ui import redak as R
from ui import skokpodaci

OPEN = 5        # rows shown at once, the rest one tap away
LIMIT = 50
CSS = """<style>#prije-skoka{scroll-margin-top:84px}#prije-skoka .ms-row{display:grid;grid-template-columns:minmax(112px,1fr) auto 12px;
gap:0 12px;align-items:baseline}#prije-skoka .ms-m{display:contents}#prije-skoka .ms-m .ms-s{grid-column:1/3;grid-row:2;white-space:normal}
#prije-skoka .ms-m .ms-s>div{margin-top:2px}#prije-skoka .ms-e{grid-column:2;grid-row:1;max-width:none;display:flex;
flex-direction:row-reverse;align-items:baseline;gap:8px}#prije-skoka .ms-e .ms-s{font-size:13px;white-space:normal;text-align:right}#prije-skoka .ms-chev{grid-column:3;grid-row:1}
#prije-skoka dl{margin:10px 0 4px}#prije-skoka dl>div{display:flex;justify-content:space-between;gap:12px;padding:9px 0;
border-bottom:1px solid var(--line);font-size:15px}#prije-skoka dd{margin:0;font-weight:600;white-space:nowrap}
#prije-skoka summary{cursor:pointer;color:var(--acc);font-weight:500;font-size:15px;padding:14px 0;border-top:1px solid var(--line)}
#prije-skoka .st{color:var(--fg)}</style>"""


def _sol(x, sign=False):
    """An amount as a reader needs it: whole SOL from 100, one decimal from 1, two below, three for crumbs."""
    a = abs(x or 0)
    s = R.sol(x, 0 if a >= 100 else 1 if a >= 1 else 2 if a >= 0.01 or not a else 3, sign=sign)
    return s


def _lead(s):
    return (f"{max(1, round(s / 60))} min" if s < 5400 else f"{round(s / 3600)} h" if s < 48 * 3600
            else f"{round(s / 86400)} d")


def _day(ts):
    z = R.zg(ts)
    return f"{z.tm_mday}.{z.tm_mon}."


def _facts(r):
    """Line 1: what it did around the jump (or the call)."""
    call = r["dogadaj"] == "call"
    if r["vrsta"] == "prodao":
        out = ["prodavao nakon poziva" if call else "prodavao u skok"]
    elif r["buy_ts"]:
        out = [f"kupio {_day(r['buy_ts'])}, {_lead(r['prije_s'])} prije {'poziva' if call else 'skoka'}"]
    else:
        out = ["kupio prije poziva" if call else "kupio prije skoka"]
    if r["sol_in"] is not None:
        out.append(f"uložio {_sol(r['sol_in'])}")
    if r["sol_out"]:
        out.append(f"izvukao {_sol(r['sol_out'])}")
    return " · ".join(out)


HOLD = {"da": "još drži", "dio": "prodao dio", "ne": "prodao sve"}


def _more(r):
    """Line 2: does it still hold (as of our last read), and the same on other tokens."""
    out = []
    if r["drzi"] in HOLD:
        out.append(HOLD[r["drzi"]] + (f" (zadnje čitanje {_day(r['drzi_ts'])})" if r["drzi_ts"] else ""))
    if r["drugih"]:
        out.append(f"isto na drugim tokenima:{R.NBSP}{R.num(r['drugih'])}")
    return " · ".join(out)


def _status(r):
    """Line 3: have we analysed the wallet, and is it in profit overall (the wallet page's own number)."""
    kind, word = {"plus": ("good", f"analiziran: u plusu, ukupno {_sol(r['ukupno_sol'], True)}"),
                  "minus": ("bad", f"analiziran: u minusu, ukupno {_sol(r['ukupno_sol'], True)}"),
                  "nista": ("", "analiziran: još nema zatvorenih tradeova")}.get(r["status"], ("", "još nije analiziran"))
    return R.dot(kind, R.raw(f"<span>{R.h(word)}</span>"))   # its own element: one dictionary entry without the dot


def _row(r, ocjene):
    from ui.html import short
    lines = [R.h(_facts(r)), R.h(_more(r)), _status(r) if ocjene else ""]
    reason = R.raw("".join(f"<div{' class=st' if i == 2 else ''}>{x}</div>" for i, x in enumerate(lines) if x))
    net = r["rez_sol"]
    # a number about a part of the position says so: the wallet page calls a partly sold one open
    under = ("rezultat nepoznat" if net is None and r["sol_out"] else "na ovom tokenu" if net is None else
             {"prodano": "od prodanog dijela", "kupljeno": "za dio s poznatom kupnjom"}.get(r["rez_dio"])
             or {"povijest": "na ovom tokenu"}.get(r["izvor"], "iz pročitanih tradeova"))
    return R.row(R.raw(f"<span translate=no>{R.h(short(r['wallet']))}</span>"), reason=reason,
                 value=R.DASH if net is None else _sol(net, True), value_tone=R.tone(net) if net is not None else "mut",
                 sub=under, href=f"/wallet/{r['wallet']}")


def _counts(t, d):
    """The three groups (they add up to the list) and the three facts the page printed before."""
    ev = t["skokova"] + t["poziva"] if t else d.get("events")
    rows = [("Kupili prije i prodali u skok", t["oba"]), ("Samo kupili prije", t["samo_prije"]),
            ("Samo prodavali u skok", t["samo_prodao"])] if t and t["ukupno"] else []
    # recorded is not the same as read: "25 od 34" when some still wait
    rows += [(k, v) for k, v in (
        ("Analiziranih skokova cijene i poziva",
         R.share(t["procitano"], ev) if t and 0 < t["procitano"] < ev else ev if not t or t["procitano"] else 0),
        ("Potvrđenih insajderskih grupa", d.get("groups")),
        ("Signala kupnje pametnog novca (2+ grupe odjednom)", d.get("smart_sig"))) if v]
    return "<dl>" + "".join(f"<div><dt>{R.h(k)}</dt><dd>{R.h(v if isinstance(v, str) else R.num(v))}</dd></div>"
                            for k, v in rows) + "</dl>" if rows else ""


def html(mint, d=None, now=None):
    """The section, "" when there is nothing to say (no database at all). d: the token's `ins` counts (tokenstranice/
    podaci.insiders_of) for the rows that are not about single wallets. Never raises."""
    try:
        return _html(mint, d or {}, int(now or time.time()))
    except Exception as e:  # noqa: BLE001 - the token page stays up without this section
        print(f"skoktoken: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _html(mint, d, now):
    t = skokpodaci.token(mint, now, LIMIT)
    out = []
    if t and t["ukupno"]:
        items = [_row(r, t["ocjene"]) for r in t["redovi"]]
        out = [R.hint("Novčanici koji su ovaj token kupili prije skoka cijene ili poziva, prodavali u skok, ili oboje. To su "
                      "samo podaci s lanca i ne govore tko je iza novčanika."),
               _counts(t, d)]
        if t["privremeno"]:   # a busy database: the page says so and its copy is not kept
            out += [R.hint("Rezultate trenutačno ne možemo učitati. Pokušaj ponovno za minutu."), pagecache.PRIVREMENO]
        out.append(R.rows(items[:OPEN], cls="ms-wrap"))
        if items[OPEN:]:
            out.append(f"<details><summary>Prikaži sve</summary>{R.rows(items[OPEN:], cls='ms-wrap')}"
                       + (R.hint(f"Prikazano {R.num(len(items))} od {R.num(t['ukupno'])}, prvo oni koji su kupili prije i "
                                 "prodali u skok.") if t["odrezano"] else "") + "</details>")
        if t["procitano"]:
            out.append(R.hint("Čitamo dio tradeova oko skoka, pa ih je moglo biti i više."))
    elif t:
        out = [_counts(t, d), R.hint("Skok smo zabilježili, ali tradeove oko njega još nismo pročitali." if not t["procitano"]
                                     else "Pročitali smo dio tradeova oko skoka, ali nismo našli nikoga tko je kupio prije "
                                          "njega ili prodavao u njega.")]
    elif skokpodaci.dostupno():
        out = [_counts(None, d), R.hint("Za ovaj token još nismo čitali tko je kupio prije skoka.")]
    elif d.get("events") or d.get("smart_sig"):
        out = [_counts(None, d), R.hint("Popis novčanika se trenutačno ne može učitati. Pokušaj ponovno za minutu."), pagecache.PRIVREMENO]
    if not out:
        return ""
    return f"{CSS}<section id=prije-skoka><h2>Insajderi i pametni novac</h2>{''.join(out)}</section>"
