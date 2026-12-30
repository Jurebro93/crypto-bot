"""Words of a finished page that speak of the old look, and what stands there in the new one (29.12.2026., after three reviews). The pages are built and stored in the
words of the old look (ui/ekran.py), so with {"tko": "nitko"} every byte is the old one; what the new look says in other words is here, in one place, or in the files
that only the new look has (ui/danas.py, ui/coini.py, ui/nauceno.py, NOVI in ui/html.py).

    zamijeni(html, path, lang)    the page of a reader of the new look in its words

RIJECI: pages that write both languages themselves: (which pages, {language: ((as it stands, what stands there now), ...)}). PREVEDENO: words of pages that are written in
Croatian and translated on their way out: (as written, the same now or "" when only the English is new, the same now in English); an English page has the first as the
dictionaries have it, or still in Croatian."""
import datetime as dt
import re
from zoneinfo import ZoneInfo

from ui import i18n
from ui.html import esc

RIJECI = (
    # the coins are called what the menu calls them; "O projektu" on the page of a coin stays, that part is about the project
    (("/pregled", "/projekti", "/trziste"), {
        "hr": (("svi projekti zajedno", "svi veliki coini zajedno"), ("Dodirni projekt za više.", "Dodirni coin za više."), ("Samo ovaj projekt, unutar raspona", "Samo ovaj coin, unutar raspona"),
               ("Svi projekti na jednom grafu", "Svi coini na jednom grafu"), ("cijena tog projekta", "cijena tog coina"), ("rađena na projektima", "rađena na coinima"),
               ("<th>Projekt</th>", "<th>Coin</th>"), ("<td>Svi projekti</td>", "<td>Svi coini</td>"), ("rećina projekata", "rećina coina"),
               ("rećine projekata", "rećine coina"), ("Kad je projekt zadnjih", "Kad je coin zadnjih"), ("Za ovaj projekt još", "Za ovaj coin još")),
        "en": (("all projects together", "all big coins together"), ("Tap a project for more.", "Tap a coin for more."), ("This project alone, inside the range", "This coin alone, inside the range"),
               ("All projects on one chart", "All coins on one chart"), ("the price of that project", "the price of that coin"), ("We checked projects that are large", "We checked coins that are large"),
               ("<th>Project</th>", "<th>Coin</th>"), ("<td>All projects</td>", "<td>All coins</td>"), ("third of the projects", "third of the coins"), ("When the project did", "When the coin did"),
               ("prices of this project", "prices of this coin"))}),
    # what moves the market we do not know (Naučeno), so no heading promises it; who pays whom is said without the traders' words; "Raspoloženje" is the view with what
    # the accounts on X think, so in Makro the index has its own name; an average above another one says nothing of where the price goes: no arrow and no "down" beside a coin
    (("/trziste",), {
        "hr": (("Što sada pokreće Bitcoin i druge velike valute i što to znači za memecoine.", "Što je s Bitcoinom, velikim coinima i memecoinima."), ("Zašto se tržište kreće", "Što još gledamo"),
               ("Pozitivan, ali malen: oni", "Oni"), ("Pozitivan i povišen: oni", "Oni"), ("Negativan: oni", "Oni"), (" (longovi plaćaju shortovima)", ""), (" (shortovi plaćaju longovima)", ""),
               (": gomila je nagnuta prema longu", ""), (": gomila je nagnuta prema shortu", ""), (", ali gomila je i dalje nagnuta prema longu", ""), (", ali gomila je i dalje nagnuta prema shortu", ""),
               ("Iznad nule longovi plaćaju shortovima, ispod nule shortovi longovima.", "Iznad nule plaćaju oni koji se klade na rast, ispod nule oni koji se klade na pad."),
               ("<b>Raspoloženje</b>", "<b>Strah i pohlepa</b>"),
               ("<i>↑</i>gore", "iznad"), ("<i>↓</i>dolje", "ispod"), ("<i>→</i>jednako", "jednako"), (">Trend<", ">Prosjek<"), (": trend gore,", ": iznad prosjeka,"), (": trend dolje,", ": ispod prosjeka,"),
               ("Gore: prosječna", "Iznad: prosječna"), ("Dolje: prosječna", "Ispod: prosječna"),
               ("trgovanja na Binanceu", "trgovanja na jednoj velikoj burzi"), ("Broji se samo Binance.", "Broji se samo jedna velika burza."), ("Prekratko je na Binanceu da bi se vidjelo.", "Prenov je da bi se vidjelo.")),
        "en": (("What moves Bitcoin and the other large coins now, and what it means for memecoins.", "How Bitcoin, the big coins and the memecoins are doing."), ("Why the market moves", "What else we look at"),
               ("Positive but small: those", "Those"), ("Positive and elevated: those", "Those"), ("Negative: shorts pay longs, so those", "Those"), (" (longs pay shorts)", ""),
               (": the crowd leans long", ""), (": the crowd leans short", ""), (", but the crowd still leans long", ""), (", but the crowd still leans short", ""), ("<b>Mood</b>", "<b>Fear and greed</b>"),
               ("Above zero longs pay shorts, below zero shorts pay longs.", "Above zero those who bet on a rise pay, below zero those who bet on a fall."),
               ("<i>↑</i>up", "above"), ("<i>↓</i>down", "below"), ("<i>→</i>level", "level"), (">Trend<", ">Average<"), (": trend up,", ": above average,"), (": trend down,", ": below average,"),
               ("Up: the average", "Above: the average"), ("Down: the average", "Below: the average"),
               ("of the trading on Binance", "of the trading on one large exchange"), ("Only Binance is counted.", "Only one large exchange is counted."), ("Too new on Binance to tell.", "Too new to tell."))}),
    (("/pojmovnik",), {"hr": (('<a href="/">Pregled</a>', '<a href="/">Danas</a>'),), "en": (('<a href="/">Overview</a>', '<a href="/">Today</a>'),)}),
    # there is no notice of our conclusion any more (upozorenja/izvori.zak)
    (("/obavijesti",), {"hr": (("Nagli skok ili pad Bitcoina i kad se promijeni naš zaključak.", "Nagli skok ili pad Bitcoina."),),
                        "en": (("A sudden Bitcoin jump or fall, and when our conclusion changes.", "A sudden jump or fall of Bitcoin."),)}),
    (("/token/",), {"hr": (("među tokenima ni na Pregledu", "među memecoinima ni na ekranu Danas"),), "en": (("among the tokens or on the Overview", "among the memecoins or on Today"),)}),
)
PREVEDENO = (
    (("/",), (("Gleda influencere, novčanike, provjeru ruga, kripto tržište, launchpade i tokene.", "Vidi Danas, Tržište, Coine, Memecoine i Račun.", "Sees Today, Market, Coins, Memecoins and Account."),
              # the answers that are no page (404, 503) come untranslated: a reader of English met Croatian ones
              ("Nema te stranice", "", "There is no such page"), ("Stranica se trenutno slaže", "", "The page is being put together"),
              ("Poslužitelj je zauzet drugim poslom; stranica se gradi u pozadini i ova se sama osvježava za 20 s. Pokušaj ponovno za minutu ako se ne pojavi.", "",
               "The server is busy with another job; the page is being built in the background and this one reloads itself in 20 s. Try again in a minute if it does not appear."),
              ("Ništa nije pronađeno. Probaj kraći dio imena, ticker bez $ ili cijelu adresu.", "", "Nothing was found. Try a shorter part of the name, a ticker without $ or a whole address."))),
)


# the end of a UTC day, which these pages name in the time of Zagreb, as the top bar names it
U_UTC = re.compile(r"\b(\d{1,2}) ([A-Z][a-z]{2}) at \d{1,2}:00 in Zagreb")
IDUCI = re.compile(r"u iduća 3 dana|idućih dana|over the next 3 days|in the next days")
VEZA = {"hr": ("Poznati influenceri postaju optimističniji nakon što je Bitcoin već porastao.", " Kamo će cijena, iz toga se ne vidi."),
        "en": ("Well-known influencers turn more optimistic after Bitcoin has already risen.", " It does not show where the price goes.")}


def veze(html, lang):
    """Makro, the row "Što se s čim poklapa": a link with the days to come is a direction, so it is left out here as in the notices (upozorenja/izvori.korel). The line of
    the row is the checked conclusion that opens the block, else the first link that is left."""
    from ui.makrosit import KOR_PRVO
    i = html.find("<details class=mk-z id=g-kor>")
    if i < 0:
        return html
    glava, redak, m = html[:i], html[i:], re.search(r"<ul class=kcl>(.*?)</ul>", html[i:], re.S)
    ostalo = [x for x in re.findall(r"<li>.*?</li>", m[1], re.S) if not IDUCI.search(x)] if m else []
    if m:
        redak = redak.replace(m[0], f"<ul class=kcl>{''.join(ostalo)}</ul>" if ostalo else "", 1)
    a, b, _n = map(esc, KOR_PRVO[lang])
    linija = esc(VEZA[lang][0] + VEZA[lang][1] * (b in redak)) if a in redak else ostalo[0][4:-5] if ostalo else ""
    if m or linija:
        redak = re.sub(r"<small>.*?</small>(?=</summary>)", lambda _m: f"<small>{linija}</small>" if linija else "", redak, count=1, flags=re.S)
    return glava + redak


# Raspoloženje (/kol#makro): what the accounts expect in the words of everybody, "bikovski" and "bik" are the traders'. Read from the numbers and the classes of the finished page,
# since its words may be the translator's
MISLE = {
    "hr": dict(recenica="Od {n} {racuna} što misle o tržištu, {a} {a_} rast, a {b} pad{c}. To su njihova mišljenja, ne naša procjena.", ostali="; {c} ne {c_} ni jedno ni drugo", stanje=" Stanje {t}.",
               racuna=("poznatog računa koji je zadnjih 7 dana rekao", "poznata računa koja su zadnjih 7 dana rekla", "poznatih računa koji su zadnjih 7 dana rekli"), glagol=("očekuje", "očekuju", "očekuje"),
               good=("Nešto više ih očekuje rast", "Većina očekuje rast"), bad=("Nešto više ih očekuje pad", "Većina očekuje pad"), strane="{a}\u00a0% očekuje rast · {b}\u00a0% pad",
               strana=dict(good="Očekuju rast", bad="Očekuju pad"), svi=dict(good="svi očekuju rast", bad="svi očekuju pad"), stupci=("Rast", "Pad"), biljeska="Rast i pad: udio među računima koji očekuju jedno ili drugo."),
    "en": dict(recenica="Of {n} {racuna} what they think of the market, {a} {a_} a rise and {b} a fall{c}. These are their opinions, not our estimate.", ostali="; {c} {c_} neither", stanje=" As of {t}.",
               racuna=("well-known account that said in the last 7 days",) + ("well-known accounts that said in the last 7 days",) * 2, glagol=("expects", "expect", "expect"),
               good=("Somewhat more expect a rise", "Most expect a rise"), bad=("Somewhat more expect a fall", "Most expect a fall"), strane="{a}% expect a rise · {b}% a fall",
               strana=dict(good="Expect a rise", bad="Expect a fall"), svi=dict(good="all expect a rise", bad="all expect a fall"), stupci=("Rise", "Fall"), biljeska="Rise and fall: the share among the accounts that expect one or the other.")}


def raspolozenje(html, lang):
    """The macro pane of /kol: its first sentence is counted from the table of the last 7 days below it, not from the ten most accurate accounts, whose neutral number stood over
    "Jasno bikovski"; the line that said the first card once more goes, and the one with the weights (27.11.: users see results, never weights)."""
    from makroinf.mood import MOOD_RULES as R, VERDICT
    from ui.btcminuta import plural, when
    i, t = html.find("id=kl-makro"), MISLE[lang]
    if i < 0:
        return html
    glava, o = html[:i], html[i:]
    k = o.find('id="makro-teme"')
    svi = re.findall(r"<td class='good'>[^<]*</td><td class=n>(\d+)</td>.*?<td class='bad'>[^<]*</td><td class=n>(\d+)</td>.*?<td class=''>[^<]*</td><td class=n>(\d+)</td>", o[:k] if k > 0 else o, re.S)
    if svi:                                            # the last one is of the 7 days
        a, b, c = map(int, svi[-1])
        m = re.search(r'<p class="kl-mak">([^<]*)</p>', o)
        kad = m and re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\D{1,6}(\d{1,2}):(\d\d)", m[1])
        s = t["recenica"].format(n=a + b + c, racuna=plural(a + b + c, t["racuna"], lang), a=a, a_=plural(a, t["glagol"], lang), b=b, c=t["ostali"].format(c=c, c_=plural(c, t["glagol"], lang)) if c else "")
        if kad:
            d, mj, g, h, mi = map(int, kad.groups())
            s += t["stanje"].format(t=when(dt.datetime(g, mj, d, h, mi, tzinfo=ZoneInfo("Europe/Zagreb")).timestamp(), lang))
        o = o.replace(m[0], f'<p class="kl-mak">{esc(s)}</p>', 1) if m else o
    rijec = lambda boja, x, y: t[boja][max(int(x), int(y)) >= 100 * R["clear"]]   # noqa: E731
    o = re.sub(r"<p class=mi-rule style=[^>]*>[^<]*</p>", "", o, count=1)
    o = re.sub(r"(<div class=v><i class='(good|bad)'></i>)[^<]*(</div>.*?<div class=w><b>)(\d+)\D+(\d+)", lambda m: f"{m[1]}{rijec(m[2], m[4], m[5])}{m[3]}{m[4]} {m[5]}", o, flags=re.S)
    o = re.sub(r"<div class=w>[^<]+<b>[^<]*</b>[^<]*</div>", "", re.sub(r"(<div class=w><b>)(\d+)\D+(\d+)[^<]*", lambda m: m[1] + t["strane"].format(a=m[2], b=m[3]), o))
    o = re.sub(r"(<td class=n>(\d+)[\u00a0 ]?%</td><td class=n>(\d+)[\u00a0 ]?%</td><td class='(good|bad)'>)[^<]*", lambda m: m[1] + rijec(m[4], m[2], m[3]), o)
    o = re.sub(r"(<td class='(good|bad)'>)[^<]*(?=</td><td class=n>\d+</td>)", lambda m: m[1] + t["strana"][m[2]], o)
    # the topics of the day: which side most of their accounts are on, and in the closed table how many of each
    rijeci = {**VERDICT[lang], "jasno_bik": t["good"][1], "blago_bik": t["good"][0], "blago_medvjed": t["bad"][0], "jasno_medvjed": t["bad"][1]}
    strane = {VERDICT[j][k].lower(): x[0].lower() + x[1:] for j in VERDICT for k, x in rijeci.items()}
    o = re.sub(r"(<div class=m>[^<]* · )([^<·]+)(?=</div>)", lambda m: m[1] + strane.get(m[2].strip().lower(), m[2]), o)
    o = re.sub(r"<td class=(good|bad)>[^<]*(?=</td><td class=n>)", lambda m: f"<td class={m[1]}>{t['strana'][m[1]]}", o)
    for j, (rx, boja) in enumerate((("Bikovski|Bullish", "good"), ("Medvjeđi|Bearish", "bad"))):
        o = re.sub(rf'(id="makro-konsenzus".*?<div class="ms-name"><span>)(?:{rx})(?=</span>)', lambda m: m[1] + t["strana"][boja], o, count=1, flags=re.S)
        o = re.sub(rf"\((?:svi|all) (?i:{rx})\)", lambda m: f"({t['svi'][boja]})", o)
        o = re.sub(rf"(<div class=mi-who><b>)(?:{rx})(?= · )", lambda m: m[1] + t["strana"][boja], o)
        o = re.sub(rf"(<th class=n>)(?:{('Bik|Bull', 'Medvjed|Bear')[j]})\w*(?=</th>)", lambda m: m[1] + t["stupci"][j], o)
    return glava + o.replace("Bik i medvjed: udio među računima s jasnom stranom.", t["biljeska"])


def zamijeni(html, path, lang):
    if path == "/trziste":
        html = veze(html, lang)
    elif path == "/kol":
        html = raspolozenje(html, lang)
    for putevi, parovi in RIJECI:
        if path.startswith(putevi):
            for staro, novo in parovi[lang]:
                html = html.replace(staro, novo)
    if lang == "en" and path.startswith(("/projekti", "/trziste")):
        html = U_UTC.sub(r"\2 \1, 0:00 UTC", html)
    for putevi, redovi in PREVEDENO:
        if path.startswith(putevi):
            for staro, *novo in redovi:
                novo = novo[lang == "en"]
                for x in {staro, i18n.kako_pise(staro)} if lang == "en" else [staro] * bool(novo):
                    html = html.replace(esc(x), esc(novo))
    return html
