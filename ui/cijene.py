"""Prices, early-access sign-ups and B2B enquiries (28.11.2026, vlasnik: poslovni plan prihvaćen).

  /hr/cijene, /pricing        the packages: Besplatno 0 €, Pro 29 €/mj ili 290 €/god, Pro+ 79 €/mj, the founding offer
                              (first 50 subscribers -40 % for life) and the B2B section ("javite se")
  POST /cekanje               early access / weekly report: e-mail, optional name, plan, GDPR consent (league.db
                              rani_pristup). There is no payment provider yet: nothing is charged, the page says
                              billing opens soon.
  POST /b2b-upit              company, e-mail, what they need, consent (league.db b2b_upiti) + one line to the owner on
                              Telegram when TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID are set (same path as ops/diskguard)
  /prijave, /prijave.csv      the owner's list of both, CSV export (run_ui: the OWNER only)
3.12. (SEO): the page also has a standard/founding price toggle, a plan comparison ("differences only"), the measured
outcome chart of influencer calls with a calculator, FAQ + FAQPage/WebPage JSON-LD (dateModified = UPDATED) and links
to the core pages; the helpers here (columns_svg, jsonld, updated_line, links_block) are shared with ui/provjeri.
Spam: a honeypot field (a hit pretends to succeed and stores nothing), at most PER_IP_HOUR forms per hour per visitor
(hashed address, never the address itself), a cap on unhandled rows. Nobody is ever e-mailed automatically.
"""
import csv
import hashlib
import io
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
import urllib.request

from ui.html import esc

PER_IP_HOUR = 5
MAX_ROWS = 5000
PLANS = {"tjedni": ("Tjedni izvještaj", "Weekly report"), "pro": ("Pro mjesečno", "Pro monthly"),
         "pro_god": ("Pro godišnje", "Pro yearly"), "proplus": ("Pro+", "Pro+")}
WAITLIST_PLANS = ("pro", "pro_god", "proplus")
NEEDS = {"api_starter": ("API Starter", "API Starter"), "api_business": ("API Business", "API Business"),
         "integracija": ("Integracija", "Integration"), "licenca": ("Licenca podataka", "Data licence"),
         "kol": ("KOL izvještaji za agenciju", "KOL reports for an agency"), "drugo": ("Nešto drugo", "Something else")}
EMAIL = re.compile(r"[^@\s<>\"']{1,64}@[^@\s<>\"']{1,190}\.[A-Za-z]{2,24}")
SCHEMA = """
CREATE TABLE IF NOT EXISTS rani_pristup (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, plan TEXT, name TEXT,
    email TEXT, lang TEXT, consent_ts INTEGER, src TEXT, ip_hash TEXT, status TEXT DEFAULT 'novi', UNIQUE (email, plan));
CREATE TABLE IF NOT EXISTS b2b_upiti (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, company TEXT, email TEXT,
    need TEXT, interest TEXT, lang TEXT, consent_ts INTEGER, src TEXT, ip_hash TEXT, status TEXT DEFAULT 'novi');
CREATE INDEX IF NOT EXISTS rani_pristup_ip ON rani_pristup (ip_hash, ts);
CREATE INDEX IF NOT EXISTS b2b_upiti_ip ON b2b_upiti (ip_hash, ts);
CREATE TABLE IF NOT EXISTS prijave_meta (k TEXT PRIMARY KEY, v TEXT);
"""
_IPS = {}            # ip hash -> [ts] in this process (the database count also holds across restarts)
_LOCK = threading.Lock()
NOTIFY = {"fn": None}   # tests: a function(text) instead of Telegram

ERR = {
    "email": ("Upiši ispravan e-mail.", "Please enter a valid e-mail."),
    "consent": ("Za prijavu je potreban pristanak na čuvanje e-maila.", "Please tick the consent box to sign up."),
    "company": ("Upiši ime tvrtke.", "Please enter the company name."),
    "need": ("Napiši ukratko što trebate.", "Please write briefly what you need."),
    "plan": ("Odaberi paket.", "Please choose a plan."),
    "rate": ("Previše prijava s ove adrese. Pokušaj ponovno za sat vremena.",
             "Too many sign-ups from this address. Try again in an hour."),
    "full": ("Popis je trenutno pun. Pokušaj ponovno za par dana.", "The list is full right now. Try again in a few days."),
    "db": ("Prijavu trenutno nije moguće spremiti. Pokušaj ponovno za par minuta.",
           "We couldn't save this right now. Try again in a few minutes."),
}


def err_text(code, lang):
    return ERR.get(code, ERR["db"])[lang == "en"]


# ---------- store ------------------------------------------------------------------------------------------------------

def connect():
    from league import store
    con = store.connect()
    con.executescript(SCHEMA)
    return con


def _salt(con):
    r = con.execute("SELECT v FROM prijave_meta WHERE k='salt'").fetchone()
    if r:
        return r[0]
    s = secrets.token_hex(16)
    con.execute("INSERT OR IGNORE INTO prijave_meta (k, v) VALUES ('salt', ?)", (s,))
    con.commit()
    return con.execute("SELECT v FROM prijave_meta WHERE k='salt'").fetchone()[0]


def ip_hash(con, ip):
    """The visitor's address as a salted hash (never stored in the clear)."""
    return hashlib.sha256(f"{_salt(con)}|{ip or '-'}".encode()).hexdigest()[:24]


def _limited(con, h, now):
    with _LOCK:
        hits = [t for t in _IPS.get(h, []) if now - t < 3600]
        _IPS[h] = hits
        mem = len(hits)
    db = 0
    for tbl in ("rani_pristup", "b2b_upiti"):
        db += con.execute(f"SELECT COUNT(*) FROM {tbl} WHERE ip_hash=? AND ts>?", (h, int(now - 3600))).fetchone()[0]
    return max(mem, db) >= PER_IP_HOUR


def _hit(h, now):
    with _LOCK:
        _IPS.setdefault(h, []).append(now)


def _clean(s, n):
    return re.sub(r"[\x00-\x1f<>]", " ", re.sub(r"\s+", " ", (s or "").strip()))[:n].strip()


def submit(form, ip="", now=None):
    """Early access / weekly report. -> (True, None) when stored (or a honeypot hit / a repeat), else (False, code)."""
    now = now or time.time()
    if (form.get("web") or "").strip():
        return True, None
    plan = form.get("plan") or ""
    if plan not in PLANS:
        return False, "plan"
    email = (form.get("email") or "").strip()[:120]
    if not EMAIL.fullmatch(email):
        return False, "email"
    if form.get("consent") != "1":
        return False, "consent"
    lang = "en" if form.get("lang") == "en" else "hr"
    from ui import obavijesti
    try:
        con = connect()
        try:
            obavijesti.pripremi(con)
            h = ip_hash(con, ip)
            if _limited(con, h, now):
                return False, "rate"
            if (con.execute("SELECT COUNT(*) FROM rani_pristup WHERE status='novi'").fetchone()[0] or 0) >= MAX_ROWS:
                return False, "full"
            # 22.12.: stored with the owner's notice, which its own thread sends (a repeat is no news)
            cur = obavijesti.spremi(
                con, "INSERT OR IGNORE INTO rani_pristup (ts, plan, name, email, lang, consent_ts, src, ip_hash) "
                "VALUES (?,?,?,?,?,?,?,?)", (int(now), plan, _clean(form.get("name"), 60), email.lower(), lang, int(now),
                                             _clean(form.get("src"), 40), h), "cekanje", now)
            con.commit()
            _hit(h, now)
        finally:
            con.close()
    except sqlite3.Error as e:
        print(f"cijene: prijava nije spremljena: {type(e).__name__}: {e}"[:200], flush=True)
        return False, "db"
    if cur.rowcount:
        print(f"cijene: nova prijava ({plan})", flush=True)
    return True, None


def submit_b2b(form, ip="", now=None):
    """B2B enquiry. -> (True, None) or (False, code); a stored one sends the owner one short line."""
    now = now or time.time()
    if (form.get("web") or "").strip():
        return True, None
    company = _clean(form.get("company"), 80)
    email = (form.get("email") or "").strip()[:120]
    need = _clean(form.get("need"), 1500)
    interest = form.get("interest") if form.get("interest") in NEEDS else "drugo"
    if len(company) < 2:
        return False, "company"
    if not EMAIL.fullmatch(email):
        return False, "email"
    if len(need) < 5:
        return False, "need"
    if form.get("consent") != "1":
        return False, "consent"
    lang = "en" if form.get("lang") == "en" else "hr"
    try:
        con = connect()
        try:
            h = ip_hash(con, ip)
            if _limited(con, h, now):
                return False, "rate"
            if (con.execute("SELECT COUNT(*) FROM b2b_upiti WHERE status='novi'").fetchone()[0] or 0) >= MAX_ROWS:
                return False, "full"
            con.execute("INSERT INTO b2b_upiti (ts, company, email, need, interest, lang, consent_ts, src, ip_hash) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (int(now), company, email.lower(), need, interest, lang, int(now),
                                                       _clean(form.get("src"), 40), h))
            con.commit()
            _hit(h, now)
        finally:
            con.close()
    except sqlite3.Error as e:
        print(f"cijene: B2B upit nije spremljen: {type(e).__name__}: {e}"[:200], flush=True)
        return False, "db"
    notify(f"novi B2B upit: {company} ({NEEDS[interest][0]}). Pogledaj /prijave.")
    return True, None


def notify(text):
    """The owner: the server log always, Telegram when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set (a thread)."""
    print(f"cijene: {text}", flush=True)
    if NOTIFY["fn"]:
        return NOTIFY["fn"](text)
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False

    def send():
        try:
            data = urllib.parse.urlencode({"chat_id": chat, "text": f"MemeSonar · {text}",
                                           "disable_web_page_preview": "true"}).encode()
            urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data, timeout=15).read()
        except Exception as e:  # noqa: BLE001 - the log line is there anyway
            print(f"cijene: Telegram nije poslan ({type(e).__name__})", flush=True)
    threading.Thread(target=send, daemon=True).start()
    return True


def rows(table):
    con = connect()
    try:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY id DESC")]
    finally:
        con.close()


# ---------- owner page --------------------------------------------------------------------------------------------------

def owner_page(qs=None):
    """(title, body) for /prijave: both lists, newest first, with CSV links. The caller checks the owner."""
    wl, b2b = rows("rani_pristup"), rows("b2b_upiti")
    from ui import redak as rd
    when = (lambda ts: time.strftime("%d.%m.%Y. %H:%M", rd.zg(ts)) + " CET" if ts else "–")
    cnt = {}
    for r in wl:
        cnt[r["plan"]] = cnt.get(r["plan"], 0) + 1
    summary = " · ".join(f"{PLANS.get(p, (p,))[0]}: <b>{n}</b>" for p, n in sorted(cnt.items())) or "još nitko"
    trs = "".join(f"<tr><td>{when(r['ts'])}</td><td>{esc(PLANS.get(r['plan'], (r['plan'],))[0])}</td>"
                  f"<td>{esc(r['email'])}</td><td>{esc(r['name'] or '')}</td><td>{esc(r['lang'] or '')}</td>"
                  f"<td>{esc(r['src'] or '')}</td></tr>" for r in wl[:500])
    brs = "".join(f"<tr><td>{when(r['ts'])}</td><td>{esc(r['company'])}</td><td>{esc(r['email'])}</td>"
                  f"<td>{esc(NEEDS.get(r['interest'], (r['interest'],))[0])}</td><td>{esc(r['need'])}</td></tr>"
                  for r in b2b[:500])
    body = (
        "<h1>Prijave i B2B upiti</h1>"
        "<div class=card><p>Rani pristup i tjedni izvještaj s javnih stranica (/hr/cijene, naslovnica). Naplata još ne "
        "postoji: nitko nije ništa platio, a nikome se ništa ne šalje automatski.</p>"
        f"<p>{summary} · B2B upita: <b>{len(b2b)}</b></p>"
        "<p><a href='/prijave.csv?t=cekanje'>Izvoz prijava (CSV)</a> · <a href='/prijave.csv?t=b2b'>Izvoz B2B upita "
        "(CSV)</a></p>"
        "<p><a href='/prijave/skup'>Skup podataka o bondanju: stanje i preuzimanje</a></p></div>"   # 21.12. (paket)
        "<h2>Rani pristup i tjedni izvještaj</h2><div class=card><table><tr><th>Vrijeme</th><th>Paket</th><th>E-mail</th>"
        f"<th>Ime</th><th>Jezik</th><th>Izvor</th></tr>{trs or '<tr><td colspan=6>Još nema prijava.</td></tr>'}</table></div>"
        "<h2>B2B upiti</h2><div class=card><table><tr><th>Vrijeme</th><th>Tvrtka</th><th>E-mail</th><th>Zanima ih</th>"
        f"<th>Što trebaju</th></tr>{brs or '<tr><td colspan=5>Još nema upita.</td></tr>'}</table></div>")
    return "Prijave", body


def csv_export(kind):
    """(file name, csv text) of one list; kind 'cekanje' or 'b2b'."""
    table, cols = (("b2b_upiti", ("id", "ts", "company", "email", "interest", "need", "lang", "consent_ts", "src", "status"))
                   if kind == "b2b" else
                   ("rani_pristup", ("id", "ts", "plan", "email", "name", "lang", "consent_ts", "src", "status")))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows(table):
        w.writerow([_csv_cell(r.get(c)) for c in cols])
    return f"memesonar-{'b2b' if kind == 'b2b' else 'prijave'}-{time.strftime('%Y%m%d')}.csv", buf.getvalue()


def _csv_cell(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s   # no formula runs when the owner opens it in a sheet


# ---------- the public page -------------------------------------------------------------------------------------------

T = {
    "hr": dict(
        title="Cijene MemeSonara: besplatno, Pro i Pro+ za Solana podatke",
        desc="Besplatno 0 €, Pro 29 € mjesečno, Pro+ 79 € mjesečno. Izmjereni podaci o Solana memecoinima s točnošću "
             "uz svaku ocjenu. Prvih 50 pretplatnika −40 % zauvijek.",
        h1="Cijene", lead="Plaćaš izmjerene podatke, ne obećanje zarade. Uz svaku ocjenu piše koliko je točno pogađala "
                          "na danima koje nije vidjela.",
        founding="<b>Osnivačka ponuda:</b> prvih 50 pretplatnika dobiva −40 % zauvijek (Pro 17,40 €/mj ili 174 €/god, "
                 "Pro+ 47,40 €/mj).",
        soon="Naplata se uskoro otvara. Upis za rani pristup ništa ne naplaćuje: javimo ti se e-mailom kad se otvori, "
             "a osnivačka cijena vrijedi za prvih 50 koji se tada pretplate.",
        plans=[("free", "Besplatno", "0 €", "zauvijek",
                ["Podaci s 24 h zakašnjenja", "„Provjeri influencera”: 3 provjere dnevno", "Osnovni rizik tokena",
                 "Ljestvica influencera i stranice tokena"], "Počni besplatno"),
               ("pro", "Pro", "29 €", "mjesečno ili 290 € godišnje",
                ["Svježi podaci, bez zakašnjenja", "Profili osoba: skupine povezanih novčanika",
                 "Kopirljivost novčanika i influencera", "Točnost uz svaku ocjenu",
                 "Alarmi na Telegramu za 20 novčanika ili influencera"], "Rani pristup"),
               ("proplus", "Pro+", "79 €", "mjesečno",
                ["Sve iz paketa Pro", "API: 5.000 zahtjeva dnevno", "Izvoz u CSV",
                 "Moć poziva skupina influencera"], "Rani pristup")],
        wl_h="Rani pristup", wl_p="Ostavi e-mail i odaberi paket. Ime nije obavezno.",
        f_name="Ime (nije obavezno)", f_plan="Paket",
        f_ok="<b>Upisan si za rani pristup.</b> Javimo ti se e-mailom kad se naplata otvori.",
        f_consent="Pristajem da MemeSonar čuva moj e-mail i javi mi se kad se naplata otvori. Podatke ne dijelimo ni s "
                  "kim i brišemo ih na zahtjev.",
        f_btn="Upiši me",
        b2b_h="Za tvrtke", b2b_p="Podaci za vaš proizvod, istraživanje ili klijente. Javite se i dogovorimo.",
        b2b=[("API Starter", "199 $/mj", "Rizik tokena, novčanici, influenceri i signali s 24 h zakašnjenja ili svježe."),
             ("API Business", "499 $/mj", "Veći broj zahtjeva, svježi podaci i podrška za integraciju."),
             ("Integracije", "javite se", "Naši podaci u vašem botu, terminalu ili aplikaciji."),
             ("Licenca podataka", "javite se", "Povijesni izmjereni podaci za istraživanje ili modele."),
             ("KOL izvještaji za agencije", "javite se", "Što su pozivi pojedinih influencera stvarno donijeli, nakon "
                                                         "troška, prije nego što ih angažirate.")],
        b_company="Tvrtka", b_email="Poslovni e-mail", b_interest="Što vas zanima", b_need="Što trebate",
        b_ph="Npr. API za rizik tokena u našoj aplikaciji, oko 50.000 zahtjeva mjesečno.",
        b_consent="Pristajem da MemeSonar čuva ove podatke i javi se na ovaj e-mail u vezi s upitom.",
        b_btn="Pošalji upit", b_ok="<b>Upit je poslan.</b> Javimo se na tvoj e-mail, obično unutar dva radna dana.",
        faq=[("Što dobivam besplatno?", "Javne stranice s podacima starijima od 24 sata, tri provjere influencera "
              "dnevno i osnovni rizik tokena. Bez kartice i bez registracije."),
             ("Kad se otvara naplata?", "Uskoro. Do tada se možeš upisati za rani pristup; nitko ti ništa ne naplaćuje "
              "dok se sam ne pretplatiš."),
             ("Je li ovo trading bot ili financijski savjet?", "Ni jedno ni drugo. Prodajemo izmjerene podatke o "
              "prošlim pozivima, novčanicima i tokenima, s veličinom uzorka i točnošću. Odluka je uvijek tvoja."),
             ("Što točno znači osnivačka ponuda?", "Prvih 50 pretplatnika plaća 40 % manje dok god ima pretplatu: Pro "
              "17,40 € mjesečno ili 174 € godišnje, Pro+ 47,40 € mjesečno. Cijena se tim pretplatnicima ne diže ni kad "
              "se osnivačka mjesta popune."),
             ("Koja je razlika između paketa Pro i Pro+?", "Pro daje svježe podatke, profile osoba, kopirljivost i "
              "alarme. Pro+ uz sve to dodaje API s 5.000 zahtjeva dnevno, izvoz u CSV i moć poziva skupina "
              "influencera, za one koji podatke uvoze u vlastite alate."),
             ("Zašto su svi brojevi „nakon troška od 3 %”?", "Kupnja i prodaja memecoina nisu besplatne: naknade, "
              "slippage i prioritetna naknada zajedno lako pojedu nekoliko posto. Nikad ne računamo manje od 3 % za "
              "kupnju i prodaju, pa brojka pokazuje ono što bi stvarno ostalo u novčaniku, a ne samo kretanje cijene."),
             ("Odakle su brojke na ovoj stranici?", "Iz naših mjerenja poziva influencera starijih od 24 sata. "
              "Izbacujemo botove, zakašnjele pozive (cijena se već udvostručila prije objave) i pretrage koje kreću "
              "od tokena koji su već narasli. Detalje opisuje stranica o metodologiji."),
             ("Imate li API za tvrtke?", "Imamo: API Starter za 199 $ mjesečno i API Business za 499 $ mjesečno, a "
              "integracije, licencu podataka i KOL izvještaje dogovaramo pojedinačno. Pošaljite upit obrascem iznad.")],
        faq_h="Pitanja o cijenama", free_href="/hr/provjeri-influencera"),
    "en": dict(
        title="MemeSonar pricing: Free, Pro and Pro+ for Solana data",
        desc="Free €0, Pro €29 a month, Pro+ €79 a month. Measured data on Solana memecoins with the accuracy next to "
             "every score. First 50 subscribers get 40% off for life.",
        h1="Pricing", lead="You pay for measured data, not a promise of profit. Every score shows how often it was "
                           "right on days it had not seen.",
        founding="<b>Founding offer:</b> the first 50 subscribers get 40% off for life (Pro €17.40/mo or €174/yr, Pro+ "
                 "€47.40/mo).",
        soon="Billing opens soon. Signing up for early access charges nothing: we e-mail you when it opens, and the "
             "founding price holds for the first 50 who subscribe then.",
        plans=[("free", "Free", "€0", "forever",
                ["Data with a 24 h delay", "“Check an influencer”: 3 checks a day", "Basic token risk",
                 "Influencer ranking and token pages"], "Start for free"),
               ("pro", "Pro", "€29", "a month or €290 a year",
                ["Fresh data, no delay", "People profiles: groups of linked wallets", "Copyability of wallets and influencers",
                 "Accuracy next to every score", "Telegram alerts for 20 wallets or influencers"], "Early access"),
               ("proplus", "Pro+", "€79", "a month",
                ["Everything in Pro", "API: 5,000 requests a day", "CSV export", "Call power of influencer groups"],
                "Early access")],
        wl_h="Early access", wl_p="Leave your e-mail and choose a plan. Your name is optional.",
        f_name="Name (optional)", f_plan="Plan",
        f_ok="<b>You are on the early-access list.</b> We will e-mail you when billing opens.",
        f_consent="Yes, MemeSonar may keep my e-mail and contact me when billing opens. We never share it and "
                  "delete it on request.",
        f_btn="Sign me up",
        b2b_h="For companies", b2b_p="Data for your product, research or clients. Get in touch and we will agree the "
                                     "details.",
        b2b=[("API Starter", "$199/mo", "Token risk, wallets, influencers and signals, delayed by 24 h or fresh."),
             ("API Business", "$499/mo", "More requests, fresh data and help with the integration."),
             ("Integrations", "get in touch", "Our data inside your bot, terminal or app."),
             ("Data licence", "get in touch", "Historical measured data for research or models."),
             ("KOL reports for agencies", "get in touch", "What an influencer's calls really returned, after cost, "
                                                         "before you hire them.")],
        b_company="Company", b_email="Work e-mail", b_interest="What interests you", b_need="What you need",
        b_ph="E.g. a token risk API inside our app, about 50,000 requests a month.",
        b_consent="Yes, MemeSonar may keep these details and reply to this e-mail about the enquiry.",
        b_btn="Send the enquiry", b_ok="<b>Enquiry sent.</b> We will reply to your e-mail, usually within two working days.",
        faq=[("What do you get for free?", "The public pages with data older than 24 hours, three influencer checks a day "
              "and basic token risk. No card and no sign-up."),
             ("When does billing open?", "Soon. Until then you can sign up for early access; nothing is charged until "
              "you subscribe yourself."),
             ("Is this a trading bot or financial advice?", "Neither. We sell measured data on past calls, wallets and "
              "tokens, with the sample size and accuracy. The decision is always yours."),
             ("What exactly is the founding offer?", "The first 50 subscribers pay 40% less for as long as they stay "
              "subscribed: Pro €17.40 a month or €174 a year, Pro+ €47.40 a month. Their price does not go up once "
              "the founding places are taken."),
             ("What is the difference between Pro and Pro+?", "Pro gives you fresh data, people profiles, copyability "
              "and alerts. Pro+ adds an API with 5,000 requests a day, CSV export and the call power of influencer "
              "groups, for people who pull the data into their own tools."),
             ("Why is every number “after a 3% cost”?", "Buying and selling a memecoin is not free: fees, slippage and "
              "the priority fee easily add up to a few percent. We never count less than 3% for a buy and a sell, so "
              "the number shows what would really have stayed in your wallet, not just how the price moved."),
             ("Where do the numbers on this page come from?", "From our own measurements of influencer calls older "
              "than 24 hours. We leave out bots, late calls (the price had already doubled before the post) and "
              "searches that start from tokens that already rose. The methodology page has the details."),
             ("Do you have an API for companies?", "Yes: API Starter at $199 a month and API Business at $499 a month; "
              "integrations, data licences and KOL reports are agreed one by one. Send an enquiry with the form above.")],
        faq_h="Pricing questions", free_href="/check-influencer"),
}

UPDATED = "2026-12-03"     # the visible "Updated" line and dateModified of both product pages (ui/provjeri uses it too)

# 3.12. (SEO): the new blocks of the page. Every number in them comes from naslovnica.proof() (counted in the background
# by ui/landing, never on a page view); a block whose numbers are missing is left out, never shown with a dash.
X = {
    "hr": dict(
        upd="Ažurirano {d}",
        bill=("Standardna cijena", "Osnivačka cijena (−40 %)"), bill_l="Prikaz cijena",
        found_p={"pro": ("17,40 €", "mjesečno ili 174 € godišnje"), "proplus": ("47,40 €", "mjesečno")},
        cmp_h="Usporedba paketa", cmp_diff="Prikaži samo razlike",
        cmp_cols=("Što dobivaš", "Besplatno", "Pro", "Pro+"),
        cmp_rows=[("Kašnjenje podataka", "24 h", "bez kašnjenja", "bez kašnjenja"),
                  ("Provjere influencera", "3 dnevno", "neograničeno", "neograničeno"),
                  ("Osnovni rizik tokena", True, True, True),
                  ("Ljestvica influencera i stranice tokena", True, True, True),
                  ("Profili osoba (povezani novčanici)", False, True, True),
                  ("Kopirljivost novčanika i influencera", False, True, True),
                  ("Točnost uz svaku ocjenu", False, True, True),
                  ("Alarmi na Telegramu", False, "20 praćenja", "20 praćenja"),
                  ("API", False, False, "5.000 zahtjeva dnevno"),
                  ("Izvoz u CSV", False, False, True),
                  ("Moć poziva skupina influencera", False, False, True)],
        yes="da", no="ne",
        sv_h="Koliko košta pratiti pozive naslijepo",
        sv_p="Prije nego što platiš bilo što, pogledaj što su pozivi influencera stvarno donijeli. Ovo su svi čisti "
             "pozivi koje smo izmjerili u zadnjih 30 dana: ishod dan nakon objave, nakon troška od 3\u00a0%.",
        ch_t="Ishod poziva influencera 24 sata nakon objave, nakon troška",
        ch_lab=("≤ −90 %", "−90 do −50", "−50 do 0", "0 do +50", "+50 do +100", "≥ +100 %"),
        ch_meta="n = {n} poziva · zadnjih 30 dana, do {d} · udio poziva u svakom rasponu",
        ch_sum="Medijan poziva završio je na {med} nakon troška; {up} poziva bilo je u plusu, a {loss} na tokenu koji je "
               "pao 90 % ili više.",
        calc_h="Kalkulator: što bi ti pozivi napravili tvom novčaniku",
        calc_sub="Upiši svoj tipičan ulog i koliko poziva tjedno pratiš. Računamo s izmjerenim udjelima iznad.",
        c_buy="Ulog po pozivu ($)", c_calls="Poziva tjedno",
        c_out=("tokena tjedno završi s padom 90 % ili više", "izgubljeno tjedno samo na takvim tokenima",
               "tjedni ishod uz tipičan (medijan) poziv", "isto, preračunato na godinu"),
        c_note="Medijan je ishod tipičnog poziva; rijetki veliki dobici ga ne pomiču. Prošli rezultati, ne predviđanje.",
        c_lb="Tko je iznad prosjeka: ljestvica influencera",
        more_h="Besplatno već sada",
        more=[("/hr/provjeri-influencera", "Provjeri influencera", "Što su pozivi jednog računa donijeli nakon troška."),
              ("/hr/influenceri", "Ljestvica influencera", "Tko zove tokene koji dan kasnije ostanu u plusu."),
              ("/hr/provjera", "Provjera ruga", "Sigurnosna ocjena za svaki praćeni coin."),
              ("/hr/solana-meme-coini", "Solana meme coini", "Najveći coini s izmjerenim rizikom."),
              ("/hr/indeks-sezone-meme-coina", "Indeks sezone meme coina", "Je li tržište memecoina vruće ili hladno.")]),
    "en": dict(
        upd="Updated {d}",
        bill=("Standard price", "Founding price (−40%)"), bill_l="Show prices",
        found_p={"pro": ("€17.40", "a month or €174 a year"), "proplus": ("€47.40", "a month")},
        cmp_h="Compare the plans", cmp_diff="Show differences only",
        cmp_cols=("What you get", "Free", "Pro", "Pro+"),
        cmp_rows=[("Data delay", "24 h", "no delay", "no delay"),
                  ("Influencer checks", "3 a day", "unlimited", "unlimited"),
                  ("Basic token risk", True, True, True),
                  ("Influencer ranking and token pages", True, True, True),
                  ("People profiles (linked wallets)", False, True, True),
                  ("Copyability of wallets and influencers", False, True, True),
                  ("Accuracy next to every score", False, True, True),
                  ("Telegram alerts", False, "20 follows", "20 follows"),
                  ("API", False, False, "5,000 requests a day"),
                  ("CSV export", False, False, True),
                  ("Call power of influencer groups", False, False, True)],
        yes="yes", no="no",
        sv_h="What following calls blindly costs",
        sv_p="Before you pay for anything, look at what influencer calls really returned. These are all the clean calls "
             "we measured in the last 30 days: the result a day after the post, after a 3% cost.",
        ch_t="Influencer call results 24 hours after the post, after cost",
        ch_lab=("≤ −90%", "−90 to −50", "−50 to 0", "0 to +50", "+50 to +100", "≥ +100%"),
        ch_meta="n = {n} calls · last 30 days, up to {d} · share of calls in each range",
        ch_sum="The median call ended at {med} after cost; {up} of calls were up, and {loss} were on a token that fell "
               "90% or more.",
        calc_h="Calculator: what those calls would do to your wallet",
        calc_sub="Enter your typical buy size and how many calls you follow a week. We use the measured shares above.",
        c_buy="Buy per call ($)", c_calls="Calls a week",
        c_out=("tokens a week end down 90% or more", "lost a week on those tokens alone",
               "weekly result at the typical (median) call", "the same over a year"),
        c_note="The median is the result of a typical call; rare big wins do not move it. Past results, not a prediction.",
        c_lb="Who beats the average: the influencer ranking",
        more_h="Free right now",
        more=[("/check-influencer", "Check an influencer", "What one account's calls returned after cost."),
              ("/influencers", "Influencer ranking", "Who calls tokens that are still up a day later."),
              ("/rug-check", "Rug check", "A safety score for every tracked coin."),
              ("/solana-meme-coins", "Solana meme coins", "The biggest coins with measured risk."),
              ("/meme-coin-season-index", "Meme coin season index", "Is the memecoin market hot or cold.")]),
}


def spct(x, lang, signed=False):
    """A share as text: '26 %' / '26%', signed '+5 %' (a real minus sign)."""
    s = f"{x * 100:+.0f}" if signed else f"{x * 100:.0f}"
    s = s.replace("-", "−")
    return s + ("%" if lang == "en" else " %")


def updated_line(lang, day=UPDATED):
    from ui import naslovnica as N
    return f"<p class=cj-upd><time datetime={day}>{esc(X[lang]['upd'].format(d=N.day_text(day, lang)))}</time></p>"


def jsonld(lang, path, title, desc, faq, day=UPDATED):
    """WebPage (dateModified) + FAQPage of a product page, as one <script type=application/ld+json>."""
    import json
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    data = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "name": title, "description": desc, "url": base + path, "inLanguage": lang,
         "dateModified": day, "isPartOf": {"@type": "WebSite", "name": "MemeSonar", "url": base + "/"}},
        {"@type": "FAQPage", "inLanguage": lang, "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}]}
    return ('<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
            + "</script>")


def columns_svg(values, labels, colors, title, desc, marker=None, vlabels=None, sid="c"):
    """A server-drawn column chart (inline SVG that scales to any width). values: fractions (heights relative to the
    largest); marker: (x position 0..1 across the plot, text) for a dashed vertical line."""
    W, H, top, bot, left, right = 360, 230, 30, 36, 4, 4
    n = len(values)
    pw, ph = W - left - right, H - top - bot
    bw = pw / n
    vmax = max(values) or 1
    parts = []
    for i, (v, lab, col) in enumerate(zip(values, labels, colors)):
        h = ph * v / vmax
        x, cx = left + i * bw + bw * 0.1, left + i * bw + bw / 2
        y = top + ph - h
        parts.append(f"<rect x='{x:.1f}' y='{y:.1f}' width='{bw * 0.8:.1f}' height='{max(h, 1):.1f}' rx='3' fill='{col}'/>")
        if vlabels:
            parts.append(f"<text x='{cx:.1f}' y='{y - 5:.1f}' text-anchor='middle' class=v>{esc(vlabels[i])}</text>")
        if lab:
            parts.append(f"<text x='{cx:.1f}' y='{H - bot + 15:.1f}' text-anchor='middle' class=l>{esc(lab)}</text>")
    if marker:
        mx = left + pw * max(0.0, min(1.0, marker[0]))
        anchor, dx = ("end", -5) if marker[0] > 0.55 else ("start", 5)
        parts.append(f"<line x1='{mx:.1f}' x2='{mx:.1f}' y1='{top - 18}' y2='{top + ph}' class=mk />"
                     f"<text x='{mx + dx:.1f}' y='{top - 10}' text-anchor='{anchor}' class=mt>{esc(marker[1])}</text>")
    return (f"<svg class=cj-svg viewBox='0 0 {W} {H}' role=img aria-labelledby=svgt-{sid}>"
            f"<title id=svgt-{sid}>{esc(title)}</title><desc>{esc(desc)}</desc>"
            f"<line x1='{left}' x2='{W - right}' y1='{top + ph}' y2='{top + ph}' class=ax />{''.join(parts)}</svg>")


VIZ_CSS = """
.cj-upd{color:var(--mut);font-size:13.5px;margin:-24px 0 26px}
.cj-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.cj-viz{border:1px solid var(--line);border-radius:20px;background:#fff;padding:18px 18px 14px;margin:0 0 18px;max-width:820px}
.cj-viz h3{margin:0 0 4px;font-size:18px;letter-spacing:-.01em}.cj-viz .m{color:var(--mut);font-size:13px;margin:0 0 6px}
.cj-viz figcaption{font-size:15px;margin-top:8px}
.cj-svg{width:100%;height:auto;display:block;max-width:640px}
.cj-svg text{font:650 11px system-ui,-apple-system,Segoe UI,Roboto,sans-serif;fill:#0b1220}
.cj-svg text.l{font-weight:500;fill:#5b6474;font-size:9.5px}.cj-svg .ax{stroke:#e8ebf2;stroke-width:1}
.cj-svg .mk{stroke:#0b1220;stroke-width:1.3;stroke-dasharray:4 3}.cj-svg text.mt{font-size:10.5px}
.cj-links{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px;margin:0 0 20px}
.cj-links a{display:block;border:1px solid var(--line);border-radius:16px;padding:14px 16px;background:#fff;color:var(--fg);
text-decoration:none}.cj-links a b{display:block;color:var(--acc);font-size:15.5px}.cj-links a span{color:var(--mut);font-size:14px}
.cj-seg{display:inline-flex;flex-wrap:wrap;gap:4px;border:1px solid var(--line);border-radius:22px;padding:4px;margin:0 0 16px;
background:var(--soft);max-width:100%}.cj-seg label{cursor:pointer;position:relative}
.cj-seg input{position:absolute;opacity:0;width:1px;height:1px}
.cj-seg span{display:block;padding:7px 14px;border-radius:999px;font-size:14px;font-weight:600;color:var(--mut)}
.cj-seg input:checked+span{background:#fff;color:var(--fg);box-shadow:0 1px 3px rgba(11,18,32,.12)}
.cj-seg input:focus-visible+span{outline:2px solid var(--acc)}
.cj-cmp{max-width:820px;margin:0 0 40px}.cj-cmp table{width:100%;border-collapse:collapse;font-size:14.5px;table-layout:fixed}
.cj-cmp th,.cj-cmp td{border-bottom:1px solid var(--line);padding:10px 6px;text-align:center;vertical-align:top;
overflow-wrap:anywhere}.cj-cmp th:first-child,.cj-cmp td:first-child{text-align:left;width:40%}
.cj-cmp tbody th{font-weight:550}.cj-cmp td.y{color:var(--good-t,#15803d);font-weight:800}.cj-cmp td.n{color:#b8c0cc}
.cj-cmp.diff tr.same{display:none}.cj-cmp .ck{display:inline-flex;gap:8px;align-items:center;font-size:14px;color:var(--mut);
margin:0 0 8px;cursor:pointer}.cj-cmp .ck input{width:18px;height:18px;-webkit-appearance:checkbox;appearance:auto}
@media(max-width:480px){.cj-cmp table{font-size:13px}.cj-cmp th,.cj-cmp td{padding:9px 3px}.cj-viz{padding:14px 12px 10px}}
"""

PAGE_JS = """
(function(){var r=document.querySelectorAll('input[name=cjbill]');function bill(){var f=document.querySelector(
'input[name=cjbill]:checked');f=!!f&&f.value=='f';document.querySelectorAll('[data-f]').forEach(function(e){if(!e.dataset.s)
e.dataset.s=e.textContent;e.textContent=f?e.dataset.f:e.dataset.s})}r.forEach(function(x){x.addEventListener('change',bill)});
var d=document.getElementById('cjdiff'),t=document.getElementById('cjcmp');if(d&&t)d.addEventListener('change',function(){
t.classList.toggle('diff',d.checked)});
var c=document.getElementById('cjcalc');if(!c)return;var q=c.dataset,loc=q.lang=='hr'?'hr-HR':'en-US';function money(v){
return new Intl.NumberFormat(loc,{style:'currency',currency:'USD',maximumFractionDigits:0}).format(v)}function n1(v){return new
Intl.NumberFormat(loc,{maximumFractionDigits:1}).format(v)}function go(){var b=Math.max(0,+c.querySelector('[name=buy]').value||0),
k=Math.max(0,+c.querySelector('[name=calls]').value||0),loss=+q.loss,lm=+q.lossmean,med=+q.med,o=c.querySelectorAll('.co b');
o[0].textContent=n1(k*loss)+' / '+n1(k);o[1].textContent=money(-k*loss*b*lm);o[2].textContent=money(k*b*med);
o[3].textContent=money(52*k*b*med)}c.addEventListener('input',go);go()})();
"""


def dist_block(lang, d):
    """The outcome chart and the calculator ('' without measured numbers)."""
    from ui import naslovnica as N
    if not d or not d.get("buckets") or not d.get("n"):
        return ""
    t = X[lang]
    n = d["n"]
    shares = [b / n for b in d["buckets"]]
    summary = t["ch_sum"].format(med=spct(d["median"], lang, True), up=spct(d["up"], lang), loss=spct(d["loss"], lang))
    svg = columns_svg(shares, t["ch_lab"], ["#dc2626", "#f87171", "#fca5a5", "#86efac", "#4ade80", "#16a34a"],
                      t["ch_t"], summary, vlabels=[spct(x, lang) for x in shares], sid="ishodi")
    chart = (f"<figure class=cj-viz id=ishodi><h3>{esc(t['ch_t'])}</h3>"
             f"<p class=m>{esc(t['ch_meta'].format(n=N.num(n, lang), d=N.day_text(d['day'], lang)))}</p>{svg}"
             f"<figcaption>{esc(summary)}</figcaption></figure>")
    calc = ""
    if d.get("loss_mean") is not None:
        outs = "".join(f"<div><b>&nbsp;</b><span>{esc(x)}</span></div>" for x in t["c_out"])
        calc = (f"<figure class=calc id=cjcalc data-lang={lang} data-loss='{d['loss']:.4f}' "
                f"data-lossmean='{d['loss_mean']:.4f}' data-med='{d['median']:.4f}' style='max-width:820px'>"
                f"<figcaption><b>{esc(t['calc_h'])}</b><span>{esc(t['calc_sub'])}</span></figcaption><div class=ci>"
                f"<label>{esc(t['c_buy'])}<input name=buy type=number inputmode=decimal min=0 step=10 value=100></label>"
                f"<label>{esc(t['c_calls'])}<input name=calls type=number inputmode=numeric min=0 max=500 step=1 value=5>"
                f"</label></div><div class=co>{outs}</div><p class=cn>{esc(t['c_note'])} "
                f"<a href={N.href_lb(lang)}>{esc(t['c_lb'])} →</a></p></figure>")
    return (f"<h2 id=ustedi style='margin-top:56px'>{esc(t['sv_h'])}</h2><p class=lead>{esc(t['sv_p'])}</p>"
            f"{chart}{calc}")


def compare_table(lang):
    t = X[lang]
    head = "".join(f"<th scope=col>{esc(c)}</th>" for c in t["cmp_cols"])
    rows = []
    for name, *cells in t["cmp_rows"]:
        same = len({str(c) for c in cells}) == 1
        tds = "".join(f"<td class=y><span aria-hidden=true>✓</span><span class=cj-sr>{t['yes']}</span></td>" if c is True
                      else f"<td class=n><span aria-hidden=true>✕</span><span class=cj-sr>{t['no']}</span></td>"
                      if c is False else f"<td>{esc(c)}</td>" for c in cells)
        rows.append(f"<tr{' class=same' if same else ''}><th scope=row>{esc(name)}</th>{tds}</tr>")
    return (f"<h2 id=usporedba>{esc(t['cmp_h'])}</h2><div class=cj-cmp id=cjcmp>"
            f"<label class=ck><input type=checkbox id=cjdiff>{esc(t['cmp_diff'])}</label>"
            f"<table class=nomob><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>")


def links_block(lang, title=None):
    t = X[lang]
    cards = "".join(f"<a href={h}><b>{esc(n)} →</b><span>{esc(d)}</span></a>" for h, n, d in t["more"])
    return f"<h2 style='margin-top:56px'>{esc(title or t['more_h'])}</h2><div class=cj-links>{cards}</div>"


def proof_data():
    """The numbers counted in the background (naslovnica.proof via ui/landing), {} right after a restart."""
    try:
        from ui import landing
        return (landing.stats()[0] or {}).get("dokaz") or {}
    except Exception:  # noqa: BLE001 - the page renders without its data blocks
        return {}


CSS = """<style>
.cj-found{background:#eef2ff;border:1px solid #c7d2fe;border-radius:16px;padding:14px 18px;margin:0 0 22px;font-size:15.5px}
.cj-plans{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin:0 0 14px}
.cj-plan{background:#fff;border:1px solid var(--line);border-radius:22px;padding:24px;display:flex;flex-direction:column}
.cj-plan.hi{border-color:var(--acc);box-shadow:0 24px 60px -36px rgba(79,70,229,.65)}
.cj-plan h2{font-size:22px;margin:0 0 6px}.cj-plan .pr{font-size:38px;font-weight:800;letter-spacing:-.03em;line-height:1.1}
.cj-plan .per{color:var(--mut);font-size:14px;margin:2px 0 16px}
.cj-plan ul{list-style:none;padding:0;margin:0 0 20px;display:grid;gap:9px;flex:1}
.cj-plan li{position:relative;padding-left:26px;font-size:15px}.cj-plan li:before{content:"✓";position:absolute;left:0;
color:var(--good-t,#15803d);font-weight:800}.cj-plan .btn{width:100%}
.cj-soon{color:var(--mut);font-size:14.5px;margin:0 0 40px}
.cj-b2b{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px;margin:0 0 22px}
.cj-b2b div{border:1px solid var(--line);border-radius:18px;padding:16px;background:#fff}
.cj-b2b b{display:block}.cj-b2b em{display:block;font-style:normal;font-weight:750;color:var(--acc);margin:2px 0 6px}
.cj-b2b span{color:var(--mut);font-size:14px}
form.rq textarea{width:100%;margin-top:6px;background:var(--soft);color:var(--fg);border:1px solid var(--line);
border-radius:14px;padding:14px 16px;font:inherit;font-size:16px;min-height:110px}
.cj-wrap{max-width:560px}
@media(max-width:860px){.cj-plans{grid-template-columns:1fr}}
</style>"""


# 25.12.: the ECB's terms: buyers must know before they pay that what we show from it (/trziste) is free on its site
ECB_NOTE = {"hr": "Objave ECB-a koje prikazujemo besplatne su i na ecb.europa.eu.",
            "en": "The ECB announcements we show are also free at ecb.europa.eu."}
LICENCE_CARD = 3   # the "Data licence" / "Licenca podataka" card in T[lang]["b2b"] (a test keeps the position)


def _paket(fn, *args):
    """A helper of ui/paketstr (the graduation data set); None when it has nothing to add or cannot be read, so the
    prices page never depends on it."""
    try:
        from ui import paketstr
        return getattr(paketstr, fn)(*args)
    except Exception as e:  # noqa: BLE001 - one block never costs the page
        print(f"cijene: skup podataka: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def page(lang, qs=None, form=None, err="", which=None, data=None):
    """(html) of the prices page. which: 'cekanje' or 'b2b' (the form an error belongs to); data: naslovnica.proof()
    numbers (default: the ones counted in the background)."""
    from ui import naslovnica as N
    from ui import public as P
    qs = qs or {}
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    form = form or {}
    want = form.get("plan") or qs.get("plan") or "pro"
    want = want if want in WAITLIST_PLANS else "pro"
    cards = []
    for key, name, price, per, feats, btn in t["plans"]:
        go = t["free_href"] if key == "free" else f"?plan={key}#cekanje"
        fp = X[lang]["found_p"].get(key)
        fa = (f" data-f=\"{esc(fp[0])}\"", f" data-f=\"{esc(fp[1])}\"") if fp else ("", "")
        cards.append(f"<div class='cj-plan{' hi' if key == 'pro' else ''}'><h2>{esc(name)}</h2><div class=pr{fa[0]}>{esc(price)}</div>"
                     f"<div class=per{fa[1]}>{esc(per)}</div><ul>{''.join(f'<li>{esc(x)}</li>' for x in feats)}</ul>"
                     f"<a class='btn {'g' if key == 'free' else 'p'}' href=\"{go}\">{esc(btn)}</a></div>")
    opts = "".join(f"<option value={p}{' selected' if p == want else ''}>{esc(PLANS[p][lang == 'en'])}"
                   f"{'' if p != 'pro_god' else (' (290 €)' if lang == 'hr' else ' (€290)')}</option>"
                   for p in WAITLIST_PLANS)
    wl_ok = qs.get("prijava") == "ok" and not err
    wl_err = err if which == "cekanje" else ""
    plan_field = (f"<label>{t['f_name']}<input name=name maxlength=60 autocomplete=name value=\"{esc(form.get('name', ''))}\">"
                  f"</label><label>{t['f_plan']}<select name=plan>{opts}"
                  "</select></label>")
    wl_form = N.signup_form(lang, wl_ok, wl_err, form if which == "cekanje" else None, plan=None, fid="cekanje-forma",
                            extra=plan_field, button=t["f_btn"], src=qs.get("src", ""))
    wl_form = wl_form.replace(N.T[lang]["f_consent"], t["f_consent"]).replace(N.T[lang]["f_ok"], t["f_ok"])
    b_ok = qs.get("upit") == "ok" and not err
    b_err = err if which == "b2b" else ""
    bf = form if which == "b2b" else {}
    b_msg = f"<div class=ok role=status>{t['b_ok']}</div>" if b_ok else (f"<div class=err role=alert>{esc(b_err)}</div>" if b_err else "")
    # 21.12. (paket): the data set's description links here with ?interest=licenca; honoured only while that
    # description is on and built (ui/paketstr), so with its switch off the page is byte for byte as before
    interest = bf.get("interest") or _paket("pricing_interest", qs, NEEDS) or "api_starter"
    iopts = "".join(f"<option value={k}{' selected' if k == interest else ''}>{esc(v[lang == 'en'])}</option>"
                    for k, v in NEEDS.items())
    b2b_form = (f"<form class=rq method=post action=/b2b-upit id=b2b-forma>{b_msg}<input type=hidden name=lang value={lang}>"
                f"<label>{t['b_company']}<input name=company required maxlength=80 autocomplete=organization "
                f"value=\"{esc(bf.get('company', ''))}\"></label>"
                f"<label>{t['b_email']}<input name=email type=email required maxlength=120 autocomplete=email "
                f"value=\"{esc(bf.get('email', ''))}\"></label>"
                f"<label>{t['b_interest']}<select name=interest>{iopts}</select></label>"
                f"<label>{t['b_need']}<textarea name=need required maxlength=1500 placeholder=\"{esc(t['b_ph'])}\">"
                f"{esc(bf.get('need', ''))}</textarea></label>"
                f"<label class=ck><input type=checkbox name=consent value=1 required><span>{t['b_consent']}</span></label>"
                "<div class=hp aria-hidden=true><label>Web<input name=web tabindex=-1 autocomplete=off></label></div>"
                f"<button class='btn p' type=submit>{t['b_btn']}</button></form>")
    more = _paket("pricing_line", lang) or ""   # 21.12. (paket): one link line in the "Data licence" card, '' when off
    b2b = "".join(f"<div><b>{esc(n)}</b><em>{esc(p)}</em><span>{esc(d)}</span>{more if i == LICENCE_CARD else ''}</div>"
                  for i, (n, p, d) in enumerate(t["b2b"]))
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in t["faq"])
    x = X[lang]
    seg = (f"<div class=cj-seg role=radiogroup aria-label=\"{esc(x['bill_l'])}\">"
           f"<label><input type=radio name=cjbill value=s checked><span>{esc(x['bill'][0])}</span></label>"
           f"<label><input type=radio name=cjbill value=f><span>{esc(x['bill'][1])}</span></label></div>")
    data = proof_data() if data is None else data
    try:
        saves = dist_block(lang, data.get("dist"))
    except Exception as e:  # noqa: BLE001 - one block never costs the page
        print(f"cijene: graf ishoda: {type(e).__name__}: {e}"[:200], flush=True)
        saves = ""
    en, hr = N.PATHS["pricing"]
    body = (f"{CSS}<style>{N.CSS}{VIZ_CSS}</style><section class=ph1><h1>{t['h1']}</h1><p class=lead>{t['lead']}</p></section>"
            f"{updated_line(lang)}<p class=cj-found>{t['founding']}</p>{seg}<div class=cj-plans>{''.join(cards)}</div>"
            f"<p class=cj-soon>{t['soon']}</p>{compare_table(lang)}{saves}"
            f"<h2 id=cekanje style='margin-top:56px'>{t['wl_h']}</h2><p class=lead>{t['wl_p']}</p><div class=cj-wrap>{wl_form}</div>"
            f"<h2 id=b2b style='margin-top:56px'>{t['b2b_h']}</h2><p class=lead>{t['b2b_p']}</p><div class=cj-b2b>{b2b}</div>"
            f"<div class=cj-wrap>{b2b_form}</div>"
            f"<h2 style='margin-top:56px'>{t['faq_h']}</h2><div class=faq style='margin:0'>{faq}</div>"
            f"<p class=cj-soon style='margin:14px 0 0'>{ECB_NOTE[lang]}</p>"
            f"{links_block(lang)}<script>{PAGE_JS}</script>")
    return P._shell(lang, t["title"], t["desc"], en, hr, body,
                    jsonld=jsonld(lang, en if lang == "en" else hr, t["title"], t["desc"], t["faq"]))
