"""Solana RPC reads at graduation: mint/freeze authority and top-10 holder share.

SOLANA_RPC_URL picks the node (default: public mainnet-beta, which rate-limits getTokenLargestAccounts, so the
share may stay empty there; any private RPC such as Helius fills it). Read-only JSON-RPC, no keys, no signing.
"""
import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_RPC = "https://api.mainnet-beta.solana.com"
# pump.fun bonding-curve / PumpSwap program accounts are excluded from "top holders" (they hold the pool side)
POOL_OWNERS_NOTE = "the largest account is usually the PumpSwap pool vault; it is reported apart as pool_pct"


class Rpc:
    def __init__(self, url=None, opener=None, min_gap=0.25):
        self.url = url or os.environ.get("SOLANA_RPC_URL") or DEFAULT_RPC
        self._open = opener or urllib.request.urlopen
        self.min_gap = min_gap
        self._last = 0.0
        self.calls = 0

    def call(self, method, params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        for attempt in range(3):
            wait = self.min_gap - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.calls += 1
            try:
                req = urllib.request.Request(self.url, data=body, headers={"content-type": "application/json"})
                with self._open(req, timeout=20) as r:
                    d = json.loads(r.read().decode())
            except (urllib.error.URLError, TimeoutError):
                time.sleep(2 * (attempt + 1))
                continue
            err = d.get("error")
            if err and err.get("code") == 429:
                time.sleep(2 * (attempt + 1))
                continue
            if err:
                return None
            return d.get("result")
        return None

    def mint_info(self, mint):
        """{'mint_auth': bool, 'freeze_auth': bool, 'supply': float} or None."""
        r = self.call("getAccountInfo", [mint, {"encoding": "jsonParsed"}])
        info = (((r or {}).get("value") or {}).get("data") or {})
        info = info.get("parsed", {}).get("info") if isinstance(info, dict) else None
        if not info:
            return None
        dec = info.get("decimals") or 0
        return {"mint_auth": info.get("mintAuthority") is not None,
                "freeze_auth": info.get("freezeAuthority") is not None,
                "supply": int(info.get("supply") or 0) / 10 ** dec}

    def holder_shares(self, mint, supply, pool_vaults=()):
        """(pool_pct, top10_pct excluding pool vaults) from getTokenLargestAccounts, or (None, None)."""
        r = self.call("getTokenLargestAccounts", [mint])
        accs = (r or {}).get("value")
        if not accs or not supply:
            return None, None
        amounts = [(a.get("address"), float(a.get("uiAmount") or 0)) for a in accs]
        # The single largest account right after graduation is the pool vault unless told otherwise.
        vaults = set(pool_vaults) or {amounts[0][0]}
        pool = sum(v for a, v in amounts if a in vaults)
        rest = [v for a, v in amounts if a not in vaults][:10]
        return round(100 * pool / supply, 2), round(100 * sum(rest) / supply, 2)
