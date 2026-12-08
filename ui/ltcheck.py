"""Check a graduated token (Long Tail plus, 8.12.2026): one field, one answer.

  /graduation-survival/check, /hr/provjera-bondanja

The visitor pastes a token address and gets one sentence (graduated from which launchpad, how long ago, alive or dead
by the tracker's rule, price now and peak against the graduation price), two or three reasons in plain words and links
to check it himself. The work is done by longtail/check.check (database first, then at most 2 CoinGecko calls and 1
Solana call, with its own cap, breakers, per-visitor limit and bot rule); this module only renders.

Never: the pasted text in the URL path (the form is a POST to the same path), the pasted text echoed back when it is
not a token, a wallet address on the page, anything stored. GET carries only what our own links carry: ?token=<mint>
and ?pool=<pool> (the pool is resolved from the tracker's database only). The page is noindex, nofollow, no-store,
without a canonical link, not in the sitemap; run_ui calls handle() before ui/public.route (integrator hook).
"""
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
        "nothing_kept": "Nothing you paste is stored. A wallet address gets no answer.",
        "checked": "Checked at {t}",
        "f_lp": "Launchpad", "f_at": "Graduated at", "f_fdv0": "FDV at graduation", "f_fdvn": "FDV now",
        "f_fdv7": "FDV at 7 days", "f_liq": "Liquidity (CoinGecko)",
        "links": "Check it yourself",
        "l_mint": "Token on Solscan", "l_pool": "Pool on Solscan", "l_gt": "Pool on GeckoTerminal",
        "copy": "Link to this check",
        "still": "What the tracker already knows is shown below.",
        "credit": "Powered by CoinGecko API",
        "onchain": "Onchain reads: Solana mainnet (public RPC)",
        "back": "Back to the graduation survival tracker",
        "fail": "This check could not be finished right now. Try again in a few minutes.",
        "pool_unknown": "The tracker does not know the pool in this link. Paste the token address instead.",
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
        "nothing_kept": "Ništa što zalijepiš ne spremamo. Za adresu novčanika nema odgovora.",
        "checked": "Provjereno {t}",   # the time already reads "8. 12. 2026. u 10:09 UTC"
        "f_lp": "Launchpad", "f_at": "Bondao", "f_fdv0": "FDV pri bondanju", "f_fdvn": "FDV sada",
        "f_fdv7": "FDV nakon 7 dana", "f_liq": "Likvidnost (CoinGecko)",
        "links": "Provjeri sam",
        "l_mint": "Token na Solscanu", "l_pool": "Pool na Solscanu", "l_gt": "Pool na GeckoTerminalu",
        "copy": "Poveznica na ovu provjeru",
        "still": "Ispod je ono što tracker već zna.",
        "credit": "Powered by CoinGecko API",
        "onchain": "Čitanja s lanca: Solana mainnet (javni RPC)",
        "back": "Natrag na tracker preživljavanja nakon bondanja",
        "fail": "Provjeru trenutno nije moguće dovršiti. Pokušaj ponovno za nekoliko minuta.",
        "pool_unknown": "Tracker ne poznaje pool iz ove poveznice. Umjesto nje zalijepi adresu tokena.",
    },
}

CSS = """<style>
.ltc-f{display:flex;flex-direction:column;gap:8px;margin:6px 0 10px;max-width:640px}
.ltc-f label{font-weight:650}.ltc-f input[type=text]{font-size:16px;padding:12px 14px;border:1px solid var(--line);
border-radius:12px;width:100%;box-sizing:border-box;font-family:ui-monospace,Menlo,monospace}
.ltc-f button{align-self:flex-start;font-size:16px;padding:10px 22px;border-radius:12px;border:0;background:var(--acc);
color:#fff;font-weight:650;cursor:pointer}
.ltc-ex,.ltc-nk,.ltc-t{color:var(--mut);font-size:14px;margin:4px 0}
.ltc-res{border:1px solid var(--line);border-radius:18px;background:#fff;padding:16px;margin:12px 0;max-width:760px}
.ltc-h{font-size:19px;font-weight:700;line-height:1.4;margin:0 0 8px;overflow-wrap:anywhere}
.ltc-res ul{margin:8px 0 8px 18px;padding:0}.ltc-res li{margin:4px 0;line-height:1.5;overflow-wrap:anywhere}
.ltc-fx{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.ltc-fx div{border:1px solid var(--line);border-radius:12px;
padding:8px 12px;background:var(--soft);min-width:0}.ltc-fx b{display:block;font-size:15px}
.ltc-fx span{color:var(--mut);font-size:13px}
.ltc-ln{display:flex;flex-wrap:wrap;gap:6px 16px;margin:8px 0;font-size:14.5px}.ltc-ln a{color:var(--acc)}
.ltc-cp input{font-size:16px;width:100%;box-sizing:border-box;padding:8px 10px;border:1px solid var(--line);
border-radius:10px;font-family:ui-monospace,Menlo,monospace}
.ltc-cr{color:var(--mut);font-size:13.5px;margin:14px 0 0}.ltc-cr a{color:var(--acc)}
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


def _form(lang, example=True):
    t, path = T[lang], PATHS[lang]
    ex = ""
    if example:
        pool = _example_pool()
        if pool:
            ex = f"<p class=ltc-ex><a href=\"{path}?pool={pool}\" rel=nofollow>{esc(t['example'])} →</a></p>"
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
    if res.get("liq_usd"):
        out.append((t["f_liq"], _usd(res["liq_usd"], lang)))
    if not out:
        return ""
    return "<div class=ltc-fx>" + "".join(f"<div><span>{esc(k)}</span><b>{esc(v)}</b></div>" for k, v in out) + "</div>"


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


def _similar(res, lang, con):
    """HK-PLUS-SLICNI: earlier graduations like this one (database only, 0 outside calls), or ""."""
    try:
        from longtail import checkslicni as S
        return S.block(res, lang, con=con)
    except Exception:  # noqa: BLE001 - the result stands without the examples
        return ""


def _result(res, lang, path, con=None):
    from longtail import check as K
    t, st = T[lang], res.get("state") or "unavailable"
    head = K.headline(res, lang)
    rs = K.reasons(res, lang)
    if res.get("note") == "pool_unknown":   # a ?pool= link the database does not know: nothing was asked outside, so
        head, rs = t["pool_unknown"], []    # no "CoinGecko has no pool" and no "Solana read unavailable"
    calm = st in ("busy", "unavailable") or res.get("limited") in ("cap", "busy", "paused")
    parts = [f"<section class=ltc-res data-state=\"{esc(st)}\"><p class=ltc-h>{esc(head)}</p>"]
    if calm and res.get("mint") and (rs or res.get("fate")):
        parts.append(f"<p class=ltc-t>{esc(t['still'])}</p>")
    if rs:
        parts.append("<ul>" + "".join(f"<li>{esc(r)}</li>" for r in rs) + "</ul>")
    parts.append(_similar(res, lang, con))
    if res.get("checked_ts"):
        parts.append(f"<p class=ltc-t>{esc(t['checked'].format(t=_utc(res['checked_ts'], lang)))}</p>")
    parts.append(_facts(res, lang))
    parts.append(_links(res, lang))
    parts.append(_copy(res, lang, path))
    parts.append("</section>")
    return "".join(parts)


def _page(lang, body):
    from ui import longtailpub as LT
    from ui import public as P
    t = T[lang]
    head = (f"{CSS}<section class=ph1><div class=crumb><a href={LT.PUB[lang]}>{esc(t['crumb'])}</a> / "
            f"{esc(t['h1'])}</div><h1>{esc(t['h1'])}</h1><p class=lead>{esc(t['lead'])}</p></section>")
    foot = (f"<p class=ltc-cr><a href=\"{CG_API}\" rel=\"nofollow noopener\" target=_blank>{esc(t['credit'])}</a> · "
            f"{esc(t['onchain'])}</p><p class=lt-cta><a href={LT.PUB[lang]}>{esc(t['back'])} →</a></p>")
    html = P._shell(lang, t["title"], t["desc"], PATHS["en"], PATHS["hr"], head + body + foot, noindex=True)
    # the shell's noindex is "noindex,follow"; this page follows nothing (the hook also sends the header)
    html = html.replace('<meta name=robots content="noindex,follow">', '<meta name=robots content="noindex,nofollow">', 1)
    # brief item 4: no canonical on this page (a noindex page names no preferred copy; ?token= / ?pool= are this page)
    return CANON_RE.sub("", html, count=1)


def handle(method, path, qs, form, client, ua, lang, *, con=None, now=None, fetch=None):
    """(code, html bytes) for one of PATHS. GET without token/pool: the empty form (0 outside calls). POST: the form's
    `token` (at most MAX_INPUT bytes). GET ?token= / ?pool=: our own links. Never raises."""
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
        else:
            return 200, _page(lang, _form(lang)).encode("utf-8")
        from longtail import check as K
        kw = {"con": con, "now": now, "client": client, "ua": ua or "", "fetch": fetch}
        res = K.check(pool=pool, **kw) if pool is not None else K.check(text, **kw)
        body = _result(res, lang, path, con=con) + _form(lang, example=False)
        return 200, _page(lang, body).encode("utf-8")
    except Exception:  # noqa: BLE001 - one calm sentence, nothing about the input
        try:
            body = (f"<section class=ltc-res data-state=\"unavailable\"><p class=ltc-h>{esc(T[lang]['fail'])}</p>"
                    f"</section>" + _form(lang, example=False))
            return 200, _page(lang, body).encode("utf-8")
        except Exception:  # noqa: BLE001
            return 200, (f"<!doctype html><meta charset=utf-8><meta name=robots content=\"noindex,nofollow\">"
                         f"<p>{esc(T[lang]['fail'])}</p>").encode("utf-8")
