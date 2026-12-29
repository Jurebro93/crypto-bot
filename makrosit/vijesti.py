"""Official news and big dates of the crypto market (25.12.2026., vlasnik: "vijesti vezane za te tokene ... najveći događaji
politički"). Shown by ui/vijestistr.py on /trziste. No key, no AI, 0 $.

Source "vijesti" of the hourly macro pass (makrosit/collect.SOURCES): the public feeds of FEEDS, about 81 small requests a
day, with ETag / If-Modified-Since. Every feed fails alone: it is asked once more on the next pass, then only at its own
interval; 403 or 429 = that feed rests 24 h, and nothing is ever tried around a block. One pass has BUDGET seconds for all
of them; what does not fit waits for the next pass. Kept: title, time, link. Never the text or a picture. Titles are written
by strangers: they are stored as plain text, escaped when drawn, and their links must be https on the feed's own
host (checked here and again on drawing).

Each title gets a kind, an importance (0 to 3) and its coins by the written rules below; RULES_V up = everything stored is
sorted again once. The dates of Fed decisions, US inflation and the US jobs report are in kalendar.json, kept by hand. What
similar events did before is in vijesti_povijest.json (scripts/seed_vijesti_povijest.py writes it from the measurement).

VIJESTI_GDELT=1 (off): headlines of the outlets in MEDIA through the GDELT Project, one request a pass. MEDIA is empty until
the terms of an outlet have been read, and with an empty list nothing is asked for. `run_makro.py vijesti-proba` tests GDELT.

Table vi_n is never pruned. ANALYSIS ONLY: nothing that trades reads this.
"""
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import namedtuple

H, D = 3600, 86400
HERE = os.path.dirname(os.path.abspath(__file__))
KALENDAR = os.path.join(HERE, "kalendar.json")
POVIJEST = os.path.join(HERE, "vijesti_povijest.json")
RULES_V = 1
TIMEOUT, BUDGET = 10, 45          # seconds: one request, all requests of a pass
MAX_BYTES = 2 * 1024 * 1024
TITLE_MAX = 500
RAW_MAX = 4000                    # a title is cut to this before the patterns read it
MARGIN = 600                      # an hourly pass a few minutes early still counts as due
REST = D                          # after 403 / 429
DAYS_LIST, DAYS_COIN = 30, 90     # how far back the list of news and a coin's own list go
SHOWN = 5
FOMC_TRIES = 3

FR_URL = "https://www.federalregister.gov/api/v1/documents.json?" + urllib.parse.urlencode([
    ("conditions[agencies][]", "securities-and-exchange-commission"),
    ("conditions[term]", 'bitcoin | solana | xrp | "digital asset"'),
    ("fields[]", "title"), ("fields[]", "publication_date"), ("fields[]", "html_url"),
    ("order", "newest"), ("per_page", "100")])

Feed = namedtuple("Feed", "url host every hr en")
FEEDS = {
    "fed": Feed("https://www.federalreserve.gov/feeds/press_monetary.xml", "www.federalreserve.gov", H, "Fed", "Fed"),
    "sec": Feed("https://www.sec.gov/news/pressreleases.rss", "www.sec.gov", H, "SEC", "SEC"),
    "cftc": Feed("https://www.cftc.gov/RSS/RSSGP/rssgp.xml", "www.cftc.gov", 2 * H, "CFTC", "CFTC"),
    "wh": Feed("https://www.whitehouse.gov/presidential-actions/feed/", "www.whitehouse.gov", 2 * H, "Bijela kuća",
               "White House"),
    "ecb": Feed("https://www.ecb.europa.eu/rss/press.html", "www.ecb.europa.eu", 3 * H, "ECB", "ECB"),
    "fr": Feed(FR_URL, "www.federalregister.gov", D, "Federal Register", "Federal Register"),
}
MAIN = ("fed", "sec", "wh")       # the page says so when one of these was not read for a while

# GDELT (off). MEDIA: outlet's host -> its name. Add a line only after its terms were read and allow a headline with a link
GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
MEDIA = {}

SCHEMA = """
CREATE TABLE IF NOT EXISTS vi_n (id TEXT PRIMARY KEY, src TEXT, ts INTEGER, dan INTEGER, got INTEGER, naslov TEXT,
    url TEXT, kat TEXT, vaz INTEGER, coini TEXT) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS vi_n_ts ON vi_n (ts);
"""


# ---------- sorting rules ---------------------------------------------------------------------------------------------

NAMES = {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana", "XRP": "XRP", "DOGE": "Dogecoin", "BNB": "BNB", "ADA": "Cardano",
         "TRX": "Tron", "LINK": "Chainlink", "AVAX": "Avalanche", "XLM": "Stellar", "SUI": "Sui", "BCH": "Bitcoin Cash",
         "HBAR": "Hedera", "LTC": "Litecoin", "HYPE": "Hyperliquid", "SHIB": "Shiba Inu", "DOT": "Polkadot", "XMR": "Monero",
         "ZEC": "Zcash", "UNI": "Uniswap", "AAVE": "Aave", "PEPE": "Pepe", "NEAR": "NEAR Protocol", "TAO": "Bittensor",
         "ETC": "Ethereum Classic", "ICP": "Internet Computer", "ENA": "Ethena", "ALGO": "Algorand", "QNT": "Quant"}
# word limits on both sides: "whETHER" holds "ether"; "cryptography" is not crypto
_W = (r"\bcrypto(?:currenc(?:y|ies)|[- ]?assets?)?\b|\bbitcoin\b|\bether(?:eum)?\b|\bdigital assets?\b|\bstablecoins?\b|"
      r"\bblockchain\b|\btokeni[sz](?:ed|ation)\b|\bdigital euro\b")
CRYPTO = re.compile(_W, re.I)
CONTEXT = re.compile(_W + r"|\bcoin\b|\btoken\b|\bETFs?\b|\bnetwork\b", re.I)
# longest name first; a found name is taken out, so Bitcoin Cash is not also Bitcoin
STRONG = [(s, re.compile(r, re.I)) for s, r in (
    ("ETC", r"\bethereum classic\b"), ("BCH", r"\bbitcoin cash\b"), ("BTC", r"\bbitcoin\b|\bBTC\b"),
    ("ETH", r"\bether(?:eum)?\b"), ("SOL", r"\bsolana\b"), ("XRP", r"\bxrp\b|\bripple labs\b"), ("DOGE", r"\bdogecoin\b"),
    ("ADA", r"\bcardano\b"), ("LTC", r"\blitecoin\b"), ("LINK", r"\bchainlink\b"), ("HBAR", r"\bhedera\b"),
    ("DOT", r"\bpolkadot\b"), ("HYPE", r"\bhyperliquid\b"), ("ZEC", r"\bzcash\b"), ("XMR", r"\bmonero\b"),
    ("TAO", r"\bbittensor\b"), ("UNI", r"\buniswap\b"), ("ALGO", r"\balgorand\b"), ("ENA", r"\bethena\b"),
    ("ICP", r"\binternet computer\b"), ("NEAR", r"\bnear protocol\b"), ("SHIB", r"\bshiba inu (?:coin|token)\b"))]
# names that are also common words count only next to a crypto word ("DOGE" alone is a US government office: never)
WEAK = [(s, re.compile(r)) for s, r in (
    ("AVAX", r"\bA(?:valanche|VALANCHE)\b"), ("SUI", r"\bS(?:ui|UI)\b"), ("TRX", r"\bT(?:ron|RON|RX)\b"),
    ("XLM", r"\bS(?:tellar|TELLAR)\b"), ("BNB", r"\bBNB\b"), ("AAVE", r"\bA(?:ave|AVE)\b"), ("PEPE", r"\bP(?:epe|EPE)\b"),
    ("QNT", r"\bQ(?:uant|UANT)\b"))]


def coins(title):
    """The coins named in a title, e.g. ["BTC", "ETH"]."""
    out, t = [], title
    for s, rx in STRONG:
        t2 = rx.sub(" ", t)
        if t2 != t:
            out.append(s)
        t = t2
    if CONTEXT.search(title):
        out += [s for s, rx in WEAK if rx.search(t)]
    return [s for s in NAMES if s in out]


def _has(rx, t):
    return re.search(rx, t, re.I) is not None


def kind(src, t):
    """(kind, importance 0..3) of a title. The first rule that fits wins."""
    if src == "fed":
        if _has(r"\bissues FOMC statement\b", t):
            return "fed_odluka", 3
        if _has(r"\bschedule of Federal Open Market Committee\b", t):
            return "fed_datumi", 2
        return ("fed_zapisnik", 1) if _has(r"^Minutes of the Federal Open Market", t) else ("ostalo", 0)
    if src == "ecb" and t.strip().lower() == "monetary policy decisions":
        return "ecb_odluka", 3
    if src == "wh":
        if CRYPTO.search(t) or coins(t):
            return "sad_kripto", 3
        return ("carine", 2) if _has(r"\btariffs?\b|\bduties\b|\badjusting imports\b", t) else ("ostalo", 0)
    if src == "fr":
        known = CRYPTO.search(t) or coins(t)
        if (known and _has(r"\bList(?:ing)? (?:and Trad(?:e|ing) )?(?:the )?Shares\b", t)
                and re.search(r"\b(?:ETFs?|ETPs?|Trust|Fund)\b", t)):
            if _has(r"\bOrder Disapproving\b", t):      # "... Whether To Approve or Disapprove" is not a refusal
                return "fond_odbijen", 2
            if _has(r"\bOrder (?:Granting (?:Accelerated )?Approval|Approving)\b|\bGranting Accelerated Approval\b", t):
                return "fond_odobren", 2
            return ("fond_zahtjev", 2) if _has(r"\bNotice of Filing\b", t) else ("fond_postupak", 1)
        if CRYPTO.search(t) and not t.startswith("Self-Regulatory Organizations"):
            return "sec_pravilo", 2
        return "ostalo", 0
    if src == "gdelt":
        return ("medij", 1) if coins(t) else ("ostalo", 0)
    return ("nadzor", 2) if CRYPTO.search(t) or coins(t) else ("ostalo", 0)


def _sorted(src, title):
    """(kat, vaz, coini) as stored. An ECB item never carries a coin (its terms ask for a notice next to every item, and the
    table of the largest coins on the public page has none)."""
    k, v = kind(src, title)
    c = [] if src == "ecb" else coins(title)
    return k, v, f",{','.join(c)}," if c else ""


def presortiraj(con):
    """Sort everything stored again; returns the number of changed rows. The direction of a Fed decision stays."""
    n = 0
    for i, src, title, kat, vaz, coini in con.execute("SELECT id, src, naslov, kat, vaz, coini FROM vi_n").fetchall():
        new = _sorted(src, title)
        if new[0] == "fed_odluka" and kat.startswith("fed_odluka"):
            new = (kat,) + new[1:]
        if new != (kat, vaz, coini):
            con.execute("UPDATE vi_n SET kat=?, vaz=?, coini=? WHERE id=?", new + (i,))
            n += 1
    return n


# ---------- reading the feeds -----------------------------------------------------------------------------------------

class Refused(ValueError):
    """An answer we do not take (ours, so its text may go into the log)."""


def clean_title(t):
    """Plain text of a title: entities once, no tags, no control or broken characters, single spaces, at most TITLE_MAX."""
    t = html.unescape((t or "")[:RAW_MAX]).encode("utf-8", "replace").decode()
    t = re.sub(r"</?[a-zA-Z!][^<>]*>", " ", t)
    t = re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:TITLE_MAX]


def link_ok(src, url):
    """https, and the host is exactly the feed's own (or, for GDELT, a listed outlet)."""
    try:
        u = urllib.parse.urlsplit(url or "")
    except ValueError:
        return False
    hosts = MEDIA if src == "gdelt" else (FEEDS[src].host,) if src in FEEDS else ()
    return (u.scheme == "https" and u.netloc.lower() in hosts and len(url) <= 1000
            and not re.search(r"[\s\x00-\x1f\"'<>\\\ud800-\udfff]", url))


def parse_rss(body):
    """[(title, link, ts, 0)] of an RSS document; raises on anything that is not plain RSS."""
    if b"\x00" in body or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", body, re.I):
        raise Refused("nedopušten XML")
    out = []
    for it in ET.fromstring(body).iter("item"):
        try:
            ts = int(email.utils.parsedate_to_datetime((it.findtext("pubDate") or "").strip()).timestamp())
        except (TypeError, ValueError, OverflowError, IndexError):
            continue
        out.append((it.findtext("title"), (it.findtext("link") or "").strip(), ts, 0))
    return out


def _day(txt):
    return int(dt.datetime.strptime(txt, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def parse_fr(body):
    """The same of the Federal Register's JSON (only the day is known)."""
    out = []
    for r in json.loads(body).get("results") or []:
        try:
            out.append((r["title"], r["html_url"], _day(r["publication_date"]), 1))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def parse_gdelt(body):
    out = []
    for r in json.loads(body).get("articles") or []:
        try:
            ts = dt.datetime.strptime(r["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc).timestamp()
            out.append((r["title"], r["url"], int(ts), 0))
        except (KeyError, TypeError, ValueError):
            continue
    return out


class _SameHost(urllib.request.HTTPRedirectHandler):
    """A redirect to another host is refused before that host is asked."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if u.scheme != "https" or u.netloc.lower() != urllib.parse.urlsplit(req.full_url).netloc.lower():
            raise Refused("preusmjeren drugamo")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http(url, headers=None, timeout=TIMEOUT):
    """(code, headers, body) of one GET, no retry; the whole answer must come within `timeout` seconds. Tests replace it.
    The socket's own limit starts again with every piece received, so the request runs in a thread that is left behind when
    the time is up."""
    box = []

    def run():
        try:
            box.append((_get(url, headers, timeout), None))
        except Exception as e:  # noqa: BLE001 - raised again below, in the caller's thread
            box.append((None, e))
    th = threading.Thread(target=run, daemon=True, name="vijesti")
    th.start()
    th.join(timeout)
    if not box:
        raise TimeoutError
    if box[0][1] is not None:
        raise box[0][1]
    return box[0][0]


def _get(url, headers, timeout):
    from makrosit.collect import UA
    end = time.monotonic() + timeout
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.build_opener(_SameHost).open(req, timeout=timeout) as r:
            parts, size = [], 0
            while True:
                b = r.read1(65536)
                if not b:
                    return r.status, r.headers, b"".join(parts)
                parts.append(b)
                size += len(b)
                if size > MAX_BYTES:
                    raise Refused("odgovor prevelik")
                if time.monotonic() > end:
                    raise TimeoutError
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.headers, b""


def kv(con, k, v=None):
    """Read (v None) or write one JSON value of the kv table."""
    if v is not None:
        con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v, separators=(",", ":"))))
        return v
    r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    try:
        return json.loads(r[0]) if r else {}
    except ValueError:
        return {}


def save(con, src, items, now):
    """Store the items with a title and an allowed link; returns the number of new ones. A repeated link changes only when
    its title was corrected. An item that cannot be read is skipped, the rest is stored."""
    new = 0
    for title, url, ts, day in items:
        try:
            title, url = clean_title(title), (url or "").split("#")[0]
        except (TypeError, ValueError, AttributeError):
            continue
        if not title or not link_ok(src, url) or not 0 < ts <= now + D:
            continue
        i = hashlib.sha256(url.encode()).hexdigest()[:16]
        old = con.execute("SELECT naslov FROM vi_n WHERE id=?", (i,)).fetchone()
        if old is None:
            con.execute("INSERT INTO vi_n VALUES (?,?,?,?,?,?,?,?,?,?)", (i, src, ts, day, int(now), title, url)
                        + _sorted(src, title))
            new += 1
        elif old[0] != title:
            con.execute("UPDATE vi_n SET naslov=?, kat=?, vaz=?, coini=? WHERE id=?", (title,) + _sorted(src, title) + (i,))
    return new


def _read(con, src, now, timeout):
    """One feed: ask, store, remember. Returns new items; raises when it failed (the state is stored either way)."""
    f, st = FEEDS[src], kv(con, f"vi_feed:{src}")
    hdr = {k: st[v] for k, v in (("If-None-Match", "etag"), ("If-Modified-Since", "lm")) if st.get(v)}
    fails = (st.get("palo") or 0) + 1         # a failure: the next pass; again: the feed's own interval
    st.update(probano=int(now), palo=fails, iduce=0 if fails == 1 else int(now + f.every - MARGIN))
    try:
        code, h, body = _http(f.url, hdr, timeout)
        if code in (403, 429):
            st["iduce"] = int(now + REST)
        if code not in (200, 304):
            raise Refused(f"HTTP {code}")
        new = 0
        if code == 200:
            items = (parse_fr if src == "fr" else parse_rss)(body)
            if not items:
                raise Refused("nema stavki")
            new = save(con, src, items, now)
            st.update(etag=h.get("ETag"), lm=h.get("Last-Modified"))
        st.update(ok=int(now), palo=0, iduce=int(now + f.every - MARGIN), err=None)
        return new
    except Exception as e:
        st["err"] = str(e) if isinstance(e, Refused) else type(e).__name__
        raise Refused(st["err"]) from e
    finally:
        kv(con, f"vi_feed:{src}", st)
        con.commit()                          # before the next website is asked: the database is never held meanwhile


DECIDED = re.compile(r"Committee decided to (raise|lower|maintain) the target range", re.I)   # not "preferred to raise"
DIRECTION = {"raise": "gore", "lower": "dolje", "maintain": "ista"}


def fomc_direction(body):
    """gore / dolje / ista from the text of a Fed statement, or None."""
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^<>]*>", " ", body.decode("utf-8", "replace"))))
    m = DECIDED.search(t)
    return DIRECTION[m[1].lower()] if m else None


def _fomc(con, now, timeout):
    """The direction of the newest Fed decision that does not have one: its page is read once, a failed read at most
    FOMC_TRIES times. Only the direction is kept."""
    for i, url in con.execute("SELECT id, url FROM vi_n WHERE kat='fed_odluka' AND ts > ? ORDER BY ts DESC",
                              (now - DAYS_LIST * D,)).fetchall():
        tries = kv(con, f"vi_fomc:{i}") or 0
        if tries >= FOMC_TRIES or not link_ok("fed", url):
            continue
        try:
            code, _h, body = _http(url, None, timeout)
            tries = FOMC_TRIES if code == 200 else tries + 1
            way = fomc_direction(body) if code == 200 else None
            if way:
                con.execute("UPDATE vi_n SET kat=? WHERE id=?", (f"fed_odluka_{way}", i))
        except Exception:  # noqa: BLE001 - the plain sentence stays
            tries += 1
        kv(con, f"vi_fomc:{i}", tries)
        con.commit()
        return


def src_vijesti(now, con, clock=time.monotonic):
    """The feeds that are due, the one that waited longest first."""
    if (kv(con, "vi_pravila") or 0) != RULES_V:
        presortiraj(con)
        kv(con, "vi_pravila", RULES_V)
        con.commit()
    start = clock()

    def left():
        return min(TIMEOUT, BUDGET - (clock() - start))
    st = {s: kv(con, f"vi_feed:{s}") for s in FEEDS}
    due = sorted((s for s in FEEDS if now >= (st[s].get("iduce") or 0)), key=lambda s: st[s].get("probano") or 0)
    out = {"novo": 0, "ok": [], "pali": {}}
    for s in due:
        if left() < 2:
            break
        try:
            out["novo"] += _read(con, s, now, left())
            out["ok"].append(s)
        except Refused as e:
            out["pali"][s] = str(e)
    if left() >= 2:
        _fomc(con, now, left())
    if gdelt_on() and left() >= 2:
        _gdelt(con, now, left())
    _remind(con, now)
    if out["pali"] and not out["ok"]:
        raise ValueError(", ".join(f"{k} {v}" for k, v in out["pali"].items()))
    return out


# ---------- GDELT (off) -----------------------------------------------------------------------------------------------

_ASK = {"XRP": "xrp", "BNB": "bnb coin", "AVAX": "avalanche crypto", "SUI": "sui network", "TRX": "tron network",
        "XLM": "stellar lumens", "SHIB": "shiba inu coin", "PEPE": "pepe coin", "QNT": "quant network", "AAVE": "aave crypto"}


def gdelt_on():
    return os.environ.get("VIJESTI_GDELT") == "1" and bool(MEDIA)


def gdelt_url(part):
    """The question for half (0 or 1) of the coins."""
    ask = " OR ".join(f'"{_ASK.get(s, NAMES[s].lower())}"' if " " in _ASK.get(s, NAMES[s]) else _ASK.get(s, NAMES[s].lower())
                      for s in list(NAMES)[part::2])
    return GDELT_URL + "?" + urllib.parse.urlencode({"query": f"({ask}) sourcelang:english", "mode": "artlist", "format": "json",
                                                     "timespan": "6h", "maxrecords": 250, "sort": "datedesc"})


def _gdelt(con, now, timeout):
    """One question a pass, the two halves of the coins in turn (each looks 6 h back). A failure rests 1 h, the third in a row
    24 h. Never raises: the official news do not depend on it."""
    st = kv(con, "vi_feed:gdelt")
    if now < (st.get("iduce") or 0):
        return
    try:
        code, _h, body = _http(gdelt_url(int(now // H) % 2), None, timeout)
        if code != 200:
            raise Refused(f"HTTP {code}")
        save(con, "gdelt", parse_gdelt(body), now)
        st.update(ok=int(now), palo=0, iduce=0, err=None)
    except Exception as e:  # noqa: BLE001
        n = (st.get("palo") or 0) + 1
        st.update(palo=n, iduce=int(now + (D if n >= 3 else H)), err=str(e) if isinstance(e, Refused) else type(e).__name__)
    kv(con, "vi_feed:gdelt", {**st, "probano": int(now)})
    con.commit()


def proba(log=print, sleep=time.sleep):
    """`run_makro.py vijesti-proba`: 4 requests to GDELT, 60 s apart; prints only codes and counts, stores nothing."""
    good = 0
    for k in range(4):
        if k:
            sleep(60)
        t0 = time.monotonic()
        try:
            code, _h, body = _http(gdelt_url(k % 2), None, 30)
            n = len(parse_gdelt(body)) if code == 200 else 0
            good += n > 0
            log(f"{k + 1}: HTTP {code}, {n} naslova, {time.monotonic() - t0:.1f} s")
        except Exception as e:  # noqa: BLE001
            log(f"{k + 1}: {type(e).__name__}, {time.monotonic() - t0:.1f} s")
    log(f"dobrih {good} od 4 (prolaz: 3 od 4, u dva različita sata)")
    return good


# ---------- the big dates ---------------------------------------------------------------------------------------------

def _file(path, _c={}):  # noqa: B006 - the two small files of this folder, read once
    if path not in _c:
        with open(path, encoding="utf-8") as f:
            _c[path] = json.load(f)
    return _c[path]


def datumi():
    """[{"vrsta": "fed" | "cpi" | "posao", "ts", "url"}] of kalendar.json, oldest first."""
    from zoneinfo import ZoneInfo
    k = _file(KALENDAR)
    return sorted(({"vrsta": r["vrsta"], "url": r["url"], "ts": int(dt.datetime.strptime(
        f"{r['dan']} {r['sat']}", "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(r["zona"])).timestamp())} for r in k["datumi"]),
        key=lambda r: r["ts"])


def sljedeci(now):
    """Of each kind the next date, and the last one while it is not older than 24 h; oldest first."""
    out, seen = [], set()
    for r in datumi():
        if now - D < r["ts"] <= now:
            out.append(r)
        elif r["ts"] > now and r["vrsta"] not in seen:
            seen.add(r["vrsta"])
            out.append(r)
    return out


def raspored_mijenjan(con):
    """True when the Fed announced a change of its dates after kalendar.json was last checked."""
    r = con.execute("SELECT MAX(ts) FROM vi_n WHERE kat='fed_datumi'").fetchone()
    return bool(r and r[0] and r[0] >= _day(_file(KALENDAR)["provjereno"]) + D)


def _remind(con, now):
    """One line a day in the log when kalendar.json needs a person."""
    if (kv(con, "vi_podsjetnik") or 0) == now // D:
        return
    say = ["Fed je objavio promjenu datuma"] if raspored_mijenjan(con) else []
    left = [r["vrsta"] for r in datumi() if r["ts"] > now]
    say += [f"manje od 2 buduća datuma: {v}" for v in ("fed", "cpi", "posao") if left.count(v) < 2]
    if say:
        print("vijesti: makrosit/kalendar.json treba dopuniti: " + "; ".join(say), flush=True)
    kv(con, "vi_podsjetnik", int(now // D))
    con.commit()


# ---------- reading (pages) -------------------------------------------------------------------------------------------

TEXT = {
    "fed_odluka_gore": ("Američka središnja banka digla je kamatu.", "The US central bank raised its rate."),
    "fed_odluka_dolje": ("Američka središnja banka spustila je kamatu.", "The US central bank cut its rate."),
    "fed_odluka_ista": ("Američka središnja banka ostavila je kamatu istu.", "The US central bank left its rate unchanged."),
    "fed_odluka": ("Američka središnja banka objavila je odluku o kamati.", "The US central bank announced its rate decision."),
    "fed_datumi": ("Fed je objavio promjenu datuma svojih odluka.", "The Fed announced changed dates for its decisions."),
    "ecb_odluka": ("Europska središnja banka objavila je odluku o kamatama.",
                   "The European Central Bank announced its rate decision."),
    "sad_kripto": ("Bijela kuća objavila je dokument o kriptovalutama.", "The White House published a document about crypto."),
    "carine": ("Bijela kuća objavila je odluku o uvozu ili carinama.",
               "The White House published a decision on imports or tariffs."),
    "fond_odobren": ("Američki regulator dopustio je burzi fond povezan s: {c}.",
                     "The US regulator let an exchange list a fund tied to: {c}."),
    "fond_odbijen": ("Američki regulator odbio je fond povezan s: {c}.", "The US regulator refused a fund tied to: {c}."),
    "fond_zahtjev": ("Burza želi uvrstiti fond povezan s: {c}.", "An exchange wants to list a fund tied to: {c}."),
    "fond_postupak": ("Američki regulator objavio je dokument o fondu povezanom s: {c}.",
                      "The US regulator published a document about a fund tied to: {c}."),
    "sec_pravilo": ("Američki regulator objavio je dokument o kripto pravilima.",
                    "The US regulator published a document on crypto rules."),
    "nadzor": ("{s} je objavio vijest povezanu s kriptovalutama.", "{s} published news related to crypto."),
}
_COLS = "id, src, ts, dan, naslov, url, kat, vaz, coini"


def izvor(src, url, lang):
    if src == "gdelt":
        return MEDIA.get(urllib.parse.urlsplit(url).netloc.lower(), "")
    return FEEDS[src].hr if lang == "hr" else FEEDS[src].en


def recenica(it, lang):
    """Our own plain sentence for an item; "" for a media headline."""
    names = ", ".join(NAMES[s] for s in it["coini"]) or ("kriptovalutama" if lang == "hr" else "crypto")
    return TEXT.get(it["kat"], ("", ""))[lang != "hr"].format(c=names, s=izvor(it["src"], it["url"], lang))


def _items(rows):
    """Rows as dicts, without links that are not allowed and with the same paper of several exchanges once."""
    out, seen = [], set()
    for r in rows:
        it = dict(zip(_COLS.split(", "), r))
        key = (it["src"], it["ts"] // D, it["naslov"].lower())
        if key in seen or not link_ok(it["src"], it["url"]):
            continue
        seen.add(key)
        it["coini"] = [s for s in it["coini"].strip(",").split(",") if s in NAMES]
        out.append(it)
    return out


def vazne(con, now, n=SHOWN):
    """The list of important news: a top one not older than 3 days first, then the newest."""
    its = _items(con.execute(f"SELECT {_COLS} FROM vi_n WHERE ts > ? AND ts <= ? AND vaz >= 2 ORDER BY ts DESC, id",
                             (now - DAYS_LIST * D, now + D)))
    return sorted(its, key=lambda it: not (it["vaz"] == 3 and it["ts"] > now - 3 * D))[:n]


def mediji(con, now, n=SHOWN):
    if not gdelt_on():
        return []
    return _items(con.execute(f"SELECT {_COLS} FROM vi_n WHERE src='gdelt' AND vaz > 0 AND ts > ? AND ts <= ? "
                              "ORDER BY ts DESC, id LIMIT 60", (now - 3 * D, now + D)))[:n]


def po_coinu(con, now):
    """{coin: its official news of the last 90 days, newest first}."""
    out = {}
    for it in _items(con.execute(f"SELECT {_COLS} FROM vi_n WHERE ts > ? AND ts <= ? AND vaz > 0 AND coini != '' "
                                 "AND src != 'gdelt' ORDER BY ts DESC, id", (now - DAYS_COIN * D, now + D))):
        for s in it["coini"]:
            out.setdefault(s, []).append(it)
    return out


def provjere(con):
    """{feed: time of its last good reading or None} of the feeds the page depends on."""
    return {s: kv(con, f"vi_feed:{s}").get("ok") for s in MAIN}


def povijest(mjesto="app"):
    """The measured past, {} where its source may not stand (makrosit/izvori)."""
    from makrosit import izvori
    return izvori.datoteka("vijesti_povijest.json", _file(POVIJEST), mjesto)


def za_tablicu(simboli, lang, now=None, con=None):
    """For the table of the largest coins: {coin: {"n": official news in 90 days, "zadnja": {"tekst", "naslov", "url",
    "izvor", "ts", "dan"} or None, "fed": {"n", "pomak", "obican", "vise"} or None, "cpi": the same}}. One stored read for all,
    never a request; an unknown coin is empty; {} when anything fails. The title is a stranger's text: escape it."""
    own = con is None
    try:
        if own:
            from makrosit import collect
            con = collect.ro()
        news, past = po_coinu(con, int(now or time.time())) if con else {}, povijest().get("valute") or {}
        out = {}
        for s in simboli:
            its = news.get(s) or []
            z = its[0] if its else None
            out[s] = {"n": len(its), "fed": (past.get(s) or {}).get("fed"), "cpi": (past.get(s) or {}).get("cpi"),
                      "zadnja": z and {"tekst": recenica(z, lang), "naslov": z["naslov"], "url": z["url"],
                                       "izvor": izvor(z["src"], z["url"], lang), "ts": z["ts"], "dan": z["dan"]}}
        return out
    except Exception as e:  # noqa: BLE001 - the table never depends on the news
        print(f"vijesti: tablica: {type(e).__name__}: {e}"[:200], flush=True)
        return {}
    finally:
        if own and con is not None:
            con.close()
