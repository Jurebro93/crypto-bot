"""The Hackathon cluster bar (9.12.2026, HK-STRANICE; owner: "na vrhu te stranice Hackathon neki mini izbornik, više
tih podstranica na koje suci mogu kliknuti").

One row of links, the same on every page of the cluster, the current one highlighted (aria-current=page), wrapping on
phones; plain links, no JavaScript. Shown on /hackathon and its subpages (ui/hkpages), on the tracker (ui/longtailpub)
and on the token check (ui/ltcheck). It carries its own small style block, so a page only has to add bar(lang, key).
"""
from ui.html import esc

# key -> (EN path, HR path, EN label, HR label); the order is the order of the bar
ITEMS = (
    ("overview", "/hackathon", "/hr/hackathon", "Overview", "Pregled"),
    ("what", "/hackathon/what-to-do", "/hr/hackathon/sto-sada", "What to do now", "Što sada"),
    ("winners", "/hackathon/winners", "/hr/hackathon/pobjednici", "Winners", "Pobjednici"),
    ("wallets", "/hackathon/wallets", "/hr/hackathon/novcanici", "Wallets", "Novčanici"),
    ("check", "/graduation-survival/check", "/hr/provjera-bondanja", "Check a token", "Provjeri token"),
    ("numbers", "/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "All numbers", "Sve brojke"),
    ("coingecko", "/hackathon/coingecko", "/hr/hackathon/coingecko", "CoinGecko API", "CoinGecko API"),
    ("readme", "/hackathon#readme", "/hr/hackathon#readme", "README", "README"),
)
LABEL = {"en": "Long Tail hackathon: pages for the judges", "hr": "Long Tail hackathon: stranice za suce"}

CSS = """<style>
.hkbar{margin:4px 0 14px;padding:8px 0 10px;border-bottom:1px solid var(--line)}
.hkbar p{margin:0 0 6px;font-size:12px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--mut)}
.hkbar div{display:flex;flex-wrap:wrap;gap:6px;margin:0;padding:0}
.hkbar a{display:inline-block;padding:7px 12px;border:1px solid var(--line);border-radius:999px;font-size:14px;
font-weight:600;color:var(--fg);background:#fff;text-decoration:none;line-height:1.25}
.hkbar a:hover{border-color:var(--acc);color:var(--acc)}
.hkbar a[aria-current=page]{background:var(--fg);border-color:var(--fg);color:#fff}
@media(max-width:600px){.hkbar a{padding:6px 10px;font-size:13.5px}}
</style>"""


def href(key, lang):
    """The path of one item of the bar in `lang` (None for an unknown key)."""
    for k, en, hr, _e, _h in ITEMS:
        if k == key:
            return en if lang == "en" else hr
    return None


def _check_paths():
    """(EN, HR) path of the token check from ui/ltcheck itself, or None while that module is missing or broken (then
    the bar has no such item, as the other pages have no check link without it)."""
    try:
        from ui import ltcheck
        return ltcheck.PATHS["en"], ltcheck.PATHS["hr"]
    except Exception:  # noqa: BLE001
        return None


def bar(lang, current=None):
    """The bar (str) with `current` (a key of ITEMS) highlighted; never raises."""
    lang = "en" if lang == "en" else "hr"
    out = []
    for k, en, hr, le, lh in ITEMS:
        if k == "check":
            ck = _check_paths()
            if not ck:
                continue
            en, hr = ck
        cur = " aria-current=page" if k == current else ""
        out.append(f"<a href=\"{esc(en if lang == 'en' else hr)}\"{cur}>{esc(le if lang == 'en' else lh)}</a>")
    return (f"{CSS}<nav class=hkbar aria-label=\"{esc(LABEL[lang])}\"><p>{esc(LABEL[lang])}</p>"
            f"<div>{''.join(out)}</div></nav>")
