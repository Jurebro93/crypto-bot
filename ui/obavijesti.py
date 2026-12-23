"""Notices for the owner (22.12., owner: "Da svaki put kad se neko prijavi dobijem obavijest"): a new access request
(ui/landing.submit), a waiting-list entry (ui/cijene.submit), a finished registration (ui/register.post).

Never sent in the visitor's request: the form stores its row and a line in the queue (league.db `obavijesti`, in the
same transaction), a thread of the dashboard process (league.db's single writer) sends it. So a restart or a missing
mail setup loses nothing: what waited goes out as ONE summary once a channel is configured.

  channels    e-mail through report/mail (SMTP or Resend) to the FIRST address of REPORT_EMAIL_TO, never to the players
              who subscribed to the morning report; Telegram with TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
  flood       up to GROUP_FROM - 1 waiting lines go one by one, more go as one grouped message; at most CAP_HOUR
              messages an hour on each channel, whatever a bot does to the form
  failure     back-off per channel (1 min, doubled up to 6 h); a sent line whose mark could not be saved is remembered in
              this process and never sent again by it (a kill exactly between the two repeats it once)
  full disk   the form is worth more than the notice: spremi() keeps the form also when only the notice does not fit
The queue holds only what kind and which row: the name and contact are read from their own table when sending. Log lines
carry counts and error types only."""
import html as _html
import json
import os
import re
import sqlite3
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

from ui import robot

EVERY_S = 60
CAP_HOUR = 6
GROUP_FROM = 3
SHOW_MAX = 30
BACKOFF_MAX = 6 * 3600
PAUZA_S = 300
KEEP_S = 90 * 86400
VRSTE = {"zahtjev": "zahtjev za pristup", "cekanje": "prijava na listu čekanja", "registracija": "nova registracija"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS obavijesti (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, kind TEXT, ref TEXT,
    mail_ts INTEGER, tg_ts INTEGER, done_ts INTEGER);
CREATE INDEX IF NOT EXISTS obavijesti_ceka ON obavijesti (done_ts, id);
CREATE TABLE IF NOT EXISTS obavijesti_stanje (kanal TEXT PRIMARY KEY, v TEXT);
"""
_WAKE = threading.Event()
_LOCK = threading.Lock()
_started = [False]
_POSLANO = set()   # (database, channel, line) sent, but the mark is not saved yet
_PAUZA = {}        # (database, channel) -> no new try before this time; for when the database itself cannot keep it


def connect():
    from league import store
    con = store.connect()
    con.executescript(SCHEMA)
    return con


# ---------- the queue --------------------------------------------------------------------------------------------------

def spremi(con, sql, args, kind, now=None):
    """The visitor's own INSERT and its line in the queue, in one transaction (the caller commits). -> cursor. On a full
    disk SQLite rolls the WHOLE transaction back when the queue's row does not fit, the visitor's row with it: that one is
    then written again without a notice, and if even that fails the caller gets the sqlite3 error."""
    cur = con.execute(sql, args)
    if cur.rowcount and not dodaj(con, kind, cur.lastrowid, now) and not con.in_transaction:
        cur = con.execute(sql, args)
    return cur


def dodaj(con, kind, ref, now=None):
    """One line in the queue inside the caller's transaction (the caller commits). Never raises; False = no line, and the
    transaction may be gone with everything in it (spremi). The tables must exist (pripremi) before."""
    try:
        con.execute("INSERT INTO obavijesti (ts, kind, ref) VALUES (?,?,?)", (int(now or time.time()), kind, str(ref)))
        _WAKE.set()
        return True
    except sqlite3.Error as e:
        print(f"obavijesti: red nije zapisan ({type(e).__name__})", flush=True)
        return False


def pripremi(con):
    """The queue's tables; executescript commits, so it is called before the caller's INSERT."""
    try:
        con.executescript(SCHEMA)
    except sqlite3.Error as e:
        print(f"obavijesti: tablica nije spremna ({type(e).__name__})", flush=True)


# ---------- channels ----------------------------------------------------------------------------------------------------

def vlasnik():
    """The owner's address: the first one of REPORT_EMAIL_TO; None = no address."""
    for x in (os.environ.get("REPORT_EMAIL_TO") or "").split(","):
        if x.strip():
            return x.strip()
    return None


def kanali():
    from report import mail
    out = []
    if vlasnik() and mail.method():
        out.append("mail")
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        out.append("tg")
    return out


def _posalji_mail(subject, body_html, _text):
    from report import mail
    to = vlasnik()
    if not to:   # mail.send would fall back to every subscriber of the report
        raise RuntimeError("nema adrese vlasnika")
    mail.send(subject, body_html, to=[to])


def _posalji_tg(_subject, _html_, text):
    tok, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data, timeout=15).read()


SEND = {"mail": _posalji_mail, "tg": _posalji_tg}   # tests replace these


# ---------- text ----------------------------------------------------------------------------------------------------------

def red(s, n=200):
    """One line without control characters or line breaks (a mail subject takes it as it is)."""
    s = unicodedata.normalize("NFKC", str(s or "")[:4000])   # look-alike dots become plain ones
    s = "".join(c for c in s if unicodedata.category(c) != "Cf" and not "\ufe00" <= c <= "\ufe0f")   # invisible signs
    return re.sub(r"[\s\x00-\x1f\x7f-\x9f]+", " ", s).strip()[:n]


_LINK = re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://\S*|\bwww\.\S+")
_TOCKA = re.compile(r"(?<=[^\W_])[.\u3002\uff0e\uff61](?=[^\W\d_])")   # word.word; not 1.5 SOL, not "J. Novak"
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_EMAIL = re.compile(r"[\w.+%\-]{1,64}@[\w.\-]{1,190}\.[A-Za-z]{2,24}")


def _bez_linkova(s, n):
    """Text a stranger typed, with nothing a mail program or Telegram makes clickable: a full address is taken out, the
    dot of any word.word (t.me/x, evil.app, whatever the ending) and of an IP is written [.], @name becomes @ name."""
    s = _TOCKA.sub("[.]", _LINK.sub("[poveznica]", red(s, 1000)))
    s = _IP.sub(lambda m: m[0].replace(".", "[.]"), s)
    return re.sub(r"@(?=\w)", "@ ", s)[:n]


def _kontakt(s):
    """The address the owner answers to, as it is; anything that is more than a plain e-mail (the form lets
    https://x.app/a@b.hr through) as every other text of a stranger."""
    s = red(s, 120)
    return s if _EMAIL.fullmatch(s) else _bez_linkova(s, 120)


def _stavka(con, row, bot):
    """{kind, ime, kontakt, zanima, ts, razlozi} of one queued line, None when its row is gone or the owner has already
    answered that request (waiting-list rows have no such answer)."""
    try:
        if row["kind"] == "zahtjev":
            r = con.execute("SELECT * FROM access_requests WHERE id=?", (row["ref"],)).fetchone()
            if not r or r["status"] != "novi":
                return None
            from ui.landing import EXP
            z = " · ".join(x for x in (EXP.get(r["experience"], ""), r["interest"]) if x)
            return {"kind": "zahtjev", "ime": r["name"], "kontakt": r["contact"], "zanima": z, "ts": r["ts"],
                    "razlozi": bot("access_requests").get(r["id"], [])}
        if row["kind"] == "cekanje":
            r = con.execute("SELECT * FROM rani_pristup WHERE id=?", (row["ref"],)).fetchone()
            if not r:
                return None
            from ui.cijene import PLANS
            return {"kind": "cekanje", "ime": r["name"] or "bez imena", "kontakt": r["email"],
                    "zanima": PLANS.get(r["plan"], (r["plan"],))[0], "ts": r["ts"],
                    "razlozi": bot("rani_pristup").get(r["id"], [])}
        if row["kind"] == "registracija":
            r = con.execute("SELECT name, created FROM members WHERE name=?", (row["ref"],)).fetchone()
            if not r:
                return None
            from league import profiles
            email = (profiles.get(r["name"]).get("email") or "")
            return {"kind": "registracija", "ime": r["name"], "kontakt": email, "zanima": "ušao preko tvoje pozivnice",
                    "ts": r["created"], "razlozi": robot.razlozi({"name": r["name"], "contact": email})}
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e):   # locked or a full disk: the pass fails and the line keeps waiting
            raise
    return None


def _ocjene(con):
    """bot(table) -> ui/robot's reasons of every row of that table, read once per pass."""
    kept = {}

    def bot(table):
        if table not in kept:
            mail_col = "contact" if table == "access_requests" else "email AS contact"
            rest = "interest, ip" if table == "access_requests" else "ip_hash"
            src = " WHERE source IS NOT 'ručno'" if table == "access_requests" else ""
            kept[table] = robot.procijeni(con.execute(f"SELECT id, ts, name, {mail_col}, {rest} FROM {table}{src}"))
        return kept[table]
    return bot


def _kada(ts):
    from ui import redak
    return time.strftime("%d.%m.%Y. %H:%M", redak.zg(ts)) if ts else "–"


def adresa():
    from ui import urls
    return f"{urls.app() or urls.site()}/zahtjevi"


def _opis(x):
    return [("Ime", _bez_linkova(x["ime"], 60)), ("Kontakt", _kontakt(x["kontakt"])),
            ("Zanima ga", _bez_linkova(x["zanima"], 300) or "nije napisao"), ("Kada", _kada(x["ts"])),
            ("Procjena", robot.recenica(x["razlozi"]))]


def _kraj():
    """The waiting count under every message, in the same words as on /zahtjevi."""
    from ui import landing
    return landing.cekanje_recenica()


def sastavi(items):
    """(subject, html, text) of one message: one item in full, or a grouped summary."""
    e = _html.escape
    link = adresa()
    if len(items) == 1:
        x = items[0]
        subject = red(f"MemeSonar: {VRSTE[x['kind']]}: {_bez_linkova(x['ime'], 40)}", 120)
        head = f"Novo: {VRSTE[x['kind']]}"
        body = "".join(f"<p><b>{e(k)}:</b> {e(v)}</p>" for k, v in _opis(x))
        text = "\n".join(f"{k}: {v}" for k, v in _opis(x))
    else:
        items = sorted(items, key=lambda x: (robot.ocjena(x["razlozi"]), -(x["ts"] or 0)))   # the real-looking ones first
        real = sum(not x["razlozi"] for x in items)
        n = {k: sum(x["kind"] == k for x in items) for k in VRSTE}
        subject = f"MemeSonar: novih prijava: {len(items)}, stvarnih po izgledu: {real}"
        head = f"Novih prijava: {len(items)}"
        parts = ", ".join(f"{name}: {n[k]}" for k, name in VRSTE.items() if n[k])
        intro = f"{parts}. {robot.zbroj(robot.ocjena(x['razlozi']) for x in items)}."
        rows = [f"{_bez_linkova(x['ime'], 60)}, {_kontakt(x['kontakt'])}, {VRSTE[x['kind']]}, {_kada(x['ts'])}, "
                + (f"zanima ga: {_bez_linkova(x['zanima'], 120)}, " if x["zanima"] else "")
                + robot.recenica(x["razlozi"]) for x in items[:SHOW_MAX]]
        more = f"i još {len(items) - SHOW_MAX}" if len(items) > SHOW_MAX else ""
        body = (f"<p>{e(intro)}</p><ul>" + "".join(f"<li>{e(r)}</li>" for r in rows) + "</ul>"
                + (f"<p>{e(more)}</p>" if more else ""))
        lines = ["- " + r for r in rows]
        while len("\n".join(lines)) > 3000:   # Telegram takes 4096 characters; the link below must stay
            lines.pop()
        left = len(items) - len(lines)
        text = "\n".join([intro, *lines, *([f"i još {left}"] if left else [])])
    tail = _kraj()
    html = (f"<html><body><h2>{e(head)}</h2>{body}<p>{e(tail)}</p>"
            f'<p><a href="{e(link)}">Otvori zahtjeve</a></p></body></html>')
    return subject, html, f"MemeSonar · {head}\n{text}\n{tail}\n{link}"


# ---------- sending --------------------------------------------------------------------------------------------------------

def _stanje(con, k):
    r = con.execute("SELECT v FROM obavijesti_stanje WHERE kanal=?", (k,)).fetchone()
    try:
        return json.loads(r[0]) if r else {}
    except ValueError:
        return {}


def _zapisi(con, k, st):
    con.execute("INSERT OR REPLACE INTO obavijesti_stanje VALUES (?,?)", (k, json.dumps(st)))
    con.commit()


def _kanal(con, k, now, log):
    """Send what waits on one channel. -> messages sent."""
    col = {"mail": "mail_ts", "tg": "tg_ts"}[k]
    db = con.execute("PRAGMA database_list").fetchone()[2]
    st = _stanje(con, k)
    if now < max(st.get("cekaj", 0), _PAUZA.get((db, k), 0)):
        return 0
    rows = con.execute(f"SELECT * FROM obavijesti WHERE done_ts IS NULL AND {col} IS NULL ORDER BY id").fetchall()
    vec = [r["id"] for r in rows if (db, k, r["id"]) in _POSLANO]
    if vec:   # sent before, only the mark was not saved: saved now or this pass ends here, never sent again
        con.executemany(f"UPDATE obavijesti SET {col}=? WHERE id=?", [(int(now), i) for i in vec])
        con.commit()
        _POSLANO.difference_update((db, k, i) for i in vec)
        rows = [r for r in rows if r["id"] not in vec]
    if not rows:
        return 0
    bot = _ocjene(con)
    have, gone = [], []
    for r in rows:
        x = _stavka(con, r, bot)
        have.append((r["id"], x)) if x else gone.append(r["id"])
    groups = [[p] for p in have] if len(have) < GROUP_FROM else [have]
    con.executemany(f"UPDATE obavijesti SET {col}=? WHERE id=?", [(int(now), i) for i in gone])
    con.commit()
    sent = 0
    for g in groups:
        hour = [t for t in st.get("poslano", []) if now - t < 3600]
        if len(hour) >= CAP_HOUR:
            break
        # the message is counted BEFORE it goes out: with a full disk this raises and nothing is sent, instead of the
        # same message every minute because the "sent" mark could not be saved
        st["poslano"] = hour + [int(now)]
        _zapisi(con, k, st)
        try:
            SEND[k](*sastavi([x for _i, x in g]))
        except Exception as e:  # noqa: BLE001 - the address may be in the message of the error: only its type is logged
            fails = st.get("neuspjeh", 0) + 1
            st.update(neuspjeh=fails, cekaj=int(now + min(BACKOFF_MAX, 60 * 2 ** min(fails - 1, 12))), greska=type(e).__name__)
            _zapisi(con, k, st)
            log(f"obavijesti: {k} nije poslano ({type(e).__name__}), pokušaj {fails}, čeka {len(have)}")
            return sent
        st = {"poslano": st["poslano"], "neuspjeh": 0, "cekaj": 0}
        sent += 1
        log(f"obavijesti: {k} poslano, prijava u poruci: {len(g)}")
        ids = {(db, k, i) for i, _x in g}
        _POSLANO.update(ids)
        try:
            con.executemany(f"UPDATE obavijesti SET {col}=? WHERE id=?", [(int(now), i) for i, _x in g])
            _zapisi(con, k, st)
        except sqlite3.Error as e:
            con.rollback()
            _PAUZA[(db, k)] = now + PAUZA_S
            log(f"obavijesti: {k} je poslan, ali oznaka nije spremljena ({type(e).__name__}); ne šalje se ponovno")
            return sent
        _POSLANO.difference_update(ids)
    return sent


def prolaz(now=None, log=None):
    """One pass over the queue. -> messages sent. Without a channel nothing is touched: everything keeps waiting."""
    now = now or time.time()
    log = log or (lambda s: print(s, flush=True))
    ks = kanali()
    if not ks:
        return 0
    with _LOCK:
        con = connect()
        try:
            n = sum(_kanal(con, k, now, log) for k in ks)
            cols = " AND ".join({"mail": "mail_ts IS NOT NULL", "tg": "tg_ts IS NOT NULL"}[k] for k in ks)
            con.execute(f"UPDATE obavijesti SET done_ts=? WHERE done_ts IS NULL AND {cols}", (int(now),))
            con.execute("DELETE FROM obavijesti WHERE done_ts < ?", (int(now - KEEP_S),))
            con.commit()
            return n
        finally:
            con.close()


def petlja():
    while True:
        _WAKE.wait(EVERY_S)
        _WAKE.clear()
        try:
            prolaz()
        except Exception as e:  # noqa: BLE001 - the thread must live on; the queue keeps everything
            print(f"obavijesti: prolaz nije uspio ({type(e).__name__})", flush=True)
        time.sleep(5)   # a burst of forms never turns into a pass per form


def start():
    if not _started[0]:
        _started[0] = True
        threading.Thread(target=petlja, daemon=True, name="obavijesti").start()


def stanje_html():
    """One line for the admin on /zahtjevi: where the notices go, or plainly that they are not sent."""
    ks = kanali()
    try:
        con = connect()
        try:
            wait = con.execute("SELECT COUNT(*) FROM obavijesti WHERE done_ts IS NULL").fetchone()[0]
            bad = [k for k in ks if _stanje(con, k).get("neuspjeh")]
        finally:
            con.close()
    except sqlite3.Error:
        wait, bad = 0, []
    if not ks:
        return ("<div class=card style='border-color:var(--warn)'><b>Obavijesti se ne šalju.</b> Kad se netko prijavi, "
                "ne dobivaš ni e-mail ni Telegram poruku, jer slanje nije podešeno na serveru (Render). Za e-mail treba "
                "tvoja adresa i lozinka za slanje, za Telegram bot i broj razgovora. "
                f"Dotad sve čeka ovdje (u redu: {wait}) i stiže u jednoj poruci kad se slanje podesi.</div>")
    names = " i ".join({"mail": "e-mail", "tg": "Telegram"}[k] for k in ks)
    if bad:
        return ("<div class=card style='border-color:var(--warn)'><b>Zadnja obavijest nije poslana</b> ("
                + ", ".join({"mail": "e-mail", "tg": "Telegram"}[k] for k in bad)
                + f"). Alat pokušava ponovno, čeka: {wait}.</div>")
    return f"<p class=mut>Za svaku novu prijavu dobivaš obavijest ({names}).</p>"
