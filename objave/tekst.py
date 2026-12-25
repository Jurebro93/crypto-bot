"""The sentences of the drafts, Croatian and English, always from the numbers of cinjenice.py, and cist(): the last check.

Every text has the number, the period, the sample and what the number does not say, and fits one X post (NAJVISE characters, a
link counts as 23 there, a bare domain too). No advice, no promise about a price. A text that breaks a rule is not shown at all."""
import datetime as dt
import re
import unicodedata
from zoneinfo import ZoneInfo

from report.pregled import _date, _num, _pct, _pl

SITE = "https://memesonar.app"
NAJVISE, LINK_N = 280, 23
STRANICE = {"token": ("/hr/coin/{slug}", "/coin/{slug}"), "tokeni": ("/hr/solana-meme-coini", "/solana-meme-coins"),
            "bondanje": ("/hr/prezivljavanje-nakon-bondanja", "/graduation-survival"),
            "makro": ("/hr/makro-situacija", "/macro-situation")}
VODI = {"bondanje": "bondanje", "bitcoin": "makro", "raspolozenje": "makro"}      # the rest: the token's page or the list
NAZIV = {"volumen": "Dugo stalno trgovanje", "holderi": "Rekord holdera", "bondanje": "Nakon bondanja", "novcanici": "Novčanici s popisa",
         "namjesteni": "Namješteni tokeni", "bitcoin": "Bitcoin", "raspolozenje": "Raspoloženje tržišta"}
ZNAK_HR = {"namjesteno": "trgovanje izgleda namješteno", "bez_kupaca": "gotovo nema običnih kupaca", "u_rukama": "gotovo sve je kod nekoliko novčanika",
           "povezani": "najveći holderi izgledaju povezano", "malo_trgovaca": "malo novčanika radi većinu tradeova",
           "po_vlasniku": "premalo holdera za toliku vrijednost", "malo_kupaca": "malo običnih kupaca"}
ZNAK_EN = {"namjesteno": "trading that looks staged", "bez_kupaca": "almost no ordinary buyers", "u_rukama": "a few wallets holding almost everything",
           "povezani": "top holders that look connected", "malo_trgovaca": "a few wallets making most of the trades",
           "po_vlasniku": "too few holders for the value", "malo_kupaca": "few ordinary buyers"}
UZROK_HR = {("spot", 1): "stvarna kupnja", ("spot", -1): "stvarna prodaja", "leverage": "oklade posuđenim novcem", "squeeze": "prisilno zatvaranje oklada",
            "closing": "zatvaranje oklada"}
UZROK_EN = {("spot", 1): "real buying", ("spot", -1): "real selling", "leverage": "bets with borrowed money", "squeeze": "bets closed by force",
            "closing": "bets being closed"}


def _u(r, kind, zn):
    return r.get((kind, zn)) or r[kind]


def _pomak(x, lang):
    """+12 % / −8 % of a price: whole percents."""
    p = round(100 * x)
    s = ("+" if p > 0 else "−" if p < 0 else "") + _num(abs(p), lang)
    return s + (" %" if lang == "hr" else "%")


def _usd(x, lang):
    return f"{x} $" if lang == "hr" else f"${x}"


def _dolje(x):
    """Rounded DOWN to two digits: "at least" stays true."""
    x = int(x)
    k = 10 ** max(0, len(str(x)) - 2)
    return x // k * k


def _dm(ts, lang):
    """The day without the year."""
    s = _date(ts, lang)
    return s[:s.rindex(".", 0, -1) + 1] if lang == "hr" else s.rsplit(" ", 1)[0]


def _sat(ts, lang):
    """When it ended: Croatian time in Croatian, UTC in English."""
    if lang == "en":
        return f"{_dm(ts, 'en')}, {dt.datetime.fromtimestamp(ts, dt.timezone.utc):%H:%M} UTC"
    t = dt.datetime.fromtimestamp(ts, ZoneInfo("Europe/Zagreb"))
    return f"{t.day}.{t.month}. u {t:%H:%M} (Zagreb)"


def _hr(v, d):
    n = lambda x: _num(x, "hr")   # noqa: E731
    if v == "volumen":
        return (f"{d['sim']} već {n(d['n'])} {_pl(d['n'], 'hr', ('dan', 'dana', 'dana'))} nema dan s manje od {n(_dolje(d['min']))} $ trgovanja. To vrijedi za "
                f"{n(d['k'])} od {n(d['m'])} većih memeova s današnjeg popisa koje mjerimo toliko dugo (otpale ne brojimo). Cijena u tom razdoblju: {_pomak(d['px'], 'hr')}. Samo glavni pool, dio su možda botovi.")
    if v == "holderi":
        return (f"{d['sim']} ima {n(d['n'])} {_pl(d['n'], 'hr', ('holder', 'holdera', 'holdera'))}, najviše otkad brojimo (od {_date(d['od'], 'hr')}). Prije {d['dana']} "
                f"{_pl(d['dana'], 'hr', ('dan', 'dana', 'dana'))}: {n(d['n0'])}. Rekord sada ima {n(d['k'])} od {n(d['m'])} tokena s današnjeg popisa (otpale ne brojimo). Cijena u tom razdoblju: "
                f"{_pomak(d['px'], 'hr')}. Jedan čovjek može imati više novčanika.")
    if v == "bondanje":
        s = (f"Pratili smo {n(d['n'])} pump.fun {_pl(d['n'], 'hr', ('token', 'tokena', 'tokena'))} od bondanja, {_dm(d['od'], 'hr')} do {_dm(d['do'], 'hr')} "
             f"Dan kasnije živo: {_pct(d['p'], 'hr')}.")
        if d.get("n7"):
            s += f" Iz tjedna prije ({n(d['n7'])}) nakon 7 dana živo: {_pct(d['p7'], 'hr')}."
        return s + " Brojimo i mrtve. Živ = još se trguje i nije izgubio gotovo svu cijenu. Ne vidimo sva bondanja."
    if v == "novcanici":
        return (f"{n(d['n'])} {_pl(d['n'], 'hr', ('novčanik', 'novčanika', 'novčanika'))} s našeg popisa u jednom danu prvi put {_pl(d['n'], 'hr', ('kupio je', 'kupila su', 'kupilo je'))} "
                f"{d['sim']}. To ne govori kamo ide cijena. Ranije kupnje s popisa od {_date(d['od'], 'hr')} (isti token u danu je jedna): {n(d['m'])}, u plusu nakon troškova {n(d['k'])}. "
                f"Ako je cijena nestala, to je gubitak.")
    if v == "namjesteni":
        return (f"U zadnjih 7 dana provjerili smo {n(d['n'])} {_pl(d['n'], 'hr', ('meme token', 'meme tokena', 'meme tokena'))} na Solani. Sumnjivo izgleda njih {n(d['k'])}. "
                f"Najčešći znak ({n(d['kk'])}): {ZNAK_HR[d['kod']]}. To je procjena iz podataka, ne dokaz, i samo za tokene koje pratimo.")
    if v == "bitcoin":
        zn = 1 if d["pct"] > 0 else -1
        osn = {"big": "Raniji nagli pomaci iste vrste", "wide": "Raniji pomaci iste vrste", "all": "Raniji nagli pomaci u istom smjeru"}[d["osnova"]]
        if d["kind"] == "squeeze" and d["osnova"] != "all":       # nobody recorded back then who was forced: another kind, so it is named
            osn = {"closing": "Raniji pomaci uz zatvaranje oklada"}[d["kao"]]
        return (f"Bitcoin {'+' if zn > 0 else '−'}{_pct(abs(d['pct']), 'hr')} u {d['h']} h, do {_sat(d['kraj'], 'hr')}: {_num(d['p0'], 'hr')} → {_num(d['p1'], 'hr')} $. Što ga je nosilo: "
                f"{_u(UZROK_HR, d['kind'], zn)}.{' Više od pola već se vratilo.' if d['vraceno'] else ''} {osn} od {d['od']}.: {n(d['n'])}, dan kasnije viši u {n(d['k'])}. "
                f"To je prošlost, ne prognoza.")
    if v == "raspolozenje":
        return (f"Indeks straha i pohlepe: {d['v']} od 100. {'Strah' if d['s'] == 'strah' else 'Pohlepa'} traje {n(d['n'])} {_pl(d['n'], 'hr', ('dan', 'dana', 'dana'))} zaredom. "
                f"Od {d['od']}. bilo je {n(d['m'])} ranijih nizova, barem ovoliko dugih {n(d['k'])}. Bitcoin u ovom nizu: {_pomak(d['px'], 'hr')}. Izvor: alternative.me.")
    raise KeyError(v)


def _en(v, d):
    n = lambda x: _num(x, "en")   # noqa: E731
    if v == "volumen":
        return (f"{d['sim']} has gone {n(d['n'])} days without a day under ${n(_dolje(d['min']))} of trading. True for {n(d['k'])} of "
                f"{n(d['m'])} larger memes on our list today with data that long (dropouts not counted). Price over that time: {_pomak(d['px'], 'en')}. Main pool only, some may be bots.")
    if v == "holderi":
        return (f"{d['sim']} has {n(d['n'])} holders, the most since we began counting ({_date(d['od'], 'en')}). {d['dana']} days ago: {n(d['n0'])}. {n(d['k'])} of "
                f"{n(d['m'])} tokens on our list today are at a record (dropouts not counted). Price over that time: {_pomak(d['px'], 'en')}. One person can have many wallets.")
    if v == "bondanje":
        s = (f"We followed {n(d['n'])} pump.fun {'token' if d['n'] == 1 else 'tokens'} from graduation, {_dm(d['od'], 'en')} to {_dm(d['do'], 'en')}. "
             f"Alive a day later: {_pct(d['p'], 'en')}.")
        if d.get("n7"):
            s += f" From the week before ({n(d['n7'])}), alive after 7 days: {_pct(d['p7'], 'en')}."
        return s + " Dead ones count. Alive = still trades, price not near zero. We miss some graduations."
    if v == "novcanici":
        return (f"{n(d['n'])} wallets on our list bought {d['sim']} for the first time within one day. That does not say where the price goes. Earlier "
                f"buys from the list since {_date(d['od'], 'en')} (one per token a day): {n(d['m'])}, in profit after costs {n(d['k'])}. A vanished price is a loss.")
    if v == "namjesteni":
        return (f"In the last 7 days we checked {n(d['n'])} Solana meme tokens. {n(d['k'])} look suspicious. Most common sign ({n(d['kk'])}): {ZNAK_EN[d['kod']]}. "
                f"This is an estimate from data, not proof, and only for tokens we follow.")
    if v == "bitcoin":
        zn = 1 if d["pct"] > 0 else -1
        osn = {"big": "earlier sudden moves of this kind", "wide": "earlier moves of this kind", "all": "earlier sudden moves in this direction"}[d["osnova"]]
        if d["kind"] == "squeeze" and d["osnova"] != "all":
            osn = {"closing": "earlier moves with bets being closed"}[d["kao"]]
        return (f"Bitcoin {'+' if zn > 0 else '−'}{_pct(abs(d['pct']), 'en')} in {d['h']} h, by {_sat(d['kraj'], 'en')}: ${_num(d['p0'], 'en')} → ${_num(d['p1'], 'en')}. What carried it: "
                f"{_u(UZROK_EN, d['kind'], zn)}.{' More than half is already undone.' if d['vraceno'] else ''} After {n(d['n'])} {osn} since {d['od']}, it was higher a day later "
                f"in {n(d['k'])}. Not a forecast.")
    if v == "raspolozenje":
        return (f"Fear and Greed Index: {d['v']} of 100. {'Fear' if d['s'] == 'strah' else 'Greed'} for {n(d['n'])} days in a row. Since {d['od']} there were {n(d['m'])} earlier "
                f"stretches, {n(d['k'])} at least this long. Bitcoin during this one: {_pomak(d['px'], 'en')}. Source: alternative.me.")
    raise KeyError(v)


def poveznica(k, lang):
    j = 0 if lang == "hr" else 1
    vrsta = VODI.get(k["vrsta"]) or ("token" if k.get("slug") else "tokeni")
    return SITE + STRANICE[vrsta][j].format(slug=k.get("slug"))


# what no draft may contain, in either language; a token whose own name trips a word gives no draft
_NE = re.compile(
    r"[1-9A-HJ-NP-Za-km-z]{25,}|0x[0-9a-f]{8,}|[1-9A-HJ-NP-Za-km-z]{4,}(?:…|\.\.\.)[1-9A-HJ-NP-Za-km-z]{4}"            # an address
    r"|\b(?:kupi|kupite|kupujte|kupuj|prodaj|prodajte|prodajemo|uđi|uđite|drži|držite|drzi|drzite|ulaži|uložite|preporu\w*|savjet\w*)\b"        # advice
    r"|\b(?:buy|sell|hold|hodl|ape|(?:buy|sell|pump|send) (?:now|it)|recommend\w*|advice|don't miss|ne propusti\w*|last chance|zadnja prilika)\b"
    r"|zajamčen|garantir|guarantee|sigurna? zarad|\b(?:će|cu|ću) (?:rasti|narasti|porasti|skočiti|pasti)|\b(?:rasti|porasti|skočiti|pasti) će"   # a promise
    r"|\b(?:will|going to|gonna) (?:\w+ )?(?:rise|pump|jump|moon|fall|grow|go up|go down|explode)|to the moon|\b\d+x\b"
    r"|\b(?:helius|jupiter|dexscreener|geckoterminal|coingecko|rugcheck|twitterapi|apify|openai|anthropic|claude|grok|buffer|sqlite|webhook|supabase)\b"  # internals
    r"|\brender\b|\bsentry\b|\bapi\b|\b\w+\.(?:db|py|json)\b", re.I)
# and no ticker alone, although our own sentences may use some of these words ("real buying"); compared without diacritics
_NE_IME = re.compile(
    r"\b(?:kupi\w*|kupuj\w*|kupnja|prodaj\w*|drzi\w*|udi|udite|ulazi|ulazite|ulozi\w*|sada?|odmah|sigurn\w*|zarad\w*|dobitak|raste|narast\w*|porast\w*)\b"
    r"|\b(?:buy\w*|sell\w*|hold|holding|hodl\w*|ape|aping|now|safe|safu|guaranteed?|profits?|pump it|pumping|pumpnow|(?:send|moon) it|sendit|moonsoon"
    r"|go(?:ing)? up|up only|to the moon|get rich|free money)\b|\d+ ?x\b", re.I)
_ENV = re.compile(r"\b[A-Z]{2,}_[A-Z0-9_]+\b")
_URL = re.compile(r"https?://\S+")
_DOMENA = re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b", re.I)       # "pump.fun": X makes a link of it by itself
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")


def duljina(t):
    """How long X counts it: every link, also a bare domain, is LINK_N characters; signs outside Latin (→, −) count double."""
    bez, n = _URL.subn("", t)
    bez, m = _DOMENA.subn("", bez)
    n += m
    laki = lambda c: ord(c) <= 0x10FF or 0x2000 <= ord(c) <= 0x200D or 0x2010 <= ord(c) <= 0x201F or 0x2032 <= ord(c) <= 0x2037   # noqa: E731
    return n * LINK_N + sum(1 if laki(c) else 2 for c in bez)


def cist(t):
    """True when the text may be shown: one link, ours; nothing of the list above; it fits one post."""
    url = _URL.findall(t)
    bez = _URL.sub(" ", t)
    return (len(url) == 1 and url[0].startswith(SITE + "/") and not (_NE.search(bez) or _ENV.search(bez) or _EMOJI.search(bez) or "www." in bez.lower() or "@" in bez)
            and duljina(t) <= NAJVISE)


def _ime_smije(s):
    """False for a ticker that reads as advice or a promise by itself: HOLD, DRŽI, BUY-NOW."""
    s = unicodedata.normalize("NFKD", str(s).lower().replace("đ", "d"))
    return not _NE_IME.search(re.sub(r"[\W_]+", " ", "".join(c for c in s if not unicodedata.combining(c))))


def napisi(k):
    """{"hr", "en"} of one fact, or None when a rule is broken or a number is missing: then there is no draft."""
    try:
        out = {j: f(k["vrsta"], k["d"]) + "\n" + poveznica(k, j) for j, f in (("hr", _hr), ("en", _en))}
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    return out if all(cist(t) for t in out.values()) and _ime_smije(k["d"].get("sim") or "") else None
