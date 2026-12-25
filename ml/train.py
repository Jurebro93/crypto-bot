"""Training and the two tests of the model, by hand:

    python3 -m ml.train            train on everything before the newest TEST_D days, judge on those days, store the model
    python3 -m ml.train --check    the trial of the stored model on the decisions after its training: only this can pass it
    python3 -m ml.train --counts   how much data there is

With xgboost (pip install -r ml/requirements-train.txt, on another computer with copies of league.db, midcap.db and
makro_sit.db) or without it by learn/gbm.py; the stored model has learn/gbm.py's format either way.

Point in time: a decision is learned from only if three days, the longest a result takes, had passed when the judged days
began; inside the training the same gap separates the part that stops the trees early. Decisions of one token on one day
count as one, the first of them, in learning and in judging: they are not independent. The judge is learn/champion.py's:
the 20 % with the highest chance against the 20 % with the highest present score and against all decisions (base rate).

The trial is judged ONCE, on the first days after the training that are enough for a verdict. Asking again every day
until the answer is yes would sooner or later pass a useless model. Later checks can only take the pass away."""
import argparse
import json
import math
import os
import sqlite3
import struct
import time
from collections import Counter

from learn import champion, gbm
from ml import data, features, infer

D = 86400
TEST_D = 14                               # days a model is judged on, in both tests
MIN_JUDGE = 300                           # token-days there (learn/champion.py's min_eval)
MIN_TRAIN, MIN_TRAIN_D = 300, 21          # token-days and days to learn from; at most CFG["max_rows"], the newest
CFG = {**gbm.DEFAULT, "purge_s": data.WAIT_S}
NONE = -1e30                              # "unknown" for XGBoost: always left, as learn/gbm.py does


def _token_day(r):
    return r["token"], r["ts"] // D


def size(rs):
    return {"odluka": len(rs), "token_dana": len({_token_day(r) for r in rs}), "dana": len({r["ts"] // D for r in rs})}


def first_of_day(rs):
    """One decision per token and day: the first."""
    out = {}
    for r in rs:
        out.setdefault(_token_day(r), r)
    return list(out.values())


def enough(rs, token_days, days):
    n = size(rs)
    return n["token_dana"] >= token_days and n["dana"] >= days


# ---------- the two trainers, one format ---------------------------------------------------------------------------------

def _xy(rs):
    return [{"x": r["features"], "y": r["hit"], "ts": r["ts"]} for r in rs]


def fit_gbm(rs):
    return gbm.train(_xy(rs), CFG)


def fit_xgb(rs):
    """The same parts, trees and settings as learn/gbm.train, grown by XGBoost. None when nothing was learned."""
    import numpy as np
    import xgboost
    xy = _xy(sorted(rs, key=lambda r: r["ts"])[-CFG["max_rows"]:])
    n = len(xy)
    cut = int(n * 0.8)
    if n < CFG["min_rows"] or len({r["y"] for r in xy}) < 2:
        return None
    tr = [i for i in range(cut) if xy[i]["ts"] + data.WAIT_S <= xy[cut]["ts"]]
    stop, cal = list(range(cut, n))[::2], list(range(cut, n))[1::2]
    if len(tr) < 10:
        return None
    seen = Counter(k for i in tr for k in xy[i]["x"])
    feats = sorted(k for k, c in seen.items() if c >= CFG["min_share"] * len(tr))
    pos = sum(xy[i]["y"] for i in tr) / len(tr)
    if not feats or not 0 < pos < 1:
        return None

    def matrix(part):
        return xgboost.DMatrix(np.array([[xy[i]["x"].get(f, NONE) for f in feats] for i in part], dtype="float32"),
                               label=[xy[i]["y"] for i in part])
    b = xgboost.train({"objective": "binary:logistic", "max_depth": CFG["depth"], "eta": CFG["lr"], "lambda": CFG["lam"],
                       "min_child_weight": CFG["min_h"], "max_bin": CFG["bins"], "base_score": pos, "seed": 7, "nthread": 2},
                      matrix(tr), CFG["rounds"], evals=[(matrix(stop), "stop")], early_stopping_rounds=CFG["patience"],
                      verbose_eval=False)
    m = export(b[:b.best_iteration + 1], feats, pos)
    if not any("f" in t for t in m["trees"]):
        return None
    m.update(n=n, n_train=len(tr), n_val=n - cut, pos_rate=round(pos, 4), val_logloss=round(b.best_score, 4),
             calib=gbm.calibrate(m, [xy[i] for i in cal]))
    return m


def export(booster, feats, base):
    """An XGBoost model as learn/gbm.py's JSON. XGBoost goes left when x < cut, gbm when x <= cut: the largest number
    below the cut says the same."""
    dumps = [json.loads(t) for t in booster.get_dump(dump_format="json")]
    cuts = {f: set() for f in feats}

    def below(node):
        return math.nextafter(struct.unpack("f", struct.pack("f", node["split_condition"]))[0], -math.inf)

    def collect(node):
        if "leaf" not in node:
            cuts[feats[int(node["split"][1:])]].add(below(node))
            for c in node["children"]:
                collect(c)

    def convert(node):
        if "leaf" in node:
            return {"v": node["leaf"]}
        j, kids = int(node["split"][1:]), {c["nodeid"]: c for c in node["children"]}
        return {"f": j, "t": edges[feats[j]].index(below(node)), "l": convert(kids[node["yes"]]),
                "r": convert(kids[node["no"]])}
    for t in dumps:
        collect(t)
    edges = {f: sorted(c) for f, c in cuts.items()}
    return {"feats": feats, "edges": edges, "base": math.log(base / (1 - base)), "lr": 1.0,
            "trees": [convert(t) for t in dumps]}


def backend():
    try:
        import xgboost  # noqa: F401
    except ImportError:
        return "gbm"
    return "xgboost"


# ---------- the judge ----------------------------------------------------------------------------------------------------

def _judged(rs):
    return first_of_day(r for r in rs if r["score"] is not None)


def judge(rs, model, perp_src, lost=()):
    """The model against the present score and the base rate on decisions it has not seen; and the coins the macro
    regime would have let through against those it would have stopped. lost: the decisions of the same days that have no
    result; they are in no average, only counted: among all, and among what the model and the score would have picked."""
    def points(some):
        return [{"point": "sjena", "ts": r["ts"], "score": r["score"], "ret": r["ret"], "hit": r["hit"], "rug": 0,
                 "macro_pass": r["macro_pass"], "features": features.for_source(r["features"], r["perp_src"], perp_src)}
                for r in some]
    known = _judged(rs)
    have = {_token_day(r) for r in known}
    pts, gone = points(known), points(r for r in _judged(lost) if _token_day(r) not in have)
    cfg = {**champion.config(), "points": ["sjena"]}
    model = {**model, "calib": None}                               # the calibrated chance has few steps: too many ties
    out = champion.compare(pts, model, cfg)
    out["bez_ishoda"] = {"sve": len(gone), **{
        name: sum(r["ret"] is None for r in champion.pick(pts + gone, by, cfg["top_pct"])) for name, by in
        (("model", lambda r: gbm.predict(model, r["features"])), ("tezine", lambda r: r["score"]))}}
    out["dana"] = len({r["ts"] // D for r in pts})
    for name, ok in (("makro_pusta", 1), ("makro_zaustavlja", 0)):
        out[name] = champion.shadow.stats([r for r in pts if r["macro_pass"] == ok])
    out["dovoljno"] = out["n"] >= MIN_JUDGE and out["dana"] >= TEST_D
    out["bolji"] = bool(out["dovoljno"] and champion.wins(out) and out["trade_ok"])
    return out


def _say(name, c):
    def one(k):
        s = c.get(k) or {}
        return f"{s['mean']:+.1%} (u plusu {s['win']:.0%}, n={s['n']})" if s.get("n") else "nema"
    lo, hi = c.get("razlika") or (None, None)
    b = c["bez_ishoda"]
    return (f"{name}: {c['n']} token-dana u {c['dana']} dana; model {one('model')}, sadašnja ocjena {one('tezine')}, "
            f"sve odluke {one('kontrola')}" + ("" if lo is None else f"; razlika [{lo:+.1%}; {hi:+.1%}]")
            + f"; bez ishoda (token ostao bez cijene) {b['sve']}, od toga izbor modela {b['model']}, izbor ocjene {b['tezine']}"
            + f"; makro pušta {one('makro_pusta')}, zaustavlja {one('makro_zaustavlja')}; "
            + ("premalo podataka za presudu" if not c["dovoljno"] else "BOLJI" if c["bolji"] else "nije dokazano bolji"))


def _save(state):
    os.makedirs(os.path.dirname(infer.path()), exist_ok=True)
    tmp = infer.path() + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, infer.path())


# ---------- the passes -----------------------------------------------------------------------------------------------------

def parts(con, mid=None, makro=None):
    """(training, judged) decisions and the perpetual source both use. Training: one a token a day, the newest
    CFG["max_rows"], so that both trainers learn from exactly the days that are counted."""
    live = data.rows(con)
    src = next((r["perp_src"] for r in reversed(live) if r["perp_src"]), "binance")
    first = live[0]["ts"] if live else 1 << 40
    old = data.history(con, mid, makro, src, first)
    start = live[-1]["ts"] - TEST_D * D if live else first
    known = data.without_staged([r for r in old + live if r["ts"] + data.WAIT_S <= start and r["closed_ts"] <= start])
    known = first_of_day(known)[-CFG["max_rows"]:]
    for r in known:
        r["features"] = features.for_source(r["features"], r["perp_src"], src)
    return known, [r for r in live if r["ts"] >= start], src


def run(con, mid=None, makro=None, now=None, how=None, replace=False, log=print):
    """Trains and stores a model; the stored state, or None when there is not enough data or nothing was learned."""
    have = infer.load()
    if have.get("model") and not replace:
        log("ml: model već postoji i u probi je (--check); novi ga zamjenjuje samo s --novo")
        return None
    train, test, src = parts(con, mid, makro)
    log(f"ml: za učenje {size(train)}, za provjeru {size(test)}")
    if not enough(train, MIN_TRAIN, MIN_TRAIN_D) or not enough(test, MIN_JUDGE, TEST_D):
        log(f"ml: premalo podataka, model se ne uči. Treba {MIN_TRAIN} token-dana u {MIN_TRAIN_D} dana za učenje i "
            f"{MIN_JUDGE} token-dana u {TEST_D} dana za provjeru")
        return None
    how = how or backend()
    model = (fit_xgb if how == "xgboost" else fit_gbm)(train)
    if model is None:
        log("ml: u podacima nema ničega što vrijedi i na kasnijim danima; model nije spremljen")
        return None
    state = {"model": model, "how": how, "trained_ts": int(now or time.time()), "perp_src": src, "passed": False,
             "test": judge(test, model, src, [r for r in data.rows(con, lost=True) if r["ts"] >= test[0]["ts"]]),
             "trial": None}
    _save(state)
    log(_say(f"ml ({how}) provjera", state["test"]))
    log("ml: najčešće gleda " + ", ".join(f"{k} {n}" for k, n in gbm.importance(model, 8)))
    return state


def trial_window(rs):
    """The decisions of the trial: up to the end of the first day with TEST_D days and MIN_JUDGE token-days; None until
    that day is over. Only counts decide where it ends, never the results."""
    days = set()
    for n, r in enumerate(_judged(rs), 1):
        days.add(r["ts"] // D)
        if n >= MIN_JUDGE and len(days) >= TEST_D:
            end = (r["ts"] // D + 1) * D
            return [x for x in rs if x["ts"] < end] if rs[-1]["ts"] >= end else None
    return None


def check(con, log=print):
    """The trial of the stored model on the decisions made after its training: one verdict, stored as final. Afterwards
    the newest TEST_D days can only take `passed` away, for good."""
    state = infer.load()
    if not state.get("model"):
        log("ml: nema spremljenog modela")
        return None
    known, lost = data.rows(con), data.rows(con, lost=True)

    def verdict(rs):
        return judge(rs, state["model"], state["perp_src"], [r for r in lost if rs[0]["ts"] <= r["ts"] <= rs[-1]["ts"]])
    if not state.get("trial"):
        after = [r for r in known if r["ts"] > state["trained_ts"]]
        window = trial_window(after)
        state["passed"] = False
        if window is None:
            _save(state)
            log(f"ml proba: još traje, {size(_judged(after))}; presuda je jedna, uz {MIN_JUDGE} token-dana u {TEST_D} dana")
            return state
        state["trial"] = c = {**verdict(window), "do": window[-1]["ts"]}
        state["passed"] = c["bolji"]
        _save(state)
        log(_say("ml proba, konačna presuda", c))
        return state
    log(_say("ml proba, konačna presuda", state["trial"]))
    later = [r for r in known if r["ts"] > max(state["trial"]["do"], known[-1]["ts"] - TEST_D * D)]
    if state["passed"] and enough(_judged(later), MIN_JUDGE, TEST_D):
        state["later"] = c = verdict(later)
        m, w = c["model"], c["tezine"]
        state["passed"] = m["mean"] > 0 and not (w["mean"] > m["mean"] and w["mean_trim"] > m["mean_trim"])
        _save(state)
        log(_say("ml nakon probe", c) + ("" if state["passed"] else "; prolaz ODUZET"))
    return state


def main(argv=None):
    from league import store as league
    from makrosit import collect as C
    from ml import shadow
    from veliki import midcap
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--league", default=league.DB)
    ap.add_argument("--midcap", default=midcap.db_path())
    ap.add_argument("--makro", default=C.DB)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--counts", action="store_true")
    ap.add_argument("--novo", action="store_true", help="replace the stored model")
    a = ap.parse_args(argv)
    if not os.path.exists(a.league):
        print(f"ml: nema baze {a.league}")
        return
    con = sqlite3.connect(a.league, timeout=60)
    shadow.settle(con)
    con.commit()
    mid, makro = midcap.ro(a.midcap), C.ro(a.makro)
    if a.counts:
        train, test, _src = parts(con, mid, makro)
        print(f"ml: za učenje {size(train)}, za provjeru {size(test)}")
        n, model_n = con.execute("SELECT COUNT(*), COUNT(p) FROM ml_shadow").fetchone()
        flow = con.execute("SELECT COUNT(*) FROM ml_shadow WHERE feats LIKE '%\"of_%'").fetchone()[0]
        ta = con.execute("SELECT COUNT(*) FROM ml_shadow WHERE feats LIKE '%\"ta_%'").fetchone()[0]
        done, gone = con.execute("SELECT COUNT(ret), COUNT(closed_ts) - COUNT(ret) FROM ml_shadow").fetchone()
        print(f"ml: zapisanih odluka {n}: s tokom kupnji {flow}, sa signalima {ta}, s ocjenom modela {model_n}; "
              f"s ishodom {done}, zatvorenih bez ishoda (token ostao bez cijene) {gone}")
    elif a.check:
        check(con)
    else:
        run(con, mid, makro, replace=a.novo)


if __name__ == "__main__":
    main()
