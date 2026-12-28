"""The archive's Parquet files -> sums. The only place that imports duckdb: posao.py starts this file as a short child process, so its memory (at most
300 MB) goes back at once. No address leaves it.

    python3 silom/citaj.py zatvoreno <file>    [[hour, coin, $ on a rise, $ on a fall, closings, accounts], ...]
    python3 silom/citaj.py polozaji <file>     [[coin, price, step, $ on a rise, $ on a fall, accounts, accounts, $ of the largest one], ...]

zatvoreno: a row of the file is one piece of a forced closing, the closed account's side alone, so nothing is halved; the pieces of one account in one
transaction are one closing. Only the exchange's own coins (its other venues trade shares, gold and oil), SVE = all of them together.
polozaji: every open bet with the price at which the exchange would close it. A step is one per cent of the price: -1 is up to 1 % under it, 0 up to 1 % over it.
A bet without such a price, or on the wrong side of the price (it is being closed right now), has no step.
A file in which a row stands twice is refused: every amount would be double (the archive had such a day in its pictures, 24 March 2026, since corrected).
"""
import json
import os
import sys

if __package__ in (None, ""):   # started by its path (posao.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from silom.podaci import COINI, KORAKA, SVE  # noqa: E402

ZBROJ = """round(coalesce(sum(usd) FILTER (rast), 0)), round(coalesce(sum(usd) FILTER (NOT rast), 0))"""
ZATVORENO = f"""
WITH r AS (SELECT epoch_ms(timestamp) // 3600000 * 3600 sat, coin, CAST(price AS DOUBLE) * CAST(size AS DOUBLE) usd, direction LIKE '%Long' rast, address, tx_hash
           FROM read_parquet($put) WHERE is_liquidation AND dex = 'hyperliquid')
SELECT sat, coin, {ZBROJ}, count(DISTINCT hash(address, tx_hash)), count(DISTINCT address) FROM r WHERE list_contains($coini, coin) GROUP BY sat, coin
UNION ALL SELECT sat, '{SVE}', {ZBROJ}, count(DISTINCT hash(address, coin, tx_hash)), count(DISTINCT address) FROM r GROUP BY sat ORDER BY 1, 2"""
POLOZAJI = f"""
WITH p AS (SELECT market coin, size > 0 rast, abs(notional) usd, abs(size) kol, liquidation_price puca FROM read_parquet($put) WHERE list_contains($coini, market) AND size <> 0),
     c AS (SELECT coin, sum(usd) / sum(kol) px FROM p GROUP BY coin),
     k AS (SELECT *, floor(100 * (puca / px - 1)) korak FROM p JOIN c USING (coin) WHERE puca > 0 AND CASE WHEN rast THEN puca < px ELSE puca > px END)
SELECT coin, any_value(px), CAST(korak AS INTEGER) korak, {ZBROJ}, count(*) FILTER (rast), count(*) FILTER (NOT rast), round(max(usd))
FROM k WHERE korak >= -{KORAKA} AND korak < {KORAKA} GROUP BY 1, 3 ORDER BY 1, 3"""
UPITI = {"zatvoreno": (ZATVORENO, "address, trade_id"), "polozaji": (POLOZAJI, '"user", market')}         # and what no two rows of the file share


def zbroji(vrsta, put):
    """The rows of one file. Raises when it cannot be read: a cut or foreign file is no day."""
    import duckdb
    upit, kljuc = UPITI[vrsta]
    con = duckdb.connect(config={"threads": 1, "memory_limit": "300MB", "temp_directory": "",             # no spilling to the disk
                                 "autoinstall_known_extensions": "false", "autoload_known_extensions": "false"})       # and no download
    try:
        if con.execute(f"SELECT count(*) > count(DISTINCT hash({kljuc})) FROM read_parquet($put)", {"put": put}).fetchone()[0]:
            raise ValueError("isti redak stoji dvaput")
        return [list(r) for r in con.execute(upit, {"put": put, "coini": list(COINI)}).fetchall()]
    finally:
        con.close()


if __name__ == "__main__":
    try:
        json.dump(zbroji(sys.argv[1], sys.argv[2]), sys.stdout)
    except Exception as e:  # noqa: BLE001 - one line for the log of posao.py
        sys.exit(f"{type(e).__name__}: {str(e).partition(chr(10))[0]}")
