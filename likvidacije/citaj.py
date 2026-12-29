"""What one post says about liquidations: text in, facts out. Pure: no network, no database, no clock, no AI.

A liquidation: a trader bets with borrowed money, the price goes against him and the exchange closes the bet by force.

    citaj(tekst) -> {"iznosi": [...], "razine": [...]}

    iznos    how much was closed by force: usd; strana "rast" (bets on a rise: longs), "pad" (bets on a fall: shorts) or
             "ukupno" (both, or the post does not say which); prozor in hours (at most 24); coin "sve" (the whole market), "BTC", "ETH"
    razina   a price at which many bets would be closed: coin "BTC" / "ETH"; od, do (the same number, or a band of at most
             POJAS); strana as above, or None when the post does not say it (the price of that minute then tells: a bet on a rise
             fails below the price, a bet on a fall above it); burza: the one exchange the post speaks of, else None

WHEN IN DOUBT NOTHING IS TAKEN. A missing fact costs a day without a bar, a wrong one costs the reader's trust. Not taken:
  - an amount without a period of at most 24 hours in the post ("today", a week, a quarter, nothing at all)
  - what would happen (maps, estimates, "potential", "if", "expect", "in the next ...") as an amount; what did happen as a level; what is denied
  - one trader, one whale, one group of traders, one company and its loan; one exchange; shares; other coins; "liquidity" without a price or as money supply
  - a day told again later: a weekday, a month, a year, a date (one beside a clock time is the end of the 24 hours), "ago", "remember", a look back
  - "between A and B"; a number that cannot be (under MIN_USD, over MAX_USD) or is written with a decimal comma ("$1,2 billion")
  - the last words of a text that was cut off
Measured on 28 Dec 2026: 700 posts of 28 accounts were read and labelled by hand before the rules were written; half of them was kept aside. On that half the
first version took 163 facts, none wrong, and missed 8 of 169. On 273 posts of the same accounts from July to November, seen for the first time: 150 facts,
no wrong number, one wrong exchange; 158 after the rules were widened, every one checked by eye. On other accounts it is weaker (6 to 14 wrong of 100: retold
days, one exchange, one trader), so the list of accounts stays short and chosen. The refusals of retold days, forecasts and denials came after a review with made-up
sentences: they cost 1 of the 229 amounts of December, none of 151 of the unseen ones, and on purpose the 4 levels of posts about one small group of traders.
Younger than all of that, from a second review the same day: a total told beside its two sides ("$310M in longs and $130M in shorts, $440M in total") went to the second side, "longs
and shorts lost $515M" to one of them, and bulls and bears were not known as sides. The real posts were gone by then; of 34,000 made-up sentences with both sides 3,424 were read wrong
before, none now.
"""
import html
import re

MIN_USD, MAX_USD = 5e6, 30e9          # under: one coin or a typing error; over: more than any day there ever was
MIN_PROZOR, MAX_PROZOR = 5 / 60, 24   # hours; a minute's burst says nothing about a day
POJAS = 0.03                          # a wider band of prices is an area, not a level
REZ = 270                             # a text this long that ends in the middle of a sentence was cut off
SLAGANJE = 0.12                       # both sides together may miss the total of the same post by this much
RASPON = {"BTC": (10_000, 400_000), "ETH": (400, 9_999)}

_BROJ = {"one": 1, "an": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10, "twelve": 12, "fifteen": 15,
         "twenty": 20, "thirty": 30, "sixty": 60}
_PUTA = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}
_MJ = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_BURZA = {"hyperliquid": "Hyperliquid", "hl": "Hyperliquid", "binance": "Binance", "bybit": "Bybit", "okx": "OKX", "bitget": "Bitget"}
_B = "(?:" + "|".join(_BURZA) + ")"
_BB = "(?:" + "|".join([*_BURZA, "coinbase", "kraken", "aster", "htx", "lighter", "mexc", "kucoin", "deribit", "bitmex", "bitfinex", r"gate(?:\.io)?"]) + ")"   # an amount of one of them is refused


def _re(x, i=re.I):
    return re.compile(x, i)


LIKV = _re(r"\bliquidat(?:ed|ions?|ing)\b")
COIN = {"BTC": _re(r"\$?\bBTC\b|\bbitcoin\b"), "ETH": _re(r"\$?\bETH\b|\b(?:ethereum|ether)\b")}
_CASHTAG = re.compile(r"\$([A-Z][A-Z0-9]{1,9})\b")
_DRUGI = _re(r"\b(?:solana|zcash|dogecoin|doge|xrp|ripple|cardano|hype|near|aave|aero|ena|chainlink|litecoin|tao|sui|strk)\b")
_NISU_COIN = {"BTC", "ETH", "USD", "USDT", "USDC"}

# ---- amounts
# commas only between thousands: "$1,2 billion" is a decimal comma, nobody can tell what it would become
NOVAC = _re(r"\$\s?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?!,?\d)(?:\s?(trillion|billion|bilion|million|milion|bil|mil|bn|mn|[kmbt])\b\+?)?")
PROZOR = _re(r"(?<![\d.:$,])\b(\d+(?:\.\d+)?|" + "|".join(sorted(_BROJ, key=len, reverse=True)) + r")[\s-]?(minutes?|mins?|hours?|hrs?|h)\b|\b(?:(?:past|last|the|single) (hour)|(?:past|last) (day))\b(?! and\b)")
_KOLIKO = r"(?:(?:reportedly|about|roughly|around|approximately|over|only|another|some|more than|nearly|almost|~)\s*)*"
_RASTE = (r"reach(?:es|ed)?|surpass(?:es|ed)?|tops?|topped|total(?:s|ed)?|surge[sd]?|jump(?:s|ed)?|rises?|rose|climb(?:s|ed)?|cross(?:es|ed)?|near|nears|approach(?:es|ed)?")
# the side right behind an amount ("$20M in crypto longs"), right before it ("longs took $30m", "Longs: $15M"), or in other words
_STRANA_IZA = _re(r"^\s*(?:(?:worth|in|of|it|the|that|those|their|which|for|crypto|cryptocurrency|leveraged?|levered|\$?btc|bitcoin|\$?eth|ethereum|came|comes|coming|were|"
                  r"wiped|out|from|more)\s+)*(longs?|shorts?|bulls|bears)\b")
_STRANA_ISPRED = _re(r"\b(longs?|shorts?|(?:bulls|bears)(?!.*,))\b(?:\s+(?:positions?|traders|liquidations?|closed|took|taking|lost|losing|ate|already|still|accounted|accounting|for|made|up|hit|at|"
                     r"just|the brunt|the bigger hit|the hit|most of it|were|to|[\d,.]+%|" + _RASTE + r"))*\s*[:,–-]?\s*" + _KOLIKO + "$")
# "longs and shorts lost $515M", "$515M in longs and shorts": the amount of both, not of the side that stands nearer
_I_DRUGA_IZA = _re(r"^(?: (?:positions?|traders|bets))?\s*(?:and|&|/|or)\s*(longs?|shorts?|bulls|bears)\b")
_I_DRUGA_ISPRED = _re(r"\b(longs?|shorts?|bulls|bears)(?: (?:positions?|traders|bets))?\s*(?:and|&|/|,|or)\s*(?:the )?$")
_REDOM = _re(r"\b(?:longs?|bulls)(?: \w+)?\s*(?:and|&|/|,)\s*(?:shorts?|bears)\b|\b(?:shorts?|bears)(?: \w+)?\s*(?:and|&|/|,)\s*(?:longs?|bulls)\b")
_SPOJ = _re(r"\s*(?:and|&|/|,|\|)\s*")
_BIKMEDVJED = _re(r"^\s*(?:(?:worth|in|of|it|crypto|leveraged) )*(bullish|bearish) (?:crypto )?(?:positions?|bets?)\b")
# the amount is one of bets that were closed: said right behind it, or right before it
_ZATVORENO_IZA = _re(r"^(?:[^.!?;$]|\$(?=[a-z])){0,75}?\b(?:liquidated|(?:in|of) (?:\w+ )?liquidations|positions? (?:were |was )?wiped out)\b")
_ZATVORENO_ISPRED = _re(r"\b(?:liquidations?|liquidating|liquidated)\b(?:\s+(?:in|on|24 ?h(?:rs?|ours?)?|were|was|are|at|hit|hits|just|[\d,.]+%|for|of|to|crypto|so far|now|"
                        r"have|officially|" + _RASTE + r"))*\s*[:,–-]?\s*" + _KOLIKO + "$")
_PROPALO = _re(r"\b(?:longs?|shorts?)\b[^.!?]{0,40}\b(?:wiped|lost)\b|\bwiped\b[^.!?]{0,30}\b(?:longs?|shorts?)\b|\bpositions? wiped out\b|\bcame from (?:longs?|shorts?)\b")
_UDIO = _re(r"^\s*of (?:the|those|all|a|its)?\s*(?:total )?(?:of )?$")                       # "$30M of the $50M liquidated"
_UZ_COIN = _re(r"(?:\b|\$)(btc|bitcoin|eth|ethereum|ether) (?:derivatives? |futures |perps? )?(?:(?:long|short)s?|positions?|liquidations?)\b(?! map)|\bin \$?(btc|bitcoin|eth|ethereum)\b"
               r"|(?:\b|\$)(btc|bitcoin|eth|ethereum)(?: futures| perps| traders)? (?:saw|sees|recorded|logged|had) " + _KOLIKO + "$")
_COIN_SAM = _re(r"(?:\b|\$)(?:btc|bitcoin|eth|ethereum)\b(?: (?:accounting for|alone|made up|taking))*[:\s]*$")      # "Bitcoin alone: $70M"
_NOVI_DIO = _re(r"[,;]\s*(?:while|whereas|but|with)\b|\bwhile\b")                            # what follows is said of the next amount
_NESTALO = _re(r"\bgone in (?:just |only )?(?:the last )?\d")
_ISTO = _re(r"\bsame (?:period|time|window)\b")
_NASLOV_IZNOSA = _re(r":$|^24 ?h(?:rs?|ours?)? to\b")
_DRUGO_VRIJEME = _re(r"\b(?:so far|today|since|in that (?:stretch|time)|this (?:week|month|year))\b")
_NAJVECA = _re(r"\b(?:largest|biggest|single)\b|\bvalued at\s*$")
# the fixed sentence of the tool everybody quotes; its period is always 24 hours
_PREDLOZAK = _re(r"\b\d{2,3}(?:,\d{3})+ (?:crypto )?traders (?:were |got )?liquidated\W+(?:and )?(?:the )?total liquidations?(?: were| was| comes? in at|:)? *" + NOVAC.pattern)
# a sentence with one of these tells no amount of the last hours
_NE_IZNOS = _re(
    r"\b(?:will|would|could|might|if|estimated?|estimates|potential|map|heat ?map|liquidation (?:prices?|levels?|clusters?|zones?|leverage)|away from|yesterday|weekend|q[1-4]|"
    r"whales?|gambler|he|his|she|her|trader|insiders?|liquidated \w+ times|wallet|account|opened|loans?|collateral|company|treasury|orders?|"
    r"unrealized|profited|(?:last|on|over|this|into|to) (?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:past|last|this) (?:week|month|quarter|year)|(?:\d+|few|several) days)\b"
    r"|\bat \d{1,2}:\d\d\b|\b0x[0-9a-f]{3,}|(?<!traders )(?<!positions )\b(?:got|gets?|was|been) liquidated for\b"
    r"|\bliquidat(?:ed|ions) on " + _BB + r"\b|\b" + _BB + r" (?:has|had|saw|sees|alone|recorded|led)\b|\$[\d.,]+ ?\w* (?:in|of) " + _BB + r"\b|^" + _BB + r"\s*:"
    r"|\b" + _BB + r" (?:\$?btc |\$?eth )?(?:long |short )?liquidations\b"
    # not yet, or not true
    r"|\b(?:in|within|over|for) the next\b|\bnext (?:\d+|few|24)\b|\bexpect(?:s|ing)?\b|\bexpected to\b|\bodds\b|\bonce (?:we|it|the price|price|bitcoin|\$?btc)\b"
    r"|\bfake\b|\bnot true\b|(?:\b(?:no|not|never|nobody)|n't)\b[^.!?$,:]{0,25}\$|\b(?:was|were) (?:not|never) (?:\w+ )?liquidated\b")
_DIONICE = _re(r"\b(?:stocks?|shares?|gold|silver)\b")
# a day that is told again: a month, a year, a date, "three weeks ago", "remember when". A date beside a clock time ("the 24h to 05:10 UTC, 3 May") is the
# end of the period and stays; so does a comparison ("the lowest since March 2020"), which is cut out before this is asked
_PROSLO = _re(
    r"\b(?:january|february|april|june|july|august|september|october|november|december|(?:in|of|last|since|during) (?:march|may))\b"
    r"|\b\d{1,2}(?:st|nd|rd|th)? " + _MJ + r"\b|\b" + _MJ + r"\.? \d{1,2}(?:st|nd|rd|th)?\b|\b(?:19|20)\d\d\b|\b10/1[01]\b|\b\d{1,2}/\d{1,2}/\d\d"
    r"|\b(?:days?|weeks?|months?|years?) (?:ago|after|later|earlier)\b|\bremember\b|\blast (?:time|cycle)\b|\bback (?:then|when)\b|^since\b|\bsince the\b|\b(?:ftx|covid|luna|terra)\b")
_SAT = _re(r"\b\d{1,2}:\d\d ?(?:[ap]m ?)?(?:utc|gmt|uk|est|et|cet)\b")
_USPOREDBA = _re(r"\b(?:lowest|highest|largest|biggest|most|worst|heaviest|first|top)\b[^.!?$]{0,60}?\b(?:since|of|in)\b[^.!?$]*")
_PREPRICANO = _re(r"\b(?:has|have) since (?:bounced|recovered)\b|\bduring the same sell|\bbounced from\b|\bover the weekend\b"      # the day before, told again
                  r"|\bthis time last\b|\bnever forget\b|\bon this day\b|\bin review\b|\brecap\b|\bthrowback\b|\banniversary\b|\bworst days\b|\byears? ago today\b")
_DUGO = _re(r"\b(?:days|weeks?|months?|quarter|years?|so far|weekend)\b|\bin (?:19|20)\d\d\b")      # beside the fixed sentence below: its number is not one of 24 hours
# "$45M in XRP longs", "$450M in gold longs": the last word before the side is neither about the whole market nor a word that only links
_NECEGA = _re(r"^\s*(?:[\w&$'-]+ ){0,4}?([\w&$'-]+) (?:longs?|shorts?)\b")
_CIJELO = _re(r"^(?:worth|in|of|it|the|that|those|their|all|total|for|from|on|to|by|at|as|and|vs|versus|against|with|while|were|was|are|is|hit|out|more|mostly|mainly|largely|crypto\w*|"
              r"leverage\w*|levered|over-?leveraged|\$?btc|bitcoin|\$?eth|ethereum|ether|long|short|perps?|perpetual|futures|derivatives?|market|across|late|liquidated|liquidating|wiped|"
              r"came|comes|coming|both|about|only|just|came|these|open|margin|digital|underwater|greedy|bullish|bearish)$")

# ---- levels
_BR = r"(?:\d{1,3}(?:,\d{3})+|\d{1,3}(?:\.\d{1,3})?\s?k|\d{4,6})\b"
P = r"\$?\s?(?P<p1>" + _BR + r")\$?(?:\s*(?:-|–|—|to)\s*\$?\s?(?P<p2>" + _BR + r")\$?)?"
_IDE = r"(?:returns? to|pumps? to|drops? to|falls? to|dumps? to|rises? to|goes? to|gets? to|taps?|hits|touches|reaches)"
_CIJENA_SADA = _re(r"(?:price right now:?|price now:?|price is(?: now)?|trading (?:at|around|above|below|near)|currently (?:at|around|above|near)|is around)\s*" + P)
_L = [_re(x.replace("@P", P)) for x in (
    # the side and its price: "longs liquidated at 30K", "Short Liquidations: $35,500", "shorts get liquidated near 36k"
    r"\b(?P<s>long|short)s?\b(?: positions?| traders)?(?: (?:gets?|getting|will|would|be|likely|mostly|are|is))* liquidat(?:ed|ions?)(?: (?:levels?|clusters?|zones?))?\s?"
    r"(?:(?:is|are|sits?|sitting|now) ){0,3}(?:at|around|near|till|until|:)\s*(?:around |about )?@P",
    r"\blargest group of (?P<s>long|short)s (?:gets? liquidated )?(?:at|around|near)\s*@P",
    # what would happen when the price gets there
    r"\b(?P<s>long|short)s?\b(?: positions?)? (?:will|would)\b[^.!?\n]{0,20}\bliquidated (?:if|when|once)\b[^.!?\n]{0,20}?\b" + _IDE + r"\s*@P",
    r"\b(?P<s>long|short) liquidations?\b[^.!?\n]{0,45}?\b(?:if|when|once)\b[^.!?\n]{0,20}?\b" + _IDE + r"\s*@P",
    # the place: "$31,200 - $31,400 just below: $9M of liquidity", "Nearest above: $36100", "Upper liquidity: $35,800"
    r"@P(?: (?:wall|cluster|zone|area))? (?:right |just )?(?P<m>above|below)\b(?! \$?\d)",
    r"\bnearest (?P<m>above|below)\s*:\s*@P",
    r"\b(?P<m>upper|upside|lower|downside|above|below)(?: (?:the|current|price|liquidity|liquidations?))*\s*:\s*@P",
    r"@P\s*:\s*[^.!?\n]{0,60}?\b(?P<m>above|below) (?:the |current )*price\b",
    # neither side nor place: "liquidation levels at $33K", "$34.1K: $5M in liquidation leverage"
    r"\bliquidation(?:s| levels?| clusters?)(?: are| is)?(?: to the (?P<m>upside|downside))? (?:at|around)\s*@P",
    r"@P\s*:\s*\$[\d.]+ ?[mb]\w* in liquidation leverage\b",
)]
_SAMO_STRANA, _MJESTO = _L[:4], _L[4:8]
_KARTA = _re(r"\bheat ?map\b|\bliquidation|\bliquidity\b|\bclusters?\b")
_POPIS = _re(r"^(?:\w+ ){0,3}(?:cluster|biggest|last one|largest) at\s*" + P)          # a list of clusters under a sentence about liquidations
_REDAK = _re(r"^" + P + r"(?:\s*:.*)?$")                                               # a bare price under "Above:" / "Below:"
_NASTAVAK = _re(r"^(?:\$[\d.,]+ ?[mb]\w* in )?(long|short)s? at\s*" + P + r"(?: \$?btc)?$")     # "Longs liquidated at 30K / Shorts at 35K"
_NASLOV = _re(r"^(?P<m>above|below|upside|downside)\b[^:$]{0,30}:$")
_JOS = _re(r"(?:followed by|with another \$[\d.]+ ?[mb]\w* at| and|,)\s*" + P)
_I = _re(r"(?: and|,)\s*" + P)
_NE_RAZINA = _re(
    r"\b(?:loans?|collateral|liquidation price|he|his|she|her|a whale|whale (?:just|has)|trader|opened|insider|entry|entries|average|avg|(?:buy|sell|whale) orders?|"
    r"thin|(?<!be )swept|was|were|already|incoming|bought|sold|margin debt|support|resistance|just|"
    r"no|not|never|nobody|anymore|cleared|wiped|empty|my|(?:last|past) (?:\w+ )?(?:minutes?|hours?|day|night))\b|n't\b")      # denied, gone or over
_SKUPINA = _re(r"\b(?:losing|winning) streak\b|\bsmart (?:money|traders?)\b|\b(?:un)?profitable traders\b")      # one group of traders is not the market
_NALOZI = _re(r"\b(?:buy|sell|whale|money['\"]?|limit) (?:sell |buy )?(?:orders?|walls?)\b|\border ?book\b")     # places next to orders are of orders
_NA_BURZI = _re(r"\bon " + _B + r"\b|\b" + _B + r"(?:'s)? (?:traders|whales|liquidations?|heat ?map|map|clusters?)\b")
GORE = ("above", "upper", "upside")


# ---------- the text ---------------------------------------------------------------------------------------------------

def ocisti(tekst):
    """(the text without links, was it cut off)."""
    t = html.unescape(tekst or "")
    odrezan = len(t) >= REZ and not re.search(r"(?:https?://\S+|[.!?…)\]\"”%]|[^\w\s$,;:–—-])\s*$", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"\b(bitcoin|ethereum):native\b", r"\1", t, flags=re.I)
    t = re.sub(r"\b[\w-]+:(?:native|0x[0-9a-fA-F]+)\b", "$DRUGI", t)
    t = t.replace("’", "'").replace("‑", "-").replace("**", "").replace("\u00a0", " ").replace("\u200b", "")
    return re.sub(r"[ \t]+", " ", t).strip(), odrezan


def recenice(t):
    """Sentences and lines in their order, without bullets and list numbers. A full stop inside a number ends nothing."""
    out = []
    for red in t.split("\n"):
        red = re.sub(r"^\d{1,2}[./] +", "", re.sub(r"^[^\w$#@(]+", "", red))
        out += [s.strip() for s in re.split(r"(?<=[^\d\s][.!?])\s+|(?<=\d[.!?])\s+(?=[A-Z$#@])|(?<=[!?])(?=[A-Z])", red) if s.strip()]
    return out


def prozor(s):
    """The one period a sentence names, in hours; None when it names none, 0 when it names two."""
    svi = set()
    for m in PROZOR.finditer(s):
        if m.group(3) or m.group(4):
            svi.add(1.0 if m.group(3) else 24.0)
            continue
        n = m.group(1).lower()
        x = float(_BROJ.get(n) or n)
        svi.add(round(x / 60 if m.group(2).lower().startswith("m") else x, 4))
    return None if not svi else svi.pop() if len(svi) == 1 else 0


def _usd(m):
    return float(m.group(1).replace(",", "")) * _PUTA.get((m.group(2) or "").lower()[:1], 1)


def _st(rijec):
    return "rast" if rijec.lower().startswith(("long", "bull")) else "pad"


# ---------- amounts ----------------------------------------------------------------------------------------------------

def _tudi(s, t):
    """Is the sentence about shares or about a coin we do not follow: they are named; Bitcoin, Ethereum and the market are not."""
    if re.search(r"\bcrypto", s, re.I):
        return False
    if _DIONICE.search(s) and not any(r.search(s) for r in COIN.values()):
        return True
    return bool(set(_CASHTAG.findall(t)) - _NISU_COIN or _DRUGI.search(t)) and not any(r.search(t) for r in COIN.values())


def _proslo(s):
    """Does the sentence tell of a day that is over: a month, a year, a date without a clock time beside it, "weeks ago"."""
    return bool(_PROSLO.search(_USPOREDBA.sub(" ", s))) and not _SAT.search(s)


def _coin(tekst, zadnji=False):
    """The coin named beside an amount ("in $BTC longs", "Bitcoin liquidations reached"): "BTC", "ETH" or None."""
    m = [x.group(1) or x.group(2) or x.group(3) for x in _UZ_COIN.finditer(tekst)]
    return ("BTC" if m[-1 if zadnji else 0].lower()[0] == "b" else "ETH") if m else None


def _raspon(s, m, i):
    """Is amount i one end of a range: "between $228m and $280m", "$2.4B to $2.55B"."""
    def veza(a, b):
        x = s[m[a].end():m[b].start()].strip().lower()
        return x in ("-", "–", "to") or (x == "and" and re.search(r"\bbetween\s*$", s[:m[a].start()], re.I))
    return bool((i and veza(i - 1, i)) or (i + 1 < len(m) and veza(i, i + 1)))


def _uloge(s, lista=False, coin_prije=None):
    """[(usd, strana, coin, the period told right behind it or None)] of the amounts of closed bets in one sentence. lista: the line stands under a
    heading about liquidations; coin_prije: the coin the sentence before spoke of."""
    if not (LIKV.search(s) or _PROPALO.search(s) or (lista and re.match(r"^(?:longs?|shorts?|bulls|bears|total)\b|^\$", s, re.I))):
        return []
    m, out, trziste = list(NOVAC.finditer(s)), [], bool(re.search(r"\bcrypto", s, re.I))
    uzeto, redom = 0, _REDOM.search(s)                      # uzeto: up to here the words belong to the amount before ("$310M in longs and $130M in shorts, $440M in total")
    for i, x in enumerate(m):
        usd = _usd(x)
        ispred, iza = s[m[i - 1].end() if i else 0:x.start()], s[x.end():m[i + 1].start() if i + 1 < len(m) else len(s)]
        ispred = re.sub(r"\s*\([^)]*\)", "", ispred)
        prije = re.sub(r"\s*\([^)]*\)", "", s[max(uzeto, m[i - 1].end() if i else 0):x.start()])
        a, b = _STRANA_IZA.search(iza), _STRANA_ISPRED.search(prije)
        uzeto = x.end() + a.end() if a else 0
        if redom and any(_SPOJ.fullmatch(s[m[j].end():m[j + 1].start()]) for j in (i - 1, i) if 0 <= j < len(m) - 1):
            continue                                        # "longs and shorts lost $95M and $420M": two amounts for two sides, nobody says which is whose
        y = a and _I_DRUGA_IZA.search(iza[a.end():]) or b and _I_DRUGA_ISPRED.search(prije[:b.start(1)])
        obje = bool(y and _st(y.group(1)) != _st((a or b).group(1)) and not (a and i + 1 < len(m) and _STRANA_ISPRED.search(iza[a.end():])))
        if not MIN_USD <= usd <= MAX_USD or _NAJVECA.search(ispred) or re.match(r"^\s*liquidation event", iza, re.I) or _raspon(s, m, i):
            continue
        if _DRUGO_VRIJEME.search(iza) and not prozor(iza):
            continue
        y = _NECEGA.search(iza)
        if y and not _CIJELO.search(y.group(1)):            # longs of some other coin or thing
            continue
        coin = _coin(_NOVI_DIO.split(iza)[0][:45]) or _coin(ispred[-45:], True)
        if coin is None and out and re.search(r"\b(?:including|of (?:that|which|it|those)|vs|versus|against|and|with)\b", ispred, re.I):
            coin = out[-1][2]
        coin = coin or (None if trziste else coin_prije) or "sve"
        c = _BIKMEDVJED.search(iza)
        strana = "ukupno" if obje else _st((a or b).group(1)) if a or b else ("rast" if c.group(1).lower() == "bullish" else "pad") if c else None
        if strana is None and _COIN_SAM.search(ispred):
            continue
        if strana is None and i + 1 < len(m) and _UDIO.search(iza):      # "$60M of the $90M liquidated were shorts"
            k = re.search(r"\b(?:were|was|came from) (longs?|shorts?)\b", s[m[i + 1].end():], re.I) or re.search(r"\b(longs?|shorts?)\b[^.!?$]*$", ispred, re.I)
            if not k or re.search(r"\blongs?\b.*\bshorts?\b|\bshorts?\b.*\blongs?\b", ispred, re.I):
                continue
            strana = _st(k.group(1))
        if strana is None and (_ZATVORENO_IZA.search(iza) or _ZATVORENO_ISPRED.search(ispred) or (lista and re.match(r"^\s*total\s*:\s*$", ispred, re.I))
                               or (i and _UDIO.search(ispred) and re.match(r"^\s*(?:liquidated|hit|flushed)\b", iza, re.I)) or re.search(r"% of the\s*$", ispred)):
            strana = "ukupno"
        if strana:
            out.append((usd, strana, coin, x.start(), prozor(iza) or None))
    # "$80M liquidated vs $20M for shorts": the one without a side is the other side
    if len(out) == 2 and re.search(r"\bvs\b|\bversus\b|\bagainst\b", s[out[0][3]:out[1][3]], re.I):
        k = [x[1] for x in out if x[1] != "ukupno"]
        if len(k) == 1:
            out = [(x[0], x[1] if x[1] != "ukupno" else "pad" if k[0] == "rast" else "rast", *x[2:]) for x in out]
    return [(*x[:3], x[4]) for x in out]


def _slaze_se(f):
    """The amounts of one period of one post must fit each other. f: [(usd, strana)]."""
    v = {st: max(u for u, s in f if s == st) for st in {s for _u, s in f}}
    uk, zbroj = v.get("ukupno"), v.get("rast", 0) + v.get("pad", 0)
    if uk is None or not zbroj:
        return True
    return zbroj <= uk * (1 + SLAGANJE) and not ("rast" in v and "pad" in v and zbroj < uk * (1 - SLAGANJE))


def iznosi(t):
    """The amounts of a cleaned text. A period holds for its own sentence, for the lines under it when the sentence is a heading ("In the last 12
    hours:"), for "the same period", and for the two sides or the total told right behind when the numbers add up."""
    if _PREPRICANO.search(t):
        return []
    nasao, glava, jos, prije, coin = {}, None, 0, None, None

    def dodaj(w, f):
        for usd, st, c, _w in f:
            nasao.setdefault((w, c), []).append((usd, st))
    m = _PREDLOZAK.search(t)
    if m and MIN_USD <= _usd(m) <= MAX_USD:
        s = next((s for s in recenice(t) if m.group(0)[:12] in s), "")
        if prozor(s) in (None, 24.0) and not (_DUGO.search(s) or _proslo(s)):
            dodaj(24.0, [(_usd(m), "ukupno", "sve", None)])
    for s in recenice(t):
        w = prozor(s)
        jos -= 1
        if _NE_IZNOS.search(s) or _proslo(s) or (w and not MIN_PROZOR - .001 <= w <= MAX_PROZOR) or _tudi(s, t):
            glava = prije = coin = None
            continue
        if w == 0:                  # two periods in one sentence: only an amount with its own right behind it
            for x in _uloge(s, False, coin):
                if x[3] and MIN_PROZOR - .001 <= x[3] <= MAX_PROZOR:
                    dodaj(x[3], [x])
            glava = prije = coin = None
            continue
        if not w and prije and _ISTO.search(s):
            w = prije
        if w:
            prije, f = w, _uloge(s, False, coin)
            if not f and _NESTALO.search(s) and LIKV.search(t):       # "$70M gone in 24 hours. 9,000 traders liquidated."
                f = [x for x in _uloge(s, True, coin) if x[1] != "ukupno"] or [(u, "ukupno", "sve", None) for u in map(_usd, NOVAC.finditer(s)) if MIN_USD <= u <= MAX_USD]
            dodaj(w, f)
            st, coin = {x[1] for x in f}, f[0][2] if f else _coin(s) if LIKV.search(s) else None
            smije = ({"rast", "pad", "ukupno"} if _NASLOV_IZNOSA.search(s) or _NESTALO.search(s) else {"rast", "pad"} if "ukupno" in st else
                     {"ukupno"} if len(st) == 2 else set())
            glava, jos = ((w, coin or "sve", smije), 8 if len(smije) == 3 else 4) if smije else (None, 0)
            continue
        coin = None
        if glava and jos > 0:
            f = [x for x in _uloge(s, True, None if glava[1] == "sve" else glava[1]) if x[1] in glava[2] and x[2] == glava[1]]
            if f and _slaze_se(nasao.get(glava[:2], []) + [x[:2] for x in f]):
                dodaj(glava[0], f)
    return [{"usd": usd, "strana": st, "prozor": w, "coin": c} for (w, c), f in nasao.items() if _slaze_se(f) for usd, st in dict.fromkeys(f)]


# ---------- levels -----------------------------------------------------------------------------------------------------

def _broj(x):
    x = x.lower().replace(",", "").strip()
    return float(x[:-1]) * 1000 if x.endswith("k") else float(x)


def _cijene(m):
    a, b = _broj(m.group("p1")), _broj(m.group("p2") or m.group("p1"))
    return min(a, b), max(a, b)


def _coin_razine(s, t, od):
    """The coin a price belongs to: named in the sentence, else in the post; two of them are told apart by the size of the price."""
    ovdje = [c for c, r in COIN.items() if r.search(s)] or [c for c, r in COIN.items() if r.search(t)]
    ovdje = [c for c in ovdje if RASPON[c][0] <= od <= RASPON[c][1]]
    return ovdje[0] if len(ovdje) == 1 else None


def razine(t, odrezan=False):
    """The levels of a cleaned text."""
    if not LIKV.search(t) or _SKUPINA.search(t):
        return []
    burze = {_BURZA[x.lower()] for x in re.findall(r"\b" + _B + r"\b", t, re.I)}
    burza = burze.pop() if len(burze) == 1 and _NA_BURZI.search(t) else None
    m = _CIJENA_SADA.search(t)
    sada = _cijene(m) if m else None
    obrasci = _SAMO_STRANA if _NALOZI.search(t) else _L
    out, mjesto, prije, popis, karta = [], None, None, False, 0      # mjesto: the heading "Above:" / "Below:"; prije: the side of the sentence before

    def dodaj(s, m, strana):
        if odrezan and t.rstrip(" -–—,").endswith(m.group(0).strip(" -–—,")):      # the last number of a cut text may be half a band
            return False
        c = _cijene(m)
        coin = _coin_razine(s, t, c[0])
        if not coin or c[1] / c[0] - 1 > POJAS:
            return False
        if sada and RASPON[coin][0] <= sada[0] <= RASPON[coin][1]:      # the post names the present price: the level must be on its side of it
            strana = strana or ("pad" if c[0] > sada[1] else "rast" if c[1] < sada[0] else None)
            if strana is None or (c[0] < sada[0] if strana == "pad" else c[1] > sada[1]):
                return False
        out.append({"coin": coin, "od": c[0], "do": c[1], "strana": strana, "burza": burza})
        return True

    for s in recenice(t):
        karta = 5 if _KARTA.search(s) else karta - 1       # a place counts only near a word about liquidations; else it is support or resistance
        h = _NASLOV.match(s) if obrasci is _L and karta > 0 else None
        if h:
            mjesto, prije = "pad" if h.group("m").lower() in GORE else "rast", None
            continue
        if _NE_RAZINA.search(s) or set(_CASHTAG.findall(s)) - _NISU_COIN or _DRUGI.search(s):
            prije = None
            continue
        r = _REDAK.match(s)
        if r and mjesto:
            dodaj(s, r, mjesto)
            continue
        mjesto = mjesto if r else None
        x = _NASTAVAK.match(s) if prije else None
        if x:
            dodaj(s, x, _st(x.group(1)))
            continue
        prije, uzeto = None, set()
        for p in obrasci:
            for m in p.finditer(s) if karta > 0 or p not in _MJESTO else ():
                if m.start("p1") in uzeto:
                    continue
                g = m.groupdict()
                st = _st(g["s"]) if g.get("s") else ("pad" if g["m"].lower() in GORE else "rast") if g.get("m") else None
                if not dodaj(s, m, st):
                    continue
                uzeto.add(m.start("p1"))
                prije = st
                # "just above: $8M, with another $6M at $36,050"; "short clusters at $36,700 and $35,900"
                for j in _JOS.finditer(s, m.end()) if g.get("m") else filter(None, [_I.match(s, m.end())]) if st else ():
                    if dodaj(s, j, st):
                        uzeto.add(j.start("p1"))
        if popis or re.search(r"\bliquidations\b", s, re.I):
            x = None if uzeto else _POPIS.match(s)
            if x:
                dodaj(s, x, None)
            popis = True
    return list({(x["coin"], x["od"], x["do"], x["strana"]): x for x in out}.values())


def citaj(tekst):
    t, odrezan = ocisti(tekst)
    return {"iznosi": iznosi(t), "razine": razine(t, odrezan)}
