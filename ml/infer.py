"""The live side: LEARNED_DIR/ml.json and a chance per token. A few hundred comparisons, no package needed."""
import json
import os
import time

from learn import gbm, weights
from ml import features

RELOAD_S = 300
_LIVE = {"ts": None, "path": None, "state": {}}


def path():
    return os.path.join(weights.LEARNED_DIR, "ml.json")


def load():
    """The stored state of train.py: model, trained_ts, perp_src, test, trial, passed; {} when there is none."""
    try:
        with open(path()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def live(now=None):
    """load(), read again at most every RELOAD_S."""
    now = now or time.time()
    if _LIVE["ts"] is None or _LIVE["path"] != path() or not 0 <= now - _LIVE["ts"] < RELOAD_S:
        _LIVE.update(ts=now, path=path(), state=load())
    return _LIVE["state"]


def probability(x, perp_src=None, state=None):
    """The chance (0..1) that a decision with these features ends in plus after costs; None without a model or without
    any feature.

        x = features.build(indicators.store.latest(con, mint, now), orderflow.store.latest(con, mint, now), regime)
        p = infer.probability(x, regime and regime.perp_src)
    """
    state = live() if state is None else state
    x = features.for_source(x, perp_src, state.get("perp_src"))
    return round(gbm.predict(state["model"], x), 4) if state.get("model") and x else None
