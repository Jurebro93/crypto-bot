"""/vodic: "Vodič" (8.12., revizija, prijedlog 7, paket IZBORNIK): one place for "what does this mean and how do you
measure it". A search box over the glossary the app already has (ui/glossary.py; the filter runs in the browser), the
public method page, the blog, and the whole glossary one tap further (/pojmovnik keeps its address and its anchors:
every ⓘ and every old link still lands there).

Nothing new is written or computed here: a term shows its name and its one-line answer exactly as /pojmovnik prints
them (same markup, so the English app needs no new translations), and "#" opens the full entry. A term only an admin
may read (ui/glossarypage._admin_only: the system and events categories, pages the basic role cannot open) carries
class adm-only, which run_ui strips from every copy that does not go to an admin."""
from ui import glossary as G
from ui import html as H
from ui.html import esc
from ui.racun import javna

CSS = """<style>
.ms-vodic{max-width:760px}.ms-vodic .ms-first{margin-top:22px}
.ms-vodic .gl-top{margin:0}.ms-vodic .gl-top input{max-width:none;background:#fff}
.ms-vodic .gl-cats{margin:12px 0 0}.ms-vodic #vdcount{margin:10px 4px 0;font-size:14px}
.ms-vodic .gl-term{border-radius:14px;margin:8px 0 0}
.ms-vodic [hidden],html .ms-vodic .gl-term[hidden]{display:none!important}
.ms-vodic #vdlist{display:flex;flex-direction:column}
</style>"""
JS = """<script>(()=>{const q=document.getElementById('vdq'),c=document.getElementById('vdcount'),
cats=document.getElementById('vdcats'),arts=[...document.querySelectorAll('#vdlist .gl-term')];
const n=s=>s.toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').replace(/đ/g,'d');
arts.forEach(a=>{a.dataset.f=n(a.dataset.s+' '+a.textContent);a.dataset.n=n(a.querySelector('h3').textContent)});
const run=()=>{const v=n(q.value.trim());let k=0;arts.forEach(a=>{const ok=!!v&&a.dataset.f.includes(v);a.hidden=!ok;
 if(ok){k++;const i=a.dataset.n.indexOf(v);a.style.order=i===0?0:i>0?1:2}});
 cats.hidden=!!v;c.textContent=v?('Pronađeno: '+k):(arts.length+' pojmova.')};
q.addEventListener('input',run);const p=new URLSearchParams(location.search).get('q');if(p)q.value=p;run()})();</script>"""


def _admin_only(t):
    """True for a term only an admin may read. Without the glossary page's own rule every term counts as one, so a
    fault there hides the list from other roles instead of showing them everything."""
    try:
        from ui import glossarypage
        return bool(glossarypage._admin_only(t))
    except Exception:  # noqa: BLE001
        return True


def _admin_cat(k):
    try:
        from ui import glossarypage
        return k in glossarypage.ADMIN_CATS
    except Exception:  # noqa: BLE001
        return True


def _terms():
    """The glossary as hidden one-line cards (the browser shows the ones that match the search box) and the row of
    categories that leads into /pojmovnik."""
    terms = G.all_terms()
    by = {}
    for t in terms:
        by.setdefault(t["cat"], []).append(t)
    cats = "".join(f'<a href="/pojmovnik#k-{k}"{" class=adm-only" if _admin_cat(k) else ""}>{esc(n)} '
                   f'<span class=mut>{len(by[k])}</span></a>' for k, n, _d in G.CATS if by.get(k))
    cards = []
    for k, _n, _d in G.CATS:
        items = by.get(k) or []
        if k != "stranice":
            items = sorted(items, key=lambda t: G.norm(t["name"]))
        for t in items:
            al = [a for a in t["alias"] if G.norm(a) != G.norm(t["name"]) and "_" not in a]
            cards.append(f'<article class="gl-term{" adm-only" if _admin_only(t) else ""}" '
                         f'data-s="{esc(G.norm(" ".join([t["name"], t["short"], *al])))}" hidden>'
                         f'<h3>{esc(t["name"])}<a class=gl-a href="/pojmovnik#{t["k"]}" aria-label="Poveznica">#</a></h3>'
                         f'<p class=gl-short>{esc(t["short"])}</p></article>')
    return cats, "".join(cards)


def page(qs=None):
    try:
        cats, cards = _terms()
    except Exception:  # noqa: BLE001 - the links above still work when the glossary cannot be read
        cats, cards = "", ""
    rows = (javna("/hr/metodologija", "/methodology", "Kako mjerimo") + javna("/hr/blog", "/blog", "Blog")
            + H._vrow("/pojmovnik", "Cijeli pojmovnik"))
    body = (CSS + '<div class="ms-vise ms-vodic"><div class=ms-top><h1 class=ms-h1>Vodič</h1></div>'
            '<p class=ms-sub>Što znači svaki pojam i broj, kako mjerimo i gdje pročitati više.</p>'
            f'<nav class="ms-grp ms-first">{rows}</nav>'
            '<div class=ms-gt>Pojmovnik</div>'
            '<div class=gl-top><input id=vdq type=search placeholder="Traži pojam, npr. likvidnost, moć poziva, rug…" '
            'aria-label="Traži pojam" autocomplete=off></div>'
            f'<nav class=gl-cats id=vdcats>{cats}</nav><p class=mut id=vdcount></p>'
            f'<div id=vdlist>{cards}</div></div>' + JS)
    return "Vodič", body
