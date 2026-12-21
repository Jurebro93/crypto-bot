"""Live buys and sells of KOL wallets through one Helius enhanced webhook (SWAP transactions of up to
`chain.max_wallets` addresses). Helius pushes each swap to the dashboard's /hook/chain within seconds; the
dashboard writes it to hype.db chain_trades and run_kol copies it into calls (kind 'buy' / 'sell').
Cost: about 1 Helius credit per delivered event (~1-2k events a day for 100 active wallets).
"""
import json
import os
import sqlite3
import threading
import time
import urllib.parse
import urllib.request

from kol import store

API = "https://api.helius.xyz/v0/webhooks"
SOL = "So11111111111111111111111111111111111111112"
STABLE = {SOL, "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"}
HYPE_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hype.db")


AUTH_V = 4   # 4.11.: key in the Authorization header; 5.11.: TRANSFER events too (kol/traces.py); 27.11.: SWAP only
# 27.11. (vlasnik: "više znanja za isti trošak"): the webhook asks for SWAP only (chain.types); the transfers (funding
# sources, received tokens) come from kol/rotacija.transfers_batch once a day, for the wallets that need them only
TYPES = ["SWAP"]


def types(cfg):
    """The webhook's transaction types (chain.types, default SWAP only)."""
    t = [str(x).upper() for x in ((cfg or {}).get("types") or TYPES)]
    return t or list(TYPES)


def hook_url():
    base = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("KOL_HOOK_BASE")
    key = store.chain_key()
    if not base or not key:
        return None
    return f"{base.rstrip('/')}/hook/chain"


def _api(method, path="", body=None):
    key = os.environ["HELIUS_API_KEY"]
    url = f"{API}{path}?api-key={key}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        txt = r.read().decode()
    if method in ("POST", "PUT", "DELETE"):
        try:
            from usage import meter
            meter.helius_webhook(0, managed=True)
        except Exception:
            pass
    return json.loads(txt) if txt else None


SHARE = {"ids": 0.4, "copy": 0.3, "signal": 0.1, "insajderi": 0.2}   # of chain.max_wallets; a group's unused slots go to the next
KEEP_DAYS = 14          # 8.11.: chain_trades / chain_transfers retention (was 30; readers look hours to a day back)
MAX_TRADES_DAY = 60     # 8.11.: a wallet trading more than this a day is a bot, not a trader worth a webhook slot
BUSY_LABELS = {"bundler", "mev", "cex", "rugger"}


def too_busy(wallets, wallet_db=None, max_tpd=MAX_TRADES_DAY):
    """Wallets among `wallets` that our own scoring (wallets.db stats) shows as bots: more than max_tpd trades a day
    or a bundler/MEV/exchange/rugger label. 8.11.: 15 such wallets (600-6,900 trades a day, tier D or S, in the
    webhook through the insider and signal groups) produced 57% of all chain events: a Helius credit each, a
    PumpPortal trade each, a pseudo-call each in kol.db, and no signal anyone could trade on."""
    try:
        from wallets import store as wstore
    except ImportError:
        return set()
    path = wallet_db or wstore.DB
    if not wallets or not os.path.exists(path):
        return set()
    try:
        src = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return set()
    out = set()
    try:
        ws = list(wallets)
        for i in range(0, len(ws), 500):
            chunk = ws[i:i + 500]
            q = ",".join("?" * len(chunk))
            for w, st, lab in src.execute(f"SELECT wallet, stats, labels FROM wallets WHERE wallet IN ({q})", chunk):
                s = json.loads(st or "{}")
                if (s.get("trades_per_day") or 0) > max_tpd or set(json.loads(lab or "[]")) & BUSY_LABELS:
                    out.add(w)
    except sqlite3.Error:
        pass
    finally:
        src.close()
    return out


def own_wallets(n_copy, n_signal, min_copy=35, wallet_db=None):
    """(copyable, signal) wallets from our own registry (wallets.db, run_wallets.py score): the best by the copy
    ranking (11.11., wallets/rang.py: proven = 10+ closed tokens in 30 days, copyable = median entry liquidity 15k+,
    Ocjena >= min_copy, no bad label; the old copy_score only while copy_rank has no wallet row yet, i.e. the first
    minutes after the deploy that added it) and tier S (profitable bots / snipers: a buy is a signal, not a copy).
    Until 5.11. only the public leaderboards (kol_ids) were followed live; the wallets the bot scores itself were not."""
    try:
        from wallets import store as wstore
    except ImportError:
        return [], []
    path = wallet_db or wstore.DB
    if not os.path.exists(path):
        return [], []
    try:
        src = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return [], []
    copy, signal = [], []
    try:
        ranked = []
        try:
            from wallets import rang
            ranked = [r["target"] for r in rang.ranked("wallet", path, proven=True, copyable=True)
                      if (r.get("score") or 0) >= min_copy]
        except Exception:  # noqa: BLE001 - no ranking module / table: the old order below
            ranked = None
        if ranked is not None and rang.load("wallet", path):
            labs = {}
            for i in range(0, len(ranked), 500):
                part = ranked[i:i + 500]
                for w, lab in src.execute(f"SELECT wallet, labels FROM wallets WHERE wallet IN ({','.join('?' * len(part))})",
                                          part):
                    labs[w] = set(json.loads(lab or "[]"))
            for w in ranked:
                if not labs.get(w, set()) & wstore.BAD_LABELS:
                    copy.append(w)
                if len(copy) >= n_copy:
                    break
        else:
            for w, lab in src.execute("SELECT wallet, labels FROM wallets WHERE copy_score >= ? ORDER BY copy_score DESC, "
                                      "score DESC LIMIT ?", (min_copy, max(0, n_copy) * 3)):
                if not set(json.loads(lab or "[]")) & wstore.BAD_LABELS:
                    copy.append(w)
                if len(copy) >= n_copy:
                    break
        for w, in src.execute("SELECT wallet FROM wallets WHERE tier = 'S' AND score >= 40 ORDER BY score DESC LIMIT ?",
                              (max(0, n_signal),)):
            signal.append(w)
    except sqlite3.Error:   # no wallets table yet
        pass
    finally:
        src.close()
    return copy, signal


def wanted(con, cfg, wallet_db=None, now=None, _stari=False, _tiho=False, _proba=False):
    """Wallets to follow (at most chain.max_wallets): public KOL leaderboards (kol_ids, by rank; FOMO traders last),
    then our own best copyable wallets, then our tier-S signal wallets (chain.share, chain.min_copy). Slots a group
    cannot fill go to the others, so an empty registry still means the full leaderboard list as before.
    11.11. (Grok #85): our own groups (copy, tier S signal, proven twice) pass wallets/hygiene.screen first: idle
    24 h+, bot / sniper / bundler labels and bot-like stats leave them (only removes; the freed slots go to the
    others). now: the time the idle rule is measured at (default: now).
    14.12. (val 2, helius-webhook): behind chain.dubina.primijeni (OFF by default) kol/vezani.odabir picks at most
    chain.dubina.mjesta of this very list, the wallets tied to a deep-set token first. Private arguments: _stari = the
    old rule only (odabir's own calls), _tiho = no hygiene line, _proba = the night's trial (nothing is applied)."""
    cap = cfg["max_wallets"]
    try:   # 1.12.: the monthly brake (usage/heliuskocnica): seats above the base only while the month's pace allows
        from usage import heliuskocnica
        if heliuskocnica.state(now) != "ok":
            cap = min(cap, heliuskocnica.BASE_WALLETS)
    except Exception:  # noqa: BLE001
        pass
    if not _stari:   # with the switch off odabir returns None before it reads anything: the list below, as always
        try:
            from kol import vezani
            ws = vezani.odabir(lambda n, tiho=False: wanted(con, dict(cfg, max_wallets=n), wallet_db, now, _stari=True,
                                                            _tiho=tiho), con, cfg, cap, now, wallet_db=wallet_db,
                               proba=_proba)
            if ws is not None or _proba:
                return ws or []
        except Exception:  # noqa: BLE001 - any doubt = the old list
            if _proba:
                return []
    share = dict(SHARE, **(cfg.get("share") or {}))
    ids = [w for w, in con.execute("""SELECT wallet FROM kol_ids ORDER BY (source = 'fomo'), COALESCE(rank, 999),
                                      COALESCE(pnl, 0) DESC""")]
    copy, signal = own_wallets(cap, cap, cfg.get("min_copy", 35), wallet_db)
    from kol import insiders as _ins   # 5.11.: wallets that buy before KOL calls, minus snipers (kol/insiders.py)
    try:
        ins = [w for w, _n, _s in _ins.wallets(con, _ins.DEFAULT["min_tokens"], cap)]
    except Exception:  # noqa: BLE001
        ins = []
    try:   # 10.11. (flag insider_copy, kol/precall.py): confirmed pre-call insiders first in the insider share, ONLY in
        from kol import precall as _pre   # paper / live (each webhook event costs a credit; [] in off / shadow)
        pre = _pre.webhook_wallets(max(0, int(round(cap * share.get("insajderi", 0)))))
        ins = pre + [w for w in ins if w not in pre]
    except Exception:  # noqa: BLE001
        pass
    try:   # 15.11. (flag insajderi2, insajderi/live.py): the confirmed insider groups (Insajderi 2.0) first, ONLY in
        from insajderi import live as _i2   # paper / live, at most its max_webhook (each event costs a credit)
        pre2 = _i2.webhook_wallets()
        ins = pre2 + [w for w in ins if w not in pre2]
    except Exception:  # noqa: BLE001
        pass
    # 4.11.: wallets a player follows in the competition (league.db follows) MUST be in the webhook, or the follow
    # never sees a buy ("pratim nekoliko walleta, nemam otvorenih pozicija"); they go first, outside the shares
    followed = []
    try:
        from league import copy as lcopy, store as lstore
        lcon = sqlite3.connect(f"file:{lstore.DB}?mode=ro", uri=True, timeout=5) if os.path.exists(lstore.DB) else None
        if lcon is not None:
            try:
                followed = [t for (t,) in lcon.execute("SELECT DISTINCT target FROM follows WHERE kind='wallet' AND active=1")]
            finally:
                lcon.close()
    except Exception:  # noqa: BLE001
        followed = []
    try:   # 27.11. (kol/rotacija.py): parked wallets stay out of the share groups, the rotation's replacements go in
        from kol import rotacija as _rot   # before them (protected wallets are never parked: followed, proven, ...)
        parked, forced = _rot.webhook_view(con)
    except Exception:  # noqa: BLE001 - the webhook list never breaks on the rotation
        parked, forced = set(), []
    out, seen = [], set()
    for w in followed[:max(1, cap // 4)]:
        if w not in seen:
            seen.add(w)
            out.append(w)
    try:   # 9.11.: the proven-twice copyable wallets (wallets/dokazani.py) come before every leaderboard group
        from wallets import dokazani as _dok
        proven = sorted(_dok.current(wallet_db))
    except Exception:  # noqa: BLE001
        proven = []
    try:   # 16.12. (vlasnik: the demo copies the wallets wallets/kopirljivost calls copyable): after the proven ones,
        from wallets import kopija_demo as _kd   # in the same share (cap // 2), best first; only seats, no new cap
        proven += [w for w in _kd.kop_wallets() if w not in set(proven)]
    except Exception:  # noqa: BLE001
        pass
    try:   # 11.11. (Grok #85, wallets/hygiene.py): only removes, so applied directly
        from wallets import hygiene as _hyg
        kept, _out = _hyg.screen({"copy": copy, "signal": signal, "proven": proven}, "webhook", now=now,
                                 wallet_db=wallet_db,
                                 log=None if _tiho else (lambda m: print(f"chain: {m}", flush=True)))
        copy, signal, proven = kept["copy"], kept["signal"], kept["proven"]
    except Exception as e:  # noqa: BLE001 - the webhook list never breaks on the screen
        print(f"chain: higijena: {type(e).__name__}: {e}", flush=True)
    for w in proven[:max(1, cap // 2)]:
        if w not in seen:
            seen.add(w)
            out.append(w)
    busy = too_busy(set(ids) | set(copy) | set(signal) | set(ins) | set(forced), wallet_db) - set(followed)
    for w in forced:
        if len(out) >= cap:
            break
        if w not in seen and w not in busy:
            seen.add(w)
            out.append(w)
    groups = [([w for w in ws if w not in busy and w not in parked], sh) for ws, sh in
              ((ids, share["ids"]), (copy, share["copy"]), (signal, share["signal"]), (ins, share.get("insajderi", 0)))]
    for second in (False, True):   # second pass: the slots a short group left over
        for ws, sh in groups:
            n = cap - len(out) if second else int(round(cap * sh))
            for w in ws:
                if n <= 0 or len(out) >= cap:
                    break
                if w not in seen:
                    seen.add(w)
                    out.append(w)
                    n -= 1
    return out


def sync(con, cfg, now=None, api=None, log=print):
    """Create or update the webhook when the wallet list changed or every resync_h. False when nothing to do,
    None when it cannot run (no HELIUS_API_KEY or no public URL)."""
    api = api or _api
    now = now or int(time.time())
    url = hook_url()
    if not url or not os.environ.get("HELIUS_API_KEY") and api is _api:
        return None
    wallets = wanted(con, cfg)
    try:   # 27.11. (kol/rotacija.py): when each wallet entered the webhook (the rotation judges only 7+ days)
        from kol import rotacija as _rot
        _rot.note_seen(con, wallets, now)
        con.commit()
    except Exception:  # noqa: BLE001
        pass
    tt = types(cfg)
    state = json.loads((con.execute("SELECT value FROM kv WHERE key='chain_hook'").fetchone() or ("{}",))[0])
    if not wallets or (sorted(wallets) == sorted(state.get("wallets", [])) and now - state.get("ts", 0) < cfg["resync_h"] * 3600
                       and state.get("auth") == AUTH_V and state.get("types", ["SWAP", "TRANSFER"]) == tt):
        return False
    body = {"webhookURL": url, "transactionTypes": tt, "accountAddresses": wallets, "webhookType": "enhanced",
            "authHeader": store.chain_key()}
    hid = state.get("id")
    if not hid:  # reuse one we made before (same URL) instead of piling up webhooks
        for h in api("GET") or []:
            if (h.get("webhookURL") or "").split("?")[0] == url.split("?")[0]:
                hid = h.get("webhookID")
    res = api("PUT", f"/{hid}", body) if hid else api("POST", "", body)
    hid = (res or {}).get("webhookID") or hid
    con.execute("INSERT OR REPLACE INTO kv VALUES ('chain_hook', ?)",
                (json.dumps({"id": hid, "wallets": wallets, "ts": now, "auth": AUTH_V, "types": tt}),))
    con.commit()
    log(f"chain: Helius webhook prati {len(wallets)} KOL novčanika ({', '.join(tt)})")
    return True


SELL_DUST_SOL = 0.001   # a smaller SOL inflow is a fee refund or rent, not the price of a sale (wallets/rpc.DUST_SOL)


def net_sol(tx, w):
    """10.11. (Grok MCP audit 9): the net SOL change of wallet `w` in one enhanced transaction, from its accountData:
    the wallet's own lamports (nativeBalanceChange) plus its wSOL token balance change, the same figure
    wallets/solfill.py reads from pre/post balances over RPC. None when the payload carries no accountData for `w`."""
    data = tx.get("accountData")
    if not isinstance(data, list):
        return None
    seen, net = False, 0.0
    for a in data:
        if not isinstance(a, dict):
            continue
        if a.get("account") == w:
            seen = True
            net += float(a.get("nativeBalanceChange") or 0) / 1e9
        for b in a.get("tokenBalanceChanges") or []:
            if isinstance(b, dict) and b.get("userAccount") == w and b.get("mint") == SOL:
                raw = b.get("rawTokenAmount") or {}
                try:
                    net += int(raw.get("tokenAmount") or 0) / 10 ** int(raw.get("decimals") or 9)
                    seen = True
                except (TypeError, ValueError):
                    pass
    return net if seen else None


def sol_received(tx, w):
    """10.11. (Grok MCP audit 9): SOL the wallet got for a sale, or None when the payload does not show it. First the
    net change from accountData (after fees and tips: what the wallet really got); without accountData the wSOL
    transfers to it, else its native transfers in (Helius lists a closed wSOL account or a bonding curve paying out
    directly in neither, hence accountData first)."""
    net = net_sol(tx, w)
    if net is None:
        net = sum(float(t.get("tokenAmount") or 0) for t in tx.get("tokenTransfers") or []
                  if t.get("mint") == SOL and t.get("toUserAccount") == w and t.get("fromUserAccount") != w)
        if not net:
            net = sum(float(n.get("amount") or 0) / 1e9 for n in tx.get("nativeTransfers") or []
                      if n.get("toUserAccount") == w and n.get("fromUserAccount") != w)
    return net if net > SELL_DUST_SOL else None


def parse(events, wallets=None):
    """Enhanced webhook payload -> [(sig, wallet, mint, side, ts, sol)]: what the signing wallet got (buy) or gave
    (sell) other than SOL/stables; SOL amount from its native and wSOL transfers (buy: SOL out; sell: SOL in, a
    positive number like a buy's, split evenly when one transaction sells several tokens).
    14.12. (val 2, helius-webhook): six fields as always; every caller and hook keeps this shape (_parse has seven)."""
    return [r[:6] for r in _parse(events, wallets)]


def _parse(events, wallets=None):
    """parse() plus a seventh field, the token amount in token units as Helius sends them (tokenAmount, already
    decimal-adjusted): a buy = what the wallet got of the token, net of what it gave of the same token in that
    transaction; a sell = what it gave. Attribution (fee payer) and the SOL booking are parse()'s, unchanged."""
    out = []
    for tx in events if isinstance(events, list) else [events]:
        w, sig, ts = tx.get("feePayer"), tx.get("signature"), tx.get("timestamp")
        if not w or not sig or (wallets and w not in wallets):
            continue
        got, gave, sol = {}, {}, 0.0
        for t in tx.get("tokenTransfers") or []:
            amt, mint = float(t.get("tokenAmount") or 0), t.get("mint")
            if mint == SOL:
                sol += amt if t.get("fromUserAccount") == w else 0
                continue
            if mint in STABLE:
                continue
            if t.get("toUserAccount") == w:
                got[mint] = got.get(mint, 0) + amt
            elif t.get("fromUserAccount") == w:
                gave[mint] = gave.get(mint, 0) + amt
        sol += sum(float(n.get("amount") or 0) / 1e9 for n in tx.get("nativeTransfers") or []
                   if n.get("fromUserAccount") == w) if not sol else 0
        for mint in got:
            out.append((sig, w, mint, "buy", ts, round(sol, 4), got[mint] - gave.get(mint, 0.0)))
        # 10.11. (Grok MCP audit 9): sells were always written with sol None (only the SOL the wallet SPENT was
        # summed), so get_wallet_history and the Autopilot's wallet returns had no sale amount. Now the SOL it got;
        # a token-for-token swap (it also got a token here) keeps None: no SOL price for that sale.
        sells = [m for m in gave if m not in got]
        try:   # an odd field must never cost the swap rows themselves (the webhook would answer 400 for all of them)
            rec = sol_received(tx, w) if sells and not got else None
        except (TypeError, ValueError, AttributeError):
            rec = None
        for mint in sells:
            out.append((sig, w, mint, "sell", ts, round(rec / len(sells), 4) if rec else None, gave[mint]))
    return out


def parse_transfers(events, wallets=None):
    """TRANSFER transactions -> [(sig, src, dst, mint, amount, ts)]: token transfers (mint) and SOL transfers (mint
    'SOL', amount in SOL) that touch a tracked wallet; swaps are left to parse()."""
    out = []
    for tx in events if isinstance(events, list) else [events]:
        if not isinstance(tx, dict) or (tx.get("type") or "").upper() != "TRANSFER":
            continue
        sig, ts = tx.get("signature"), tx.get("timestamp")
        if not sig:
            continue
        for t in tx.get("tokenTransfers") or []:
            a, b, mint = t.get("fromUserAccount"), t.get("toUserAccount"), t.get("mint")
            if mint in STABLE or not mint or not (a or b):
                continue
            if wallets and a not in wallets and b not in wallets:
                continue
            out.append((sig, a, b, mint, float(t.get("tokenAmount") or 0), ts))
        for t in tx.get("nativeTransfers") or []:
            a, b = t.get("fromUserAccount"), t.get("toUserAccount")
            if wallets and a not in wallets and b not in wallets:
                continue
            amt = float(t.get("amount") or 0) / 1e9
            if amt >= 0.05:
                out.append((sig, a, b, "SOL", amt, ts))
    return out


PRUNE_EVERY_S = 3600   # 9.11. (audit P21): retention DELETEs at most hourly, not in every webhook handler
_PRUNED = {"ts": 0.0}


def spool_dir(hype_db=None):
    """9.11. (audit P21): payloads that could not be written (hype.db locked: VACUUM, slim, other writers) wait here,
    next to the real hype.db file (realpath: start.sh symlinks it into $DATA_DIR); drain() copies them in."""
    return os.path.join(os.path.dirname(os.path.realpath(hype_db or HYPE_DB)), "chain_spool")


def spool(payload, hype_db=None, now=None, log=print):
    try:
        d = spool_dir(hype_db)
        os.makedirs(d, exist_ok=True)
        # pid + random tail: two dashboard threads in the same millisecond must not overwrite each other (review izvori)
        path = os.path.join(d, f"{int((now or time.time()) * 1000)}-{os.getpid()}-{os.urandom(4).hex()}.json")
        with open(path, "w") as f:
            json.dump(payload, f)
        log(f"chain: hype.db zauzet, event čeka u spoolu ({os.path.basename(path)})", flush=True)
        return path
    except OSError as e:
        log(f"chain: spool nije uspio: {e}", flush=True)
        return None


def drain(hype_db=None, log=print, max_files=200, timeout=None):
    """Spooled webhook payloads -> hype.db (the next successful ingest and run_kol collect). Returns rows written;
    a file stays when hype.db is still locked. `timeout`: sqlite busy wait (the webhook handler passes a short one).
    23.11. (hitno): one drain at a time per process: under a burst of ~30 webhook posts every one of them read the
    same up-to-200 spooled payloads into memory at once; the others now skip (the running drain takes them)."""
    if not _DRAIN_LOCK.acquire(blocking=False):
        return 0
    try:
        return _drain(hype_db, log, max_files, timeout)
    finally:
        _DRAIN_LOCK.release()


_DRAIN_LOCK = threading.Lock()


def _drain(hype_db, log, max_files, timeout):
    d = spool_dir(hype_db)
    try:
        names = sorted(os.listdir(d))[:max_files]
    except OSError:
        return 0
    n = 0
    for name in names:
        path = os.path.join(d, name)
        try:
            with open(path) as f:
                payload = json.load(f)
        except (OSError, ValueError):
            try:
                os.remove(path)
            except OSError:
                pass
            continue
        try:
            n += ingest(payload, hype_db, _spool=False, timeout=timeout)
        except sqlite3.OperationalError:
            break
        try:
            os.remove(path)
        except OSError:
            pass
    if n:
        log(f"chain: {n} redaka iz spoola", flush=True)
    return n


_ENSURED = set()   # 9.11. (review izvori): hype.db paths whose chain tables this process has created


def _create(con):
    con.execute("""CREATE TABLE IF NOT EXISTS chain_trades (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER,
                   sol REAL, PRIMARY KEY (sig, mint))""")
    con.execute("""CREATE TABLE IF NOT EXISTS chain_transfers (sig TEXT, src TEXT, dst TEXT, mint TEXT, amount REAL,
                   ts INTEGER, PRIMARY KEY (sig, src, dst, mint))""")
    con.execute("CREATE INDEX IF NOT EXISTS chain_trades_ts ON chain_trades (ts)")   # 9.11.: the live callers box reads by time


# 14.12. (val 2, helius-webhook, step 1): ONE writer of chain_trades that names its columns. The table may get a
# seventh column (token_amount, added only at night by kol/vezani.noc behind chain.dubina.kolicina); a positional
# six-value insert cannot write to such a table, a named one can. This must outlive any revert once the column exists.
_KOL = set()   # hype.db paths where this process has seen the token_amount column
STUPCI = "sig, wallet, mint, side, ts, sol"
UPIS6 = f"INSERT OR IGNORE INTO chain_trades ({STUPCI}) VALUES (?,?,?,?,?,?)"
UPIS7 = (f"INSERT INTO chain_trades ({STUPCI}, token_amount) VALUES (?,?,?,?,?,?,?) "
         "ON CONFLICT (sig, mint) DO UPDATE SET token_amount = excluded.token_amount "
         "WHERE chain_trades.token_amount IS NULL AND excluded.token_amount IS NOT NULL")


def ima_kolicinu(con, path=None):
    """True when chain_trades of this connection has the token_amount column (remembered per path once seen)."""
    if path is not None and path in _KOL:
        return True
    has = any(r[1] == "token_amount" for r in con.execute("PRAGMA table_info(chain_trades)"))
    if has and path is not None:
        _KOL.add(path)
    return has


def dodaj_kolicinu(con, log=None):
    """Add chain_trades.token_amount (additive, old rows keep NULL) and its partial index. True when this call added
    the column. Only kol/vezani.noc calls it (at night, never in the webhook thread). "duplicate column" (another
    process was first) is swallowed, any other OperationalError is raised."""
    added = False
    if not ima_kolicinu(con):
        try:
            con.execute("ALTER TABLE chain_trades ADD COLUMN token_amount REAL")
            added = True
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e).lower():
                raise
    try:   # wallets/potoken asks for the first row with an amount: without this it walks every older NULL row
        con.execute("CREATE INDEX IF NOT EXISTS chain_trades_kol ON chain_trades (ts) WHERE token_amount IS NOT NULL")
    except sqlite3.Error as e:
        if log:
            log(f"dugo: indeks količine nije napravljen ({e}), sve ostalo radi")
    return added


def upisi(con, rows, path=None):
    """Write swap rows of six (sig, wallet, mint, side, ts, sol) or seven (+ token amount) fields. With the column:
    an upsert that keeps the first writer's wallet / side / SOL and only fills a missing amount (the rowid stays);
    without it: the six named fields, first writer wins (as before). No commit."""
    rows = [tuple(r) for r in rows]
    if not rows:
        return
    if ima_kolicinu(con, path):
        try:
            con.executemany(UPIS7, [(r + (None,))[:7] for r in rows])
            return
        except sqlite3.OperationalError as e:
            # a remembered path whose file was replaced by an older copy: forget it and write six fields; anything
            # else (a locked file) goes to the caller as before, so the spool still catches it
            if "token_amount" not in str(e):
                raise
            _KOL.discard(path)
    con.executemany(UPIS6, [r[:6] for r in rows])


def ensure_tables(hype_db=None):
    """Create chain_trades/chain_transfers once per process (the early return for payloads without swaps skipped it,
    so a fresh install had no tables until the first real swap). A locked hype.db is not waited for."""
    path = hype_db or HYPE_DB
    if path in _ENSURED:
        return
    try:
        con = sqlite3.connect(path, timeout=1)
        _create(con)
        con.commit()
        con.close()
        _ENSURED.add(path)
    except sqlite3.OperationalError:
        pass


def ingest(payload, hype_db=None, _spool=True, timeout=None):
    """Called by the dashboard for each POST to /hook/chain. 9.11. (audit P21): on 'database is locked' the payload
    goes to the spool and the count comes back, so the dashboard answers 200 and the event is written later."""
    rows7 = _parse(payload)   # 14.12. (val 2): the seventh field (token amount) goes only to the table
    rows = [r[:6] for r in rows7]   # every hook below keeps getting six fields
    transfers = parse_transfers(payload)
    try:   # 16.11. (wallets/kopija_demo.py): each swap's SOL per token, in memory, for the demo copy's "his price"
        from wallets import kopija_demo as _kd
        _kd.note_fills(payload, rows)
    except Exception:  # noqa: BLE001 - never the webhook's problem
        pass
    if not rows and not transfers:
        ensure_tables(hype_db)   # 9.11. (review izvori): a fresh install gets the tables before the first real swap
        return 0
    try:
        con = sqlite3.connect(hype_db or HYPE_DB, timeout=timeout or (60 if not _spool else 10))
        _create(con)
        upisi(con, rows7, hype_db or HYPE_DB)
        con.executemany("INSERT OR IGNORE INTO chain_transfers VALUES (?,?,?,?,?,?)", transfers)
        now = time.time()
        if now - _PRUNED["ts"] >= PRUNE_EVERY_S:
            con.execute("DELETE FROM chain_trades WHERE ts < ?", (int(now) - KEEP_DAYS * 86400,))
            con.execute("DELETE FROM chain_transfers WHERE ts < ?", (int(now) - KEEP_DAYS * 86400,))
            _PRUNED["ts"] = now
        con.commit()
        con.close()
        try:   # 11.11. dual write into events.db (events/hooks.py): queued, never waits, never fails the webhook
            from events import hooks as _ev
            _ev.chain_ingested(payload, rows, transfers)
        except Exception:  # noqa: BLE001
            pass
    except sqlite3.OperationalError:
        if _spool and spool(payload, hype_db) is not None:
            return len(rows) + len(transfers)
        raise
    if _spool:
        try:   # the file is free now: earlier spooled events go in too (short wait: this is the webhook thread)
            drain(hype_db, timeout=10)
        except Exception:  # noqa: BLE001
            pass
    if rows:
        try:
            from league import copy as _copy   # 9.11.: the copy loop runs now, not at its next tick
            _copy.wake()
        except Exception:  # noqa: BLE001
            pass
        try:   # 11.11. (Jure, flag fast_path G24): a followed wallet's buy -> a fast_check with its own entry price
            from fast import enqueue as _fast   # (after the copy loop's wake-up: it never waits for this)
            _fast.from_chain(payload, rows)
        except Exception:  # noqa: BLE001 - never fails the webhook (the worker's own scan is the backup)
            pass
    return len(rows) + len(transfers)
