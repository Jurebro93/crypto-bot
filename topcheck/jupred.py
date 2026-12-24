"""One queue for the free Jupiter quotes, and the round trip a visitor asks for (22.12.2026, F2).

run_top.py asks Jupiter for its safety test (is the token sellable) every few minutes; the token page asks after it
has opened (the line "Kupnja pa prodaja košta oko ..."). The free limit is per IP, so both take their turn from one file under the HTTP
gate folder (event_calendar/http.GATE_DIR), whichever process they run in:
  * every quote moves the next free moment by GAP_S;
  * run_top always waits for its turn and gets it; a visitor who would wait over CEKAJ_S gets "busy" and takes no place;
  * a 429, whoever drew it, stops only the visitors: 1 min, then 2, 4 ... up to 15 min while the refusals go on (an
    answer to either side, or a quiet quarter of an hour after the pause, ends the row). So after a refusal the limit
    that is left belongs to the safety test.

natrag() only asks for prices. Nothing here can build, sign or send a transaction, and it never touches trade/.

What the number means (measured on 8 tokens, 22.12.): both quotes are taken against the market as it is now, so the sale
does not see the price the purchase itself pushed up. It is the answer to "I buy, the price goes back to where it is,
I sell". Dollars are USDC in and out; the same round trip through SOL gave the same number within 0.3 %, so no SOL price
is involved.
"""
import os
import re
import threading
import time
import urllib.parse
from collections import deque

GAP_S = 3.0               # seconds between two quotes, all processes together
CEKAJ_S = 6.0             # a visitor waits at most this long for a turn
ROK_S = 5.0               # one network read of a visitor's quote
UKUPNO_S = 12.0           # both quotes together: an answer that trickles in is given up
VISI_N = 2                # given-up calls that may still hang; at that many no new one starts
VISAK = 1.005             # a hair more back than paid is two pools a moment apart; more is a dead price
PAUZA_S, PAUZA_MAX_S = 60, 900
NIZ_S = 900               # this long after a pause ended, the next refusal is a first one again
IZNOSI = (100, 500, 1000)
TTL_S = 600               # the cost of a way in and out changes slowly (24.12.: every opened token page asks)
KORISNIK_H, UKUPNO_H = 20, 60          # round trips an hour: one user, all users
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WSOL = "So11111111111111111111111111111111111111112"
URL = "https://lite-api.jup.ag/swap/v1/quote?"
MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


class Zauzeto(Exception):
    """Jupiter refused (429)."""


# ---------- the shared queue ----------------------------------------------------------------------------------------

def _stanje(fn):
    """Read-modify-write [next free moment, visitors paused until, refusals in a row] under a lock; fn(state) ->
    (new state, result)."""
    import fcntl
    from event_calendar import http
    os.makedirs(http.GATE_DIR, exist_ok=True)
    with open(os.path.join(http.GATE_DIR, "jupiter-ponude"), "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        try:
            st = [float(x) for x in f.read().split()[:3]]
        except ValueError:
            st = []
        novo, res = fn((st + [0.0, 0.0, 0.0])[:3])
        f.seek(0)
        f.truncate()
        f.write(" ".join(str(x) for x in novo))
        return res


def mjesto(n=1, najvise=None, now=None):
    """Take a turn for n quotes in a row: seconds to wait before them. With najvise (a visitor): None, and no turn is
    taken, while visitors are paused or when the wait would be longer."""
    now = time.time() if now is None else now

    def uzmi(st):
        slobodno, pauza, niz = st
        if slobodno > now + 600:          # a clock that jumped back must not stop the safety test
            slobodno = now
        cekaj = max(0.0, slobodno - now)
        if najvise is not None and (pauza > now or cekaj > najvise):
            return st, None
        return [now + cekaj + n * GAP_S, pauza, niz], cekaj
    return _stanje(uzmi)


def odbijen(now=None):
    """Somebody drew a 429: visitors pause, longer each time in a row."""
    now = time.time() if now is None else now

    def f(st):
        niz = min(st[2] + 1, 10) if now - st[1] < NIZ_S else 1
        return [st[0], max(st[1], now + min(PAUZA_MAX_S, PAUZA_S * 2 ** (niz - 1))), niz], None
    return _stanje(f)


def proslo():
    """A quote was answered: the refusals in a row are over (a running pause still runs out by itself)."""
    return _stanje(lambda st: ([st[0], st[1], 0.0], None))


# ---------- the round trip ------------------------------------------------------------------------------------------

def _ponuda(ulaz, izlaz, iznos):
    """One quote: the raw amount out (0 = Jupiter has no route), None when it did not answer; Zauzeto on 429."""
    from event_calendar import http
    url = URL + urllib.parse.urlencode({"inputMint": ulaz, "outputMint": izlaz, "amount": int(iznos),
                                        "slippageBps": 2000})
    try:
        d = http.get_json(url, ttl=0, timeout=ROK_S, retries=0)
    except Exception as e:  # noqa: BLE001
        kod = getattr(e, "code", None)
        if kod == 429:
            raise Zauzeto() from e
        if kod == 400:
            return 0
        print(f"jupiter ponuda: {type(e).__name__}: {e}"[:200], flush=True)
        return None
    try:
        return int(d["outAmount"])
    except (KeyError, TypeError, ValueError):
        return 0 if isinstance(d, dict) and (d.get("error") or d.get("errorCode")) else None


_JEDAN = threading.Lock()        # one round trip at a time in this process
_VISI = []                       # threads of given-up round trips (touched only under _JEDAN)
_BRAVA = threading.Lock()
_MEM = {}                        # (mint, dollars) -> answer
_PO = {}                         # user -> deque of the moments of his round trips; None = everybody's


def _smije(user, now):
    """Is there room in this hour for the user and for all. Takes the room when there is."""
    with _BRAVA:
        for k in [k for k, q in _PO.items() if not q or q[-1] < now - 3600]:
            del _PO[k]
        redovi = [(_PO.setdefault(("k", user), deque()), KORISNIK_H), (_PO.setdefault("svi", deque()), UKUPNO_H)]
        for q, _ in redovi:
            while q and q[0] < now - 3600:
                q.popleft()
        if any(len(q) >= n for q, n in redovi):
            return False
        for q, _ in redovi:
            q.append(now)
        return True


def _vrati(user):
    """No call was made: the place in the hour goes back."""
    with _BRAVA:
        for k in (("k", user), "svi"):
            if _PO.get(k):
                _PO[k].pop()


def _krug(mint, iznos, r, kraj):
    """The two quotes, written into r. kraj set: nobody waits any more, so no second call and nothing is remembered."""
    try:
        kup = _ponuda(USDC, mint, iznos * 10 ** 6)
        if kup is None or kraj.is_set():
            return
        if kup <= 0:
            stanje = {"stanje": "nema_kupnje"}
        else:
            pro = _ponuda(mint, USDC, kup)
            if pro is None or kraj.is_set():
                return
            x = pro / 1e6
            if x > iznos * VISAK:          # one of the two pools quotes a dead price
                return
            # never told as more than was paid: it would read like a sure profit
            stanje = {"stanje": "ok", "natrag": min(x, float(iznos))} if pro > 0 else {"stanje": "nema_prodaje"}
        proslo()
        r.update(stanje)
    except Zauzeto:
        r["stanje"] = "zauzet"
        try:
            odbijen()
        except OSError:
            pass
    except Exception as e:  # noqa: BLE001 - r stays "greska"
        print(f"jupiter krug: {type(e).__name__}: {e}"[:200], flush=True)


def natrag(mint, iznos, user=None, now=None):
    """{"stanje", "iznos", "natrag", "ts"} of buying the token for `iznos` dollars and selling it. stanje: "ok";
    "nema_kupnje" / "nema_prodaje" (no route); "zauzet" (Jupiter refused or hangs, or the queue is long); "ceka" (another round
    trip is being read); "previse" (the hour's share is used); "greska" (no answer, or an answer that cannot be
    true); "neispravno" (not a Solana token address or not one of IZNOSI)."""
    now = time.time() if now is None else now
    if not isinstance(mint, str) or not MINT.fullmatch(mint) or mint in (USDC, WSOL) or iznos not in IZNOSI:
        return {"stanje": "neispravno"}
    r = {"stanje": "greska", "iznos": iznos, "ts": now}

    def spremljeno():
        hit = _MEM.get((mint, iznos))
        return hit if hit and 0 <= now - hit["ts"] < TTL_S else None
    if spremljeno():
        return spremljeno()
    if not _JEDAN.acquire(blocking=False):
        return {**r, "stanje": "ceka"}
    try:
        if spremljeno():
            return spremljeno()
        _VISI[:] = [t for t in _VISI if t.is_alive()]
        if len(_VISI) >= VISI_N:
            return {**r, "stanje": "zauzet"}
        if not _smije(user, now):
            return {**r, "stanje": "previse"}
        cekaj = mjesto(2, CEKAJ_S)
        if cekaj is None:
            _vrati(user)
            return {**r, "stanje": "zauzet"}
        if cekaj:
            time.sleep(cekaj)
        odg, kraj = dict(r), threading.Event()
        t = threading.Thread(target=_krug, args=(mint, iznos, odg, kraj), daemon=True)
        t.start()
        t.join(UKUPNO_S)
        if t.is_alive():                   # ROK_S is per read, so a trickling answer has no end of its own
            kraj.set()
            _VISI.append(t)
            print("jupiter krug: odustao, odgovor kasni", flush=True)
            return r
        if odg["stanje"] in ("ok", "nema_kupnje", "nema_prodaje"):
            if len(_MEM) > 500:
                _MEM.clear()
            _MEM[(mint, iznos)] = odg
        return odg
    except OSError as e:                   # the queue file cannot be used: no turn, so no call
        print(f"jupiter red: {type(e).__name__}: {e}"[:200], flush=True)
        return r
    finally:
        _JEDAN.release()
