"""Writes makrosit/vijesti_povijest.json from the files of the measurement of past events (25.12.2026.), so that no number on
the page is typed by hand:  python3 scripts/seed_vijesti_povijest.py <folder with rezultat.json, po_coinu.json, dogadaji.json>

fed / cpi: the first hour after a Fed decision / US inflation (average size of the move, the same hour of an ordinary day, how
many times up). skupine: how many times bitcoin was higher 24 h later (fed, cpi: from the hour of the release; the others, where
only the day is known: from the end of that day, UTC, to the end of the next one). Only coins with at least MIN_N cases of both.
"""
import json
import os
import sys

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "makrosit", "vijesti_povijest.json")
MIN_N = 20
UNTIL = "2026-12-17"     # the events were looked for up to this day (the rule of the measurement)
GROUPS = {"fed": "FED", "cpi": "CPI", "carine": "TARIFF", "ratovi": "WAR", "slomovi": "COLLAPSE", "krade": "HACK"}


def build(folder):
    def read(name):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            return json.load(f)
    res, per, ev = read("rezultat.json"), read("po_coinu.json"), read("dogadaji.json")

    def first_hour(x):
        return {"n": x["n"], "pomak": round(x["abs"], 1), "obican": round(x["ordinary"], 1), "gore": x["up"]}

    def of_result(group):
        x = res[group]["BASKET"]["h1"]["all"]
        return first_hour({**x, "ordinary": x["ord_abs"]})
    return {
        "od": min(e["date"] for e in ev), "do": UNTIL, "dogadaja": len(ev),
        "skupine": {k: {"n": res[g]["BTC"]["h24"]["all"]["n"], "gore": res[g]["BTC"]["h24"]["all"]["up"]}
                    for k, g in GROUPS.items()},
        "druge": {"fed": of_result("FED"), "cpi": of_result("CPI")},
        "valute": {s: {"fed": first_hour(x["FED_h1"]), "cpi": first_hour(x["CPI_h1"])} for s, x in sorted(per.items())
                   if min(x["FED_h1"]["n"], x["CPI_h1"]["n"]) >= MIN_N},
    }


if __name__ == "__main__":
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(build(sys.argv[1]), f, ensure_ascii=False, indent=1)
        f.write("\n")
