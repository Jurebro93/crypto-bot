"""Does an access request look like a bot filled the form (22.12.)? A hint for /zahtjevi and for the owner's notice,
computed from the stored fields only; it decides nothing and nothing is refused or deleted because of it.

procijeni(rows) -> {id: [reasons]}; an empty list = "izgleda stvarno". A row needs id, ts, name, contact; interest and
ip (or ip_hash) are used when they are there."""
import re
from bisect import bisect_left, bisect_right

MINUTE_MANY = 4     # this many requests inside one minute around the row
IP_MANY = 3         # this many from one address in a day (the form itself allows 5 an hour)
DISPOSABLE = {
    "mailinator.com", "guerrillamail.com", "sharklasers.com", "10minutemail.com", "tempmail.com", "temp-mail.org",
    "yopmail.com", "trashmail.com", "getnada.com", "dispostable.com", "maildrop.cc", "throwawaymail.com",
    "fakeinbox.com", "mintemail.com", "mohmal.com", "emailondeck.com", "tempmailo.com", "moakt.com", "mailnesia.com",
    "spamgourmet.com", "discard.email", "tempr.email", "burnermail.io", "grr.la", "1secmail.com", "inboxkitten.com",
}
# anything a mail program would turn into a link (ui/obavijesti takes it out of a stranger's text)
LINK = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[a-z0-9-]+\.(?:com|net|org|ru|xyz|top|info|io|co|biz|site|online|shop|click|link)\b(?:/\S*)?")
URL = re.compile(r"(?i)https?://|\bwww\.")   # a real link; a coin site named in passing is not a sign of a bot
VOWELS = set("aeiouyAEIOUY")


def slucajno(text):
    """True for a word that looks typed by a machine ("qXzRtPlmWv"): letter case jumping all the time, or a long word
    almost without vowels. Croatian names keep r as a vowel (Hrvoje, Krstinić, Smrkinić pass)."""
    for w in re.split(r"[\s\-_.@,']+", text or ""):
        letters = [c for c in w if c.isalpha()]
        if len(letters) < 8 or len(letters) < 0.6 * len(w):
            continue
        jumps = sum(a.isupper() != b.isupper() for a, b in zip(letters[1:], letters[2:]))
        if jumps >= 5 and jumps / len(letters) >= 0.35:
            return True
        if all(c.isascii() for c in letters):
            soft = sum(c in VOWELS or c in "rR" for c in letters)
            if soft / len(letters) < 0.15 or re.search(r"[bcdfghjklmnpqstvwxzBCDFGHJKLMNPQSTVWXZ]{8,}", w):
                return True
    return False


def razlozi(row, u_minuti=1, s_adrese=1):
    """The reasons (plain Croatian) why one row looks like a bot; [] = it looks real."""
    out = []
    if slucajno(row.get("name")):
        out.append("ime je nasumičan niz slova")
    dom = (row.get("contact") or "").rsplit("@", 1)[-1].strip().lower()
    if dom in DISPOSABLE:
        out.append("e-mail je s adrese za jednokratnu upotrebu")
    tekst = row.get("interest") or ""
    if URL.search(tekst) or URL.search(row.get("name") or ""):
        out.append("u tekstu je poveznica")
    elif slucajno(tekst):
        out.append("tekst je nasumičan niz slova")
    if u_minuti >= MINUTE_MANY:
        out.append(f"{u_minuti} zahtjeva u istoj minuti")
    if s_adrese >= IP_MANY:
        out.append(f"{s_adrese} zahtjeva s iste adrese u jednom danu")
    return out


def procijeni(rows):
    """{id: [reasons]} for all rows together (how many came in the same minute and from the same address)."""
    rows = [dict(r) for r in rows]
    times = sorted(r.get("ts") or 0 for r in rows)
    po_ip = {}
    for r in rows:
        ip = r.get("ip") or r.get("ip_hash")
        if ip:
            po_ip.setdefault(ip, []).append(r.get("ts") or 0)
    for v in po_ip.values():
        v.sort()
    out = {}
    for r in rows:
        t = r.get("ts") or 0
        same = po_ip.get(r.get("ip") or r.get("ip_hash"), [])
        out[r["id"]] = razlozi(r, bisect_right(times, t + 30) - bisect_left(times, t - 30),
                               bisect_right(same, t + 43200) - bisect_left(same, t - 43200))
    return out


def recenica(reasons):
    return "izgleda kao robot: " + ", ".join(reasons) if reasons else "izgleda stvarno"
