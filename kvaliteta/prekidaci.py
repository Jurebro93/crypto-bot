"""The switches of the quality score (kvaliteta/config.json, block "ocjena"). Only a JSON true turns a paid one on; a file
that can not be read, or a missing key, means off and the first version on the pages."""
import json
import os

CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


def _blok(path=None):
    try:
        with open(path or CFG, encoding="utf-8") as f:
            b = json.load(f).get("ocjena")
        return b if isinstance(b, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def ukljucen(ime, path=None):
    return _blok(path).get(ime) is True


def prikaz(path=None):
    x = _blok(path).get("prikaz")
    return 2 if x == 2 and x is not True else 1
