"""Liquidations from Binance and Bybit futures over their public websockets (5.12.2026., vlasnik: likvidacije s više
burzi, "inspirirano liquidate.fun").

Why a websocket: neither exchange keeps a public REST history of liquidations any more (Binance removed
allForceOrders; Bybit publishes them only on the "allLiquidation" topic). OKX stays on its REST pages (collect.okx_liq).
Hyperliquid has no public liquidation feed at all (only per-user fills): its liquidation risk is shown from the whale
positions instead (makrosit/kitovi.py).

  Binance  wss://fstream.binance.com/ws/!forceOrder@arr   every symbol; Binance sends at most ONE liquidation per
           symbol per second (the largest), so this count is a lower bound (said on the page)
  Bybit    wss://stream.bybit.com/v5/public/linear, topics allLiquidation.<SYMBOL> for BYBIT_SYMBOLS (BTC, ETH, SOL and
           the meme perps); {"op": "ping"} every 20 s as Bybit asks

What is kept: ONLY hourly sums per (UTC hour, exchange, coin): long USD, short USD, count, the largest single one
(table liq_x in makro_sit.db) and the connected seconds per hour and exchange (liq_cov, so the page can say how much
of the day was seen). No single event is stored anywhere. In memory: one small dict per exchange, flushed to the
database every FLUSH_S seconds and emptied; coins outside COIN_MAP are summed as "OTHER", so the dict can never grow
past (coins + 1) x 2 hours.

The client is a minimal RFC 6455 implementation on the standard library (ssl socket, masked client frames,
fragmentation, ping -> pong, close, a cap on the message size), with reconnects on any error after a back-off
(1 s doubling to 5 min, with jitter; reset once a connection lived 2 minutes). An HTTPS_PROXY in the environment is
used with CONNECT (the sandbox; the server connects directly).

    python3 run_makro.py ws          the long-running listener (run_sched.py starts and restarts it; light)

Resources (measured 5.12. in the sandbox against a local echo of the same shapes): about 20 MB resident, well under
1 % of one CPU; the network is a few KB/s. MAKRO_WS=0 turns the job off.
"""
import base64
import hashlib
import json
import os
import random
import socket
import sqlite3
import ssl
import struct
import sys
import threading
import time
import urllib.parse

H = 3600
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MSG = 1 << 20          # a message larger than 1 MB is not a liquidation feed: drop the connection
RECV_TIMEOUT = 30          # no byte for this long: the client pings; no frame at all for 2.5x this: reconnect
FLUSH_S = int(os.environ.get("MAKRO_WS_FLUSH_S", "60"))
BACKOFF = (1.0, 300.0)
STABLE_S = 120             # a connection that lived this long resets the back-off

BINANCE_URL = "wss://fstream.binance.com/ws/!forceOrder@arr"
BYBIT_URL = "wss://stream.bybit.com/v5/public/linear"
BYBIT_SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "WIFUSDT", "1000BONKUSDT", "POPCATUSDT", "FARTCOINUSDT",
                 "1000PEPEUSDT", "PENGUUSDT", "MOODENGUSDT", "TRUMPUSDT", "GOATUSDT", "SPXUSDT", "PNUTUSDT")
# exchange symbol base -> our coin name (as shown on the page); everything else is "OTHER"
COIN_MAP = {"BTC": "BTC", "ETH": "ETH", "SOL": "SOL", "DOGE": "DOGE", "WIF": "WIF", "1000BONK": "BONK", "BONK": "BONK",
            "POPCAT": "POPCAT", "FARTCOIN": "FARTCOIN", "1000PEPE": "PEPE", "PEPE": "PEPE", "PENGU": "PENGU",
            "1000PENGU": "PENGU", "MOODENG": "MOODENG", "TRUMP": "TRUMP", "GOAT": "GOAT", "SPX": "SPX", "PNUT": "PNUT",
            "MELANIA": "MELANIA", "XRP": "XRP", "BNB": "BNB"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS liq_x (hour INTEGER, ex TEXT, coin TEXT, long_usd REAL, short_usd REAL, n INTEGER,
    max_usd REAL, max_side TEXT, PRIMARY KEY (hour, ex, coin));
CREATE TABLE IF NOT EXISTS liq_cov (hour INTEGER, ex TEXT, secs REAL, PRIMARY KEY (hour, ex));
"""


# ---------- RFC 6455 frames ------------------------------------------------------------------------------------------

OP_CONT, OP_TEXT, OP_BIN, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


def encode_frame(payload, opcode=OP_TEXT, mask=True, fin=True, mask_key=None):
    """One frame. A client MUST mask (RFC 6455 5.3); mask_key is for the tests."""
    if isinstance(payload, str):
        payload = payload.encode()
    head = bytes([(0x80 if fin else 0) | opcode])
    n = len(payload)
    mbit = 0x80 if mask else 0
    if n < 126:
        head += bytes([mbit | n])
    elif n < 65536:
        head += bytes([mbit | 126]) + struct.pack("!H", n)
    else:
        head += bytes([mbit | 127]) + struct.pack("!Q", n)
    if not mask:
        return head + payload
    key = mask_key if mask_key is not None else os.urandom(4)
    return head + key + _xor(payload, key)


def _xor(data, key):
    if not data:
        return b""
    k = (key * (len(data) // 4 + 1))[:len(data)]
    return (int.from_bytes(data, "big") ^ int.from_bytes(k, "big")).to_bytes(len(data), "big")


class FrameError(ValueError):
    pass


def decode_frame(buf):
    """(fin, opcode, payload, bytes used) of the first complete frame in buf, or None when buf holds less than one."""
    if len(buf) < 2:
        return None
    b0, b1 = buf[0], buf[1]
    if b0 & 0x70:
        raise FrameError("RSV bitovi bez proširenja")
    fin, op = bool(b0 & 0x80), b0 & 0x0F
    masked, n = bool(b1 & 0x80), b1 & 0x7F
    i = 2
    if n == 126:
        if len(buf) < 4:
            return None
        n = struct.unpack("!H", buf[2:4])[0]
        i = 4
    elif n == 127:
        if len(buf) < 10:
            return None
        n = struct.unpack("!Q", buf[2:10])[0]
        i = 10
    if n > MAX_MSG:
        raise FrameError("okvir prevelik")
    if op >= 0x8 and (n > 125 or not fin):
        raise FrameError("neispravan kontrolni okvir")
    key = b""
    if masked:
        if len(buf) < i + 4:
            return None
        key = bytes(buf[i:i + 4])
        i += 4
    if len(buf) < i + n:
        return None
    payload = bytes(buf[i:i + n])
    if masked:
        payload = _xor(payload, key)
    return fin, op, payload, i + n


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


class WS:
    """A blocking websocket client connection: recv() returns one whole text/binary message (str / bytes); pings are
    answered inside recv(); a close or any protocol error raises ConnectionError."""

    def __init__(self, url, timeout=RECV_TIMEOUT, sock_factory=None):
        self.url = url
        self.timeout = timeout
        self.buf = bytearray()
        self.frag, self.frag_op = [], None
        self.last_rx = time.monotonic()   # any frame (a pong too): the connection is alive
        self.sock = (sock_factory or _open)(url, timeout)
        self._handshake()

    def _handshake(self):
        u = urllib.parse.urlsplit(self.url)
        key = base64.b64encode(os.urandom(16)).decode()
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        req = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: market-data-reader/1.0\r\n\r\n")
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("zatvoreno tijekom rukovanja")
            head += chunk
            if len(head) > 16384:
                raise ConnectionError("predugo zaglavlje")
        head, rest = head.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        if " 101 " not in lines[0] + " ":
            raise ConnectionError(f"rukovanje: {lines[0][:60]}")
        hdr = {ln.split(":", 1)[0].strip().lower(): ln.split(":", 1)[1].strip() for ln in lines[1:] if ":" in ln}
        if hdr.get("sec-websocket-accept") != accept_key(key):
            raise ConnectionError("pogrešan Sec-WebSocket-Accept")
        self.buf += rest

    def send(self, data, opcode=OP_TEXT):
        self.sock.sendall(encode_frame(data, opcode))

    def ping(self, data=b""):
        self.send(data, OP_PING)

    def close(self):
        try:
            self.sock.sendall(encode_frame(struct.pack("!H", 1000), OP_CLOSE))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def _frame(self):
        while True:
            got = decode_frame(self.buf)
            if got:
                del self.buf[:got[3]]
                self.last_rx = time.monotonic()
                return got[:3]
            chunk = self.sock.recv(65536)   # socket.timeout propagates to the caller
            if not chunk:
                raise ConnectionError("veza zatvorena")
            self.buf += chunk
            if len(self.buf) > MAX_MSG + 16:
                raise ConnectionError("međuspremnik prevelik")

    def recv(self):
        while True:
            fin, op, payload = self._frame()
            if op == OP_PING:
                self.send(payload, OP_PONG)
                continue
            if op == OP_PONG:
                continue
            if op == OP_CLOSE:
                self.close()
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else None
                raise ConnectionError(f"poslužitelj zatvorio vezu ({code})")
            if op in (OP_TEXT, OP_BIN):
                if self.frag:
                    raise ConnectionError("novi okvir usred fragmentirane poruke")
                if fin:
                    return payload.decode() if op == OP_TEXT else payload
                self.frag, self.frag_op = [payload], op
                continue
            if op == OP_CONT:
                if not self.frag:
                    raise ConnectionError("nastavak bez početka")
                self.frag.append(payload)
                if sum(len(x) for x in self.frag) > MAX_MSG:
                    raise ConnectionError("poruka prevelika")
                if fin:
                    data, op0 = b"".join(self.frag), self.frag_op
                    self.frag, self.frag_op = [], None
                    return data.decode() if op0 == OP_TEXT else data
                continue
            raise ConnectionError(f"nepoznat opcode {op}")


def _proxy_for(host):
    p = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if not p:
        return None
    no = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    for n in no.split(","):
        n = n.strip().lstrip("*").lstrip(".")
        if n and (host == n or host.endswith("." + n)):
            return None
    u = urllib.parse.urlsplit(p)
    return u.hostname, u.port or 80


def _open(url, timeout):
    u = urllib.parse.urlsplit(url)
    host, port = u.hostname, u.port or (443 if u.scheme == "wss" else 80)
    px = _proxy_for(host)
    if px:
        sock = socket.create_connection(px, timeout=timeout)
        sock.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("proxy zatvorio vezu")
            resp += chunk
        if b" 200" not in resp.split(b"\r\n", 1)[0]:
            raise ConnectionError("proxy odbio CONNECT")
    else:
        sock = socket.create_connection((host, port), timeout=timeout)
    if u.scheme == "wss":
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    sock.settimeout(timeout)
    return sock


# ---------- the two feeds ---------------------------------------------------------------------------------------------

def coin_of(symbol):
    s = (symbol or "").upper()
    for q in ("USDT", "USDC", "USD", "PERP"):
        if s.endswith(q):
            s = s[: -len(q)]
            break
    return COIN_MAP.get(s, "OTHER")


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def parse_binance(msg):
    """[(ts s, coin, side, usd)] of one !forceOrder@arr message. The order side SELL closes a LONG (a long was
    liquidated), BUY closes a short. USD = filled quantity x average price (the order price as a fallback)."""
    d = json.loads(msg) if isinstance(msg, (str, bytes)) else msg
    items = d if isinstance(d, list) else [d]
    out = []
    for x in items:
        if isinstance(x, dict) and "data" in x and isinstance(x["data"], dict):   # the combined-stream wrapper
            x = x["data"]
        o = (x or {}).get("o") if isinstance(x, dict) else None
        if not isinstance(o, dict):
            continue
        q = _f(o.get("z")) or _f(o.get("l")) or _f(o.get("q"))
        p = _f(o.get("ap")) or _f(o.get("p"))
        if not q or not p:
            continue
        side = "long" if str(o.get("S")).upper() == "SELL" else "short"
        out.append((int(_f(o.get("T")) or _f(x.get("E")) or time.time() * 1000) // 1000, coin_of(o.get("s")), side,
                    q * p))
    return out


def parse_bybit(msg):
    """[(ts s, coin, side, usd)] of one allLiquidation message. Bybit: "S" is the POSITION side ("Buy" = a long was
    liquidated, "Sell" = a short), v = size, p = bankruptcy price, T = ms."""
    d = json.loads(msg) if isinstance(msg, (str, bytes)) else msg
    if not isinstance(d, dict) or not str(d.get("topic", "")).startswith("allLiquidation"):
        return []
    data = d.get("data")
    rows = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    out = []
    for e in rows:
        v, p = _f(e.get("v")), _f(e.get("p"))
        if not v or not p:
            continue
        side = "long" if str(e.get("S")).lower() == "buy" else "short"
        out.append((int(_f(e.get("T")) or _f(d.get("ts")) or time.time() * 1000) // 1000, coin_of(e.get("s")), side,
                    v * p))
    return out


def bybit_subscribe(symbols=BYBIT_SYMBOLS, per=10):
    """The subscribe messages (Bybit takes at most 10 args per request)."""
    syms = list(symbols)
    return [json.dumps({"op": "subscribe", "args": [f"allLiquidation.{s}" for s in syms[i:i + per]]})
            for i in range(0, len(syms), per)]


# ---------- hourly sums -------------------------------------------------------------------------------------------------

class HourAgg:
    """{(hour, coin): [long usd, short usd, n, max usd, max side]} of ONE exchange plus connected seconds per hour.
    Thread-safe; take() empties it."""

    def __init__(self, ex):
        self.ex = ex
        self.lock = threading.Lock()
        self.sums = {}
        self.cov = {}

    def add(self, events):
        with self.lock:
            for ts, coin, side, usd in events:
                if usd is None or usd <= 0 or usd > 5e9:   # a broken number is not a liquidation
                    continue
                k = (int(ts) // H * H, coin)
                a = self.sums.get(k)
                if a is None:
                    a = self.sums[k] = [0.0, 0.0, 0, 0.0, None]
                a[0 if side == "long" else 1] += usd
                a[2] += 1
                if usd > a[3]:
                    a[3], a[4] = usd, side

    def connected(self, t0, t1):
        """Seconds [t0, t1) the feed was connected, split per hour."""
        with self.lock:
            t = t0
            while t < t1:
                h = int(t) // H * H
                end = min(t1, h + H)
                self.cov[h] = self.cov.get(h, 0.0) + (end - t)
                t = end

    def take(self):
        with self.lock:
            s, c = self.sums, self.cov
            self.sums, self.cov = {}, {}
        return s, c


def flush(con, ex, sums, cov):
    """Adds one exchange's hourly sums to liq_x / liq_cov (upsert: the hour's row grows, the largest is kept)."""
    for (hour, coin), (lo, sh, n, mx, ms) in sums.items():
        con.execute("INSERT INTO liq_x VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(hour, ex, coin) DO UPDATE SET "
                    "long_usd = long_usd + excluded.long_usd, short_usd = short_usd + excluded.short_usd, "
                    "n = n + excluded.n, max_side = CASE WHEN excluded.max_usd > max_usd THEN excluded.max_side ELSE "
                    "max_side END, max_usd = MAX(max_usd, excluded.max_usd)", (hour, ex, coin, lo, sh, n, mx, ms))
    for hour, secs in cov.items():
        con.execute("INSERT INTO liq_cov VALUES (?,?,?) ON CONFLICT(hour, ex) DO UPDATE SET "
                    "secs = MIN(3600, secs + excluded.secs)", (hour, ex, secs))
    con.commit()


def ensure(con):
    con.executescript(SCHEMA)


# ---------- the loop ------------------------------------------------------------------------------------------------------

class Backoff:
    def __init__(self, lo=BACKOFF[0], hi=BACKOFF[1], rnd=random.random):
        self.lo, self.hi, self.rnd = lo, hi, rnd
        self.cur = lo

    def next(self):
        """Seconds to wait before the next attempt (with up to 25 % jitter), then doubles."""
        w = self.cur * (1 + 0.25 * self.rnd())
        self.cur = min(self.hi, self.cur * 2)
        return min(self.hi, w)

    def reset(self):
        self.cur = self.lo


FEEDS = {
    "binance": {"url": BINANCE_URL, "parse": parse_binance, "subscribe": lambda: [], "app_ping": None},
    "bybit": {"url": BYBIT_URL, "parse": parse_bybit, "subscribe": bybit_subscribe,
              "app_ping": json.dumps({"op": "ping"}), "ping_s": 20},
}


def listen(ex, agg, stop, connect=WS, log=print, clock=time.time, max_conns=None):
    """Connect, subscribe, read until an error; then back off and reconnect, until stop (a threading.Event) is set.
    max_conns: tests."""
    f = FEEDS[ex]
    bo = Backoff()
    conns = 0
    while not stop.is_set() and (max_conns is None or conns < max_conns):
        conns += 1
        ws, t_open, t_mark = None, clock(), None
        try:
            ws = connect(f["url"])
            for m in f["subscribe"]():
                ws.send(m)
            t_open = t_mark = last_ping = clock()
            while not stop.is_set():
                if f.get("app_ping") and clock() - last_ping >= f.get("ping_s", 20):
                    ws.send(f["app_ping"])
                    last_ping = clock()
                try:
                    msg = ws.recv()
                except socket.timeout:
                    if time.monotonic() - getattr(ws, "last_rx", 0) > 2.5 * RECV_TIMEOUT:
                        raise ConnectionError("nema podataka ni odgovora na ping") from None
                    ws.ping()   # a quiet market: the pong (any frame) proves the connection lives
                    continue
                now = clock()
                if now - t_mark >= 10:
                    agg.connected(t_mark, now)
                    t_mark = now
                try:
                    ev = f["parse"](msg)
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
                if ev:
                    agg.add(ev)
            if t_mark is not None:
                agg.connected(t_mark, clock())
        except Exception as e:  # noqa: BLE001 - any failure: reconnect after the back-off
            if t_mark is not None:
                agg.connected(t_mark, clock())
            if clock() - t_open >= STABLE_S:
                bo.reset()
            wait = bo.next()
            if log:
                log(f"makro ws {ex}: {type(e).__name__}: {str(e)[:80]}; ponovno za {wait:.0f} s")
            stop.wait(wait)
        finally:
            if ws is not None:
                ws.close()


def run(db=None, feeds=("binance", "bybit"), log=print, stop=None, flush_s=FLUSH_S):
    """The long-running job: one thread per feed, the flush in this thread every flush_s seconds."""
    from makrosit import collect as C
    stop = stop or threading.Event()
    aggs = {ex: HourAgg(ex) for ex in feeds}
    for ex in feeds:
        threading.Thread(target=listen, args=(ex, aggs[ex], stop), kwargs={"log": log}, name=f"ws-{ex}",
                         daemon=True).start()
    con = sqlite3.connect(db or C.DB, timeout=30)
    ensure(con)
    try:
        while not stop.is_set():
            stop.wait(flush_s)
            for ex, agg in aggs.items():
                sums, cov = agg.take()
                if sums or cov:
                    try:
                        flush(con, ex, sums, cov)
                    except sqlite3.Error as e:
                        if log:
                            log(f"makro ws {ex}: baza {type(e).__name__}: {e}")
                        with agg.lock:   # keep them for the next flush rather than lose them
                            for k, v in sums.items():
                                agg.sums.setdefault(k, v)
            con.execute("DELETE FROM liq_x WHERE hour < ?", (int(time.time()) - 40 * 86400,))
            con.execute("DELETE FROM liq_cov WHERE hour < ?", (int(time.time()) - 40 * 86400,))
            con.commit()
    finally:
        con.close()


def main():
    if os.environ.get("MAKRO_WS", "1") == "0":
        print("makro ws: isključeno (MAKRO_WS=0)", flush=True)
        return
    print("makro ws: slušam likvidacije Binance i Bybit (satni zbrojevi u makro_sit.db)", flush=True)
    run(log=lambda s: print(s, flush=True))


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    main()
