"""league.db table ml_shadow: what the score, the macro regime and the model said at every decision of the shadow book,
and how it ended. veliki/sjena writes it in the transaction of its own rows (attach) and before it deletes its old rows
(settle); this table keeps the results and is never cleaned. Nothing that trades reads it."""
import json
import os
import sqlite3

from indicators import store as ta_store
from makrosit import cvd
from ml import features, infer
from orderflow import store as flow_store

PROFILE = "pravilo"      # the exit of the live rule: one result per decision
WAIT_LOCK_S = 0.5        # the caller holds league.db's write lock: a locked source is left out, not waited for
REGIME_S = 600           # the regime is one for all tokens and changes hourly: read it once per this long
SCHEMA = """
CREATE TABLE IF NOT EXISTS ml_shadow (
    rid INTEGER PRIMARY KEY, token TEXT, ts INTEGER, score REAL, regime TEXT, perp_src TEXT, macro_score REAL,
    macro_pass INTEGER, p REAL, model_ts INTEGER, feats TEXT, closed_ts INTEGER, ret REAL);
CREATE INDEX IF NOT EXISTS ml_shadow_open ON ml_shadow (rid) WHERE closed_ts IS NULL;"""
_REGIME = {"key": None, "state": None}


def ensure(con):
    for q in SCHEMA.split(";"):      # not executescript: it would commit the caller's transaction
        if q.strip():
            con.execute(q)


def _hype():
    from live import store as live_store
    return sqlite3.connect(f"file:{live_store.HYPE_DB}?mode=ro", uri=True, timeout=WAIT_LOCK_S)


def regime(now):
    """The State known now. A read that failed counts as unknown until the next REGIME_S."""
    from makrosit import collect as C
    key = (C.DB, int(now) // REGIME_S)
    if _REGIME["key"] != key:
        _REGIME.update(key=key, state=None)
        con = C.ro()
        try:
            if con is not None:
                con.execute(f"PRAGMA busy_timeout={int(WAIT_LOCK_S * 1000)}")
            st = cvd.regime_at(con, now) if con is not None else None
        finally:
            if con is not None:
                con.close()
        _REGIME["state"] = st
    return _REGIME["state"]


def _try(f, *a):
    """One missing source (no table yet, a locked file) leaves its features out, not the others."""
    try:
        return f(*a)
    except Exception:  # noqa: BLE001
        return None


def snapshot(mints, now):
    """{mint: features} known at `now`, and the regime's State (or None)."""
    st, out, con = _try(regime, now), {}, _try(_hype)
    try:
        for m in mints:
            ta, of = (_try(s.latest, con, m, now) if con is not None else None for s in (ta_store, flow_store))
            out[m] = features.build(ta, of, st)
    finally:
        if con is not None:
            con.close()
    return out, st


def attach(con, tok, ids, now, prow=None):
    """The row of the decision that just opened the shadows `ids` in tok; prow: its veliki/prioritet row. The caller
    commits. Never raises."""
    try:
        rid = con.execute(f"SELECT id FROM veliki_sjena WHERE profil=? AND id IN ({','.join('?' * len(ids))})",
                          (PROFILE, *ids)).fetchone() if ids else None
        if rid is None:
            return False
        xs, st = snapshot([tok], now)
        x, model = xs[tok], infer.live(now)
        score, src = (prow or {}).get("score"), st and st.perp_src
        macro, passed = cvd.adjust(score, st and st.regime)
        ensure(con)
        con.execute("INSERT OR IGNORE INTO ml_shadow VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                    (rid[0], tok, int(now), score, st and st.regime, src, macro, int(passed),
                     infer.probability(x, src, model), model.get("trained_ts"), json.dumps(x)))
        return True
    except Exception as e:  # noqa: BLE001 - the shadow book goes on without it
        print(f"ml sjena: redak nije zapisan ({type(e).__name__}: {str(e)[:100]})", flush=True)
        return False


def settle(con):
    """Copies the results of the closed shadows. The caller commits. Never raises."""
    try:
        ensure(con)
        return con.execute(
            "UPDATE ml_shadow SET (closed_ts, ret) = (SELECT closed_ts, ret FROM veliki_sjena s WHERE s.id=rid) "
            "WHERE closed_ts IS NULL AND rid IN (SELECT id FROM veliki_sjena WHERE status='closed')").rowcount
    except Exception as e:  # noqa: BLE001
        print(f"ml sjena: ishodi nisu prepisani ({type(e).__name__}: {str(e)[:100]})", flush=True)
        return 0


def order(tokens, now):
    """The tokens in the order the demo should try them (veliki/live._model_order; never real money's order). Unchanged unless ML_OCJENA=1 AND the stored model passed its trial;
    then the tokens with a chance swap places among themselves, the others stay where they are. Never raises."""
    if os.environ.get("ML_OCJENA") != "1":
        return tokens
    try:
        state = infer.live(now)
        if not state.get("passed"):
            return tokens
        state = {**state, "model": {**state["model"], "calib": None}}      # ranked as the trial ranked: fewer ties
        xs, st = snapshot(tokens, now)
        p = {t: infer.probability(x, st and st.perp_src, state) for t, x in xs.items()}
        best = iter(sorted((t for t in tokens if p[t] is not None), key=lambda t: -p[t]))
        return [t if p[t] is None else next(best) for t in tokens]
    except Exception as e:  # noqa: BLE001
        print(f"ml sjena: poredak ostaje ({type(e).__name__}: {str(e)[:100]})", flush=True)
        return tokens
