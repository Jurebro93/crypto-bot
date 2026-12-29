"""What the accounts on X write about failed bets with borrowed money and about the US Bitcoin funds, drawn from the one stored row of
makroinf/xpise.py. No network, no AI. (28.12.2026.)

  redak(lang, d)           (one sentence, the block) for a row of its own on Tržište > Makro (ui/trzisteapp.REDOVI)
  blok(lang, d, ...)       the block alone: the sentences, what they are worth, and the posts closed under "Prikaži brojke"
  fond_blok(lang, d)       the funds alone, for the row "Ulazi li novac"
  sada(lang, d)            the sentence for the page "Sada", "" on a day without a clear majority
  kol(d)                   the block in both languages for the Makro tab of /kol
  javno(lang, d)           what the public macro page may show, under a heading: how many accounts write what. No amount, no account, no post

These are other people's words and the page must never lose that: "pišu", never "je"; "nismo provjerili"; nothing about where the price goes. "Mirno na X-u" only
when nobody wrote anything: accounts that write how much failed and not whose are told as such.
d: makroinf/xpise.load(); without it the functions read it themselves, where posts from X may stand (makrosit/izvori.json). iznos=False: the charts of
likvidacije/ show the amounts of lost bets, so this block does not write a second one. fondovi=False: the funds stand in their own row. naslov=True: a small
heading of its own, for a row that holds other blocks too."""
import datetime
from urllib.parse import quote

from makroinf.xpise import MIN_CITANO
from ui import xsvjeze
from ui.html import esc
from ui.zakljucci import mnozina

PRIJE_D = 45          # the last clear day is worth a word only when it is not older
NAJVISE_OBJAVA = 12   # posts listed under one heading; the heading has the full count

T = {
    "hr": dict(
        naslov="Što pišu računi na X-u", kol="Što pišu o propalim okladama", cije="Čije su oklade propale",
        vecina="Računi na X-u pišu da su najviše propadale oklade na {strana}. Tako {kaze} {k} od {n} računa koji su o tome pisali.",
        svi="Računi na X-u pišu da su propadale oklade na {strana}. Tako kažu svi računi koji su o tome pisali, njih {n}.",
        oba="Računi na X-u pišu da su propadale i oklade na rast i oklade na pad. Tako {kaze} {k} od {n} računa koji su o tome pisali.",
        oba_svi="Računi na X-u pišu da su propadale i oklade na rast i oklade na pad. Tako kažu svi računi koji su o tome pisali, njih {n}.",
        podijeljeno="Računi na X-u ne slažu se čije su oklade propale: {popis}.", dio=dict(long="na rast", short="na pad", obje="i jedne i druge"),
        premalo="Premalo podataka: čije su oklade propale {pise} samo {n} od {N} računa.",
        nejasno="O propalim okladama {pise} {m} od {N} računa, ali iz objava nije jasno čije su bile.",
        nitko="Mirno na X-u: u objavama {N} računa nismo našli da netko piše o propalim okladama s posuđenim novcem.",
        skuplja="Podaci se još skupljaju.", staro="Objave smo zadnji put brojili {d}",
        prije="Zadnji jasan dan bio je {d}: većina onih koji su o tome pisali rekla je da propadaju oklade na {strana}.",
        strana=dict(long="rast", short="pad"),
        iznos="Najmanje {m} računa {pise} da su u 24 sata propale {sto} vrijedne {x}.",
        sto={None: "oklade s posuđenim novcem", "long": "oklade na rast", "short": "oklade na pad"},
        plus=("Računi na X-u pišu da se preko američkih fondova za Bitcoin {kad} više kupovalo nego prodavalo.", "Najmanje {m} računa {pise} da je ušlo {x} više nego što je izašlo."),
        minus=("Računi na X-u pišu da se preko američkih fondova za Bitcoin {kad} više prodavalo nego kupovalo.", "Najmanje {m} računa {pise} da je izašlo {x} više nego što je ušlo."),
        u_danu="u jednom danu", objave_od=" (objave od {d})",
        sada="Računi na X-u pišu da su propadale oklade s posuđenim novcem, najviše one na {strana}. Tako {kaze} {k} od {n} računa koji su o tome pisali (objave do {d}).",
        sada_svi="Računi na X-u pišu da su propadale oklade na {strana} s posuđenim novcem. Tako kažu svi računi koji su o tome pisali, njih {n} (objave do {d}).",
        kopije="Prepisane objave ne brojimo.", nismo="Ovo pišu drugi, mi to nismo provjerili.", kamo="To ne govori kamo ide cijena.",
        slazu="Često pišu prema istim brojkama, pa to što se slažu nije dokaz.", ista="Računi često prepisuju istu brojku, pa to što se slažu nije dokaz.",
        sto_je="Tko se kladi posuđenim novcem, gubi okladu čim cijena ode dovoljno u krivu stranu: burza je sama zatvori. To se zove likvidacija.",
        razdoblje="Objave {N} računa u 24 sata do {d}.", oko="oko {x}", od_do="od {a} do {b}",
        brojke="Prikaži brojke", long="Pišu da su propale oklade na rast", short="Pišu da su propale oklade na pad", obje="Pišu da su propale i jedne i druge",
        nije="Pišu da su oklade propale, ali nije jasno čije",
        r_iznos="Pišu koliko je propalo u 24 sata", r_fond="Pišu o fondovima", objava="objava na X-u", jos="i još {n}"),
    "en": dict(
        naslov="What accounts on X write", kol="What they write about failed bets", cije="Whose bets failed",
        vecina="Accounts on X write that mostly bets on {strana} failed. {k} of the {n} accounts that wrote about it say so.",
        svi="Accounts on X write that bets on {strana} failed. All {n} accounts that wrote about it say so.",
        oba="Accounts on X write that both bets on a rise and bets on a fall failed. {k} of the {n} accounts that wrote about it say so.",
        oba_svi="Accounts on X write that both bets on a rise and bets on a fall failed. All {n} accounts that wrote about it say so.",
        podijeljeno="Accounts on X do not agree on whose bets failed: {popis}.", dio=dict(long="bets on a rise", short="bets on a fall", obje="both"),
        premalo="Too little data: only {n} of {N} accounts {pise} whose bets failed.",
        nejasno="{m} of {N} accounts {pise} about failed bets, but the posts do not make clear whose they were.",
        nitko="Quiet on X: in the posts of {N} accounts we found nobody writing about failed bets with borrowed money.",
        skuplja="Data is still being collected.", staro="We last counted the posts on {d}.",
        prije="The last clear day was {d}: most of those who wrote about it said that bets on {strana} were failing.",
        strana=dict(long="a rise", short="a fall"),
        iznos="At least {m} accounts write that in 24 hours {sto} worth {x} failed.",
        sto={None: "bets with borrowed money", "long": "bets on a rise", "short": "bets on a fall"},
        plus=("Accounts on X write that {kad} more was bought than sold through the US Bitcoin funds.", "At least {m} accounts write that {x} more came in than went out."),
        minus=("Accounts on X write that {kad} more was sold than bought through the US Bitcoin funds.", "At least {m} accounts write that {x} more went out than came in."),
        u_danu="in one day", objave_od=" (posts of {d})",
        sada="Accounts on X write that bets with borrowed money failed, mostly those on {strana}. {k} of the {n} accounts that wrote about it say so (posts up to {d}).",
        sada_svi="Accounts on X write that bets on {strana} with borrowed money failed. All {n} accounts that wrote about it say so (posts up to {d}).",
        kopije="Copied posts are not counted.", nismo="This is what others write; we have not checked it.", kamo="It does not say where the price goes.",
        slazu="They often go by the same numbers, so their agreement is no proof.", ista="Accounts often copy the same number, so their agreement is no proof.",
        sto_je="If you bet with borrowed money, you lose the bet as soon as the price goes far enough the wrong way: the exchange closes it by itself. That "
               "is called a liquidation.",
        razdoblje="Posts of {N} accounts in the 24 hours to {d}.", oko="about {x}", od_do="{a} to {b}",
        brojke="Show the numbers", long="They write that bets on a rise failed", short="They write that bets on a fall failed",
        obje="They write that both failed", nije="They write that bets failed, but it is not clear whose", r_iznos="They write how much failed in 24 hours", r_fond="They write about the funds",
        objava="post on X", jos="and {n} more"),
}
_MJ = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")

CSS = """
.xp-g{font-size:17px;line-height:1.45;margin:0 0 6px}.xp-m{font-size:14px;line-height:1.45;color:var(--mut);margin:0 0 8px}
.ms .xp-h{font-size:19px;line-height:1.3;font-weight:700;color:var(--fg);margin:0 0 6px;letter-spacing:-.01em}.mk-b .xp-g{color:var(--fg)}
.ms .xp-d{padding:16px;display:block;margin:0 0 14px;scroll-margin-top:80px}.ms .mk-b .xp-d{padding:0;border:0;border-radius:0;margin:0 0 26px;scroll-margin-top:125px}
.ms .lq-2x>.xp-d{margin:0}@media(min-width:900px){.ms .xp-d{padding:20px 22px}.ms .mk-b .xp-d{padding:0}.lq-2x>.xp-d{grid-column:1/-1;order:-1}}
.ms details.xp-b{border:0;padding:0;margin:0;background:none}
.xp-b>summary,.ms .xp-b>summary{cursor:pointer;color:var(--acc);font-size:15px;font-weight:500;min-height:44px;padding:0;display:flex;align-items:center;gap:9px;list-style:none}
.xp-b>summary::-webkit-details-marker{display:none}
.xp-b>summary:after,.ms .xp-b>summary:after{content:"";flex:none;width:7px;height:7px;border:solid currentColor;border-width:0 2px 2px 0;transform:rotate(45deg) translate(-2px,-2px);background:none}
.xp-b[open]>summary:after,.ms .xp-b[open]>summary:after{transform:rotate(225deg) translate(-2px,-2px)}
.xp-b h4{font-size:14px;font-weight:600;margin:12px 0 2px}.xp-o{display:flex;flex-wrap:wrap;gap:0 14px;margin:0;padding:0;list-style:none}
.xp-o a{display:inline-flex;align-items:center;gap:6px;min-height:44px;color:var(--acc);text-decoration:none;font-size:15px;max-width:100%;overflow-wrap:anywhere}
.xp-o .xp-j{display:flex;align-items:center;min-height:44px;color:var(--mut);font-size:14px}
.xp-o small{color:var(--mut);font-size:13px;white-space:nowrap}
"""


def _t(lang):
    return T["en" if lang == "en" else "hr"]


def _citaj(d, mjesto="app"):
    """The stored row, None where posts from X may not stand (makrosit/izvori.json); a row that was handed over is taken as it is."""
    if d is not None:
        return d
    from makroinf import xpise
    from makrosit import izvori
    return xpise.load() if izvori.smije(("x",), mjesto) else None


def _staro(d, lang):
    """The dated sentence of an old reading: that of ui/xsvjeze when no posts arrive, as on the other pages; when they do and only the counting stands still, its day."""
    return xsvjeze.napomena("makro", lang) or _t(lang)["staro"].format(d=xsvjeze.dan(d["t"], lang))


def _kada(ts, lang):
    """"28.12. 06:05" in Zagreb, as the days of ui/xsvjeze; "28 Dec 05:05 UTC" for the English reader, as in the charts beside it."""
    if lang == "en":
        return datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%d %b %H:%M UTC").lstrip("0")
    try:
        from zoneinfo import ZoneInfo
        zona = ZoneInfo("Europe/Zagreb")
    except Exception:  # noqa: BLE001 - no time zone data: UTC, as xsvjeze.dan
        zona = datetime.timezone.utc
    return f"{xsvjeze.dan(ts, lang)} {datetime.datetime.fromtimestamp(int(ts), zona):%H:%M}"


def _novac(x, lang, znam=2):
    """"580 mil. $" / "$580M", "4,1 mlrd. $" / "$4.1B": only `znam` leading digits, because the posts round too."""
    for dio, hr, en in ((1e6, "mil.", "M"), (1e9, "mlrd.", "B")):
        dec = znam - len(str(int(x / dio)))
        v = round(x / dio, dec)
        if v < 1000:
            break
    s = f"{v:.{max(0, dec)}f}"
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return f"${s}{en}" if lang == "en" else f"{s.replace('.', ',')}\u00a0{hr}\u00a0$"


def _raspon(g, lang, znam=2):
    t, a, b = _t(lang), _novac(g["od"], lang, znam), _novac(g["do"], lang, znam)
    if a == b or g["do"] / g["od"] <= 1.05:
        return t["oko"].format(x=_novac(g["sredina"], lang, znam))
    ja, jb = a.partition("\u00a0"), b.partition("\u00a0")
    return t["od_do"].format(a=ja[0] if lang != "en" and ja[2] == jb[2] else a, b=b)


def _kaze(n, lang):
    return ("says" if n == 1 else "say") if lang == "en" else mnozina(n, "kaže", "kažu", "kaže")


def _pise(n, lang):
    return ("writes" if n == 1 else "write") if lang == "en" else mnozina(n, "piše", "pišu", "piše")


def _slaganje(d, lang):
    """(the name of the sentence, what goes into it) on a day when most say the same, else None."""
    if d["stanje"] not in ("vecina", "obje"):
        return None
    vecina, n = d["stanje"] == "vecina", d["long"] + d["short"] + d["obje"]
    k = d[d["vodi"] if vecina else "obje"]
    return (("vecina", "svi") if vecina else ("oba", "oba_svi"))[k == n], dict(strana=_t(lang)["strana"].get(d["vodi"]), k=k, n=n, kaze=_kaze(k, lang), d=xsvjeze.dan(d["t"], lang))


def _razlaz(d, lang):
    """"4 kažu na rast, 3 na pad, a 2 i jedne i druge": who says what on a day when they do not agree."""
    t = _t(lang)
    x = [(d[k], t["dio"][k]) for k in ("long", "short", "obje") if d[k]]
    x = [f"{n} {_kaze(n, lang)} {sto}" if lang == "en" or not i else f"{n} {sto}" for i, (n, sto) in enumerate(x)]
    return ", ".join(x[:-1]) + (" and " if lang == "en" else ", a ") + x[-1]


def recenice(d, lang="hr", iznos=True, fondovi=True):
    """{"glavna", "prije", "iznos", "fond"}: finished sentences, "" for a part with nothing to say."""
    t, out = _t(lang), dict(glavna="", prije="", iznos="", fond="")
    n, N, s = d["long"] + d["short"] + d["obje"], d["racuna"], _slaganje(d, lang)
    if s:
        out["glavna"] = t[s[0]].format(**s[1])
    elif d["stanje"] == "podijeljeno":
        out["glavna"] = t["podijeljeno"].format(popis=_razlaz(d, lang))
    elif N < MIN_CITANO:
        out["glavna"] = t["skuplja"]
    else:
        m = d.get("nije") or 0
        out["glavna"] = t["premalo" if n else "nejasno" if m else "nitko"].format(n=n, m=m, N=N, pise=_pise(n or m, lang))
    p = d.get("prije")
    if p and d["stanje"] == "premalo" and d["t"] - p[0] <= PRIJE_D * 86400:
        out["prije"] = t["prije"].format(d=xsvjeze.dan(p[0] - 43200, lang), strana=t["strana"][p[1]])      # the day most of those 24 hours lie on
    g = d.get("iznos") if iznos else None
    if g:
        out["iznos"] = t["iznos"].format(m=g["racuna"], pise=mnozina(g["racuna"], "piše", "pišu", "piše"), sto=t["sto"][g["strana"]], x=_raspon(g, lang))
    out["fond"] = fond(lang, d) if fondovi else ""
    return out


def _fond(lang, d):
    """(the answer with whose words it is, the amount), ("", "") without at least two accounts that wrote the same."""
    d = _citaj(d)
    f = d and not d.get("staro") and d.get("fondovi")
    if not f:
        return "", ""
    t = _t(lang)
    kad = t["u_danu"] if not f["datum"] else f"on {f['datum'][1]} {_MJ[f['datum'][0] - 1]}" if lang == "en" else f"{f['datum'][1]}.{f['datum'][0]}."
    if not f["datum"]:
        kad += t["objave_od"].format(d=xsvjeze.dan(f["ts1"], lang))
    prva, druga = t["plus" if f["plus"] else "minus"]
    return prva.format(kad=kad), druga.format(m=f["racuna"], pise=mnozina(f["racuna"], "piše", "pišu", "piše"), x=_raspon(f, lang, 3))


def fond(lang="hr", d=None):
    return " ".join(x for x in _fond(lang, d) if x)


def fond_red(lang="hr", d=None):
    """The first sentence alone: the line of the row "Ulazi li novac"."""
    return _fond(lang, d)[0]


# ---------- the parts of the pages -------------------------------------------------------------------------------------------------

def _objave(naslov, redci, lang):
    """A heading with the number of posts and the posts: who, when, the way to X. The words of a post are never copied."""
    t = _t(lang)
    li = "".join(f'<li><a href="https://x.com/{quote(h)}/status/{quote(str(i))}" target=_blank rel="nofollow noopener" aria-label="@{esc(h)}, {t["objava"]}">'
                 f'@{esc(h)} <small>{_kada(ts, lang)}</small></a></li>' for i, h, ts in redci[:NAJVISE_OBJAVA])
    if len(redci) > NAJVISE_OBJAVA:
        li += f"<li class=xp-j>{esc(t['jos'].format(n=len(redci) - NAJVISE_OBJAVA))}</li>"
    return f"<h4>{esc(naslov)} · {len(redci)}</h4><ul class=xp-o>{li}</ul>" if redci else ""


def _razdoblje(d, lang, kada=None):
    """Whose posts and until when (the day alone, or with the hour); a Croatian day ends with its own dot."""
    return _t(lang)["razdoblje"].format(N=d["racuna"], d=kada or xsvjeze.dan(d["t"], lang)).replace("..", ".")


def _sitno(d, lang, kada=None, brojka=False):
    """The line under the sentence: whose posts until when and, when somebody wrote something, what is counted and what it is worth. That their agreement proves nothing is said only
    when they agree: on a side, or (brojka) on a number that stands above."""
    t = _t(lang)
    slazu = t["ista"] if brojka else t["slazu"] if d["stanje"] in ("vecina", "obje") else ""
    return " ".join(x for x in (_razdoblje(d, lang, kada), *((t["kopije"], t["nismo"], slazu, t["kamo"]) if d["objave"] or brojka else ())) if x)


def _brojke(d, lang, iznos, fondovi):
    t = _t(lang)
    out = [_objave(t[k], [o[:3] for o in d["objave"] if o[3] == z], lang) for k, z in (("long", "long"), ("short", "short"), ("obje", "obje"), ("nije", "?"))]
    return "".join(out) + _skupina(iznos and d.get("iznos"), "r_iznos", lang) + _skupina(fondovi and d.get("fondovi"), "r_fond", lang)


def _skupina(g, naslov, lang):
    return _objave(_t(lang)[naslov], list(zip(g["ids"], g["h"], g["tss"])), lang) if g else ""


def _zatvoreno(lang, sadrzaj):
    return f"<details class=xp-b><summary>{_t(lang)['brojke']}</summary>{sadrzaj}</details>" if sadrzaj else ""


def _okvir(lang, dio):
    """Beside other blocks: a heading of its own and the anchor g-cije. Between the two charts of likvidacije/ (ui/likvidacije.html) it stands under the first one on a phone, so
    that the chart is on the screen when the row opens, and above both of them where there is room for two in a line."""
    return f"<section class='msc xp-d' id=g-cije><h3 class=xp-h>{esc(_t(lang)['cije'])}</h3>{dio}</section>"


def blok(lang="hr", d=None, iznos=True, fondovi=True, receno="", naslov=False):
    """The block; "" when nothing was ever read. receno: what the row above it says already, so it is not said twice. naslov: under a small heading of its own, in a
    row that has said above what a failed bet is."""
    d = _citaj(d)
    if not d:
        return ""
    t = _t(lang)
    if d.get("staro"):       # nothing about today
        dio = f"<p class=xp-g>{esc(_staro(d, lang))}</p>"
    else:
        s = recenice(d, lang, iznos, fondovi)
        s["glavna"] = s["glavna"].removeprefix(receno).strip()
        malo = " ".join(x for x in (s["prije"], _sitno(d, lang, _kada(d["t"], lang), bool(s["iznos"] or s["fond"]))) if x)
        br = _brojke(d, lang, iznos, fondovi)
        dio = ("".join(f"<p class=xp-g>{esc(s[k])}</p>" for k in ("glavna", "iznos", "fond") if s[k]) + f"<p class=xp-m>{esc(malo)}</p>"
               + _zatvoreno(lang, br and ("" if naslov else f"<p class=xp-m>{esc(t['sto_je'])}</p>") + br))
    return _okvir(lang, dio) if naslov else dio


def fond_blok(lang="hr", d=None):
    """"" without at least two accounts that wrote the same."""
    d, t = _citaj(d), _t(lang)
    s = fond(lang, d) if d else ""
    return s and f"<p class=xp-g>{esc(s)}</p><p class=xp-m>{esc(' '.join((t['nismo'], t['ista'], t['kamo'])))}</p>" + _zatvoreno(lang, _skupina(d["fondovi"], "r_fond", lang))


def redak(lang, d=None):
    """(the row's one sentence, its block); ("", "") while there is nothing (the row then says that data is still being collected)."""
    d = _citaj(d)
    if not d:
        return "", ""
    if d.get("staro"):
        return _staro(d, lang), blok(lang, d)
    prva = recenice(d, lang)["glavna"].partition(". ")[0].rstrip(".") + "."
    return prva, blok(lang, d, receno=prva)


def sada(lang="hr", d=None):
    """Only a clear majority is news for the first screen. There the sentence stands alone, so it says itself which bets these are and until when the posts go: the reading can be
    thirty hours old."""
    d = _citaj(d)
    if not d or d.get("staro") or d["stanje"] != "vecina":
        return ""
    ime, x = _slaganje(d, lang)
    return _t(lang)["sada_svi" if ime == "svi" else "sada"].format(**x)


def kol(d=None, iznos=True):
    """The Makro tab of /kol: both languages with their headings, because nobody translates what is written by hand."""
    from ui import redak as R
    d = _citaj(d)
    if not d:
        return ""
    return ('<div id="makro-pise">' + "".join(f'<div class="zk-{j}" lang={j} translate=no>{R.section(T[j]["kol"])}{blok(j, d, iznos)}</div>' for j in ("hr", "en"))
            + f"</div><style>{CSS}</style>")


def javno(lang="en", d=None):
    """The public page: how many accounts write what, over which day; "" without a clear picture."""
    d = _citaj(d, "javno")
    if not d or d.get("staro") or d["stanje"] == "premalo":
        return ""
    return _okvir(lang, f"<p class=xp-g>{esc(recenice(d, lang)['glavna'])}</p><p class=xp-m>{esc(_sitno(d, lang))}</p>")
