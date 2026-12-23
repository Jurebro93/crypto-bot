"""The block under "Bitcoin in a minute" on /pregled (23.12.2026.): could the market go up or down, and why. App only.

Reads one stored conclusion (makrosit/zakljucak.load), both languages, the page's language shows one. No network. Older
than HIDE: nothing. A text counted by rules is labelled as such, never as AI. The share of right calls is shown only from
SCORE_MIN scored ones.
"""
import time

from ui.btcminuta import when
from ui.html import esc

CSS = """
.zk{border:1px solid var(--line);border-radius:16px;background:var(--card,var(--bg,#fff));color:var(--fg);padding:16px;margin:0 0 18px;
font-variant-numeric:tabular-nums;min-width:0;overflow-wrap:anywhere}
.zk .zk-k{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 10px;font-size:13px;color:var(--mut);margin:0 0 10px}
.zk .zk-k h2{font-size:13px;line-height:inherit;letter-spacing:0;color:var(--fg);font-weight:650;margin:0;padding:0;border:0}
.zk p{margin:0 0 8px;font-size:15px;line-height:1.5;max-width:70ch}
.zk .zk-l{display:flex;align-items:center;gap:10px;font-size:22px;line-height:1.2;font-weight:750;letter-spacing:-.01em;margin:0 0 10px}
.zk-l svg,.zk h3 svg{flex:none;fill:none;stroke:currentColor;stroke-width:2.5;stroke-linecap:round;stroke-linejoin:round;color:var(--k)}
.zk-l svg{width:40px;height:40px;padding:8px;border-radius:12px;background:color-mix(in srgb,var(--k) 15%,transparent);box-shadow:inset 0 0 0 1.5px var(--k)}
.zk-l small{display:block;font-size:14px;line-height:1.35;font-weight:500;letter-spacing:0;color:var(--mut);margin-top:2px}
.zk .up{--k:var(--good,#16a34a)}.zk .down{--k:var(--bad,#dc2626)}.zk .even{--k:var(--mut)}
.zk .zk-c{font-size:17px;line-height:1.45;font-weight:600;text-wrap:pretty}
.zk-g{display:grid;gap:12px 34px;margin:12px 0;border-top:1px solid var(--line);padding-top:12px}
.zk h3{display:flex;align-items:center;gap:7px;font-size:15px;line-height:1.3;font-weight:650;margin:0 0 6px;padding:0;border:0;color:var(--fg)}
.zk h3 svg{width:18px;height:18px}
.zk ul{margin:0;padding:0 0 0 18px;font-size:15px;line-height:1.45}.zk li{margin:0 0 5px;padding:0}
.zk .zk-m{font-size:13px;line-height:1.45;color:var(--mut)}.zk>p:last-child{margin:0}
.zk-en{display:none}html[lang=en] .zk-en{display:block}html[lang=en] .zk-hr{display:none}
@media(min-width:700px){.zk-g{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
@media(min-width:900px){.zk{padding:20px 22px}}
"""
SVG = {"up": "<path d='M12 20V4M5 11l7-7 7 7'/>", "down": "<path d='M12 4v16M5 13l7 7 7-7'/>",
       "even": "<path d='M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4'/>"}
T = {
 "hr": {"name": "Kamo bi tržište moglo", "ai": "Napisao AI iz podataka s ovog ekrana", "rules": "Izbrojeno po pravilima iz podataka s ovog ekrana, ovo nije pisao AI",
        "lean": {"up": "Moglo bi gore", "down": "Moglo bi dolje", "even": "Moglo bi i gore i dolje"},
        "sure": {"weak": "sigurnost: slaba", "medium": "sigurnost: srednja"},
        "up": "Zašto gore", "down": "Zašto dolje", "none": "Trenutno nemamo jasan razlog.", "change": "Što bi to promijenilo:",
        "hit": "AI je dosad pogodio {k} od {n} puta (gore ili dolje, 24 sata poslije). Bacanje novčića pogodilo bi oko pola.",
        "wait": "Još mjerimo koliko često pogađa.",
        "nfa": "Ovo je mišljenje iz podataka, nije dokazan znak ni financijski savjet."},
 "en": {"name": "Where the market could go", "ai": "Written by AI from the data on this screen", "rules": "Counted by rules from the data on this screen, not written by AI",
        "lean": {"up": "It could go up", "down": "It could go down", "even": "It could go either way"},
        "sure": {"weak": "confidence: weak", "medium": "confidence: medium"},
        "up": "Why up", "down": "Why down", "none": "We have no clear reason right now.", "change": "What would change this:",
        "hit": "So far the AI was right {k} of {n} times (up or down, 24 hours later). A coin toss would be right about half the time.",
        "wait": "We are still measuring how often it is right.",
        "nfa": "This is a view from the data, not a proven signal and not financial advice."},
}


def card(lang, z, now=None):
    from makrosit import zakljucak as Z
    if not z or (now or time.time()) - z["ts"] > Z.HIDE:
        return ""
    t, lean = T[lang], z["lean"]

    def icon(k):
        return f"<svg viewBox='0 0 24 24' aria-hidden=true>{SVG[k]}</svg>"

    def side(k):
        li = "".join(f"<li>{esc(r[lang])}</li>" for r in z.get(k) or [])
        return f"<div class={k}><h3>{icon(k)}{esc(t[k])}</h3>{f'<ul>{li}</ul>' if li else '<p>' + esc(t['none']) + '</p>'}</div>"
    s = z.get("score") or {}
    n, k = s.get("n") or 0, s.get("k") or 0
    how = t[z["src"]] + "."
    if z["src"] == "ai" or n >= Z.SCORE_MIN:
        how += " " + (t["hit"].format(k=k, n=n) if n >= Z.SCORE_MIN else t["wait"])
    kh, _c, kr = ((z.get("kind") or {}).get(lang) or "").partition(":")      # said by us, never by the AI
    return (f"<div class=zk-k><h2 class=nosec>{esc(t['name'])}</h2><span>{esc(when(z['ts'], lang))}</span></div>"
            f"<p class='zk-l {lean}'>{icon(lean)}<span>{esc(t['lean'][lean])}<small>{esc(t['sure'][z['sure']])}</small></span></p>"
            f"<p class=zk-c>{esc(z['conclusion_' + lang])}</p>"
            f"<div class=zk-g>{side('up')}{side('down')}</div>"
            + (f"<p><b>{esc(kh)}:</b>{esc(kr)}</p>" if kr else "")
            + f"<p><b>{esc(t['change'])}</b> {esc(z['change_' + lang])}</p>"
            f"<p class=zk-m>{esc(how)}</p><p class=zk-m>{esc(t['nfa'])}</p>").replace(" %", "\u00a0%").replace(" $", "\u00a0$")


def app_html(z=None, now=None):
    from makrosit import zakljucak as Z
    z = Z.load() if z is None else z
    cs = {lang: card(lang, z, now) for lang in ("hr", "en")}
    if not cs["hr"]:
        return ""
    return "".join(f'<section class="zk zk-{lang}" lang={lang} translate=no>{c}</section>' for lang, c in cs.items()) + f"<style>{CSS}</style>"
