"""The Hackathon cluster bar (9.12.2026, HK-STRANICE; owner: "na vrhu te stranice Hackathon neki mini izbornik, više
tih podstranica na koje suci mogu kliknuti").

A panel of link cards, the same on every page of the cluster, the current one highlighted (aria-current=page), two
columns on phones; plain links, no JavaScript. Shown on /hackathon and its subpages (ui/hkpages), on the tracker (ui/longtailpub)
and on the token check (ui/ltcheck). It carries its own small style block, so a page only has to add bar(lang, key).
"""
from ui.html import esc

# key -> (EN path, HR path, EN label, HR label, EN note, HR note); the order is the order of the bar.
# 9.12. evening (owner: "ovi linkovi na vrhu nisu jasni da su linkovi, izgleda kao da su sekcije stranice"): every item
# is a card that names the page and what is on it, with an arrow, under a heading that says each one opens its own page.
ITEMS = (
    ("overview", "/hackathon", "/hr/hackathon", "Overview", "Pregled", "The main finding", "Glavni nalaz"),
    ("what", "/hackathon/what-to-do", "/hr/hackathon/sto-sada", "What to do now", "Što sada",
     "Measured entry rules", "Izmjerena pravila ulaza"),
    ("winners", "/hackathon/winners", "/hr/hackathon/pobjednici", "Winners", "Pobjednici",
     "Tokens that went far, and why", "Tokeni koji su uspjeli i zašto"),
    ("wallets", "/hackathon/wallets", "/hr/hackathon/novcanici", "Wallets", "Novčanici",
     "First buyers and their record", "Prvi kupci i njihova povijest"),
    ("check", "/graduation-survival/check", "/hr/provjera-bondanja", "Check a token", "Provjeri token",
     "Paste an address", "Zalijepi adresu"),
    ("numbers", "/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "All numbers", "Sve brojke",
     "The survival tracker", "Tracker preživljavanja"),
    ("coingecko", "/hackathon/coingecko", "/hr/hackathon/coingecko", "CoinGecko API", "CoinGecko API",
     "How the API powers it", "Kako ga pokreće API"),
    ("readme", "/hackathon#readme", "/hr/hackathon#readme", "README", "README",
     "Run it yourself", "Pokreni sam"),
)
LABEL = {"en": "Long Tail hackathon: pages for the judges", "hr": "Long Tail hackathon: stranice za suce"}
HINT = {"en": "Each card opens its own page", "hr": "Svaka kartica otvara svoju stranicu"}
HERE = {"en": "You are here", "hr": "Ovdje ste"}

CSS = """<style>
.hkbar{margin:6px 0 18px;padding:12px 14px 14px;background:var(--soft,#f6f7fb);border:1px solid var(--line,#e8ebf2);
border-left:4px solid var(--acc,#4f46e5);border-radius:14px}
.hkbar p{margin:0 0 10px;display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 10px}
.hkbar p strong{font-size:13px;font-weight:750;letter-spacing:.04em;text-transform:uppercase;color:var(--fg,#0b1220)}
.hkbar p span{font-size:13px;color:var(--mut,#5b6474)}
.hkbar div{display:grid;grid-template-columns:repeat(auto-fill,minmax(178px,1fr));gap:8px;margin:0;padding:0}
.hkbar a{position:relative;display:block;min-width:0;padding:9px 30px 9px 12px;background:#fff;color:var(--fg,#0b1220);
border:1px solid #cfd5e1;border-radius:10px;text-decoration:none;line-height:1.3;
box-shadow:0 1px 2px rgba(11,18,32,.06);transition:border-color .15s,box-shadow .15s,transform .15s}
.hkbar a strong{display:block;font-size:15px;font-weight:700;color:var(--acc,#4f46e5);text-decoration:underline;
text-decoration-thickness:1px;text-underline-offset:3px}
.hkbar a small{display:block;margin-top:2px;font-size:12.5px;color:var(--mut,#5b6474)}
.hkbar a i{position:absolute;right:11px;top:50%;transform:translateY(-50%);font-style:normal;font-size:17px;
font-weight:700;color:var(--acc,#4f46e5)}
.hkbar a:hover,.hkbar a:focus-visible{border-color:var(--acc,#4f46e5);box-shadow:0 4px 14px -6px rgba(79,70,229,.45)}
.hkbar a:hover i{transform:translate(3px,-50%)}
.hkbar a[aria-current=page]{background:var(--fg,#0b1220);border-color:var(--fg,#0b1220);box-shadow:none}
.hkbar a[aria-current=page] strong{color:#fff;text-decoration:none}
.hkbar a[aria-current=page] small{color:#c7cde0}
.hkbar a[aria-current=page] i{position:static;display:block;transform:none;margin-top:3px;font-size:11px;
font-weight:700;letter-spacing:.03em;text-transform:uppercase;color:#c7cde0}
.hkbar a[aria-current=page]:hover i{transform:none}
@media(max-width:600px){.hkbar{padding:10px 10px 12px}.hkbar div{grid-template-columns:1fr 1fr;gap:6px}
.hkbar a{padding:8px 24px 8px 10px}.hkbar a strong{font-size:14px}.hkbar a small{display:none}.hkbar a i{right:8px}}
</style>"""


def href(key, lang):
    """The path of one item of the bar in `lang` (None for an unknown key)."""
    for k, en, hr, *_rest in ITEMS:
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
    for k, en, hr, le, lh, ne, nh in ITEMS:
        if k == "check":
            ck = _check_paths()
            if not ck:
                continue
            en, hr = ck
        here = k == current
        cur = " aria-current=page" if here else ""
        mark = HERE[lang] if here else "\u2192"
        out.append(f"<a href=\"{esc(en if lang == 'en' else hr)}\"{cur}><strong>{esc(le if lang == 'en' else lh)}</strong>"
                   f"<small>{esc(ne if lang == 'en' else nh)}</small><i aria-hidden=true>{esc(mark)}</i></a>")
    return (f"{CSS}<nav class=hkbar aria-label=\"{esc(LABEL[lang])}\"><p><strong>{esc(LABEL[lang])}</strong>"
            f"<span>{esc(HINT[lang])}</span></p><div>{''.join(out)}</div></nav>")
