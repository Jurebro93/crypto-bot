"""Stranice tokena: javna stranica (EN glavna + HR), dijelovi za top 100 (ui/public.coin_page), privatni blok na
/token/<adresa> u aplikaciji i povratne informacije (tokenstranice/, 15.11.2026.).

Javno (ui/public.route ih sprema CACHE_S, pa tražilice ne koštaju ništa; pregled stranice ne ide na mrežu):
    page(slug, lang)        cijela stranica tokena midcap svemira koji nema stranicu top 100 (isti /coin/<slug>)
    coin_calls(mint, lang)  "tko ga je zvao" za top 100 (čisti pozivi s X-a i Telegrama), "" bez snimke
    coin_extra(r, lang)     statistika, tumačenje, mišljenje AI-ja, holderi, insajderi, povratne za top 100
    urls()                  karta weba: samo stranice s dovoljno podataka (ne top 100, oni su već tamo)
Što je javno: brojke iz snimke (tokenstranice.db, jednom na sat) u kojoj su pozivi, listing signali i signali
pametnog novca stariji od 24 h; holderi samo kao zbrojevi po klasi, burze po imenu, nikad adresa novčanika. Što nije:
svježi pozivi, živi signali, naše zone ulaza i tradeovi (samo poruka "za članove"), ključevi, imena env varijabli,
interni servisi, troškovi, tekst grešaka (pravila ui/apjavno).
Privatno (aplikacija, svježe, bez odgode):
    private_html(mint, qs)  blok na /token/<adresa>: poveznica na javnu stranicu i isti dijelovi bez odgode, naša zona
                            ulaza, naši tradeovi, svježi signali; povratne se učitaju po igraču (fragment)
    fb_fragment(user, mint, err)  komentari + 👍/👎 za jednog igrača (GET /tokenstranica/povratne?m=)
    fb_post(path, form, user)     POST /tokenstranica/poruka | glas | sakrij -> (ok, kod, mint)
"""
import json
import os
import re
import time

from ui.html import esc

AI_LABEL = {"en": "AI opinion, not financial advice", "hr": "Mišljenje AI-ja, nije financijski savjet"}
FB_PATH = "/tokenstranica/povratne"
SITEMAP_FROZEN_D = 30
CSS = """.tpo{border:1px solid var(--line);border-radius:18px;padding:18px 20px;background:#fff;margin:6px 0 10px}
.tpo .tpl{display:inline-block;font-size:12px;font-weight:700;letter-spacing:.02em;text-transform:uppercase;
background:#fff7e6;color:#8a5a00;border:1px solid #f5d08a;border-radius:999px;padding:3px 10px;margin-bottom:8px}
.tpo p{margin:6px 0}.tpo ul{margin:6px 0 0;padding-left:20px;color:var(--mut)}
.tpnote{border:1px solid #f5d08a;background:#fff7e6;border-radius:14px;padding:12px 16px;margin:12px 0}
.tpfb{list-style:none;padding:0;margin:10px 0}.tpfb li{border:1px solid var(--line);border-radius:14px;padding:10px 14px;
margin:8px 0;background:#fff}.tpfb b{font-size:14px}.tpfb span{color:var(--mut);font-size:13px;margin-left:8px}
.tpfb div{margin-top:4px;overflow-wrap:anywhere}.tpv{display:flex;gap:10px;align-items:center;margin:8px 0}
.tpv b{font-size:18px}ul.tpi{padding-left:20px}ul.tpi li{margin:6px 0}"""

L = {
    "en": dict(
        title="{sym} price, chart, holders and who called it | MemeSonar",
        desc="{ns} on Solana: market cap {mc}, typical daily range {rng}, {n} measured influencer calls, holder "
             "classes and listing status. Updated hourly.",
        h1="{name} ({sym})", sub="price, volume, holders and who called it",
        # 9.12. (proposal 6): the lead no longer repeats the market cap, liquidity and volume: each is in its card once
        lead="{name} is a Solana meme coin.{since}", since=" MemeSonar has tracked it since {d}.",
        # 8.12. (audit coin-3): the same sentence for a token we hold no evidence of being a meme coin
        lead_n="{name} is a Solana token.{since}",
        back="← Top Solana meme coins", lb="/solana-meme-coins", prof="/coin/", infl="/influencer/", tg="/telegram/",
        frozen={"rug": "We no longer track this token: it was flagged as a rug on {d}. The numbers below are frozen as "
                       "of that day.",
                "mc_low": "We no longer track this token: its market cap fell under $2M on {d}. The numbers below are "
                          "frozen as of that day.",
                "mc_high": "We no longer track this token on this list: its market cap rose above $200M on {d}. The "
                           "numbers below are frozen as of that day.",
                "out": "We no longer track this token (since {d}). The numbers below are frozen as of that day."},
        thin="Too little data so far: {n} days of price history (we need {m}). The page stays out of search results "
             "until there is enough, and the AI opinion is written once there is.",
        cards=("Price", "Market cap", "24h change", "Liquidity", "24h volume", "Category"),
        card_liq={"all": "Liquidity (all pools)", "pool": "Liquidity (one pool)"},
        card_vol={"all": "24h volume", "pool": "24h volume (that pool)", "one": "24h volume (one pool)"},
        # 8.12. (zapis/): a token whose market cap no source knows is shown with its fully diluted value, named so
        card_fdv="Fully diluted value",
        desc_fdv="{ns} on Solana: fully diluted value {mc}, typical daily range {rng}, {n} measured influencer calls, "
                 "holder classes and listing status. Updated hourly.",
        # a number we could not refresh says from when it is
        pad_w={"price": "price", "mcap": "market cap", "liq": "liquidity", "vol24": "24h volume",
               "holders": "holder count"},
        pad="{what} as of {d} UTC.", pad_and=" and ",
        frozen_top="We stopped tracking this token in detail on {d}. The price, market cap, holders and liquidity "
                   "at the top of this page are current. The statistics and holder tables further down are from {d}.",
        stats_h_frozen="Statistics as of {d}",
        hold_kind={"jup": "Holders (Jupiter's count)", "day": "Holders (our daily count)",
                   "rc": "Holders (RugCheck's count)", "census": "Holders (our on-chain count)"},
        auth_conf="sources disagree ⚠", ex_unknown="not identified",
        stats_h="Statistics", stats=("Typical daily range", "Half of the days between", "30-day range",
                                     "Position in the 30-day range", "Change 7 / 30 / 90 days", "Under the high",
                                     "Days with $50k+ volume (30 / 90 d)", "Average daily volume (30 d)",
                                     "Correlation with Bitcoin (daily / 4 h)", "Beta to Bitcoin (daily)",
                                     "Higher 72 h after a Bitcoin +3 % day", "Visits to the 30-day bottom (back-to-back days count once)",
                                     "Bounces that reached +15 % in 7 days", "Median best / worst 7 days after",
                                     "Age", "Category"),
        days="{n} days", days_min="more than {n} days", of="{k} of {n}",
        cat={"A": "A: old, steady volume, follows Bitcoin",
             "B": "B: steady volume", "C": "C: young or sporadic volume"},
        int_h="What the numbers say", int_note="Plain-language reading of the numbers above, by fixed rules. Not "
                                               "advice.", risks_h="Risks",
        op_h="Opinion", op_none="No AI opinion yet: it is written once a day for tokens with enough data.",
        op_date="Written {d} from that day's numbers.",
        calls_h="Who called it", calls_note="Influencer and Telegram calls older than 24 hours and what the price did "
        "after them. Clean calls only: measured, not posted after the price had already doubled, not found through "
        "searches for winners, no bot accounts.",
        calls_sum="{n} clean calls by {c} accounts: higher 1 hour later {up}, reached +15 % within 24 h {hit}, median "
                  "24 h result {med}, rugged (−90 %+) {rug}.",
        ccols=("Date", "Caller", "Market cap at call", "1 h", "24 h", "24h peak", "Post"), post="post",
        no_calls="No clean influencer call of this token has been measured yet.",
        fresh="{n} newer calls from the last 24 hours are for members.",
        hold_h="Holders", hold_note="Shares of the supply held by the top 20 holders, by class (our classification of "
                                    "the wallets; no wallet addresses are shown).",
        cls={"lp": "Liquidity pools", "burn": "Burned", "exchange": "Exchanges", "team": "Team / dev",
             "insider": "Insiders", "whale": "Whales", "normal": "Other top 20 holders"},
        conc=("Team + insiders (exchanges and pools not counted)", "Top 10 other holders", "Concentration (HHI)",
              "Holders", "Top 10 wallets (RugCheck)", "Liquidity locked", "Mint authority", "Freeze authority"),
        auth_off="revoked ✓", auth_on="active ⚠",
        ex_h="Exchange wallets", lst_h="Listing status by exchange",
        lst_note="From the exchanges' own public market lists and CoinGecko, refreshed daily.",
        lst_note_cg="Exchanges where this token is traded, refreshed daily. It may also be traded on others.",
        lcols=("Exchange", "Status", "Source"),
        st={"da": "listed", "nesigurno": "same symbol, contract not confirmed", "ne": "not listed",
            "nepoznato": "unknown (list not available)"},
        src={"cg": "CoinGecko", "list": "{ex} public market list"}, cg_cex="CoinGecko lists it on {n} exchanges{names}.",
        lsig_h="Listing signals (older than 24 hours)",
        lsig_cols=("Date", "Signal", "Exchange", "Price after 24 h", "after 7 d"),
        lsig_kind={"pre_listing": "supply moved to an exchange that does not list it yet",
                   "deposit_sell": "deposit to an exchange that already lists it (possible selling)",
                   "other": "other", "unknown": "supply moved to an exchange wallet we could not identify"},
        ins_h="Insiders and smart money",
        ins_note="Counts only, from our wallet analysis of this token's jumps and calls older than 24 hours.",
        ins=("Price jumps and calls analysed", "Wallets that traded them", "Bought before the jump or call",
             "Sold into the jump", "Confirmed insider groups involved", "Smart-money buy signals (2+ groups at once)"),
        ins_none="No insider analysis of this token yet.",
        lock_h="What members see on top",
        lock=("{n} influencer calls from the last 24 hours, live", "Live influencer and Telegram calls",
              "Live signals: smart money, listings and the odds of a jump", "Our entry zone for this token",
              "Our demo trades on this token",
              "Fresh listing and insider signals (public here after 24 hours)"),
        cta="Request access", home="/",
        fb_h="Feedback", fb_none="No comments yet.", fb_login="Log in to comment and vote", fb_acc="No account?",
        fb_note="Comments by MemeSonar players. Everyone can read them.",
        addr="Contract address", copy="Copy", similar="Similar tokens",
        faq_h="Questions about {sym}",
        faq=(("What is the {sym} contract address?", "The Solana contract address of {name} is {mint}."),
             ("Who called {sym}?", "{calls}"),
             ("How much does {sym} move in a day?", "{rng}")),
        faq_calls="{n} clean influencer and Telegram calls of {sym} have been measured; the price was higher one hour "
                  "later {up} of the time.", faq_nocalls="No clean influencer call of {sym} has been measured yet.",
        faq_rng="On a typical day {sym} moves {med} between its low and high (last {n} days).",
        faq_norng="Not enough daily history yet to say.",
        upd="Updated {d} UTC · data: DexScreener, GeckoTerminal, RugCheck, Jupiter, exchange lists, MemeSonar",
    ),
    "hr": dict(
        title="{sym} cijena, graf, holderi i tko ga je zvao | MemeSonar",
        desc="{ns} na Solani: tržišna vrijednost {mc}, tipičan dnevni raspon {rng}, {n} izmjerenih poziva "
             "influencera, klase holdera i burze. Osvježava se svaki sat.",
        h1="{name} ({sym})", sub="cijena, volumen, holderi i tko ga je zvao",
        lead="{name} je Solana meme coin.{since}", since=" MemeSonar ga prati od {d}.",
        lead_n="{name} je Solana token.{since}",
        back="← Najveći Solana meme coini", lb="/hr/solana-meme-coini", prof="/hr/coin/", infl="/hr/influencer/",
        tg="/hr/telegram/",
        frozen={"rug": "Ovaj token više ne pratimo: {d} je označen kao rug. Brojke ispod su zamrznute na taj dan.",
                "mc_low": "Ovaj token više ne pratimo: tržišna vrijednost pala je ispod 2M $ {d}. Brojke ispod su "
                          "zamrznute na taj dan.",
                "mc_high": "Ovaj token više ne pratimo na ovoj listi: tržišna vrijednost narasla je iznad 200M $ {d}. "
                           "Brojke ispod su zamrznute na taj dan.",
                "out": "Ovaj token više ne pratimo (od {d}). Brojke ispod su zamrznute na taj dan."},
        thin="Premalo podataka: dosad {n} dana povijesti cijene (treba nam {m}). Stranica ostaje izvan rezultata "
             "pretrage dok ne skupi dovoljno, a mišljenje AI-ja piše se tek tada.",
        cards=("Cijena", "Tržišna vrijednost", "Promjena 24 h", "Likvidnost", "Volumen 24 h", "Kategorija"),
        card_liq={"all": "Likvidnost (svi poolovi)", "pool": "Likvidnost (jedan pool)"},
        card_vol={"all": "Volumen 24 h", "pool": "Volumen 24 h (taj pool)", "one": "Volumen 24 h (jedan pool)"},
        card_fdv="Potpuno razrijeđena vrijednost",
        desc_fdv="{ns} na Solani: potpuno razrijeđena vrijednost {mc}, tipičan dnevni raspon {rng}, {n} izmjerenih "
                 "poziva influencera, klase holdera i burze. Osvježava se svaki sat.",
        pad_w={"price": "cijena", "mcap": "tržišna vrijednost", "liq": "likvidnost", "vol24": "volumen 24 h",
               "holders": "broj holdera"},
        pad="{what}: stanje {d} UTC.", pad_and=" i ",
        frozen_top="Ovaj token smo prestali detaljno pratiti {d}. Cijena, tržišna vrijednost, holderi i likvidnost na "
                   "vrhu stranice su današnji. Statistika i tablice holdera niže na stranici su od {d}.",
        stats_h_frozen="Statistika na dan {d}",
        hold_kind={"jup": "Holderi (broji Jupiter)", "day": "Holderi (naše dnevno brojanje)",
                   "rc": "Holderi (broji RugCheck)", "census": "Holderi (naše brojanje na lancu)"},
        auth_conf="izvori se ne slažu ⚠", ex_unknown="nije prepoznata",
        stats_h="Statistika", stats=("Tipičan dnevni raspon", "Pola dana između", "Raspon 30 dana",
                                     "Položaj u rasponu 30 dana", "Promjena 7 / 30 / 90 dana", "Ispod vrha",
                                     "Dani s volumenom 50k $+ (30 / 90 d)", "Prosječan dnevni volumen (30 d)",
                                     "Korelacija s Bitcoinom (dnevno / 4 h)", "Beta prema Bitcoinu (dnevno)",
                                     "Viši 72 h nakon dana Bitcoina +3 %", "Dolasci na dno 30 dana (uzastopni dani broje se jednom)",
                                     "Odbijanja koja su dosegla +15 % u 7 dana", "Medijan najboljeg / najgoreg u 7 dana",
                                     "Dob", "Kategorija"),
        days="{n} dana", days_min="više od {n} dana", of="{k} od {n}",
        cat={"A": "A: star, stalan volumen, prati Bitcoin", "B": "B: stalan volumen",
             "C": "C: mlad ili nestalan volumen"},
        int_h="Što kažu brojke", int_note="Čitanje brojki iznad jednostavnim riječima, po stalnim pravilima. Nije "
                                          "savjet.", risks_h="Rizici",
        op_h="Mišljenje", op_none="Još nema mišljenja AI-ja: piše se jednom dnevno za tokene s dovoljno podataka.",
        op_date="Napisano {d} iz brojki tog dana.",
        calls_h="Tko ga je zvao", calls_note="Pozivi influencera i Telegram kanala stariji od 24 sata i što je cijena "
        "napravila nakon njih. Samo čisti pozivi: izmjereni, ne nakon što se cijena već udvostručila, ne nađeni preko "
        "pretrage pobjednika, bez bot računa.",
        calls_sum="{n} čistih poziva od {c} računa: viša sat kasnije {up}, doseglo +15 % unutar 24 h {hit}, medijan "
                  "nakon 24 h {med}, rug (−90 %+) {rug}.",
        ccols=("Datum", "Tko", "Vrijednost kod poziva", "1 h", "24 h", "Vrh 24 h", "Objava"), post="objava",
        no_calls="Još nije izmjeren nijedan čisti poziv influencera za ovaj token.",
        fresh="{n} novijih poziva iz zadnja 24 sata je za članove.",
        hold_h="Holderi", hold_note="Udio ponude koji drži top 20 holdera, po klasi (naša klasifikacija novčanika; "
                                    "adrese novčanika se ne prikazuju).",
        cls={"lp": "Poolovi likvidnosti", "burn": "Spaljeno", "exchange": "Burze", "team": "Tim / dev",
             "insider": "Insajderi", "whale": "Kitovi", "normal": "Ostali iz top 20"},
        conc=("Tim + insajderi (bez burzi i poolova)", "Top 10 ostalih holdera", "Koncentracija (HHI)", "Holderi",
              "Top 10 novčanika (RugCheck)", "Zaključana likvidnost", "Mint ovlast", "Freeze ovlast"),
        auth_off="ukinuta ✓", auth_on="aktivna ⚠",
        ex_h="Novčanici burzi", lst_h="Status po burzama",
        lst_note="Iz javnih lista tržišta samih burzi i CoinGecka, osvježava se svaki dan.",
        lst_note_cg="Burze na kojima se ovim tokenom trguje, osvježava se svaki dan. Moguće je da se trguje i na drugima.",
        lcols=("Burza", "Status", "Izvor"),
        st={"da": "listan", "nesigurno": "isti simbol, ugovor nepotvrđen", "ne": "nije listan",
            "nepoznato": "nepoznato (lista nedostupna)"},
        src={"cg": "CoinGecko", "list": "javna lista burze {ex}"}, cg_cex="CoinGecko ga vodi na {n} burzi{names}.",
        lsig_h="Listing signali (stariji od 24 sata)",
        lsig_cols=("Datum", "Signal", "Burza", "Cijena nakon 24 h", "nakon 7 d"),
        lsig_kind={"pre_listing": "ponuda poslana na burzu koja ga još ne lista",
                   "deposit_sell": "depozit na burzu koja ga već lista (moguća prodaja)", "other": "ostalo",
                   "unknown": "ponuda poslana na novčanik burze koji nismo prepoznali"},
        ins_h="Insajderi i pametni novac",
        ins_note="Samo zbrojevi, iz naše analize novčanika na skokovima i pozivima ovog tokena starijim od 24 sata.",
        ins=("Analiziranih skokova cijene i poziva", "Novčanika koji su njima trgovali", "Kupili prije skoka ili poziva",
             "Prodavali u skok", "Potvrđenih insajderskih grupa", "Signala kupnje pametnog novca (2+ grupe odjednom)"),
        ins_none="Još nema analize insajdera za ovaj token.",
        lock_h="Što članovi vide uz to",
        lock=("{n} poziva influencera iz zadnja 24 sata, uživo", "Pozivi influencera i Telegram kanala uživo",
              "Živi signali: pametni novac, listinzi i šansa za skok", "Naša zona ulaza za ovaj token",
              "Naši demo tradeovi na ovom tokenu",
              "Svježi listing i insajderski signali (ovdje javno nakon 24 sata)"),
        cta="Zatraži pristup", home="/hr",
        fb_h="Povratne informacije", fb_none="Još nema komentara.", fb_login="Prijavi se za komentar i glas",
        fb_acc="Nemaš račun?", fb_note="Komentari igrača MemeSonara. Čitati ih mogu svi.",
        addr="Adresa ugovora", copy="Kopiraj", similar="Slični tokeni",
        faq_h="Pitanja o {sym}",
        faq=(("Koja je adresa ugovora za {sym}?", "Solana adresa ugovora za {name} je {mint}."),
             ("Tko je zvao {sym}?", "{calls}"),
             ("Koliko se {sym} pomakne u danu?", "{rng}")),
        faq_calls="Izmjereno je {n} čistih poziva influencera i Telegram kanala za {sym}; cijena je sat kasnije bila "
                  "viša u {up} slučajeva.", faq_nocalls="Još nije izmjeren nijedan čisti poziv influencera za {sym}.",
        faq_rng="Tipičan dan {sym} prijeđe {med} između najniže i najviše cijene (zadnjih {n} dana).",
        faq_norng="Još nema dovoljno dnevne povijesti.",
        upd="Osvježeno {d} UTC · podaci: DexScreener, GeckoTerminal, RugCheck, Jupiter, liste burzi, MemeSonar",
    ),
}


def _P():
    from ui import public
    return public


def _K():
    from ui import coins
    return coins


def _ts_store():
    from tokenstranice import store
    return store


def _read(slug=None, mint=None):
    """(page row, opinion) from tokenstranice.db, (None, None) without it."""
    S = _ts_store()
    con = S.ro()
    if con is None:
        return None, None
    try:
        p = S.page(con, mint=mint, slug=slug)
        return p, (_op(S, con, p["mint"]) if p else None)
    except Exception:  # noqa: BLE001 - an older or broken file: no extra sections
        return None, None
    finally:
        con.close()


def _opinion(mint):
    S = _ts_store()
    con = S.ro()
    if con is None:
        return None
    try:
        return _op(S, con, mint)
    except Exception:  # noqa: BLE001
        return None
    finally:
        con.close()


RAW_KEY = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b")   # an internal field name ("liquidity_usd") in a text


# 8.12. (prijedlog 5): an opinion written before the page dropped the old 30-day range may quote it, or the bounces off
# its bottom without how often that bottom broke; such an opinion waits for the daily batch's rewrite (no extra call).
# 9.12. (review): the 30-day range is never shown, whoever wrote it, but the bounce words only in an opinion written from
# the old basis (its facts named the 30-day range): a new opinion that says "bounce" in another sense stays on the page,
# or every daily rewrite of that token would be paid for and hidden again.
OLD_RANGE_OP = re.compile(r"30[- ]?day range|30[- ]?dnevn\w* raspon|raspon\w* (od )?30 dana", re.I)
OLD_BOUNCE_OP = re.compile(r"\bbounc|odbijanj|odskok", re.I)
OLD_BASIS = "30-day range"   # only in the facts of the old basis (podaci.basis before 8.12.)
BASIS_CUT = 4000             # the stored basis is cut here (tokenstranice/misljenje.run_batch): a cut one may be old


def _op(S, con, mint):
    """The stored AI opinion, or None when it was written from raw field names (7.12. audit coin-6: before
    podaci.BASIS_V 2 the model got snake_case keys and unit-less shares, quoted them and read a share of 1.0 as "only 1
    day"). Such an opinion is not shown; the daily batch writes a new one from finished sentences. 8.12.: nor one that
    quotes the old 30-day range (OLD_RANGE_OP), nor one written from the old basis that quotes its bounces
    (OLD_BOUNCE_OP)."""
    from tokenstranice import podaci
    op = S.opinion(con, mint)
    if not op:
        return None
    r = con.execute("SELECT basis FROM opinions WHERE mint=?", (mint,)).fetchone()
    basis = str((r[0] if r else "") or "")
    if not basis.startswith(podaci.BASIS_MARK):
        return None
    words = [str((op.get(j) or {}).get("text") or "") for j in ("en", "hr")]
    words += [str(x) for j in ("en", "hr") for x in ((op.get(j) or {}).get("risks") or [])]
    if any(OLD_RANGE_OP.search(w) for w in words):
        return None
    old = OLD_BASIS in basis or len(basis) >= BASIS_CUT
    return None if old and any(OLD_BOUNCE_OP.search(w) for w in words) else op


def _op_clean(o):
    """True when an opinion's text and risks carry no internal field name."""
    return not any(RAW_KEY.search(str(x or "")) for x in [o.get("text")] + list(o.get("risks") or []))


# 25.12. (owner: "take prices, 24 h change, market value and the model's name out of the AI opinion"): the opinion is
# written once a day and stood under live numbers ("+4.1 %" beside a tile that said -1.9 %). New opinions are no longer
# given these figures (podaci.basis); a stored one loses the sentences that quote them when it is shown.
_VRIJEDNOST = re.compile(r"market[- ]?cap|market value|valuation|fully diluted|\bFDV\b|tržišn\w+ (vrijednost|kapitalizacij)|"
                         r"kapitalizacij|razrijeđen\w+ vrijednost|vrijednost\w* (tokena|coina)|"
                         r"(?<!liquidity )(?<!trades )(?<!volume )\b(worth|valued at)\s+(\w+\s+){0,2}\$\s?\d|"
                         r"\bvrijedi\s+((?!istak|spom|napom|nagla)\w+\s+){0,2}\$?\s?\d", re.I)
_CIJENA = re.compile(r"\b(price|cijen\w+)\b[^.;]{0,25}\$\s?\d|\b(price|cijen\w+)\b[^.;]{0,25}\d\s?\$|\$\s?0[.,]\d|\b0[.,]\d+\s?\$", re.I)
_POSTO = re.compile(r"\d\s?%")
_PREDZNAK = re.compile(r"(?<![\w\d])[+\-−–]\s?\d+(?:[.,]\d+)?\s?%")
_POMAK = re.compile(r"\b(up|down|rose|risen|rising|fell|fallen|falling|gain\w*|los[st]\w*|declin\w*|drop\w*|climb\w*|chang\w*|"
                    r"increas\w*|decreas\w*|slid|slipp\w*|higher|lower|move[ds]?|return\w*|poras\w*|rast\w*|naras\w*|pad\w*|"
                    r"pao|pala|palo|skoči\w*|promjen\w*|promijeni\w*|dobi\w*|izgubi\w*|viš[aeiu]|niž[aeiu]|minus\w*|plus\w*)\b", re.I)
_ROK = re.compile(r"\b(7|seven|sedam|30|thirty|trideset|90|ninety|devedeset)[- ]?(d\b|day|dan|dnevn)|\b(week|month|tjed\w+|mjesec\w*)\b", re.I)
_ROK24 = re.compile(r"\b24[- ]?(h\b|hour|sat)|\b(past|last) day\b|\bzadnj\w+ dan\b|\btoday\b|\bdanas\b|\byesterday\b|\bjučer\b",
                    re.I)
_POZIV = re.compile(r"\bcall|\bpoziv", re.I)
# "Holders rose 5 % in 7 days", "Likvidnost je pala 12 % u tjedan dana": a change of something that is not the price
_DRUGO = re.compile(r"\b(holders?( count)?|liquidity( across its pools)?|volume|likvidnost|volumen|promet|broj (holdera|vlasnika))\s+"
                    r"((has|have|je|su|se)\s+)?" + _POMAK.pattern, re.I)
_CIJENA_RIJEC = re.compile(r"\bprice|\bcijen", re.I)
_SKRACENICA = r"(?<!mil\.)(?<!mlrd\.)(?<!tis\.)"      # "119 mil. $" is one sentence
_RECENICE = re.compile(r"(?<=[.!?])" + _SKRACENICA + r"\s+(?=[A-ZČĆĐŠŽ$„\"“])")
# a sentence that only makes sense after the one before it: such an opinion is not shown when that one was taken out
_NASTAVAK = re.compile(r"(it|its|this|that|these|those|they|their|such|however|but|still|yet|instead|meanwhile|on the other hand|"
                       r"in contrast|by contrast|even so|to|toj?|taj|ta|ovaj|ova|ovo|ove|ovi|takv\w+|njegov\w*|njezin\w*|njen\w*|"
                       r"međutim|ipak|ali|dok|s druge strane|nasuprot tome|uz to|osim toga|pritom|time)\b", re.I)
_JOS = re.compile(r"\b(also|another|additional\w*|further|likewise|također|dodatn\w+|još jed\w+)\b", re.I)


def _dnevna(s):
    """True for a sentence that quotes a price, a market value or a price change of the day it was written. A measured
    result of influencer calls ("+3 % after 24 hours") is no such change."""
    if _VRIJEDNOST.search(s) or _CIJENA.search(s):
        return True
    if not _POSTO.search(s) or not (_POMAK.search(s) or _PREDZNAK.search(s)):
        return False
    if _DRUGO.search(s) and len(_POSTO.findall(s)) == 1 and not _CIJENA_RIJEC.search(s):
        return False
    return bool(_ROK.search(s) or (_ROK24.search(s) and not _POZIV.search(s)))


def bez_dnevnih(o):
    """An opinion {"text", "risks"} without the sentences, the clauses after a semicolon and the risks that quote the
    day's price numbers."""
    rec = []
    for x in _RECENICE.split(str(o.get("text") or "").strip()):
        kraj = x[-1:] if x[-1:] in ".!?" else ""
        dio = [c for c in re.split(r";\s+", x[:-1] if kraj else x) if c.strip() and not _dnevna(c)]
        if dio:
            y = "; ".join(dio)
            rec.append(y[0].upper() + y[1:] + kraj)
    return dict(o, text=" ".join(rec), risks=[r for r in o.get("risks") or [] if not _dnevna(str(r))])


def op_prikaz(o):
    """bez_dnevnih() of an opinion, or None when what is left does not read as an opinion: one sentence of several, or a beginning
    that points back to a sentence taken out ("It is also 65 % below ..."). The page then says there is none yet; the
    daily job writes a clean one."""
    n = bez_dnevnih(o)
    bilo, sad = (_RECENICE.split(str(x.get("text") or "").strip()) for x in (o, n))
    if [x.lower() for x in sad] == [x.lower() for x in bilo]:     # nothing taken out
        return n if sad[0] else None
    if not sad[0] or len(sad) == 1 < len(bilo):
        return None
    if not bilo[0].lower().startswith(sad[0].rstrip(".!?").lower()):      # the first sentence, or its beginning, was taken out
        if sad[0] not in bilo or _NASTAVAK.match(sad[0]) or _JOS.search(sad[0]):
            return None
    return n


def _fb(mint, user=None, mod=False):
    from tokenstranice import povratne
    con = povratne.ro()
    try:
        return povratne.read(con, mint, user, with_hidden=mod)
    finally:
        if con is not None:
            con.close()


# ---------- small formatters ------------------------------------------------------------------------------------------

def _pc(x, lang, nd=0, sign=False):
    from tokenstranice import tumac
    return tumac.pct(x, lang, nd, sign)


def _sh(x, lang, sign=False):
    from tokenstranice import tumac
    return tumac.share(x, lang, sign)


def _num(x, lang, nd=2):
    if x is None:
        return "–"
    s = f"{x:,.{nd}f}"
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".") if lang == "hr" else s


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else "–"


# ---------- the page's one value per field (tokenstranice/podaci.liq_view, holder_info; 8.12., zapis/) ----------------

def _vol(nw, lang):
    """The 24 h volume of a page's "now" view: a measured zero from the stored record is "$0" (nothing traded), never
    the dash that means "we do not know"."""
    v = (nw or {}).get("vol24")
    return "$0" if v == 0 and "zapis" in (nw or {}) else _P()._usd(v, lang)


def _liq(nw, lang):
    """The liquidity of a page's "now" view, the same way as _vol: a measured zero from the stored record (one pool's
    reading, zapis/ never stores Jupiter's "0 = not known") is "$0", never the dash that means "we do not know"."""
    v = (nw or {}).get("liq")
    return "$0" if v == 0 and "zapis" in (nw or {}) else _P()._usd(v, lang)


def _vol_lab(t, liq_kind, vol_kind):
    """The 24 h volume card's label by what the volume covers. A stored record can hold the liquidity of every pool
    next to the volume of one pool: "that pool" is said only beside the liquidity of that same pool."""
    if vol_kind == "all":
        return t["card_vol"]["all"]
    return t["card_vol"]["pool" if liq_kind == "pool" else "one"]


def _mc(nw, lang):
    """(value text, is_fdv) of the page's market cap card: the fully diluted value, named so, when that is all the
    stored record knows (the view then has no market cap)."""
    nw = nw or {}
    if nw.get("mcap_kind") == "fdv":
        return _P()._usd(nw.get("fdv"), lang), True
    return _P()._usd(nw.get("mcap"), lang), False


def pad_note(nw, hi, lang, text=False, only=None):
    """One muted line under the cards when a number comes from the old path because the stored record's value was too
    old: which numbers, and from when they are. "" otherwise (the usual case). hi: podaci.holder_info of the page.
    text: the sentence alone (the app wraps it itself). only: the fields the caller's block prints (all by default).
    Our daily holder count is a count of a day: its time is that day, without an hour."""
    t = L[lang]
    pad = dict((nw or {}).get("pad") or {})
    if (hi or {}).get("pad") and hi.get("ts") and hi.get("n"):
        pad["holders"] = int(hi["ts"])
    by = {}
    for k in ("price", "mcap", "liq", "vol24", "holders"):
        if pad.get(k) and (only is None or k in only):
            fmt = "%Y-%m-%d" if k == "holders" and (hi or {}).get("kind") == "day" else "%Y-%m-%d %H:%M"
            by.setdefault(time.strftime(fmt, time.gmtime(pad[k])), []).append(t["pad_w"][k])
    out = []
    for when, ws in by.items():
        what = ws[0] if len(ws) == 1 else ", ".join(ws[:-1]) + t["pad_and"] + ws[-1]
        out.append(t["pad"].format(what=what[:1].upper() + what[1:], d=when))
    if text:
        return " ".join(out)
    # the cards end with a 28px margin and the block after them has none on top (ui/public.py CSS): the line sits
    # close under the cards it speaks about and clear of what follows
    return f"<p class=mut style='font-size:13px;margin:-16px 0 18px'>{' '.join(out)}</p>" if out else ""


def _hold_pts(d):
    """The holder history a page may draw or quote: our daily counts, only while the page's ONE holder count is our
    daily count (7.12. audit coin-10); the series ends at the page's figure."""
    from tokenstranice import podaci
    ho = d.get("holders") or {}
    hi = podaci.holder_info(ho, top=bool(d.get("top")))
    if hi["kind"] not in ("day", None):
        return []
    pts = [tuple(x) for x in ho.get("hist") or []]
    if hi["n"] and hi.get("ts"):
        pts = [x for x in pts if x[0] <= hi["ts"]]
    if pts and hi["n"] and pts[-1][1] != hi["n"]:
        pts = pts[:-1] + [(pts[-1][0], hi["n"])]
    return pts


def _cls(x):
    return "" if x is None else ("pos" if x > 0 else "neg" if x < 0 else "")


def _table(head, rows, num_from=1):
    h = "".join(f"<th{' class=n' if j >= num_from else ''}>{x}</th>" for j, x in enumerate(head))
    b = "".join("<tr>" + "".join(f"<td{' class=n' if j >= num_from else ''}>{c}</td>" for j, c in enumerate(r)) + "</tr>"
                for r in rows)
    return f"<div class=tw><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>"


# ---------- sections (public; the private block reuses them in Croatian) -----------------------------------------------

def stats_html(d, lang, frozen_ts=None):
    """frozen_ts: the day a no longer tracked token's numbers are from; the heading then says so."""
    t = L[lang]
    m, rg, ch, P = d.get("m") or {}, d.get("range") or {}, d.get("chg") or {}, _P()
    rows = []

    def add(i, v):
        if v not in (None, "", "–"):
            rows.append((t["stats"][i], v))
    # 8.12. (prijedlog 5): the old 30-day range (its low, high and the position in it) and the bounces off its bottom
    # are no longer printed: the page shows ONE range, the block at the top (raspon_html). The typical day stays.
    if rg:
        add(0, _pc(rg.get("med"), lang, 1))
        add(1, f"{_pc(rg.get('p25'), lang, 1)} – {_pc(rg.get('p75'), lang, 1)}")
    if any(ch.get(k) is not None for k in ("7d", "30d", "90d")):
        add(4, " / ".join(f"<span class={_cls(ch.get(k))}>{_pc(ch.get(k), lang, 0, True)}</span>" for k in ("7d", "30d", "90d")))
    if m.get("dd_ath") is not None:
        add(5, _pc(-m["dd_ath"] * 100, lang))
    if m.get("pers30") is not None:
        add(6, f"{_sh(m.get('pers30'), lang)} / {_sh(m.get('pers90'), lang)}")
    if m.get("vol_day_avg30"):
        add(7, P._usd(m["vol_day_avg30"], lang))
    if m.get("corr_d") is not None:
        add(8, f"{_num(m.get('corr_d'), lang)} / {_num(m.get('corr_4h'), lang)}")
        add(9, _num(m.get("beta_d"), lang))
    if m.get("btc_up72_n"):     # 7.12. (audit coin-11): the share with the counts it was measured on
        add(10, f"{_sh(m.get('btc_up_hit'), lang)} ({t['of'].format(k=m.get('btc_up72_k') or 0, n=m['btc_up72_n'])})")
    elif m.get("btc_up_n") and "btc_up72_n" not in m:   # a snapshot from before the counts: the share alone
        add(10, _sh(m.get("btc_up_hit"), lang))
    if m.get("age_d") is not None:   # 8.12. (coin-8): a floored creation date is only a lower bound
        add(14, t["days_min" if m.get("age_min") else "days"].format(n=int(m["age_d"])))
    if m.get("cat") in t["cat"]:
        add(15, t["cat"][m["cat"]])
    if not rows:
        return ""
    body = "".join(f"<tr><td>{k}</td><td class=n><b>{v}</b></td></tr>" for k, v in rows)
    head = t["stats_h_frozen"].format(d=_day(frozen_ts)) if frozen_ts else t["stats_h"]
    return f"<h2 class=s>{head}</h2><div class=tw><table><tbody>{body}</tbody></table></div>"


def interpret_html(d, lang, private=False):
    """The computed sentences. private: in the app, whose page carries them in both languages and shows the reader's own."""
    from tokenstranice import podaci, tumac
    t, d = L[lang], podaci.bez_starog_raspona(d)   # 8.12.: no second range, no bounces without breaks
    x = {j: tumac.explain(d, j) for j in (("hr", "en") if private else (lang,))}

    def popis(k):
        return "".join((f'<ul class="tpi zk-{j}" lang={j} translate=no>' if private else "<ul class=tpi>") + "".join(f"<li>{esc(s)}</li>" for s in y[k]) + "</ul>"
                       for j, y in x.items())
    return (f"<h2 class=s>{t['int_h']}</h2><p class=mut>{t['int_note']}</p>{popis('lines')}"
            f"<h3 style='margin:14px 0 6px'>{t['risks_h']}</h3>{popis('risks')}")


def opinion_html(op, d, lang, private=False):
    """The AI opinion with its label and date; for a page without enough data nothing (the thin note says so)."""
    t = L[lang]
    if not d.get("enough"):
        return ""
    head = f"<h2 class=s>{t['op_h']}</h2>"
    o = op_prikaz(op[lang]) if op and op.get(lang) and _op_clean(op[lang]) else None
    if not o or not o.get("text"):
        return head + f"<p class=mut>{t['op_none']}</p>"
    tn = " translate=no" if private else ""
    risks = "".join(f"<li>{esc(r)}</li>" for r in o.get("risks") or [])
    return (head + f"<div class=tpo><span class=tpl>{AI_LABEL[lang]}</span><p{tn}>{esc(o.get('text'))}</p>"
            + (f"<ul{tn}>{risks}</ul>" if risks else "")
            + f"<p class=mut style='font-size:13px'>{t['op_date'].format(d=_day(op.get('ts')))}</p></div>")


def _who(c, lang, known=None):
    """The caller's cell. 14.12. (dead links): an X account is a link only when its /influencer/<handle> page exists,
    by the route's own rule (ui/public.profile answers for the public rows only; `known` is public.known_handles() of
    those rows); every other account is the same text without a link."""
    t, P = L[lang], _P()
    w = c.get("who") or ""
    if P.BAD.search(w):
        return None
    if c.get("kind") == "tg":
        return f"<a href=\"{t['tg']}{esc(w)}\">Telegram: {esc(w)}</a>"
    h = (known or {}).get(w.lower())
    return f"<a href=\"{t['infl']}{esc(h)}\">@{esc(w)}</a>" if h else f"@{esc(w)}"


def calls_html(d, lang, private=False, with_head=True):
    t, P = L[lang], _P()
    c = d.get("calls") or {}
    s = c.get("stats") or {}
    rows = []
    known = P.known_handles() if c.get("list") else {}
    for x in c.get("list") or []:
        who = _who(x, lang, known)
        if not who:
            continue
        post = (f"<a href=\"{esc(x['url'])}\" target=_blank rel=\"nofollow noopener\">{t['post']} ↗</a>"
                if x.get("url") else "")
        mark = ("" if x.get("clean") or not private else " <span class=mut>(još se mjeri)</span>"
                if x.get("max24") is None else " <span class=mut>(nije čist)</span>")
        rows.append((f"<span class=mut>{_day(x['ts'])}</span>", who + mark, P._usd(x.get("mcap0"), lang),
                     *(f"<span class={_cls(x.get(k))}>{P._pct(x.get(k), True)}</span>" for k in ("r1h", "r24h", "max24")),
                     post))
    head = f"<h2 class=s>{t['calls_h']}</h2><p class=mut>{t['calls_note']}</p>" if with_head else ""
    summ = (f"<p>{t['calls_sum'].format(n=s['n'], c=s.get('callers', 0), up=_sh(s.get('up1h'), lang), hit=_sh(s.get('hit15'), lang), med=_sh(s.get('med24'), lang, True), rug=_sh(s.get('rug'), lang))}</p>"
            if s.get("n") else "")
    table = _table(t["ccols"], rows, 2) if rows else f"<p class=mut>{t['no_calls']}</p>"
    fresh = (f"<p class=mut>🔒 {t['fresh'].format(n=c['fresh'])}</p>" if c.get("fresh") and not private else "")
    return head + summ + table + fresh


def holders_html(d, lang, top=False, app=False):
    """app: the listing table without the column that says whose list was read (see BEZ_IZVORA). top: on the top 100 page, whose safety table already has the holder count and Jupiter's authorities."""
    t, P = L[lang], _P()
    h = d.get("holders") or {}
    out = []
    sh = h.get("shares") or {}
    if sh:
        cols = {"lp": "#94a3b8", "burn": "#64748b", "exchange": "#0891b2", "team": "#dc2626", "insider": "#ea580c",
                "whale": "#7c3aed", "normal": "#16a34a"}
        bars = "".join(f"<div class=cbr><span>{t['cls'][k]}</span><i><em style='width:{min(100, v):.1f}%;"
                       f"background:{cols[k]}'></em></i><b>{_pc(v, lang, 1)}</b></div>"
                       for k, v in sorted(sh.items(), key=lambda kv: -kv[1]) if k in t["cls"] and v > 0)
        out.append(f"<p class=mut>{t['hold_note']}</p>{bars}")
    rows = []
    rc = h.get("rc") or {}
    if h.get("insider_ex") is not None:
        rows.append((t["conc"][0], _pc(h["insider_ex"], lang, 1)))
        rows.append((t["conc"][1], _pc(h.get("top10_ex"), lang, 1)))
        if h.get("hhi") is not None:
            rows.append((t["conc"][2], _num(h["hhi"], lang, 0)))
    # 7.12. (audit coin-10, coin-7): ONE holder count and ONE answer per authority on the page (podaci.holder_count,
    # podaci.authority). The top 100 page has both above (its Holders card, its safety table), so no second copy here,
    # and no second top-10 share either.
    from tokenstranice import podaci
    if not top:
        n_h, kind = podaci.holder_count(h, top=bool(d.get("top")))
        if n_h:
            rows.append((t["hold_kind"][kind], P._int(n_h, lang)))
        if rc.get("top10") is not None:
            rows.append((t["conc"][4], _pc(rc["top10"] * (100 if rc["top10"] <= 1 else 1), lang, 1)))
    if rc.get("lp_locked") is not None:
        rows.append((t["conc"][5], _pc(rc["lp_locked"], lang)))
    if not top:
        au = podaci.authority(h)
        word = {"off": t["auth_off"], "on": t["auth_on"], "conflict": t["auth_conf"]}
        for k, i in (("mint", 6), ("freeze", 7)):
            if au.get(k):
                rows.append((t["conc"][i], word[au[k]]))
    if rows:
        out.append("<div class=tw style='margin-top:12px'><table><tbody>" + "".join(
            f"<tr><td>{k}</td><td class=n><b>{v}</b></td></tr>" for k, v in rows) + "</tbody></table></div>")
    exs = h.get("exchanges") or {}
    if exs:
        out.append(f"<h3 style='margin:16px 0 6px'>{t['ex_h']}</h3><div class=chips>" + "".join(
            f"<a>{esc(k)} · {_pc(v, lang, 2)}</a>" for k, v in sorted(exs.items(), key=lambda kv: -kv[1])) + "</div>")
    lst = [x for x in d.get("listing") or [] if x["st"] != "nepoznato"]
    if lst:
        rws = [(esc(x["ex"]), f"<b>{t['st'][x['st']]}</b>" if x["st"] == "da" else t["st"][x["st"]],
                *(() if app else (t["src"][x["src"]].format(ex=esc(x["ex"])) if x.get("src") else "–",))) for x in lst]
        out.append(f"<h3 style='margin:16px 0 6px'>{t['lst_h']}</h3><p class=mut>{t['lst_note_cg' if all(x.get('src') == 'cg' for x in lst) else 'lst_note']}</p>"
                   + _table(t["lcols"][:2] if app else t["lcols"], rws, 9))
    if h.get("cg_cex"):
        names = (": " + ", ".join(esc(x) for x in h.get("cg_major") or [])) if h.get("cg_major") else ""
        out.append(f"<p>{t['cg_cex'].format(n=h['cg_cex'], names=names)}</p>")
    # 14.12. (credit): the count of exchanges and a row whose source is CoinGecko come through the CoinGecko API (dugo.db
    # listings, holderi.db kv cg:<mint>); rows read from an exchange's own market list alone get no credit
    if h.get("cg_cex") or any(x.get("src") == "cg" for x in lst):
        from ui import longtailpub as LT
        out.append(LT.credit(lang))
    ls = (d.get("lsig") or {}).get("list") or []
    if ls:
        out.append(f"<h3 style='margin:16px 0 6px'>{t['lsig_h']}</h3>" + _table(t["lsig_cols"], [
            (_day(s["ts"]), t["lsig_kind"]["unknown" if s["kind"] == "pre_listing" and not s.get("ex") else s["kind"]
                                           if s["kind"] in t["lsig_kind"] else "other"],
             esc(s.get("ex") or t["ex_unknown"]),
             f"<span class={_cls(s.get('r24h'))}>{_pc(s.get('r24h'), lang, 1, True)}</span>",
             f"<span class={_cls(s.get('r7d'))}>{_pc(s.get('r7d'), lang, 1, True)}</span>") for s in ls], 3))
    if not out:
        return ""
    return f"<h2 class=s>{t['hold_h']}</h2>" + "".join(out)


def insiders_html(d, lang):
    t = L[lang]
    i = d.get("ins") or {}
    if not i or not (i.get("events") or i.get("smart_sig")):
        return f"<h2 class=s>{t['ins_h']}</h2><p class=mut>{t['ins_none']}</p>" if i else ""
    vals = (i.get("events"), i.get("wallets"), i.get("before"), i.get("sold_into"), i.get("groups"), i.get("smart_sig"))
    # 8.12. (prijedlog 8): a row without a count is left out (never "0"); events or smart_sig keeps one row
    body = "".join(f"<tr><td>{k}</td><td class=n><b>{int(v)}</b></td></tr>" for k, v in zip(t["ins"], vals) if v)
    return (f"<h2 class=s>{t['ins_h']}</h2><p class=mut>{t['ins_note']}</p><div class=tw><table><tbody>{body}"
            f"</tbody></table></div>")


def lock_html(d, lang):
    t, base = L[lang], _P().L[lang]
    fresh = (d.get("calls") or {}).get("fresh") or 0
    items = [t["lock"][0].format(n=fresh) if fresh else t["lock"][1]] + list(t["lock"][2:])
    return ("<div class=lock style='display:block'><b style='font-size:18px'>" + t["lock_h"] + "</b><ul class=lk>"
            + "".join(f"<li>🔒 {x}</li>" for x in items)
            + f"</ul><a class='btn sm' href={base['home']}#pristup>{base['cta']}</a></div>")


def feedback_public(mint, lang):
    from tokenstranice import povratne
    from ui import urls
    t = L[lang]
    fb = _fb(mint)
    msgs = "".join(f"<li><b translate=no>{esc(m['user'])}</b><span>{_day(m['ts'])}</span>"
                   f"<div translate=no>{povratne.show_text(m['text'], mint)}</div></li>" for m in fb["msgs"])
    login = esc(urls.app_link(f"/token/{mint}#povratne"))
    return (f"<h2 class=s id=povratne>{t['fb_h']}</h2><p class=mut>{t['fb_note']}</p>"
            f"<div class=tpv><b>👍 {fb['up']}</b><b>👎 {fb['down']}</b></div>"
            + (f"<ul class=tpfb>{msgs}</ul>" if msgs else f"<p class=mut>{t['fb_none']}</p>")
            + f"<p><a href=\"{login}\">{t['fb_login']}</a> · {t['fb_acc']} <a href={t['home']}#pristup>{t['cta']}</a></p>")


# ---------- graduation card (Graduation Survival Tracker, 7.12.) -------------------------------------------------------

GRAD_TTL_S = 600
_GRAD = {}
GRAD_T = {
    "en": dict(h="Graduation", res="Graduated from {lp}'s bonding curve on {d}, at {fdv} fully diluted value.",
               top5_hi="The 5 largest buyers of the first 30 minutes took {s} of the buying: more concentrated than "
                       "{p} of the graduations we measured.",
               top5_lo="The 5 largest buyers of the first 30 minutes took {s} of the buying: less concentrated than "
                       "{p} of the graduations we measured.",
               # 14.12.: the shares are survival estimates over graduations that enter when we first see them, so the
               # count is worded as on the token check (longtail/check.py "sim"), not as "(n tokens)" of a plain share
               sim="Graduations with a similar start ({lp}, {b} at graduation): half were dead after {h}; {s24} were "
                   "still alive after a day ({n} similar graduations, each counted from when we first saw it).",
               sim_alive="Graduations with a similar start ({lp}, {b} at graduation): more than half were still alive "
                         "after 7 days ({n} similar graduations, each counted from when we first saw it).",
               link="How graduated tokens survive →", note="Measured data, not financial advice."),
    "hr": dict(h="Bondanje", res="Izašao s bonding krivulje launchpada {lp} {d}, pri FDV-u od {fdv}.",
               top5_hi="5 najvećih kupaca prvih 30 minuta uzelo je {s} kupnji: koncentriranije nego {p} izmjerenih "
                       "bondanja.",
               top5_lo="5 najvećih kupaca prvih 30 minuta uzelo je {s} kupnji: manje koncentrirano nego {p} "
                       "izmjerenih bondanja.",
               sim="Bondanja sa sličnim početkom ({lp}, {b} pri bondanju): pola ih je bilo mrtvo nakon {h}; {s24} ih "
                   "je bilo živo nakon jednog dana (sličnih bondanja: {n}, svako brojeno od trenutka kad smo ga prvi "
                   "put vidjeli).",
               sim_alive="Bondanja sa sličnim početkom ({lp}, {b} pri bondanju): više od pola ih je još bilo živo "
                         "nakon 7 dana (sličnih bondanja: {n}, svako brojeno od trenutka kad smo ga prvi put vidjeli).",
               link="Kako preživljavaju bondani tokeni →", note="Izmjereni podaci, ne financijski savjet."),
}


def _grad_row(mint):
    """The token's first graduation in the Graduation Survival Tracker's database (read-only, cached), or None."""
    now = time.time()
    hit = _GRAD.get(mint)
    if hit and now - hit[0] < GRAD_TTL_S:
        return hit[1]
    row = None
    try:
        from ui import longtailpub as LT
        con = LT._ro()
        if con is not None:
            try:
                r = con.execute("SELECT p.created_ts, p.launchpad, p.dex, p.token, p.fdv0, s.top5_buy_share, p.pool "
                                "FROM pools p LEFT JOIN snipers s ON s.pool = p.pool AND s.n_trades > 0 "
                                "WHERE p.token = ? AND p.fdv0 >= 20000 ORDER BY p.created_ts LIMIT 1", (mint,)).fetchone()
                if r:
                    row = dict(r)
                    row["launchpad"] = LT._launchpad(r)
                    # 10.12. (Helius plan): the tracker's choice of read (a complete trades read, else the first 30
                    # minutes read from Solana, early30), so the card and the tracker show the same share
                    row["top5_buy_share"] = LT.top5_of(con, row["pool"])
                else:
                    from ui import bondanjeui
                    van = bondanjeui.izvan(con, mint)
                    row = {"izvan": van} if van else None
            finally:
                con.close()
    except Exception:  # noqa: BLE001 - no tracker database or an older one: no card
        row = None
    if len(_GRAD) > 5000:
        _GRAD.clear()
    _GRAD[mint] = (now, row)
    return row


def graduation_html(mint, lang):
    """The "Graduation" card for a token the survival tracker followed ("" otherwise): the result and two or three
    reasons in plain words (owner's rule: no weights, thresholds or formulas)."""
    lang = "en" if lang == "en" else "hr"
    r = _grad_row(mint) or {}
    from ui import longtailpub as LT
    t, P = GRAD_T[lang], _P()
    if r.get("izvan"):      # 28.12.: a graduation outside the random sample: counted, its price not followed
        from ui import bondanjeui
        kad, sto = bondanjeui.izvan_recenice(r["izvan"], lang)
        return (f"<h2 class=s id=bondanje>{t['h']}</h2><div class=tpo><p><b>{kad}</b></p><p>{sto}</p>"
                f"<p><a href={LT.PUB[lang]}>{t['link']}</a></p></div>")
    if not r.get("launchpad") or not r.get("created_ts"):
        return ""
    try:
        data, _state = LT.summary()
    except Exception:  # noqa: BLE001
        data = None
    data = data or {}
    reasons = []
    top5 = r.get("top5_buy_share")
    pct = LT.percentile(data.get("top5_q"), top5)
    if top5 is not None and pct is not None:
        hi = pct >= 0.5
        reasons.append(t["top5_hi" if hi else "top5_lo"].format(s=LT._pct(top5, lang), p=LT._pct(pct if hi else 1 - pct,
                                                                                               lang)))
    b = LT._bucket_fdv(r.get("fdv0"))
    g = (data.get("similar") or {}).get(f"{r['launchpad']}|{b}") if b else None
    if g and g.get("n", 0) >= LT.MIN_GROUP:
        lab = b.replace(">=", "≥ ").replace("<", "< ") + " FDV"
        if g.get("half_dead_h"):
            reasons.append(t["sim"].format(lp=r["launchpad"], b=lab, h=LT._hours(g["half_dead_h"], lang),
                                           s24=LT._pct(g["s24"], lang), n=LT._num(g["n"], lang)))
        else:
            reasons.append(t["sim_alive"].format(lp=r["launchpad"], b=lab, n=LT._num(g["n"], lang)))
    res = t["res"].format(lp=esc(r["launchpad"]), d=LT._date(r["created_ts"], lang), fdv=P._usd(r.get("fdv0"), lang))
    lis = "".join(f"<li>{esc(x)}</li>" for x in reasons[:3])
    return (f"<h2 class=s id=bondanje>{t['h']}</h2><div class=tpo><p><b>{res}</b></p>"
            + (f"<ul>{lis}</ul>" if lis else "")
            + f"<p><a href={LT.PUB[lang]}>{t['link']}</a> <span class=mut style='font-size:13px'>{t['note']}</span>"
              f"</p>{LT.credit(lang)}</div>")


# ---------- "How this token started" (ui/provjeraui, 21.12., feature provjera) ------------------------------------------

def pocetak_html(mint, lang):
    """The block "How this token started" for a public coin page, placed right after the Graduation card. "" while
    the owner's switch PROVJERA_JAVNO is off (the page is then byte for byte as before), without a stored row or on
    any failure."""
    try:
        from ui import provjeraui
        return provjeraui.javno_html(mint, lang) if provjeraui.javno_on() else ""
    except Exception as e:  # noqa: BLE001 - the page never breaks over this block
        print(f"provjera {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def pocetak_plocica(mint, lang):
    """(tile when it goes first, tile when it goes last) for plocice_html: one of the two is "", both are with the
    switch off or when the page has no block. Last by default, first with config "plocica_prva"."""
    try:
        from ui import provjeraui
        tile = provjeraui.plocica(mint, lang) if provjeraui.javno_on() else ""
        return (tile, "") if tile and provjeraui.prva() else ("", tile)
    except Exception as e:  # noqa: BLE001
        print(f"provjera {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return "", ""


# ---------- the whole public page (midcaps without a top 100 page) ------------------------------------------------------

ZDR = {"hr": ("Oprez: trgovanje ovim tokenom izgleda namješteno.", "Oprez: ovaj token nije prošao našu provjeru.",
              "Zato ga ne prikazujemo na popisima. Ovo je ono što smo vidjeli, a ne presuda o tokenu."),
       "en": ("Caution: the trading in this token looks staged.", "Caution: this token did not pass our check.",
              "That is why it is not on our lists. This is what we saw, not a verdict on the token.")}
# 24.12.: beside that notice no "every check passes": the checks stay as rows, with what they do not look at
ZDR_PROVJERE = {"hr": "Ove provjere ne gledaju tko trguje tokenom ni drže li veliki novčanici jednake iznose.",
                "en": "These checks do not look at who trades the token or whether large wallets hold equal amounts."}


def bez_pohvale(rug_html, lang):
    """The rug check card (ui/bogatije.rug_card) of a token with the notice: its rows, without the ring and the "k of n
    checks passed" headline, with the sentence about what the checks do not see."""
    if not rug_html:
        return rug_html
    out = re.sub(r"<div class=rq-ring .*?</svg><b>.*?</b></div>", "", rug_html, count=1, flags=re.S)
    return re.sub(r"<div class=rq-rug><div><b>.*?</b>", lambda m: f"<div class=rq-rug style='display:block'><div><p class=mut style='margin:0'>{ZDR_PROVJERE[lang]}</p>",
                  out, count=1, flags=re.S)


def zdravlje_nota(mint, lang):
    """The notice on the public page of a token the health rule found unhealthy ("" otherwise): the facts seen, in
    words. Since 25.12. such a public page is closed (ui/zatvoreno, 410), so a reader sees this only in the minute
    before the next look at the rule."""
    try:
        from kvaliteta import zdravlje as Z
        z = Z.stanje(mint)
        if not z or z["ishod"] != Z.NEZDRAV:
            return ""
        a, b, c = ZDR[lang]
        return (f"<div class=tpnote role=note><b>{a if z['kod'] == Z.NAMJESTENO else b}</b><ul>"
                + "".join(f"<li>{esc(x)}</li>" for x in Z.recenice(z, lang)) + f"</ul>{c}</div>")
    except Exception as e:  # noqa: BLE001 - the page never breaks over the notice
        print(f"zdravlje: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _similar(p, lang):
    S = _ts_store()
    con = S.ro()
    if con is None:
        return ""
    try:
        rows = con.execute("SELECT slug, symbol, mcap, mint FROM pages WHERE active=1 AND enough=1 AND mint<>? AND "
                           "COALESCE(cat, '')=COALESCE(?, '') ORDER BY ABS(COALESCE(mcap, 0) - ?) LIMIT 40",
                           (p["mint"], p.get("cat"), p.get("mcap") or 0)).fetchall()
    except Exception:  # noqa: BLE001
        rows = []
    finally:
        con.close()
    from kvaliteta import zdravlje   # 23.12.: no token that fails a check or waits for one; a coin nobody follows here
    ms = [r[3] for r in rows]        # (most of the top 100) was never asked about, and that is no reason to drop its link
    skr = set(zdravlje.skriveni(ms, nepoznati=False)) | zdravlje.javno_skriveni(ms)
    rows = [r[:3] for r in rows if r[3] not in skr][:8]
    t, P = L[lang], _P()
    chips = "".join(f"<a href=\"{t['prof']}{esc(s)}\">{esc(P._sym(sym, ''))} · {P._usd(mc, lang)}</a>"
                    for s, sym, mc in rows if s)
    return f"<h2 class=s>{t['similar']}</h2><div class=chips>{chips}</div>" if chips else ""


def _addr(mint, lang):
    t, m = L[lang], esc(mint)
    links = (f"<a href=\"https://dexscreener.com/solana/{m}\" target=_blank rel=\"nofollow noopener\">DexScreener ↗</a> · "
             f"<a href=\"https://solscan.io/token/{m}\" target=_blank rel=\"nofollow noopener\">Solscan ↗</a>")
    return (f"<div class=card style='margin:18px 0'><span class=mut style='font-size:13px'>{t['addr']}</span>"
            f"<div style='display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:6px'><code style='font-size:13px;"
            f"word-break:break-all'>{m}</code><button class='btn g sm' type=button onclick=\"navigator.clipboard&&"
            f"navigator.clipboard.writeText('{m}');this.textContent='✓'\">{t['copy']}</button></div>"
            f"<div style='margin-top:8px;font-size:14px'>{links}</div></div>")


# ---------- the token page in two screens (9.12., audit of 7 Dec, proposal 6) -------------------------------------------
# First screen: name, price, 24 h change, the market cap, liquidity and 24 h volume once each (the cards), a verdict in
# one sentence with at most three plain reasons, and the ONE chart (ui/bogatije.chart -> ui/graf.py: price, volume,
# range band, first calls, tracked wallets' buys). Second screen: three tiles, Range, Wallets we track, Safety. All the
# rest (summary, every check with its value, statistics, reading, opinion, calls, holders, insiders, address, FAQ, the
# data's sources) stays in the same HTML behind one "More" (<details id=more>), which a link to any anchor inside opens.
# The verdict and the reasons only say what the numbers were: no score, threshold, weight or formula in any word.
TK = {
    "en": dict(
        up="Over the last {n} days the price rose {p}.", dn="Over the last {n} days the price fell {p}.",
        flat="Over the last {n} days the price stayed about where it was.",
        few="Too little price history for a verdict yet.",
        calls="After {n} measured influencer calls the price was higher one hour later {up} of the time.",
        dd="The last close is {dd} under the highest close of the {n} days we have.",
        bad="Our safety check fails on: {x}.",
        rsp_h="Range", safe_h="Safety", safe_k="{ok} of {n} checks pass", safe_fail="Fails on: {x}.",
        safe_warn="Needs a look: {x}.", safe_ok="Every check passes.", safe_more="Every check with its value",
        more="More", parts={"sum": "summary", "safety": "every safety check", "stats": "statistics",
                            "grad": "graduation", "pocetak": "how it started", "calls": "influencer calls",
                            "holders": "holders",
                            "faq": "questions", "src": "data sources"}),
    "hr": dict(
        up="U zadnjih {n} dana cijena je porasla {p}.", dn="U zadnjih {n} dana cijena je pala {p}.",
        flat="U zadnjih {n} dana cijena je ostala otprilike ista.", few="Još premalo povijesti cijene za presudu.",
        calls="Nakon {n} izmjerenih poziva influencera cijena je sat kasnije bila viša u {up} slučajeva.",
        dd="Zadnje zatvaranje je {dd} ispod najvišeg zatvaranja u {n} dana koje imamo.",
        bad="Naša sigurnosna provjera pada na: {x}.",
        rsp_h="Raspon", safe_h="Sigurnost", safe_k="{ok} od {n} provjera prolazi", safe_fail="Pada na: {x}.",
        safe_warn="Treba pogledati: {x}.", safe_ok="Sve provjere prolaze.", safe_more="Svaka provjera s vrijednošću",
        more="Više", parts={"sum": "sažetak", "safety": "sve sigurnosne provjere", "stats": "statistika",
                            "grad": "bondanje", "pocetak": "početak tokena", "calls": "pozivi influencera",
                            "holders": "holderi",
                            "faq": "pitanja", "src": "izvori podataka"}),
}
CALLS_MIN = 5          # a calls reason needs this many measured calls (never a share of a handful)
DD_REASON = -0.5       # a fall from the high is a reason from here on (the number shown is the fall itself)
FLAT_PCT = 1.0         # a change under this many percent is "about where it was"
TK_CSS = (".tkv-v{border:1px solid var(--line);border-radius:18px;padding:14px 18px;margin:0 0 18px;"
          "background:var(--card,#fff)}.tkv-vt{margin:0;font-size:19px;font-weight:700;line-height:1.35;"
          "letter-spacing:-.01em;overflow-wrap:anywhere}.tkv-r{margin:8px 0 0;padding-left:20px;font-size:15.5px;"
          "line-height:1.5}.tkv-r li{margin:3px 0}"
          ".tkv-t{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:14px;"
          "margin:0 0 18px;align-items:start}.tkv-t>section{margin:0;min-width:0}"
          ".tkv-t h2.s{font-size:18px;margin:0 0 8px;padding:0;border:0}"
          ".tkv-t .rsp-k,.tkv-t .nvb-k{grid-template-columns:1fr 1fr}"
          ".tkv-p{border:1px solid var(--line);border-radius:18px;padding:16px 18px;background:var(--card,#fff)}"
          ".tkv-p p{margin:6px 0 0;line-height:1.5}.tkv-p .tkv-k{font-size:18px;font-weight:700;margin:0}"
          ".tkv-p .tkv-l{font-size:14px;margin-top:10px}.tkv-p .tkv-l a{color:var(--acc);font-weight:600}"
          "details.tkv-more{margin:0 0 18px}details.tkv-more>summary{cursor:pointer;font-weight:650;font-size:17px;"
          "padding:14px 44px 14px 16px;border:1px solid var(--line);border-radius:14px;background:var(--card,#fff);"
          "list-style:none;position:relative}details.tkv-more>summary::-webkit-details-marker{display:none}"
          "details.tkv-more>summary span{display:block;font-weight:400;font-size:14px;color:var(--mut);margin-top:2px}"
          "details.tkv-more>summary::after{content:'+';position:absolute;right:16px;top:14px;color:var(--mut)}"
          "details.tkv-more[open]>summary::after{content:'−'}details.tkv-more[open]>summary{margin-bottom:18px}"
          # on a phone the five lead cards sit three to a row and the verdict is tighter, so the chart starts sooner
          # (only the top-level cards after the title; the holders cards inside "More" keep the site style)
          "@media(min-width:901px){.ph1~.cards{grid-template-columns:repeat(5,minmax(0,1fr))}}"
          "@media(max-width:520px){.ph1~.cards{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:4px 0 16px}"
          ".ph1~.cards .card{padding:10px;border-radius:14px}.ph1~.cards .card b{font-size:16px}"
          ".ph1~.cards .card span{display:block;font-size:12px;line-height:1.3;text-wrap:balance}"
          ".tkv-v{padding:12px 14px;margin-bottom:14px}.tkv-vt{font-size:17px}.tkv-r{font-size:14.5px;line-height:1.45}}")
# a link to an anchor inside "More" (#bondanje, #rug, an FAQ ...) opens it
TK_JS = ("<script>(()=>{const d=document.getElementById('more');if(!d)return;const o=()=>{const h=decodeURIComponent("
         "location.hash.slice(1));if(!h)return;const t=document.getElementById(h);if(t&&(t===d||d.contains(t))){"
         "d.open=true;t.scrollIntoView()}};addEventListener('hashchange',o);o()})()</script>")


def promjena(px, days, now=None):
    """The change in percent of a daily close series [(ts, close)] over the last `days` days: from the close `days`
    days before the last one to the last one. 25.12.: the ONE rule of the page (tokenstranice/podaci._ago, the
    statistics' row); it used to start a day later, so one page said -15 % and -9 % for the same 30 days. The chart's
    range tab (ui/graf "from_close") and the sentences of ui/bogatije start at the same close. None unless the series reaches back that
    far (a close at least `days` before the last one, no older than 3 days more). now: a series that ended more than
    two days before it says nothing about "the last days" (None)."""
    pts = sorted((int(a), float(b)) for a, b in (tuple(x)[:2] for x in px or []) if b)
    if len(pts) < 2 or (now is not None and now - pts[-1][0] > 2 * 86400):
        return None
    t = pts[-1][0] - days * 86400
    old = [p for p in pts if p[0] <= t]
    if not old or old[-1][0] < t - 3 * 86400:
        return None
    return (pts[-1][1] / old[-1][1] - 1) * 100


def _pct_txt(x, lang, nd=0):
    """A percent (already x 100) as the verdict box writes it next to raspon/'s sentences: 14% / 14 %, 2.6% / 2,6 %
    (the Croatian space does not break, so "%" never starts a line alone)."""
    s = f"{x:.{nd}f}"
    return s.replace(".", ",") + "\u00a0%" if lang == "hr" else s + "%"


def _trend(chg, lang):
    """(sentence, n days) of the 30-day change, else the 7-day one; (None, None) without either. The number has the
    decimals the chart's caption gives it (one under 10 %)."""
    for n in (30, 7):
        c = (chg or {}).get(f"{n}d")
        if c is not None:
            t = TK[lang]
            if abs(c) < FLAT_PCT:
                return t["flat"].format(n=n), n
            return t["up" if c > 0 else "dn"].format(p=_pct_txt(abs(c), lang, 0 if abs(c) >= 10 else 1), n=n), n
    return None, None


def presuda(lang, rsp=None, chg=None, cs=None, checks=(), flag_ts=None, m=None):
    """(verdict, [at most three reasons]) of a token page, from what the page already read:
    rsp: raspon_info()'s parts (the declared range), chg: {"7d", "30d"} in percent, cs: the calls' stats, checks: the
    rug check rows [(label, value, status)], flag_ts: when our filter flagged it as a rug, m: the snapshot's metrics
    (dd_ath, days_history). The verdict is, in this order: the rug flag, the range ("In a range · at 40 % of its
    height", "Not in a range"), the price change, else "too little history". Never a score or a threshold."""
    t, B = TK[lang], _B()
    trend, _n = _trend(chg, lang)
    bad = [c[0] for c in checks or () if c and c[2] == "bad"]
    if flag_ts:
        verdict = B.T[lang]["rug_flag"].format(d=B._date(flag_ts, lang))
    elif rsp and rsp.get("title"):
        verdict = rsp["title"]
    elif trend:
        verdict, trend = trend, None
    else:
        verdict = t["few"]
    reasons = []
    if bad:
        reasons.append(t["bad"].format(x=", ".join(bad).lower()))
    if rsp and rsp.get("title") and not flag_ts:
        reasons += list(rsp.get("sent") or [])
    if trend:
        reasons.append(trend)
    cs = cs or {}
    if (cs.get("n") or 0) >= CALLS_MIN and cs.get("up1h") is not None:
        reasons.append(t["calls"].format(n=cs["n"], up=_pct_txt(cs["up1h"] * 100, lang)))
    m = m or {}
    if m.get("dd_ath") is not None and m["dd_ath"] <= DD_REASON and m.get("days_history"):
        reasons.append(t["dd"].format(dd=_pct_txt(-m["dd_ath"] * 100, lang), n=m["days_history"]))
    return verdict, [r for r in dict.fromkeys(reasons) if r][:3]


def presuda_html(verdict, reasons):
    if not verdict:
        return ""
    return (f"<section class=tkv-v id=presuda><p class=tkv-vt>{esc(verdict)}</p>"
            + (f"<ul class=tkv-r>{''.join(f'<li>{esc(r)}</li>' for r in reasons)}</ul>" if reasons else "")
            + "</section>")


def raspon_info(mint, lang="en", now=None, path=None):
    """The range for the page in two screens: {"title", "sent", "tile", "band"}. title and sent are the verdict and
    its reasons when the block would be shown (status raspon or nema); tile is the rest of the block (bar, the four
    numbers, where the ranges are heading) as the Range tile; band: the chart's range band(s) from podaci.pojas (the
    declared range now, and the ones that ended), [] without them. {} without a row or on any failure: the page is
    then as without the block. Never raises."""
    try:
        from tokenstranice import podaci
        out = {}
        r = podaci.raspon_of(mint, now, path)
        if r and r.get("status") in ("raspon", "nema"):
            d = _raspon_dijelovi(r, podaci.povijest_of(mint, path), lang)
            if d:
                rest = d["bar"] + d["k"] + (f"<p>{esc(d['smjer'])}</p>" if d["smjer"] else "")
                out.update(title=d["title"], sent=d["sent"],
                           tile=(f"<style>{RASPON_CSS}</style><section class=rsp id=raspon><h2 class=s>"
                                 f"{TK[lang]['rsp_h']}</h2><div class=rsp-t>{esc(d['title'])}</div>{rest}</section>"))
        pj = podaci.pojas(mint, now, path) if r else None
        band = []
        for e in (pj or {}).get("ranije") or []:
            if e.get("od_ts") and e.get("do_ts") and e.get("dno") and e.get("vrh"):
                band.append((int(e["od_ts"]), float(e["dno"]), float(e["vrh"]), int(e["do_ts"])))
        sada = (pj or {}).get("sada")
        if sada and sada.get("od_ts") and sada.get("dno") and sada.get("vrh"):
            band.append((int(sada["od_ts"]), float(sada["dno"]), float(sada["vrh"])))
        if band:
            out["band"] = band
        return out
    except Exception as e:  # noqa: BLE001 - the page never breaks over the range
        print(f"raspon {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return {}


def sigurnost_html(checks, lang, flag_ts=None, oprez=False):
    """The Safety tile: "k of n checks pass" and the ones that fail or need a look, by name, with a link to every
    check and its value (#rug, inside "More"). "" without a check. oprez: the page carries the health notice, so no
    count and no "every check passes"."""
    checks = [c for c in checks or () if c]
    if not checks:
        return ""
    t = TK[lang]
    ok = sum(1 for c in checks if c[2] == "ok")
    bad = [c[0] for c in checks if c[2] == "bad"]
    warn = [c[0] for c in checks if c[2] == "warn"]
    lines = []
    if flag_ts:
        lines.append(_B().T[lang]["rug_flag"].format(d=_B()._date(flag_ts, lang)))
    if bad:
        lines.append(t["safe_fail"].format(x=", ".join(bad).lower()))
    if warn:
        lines.append(t["safe_warn"].format(x=", ".join(warn).lower()))
    if oprez:
        lines.append(ZDR_PROVJERE[lang])
    elif not bad and not warn and not flag_ts:
        lines.append(t["safe_ok"])
    return (f"<section class=tkv-p id=sigurnost><h2 class=s>{t['safe_h']}</h2>"
            + ("" if oprez else f"<p class=tkv-k>{esc(t['safe_k'].format(ok=ok, n=len(checks)))}</p>")
            + "".join(f"<p>{esc(x)}</p>" for x in lines)
            + f"<p class=tkv-l><a href=#rug>{t['safe_more']} →</a></p></section>")


def plocice_html(*tiles):
    """The second screen: the tiles that have something to say, side by side (one column on a phone)."""
    tiles = [x for x in tiles if x]
    return f"<div class=tkv-t>{''.join(tiles)}</div>" if tiles else ""


def vise_html(lang, body, parts=()):
    """Everything else, in the same HTML, behind one "More"; the summary names what is inside."""
    if not body:
        return ""
    t = TK[lang]
    names = [t["parts"][k] for k in dict.fromkeys(parts) if k in t["parts"]]
    sub = f"<span>{esc(' · '.join(names))}</span>" if names else ""
    return f"<details class=tkv-more id=more><summary>{t['more']}{sub}</summary>{body}</details>"


# the app (ui/pages.token) is written in Croatian and translated on the way out (ui/i18n): its "More" comes in both
# languages (translate=no) and the page language shows one, without a translation call
TK_APP = {"hr": ("Više", "tko ga je zvao", " · kako je dobio ocjenu", " · tržište i token"),
          "en": ("More", "who called it", " · how it got its grade", " · the market and the token")}
TK_APP_CSS = (".tkv-more .tkv-en{display:none}html[lang=en] .tkv-more .tkv-en{display:block}"
              "html[lang=en] .tkv-more .tkv-hr{display:none}")


def vise_app_html(body, opened=False, ocjena=True):
    """The app's "More": the same <details id=more> as the public page, its summary in both languages. ocjena: False
    when the page has no part about the grade (a token the health rule found unhealthy)."""
    if not body:
        return ""
    lab = "".join(f"<div class=tkv-{j} lang={j} translate=no>{TK_APP[j][0]}<span>"
                  f"{esc(TK_APP[j][1] + (TK_APP[j][2] if ocjena else '') + TK_APP[j][3])}</span></div>"
                  for j in ("hr", "en"))
    return (f"<style>{TK_APP_CSS}</style><details class=tkv-more id=more{' open' if opened else ''}><summary>{lab}"
            f"</summary>{body}</details>")


OZNAKA_MAX = 40        # ui/graf.LABEL_MAX: a longer marker label would be cut in the middle of a number


def _pomak(x, lang="hr"):
    """A measured price change as the marker prints it: "+4 %", "−6 %", "0 %"; in English without the space."""
    v, p = int(round(x * 100)), "%" if lang == "en" else " %"
    return "0" + p if v == 0 else f"{v:+d}{p}".replace("-", "−")


def oznake_poziva(calls, now=None, delay_s=0, rezultat=False, lang="hr"):
    """Chart markers for the first clean call of each account: [(ts, "call", 1, "@handle" | "Telegram: name")],
    oldest first. now / delay_s: a public page never marks a call younger than delay_s.
    21.12. (provjera): rezultat=True adds what happened after the post to the label of a call that is marked clean,
    is older than 24 hours and has both values measured: "@handle: 1 h +4 %, 24 h −6 %". A label longer than
    OZNAKA_MAX keeps the handle alone. Rows without a clean mark (the unfiltered fallback rows of a page without a
    snapshot) never carry a result. The result is given only for the calls the influencer's card counts
    (ui/kolstats.CLEAN): the account's first call on the token (`prvi` of the snapshot) at or over the market cap floor."""
    from ui.kolstats import FLOOR
    P = _P()
    cut = (now - delay_s) if now is not None and delay_s else None
    zrelo = (time.time() if now is None else now) - 86400
    seen, out = set(), []
    for c in sorted((c for c in calls or () if c and c.get("ts")), key=lambda c: c["ts"]):
        who = (c.get("who") or "").strip()
        if not who or not c.get("clean", 1) or P.BAD.search(who) or (cut is not None and c["ts"] > cut):
            continue
        key = (c.get("kind"), who.lower())
        if key in seen:
            continue
        seen.add(key)
        lab = ("@" if c.get("kind") == "x" else "Telegram: ") + who
        broji = c.get("clean") and c.get("prvi") and (c.get("mcap0") is None or c["mcap0"] >= FLOOR)
        if rezultat and broji and c["ts"] <= zrelo and c.get("r1h") is not None and c.get("r24h") is not None:
            try:
                dugo = f"{lab}: 1 h {_pomak(c['r1h'], lang)}, 24 h {_pomak(c['r24h'], lang)}"
                lab = dugo if len(dugo) <= OZNAKA_MAX else lab
            except (TypeError, ValueError, OverflowError):
                pass
        out.append((int(c["ts"]), "call", 1, lab))
    return out


def nota_poziva(marks, lang):
    """The chart note sentence for call results (ui/provjeraui): only when a marker carries one, else ""."""
    if not any(m[1] == "call" and ": 1 h " in (m[3] or "") for m in marks or ()):
        return ""
    try:
        from ui import provjeraui
        return provjeraui.nota_poziva(lang)
    except Exception:  # noqa: BLE001
        return ""


def oznake_kupnji(mint, now=None, delay_s=0, dana=180, korak=86400, paths=None):
    """Chart markers for the wallets we track: [(start of the day / hour, "buy", number of wallets that bought, "")],
    oldest first, from the trade tables wallets/potoken reads (read-only, the same rows as the Wallets block), ending
    delay_s ago. Counts only: never an address. [] without the tables, without rows or on any failure."""
    try:
        from wallets import potoken
        p = dict(potoken.putovi(), **(paths or {}))
        con = potoken._ro(p.get("hype"))
        if con is None:
            return []
        try:
            tabs = [(tab, False) for tab in ("chain_trades", "chain_trades_dugo") if potoken._tablica(con, tab)]
            kraj = int((time.time() if now is None else now) - (delay_s or 0))
            rows = potoken._trades(con, tabs, mint, kraj - dana * 86400, kraj) if tabs else []
        finally:
            con.close()
        by = {}
        for ts, w, side, _a in rows:
            if side == "buy":
                by.setdefault(ts // korak * korak, set()).add(w)
        return [(t, "buy", len(ws), "") for t, ws in sorted(by.items())]
    except Exception as e:  # noqa: BLE001 - the chart is then drawn without them
        print(f"oznake {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return []


def _B():
    from ui import bogatije
    return bogatije


def page(slug, lang):
    """The public page of a tracked token without a top 100 page (or None: unknown slug). 9.12. (proposal 6): two
    screens, then everything else behind "More" in the same HTML (see TK above)."""
    from tokenstranice import podaci
    if not re.fullmatch(r"[a-z0-9\-]{1,40}", slug or ""):
        return None
    p, op = _read(slug=slug)
    if not p or not p.get("data"):
        return None
    d, t, P = podaci.sane(p["data"]), L[lang], _P()
    canon = p["slug"]
    mint, sym_raw = p["mint"], P._sym(p.get("symbol") or d.get("symbol"), p["mint"])
    name_raw = (p.get("name") or "").strip()
    if not name_raw or P.BAD.search(name_raw):
        name_raw = sym_raw
    sym, name = esc(sym_raw), esc(name_raw)
    nw = d.get("now") or {}
    rg = d.get("range") or {}
    cs = (d.get("calls") or {}).get("stats") or {}
    enough = bool(p.get("enough"))
    # 7.12. (audit): "tracked since" = the earliest daily candle the page shows (its chart), else no such sentence
    first = min((int(x[0]) for x in (d.get("hist") or {}).get("px") or [] if x and x[0]), default=None)
    try:   # 8.12.: "a Solana meme coin" only with evidence that it is one (kvaliteta/vrata), else "a Solana token"
        from kvaliteta import vrata
        is_meme = vrata.je_meme({"mint": mint, "symbol": sym_raw, "name": name_raw})
    except Exception:  # noqa: BLE001
        is_meme = False
    # 8.12. (zapis/): every number below is the view's ONE value per field (podaci.liq_view: the stored record first);
    # a token with only a fully diluted value says so and is never given a "market cap". 9.12.: each one is printed
    # once on the first screen, in its card (the lead no longer repeats them)
    mc_txt, fdv_only = _mc(nw, lang)
    vol_txt = _vol(nw, lang)
    lead = t["lead" if is_meme else "lead_n"].format(name=name, since=t["since"].format(d=_day(first)) if first else "")
    note = ""
    frozen = None if p.get("active") else (p.get("out_ts") or p.get("updated") or d.get("ts"))
    if not p.get("active"):
        note += f"<div class=tpnote>{t['frozen'].get(p.get('out_why') or 'out', t['frozen']['out']).format(d=_day(p.get('out_ts')))}</div>"
    if not enough:
        note += f"<div class=tpnote>{t['thin'].format(n=d.get('days') or 0, m=podaci.ENOUGH_DAYS)}</div>"
    znote = zdravlje_nota(mint, lang)   # 23.12.: what we saw, first on the page; the address and indexing stay
    note = znote + note
    c24 = nw.get("chg24")
    chg = (f"<b class={'pos' if c24 > 0 else 'neg'}>{P._loc(f'{c24:+.1f}', lang)}%</b>" if c24 is not None else "<b>–</b>")
    lk = podaci.liq_kind(nw)     # 7.12. (audit coin-1): the one liquidity of the page, named by what it covers
    labs = (t["cards"][0], t["card_fdv"] if fdv_only else t["cards"][1], t["cards"][2], t["card_liq"][lk],
            _vol_lab(t, lk, nw.get("vol24_kind") or lk))
    # 9.12.: the category card moved into "More" (its row in the statistics)
    cards = "".join(f"<div class=card>{v if v.startswith('<b') else f'<b>{v}</b>'}<span>{lab}</span></div>"
                    for v, lab in zip((P._price(nw.get("price"), lang), mc_txt, chg, _liq(nw, lang), vol_txt), labs))
    calls_ans = (t["faq_calls"].format(n=cs["n"], sym=sym, up=_sh(cs.get("up1h"), lang)) if cs.get("n")
                 else t["faq_nocalls"].format(sym=sym))
    rng_ans = (t["faq_rng"].format(sym=sym, med=_pc(rg.get("med"), lang, 1), n=rg.get("n")) if rg else t["faq_norng"])
    faq = [(q.format(sym=sym), a.format(name=name, mint=esc(mint), calls=calls_ans, rng=rng_ans)) for q, a in t["faq"]]
    # 3.12. (SEO): the chart, rug check at a glance, a summary from the numbers, the calls on a timeline, who called it,
    # a rug question answered with our measurement, the data's date and links to the tools. 9.12.: the chart is the
    # ONE chart (ui/graf.py) with volume, the range band and the call and wallet markers. Everything from the snapshot
    # this page already read, the range's own file and the wallet block's trade table: no network.
    from ui import bogatije as B
    bt = B.T[lang]
    hist = d.get("hist") or {}
    px = [tuple(x) for x in hist.get("px") or []]
    clist = [c for c in (d.get("calls") or {}).get("list") or [] if c.get("who") and not P.BAD.search(c["who"])]
    rsp = {} if znote else raspon_info(mint, lang)   # no range beside the health notice, as on the app page
    # 21.12. (provjera): "" while the owner's switch is off. Call results on the markers only on a page that has
    # the block, so the switch changes exactly the pages of the owner's list (run_prijekupnje.py popis)
    poc = pocetak_html(mint, lang)
    rez = bool(poc)
    marks = sorted(oznake_poziva(clist, time.time(), podaci.PUBLIC_DELAY_S, rezultat=rez, lang=lang)
                   + oznake_kupnji(mint, delay_s=podaci.PUBLIC_DELAY_S), key=lambda x: x[0])
    # 14.12. (credit): a snapshot that carries daily volume holds GeckoTerminal daily candles (tokenstranice/podaci.
    # daily_raw: only the candle tables bring volume; a day without a candle is our own snapshot of the list price)
    ichart = B.chart("t", sym_raw, {"px": px, "vol": [tuple(x) for x in hist.get("vol") or []],
                                    "band": rsp.get("band"), "marks": marks, "gt": bool(hist.get("vol")),
                                    "note_calls": nota_poziva(marks, lang) if rez else ""}, lang)
    ho = d.get("holders") or {}
    rc = ho.get("rc") or {}
    a = {}
    if rc:
        if rc.get("top10") is not None:
            a["topHoldersPercentage"] = rc["top10"] * (100 if rc["top10"] <= 1 else 1)
        if rc.get("dev_pct") is not None:
            a["devBalancePercentage"] = rc["dev_pct"]
    # 7.12. (audit coin-7, coin-10, coin-1): the rug check reads the page's one authority answer, its one holder count
    # and its one liquidity; the liquidity-to-market-cap check is not judged from one pool of possibly many
    au = podaci.authority(ho)
    hi = podaci.holder_info(ho, top=bool(d.get("top")))
    try:
        checks = B.rug_checks({"a": a, "liq": nw.get("liq"), "mcap": nw.get("mcap"), "holders": hi["n"]}, lang,
                              [B.lp_check(rc.get("lp_locked"), lang)] if rc else (), auth=au,
                              skip=() if lk == "all" or nw.get("liq_agree") else ("ratio",))
    except Exception:  # noqa: BLE001 - the page never breaks for an extra
        checks = []
    checks = [c for c in checks if c]
    flag = p.get("out_ts") if p.get("out_why") == "rug" and p.get("out_ts") else None
    sh = ho.get("shares") or {}
    segs = [(t["cls"][k], v, P.TP_COL[k]) for k, v in sorted(sh.items(), key=lambda kv: -kv[1]) if k in t["cls"]]
    rug = B.rug_card(checks, lang, segs, bt["hold_h"] if segs else "", flag_ts=flag,
                     checked_ts=rc.get("ts") or ho.get("ts"))
    rug = bez_pohvale(rug, lang) if znote else rug
    # the holder trend sentence quotes a holder count: with a stored record only the history of the page's own count
    summary = B.coin_summary(sym, px, _hold_pts(d) if "zapis" in nw else ho.get("hist") or [], cs,
                             {"checks": [] if znote else checks, "flag": flag}, lang)
    scat = B.scatter("t", [{"ts": c["ts"], "r24h": c.get("r24h"), "r1h": c.get("r1h"),
                            "sym": ("@" if c.get("kind") == "x" else "Telegram: ") + c["who"]} for c in clist], lang)
    known = P.known_handles()
    cnt = {}
    for c in clist:
        hh = known.get(c["who"].lower()) if c.get("kind") == "x" else None
        if hh:
            cnt[hh] = cnt.get(hh, 0) + 1
    inf_chips = B.chips(bt["inf_h"].format(sym=sym), [(f"{t['infl']}{hh}", bt["inf_chip"].format(h=esc(hh), k=k))
                                                       for hh, k in sorted(cnt.items(), key=lambda kv: -kv[1])[:12]])
    names = list(dict.fromkeys(f"@{esc(c['who'])}" if c.get("kind") == "x" else f"Telegram {esc(c['who'])}" for c in clist))
    faq[1:2] = [B.who_qa(sym, cs, names, lang) or faq[1]]
    for extra in (B.rug_qa(sym, checks if (a or any(au.values())) and not znote else [], lang, flag, meme=is_meme),
                  B.move_qa(sym, px, lang)):
        if extra:
            faq.append(extra)
    faq_html, faq_ld = B.faq(faq, t["faq_h"].format(sym=sym))
    upd = p.get("updated") or d.get("ts")
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    title = t["title"].format(sym=sym_raw)
    jsonld = faq_ld + (B._ld({"@context": "https://schema.org", "@type": "WebPage", "name": title,
                              "url": f"{base}{t['prof']}{canon}", "dateModified": B.iso(upd)}) if upd else "")
    rug_link = (("/rug-check" if lang == "en" else "/hr/provjera"), bt["next"][1][1])
    # 9.12. (review): the trend is measured on the chart's closes, as its 30 d tab measures it (one number per screen)
    verdict, reasons = presuda(lang, rsp, {"30d": promjena(px, 30), "7d": promjena(px, 7)}, cs, checks, flag, d.get("m"))
    stats = stats_html(d, lang, frozen)
    grad = graduation_html(mint, lang)
    poc_t = pocetak_plocica(mint, lang) if poc else ("", "")
    more = vise_html(lang, (f"<p class=rq-sum>{summary}</p>" if summary else "")
                     + (f"<div id=rug>{rug}</div>" if rug else "") + grad + poc + stats
                     + ("" if frozen or znote else interpret_html(d, lang) + opinion_html(op, d, lang))
                     + f"{calls_html(d, lang)}{scat}{inf_chips}{holders_html(d, lang)}{insiders_html(d, lang)}"
                     f"{lock_html(d, lang)}{feedback_public(mint, lang)}{_addr(mint, lang)}{faq_html}"
                     f"<p class=mut style='font-size:13px;margin-top:24px'>"
                     f"{t['upd'].format(d=time.strftime('%Y-%m-%d %H:%M', time.gmtime(p.get('updated') or d.get('ts') or 0)))}</p>",
                     (("sum",) if summary else ()) + (("safety",) if rug else ()) + (("grad",) if grad else ())
                     + (("pocetak",) if poc else ()) + (("stats",) if stats else ()) + ("calls", "holders", "faq", "src"))
    body = (f"<style>{CSS}{TK_CSS}</style><section class=ph1><div class=crumb><a href={t['lb']}>{t['back']}</a></div>"
            f"<h1>{t['h1'].format(name=name, sym=sym) if name_raw.lower().lstrip('$') != sym_raw.lower().lstrip('$') else sym} "
            f"<span class=mut style='font-weight:500;font-size:.5em'>{t['sub']}</span></h1>"
            f"<p class=lead>{lead}</p>{B.updated(upd, lang)}</section>{note}"
            f"<div class=cards>{cards}</div>{pad_note(nw, hi, lang)}{'' if znote else presuda_html(verdict, reasons)}{ichart}"
            + plocice_html(poc_t[0], rsp.get("tile"), novcanici_html(mint, lang, sym=sym_raw),
                           sigurnost_html(checks, lang, flag, oprez=bool(znote)), poc_t[1])
            + more + f"{_similar(p, lang)}{B.next_links(lang, rug_link)}" + B.assets() + _graf_assets(ichart) + TK_JS)
    same = name_raw.lower().lstrip("$") == sym_raw.lower().lstrip("$")
    desc = t["desc_fdv" if fdv_only else "desc"].format(
        ns=sym_raw if same else f"{name_raw} ({sym_raw})", mc=mc_txt, rng=_pc(rg.get("med"), lang, 1) if rg else "–",
        n=cs.get("n") or 0)
    return P._shell(lang, title, desc, f"/coin/{canon}", f"/hr/coin/{canon}", body, jsonld=jsonld,
                    noindex=not enough or slug != canon)


def _graf_assets(chart):
    """ui/graf.py's one style + script, once, on a page that has its chart."""
    if not chart:
        return ""
    from ui import graf
    return graf.assets()


# ---------- the ONE range at the top of the page (raspon/, 8.12., prijedlog 5) ------------------------------------------
# Shown under the price on the public page (EN, HR) and in the app: the declared range of raspon/, four numbers (how
# wide, how long, how many full moves from the low to the high, how many of the token's earlier ranges broke down) and
# two or three sentences. Never shown for a token we cannot measure yet (malo, ceka), one out of tracking (izvan) or
# without a row; a stale reading never says "in a range" (the public page leaves the block out, the app says the data
# are not fresh). No threshold, window or formula in any word of it.
RASPON_T = {
    "en": dict(u="In a range · at {p} of its height", ispod="In a range · below its low",
               iznad="In a range · above its high", nema="Not in a range", dno="low", vrh="high",
               k=("Width", "Lasting", "Full moves from low to high", "Earlier ranges that broke down"),
               k_nema=("Width of the last one", "It lasted", "Full moves from low to high",
                       "Earlier ranges that broke down"),
               of="{k} of {n}", none="none ended yet", staro="The range data are not fresh (last computed {t}).",
               staro0="The range data are not fresh.",
               smjer={(True, "dolje"): "The range is moving down: this one sits lower than the previous one, which "
                                       "ran from {lo} to {hi}.",
                      (True, "gore"): "The range is moving up: this one sits higher than the previous one, which ran "
                                      "from {lo} to {hi}.",
                      (True, "isto"): "The range is holding its level: the previous one ran from {lo} to {hi}.",
                      (False, "dolje"): "The ranges are moving down: the last one sat lower than the one before it "
                                        "(from {lo} to {hi}).",
                      (False, "gore"): "The ranges are moving up: the last one sat higher than the one before it "
                                       "(from {lo} to {hi}).",
                      (False, "isto"): "The ranges are holding their level: the last one sat at the level of the one "
                                       "before it (from {lo} to {hi})."}),
    "hr": dict(u="U rasponu · na {p} visine", ispod="U rasponu · ispod dna", iznad="U rasponu · iznad vrha",
               nema="Nije u rasponu", dno="dno", vrh="vrh",
               k=("Širina", "Traje", "Punih hodova od dna do vrha", "Ranijih raspona puklo dolje"),
               k_nema=("Širina zadnjeg", "Trajao je", "Punih hodova od dna do vrha", "Ranijih raspona puklo dolje"),
               of="{k} od {n}", none="nijedan završen", staro="Podaci o rasponu nisu svježi (zadnji izračun {t}).",
               staro0="Podaci o rasponu nisu svježi.",
               smjer={(True, "dolje"): "Raspon se spušta: ovaj je niži od prethodnog, koji je bio od {lo} do {hi}.",
                      (True, "gore"): "Raspon se penje: ovaj je viši od prethodnog, koji je bio od {lo} do {hi}.",
                      (True, "isto"): "Raspon drži istu razinu: prethodni je bio od {lo} do {hi}.",
                      (False, "dolje"): "Rasponi se spuštaju: zadnji je bio niži od onog prije njega (od {lo} do {hi}).",
                      (False, "gore"): "Rasponi se penju: zadnji je bio viši od onog prije njega (od {lo} do {hi}).",
                      (False, "isto"): "Rasponi drže istu razinu: zadnji je bio na razini onog prije njega (od {lo} do "
                                       "{hi})."}),
}
RASPON_SKRIVEN = ("malo", "ceka", "izvan")
RASPON_CSS = (".rsp{border:1px solid var(--line);border-radius:18px;padding:16px 18px;margin:0 0 22px;background:#fff}"
              ".rsp-t{font-size:20px;font-weight:700;letter-spacing:-.01em;margin:0 0 10px}"
              ".rsp-bar{position:relative;height:10px;border-radius:8px;background:var(--soft);margin:14px 0 6px}"
              ".rsp-bar i{position:absolute;top:-4px;width:4px;height:18px;margin-left:-2px;border-radius:3px;"
              "background:var(--fg)}"
              ".rsp-lh{display:flex;justify-content:space-between;gap:10px;font-size:13px;color:var(--mut)}"
              ".rsp-k{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:14px 0 4px}"
              ".rsp-k div{border:1px solid var(--line);border-radius:14px;padding:10px 12px;min-width:0}"
              ".rsp-k b{display:block;font-size:18px;font-weight:700;overflow-wrap:anywhere}"
              ".rsp-k span{display:block;font-size:12.5px;color:var(--mut);line-height:1.3;margin-top:2px}"
              ".rsp p{margin:8px 0 0;line-height:1.5}.rsp p.rsp-m{color:var(--mut);margin:0}"
              "@media(max-width:700px){.rsp-k{grid-template-columns:1fr 1fr}}"
              ".rsp-app{margin:18px 0 22px}.rsp-en{display:none}html[lang=en] .rsp-app .rsp-en{display:block}"
              "html[lang=en] .rsp-app .rsp-hr{display:none}")


def _raspon_kad(ts, lang):
    t = time.gmtime(ts)
    from raspon import recenice
    return f"{recenice.datum(ts, lang)} {t.tm_hour:02d}:{t.tm_min:02d} UTC"


def _raspon_smjer(r, pov, lang):
    """The third sentence: where the range is heading (tokenstranice/podaci.smjer), "" without an earlier range."""
    from raspon import recenice
    from tokenstranice import podaci
    s = podaci.smjer(r, pov)
    if not s:
        return ""
    p = s["prije"]
    return RASPON_T[lang]["smjer"][(s["zivi"], s["kamo"])].format(lo=recenice.cijena(p["dno"], lang),
                                                                  hi=recenice.cijena(p["vrh"], lang))


def _raspon_dijelovi(r, pov, lang):
    """The block's parts in one language for a row with status raspon or nema, None for any other:
    {"title", "bar", "k" (the four tiles), "sent" (raspon/'s own sentences, at most two), "smjer" (the third)}."""
    from raspon import recenice
    t, st = RASPON_T[lang], r.get("status")
    pov_ = r.get("povijest") or {}
    n, k = int(pov_.get("zavrseno") or 0), int(pov_.get("dolje") or 0)
    puklo = t["of"].format(k=k, n=n) if n else t["none"]
    bar, tiles = "", None
    if st == "raspon" and r.get("u_rasponu") and r.get("dno") and r.get("vrh"):
        pol = r.get("polozaj")
        if pol is None:
            return None
        title = t["ispod"] if pol < 0 else t["iznad"] if pol > 1 else t["u"].format(p=recenice.posto(pol, lang))
        x = min(1.0, max(0.0, float(pol))) * 100
        bar = (f"<div class=rsp-bar aria-hidden=true><i style='left:{x:.1f}%'></i></div><div class=rsp-lh>"
               f"<span>{t['dno']} {esc(recenice.cijena(r['dno'], lang))}</span>"
               f"<span>{t['vrh']} {esc(recenice.cijena(r['vrh'], lang))}</span></div>")
        tiles = (t["k"], (recenice.posto(r["sirina"], lang), recenice.trajanje(r.get("traje_s"), lang),
                          str(int(r.get("hodova") or 0)), puklo))
    elif st == "nema":
        title = t["nema"]
        z = r.get("zadnji")
        if z and z.get("dno") and z.get("vrh") and z.get("do_ts") and z.get("od_ts") is not None:
            tiles = (t["k_nema"], (recenice.posto(z["vrh"] / z["dno"] - 1, lang),
                                   recenice.trajanje(z["do_ts"] - z["od_ts"], lang), str(int(z.get("hodova") or 0)),
                                   puklo))
    else:
        return None
    k_html = ("<div class=rsp-k>" + "".join(f"<div><b>{esc(v)}</b><span>{esc(lab)}</span></div>"
                                            for lab, v in zip(*tiles)) + "</div>") if tiles else ""
    sent = [x for x in ((r.get("recenice") or {}).get(lang) or [])[:2] if x]
    return {"title": title, "bar": bar, "k": k_html, "sent": sent, "smjer": _raspon_smjer(r, pov, lang)}


def _raspon_body(r, pov, lang):
    """The block's inner HTML in one language for a row with status raspon or nema ("" for any other)."""
    d = _raspon_dijelovi(r, pov, lang)
    if not d:
        return ""
    return (f"<div class=rsp-t>{esc(d['title'])}</div>{d['bar']}{d['k']}"
            + "".join(f"<p>{esc(s)}</p>" for s in d["sent"] + [d["smjer"]] if s))


def raspon_html(mint, lang="en", app=False, now=None, path=None):
    """The range block of a token page ("" when it is not shown; see RASPON_T above). app=True: the app's token page,
    which also says when the data are stale, in Croatian with its English next to it (the app is written in Croatian
    and translated on the way out; these sentences come in both languages from raspon/, so the block carries both and
    the page language picks one, without a translation call). Never raises."""
    try:
        from tokenstranice import podaci
        r = podaci.raspon_of(mint, now, path)
        if not r or r.get("status") in RASPON_SKRIVEN:
            return ""
        if r.get("status") not in ("raspon", "nema"):     # zastarjelo (or anything unknown): never "in a range"
            if not app:
                return ""
            ts = r.get("izracun_ts")

            def staro(j):
                t = RASPON_T[j]
                return f"<p class=rsp-m>{esc(t['staro'].format(t=_raspon_kad(ts, j)) if ts else t['staro0'])}</p>"
            return (f"<style>{RASPON_CSS}</style><section class='rsp rsp-app' id=raspon>"
                    f"<div class=rsp-hr lang=hr translate=no>{staro('hr')}</div>"
                    f"<div class=rsp-en lang=en translate=no>{staro('en')}</div></section>")
        pov = podaci.povijest_of(mint, path)
        if app:
            # 28.12.: "the tokens we follow" are the 20 now; this record is that of the wide set, in the app called the tokens we measure
            hr = _raspon_body(r, pov, "hr").replace("svih praćenih tokena", "svih tokena koje mjerimo")
            en = _raspon_body(r, pov, "en").replace("across all tracked tokens", "across all the tokens we measure")
            if not hr:
                return ""
            return (f"<style>{RASPON_CSS}</style><section class='rsp rsp-app' id=raspon>"
                    f"<div class=rsp-hr lang=hr translate=no>{hr}</div>"
                    f"<div class=rsp-en lang=en translate=no>{en}</div></section>")
        body = _raspon_body(r, pov, lang)
        return f"<style>{RASPON_CSS}</style><section class=rsp id=raspon>{body}</section>" if body else ""
    except Exception as e:  # noqa: BLE001 - the page never breaks over the range
        print(f"raspon {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


# ---------- the block "Novčanici koje pratimo" (wallets/potoken; 8.12., prijedlog 8) ------------------------------------
# Under the chart of the public page (EN, HR) and in the app's wallet block: one sentence with the result, then a tile
# per fact that has data: who of the wallets we track bought and sold (24 h only in the app: fresh activity is the
# members' live signal, the public page counts up to 24 hours ago), how many traded the token, the net amount they
# bought (only once the webhook stores token amounts), buys near the low of the range the token was in AT the buy,
# and large holders' sends to an exchange. A fact without data has no tile (never a 0), no fact = no block (the page
# is as before). Counts and dates only: never an address, a window length that is not real ("od <datum>" when we hold
# fewer days), a threshold or a formula.
NOV_T = {
    "en": dict(h="Wallets we track", od="since {d}", d7="7 days", d30="30 days", h24="24\u00a0h",
               kupili="Bought (wallets)", prodali="Sold (wallets)", trgovali="Traded it (wallets)",
               tok="Net bought", tok_p="Net sold", dno="Buys near the range low",
               burze="Large holders' sends to an exchange",
               novc={1: "{n} wallet", 2: "{n} wallets"}, zadnje="last {d}",
               vise_k="More of the wallets we track bought this token than sold it ({p}).",
               vise_p="More of the wallets we track sold this token than bought it ({p}).",
               isto="As many of the wallets we track bought this token as sold it ({p}).",
               samo={1: "{n} of the wallets we track traded this token ({p}).",
                     2: "{n} of the wallets we track traded this token ({p}).",
                     5: "{n} of the wallets we track traded this token ({p})."},
               samo1="One of the wallets we track traded this token ({p}).",
               slali="A large holder sent part of the supply to an exchange ({p}).",
               slali_vise="Large holders sent part of the supply to an exchange ({p}).",
               dno_r="Some of their buys came while the price sat near the low of the range the token was in then.",
               note="Only the wallets we track, not every buyer of the token; no wallet address is shown.",
               note_app="Only the wallets we track, not every buyer of the token.",
               kasni="Shown here with a 24-hour delay.", vrijedi="≈ {v}"),
    "hr": dict(h="Novčanici koje pratimo", od="od {d}", d7="7 dana", d30="30 dana", h24="24\u00a0h",
               kupili="Kupili (novčanika)", prodali="Prodali (novčanika)", trgovali="Trgovali tokenom (novčanika)",
               tok="Neto kupili", tok_p="Neto prodali", dno="Kupnje pri dnu raspona",
               burze="Slanja velikih holdera na burzu",
               novc={1: "{n} novčanik", 2: "{n} novčanika", 5: "{n} novčanika"}, zadnje="zadnje {d}",
               vise_k="Ovaj token kupilo je više novčanika koje pratimo nego što ih je prodalo ({p}).",
               vise_p="Ovaj token prodalo je više novčanika koje pratimo nego što ih je kupilo ({p}).",
               isto="Ovaj token kupilo je jednako novčanika koje pratimo koliko ih je prodalo ({p}).",
               samo={1: "Ovim tokenom trgovao je {n} novčanik koji pratimo ({p}).",
                     2: "Ovim tokenom trgovala su {n} novčanika koja pratimo ({p}).",
                     5: "Ovim tokenom trgovalo je {n} novčanika koje pratimo ({p})."},
               samo1="Ovim tokenom trgovao je jedan novčanik koji pratimo ({p}).",
               slali="Veliki holder poslao je dio ponude na burzu ({p}).",
               slali_vise="Veliki holderi poslali su dio ponude na burzu ({p}).",
               dno_r="Dio njihovih kupnji bio je dok je cijena bila pri dnu raspona u kojem je token tada bio.",
               note="Samo novčanici koje pratimo, ne svi kupci tokena; adrese novčanika ne prikazujemo.",
               note_app="Samo novčanici koje pratimo, ne svi kupci tokena.",
               kasni="Ovdje s odgodom od 24 sata.", vrijedi="≈ {v}"),
}
NOV_CSS = (".nvb{border:1px solid var(--line);border-radius:18px;padding:16px 18px;margin:18px 0 22px;"
           "background:var(--card,#fff)}.nvb h2,.nvb .nvb-t{font-size:20px;font-weight:700;margin:0 0 8px}"
           ".nvb p{margin:6px 0 0;line-height:1.5}.nvb p.nvb-m{color:var(--mut);font-size:13.5px;margin-top:10px}"
           ".nvb-k{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:12px 0 4px}"
           ".nvb-k div{border:1px solid var(--line);border-radius:14px;padding:10px 12px;min-width:0}"
           ".nvb-k b{display:block;font-size:18px;font-weight:700;overflow-wrap:anywhere}"
           ".nvb-k span{display:block;font-size:12.5px;color:var(--mut);line-height:1.3;margin-top:2px}"
           ".nvb-k i{display:block;font-style:normal;font-size:12.5px;color:var(--mut);margin-top:2px}"
           "@media(max-width:700px){.nvb-k{grid-template-columns:1fr 1fr}}"
           ".nvb-app{margin:4px 0 14px}.nvb-en{display:none}html[lang=en] .nvb-app .nvb-en{display:block}"
           "html[lang=en] .nvb-app .nvb-hr{display:none}")


def _nv_broj(x, lang, nd=0):
    s = f"{x:,.{nd}f}"
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".") if lang == "hr" else s


def _nv_kol(x, lang):
    """A signed token amount, short: +1,2 M / −850 k / +1.234 (HR); +1.2M / −850k / +1,234 (EN)."""
    sign = "+" if x > 0 else "−" if x < 0 else ""
    v = abs(float(x))
    sp = " " if lang == "hr" else ""
    for div, suf in ((1e9, "B" if lang == "en" else "mlrd."), (1e6, "M"), (1e3, "k")):
        if v >= div * 10 or (div > 1e3 and v >= div):
            w = v / div
            return f"{sign}{_nv_broj(w, lang, 1 if w < 100 else 0)}{sp}{suf}"
    return f"{sign}{_nv_broj(v, lang, 0 if v >= 100 else 2)}"


def _nv_oblik(n, lang):
    """The plural form key of a count: 1 / 2 / 5 (HR: 1, 21, 31 / 2-4, 22-24 / 5-20, 25-30; EN: 1 / 2)."""
    if lang == "en":
        return 1 if n == 1 else 2
    return 1 if n % 10 == 1 and n % 100 != 11 else 2 if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else 5


def _nv_novc(n, lang):
    forms = NOV_T[lang]["novc"]
    if lang == "en":
        return forms[_nv_oblik(n, lang)].format(n=n)
    return forms[_nv_oblik(n, lang)].format(n=_nv_broj(n, lang))


def _nv_body(a, lang, sym=None, delay=False):
    """The block's inner HTML in one language for a potoken answer ("" when no part of it has data): at most two
    sentences (the direction of the week, then an exchange send or buys near the range low), a tile per fact."""
    from raspon import recenice
    t = NOV_T[lang]

    def per(full, od, dana):
        """The words for a window: "7 dana" when we hold all of it, else "od <datum>" (the data really start there)."""
        return (t["d7"] if dana == 7 else t["d30"]) if full else t["od"].format(d=recenice.datum(od, lang))
    tiles, first, second = [], [], []
    d7, h24, dugo, tok, dno, bz = (a.get(k) for k in ("d7", "h24", "dugo", "tok", "dno", "burze"))
    if h24 and not delay:
        for k, lab in (("kupilo", "kupili"), ("prodalo", "prodali")):
            if h24.get(k):
                tiles.append((_nv_broj(h24[k], lang), f"{t[lab]}, {t['h24']}", ""))
    if d7:
        p7 = per(d7.get("puni"), d7["od_ts"], 7)
        for k, lab in (("kupilo", "kupili"), ("prodalo", "prodali")):
            if d7.get(k):
                tiles.append((_nv_broj(d7[k], lang), f"{t[lab]}, {p7}", ""))
        kk, pp = d7.get("kupilo") or 0, d7.get("prodalo") or 0
        first.append(t["vise_k" if kk > pp else "vise_p" if pp > kk else "isto"].format(p=p7))
    if dugo and dugo.get("novcanika"):
        pl = per(dugo.get("puni"), dugo["od_ts"], 30)
        tiles.append((_nv_broj(dugo["novcanika"], lang), f"{t['trgovali']}, {pl}", ""))
        if not d7:
            n = dugo["novcanika"]
            first.append(t["samo1"].format(p=pl) if n == 1
                         else t["samo"][_nv_oblik(n, lang)].format(n=_nv_broj(n, lang), p=pl))
    if tok and tok.get("kolicina"):   # bought minus sold, as an amount of the token: "Neto kupili" or "Neto prodali"
        kol = float(tok["kolicina"])
        val = _nv_kol(abs(kol), lang).lstrip("+") + (f" {esc(sym)}" if sym else "")
        sub = ""
        if tok.get("usd"):   # the page's own dollar format; the record is imported by tokenstranice/podaci alone
            sub = t["vrijedi"].format(v=_P()._usd(abs(tok["usd"]), lang))
        tiles.append((val, f"{t['tok' if kol > 0 else 'tok_p']}, {per(tok.get('puni'), tok['od_ts'], 7)}", sub))
    if bz and bz.get("slanja"):
        parts = [", ".join(esc(x) for x in (bz.get("burze") or [])[:3]),
                 t["zadnje"].format(d=recenice.datum(bz["zadnje_ts"], lang)) if bz.get("zadnje_ts") else ""]
        pb = per(bz.get("puni", True), bz.get("od_ts"), 7)
        tiles.append((_nv_broj(bz["slanja"], lang), f"{t['burze']}, {pb}", ", ".join(x for x in parts if x)))
        second.append(t["slali_vise" if (bz.get("posiljatelja") or 0) > 1 else "slali"].format(p=pb))
    if dno and dno.get("kupnji"):
        tiles.append((_nv_broj(dno["kupnji"], lang), f"{t['dno']}, {per(dno.get('puni'), dno['od_ts'], 30)}",
                      _nv_novc(dno["novcanika"], lang) if dno.get("novcanika") else ""))
        second.append(t["dno_r"])
    sent = (first + second)[:2]
    if not tiles and not sent:
        return ""
    k_html = ("<div class=nvb-k>" + "".join(f"<div><b>{v}</b><span>{esc(lab)}</span>" + (f"<i>{sub}</i>" if sub else "")
                                            + "</div>" for v, lab, sub in tiles) + "</div>") if tiles else ""
    # 9.12. (review): the app lists the registry's wallets with their short address right under the block, so its note
    # does not say "no address is shown"; the public page (always delayed) never shows one
    note = (t["note"] + " " + t["kasni"]) if delay else t["note_app"]
    return "".join(f"<p>{esc(x)}</p>" for x in sent) + k_html + f"<p class=nvb-m>{esc(note)}</p>"


def novcanici_html(mint, lang="en", app=False, sym=None, now=None, paths=None, data=None):
    """The wallet block of a token page ("" when there is nothing to show; see NOV_T above). Public pages read the
    data up to 24 hours ago (ui/public.PUBLIC_DELAY_S); app=True: fresh, both languages in the block (the app is
    written in Croatian and translated on the way out; these sentences come in both, so the page language picks one
    without a translation call), without its own heading (ui/pages._smart_html has it). data: a wallets/potoken answer
    already read (tests). Never raises."""
    try:
        if data is None:
            from tokenstranice import podaci
            from wallets import potoken
            data = potoken.za_token(mint, now=now, delay_s=0 if app else podaci.PUBLIC_DELAY_S, paths=paths)
        if not data:
            return ""
        if app:
            hr, en = _nv_body(data, "hr", sym), _nv_body(data, "en", sym)
            if not hr:
                return ""
            return (f"<style>{NOV_CSS}</style><div class='nvb-app' id=novcanici>"
                    f"<div class=nvb-hr lang=hr translate=no>{hr}</div>"
                    f"<div class=nvb-en lang=en translate=no>{en}</div></div>")
        body = _nv_body(data, lang, sym, delay=True)
        if not body:
            return ""
        return (f"<style>{NOV_CSS}</style><section class=nvb id=novcanici><h2 class=s>{NOV_T[lang]['h']}</h2>"
                f"{body}</section>")
    except Exception as e:  # noqa: BLE001 - the page never breaks over the wallets
        print(f"novcanici {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


# ---------- hooks for the top 100 page (ui/public.coin_page) -----------------------------------------------------------

def coin_calls(mint, lang, p=None):
    """The clean calls table of a top 100 coin from our snapshot (X and Telegram), "" before the first snapshot.
    p: the snapshot row when the caller already read it (3.12.)."""
    if p is None:
        p, _op = _read(mint=mint)
    if not p or not p.get("data"):
        return ""
    return calls_html(p["data"], lang, with_head=False)


def live_now(r, nw):
    """The "now" record of a top 100 page: the coin list row it was opened with (ui/coins: Jupiter's price, market
    cap, all-pool liquidity and volume) over the snapshot's, so the cards and the text under them read ONE liquidity
    (7.12. audit coin-1). The snapshot's one-pool reading stays next to it for liq_agree."""
    from tokenstranice import podaci
    nw = dict(nw or {})
    pool = nw.get("liq_pool") if "liq_pool" in nw else (nw.get("liq") if podaci.liq_kind(nw) == "pool" else None)
    nw.update(price=r.get("price"), mcap=r.get("mcap"), liq=r.get("liq"), vol24=r.get("vol24"),
              chg24=r.get("chg24h"), liq_kind="all", liq_pool=pool, src="jup")
    for k in ("pad", "mcap_kind", "fdv", "vol24_kind", "zapis"):
        nw.pop(k, None)
    zv = r.get("zapis_view")
    if zv:   # 8.12. (zapis/): the row went through coin_view(): its kinds, so the text under the cards names them too
        nw.update(liq_kind=zv["liq_kind"], vol24_kind=zv["vol24_kind"], zapis=1)
        if zv["liq_kind"] == "pool":
            nw["liq_pool"] = None
        if zv.get("mcap_kind") == "fdv":
            nw.update(mcap=None, mcap_kind="fdv", fdv=zv.get("fdv"))
    nw["liq_agree"] = int(podaci.liq_agree(nw.get("liq"), nw.get("liq_pool")))
    return nw


_READ = object()


def coin_view(r, lang="en", now=None, z=_READ):
    """The coin list row of a top 100 page with the token's stored record applied (zapis/; 8.12., prijedlog 10): ONE
    value for price, market cap, liquidity, 24 h volume and holders, read by every part of the page (lead, cards,
    rug check, charts, FAQ, description, the text under the cards). Without a record: the row itself, untouched, and
    the page is exactly as before. With one, a copy whose "zapis_view" says how to name the numbers:
      liq_kind, vol24_kind   "all" | "pool"          mcap_kind "fdv" + fdv: only the fully diluted value is known
      hold_kind              whose holder count it is (the list's own Jupiter count stays the live row's)
      vol0, liq0             the 24 h volume / the liquidity is a measured zero
      labels                 {card index: label} where the card's usual label would be wrong
      note                   the "as of" line for numbers the record could not give fresh ("" as a rule).
    z: the token's record when the caller already read it (ui/coins.shown reads the whole list at once; None = none)."""
    from tokenstranice import podaci
    if z is _READ:
        z = podaci.zapis_of(r.get("mint"), now)
    if not z:
        return r
    t = L[lang]
    v = podaci.liq_view({"ts": r.get("updated"), "price": r.get("price"), "mcap": r.get("mcap"), "liq": r.get("liq"),
                         "vol24": r.get("vol24"), "src": "jup", "zapis": z["now"]})
    zh = z.get("holders") or {}
    if zh.get("n") and not zh.get("staro") and zh.get("src") != "jup" and zh.get("src") in t["hold_kind"]:
        hi = {"n": zh["n"], "kind": zh["src"], "ts": zh.get("ts"), "pad": 0}
    else:   # Jupiter's count: the row the page was opened with is that count's newest reading
        hi = {"n": r.get("holders"), "kind": "jup", "ts": r.get("updated"), "pad": int(bool(zh.get("n") and zh.get("staro")))}
    fdv_only = v.get("mcap_kind") == "fdv"
    labels = {}
    if fdv_only:
        labels[1] = t["card_fdv"]
    if hi["kind"] != "jup":
        labels[3] = t["hold_kind"][hi["kind"]]
    if v["liq_kind"] != "all":
        labels[4] = t["card_liq"][v["liq_kind"]]
    if v["vol24_kind"] != "all":
        labels[5] = _vol_lab(t, v["liq_kind"], v["vol24_kind"])
    out = dict(r, price=v.get("price"), mcap=v.get("mcap"), liq=v.get("liq"), vol24=v.get("vol24"), holders=hi["n"])
    out["zapis_view"] = {"liq_kind": v["liq_kind"], "vol24_kind": v["vol24_kind"], "mcap_kind": v.get("mcap_kind"),
                         "fdv": v.get("fdv"), "fdv_txt": _mc(v, lang)[0] if fdv_only else "", "hold_kind": hi["kind"],
                         "vol0": v.get("vol24") == 0, "liq0": v.get("liq") == 0, "labels": labels,
                         "note": pad_note(v, hi, lang)}
    return out


def clean(d):
    """A stored snapshot that is safe to print (tokenstranice/podaci.sane), for ui/public.coin_page."""
    from tokenstranice import podaci
    return podaci.sane(d)


def closes(pts, px=None):
    """[(ts, close)] without bad prints (tokenstranice/podaci.clean_closes), for ui/public.coin_page's own series."""
    from tokenstranice import podaci
    return podaci.clean_closes(pts, px=px)


def coin_auth(audit, d):
    """The top 100 page's one answer per authority: Jupiter's live flags and the snapshot's RugCheck reading."""
    from tokenstranice import podaci
    return podaci.authority((d or {}).get("holders"), jup={"mint_off": (audit or {}).get("mintAuthorityDisabled"),
                                                          "freeze_off": (audit or {}).get("freezeAuthorityDisabled")})


def frozen_note(p, lang):
    """The "no longer tracked in detail" note of a top 100 page whose snapshot is frozen ("" otherwise); the page
    puts it above its cards and chart (7.12. audit coin-9: it stood under them, below a chart that ended weeks ago)."""
    if not p or p.get("active"):
        return ""
    ts = p.get("out_ts") or p.get("updated")
    return f"<style>{CSS}</style><div class=tpnote>{L[lang]['frozen_top'].format(d=_day(ts))}</div>"


def coin_extra(r, lang, p=None):
    """Statistics, interpretation, opinion, holders, insiders and feedback for a top 100 coin page ("" without a
    snapshot: the page is then exactly as before). p: the snapshot row when the caller already read it (3.12.).
    7.12. (audit): the text reads the page's own cards (live_now) and its one authority answer (the live flags);
    a frozen snapshot gives dated statistics only, without a "right now" reading or an opinion."""
    from tokenstranice import podaci
    if p is None:
        p, op = _read(mint=r["mint"])
    else:
        op = _opinion(r["mint"])
    if not p or not p.get("data"):
        return ""
    d = podaci.sane(p["data"])
    try:   # 7.12. (audit): one age on the page: the rug check's (the coin's creation date), the statistics follow it
        from ui import coinseo
        age = coinseo._age_days(r.get("created"))
    except Exception:  # noqa: BLE001
        age = None
    if age is not None and (d.get("m") or {}).get("age_d") is not None:
        at_least = False
        if r.get("created_floor"):   # 8.12. (coin-8): a floored source date is only "at least": an older own date wins
            try:
                own = float(d["m"]["age_d"])
                at_least = age >= own   # the floor decides: the row says "more than", like the rug check's age
                age = max(age, own)
            except (TypeError, ValueError):
                pass
        d = dict(d, m=dict(d["m"], age_d=round(age, 1), age_min=at_least))
    try:
        a = json.loads(r.get("audit") or "{}")
    except (TypeError, ValueError):
        a = {}
    ho = dict(d.get("holders") or {})
    if a:
        ho["jup"] = dict(ho.get("jup") or {}, mint_off=a.get("mintAuthorityDisabled"),
                         freeze_off=a.get("freezeAuthorityDisabled"))
    d = dict(d, now=live_now(r, d.get("now")), holders=ho)
    frozen = None if p.get("active") else (p.get("out_ts") or p.get("updated") or d.get("ts"))
    return (f"<style>{CSS}</style>{stats_html(d, lang, frozen)}{graduation_html(r['mint'], lang)}"
            + pocetak_html(r["mint"], lang)      # 21.12. (provjera): "" while the owner's switch is off
            + ("" if frozen else interpret_html(d, lang) + opinion_html(op, d, lang))
            + f"{holders_html(d, lang, top=True)}{insiders_html(d, lang)}{feedback_public(r['mint'], lang)}")


def urls(now=None):
    """[(path_en, path_hr, priority)]: token pages with enough data that are not in today's top 100 (those are in
    the sitemap already); frozen ones for SITEMAP_FROZEN_D days."""
    S = _ts_store()
    con = S.ro()
    if con is None:
        return []
    now = now or time.time()
    try:
        rows = con.execute("SELECT mint, slug FROM pages WHERE enough=1 AND (active=1 OR COALESCE(out_ts, 0) >= ?) "
                           "ORDER BY vol24 DESC", (int(now - SITEMAP_FROZEN_D * 86400),)).fetchall()
    except Exception:  # noqa: BLE001
        return []
    finally:
        con.close()
    try:
        top = {c["mint"] for c in _K().top()}
    except Exception:  # noqa: BLE001
        top = set()
    from ui import zatvoreno   # 25.12.: closed pages are in no sitemap
    skr = zatvoreno.closed()
    return [(f"/coin/{s}", f"/hr/coin/{s}", "0.6") for m, s in rows if s and m not in top and s not in skr]


def drop_public_cache(mint):
    """After a comment or a vote: the cached public copies of this token's page go (guests see it at the next view)."""
    p, _op = _read(mint=mint)
    slugs = {p["slug"]} if p else set()
    try:
        from ui import coins as K
        con = K._ro(K.DB)
        if con is not None:
            try:
                slugs |= {s for (s,) in con.execute("SELECT slug FROM coins WHERE mint=?", (mint,))}
            finally:
                con.close()
    except Exception:  # noqa: BLE001
        pass
    P = _P()
    with P._lock:
        for s in slugs:
            P._cache.pop(f"/coin/{s}", None)
            P._cache.pop(f"/hr/coin/{s}", None)


# ---------- the private block on /token/<address> (Croatian, fresh, no delay) -------------------------------------------

PRIV_CSS = """<style>.tps{margin:18px 0}.tps h2{font-size:20px;margin:26px 0 10px}.tps .tw{overflow-x:auto;border:1px solid
var(--line);border-radius:14px}.tps table{border-collapse:collapse;width:100%;font-size:14px}.tps th,.tps td{padding:8px
10px;text-align:left;border-bottom:1px solid var(--line);white-space:nowrap}.tps td.n,.tps th.n{text-align:right}
.tps .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}.tps .card{border:1px solid
var(--line);border-radius:14px;padding:12px}.tps .card b{display:block;font-size:20px}.tps .card span{color:var(--mut);
font-size:12px}.tps .charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}
.tps .rng{display:flex;justify-content:space-between;font-size:12px;color:var(--mut)}.tps .cbr{display:grid;
grid-template-columns:150px 1fr 70px;gap:8px;align-items:center;font-size:13px;margin:3px 0}.tps .cbr i{height:9px;
background:var(--soft);border-radius:8px;overflow:hidden;display:block}.tps .cbr em{display:block;height:100%}
.tps .cbr b{text-align:right}.tps .chips{display:flex;flex-wrap:wrap;gap:6px}.tps .chips a{border:1px solid var(--line);
border-radius:999px;padding:4px 10px;font-size:13px}.tps .pos{color:var(--good-t,#15803d)}.tps .neg{color:#dc2626}
.tps .lock{display:none}.tpfbx form{margin:6px 0}.tpfbx textarea{width:100%;box-sizing:border-box;border:1px solid
var(--line);border-radius:12px;padding:10px;font:inherit}.tpfbx button{border:1px solid var(--line);border-radius:999px;
padding:6px 14px;background:var(--card);color:var(--fg);cursor:pointer}.tpfbx button.on{background:#e0f2fe;border-color:#7dd3fc}
.tpfbx .bad{color:#dc2626}.tpfbx li.hid{opacity:.5}""" + CSS.replace("\n", "") + "</style>"

PRIV_JS = """<script>(function(){var b=document.getElementById('tp-fb');if(!b||!window.fetch)return;
function put(h){if(h!=null)b.innerHTML=h}
function load(){fetch(b.getAttribute('data-src'),{credentials:'same-origin'}).then(function(r){return r.ok?r.text():null}).then(put).catch(function(){})}
b.addEventListener('submit',function(e){var f=e.target;if(!f.classList||!f.classList.contains('tp-ajax'))return;e.preventDefault();
var fd=new FormData(f);fd.append('ajax','1');var m=/(^|; )cb_csrf=(\\w+)/.exec(document.cookie);if(m&&!fd.has('_csrf'))fd.append('_csrf',m[2]);
fetch(f.getAttribute('action'),{method:'POST',body:new URLSearchParams(fd),credentials:'same-origin'}).then(function(r){return r.ok?r.text():null}).then(put).catch(function(){})});
load();})();</script>"""


def _ours_html(d):
    """Our entry zone and trades on this token: the owner's and the admins' copy only. 25.12.: it prints a rule's
    numbers (zone, target, stop), which no user reads. Class adm-only: run_ui cuts the element out of every other copy
    on the server (ui/admstrip), it is not only hidden."""
    o = d.get("ours") or {}
    P = _P()
    out = ["<section class=adm-only><h2>Naša zona ulaza i tradeovi</h2>"]
    z = o.get("zone") or {}
    if z.get("ok"):
        out.append(f"<p>Dnevno pravilo (48 h zona): dno {P._price(z.get('lo'), 'hr')}, vrh {P._price(z.get('hi'), 'hr')}, "
                   f"ulaz ispod {P._price(z.get('s_hi'), 'hr')} (širina {_pc((z.get('width') or 0) * 100, 'hr')}).</p>")
    elif z:
        out.append(f"<p class=mut>Dnevno pravilo trenutno nema zonu: {esc(z.get('why') or 'nema podataka')}.</p>")
    tr = o.get("trades") or []
    if tr:
        out.append(_table(("Otvoreno", "Što", "Status", "Rezultat", "Razlog"), [
            (_day(x.get("ts")), esc(x.get("what")), esc(x.get("status")),
             f"<span class={_cls(x.get('ret'))}>{P._pct(x.get('ret'), True)}</span>", esc((x.get("why") or "")[:60]))
            for x in tr], 3))
    else:
        out.append("<p class=mut>Još nismo trgovali ovim tokenom.</p>")
    return "".join(out) + "</section>"


def _private_fresh(d):
    """Fresh signals (members only on the public page)."""
    i, ls = d.get("ins") or {}, d.get("lsig") or {}
    li = []
    if i.get("smart_buying_24h"):
        li.append(f"Pametni novčanici koji su ga kupili u zadnja 24 sata: <b>{i['smart_buying_24h']}</b>")
    if i.get("fresh_sig"):
        li.append(f"Svježih signala pametnog novca (24 h): <b>{i['fresh_sig']}</b>")
    if i.get("fresh_events"):
        li.append(f"Svježih skokova / poziva u analizi insajdera (24 h): <b>{i['fresh_events']}</b>")
    if ls.get("fresh"):
        li.append(f"Svježih listing signala (24 h): <b>{ls['fresh']}</b>")
    if not li:
        return ""
    return "<h2>Svježi signali</h2><ul class=tpi>" + "".join(f"<li>{x}</li>" for x in li) + "</ul>"


def _fb_initial(mint):
    fb = _fb(mint)
    return _fb_html(fb, mint, user=None, mod=False, generic=True)


def private_data(mint):
    """(page row, opinion, fresh sections) of a token with a page, or None (no page, not an address, any failure).
    28.12.: also of the few tokens only the app reads (veliki/dodatni.py), from their own database; one of them may have no public page (an
    empty row). Never raises."""
    from tokenstranice import podaci, povratne
    from veliki import dodatni
    if not povratne.MINT.fullmatch(mint or ""):
        return None
    p, op = _read(mint=mint)
    nas = dodatni.ima(mint)
    if not p and not nas:   # only tokens with a page (midcap universe + top 100): nothing is read for microcaps (owner, 15.11.)
        return None
    p = p or {}
    try:
        ctx = podaci.Ctx(paths={**podaci.default_paths(), "midcap": dodatni.db_path()} if nas else None)
        try:
            base = {"symbol": p.get("symbol"), "name": p.get("name"), "src": p.get("src")}
            d = podaci.sections(mint, ctx, 0, base=base)
        finally:
            ctx.close()
    except Exception as e:  # noqa: BLE001 - the token page stays up without this block
        print(f"tokenstranica {mint[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return None
    return p, op, d


def app_view(mint, pair=None):
    """What the app's token page (ui/pages.token) needs to print ONE value per field (8.12., zapis/, prijedlog 10):
    {"pd": private_data(mint), "nw": the page's "now" view or None, "hi": its holder count (podaci.holder_info)}.
    pd is None for a token without a page. nw is None when the token has no stored record: the page then prints what
    it always did, in the header, in "Tržište" and in the block below.
    With a record: liquidity, 24 h volume and holders come from it first (podaci.liq_view, holder_info); the price and
    the market cap are the live pair's when the page has one (the newest reading there is; `pair`: DexScreener's pair
    as ui/evidence.live_pair returns it). A pair that only knows the fully diluted value gives an FDV, never a
    market cap, and only when the record has no fresh market cap of its own. A stale record liquidity is replaced by
    the live pair's one pool. Never raises."""
    pd = private_data(mint)
    if pd is None:
        return {"pd": None, "nw": None, "hi": None}
    try:
        from tokenstranice import podaci
        d = pd[2]
        if "zapis" not in (d.get("now") or {}):
            return {"pd": pd, "nw": None, "hi": None}
        nw = podaci.liq_view(d["now"])
        pad = dict(nw.get("pad") or {})

        def num(x):
            try:
                x = float(x)
            except (TypeError, ValueError):
                return None
            return x if x > 0 else None
        pair = pair or {}
        px, mc, fdv = num(pair.get("priceUsd")), num(pair.get("marketCap")), num(pair.get("fdv"))
        liq = num((pair.get("liquidity") or {}).get("usd"))
        if px:
            nw["price"] = px
            pad.pop("price", None)
        if mc:
            nw.update(mcap=mc, mcap_kind="mc")
            nw.pop("fdv", None)
            pad.pop("mcap", None)
        elif fdv and not (nw.get("mcap") and nw.get("mcap_kind") == "mc"):
            # (a pair without a market cap does not take away the fresh one the record holds: the public page
            # prints that one, and an FDV in its place would be a second, larger number for the same token)
            nw.update(mcap=None, mcap_kind="fdv", fdv=fdv)
            pad.pop("mcap", None)
        if "liq" in pad and liq:
            nw.update(liq=liq, liq_kind="pool", liq_pool=None, liq_ts=None)
            pad.pop("liq", None)
        nw["liq_agree"] = int(podaci.liq_agree(nw.get("liq"), nw.get("liq_pool")))
        nw.pop("pad", None)
        if pad:
            nw["pad"] = pad
        return {"pd": pd, "nw": nw, "hi": podaci.holder_info(d.get("holders"), top=bool(d.get("top")))}
    except Exception as e:  # noqa: BLE001 - the page then prints what it always did
        print(f"tokenstranica {mint[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return {"pd": pd, "nw": None, "hi": None}


# 26.12. (vlasnik: „Ne treba niko znati izvor”): the sections are shared with the public coin page, which keeps every word;
# in the application the same Croatian texts lose the name of the service: {text there: text here}. 28.12.: its panel on top gives the volume of all exchanges
# together, so these smaller ones say what they count
BEZ_IZVORA = {**{L["hr"]["hold_kind"][k]: "Holderi" for k in ("jup", "rc")}, " (podatak Jupitera)": "",
              "Top 10 novčanika (RugCheck)": "Top 10 novčanika", L["hr"]["lst_note"]: "Osvježava se svaki dan.",
              "CoinGecko ga vodi na ": "Listan je na ", L["hr"]["stats"][7]: "Prosječan dnevni promet u jednom poolu na Solani (30 d)",
              "U 24 sata trgovano ": "Na Solani u 24 sata trgovano ", " traded in 24 hours, ": " traded on Solana in 24 hours, "}


def bez_izvora(html):
    for a, b in BEZ_IZVORA.items():
        html = html.replace(a, b)
    return html


def private_html(mint, qs=None, view=None, bondanje=True, oprez=False):
    """The token page's sections inside the app (fresh: delay 0), '' for a mint without data. Never raises.
    view: app_view(mint, pair) when the page already read it (its numbers are then the ones printed here too, and
    the token's data is not read a second time).
    bondanje: False when the page already printed the tile "Bondanje" (ui/bondanjeui): the card is then left out.
    oprez: the health rule found the token unhealthy: only the numbers, without signals, reading and AI opinion."""
    from tokenstranice import povratne
    pd = view["pd"] if view is not None else private_data(mint)
    if pd is None:
        return ""
    p, op, d = pd
    if view and view.get("nw"):
        d = dict(d, now=view["nw"])
    from ui import skoktoken, urls   # 25.12.: which wallets, not only how many (app only: it prints addresses)
    head = ["<div class=tps id=stranica-tokena>", PRIV_CSS, "<h2>Stranica tokena</h2>"]
    site = urls.site()
    if p.get("slug"):
        head.append(f"<p>Javna stranica: <a href=\"{site}/hr/coin/{esc(p['slug'])}\" target=_blank rel=noopener>"
                    f"/hr/coin/{esc(p['slug'])}</a> · <a href=\"{site}/coin/{esc(p['slug'])}\" target=_blank rel=noopener>"
                    f"engleski</a>" + ("" if p.get("active") else " <span class=mut>(zamrznuta: više ne pratimo)</span>")
                    + ("" if p.get("enough") else " <span class=mut>(premalo podataka, noindex)</span>") + "</p>"
                    "<p class=mut>Ovdje svježe, bez odgode od 24 h koju ima javna stranica.</p>")
    if view and view.get("nw"):   # 8.12. (zapis/): a number of this block that is the older reading says from when
        txt = pad_note(view["nw"], None, "hr", text=True, only=("price", "mcap", "vol24"))
        head.append(f"<p class=mut>{txt}</p>" if txt else "")
    # 9.12. (proposal 6): no static charts without axes here either; the page's chart is the one on top
    body = (stats_html(d, "hr").replace("<h2 class=s>", "<h2>")
            + (graduation_html(mint, "hr").replace("<h2 class=s id=bondanje>", "<h2 id=bondanje>") if bondanje else "")
            + ("" if oprez else _private_fresh(d)
               + interpret_html(d, "hr", private=True).replace("<h2 class=s>", "<h2>")
               + opinion_html(op, {**d, "enough": bool(p.get("enough"))}, "hr", private=True).replace("<h2 class=s>", "<h2>"))
            + "<h2>Tko ga je zvao (svi pozivi, i svježi)</h2>" + calls_html(d, "hr", private=True, with_head=False)
            + holders_html(d, "hr", app=True).replace("<h2 class=s>", "<h2>") + skoktoken.html(mint, d.get("ins"))
            + ("" if oprez else _ours_html(d)))
    err = (qs or {}).get("e")
    note = f"<p class=bad role=alert>{esc(povratne.ERR[err])}</p>" if err in povratne.ERR else ""
    fb = "" if not p.get("slug") else (f"<h2 id=povratne>Povratne informacije</h2><div id=tp-fb class=tpfbx data-src=\"{FB_PATH}?m={esc(mint)}\">"
          f"{note}{_fb_initial(mint)}</div>{PRIV_JS}")
    return "".join(head) + bez_izvora(body) + fb + "</div>"


# ---------- feedback inside the app (per player) ------------------------------------------------------------------------

def _fb_html(fb, mint, user, mod, generic=False, err=""):
    from tokenstranice import povratne
    m = esc(mint)
    up_on = " on" if fb.get("mine") == 1 else ""
    dn_on = " on" if fb.get("mine") == -1 else ""
    votes = (f"<div class=tpv><form method=post action=/tokenstranica/glas class=tp-ajax><input type=hidden name=m value={m}>"
             f"<input type=hidden name=v value=1><button class='{up_on.strip()}' title='Sviđa mi se'>👍 {fb['up']}</button></form>"
             f"<form method=post action=/tokenstranica/glas class=tp-ajax><input type=hidden name=m value={m}>"
             f"<input type=hidden name=v value=-1><button class='{dn_on.strip()}' title='Ne sviđa mi se'>👎 {fb['down']}"
             f"</button></form></div>")
    form = ""
    if user or generic:
        who = f" kao <b translate=no>{esc(user)}</b>" if user else ""
        form = (f"<form method=post action=/tokenstranica/poruka class=tp-ajax><input type=hidden name=m value={m}>"
                f"<textarea name=text rows=3 maxlength={povratne.MAX_LEN} required placeholder='Tvoj komentar o ovom "
                f"tokenu' aria-label='Tvoj komentar o ovom tokenu'></textarea><p class=mut style='font-size:13px'>"
                f"Najviše {povratne.MAX_LEN} znakova{who}. Komentar vide svi, i na javnoj stranici. "
                f"<button>Pošalji</button></p></form>")
    else:
        form = f"<p class=mut>{esc(povratne.ERR['login'])}</p>"
    items = []
    for x in fb.get("msgs") or []:
        hide = ""
        if mod:
            hide = (f"<form method=post action=/tokenstranica/sakrij class=tp-ajax style='display:inline'>"
                    f"<input type=hidden name=m value={m}><input type=hidden name=id value={int(x['id'])}>"
                    f"<input type=hidden name=on value={'0' if x['hidden'] else '1'}><button>"
                    f"{'Vrati' if x['hidden'] else 'Sakrij'}</button></form>")
        items.append(f"<li class='{'hid' if x['hidden'] else ''}'><b translate=no>{esc(x['user'])}</b>"
                     f"<span>{_day(x['ts'])}</span>{' <em>skriveno</em>' if x['hidden'] else ''} {hide}"
                     f"<div translate=no>{povratne.show_text(x['text'], mint)}</div></li>")
    lst = f"<ul class=tpfb>{''.join(items)}</ul>" if items else "<p class=mut>Još nema komentara.</p>"
    note = f"<p class=bad role=alert>{esc(povratne.ERR[err])}</p>" if err in povratne.ERR else ""
    return note + votes + form + lst


def _known(mint):
    p, _op = _read(mint=mint)
    if p:
        return True
    try:
        from ui import coins as K
        con = K._ro(K.DB)
        if con is None:
            return False
        try:
            return con.execute("SELECT 1 FROM coins WHERE mint=?", (mint,)).fetchone() is not None
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return False


def fb_fragment(user, mint, err=""):
    """The feedback box of one token for one player (GET /tokenstranica/povratne?m=, and the answer to a form)."""
    from tokenstranice import povratne
    if not povratne.MINT.fullmatch(mint or ""):
        return "<p class=mut>Nepoznat token.</p>"
    mod = povratne.can_moderate(user)
    return _fb_html(_fb(mint, user, mod), mint, user, mod, err=err)


def fb_post(path, form, user):
    """A feedback form -> (ok, code, mint); the public copies of the page are dropped on success."""
    from tokenstranice import povratne
    ok, code, mint = povratne.act(path, form, user, known=_known)
    if ok and mint:
        try:
            drop_public_cache(mint)
        except Exception:  # noqa: BLE001
            pass
    return ok, code, mint
