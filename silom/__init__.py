"""Bets with borrowed money that the exchange closed by force (28.12.2026., vlasnik: "makro tržište smjer u kojem želim ići ... leveraged shorts i longs"): how many
in every hour, beside all the trading of that hour, and at which prices the open ones would be closed next. Real numbers of one exchange, Hyperliquid; the app does not
name it ("na jednoj velikoj burzi") and calls a closed bet a failed one ("propala oklada").

Data: Hydromancer Reservoir (reservoir.hydromancer.xyz), CC BY 4.0, https://creativecommons.org/licenses/by/4.0/: an archive of the exchange's public records, summed up by
us per hour and price; this is no official copy. It may be used and shown, also for money, with that credit in sight; not through our own API without their consent. An
hour's trading comes from the exchange's own public candles, and so does Bitcoin's price, which never enters this public repository.

  pocetak.json.gz   the past, 28 July 2025 to 20 December 2026: sums only (povijest.py made it, by hand)
  posao.py          the daily job (run_sched.py), the only writer of silom.db, the only place with network
  s3.py, citaj.py   its two hands: a signed read of a file, and the file turned into sums (duckdb, in a child process)
  podaci.py         what the pages read; no network
                    (the page part itself: ui/silomstr.py)
  config.json       THE SWITCH, off as shipped: the credit at the foot of the page and the Amazon account wait for the owner. Off = not one byte of it on anybody's
                    page, but for the one reader of the preview (ui/ekran.json says "pregled"), who sees the cards before he decides; for him the job works too, and
                    without a preview it does not start. On = {"prikaz": true} and a deploy; the daily files also need the two keys of s3.KLJUCEVI in the
                    environment, without them the page shows the past with its date

What it may never say: "x % of the fall was leverage", a direction, or which came first. ANALYSIS ONLY: nothing that trades, scores or notifies may read this package
(tests/test_silom_offline.py scans the repository for it).
"""
import json
import os


def prikaz():
    """The switch for everybody: True only for a real JSON true; a missing or broken file is off. SILOM_CONFIG: another file (tests)."""
    try:
        with open(os.environ.get("SILOM_CONFIG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"), encoding="utf-8") as f:
            return json.load(f).get("prikaz") is True
    except (OSError, ValueError, AttributeError):
        return False


def radi():
    """Does the job work: for everybody's page, or for the preview's one reader."""
    from ui import ekran
    return prikaz() or ekran.nacin() == "pregled"
