"""Public page "Macro situation" (4.12.2026., vlasnik: "funding rate i ostali makro podaci s interpretacijom"; 5.12.
redizajn, vlasnik: "želim da sve bude prikazano u grafovima, vizualno prikazano, jednostavno i interpretirani podaci ...
uredno, lijepo, minimalistički prikazano i ko želi saznati da bude jasno označeno gdje kliknuti i kako proširiti").

  /macro-situation      /hr/makro-situacija

Layout: the overall state (one badge, "today in one paragraph", 2-3 reasons), then the indicators in four groups, each
a card with the current value, a real chart (inline SVG / CSS, no JavaScript: a line with axis labels over 30 days,
bars per exchange or per coin, bars diverging around zero for "longs pay" / "shorts pay", a stacked long / short bar,
daily columns, the 0-100 scale), one line reading the current value, and behind a clearly marked "Explain" button the
three answers (what it is / what it says now / what it means for you). Then "How the market really works" (market
makers, liquidity and stop hunts, squeezes, funding on a 1,000 $ example, open interest with price, the dollar and
bonds, how to use this for meme coins), the FAQ (JSON-LD), sources and links.

5.12. (vlasnik, "inspirirano liquidate.fun" + korelacije): the options card carries the max pain of the nearest BTC
and ETH expiries; new cards for the Hyperliquid whales (long / short per coin, liquidation clusters, the largest
positions with a shortened address) and the SOL order-book walls (a depth ladder); the liquidations card adds Binance
and Bybit (websockets) to OKX; and the section "What moves together" (makrosit/dodaci.korel_view: a correlation grid
coloured only where reliable, 3-5 plain conclusions, two dual-line charts, links). Tables are drawn as div grids: the
site's shell folds real tables into rows on phones.

Built ONLY from stored rows (makrosit/collect.py via makrosit/tumac.load; ui/public caches the HTML a short time on
top): a page view never calls an API. A source that is missing or late is named in a small note and its card is not
drawn; numbers are never invented.

Never shown (CLAUDE.md 27.11.): our cut-offs, weights or formulas, API keys, env names, internal services, wallets,
costs.

Indexing (owner's rule: every indexing change is described to him before a deploy): one switch, env MAKRO_INDEX.
  off (default)  meta robots noindex,follow + X-Robots-Tag "noindex, follow" (run_ui), not in the sitemap, no Allow line
                 in robots.txt (the existing "Disallow: /" covers the path)
  MAKRO_INDEX=1  indexable: both paths get their Allow lines in robots.txt and are added to the sitemap next to the
                 core (ui/public.sitemap; ui/seoindex is left unchanged, its own tests guard it)
Linked from the site menu (Meme coins group, ui/sitenav plugin) and from the market pages' "More market data" chips.
"""
import json
import os
import re
import time

from ui.html import esc

PAGE = {"en": "/macro-situation", "hr": "/hr/makro-situacija"}
CACHE_S = int(os.environ.get("MAKRO_PAGE_CACHE_S", "180"))   # ui/public keeps the built HTML this long (5.12.)
LINKS = {"en": (("/meme-coin-season-index", "Meme coin season index"), ("/solana-meme-coins", "Top Solana meme coins"),
                ("/rug-check", "Rug checks"), ("/solana-market", "Solana market data"), ("/pricing", "Pricing")),
         "hr": (("/hr/indeks-sezone-meme-coina", "Indeks sezone meme coina"),
                ("/hr/solana-meme-coini", "Top Solana meme coini"), ("/hr/provjera", "Provjera ruga"),
                ("/hr/solana-trziste", "Podaci o Solana tržištu"), ("/hr/cijene", "Cijene"))}
SRC_NAME = {"en": {"okx": "OKX (funding, open interest, long/short)", "okx_liq": "liquidations (OKX)",
                   "hyperliquid": "coin futures (Hyperliquid)", "coinbase": "Coinbase premium",
                   "cg_global": "Bitcoin dominance (CoinGecko)", "okx_fhist": "funding history (OKX)",
                   "fred": "US markets (FRED; else US Treasury, NY Fed, Yahoo, ECB)",
                   "stable": "stablecoins (DefiLlama)", "deribit": "options (Deribit)",
                   "binance": "Binance", "bybit": "Bybit", "fng": "Fear & Greed (alternative.me)",
                   "hl_kitovi": "whale positions (Hyperliquid)", "zidovi": "SOL order books",
                   "cg_vol": "exchange volume (CoinGecko)", "korel": "what moves together"},
            "hr": {"okx": "OKX (funding, open interest, long/short)", "okx_liq": "likvidacije (OKX)",
                   "hyperliquid": "futuresi coina (Hyperliquid)", "coinbase": "Coinbase premija",
                   "cg_global": "dominacija Bitcoina (CoinGecko)", "okx_fhist": "povijest fundinga (OKX)",
                   "fred": "američka tržišta (FRED; inače američka riznica, njujorški Fed, Yahoo, ECB)",
                   "stable": "stablecoini (DefiLlama)",
                   "deribit": "opcije (Deribit)", "binance": "Binance", "bybit": "Bybit",
                   "fng": "strah i pohlepa (alternative.me)", "hl_kitovi": "pozicije kitova (Hyperliquid)",
                   "zidovi": "knjige naloga za SOL", "cg_vol": "volumen burzi (CoinGecko)",
                   "korel": "što se s čim poklapa"}}

T = {
    "en": dict(
        title="Macro situation today: funding, leverage, dollar, explained | MemeSonar",
        desc="Funding rates per coin, open interest, liquidations, Coinbase premium, volatility, stablecoins, Fear & "
             "Greed and the dollar, in charts and plain words: what each says now and what it means for meme coins.",
        crumb="Market", h1="Macro situation", lead="The big numbers behind crypto prices, in charts and plain words: "
        "what each one says today and what it can mean for meme coins and for you.",
        upd="Updated {t} UTC", nfa="Not financial advice.", today="Today in one paragraph", state="Overall state",
        why="Why", late="Not shown right now because the data is late or unavailable: {s}.",
        nodata="The macro data is being collected. The first readings appear here within an hour.",
        explain="Explain", what="What it is", now="What it says now", means="What it means for you",
        faq="Frequently asked questions", more="More market data", onpage="On this page",
        g_lev="Leverage: how much is bet with borrowed money", g_flow="Money flows", g_mood="Mood and volatility",
        g_tradfi="Traditional markets", g_edu="How the market really works",
        tradfi_p="Crypto is a risky asset: when the dollar and US bond yields rise, safe places pay more and money "
                 "leaves risky bets; when they fall, money goes looking for risk again.",
        lev_p="Futures let traders bet with borrowed money. The more of it there is, the bigger the forced selling "
              "(or buying) when the price moves against them.",
        edu_p="Short explainers for the ideas behind the numbers. Tap a topic to open it.",
        src="Sources: Binance, Bybit, OKX, Hyperliquid, Deribit, Coinbase, Kraken, DefiLlama, CoinGecko, "
            "alternative.me and FRED (Federal Reserve Bank of St. Louis). Derivatives and order books are read every "
            "hour, liquidations of Binance and Bybit live, whale positions every six hours, US markets, stablecoins, "
            "options and exchange volume once a day.",
        longs="Longs pay", shorts="Shorts pay", axis_l="← shorts pay", axis_r="longs pay →",
        ls_short="← short", ls_long="long →",
        open_more="Open"),
    "hr": dict(
        title="Makro situacija danas: funding, poluga, dolar, objašnjeno | MemeSonar",
        desc="Funding po coinu, open interest, likvidacije, Coinbase premija, volatilnost, stablecoini, strah i "
             "pohlepa i dolar, u grafovima i jednostavnim riječima: što svaki govori i što znači za meme coine.",
        crumb="Tržište", h1="Makro situacija", lead="Veliki brojevi iza kripto cijena, u grafovima i jednostavnim "
        "riječima: što svaki od njih govori danas i što može značiti za meme coine i za tebe.",
        upd="Osvježeno {t} UTC", nfa="Nije financijski savjet.", today="Danas u jednom odlomku",
        state="Ukupno stanje", why="Zašto", late="Trenutačno se ne prikazuje jer podaci kasne ili nisu dostupni: {s}.",
        nodata="Makro podaci se upravo prikupljaju. Prva očitanja pojavit će se ovdje u roku od sat vremena.",
        explain="Objasni mi", what="Što je to", now="Što sada govori", means="Što to znači za tebe",
        faq="Česta pitanja", more="Još podataka o tržištu", onpage="Na ovoj stranici",
        g_lev="Poluga: koliko se kladi posuđenim novcem", g_flow="Tokovi novca", g_mood="Raspoloženje i volatilnost",
        g_tradfi="Tradicionalna tržišta", g_edu="Kako tržište stvarno radi",
        tradfi_p="Kripto je rizična imovina: kad dolar i prinosi američkih obveznica rastu, sigurna mjesta plaćaju više "
                 "i novac izlazi iz rizičnih oklada; kad padaju, novac opet traži rizik.",
        lev_p="Futuresi traderima omogućuju klađenje posuđenim novcem. Što ga je više, to je veća prisilna prodaja "
              "(ili kupnja) kad se cijena okrene protiv njih.",
        edu_p="Kratka objašnjenja pojmova iza brojki. Dodirni temu da je otvoriš.",
        src="Izvori: Binance, Bybit, OKX, Hyperliquid, Deribit, Coinbase, Kraken, DefiLlama, CoinGecko, "
            "alternative.me i FRED (Federal Reserve Bank of St. Louis). Derivati i knjige naloga čitaju se svaki sat, "
            "likvidacije Binancea i Bybita uživo, pozicije kitova svakih šest sati, američka tržišta, stablecoini, "
            "opcije i volumen burzi jednom dnevno.",
        longs="Plaćaju longovi", shorts="Plaćaju shortovi", axis_l="← plaćaju shortovi", axis_r="plaćaju longovi →",
        ls_short="← short", ls_long="long →",
        open_more="Otvori"),
}

FAQ = {
    "en": [
        ("What is a funding rate?", "Perpetual futures have no expiry date, so exchanges keep their price close to the "
         "real coin with a small payment between traders every few hours. When more traders bet on a rise, those "
         "longs pay the shorts (positive funding); when more bet on a fall, the shorts pay the longs (negative "
         "funding). A high funding rate means the bet on a rise is crowded and expensive to hold."),
        ("What does open interest mean?", "Open interest is the total value of futures positions that are still open. "
         "Rising open interest means new money is being bet, mostly with borrowed money; falling open interest means "
         "positions are being closed or force-closed."),
        ("What is a liquidation?", "When a trader borrows to bet and the price moves against them, their own money "
         "runs out and the exchange closes the bet by force. Many liquidations at once push the price further in the "
         "same direction, which is why sudden crashes and squeezes happen."),
        ("What is the long/short ratio?", "It counts trader accounts: how many bet on a rise for each one that bets on "
         "a fall. It shows what the crowd of smaller traders thinks; at extremes the crowd is often on the wrong side."),
        ("What is the Coinbase premium?", "The gap between Bitcoin's price on Coinbase, popular with US investors and "
         "funds, and on Binance, used worldwide. A positive gap means US buyers are paying up; a negative one means "
         "the US is selling."),
        ("What is implied volatility (DVOL)?", "It is how big a price move options traders expect over the next "
         "month, read from option prices on Deribit. High values mean fear of big swings; very low values mean a "
         "calm that often ends suddenly."),
        ("Why does the dollar matter for crypto?", "Crypto is priced in dollars and is a risky asset. A stronger "
         "dollar and higher US yields make safe assets more attractive and money more expensive, so investors take "
         "less risk. A weaker dollar and falling yields usually do the opposite."),
        ("Why do stablecoins matter?", "Stablecoins are crypto dollars. When their supply grows, new money is sitting "
         "on-chain ready to buy; when it shrinks, money is leaving crypto."),
        ("Is this a buy or sell signal?", "No. It is a description of the market's state with the most likely "
         "consequences in plain words. Markets can stay overheated or fearful longer than expected. Not financial "
         "advice."),
    ],
    "hr": [
        ("Što je funding rate?", "Trajni futuresi (perpetuals) nemaju datum isteka, pa burze drže njihovu cijenu blizu "
         "prave cijene coina malom uplatom između tradera svakih nekoliko sati. Kad se više tradera kladi na rast, "
         "longovi plaćaju shortovima (pozitivan funding); kad se više kladi na pad, shortovi plaćaju longovima "
         "(negativan funding). Visok funding znači da je oklada na rast prenapučena i skupa za držanje."),
        ("Što znači open interest?", "Open interest je ukupna vrijednost futures pozicija koje su još otvorene. Rast "
         "znači da se ulaže novi novac, uglavnom posuđeni; pad znači da se pozicije zatvaraju ili prisilno zatvaraju."),
        ("Što je likvidacija?", "Kad trader posudi novac za okladu, a cijena krene protiv njega, ponestane mu vlastitog "
         "novca i burza prisilno zatvori okladu. Mnogo likvidacija odjednom gura cijenu još dalje u istom smjeru, "
         "zato se događaju nagli padovi i skokovi."),
        ("Što je omjer long/short?", "Broji račune tradera: koliko ih se kladi na rast na svaki koji se kladi na pad. "
         "Pokazuje što misli gomila manjih tradera; u krajnostima je gomila često na krivoj strani."),
        ("Što je Coinbase premija?", "Razlika između cijene Bitcoina na Coinbaseu, popularnom među američkim ulagačima "
         "i fondovima, i na Binanceu, koji se koristi u cijelom svijetu. Pozitivna razlika znači da američki kupci "
         "plaćaju više; negativna da Amerika prodaje."),
        ("Što je implicirana volatilnost (DVOL)?", "To je koliki pomak cijene u idućih mjesec dana očekuju traderi "
         "opcijama, iščitan iz cijena opcija na Deribitu. Visoke vrijednosti znače strah od velikih oscilacija; vrlo "
         "niske znače mir koji često naglo završi."),
        ("Zašto je dolar važan za kripto?", "Kripto se izražava u dolarima i rizična je imovina. Jači dolar i viši "
         "američki prinosi čine sigurnu imovinu privlačnijom, a novac skupljim, pa ulagači manje riskiraju. Slabiji "
         "dolar i niži prinosi obično djeluju suprotno."),
        ("Zašto su važni stablecoini?", "Stablecoini su kripto dolari. Kad njihova ponuda raste, novi novac čeka na "
         "blockchainu spreman za kupnju; kad se smanjuje, novac izlazi iz kripta."),
        ("Je li ovo signal za kupnju ili prodaju?", "Nije. Ovo je opis stanja tržišta s najvjerojatnijim posljedicama "
         "jednostavnim riječima. Tržište može ostati pregrijano ili uplašeno dulje nego što se očekuje. Nije "
         "financijski savjet."),
    ],
}

# "How the market really works": (title, [paragraph | ("table", head, rows) | ("list", items)]); factual, neutral
EDU = {
    "en": [
        ("Who market makers are and how they earn", [
            "Market makers are firms (mostly running algorithms) that keep buy and sell orders in the order book on both "
            "sides of the price all the time. They earn the small gap between the price they buy at and the price they "
            "sell at (the spread), and exchanges often pay them small rebates for providing that liquidity.",
            "They do not try to bet on the direction: the position they pick up from trading is usually hedged on another "
            "exchange or in futures. Without them buying and selling would be slower and more expensive.",
            "In thin order books, as with small meme coins, a single larger market maker or trader can move the price, "
            "and market makers pull their orders when the market gets wild, so the spread and slippage suddenly widen. "
            "Some small tokens also pay market makers to keep trading active, which can make volume look healthier than "
            "real demand is."]),
        ("What liquidity is and why the price runs for stop-losses", [
            "Liquidity is how much can be bought or sold without moving the price much. A big order needs the other "
            "side: whoever wants to buy a lot needs a lot of sellers.",
            "Stop-losses and liquidation prices are exactly that: orders that will certainly fill when the price gets "
            "there. When many sit at the same place, for example just below an obvious low or a round number, that "
            "place is a pool of liquidity. The price often pokes through such a level briefly, fills those orders and "
            "turns back (a 'liquidity grab' or 'stop hunt').",
            "This needs no conspiracy: large buyers simply go where there are enough sellers. In practice: do not put "
            "your stop exactly where everyone else puts theirs, and expect quick wicks around obvious levels."]),
        ("Long squeeze and short squeeze", [
            "Long squeeze: many traders are long with leverage. A small drop triggers the first liquidations; the "
            "exchange sells their positions by force, which pushes the price lower and liquidates the next ones. The "
            "chain ends in a sharp drop.",
            "Short squeeze is the same upside down: many shorts, the price starts to rise, forced buying lifts it "
            "further.",
            "High positive funding with rising open interest shows that fuel for a long squeeze has built up; negative "
            "funding does the same for a short squeeze. It shows where the risk is bigger, not when it will happen."]),
        ("Funding rate on an example", [
            "You hold a 1,000 $ long on a perpetual future and funding is +0.01% per 8 hours. Every 8 hours you pay "
            "1,000 $ × 0.01% = 0.10 $ to the shorts: 0.30 $ a day, about 9 $ a month.",
            "At +0.05% per 8 hours you pay 0.50 $ every 8 hours, about 45 $ a month: 4.5% of the position just to "
            "hold it.",
            "When funding is negative, for example −0.02%, your long receives 0.20 $ every 8 hours and the shorts pay. "
            "That is why high funding slowly pushes longs out, and why it shows which side is crowded."]),
        ("Open interest and price: four combinations", [
            ("table", ("Price", "Open interest", "What it usually means"), (
                ("↑", "↑", "New money enters, mostly longs: the move has fuel, but leverage builds up."),
                ("↑", "↓", "Shorts are closing (covering): a rise without new money, often short-lived."),
                ("↓", "↑", "New shorts pile in: pressure down with leverage; a short squeeze can follow later."),
                ("↓", "↓", "Longs exit or get liquidated: a clean-out; when it ends, the market is lighter."))),
            "Read it together with funding: rising open interest with high positive funding is the most crowded "
            "combination."]),
        ("Why the dollar and bonds move crypto", [
            "Crypto is a risky asset priced in dollars. When US bond yields rise, investors earn more without risk, so "
            "there is less reason to take it; a stronger dollar also tightens money around the world.",
            "When the Fed cuts rates or the dollar weakens, money gets cheaper and more often looks for returns in "
            "riskier assets. The link is not constant and does not hold every day, but in big moves it often wins."]),
        ("How to use this for meme coins", [
            ("list", (
                "Macro does not pick a coin; it sets the wind. Use it to size positions, not as a buy or sell signal.",
                "When leverage is overheated and the mood is greedy, keep positions smaller and avoid buying right "
                "after a sharp jump.",
                "When longs were just wiped out and fear is high, forced selling is mostly done, but wait for buyers to "
                "come back.",
                "Check funding on the coin itself: if longs pay a lot there, a drop can be sudden.",
                "When the dollar and yields rise and stablecoins shrink, the smallest coins usually lose most.",
                "No single number is a signal. Not financial advice."))]),
    ],
    "hr": [
        ("Tko su market makeri i kako zarađuju", [
            "Market makeri su tvrtke (uglavnom s algoritmima) koje stalno drže naloge za kupnju i prodaju u knjizi "
            "naloga, s obje strane cijene. Zarađuju na maloj razlici između cijene po kojoj kupuju i po kojoj prodaju "
            "(spread), a burze im često plaćaju i male rabate za tu likvidnost.",
            "Ne pokušavaju se kladiti na smjer: poziciju koju skupe trgovanjem obično zaštite (hedgiraju) na drugoj "
            "burzi ili futuresima. Bez njih bi kupnja i prodaja bile sporije i skuplje.",
            "U tankim knjigama naloga, kao kod malih meme coina, i jedan veći market maker ili trader može pomaknuti "
            "cijenu, a market makeri povlače naloge kad tržište podivlja, pa se spread i proklizavanje naglo povećaju. "
            "Neki mali tokeni plaćaju market makere da održavaju trgovanje, pa volumen može izgledati zdravije nego što "
            "je stvarna potražnja."]),
        ("Što je likvidnost i zašto cijena ide po stop-lossove", [
            "Likvidnost je koliko se može kupiti ili prodati bez velikog pomaka cijene. Veliki nalog treba drugu "
            "stranu: tko želi kupiti mnogo, treba mnogo prodavača.",
            "Stop-lossovi i cijene likvidacije upravo su to: nalozi koji će se sigurno izvršiti kad cijena dođe do "
            "njih. Kad ih je mnogo na istom mjestu, na primjer odmah ispod očitog dna ili okruglog broja, to mjesto je "
            "bazen likvidnosti. Cijena često kratko probije takvu razinu, pokupi te naloge i vrati se (‘liquidity grab’ "
            "ili ‘stop hunt’).",
            "Za to ne treba zavjera: veliki kupci jednostavno idu tamo gdje ima dovoljno prodavača. Praktično: ne "
            "stavljaj stop točno tamo gdje ga stavljaju svi i očekuj brze fitilje oko očitih razina."]),
        ("Long squeeze i short squeeze", [
            "Long squeeze: mnogo tradera je u longu s polugom. Mali pad aktivira prve likvidacije; burza njihove "
            "pozicije prisilno prodaje, što gura cijenu niže i likvidira sljedeće. Lanac završi naglim padom.",
            "Short squeeze je isto, samo naopako: mnogo shortova, cijena krene gore, a prisilne kupnje je dižu još više.",
            "Visok pozitivan funding uz rastući open interest pokazuje da se nagomilalo gorivo za long squeeze; "
            "negativan funding isto za short squeeze. To pokazuje gdje je rizik veći, ne kada će se dogoditi."]),
        ("Funding rate na primjeru", [
            "Držiš long od 1.000 $ na trajnom futuresu, a funding je +0,01 % po 8 sati. Svakih 8 sati plaćaš "
            "1.000 $ × 0,01 % = 0,10 $ shortovima: 0,30 $ dnevno, oko 9 $ mjesečno.",
            "Pri +0,05 % po 8 sati plaćaš 0,50 $ svakih 8 sati, oko 45 $ mjesečno: 4,5 % pozicije samo za držanje.",
            "Kad je funding negativan, na primjer −0,02 %, tvoj long svakih 8 sati prima 0,20 $, a plaćaju shortovi. "
            "Zato visok funding polako tjera longove van i zato pokazuje koja je strana prenapučena."]),
        ("Open interest i cijena: četiri kombinacije", [
            ("table", ("Cijena", "Open interest", "Što obično znači"), (
                ("↑", "↑", "Ulazi novi novac, uglavnom longovi: pomak ima gorivo, ali se gradi poluga."),
                ("↑", "↓", "Shortovi se zatvaraju: rast bez novog novca, često kratkog daha."),
                ("↓", "↑", "Ulaze novi shortovi: pritisak prema dolje s polugom; kasnije može doći short squeeze."),
                ("↓", "↓", "Longovi izlaze ili su likvidirani: čišćenje; kad završi, tržište je lakše."))),
            "Čitaj zajedno s fundingom: rastući open interest uz visok pozitivan funding najprenapučenija je "
            "kombinacija."]),
        ("Zašto dolar i obveznice pomiču kripto", [
            "Kripto je rizična imovina čija se cijena izražava u dolarima. Kad prinosi američkih obveznica rastu, "
            "ulagači zarađuju više bez rizika, pa imaju manje razloga riskirati; jači dolar dodatno steže novac u "
            "cijelom svijetu.",
            "Kad Fed spušta kamate ili dolar slabi, novac postaje jeftiniji i češće traži zaradu u rizičnijoj imovini. "
            "Ta veza nije stalna i ne vrijedi svaki dan, ali u velikim pomacima često prevlada."]),
        ("Kako ovo koristiti za meme coine", [
            ("list", (
                "Makro ne bira coin, nego određuje vjetar. Koristi ga za veličinu pozicije, ne kao signal za kupnju "
                "ili prodaju.",
                "Kad je poluga pregrijana, a raspoloženje pohlepno, drži manje pozicije i ne kupuj odmah nakon naglog "
                "skoka.",
                "Kad su longovi upravo očišćeni, a strah je velik, prisilne prodaje su uglavnom gotove, ali pričekaj "
                "da se kupci vrate.",
                "Pogledaj funding na samom coinu: ako tamo longovi puno plaćaju, pad može biti nagao.",
                "Kad dolar i prinosi rastu, a stablecoini se smanjuju, najmanji coini obično najviše gube.",
                "Nijedan broj sam po sebi nije signal. Nije financijski savjet."))]),
    ],
}

def index_on():
    """The owner's switch: MAKRO_INDEX=1 makes the page indexable and puts it in the sitemap."""
    return os.environ.get("MAKRO_INDEX", "").strip() == "1"


def is_public(path):
    return (path or "").rstrip("/") in PAGE.values()


def public_route(path):
    p = (path or "").rstrip("/")
    for lang, pth in PAGE.items():
        if p == pth:
            return lambda: page(lang)
    return None


def nav_items(lang):
    lang = "en" if lang == "en" else "hr"
    n, d = (("Macro situation", "Funding, leverage, dollar: explained") if lang == "en" else
            ("Makro situacija", "Funding, poluga, dolar: objašnjeno"))
    return [("coins", PAGE[lang], n, d)]


def robots_lines():
    return "".join(f"Allow: {p}$\n" for p in PAGE.values()) if index_on() else ""


def urls():
    """(en, hr, priority) for the sitemap, only while MAKRO_INDEX=1."""
    return [(PAGE["en"], PAGE["hr"], "0.8")] if index_on() else []


def _jsonld(lang, title, desc, updated):
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", a)}}
        for q, a in FAQ[lang]]}
    page = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
            "url": base + PAGE[lang], "inLanguage": lang}
    if updated:
        page["dateModified"] = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(updated))
    return "".join('<script type="application/ld+json">' + json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
                   + "</script>" for o in (page, faq))


GROUPS = (("lev", "g_lev", "lev_p"), ("flow", "g_flow", None), ("mood", "g_mood", None),
          ("tradfi", "g_tradfi", "tradfi_p"))
WIDE = ("fcoins",)
STATE_COLOR = {"calm": "#16a34a", "overheated": "#e0702e", "washed": "#2a78d6", "riskoff": "#b0397a"}

CSS = """
.ms{--ms-long:#e0702e;--ms-short:#2a78d6;--ms-ink:var(--acc,#4f46e5);--ms-card:var(--bg,#fff);
--ms-soft:var(--soft,#f6f7fb);font-variant-numeric:tabular-nums}
.ms .asof{color:var(--mut);font-size:14px;margin:-6px 0 18px}
.ms-sum{border:1px solid var(--line);border-radius:18px;background:var(--ms-card);padding:18px 18px 14px;margin:0 0 14px}
.ms-badge{display:inline-flex;align-items:center;gap:8px;border-radius:999px;padding:5px 12px 5px 10px;font-weight:700;
font-size:15px;background:color-mix(in srgb,var(--sc) 12%,transparent);color:var(--sc)}
.ms-badge i{width:9px;height:9px;border-radius:50%;background:var(--sc)}
.ms-st{display:block;font-weight:500;color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.05em;
margin:0 0 6px}
.ms-sum h2{font-size:18px;margin:14px 0 4px}.ms-sum p{margin:4px 0 8px;font-size:16.5px;line-height:1.6}
.ms-sum ul{margin:4px 0 0;padding-left:20px}.ms-sum li{margin:3px 0}.ms-sum b.why{font-size:14px;color:var(--mut)}
.ms-late{font-size:13.5px;color:var(--mut);border:1px dashed var(--line);border-radius:12px;padding:9px 12px;
margin:0 0 14px}
.ms-toc{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 4px;font-size:13.5px}
.ms-toc a{border:1px solid var(--line);border-radius:999px;padding:4px 11px;color:var(--mut)}
.ms-toc a:hover{color:var(--fg);border-color:var(--mut)}
.ms h2.s{scroll-margin-top:80px}.ms .gp{color:var(--mut);max-width:760px;margin:-4px 0 12px;font-size:15px}
.ms-g{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;margin:0 0 22px}
@media(min-width:860px){.ms-g{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.ms-g .wide{grid-column:1/-1}}
.msc{border:1px solid var(--line);border-radius:16px;background:var(--ms-card);padding:14px 16px 10px;min-width:0;
display:flex;flex-direction:column;scroll-margin-top:80px}
.msc h3{margin:0;font-size:15px;font-weight:650;color:var(--mut)}
.msv{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 10px;margin:4px 0 2px}
.msv b{font-size:30px;letter-spacing:-.02em;line-height:1.15;color:var(--fg)}.msv span{color:var(--mut);font-size:13px}
.ml{margin:4px 0 8px;font-size:15.5px;line-height:1.5;font-weight:550}
.mnote{color:var(--mut);font-size:12.5px;margin:2px 0 6px}
.ch{margin:8px 0 6px}.ch figcaption{font-size:12px;color:var(--mut);margin:0 0 4px}
.lc{display:grid;grid-template-columns:max-content minmax(0,1fr);grid-template-rows:118px auto;column-gap:6px}
.lc .ya{position:relative;font-size:11px;color:var(--mut)}
.lc .ya span{position:absolute;right:0;transform:translateY(-50%);white-space:nowrap;line-height:1}
.lc svg{display:block;width:100%;height:118px;overflow:visible}
.lc .xa{grid-column:2;display:flex;justify-content:space-between;font-size:11px;color:var(--mut);margin-top:3px}
.ms .gl{stroke:var(--line);stroke-width:1}.ms .gz{stroke:var(--mut);stroke-opacity:.55;stroke-dasharray:3 3}
.ms .ln{fill:none;stroke:var(--ms-ink);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.ms .ar{fill:var(--ms-ink);fill-opacity:.08;stroke:none}.ms .dot{stroke:var(--ms-ink);stroke-width:7;stroke-linecap:round}
.ms .cp{fill:var(--ms-long)}.ms .cn{fill:var(--ms-short)}.ms .cu{fill:var(--ms-ink);fill-opacity:.75}
.db{font-size:13px;--lw:62px}.db .ax{display:grid;grid-template-columns:var(--lw) minmax(0,1fr) 80px;column-gap:6px;color:var(--mut);font-size:11.5px;
margin:0 0 4px}.db .ax span:nth-child(2){display:flex;justify-content:space-between}
.db h4{margin:8px 0 3px;font-size:12px;font-weight:650;text-transform:uppercase;letter-spacing:.04em}
.db h4.l{color:var(--ms-long)}.db h4.s{color:var(--ms-short)}
.ms-dr{display:grid;grid-template-columns:var(--lw) minmax(0,1fr) 80px;column-gap:6px;align-items:center;min-height:22px}
.ms-dr .ms-lb{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-dr .ms-tk{display:block;position:relative;height:12px;background:linear-gradient(var(--line),var(--line)) 50% 0/1px 100% no-repeat}
.ms-dr .ms-tk i{position:absolute;top:1px;height:10px;border-radius:3px;min-width:2px}
.ms-dr .ms-tk i.p{left:50%;background:var(--ms-long)}.ms-dr .ms-tk i.n{right:50%;background:var(--ms-short)}
.ms-dr .ms-vl{text-align:right;white-space:nowrap}.ms-dr .mk{color:var(--ms-long);font-size:10px;margin-left:3px}
.db .lg{color:var(--mut);font-size:11.5px;margin:6px 0 0}
.hb{--lw:74px}.hb .ms-hr{display:grid;grid-template-columns:var(--lw) minmax(0,1fr) auto;gap:8px;align-items:center;font-size:13px;
min-height:22px}.hb .ms-hr .ms-lb{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hb .ms-tk{display:block;height:10px;border-radius:3px;background:var(--ms-soft)}.hb .ms-tk i{display:block;height:100%;border-radius:3px;
background:var(--ms-ink);opacity:.7}.hb .ms-vl{text-align:right;white-space:nowrap}.hb .ms-vl small{margin-left:6px}
.ms .up{color:var(--good,#16a34a)}.ms .dn{color:#d1453b}
.sb .bar{display:flex;height:14px;border-radius:7px;overflow:hidden;background:var(--ms-soft)}
.sb .bar i{display:block;height:100%}.sb .bar i.long{background:var(--ms-long)}.sb .bar i.short{background:var(--ms-short)}
.sb .lgd{display:flex;justify-content:space-between;flex-wrap:wrap;gap:2px 10px;font-size:12.5px;margin-top:5px}
.sb .lgd span{display:inline-flex;align-items:center;gap:6px}.sb .lgd i{width:9px;height:9px;border-radius:2px}
.sb .lgd i.long{background:var(--ms-long)}.sb .lgd i.short{background:var(--ms-short)}
.sc .bar{position:relative;height:12px;border-radius:6px;background:linear-gradient(90deg,#d1453b,#f2b33d 50%,#16a34a)}
.sc .bar b{position:absolute;top:-4px;width:4px;height:20px;border-radius:2px;background:var(--fg);
box-shadow:0 0 0 2px var(--ms-card);transform:translateX(-50%)}
.sc .lgd{display:flex;justify-content:space-between;font-size:11.5px;color:var(--mut);margin-top:4px}
.ms details.mx,.ms details.edu{padding-bottom:0}.ms .mx>summary:after,.ms .edu>summary:after{content:none}
.ms details.mx{margin-top:auto;border-top:1px solid var(--line);border-bottom:0;padding:6px 0 0}
.ms details.edu{padding:0 14px}.ms .edu p,.ms .mx p{color:inherit}
.mx>summary,.edu>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:8px;user-select:none}
.mx>summary::-webkit-details-marker,.edu>summary::-webkit-details-marker{display:none}
.ms .mx>summary{display:inline-flex;gap:8px;justify-content:flex-start;font-size:13.5px;font-weight:650;color:var(--ms-ink);border:1px solid var(--line);
border-radius:999px;padding:4px 12px 4px 13px;margin:2px 0 4px}
.mx>summary:hover,.mx>summary:focus-visible{border-color:var(--ms-ink)}
.ms .chev{width:8px;height:8px;border-right:2px solid currentColor;border-bottom:2px solid currentColor;
transform:rotate(45deg) translateY(-2px);transition:transform .15s;flex:none}
.ms details[open]>summary .chev{transform:rotate(-135deg) translate(-1px,-1px)}
.mx dl{margin:6px 0 6px}.mx dt{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);
margin-top:9px}.mx dd{margin:2px 0 0;font-size:15px;line-height:1.55}
.ms-edu{display:grid;gap:8px;margin:0 0 22px}
.ms details.edu{border:1px solid var(--line);border-radius:14px;background:var(--ms-card)}
.edu>summary{justify-content:space-between;padding:12px 0;font-weight:650;font-size:16px}
.edu>summary .chev{color:var(--mut)}.edu[open]>summary{border-bottom:1px solid var(--line)}
.edu .eb{padding:8px 0 10px;max-width:760px}.edu p{margin:6px 0;font-size:15.5px;line-height:1.6}
.edu ul{margin:6px 0;padding-left:20px;font-size:15.5px;line-height:1.6}
.edu table{width:100%;border-collapse:collapse;font-size:14px;margin:6px 0}
.edu th,.edu td{padding:6px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
.edu td.c{text-align:center;font-size:17px;width:56px}
.ms .chips a{white-space:nowrap}
.mfaq details{border-bottom:1px solid var(--line);padding:12px 0}.mfaq summary{cursor:pointer;font-weight:650}
.mfaq p{color:var(--mut);margin:8px 0 0;max-width:760px}
.kvl{display:grid;gap:4px;font-size:13.5px}.kvr{display:grid;grid-template-columns:minmax(0,1fr) auto 62px;gap:8px;
align-items:baseline}.kvr .ms-lb{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.kvr small{color:var(--mut);font-weight:400}.kvr>small{text-align:right}.kvr>small.up,.kvr>small.dn{font-weight:600}
.lsb{font-size:12.5px;--lw:62px}.lsh,.lsr{display:grid;grid-template-columns:var(--lw) minmax(0,1fr) minmax(0,1fr);
column-gap:4px;align-items:center}.lsh{color:var(--mut);font-size:11.5px;margin:0 0 3px}.lsh .s{text-align:right}
.lsr{min-height:22px}.lsr .ms-lb{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lsk{position:relative;display:flex;align-items:center;height:16px;min-width:0}.lsk i{display:block;height:10px;
border-radius:3px;min-width:1px}.lsk.s{flex-direction:row-reverse;border-right:1px solid var(--line)}
.lsk.s i{background:var(--ms-short)}.lsk.l i{background:var(--ms-long)}
.lsk em{font-style:normal;font-size:11px;color:var(--mut);padding:0 4px;white-space:nowrap}
.mtb{font-size:12.5px}.mtr{display:grid;grid-template-columns:5.5em 3.6em 6.2em minmax(0,1fr) auto;gap:2px 8px;
padding:5px 0;border-bottom:1px solid var(--line);align-items:baseline}.mtr span{white-space:nowrap;overflow:hidden;
text-overflow:ellipsis}.mtr .c0{font-weight:650}.mtr .c4{color:var(--mut);font-family:ui-monospace,monospace;font-size:11.5px}
.mth{color:var(--mut);font-weight:600;font-size:11.5px;padding-top:0}.mth span{font-weight:600}
@media(max-width:520px){.mth{display:none}.mtr{grid-template-columns:auto auto minmax(0,1fr)}.mtr .c3{grid-column:1/3;
color:var(--mut)}.mtr .c3:before{content:attr(data-h)}.mtr .c4{text-align:right}}
.ldd{font-size:12.5px}.ldr{display:grid;grid-template-columns:7.2em minmax(0,1fr) auto;gap:6px;align-items:center;
min-height:21px}.ldr small{color:var(--mut);font-size:10.5px}.ldr .ms-tk{display:block;height:10px;border-radius:3px;
background:var(--ms-soft)}.ldr .ms-tk i{display:block;height:100%;border-radius:3px}.ldr.ask .ms-tk i{background:#d1453b;
opacity:.75}.ldr.bid .ms-tk i{background:var(--good,#16a34a);opacity:.75}.ldr .ms-vl{text-align:right;white-space:nowrap}
.ldr .ms-vl small{display:block;line-height:1}.ldr.mid{border-top:1px dashed var(--mut);border-bottom:1px dashed var(--mut);
font-weight:650;margin:2px 0}.ldm{color:var(--mut);font-weight:500}
.ldl,.xlg,.klg{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:11.5px;color:var(--mut);margin-top:5px}
.ldl i,.xlg i,.klg i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px;vertical-align:-1px}
.ldl .ask i{background:#d1453b}.ldl .bid i{background:var(--good,#16a34a)}
.xlg i.a{background:var(--ms-ink)}.xlg i.b{background:#8a8f9c}
.lc.dl .yr{grid-column:3;grid-row:1}.lc.dl .yr span{left:0;right:auto}.lc.dl .xa{grid-column:2}
.ms .ln2{fill:none;stroke:#8a8f9c;stroke-width:1.6;stroke-linejoin:round}
.kor .kcl{margin:2px 0 10px;padding-left:20px;font-size:15.5px;line-height:1.55;font-weight:550}.kor .kcl li{margin:4px 0}
.kg{display:grid;grid-template-columns:minmax(5.6em,11em) repeat(var(--nc),minmax(0,40px));gap:3px;font-size:11.5px;
align-items:center}.kg .kr{font-weight:600;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.kg .kh{height:92px;display:flex;align-items:flex-end;justify-content:center}.kg .kh span{writing-mode:vertical-rl;
transform:rotate(180deg);white-space:nowrap;color:var(--mut);font-weight:600}
.kg .kc{height:28px;display:flex;align-items:center;justify-content:center;border-radius:5px;font-size:10px;letter-spacing:-.02em;overflow:hidden}
.kg .gr{background:var(--ms-soft);color:var(--mut)}.kg .na{color:var(--line)}.kg .kok{color:var(--fg);font-weight:650}
.klg i.p{background:var(--ms-long)}.klg i.n{background:var(--ms-short)}.klg i.kgy{background:var(--ms-soft);
border:1px solid var(--line)}.kch{display:grid;gap:4px}@media(min-width:860px){.kch{grid-template-columns:1fr 1fr;gap:18px}}
.kln{font-size:13.5px;margin:10px 0 4px}.kln .chips{display:inline-flex;flex-wrap:wrap;gap:6px;margin-left:4px}
@media(max-width:420px){.msv b{font-size:26px}.db .ax{display:none}.db .ax,.ms-dr{grid-template-columns:var(--lw) minmax(0,1fr) 70px}
.ms-dr .ms-vl{font-size:12px}}
"""


# ---------- formats ---------------------------------------------------------------------------------------------------

def fmt(v, kind, lang):
    from makrosit.tumac import num, pct, usd
    if v is None:
        return "–"
    if kind == "f8":
        return pct(v, lang, 4)
    if kind == "pct3":
        return pct(v, lang, 3)
    if kind == "usd":
        return usd(v, lang)
    if kind.startswith("pctpt"):
        s = num(v, lang, int(kind[-1]))
        return f"{s} %" if lang == "hr" else f"{s}%"
    if kind.startswith("num"):
        return num(v, lang, int(kind[-1]))
    if kind == "px":
        from makrosit.tumac import price
        return price(v, lang)
    if kind == "pct1":
        return pct(v, lang, 1)
    if kind == "sent":   # the influencers' net mood, -1..+1, as "+40%"
        return pct(v, lang, 0)
    return num(v, lang, 2)


def _short(v, kind, lang):
    """Axis labels: as fmt, the money without decimals beyond one."""
    return fmt(v, kind, lang)


def _date(ts, lang):
    from makrosit.tumac import day_txt
    return day_txt(ts, lang)


# ---------- charts (inline SVG / CSS, no JavaScript) --------------------------------------------------------------------

W, PAD = 300.0, 8.0   # SVG width units; vertical padding in percent of the height


def _frame(pts, c, lang, body_fn, include_zero=False):
    """The shared frame: y labels (max / min / zero or reference) on the left, the SVG, the first and last date."""
    vals = [v for _t, v in pts]
    lo, hi = min(vals), max(vals)
    if include_zero or c.get("zero"):
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    if c.get("ref") is not None:
        lo, hi = min(lo, c["ref"]), max(hi, c["ref"])
    if hi == lo:
        pad = abs(hi) * 0.05 or 1.0
        lo, hi = lo - pad, hi + pad

    def y(v):   # percent from the top
        return PAD + (100 - 2 * PAD) * (hi - v) / (hi - lo)
    labels = [(y(hi), _short(hi, c["fmt"], lang)), (y(lo), _short(lo, c["fmt"], lang))]
    guides = [f"<line class=gl x1=0 x2={W:.0f} y1={y(hi):.1f} y2={y(hi):.1f} vector-effect=non-scaling-stroke />",
              f"<line class=gl x1=0 x2={W:.0f} y1={y(lo):.1f} y2={y(lo):.1f} vector-effect=non-scaling-stroke />"]
    marks = [(0.0, None)] if (include_zero or c.get("zero")) and lo < 0 < hi else []
    if c.get("ref") is not None:
        marks.append((c["ref"], c.get("ref_label")))
    for mark, lab in marks:
        yy = y(mark)
        guides.append(f"<line class=gz x1=0 x2={W:.0f} y1={yy:.1f} y2={yy:.1f} vector-effect=non-scaling-stroke />")
        if min(abs(yy - labels[0][0]), abs(yy - labels[1][0])) > 14:
            labels.append((yy, lab or _short(mark, c["fmt"], lang)))
    ya = "".join(f"<span style='top:{t:.1f}%'>{esc(s)}</span>" for t, s in labels)
    yw = max(len(s) for _t, s in labels) * 0.58 + 0.3   # the label column fits its longest label (11 px font)
    t0, t1 = pts[0][0], pts[-1][0]
    xa = f"<span>{esc(_date(t0, lang))}</span><span>{esc(_date(t1, lang))}</span>"
    svg = (f"<svg viewBox='0 0 {W:.0f} 100' preserveAspectRatio=none aria-hidden=true>{''.join(guides)}"
           f"{body_fn(y, t0, t1)}</svg>")
    return f"<div class=lc><div class=ya style='width:{yw:.1f}em'>{ya}</div>{svg}<div class=xa>{xa}</div></div>"


def line_svg(c, lang):
    pts = c["pts"]

    def body(y, t0, t1):
        span = (t1 - t0) or 1

        def x(t):
            return W * (t - t0) / span
        xy = [(x(t), y(v)) for t, v in pts]
        line = " ".join(f"{a:.1f},{b:.1f}" for a, b in xy)
        base = y(0.0) if c.get("zero") else 100 - PAD
        area = f"{xy[0][0]:.1f},{base:.1f} {line} {xy[-1][0]:.1f},{base:.1f}"
        lx, ly = xy[-1]
        return (f"<polygon class=ar points='{area}'/><polyline class=ln points='{line}' "
                f"vector-effect=non-scaling-stroke /><path class=dot d='M{lx:.1f} {ly:.1f}h0' "
                f"vector-effect=non-scaling-stroke />")
    return _frame(pts, c, lang, body)


def cols_svg(c, lang):
    pts = c["pts"]
    neg = any(v < 0 for _t, v in pts)

    def body(y, t0, t1):
        n = len(pts)
        bw = W / n
        out = []
        z = y(0.0)
        for i, (_t, v) in enumerate(pts):
            top, bot = sorted((y(v), z))
            cls = "cu" if not neg else "cp" if v >= 0 else "cn"
            out.append(f"<rect class={cls} x='{i * bw + bw * 0.15:.2f}' y='{top:.2f}' width='{bw * 0.7:.2f}' "
                       f"height='{max(bot - top, 0.4):.2f}'/>")
        return "".join(out)
    return _frame(pts, {**c, "zero": True}, lang, body, include_zero=True)


def _lw(rows):
    """Width of the label column: the longest label (about 0.62 em a character at the bars' font size)."""
    n = max((len(r["l"]) + (1 if r.get("mark") else 0) for r in rows), default=4)
    return f"{min(max(n, 4), 16) * 0.7 + 0.5:.1f}em"


def dbars_html(c, lang):
    t = T[lang]
    rows = c["rows"]
    m = max(abs(r["v"]) for r in rows) or 1.0

    def row(r):
        w = 50 * abs(r["v"]) / m
        cls = "p" if r["v"] >= 0 else "n"
        mk = "<span class=mk title='{0}' aria-label='{0}'>▲</span>".format(esc(c.get("mark") or "")) \
            if r.get("mark") else ""
        tag = (c.get("tags") or {}).get(r.get("tag"), "")
        return (f"<div class=ms-dr title='{esc(tag)}'><span class=ms-lb>{esc(r['l'])}{mk}</span><span class=ms-tk>"
                f"<i class={cls} style='width:{w:.1f}%'></i></span><span class=ms-vl>"
                f"{esc(fmt(r['v'], c['fmt'], lang))}</span></div>")
    pos = [r for r in rows if r["v"] >= 0]
    neg = [r for r in rows if r["v"] < 0]
    tags = c.get("tags") or {}
    parts = [f"<div class=ax><span></span><span><span>{esc(t['axis_l'])}</span><span>{esc(t['axis_r'])}</span></span>"
             f"<span></span></div>"]
    if pos:
        parts.append(f"<h4 class=l>{esc(tags.get('long', t['longs']).capitalize())} · {len(pos)}</h4>"
                     + "".join(row(r) for r in pos))
    if neg:
        parts.append(f"<h4 class=s>{esc(tags.get('short', t['shorts']).capitalize())} · {len(neg)}</h4>"
                     + "".join(row(r) for r in sorted(neg, key=lambda r: r["v"])))
    if c.get("mark"):
        parts.append(f"<p class=lg>▲ {esc(c['mark'])}</p>")
    return f"<div class=db style='--lw:{_lw(rows)}'>{''.join(parts)}</div>"


def hbars_html(c, lang):
    m = max(r["v"] for r in c["rows"]) or 1.0
    out = []
    for r in c["rows"]:
        note = ""
        if r.get("note"):
            note = f"<small class={'up' if r.get('dir') == 'pos' else 'dn' if r.get('dir') == 'neg' else ''}>" \
                   f"{esc(r['note'])}</small>"
        out.append(f"<div class=ms-hr><span class=ms-lb>{esc(r['l'])}</span><span class=ms-tk><i style='width:"
                   f"{100 * r['v'] / m:.1f}%'></i></span><span class=ms-vl>{esc(fmt(r['v'], c['fmt'], lang))}{note}"
                   f"</span></div>")
    return f"<div class=hb style='--lw:{_lw(c['rows'])}'>{''.join(out)}</div>"


def stack_html(c, lang):
    from makrosit.tumac import pct
    parts = [(lab, v or 0.0, cls) for lab, v, cls in c["parts"]]
    tot = sum(v for _l, v, _c in parts) or 1.0
    bar = "".join(f"<i class={cls} style='width:{100 * v / tot:.1f}%'></i>" for _l, v, cls in parts)
    lg = "".join(f"<span><i class={cls}></i>{esc(lab)} "
                 + (f"{esc(fmt(v, c['fmt'], lang))} ({esc(pct(v / tot, lang, 0, False))})" if c["fmt"] != "share"
                    else esc(pct(v / tot, lang, 0, False)))
                 + "</span>" for lab, v, cls in parts)
    return f"<div class=sb><div class=bar>{bar}</div><div class=lgd>{lg}</div></div>"


def scale_html(c, lang):
    pos = 100 * (c["v"] - c["lo"]) / ((c["hi"] - c["lo"]) or 1)
    lg = "".join(f"<span>{esc(x)}</span>" for x in c["labels"])
    return (f"<div class=sc><div class=bar><b style='left:{max(0.0, min(100.0, pos)):.1f}%'></b></div>"
            f"<div class=lgd><span>{c['lo']}</span>{lg}<span>{c['hi']}</span></div></div>")


def kv_html(c, lang):
    """Plain rows: label (with a small sub-label), value, a coloured note (max pain per expiry)."""
    out = []
    for r in c["rows"]:
        cls = "up" if r.get("dir") == "pos" else "dn" if r.get("dir") == "neg" else ""
        sub = f" <small>{esc(r['sub'])}</small>" if r.get("sub") else ""
        out.append(f"<div class=kvr><span class=ms-lb>{esc(r['l'])}{sub}</span><b>{esc(r['v'])}</b>"
                   f"<small class={cls or 'mu'}>{esc(r.get('note') or '')}</small></div>")
    return f"<div class=kvl>{''.join(out)}</div>"


def lsrows_html(c, lang):
    """Per row a long / short pair of bars on one scale (whales per coin, liquidations per exchange)."""
    t = T[lang]
    m = max((max(r["long"], r["short"]) for r in c["rows"]), default=0) or 1.0
    out = [f"<div class=lsh><span></span><span class=s>{esc(t['ls_short'])}</span><span class=l>"
           f"{esc(t['ls_long'])}</span></div>"]
    for r in c["rows"]:
        out.append(f"<div class=lsr><span class=ms-lb>{esc(r['l'])}</span>"
                   f"<span class='lsk s'><i style='width:{100 * r['short'] / m:.1f}%'></i>"
                   f"<em>{esc(fmt(r['short'], 'usd', lang)) if r['short'] else ''}</em></span>"
                   f"<span class='lsk l'><i style='width:{100 * r['long'] / m:.1f}%'></i>"
                   f"<em>{esc(fmt(r['long'], 'usd', lang)) if r['long'] else ''}</em></span></div>")
    return f"<div class=lsb style='--lw:{_lw(c['rows'])}'>{''.join(out)}</div>"


def tbl_html(c, lang):
    """A small table drawn with a grid of divs (the site turns real tables into folding rows on phones): a header
    on wide screens, every row on two lines on a phone."""
    head = "".join(f"<span>{esc(h)}</span>" for h in c["head"])
    rows = "".join("<div class=mtr>" + "".join(f"<span class=c{i} data-h='{esc(c['head'][i])}: '>{esc(x)}</span>"
                                               for i, x in enumerate(r))
                   + "</div>" for r in c["rows"])
    return f"<div class=mtb><div class='mtr mth'>{head}</div>{rows}</div>"


def ladder_html(c, lang):
    """The depth ladder: sell walls above the price, buy walls below, bar width by USD."""
    m = max((r["usd"] for r in c["rows"] if not r.get("mid")), default=0) or 1.0
    out = []
    for r in c["rows"]:
        if r.get("mid"):
            out.append(f"<div class='ldr mid'><span>{esc(fmt(r['px'], 'px', lang))}</span><span class=ldm>"
                       f"{esc(c['mid'])}</span><span></span></div>")
            continue
        out.append(f"<div class='ldr {r['side']}'><span>{esc(fmt(r['px'], 'px', lang))} <small>"
                   f"{esc(fmt(r['dist'], 'pct1', lang))}</small></span><span class=ms-tk><i style='width:"
                   f"{100 * r['usd'] / m:.1f}%'></i></span><span class=ms-vl>{esc(fmt(r['usd'], 'usd', lang))}"
                   f"<small>{esc(r.get('ex') or '')}</small></span></div>")
    lg = (f"<div class=ldl><span class=ask><i></i>{esc(c['ask'])}</span><span class=bid><i></i>{esc(c['bid'])}"
          f"</span></div>")
    return f"<div class=ldd>{''.join(out)}{lg}</div>"


XC = ("#d9a514", "#5b6472", "#2f9e8f")   # exchanges: not the long / short colours


def xcols_svg(c, lang):
    """Daily columns stacked by exchange, with a legend."""
    days, keys = c["days"], c["keys"]
    tot = [sum(v.get(k, 0.0) for k in keys) for _d, v in days]
    hi = max(tot) or 1.0
    n = len(days)
    bw = W / n
    rects = []
    for i, (_d, v) in enumerate(days):
        y0 = 100 - PAD
        for j, k in enumerate(keys):
            h = (100 - 2 * PAD) * (v.get(k, 0.0) / hi)
            if h <= 0:
                continue
            rects.append(f"<rect x='{i * bw + bw * 0.15:.2f}' y='{y0 - h:.2f}' width='{bw * 0.7:.2f}' "
                         f"height='{max(h, 0.3):.2f}' style='fill:{XC[j % len(XC)]}'/>")
            y0 -= h
    ya = (f"<span style='top:{PAD:.1f}%'>{esc(fmt(hi, 'usd', lang))}</span>"
          f"<span style='top:{100 - PAD:.1f}%'>{esc(fmt(0.0, 'usd', lang))}</span>")
    yw = max(len(fmt(hi, 'usd', lang)), 3) * 0.58 + 0.3
    xa = f"<span>{esc(_date(days[0][0], lang))}</span><span>{esc(_date(days[-1][0], lang))}</span>"
    lg = "".join(f"<span><i style='background:{XC[j % len(XC)]}'></i>{esc(nm)}</span>"
                 for j, nm in enumerate(c["names"]))
    return (f"<div class=lc><div class=ya style='width:{yw:.1f}em'>{ya}</div><svg viewBox='0 0 {W:.0f} 100' "
            f"preserveAspectRatio=none aria-hidden=true><line class=gl x1=0 x2={W:.0f} y1={PAD} y2={PAD} "
            f"vector-effect=non-scaling-stroke />{''.join(rects)}</svg><div class=xa>{xa}</div></div>"
            f"<div class=xlg>{lg}</div>")


def dual_svg(c, lang):
    """Two lines on their own scales over the same days: A on the left axis (accent), B on the right (grey)."""
    a, b = c["a"], c["b"]
    t0 = min(a[0][0], b[0][0])
    t1 = max(a[-1][0], b[-1][0])
    span = (t1 - t0) or 1

    def scale(pts, lo=None, hi=None):
        vals = [v for _t, v in pts]
        lo = min(vals) if lo is None else min(lo, min(vals))
        hi = max(vals) if hi is None else max(hi, max(vals))
        if hi == lo:
            hi, lo = hi + 1, lo - 1
        return lo, hi, (lambda v: PAD + (100 - 2 * PAD) * (hi - v) / (hi - lo))

    def poly(pts, y):
        return " ".join(f"{W * (t - t0) / span:.1f},{y(v):.1f}" for t, v in pts)
    la, ha, ya_ = scale(a, c.get("lo_a"), c.get("hi_a"))
    lb, hb, yb_ = scale(b)
    if c.get("shared"):   # one axis for both (two series turned into an index of their first day)
        la, ha, ya_ = scale(a + b)
        lb, hb, yb_ = la, ha, ya_
    fa = (lambda v: fmt(v, "sent", lang)) if c["fa"] == "sent" else (lambda v: fmt(v, c["fa"], lang))
    fb = (lambda v: fmt(v, c["fb"], lang))
    zero = (f"<line class=gz x1=0 x2={W:.0f} y1={ya_(0):.1f} y2={ya_(0):.1f} vector-effect=non-scaling-stroke />"
            if la < 0 < ha else "")
    svg = (f"<svg viewBox='0 0 {W:.0f} 100' preserveAspectRatio=none aria-hidden=true>"
           f"<line class=gl x1=0 x2={W:.0f} y1={PAD} y2={PAD} vector-effect=non-scaling-stroke />"
           f"<line class=gl x1=0 x2={W:.0f} y1={100 - PAD} y2={100 - PAD} vector-effect=non-scaling-stroke />{zero}"
           f"<polyline class=ln2 points='{poly(b, yb_)}' vector-effect=non-scaling-stroke />"
           f"<polyline class=ln points='{poly(a, ya_)}' vector-effect=non-scaling-stroke /></svg>")
    left = (f"<span style='top:{PAD:.1f}%'>{esc(fa(ha))}</span><span style='top:{100 - PAD:.1f}%'>{esc(fa(la))}"
            f"</span>")
    right = (f"<span style='top:{PAD:.1f}%'>{esc(fb(hb))}</span><span style='top:{100 - PAD:.1f}%'>{esc(fb(lb))}"
             f"</span>")
    wl = max(len(fa(ha)), len(fa(la))) * 0.58 + 0.3
    wr = 0.0 if c.get("shared") else max(len(fb(hb)), len(fb(lb))) * 0.58 + 0.3
    if c.get("shared"):
        right = ""
    xa = f"<span>{esc(_date(t0, lang))}</span><span>{esc(_date(t1, lang))}</span>"
    lg = (f"<div class=xlg><span><i class=a></i>{esc(c['la'])}</span><span><i class=b></i>{esc(c['lb'])}</span>"
          f"</div>")
    return (f"<div class='lc dl' style='grid-template-columns:{wl:.1f}em minmax(0,1fr) {wr:.1f}em'><div class=ya>"
            f"{left}</div>{svg}<div class='ya yr'>{right}</div><div class=xa>{xa}</div></div>{lg}")


CHART = {"line": line_svg, "cols": cols_svg, "dbars": dbars_html, "hbars": hbars_html, "stack": stack_html,
         "scale": scale_html, "kv": kv_html, "lsrows": lsrows_html, "tbl": tbl_html, "ladder": ladder_html,
         "xcols": xcols_svg, "dual": dual_svg}


def chart_html(c, lang):
    fn = CHART.get(c.get("t"))
    if not fn:
        return ""
    try:
        body = fn(c, lang)
    except Exception as e:  # noqa: BLE001 - one bad chart never takes the card down
        print(f"makro situacija: graf {c.get('t')}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""
    cap = f"<figcaption>{esc(c['cap'])}</figcaption>" if c.get("cap") else ""
    return f"<figure class=ch role=img aria-label='{esc(c.get('cap') or '')}'>{cap}{body}</figure>"


# ---------- page --------------------------------------------------------------------------------------------------------

def card_html(c, lang):
    t = T[lang]
    wide = " wide" if c["key"] in WIDE else ""
    sub = f"<span>{esc(c['sub'])}</span>" if c.get("sub") else ""
    charts = "".join(chart_html(x, lang) for x in c.get("charts") or [])
    note = f"<p class=mnote>{esc(c['note'])}</p>" if c.get("note") else ""
    return (f"<article class='msc{wide}' id={c['key']}><h3>{esc(c['title'])}</h3>"
            f"<div class=msv><b>{esc(c['value'])}</b>{sub}</div><p class=ml>{esc(c['line'])}</p>{charts}{note}"
            f"<details class=mx><summary><span>{t['explain']}</span><i class=chev aria-hidden=true></i></summary>"
            f"<dl><dt>{t['what']}</dt><dd>{esc(c['what'])}</dd><dt>{t['now']}</dt><dd>{esc(c['now'])}</dd>"
            f"<dt>{t['means']}</dt><dd>{esc(c['means'])}</dd></dl></details></article>")


def _late(M, cs, lang):
    """Names of the sources whose data is late or missing and whose card is therefore not drawn."""
    st = M.get("status") or {}
    names = SRC_NAME[lang]
    late = []
    cg_ok = not (st.get("cg_deriv") or {}).get("stale", True)
    for src, s in st.items():
        if src == "cg_deriv" or not s.get("stale"):
            continue
        if src in ("binance", "bybit") and (cg_ok or "funding" in cs):
            continue   # the fallback keeps their numbers on the page
        if src == "okx_fhist" and "funding" in cs:
            continue
        late.append(names.get(src, src))
    if M.get("fng_stale") or not M.get("fng"):
        late.append(names["fng"])
    return late


def edu_html(lang):
    out = []
    for title, blocks in EDU[lang]:
        body = []
        for b in blocks:
            if isinstance(b, str):
                body.append(f"<p>{esc(b)}</p>")
            elif b[0] == "table":
                head = "".join(f"<th>{esc(h)}</th>" for h in b[1])
                rows = "".join("<tr>" + "".join(f"<td class=c>{esc(x)}</td>" if i < 2 else f"<td>{esc(x)}</td>"
                                                for i, x in enumerate(r)) + "</tr>" for r in b[2])
                body.append(f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>")
            elif b[0] == "list":
                body.append("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in b[1]) + "</ul>")
        out.append(f"<details class=edu><summary><span>{esc(title)}</span><i class=chev aria-hidden=true></i>"
                   f"</summary><div class=eb>{''.join(body)}</div></details>")
    return f"<div class=ms-edu>{''.join(out)}</div>"


def _cell(c, lang, k):
    """One square of the grid: the value coloured only when reliable, else grey."""
    if not c or c.get("rho") is None:
        return f"<span class='kc na' title='{esc(k['nodata'])}'>–</span>"
    v = c["rho"]
    txt = fmt(v, "num2", lang)
    if not c.get("robust"):
        return f"<span class='kc gr' title='{esc(k['unrel'])} · n={c['n']}'>{esc(txt)}</span>"
    a = min(1.0, 0.25 + abs(v))
    col = "var(--ms-long)" if v > 0 else "var(--ms-short)"
    return (f"<span class='kc kok' style='background:color-mix(in srgb,{col} {a * 100:.0f}%,transparent)' "
            f"title='n={c['n']}'>{esc(txt)}</span>")


def korel_html(lang, M):
    """The "What moves together" section (makrosit/dodaci.korel_view), '' without a stored result."""
    from makrosit import dodaci
    try:
        v = dodaci.korel_view(M, lang)
    except Exception as e:  # noqa: BLE001 - the section never takes the page down
        print(f"makro situacija: korelacije: {type(e).__name__}: {e}"[:200], flush=True)
        return ""
    if not v:
        return ""
    k = v["t"]
    head = "".join(f"<span class=kh><span>{esc(n)}</span></span>" for _c, n in v["cols"])
    body = "".join(f"<span class=kr>{esc(n)}</span>" + "".join(_cell(v["cells"].get(f"{r}|{c}"), lang, k)
                                                              for c, _n in v["cols"]) for r, n in v["rows"])
    grid = "" if not v["rows"] else (
            f"<div class=kg style='--nc:{len(v['cols'])}'><span></span>{head}{body}</div><div class=klg><span><i class=p></i>{esc(k['legend_pos'])}</span><span><i class=n></i>"
            f"{esc(k['legend_neg'])}</span><span><i class=kgy></i>{esc(k['legend_grey'])}</span></div>")
    concl = "".join(f"<li>{esc(x)}</li>" for x in v["concl"])
    notes = "".join(f"<p class=mnote>{esc(x)}</p>" for x in v["notes"])
    charts = "".join(chart_html(c, lang) for c in v["charts"])
    links = "".join(f"<a href={h}>{esc(n)}</a>" for h, n in v["links"])
    fig = f"<figure class=ch>{grid}</figure>" if grid else ""
    exp = (f"<details class=mx><summary><span>{esc(k['explain'])}</span><i class=chev aria-hidden=true></i></summary>"
           f"<dl><dt>{esc(k['what'])}</dt><dd>{esc(k['what_txt'])}</dd><dt>{esc(k['warn'])}</dt>"
           f"<dd>{esc(k['warn_txt'])}</dd></dl></details>")
    return (f"<h2 class=s id=g-kor>{esc(k['h2'])}</h2><p class=gp>{esc(k['intro'])}</p>"
            f"<section class='msc kor'>" + (f"<ul class=kcl>{concl}</ul>" if concl else "") + notes
            + f"{fig}<div class=kch>{charts}</div>{exp}"
            f"<p class=kln><b>{esc(k['links'])}:</b> <span class=chips>{links}</span></p></section>")


def body_html(lang, M, cs, sm):
    from makrosit.tumac import GROUPS as CG
    t = T[lang]
    hub = "/solana-market" if lang == "en" else "/hr/solana-trziste"
    home = "/" if lang == "en" else "/hr"
    upd = time.strftime("%Y-%m-%d %H:%M", time.gmtime(M["updated"])) if M.get("updated") else None
    parts = [f"<section class=ph1><div class=crumb><a href={home}>MemeSonar</a> / <a href={hub}>{t['crumb']}</a> / "
             f"{esc(t['h1'])}</div><h1>{esc(t['h1'])}</h1><p class=lead>{esc(t['lead'])}</p>"
             f"<p class=asof>{(t['upd'].format(t=upd) + ' · ') if upd else ''}{t['nfa']}</p></section>"]
    keys = dict(CG)
    makro = [k for k in cs if k != "fng"]
    if M.get("no_db") or not makro:
        parts.append(f"<p class=ms-late>{esc(t['nodata'])}</p>")
    if sm:
        reasons = "".join(f"<li>{esc(r[:1].upper() + r[1:])}</li>" for r in sm["reasons"][:3])
        parts.append(f"<section class=ms-sum style='--sc:{STATE_COLOR[sm['state']]}'>"
                     f"<small class=ms-st>{t['state']}</small><span class=ms-badge><i></i>{esc(sm['label'])}</span>"
                     f"<h2>{t['today']}</h2><p>{esc(sm.get('short') or sm['paragraph'])}</p>"
                     + (f"<b class=why>{t['why']}</b><ul>{reasons}</ul>" if reasons else "") + "</section>")
    late = _late(M, cs, lang)
    if late and makro:
        parts.append(f"<p class=ms-late>{esc(t['late'].format(s=', '.join(late)))}</p>")
    kor = korel_html(lang, M)
    toc = [(f"g-{g}", t[head]) for g, head, _i in GROUPS if any(k in cs for k in keys[g])]
    if kor:
        from makrosit.dodaci import KOR
        toc.append(("g-kor", KOR[lang]["h2"]))
    toc.append(("g-edu", t["g_edu"]))
    parts.append(f"<nav class=ms-toc aria-label='{esc(t['onpage'])}'>"
                 + "".join(f"<a href=#{a}>{esc(n.split(':')[0])}</a>" for a, n in toc) + "</nav>")
    for g, head, intro in GROUPS:
        here = [cs[k] for k in keys[g] if k in cs]
        if not here:
            continue
        parts.append(f"<h2 class=s id=g-{g}>{esc(t[head])}</h2>" + (f"<p class=gp>{esc(t[intro])}</p>" if intro else "")
                     + "<div class=ms-g>" + "".join(card_html(c, lang) for c in here) + "</div>")
    if kor:
        parts.append(kor)
    parts.append(f"<h2 class=s id=g-edu>{esc(t['g_edu'])}</h2><p class=gp>{esc(t['edu_p'])}</p>{edu_html(lang)}")
    parts.append(f"<p class=gp style='font-size:13.5px'>{esc(t['src'])}</p>")
    qa = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in FAQ[lang])
    parts.append(f"<h2 class=s>{t['faq']}</h2><div class=mfaq>{qa}</div>")
    chips = "".join(f"<a href={h}>{esc(n)}</a>" for h, n in LINKS[lang])
    parts.append(f"<h2 class=s>{t['more']}</h2><div class=chips>{chips}</div>")
    parts.append(f"<p class=gp style='margin-top:18px'>{t['nfa']}</p>")
    return f"<div class=ms>{''.join(parts)}</div><style>{CSS}</style>"


def page(lang, data=None):
    """The whole page. data: makrosit.tumac.load()'s dict (tests pass their own)."""
    from makrosit import tumac
    from ui import public as P
    lang = "hr" if lang == "hr" else "en"
    t = T[lang]
    d = data if data is not None else tumac.load()
    M = d.get("M") or {}
    cs, sm = d.get(lang) or ({}, None)
    body = body_html(lang, M, cs, sm)
    return P._shell(lang, t["title"], t["desc"], PAGE["en"], PAGE["hr"], body,
                    jsonld=_jsonld(lang, t["title"], t["desc"], M.get("updated")), noindex=not index_on())
