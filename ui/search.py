"""Search box on top of every page: pages, tokens (name, ticker or address), KOL-ovi and novčanici.

Read-only, only runs when somebody types: a few small LIKE queries with a hard time limit each (a slow scan of a big
table is cut off instead of holding the page), answers cached for a minute. /api/trazi?q= gives JSON for the
drop-down under the box, /trazi?q= the full results page.
"""
import json
import os
import re
import sqlite3
import threading
import time
import unicodedata
from urllib.parse import quote

from ui import data, i18n
from ui.html import PET_NOVI, badge, esc, ext_icons, za_trazilicu

HERE = data.HERE
ADDR = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
LIMIT_MS = 700          # per query; a cut-off query just returns what it found so far (usually nothing)
_CACHE, _LOCK, TTL = {}, threading.Lock(), 60


def fold(s):
    """Lower case without diacritics, so 'potrosnja' finds 'Potrošnja'."""
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


def _rows(path, sql, args=()):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return []
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return []
    con.row_factory = sqlite3.Row
    end = time.monotonic() + LIMIT_MS / 1000
    con.set_progress_handler(lambda: 1 if time.monotonic() > end else 0, 20000)
    try:
        return [dict(r) for r in con.execute(sql, args)]
    except sqlite3.Error:
        return []
    finally:
        con.close()


def _db(name, env=None):
    return os.environ.get(env, os.path.join(HERE, name)) if env else os.path.join(HERE, name)


# ---------- pages ----------

def pages(q, pet=None):
    """The pages whose name, description or words hold every word of the query. 9.12.: the result is cached per query and served to every role, so no group of the admin's.
    pet: the menu whose names they have (29.12.: the new look reads the list of its own drop-down, in the language of the reader; an old name still finds its page)."""
    f = fold(q)
    words = f.split()
    out = []
    t = i18n.t if pet else str
    for sec, items in za_trazilicu(pet):
        for p in items:
            ime, opis = t(p["name"]), t(p["desc"])
            name, hay = fold(ime), fold(" ".join([ime, opis, p.get("kw", ""), t(sec)]))
            if not all(w in hay for w in words):
                continue
            rank = 0 if name.startswith(f) or fold(p.get("staro")).startswith(f) else 1 if f in name else 2
            out.append((rank, {"name": ime, "href": p["href"], "icon": p["icon"], "desc": opis, "sec": sec}))
    return [p for _, p in sorted(out, key=lambda x: x[0])][:8]


# ---------- tokens ----------

MC_OLD_S = 2 * 86400     # a market value older than this is not printed as today's
MC_RED_S = 30 * 86400    # an older one still orders equal names, up to this age; at any age it withholds the label
NAJVECI = "najveći s tim imenom"
BEZ_MC = "vrijednost nije poznata"


def _sym(s):
    """A stored symbol as it is compared and shown: "$WIF" is WIF."""
    return str(s or "").strip().lstrip("$").strip()


def _vrijednosti(found):
    """{mint: market value}: the newest reading of the midcap and call databases (ui/midcaplist.mcap_now), else the
    value the coin list or the long-term database holds, when it is not old."""
    out = {m: t["mc"] for m, t in found.items() if t.get("mc")}
    try:
        from ui import midcaplist
        out.update({m: v[0] for m, v in midcaplist.mcap_now(list(found)).items() if v and v[0]})
    except Exception:  # noqa: BLE001 - the results then come without a fresh value
        pass
    return out


def _spremljene(found):
    """{mint: [(market value, ts)]}: the last stored readings of any age (by key): for the order and the label only."""
    ms, out = list(found), {}
    try:
        from ui import midcaplist
        mdb = midcaplist.paths().get("midcap")
    except Exception:  # noqa: BLE001
        mdb = None
    for i in range(0, len(ms), 400):
        dio = ms[i:i + 400]
        upit = ",".join("?" * len(dio))
        for r in (_rows(mdb, f"SELECT mint, mcap, last_ts AS ts FROM tokens WHERE mint IN ({upit})", dio)
                  + _rows(_db("kol.db", "KOL_DB"),       # one seek per token to its newest reading
                          "SELECT t.token AS mint, s.mcap, s.ts FROM tokens t JOIN snaps s ON s.token = t.token AND s.ts = "
                          "(SELECT ts FROM snaps WHERE token = t.token ORDER BY ts DESC LIMIT 1) "
                          f"WHERE t.token IN ({upit})", dio)):
            if r["mcap"]:
                out.setdefault(r["mint"], []).append((r["mcap"], r["ts"] or 0))
    return out


def tokens(q, limit=10):
    """Tokens by address, symbol or name. 25.12. (design check, item 3): "wif" did not find dogwifhat, because each
    database gave its 20 newest matches and a stored "$WIF" was no match for "wif". Now every database gives its exact
    matches first, the "$" is ignored, and among equal names the largest market value stands first and says so.
    t["src"]: the facts shown beside the address, here and in the drop-down of the search box (its key there)."""
    q = _sym(q)
    if not q:
        return []
    found = {}
    now = time.time()

    def add(mint, sym, name, ts=0, url=None, mc=None, mc_ts=None):
        if not mint:
            return
        t = found.setdefault(mint, {"mint": mint, "sym": None, "name": None, "ts": 0, "url": None, "mc": None, "bilo": []})
        t["sym"] = t["sym"] or _sym(sym) or None
        t["name"] = t["name"] or name
        t["url"] = t["url"] or url
        t["ts"] = max(t["ts"], ts or 0)
        if mc:
            t["bilo"].append((mc, mc_ts or 0))
            if (mc_ts or 0) >= now - MC_OLD_S:
                t["mc"] = t["mc"] or mc

    adr = bool(ADDR.match(q))

    def rows(path, polja, tablica, mint="token", ime=True, red="", grupa="", n=20):
        """The matches of one table, those whose whole symbol or name is the query first, then by `red`."""
        if adr:
            where, first, args = f"{mint} = ?", "", (q,)
        else:
            kol = ["symbol"] + (["name"] if ime else [])
            where = "(" + " OR ".join(f"{k} LIKE ?" for k in kol) + ")"
            first = "(" + " OR ".join(f"LTRIM(TRIM({k}), '$') = ? COLLATE NOCASE" for k in kol) + ") DESC, "
            args = (f"%{q}%",) * len(kol) + (q,) * len(kol)
        return _rows(path, f"SELECT {mint} AS mint, {polja} FROM {tablica} WHERE {where} {grupa} "
                           f"ORDER BY {first}{red} LIMIT {n}", args)

    for r in rows(_db("public.db", "PUBLIC_DB"), "symbol, name, mcap, updated", "coins", "mint", red="mcap DESC"):
        add(r["mint"], r["symbol"], r["name"], mc=r["mcap"], mc_ts=r["updated"])
    from ui import midcaplist
    try:
        mdb = midcaplist.paths().get("midcap")
    except Exception:  # noqa: BLE001
        mdb = None
    for r in rows(mdb, "symbol", "tokens", "mint", ime=False, red="mcap DESC"):
        add(r["mint"], r["symbol"], None)
    for r in rows(data.HYPE_DB, "symbol, name, url, MAX(ts) AS ts", "hype_signals", red="MAX(ts) DESC",
                  grupa="GROUP BY token", n=40):
        add(r["mint"], r["symbol"], r["name"], r["ts"], r["url"])
    for r in rows(_db("dugo.db", "DUGO_DB"), "symbol, name, mcap, last_dex", "tokens", "mint", red="mcap DESC"):
        add(r["mint"], r["symbol"], r["name"], mc=r["mcap"], mc_ts=r["last_dex"])
    for r in rows(_db("kol.db", "KOL_DB"), "symbol, name, updated AS ts", "tokens", red="updated DESC"):
        add(r["mint"], r["symbol"], r["name"], r["ts"])
    for r in rows(data.PAPER_DB, "symbol, first_ts AS ts, url", "candidates", ime=False, red="first_ts DESC"):
        add(r["mint"], r["symbol"], None, r["ts"], r["url"])
    f = fold(q)
    # 28.12.: the list of 20 and those near it: ACT, which no other database has to hold, was not found even by its whole address
    try:
        from kvaliteta import top20, vrata
        from veliki import dodatni
        for r in rows(dodatni.db_path(), "symbol, mcap, last_ts", "tokens", "mint", ime=False, red="mcap DESC"):
            add(r["mint"], r["symbol"], None, mc=r["mcap"], mc_ts=r["last_ts"])
        lista = top20.mjesta()
        klase = vrata.klase_za(lista)
        for m, r in lista.items():
            k = klase.get(m) or {}
            if m == q or not adr and any(f in fold(x) for x in (r["simbol"], k.get("name"))):
                add(m, r["simbol"], k.get("name"), mc=k.get("mcap"), mc_ts=k.get("ts"))
    except Exception as e:  # noqa: BLE001 - the rest is found without the list
        print(f"trazi: popis: {type(e).__name__}: {e}"[:200], flush=True)
    # 25.12. (vlasnik: "kompletno izbaciti sa stranice"): a token that looks staged is found only by its full address,
    # marked, because a person checking a scam needs its warning page; a name or ticker never offers it
    try:
        from kvaliteta import zdravlje
        lose = zdravlje.nezdravi(list(found))
    except Exception:  # noqa: BLE001
        lose = set()
    if not adr:
        found = {m: t for m, t in found.items() if m not in lose}
    mc = _vrijednosti(found)
    # 25.12. (review): a real token whose reading is some days old stood below its copies, and a copy was called the
    # largest. Its last stored value keeps its place (never printed), and the label needs to beat every stored value
    bilo = {m: t.pop("bilo") for m, t in found.items()}
    for m, xs in _spremljene(found).items():
        bilo[m] += xs
    red = {m: mc.get(m) or max((v for v, ts in xs if ts >= now - MC_RED_S), default=0) for m, xs in bilo.items()}

    def rank(t):
        s, n = fold(t["sym"]), _sym(fold(t["name"]))
        # the whole symbol or name first; among equals the largest market value (a copy is never above the token it
        # copies), then the most recently seen
        return (t["mint"] in lose, 0 if f in (s, n) else 1 if s.startswith(f) else 2, -red[t["mint"]], -t["ts"])
    out = sorted(found.values(), key=rank)
    imena = {}
    for t in out:
        if t["sym"]:
            imena.setdefault(fold(t["sym"]), []).append(max([mc.get(t["mint"]) or 0] + ([] if mc.get(t["mint"]) else [v for v, _ in bilo[t["mint"]]])))
    out = out[:limit]
    bez = tuple(t["mint"] for t in out if not t["name"])
    if bez:   # the midcap table holds no name; the call and token-page databases may (by key)
        ime = {r["token"]: r["name"] for r in _rows(_db("kol.db", "KOL_DB"), "SELECT token, name FROM tokens WHERE token "
                                                    f"IN ({','.join('?' * len(bez))})", bez) if r["name"]}
        for t in out:
            if not t["name"]:
                try:
                    t["name"] = ime.get(t["mint"]) or midcaplist.info(t["mint"])[1]
                except Exception:  # noqa: BLE001 - a row without a name still has its address
                    pass
    from ui import redak as R
    for t in out:
        t["mc"] = v = mc.get(t["mint"])
        isti = imena.get(fold(t["sym"])) or []
        t["src"] = [R.usd(v)] if v else [BEZ_MC]
        if v and len(isti) > 1 and v == max(isti):
            t["src"].append(NAJVECI)
        t["oprez"] = t["mint"] in lose
    return out


# ---------- KOL-ovi and novčanici ----------

def kols(q, limit=8):
    q = q.strip().lstrip("@")
    if len(q) < 2:
        return []
    like = f"%{q}%"
    rows = _rows(_db("kol.db", "KOL_DB"), "SELECT handle, name, followers FROM kols WHERE (handle LIKE ? OR name LIKE ?) "
                                          "AND handle NOT LIKE 'tg:%' "   # 26.12.: no Telegram channels in the app
                                          "ORDER BY COALESCE(followers, 0) DESC LIMIT ?", (like, like, limit))
    f = fold(q)
    rows.sort(key=lambda r: 0 if fold(re.sub(r"^w:", "", r["handle"])) == f else 1)
    return [{"handle": r["handle"], "name": r["name"], "followers": r["followers"],
             "label": ("👛 " + r["handle"][2:]) if r["handle"].startswith("w:") else "@" + r["handle"]} for r in rows]


def wallets(q, limit=8):
    q = q.strip()
    out, seen = [], set()
    if len(q) >= 3:  # tracked KOL wallets by their name
        for r in _rows(_db("kol.db", "KOL_DB"), "SELECT wallet, label FROM kol_wallets WHERE label LIKE ? OR wallet LIKE ? "
                                                "LIMIT ?", (f"%{q}%", f"{q}%", limit)):
            seen.add(r["wallet"])
            out.append({"wallet": r["wallet"], "label": r["label"]})
    if len(q) >= 4 and re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]+", q):  # registry by the start of the address
        for r in _rows(data.WALLET_DB, "SELECT wallet FROM wallets WHERE wallet >= ? AND wallet < ? LIMIT ?",
                       (q, q + "￿", limit)):
            if r["wallet"] not in seen:
                seen.add(r["wallet"])
                out.append({"wallet": r["wallet"], "label": None})
    return out[:limit]


def search(q):
    q = (q or "").strip()[:80]
    if not q:
        return {"q": q, "pages": [], "projekti": [], "tokens": [], "kols": [], "wallets": [], "addr": False}
    key = q.lower()
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and now - hit[0] < TTL:
            return hit[1]
    res = {"q": q, "pages": pages(q), "addr": bool(ADDR.match(q))}
    from ui import projektistr
    res["projekti"] = projektistr.trazi(q)
    res["tokens"] = tokens(q) if len(q) >= 2 else []
    res["kols"] = kols(q)
    res["wallets"] = wallets(q)
    with _LOCK:
        if len(_CACHE) > 300:
            _CACHE.clear()
        _CACHE[key] = (now, res)
    return res


def api(q):
    return json.dumps(search(q), ensure_ascii=False)


NIJE = " " + badge("nije prošao provjeru", "warn")


def page(qs, novi=False):
    """novi: in the words of the new look (ui/ekran.py)."""
    q = (qs.get("q") or "").strip()
    form = (f'<form action=/trazi class="sform card"><input name=q value="{esc(q)}" placeholder="Token, adresa, KOL, '
            'novčanik ili stranica…" autofocus><button type=submit>Traži</button></form>')
    if not q:
        return "Traži", ("<h1>Traži</h1>" + form + "<p class=mut>Upiši ime ili ticker tokena (npr. Fartcoin), adresu tokena "
                         f"ili novčanika, ime KOL-a ili ime stranice (npr. {'coini' if novi else 'tokeni'}).</p>")
    r = search(q)
    svoj = " translate=no" if novi else ""         # these come in the language of the reader
    if novi:
        r = {**r, "pages": pages(q, PET_NOVI)}
    b = ["<h1>Traži</h1>", form]
    n = 0
    if r["pages"]:
        n += len(r["pages"])
        b.append("<h2>Stranice</h2><div class=mapgrid>" + "".join(
            f'<a class=mapcard href="{p["href"]}"><span class=mi>{p["icon"]}</span><b{svoj}>{esc(p["name"])}</b>'
            f'<span class=mut{svoj}>{esc(p["desc"])}</span></a>' for p in r["pages"]) + "</div>")
    if r["projekti"]:   # 27.12.: the pages of the serious projects, above the tokens of the same name
        n += len(r["projekti"])
        b.append(f"<h2>{'Coini' if novi else 'Projekti'}</h2><ul class=sres>" + "".join(
            f'<li><a href="{p["href"]}"><b{" translate=no" if "(" not in p["ime"] else ""}>{esc(p["ime"])}</b></a> <span class=mut translate=no>{esc(p["simbol"])}</span><div class=mut style="font-size:12px">'
            f'{esc(p["vrsta"])}</div></li>' for p in r["projekti"]) + "</ul>")
    if r["tokens"]:
        n += len(r["tokens"])
        rows = "".join(
            f'<li><a href="/token/{quote(t["mint"])}"><b translate=no>{esc(t["sym"] or t["mint"][:6])}</b></a>'
            + "".join(f" · <span>{esc(x)}</span>" for x in t["src"])
            + f'{NIJE if t["oprez"] else ""} {ext_icons(t["mint"], t["url"])}<div class=mut style="font-size:12px">'
            + (f'<span translate=no>{esc(t["name"])}</span> · ' if t["name"] and fold(t["name"]) != fold(t["sym"]) else "")
            + f'<code>{esc(t["mint"])}</code></div></li>' for t in r["tokens"])
        b.append(f"<h2>{'Memecoini' if novi else 'Tokeni'}</h2><ul class=sres>{rows}</ul>")
    if r["kols"]:
        n += len(r["kols"])
        rows = "".join(f'<li><a href="/kol/{quote(k["handle"])}"><b>{esc(k["label"])}</b></a> <span class=mut>'
                       f'{esc(k["name"] or "")}{" · " + format(k["followers"], ",") + " pratitelja" if k["followers"] else ""}'
                       f'</span></li>' for k in r["kols"])
        b.append(f"<h2>KOL-ovi i kanali</h2><ul class=sres>{rows}</ul>")
    if r["wallets"]:
        n += len(r["wallets"])
        rows = "".join(f'<li><a href="/wallet/{quote(w["wallet"])}"><code>{esc(w["wallet"])}</code></a>'
                       f'{" <span class=mut>" + esc(w["label"]) + "</span>" if w["label"] else ""}</li>'
                       for w in r["wallets"])
        b.append(f"<h2>Novčanici</h2><ul class=sres>{rows}</ul>")
    if r["addr"]:
        b.append(f'<div class=card>Ovo izgleda kao adresa na Solani. Otvori je kao '
                 f'<a href="/token/{quote(q)}">token</a> ili kao <a href="/wallet/{quote(q)}">novčanik</a>.</div>')
    elif not n:
        b.append("<p class=mut>Ništa nije pronađeno. Probaj kraći dio imena, ticker bez $ ili cijelu adresu.</p>")
    return "Traži", "".join(b)
