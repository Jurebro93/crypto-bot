"""/racun: "Račun", the fifth item of the app menu (8.12., revizija, prijedlog 7, paket IZBORNIK; vlasnik: "Odobravam
sve prijedloge"). It took the place of the "Više" page (/vise leads here, ui/maknuto.py): the pages that are not a list
of tokens, influencers, wallets or the market live here, one tap away.

  everyone          the pages under Račun in the menu (ui/html.izravno: Vodič, Postavke, Što je novo, Naš token), the
                    plans and early access on the public pricing page, Odjava
  an admin          Pravi trade and the pages of the "Sustav" group
  the owner         the owner's own pages (ui/html.VLASNIK and SAMO_VLASNIK)

The page is built once and cached for everyone (run_ui.route), so the rows are filtered the way the old menu was: the
admin column carries class adm-only (run_ui strips it from every copy that does not go to an admin), the owner's group
also own-only (stripped for an admin who is not the owner); the pages themselves keep their own checks on the server.
Rows a role cannot open carry r-pri / r-adm (ui/html._role_cls) and are hidden for that role.

Not built here (not approved, not asked for): followed tokens and alerts; there is no placeholder for them either."""
from ui import html as H
from ui.html import esc

NOVO = '<span class=new data-novo>novo</span>'
# a short note on the right of a row
UZ = {"/vodic": "pojmovnik, metoda, blog"}
CSS = """<style>
.ms-racun{max-width:640px}
.ms-racun .ms-first{margin-top:22px}.ms-racun .ms-out{margin-top:26px}
@media(min-width:1001px){html.adm .ms-racun{max-width:none}
 html.adm .ms-racun .ms-cols{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:auto 1fr;column-gap:24px;
  align-items:start}
 html.adm .ms-racun .ms-cols>.adm-only{grid-column:2;grid-row:1/span 2}
 html.adm .ms-racun .ms-cols>.ms-end{grid-column:1;grid-row:2}}
</style>"""


def javna(hr, en, label, right=""):
    """A row that leads to a public page in the reader's language: both addresses are in the page (it is cached in
    Croatian and translated on the way out) and the style (ui/html.BAR_CSS, l-hr / l-en) shows the one of the page's
    language."""
    tail = f'<span class=r>{right}<span class=ms-chev></span></span>'
    return (f'<a href="{hr}" class=l-hr>{esc(label)}{tail}</a>'
            f'<a href="{en}" class=l-en>{esc(label)}{tail}</a>')


def _rows(hrefs):
    out = []
    for h in hrefs:
        p = H.strana(h)
        if p:
            out.append(H._vrow(h, p["name"], NOVO if h == "/novo" else esc(UZ.get(h, ""))))
    return "".join(out)


def _sustav():
    """Rows of the pages only an admin sees: (Pravi trade, the owner's own pages, the "Sustav" group without them)."""
    trade, own, adm = [], [H._vrow(p["href"], p["name"]) for p in H.VLASNIK], []
    for sec, items in H.SECTIONS:
        if sec not in H.ADMIN:
            continue
        for p in items:
            row = H._vrow(p["href"], p["name"])
            (own if p["href"] in H.SAMO_VLASNIK else trade if sec in H.PRIVATE else adm).append(row)
    return "".join(trade), "".join(own), "".join(adm)


def page(qs=None):
    trade, own, adm = _sustav()
    mine = (f'<nav class="ms-grp ms-first">{_rows(H.izravno(H.PET[-1]))}</nav>'
            '<div class=ms-gt>Pretplata</div><nav class=ms-grp>'
            '<p class=ms-gl>Što je u kojem planu i upis za rani pristup.</p>'
            + javna("/hr/cijene", "/pricing", "Planovi i rani pristup") + '</nav>')
    admin = ('<div class=adm-only>'
             f'<nav class="ms-grp ms-first">{trade}</nav>'
             '<div class="ms-gt own-only">Vlasnik</div>'
             f'<nav class="ms-grp own-only">{own}</nav>'
             f'<div class=ms-gt>Sustav</div><nav class=ms-grp>{adm}</nav></div>')
    body = (CSS + '<div class="ms-vise ms-racun"><div class=ms-top><h1 class=ms-h1>Račun</h1></div>'
            f'<div class=ms-cols><div>{mine}</div>{admin}'
            '<div class=ms-end><nav class="ms-grp ms-out"><a href="/odjava"><span class=out>Odjava</span></a></nav>'
            f'<p class=ms-note>Javna stranica: <a href="{H._home_link()}" target=_blank rel=noopener>Naslovna</a>.</p></div>'
            '</div></div>')
    return "Račun", body


def sustav_page(qs=None):
    """/vise/sustav (an address from before 8.12., kept working): the admin's rows on their own page."""
    trade, own, adm = _sustav()
    body = ('<div class=ms-vise><div class=ms-top><h1 class=ms-h1>Sustav</h1></div>'
            '<p class=ms-sub><a href="/racun">Račun</a></p>'
            f'<nav class="ms-grp adm-only" style="margin-top:22px">{trade}{adm}</nav>'
            f'<nav class="ms-grp adm-only own-only" style="margin-top:22px">{own}</nav>'
            '<p class="ms-note nadm">Ove stranice vide samo administratori.</p></div>')
    return "Sustav", body
