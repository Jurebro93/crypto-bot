"""What the accounts we read on X write about two things: whose bets were closed by force (liquidations) and whether money goes
into the US Bitcoin funds or out of them. Rules in code: no AI, no request, 0 $. (28.12.2026.)

This is about what people WRITE. It is never a measurement of the market and must never look like one:
  - a sentence is a count of separate accounts, next to the number of accounts whose posts we read in the same 24 hours. An account whose post only copies
    somebody else's is no second voice (dan, _prepisano), nor are the accounts that the charts of likvidacije/ count as one;
  - a dollar amount is kept only when at least MIN_BROJ accounts that did not copy each other wrote nearly the same one within
    hours and fewer wrote another one. dokaz() reads it out of the stored posts again each time before it is shown:
    no post, no number;
  - which side a post means is asked of the reader of those charts first (_s_grafa), so that one post never says one thing here and another in the chart beside
    it; where the amounts leave it open the answer is "not clear" ("?"), never the smaller side (_ne_zna_se);
  - a post that is gone from X leaves the counts at the next page, but only when somebody noticed: makroinf/deleted.py asks X about posts marked as a macro call
    alone, a day after we read them at the earliest, and never about those in likvidacije.db. Any other deleted post stays counted and linked while the row shows
    its reading, about two days at most. To ask for the shown ones every time would cost money (the owner's decision);
  - nothing here reads our exchange tables or compares with them, and nothing that trades, warns or posts reads this;
  - an account of a data site or an exchange does not count (IZVORI): its figure on X is still its own data.

  procitaj(text)          what ONE post says: {"likv", "brojke", "fondovi"} or None (an advert, a joke)
  dan(objave, t, ...)     the 24 hours before t as one dict (counts, sides, the kept amounts, the ids of the posts)
  run(con, now, ostalo)   after a reading (makroinf/run.py): the row of table xpise_d. Rows are never deleted
  povijest(con)           the same once for the days when many more accounts were read (16.11. to 18.12.), from the stored posts
  load(now)               the newest row, checked against the stored posts, for ui/xpisestr.py

Measured by hand on 1026 posts (28.12.2026.; the reader was an AI). These rules, run once on 120 posts nobody had seen: the side right in
21 of 22, an amount for 24 hours in 12 of 13. Earlier versions on their unseen posts: 128 of 151 and 83 of 88. Per day the side the page
would name was the opposite of the right one on none of 16 days, and every amount it would have shown in 38 days stood in its posts. Left
out because they failed: borrowed money in the market (17 of 30 right) and "whales are buying" (4 of 5 posts say so on any day, so it
says nothing).
After that a review found posts that name both sides read the wrong way round ("$420M in longs and $95M in shorts liquidated": shorts). The three guards above
(the charts' reader first, "not clear", copies) are younger than the measurement, and the real posts were deleted by then: they are checked on invented ones only, about
34,000 made-up sentences and 200 written freely, each two-sided one also with its numbers swapped. None is turned round (before: one in four), two thirds are read right, the
rest is "not clear". Such posts are rare: 3 of 135 in December.
"""
import calendar
import functools
import html
import json
import re
import sqlite3
import time
import unicodedata

VERZIJA = "xpise-v2 (28.12.2026.)"   # raise it with every change of the rules: the newest reading is then counted again
D = 86400
MIN_RACUNA = 5            # accounts that write whose bets failed, before the sentence draws a conclusion
MIN_PREDNOST = 3          # ... and by how many the stronger side must lead: it still leads when one post was misread
MIN_BROJ = 2              # accounts that wrote nearly the same amount
BROJ_SATI = 6             # ... within this many hours
BROJ_RAZLIKA = 1.15       # ... the larger at most this many times the smaller
FOND_SATI = 36            # the flow of one trading day is written about from the next morning until the evening
FOND_RAZLIKA = 1.03       # it is one fixed number, so the reports must agree closely
DAN_MIN = 1440            # only amounts for 24 hours are kept
NAJMANJE, NAJVISE = 1e6, 30e9   # a 24-hour amount outside of this is a slip of the pen or a joke
STARO_S = 30 * 3600       # as ui/xsvjeze: after this without a reading nothing is said about today
MIN_CITANO = 30           # accounts with a post in the window before "nobody writes about it" may be said (0 of 30: under 1 in 10)
CEKAJ_S = 3 * 3600        # a reading comes in several rounds; the row waits for the rest of it, at most this long

# accounts whose posts are the data of a site, an app or an exchange (their terms do not let us show it): read, never counted
IZVORI = frozenset(x.lower() for x in (
    "News_crypto",                       # an app that counts liquidations itself and names itself in most of its posts
    "coinglass_com", "DefiLlama", "binance", "BinanceResearch", "okx", "Bybit_Official", "krakenfx", "coinbase", "CoinbaseInsto",
    "DeribitOfficial", "DeribitInsights", "CoinMarketCap", "coingecko", "YahooFinance", "bitfinex", "kucoincom", "Gate",
    "bitget", "HTX_Global", "SoSoValueCrypto", "FarsideUK", "tradingview"))


# ---------- the text ----------------------------------------------------------------------------------------------------

_ZNAKOVI = {0x2019: "'", 0x2018: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-", 0x2014: " - ", 0x2212: "-", 0x2192: " -> ",
            0xFE0F: None, 0x200D: None, 0x200B: None, 0x2066: None, 0x2069: None}
_URL = re.compile(r"https?://\S+|\bt\.co/\S+")
_NATIVE = re.compile(r"\b(\w{2,20}):native\b", re.I)          # X writes its smart cashtags as "bitcoin:native"
_ADRESA = re.compile(r"\b\w{2,12}:[0-9A-Za-z]{25,}\b")
_ODGOVOR = re.compile(r"^\s*(?:@\w{1,15}\s+)+")
_KRAJ = re.compile(r"(?<=[.!?])[\"')]*\s+(?=[\"'(]*[A-Z0-9$@#~\W])(?<!\bU\.S\. )(?<!\bvs\. )(?<!\bDec\. )(?<!\bNov\. )(?<!\bOct\. )"
                   r"(?<!\bSept\. )(?<!\bapprox\. )(?<!\bDEC\. )(?<!\bNOV\. )(?<!\bOCT\. )")
_VRIJEME = re.compile(r"^\W*\d{1,2}:\d{2}\b")                 # a line of a video's contents


def ocisti(text):
    """The author's own words: no links, no addresses, plain quotes and dashes, styled letters as plain ones."""
    t = unicodedata.normalize("NFKC", html.unescape(text or "")).translate(_ZNAKOVI)
    t = _ADRESA.sub(" ", _NATIVE.sub(r"\1", _URL.sub(" ", t)))
    return _ODGOVOR.sub("", t)


def recenice_od(text):
    """Sentences and lines, in order."""
    out = []
    for red in ocisti(text).split("\n"):
        out += [" ".join(s.split()) for s in _KRAJ.split(red) if s and re.search(r"\w", s)]
    return [s for s in out if not _VRIJEME.match(s)]


# ---------- amounts and periods ------------------------------------------------------------------------------------------

_JED = {"k": 1e3, "m": 1e6, "mm": 1e6, "mn": 1e6, "mil": 1e6, "mln": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "bil": 1e9,
        "billion": 1e9, "t": 1e12, "tn": 1e12, "trillion": 1e12}
_J = r"(?:k|mm|mn|mil|mln|million|m|bn|bil|billion|b|tn|trillion|t)"
_N = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_VISE = r"over|more than|above|at least|topp(?:ed|ing)|top|surpass(?:ed|es|ing)?|exceed(?:ed|s|ing)?|past|>"
_RIJECI = "one|two|three|four|five|six|seven|eight|nine"
IZNOS = re.compile(
    rf"(?P<vise>\b(?:{_VISE})\s+(?:about\s+|around\s+)?|>\s?)?(?:"
    rf"(?:US|USD)?\$\s?(?P<a>{_N})(?:\s?-?(?P<ja>{_J})\b)?"
    rf"|(?<![\w$.,])(?P<b>{_N})\s?(?P<jb>million|billion|trillion|mn|bn|[MB])\b(?!\s*(?:\$?[A-Z]{{3,5}}\b|bitcoins?|ethers?|tokens?|"
    rf"traders?|people|users?|coins?|wallets?|followers|views))"
    rf"|\b(?P<c>half a|a|{_RIJECI}) (?P<sto>hundred )?(?P<jc>million|billion) dollars\b"
    rf"|\b(?P<c2>half a|{_RIJECI}) (?P<jc2>billion)\b)(?P<plus>\+)?", re.I)
_BROJ = {"half a": .5, "a": 1, **{w: i for i, w in enumerate(_RIJECI.split("|"), 1)}}
_SATI = {"one": 1, "two": 2, "three": 3, "four": 4, "six": 6, "twelve": 12, "half an": .5}
RAZDOBLJE = re.compile(
    r"(?P<dan>\b24[\s-]?(?:h|hrs?|hours?)\b|\b(?:past|last|single|one|1|over a|in a)[\s-](?:single )?day\b|\b1D\b)"
    r"|\b(?P<h>\d{1,2}|one|two|three|four|six|twelve)[\s-]?(?:h|hrs?|hours?)\b"
    r"|\b(?P<h1>half an|an|a single|single|last|past|previous) hour\b"
    r"|\b(?P<m>\d{1,3})[\s-]?(?:mins?|minutes?)\b", re.I)


def iznosi(s):
    """[(value in USD, "at least" said, start, end)] of one sentence."""
    out = []
    for m in IZNOS.finditer(s):
        if m.group("a"):
            v = float(m.group("a").replace(",", "")) * _JED.get((m.group("ja") or "").lower(), 1)
        elif m.group("b"):
            v = float(m.group("b").replace(",", "")) * _JED[m.group("jb").lower()]
        elif m.group("c"):
            v = _BROJ[m.group("c").lower()] * (100 if m.group("sto") else 1) * _JED[m.group("jc").lower()]
        else:
            v = _BROJ[m.group("c2").lower()] * 1e9
        out.append((v, bool(m.group("vise") or m.group("plus")), m.start(), m.end()))
    return out


def razdoblja(s):
    """[(minutes, start, end)] of the periods a sentence names."""
    out = []
    for m in RAZDOBLJE.finditer(s):
        if m.group("dan"):
            v = DAN_MIN
        elif m.group("m"):
            v = int(m.group("m"))
        else:
            x = (m.group("h") or m.group("h1")).lower()
            v = int(60 * (int(x) if x.isdigit() else _SATI.get(x, 1)))
        out.append((v, m.start(), m.end()))
    return out


# ---------- liquidations ---------------------------------------------------------------------------------------------------

LIKV = re.compile(r"\bliquidat(?:ed|ions?|ing)\b|\bliqs\b|\bliq'?d\b|\bliq events?\b", re.I)
_UDAR = (r"(?:wiped(?: out)?|flushed(?: out)?|rekt|wrecked|smoked|squeezed|rinsed|blown(?: out| up)?|crushed|force[- ]closed|obliterated|destroyed|"
         r"slaughtered|hunted|nuked|punished|cleared out|forced to (?:close|cover))")
# other words for the same thing count only next to bets, never alone
ISTO = re.compile(rf"\b(?:longs?|shorts?|bulls|bears|positions|(?:bullish|bearish|leveraged) bets)\b(?:\W+[\w$]+){{0,5}}?\W+{_UDAR}\b|\b{_UDAR}(?:\W+\w+){{0,5}}?\W+(?:longs|shorts|positions)\b|"
                  r"\bclosed by force\b|\bflush of (?:\w+ ){0,3}longs\b|\bleverage (?:(?:was|were|got|gets|getting|is|being|been|has been|just) )*"
                  r"(?:flushed|wiped|washed)\b", re.I)
_PROSLO = re.compile(rf"\b(?:has|have|had|been|was|were|are|is|got|getting|being|just|already|fully|completely|immediately)\W+(?:\w+\W+){{0,2}}?"
                     rf"(?:liquidated|{_UDAR})\b|\bliquidated\b(?=\W*(?:in|over|within|during|across|from|today|as|$))", re.I)
_TEK_CE = re.compile(r"\b(?:will|would|could|may|might|can|cannot|should|shall|gonna|going to|about to|to (?:be|get)|not|never|\w+n't|if|until|likely|soon|next)\b", re.I)
# only a possibility, a wish, an advice, the rule of a game
_MOZDA = re.compile(r"\b(?:will|would|could|may|might|can|cannot|should|shall|gonna|going to|about to|to be|to get|if|unless|until|"
                    r"potential(?:ly)?|possible|risks?|risking|avoid(?:s|ing)?|without|before (?:it|they|we|you|getting|being)|likely|imagine|expect(?:s|ing)?|expected to|"
                    r"waiting|watch|triggers?|not|never|no|nobody|\w+n't|hunt(?:ing)?|want\w*|instead of|fear of|facing|faces|near(?:ing)?|room for|"
                    r"fuel for|chance of|set ?up for|next time|ends? up|ending up|away from|from being|survive|fake|gets?|probable|"
                    r"to (?:hit|trigger|grab|sweep|take|liquidate|hunt|cause))\b[^.!?]{0,45}$|"
                    r"\b(?:above|below|from|to|into)\s+$", re.I)
_AKO = re.compile(r"^\W*(?:if|when(?:ever)?|once|imagine|in case|next time|how|why|should|unless|every time|survive|avoid|beware|remember)\b|^[^$]*\?\W*$|"
                  r"\b(?:dashboard|tracker|tool|feature|soon|incoming|loading|brewing|typically|usually|often|tends? to|historically|next leg)\b", re.I)
_KARTA = re.compile(r"\bheat ?maps?\b|\bclusters?\b|\blevels?\b|\bzones?\b|\bpools?\b|\bwalls?\b|\bmagnets?\b|\bstack(?:ed|ing)\b|\bsit(?:s|ting)?\b|"
                    r"\bmaps?\b|\bpockets?\b|\bmax pain\b|\bbands?\b|\bareas?\b|\bpotential\b|\bpil(?:e|ed|ing) up\b|\bbuild(?:s|ing) up\b|\bliquidity\b|"
                    r"\bliquidation (?:prices?|range|line|risks?|threshold|fees?|engine|terms|conditions|orders?|auctions?|mechanism\w*|ratio|fuel|alerts?|process)\b|"
                    r"\bliquidated (?:short|long)s?:|"
                    r"\brisk of liquidation\b|\btrap\b|\bwipeout\b|\bbetween here and\b|\bthere(?:'s| is| are| remains?)\b[^.]{0,60}\bliquidations?\b|"
                    r"\bmore (?:\$?\w+ ){0,2}(?:short|long) liquidations than\b|\bliquidations? (?:(?:are|is) )?(?:sits?|sitting|above|below|from \$|"
                    r"up to \$|between \$|to the (?:upside|downside))", re.I)
_RAZINA = re.compile(r"\b(?:lowest|highest|weakest|record|current|these|key|same|support|resistance|liquidity) (?:levels?|weekend|conditions?)\b|^\W*levels:", re.I)
# "longs liquidated at 43K", "Liquidation: $46,985": a price, not an amount
_CIJENA = re.compile(r"\bliquidat\w+(?:\s*:\s*(?:around|about|at|near)?|\s+(?:(?:is|are|was|were|price)\s+)?(?:at|around|between|above|below|near|under)|"
                     r"\s*(?=[~$]))\s*~?\$?(?P<n>\d[\d,]*(?:\.\d+)?)(?P<j>\s?(?:k|m|b|mn|bn|mil|million|billion|trillion|%|traders|people|times|hours?|"
                     r"minutes?)\b)?(?![\d.,]*\d)", re.I)
# a loan against coins, and coins somebody sold: other meanings of the word
_KREDIT = re.compile(r"\baave\b|\bmorpho\b|\bkamino\b|\bmaker(?:dao)?\b|\bspark(?:lend|finance)?\b|\bdolomite\b|\blend(?:ing|ers?)\b|\bloans?\b|\bcollateral\w*|"
                     r"\bliquidation[- ]preference|\bltv\b|\bmargin calls?\b|\bprotocols?\b|\bvaults?\b|\bdefi\b|\bdebt\b|\bliquidators?\b|\bprevent\b", re.I)
_IMOVINA = re.compile(r"\btreasur(?:y|ies)\b|\bsaylor\b|\bstrategy\b|\bmstr\b|\btrump\b|\bpresident\b|\bdjt\b|\bgamestop\b|\bmin(?:ers?|ed)\b|\bgovernment\b|"
                      r"\bnasdaq\b|\btqqq\b|\betf fund\b|\bentire (?!market|crypto)\w+|\bholdings?\b|\bassets\b|\bsavings\b|\b3ac\b|\bcourt\b|\b(?:holders?|funds?|"
                      r"company|companies|they|he|she|we|i) (?:have |has )?liquidated\b|\bliquidat(?:ed|ing) (?:it|them|their|its|his|her|your|my|our)\b", re.I)
_JEDAN = re.compile(r"\btrader 0x|\b0x\w{3,}|\b(?:a|this|one|another|the|smart|prominent|unluckiest|an) (?:\w+ )?(?:trader|whale|gambler|guy|investor|"
                    r"borrower|account|wallet|dev|person)\b|\bwhales?\b|\bwynn\b|\baguila\w*|\bwilly\b|\b(?:he|she|i|you|we|someone|somebody|anyone|"
                    r"his|her|my|your)(?:'(?:re|ve|ll|d|m|s))?\b(?:\W+[\w$,.]+){0,5}?\W+(?:liquidat|rekt|wiped|flushed|squeezed)|\bliquidated (?:me|him|her|"
                    r"you|all of us)\b|\b(?:both|fully|partially) liquidated\b|\bliquidated (?:\d+|six|twelve|several|many) (?:more )?times\b|\b\d+ "
                    r"(?:trades|liquidations)\b", re.I)
_PRICA = re.compile(r"\b0x[0-9a-f]{3,}|\b(?:unluckiest|gambler)\b|\b(?:trader|whale|wynn|guy)\b[\s\S]*\b(?:he|his|him)\b|\b(?:he|his)\b[\s\S]*"
                    r"\b(?:trader|whale|account value)\b", re.I)
_BURZA = re.compile(r"\b(?:on|across|at) \(?(?:both\)? )?(?:@|#|the )?(?:hyperliquid|binance|okx|bybit|bitmex|deribit|coinbase|bitget|gate|solana|"
                    r"jupiter\w*|drift|lighter|aster|dydx|bitfinex|platform|one venue)\b|\b(?:okx|binance|bybit|hyperliquid|bitget|solana perps?)(?: alone)? "
                    r"(?:has|have|had|saw|sees|faced|accounts?)\b|\bhl\b|\bperp dexs?\b", re.I)
_MJ = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?"
_DANI = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_NAJ = re.compile(r"\b(?:lowest|highest|biggest|largest|worst|best|first|deepest|fastest|record|weakest|quietest)\b[^,;$]{0,45}?\b(?:in|since|of|for|on|ever)\b"
                  r"[^,;$]{0,28}", re.I)          # "its lowest level in about 27 months": says nothing about the amount's time
_DAVNO = (rf"\blast (?:week|month|year|time)\b|\bthis (?:week|month|quarter|year|cycle)\b|\bweekly\b|\bmonthly\b|\bquarter(?:ly)?\b|\bq[1-4]\b|\b{_MJ}\.? 10\b|"
          rf"\b(?:\d+|two|three|four|five|six|seven|thirty|ninety)[\s-]?(?:days?|weeks?|months?|years?)\b|\b(?:ago|back then|the other day)\b|"
          rf"\b(?:in|of|by|during) 20\d\d\b|\b(?:ftx|covid|luna|10/10)\b|\b(?:in|of|during) {_MJ}\b|\b{_MJ}'s\b|\bso far (?:in|this)\b|\bdaily average\b|"
          rf"\baveraged\b|\bper day\b|\ba day\b(?= in)")
_STARO = re.compile(_DAVNO, re.I)                                        # too old for "who was hit"
_DRUGO = re.compile(rf"{_DAVNO}|\byesterday\b|\bweekend\b|\bon {_MJ}\.? \d{{1,2}}\b|\b{_DANI}(?:'s)?\b(?! (?:morning|update))", re.I)   # not the last 24 hours
_POVIJEST = re.compile(r"\b(?:october|oct\.?) 10(?:th)?\b|\b10(?:th)? (?:of )?october\b|\b10/10\b|\b\d+ (?:months|years) (?:since|ago)\b|\banniversary\b", re.I)
_TRZISTE = re.compile(r"\bcrypto\w*\b|\btotal liquidations\b|\bmarket[- ]?wide\b|\bacross (?:the )?(?:entire |whole )?(?:market|exchanges)\b|"
                      r"\b(?:from|in) the (?:entire |whole )?market\b|\btraders\b|\bpeople\b", re.I)
_VELIKI = "btc|bitcoin|eth|ether|ethereum|sol|solana|xrp|zec|zcash|doge|hype|bnb|sui"
_C = rf"(?:\$|#|\b)(?:{_VELIKI}|altcoins?|alts?)\b"
_MALI_TOKEN = re.compile(rf"\$(?!(?:{_VELIKI}|usdt?|usdc|spx|spy|qqq|dxy|btcusdt?)\b)[a-z][a-z0-9]{{1,9}}\b", re.I)   # "$WLFI": another market
_COIN_POSLIJE = re.compile(rf"^\W*(?:(?:worth|of|in|from|the|total|combined|leveraged?|new|just)\s+){{0,4}}{_C}(?!\s+(?:and|as|falls|fell|drops|"
                           rf"dropped|crash\w*|plung\w*|surg\w*))", re.I)
_COIN_PRIJE = re.compile(rf"{_C}(?:'s)?(?:[\s-]+(?:futures|derivatives|perps?|perpetuals?|leveraged?|contracts?|alone|long|short|longs|shorts|"
                         rf"positions?|liquidations?|only|itself|contribut\w+|account\w+|led|leading|making up|made up))+(?:\W+\w+){{0,6}}\W*$|"
                         rf"{_C}\s*(?::|=|with|at|saw|had|recorded|logged|posted|reached)\s*$", re.I)
_LONG = r"(?:longs?\b|long (?:positions?|bets?|side)|bulls\b|bullish (?:\w+ )?(?:positions?|bets?)|bets on (?:rising prices|higher prices|a rise|a bounce)|(?:traders )?bett(?:ing|ors) on (?:a |the )?(?:rise|bounce|higher|rising))"
_SHORT = r"(?:shorts?\b|short (?:positions?|bets?|side)|bears\b|bearish (?:\w+ )?(?:positions?|bets?)|bets on (?:falling prices|lower prices|a fall|a drop)|(?:traders )?bett(?:ing|ors) (?:on (?:a |the )?(?:fall|drop|lower|falling)|against))"
_VEZA = (r"(?:worth|of|in|for|from|the|crypto\w*|leveraged?|btc|\$btc|bitcoin|eth|\$eth|ethereum|sol|\$sol|positions|was|were|it|that|them|those|which|this|"
         r"last|hour|came|come|dollars?|usd|just|all|been|have|has|got|being|futures|perp\w*|total|about|largely|mostly|liquidations|wiped|liquidated|out)")
_STR_POSLIJE = re.compile(rf"^\W*(?:{_VEZA}\W+){{0,7}}(?:(?P<l>{_LONG})|(?P<s>{_SHORT}))", re.I)
_STR_PRIJE = re.compile(r"(?:(?P<l>\blongs?|\bbulls|\bbullish bets|\bbets on a rise)|(?P<s>\bshorts?|\bbears|\bbearish bets|\bbets on a fall))(?:\s+(?:positions?|liquidations?|side|"
                        r"bets?))?(?:\W+(?:accounting|accounted|accounts?|for|making|made|make|up|total(?:ed|ing)?|hit|hits|reach\w*|were|was|are|with|"
                        r"at|surpass\w*|exceed\w*|topp?\w*|worth|of|about|nearly|almost|roughly|over|liquidated|liquidations?|have|has|had|seen|the|took|"
                        r"taking|lost|just|now|already|been|saw|near)){0,5}\W*$", re.I)
# "Shorts lost $182M, longs lost $88M": the side right before the amount beats the one after it
_STR_JAKO = re.compile(r"(?:(?P<l>\blongs?|\bbulls)|(?P<s>\bshorts?|\bbears))(?:\s+(?:positions?|liquidations?|traders|side|bets?))?\s*(?::|=|\b(?:alone |just )?(?:lost|"
                       r"took|taking|ate|paid|saw|accounted for|accounting for|made up|making up|surpassed|hit|reached|topped)\b)\W*(?:(?:about|nearly|almost|"
                       r"roughly|over|more than|around)\W+)?$", re.I)
_UDIO = re.compile(rf"(?P<p>\d{{1,3}}(?:\.\d+)?)\s?(?:%|percent)(?!\s*[|/;,])(?:\W+(?:of|it|that|them|those|the|were|was|came|coming|from|all|liquidations?|in|hit|"
                   rf"traders|on|being|total|are|these|which|positions?|tally|made|up|by|past|last|four|hours|hours'|crypto)){{0,9}}\W+(?:(?P<l>{_LONG})|"
                   rf"(?P<s>{_SHORT}))|(?:(?P<l2>\blongs)|(?P<s2>\bshorts))(?:\W+(?:were|are|was|made|make|making|up|accounted|accounting|represent\w*|for|about|"
                   rf"roughly|nearly|around|with)){{0,4}}\W+(?P<p2>\d{{1,3}}(?:\.\d+)?)\s?(?:%|percent)", re.I)
_VECINA = re.compile(rf"\b(?:mostly|almost (?:all|entirely)|nearly all|largely|mainly|primarily|majority|most|two[- ]thirds|three[- ]quarters)"
                     rf"(?:\W+(?:of|it|that|them|those|the|were|was|came|from|all|liquidations|being|been|have|has|these|in|leveraged|are|liquidated|positions)){{0,7}}"
                     rf"\W+(?:(?P<l>{_LONG})|(?P<s>{_SHORT}))|\$\s?[\d.,]+\s?{_J}?\W+of (?:that|it|them|those|this|which) (?:\w+ ){{0,3}}?(?:(?P<l4>longs)|(?P<s4>shorts))\b|"
                     rf"\bmore (?:(?P<l2>longs)|(?P<s2>shorts)) than\b|(?:(?P<l3>\blongs)|(?P<s3>\bshorts)) (?:took|taking|got|"
                     rf"getting) (?:the )?(?:bigger|biggest|worst|harder|most of the) ?(?:hit|pain|damage)?", re.I)
_OPIS = re.compile(rf"(?:(?P<l>\b(?:long|bulls?|longs)\b)|(?P<s>\b(?:short|bears?|shorts)\b))"
                   rf"(?:\W+(?:positions?|traders|sellers|side|get|gets|getting|got|have|has|been|were|was|are|just|being|all|the|also|taking|took|"
                   rf"in|now|largely|late|on|worth|crypto|closed|btc|\$btc|bitcoin|eth|already|fully|completely)){{0,6}}\W+(?:liquidat\w+|liqs|{_UDAR}|pain|"
                   rf"closed by force)\b"
                   rf"|\b(?:liquidat(?:ed|ing|ions? of)|flush(?:ed|ing)?|flush of|squeez(?:ed|ing)|{_UDAR})(?:\W+(?:the|all|out|of|from|crypto|over|"
                   rf"leveraged?|margin|btc|\$btc|bitcoin|late|last|remaining|degen|about|nearly|more|than|in|worth|most|overleveraged|{_N}|\$|[mb]|million|"
                   rf"billion)){{0,9}}\W+(?:(?P<l2>{_LONG})|(?P<s2>{_SHORT}))", re.I)
_SAMO_L = re.compile(r"\blongs\b|\bbullish (?:\w+ )?(?:positions|bets)\b|\blong (?:positions?|bets?|liquidations?|traders)\b|\bbulls\b|\bbets on (?:rising|a rise)", re.I)
_SAMO_S = re.compile(r"\bshorts\b|\bbearish (?:\w+ )?(?:positions|bets)\b|\bshort (?:positions?|bets?|liquidations?|traders|sellers)\b|\bbears\b|\bbets on (?:falling|a fall)", re.I)
# a line of a breakdown: "Longs: $324M (58%)", "$1.88B in longs.", "$731,000,000 of it longs"
_STAVKA = re.compile(rf"^\W*(?:(?P<l>longs?)|(?P<s>shorts?))\b[^$]{{0,30}}\$|^\W*(?:over |about |nearly |almost |around )?(?:\$\s?(?:{_N})(?:\s?{_J}\b)?|(?:{_N})\s?"
                     rf"{_J}\b)\W+(?:{_VEZA}\W+){{0,6}}(?:(?P<l2>{_LONG})|(?P<s2>{_SHORT}))\W*(?:\w+\W*){{0,5}}$", re.I)
_NELIKV = re.compile(r"\b(?:market cap|mcap|market value|wiped (?:out )?(?:of|from|off) the (?:entire )?(?:crypto )?market|open interest|oi|volume|"
                     r"inflows?|outflows?|etfs?|unrealized|profit|erased)\b", re.I)
_OTVORENO = re.compile(r"^[^$]{0,40}\b(?:still open|remain\w*|at risk|left to|to go|in the way|sit\w*|stacked)\b", re.I)
_OBJE = re.compile(r"\b(?:longs? (?:&|and) shorts?|shorts? (?:&|and) longs?|both sides|both directions|longs or shorts|bulls and bears)\b", re.I)


_VECINOM = re.compile(r"\b(?:mostly|largely|mainly|almost|nearly|majority)\b", re.I)
# "open interest $31B, liquidations $260M": the first amount belongs to the word before it
_NELIKV_PRIJE = re.compile(r"\b(?:open interest|oi|volume|market cap|mcap|market value|tvl|inflows?|outflows?)\b\W*(?:(?:is|at|of|hits?|now|near|around|about|over|"
                           r"still|stands?)\W+){0,3}$", re.I)
# bets on something else than coins
_DRUGO_TRZISTE = re.compile(r"\b(?:stocks?|equit(?:y|ies)|gold|silver|oil|crude|forex|fx|yen|nvidia|nvda|tesla|tsla|bonds?|treasury|s&p(?: 500)?|spx|nasdaq|nikkei|kospi)"
                            r"\s+(?:\w+\s+)?(?:longs?|shorts?|bulls|bears|traders|sellers)\b", re.I)


def _strana(m):
    d = m.groupdict()
    return "long" if any(v for k, v in d.items() if k[0] == "l") else "short"


def _cijena(s):
    """Is a price level named right after the word ("longs liquidated at 43K")."""
    for m in _CIJENA.finditer(s):
        j = (m.group("j") or "").strip().lower()
        if j in ("", "k") and float(m.group("n").replace(",", "")) * (1e3 if j else 1) < NAJMANJE:
            return True
    return False


def _mnogi(s):
    """Many traders, not one: "191,672 traders", "105K people"."""
    return re.search(r"\b\d[\d,.]*\s?k?\+? (?:\w+ )?(?:traders|people)\b", s, re.I)


def _drugo_znacenje(s):
    """A loan against coins, coins somebody sold, one trader, a small token: not the bets of the whole market."""
    if _KREDIT.search(s) or _MALI_TOKEN.search(s) or _DRUGO_TRZISTE.search(s) or (_JEDAN.search(s) and not _mnogi(s)):
        return True
    return any(_IMOVINA.search(s[max(0, m.start() - 45):m.end() + 45]) for m in LIKV.finditer(s))


def _dogodilo(s):
    """Does the sentence say that forced closings of many bets happened (not: could, on a map, on a loan, to one trader)."""
    rijeci = [m for m in list(LIKV.finditer(s)) + list(ISTO.finditer(s)) if not re.match(r"\s*:\s*(?!\D{0,12}\$?\d)", s[m.end():])]
    if not rijeci or _drugo_znacenje(s) or _AKO.search(s) or _cijena(s) or (_KARTA.search(_RAZINA.sub(" ", s)) and not _PROSLO.search(s)):
        return False
    cisto = re.sub(r"(?i)\bcan(?:no|')t believe\b", lambda m: " " * len(m.group(0)), s)
    for m in rijeci:
        if _TEK_CE.search(m.group(0)):                 # "shorts will get wiped out"
            continue
        if m.group(0).lower() == "liquidating" and not iznosi(s) and not re.search(r"\b(?:is|was|were|are|just|shorts|longs)\W+(?:\w+\W+)?liquidating\b", s, re.I):
            continue
        if not _MOZDA.search(cisto[:m.start()]):
            return True
    return False


def _drugo(s, uzorak=_DRUGO):
    """Another time than the last 24 hours ("this quarter", "on Friday", "in two days"); "the lowest in 27 months" is not that."""
    return bool(uzorak.search(_NAJ.sub(" ", s)))


def _tvrdnje(rec):
    """Every amount of closed bets a post names, also those for one coin or without a side; see brojke()."""
    cijeli = " ".join(rec)
    if _PRICA.search(cijeli) and not _mnogi(cijeli):
        return []
    kredit = any(LIKV.search(s) and _KREDIT.search(s) for s in rec)
    out, prije, coin = [], None, False       # prije: the period of the liquidation sentence just before; coin: it was about one coin
    for i, s in enumerate(rec):
        ok = _dogodilo(s)
        stavka = _STAVKA.search(s) if out and not ok and not (_drugo_znacenje(s) or any(x.search(s) for x in (_KARTA, _TEK_CE, _NIJE_ZATVORENO))) else None
        trz = _TRZISTE.search(s)
        if not (ok or stavka) or _BURZA.search(s) or (kredit and not trz) or any(_POVIJEST.search(x) for x in rec[max(0, i - 2):i]):
            prije = None
            continue
        rs, am, k, nn = razdoblja(s), iznosi(s), 0, len(out)
        coin = coin and bool(stavka or re.search(r"\bof (?:that|them|those|it|these)\b", s, re.I))   # the parts of one coin's total
        while k < len(am) - 1:       # "$2.4B to $2.55B": one amount
            if re.fullmatch(r"\s*(?:to|-|and)\s*", s[am[k][3]:am[k + 1][2]]) and NAJMANJE <= am[k][0] <= am[k + 1][0] <= 1.5 * am[k][0]:
                am[k:k + 2] = [((am[k][0] + am[k + 1][0]) / 2, False, am[k][2], am[k + 1][3])]
            k += 1
        for k, (v, vise, a, b) in enumerate(am):
            lo = am[k - 1][3] if k else 0
            hi = am[k + 1][2] if k + 1 < len(am) else len(s)
            pre, post = s[lo:a], s[b:hi]
            if v < NAJMANJE or _OTVORENO.search(post) or _NELIKV_PRIJE.search(pre):
                continue
            coin = coin or bool(_COIN_POSLIJE.search(post) or _COIN_PRIJE.search(pre))   # after one coin's amount the rest is that coin's too
            if not (LIKV.search(pre + " " + post) or ISTO.search(s) or stavka or (k and LIKV.search(s[:a]))):
                continue
            if _NELIKV.search(s[max(lo, a - 60):min(hi, b + 45)]) and not LIKV.search(s[a:min(hi, b + 45)]):
                continue
            per = ([r for r in rs if r[1] >= b and r[2] <= hi] or [r for r in rs if r[1] >= lo and r[2] <= a][::-1] or [None])[0]
            if per is None and len({r[0] for r in rs}) == 1:
                per = rs[0]
            st = _STR_JAKO.search(pre) or _STR_POSLIJE.search(post)
            if st and st.string is post and (_VECINOM.search(st.group(0)) or re.match(r"\W*\d{1,3}(?:\.\d+)?\s?%", post[st.end():])):
                st = None                               # "$167M, mostly shorts", "$233M | longs 61 %": the amount of all
            elif st and st.string is post and k + 1 < len(am) and re.search(r"[,;:]", st.group(0)) and (_STR_JAKO.search(post) or _STR_PRIJE.search(post)):
                st = _STR_PRIJE.search(pre)             # "$515M in liquidations, shorts made up $95M": the word behind the comma belongs to the next amount
            else:
                st = st or _STR_PRIJE.search(pre) or stavka
            out.append({"usd": v, "vise": vise, "min": per[0] if per else (prije if not rs else None), "strana": _strana(st) if st else None,
                        "opseg": "coin" if coin else "trziste" if trz else None, "drugo": _drugo(pre + " $ " + post)})
        ovdje = out[nn:]
        if len(ovdje) == 2 and re.search(r"\b(?:vs\.?|versus|against)\b", s[am[0][3]:am[-1][2]], re.I):    # "$553M vs about $78M for shorts"
            for x, y in (ovdje, ovdje[::-1]):
                if x["strana"] and not y["strana"]:
                    y["strana"] = "short" if x["strana"] == "long" else "long"
        prije = rs[0][0] if len({r[0] for r in rs}) == 1 else (prije if stavka else None)
    if any(x["opseg"] == "trziste" for x in out):      # the lines of a breakdown take the scope of the total they follow
        for x in out:
            x["opseg"] = x["opseg"] or "trziste"
    return out


def brojke(rec, sve=None):
    """The amounts of closed bets a post names for now and for all coins: [{"usd", "vise" (at least), "min" (its period in minutes or
    None), "strana" (long / short / None = all), "opseg" ("trziste" / None = not said)}]. An amount for one coin, one exchange, one
    trader or another time is not returned."""
    return [x for x in (_tvrdnje(rec) if sve is None else sve) if x["opseg"] != "coin" and not x["drugo"]]


def _veca(a, b):
    """The side of the larger of two amounts (of bets on a rise, of bets on a fall); "obje" when they are about the same."""
    return "obje" if max(a, b) < 1.25 * min(a, b) else "long" if a > b else "short"


def _s_grafa(text):
    """(what the reader of the charts (likvidacije/citaj.py) makes of a post, does that decide). It decides when it finds an amount for both sides, or a total and one of them
    (the rest is the other one), so one post never says one thing in this count and the opposite in the chart beside it. One side alone, or a total alone ("?"), is asked for
    where this reader finds nothing: nobody may read here that nobody writes, while the chart has his post. (None, False): it finds no amount."""
    from likvidacije import citaj
    if "$" not in text or not (citaj.LIKV.search(text) or citaj._PROPALO.search(text)):
        return None, False
    po = {}
    for x in citaj.iznosi(citaj.ocisti(text)[0]):                       # the whole market before one coin, 24 hours before a shorter time
        g = po.setdefault((x["coin"] != "sve", -x["prozor"], x["coin"]), {})
        g[x["strana"]] = max(x["usd"], g.get(x["strana"], 0))
    red = [po[k] for k in sorted(po)]
    for g in red:
        a, b, uk = g.get("rast"), g.get("pad"), g.get("ukupno", 0)
        if a and b:
            return _veca(a, b), True
        if (a or b) and uk >= (a or b):
            return _veca(a or uk - b, b or uk - a), True
    return next(("long" if "rast" in g else "short" for g in red if "rast" in g or "pad" in g), "?" if red else None), False


_L_ILI_S = [re.compile(rf"\b{x}", re.I) for x in (_LONG, _SHORT)]
_DIO_CEGA = re.compile(r"\s*(?:out )?of (?:the|that|those|all|a)\s+(?:total\s+)?", re.I)                      # "$95M of the $515M liquidated"
# bets that were opened, are held or could be next: nobody closed them
_NIJE_ZATVORENO = re.compile(r"\b(?:hold(?:s|ing)?|held|open(?:ed|ing)|(?:longs|shorts|positions|still|are) open|open (?:longs?|shorts?|positions?|bets)|add(?:s|ed|ing)|pil(?:e|ed|ing) in(?:to)?|"
                             r"new (?:\w+ )?(?:longs?|shorts?|positions?|bets|money)|next|targets?|at risk|profits?|gains?|made(?! up)|bought|remain\w*|sit(?:s|ting)?)\b", re.I)


def _zatvoreni(s):
    """The amounts of a sentence that can be of closed bets, [] of a sentence about what could be: without market values and fund flows, and without what its own part of the sentence
    calls opened or held ("while longs added $1B in new positions")."""
    if _KARTA.search(s) or _AKO.search(s) or _TEK_CE.search(s) or _drugo_znacenje(s):
        return []
    out, am = [], iznosi(s)
    for k, (v, _vise, a, b) in enumerate(am):
        pre, post = s[am[k - 1][3] if k else 0:a], s[b:am[k + 1][2] if k + 1 < len(am) else len(s)]
        svoje = re.split(r"[,;]|\b(?:while|but|and|as)\b", pre)[-1] + " $ " + re.split(r"[,;]|\b(?:while|but|and|as)\b", post)[0]
        if v >= NAJMANJE and not _NIJE_ZATVORENO.search(svoje) and not _NELIKV.search(svoje):
            out.append((v, a, b))
    return out


def _ne_zna_se(rec, sve, st):
    """Do the amounts of a post leave open whether st is the larger side? This reader weighs words and single amounts, not two of them against each other: it may stay silent, it
    may never name the smaller side. True: a part of an amount at least twice as large ("$515M liquidated today, longs made up $95M"); both sides and two amounts in one sentence;
    a larger amount beside the word for the other side alone."""
    nase = [x for x in sve if x["strana"] == st]
    if any(x["strana"] is None and x["min"] == y["min"] and x["usd"] >= 2 * y["usd"] for x in sve for y in nase):
        return True
    ova, druga = _L_ILI_S if st == "long" else _L_ILI_S[::-1]
    for s in rec:
        am, ima, drugi = _zatvoreni(s), ova.search(s), druga.search(s)
        if len(am) > 1 and (ima and drugi or _DIO_CEGA.fullmatch(s[am[0][2]:am[1][1]]) and am[1][0] >= 2 * am[0][0]):
            return True
        if nase and drugi and not ima and any(v > max(x["usd"] for x in nase) for v, _a, _b in am):
            return True
    return False


def likvidacije(rec, sve=None, graf=(None, False)):
    """None (does not say it happened), or which side a post says was closed by force: "long", "short", "obje", "?" (not said, or not clear). graf: _s_grafa() of the post."""
    cijeli = " ".join(rec)
    if _PRICA.search(cijeli) and not _mnogi(cijeli):
        return None
    if graf[1]:
        return graf[0]
    sve = _tvrdnje(rec) if sve is None else sve
    st = _iz_rijeci(rec, sve)
    if st in (None, "?"):
        return graf[0] or st
    return "?" if st != "obje" and _ne_zna_se(rec, sve, st) else st


def _iz_rijeci(rec, sve):
    """What the words and the single amounts of a post say (the reader that was measured); two amounts of one sentence it cannot weigh against each other."""
    ok = [s for i, s in enumerate(rec) if _dogodilo(s) and (razdoblja(s) or not _drugo(s, _STARO))
          and not any(_POVIJEST.search(x) for x in rec[max(0, i - 2):i + 1])]
    if not ok:
        return None
    susjedi = ok + [r for r in rec if r not in ok and not _KARTA.search(r) and not _AKO.search(r) and not _drugo_znacenje(r)]
    udio, rok = {"long": 0.0, "short": 0.0}, None
    for x in sve:
        if x["strana"] and (rok is None or x["min"] == rok):
            rok = x["min"]
            udio[x["strana"]] = max(udio[x["strana"]], x["usd"])
    if udio["long"] and udio["short"]:
        a, b = udio["long"], udio["short"]
        return "obje" if max(a, b) < 1.25 * min(a, b) or any(_OBJE.search(s) for s in susjedi) else "long" if a > b else "short"
    gl = {"long": 0, "short": 0}
    for s in susjedi:
        for m in _UDIO.finditer(s):
            p = float(m.group("p") or m.group("p2"))
            if 0 < p <= 100 and p != 50:
                st = _strana(m)
                gl[st if p > 50 else {"long": "short", "short": "long"}[st]] += 3
        for m in _VECINA.finditer(s):
            gl[_strana(m)] += 3
    if max(gl.values()) < 3:
        if any(_OBJE.search(s) for s in susjedi):
            return "obje"
        for st in ("long", "short"):
            gl[st] += bool(udio[st])
        for s in ok:
            opis = [_strana(m) for m in _OPIS.finditer(s)]
            l, k = bool(_SAMO_L.search(s)), bool(_SAMO_S.search(s))
            for st in set(opis) or ({"long"} if l and not k else {"short"} if k and not l else set()):
                gl[st] += 1
    if not gl["long"] and not gl["short"]:
        return "?"
    return "long" if gl["long"] > gl["short"] else "short" if gl["short"] > gl["long"] else "obje"


# ---------- who is buying: the US spot Bitcoin funds ----------------------------------------------------------------------

_FOND = r"(?:(?:spot |bitcoin |btc |\$btc |us |u\.s\. |ether(?:eum)? |eth )*etfs?\b|\bibit\b|\bfbtc\b|spot bitcoin funds|bitcoin funds)"
_REP = re.compile(r"\b(?:end(?:s|ed|ing)|snap(?:s|ped|ping)?|break(?:s|ing)?|broke|after|revers\w+|despite|offset\w*|following|compared|versus|vs\.?|unlike|"
                  r"before)\b.*$", re.I)
_UTOK = re.compile(rf"\b{_FOND}.{{0,70}}?\b(?:net )?(?:in-?flows?\b|(?:took|pulled|brought|drew) in\b|attract(?:ed|ing)?\b|drew\b|(?:are |were )?buying\b|bought\b)|"
                   rf"\b(?:net )?in-?flows?\b.{{0,40}}\b{_FOND}|\b{_FOND} in-?flows?\b", re.I)
_ISTOK = re.compile(rf"\b{_FOND}.{{0,70}}?\b(?:net )?(?:out-?flows?\b|withdrawals?\b|redemptions?\b|bled\b|bleed\w*|lost\b|shed\b|sold\b|(?:are |were )?selling\b)|"
                    rf"\b(?:net )?(?:out-?flows?|withdrawals?)\b.{{0,40}}\b{_FOND}|\b{_FOND} (?:out-?flows?|sell\w*)\b|\bpulled (?:out )?(?:of|from) (?:the )?{_FOND}", re.I)
_DUGO = re.compile(rf"\b(?:last|this|past|a|per) (?:month|year|quarter)\b|\bweeks?\b|\bweekly\b|\bmonthly\b|\b48[\s-]?h|\b(?:january|february|march|april|june|july|august|september|october|"
                   rf"november|december)(?:'s)?\b(?! \d)|\b(?:\d+|two|three|four|five|six|seven|consecutive|straight)[\s-](?:\w+ )?(?:days?|sessions?|weeks?|months?)\b|"
                   rf"\bstreak\b|\bso far\b|\bcumulative\b|\bsince\b|\ball[- ]time\b|\bin 20\d\d\b|\bmonth\b|\bq[1-4]\b|\bfrom {_MJ}", re.I)
_DRUGI_COIN = re.compile(r"\b(?:eth|ether|ethereum|sol|solana|xrp|hype|doge|ltc|link)\b", re.I)


_DAN_RIJEC = re.compile(rf"\byesterday\b|\btoday\b|\bdaily\b|\b(?:in|for) (?:a|one) (?:single )?day\b|\bsingle[- ]day\b|\bon (?:the )?(?:{_DANI}|{_MJ}\.? \d{{1,2}})\b|"
                        rf"\bon (?:the )?\d{{1,2}}(?:st|nd|rd|th)? {_MJ}\b|\b{_DANI}\b|\bchristmas eve\b", re.I)
_DATUM = re.compile(rf"\b(?P<m>{_MJ})\.? (?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?!\d|,? 20\d\d low)|\b(?P<d2>\d{{1,2}})(?:st|nd|rd|th)? (?P<m2>{_MJ})\b", re.I)
_MJESECI = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def fondovi(rec):
    """The net flow of the US spot Bitcoin funds in ONE day a post names: [{"usd" (+ in, - out), "dan" (the post says it is one
    day), "datum" ((month, day) or None)}]. A week, a month, a streak, one fund alone or another coin's funds are not returned."""
    out = []
    for i, s in enumerate(rec):
        glava = _REP.sub("", s) or s
        u, o = _UTOK.search(glava), _ISTOK.search(glava)
        if bool(u) == bool(o) or _DUGO.search(glava) or _DRUGI_COIN.search(glava) or re.search(r"\bcumulative|\ball[- ]time\b", s, re.I):
            continue
        if re.search(r"\b(?:ibit|fbtc|blackrock|fidelity|grayscale|gbtc|arkb|bitb)\b(?!.*\betfs\b)", glava, re.I) or \
                not re.search(r"\b(?:btc|bitcoin)\b", glava + " " + (rec[i - 1] if i else ""), re.I):
            continue
        am = [v for v, _vi, a, b in iznosi(glava) if NAJMANJE <= v <= 5e9 and not re.search(r"\bprice\b|\bbtc at\b", glava[max(0, a - 12):a], re.I)]
        if len(am) == 1:
            m = _DATUM.search(glava)
            n = int(m.group("d") or m.group("d2")) if m else 0
            datum = (_MJESECI.index((m.group("m") or m.group("m2"))[:3].lower()) + 1, n) if 1 <= n <= 31 else None
            out.append({"usd": round(am[0]) * (1 if u else -1), "dan": bool(_DAN_RIJEC.search(s)), "datum": datum})
    return out


_SALA = re.compile(r"\bquadrillion\b|\bjk\b|\bsatire\b|\bparody\b|(?<!\w)/s\b", re.I)
_REKLAMA = re.compile(r"\bjoin (?:my|our|us)\b|\bsign up\b|\breferral\b|\bpromo code\b|\bgiveaway\b|\b(?:my|our) (?:premium|discord|telegram|vip)\b|"
                      r"\bvip (?:group|channel)\b|\bwatch (?:now|live|here)\b|\btry it\b|\bbook a demo\b|\brepost (?:for|to)\b|\bposition coupons?\b|"
                      r"\bsponsored\b|#ad\b|\bup to \d+x leverage\b", re.I)


def procitaj(text):
    """What one post says, or None for an advert or an obvious joke."""
    if _SALA.search(text or "") or _REKLAMA.search(text or ""):
        return None
    rec = recenice_od(text)
    sve = _tvrdnje(rec)
    return {"likv": likvidacije(rec, sve, _s_grafa(text)), "brojke": brojke(rec, sve), "fondovi": fondovi(rec)}


# ---------- copies ------------------------------------------------------------------------------------------------------------

_NAVOD = re.compile(r"(?:\b(?:via|per|by|from|source|says|according to|h/t|cc)\b:?|[-(])\s*@(\w{1,15})|@(\w{1,15})(?:'s)?\s+(?:reports?|reported|says|said|"
                    r"data|counted|tracked|numbers|shows?)\b", re.I)
# a figure of one of these is that house's own count: two accounts naming the same one are one voice. The liquidation page nearly
# everybody reads is not here: naming it does not make one account a copy of another (and the page says that they read the same one)
_KUCE = ("coinmarketcap", "glassnode", "cryptoquant", "the block", "santiment", "wintermute", "kaiko", "laevitas", "velo", "coinalyze")


_FRAZA = re.compile(r"\b(?:(?:in|over|within|during)\s+)?(?:(?:just|the|a|under)\s+)*(?:(?:past|last|previous)\s+)?(?:" + re.sub(r"\?P<\w+>", "?:", RAZDOBLJE.pattern) + ")", re.I)


@functools.lru_cache(maxsize=512)                  # a day's posts are held against each other in pairs
def _otisak(text):
    """(the words of a post as pairs, without numbers, names and links; the same without its amounts and its period: the words that are its author's own)."""
    def parovi(t):
        w = re.findall(r"[a-z']{3,}", re.sub(r"[@$#]\w+", " ", t.lower()))
        return frozenset(zip(w, w[1:]))
    t = ocisti(text)
    return parovi(t), parovi(_FRAZA.sub(" . ", IZNOS.sub(" . ", t)))


def isti_tekst(a, b):
    """The same text, perhaps with another number or a few words more: nearly all words are the same, or most of the author's own ones are. "liquidated in the last 24 hours" is how
    everybody writes: that alone does not make two posts of news accounts one."""
    (a, moje), (b, tvoje) = _otisak(a), _otisak(b)
    return min(len(a), len(b)) >= 4 and len(a & b) >= .75 * len(a | b) or min(len(moje), len(tvoje)) >= 4 and len(moje & tvoje) >= .6 * min(len(moje), len(tvoje))


@functools.lru_cache(maxsize=512)
def _navodi(h, text, qh):
    """Whom a post of account h names as its source: accounts and data houses, lower case. qh: the account it quotes."""
    t = ocisti(text)
    out = {(m.group(1) or m.group(2)).lower() for m in _NAVOD.finditer(t)}
    out |= {k.replace(" ", "") for k in _KUCE if re.search(rf"\b{k}\b", t, re.I)}
    out |= {qh.lower()} if qh else set()
    return frozenset(k for k in out if k not in h.lower())          # its own name is no source ("THE BLOCK: ..." of @TheBlockCo)


def _tko(p, skupine=None):
    """Whose voice a post is: its account, or the group of accounts it belongs to (_skupine)."""
    h = p["h"].lower()
    return str((skupine or {}).get(h, h))


def _prepisano(p, q):
    """Did one of two posts copy the other, or both the same third one: the same text, one names or quotes the other as its source, or they name the same source."""
    na, nb = (_navodi(x["h"], x["text"], x.get("qh")) for x in (p, q))
    return bool(q["h"].lower() in na or p["h"].lower() in nb or na & nb or isti_tekst(p["text"], q["text"]))


def nezavisni(p, q, skupine=None):
    """Two posts of different voices that did not copy each other."""
    return _tko(p, skupine) != _tko(q, skupine) and not _prepisano(p, q)


# ---------- the kept amounts -----------------------------------------------------------------------------------------------------

def _glasovi(clanovi, skupine):
    """Members that are independent of each other, one post an account, the oldest first (the later copy goes)."""
    out = []
    for c in sorted(clanovi, key=lambda c: c["ts"]):
        if all(nezavisni(c["p"], d["p"], skupine) for d in out):
            out.append(c)
    return out


def _skupina(tvrdnje, sati, razlika, skupine=None, uvjet=lambda g: True):
    """The newest group of at least MIN_BROJ independent accounts that wrote nearly the same amount within `sati` hours, or None:
    {"od", "do", "sredina", "plus", "racuna", "h", "ids", "tss", "ts0", "ts1"} and its members. tvrdnje: [{"usd", "ts", "p", ...}]."""
    for x in sorted(tvrdnje, key=lambda c: -c["ts"]):
        prozor = [c for c in tvrdnje if 0 <= x["ts"] - c["ts"] <= sati * 3600 and (c["usd"] > 0) == (x["usd"] > 0)]
        grupe = []
        for dno in {abs(c["usd"]) for c in prozor if abs(x["usd"]) / razlika <= abs(c["usd"]) <= abs(x["usd"])}:
            g = _glasovi([c for c in prozor if dno <= abs(c["usd"]) <= dno * razlika], skupine)
            if len(g) >= MIN_BROJ and uvjet(g):
                grupe.append((len(g), dno, g))
        if grupe:
            g = max(grupe, key=lambda x: x[:2])[2]
            v = sorted(abs(c["usd"]) for c in g)
            return {"od": v[0], "do": v[-1], "sredina": (v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2, "plus": g[0]["usd"] > 0,
                    "racuna": len(g), "h": [c["p"]["h"] for c in g], "ids": [str(c["p"]["id"]) for c in g], "tss": [c["ts"] for c in g],
                    "ts0": min(c["ts"] for c in g), "ts1": max(c["ts"] for c in g)}, g
    return None


def _tvrdi(posts, cit, polje):
    return [{**c, "ts": p["ts"], "p": p} for p in posts for c in cit[p["id"]][polje]]


def iznos_24h(posts, cit, skupine=None, vodi=None):
    """The amount of bets closed by force in 24 hours that independent accounts agree on: all bets, else those of the side the day's
    posts name most (never the smaller side alone: it would read as the whole). None when as many accounts wrote another amount."""
    for st in (None, vodi) if vodi else (None,):
        t = [c for c in _tvrdi(posts, cit, "brojke") if c["min"] == DAN_MIN and c["strana"] == st and NAJMANJE <= c["usd"] <= NAJVISE]
        x = _skupina(t, BROJ_SATI, BROJ_RAZLIKA, skupine, lambda g: any(c["opseg"] for c in g))
        if x:
            g = x[0]
            drugi = {c["p"]["h"] for c in t if c["ts"] >= g["ts1"] - BROJ_SATI * 3600 and c["p"]["h"] not in g["h"]
                     and not g["do"] / BROJ_RAZLIKA <= c["usd"] <= g["od"] * BROJ_RAZLIKA}
            if len(drugi) < g["racuna"]:
                return {**g, "strana": st, "drugi": len(drugi)}
    return None


def iznos_fondova(posts, cit, skupine=None):
    """The one-day net flow of the US spot Bitcoin funds that independent accounts agree on; "datum" (month, day) when they name it."""
    x = _skupina(_tvrdi(posts, cit, "fondovi"), FOND_SATI, FOND_RAZLIKA, skupine, lambda g: any(c["dan"] for c in g))
    if not x:
        return None
    dani = [tuple(c["datum"]) for c in x[1] if c["datum"]]
    return {**x[0], "datum": max(sorted(set(dani)), key=dani.count) if dani else None}


# ---------- one day --------------------------------------------------------------------------------------------------------------

def _stanje(a, b, o=0):
    """(accounts that write of bets on a rise, of bets on a fall, that both failed) -> (what the sentence may say, the side named more often or None):
    "vecina" one side leads the other by MIN_PREDNOST and has more than half of all, "obje" more than half write that both failed, "podijeljeno" neither, "premalo" too few."""
    n, vodi = a + b + o, "long" if a > b else "short" if b > a else None
    if n < MIN_RACUNA:
        return "premalo", vodi
    if a + b >= MIN_RACUNA and abs(a - b) >= MIN_PREDNOST and 2 * max(a, b) > n:
        return "vecina", vodi
    return "obje" if 2 * o > n else "podijeljeno", vodi


_JACE = {"?": 0, "obje": 1, "long": 2, "short": 2}      # which post of an account counts: the newest of the strongest kind


def dan(posts, t, skupine=None, izuzeti=(), nestale=()):
    """The 24 hours before t (FOND_SATI for the funds). posts: [{"id", "h", "ts", "text", "qh" (the account it quotes) or None}],
    every stored post of the window; the reader leaves out reposts. skupine: {account, lower case: its group} (_skupine), izuzeti: paid accounts (kol/shillers), nestale: ids
    that are gone from X. An account counts once, a group of accounts too; of its posts the newest that names a side decides. A post that only copies an older one of somebody else
    (_prepisano, the same side) gives its account no voice. "nije": accounts that write that bets failed, and not, or not clearly, whose."""
    van = {h.lower() for h in izuzeti} | IZVORI
    ok = [p for p in sorted(posts, key=lambda p: (p["ts"], str(p["id"]))) if t - FOND_SATI * 3600 <= p["ts"] < t
          and p["h"].lower() not in van and str(p["id"]) not in nestale]
    dan_ = [p for p in ok if p["ts"] >= t - D]
    cit = {p["id"]: procitaj(p["text"]) for p in ok}
    glas, vlastite = {}, []                             # voice -> (side, post); the posts that copy no older one
    for p in dan_:
        s, tko = (cit[p["id"]] or {}).get("likv"), _tko(p, skupine)
        if not s or any(x == s and _prepisano(q, p) for x, q in vlastite):
            continue
        vlastite.append((s, p))
        if tko not in glas or _JACE[s] >= _JACE[glas[tko][0]]:
            glas[tko] = (s, p)
    n = {k: sum(1 for s, _p in glas.values() if s == z) for k, z in (("long", "long"), ("short", "short"), ("obje", "obje"), ("nije", "?"))}
    stanje, vodi = _stanje(n["long"], n["short"], n["obje"])
    cist = [p for p in ok if cit[p["id"]]]
    return {"v": VERZIJA, "t": int(t), "racuna": len({p["h"].lower() for p in dan_}), "objava": len(dan_), **n, "stanje": stanje, "vodi": vodi,
            "objave": [[str(p["id"]), p["h"], p["ts"], s] for s, p in sorted(glas.values(), key=lambda x: -x[1]["ts"])],
            "iznos": iznos_24h([p for p in cist if p["ts"] >= t - D], cit, skupine, vodi), "fondovi": iznos_fondova(cist, cit, skupine)}


def dokaz(g, posts, fond=False):
    """Is a kept amount still written in the stored posts it names: at least MIN_BROJ different accounts, each with an amount inside
    the range. Read again from their texts every time before it is shown: a changed row, a deleted post or a wrong id takes the
    number off the page."""
    racuni = set()
    for p in posts:
        if g and str(p["id"]) in g["ids"] and p["h"].lower() not in IZVORI:
            rec = recenice_od(p["text"])
            v = [abs(c["usd"]) for c in fondovi(rec) if (c["usd"] > 0) == g["plus"]] if fond else \
                [c["usd"] for c in brojke(rec) if c["min"] == DAN_MIN and c["strana"] == g["strana"]]
            if any(g["od"] * .999 <= x <= g["do"] * 1.001 for x in v):
                racuni.add(p["h"].lower())
    return len(racuni) >= MIN_BROJ


# ---------- makroinf.db ------------------------------------------------------------------------------------------------------------

SCHEMA = """CREATE TABLE IF NOT EXISTS xpise_d (t INTEGER PRIMARY KEY, ts INTEGER, v TEXT, pov INTEGER DEFAULT 0, data TEXT)"""
_OBJAVE = """SELECT t.id, t.handle, t.ts, t.text, t.quoted_handle FROM tweets t JOIN accounts a ON a.handle = t.handle
             WHERE a.status IN ('aktivan', 'neaktivan') AND """
POVIJEST_OD, POVIJEST_DO = (2026, 11, 16), (2026, 12, 19)   # the days when 500 accounts were read; the reading stopped on 19.12.
PUN_DAN = 200                                              # a day with fewer stored posts was not read in full


def _p(r):
    return dict(zip(("id", "h", "ts", "text", "qh"), (str(r[0]), *r[1:])))


def _velike(gdje, args):
    """(posts, when they were asked last) of the big accounts the job of likvidacije/ asks by word: its database, read only. ([], 0) without it."""
    try:
        from likvidacije import podaci
        con = sqlite3.connect(f"file:{podaci.db_path()}?mode=ro", uri=True, timeout=5)
    except (ImportError, sqlite3.Error):
        return [], 0
    try:
        zadnji = con.execute("SELECT MAX(ts) FROM prolazi WHERE ok = 1").fetchone()[0] or 0
        return [_p((*r, None)) for r in con.execute(f"SELECT id, racun, ts, tekst FROM objave WHERE tekst IS NOT NULL AND {gdje}", args)], int(zadnji)
    except sqlite3.Error:
        return [], 0
    finally:
        con.close()


def _spoji(a, b):
    """Both lists, a post that is in both once."""
    return list({p["id"]: p for p in b + a}.values())


def _nestale(con, ids):
    """Which of these posts are gone from X (makroinf/deleted.py): nothing about them is counted, shown or linked."""
    from makroinf import store
    from makroinf.score import GONE
    out, ids = set(), list(ids)
    for k in range(0, len(ids), 500):
        dio = ids[k:k + 500]
        out |= {str(i) for i, in store.q(con, f"SELECT id FROM deletions WHERE id IN ({','.join('?' * len(dio))}) AND state IN ({','.join('?' * len(GONE))})", (*dio, *GONE))}
    return out


def _skupine(con):
    """{account, lower case: its group}: the look-alikes makroinf found (kv klasteri) and the accounts that publish the same texts and are one voice in the charts too
    (likvidacije/racuni.json, isti_glas)."""
    from makroinf import store
    sk = {h.lower(): f"skupina {k}" for h, k in (store.kv_json(con, "klasteri", {}) or {}).items()}
    try:
        from likvidacije import podaci
        isti = podaci.postavke()["isti_glas"]
    except (ImportError, OSError, ValueError, KeyError):
        isti = []
    for g in ([h.lower() for h in g] for g in isti):
        stare = {sk[h] for h in g if h in sk}
        sk = {h: g[0] if k in stare else k for h, k in sk.items()} | {h: g[0] for h in g}
    return sk


def _red(con, t, now, pov=0):
    from kol import shillers
    from makroinf import store
    od = int(t - FOND_SATI * 3600)
    posts = _spoji([_p(r) for r in store.q(con, _OBJAVE + "t.ts >= ? AND t.ts < ?", (od, int(t)))], _velike("ts >= ? AND ts < ?", (od, int(t)))[0])
    van = _nestale(con, [p["id"] for p in posts]) | {str(i) for i, in store.q(con, "SELECT DISTINCT id FROM calls WHERE promo = 1 AND ts >= ?", (od,))}
    d = dan(posts, t, _skupine(con), shillers.x_handles(), van)
    con.execute("INSERT OR REPLACE INTO xpise_d VALUES (?,?,?,?,?)", (int(t), int(now), VERZIJA, pov, json.dumps(d, ensure_ascii=False)))
    con.commit()
    return d


def run(con, now=None, ostalo=0, log=print):
    """The row of the newest reading; None while there is nothing new. The window ends when the accounts were last read, not now: hours nobody
    read must not look like a quiet day. ostalo: accounts still waiting for this reading (fetch.incremental's "left"); half a reading would
    look like a quiet day too, so it waits for them. The same reading is counted again after the big accounts were asked."""
    from makroinf import store
    now = int(now or time.time())
    con.execute(SCHEMA)
    t = int((store.q(con, "SELECT MAX(ts) FROM daily_fetch") or [[0]])[0][0] or 0)
    if not t or now - t > STARO_S:
        return None
    zt, zts, zv = (store.q(con, "SELECT t, ts, v FROM xpise_d WHERE pov = 0 ORDER BY t DESC LIMIT 1") or [(0, 0, "")])[0]
    if t > zt and ostalo:
        prvi = store.q(con, "SELECT MIN(ts) FROM daily_fetch WHERE ts > ?", (max(zt, now - D),))[0][0] or now
        if now - prvi < CEKAJ_S:
            return None
    if t <= zt and zv == VERZIJA and _velike("0", ())[1] <= zts:
        return None
    d = _red(con, t, now)
    log(store.PREFIX + f"što pišu na X-u: {d['racuna']} računa, oklade na rast {d['long']}, na pad {d['short']}, i jedne i druge {d['obje']}, nejasno {d['nije']} ({d['stanje']}), "
                       f"iznos {'da' if d['iznos'] else 'ne'}, fondovi {'da' if d['fondovi'] else 'ne'}")
    return d


def povijest(con, now=None, log=print):
    """Once (kv xpise_povijest), in the night's pass: a row for every day of POVIJEST_OD .. POVIJEST_DO, from the posts that are already
    here. It gives a quiet day its "last clear day". About 40 s of work."""
    from makroinf import store
    con.execute(SCHEMA)
    if store.kv(con, "xpise_povijest") == VERZIJA:
        return 0
    n = 0
    for t in range(calendar.timegm((*POVIJEST_OD, 0, 0, 0)) + D, calendar.timegm((*POVIJEST_DO, 0, 0, 0)) + 1, D):
        if store.q(con, "SELECT COUNT(*) FROM tweets WHERE ts >= ? AND ts < ?", (t - D, t))[0][0] >= PUN_DAN:
            _red(con, t, int(now or time.time()), 1)
            n += 1
    store.kv(con, "xpise_povijest", VERZIJA)
    con.commit()
    log(store.PREFIX + f"što pišu na X-u: {n} dana povijesti izračunato")
    return n


def load(now=None, con=None):
    """The newest row ready to be drawn, or None. Read again before it is shown: a post that is gone leaves the counts and the list, and an
    amount that its posts no longer carry is taken out. "staro": the last reading is too old to say anything about today. "prije": (t, side) of
    the last earlier reading with a clear majority."""
    from makroinf import store
    own = con is None
    con = store.ro() if own else con
    if con is None:
        return None
    try:
        r = store.q(con, "SELECT data FROM xpise_d ORDER BY t DESC LIMIT 1")
        if not r:
            return None
        d = json.loads(r[0][0])
        ids = sorted({o[0] for o in d["objave"]} | {i for k in ("iznos", "fondovi") if d.get(k) for i in d[k]["ids"]})
        upit, nema = ",".join("?" * len(ids)), _nestale(con, ids)
        zive = {p["id"]: p for p in _spoji([_p(x) for x in store.q(con, _OBJAVE + f"t.id IN ({upit})", ids)], _velike(f"id IN ({upit})", ids)[0])
                if p["id"] not in nema}
        d["objave"] = [o for o in d["objave"] if o[0] in zive]
        for k, z in (("long", "long"), ("short", "short"), ("obje", "obje"), ("nije", "?")):
            d[k] = sum(o[3] == z for o in d["objave"])
        d["stanje"], d["vodi"] = _stanje(d["long"], d["short"], d["obje"])
        for k, fond in (("iznos", False), ("fondovi", True)):
            if d.get(k) and not (dokaz(d[k], zive.values(), fond) and (fond or d[k]["strana"] in (None, d["vodi"]))):
                d[k] = None
        d["staro"] = int(now or time.time()) - d["t"] > STARO_S
        d["prije"] = None
        for (x,) in store.q(con, "SELECT data FROM xpise_d WHERE t < ? ORDER BY t DESC LIMIT 60", (d["t"] - D // 2,)):
            x = json.loads(x)
            if x["stanje"] == "vecina":
                d["prije"] = [x["t"], x["vodi"]]
                break
        return d
    except (ValueError, KeyError, TypeError, IndexError) as e:
        print(f"xpise: {type(e).__name__}: {e}"[:200], flush=True)
        return None
    finally:
        if own:
            con.close()
