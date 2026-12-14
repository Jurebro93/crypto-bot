"""Check a graduated token (Long Tail plus, 8.12.2026): one field, one answer.

  /graduation-survival/check, /hr/provjera-bondanja

The visitor pastes a token address and gets one sentence (graduated from which launchpad, how long ago, alive or dead
by the tracker's rule, price now and peak against the graduation price), two or three reasons in plain words and links
to check it himself. The work is done by longtail/check.check (database first, then at most 2 CoinGecko calls and 1
Solana read, sent once more when the node does not answer in time, with its own cap, breakers, per-visitor limit and
bot rule); this module only renders. Under the headline a
small inline SVG draws the token's path since graduation from the points the check returned (spark_svg, 0 calls).

Never: the pasted text in the URL path (the form is a POST to the same path), the pasted text echoed back when it is
not a token, a wallet address on the page (exceptions: owner 8.12.2026, the wallet that launched the token, as a
block explorer link next to counts and dates of its earlier graduations, see _creator; owner 9.12.2026, Hackathon
klaster, the first buyers after graduation with their earlier record, see _first10), anything stored. GET carries only what our own links carry: ?token=<mint>,
?pool=<pool> (the pool is resolved from the tracker's database only) and ?example=rug|creator (9.12., HK5: a real
graduation the tracker picked, resolved again on each request; the link itself carries no address). The page is noindex, nofollow, no-store,
without a canonical link, not in the sitemap; run_ui calls handle() before ui/public.route (integrator hook).
"""
import math
import os
import re
import time

from ui.html import esc

PATHS = {"en": "/graduation-survival/check", "hr": "/hr/provjera-bondanja"}
MAX_INPUT = 200   # bytes of the form field that are read at all
ADDR = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
CONFIRMED = ("graduated", "on_curve", "not_launchpad", "not_indexed")   # states whose mint is a known token
CG_API = "https://www.coingecko.com/en/api/"
CANON_RE = re.compile(r'<link rel=canonical href="[^"]*">')

T = {
    "en": {
        "title": "Check a graduated token",
        "desc": "Paste a Solana token address and see if it graduated from pump.fun, letsbonk or bags, if it is still "
                "alive by the tracker's rule and what Solana says now.",   # fits ui/public.DESC_MAX, not cut
        "crumb": "Graduation survival",
        "h1": "Check a graduated token",
        "lead": "Paste the token address. In a few seconds you see if it graduated, whether it is still alive by the "
                "tracker's rule, how similar graduations fared and what Solana says right now.",
        "label": "Paste the token address",
        "ph": "Token address (mint)",
        "btn": "Check",
        "example": "Try the latest graduation",
        # 9.12. (HK5): two more one-click examples, each a real graduation from the tracker (the link names only its kind)
        "ex_rug": "A rug in the first 6 hours",
        "ex_creator": ("From a wallet with {n} earlier graduation", "From a wallet with {n} earlier graduations"),
        "nothing_kept": "Nothing you paste is stored. A wallet address gets no answer.",
        "checked": "Checked at {t}",
        "f_lp": "Launchpad", "f_at": "Graduated at", "f_fdv0": "FDV at graduation", "f_fdvn": "FDV now",
        "f_fdv7": "FDV at 7 days", "f_liq": "Liquidity (CoinGecko)", "f_noliq": "no liquidity",
        # 9.12. (HK5): what this one answer took from outside, counted as the check made it (no extra call)
        "calls": "This answer took {x}.", "calls_and": " and ", "calls_none": "Answered from our database, no outside call.",
        "calls_recent": "No new outside call: this answer reuses a check from the last few minutes.",
        "calls_cg": ("{n} CoinGecko call", "{n} CoinGecko calls"), "calls_rpc": ("{n} Solana read", "{n} Solana reads"),
        # 14.12. (judge check): a read the node did not answer is said so, never counted as a read the answer rests on
        "calls_rpc_na": ("{n} Solana read that got no answer", "{n} Solana reads that got no answer"),
        "links": "Check it yourself",
        "l_mint": "Token on Solscan", "l_pool": "Pool on Solscan", "l_gt": "Pool on GeckoTerminal",
        "copy": "Link to this check",
        "still": "What the tracker already knows is shown below.",
        "credit": "Data by CoinGecko API",
        "onchain": "Onchain reads: Solana mainnet (public RPC)",
        "back": "Back to the graduation survival tracker",
        "nfa": "Past measurements, not a promise about this token. Not financial advice.",   # 9.12. (HK-STRANICE)
        "fail": "This check could not be finished right now. Try again in a few minutes.",
        "pool_unknown": "The tracker does not know the pool in this link. Paste the token address instead.",
        # HK-PLUS-GRAF: the small chart under the headline (no number but the axis ages and the 1x line)
        "sp_cap": "Price since graduation, hourly candles, CoinGecko",
        "sp_cap_reads": "Price since graduation, the tracker's price reads, CoinGecko",
        "sp_cap_any": "Price since graduation, CoinGecko",
        "sp_title": "Price since graduation as a multiple of the graduation price. The dashed line is the graduation "
                    "price, the dot is the peak.",
        "sp_title_dead": " The red line marks when the token became dead by the tracker's rule.",
        "sp_dead": "dead by the tracker's rule",
    },
    "hr": {
        "title": "Provjeri bondani token",
        "desc": "Zalijepi adresu Solana tokena i vidi je li bondao s pump.funa, letsbonka ili bagsa, je li po pravilu "
                "trackera još živ i što Solana kaže upravo sada.",
        "crumb": "Preživljavanje nakon bondanja",
        "h1": "Provjeri bondani token",
        "lead": "Zalijepi adresu tokena. Za nekoliko sekundi vidiš je li bondao, je li po pravilu trackera još živ, "
                "kako su prošla slična bondanja i što Solana kaže upravo sada.",
        "label": "Zalijepi adresu tokena",
        "ph": "Adresa tokena (mint)",
        "btn": "Provjeri",
        "example": "Probaj zadnje bondanje",
        "ex_rug": "Rug u prvih 6 sati",
        "ex_creator": ("Od novčanika s {n} ranijim bondanjem", "Od novčanika s {n} ranija bondanja",
                       "Od novčanika s {n} ranijih bondanja"),
        "nothing_kept": "Ništa što zalijepiš ne spremamo. Za adresu novčanika nema odgovora.",
        "checked": "Provjereno {t}",   # the time already reads "8. 12. 2026. u 10:09 UTC"
        "f_lp": "Launchpad", "f_at": "Bondao", "f_fdv0": "FDV pri bondanju", "f_fdvn": "FDV sada",
        "f_fdv7": "FDV nakon 7 dana", "f_liq": "Likvidnost (CoinGecko)", "f_noliq": "nema likvidnosti",
        "calls": "Za ovaj odgovor: {x}.", "calls_and": " i ", "calls_none": "Odgovoreno iz naše baze, bez vanjskog poziva.",
        "calls_recent": "Bez novog vanjskog poziva: ovaj odgovor koristi provjeru iz zadnjih nekoliko minuta.",
        "calls_cg": ("{n} poziv CoinGecku", "{n} poziva CoinGecku", "{n} poziva CoinGecku"),
        "calls_rpc": ("{n} čitanje sa Solane", "{n} čitanja sa Solane", "{n} čitanja sa Solane"),
        "calls_rpc_na": ("{n} čitanje sa Solane bez odgovora", "{n} čitanja sa Solane bez odgovora",
                         "{n} čitanja sa Solane bez odgovora"),
        "links": "Provjeri sam",
        "l_mint": "Token na Solscanu", "l_pool": "Pool na Solscanu", "l_gt": "Pool na GeckoTerminalu",
        "copy": "Poveznica na ovu provjeru",
        "still": "Ispod je ono što tracker već zna.",
        "credit": "Data by CoinGecko API",
        "onchain": "Čitanja s lanca: Solana mainnet (javni RPC)",
        "back": "Natrag na tracker preživljavanja nakon bondanja",
        "nfa": "Prošla mjerenja, ne obećanje za ovaj token. Nije financijski savjet (Not financial advice).",
        "fail": "Provjeru trenutno nije moguće dovršiti. Pokušaj ponovno za nekoliko minuta.",
        "pool_unknown": "Tracker ne poznaje pool iz ove poveznice. Umjesto nje zalijepi adresu tokena.",
        "sp_cap": "Cijena od bondanja, satne svijeće, CoinGecko",
        "sp_cap_reads": "Cijena od bondanja, trackerova očitanja cijene, CoinGecko",
        "sp_cap_any": "Cijena od bondanja, CoinGecko",
        "sp_title": "Cijena od bondanja kao višekratnik cijene pri bondanju. Isprekidana crta je cijena pri bondanju, "
                    "točka je vrh.",
        "sp_title_dead": " Crvena crta označava kad je token po pravilu trackera postao mrtav.",
        "sp_dead": "mrtav po pravilu trackera",
    },
}

CSS = """<style>
.ltc-f{display:flex;flex-direction:column;gap:8px;margin:6px 0 10px;max-width:640px}
.ltc-f label{font-weight:650}.ltc-f input[type=text]{font-size:16px;padding:12px 14px;border:1px solid var(--line);
border-radius:12px;width:100%;box-sizing:border-box;font-family:ui-monospace,Menlo,monospace}
.ltc-f button{align-self:flex-start;font-size:16px;padding:10px 22px;border-radius:12px;border:0;background:var(--acc);
color:#fff;font-weight:650;cursor:pointer}
.ltc-ex,.ltc-nk,.ltc-t,.ltc-cl{color:var(--mut);font-size:14px;margin:4px 0}
.ltc-res{border:1px solid var(--line);border-radius:18px;background:#fff;padding:16px;margin:12px 0;max-width:760px}
.ltc-h{font-size:19px;font-weight:700;line-height:1.4;margin:0 0 8px;overflow-wrap:anywhere}
.ltc-nm{font-size:15px;margin:0 0 4px;overflow-wrap:anywhere}
.ltc-res ul{margin:8px 0 8px 18px;padding:0}.ltc-res li{margin:4px 0;line-height:1.5;overflow-wrap:anywhere}
.ltc-fx{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.ltc-fx div{border:1px solid var(--line);border-radius:12px;
padding:8px 12px;background:var(--soft);min-width:0}.ltc-fx b{display:block;font-size:15px}
.ltc-fx span{color:var(--mut);font-size:13px}
.ltc-ln{display:flex;flex-wrap:wrap;gap:6px 16px;margin:8px 0;font-size:14.5px}.ltc-ln a{color:var(--acc)}
.ltc-cp input{font-size:16px;width:100%;box-sizing:border-box;padding:8px 10px;border:1px solid var(--line);
border-radius:10px;font-family:ui-monospace,Menlo,monospace}
.ltc-cr{color:var(--mut);font-size:13.5px;margin:14px 0 0}.ltc-cr a{color:var(--acc)}
.ltc-cb{margin:12px 0 6px}.ltc-cb h2{font-size:16px;line-height:1.35;margin:0 0 2px}.ltc-cb p{margin:4px 0;
line-height:1.5;overflow-wrap:anywhere}.ltc-cb a{color:var(--acc)}.ltc-cb li span{color:var(--mut);font-size:14px}
.ltc-cb code{font-family:ui-monospace,Menlo,monospace;font-size:14.5px}
.ltc-rug{margin:8px 0;line-height:1.5;font-weight:600}.ltc-rug[data-rug=young],.ltc-rug[data-rug=unknown]{
font-weight:400;color:var(--mut)}
.ltc-sl{margin:12px 0 6px}.ltc-sl h2{font-size:16px;line-height:1.35;margin:0 0 2px}.ltc-sl p{margin:4px 0;
line-height:1.5;overflow-wrap:anywhere}.ltc-scroll{overflow-x:auto;max-width:100%}
.ltc-sl table{border-collapse:collapse;font-size:14px;margin:6px 0}.ltc-sl th,.ltc-sl td{padding:4px 12px 4px 0;
text-align:left;border-bottom:1px solid var(--line)}.ltc-sl .num{text-align:right;font-variant-numeric:tabular-nums}
.ltc-fb table{border-collapse:collapse;font-size:14px;margin:6px 0}.ltc-fb th,.ltc-fb td{padding:4px 12px 4px 0;
text-align:left;border-bottom:1px solid var(--line)}.ltc-fb .num{text-align:right;font-variant-numeric:tabular-nums}
.ltc-sp{margin:10px 0 8px;max-width:400px}.ltc-sp svg{display:block;width:100%;height:auto;max-width:100%}
.ltc-sp text{font:12px Inter,system-ui,sans-serif;fill:var(--mut)}.ltc-sp .ax{stroke:var(--line)}
.ltc-sp .gl{stroke:var(--line)}.ltc-sp .r{stroke:var(--mut)}
.ltc-sp figcaption{color:var(--mut);font-size:13px;margin:2px 0 0}
@media(max-width:520px){.ltc-res{padding:12px}.ltc-h{font-size:17px}.ltc-fx div{flex:1 1 100%}}
</style>"""


def is_path(path):
    return path in (PATHS["en"], PATHS["hr"])


def _addr(x):
    return x if isinstance(x, str) and ADDR.fullmatch(x) else None


def _base():
    return os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")


def _utc(ts, lang):
    t = time.gmtime(ts)
    if lang == "en":
        return time.strftime("%d %b %Y, %H:%M UTC", t).lstrip("0")
    return f"{t.tm_mday}. {t.tm_mon}. {t.tm_year}. u {t.tm_hour:02d}:{t.tm_min:02d} UTC"


def _example_pool():
    """The pool of the latest graduation, from the tracker's computed summary (0 outside calls), or None."""
    try:
        from ui import longtailpub as LT
        data, state = LT.summary()
        if state != "ok" or not isinstance(data, dict):
            return None
        latest = data.get("latest") or []
        return _addr((latest[0] or {}).get("pool")) if latest else None
    except Exception:  # noqa: BLE001 - the form works without the example
        return None


EXAMPLES = ("rug", "creator")


def examples():
    """9.12. (HK5): the one-click examples, from the tracker's computed summary (0 outside calls): {"rug": pool or None,
    "creator": (pool, earlier graduations) or None}. A link to one carries only its kind (?example=rug), never the
    address, so the judges' page can show it; the check resolves the kind again when it is opened."""
    out = {"rug": None, "creator": None}
    try:
        from ui import longtailpub as LT
        data, state = LT.summary()
        if state != "ok" or not isinstance(data, dict):
            return out
        ex = (data.get("lt2") or {}).get("examples")
        ex = ex if isinstance(ex, dict) else {}
        out["rug"] = _addr(ex.get("rug"))
        cr = ex.get("creator") if isinstance(ex.get("creator"), dict) else {}
        prior = cr.get("prior")
        if _addr(cr.get("pool")) and isinstance(prior, int) and not isinstance(prior, bool) and prior > 0:
            out["creator"] = (cr["pool"], prior)
    except Exception:  # noqa: BLE001 - the page works without the examples
        pass
    return out


def example_links(lang, ex=None):
    """[(href, label)] of the examples that exist now, in EXAMPLES order; [] when there is none."""
    ex = examples() if ex is None else ex
    t, path, out = T[lang], PATHS[lang], []
    if ex.get("rug"):
        out.append((f"{path}?example=rug", t["ex_rug"]))
    if ex.get("creator"):
        out.append((f"{path}?example=creator", _form_n(ex["creator"][1], t["ex_creator"], lang)))
    return out


def _example_by_kind(kind):
    """The pool behind ?example=<kind> now, or None (an unknown kind, or no such graduation yet)."""
    if kind not in EXAMPLES:
        return None
    v = examples().get(kind)
    return v[0] if isinstance(v, tuple) else v


def _form(lang, example=True):
    t, path = T[lang], PATHS[lang]
    ex = ""
    if example:
        pool = _example_pool()
        links = ([(f"{path}?pool={pool}", t["example"])] if pool else []) + example_links(lang)
        if links:
            ex = "<p class=ltc-ex>" + " · ".join(f"<a href=\"{esc(h)}\" rel=nofollow>{esc(x)} →</a>"
                                                 for h, x in links) + "</p>"
    # the field is always empty: nothing pasted is ever written back into the page
    return (f"<form class=ltc-f method=post action=\"{path}\"><label for=ltc-token>{esc(t['label'])}</label>"
            f"<input type=text id=ltc-token name=token maxlength={MAX_INPUT} autocomplete=off autocapitalize=off "
            f"spellcheck=false placeholder=\"{esc(t['ph'])}\" required><button type=submit>{esc(t['btn'])}</button>"
            f"</form>{ex}<p class=ltc-nk>{esc(t['nothing_kept'])}</p>")


def _usd(x, lang):
    """The tracker's dollar format; in HR with a decimal comma, like the multiples and shares in the same block."""
    from ui import longtailpub as LT
    s = LT._usd(x)
    return s if lang == "en" else s.replace(".", ",")


def _facts(res, lang):
    t, out = T[lang], []
    if res.get("launchpad"):
        out.append((t["f_lp"], res["launchpad"]))
    if res.get("created_ts") and res.get("state") == "graduated":
        out.append((t["f_at"], _utc(res["created_ts"], lang)))
    fdv0, fate = res.get("fdv0"), res.get("fate") or {}
    if fdv0:
        out.append((t["f_fdv0"], _usd(fdv0, lang)))
        if fate.get("now_x") is not None:
            past = (res.get("age_h") or 0) >= 168
            out.append((t["f_fdv7" if past else "f_fdvn"], _usd(fdv0 * fate["now_x"], lang)))
    liq = res.get("liq_usd")
    if isinstance(liq, (int, float)) and not isinstance(liq, bool) and liq == liq:   # unknown (None): nothing
        out.append((t["f_liq"], _usd(liq, lang) if liq >= 1 else t["f_noliq"]))     # below 1 $: words, never "0 $"
    if not out:
        return ""
    return "<div class=ltc-fx>" + "".join(f"<div><span>{esc(k)}</span><b>{esc(v)}</b></div>" for k, v in out) + "</div>"


def _form_n(n, forms, lang):
    """"1 CoinGecko call" / "2 CoinGecko calls"; HR with its three forms (1 poziv, 2 poziva, 5 poziva)."""
    if lang == "hr":
        from ui import longtailpub as LT
        return LT._hr_form(n, *forms).format(n=n)
    return (forms[0] if n == 1 else forms[1]).format(n=n)


def calls_line(res, lang):
    """9.12. (HK5): one line under the result: the CoinGecko calls and Solana reads this answer made (as longtail/check
    counted them while it made them), or "answered from our database" when it made none (for a token outside the
    sample: "reuses a check from the last few minutes"). "" when there is nothing to
    say (no count, or an input that got no answer: invalid, busy, unavailable)."""
    t, c = T[lang], res.get("calls")
    if not isinstance(c, dict):
        return ""
    cg, rpc = (c.get(k) if isinstance(c.get(k), int) and not isinstance(c.get(k), bool) else 0 for k in ("cg", "rpc"))
    if cg <= 0 and rpc <= 0:
        if res.get("state") in (None, "invalid", "busy", "unavailable"):
            return ""
        # a token outside our sample answered without a call came from the check's short memory of an earlier
        # answer (its CoinGecko part), not from our database
        recent = c.get("cached") is True and not res.get("in_sample")
        return f"<p class=ltc-cl>{esc(t['calls_recent' if recent else 'calls_none'])}</p>"
    sol = res.get("solana") if isinstance(res.get("solana"), dict) else {}
    # the check's own marks of a read that failed: no Solana part at all, or one kept from an earlier check
    rpc_key = "calls_rpc_na" if sol.get("error") or sol.get("reused") == "no_answer" else "calls_rpc"
    bits = ([_form_n(cg, t["calls_cg"], lang)] if cg > 0 else []) \
        + ([_form_n(rpc, t[rpc_key], lang)] if rpc > 0 else [])
    return f"<p class=ltc-cl>{esc(t['calls'].format(x=t['calls_and'].join(bits)))}</p>"


def _links(res, lang):
    t = T[lang]
    mint = _addr(res.get("mint")) if res.get("state") in CONFIRMED else None
    pool = _addr(res.get("pool")) if mint else None
    ln = []
    if mint:
        ln.append((f"https://solscan.io/token/{mint}", t["l_mint"]))
    if pool:
        ln.append((f"https://solscan.io/account/{pool}", t["l_pool"]))
        ln.append((f"https://www.geckoterminal.com/solana/pools/{pool}", t["l_gt"]))
    if not ln:
        return ""
    a = "".join(f"<a href=\"{u}\" rel=\"nofollow noopener\" target=_blank>{esc(x)}</a>" for u, x in ln)
    return f"<p class=ltc-t>{esc(t['links'])}:</p><div class=ltc-ln>{a}</div>"


def _copy(res, lang, path):
    mint = _addr(res.get("mint")) if res.get("state") in CONFIRMED else None
    if not mint:
        return ""
    url = f"{_base()}{path}?token={mint}"
    return (f"<div class=ltc-cp><p class=ltc-t>{esc(T[lang]['copy'])}</p>"
            f"<input type=text readonly value=\"{esc(url)}\" aria-label=\"{esc(T[lang]['copy'])}\"></div>")


def short_addr(a):
    """AbCd…WxYz: how an address is written on the page (the full one is in the link and its title)."""
    return f"{a[:4]}…{a[-4:]}"


def _creator(res, lang):
    """LT2: who launched the token and how that wallet's earlier graduations ended, as the core returned it (database
    only, 0 outside calls), or "". The one wallet address on this page (owner, 8.12.2026): a link to the block
    explorer with the full address in its title, no label on the wallet and no link to a person."""
    try:
        from longtail import check as K
        from ui import longtailpub as LT
        c = K.creator_lines(res, lang)
        if not c:
            return ""
        t = K.T[lang]
        w = _addr(c.get("wallet"))
        who = esc(c["who"])
        if w and "{w}" in c["who"]:
            a = (f"<a href=\"https://solscan.io/account/{w}\" rel=\"nofollow noopener\" target=_blank "
                 f"title=\"{w}\"><code>{esc(short_addr(w))}</code></a>")
            who = esc(c["who"]).replace("{w}", a)
        elif "{w}" in c["who"]:
            return ""
        out = [f"<div class=ltc-cb><h2>{esc(t['cr_h'])}</h2><p>{who}</p>"]
        if c["facts"]:
            out.append(f"<p>{esc(' '.join(c['facts']))}</p>")
        rows = []
        for r in c["rows"]:
            pool = _addr(r.get("pool"))
            name = esc((r.get("name") or "").strip()[:40] or "?")
            link = f"<a href=\"{PATHS[lang]}?pool={pool}\">{name}</a>" if pool else name
            rows.append(f"<li>{link} <span>{esc(r['text'])}</span></li>")
        if rows:
            out.append("<ul>" + "".join(rows) + "</ul>")
        if c["note"] or c["facts"]:
            note = esc(t["cr_note"]) + " " if c["note"] else ""
            out.append(f"<p class=ltc-t>{note}<a href=\"{LT.PUB[lang]}#method\">{esc(t['cr_method'])}</a></p>")
        out.append("</div>")
        return "".join(out)
    except Exception:  # noqa: BLE001 - the result stands without the block
        return ""


def _first10(res, lang):
    """10.12. (Helius plan): the first buyers after graduation and each one's earlier record, as the core returned them
    (database and the analysis' first-buyer file only, 0 outside calls), or "". Owner, 9.12. (Hackathon klaster):
    addresses as links to the block explorer with the full address in the title, no label on any wallet."""
    try:
        from longtail import check as K
        c = K.first10_lines(res, lang)
        if not c or c["state"] == "none":   # nothing read for this pool yet: no block rather than a promise
            return ""
        if c["state"] != "ok":
            return f"<div class=ltc-cb><h2>{esc(c['h'])}</h2><p class=ltc-t>{esc(c['msg'])}</p></div>"
        t = K.T[lang]
        rows = []
        for r in c["rows"]:
            w = _addr(r.get("wallet"))
            who = (f"<a href=\"https://solscan.io/account/{w}\" rel=\"nofollow noopener\" target=_blank "
                   f"title=\"{w}\"><code>{esc(short_addr(w))}</code></a>" if w else f"<span>{esc(t['fb_hidden'])}</span>")
            rows.append(f"<tr><td>{who}</td><td class=num>{esc(r['after'])}</td><td class=num>{esc(r['n'])}</td>"
                        f"<td class=num>{esc(r['x2'])}</td><td class=num>{esc(r['dead'])}</td></tr>")
        th = "".join(f"<th{' class=num' if i else ''}>{esc(h)}</th>" for i, h in enumerate(c["th"]))
        link = ""
        try:
            from ui import hkpages
            link = (f" <a href=\"{hkpages.path_of('what', lang)}#tested\">{esc(t['fb_link'])} →</a>")
        except Exception:  # noqa: BLE001 - the block stands without the link
            link = ""
        return (f"<div class='ltc-cb ltc-fb'><h2>{esc(c['h'])}</h2><p>{esc(c['lead'])}</p>"
                f"<div class=ltc-scroll><table><thead><tr>{th}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
                f"<p>{esc(c['sum'])}</p><p class=ltc-t>{esc(' '.join(x for x in (c['src'], c['note']) if x))}{link}</p>"
                "</div>")
    except Exception:  # noqa: BLE001 - the result stands without the block
        return ""


def _rug(res, lang):
    """LT2: one line saying whether the token was a rug in its first 6 hours (from the tracker's row), or ""."""
    try:
        from longtail import check as K
        line = K.rug_line(res, lang)
        state = (res.get("rug") or {}).get("state") or ""
        return f"<p class=ltc-rug data-rug=\"{esc(state)}\">{esc(line)}</p>" if line else ""
    except Exception:  # noqa: BLE001
        return ""


def _similar_long(res, lang):
    """LT2: similar graduations after 30, 60 and 90 days, the share that were rugs in their first 6 hours and the
    market value they were at just before the crash (summary only, 0 outside calls), or ""."""
    try:
        from longtail import check as K
        c = K.similar_long_lines(res, lang)
        if not c:
            return ""
        t = K.T[lang]
        out = [f"<div class=ltc-sl><h2>{esc(t['sl_h'])}</h2><p>{esc(c['days'])}"
               + (f" {esc(c['rug'])}" if c["rug"] else "") + "</p>"]
        if c["note"]:
            out.append(f"<p class=ltc-t>{esc(c['note'])}</p>")
        if c["where"]:
            rows = "".join(f"<tr><td>{esc(b)}</td><td class=num>{esc(n)}</td><td class=num>{esc(p)}</td></tr>"
                           for b, n, p in c["table"])
            out.append(f"<p>{esc(c['where'])}</p><div class=ltc-scroll><table><thead><tr>"
                       f"<th>{esc(t['sl_th_band'])}</th><th class=num>{esc(t['sl_th_n'])}</th>"
                       f"<th class=num>{esc(t['sl_th_share'])}</th></tr></thead><tbody>{rows}</tbody></table></div>")
        out.append("</div>")
        return "".join(out)
    except Exception:  # noqa: BLE001
        return ""


def _similar(res, lang, con):
    """HK-PLUS-SLICNI: earlier graduations like this one (database only, 0 outside calls), or ""."""
    try:
        from longtail import checkslicni as S
        return S.block(res, lang, con=con)
    except Exception:  # noqa: BLE001 - the result stands without the examples
        return ""


# ---------- HK-PLUS-GRAF: the token's path since graduation ----------------------------------------------------------
# One inline SVG in the tracker's style (ui/longtailpub.curve_svg: log1p time axis, no chart library, no script):
# the price as a multiple of the graduation price from hour 0 to the last point (at most the 7-day window), a dashed
# line at 1x, a dot at the peak and a red line where the tracker's rule counts the token dead. It draws the path the
# core already returned (0 outside calls). Text on it: the axis ages and "1x" only.

SP_W, SP_H = 360, 120                    # viewBox; the figure is at most 400 px wide (about 100-135 px high)
SP_L, SP_R, SP_TOP, SP_BOT = 30, 10, 22, 22
SP_MAX_H = 168.0                         # the tracker's 7-day window
SP_LOG = 10.0                            # a max/min ratio above this draws the y axis on a log scale
SP_FLOOR = 1e-3                          # the log axis' floor: a price below it sits on the bottom edge
SP_LINE, SP_DEAD = "#257de0", "#dc2626"   # contrast at least 3:1 on white and on the site's dark ink (#0b1220)
SP_CHAR = 6.5                            # viewBox units a character of 12 px text takes, at most


def _sp_points(path):
    """The core's (age_h, multiple) pairs as floats in age order; anything not a finite number >= 0 is left out."""
    out = []
    for p in path or ():
        try:
            a, m = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if math.isfinite(a) and math.isfinite(m) and a >= 0 and m >= 0:
            out.append((a, m))
    out.sort(key=lambda p: p[0])
    return out


def _sp_anchor(x, lo, hi, pad=14):
    return "start" if x - lo < pad else ("end" if hi - x < pad else "middle")


def spark_svg(path, dead_after_h, lang):
    """The token's path since graduation as one small inline SVG, or "" with fewer than 2 points.
    `path` is the core's [(age_h, price / graduation price)], `dead_after_h` the age at which the tracker's rule counts
    the token dead (None while alive)."""
    lang = "hr" if lang == "hr" else "en"
    t = T[lang]
    pts = _sp_points(path)
    if len(pts) < 2:
        return ""
    keep = [p for p in pts if p[0] <= SP_MAX_H]
    nxt = next((p for p in pts if p[0] > SP_MAX_H), None)
    if keep and nxt and keep[-1][0] < SP_MAX_H:   # the line ends at 7 days, not at the window's last candle past it
        (a0, m0), (a1, m1) = keep[-1], nxt
        keep.append((SP_MAX_H, m0 + (m1 - m0) * (SP_MAX_H - a0) / (a1 - a0)))
    pts = keep
    if pts and pts[0][0] > 0:   # hour 0 is the graduation price itself
        pts.insert(0, (0.0, 1.0))
    if len(pts) < 2 or pts[-1][0] <= 0:
        return ""
    xend = pts[-1][0]
    x0, x1, y0, y1 = SP_L, SP_W - SP_R, SP_TOP, SP_H - SP_BOT
    from ui import longtailpub as LT
    fx = lambda a: LT._xs(a, x0, x1, xend)  # noqa: E731

    ms = [m for _a, m in pts]
    hi, lo = max(max(ms), 1.0), min(min(ms), 1.0)
    if lo <= 0 or hi / lo > SP_LOG:   # a 20x pump or a fall to dust does not flatten the rest of the path
        flo = max(lo, SP_FLOOR)
        la, lb = math.log(flo), math.log(hi)
        fy = lambda m: y1 - (y1 - y0) * (math.log(max(m, flo)) - la) / (lb - la)  # noqa: E731
    else:
        fy = lambda m: y1 - (y1 - y0) * m / hi  # noqa: E731

    title = t["sp_title"]
    dead = None
    try:
        dead = float(dead_after_h) if dead_after_h is not None else None
    except (TypeError, ValueError):
        dead = None
    if dead is not None and not math.isfinite(dead):
        dead = None
    if dead is not None:
        title += t["sp_title_dead"]
    # Every attribute is quoted: an unquoted value before "/>" (stroke-width=1.5/>) keeps the element open in an HTML
    # page, and the axis labels after it would be swallowed as its children (the output parses as XML, see the tests).
    p = [f'<svg viewBox="0 0 {SP_W} {SP_H}" role="img" font-size="12" font-family="Inter,system-ui,sans-serif">'
         f'<title>{esc(title)}</title>']
    labels = [(0.0, "0 h")] + [(a, lab) for a, lab in ((24.0, "24 h"), (SP_MAX_H, "7 d")) if xend >= a]
    for a, _lab in labels[1:]:
        p.append(f'<line class="gl" x1="{fx(a):.1f}" x2="{fx(a):.1f}" y1="{y0}" y2="{y1}" stroke="#eef0f5"/>')
    p.append(f'<line class="ax" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}" stroke="#c9cfdb"/>')
    yr = fy(1.0)
    p.append(f'<line class="r" x1="{x0}" x2="{x1}" y1="{yr:.1f}" y2="{yr:.1f}" stroke="#5b6474" stroke-width="1" '
             f'stroke-dasharray="4 3"/>'
             f'<text x="{x0 - 5}" y="{yr + 4:.1f}" text-anchor="end" fill="#5b6474">1x</text>')
    if dead is not None:
        xd = fx(min(max(dead, 0.0), xend))
        # the label goes left of the line when it fits there, else right of it (6.5 units a character at 12 px is a
        # generous width, so either side stays inside the box)
        right = xd - 4 - SP_CHAR * len(t["sp_dead"]) >= 2
        p.append(f'<line class="d" x1="{xd:.1f}" x2="{xd:.1f}" y1="{y0 - 4}" y2="{y1}" stroke="{SP_DEAD}" '
                 f'stroke-width="1.5" stroke-dasharray="3 3"/>'
                 f'<text class="dl" x="{xd - 4 if right else xd + 4:.1f}" y="12" '
                 f'text-anchor="{"end" if right else "start"}" fill="#5b6474">{esc(t["sp_dead"])}</text>')
    d = " ".join(f"{fx(a):.1f},{fy(m):.1f}" for a, m in pts)
    p.append(f'<polyline fill="none" stroke="{SP_LINE}" stroke-width="2" stroke-linejoin="round" '
             f'stroke-linecap="round" points="{d}"/>')
    # the headline's peak: the first highest point up to the death age (analyze.fate stops there), else of the whole line
    cand = [q for q in pts if dead is None or q[0] <= dead + 0.01] or pts
    pa, pm = max(cand, key=lambda q: q[1])
    p.append(f'<circle class="pk" cx="{fx(pa):.1f}" cy="{fy(pm):.1f}" r="3.5" fill="{SP_LINE}" stroke="#fff" '
             f'stroke-width="1.5"/>')
    for a, lab in labels:
        xa = fx(a)
        p.append(f'<text x="{xa:.1f}" y="{SP_H - 7}" text-anchor="{_sp_anchor(xa, x0, x1)}" fill="#5b6474">{lab}'
                 f'</text>')
    p.append("</svg>")
    return "".join(p)


def _spark(res, lang):
    """The chart and its caption for a graduated token's result, or "" (no path, or fewer than 2 points)."""
    if res.get("state") != "graduated":
        return ""
    dead = (res.get("fate") or {}).get("dead_after_h")
    try:
        # LT2: a death after the chart's 7 days (day candles) is said in the headline; the chart draws no marker for it
        if dead is not None and float(dead) > SP_MAX_H + 3:
            dead = None
        svg = spark_svg(res.get("path") or [], dead, lang)
    except Exception:  # noqa: BLE001 - the result stands without the chart
        return ""
    if not svg:
        return ""
    cap = {"candles": "sp_cap", "reads": "sp_cap_reads"}.get(res.get("path_src"), "sp_cap_any")
    return f"<figure class=ltc-sp>{svg}<figcaption>{esc(T[lang][cap])}</figcaption></figure>"


NAME_MAX = 40   # characters of a token's name shown on the check


def token_name(res):
    """The token's name or symbol as its pool carries it ("NAME / SOL" without the quote side), cut to NAME_MAX
    characters, or "" (not a confirmed token, or no name)."""
    if res.get("state") not in CONFIRMED:
        return ""
    nm = " ".join(str(res.get("name") or "").split())
    if " / " in nm:
        nm = nm.rsplit(" / ", 1)[0].strip()
    return (nm[:NAME_MAX - 1].rstrip() + "…") if len(nm) > NAME_MAX else nm


def _result(res, lang, path, con=None):
    from longtail import check as K
    t, st = T[lang], res.get("state") or "unavailable"
    head = K.headline(res, lang)
    rs = K.reasons(res, lang)
    if res.get("note") == "pool_unknown":   # a ?pool= link the database does not know: nothing was asked outside, so
        head, rs = t["pool_unknown"], []    # no "CoinGecko has no pool" and no "Solana read unavailable"
    calm = st in ("busy", "unavailable") or res.get("limited") in ("cap", "busy", "paused")
    parts = [f"<section class=ltc-res data-state=\"{esc(st)}\">"]
    nm = token_name(res)
    if nm:   # 9.12. (main session): the token's own name or symbol, cut, above the result
        parts.append(f"<p class=ltc-nm><b>{esc(nm)}</b></p>")
    parts.append(f"<p class=ltc-h>{esc(head)}</p>")
    if calm and res.get("mint") and (rs or res.get("fate")):
        parts.append(f"<p class=ltc-t>{esc(t['still'])}</p>")
    parts.append(_spark(res, lang))   # HK-PLUS-GRAF: under the headline, above the reasons
    if rs:
        parts.append("<ul>" + "".join(f"<li>{esc(r)}</li>" for r in rs) + "</ul>")
    parts.append(_rug(res, lang))
    parts.append(_creator(res, lang))
    parts.append(_first10(res, lang))   # 10.12. (Helius plan)
    parts.append(_similar(res, lang, con))
    parts.append(_similar_long(res, lang))
    if res.get("checked_ts"):
        parts.append(f"<p class=ltc-t>{esc(t['checked'].format(t=_utc(res['checked_ts'], lang)))}</p>")
    parts.append(calls_line(res, lang))
    parts.append(_facts(res, lang))
    parts.append(_links(res, lang))
    parts.append(_copy(res, lang, path))
    parts.append("</section>")
    return "".join(parts)


def _hk_bar(lang):
    """9.12. (HK-STRANICE): the Hackathon cluster bar on top of the check ("" when ui/hkbar is missing or broken)."""
    try:
        from ui import hkbar
        return hkbar.bar(lang, "check")
    except Exception:  # noqa: BLE001 - the check never breaks because of the bar
        return ""


def _page(lang, body, name=""):
    from ui import longtailpub as LT
    from ui import public as P
    t = T[lang]
    head = (f"{CSS}{_hk_bar(lang)}<section class=ph1><div class=crumb><a href={LT.PUB[lang]}>{esc(t['crumb'])}</a> / "
            f"{esc(t['h1'])}</div><h1>{esc(t['h1'])}</h1><p class=lead>{esc(t['lead'])}</p></section>")
    foot = (f"<p class=ltc-cr><a href=\"{CG_API}\" rel=\"nofollow noopener\" target=_blank>{esc(t['credit'])}</a> · "
            f"{esc(t['onchain'])}</p><p class=ltc-cr>{esc(t['nfa'])}</p><p class=lt-cta><a href={LT.PUB[lang]}>{esc(t['back'])} →</a></p>")
    title = f"{name} · {t['title']}" if name else t["title"]
    html = P._shell(lang, title, t["desc"], PATHS["en"], PATHS["hr"], head + body + foot, noindex=True)
    # the shell's noindex is "noindex,follow"; this page follows nothing (the hook also sends the header)
    html = html.replace('<meta name=robots content="noindex,follow">', '<meta name=robots content="noindex,nofollow">', 1)
    # brief item 4: no canonical on this page (a noindex page names no preferred copy; ?token= / ?pool= are this page)
    return CANON_RE.sub("", html, count=1)


def handle(method, path, qs, form, client, ua, lang, *, con=None, now=None, fetch=None):
    """(code, html bytes) for one of PATHS. GET without token/pool: the empty form (0 outside calls). POST: the form's
    `token` (at most MAX_INPUT bytes). GET ?token= / ?pool= / ?example=: our own links. Never raises."""
    lang = "hr" if lang == "hr" else "en"
    path = path if is_path(path) else PATHS[lang]
    qs, form = qs or {}, form or {}
    try:
        text, pool = None, None
        if str(method).upper() == "POST":
            raw = form.get("token")
            raw = raw if isinstance(raw, str) else ""
            text = raw if len(raw.encode("utf-8", "replace")) <= MAX_INPUT else ""
        elif qs.get("token") is not None:
            text = str(qs.get("token"))[:MAX_INPUT]
        elif qs.get("pool") is not None:
            pool = str(qs.get("pool"))[:MAX_INPUT]
        elif qs.get("example") is not None:
            pool = _example_by_kind(str(qs.get("example"))[:20])   # 9.12. (HK5): our own example links
            if pool is None:   # no such graduation (any more): the empty form, nothing checked
                return 200, _page(lang, _form(lang)).encode("utf-8")
        else:
            return 200, _page(lang, _form(lang)).encode("utf-8")
        from longtail import check as K
        kw = {"con": con, "now": now, "client": client, "ua": ua or "", "fetch": fetch}
        res = K.check(pool=pool, **kw) if pool is not None else K.check(text, **kw)
        body = _result(res, lang, path, con=con) + _form(lang, example=False)
        return 200, _page(lang, body, token_name(res)).encode("utf-8")
    except Exception:  # noqa: BLE001 - one calm sentence, nothing about the input
        try:
            body = (f"<section class=ltc-res data-state=\"unavailable\"><p class=ltc-h>{esc(T[lang]['fail'])}</p>"
                    f"</section>" + _form(lang, example=False))
            return 200, _page(lang, body).encode("utf-8")
        except Exception:  # noqa: BLE001
            return 200, (f"<!doctype html><meta charset=utf-8><meta name=robots content=\"noindex,nofollow\">"
                         f"<p>{esc(T[lang]['fail'])}</p>").encode("utf-8")
