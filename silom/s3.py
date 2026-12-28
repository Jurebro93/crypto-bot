"""One signed read from Amazon's storage with the standard library (AWS Signature Version 4): the archive's bucket is open to every account, the reader pays the
transfer, and every request has to say so (its documentation, 28.12.2026.: about 30 MB a day, the first 100 GB of a month are free).

The two keys come from the environment and only ever sign; they are not printed, stored or handed to a child process.
"""
import datetime as dt
import hashlib
import hmac
import os
import re
import urllib.parse
import urllib.request

KLJUCEVI = ("AMAZON_KEY_ID", "AMAZON_SECRET_KEY")
REGIJA = "ap-northeast-1"
ADRESA = f"https://hydromancer-reservoir.s3.{REGIJA}.amazonaws.com"
NAJVISE = 150 * 1024 * 1024         # bytes of one file; the largest we ask for has about 30 MB
PRAZNO = hashlib.sha256(b"").hexdigest()


def kljucevi():
    """(key id, secret), None while one of them is missing or is not one word (a broken one would be quoted in an error, and so in the log)."""
    k = tuple((os.environ.get(x) or "").strip() for x in KLJUCEVI)
    return k if all(re.fullmatch("[!-~]+", x) for x in k) else None


def _q(s):
    return urllib.parse.quote(s, safe="-_.~")


def potpis(url, zaglavlja, kljuc, kada, regija=REGIJA):
    """The headers of a signed GET: those given and what the signature needs. The path of url is encoded already; kada: UTC."""
    u, vrijeme = urllib.parse.urlsplit(url), kada.strftime("%Y%m%dT%H%M%SZ")
    z = {**{k.lower(): v for k, v in zaglavlja.items()}, "host": u.netloc, "x-amz-content-sha256": PRAZNO, "x-amz-date": vrijeme}
    imena, opseg = ";".join(sorted(z)), f"{vrijeme[:8]}/{regija}/s3/aws4_request"
    upit = "&".join(f"{_q(k)}={_q(v)}" for k, v in sorted(urllib.parse.parse_qsl(u.query, keep_blank_values=True)))
    kanon = "\n".join(["GET", u.path or "/", upit, *(f"{k}:{z[k]}" for k in sorted(z)), "", imena, PRAZNO])
    k = ("AWS4" + kljuc[1]).encode()
    for x in opseg.split("/"):
        k = hmac.new(k, x.encode(), hashlib.sha256).digest()
    s = hmac.new(k, f"AWS4-HMAC-SHA256\n{vrijeme}\n{opseg}\n{hashlib.sha256(kanon.encode()).hexdigest()}".encode(), hashlib.sha256).hexdigest()
    return {**z, "authorization": f"AWS4-HMAC-SHA256 Credential={kljuc[0]}/{opseg}, SignedHeaders={imena}, Signature={s}"}


class Citac:
    """The archive's files. Every method raises urllib's HTTPError (404: not there), OSError or ValueError."""

    def __init__(self, kljuc, adresa=ADRESA):
        self.kljuc, self.adresa = kljuc, adresa

    def _otvori(self, put):
        url = self.adresa + put
        return urllib.request.urlopen(urllib.request.Request(url, headers=potpis(url, {"x-amz-request-payer": "requester"}, self.kljuc, dt.datetime.now(dt.timezone.utc))), timeout=60)

    def popis(self, mapa):
        """The names of the files in a folder ("a/b/date=2026-12-20/"), at most a thousand."""
        with self._otvori(f"/?list-type=2&prefix={_q(mapa)}") as r:
            return re.findall(r"<Key>([^<]+)</Key>", r.read().decode("utf-8"))

    def skini(self, ime, kamo):
        """One file onto the disk; its bytes. A cut or oversized answer is an error, before anything reads it."""
        with self._otvori("/" + urllib.parse.quote(ime, safe="/-_.~")) as r, open(kamo, "wb") as f:
            treba, n = int(r.headers.get("Content-Length") or 0), 0
            if not 0 < treba <= NAJVISE:
                raise ValueError(f"datoteka od {treba} bajtova")
            while blok := r.read(1 << 20):
                n += f.write(blok)
        if n != treba:
            raise ValueError(f"stiglo {n} od {treba} bajtova")
        return n
