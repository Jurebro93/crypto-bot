"""The source switches for a test: prekidaci.sve() turns every source on in every place, prekidaci.samo(binance={"app": 0}) changes single ones.
Without it a test runs with the real makrosit/izvori.json."""
import json
import os
import tempfile
from unittest import mock

from makrosit import izvori


def samo(novo=(), **promjene):
    with open(izvori.__file__.replace("izvori.py", "izvori.json"), encoding="utf-8") as f:
        d = json.load(f)
    for r in d["izvori"].values():
        r.update(dict.fromkeys(r, 1))
    for ime, p in promjene.items():
        d["izvori"][ime].update(p)
    d["novo"] = list(novo)
    fd, put = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f)
    return mock.patch.object(izvori, "FILE", put)


def sve(novo=()):
    return samo(novo)


def staro(test):
    """For one test that speaks of the blocks as they were before a word was flipped (28.12.): that state until the test ends."""
    p = sve(novo=("signali",))
    p.start()
    test.addCleanup(p.stop)
