"""/provjera-ruga: the rug check with its measured accuracy (8.12.2026., vlasnik: "provjera ruga s izmjerenom točnošću
... Čini mi se da je to sve preteško naći ... da su podaci dobro interpretirani i korisni"). The home page promises it;
until now the app showed it only as one line on a token page.

The page opens with the answer (ui/rugtocnost.recenica: of the tokens the check flagged as risky, of those it let
through and of all checked, how many were rugged or collapsed the next day, with the counts and the period), then
three reasons in words (what the check looks at, what "rugano ili srušeno" means, from when it is counted), the counts
per verdict, and the newest checks (each a link to its token page section #provjera-ruga).

Data: tocnost.db through rugtocnost (the night table, 10-min cache), topcheck.db top_check (the check repeated every few
minutes) and rug.db / calendar.db rug_reports (the same files as ui/data.rug_latest), read-only, local SQLite only. The list reads only mint, time, symbol and verdict: never the
dev wallet, the flags or the hard fails (they carry thresholds), so neither can reach the page. Every signed-in role may
open it (tokens are in the basic role's scope; it is not in league/roles.PAGES). English goes through ui/i18n: the
strings are in ui/i18n_en.json and the numbers of the answer sit in their own spans (one entry for every night).
"""
import time
from urllib.parse import quote

from ui import redak as R
from ui import rugtocnost as RT
from ui.html import badge, esc, short

PATH = "/provjera-ruga"
TITLE = "Provjera ruga"
SUB = "s izmjerenom točnošću"
STILL = "Točnost se još mjeri: broj objavljujemo kad uzorak bude dovoljno velik."
LIMIT = 30

# the verdict words users see (the stored values are the rug filter's and the token-page check's own)
WORD = {"PROLAZI": ("Prolazi", "good"), "OPREZ": ("Oprez", "warn"), "VISOK RIZIK": ("Visok rizik", "bad"),
        "ODBAČEN": ("Odbačen", "bad"), "prolazi": ("Prolazi", "good"), "oprez": ("Oprez", "warn"), "pao": ("Pao", "bad")}
# what the check looks at, in the words of its own rows on the token page (ui/topcheckui ROW_LABEL / rug_rows)
LOOKS = {
    "rug": ("Provjera među ostalim gleda može li netko još kovati ili zamrznuti token (Mint authority, Freeze "
            "authority), koliko drži deset najvećih vlasnika (Top 10 holdera), koliko drži i prodaje autor tokena (Dev) "
            "i koliko su ga na početku pokupovali povezani novčanici i najbrži kupci (Bundle, Snajperi)."),
    "topcheck": ("Provjera među ostalim gleda može li netko još kovati ili zamrznuti token (Mint authority, Freeze "
                 "authority), je li likvidnost zaključana (Likvidnost), koliko drži deset najvećih vlasnika (Top 10 "
                 "holdera), što radi autor tokena (Dev) i može li se token prodati (Probna prodaja)."),
}
CSS = ("<style>.pr-ans{font-size:17px;line-height:1.5;margin:16px 0 0}.pr-why{margin:12px 0 0 18px;padding:0;"
       "font-size:15px;line-height:1.45;color:var(--mut)}.pr-why li{margin:6px 0}"
       ".pr-t{border-collapse:collapse;width:100%;margin:10px 0 0;font-size:15px}"
       ".pr-t th,.pr-t td{padding:8px 6px;text-align:left;border-bottom:1px solid var(--line)}"
       ".pr-t th{font-size:13px;font-weight:500;color:var(--mut)}.pr-t .n{text-align:right}.pr-t td.n{white-space:nowrap}"
       ".pr-t tr.pr-all td{font-weight:600;border-bottom:0}</style>")


def _date(ts):
    t = time.gmtime(int(ts))
    return f"{t.tm_mday}.{t.tm_mon}."


def _svjeze(limit):
    """The checks run_top.py repeats every few minutes (topcheck.db, the check every token page shows), the same four
    fields. The time is when the rug report was read (rc_ts), not when the row was last touched; a check without a
    verdict is not a check."""
    from topcheck import store
    from ui import data
    return data.q(store.DB, "SELECT token AS mint, rc_ts AS checked_at, symbol, verdict FROM top_check WHERE rc_ts > 0 "
                            "AND verdict IN ('prolazi', 'oprez', 'pao') ORDER BY rc_ts DESC LIMIT ?", (int(limit),))


def zadnje(limit=LIMIT):
    """[{mint, checked_at, symbol, verdict}] the newest check per mint, the `limit` most recent: the repeated check
    (_svjeze) and the deep reports of rug.db / calendar.db (ui/data GROUPS["rug"], the files of data.rug_latest); []
    without a database or table. Only these four columns are read (no dev wallet, no flags). 25.12. (owner: "Provjera
    ruga zadnji put prije 40 dana"): only the deep reports were listed, and few are made since the midcap focus."""
    from ui import data
    best = {}
    for r in _svjeze(limit) or []:
        best[r["mint"]] = r
    for path in data.GROUPS["rug"]:
        got = (data.q(path, "SELECT mint, MAX(checked_at) AS checked_at, symbol, verdict FROM rug_reports "
                            "GROUP BY mint ORDER BY checked_at DESC LIMIT ?", (int(limit),))
               or data.q(path, "SELECT mint, MAX(checked_at) AS checked_at, NULL AS symbol, verdict FROM rug_reports "
                               "GROUP BY mint ORDER BY checked_at DESC LIMIT ?", (int(limit),)))   # an older table
        for r in got:
            if not r.get("mint") or not r.get("checked_at"):
                continue
            cur = best.get(r["mint"])
            if cur is None or r["checked_at"] > cur["checked_at"]:
                best[r["mint"]] = r
    return sorted(best.values(), key=lambda r: -r["checked_at"])[:limit]


def _why(d):
    """Three reasons in words: what the check looks at, what the outcome means, from when it is counted."""
    from tocnost import izvori, noc
    score = d["score"] if d else "topcheck"   # the check whose results the list shows
    spec = izvori.SPECS[score]
    return [LOOKS[score],
            f"„Rugano ili srušeno” znači: {spec['ishod']}.",
            f"Brojimo samo provjere nakon zadnje promjene pravila ({_date(spec['since'])}) iz zadnjih {noc.DAYS} dana, "
            "svaki token najviše jednom dnevno, a ishod gledamo dan poslije provjere."]


def _table(d, rows):
    """The counts per verdict of the score the answer names, then all checked, the period and the night's date."""
    from tocnost import izvori, stat
    spec = izvori.SPECS[d["score"]]
    tr = []
    for bucket, _dir in spec["buckets"]:
        r = rows.get((d["score"], bucket)) or {}
        n, k = int(r.get("n") or 0), int(r.get("k") or 0)
        if not n:
            continue
        word, kind = WORD.get(bucket, (bucket, ""))
        share = RT._pct(k, n, "hr", True) if r.get("enough") else "premalo provjera"
        tr.append(f"<tr><td>{R.dot(kind, word)}</td><td class=n>{esc(R.num(n))}</td><td class=n>{esc(R.num(k))}</td>"
                  f"<td class=n>{esc(share)}</td></tr>")
    ak, an = d["all"]
    # all checked: a share only with enough cases, like every verdict above (else the page would show a share the
    # answer line just called too early)
    share = RT._pct(ak, an, "hr", True) if an >= stat.MIN_N else "premalo provjera"
    tr.append(f"<tr class=pr-all><td>Svi provjereni</td><td class=n>{esc(R.num(an))}</td><td class=n>{esc(R.num(ak))}</td>"
              f"<td class=n>{esc(share)}</td></tr>")
    return (R.section("Što se dogodilo nakon presude", sid="presude")
            + '<table class="pr-t"><thead><tr><th>Presuda</th><th class=n>Provjereno</th><th class=n>Rugano ili srušeno</th>'
            "<th class=n>Udio</th></tr></thead><tbody>" + "".join(tr) + "</tbody></table>"
            + R.hint(f"Provjere od {_date(d['od'])} do {_date(d['do'])}; izračunato {_date(d['as_of'])}"))


def _list(now):
    try:
        got = zadnje()
    except Exception:  # noqa: BLE001 - the list is an addition: the page stays up without it
        got = []
    if not got:
        return ""
    from kvaliteta import zdravlje
    lose = zdravlje.nezdravi([r["mint"] for r in got])   # 24.12.: the record stays, with the mark search uses
    items = []
    for r in got:
        sym = " ".join(str(r.get("symbol") or "").split())[:24] or short(r["mint"])
        word, kind = WORD.get(r.get("verdict") or "", ((r.get("verdict") or "–").capitalize(), ""))
        nije = " " + badge("nije prošao provjeru", "warn") if r["mint"] in lose else ""
        items.append(R.row(R.raw(f"<span translate=no>{esc(sym)}</span>{nije}"), reason=R.dot(kind, word),
                           value=R.ago(r["checked_at"], now), href=f"/token/{quote(r['mint'], safe='')}#provjera-ruga"))
    return (R.section("Zadnje provjere", sid="zadnje") + R.rows(items)
            + R.hint("Presuda je ona iz trenutka provjere; dodir otvara stranicu tokena."))


def page(qs=None, now=None, path=None):
    """(title, body) of /provjera-ruga. path: tocnost.db (tests); else ui/tocnost.db_path()."""
    now = now or time.time()
    d = RT.sazetak(path)
    ans = RT.recenica(d, "hr", html=True) if d else None
    b = [CSS, '<div class="ms-page pr">', R.top(TITLE, sub=SUB),
         f'<p class="pr-ans">{ans}</p>' if ans else f'<p class="pr-ans">{esc(STILL)}</p>',
         '<ul class="pr-why">' + "".join(f"<li>{esc(w)}</li>" for w in _why(d)) + "</ul>"]
    if d:
        b.append(_table(d, RT._rows(path)))
    b.append(_list(now))
    b.append("</div>")
    return TITLE, "".join(b)
