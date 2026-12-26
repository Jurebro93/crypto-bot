"""/izvjestaj: the morning e-mail reports (output/report-*.html) and whether e-mail is set up."""
import os
import re
from html import escape as esc

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "output")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# 26.12. (vlasnik: „Ne treba niko znati izvor”): the saved file is the owner's e-mail, so it keeps everything; who is no
# admin reads it here without what it costs, where the data comes from and how the server is
SAMO_ADMIN = {"Trošak jučer po izvoru", "Tjedni trošak po izvoru", "Troškovi po izvoru", "Trošak: upozorenja", "Hitno: potrošnja",
              "Server", "Osvježeni podaci", "Mjerenje: naknada devu na pump.fun"}
# report/render.section: the title's box, then the empty row that closes every section
_ODJELJAK = re.compile(r'(?s)<tr><td style="background:#fff;[^"]*"><div style="font-size:16px;[^"]*">(.*?)</div>.*?'
                       r'<tr><td style="height:12px;font-size:0">&nbsp;</td></tr>')
# the innermost line, paragraph, box or table row
_REDAK = re.compile(r"(?s)<(li|p|tr|div)\b[^>]*>(?:(?!<(?:li|p|tr|div|table)\b).)*?</\1>")
_TEHNIKA = re.compile(r"(?i)besplatn|kredit|helius|twitterapi|apify|gecko|birdeye|defillama|pumpportal|solana ?tracker|"
                      r"\bbaz[ae]\b|\b\w+\.(?:db|py|json)\b|\bcommit\b|stari podaci|po izvoru|\bIzvori?:|[A-Z][A-Z0-9]{2,}_[A-Z]")


def bez_tehnike(html):
    """The report for a reader who is no admin: without SAMO_ADMIN, and without a line that names a supplier, a price of
    ours or a database."""
    html = re.sub(r"&#(\d+);", lambda m: chr(int(m[1])) if int(m[1]) > 127 else m[0], html)       # the file is ASCII
    html = _ODJELJAK.sub(lambda m: "" if re.sub("<[^>]+>", "", m[1]).strip() in SAMO_ADMIN else m[0], html)
    html = re.sub(r" \([^()<]*\bkredita\)", "", html)                              # the sentence around it stays
    html = html.replace(" · podaci iz baza bota, bez plaćenih poziva", "")
    return _REDAK.sub(lambda m: "" if _TEHNIKA.search(re.sub("<[^>]+>", " ", m[0])) else m[0], html)


def raw(day, admin=False):
    """Bytes of one report for the iframe, or None. admin: the whole file."""
    if not DAY.match(day or ""):
        return None
    try:
        with open(os.path.join(OUT, f"report-{day}.html"), "rb") as f:
            body = f.read()
    except OSError:
        return None
    # 25.11.: ASCII with numeric references (report/mail.ascii_html) also for a file saved before the builder did it,
    # so a download / share from this page never turns č into "?"
    from report import mail
    text = body.decode("utf-8", "replace")
    return mail.ascii_html(text if admin else bez_tehnike(text)).encode("ascii")


def page(qs):
    import glob
    import json
    from report import mail
    days = sorted((os.path.basename(p)[7:17] for p in glob.glob(os.path.join(OUT, "report-????-??-??.html"))),
                  reverse=True)
    try:
        with open(os.path.join(OUT, "report-state.json")) as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    sel = qs.get("dan") if qs.get("dan") in days else (days[0] if days else None)
    hour = os.environ.get("REPORT_HOUR", "7")
    b = ["<h1>Jutarnji izvještaj</h1><p class=mut>Svako jutro u "
         f"{esc(hour)}:00 (Zagreb) bot složi izvještaj: midcap trgovanje (demo i pravi novac po pravilu, "
         "otvorene pozicije, dokaz pravila, novčanik i stropovi), tržište (BTC, makro režim, makro influenceri), "
         "istraživanje (Insajderi 2.0, holderi, kritičar) i prijedlozi za midcap strategiju. "
         "Šalje se na e-mail; ovdje su zadnjih 14.</p>"]
    miss = mail.missing()
    ai = "da" if os.environ.get("ANTHROPIC_API_KEY") else "ne (na serveru nema ključa za Claude)"
    line = (f"E-mail: <b>{'server ga sam ne šalje (nije upisana lozinka za slanje e-maila)' if miss else esc(mail.method()) + ' → ' + esc(', '.join(mail.recipients()))}</b>"
            f" · AI interpretacija: <b>{esc(ai)}</b>")
    if st.get("sent"):
        line += f" · zadnji poslan: {esc(st['sent'])}"
    if st.get("error") and not miss:   # with settings missing the line above already says why
        line += f"<br><span class=bad>{esc(_err(st['error']))}</span>"
    b.append(f'<div class="card adm-only">{line}</div>')   # how it is sent is the admin's
    if not sel:
        b.append("<div class=card>Još nema izvještaja. Prvi stiže sljedeće jutro.</div>")
        return "Izvještaj", "".join(b)
    b.append("<p>" + " · ".join(f'<a href="/izvjestaj?dan={d}">{"<b>" + d + "</b>" if d == sel else d}</a>'
                                for d in days) + "</p>")
    b.append(f'<iframe src="/izvjestaj/raw/{sel}" style="width:100%;height:2400px;border:0;background:#f6f7f9;'
             f'border-radius:8px"></iframe>')
    return "Izvještaj", "".join(b)


def _err(e):
    """Last send error in plain words: no exception names or setting names."""
    e = str(e or "")
    if "nije podešen" in e or "SMTP" in e or "RESEND" in e:
        return ("Izvještaj se ne može poslati e-mailom: na serveru još nije upisana lozinka za slanje e-maila "
                "(Gmail lozinka za aplikaciju). Izvještaj se i dalje radi i vidi ovdje.")
    return "Zadnje slanje nije uspjelo: " + (e.split(": ", 1)[1] if ": " in e and e.split(": ", 1)[0].endswith("Error") else e)
