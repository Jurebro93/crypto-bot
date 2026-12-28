"""Makes pocetak.json.gz, the past of silom.db: a job for a person's hands, nothing schedules it.

    python3 silom/povijest.py 2025-07 2026-12 [--out FILE]      the months to read, the others stay as they are; duckdb must be importable

The archive keeps a dated copy for everybody on Hugging Face (no account, not renewed every day): a file of forced closings a month and a picture of all open bets on
some days. One file after another, PAUZA_S apart, and a longer rest when it says "too many": each is turned into sums by citaj.py and deleted at once (about 600 MB pass
through, half an hour). The hour's trading comes from the exchange's own candles, which go back 5,000 hours; what it no longer gives stays as it is in the file of today.
Their prices stay out: the file lies in a public repository (posao.cijene reads Bitcoin's on the server).
"""
import argparse
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.request

if __package__ in (None, ""):   # started by its path
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from silom import podaci as P, posao as J  # noqa: E402

BAZA = "https://huggingface.co/%sdatasets/Hydromancer/hyperliquid-reservoir/%s/main/%s"
PAUZA_S, SVIJECE_S = 25, 15           # a candle request for all 5,000 hours weighs 103 of the 1,200 a minute
OPIS = ("Propale oklade na Hyperliquidu (burza ih je zatvorila na silu) po satu i coinu te cijene na kojima bi propale otvorene; samo zbrojevi, bez ijedne adrese. "
        "Data: Hydromancer Reservoir (reservoir.hydromancer.xyz), CC BY 4.0, https://creativecommons.org/licenses/by/4.0/. Izmijenjeno: zbrojili smo po satu i po koraku cijene "
        "(silom/citaj.py); ovo nije službena kopija. Promet sata izračunat je iz satnih svijeća Hyperliquida, unatrag do 3. lipnja 2026.; cijena burze nema.")


class Kopija:
    """The free copy, with the two methods of s3.Citac."""

    def _otvori(self, url):
        for odmor in (60, 120, 180, None):
            time.sleep(PAUZA_S)
            try:
                return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"}), timeout=120)
            except urllib.error.HTTPError as e:
                if e.code not in (429, 503) or odmor is None:
                    raise
            time.sleep(odmor)

    def popis(self, mapa):
        with self._otvori(BAZA % ("api/", "tree", mapa)) as r:
            return [x["path"] for x in json.load(r)]

    def skini(self, ime, kamo):
        with self._otvori(BAZA % ("", "resolve", ime)) as r, open(kamo, "wb") as f:
            while blok := r.read(1 << 20):
                f.write(blok)
        return os.path.getsize(kamo)


def _broj(x, znamenki):
    """A whole number where it is one: the file stays small."""
    x = float(f"{x:.{znamenki}g}")
    return int(x) if x == int(x) else x


def slozi(zatv, slike, sv):
    """The content of the file: a column of every number per coin, hour by hour without a hole. zatv: {(coin, hour): [$ on a rise, $ on a fall, closings, accounts]},
    sv: {(coin, hour): trading}, slike: {day: rows of citaj.py}."""
    sati = {}
    for c in (*P.COINI, P.SVE):
        k = sorted(sat for x, sat in zatv.keys() | sv.keys() if x == c)
        red = [[round(x) for x in zatv.get((c, sat), (0, 0, 0, 0))] + [sv.get((c, sat))] for sat in range(k[0], k[-1] + P.H, P.H)] if k else []
        if red:
            sati[c] = {"od": k[0], **{ime: [r[i] for r in red] for i, ime in enumerate(P.STUPCI)}}
    return {"opis": OPIS, "sati": sati, "puca": [[dan, c, _broj(px, 7), k, *(round(x) for x in ost)] for dan, red in sorted(slike.items()) for c, px, k, *ost in red]}


def napravi(od, do, out, arhiva=None, pitaj=J._pitaj, zbroji=J.zbroji, spavaj=lambda s: time.sleep(max(s, SVIJECE_S)), log=print):
    """od, do: the first and the last month, "2025-07". The file of today is the start: a month or a day that is read takes the place of its old numbers, all else stays."""
    arhiva, (sati, puca), zatv, sv, slike = arhiva or Kopija(), P.pocetak() if os.path.exists(P.POCETAK) else ((), ()), {}, {}, {}
    for sat, c, *x in sati:
        zatv[c, sat], sv[c, sat] = x[:4], x[4]
    for dan, *r in puca:
        slike.setdefault(dan, []).append(r)
    for mapa, vrsta in (("liquidations", "zatvoreno"), ("snapshots", "polozaji")):
        for ime in sorted(arhiva.popis(mapa)):
            kada = ime.rpartition("_")[2].partition(".")[0]                      # "2026-12" or "2026-12-20"
            if ime.startswith(("liquidations/liquidations_", "snapshots/positions_")) and od <= kada[:7] <= do:
                red, n = J._datoteka(arhiva, ime, vrsta, zbroji)
                if vrsta == "zatvoreno":
                    zatv = {**{(c, sat): x for (c, sat), x in zatv.items() if not P.dan_od(sat).startswith(kada)}, **{(c, sat): x for sat, c, *x in red}}
                else:
                    slike[kada] = red
                log(f"{ime}: {n / 1e6:.1f} MB, redaka {len(red)}")
    kraj = max(sat for _c, sat in zatv) // P.D * P.D + P.D
    sv.update({(c, sat): _broj(promet, 4) for (c, sat), (promet, _px) in J.svijece(0, time.time(), pitaj, spavaj).items() if sat < kraj})
    with open(out, "wb") as f:
        f.write(gzip.compress(json.dumps(slozi(zatv, slike, sv), ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0))
    log(f"{out}: {os.path.getsize(out) / 1e6:.2f} MB, slika {len(slike)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Povijest oklada zatvorenih na silu iz besplatne kopije arhive.")
    ap.add_argument("od")
    ap.add_argument("do")
    ap.add_argument("--out", default=P.POCETAK)
    a = ap.parse_args()
    napravi(a.od, a.do, a.out)
