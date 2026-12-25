"""Decisions with a known result, oldest first:
{"token", "ts", "closed_ts", "ret", "hit", "score", "macro_pass", "features", "perp_src", "p", "model_ts"}."""
import bisect
import json

from indicators import candles, technical
from kvaliteta import zdravlje
from makrosit import cvd
from ml import features
from ml.shadow import PROFILE
from veliki.sjena import MAX_H

H = 3600
WAIT_S = MAX_H * H      # a result can take this long
LAG = 300        # a candle's signals are stored a few minutes after its close


def _has(con, table):
    return con is not None and con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone() is not None


def rows(con, lost=False):
    """The recorded ones (ml_shadow): their features were stored at the decision. Without the newest three days: of those
    only the quick results are known yet, and quick ones are not like the rest. lost=True: instead the ones the book closed
    without a result, because the token had no price any more (ret and hit None)."""
    if not _has(con, "ml_shadow"):
        return []
    cols = ("token", "ts", "closed_ts", "ret", "score", "macro_pass", "perp_src", "p", "model_ts", "feats")
    out = [dict(zip(cols, r)) for r in con.execute(
        f"SELECT {', '.join(cols)} FROM ml_shadow WHERE closed_ts IS NOT NULL AND ret IS {'' if lost else 'NOT '}NULL AND "
        "ts <= (SELECT MAX(closed_ts) FROM ml_shadow) - ? ORDER BY ts", (WAIT_S,))]
    for r in out:
        r["features"], r["hit"] = json.loads(r.pop("feats")), None if lost else int(r["ret"] > 0)
    return out


def without_staged(rs):
    """Nothing is learned from a token found staged by now. Only for training: the results that judge a model keep it."""
    return zdravlje.bez(rs)


def _signals(mid, mint):
    """{close of the candle: Signals} of every unbroken row of stored hourly candles."""
    table, step = candles.TF["1h"]
    out, run = {}, []
    for t, c in mid.execute(f"SELECT ts, c FROM {table} WHERE token=? AND c>0 ORDER BY ts", (mint,)).fetchall()[:-1]:
        if run and t - run[-1][0] != step:
            out.update((s.ts, s) for s in technical.series(run, step))
            run = []
        run.append((t, c))
    out.update((s.ts, s) for s in technical.series(run, step))
    return out


def history(con, mid, makro, src, before):
    """The book's decisions from before the first recorded one, rebuilt from the stored candles and SOL hours. For
    training only: no order flow and no present score, and the candles can differ a little from what we had then."""
    if not _has(con, "veliki_sjena") or not _has(mid, "c1h"):
        return []
    states = cvd.history(makro, src, before, seen=False) if _has(makro, "cvd_h") else []
    at, sig, out = [s.ts for s in states], {}, []
    for token, ts, closed, ret in con.execute(
            "SELECT token, opened_ts, closed_ts, ret FROM veliki_sjena WHERE status='closed' AND ret IS NOT NULL AND "
            "profil=? AND opened_ts<? ORDER BY opened_ts", (PROFILE, before)):
        if token not in sig:
            sig[token] = _signals(mid, token)
        hour = (ts - LAG) // H * H
        s = next((x for x in (sig[token].get(hour), sig[token].get(hour - H)) if x and x.fast is not None), None)
        i = bisect.bisect_right(at, ts - H) - 1          # the hourly pass can be an hour late
        st = states[i] if i >= 0 and at[i] > ts - cvd.MAX_AGE_H * H else None
        x = features.build(s, None, st)
        if x:
            out.append({"token": token, "ts": ts, "closed_ts": closed, "ret": ret, "hit": int(ret > 0), "score": None,
                        "macro_pass": None, "features": x, "perp_src": st and st.perp_src, "p": None, "model_ts": None})
    return out
