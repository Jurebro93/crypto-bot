"""The view "Vijesti i datumi" of /trziste (?v=vijesti; 25.12.2026.): what comes next and important news are open; news by coin,
how it all connects and what we checked are closed. Data: makrosit/vijesti.py, stored rows only, no request.

page_html() gives two finished copies, Croatian and English (ui/makrosit.app_frame). Every block fails alone.
Only past measurements with their number of cases, never a forecast. Titles are written by strangers: escaped, and linked
only when makrosit/vijesti.link_ok allows the address.
"""
import datetime as dt
import re
import time

from makrosit import vijesti as V
from makrosit.tumac import num, pct
from ui.btcminuta import _local, plural, when
from ui.html import esc

H, D = 3600, 86400
OPEN_COINS = ("BTC", "ETH", "SOL", "XRP", "DOGE")
LATE, GONE = 6 * H, 72 * H        # a main feed not read for this long: a note / the list gives way to it
GDELT_HOME = "https://www.gdeltproject.org/"

CSS = """
.vj{margin:0 0 20px}.ms .vj h2{font-size:20px;margin:26px 0 2px;padding:0;border:0}.vj p{margin:4px 0;line-height:1.5}
.vj .vj-s{font-size:14px;color:var(--mut)}.vj ul,.vj ol{margin:8px 0 0}
.vj-r{list-style:none;padding:0}.vj-r>li{border-top:1px solid var(--line);padding:12px 0;overflow-wrap:anywhere}
.vj-r>li:first-child{border-top:0}.vj-r b{display:block;font-weight:650;font-size:16px;line-height:1.4}
.vj-r .vj-w{font-size:16px;margin:2px 0 4px}.vj-r small{display:block;font-size:13.5px;line-height:1.45;color:var(--mut)}
.vj-t{display:block;padding:7px 0;min-height:44px;box-sizing:border-box;font-size:15px;line-height:1.45;color:var(--acc)}
.vj-t span{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.ms .vj details{border:0;border-top:1px solid var(--line);padding:0;margin:0;background:none}
.ms .vj summary{min-height:44px;display:flex;align-items:center;gap:8px;cursor:pointer;color:var(--fg);font-size:15.5px;font-weight:500;padding:4px 0;list-style:none}
.vj summary::-webkit-details-marker{display:none}.vj summary span{color:var(--mut);font-weight:400}
.ms .vj summary:after{content:"";margin:0 4px 0 auto;flex:none;width:8px;height:8px;border:solid var(--mut);border-width:0 2px 2px 0;transform:rotate(45deg)}
.ms .vj details[open]>summary:after{transform:rotate(225deg)}
.vj-in{padding:0 0 12px}.vj-in .vj-r>li{padding:6px 0}.vj-in details{margin-left:12px}
.vj ol{padding-left:22px}.vj ol li{margin:8px 0;padding-left:4px;line-height:1.5}
.vj-z,.vj-f{margin:0}.vj-z+.vj-f,.vj-f{border-bottom:1px solid var(--line)}
.vj-l{display:flex;flex-wrap:wrap;gap:0 20px;margin:6px 0 0}.vj-l a{display:inline-flex;align-items:center;min-height:44px;font-weight:600;font-size:15px}
.vj-f ul{padding-left:20px}.vj-f li{margin:3px 0}
@media(min-width:860px){.vj p,.vj ol,.vj-r>li{max-width:760px}}
"""

T = {
 "hr": {
  "lead": "Što sada pokreće Bitcoin i druge velike valute i što to znači za memecoine. Ovo nije financijski savjet.",
  "days": ("ponedjeljak", "utorak", "srijeda", "četvrtak", "petak", "subota", "nedjelja"),
  "next_h": "Što slijedi",
  "fed": "Odluka američke središnje banke (Fed) o kamati", "cpi": "Objava inflacije u SAD-u",
  "today": "danas u {t}", "tomorrow": ", sutra", "in": ", za {n} {d}", "d": ("dan", "dana", "dana"), "was": "bilo je {d} u {t}",
  "was_d": ("danas", "jučer"),
  "why_fed": "Zašto je važno: u prvom satu nakon takve odluke Bitcoin se dosad pomaknuo prosječno {a}, a u istom satu običnog dana "
             "{b}. Nekad gore, nekad dolje: rastao je {k} od {n} puta.",
  "why_cpi": "U prvom satu nakon objave Bitcoin se dosad pomaknuo prosječno {a}, a običnog dana {b}. Rastao je {k} od {n} puta.",
  "next_f": "Smjer se iz ovoga ne može znati. Datumi se mogu promijeniti.", "plan": "Službeni raspored: {k}",
  "plan_k": {"fed": "Fed", "cpi": "inflacija"},
  "moved": "Fed je objavio promjenu rasporeda. Datum provjeri na poveznici.",
  "news_h": "Važne vijesti", "news_s": "Samo službene objave, zadnjih 30 dana. Naslovi su na engleskom.",
  "news_0": "U zadnjih 30 dana nema važnih službenih objava o kriptu.",
  "late": "Zadnja provjera vijesti: {t}.", "late_of": "Zadnja provjera vijesti ({s}): {t}.",
  "gone": "Vijesti trenutačno ne stižu. Zadnja provjera: {t}.",
  "never": "Vijesti se još skupljaju.", "src": "Izvori: Fed, SEC, CFTC, Bijela kuća, ECB, Federal Register.",
  "past_fed": "Nakon {n} odluke Feda (dignuta, spuštena ili ista kamata) Bitcoin je 24 sata poslije bio viši {k} puta. To nije dovoljno "
              "da se zna smjer.",
  "past_carine": "Nakon {n} takvih odluka Bitcoin je na kraju sljedećeg dana bio viši nego na kraju dana odluke {k} puta. To nije "
                 "dovoljno da se zna smjer.",
  "ecb": "Besplatno i na stranici ECB-a.",
  "media_h": "Iz medija", "media_f": "Popis vijesti:",
  "coin_h": "Vijesti po valuti", "coin_s": "Službene objave zadnjih 90 dana.",
  "coin_n": ("vijest", "vijesti", "vijesti"), "coin_0": "nema službenih vijesti", "rest": "Ostale valute ({n})",
  "coin_p": "U prvom satu nakon odluke Feda: prosječno {a}, običnog dana {b} ({n} {w}). Nakon inflacije u SAD-u: {c}, običnog dana "
            "{d} ({m} {v}).", "w": ("odluka", "odluke", "odluka"), "v": ("objava", "objave", "objava"),
  "size": "To je veličina pomaka, ne smjer.", "few": "Premalo podataka o ovoj valuti.",
  "how_h": "Kako je sve povezano",
  "how": ("Velike odluke pomaknu cijelo tržište. U prvom satu nakon odluke Feda Bitcoin se dosad pomaknuo prosječno {a}, a običnog "
          "dana {b}.",
          "Druge velike valute pomaknule su se slično: prosječno {c}, a običnog dana {d}.",
          "I memecoini s velikih burzi: Dogecoin {e}, a običnog dana {f}. Male nove tokene nismo ovako mjerili."),
  "links": ("Znakovi i brojke tržišta", "Memecoini koje pratimo", "Launchpadi"),
  "chk_h": "Pomažu li vijesti pogoditi cijenu? Nismo našli da pomažu.",
  "chk": "Pregledali smo {n} događaja od {a}. do {b}: kamate, inflaciju, carine, ratove, slomove, krađe, izbore, zakone i fondove. "
         "Neke smo popise slagali ručno, pa neki događaj možda nedostaje. Nijedna skupina nije pouzdano pokazala ide li cijena gore "
         "ili dolje.",
  "chk_1": "Bitcoin je 24 sata nakon objave bio viši:",
  "chk_2": "Za ostale događaje znamo samo dan. Zato smo usporedili kraj sljedećeg dana s krajem dana događaja. Bitcoin je bio viši:",
  "chk_g": {"fed": "Fed", "cpi": "inflacija", "carine": "carine", "ratovi": "ratovi", "slomovi": "slomovi kripto firmi i stablecoina",
            "krade": "velike krađe"}, "of": "{k} od {n}",
  "chk_few": "Izbora, novih fondova i zakona ima premalo za zaključak.",
  "chk_many": "Puno vijesti o Bitcoinu obično dođe na dan velikog pomaka ili dan poslije. Smjer nisu pokazale. Izvor broja vijesti:",
  "chk_end": "To ne znači da vijesti nemaju utjecaj. Manji pomaci u ovoliko slučajeva se ne vide. Nismo imali podatak što je tržište "
             "očekivalo. Mjerenje prošlosti, nije financijski savjet.",
  "line": "Sljedeće: {x}, {t}.", "line_k": {"fed": "odluka Feda o kamati", "cpi": "objava inflacije u SAD-u"},
  "link": "Kripto tržište"},
 "en": {
  "lead": "What moves Bitcoin and the other large coins now, and what it means for memecoins. This is not financial advice.",
  "next_h": "What comes next",
  "fed": "US central bank (Fed) rate decision", "cpi": "US inflation release",
  "today": "today at {t}", "tomorrow": ", tomorrow", "in": ", in {n} {d}", "d": ("day", "days", "days"), "was": "was {d} at {t}",
  "was_d": ("today", "yesterday"),
  "why_fed": "Why it matters: in the first hour after such a decision Bitcoin moved {a} on average in the past, against {b} in the "
             "same hour on an ordinary day. Sometimes up, sometimes down: it rose {k} times out of {n}.",
  "why_cpi": "In the first hour after the release Bitcoin moved {a} on average in the past, against {b} on an ordinary day. It rose "
             "{k} times out of {n}.",
  "next_f": "This does not tell the direction. Dates can change.", "plan": "Official schedule: {k}",
  "plan_k": {"fed": "Fed", "cpi": "inflation"},
  "moved": "The Fed announced a change of its schedule. Check the date at the link.",
  "news_h": "Important news", "news_s": "Official announcements only, last 30 days.",
  "news_0": "No important official announcements about crypto in the last 30 days.",
  "late": "News last checked: {t}.", "late_of": "News last checked ({s}): {t}.",
  "gone": "News is not arriving right now. Last checked: {t}.",
  "never": "News is still being collected.", "src": "Sources: Fed, SEC, CFTC, White House, ECB, Federal Register.",
  "past_fed": "After {n} Fed decisions (rate raised, cut or unchanged) Bitcoin was higher 24 hours later {k} times. That is not enough to "
              "know the direction.",
  "past_carine": "After {n} such decisions Bitcoin was higher at the end of the next day than at the end of the day of the decision {k} "
                 "times. That is not enough to know the direction.",
  "ecb": "Also free on the ECB's website.",
  "media_h": "In the media", "media_f": "List of news:",
  "coin_h": "News by coin", "coin_s": "Official announcements of the last 90 days.",
  "coin_n": ("news item", "news items", "news items"), "coin_0": "no official news", "rest": "Other coins ({n})",
  "coin_p": "In the first hour after a Fed decision: {a} on average, {b} on an ordinary day ({n} {w}). After US inflation: {c}, {d} on "
            "an ordinary day ({m} {v}).", "w": ("decision", "decisions", "decisions"), "v": ("release", "releases", "releases"),
  "size": "This is the size of the move, not its direction.", "few": "Too little data for this coin.",
  "how_h": "How it all connects",
  "how": ("Big decisions moved the whole market. In the first hour after a Fed decision Bitcoin moved {a} on average, against {b} on an "
          "ordinary day.",
          "Other large coins moved in a similar way: {c} on average, against {d} on an ordinary day.",
          "So did memecoins on large exchanges: Dogecoin {e}, against {f} on an ordinary day. We have not measured small new tokens "
          "this way."),
  "links": ("Market signs and numbers", "Memecoins we track", "Launchpads"),
  "chk_h": "Does news help to guess the price? We did not find that it does.",
  "chk": "We looked at {n} events from {a} to {b}: rates, inflation, tariffs, wars, collapses, thefts, elections, laws and funds. "
         "We made some of the lists by hand, so an event may be missing. No group reliably showed whether the price goes up or down.",
  "chk_1": "Bitcoin was higher 24 hours after the release:",
  "chk_2": "For the other events we know only the day. So we compared the end of the next day with the end of the day of the event. "
           "Bitcoin was higher:",
  "chk_g": {"fed": "Fed", "cpi": "inflation", "carine": "tariffs", "ratovi": "wars",
            "slomovi": "collapses of crypto companies and stablecoins", "krade": "large thefts"}, "of": "{k} of {n}",
  "chk_few": "There are too few elections, new funds and laws for a conclusion.",
  "chk_many": "A lot of news about Bitcoin usually comes on the day of a big move or the day after. It did not show the direction. "
              "Source of the news counts:",
  "chk_end": "This does not mean news has no effect. Smaller moves cannot be seen in this many cases. We had no data on what the market "
             "expected. A measurement of the past, not financial advice.",
  "line": "Next: {x}, {t}.", "line_k": {"fed": "Fed rate decision", "cpi": "US inflation release"},
  "link": "Crypto market"},
}


def _p(x, lang, dec=1):
    return pct(x / 100, lang, dec, signed=False)


def _ext(url, text, cls="", lang=""):
    """A link out of the site (text already escaped)."""
    return (f'<a{f" class={cls}" if cls else ""} href="{esc(url)}"{f" lang={lang}" if lang else ""} target=_blank '
            f'rel="noopener noreferrer nofollow">{text}</a>')


def full_when(ts, lang):
    """"srijeda 27.1. u 20:00" / "Wednesday, Jan 27, 19:00 UTC"."""
    d = _local(ts, lang)
    return (T["hr"]["days"][d.weekday()] + " " if lang == "hr" else f"{d:%A}, ") + when(ts, lang)


def _date_words(ts, now, lang):
    t = T[lang]
    days = (_local(ts, lang).date() - _local(now, lang).date()).days
    clock = when(ts, lang, day=False)
    if ts <= now:
        return t["was"].format(d=t["was_d"][min(-days, 1)], t=clock)
    if days <= 0:
        return t["today"].format(t=clock)
    return full_when(ts, lang) + (t["tomorrow"] if days == 1 else t["in"].format(n=days, d=plural(days, t["d"], lang)))


def next_html(con, lang, now):
    t, rows, urls = T[lang], [], {}
    dates = V.sljedeci(now)
    if not any(r["ts"] > now for r in dates):
        return ""
    moved = con is not None and V.raspored_mijenjan(con)
    for r in dates:
        k, why = r["vrsta"], ""
        urls[k] = r["url"]
        if r["ts"] > now:
            x = V.povijest()["valute"]["BTC"][k]
            why = t["why_" + k].format(a=_p(x["pomak"], lang), b=_p(x["obican"], lang), k=x["gore"], n=x["n"])
            why = (f"<small><strong>{esc(t['moved'])}</strong></small>" if k == "fed" and moved else "") + f"<small>{esc(why)}</small>"
        rows.append(f"<li><b>{esc(t[k])}</b><p class=vj-w>{esc(_date_words(r['ts'], now, lang))}</p>{why}</li>")
    links = "".join(_ext(u, esc(t["plan"].format(k=t["plan_k"][k]))) for k, u in urls.items())
    return (f"<section class=vj><h2 class=nosec>{esc(t['next_h'])}</h2><ul class=vj-r>{''.join(rows)}</ul>"
            f"<p class=vj-s>{esc(t['next_f'])}</p><div class=vj-l>{links}</div></section>")


def _past(kat, lang):
    """What was measured after similar events, only for the two kinds with enough cases."""
    k = "fed" if kat.startswith("fed_odluka") else "carine" if kat == "carine" else None
    if not k:
        return ""
    x = V.povijest()["skupine"][k]
    return f"<small>{esc(T[lang]['past_' + k].format(n=x['n'], k=x['gore']))}</small>"


def item_html(it, lang):
    own = V.recenica(it, lang)
    if it["dan"]:                     # only the day is known: that day, whatever the reader's time zone
        d = dt.datetime.fromtimestamp(it["ts"], dt.timezone.utc)
        at = f"{d.day}.{d.month}." if lang == "hr" else f"{d:%b} {d.day}"
    else:
        at = when(it["ts"], lang)
    return ("<li>" + (f"<b>{esc(own)}</b>" if own else "")
            + _ext(it["url"], f"<span>{esc(it['naslov'])}</span>", "vj-t", "en")
            + f"<small>{esc(V.izvor(it['src'], it['url'], lang))} · {esc(at)}"
            + (f" · {esc(T[lang]['ecb'])}" if it["src"] == "ecb" else "") + f"</small>{_past(it['kat'], lang)}</li>")


def _checked(con, lang, now):
    """(note about late feeds or "", True when nothing has come for so long that the list is not shown)."""
    t, seen = T[lang], V.provjere(con)
    newest = max((x for x in seen.values() if x), default=None)
    if newest is None:
        return t["never"], True
    if now - newest > GONE:
        return t["gone"].format(t=when(newest, lang)), True
    late = [s for s, x in seen.items() if not x or now - x > LATE]
    if len(late) == len(seen):
        return t["late"].format(t=when(newest, lang)), False
    old = [(V.izvor(s, "", lang), seen[s]) for s in late if seen[s]]
    return " ".join(t["late_of"].format(s=s, t=when(x, lang)) for s, x in old), False


def news_html(con, lang, now):
    t = T[lang]
    note, gone = _checked(con, lang, now)
    its = [] if gone else V.vazne(con, now)
    body = ("" if gone else f"<ul class=vj-r>{''.join(item_html(i, lang) for i in its)}</ul>" if its
            else f"<p>{esc(t['news_0'])}</p>")
    media = V.mediji(con, now)
    if media:
        body += (f"<h3>{esc(t['media_h'])}</h3><ul class=vj-r>{''.join(item_html(i, lang) for i in media)}</ul>"
                 f"<p class=vj-s>{esc(t['media_f'])} {_ext(GDELT_HOME, 'GDELT Project')}</p>")
    return (f"<section class=vj><h2 class=nosec>{esc(t['news_h'])}</h2><p class=vj-s>{esc(t['news_s'])}</p>"
            + (f"<p class=vj-s>{esc(note)}</p>" if note else "") + body + f"<p class=vj-s>{esc(t['src'])}</p></section>")


def coins_html(con, lang, now):
    t, news, past = T[lang], V.po_coinu(con, now), V.povijest()["valute"]
    if _checked(con, lang, now)[1]:
        return ""                     # "no official news" would not be true while nothing arrives

    def row(s):
        its, x = news.get(s) or [], past.get(s)
        n = f"{len(its)} {plural(len(its), t['coin_n'], lang)}" if its else t["coin_0"]
        if x:
            f, c = x["fed"], x["cpi"]
            told = t["coin_p"].format(a=_p(f["pomak"], lang), b=_p(f["obican"], lang), n=f["n"], w=plural(f["n"], t["w"], lang),
                                      c=_p(c["pomak"], lang), d=_p(c["obican"], lang), m=c["n"], v=plural(c["n"], t["v"], lang))
            told = f"<p>{esc(told)}</p><p class=vj-s>{esc(t['size'])}</p>"
        else:
            told = f"<p>{esc(t['few'])}</p>"
        lis = "".join(item_html(i, lang) for i in its[:3])
        return (f"<details><summary><strong>{esc(V.NAMES[s])}</strong> <span>· {esc(n)}</span></summary><div class=vj-in>"
                + (f"<ul class=vj-r>{lis}</ul>" if lis else "") + told + "</div></details>")
    rest = [s for s in V.NAMES if s not in OPEN_COINS]
    return (f"<section class=vj><h2 class=nosec>{esc(t['coin_h'])}</h2><p class=vj-s>{esc(t['coin_s'])}</p>"
            + "".join(row(s) for s in OPEN_COINS)
            + f"<details><summary>{esc(t['rest'].format(n=len(rest)))}</summary><div class=vj-in>{''.join(row(s) for s in rest)}</div>"
            "</details></section>")


def how_html(con, lang, now):
    t, h = T[lang], V.povijest()
    b, o, d = h["valute"]["BTC"]["fed"], h["druge"]["fed"], h["valute"]["DOGE"]["fed"]
    x = {k: _p(v, lang) for k, v in zip("abcdef", (b["pomak"], b["obican"], o["pomak"], o["obican"], d["pomak"], d["obican"]))}
    links = "".join(f'<a href="{u}">{esc(n)}</a>' for u, n in zip(("/trziste?v=makro", "/tokens", "/market"), t["links"]))
    return (f"<section class=vj><h2 class=nosec>{esc(t['how_h'])}</h2><ol>{''.join(f'<li>{esc(s.format(**x))}</li>' for s in t['how'])}"
            f"</ol><div class=vj-l>{links}</div></section>")


def checked_html(con, lang, now):
    t, h = T[lang], V.povijest()
    end = dt.date.fromisoformat(h["do"])
    until = f"{end.day}.{end.month}.{end.year}." if lang == "hr" else f"{end.day} {end:%b %Y}"

    def counts(hour_known):
        return "<ul>" + "".join(
            f"<li>{esc(name)}: {esc(t['of'].format(k=h['skupine'][g]['gore'], n=h['skupine'][g]['n']))}</li>"
            for g, name in t["chk_g"].items() if (g in ("fed", "cpi")) == hour_known) + "</ul>"
    return (f"<section class='vj vj-f'><details><summary><strong>{esc(t['chk_h'])}</strong></summary><div class=vj-in>"
            f"<p>{esc(t['chk'].format(n=num(h['dogadaja'], lang), a=h['od'][:4], b=until.rstrip('.') if lang == 'hr' else until))}</p>"
            f"<p>{esc(t['chk_1'])}</p>{counts(True)}<p>{esc(t['chk_2'])}</p>{counts(False)}<p>{esc(t['chk_few'])}</p>"
            f"<p>{esc(t['chk_many'])} {_ext(GDELT_HOME, 'GDELT Project')}.</p><p>{esc(t['chk_end'])}</p></div></details></section>")


def _one(fn, con, lang, now):
    try:
        return fn(con, lang, now)
    except Exception as e:  # noqa: BLE001 - a block fails alone
        print(f"kripto tržište: {fn.__name__}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _closed(block):
    """A block as a closed box: its heading becomes the row that opens it."""
    m = re.match(r"(?s)<section class=vj><h2 class=nosec>(.*?)</h2>(.*)</section>$", block)
    return (f"<section class='vj vj-z'><details><summary><strong>{m.group(1)}</strong></summary><div class=vj-in>{m.group(2)}"
            "</div></details></section>") if m else block


def view(now=None, con=None):
    """{lang: the view}: the open blocks, then the closed ones."""
    from makrosit import collect
    now, own = int(now or time.time()), con is None
    con = collect.ro() if own else con
    try:
        out = {}
        for lang in ("hr", "en"):
            opened, closed = ((next_html, news_html), (coins_html, how_html)) if con is not None else ((next_html,), (how_html,))
            out[lang] = ("".join(_one(f, con, lang, now) for f in opened) + "".join(_closed(_one(f, con, lang, now)) for f in closed)
                         + _one(checked_html, con, lang, now))
        return out
    finally:
        if own and con is not None:
            con.close()


def page_html(now=None):
    from ui import makrosit
    return makrosit.app_frame(view(now)) + f"<style>{CSS}</style>"


def next_line(lang, now=None):
    """The next big date in one line, "" without one (ui/trzisteapp.sada)."""
    now = now or time.time()
    r = next((r for r in V.sljedeci(now) if r["ts"] > now), None)
    return f"{T[lang][r['vrsta']]}, {_date_words(r['ts'], now, lang)}." if r else ""


def lead_html():
    """The page's first sentence, both languages (shown as the copies of app_block are)."""
    return "".join(f'<p class="mut ms-app-{x}" lang={x} translate=no>{esc(T[x]["lead"])}</p>' for x in ("hr", "en"))


def pregled_html(lang, now=None):
    """For "Tržište danas" on /pregled: one line when a big date is at most 7 days away, and the link to /trziste. Both are
    hidden from a role that cannot open the page (ui/html._role_cls reads league/roles.PAGES)."""
    from ui import html as page
    t, now = T[lang], now or time.time()
    cls, line = page._role_cls("/trziste"), ""
    try:
        r = next((r for r in V.sljedeci(now) if now < r["ts"] <= now + 7 * D), None)
        if r:
            line = (f'<p class="ms-hint{cls}">'
                    + esc(t["line"].format(x=t["line_k"][r["vrsta"]], t=full_when(r["ts"], lang))) + "</p>")
    except Exception as e:  # noqa: BLE001 - the link stays
        print(f"pregled: sljedeći datum: {type(e).__name__}: {e}"[:200], flush=True)
    return line, f'<a class="ms-acc{cls}" href="/trziste">{esc(t["link"])}</a>'
